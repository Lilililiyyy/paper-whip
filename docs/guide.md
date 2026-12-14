# 论文小皮鞭（Paper Whip）使用与开发指南

Paper Whip 在 Windows 后台追踪一份 Word 论文，记录文字、图片、表格进度和 ActivityWatch 时长，并生成每日 Markdown 复盘。桌面悬浮栏收起时显示红绿呼吸灯、当前活动、今日和总体两个进度圈，以及红色截止日倒计时。

## 从源码运行

准备 [Python 3.10 或以上](https://www.python.org/downloads/windows/)、[uv](https://docs.astral.sh/uv/getting-started/installation/)、[Git](https://git-scm.com/install/windows) 和 [Pandoc](https://pandoc.org/installing.html)。要统计应用时长，可安装并启动 [ActivityWatch](https://github.com/ActivityWatch/activitywatch/releases/latest)。它自带窗口与键鼠空闲采集器。想区分同一浏览器里的网页时，按需安装 [浏览器扩展](https://docs.activitywatch.net/en/latest/watchers.html#browser-watchers)。

在项目目录运行以下命令。原生桌面端首次构建还需要 Node.js、pnpm、Rust、Visual Studio C++ Build Tools 与 WebView2。`build_desktop.ps1 -InstallRust` 可以在项目内安装 Rust。

```powershell
.\scripts\setup.ps1
.\scripts\build_desktop.ps1 -InstallRust
uv run paper-whip desktop
```

在工作台的设置页用系统文件选择器选定 `.docx`。首次快照建立该稿件的基线。之后保存 Word 并等待默认的 4 秒防抖，桌面悬浮栏和看板会刷新。从悬浮栏的展开面板或托盘菜单可打开工作台。浏览器入口为 `http://127.0.0.1:8765/workspace`，基础看板在 `/`。原始活动时间线可从看板跳转到 ActivityWatch。也可用 `setup.ps1 -PaperFile 'D:\论文\稿件.docx'` 初始化配置。

新建计划时先选择是否已有大纲。已有大纲可导入 Word（`.docx`），在本机预览与调整提取出的标题，手动填写研究主题，再设置截止日及文字、图片、表格的总目标。一级章节分配三项目标和阶段日期，二级及更深标题保留为可勾选的任务。已有大纲可以用「AI 补全」建议目标，没有大纲可以填写主题、论文类型等信息生成草稿。图片、表格目标留空可由 AI 提议，填 0 表示该项无目标。生成后可自行修改各章节和目标，保存后同步到悬浮栏和日报。每份受追踪的 Word 稿件有自己的计划与快照。

## 悬浮栏与进度计算

点击悬浮栏可展开或收起，拖动同一区域可移动。拖到屏幕左侧或右侧边缘并松手时会切换为竖列，拖离后恢复横排。竖列模式下详情向屏幕内侧展开，显示今日文字、图片、表格及监督时段内的活动。小规模图片和表格目标逐项显示，目标较大时用分段条显示。底部可开启或停止监督、总结今日，或打开写作台。关闭或重启后会恢复上次位置。要回到屏幕顶部，可用托盘菜单里的「重置悬浮栏位置」。

今日和总体进度按有目标的文字、图片、表格完成比例等权计算。今日目标按剩余工作量和剩余日数折算。工作台的「进度与日报」用日历热力图显示写作记录，并用堆叠柱比较多天活动时长。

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
- 在设置的「活动分类」中，可以把最近使用的软件直接分到写作、办公、传动设计、AI与编程、浏览器或摸鱼，也可以调整分组名称、颜色和提醒角色。单个网站或场景可用域名与标题规则覆盖软件归属，正则配置在高级设置中。写作台、悬浮栏和新生成的日报使用同一套分类。
- 点击「总结今日」按点击时刻生成或更新当天的 Markdown 日报。当地时间零点，系统归档有监督记录的前一天，写入 `reports/<文档标识>/YYYY-MM-DD.md`。应用恢复后会补归档，补报范围由 `backfill_days` 控制。
- 默认按中文字符加英文单词计算等效字，排除目录、参考文献和致谢等区段。规划章按 Word 标题及匹配词统计。下级标题默认归入最近匹配的规划章。日均字数目标按剩余量与截止日动态折算。
- 单文件快照在 `.paper-whip/documents/<文档标识>/git_history`，其中 `source/` 保留 Word 原始文件。可用 `git --git-dir <该仓路径> log --oneline` 选版本，再用 `git --git-dir <该仓路径> archive --format=zip --output=restored.zip HEAD source` 导出。旧版整目录的 Git 快照仍在 `.paper-whip/git_history`，单文件从首次选定的稿件重新建立基线。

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
