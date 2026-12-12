"""Track saved Word documents and figure files without writing to the source."""

from __future__ import annotations

import bisect
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zipfile import BadZipFile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from .config import document_workspace

LOGGER = logging.getLogger(__name__)
COUNTERS = ("chinese", "english", "total", "tables", "images", "equations")
HAN = re.compile(r"[〇\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
ENGLISH = re.compile(r"[A-Za-z]+(?:[’'-][A-Za-z]+)*")
HEADING_STYLE = re.compile(r"(?:Heading|标题)\s*([1-9])$", re.IGNORECASE)
TOC_STYLE = re.compile(r"(?:TOC|目录)\s*(?:[1-9]|Heading|标题)?$", re.IGNORECASE)
CHAPTER = re.compile(r"^第[一二三四五六七八九十百零〇\d]+[章节篇]\s*")
NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)(?:[.、])?\s+(?=\D)")
SKIP_DIRS = {".git", ".venv", ".paper-whip", "__pycache__", "node_modules"}
GIT_REF = "refs/heads/paper-whip"
MANIFEST = "manifest.json"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
PARAGRAPH, TABLE, TEXT, STYLE = (qn(name) for name in ("w:p", "w:tbl", "w:t", "w:pStyle"))
SDT, GALLERY = (qn(name) for name in ("w:sdt", "w:docPartGallery"))
REVISION_DELETE = {qn("w:del"), qn("w:moveFrom")}
SPACING = {PARAGRAPH, qn("w:tab"), qn("w:br"), qn("w:cr")}
IMAGE_TAGS = {qn("pic:pic"), "{urn:schemas-microsoft-com:vml}imagedata"}
EQUATION = qn("m:oMath")

if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _win_file = ctypes.WinDLL("kernel32", use_last_error=True)
    _win_file.CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    _win_file.CreateFileW.restype = wintypes.HANDLE
    _win_file.CloseHandle.argtypes = (wintypes.HANDLE,)
    _win_file.CloseHandle.restype = wintypes.BOOL


def _copy_source(source: Path, destination: Path):
    if os.name != "nt":
        shutil.copyfile(source, destination)
        return

    def open_shared(name, flags):
        # Read access with read, write and delete sharing lets Word replace the file.
        handle = _win_file.CreateFileW(name, 0x80000000, 0x7, None, 3, 0x08000000, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return msvcrt.open_osfhandle(handle, flags | os.O_BINARY)
        except OSError:
            _win_file.CloseHandle(handle)
            raise

    with open(source, "rb", opener=open_shared) as incoming, destination.open("wb") as outgoing:
        shutil.copyfileobj(incoming, outgoing)


def _empty_stats() -> dict:
    return {**dict.fromkeys(COUNTERS, 0), "sections": []}


def _visible_nodes(node):
    if node.tag in REVISION_DELETE:
        return
    yield node
    for child in node:
        yield from _visible_nodes(child)


def _text(nodes) -> str:
    return "".join(
        " " if node.tag in SPACING else node.text or ""
        for node in nodes
        if node.tag == TEXT or node.tag in SPACING
    ).strip()


def _is_toc_control(node) -> bool:
    return node.tag == SDT and any(
        part.get(qn("w:val"), "").casefold() in {"table of contents", "目录"}
        for part in node.iter(GALLERY)
    )


def _body_blocks(node):
    for child in list(node):
        if child.tag in {PARAGRAPH, TABLE} or _is_toc_control(child):
            yield child
        elif child.tag not in REVISION_DELETE:
            yield from _body_blocks(child)


def _heading_level(document, block, text: str) -> int | None:
    if not text:
        return None
    outline = block.find("./" + qn("w:pPr") + "/" + qn("w:outlineLvl"))
    if outline is not None:
        level = outline.get(qn("w:val"), "")
        if len(level) == 1 and level in "012345678":
            return int(level) + 1
    style = Paragraph(block, document).style
    visited = set()
    while style is not None and style.style_id not in visited:
        visited.add(style.style_id)
        match = HEADING_STYLE.fullmatch(style.name or "") or HEADING_STYLE.fullmatch(style.style_id)
        if match:
            return int(match[1])
        style = style.base_style
    if CHAPTER.match(text):
        return 1
    numbered = NUMBERED.match(text)
    if numbered and len(text) < 120 and text[-1] not in ".。!?！？；;":
        return numbered[1].count(".") + 1
    return None


def _heading_name(text: str) -> str:
    return NUMBERED.sub("", CHAPTER.sub("", text)).strip(" :：").casefold()


def _is_toc_paragraph(block) -> bool:
    style = block.find("./" + qn("w:pPr") + "/" + STYLE)
    if style is not None and TOC_STYLE.fullmatch(style.get(qn("w:val"), "")):
        return True
    return any(re.match(r"\s*TOC\b", node.text or "", re.IGNORECASE) for node in block.iter(qn("w:instrText")))


def _read_stats(document, name: str, exclusions: set[str]) -> tuple[dict, list]:
    stats = _empty_stats()
    headings = []
    omitted = []
    section = None
    excluded_level = None

    def new_section(title: str, level: int) -> dict:
        path = " / ".join([heading[1] for heading in headings] + [title])
        result = {"name": title, "document": name, "path": path, "level": level, **dict.fromkeys(COUNTERS, 0)}
        stats["sections"].append(result)
        return result

    for block in _body_blocks(document.element.body):
        if _is_toc_control(block) or (block.tag == PARAGRAPH and _is_toc_paragraph(block)):
            omitted.append(block)
            continue
        nodes = list(_visible_nodes(block))
        text = _text(nodes)
        excluded_title = _heading_name(text) in exclusions
        level = _heading_level(document, block, text) if block.tag == PARAGRAPH else None
        if block.tag == PARAGRAPH and excluded_title and level is None:
            level = 1
        if level is not None:
            if excluded_level is not None and level <= excluded_level:
                excluded_level = None
            if excluded_level is None:
                while headings and headings[-1][0] >= level:
                    headings.pop()
                if excluded_title:
                    excluded_level = level
                else:
                    section = new_section(text, level)
                    headings.append((level, text))
        if excluded_level is not None:
            omitted.append(block)
            continue
        if section is None:
            section = new_section("正文", 0)
        chinese = len(HAN.findall(text)) if level is None else 0
        english = len(ENGLISH.findall(text)) if level is None else 0
        values = (
            chinese,
            english,
            chinese + english,
            sum(node.tag == TABLE for node in nodes),
            sum(node.tag in IMAGE_TAGS for node in nodes),
            sum(node.tag == EQUATION for node in nodes),
        )
        for key, value in zip(COUNTERS, values):
            section[key] += value
            stats[key] += value
    return stats, omitted


def _summary(manifest: dict) -> dict:
    result = _empty_stats()
    for file in manifest["files"].values():
        stats = file["stats"]
        result["sections"].extend(stats["sections"])
        for key in COUNTERS:
            result[key] += stats[key]
    return result


def _fingerprint(path: Path) -> list[int]:
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino]


def _run(args: list[str], **kwargs) -> bytes:
    result = subprocess.run(args, capture_output=True, timeout=60, creationflags=NO_WINDOW, **kwargs)
    if result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"{args[0]} exited with code {result.returncode}: {message}")
    return result.stdout


class _Changes(FileSystemEventHandler):
    def __init__(self, tracker):
        self.tracker = tracker

    def on_any_event(self, event):
        if event.event_type not in {"created", "modified", "deleted", "moved"}:
            return
        if event.is_directory and event.event_type == "modified":
            return
        for raw in (event.src_path, getattr(event, "dest_path", "")):
            if raw and self.tracker._watched(Path(os.fsdecode(raw)), event.is_directory):
                self.tracker._wake.set()
                return


class Tracker:
    def __init__(self, config):
        selected = getattr(config, "paper_file", None)
        self.paper_file = selected.resolve() if selected is not None else None
        self.paper_dir = self.paper_file.parent if self.paper_file is not None else config.paper_dir.resolve()
        self.inactive = getattr(config, "single_document_only", False) and self.paper_file is None
        self.data_dir = document_workspace(config.data_dir.resolve(), self.paper_file)
        self.repo = self.data_dir / "git_history"
        self.staging = self.data_dir / "staging"
        self.tz = config.tz
        self.debounce_seconds = config.debounce_seconds
        self.exclusions = {_heading_name(item) for item in config.excludes if item.strip()}
        self.asset_extensions = {"." + ext.lower().lstrip(".") for ext in config.asset_extensions} - {".docx"}
        self._same_content = {}
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._observer = None
        self._worker = None

    def _watched(self, path: Path, is_directory: bool = False) -> bool:
        if self.inactive:
            return False
        if self.paper_file is not None:
            return not is_directory and path == self.paper_file
        if not path.is_relative_to(self.paper_dir):
            return False
        if self.data_dir != self.paper_dir and self.data_dir.is_relative_to(self.paper_dir) and path.is_relative_to(self.data_dir):
            return False
        if path.is_relative_to(self.repo) or path.is_relative_to(self.staging):
            return False
        if SKIP_DIRS.intersection(part.lower() for part in path.relative_to(self.paper_dir).parts):
            return False
        if is_directory:
            return True
        return not path.name.startswith("~$") and path.suffix.lower() in self.asset_extensions | {".docx"}

    def _files(self):
        if self.paper_file is not None:
            if not self.paper_file.is_symlink():
                yield self.paper_file
            return
        if not self.paper_dir.is_dir():
            raise FileNotFoundError(f"论文目录不可用 {self.paper_dir}")

        def raise_error(error):
            raise error

        for folder, dirs, names in os.walk(self.paper_dir, onerror=raise_error):
            parent = Path(folder)
            dirs[:] = sorted(
                name for name in dirs
                if self._watched(parent / name, True)
                and not (parent / name).is_symlink()
                and (parent / name).resolve().is_relative_to(self.paper_dir)
            )
            for name in sorted(names):
                path = parent / name
                if self._watched(path) and not path.is_symlink():
                    yield path

    def _git(self, *args, **kwargs) -> bytes:
        return _run(["git", f"--git-dir={self.repo}", *args], **kwargs)

    def _head(self) -> str | None:
        if self.inactive or not (self.repo / "HEAD").exists():
            return None
        return self._git("for-each-ref", "--format=%(objectname)", GIT_REF).decode("ascii").strip() or None

    def _commits(self) -> list[tuple[int, str]]:
        head = self._head()
        if head is None:
            return []
        log = self._git("log", "--topo-order", "--reverse", "--format=%ct %H", head).decode("ascii")
        commits = [(int(stamp), oid) for stamp, oid in map(str.split, log.splitlines())]
        return sorted(commits, key=lambda commit: commit[0])

    def _manifest(self, oid: str | None) -> dict:
        if oid is None:
            return {"files": {}, "assets": {}, "last_document_snapshot": None}
        return json.loads(self._git("show", f"{oid}:{MANIFEST}"))

    def _stage_document(self, source: Path, name: str, staging: Path):
        raw = staging / "source.docx"
        filtered = staging / "filtered.docx"
        for attempt in range(3):
            try:
                signature = _fingerprint(source)
                _copy_source(source, raw)
                if _fingerprint(source) != signature:
                    raise OSError("Word 仍在保存")
                document = Document(raw)
                stats, omitted = _read_stats(document, name, self.exclusions)
                if omitted:
                    for node in omitted:
                        node.getparent().remove(node)
                    document.save(filtered)
                markdown = _run([
                    "pandoc", "--from=docx", "--to=markdown", "--wrap=none", "--track-changes=accept",
                    str(filtered if omitted else raw),
                ])
                return signature, raw, markdown, stats
            except (OSError, BadZipFile, PackageNotFoundError, XMLSyntaxError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                if attempt == 2:
                    LOGGER.warning("暂未读取 %s (%s)", name, exc)
                    return None
                time.sleep(0.25 * (2**attempt))

    def _store(self, data: bytes) -> str:
        return self._git("hash-object", "-w", "--stdin", input=data).strip().decode("ascii")

    def _commit(self, parent: str | None, stamp: datetime, changes: dict[str, str | None], manifest: dict, staging: Path):
        changes[MANIFEST] = self._store(json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8"))
        env = {
            **os.environ,
            "GIT_INDEX_FILE": str(staging / "index"),
            "GIT_AUTHOR_NAME": "Paper Whip",
            "GIT_AUTHOR_EMAIL": "paper-whip@local.invalid",
            "GIT_COMMITTER_NAME": "Paper Whip",
            "GIT_COMMITTER_EMAIL": "paper-whip@local.invalid",
            "GIT_AUTHOR_DATE": stamp.isoformat(timespec="seconds"),
            "GIT_COMMITTER_DATE": stamp.isoformat(timespec="seconds"),
        }
        self._git("read-tree", parent or "--empty", env=env)
        zero = "0" * len(changes[MANIFEST])
        # NUL-delimited index entries preserve spaces and non-ASCII filenames.
        removed = [f"0 {zero}\t{path}\0" for path, oid in changes.items() if oid is None]
        added = [f"100644 {oid}\t{path}\0" for path, oid in changes.items() if oid is not None]
        index = "".join(removed + added)
        self._git("update-index", "-z", "--index-info", input=index.encode("utf-8"), env=env)
        tree = self._git("write-tree", env=env).strip().decode("ascii")
        parents = ["-p", parent] if parent else []
        oid = self._git("-c", "commit.gpgSign=false", "commit-tree", tree, *parents, "-m", "Paper snapshot", env=env)
        self._git("update-ref", GIT_REF, oid.strip().decode("ascii"), parent or zero)

    def scan(self, now: datetime | None = None) -> int:
        """Save a consistent snapshot, returning 1 when a new revision was recorded."""
        if self.inactive:
            return 0
        self.staging.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.data_dir / "tracker.sqlite3", timeout=60)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            stamp = datetime.now(self.tz) if now is None else now.astimezone(self.tz)
            with tempfile.TemporaryDirectory(prefix="scan-", dir=self.staging) as temp:
                return self._scan(stamp, Path(temp))

    def _scan(self, stamp: datetime, staging: Path) -> int:
        if not (self.repo / "HEAD").exists():
            _run(["git", "init", "--bare", "--quiet", str(self.repo)])
            self._git("symbolic-ref", "HEAD", GIT_REF)
        parent = self._head()
        old = self._manifest(parent)
        files, assets, changes = {}, {}, {}
        analysis_key = sorted(self.exclusions)
        for path in self._files():
            name = path.relative_to(self.paper_dir).as_posix()
            is_docx = path.suffix.lower() == ".docx"
            history, current = (old["files"], files) if is_docx else (old["assets"], assets)
            before = history.get(name)
            try:
                signature = _fingerprint(path)
            except OSError:
                if before is not None:
                    current[name] = before
                continue
            if not is_docx:
                assets[name] = signature
                continue
            if before and before.get("excludes") == analysis_key and (
                signature == before["signature"] or self._same_content.get(name) == (before["oid"], signature)
            ):
                files[name] = before
                continue
            prepared = self._stage_document(path, name, staging)
            if prepared is None:
                if before is not None:
                    files[name] = before
                continue
            signature, raw, markdown, stats = prepared
            oid = self._git("hash-object", "-w", "--no-filters", "--", str(raw)).strip().decode("ascii")
            if before and before["oid"] == oid and before.get("excludes") == analysis_key:
                self._same_content[name] = (oid, signature)
                files[name] = before
                continue
            files[name] = {"oid": oid, "signature": signature, "stats": stats, "excludes": analysis_key}
            changes[f"source/{name}"] = oid
            changes[f"markdown/{name}/content.md"] = self._store(markdown)
        if self.paper_file is not None and not changes:
            # Word may briefly move the selected file or make it unreadable while saving.
            return 0
        for name in old["files"].keys() - files.keys():
            changes[f"source/{name}"] = None
            changes[f"markdown/{name}/content.md"] = None
            self._same_content.pop(name, None)
        if parent and not changes and assets == old["assets"]:
            return 0
        last_document_snapshot = stamp.isoformat() if changes else old["last_document_snapshot"]
        manifest = {"files": files, "assets": assets, "last_document_snapshot": last_document_snapshot}
        self._commit(parent, stamp, changes, manifest, staging)
        return 1

    def _day(self, day: date, commits: list[tuple[int, str]], times: list[int], manifests: dict, include_diff: bool,
             as_of: datetime | None = None) -> dict:
        start = datetime.combine(day, datetime.min.time(), tzinfo=self.tz).timestamp()
        end = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=self.tz).timestamp()
        first, stop = bisect.bisect_left(times, start), bisect.bisect_left(times, end)
        if as_of is not None:
            stop = min(stop, bisect.bisect_right(times, as_of.timestamp()))
            first = min(first, stop)
        stamp, current_oid = commits[stop - 1] if stop else (None, None)
        previous_oid = commits[max(0, first - 1)][1] if stop else None
        for oid in (previous_oid, current_oid):
            if oid not in manifests:
                manifest = self._manifest(oid)
                manifests[oid] = manifest, _summary(manifest)
        (before, previous), (after, current) = manifests[previous_oid], manifests[current_oid]
        old_files, new_files = before["files"], after["files"]
        old_assets, new_assets = before["assets"], after["assets"]
        diff = ""
        if include_diff and current_oid != previous_oid:
            diff = self._git(
                "-c", "core.quotePath=false", "diff", "--no-ext-diff", "--no-textconv", "--no-color",
                "--unified=0", previous_oid, current_oid, "--", "markdown/",
            ).decode("utf-8", errors="replace")
        return {
            "date": day.isoformat(),
            "current": current,
            "previous": previous,
            "diff": diff,
            "files_changed": sorted(
                name for name in old_files.keys() | new_files.keys()
                if old_files.get(name, {}).get("oid") != new_files.get(name, {}).get("oid")
            ),
            "assets_added": sorted(new_assets.keys() - old_assets.keys()),
            "assets_removed": sorted(old_assets.keys() - new_assets.keys()),
            "assets_changed": sorted(name for name in old_assets.keys() & new_assets.keys() if old_assets[name] != new_assets[name]),
            "last_snapshot": datetime.fromtimestamp(stamp, self.tz).isoformat() if stamp is not None else None,
            "snapshots": stop - first,
        }

    def day(self, day: date, *, include_diff: bool = True, as_of: datetime | None = None) -> dict:
        if as_of is not None and as_of.utcoffset() is None:
            raise ValueError("快照截止时间需要包含时区")
        commits = self._commits()
        return self._day(day, commits, [stamp for stamp, _ in commits], {}, include_diff, as_of)

    def history(self, start: date, end: date) -> list[dict]:
        """Read daily progress for an inclusive date range in one Git history pass."""
        commits = self._commits()
        times = [stamp for stamp, _ in commits]
        manifests = {}
        return [
            self._day(start + timedelta(days=offset), commits, times, manifests, False)
            for offset in range((end - start).days + 1)
        ]

    def last_snapshot(self) -> str | None:
        return self.day(datetime.now(self.tz).date(), include_diff=False)["last_snapshot"]

    def last_document_snapshot(self) -> str | None:
        return self._manifest(self._head())["last_document_snapshot"]

    def _watch(self):
        # Capture the selected draft before the user's first edit. Only subsequent
        # filesystem notifications need to wait for Word to finish saving.
        initial = self.paper_file is not None
        while not self._stop.is_set():
            self._wake.wait()
            self._wake.clear()
            if not initial:
                while not self._stop.is_set() and self._wake.wait(self.debounce_seconds):
                    self._wake.clear()
            initial = False
            if not self._stop.is_set():
                try:
                    self.scan()
                except Exception:
                    LOGGER.exception("保存论文快照失败")

    def start(self):
        """Start file watching and enqueue the initial scan."""
        if self.inactive or self._observer is not None:
            return
        self._stop.clear()
        observer = Observer()
        observer.schedule(_Changes(self), str(self.paper_dir), recursive=self.paper_file is None)
        observer.start()
        self._observer = observer
        self._worker = threading.Thread(target=self._watch, name="paper-whip-docx", daemon=True)
        self._wake.set()
        self._worker.start()

    def stop(self):
        if self._observer is None:
            return
        self._stop.set()
        self._wake.set()
        self._observer.stop()
        self._observer.join()
        self._worker.join()
        self._observer = self._worker = None
