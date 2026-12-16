<div align="center">
  <img src="desktop/public/paper-whip.svg" width="68" alt="">
  <h1>Paper Whip 论文小皮鞭</h1>
  <p>Track your thesis as you save it in Word or WPS. Figures and tables count, too.</p>
  <p><a href="README.md">中文</a> · <a href="https://github.com/Lilililiyyy/paper-whip/releases">Windows x64 releases</a> · .docx · Chinese interface · AGPL-3.0-only</p>
</div>

![Example progress on a fictional thesis](docs/images/demo.gif)

Paper Whip compares saved versions of a single manuscript or a folder of chapters. A floating panel shows today's target, the overall target and the time left. The workspace turns document headings into chapters and tasks.

**Windows x64 v0.4.0** · [MSI installer](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.0/Paper-Whip-0.4.0-windows-x64.msi) · [Portable ZIP](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.4.0/Paper-Whip-0.4.0-windows-x64.zip) · [Release notes and checksums](https://github.com/Lilililiyyy/paper-whip/releases/tag/v0.4.0)

## Try it with a sample

1. Choose an MSI or ZIP from [GitHub Releases](https://github.com/Lilililiyyy/paper-whip/releases). The packages are unsigned, so check the published SHA-256 before installation. For a ZIP, extract the whole folder and run `PaperWhip.exe`. The v0.4.0 package bundles MinGit, Pandoc and ActivityWatch. Install Microsoft Edge WebView2 if prompted. For a source checkout, see the [build instructions](docs/guide.md).
2. In the [first-run wizard](docs/onboarding.md), click **用示例稿试玩** to create a copy of the [sample](docs/example/paper-whip-demo.docx) in your Documents folder. Choose an academic discipline, target, deadline and reminder style. The first snapshot is your baseline.
3. Click **打开样稿**, edit the copy in Word or WPS and save it. After a few seconds, expand the floating panel. Click **总结今日** for a daily report.

**ActivityWatch may start recording when the packaged app opens**, even when Paper Whip supervision is off. It can store application names, window titles and idle time locally. Read [Data on your computer](#data-on-your-computer) before starting the app.

For a 300-word, one-figure, one-table day, adding 120 words, a figure and a table gives (40% + 100% + 100%) / 3 = **80%**. Each active metric is capped at 100%. The word count combines Chinese characters and English words and can differ from Word's count.

## Desktop workspace

In **写作台**, select a chapter to see its targets, next task and checklist. In **设置**, use the section menu to jump to activity categories, model configuration or privacy preferences. The save button stays visible as you scroll.

- For separate chapters, select **设置 → 跟踪稿件 → 论文文件夹**. Keep backups and the combined manuscript outside this folder, or exclude their subfolders by name.
- After using Save As, check the suggested filename and click **续接新稿**. You can also select the new file in settings and opt to continue the same plan and history.
- To restore a previous draft, open **进度与日报 → 历史版本**. Choose a snapshot and a chapter, then click **另存副本** and select a new file outside the tracked folder. Existing files are never overwritten. See the [tracking guide](docs/tracking.md).

In **进度与日报**, the 91-day writing calendar sits beside 14 days of supervised activity. Turn on **隐藏离开时间** to exclude time away from the chart, daily breakdown and activity total. The panel initially shows all categories and remembers your choice locally. The original records, floating panel and daily reports stay unchanged.

![Writing history and supervised activity for a fictional thesis](docs/images/workspace.png)

## Sprints, reminders and sharing

Start a 25-minute or 300-word sprint from the floating panel. Save your changes before time runs out. The result shows net word growth and, when available, the share of observed time spent writing or working. If a reminder mistakes research for a distraction, click **冤枉，在查资料** to classify that activity as work. Sound is off by default. **免打扰** silences reminders.

The three reminder styles work offline. Under **设置 → 本地语录包**, export a JSON template to customize phrases or restore the built-in ones.

Open **进度与日报** to view writing streaks and milestones. **组会周报** summarizes the last seven days. **生成战报** lets you save or copy a PNG of today's progress, the 91-day calendar or a milestone. Images are generated locally and omit filenames, headings and window titles by default. Review any custom alias before sharing.

For screen recording, click the eye icon to hide manuscript and activity details in Paper Whip. This does not mask other windows, disable data collection or change sharing preferences.

## Daily reports and AI review

Click **总结今日** to compare saved drafts and see changes in each chapter. Local reports work without a key. If the model is missing, the request fails or the reply contains no usable feedback, the report uses local rules for feedback and tomorrow’s first step. The footer reads **本地规则复盘**.

For an AI summary, open **设置 → 配置 AI** and enter the API URL, model name and your own API key for an OpenAI-compatible service. Click **测试当前配置** to test the connection, then **保存设置** to save. Click **总结今日** again. The footer **云端辅助复盘** indicates that the model contributed to the report.

## Data on your computer

The packaged app keeps original document snapshots, settings, notes and reports in `%LOCALAPPDATA%\PaperWhip`. Turning off supervision leaves document snapshots and ActivityWatch running. Exit Paper Whip from the system tray to stop a bundled collector that this session launched. A separate installation or an instance that was already running must be stopped through its own tray menu.

For AI review, new profiles share progress figures, numbered chapter changes and activity summaries by default. Selecting **允许发送论文摘录** allows chapter titles and excerpts of added or deleted text to be sent. Existing profiles keep an explicit `diff` setting. AI planning sends the text you enter. Window-title sharing and webhook delivery have separate settings. Read the [privacy guide](PRIVACY.md) before enabling integrations.

## Updates and feedback

Select **设置 → 更新与反馈 → 检查更新** to check GitHub Releases for a newer stable version. Checks are manual by default. You can opt into one automatic check per day. Downloads and installation remain manual. **问题反馈与建议** opens GitHub Issues. Remove private information from screenshots and logs before posting.

[Windows guide](docs/windows.md) · [Contributing](CONTRIBUTING.md) · [Third-party notices](THIRD_PARTY.md) · [License](LICENSE)
