# Paper Whip · 论文小皮鞭

在 Windows x64 上双击 `Paper-Whip-0.2.0-windows-x64.msi` 安装 **Paper Whip · 论文小皮鞭**。完成后从开始菜单打开 **Paper Whip**。程序安装在当前账户的 `%LOCALAPPDATA%\Programs\PaperWhip`。

- 缺少 Git、Pandoc 或 WebView2 时，从开始菜单打开 **Install Dependencies**，逐项选择是否安装。也可打开 **Windows Guide** 查看手动安装步骤。安装应用本身不会自动下载这些组件。
- 想用示例练习时，请先把安装目录中的 `docs\example\paper-whip-demo.docx` 复制到自己的文档目录，再按[首次使用指南](windows.md)操作。
- 升级前请先从托盘退出。卸载前如已开启「开机自启动」，请先在应用中关闭，再从 Windows「设置 → 应用」卸载 **Paper Whip · 论文小皮鞭**。卸载保留 `%LOCALAPPDATA%\PaperWhip` 下的配置、论文快照和日报。详见[隐私说明](../PRIVACY.md)。

本版未签名。请从可信来源下载，并把以下命令的结果与发布页提供的 `.msi.sha256` 比对。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\Paper-Whip-0.2.0-windows-x64.msi
```

## 从源码生成 MSI

在 Windows 项目根目录使用 PowerShell 运行以下命令。已有当前版本的 ZIP 和校验文件时，可只运行第二条。

```powershell
.\scripts\package_windows.ps1
.\scripts\build_msi.ps1
```

脚本使用打包环境中的 Python 或系统 Python 3.10 及以上版本。首次构建会下载 [WiX Toolset 3.14.1](https://github.com/wixtoolset/wix3/releases/tag/wix3141rtm) 便携工具并核对固定的 SHA-256。离线构建可传入 `-WixArchive C:\tools\wix314-binaries.zip`。

构建过程需要可用的 Windows Installer 校验服务。脚本会反解 MSI，核对应用目录、开始菜单目标和每个文件的 SHA-256，再将安装包及校验文件写入 `dist\`。此过程不会执行安装。
