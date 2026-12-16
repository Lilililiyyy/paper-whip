# Paper Whip 的来源与许可

项目自身代码使用 [GNU Affero General Public License v3.0 only](LICENSE)。下列第三方内容保留原作者的署名和许可。分发包中的原生桌面端与 Python 后端共同提供界面和本地服务。

| 使用位置 | 来源 | 保留的许可或说明 |
| --- | --- | --- |
| Windows 悬浮栏定位 | [Fuyu](https://github.com/TixXin/Fuyu/tree/0573f7a4a428b31e4520bf5ab813505d0f8397ec) 的物理像素居中、工作区偏移和显示器坐标逻辑 | [改编说明](desktop/src-tauri/THIRD_PARTY.md)与 [AGPL-3.0](desktop/src-tauri/LICENSE) |
| 写作台与悬浮栏界面 | React、React DOM、scheduler | MIT，Windows 包中的 `licenses/frontend/` 分别保留三份许可文本 |
| 桌面界面图标 | Lucide 0.511.0，部分源自 Feather | [Lucide](desktop/public/licenses/LUCIDE.md) 和 [Feather](desktop/public/licenses/FEATHER.md) |
| 基础看板的图表 | Chart.js 和 @kurkle/color | [Chart.js](src/paper_whip/static/Chart.js-LICENSE.md) 和 [@kurkle/color](src/paper_whip/static/kurkle-color-LICENSE.md) |

源码中的 `uv.lock`、`desktop/pnpm-lock.yaml` 和 `desktop/src-tauri/Cargo.lock` 记录依赖版本。Windows 包将 Python 及所附依赖的许可文本放在 `licenses/` 下，前端图标声明在 `desktop/dist/licenses/`，基础看板的声明在 `_internal/paper_whip/static/`。

打包脚本会将本机 Cargo 缓存中与锁文件校验值一致的 Rust 包的许可文本、版权和声明汇总到 `licenses/Rust.txt`。部分包只在 Cargo.toml 中标注许可，汇总文件会列出该标注。缓存可能包含构建工具和其他平台的依赖。如无匹配缓存，脚本会跳过这份汇总。

## Windows 包中的独立工具

Windows MSI 和 ZIP 包含以下上游工具，各自作为独立进程运行。发行包内的 `licenses/vendor/SHA256SUMS.txt` 记录下载地址和 SHA-256。打包脚本保留原始 ZIP 中附带的许可和声明，并将各项目的许可正文另存到 `licenses/vendor/`。

| 工具与上游发行版 | 用途 | 源码与随包许可 |
| --- | --- | --- |
| [MinGit 2.56.1.2 x64](https://github.com/git-for-windows/git/releases/tag/v2.56.1.windows.2) | 保存本地历史快照 | [Git for Windows 源码](https://github.com/git-for-windows/git/tree/v2.56.1.windows.2) · [GPL-2.0-only](https://github.com/git-for-windows/git/blob/v2.56.1.windows.2/COPYING) · `git-COPYING.txt` |
| [Pandoc 3.14 x64](https://github.com/jgm/pandoc/releases/tag/3.14) | 从 DOCX 提取文本 | [Pandoc 源码](https://github.com/jgm/pandoc/tree/3.14) · [GPL-2.0-or-later](https://github.com/jgm/pandoc/blob/3.14/COPYING.md) · `pandoc-COPYING.md` · 例外见 `vendor/pandoc/COPYRIGHT.txt` |
| [ActivityWatch 0.14.3 x64](https://github.com/ActivityWatch/activitywatch/releases/tag/v0.14.3) | 本地活动及空闲时间采集 | [ActivityWatch 源码与子模块](https://github.com/ActivityWatch/activitywatch/tree/v0.14.3) · [MPL-2.0](https://github.com/ActivityWatch/activitywatch/blob/v0.14.3/LICENSE.txt) · `activitywatch-LICENSE.txt` |

工具中包含的其他依赖遵循各自的许可。[v0.4.0 发布页](https://github.com/Lilililiyyy/paper-whip/releases/tag/v0.4.0)单独提供这三个项目的源码归档和构建说明。上游二进制包的原始地址和校验值见 [windows_vendor.py](scripts/windows_vendor.py)。Microsoft Edge WebView2 Runtime 由系统提供或由用户从微软安装，安装包不附带该组件。

交互设计参考了 [Zettlr 的大纲导航](https://docs.zettlr.com/en/sidebar/)、[LeechBlock 的分类选项](https://www.proginosko.com/leechblock/documentation/) 和 [Rainmeter 的窗口位置记忆](https://docs.rainmeter.net/manual/arranging-skins/)。
