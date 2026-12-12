# 参与 Paper Whip

## 报告问题

优先用[示例稿](docs/sample.md)复现问题。请注明 Windows 版本、软件版本、使用 MSI 还是 ZIP、操作步骤和预期结果。截图前隐去身份、文件路径、标题、网址和聊天内容。请勿提交个人论文、配置、原始日报或快照。

## 本地验证

先按[开发指南](docs/guide.md)准备工具。在项目根目录运行以下命令。

```powershell
uv sync --locked
uv run pytest -q
.\scripts\build_desktop.ps1 -Test
```

测试请使用临时目录和虚构数据。界面改动可以附前后对比图。修改数据采集、持久化或外发范围时，请同步更新 PRIVACY.md 及对应测试。

构建 Windows 版时，先跑 [ZIP 自检](docs/windows.md)，再[生成 MSI](docs/msi.md)。项目代码采用 [AGPL-3.0-only](LICENSE)，新增第三方资源请保留来源及适用的许可文件。
