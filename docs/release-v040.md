# 论文小皮鞭 v0.4.0

## Windows x64 下载

- [MSI 安装版](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.0/Paper-Whip-0.4.0-windows-x64.msi)　安装或升级后，从开始菜单打开 Paper Whip。
- [ZIP 解压版](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.0/Paper-Whip-0.4.0-windows-x64.zip)　完整解压到新目录，双击 `PaperWhip.exe`。

适用于 Windows 10 / 11 x64。两种包都内置 MinGit、Pandoc 和 ActivityWatch。电脑缺少 WebView2 时，请按启动提示安装微软提供的运行时。

**活动记录与隐私**　启动时会尝试运行 ActivityWatch。即使没有开启监督，ActivityWatch 也可能在本机记录应用名、窗口标题和空闲时间。从系统托盘退出 Paper Whip 会关闭本次启动的内置采集器，保留原来运行的实例。快照保留完整稿件。更新检查默认手动，可在设置中开启每日检查。

## 这次更新了什么

- **第一次使用**可以先编辑示例稿副本，按学科选模板，或从 Word 大纲创建章节目标。
- **按章写作**可以跟踪整个论文文件夹，排除备份目录。另存新稿时选择续接，沿用原计划与历史。
- **找回旧稿**时按时间和备注查找快照，选择章节另存副本，保留手头正在编辑的文件。
- **专注写作**可以选 25 分钟或 300 字冲刺。悬浮栏支持多种提醒语气，误判时可放行并撤销。
- **总结进度**可以查看近 91 天的写作热力图，导出三种 PNG 战报，或复制组会周报。录屏前可隐藏 Paper Whip 界面上的稿件和窗口信息。

![用虚构稿件演示保存后的写作进度](https://raw.githubusercontent.com/Lilililiyyy/paper-whip/v0.4.0/docs/images/writing-demo.gif)

## 升级和校验

1. 从托盘退出旧版，备份论文和数据目录。MSI、ZIP 使用 `%LOCALAPPDATA%\PaperWhip`。源码版默认使用项目目录，切换到打包版时不会自动迁移配置和历史。
2. 本版安装包未签名。请用 PowerShell 的 `Get-FileHash -Algorithm SHA256 -LiteralPath 文件路径` 核对下载文件的摘要。
3. 沿用原来的安装方式。ZIP 用户如需移动程序目录，请先关闭开机自启，在新位置运行后再开启。启动后核对原稿路径与历史记录。

| 文件 | SHA-256 |
| --- | --- |
| [MSI 校验文件](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.0/Paper-Whip-0.4.0-windows-x64.msi.sha256) | `133c4cb684ec529d81ddbc441126ff54eb8450ed63975dbee69aff000cc3c629` |
| [ZIP 校验文件](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.0/Paper-Whip-0.4.0-windows-x64.zip.sha256) | `7db2604d81bfe2cba59b36ee7be0b790519587a09e5825dbc83cba4b238dfa0a` |

[首次使用](https://github.com/Lilililiyyy/paper-whip/blob/v0.4.0/docs/onboarding.md) · [稿件跟踪与恢复](https://github.com/Lilililiyyy/paper-whip/blob/v0.4.0/docs/tracking.md) · [数据与隐私](https://github.com/Lilililiyyy/paper-whip/blob/v0.4.0/PRIVACY.md) · [第三方工具与源码](https://github.com/Lilililiyyy/paper-whip/blob/v0.4.0/THIRD_PARTY.md)
