"""Produce a per-user Windows installer and verify its embedded files without installing."""

from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID, uuid5
from xml.etree import ElementTree as ET
from zipfile import ZipFile


WIX_HASH = "6ac824e1642d6f7277d0ed7ea09411a508f6116ba6fae0aa5f2c7daa2ff43d31"
UPGRADE_CODE = UUID("92bdca4b-9f2b-43a8-b531-30910ba2820a")
PRODUCT_NAME = "Paper Whip 论文小皮鞭"
WIX_NS = "http://schemas.microsoft.com/wix/2006/wi"
SHORTCUTS = {
    "Paper Whip": "PaperWhip.exe",
    "Windows Guide": "Windows.txt",
}


def digest(file: Path) -> str:
    with file.open("rb") as stream:
        result = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
        return result.hexdigest()


def identifier(path: Path) -> str:
    return uuid5(UPGRADE_CODE, path.as_posix().casefold()).hex


def shortcut_target(filename: str) -> str:
    return "[#F" + identifier(Path(filename)) + "]"


def add_component(directory: ET.Element, feature: ET.Element, key: str) -> ET.Element:
    # Keep a stable per-directory HKCU key path across major upgrades.
    component = ET.SubElement(directory, "Component", Id="C" + key, Guid=str(UUID(key)), Win64="yes")
    ET.SubElement(component, "RegistryValue", Root="HKCU", Key=r"Software\PaperWhip\Installer",
                  Name=key, Type="integer", Value="1", KeyPath="yes")
    ET.SubElement(component, "RemoveFolder", Id="R" + key, On="uninstall")
    ET.SubElement(feature, "ComponentRef", Id="C" + key)
    return component


def author(source: Path, version: str) -> tuple[ET.Element, dict[str, Path]]:
    wix = ET.Element("Wix", xmlns=WIX_NS)
    product = ET.SubElement(wix, "Product", Id=str(uuid5(UPGRADE_CODE, version)), Name=PRODUCT_NAME,
                            Manufacturer="Paper Whip", Version=version, Language="2052", Codepage="936",
                            UpgradeCode=str(UPGRADE_CODE))
    ET.SubElement(product, "Package", InstallerVersion="500", Compressed="yes", SummaryCodepage="936",
                  InstallScope="perUser", InstallPrivileges="limited")
    ET.SubElement(product, "MajorUpgrade", Schedule="afterInstallInitialize",
                  DowngradeErrorMessage="当前账户已安装更高版本的 Paper Whip 论文小皮鞭。")
    ET.SubElement(product, "MediaTemplate", EmbedCab="yes")
    icon = Path(__file__).resolve().parents[2] / "desktop/src-tauri/icons/icon.ico"
    ET.SubElement(product, "Icon", Id="Logo.ico", SourceFile=str(icon))
    ET.SubElement(product, "Property", Id="ARPPRODUCTICON", Value="Logo.ico")
    feature = ET.SubElement(product, "Feature", Id="Application", Title=PRODUCT_NAME, Level="1")
    root = ET.SubElement(product, "Directory", Id="TARGETDIR", Name="SourceDir")
    local = ET.SubElement(root, "Directory", Id="LocalAppDataFolder")
    programs = ET.SubElement(local, "Directory", Id="Programs", Name="Programs")
    install = ET.SubElement(programs, "Directory", Id="INSTALLFOLDER", Name="PaperWhip")
    menu = ET.SubElement(root, "Directory", Id="ProgramMenuFolder")
    ET.SubElement(menu, "Directory", Id="AppMenu", Name="Paper Whip")

    files = {}

    def visit(folder: Path, directory: ET.Element) -> None:
        key = identifier(folder.relative_to(source))
        component = add_component(directory, feature, key)
        if folder == source:
            ET.SubElement(component, "RemoveFolder", Id="RemoveProgramsIfEmpty", Directory="Programs", On="uninstall")
            ET.SubElement(component, "RemoveFolder", Id="RemoveMenu", Directory="AppMenu", On="uninstall")
            for index, (title, filename) in enumerate(SHORTCUTS.items()):
                ET.SubElement(component, "Shortcut", Id=f"Link{index}", Name=title, Directory="AppMenu",
                              WorkingDirectory="INSTALLFOLDER", Advertise="no", Target=shortcut_target(filename))
        for item in sorted(folder.iterdir()):
            key = identifier(item.relative_to(source))
            if item.is_dir():
                visit(item, ET.SubElement(directory, "Directory", Id="D" + key, Name=item.name))
            else:
                file_id = "F" + key
                files[file_id] = item
                ET.SubElement(component, "File", Id=file_id, Name=item.name, Source=str(item))

    visit(source, install)
    return wix, files


def verify(unpacked: Path, files: dict[str, Path], manifest: Path) -> None:
    extracted = {item.name: item for item in (unpacked / "File").iterdir()}
    if extracted.keys() != files.keys():
        raise ValueError("The MSI cabinet file list differs from the input archive.")
    for key, source in files.items():
        if digest(extracted[key]) != digest(source):
            raise ValueError(f"Embedded file mismatch: {source.name}")
    project = ET.parse(manifest)
    product = project.find("{*}Product")
    if product is None or product.get("Name") != PRODUCT_NAME or product.get("Language") != "2052":
        raise ValueError("The installed product name or language changed during MSI compilation.")
    targets = {item.get("Name"): item.get("Target") for item in project.iterfind(".//{*}Shortcut")
               if item.get("Directory") == "AppMenu" and item.get("WorkingDirectory") == "INSTALLFOLDER"}
    if targets != {title: shortcut_target(name) for title, name in SHORTCUTS.items()}:
        raise ValueError("Unexpected Start menu shortcuts.")
    install = project.find(".//{*}Directory[@Id='LocalAppDataFolder']/{*}Directory[@Name='Programs']/"
                           "{*}Directory[@Id='INSTALLFOLDER'][@Name='PaperWhip']")
    if install is None or project.find(".//{*}Property[@Id='ALLUSERS']") is not None:
        raise ValueError("Expected a per-user Programs directory.")


def build(archive: Path, tools: Path) -> None:
    version_match = re.fullmatch(r"Paper-Whip-(\d+\.\d+\.\d+)-windows-x64\.zip", archive.name)
    if not version_match:
        raise ValueError("Invalid release filename.")
    expected = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").split()[0]
    if digest(archive) != expected:
        raise ValueError("Windows archive SHA-256 mismatch.")
    if digest(tools) != WIX_HASH:
        raise ValueError("WiX Toolset SHA-256 mismatch.")

    target = archive.with_suffix(".msi")
    with TemporaryDirectory(prefix="pw-msi-") as temporary:
        work = Path(temporary)
        wix = work / "wix"
        with ZipFile(tools) as kit:
            kit.extractall(wix)
        source = work / "Paper-Whip"
        with ZipFile(archive) as package:
            names = package.namelist()
            for item in names:
                parts = PurePosixPath(item).parts
                if not parts or parts[0] != source.name or ".." in parts or "\\" in item or ":" in item:
                    raise ValueError(f"Unexpected archive path: {item}")
            package.extractall(work)
        for name in (*SHORTCUTS.values(), "desktop/paper-whip-desktop.exe", "desktop/dist/index.html",
                     "vendor/git/cmd/git.exe", "vendor/pandoc/pandoc.exe", "vendor/activitywatch/aw-qt.exe",
                     "licenses/vendor/SHA256SUMS.txt"):
            if not (source / name).is_file():
                raise ValueError(f"Missing required file: {name}")
        project, files = author(source, version_match[1])
        if sorted(names) != sorted(file.relative_to(work).as_posix() for file in files.values()):
            raise ValueError("Archive members did not extract to unique, unmodified paths.")
        ET.ElementTree(project).write(work / "app.wxs", encoding="utf-8", xml_declaration=True)
        for tool, args in (
            ("candle", ["-arch", "x64", "app.wxs"]),
            # ICE91 only warns about per-user paths in a hypothetical all-users install.
            ("light", ["-sice:ICE91", "-o", "app.msi", "app.wixobj"]),
            ("dark", ["-x", "extracted", "-o", "check.wxs", "app.msi"]),
        ):
            subprocess.run([wix / f"{tool}.exe", "-nologo", *args], check=True, cwd=work)
        verify(work / "extracted", files, work / "check.wxs")
        if digest(archive) != expected:
            raise ValueError("Windows archive changed during the build.")
        pending = target.with_suffix(".msi.tmp")
        shutil.copyfile(work / "app.msi", pending)
        checksum = digest(pending)
        if checksum != digest(work / "app.msi"):
            raise ValueError("MSI copy failed verification.")
        pending.replace(target)
        target.with_suffix(".msi.sha256").write_text(f"{checksum}  {target.name}\n", encoding="ascii")
        print(f"Verified {len(files)} files and {len(SHORTCUTS)} shortcuts. {target}\nSHA256 {checksum}")


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
