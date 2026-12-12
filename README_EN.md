<div align="center">
  <img src="desktop/public/paper-whip.svg" width="68" alt="">
  <h1>Paper Whip · 论文小皮鞭</h1>
  <p>Track your Word thesis as you save. Figures and tables count, too.</p>
  <p><a href="README.md">中文</a> · <a href="https://github.com/Lilililiyyy/paper-whip/releases/tag/v0.2.0">Download v0.2.0 for Windows x64</a> · Word .docx · Chinese interface · AGPL-3.0-only</p>
</div>

![Example progress on a fictional thesis](docs/images/demo.gif)

Paper Whip compares saved versions of one Word manuscript at a time. A floating panel shows today's target, the overall target and days left. A separate workspace turns Word headings into chapters and tasks. The calendar covers 91 days and the local daily report is Markdown.

## Try it with a sample

1. Download the [MSI installer](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.2.0/Paper-Whip-0.2.0-windows-x64.msi) or [Windows ZIP](https://github.com/Lilililiyyy/paper-whip/releases/download/v0.2.0/Paper-Whip-0.2.0-windows-x64.zip). This preview is unsigned. Check the SHA-256 on the [release page](https://github.com/Lilililiyyy/paper-whip/releases/tag/v0.2.0) before installation. For the ZIP, extract the entire folder and run `PaperWhip.exe`. Git, Pandoc and Microsoft Edge WebView2 are required. Use the included `Install-Dependencies.cmd` to review missing prerequisites individually. For a source checkout, see the [build instructions](docs/guide.md).
2. Save a copy of the [fictional manuscript](docs/example/paper-whip-demo.docx). Under **设置 → 跟踪稿件**, select it and click **保存设置**. The first snapshot is the baseline.
3. Edit the file in Word, save it, wait about four seconds and expand the panel. To track percentages, set targets and a deadline in **写作台**. Click **总结今日** for a daily report.

For a 300-word, one-figure, one-table day, adding 120 words, a figure and a table gives (40% + 100% + 100%) / 3 = **80%**. Each active metric is capped at 100%. The word count combines Chinese characters and English words and can differ from Word's count.

## Data on your computer

The packaged app keeps original Word snapshots, settings and reports in `%LOCALAPPDATA%\PaperWhip`. Turning off activity supervision does not stop snapshots. ActivityWatch is a separate optional application with its own storage and lifetime.

No AI key is required. With a model configured, new profiles default to manuscript statistics. AI planning sends the text you enter. Existing profiles that explicitly selected `diff` may send manuscript excerpts. Window-title sharing and webhook delivery have separate settings. Read the [privacy guide](PRIVACY.md) before enabling integrations.

[Windows guide](docs/windows.md) · [Contributing](CONTRIBUTING.md) · [Third-party notices](THIRD_PARTY.md) · [License](LICENSE)
