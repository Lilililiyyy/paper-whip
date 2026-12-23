# 论文小皮鞭（Paper Whip）使用与开发指南

Paper Whip 在 Windows 上跟踪 Word 或 WPS 保存的 `.docx` 稿件。你可以选择一份总稿，也可以把各章分成多份文件，合并统计字数和图表。本文对应 v0.4.1，旧版本请以各自的[发布说明](https://github.com/Lilililiyyy/paper-whip/releases)为准。

## 第一次使用

1. [Windows 安装包与解压版](windows.md)内置 MinGit、Pandoc 和 ActivityWatch。安装 MSI，或完整解压 ZIP 并双击 `PaperWhip.exe`。如果电脑缺少 WebView2，请按提示安装微软提供的运行时。
2. 在[首次引导](onboarding.md)中选稿或点「用示例稿试玩」。选好学科模板，设置字数、截止日和提醒语气。首次快照建立起点后，打开稿件，改几行并保存，等几秒看悬浮栏。
3. 按章写作时，跳过引导，到「设置 → 跟踪稿件 → 论文文件夹」选择专用目录。排除备份子目录，把总稿移到跟踪范围外，避免重复统计。

**监督默认关闭，ActivityWatch 可能已经运行。** Windows 打包版启动时会尝试启动 ActivityWatch。它可能在监督关闭时就记录应用名、窗口标题和空闲时段。关闭监督会停止 Paper Whip 的督学计时，ActivityWatch 仍可继续采集。从系统托盘退出 Paper Whip 会一并关闭本次由它启动的内置实例。原本已在运行的 ActivityWatch 和外部安装的实例请在各自的托盘菜单中退出。详见[数据与隐私](../PRIVACY.md)。

## 换稿与恢复

用 Word 或 WPS 另存一版后，可在写作台核对新文件名，点「续接新稿」。也可到「设置 → 跟踪稿件」选择新文件，勾选续接选项后保存。新版本沿用原计划、历史和热力图。换成另一篇论文时，保持续接选项未勾选。

需要找回旧稿时，打开「进度与日报 → 历史版本」，按快照时间、变化量或备注找版本。多文件快照里可选一个章节，再点「另存副本」并指定新文件名。请把恢复的文件存到被跟踪的文件夹外。详见[跟踪与恢复](tracking.md)。

## 从源码运行

准备 [Python 3.10 或以上](https://www.python.org/downloads/windows/)、[uv](https://docs.astral.sh/uv/getting-started/installation/)、[Git](https://git-scm.com/install/windows) 和 [Pandoc](https://pandoc.org/installing.html)。要统计应用时长，可安装并启动 [ActivityWatch](https://github.com/ActivityWatch/activitywatch/releases/latest)。它自带窗口与键鼠空闲采集器。想区分同一浏览器里的网页时，按需安装 [浏览器扩展](https://docs.activitywatch.net/en/latest/watchers.html#browser-watchers)。

在项目目录运行以下命令。原生桌面端首次构建还需要 Node.js、pnpm、Rust、Visual Studio C++ Build Tools 与 WebView2。`build_desktop.ps1 -InstallRust` 可以在项目内安装 Rust。

```powershell
.\scripts\setup.ps1
.\scripts\build_desktop.ps1 -InstallRust
uv run paper-whip desktop
```

源码命令 `desktop` 默认不启动 ActivityWatch。如需一同启动，可用 `uv run paper-whip desktop --start-activitywatch`。从悬浮栏或托盘菜单可打开工作台。浏览器入口为 `http://127.0.0.1:8765/workspace`，基础看板在 `/`。也可用 `setup.ps1 -PaperFile 'D:\论文\稿件.docx'` 初始化配置。

新建计划时先选择是否已有大纲。已有大纲可导入 Word（`.docx`），在本机预览与调整提取出的标题，手动填写研究主题，再设置截止日及文字、图片、表格的总目标。一级章节分配三项目标和阶段日期，二级及更深标题保留为可勾选的任务。已有大纲可以用「AI 补全」建议目标，没有大纲可以填写主题、论文类型等信息生成草稿。图片、表格目标留空可由 AI 提议，填 0 表示该项无目标。生成后可自行修改各章节和目标，保存后同步到悬浮栏和日报。每份受追踪的 Word 稿件有自己的计划与快照。

## 悬浮栏与进度计算

点击悬浮栏可展开或收起，拖动同一区域可移动。拖到屏幕左侧或右侧边缘并松手时会切换为竖列，拖离后恢复横排。竖列模式下详情向屏幕内侧展开，显示今日文字、图片、表格及监督时段内的活动。小规模图片和表格目标逐项显示，目标较大时用分段条显示。底部可开启或停止监督、总结今日，或打开写作台。关闭或重启后会恢复上次位置。要回到屏幕顶部，可用托盘菜单里的「重置悬浮栏位置」。

今日和总体进度按有目标的文字、图片、表格完成比例等权计算。今日目标按剩余工作量和剩余日数折算。工作台的「进度与日报」用日历热力图显示写作记录，并用堆叠柱比较多天活动时长。

## 冲刺、提醒与本地语录

展开悬浮栏，点「25 分钟」或「300 字」开始一次冲刺。前者按时间推进，后者按冲刺开始后的净增字数推进。结束前记得保存稿件。若监督时段内有可用活动记录，结算还会显示专注占比。提前结束冲刺会保留已经写下的进度。

开启监督后，分心提醒气泡会自动收起。点「这就回去写」可立即收起。在有可识别的活动时，点「冤枉，在查资料」可将其归入工作，还可点「撤销放行」。音效默认静音，也可选择木鱼、轻铃，或打开「免打扰」。

「设置 → 云端模型 → 提醒语气」中的严厉导师、毒舌督工、温和鼓励都能在本机使用，无需 API 密钥。想自定义语录，可在「设置 → 本地语录包」导出 JSON 模板，编辑后导入。空白场景沿用内置语录。

## 周报、战报与录屏

「进度与日报」汇总最近 91 天的连续写作、净增和单日最高字数。一天内字数、图片或表格任一项净增，就算有效写作日。达成字数、连续写作或初稿目标后可查看里程碑。点「组会周报」可复制近 7 天的进展。

点「生成战报」可预览今日收工卡、91 天热力图或里程碑达成卡，并保存 PNG 或复制图片。图片在本机生成，默认不含文件名、路径、章节、窗口标题或自定义语录。主动填写项目代号后，请先核对预览再分享。

录屏前点工作台或悬浮栏的眼睛图标。隐私模式会隐藏 Paper Whip 的稿件与活动明细，保留进度。Word、WPS、其他应用和系统通知仍可能显示隐私信息。此开关不改变快照、采集或云端分享设置。

## 命令行

可用 `uv run paper-whip snapshot` 立即扫描，或用 `uv run paper-whip report --no-ai` 生成本地日报。`report --date 2027-01-15` 可补某天，`stats --date 2027-01-15` 可查同一天的统计。`check-aw` 会显示当前可用的窗口、AFK 和浏览器采集。`watch` 在终端开启监督，`web` 单独运行只读看板，`desktop-backend` 同时运行后台服务和浏览器规划台。指定其他配置文件时，把 `--config 路径` 放在子命令前。

## 可选的云端复盘与隐私

新配置默认使用 `metadata_only`。升级时保留旧配置中明确写入的 `diff`。请先阅读[隐私说明](../PRIVACY.md)，核对分享范围。要启用模型，请在写作台的设置页或 `config.yaml` 同目录的 `.env` 填写 `LLM_API_KEY`、`LLM_BASE_URL` 和 `LLM_MODEL`。基础地址和模型名取自你实际使用的 OpenAI 兼容服务。AI 规划会发送你主动输入的主题和要求，并按所选配置附加当前文档的章节统计。仅元数据模式用章节编号代替标题。密钥缺失、网络不可用或服务出错时，日报与提醒继续使用本地模板，计划仍可手动编辑。

| 配置 | 复盘与提醒可能发送的资料 |
| --- | --- |
| `privacy_mode: diff` | 字数与活动汇总、变化章节标题、首尾差异的增删行摘录。默认摘录上限 6,000 字符。 |
| `privacy_mode: metadata_only` | 字数与活动汇总、匿名章节编号和图表计数。 |
| `share_activity_titles: true` | 另外允许发送待确认活动的窗口标题，用于日报纠偏与提醒。默认关闭。 |

`redact_keywords` 和 `redact_patterns` 在发送前应用统一替换。原始 `.docx` 与完整时间线保留在本机。窗口标题可能包含文件名和网址。`config.example.yaml` 列有可调选项。自行设置 `webhook_kind` 和 `WEBHOOK_URL` 后，日报会定时推送，`report --push` 可手动推送一次。支持飞书、企业微信、钉钉和 Server 酱的标准 Webhook。机器人开启额外签名校验时，需要提供可直接接受本项目请求的地址。`metadata_only` 下推送只包含进度计数，`diff` 下发送按配置替换关键词后的日报摘录，可能包含文件名。

「测试当前配置」只验证简短请求。生成或补全计划的请求超时至少为 90 秒，并分别显示请求超时、模型未返回内容、格式无法解析和计划校验失败。填写的内容可在重试前继续修改。

## 日常规则与数据

- 首次使用时监督关闭。手动开启后，全天应用相同的计时和提醒规则，跨过零点或重启后继续监督。关闭、休眠和关机期间的活动排除在监督统计之外。Word 字数和图表进度始终按保存记录计算。
- 「进度与日报 → 每日监督活动」默认显示全部记录。打开「隐藏离开时间」后，柱图和明细只展示其余分类，当日的「活动合计」按这些分类的实际记录相加。关闭开关即可恢复完整监督时长。工作台会在本机记住上次选择，悬浮栏和日报不受影响。
- 开启期间，Windows 悬浮栏通过本机前台窗口立即更新活动类别。悬浮栏、写作台和日报按监督时段截取 ActivityWatch 的记录。已确认的连续摸鱼满 5 分钟轻提醒，满 15 分钟升级提醒。微信和 QQ 从开始就计入所属分类，连续使用超过 5 分钟才进入提醒判定。跟踪论文的窗口连续工作满 45 分钟且没有新的 Word 快照时提醒保存。
- 新配置默认使用通用学术分类。首次引导还能选择理工科、计算机、文社科或医学模板。到「设置 → 活动分类」可以调整软件归属、分组名称、颜色和提醒角色。正在跟踪的稿件自动归入写作。单个网站或场景可用域名与标题规则覆盖软件归属，正则配置在高级设置中。
- 点击「总结今日」按点击时刻生成或更新当天的 Markdown 日报。当地时间零点，系统归档有监督记录的前一天，写入 `reports/<文档标识>/YYYY-MM-DD.md`。应用恢复后会补归档，补报范围由 `backfill_days` 控制。
- 默认按中文字符加英文单词计算等效字，排除目录、参考文献和致谢等区段。规划章按 Word 标题及匹配词统计。下级标题默认归入最近匹配的规划章。日均字数目标按剩余量与截止日动态折算。
- 每份总稿或论文文件夹的历史在 `.paper-whip/documents/<文档标识>/git_history`，其中 `source/` 保留原始文件。同级的 `tracker.sqlite3` 保存快照备注。旧版目录快照仍位于 `.paper-whip/git_history`。本机快照无法抵御磁盘损坏，请另做备份。

## 更新与反馈

在「设置 → 更新与反馈」点「检查更新」，程序向 GitHub Releases 查询最新正式版本。默认手动检查。勾选自动检查后，程序每天最多自动查询一次，下载与安装由你决定。点「问题反馈与建议」可进入 GitHub Issues，请先从截图或日志中去掉论文、路径和密钥等私人信息。

## 无窗口启动和登录自启

双击 `scripts/start_tray.vbs` 会启动 ActivityWatch 和 Paper Whip，已运行的服务会直接复用。Paper Whip 会查找项目中的便携版 ActivityWatch 和 Windows 常见安装目录。运行日志位于 `.paper-whip/paper-whip.log`。

在工作台的「设置 → 启动」勾选「开机自启动」，两项服务会随当前 Windows 账户登录启动。取消勾选可关闭登录自启。命令行可用 `.\scripts\register_autostart.ps1` 管理同一个计划任务。

## 开发验证

```powershell
uv sync --locked
uv run pytest -q
.\scripts\build_desktop.ps1 -Test
.\scripts\dev.ps1
```

桌面窗体的初始定位参考 Fuyu，`desktop/src-tauri` 保留来源和 AGPL-3.0 许可证。工作台参考 Zettlr 的大纲导航，活动规则参考 LeechBlock 的普通名单与高级选项，移动悬浮栏参考 Rainmeter 的位置记忆。 [Fuyu](https://github.com/TixXin/Fuyu) · [Zettlr](https://docs.zettlr.com/en/sidebar/) · [LeechBlock](https://www.proginosko.com/leechblock/documentation/) · [Rainmeter](https://docs.rainmeter.net/manual/arranging-skins/)
