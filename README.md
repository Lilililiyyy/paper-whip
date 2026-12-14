<div align="center">
  <img src="desktop/public/paper-whip.svg" width="76" height="76" alt="">
  <h1>Paper Whip 论文小皮鞭</h1>
  <p><strong>给 Word 论文装一个桌面进度条。写了多少字、添了几张图、还差几个表，保存后就能看到。</strong></p>
  <p>Windows x64　·　Word .docx　·　本地日报与可选 AI 复盘　·　AGPL-3.0-only</p>
  <p><strong><a href="https://github.com/Lilililiyyy/paper-whip/releases/tag/v0.2.2">下载 Windows 正式版 v0.2.2</a></strong>　 /　 <a href="docs/sample.md">跟着样稿试一次</a>　 /　 <a href="PRIVACY.md">数据与隐私</a>　 /　 <a href="docs/guide.md">源码运行</a>　 /　 <a href="README_EN.md">English</a></p>
</div>

![用虚构数据演示一次 Word 保存。新增 120 字、1 张图和 1 个表格后，今日进度从 0% 变为 80%。](docs/images/demo.gif)

## 今天只写了 120 字，进度怎么有 80%？

假设今天的目标是 300 字、1 张图、1 个表格。补上 120 字的分析，插入一张图和一个表，按下 `Ctrl + S`。文字目标完成 40%，图和表各完成 100%，三项平均正好是 **80%**。

悬浮栏里的绿圈表示今日进度，蓝圈表示总体进度。设了目标的项目才参与计算，每项最多计 100%。它衡量的是数量目标，删掉冗余内容同样可能让论文更好。

## 第一次使用

1. **选择 Windows 版本。** 下载 [MSI 安装包](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.2.2/Paper-Whip-0.2.2-windows-x64.msi)，按[安装说明](docs/msi.md)操作。也可下载 [ZIP 解压版](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.2.2/Paper-Whip-0.2.2-windows-x64.zip)，[完整解压](docs/windows.md)后运行 `PaperWhip.exe`。本版安装包未签名，请先核对[发布页](https://github.com/Lilililiyyy/paper-whip/releases/tag/v0.2.2)上的 SHA-256。两种版本都需要 Git、Pandoc 和 WebView2，缺少时可用随包提供的 `Install-Dependencies.cmd` 逐项安装。
2. **选一份稿件。** 将随包附带的 [Word 样稿](docs/example/paper-whip-demo.docx)另存为副本。在「设置 → 跟踪稿件」选择副本并保存设置。第一次快照只记录起点。等设置页显示最近快照时间，再开始修改。
3. **在 Word 里改几行并保存。** 等几秒，再点开悬浮栏。想看完整的进度圈，可在「写作台」导入大纲，填写主题、截止日期和各项目标。[照着样稿复现 80%](docs/sample.md)。
4. **收工前点「总结今日」。** 在「进度与日报」查看本地 Markdown 日报、章节进度和最近 91 天的写作记录。

## 日报怎么用 AI 总结？

**本地日报无需密钥。** 「总结今日」会对比保存过的稿件，列出各章节的字数和图表变化。未配置模型、调用失败或模型没有返回可用内容时，程序用本地规则生成点评和明天的第一步，日报末尾标注「本地规则复盘」。

**AI 复盘需要自己的 API 密钥。** 点「设置 → 配置 AI」，填写 OpenAI 兼容服务的 API 地址、模型名称和密钥，点「测试当前配置」，成功后点「保存设置」。再点一次「总结今日」，模型可补充今日产出、导师点评和明天的具体行动。日报末尾显示「云端辅助复盘」就表示本次用到了模型。

新配置默认让模型根据进度数字、以编号代替标题的章节变化和活动汇总来复盘。若想让它分析实际改写的句段，请先阅读[隐私说明](PRIVACY.md)，再到「设置 → 隐私设置」选择「允许发送论文摘录」。这也可能发送你删掉的段落。

> [!IMPORTANT]
> 稿件的历史快照包含原始 Word 文件。关闭活动监督后，保存稿件仍会生成快照。已明确设置 `diff` 的旧配置沿用原值。启用模型、窗口标题分享或消息推送前，请先看[哪些资料可能发给第三方](PRIVACY.md)。

## 从目录到交稿

**写作台**从 Word 标题提取大纲。给每章设好截止日和文字、图片、表格目标后，选中章节就能看到本章进度和下一项任务。小节可逐项勾选，每日目标按剩余工作量和天数调整。

![写作台中的章节、任务及阶段目标，使用虚构论文演示](docs/images/plan.png)

**进度与日报**并排展示 91 天写作热力图和 14 天监督活动柱图。点击热力图中的一天，可查看当日的文字和图表净变化。字数默认统计汉字和英文单词，排除目录、参考文献和致谢等区段。

![虚构的公园可达性论文，展示写作热力图和监督时段的活动统计](docs/images/workspace.png)

**每日监督活动**默认显示全部记录。打开「隐藏离开时间」后，柱图和当日明细会同步更新，活动合计只包含其余分类的时长。工作台会在本机记住上次选择。开关只影响此面板，原始记录、悬浮栏和日报不变。

**设置**页可通过左侧导航跳转到「活动分类」「云端模型」或「隐私设置」，滚动时仍能看到「保存设置」。活动监督默认关闭，需单独配置 [ActivityWatch](https://activitywatch.net/downloads/) 才能汇总应用时长。它和 AI 规划、云端复盘、日报推送都可以跳过。

## 更多用法

- [详细指南](docs/guide.md)涵盖源码运行、统计口径、历史版本恢复、命令行和开机自启。
- [常见问题](docs/faq.md)说明进度不刷新、字数差异、活动采集和数据备份。
- [提交反馈与参与开发](CONTRIBUTING.md)前请移除真实论文、路径、配置和密钥。
- [版本记录](CHANGELOG.md) · [项目许可](LICENSE) · [第三方来源与许可](THIRD_PARTY.md)
