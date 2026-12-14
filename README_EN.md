<div align="center">
  <img src="desktop/public/paper-whip.svg" width="68" alt="">
  <h1>Paper Whip 论文小皮鞭</h1>
  <p>Track your Word thesis as you save. Figures and tables count, too.</p>
  <p><a href="README.md">中文</a> · <a href="https://github.com/Lilililiyyy/paper-whip/releases/tag/v0.2.2">Download v0.2.2 for Windows x64</a> · Word .docx · Chinese interface · AGPL-3.0-only</p>
</div>

![Example progress on a fictional thesis](docs/images/demo.gif)

Paper Whip compares saved versions of one Word manuscript at a time. A floating panel shows today's target, the overall target and days left. A separate workspace turns Word headings into chapters and tasks. The calendar covers 91 days and the local daily report is Markdown.

## Try it with a sample

1. Download the [MSI installer](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.2.2/Paper-Whip-0.2.2-windows-x64.msi) or [Windows ZIP](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.2.2/Paper-Whip-0.2.2-windows-x64.zip). The Windows packages are unsigned. Check the SHA-256 on the [release page](https://github.com/Lilililiyyy/paper-whip/releases/tag/v0.2.2) before installation. For the ZIP, extract the entire folder and run `PaperWhip.exe`. Git, Pandoc and Microsoft Edge WebView2 are required. Use the included `Install-Dependencies.cmd` to review missing prerequisites individually. For a source checkout, see the [build instructions](docs/guide.md).
2. Save a copy of the [fictional manuscript](docs/example/paper-whip-demo.docx). Under **设置 → 跟踪稿件**, select it and click **保存设置**. The first snapshot is the baseline.
3. Edit the file in Word, save it, wait a few seconds and expand the panel. To track percentages, set targets and a deadline in **写作台**. Click **总结今日** for a daily report.

For a 300-word, one-figure, one-table day, adding 120 words, a figure and a table gives (40% + 100% + 100%) / 3 = **80%**. Each active metric is capped at 100%. The word count combines Chinese characters and English words and can differ from Word's count.

## Desktop workspace

In **写作台**, select a chapter to see its targets, next task and checklist. In **设置**, use the section menu to jump to activity categories, model configuration or privacy preferences. The save button stays visible as you scroll.

In **进度与日报**, the 91-day writing calendar sits beside 14 days of supervised activity. Turn on **隐藏离开时间** to exclude time away from the chart, daily breakdown and activity total. The panel initially shows all categories and remembers your choice locally. The original records, floating panel and daily reports stay unchanged.

![Writing history and supervised activity for a fictional thesis](docs/images/workspace.png)

## Daily reports and AI review

Click **总结今日** to compare saved drafts and see changes in each chapter. Local reports work without a key. If the model is missing, the request fails or the reply contains no usable feedback, the report uses local rules for feedback and tomorrow’s first step. The footer reads **本地规则复盘**.

For an AI summary, open **设置 → 配置 AI** and enter the API URL, model name and your own API key for an OpenAI-compatible service. Click **测试当前配置** to test the connection, then **保存设置** to save. Click **总结今日** again. The footer **云端辅助复盘** indicates that the model contributed to the report.

## Data on your computer

The packaged app keeps original Word snapshots, settings and reports in `%LOCALAPPDATA%\PaperWhip`. Turning off activity supervision does not stop snapshots. ActivityWatch is a separate optional application with its own storage and lifetime.

For AI review, new profiles share progress figures, numbered chapter changes and activity summaries by default. Selecting **允许发送论文摘录** allows chapter titles and excerpts of added or deleted text to be sent. Existing profiles keep an explicit `diff` setting. AI planning sends the text you enter. Window-title sharing and webhook delivery have separate settings. Read the [privacy guide](PRIVACY.md) before enabling integrations.

[Windows guide](docs/windows.md) · [Contributing](CONTRIBUTING.md) · [Third-party notices](THIRD_PARTY.md) · [License](LICENSE)
