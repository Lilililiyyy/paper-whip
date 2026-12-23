# 论文小皮鞭 v0.4.1

## Windows x64 下载

- [MSI 安装版](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.1/Paper-Whip-0.4.1-windows-x64.msi)　安装或升级后，从开始菜单打开 Paper Whip。
- [ZIP 解压版](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.1/Paper-Whip-0.4.1-windows-x64.zip)　完整解压到新目录，双击 `PaperWhip.exe`。

适用于 Windows 10 / 11 x64。两种包都内置 MinGit、Pandoc 和 ActivityWatch（与 v0.4.0 相同）。电脑缺少 WebView2 时，请按启动提示安装微软提供的运行时。

**活动记录与隐私**　启动时会尝试运行 ActivityWatch。即使没有开启监督，ActivityWatch 也可能在本机记录应用名、窗口标题和空闲时间。从系统托盘退出 Paper Whip 会关闭本次启动的内置采集器，保留原来运行的实例。快照保留完整稿件。更新检查默认手动，可在设置中开启每日检查。

## 这次更新了什么

- **SQLite 并发稳定性**：为监督记录、写作计划、日报索引和快照备注启用 WAL 模式与忙等待超时，减少并发读写时的 `database is locked` 报错。
- **扫描锁与备注隔离**：将稿件扫描的跨进程互斥锁独立到 `scan.sqlite3`，查看历史版本与编辑备注不再被正在进行的 Word/Pandoc 扫描阻塞。
- **历史缓存与实时看板容错**：在同一 Git 提交下缓存写作历史统计，并在实时看板 WebSocket（`/api/live`）遇到瞬时 Git 或数据库错误时降级重试，避免频繁断连。
- **更新检查支持系统代理**：默认尊重系统代理，在代理不可用或缺少 SOCKS 依赖时自动回退直连，并记录不含敏感信息的失败原因。

## 升级和校验

1. 从托盘退出旧版，备份论文和数据目录。MSI、ZIP 使用 `%LOCALAPPDATA%\PaperWhip`。源码版默认使用项目目录，切换到打包版时不会自动迁移配置和历史。
2. 本版安装包未签名。请用 PowerShell 的 `Get-FileHash -Algorithm SHA256 -LiteralPath 文件路径` 核对下载文件的摘要。
3. 沿用原来的安装方式。ZIP 用户如需移动程序目录，请先关闭开机自启，在新位置运行后再开启。启动后核对原稿路径与历史记录。

| 文件 | SHA-256 |
| --- | --- |
| [MSI 校验文件](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.1/Paper-Whip-0.4.1-windows-x64.msi.sha256) | `f65cfc0854dd2ce14be44b4e56744c7abbcda374f984b02b0619b104b53e0937` |
| [ZIP 校验文件](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.1/Paper-Whip-0.4.1-windows-x64.zip.sha256) | `07b6b0822deb9c0e427239e12873ce1fae026a02fd0bb8e3459972875d37c281` |

[首次使用](https://github.com/Lilililiyyy/paper-whip/blob/v0.4.1/docs/onboarding.md) · [稿件跟踪与恢复](https://github.com/Lilililiyyy/paper-whip/blob/v0.4.1/docs/tracking.md) · [数据与隐私](https://github.com/Lilililiyyy/paper-whip/blob/v0.4.1/PRIVACY.md) · [第三方工具与源码](https://github.com/Lilililiyyy/paper-whip/blob/v0.4.1/THIRD_PARTY.md)
