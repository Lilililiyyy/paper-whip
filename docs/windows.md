# Paper Whip 论文小皮鞭 Windows 使用指南

适用于 Windows 10 或 11 的 x64 电脑。MSI 和 ZIP 均已包含 Python 后端和桌面界面，无需安装开发工具。

本版未签名。请从可信的发布页下载，在 PowerShell 中使用 `Get-FileHash -Algorithm SHA256 -LiteralPath 文件路径` 计算校验值，与对应的 `.sha256` 文件核对。

## 第一次打开

1. 使用 MSI 安装包时，按提示完成安装，从开始菜单打开 Paper Whip。使用 ZIP 时，右键选择“全部解压”，保留整个文件夹，在解压目录双击 PaperWhip.exe。
2. 如提示缺少组件，从开始菜单选择 Install Dependencies，或在程序目录双击 Install-Dependencies.cmd。脚本会逐项询问是否通过 winget 安装 Git、Pandoc 和 WebView2。按 Y 同意安装，按 N 跳过。没有 winget 或安装失败时，按提示打开缺失组件的官方下载页。安装新组件后保存工作，退出并重新登录 Windows。
3. 将程序目录中的 `docs/example/paper-whip-demo.docx` 复制到自己的“文档”目录。请只编辑副本，程序目录里的示例可能随升级或卸载被移除。在写作台的「设置 → 跟踪稿件」选中副本并保存设置。等到显示最近快照时间，点「查看进度与日报」确认起始字数。添加一句话并保存，等待几秒后查看悬浮栏变化。具体练习见程序目录中的 `docs/sample.md`。退出程序请使用系统托盘菜单。

Git 用于保存本地快照，无需 GitHub 账号。Pandoc 负责提取文本，WebView2 用于显示桌面界面。

- Git 下载页 https://git-scm.com/install/windows
- Pandoc 下载页 https://pandoc.org/installing.html
- WebView2 Evergreen Runtime 下载页 https://developer.microsoft.com/microsoft-edge/webview2/

## 生成日报和 AI 复盘

点击「总结今日」即可查看章节、文字和图表变化。本地日报无需密钥。要让 AI 总结今日产出并给出明日建议，请先阅读 PRIVACY.md，点「设置 → 配置 AI」，填写 OpenAI 兼容服务的 API 地址、模型名称和自己的 API 密钥。点「测试当前配置」，成功后点「保存设置」，再点「总结今日」。

更换服务地址时请填写新服务的密钥。若要停用云端模型，点「移除已保存的密钥」再保存设置。若密钥来自系统环境变量，请改动相应环境变量后重启应用。

日报末尾显示「云端辅助复盘」表示采用了模型的内容。未配置、请求失败或模型没有返回可用建议时，日报使用「本地规则复盘」。即使最后使用本地建议，已发出的模型请求仍可能产生费用。新配置默认让模型按统计数据复盘。如需分享正文增删片段，请先核对「设置 → 隐私设置」。

如要查看窗口活动与空闲时长，可安装并运行 https://activitywatch.net/downloads/ 。启动器会尝试启动已安装的 ActivityWatch。它独立运行，退出 Paper Whip 或关闭监督不会停止其采集。

## 数据、更新和排查

在文件资源管理器地址栏输入 `%LOCALAPPDATA%\PaperWhip`。此目录保存配置、密钥、日报和包含 Word 原稿的历史记录。不要将它上传到公开仓库或附在反馈中。日常升级前先退出程序并备份该目录。若之前启用了登录自启，移动程序文件夹前先关闭自启，在新位置运行后再开启。删除程序文件夹不会清除上述数据。

若已启动却看不到窗口，从托盘菜单打开写作台或重置悬浮栏位置。若启动失败，先检查是否完整解压、Git 和 Pandoc 是否加入 PATH、本机 8765 端口是否被占用。日志位于 `%LOCALAPPDATA%\PaperWhip\.paper-whip\paper-whip.log`。反馈前请去除路径、文件名和其他私人信息。

## 从源码构建分发包

按 README 准备开发环境，在项目根目录运行 `./scripts/package_windows.ps1`。它构建前端和原生桌面程序，使用独立的 `.tools/package-venv` 封装后端，在临时目录用合成文档验证快照和本机网页，最后将压缩包及 SHA-256 校验文件写入 `dist/`。如果已编译桌面端和前端，可传入 `-NativeExe <桌面端 exe 路径>` 复用它们。自检不会打开桌面窗口，也不会修改常用配置。
