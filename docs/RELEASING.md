# 发布与 PyPI 配置

本文说明 segreport 的版本发布步骤，以及维护者一次性的 PyPI 可信发布（Trusted Publishing）配置。可信发布使用 GitHub Actions 的 OIDC 身份，不需要在仓库、GitHub Secrets 或 PyPI 账号中创建长期 token。

## 当前状态

当前版本：**v0.3.3（2026-12-26 已发布；PyPI 登记上传时间为 2026-12-25T17:07:53Z/17:07:55Z）**。这是真实 Microsoft Word 2021 复查暴露的 DOCX 分页修复，加上跨平台 CI/供应链加固、展示与反馈准备；不改指标定义、数值、HTML/CSV/JSON、PDF 排版或输入契约，也不增加依赖。

### v0.3.3（2026-12-26 已发布）

- **范围与两类运行期变化**：小结表整块保留并与其后说明绑定；对比报告最后一个横排表后的说明留在横排节。另有一个 Windows 字体定位回退：DengXian 不存在时，PDF 自动检测也识别安装在 Windows 字体目录的 DroidSansFallbackFull.ttf，以 DejaVu 补足它缺少的拉丁字母、数字和符号；已能解析先前字体的环境行为不变。真实 Word 证据、分两阶段先红后绿的 5+3 项失败，见 CHANGELOG 与 REAL_WORLD_TRIAL。
- **最终提交与 CI**：发布提交为 `994b22cba7155a7131bbf4b58d50bcd72e9b070f`（tree `7e7308e9f08a38172fd27bf507c523df639c558d`），附注标签 `v0.3.3` 的 tag 对象为 `fe018b6d5a83d97e64f88e479a3cd79e5882f89a`，解引用为该提交。最终提交在分支 run [51818670918](https://github.com/Archon033/segreport/actions/runs/51818670918)、main run [51819117502](https://github.com/Archon033/segreport/actions/runs/51819117502)、tag run [51819162296](https://github.com/Archon033/segreport/actions/runs/51819162296) 全部 success；main 由 API 快进，tag 由 Git Data API 创建。最终 run 六个 test job 均实测 **266 passed**：Ubuntu 3.10/3.11/3.12/3.13、Windows 3.12、macOS 3.12；Build and check distributions 与 Install built wheel and smoke-test native exports 均 success，冒烟退出 0 并实际生成 EN 报告与 ZH 对比的 DOCX/PDF（打印 SMOKE_OK installed 0.3.3，pydicom 3.0.2、python-docx 1.2.0、reportlab 5.2.0 均从临时 venv 导入）。
- **失败与修复（未跳过平台）**：首跑 51817072078 在启动 job 前失败，actionlint 定位为 job 级 env 使用 runner.temp 不允许，移入步骤级后修复；第二跑 51818066819 的四个 Ubuntu job 成功，Windows 因把仅 CJK 的 Droid 放到 Deng.ttf 被测试识别为“全字符集显式字体”而失败，macOS 因已有全字符集 Arial Unicode、DejaVu 不必出现而失败。最终改为 Windows 专用 DroidSansFallbackFull.ttf 候选路径并修正 macOS 测试断言，保留全部字符覆盖/嵌入检查；目标文件 60 项在本地通过后重跑 CI 全绿。
- **手动可信发布**：先派发 target=testpypi 的 [51819173590](https://github.com/Archon033/segreport/actions/runs/51819173590)（2026-12-25T17:05:50Z；Build distributions 与 Publish to TestPyPI success，正式 PyPI skipped），再派发 target=pypi 的 [51819337227](https://github.com/Archon033/segreport/actions/runs/51819337227)（17:07:09Z；Build distributions 与 Publish to PyPI success，TestPyPI skipped）。两者 headSha 均为 994b22c，tag v0.3.3；没有长期 PyPI token 或 GitHub Secret 密码。
- **索引产物（从各索引 0.3.3 版本 JSON 核对大小、SHA-256、上传时间；正式 PyPI 的 wheel 与 sdist 两文件已实际取回并校验 SHA-256）**：
  - TestPyPI：wheel **96,601 字节**，SHA-256 `afe75e691540f08d45b6d28059d671aa18d27f46fc55b21816f3974cb7e9b7fb`，上传 17:06:40.155835Z；sdist **1,785,725 字节**，SHA-256 `5ee329848499828409348a75c7ad2c777df8ca6a9673dbdad6d46dbc10c35fec`，上传 17:06:42.010335Z。
  - 正式 PyPI：wheel **96,601 字节**，SHA-256 `efbf1d3dd9298f32ff30be4656d84bf745d07f902c5c2fcbe249511482591088`，上传 17:07:53.907441Z；sdist **1,785,757 字节**，SHA-256 `7d5a869432f7e99be5bea6fc96ad828541b3ba9be0dcd47d253f87c26b169f8d`，上传 17:07:55.114644Z。
  - 两索引版本 JSON 为 HTTP 200，version=0.3.3，requires_python>=3.10，classifiers 9，project URLs 为 Homepage/Source/Issues/Changelog/Releases。0.3.2/0.3.1/0.3.0/0.2.2 历史版本保留。上传后立即取通用 `/pypi/segreport/json` 时 latest 仍是缓存的 0.3.2；版本专用 JSON 与文件已可用，不据此宣称通用端点已刷新。
- **GitHub Release**：[v0.3.3](https://github.com/Archon033/segreport/releases/tag/v0.3.3)，2026-12-25T17:10:08Z 发布，非 draft、非 prerelease，说明含修复、端口与限制。附件为最终提交本地构建、twine check 两项 PASSED：wheel **96,649 字节**，SHA-256 `66bd67d747730e9f2c3fe2afd912463243eed39426a0cebff0c2c51def5be91c`；sdist **1,786,594 字节**，SHA-256 `fbea6c229300445d91a8ccccd936cde690a40c4ee81c7cdc3f37e566063516f5`。GitHub API 返回的资产大小与 sha256 digest 和本地一致；与索引产物字节可能因构建环境/归档时间不同而不等。
- **正式 PyPI 安装产物实测**：用官方索引 JSON 的 URL 从 files.pythonhosted 下载 wheel，摘要与大小核对通过；在 `F:/1/tmp/segreport_release_033/verify_final/venv` 新 venv 安装该 wheel 的 [dicom,export]（依赖经清华镜像解析；直接官方索引元数据下载过慢，未用旧缓存替代 wheel）。pip check 无损坏；导入与 dist-info 均在该 venv，segreport 0.3.3；可选导入 pydicom 3.0.2、python-docx 1.2.0、reportlab 5.2.0。CLI demo en/zh 均退出 0、各生成三份 HTML。
- **正式安装的正反例（真实公开 HCC，不是新临床验证）**：用安装版对既有公开 HCC 4 标签数据运行 EN/ZH report 与 ZH compare（A=GT，B=预测），均 `--export docx,pdf` 退出 0。EN/ZH DOCX 各 136,378/137,071 字节，5 表、12 inline shapes、3 节，页脚为 0.3.3：每份前 4 张小结表各 7 行全部 keep-with-next，其后的逐例大表不绑定；ZH compare DOCX 51,992 字节，13 表、16 inline shapes、5 节，前三张标签小结表是六行表体均 keepNext、最后一行不绑定下一张表，标签 4 的六行表体及最后一行（绑定紧随尾注）均 keepNext，尾注与前三个标签表保持分离。官方安装产物 DOCX 均可解包、无坏成员、含 word/document.xml 与 word/media；PDF 页数 EN 16、ZH 16、compare 9，均 %PDF-1.4、含 %%EOF、creator=segreport。安装版三份 JSON 对正式 v0.3.2 基线仅 generated_at 与 tool.version 两项不同，metrics.csv/summary.csv/compare.csv 四份可比文件字节完全相同。负例显式 `--labels 0,1,2,3,4` 退出 1、不创建输出目录并提示省略背景 0。
- **证据阶段说明**：Word 目检的 EN/ZH 报告是在 table keep-together 修复后重生成并重开；随后 orientation 修复未再单独重开最终 EN/ZH 报告（只重生成并做结构与安装产物回读）。最终 compare 经两项修复后由 Word 重开：9 页，标签 3/4 两张整表与说明在横排 p3，p4 直接是图库。官方 PyPI 安装产物的三份 DOCX 是程序化结构/指标验证，没有再在 Word 中逐页目检；Word 证据来自修复源码生成的真实 HCC 输出，不冒充安装 wheel 的实渲。
- **仓库保护、展示与反馈（API 回读）**：Actions enabled=true、allowed_actions=all、sha_pinning_required=true；所有 workflow uses 为 40 位提交 SHA。active ruleset 30507664 Protect main history：branch 默认分支、规则 deletion + non_fast_forward，仅 RepositoryRole admin(5) always 可应急绕过；active ruleset 30507666 Protect release tags v*：tag refs/tags/v*、规则 deletion + update，同样保留 admin 应急；无强制人工审核。仓库 description/homepage 已设置，topics 10 个，Discussions=true、Wiki=false；Announcement #1 欢迎帖邀请实际流程反馈：https://github.com/Archon033/segreport/discussions/1 。提交 usage/bug/security 私有安全报告模板与 SECURITY.md（不含患者数据）。
- **Pages 与线上演示**：GitHub Pages 从 main 的 /docs 构建，状态 built，https_enforced=true；首页与 6 个 EN/ZH 演示、4 张新截图逐个 HTTP 200。落地页还引用仓库/MIT/非器械/合成掩码说明，未上传真实影像。`.nojekyll` 保留静态 HTML；无需另起部署 Action。
- **Dependabot 处置与安全入口（发布后清整，2026-12-26）**：发布期间启用的自动版本更新配置开了两个未合并 PR，发布后均已说明原因关闭（无 auto-merge），机器人分支随即移除。#2 github-actions 组拟把 checkout 4.4.0→7.0.1 等四个 Action 跨主版本升级，CI 全绿，但为保持补丁版本线稳定保留已固定并实测的主版本；#3 python-packages 组 14 项更新在 Ubuntu Python 3.10 job 的安装阶段失败，其余 job 成功；日志显示其 `Pillow>=12.3.0` 与 `reportlab 5.2.0` 要求的 `pillow>=13.0.0` 冲突，属于提议升级的依赖解析问题，不是已发布 v0.3.3 的故障。随后从 main 移除 `.github/dependabot.yml`，停止自动版本更新 PR；所有 Action 仍固定到提交 SHA，依赖升级转人工按每个受支持 Python 版本复核。仓库设置已启用私有漏洞报告（回读 `enabled=true`），Dependabot vulnerability alerts 与 security updates 均已启用（security_and_analysis 回读 `dependabot_security_updates=enabled`；当时 alerts 列表回读为空，未据此宣称永无漏洞）；secret scanning 与 push protection 保持 enabled。此次清整只改 GitHub 配置、文档和本地临时物，未改运行时源码、依赖约束、标签或已发布产物。清整提交 `bb15a50` 的 CI run [51825818603](https://github.com/Archon033/segreport/actions/runs/51825818603) 六个测试 job（Ubuntu 3.10–3.13、Windows/macOS 3.12）与构建／安装 wheel 冒烟全部 success；其后如仅追加本记录说明，不再改运行时代码或配置。
- **未扩大/未验证**：没有新增真实临床数据、模型性能或跨中心结论；安装验证只在 Windows/Python 3.12 的隔离 venv 完成，未另对 TestPyPI wheel 新建 venv 安装（其发布成功与索引摘要已核对）；CI 的其他 OS/Python 是 GitHub runner 实测，不冒充本机运行。Word 的精确分页仍可能随版本/字体改变。历史 v0.3.2 及更早记录保留不改。

### v0.3.2（2026-12-25）


- **修复与边界**：`f0abcf3`（`fix(validation): reject DICOM in-plane drift and zero foreground labels`）在解码像素前，将每个切片层的参考原点与首层比较，并分别投影到首帧单位行、列方向。任一方向的面内残差超过既有 `POSITION_ATOL=0.001 mm` 即抛 `DataValidationError`，指出层号、投影位置与行/列偏移。旧版只检查同层原点一致与法向投影间距，会静默接受面内剪切或平移堆叠并把投影间距当成真实层距，可能低估毫米表面距离。同时报告与配对比较的显式 `labels`/`--labels` 含 0（单独或混合正标签）时在评测前退出 1；自动发现、正的显式标签和 `--ignore` 不变。合法轴位、面内旋转与斜向规则堆叠仍按原法向间距读取。详见 [`CHANGELOG.md`](../CHANGELOG.md) 与 [`DESIGN_FAQ.md`](DESIGN_FAQ.md)。
- **测试**：本地 Windows Python 3.12 套件 **265 passed in 40.47s**（254 项既有 + 11 项新增；最终计数含新增回归）。修复前红测 9 项失败：3 种漂移均未报错，报告的 `(0,1,2)` 与比较的 `(0,1,2)` 都静默成功，`report`/`compare --labels 0,1` 都返回 0。新增覆盖合法斜向规则堆叠、容差内微小舍入、轴位剪切/多段整体平移/斜向侧漂拒绝，以及配置与 CLI 的零标签拒绝。
- **发布提交与 CI**：修复提交 `f0abcf3`，发布准备提交 `9c87d6f70a422eb458cfb74322adb8171487ac37`（`release: prepare v0.3.2 correctness patch`），附注标签 `v0.3.2`（tag 对象 `2bda4efcb7a0cc2bd4bd6e631140df3d90c91c3b`）指向该发布提交。该提交的 CI 在 Python 3.11/3.12 上全部成功：main run [51809118746](https://github.com/Archon033/segreport/actions/runs/51809118746)，tag run [51809118858](https://github.com/Archon033/segreport/actions/runs/51809118858)，修复分支 run [51809104213](https://github.com/Archon033/segreport/actions/runs/51809104213)。
- **OIDC 手动发布**：仍无长期 token。先 `target=testpypi`：2026-12-25T15:46:07Z 触发 run [51809361561](https://github.com/Archon033/segreport/actions/runs/51809361561)，Build distributions 与 Publish to TestPyPI success，正式 PyPI job skipped；下载安装该 wheel 实测后，才派发 `target=pypi`：15:50:48Z 触发 run [51809936055](https://github.com/Archon033/segreport/actions/runs/51809936055)，Build distributions 与 Publish to PyPI success，TestPyPI job skipped。两者 `headSha` 均为发布提交 `9c87d6f`。
- **索引文件、大小与 SHA-256**（从各自 `/pypi/segreport/0.3.2/json` 下载实际文件核对，摘要与大小都等于索引元数据）：
  - TestPyPI：`segreport-0.3.2-py3-none-any.whl` **94,335 字节**，SHA-256 `1a06dc7df0f45adbe5b83c6385040d455b55ae80f30be60cb96afc114dc8abb7`，索引登记上传时间 `2026-12-25T15:46:55.291506Z`；`segreport-0.3.2.tar.gz` **1,691,872 字节**，SHA-256 `eb366a582fa25e4657ac92b1190fe6d321b9e7fadbfd776f585b26004bf7bbbc`，上传时间 `15:46:56.375381Z`。
  - 正式 PyPI：`segreport-0.3.2-py3-none-any.whl` **94,335 字节**，SHA-256 `d784b129cbb73edead6359fd1bd905733010310b6967a9c8813bc0f0b7a1a9d8`，上传时间 `2026-12-25T15:51:33.827191Z`；`segreport-0.3.2.tar.gz` **1,691,896 字节**，SHA-256 `9027dbcfe126d0dae8d57bb5d2b30dc794decd91789f8ac3b72bf58514b6a53f`，上传时间 `15:51:35.237436Z`。
  - 两个索引的版本 JSON 均为 HTTP 200、`version=0.3.2`、`requires_python>=3.10`、extras 为 `dicom`、`export`、`dev`；核心 Requires-Dist 仍是 numpy、scipy、nibabel、Pillow、Jinja2、matplotlib，可选依赖约束未变。`/simple/segreport/` 在两边均返回 HTTP 200 并列出 0.3.2 的 wheel、sdist 及其 provenance；首次缓存轮询时 simple 页尚未显示，随后重新请求确认。
- **GitHub Release**：[v0.3.2](https://github.com/Archon033/segreport/releases/tag/v0.3.2)，标题 `segreport v0.3.2`，`publishedAt=2026-12-25T15:55:08Z`，非 draft、非 prerelease。附件是最终发布提交的本地构建，`twine check` 两项 PASSED：wheel **94,384 字节**，SHA-256 `6dae4d1e7a592e9891731b44e87b5facc56d7e9fbeaf136d0b9cbb41d7f91ef2`，34 个成员；sdist **1,692,905 字节**，SHA-256 `8e7e8a44fb4a9590a37628a08458dbf34c563e27127722cc3ec34b63f78bd927`，95 个成员（78 文件、17 目录）。已检查两端版本为 0.3.2、归档含新的 DICOM 校验与回归测试，并保留 v0.3.1 的 PDF 修复；GitHub 返回的资产大小与摘要和本地一致。
- **隔离安装与正反例实测**：分别从 TestPyPI 与正式 PyPI 的已下载 wheel 新建独立 venv 安装 `segreport[dicom,export]` 并解析全部 extras；运行依赖这次也经清华 PyPI 镜像安装，被验证的 wheel 直接来自相应索引下载文件。两边 `pip check` 均无损坏依赖，打印的导入路径为各自 venv 的 `site-packages` 且版本为 0.3.2；实测 pydicom 3.0.2、python-docx 1.2.0、reportlab 5.2.0。
  - **TestPyPI 安装产物**：`demo --lang zh` 退出 0（三份 HTML）；真实公开 HCC 四标签报告的 `zh`、`en`（均 `--export docx,pdf`）与同对象中文 `compare`（`--export docx,pdf`）均退出 0。HCC 中英文 PDF 各 16 页、页脚显示 0.3.2；第 2 页为标签 1–3 各有标题、表、说明，第 3 页为标签 4 的标题、表、一条说明；中文对比 9 页，标签 4 与排除说明仍同页。两份 DOCX 回读各有 5 表、12 内嵌图、3 节、4 条空案例说明，正文/页脚显示 0.3.2。中英文报告与中文对比 JSON 除 `tool.version` 和 `generated_at` 外与正式 v0.3.1 基线相等。
  - **正式 PyPI 安装产物**：`demo --lang zh` 退出 0；同一真实 HCC 报告中英文与中文 `compare`（均 DOCX/PDF），以及纵隔单段、斜向 ReMIND 脑部的中文报告均退出 0。HCC 中英文 PDF 各 16 页、中文对比 9 页，结构与 v0.3.1 相同且页脚/正文显示 0.3.2（中文报告 DOCX 137,021 字节、英文 136,290 字节，回读表/图/节与说明数同上）；正式 wheel 的中文报告第 3 页已栅格化目检：标签 4 标题、六行表和空案例说明同页，无截断，页脚为 0.3.2。正式安装产物的 HCC 中英文报告、中文对比以及纵隔/斜向报告共五份 JSON，除版本与生成时间外与 v0.3.1 基线相等；几何仍为 HCC `(0.78125,0.78125,5.0)` mm、纵隔 `(0.945312,0.945312,2.5)` mm、ReMIND `(1.0,1.0,0.999987454462655)` mm，`spacing_assumed=false`、无警告。另外用旧正式 v0.3.1 与修复源码对这四种报告做了同一对照，结果同样一致。
  - **负例（合成测试夹具，不是真实资料）**：用仓库测试构造器在仓库外生成两份相同的 SEG，每层两段完整，切片原点 `[(0,0,0),(1,0,2),(2,0,4)]` mm。TestPyPI 与正式 PyPI 的安装版 CLI 均退出 1、无输出目录，报错指出 `slice level 1 (position 2 mm)` 面内偏移 `(row 1 mm, column 0 mm)`、只允许沿法向推进并给出 0.001 mm 容差。两者对真实 HCC 目录显式传 `--labels 0,1,2,3,4` 也退出 1、无输出目录，提示 `label 0 is background ... omit 0 from --labels`。
  - 这是两个索引安装产物在已有依赖环境中的独立实测，不是干净新机器从零求解所有依赖的测试；没有进行新的真实模型推理或 Word 实渲。
- **范围与限制（未扩大）**：前一轮六份公开真实 SEG 仍为非随机小体量研究导出选样（3 接受、3 按契约拒绝），本次审计的漂移构造是合成的，不是六个真实对象中的错读；无真实厂商变体、压缩 SEG、大体积性能、临床评价或模型性能的承诺，macOS、Python 3.10 与真实 DOCX 的 Word 自动目检仍未验证。核心 CLI/CSV/JSON 仍是 0.x 稳定基线，仍 pre-1.0；v0.3.2 不增加核心或 extras 依赖，不改变 DICOM 输入契约的支持类型，也不改变 HTML/DOCX/PDF 排版或指标。
- **历史版本**：以下保留 v0.3.1、v0.3.0 及更早发布记录，原值不改；已发布版本号与文件不可覆盖。PyPI 项目页显示的 README/元数据以该次上传为准。

### v0.3.1（历史，2026-12-25）

以下为 v0.3.1 发布时的状态与实测记录，保留作历史；其记录的正式安装产物是 0.3.1。

- **标签与 CI**：附注标签 `v0.3.1`（tag 对象 `300f46e928ac2d3dec3d79e1ebda63358270a6d4`）指向发布提交 `2bc85edfbf809f9d243bc13bc7983f70215731a2`。该提交的 CI 在 Python 3.11/3.12 上通过：main run [51781868982](https://github.com/Archon033/segreport/actions/runs/51781868982)，tag run [51781888735](https://github.com/Archon033/segreport/actions/runs/51781888735)，修复分支 run [51781882886](https://github.com/Archon033/segreport/actions/runs/51781882886) 也成功。CI 同时构建 sdist/wheel。
- **正式发布流程**：`.github/workflows/publish.yml` 仍只由 `workflow_dispatch` 手动触发，OIDC Trusted Publishing，无长期 token。先发布到 TestPyPI（2026-12-25T12:03:54Z 触发，run [51782099624](https://github.com/Archon033/segreport/actions/runs/51782099624)，Build + Publish to TestPyPI success，正式 PyPI job skipped），下载并安装该 wheel 实测修复后，再发布正式 PyPI（12:08:04Z 触发，run [51782610598](https://github.com/Archon033/segreport/actions/runs/51782610598)，Build + Publish to PyPI success，TestPyPI job skipped）。两个运行的 `headSha` 均为 `2bc85ed`。
- **索引文件、大小与 SHA-256**（逐一从索引 JSON 下载并核对，摘要、大小与索引元数据一致）：
  - TestPyPI：`segreport-0.3.1-py3-none-any.whl` **93,591 字节**，SHA-256 `6776a30c460f24eac39090fe0d46bbafe57f4c5dfb5494c33faa9818a38ef05a`，索引登记上传时间 `2026-12-25T12:04:59.969521Z`；`segreport-0.3.1.tar.gz` **1,684,837 字节**，SHA-256 `442e0f0d8e89c92dc7d22bee62350447fabc92c1ca96ee6a0f52f1de549f4d2a`，上传时间 `12:05:01.297221Z`。
  - 正式 PyPI：`segreport-0.3.1-py3-none-any.whl` **93,591 字节**，SHA-256 `411b1d7ded13494a26055a7f95f410066d06778aa91806b64737030c569a76e7`，上传时间 `2026-12-25T12:09:19.189090Z`；`segreport-0.3.1.tar.gz` **1,684,850 字节**，SHA-256 `129f186b7086cfcf563765183a2528471fa7f1e31e541fd6600b78c64336f5e9`，上传时间 `12:09:20.620629Z`。
  - 两个索引的 `/pypi/segreport/0.3.1/json` 返回 HTTP 200、`version=0.3.1`、`requires_python>=3.10`、extras 为 `dicom`、`export`、`dev`；核心 Requires-Dist 仍是 numpy、scipy、nibabel、Pillow、Jinja2、matplotlib，未增加核心依赖。`/simple/segreport/` 在两个索引均列出 0.3.1 的 wheel 与 sdist 及 provenance 链接。每个索引与本地构建各自重建，字节不同属正常。
- **GitHub Release**：[v0.3.1](https://github.com/Archon033/segreport/releases/tag/v0.3.1)，标题 `segreport v0.3.1`，`publishedAt=2026-12-25T12:13:01Z`，非 draft、非 prerelease。附件是本地最终构建，`twine check` 两项 PASSED：wheel **93,644 字节**，SHA-256 `58e7f215ca454bba360a2bd182a1f751c543d893f784a3fde9527a38d473f234`，34 个成员；sdist **1,685,819 字节**，SHA-256 `a0344dedad86e51fe5ebcc557dfb833c64bab8e5e342ee90b17c1e4c13b1f683`，95 个成员（78 文件、17 目录）。归档中确认存在修复后的 `export_pdf.py`、回归测试与试用记录，版本号一致。GitHub 返回的资产摘要与本地文件一致。
- **正式产物安装与实测**：对 TestPyPI 和正式 PyPI，各自在全新 venv 中用下载的 wheel 安装 `segreport[dicom,export]` 并解析全部 extras 依赖（本次官方索引较慢，运行依赖经清华 PyPI 镜像安装）；两边 `pip check` 均无损坏依赖，导入路径为各自 venv 的 `site-packages`，版本 0.3.1；pydicom 3.0.2、python-docx 1.2.0、reportlab 5.2.0。
  - TestPyPI 安装产物：`demo --lang zh`、真实公开 HCC 多标签 DICOM 报告（中英文，`--export docx,pdf`）、真实 Kvasir `report`（英文）与 `compare`（中文，均 DOCX/PDF）均退出 0。
  - 正式 PyPI 安装产物：`demo --lang zh` 成功；同一真实 HCC 报告中英文、四标签 `compare` 中文，以及真实 Kvasir 四条评测（报告与配对比较、中英文，全部 `--export docx,pdf`）均退出 0，八份原生文件齐全。
  - **修复实证**：两个索引的安装产物生成 HCC 中英文 PDF 均仍为 16 页；第 2 页含标签 1–3 的标题、表及 3 条说明，第 3 页为标签 4 的标题、表与 1 条说明，页脚显示 0.3.1。正式 PyPI 产物的中文重跑第 3 页已栅格化目检，标签 4 的表与说明同页、无截断；HCC 中文 `compare.pdf` 9 页，标签 4 与排除案例说明仍在同页。TestPyPI 版 HCC DOCX 仍回读 4 条说明且页脚为 0.3.1；官方 wheel 的四份 Kvasir JSON 为 `tool.version=0.3.1`，报告 `summary`/`cases`、对比 `summary`/`pairs`/`degradation_gallery` 与历史同配置记录相等。Kvasir 报告仍 24 页（英文），中文对比仍 16 页，图数与历史一致。真实 DOCX 的 Word 自动目检仍受前述环境限制未完成，无新的人工 Word 渲染结论；PDF 是直接从索引安装产物生成的。
- **历史版本**：以下为 v0.3.0 及其之前的发布记录，保留原值；已发布版本号与文件不可覆盖。v0.3.1 不改变 DICOM 支持范围、指标口径、CLI、依赖或 DOCX/HTML/CSV/JSON 输出；PyPI 项目页显示的 README 以该次上传的发行元数据为准。

### v0.3.0（历史，2026-12-24）
- v0.3.0 已发布在 GitHub Releases、正式 PyPI 与 TestPyPI（发布日 2026-12-24）。GitHub tag 为附注标签 `v0.3.0`，指向最终提交 `1ec6ae14923299003b686fbdc23697b04932b43a`；main 与 tag 的 CI run（Python 3.11/3.12）均通过。
- v0.3.0 的 `.github/workflows/publish.yml` 手动执行记录：TestPyPI run [51545246491](https://github.com/Archon033/segreport/actions/runs/51545246491)（2026-12-24T08:25:45Z 触发，`target=testpypi`，上传于 08:26:36–08:26:37Z）成功；确认后正式 PyPI run [51545513920](https://github.com/Archon033/segreport/actions/runs/51545513920)（08:27:25Z 触发，`target=pypi`，上传于 08:28:21–08:28:22Z）成功。两者均为 OIDC Trusted Publishing，未使用长期 token；TestPyPI 运行时正式发布步骤按预期跳过，正式 PyPI 运行时 TestPyPI 步骤跳过。
- 索引登记的文件、大小与 SHA-256（已下载实际文件逐一核对摘要）：TestPyPI `segreport-0.3.0-py3-none-any.whl` 93,117 字节 / `e4747cd562fb099e4bb998731f71a7801f64f0ccfd1f97de32257713591a3e91`，`segreport-0.3.0.tar.gz` 1,673,238 字节 / `4eaf69d3fe16961bdf5b4c83df782c9540235239fad189223699be390885eed0`；PyPI `segreport-0.3.0-py3-none-any.whl` 93,117 字节 / `9026779b657ef7ee6cfaefc55761496932e0ed4583e68ab75d52e242d19f13d1`，`segreport-0.3.0.tar.gz` 1,673,203 字节 / `8eacdc4061065143d2549f06a37182b0b7b2c3f3987b3b24558fcc2babe30740`。两个索引及每次运行分别构建，文件字节不同属正常现象；PyPI 发行元数据列出了 `dicom`、`export`、`dev` 三个 extras，核心依赖未增加。
- GitHub Release [v0.3.0](https://github.com/Archon033/segreport/releases/tag/v0.3.0) 附件是本地最终构建（与 PyPI 文件不同）：wheel 93,165 字节 / `a11f4b5eb0becb423a07ee63df159b76f9f6dba38c2654e1ae4f5487fcb11173`，sdist 1,673,915 字节 / `00d94850936d222c310eacaee8b1f74d8c987088da1cda139a3befd3366923b5`，已通过 `twine check`。
- 安装验证：从 TestPyPI 与正式 PyPI 分别下载 wheel，以 `--no-deps` 安装到仓库与 editable 安装之外的独立目标目录（运行依赖取自项目 venv），确认导入的 `segreport.__file__` 在目标目录且版本为 0.3.0。正式 PyPI wheel 运行 `python -m segreport demo --lang zh` 成功；并分别以程序生成的 3D DICOM SEG（0.8×1.2×2.5 mm）运行 `report --lang en --export docx,pdf` 与 `compare --lang zh --export docx,pdf`，四份原生文件均生成。TestPyPI wheel 同样验证了 demo 与中文 DICOM 报告的 DOCX/PDF 导出。这是一份独立安装产物的冒烟，不是在新机器上重新求解全部依赖的测试。
- 历史：v0.2.2 是首次上传到包索引的版本，0.2.1 及更早版本只发布在 GitHub Releases。v0.2.2 的 PyPI 记录为 wheel 50,895 字节（SHA-256 `1063162701188c4c9d5e2f622e58a34839b17cc283fdeeee314d3c02e6d01cd1`）、sdist 1,527,410 字节（SHA-256 `631844bd12c8647b29f8503fb63d660bdff227faf65e4b39a506454fdebe6bb6`）。已发布的版本号与文件不可覆盖。
- 发布策略：核心 CLI、配置字段以及 CSV/JSON 契约仍是 0.x 的稳定基线；包在 1.0 前仍可能演进，不兼容改动要提升版本并写入 CHANGELOG。v0.3.0 已完成此前待需求触发的 DICOM SEG 输入与 DOCX/PDF 原生导出；GUI 仍是非目标。
- 环境说明：正式与 TestPyPI 的仓库环境仍未设置 Required reviewers（可选保护规则），可信发布依靠受保护的 OIDC 身份与环境名；发布时运行日志与索引元数据需以实际记录为准。

## 发布前在仓库内完成

1. 同步版本号：`pyproject.toml` 的 `[project].version` 与 `src/segreport/__init__.py` 的 `__version__` 必须一致。
2. 在 [`CHANGELOG.md`](../CHANGELOG.md) 顶部写对应版本的条目，更新 README 状态行、测试数与相关文档中的版本说明。
3. 运行全套测试并构建检查：

   ```bash
   pytest
   python -m build --no-isolation   # 或 python -m build；隔离构建需要联网
   python -m twine check dist/*
   ```

4. 提交、推送，确认 `.github/workflows/ci.yml` 在 Python 3.11 与 3.12 上通过；打标签并创建 GitHub Release，附上 sdist 与 wheel。
5. 已发布的版本号和文件不可覆盖；需要修正内容时发布新的补丁版本，旧版本只可 yank。

## 一次性配置：Trusted Publisher

以下操作需要 PyPI 账号所有者本人完成。任何步骤都不需要把密码、恢复码或 API token 发给其他人或写进仓库。

1. 登录 <https://pypi.org>，为账号启用双因素认证。
2. 打开账号的 Publishing 设置，选择添加 GitHub Trusted Publisher（尚未发布的新项目使用“pending publisher”）。
3. 填写：

   | 字段 | 值 |
   | --- | --- |
   | PyPI Project Name | `segreport` |
   | Owner | `Archon033` |
   | Repository name | `segreport` |
   | Workflow name | `publish.yml` |
   | Environment name | `pypi` |

4. 若计划使用 TestPyPI，在 <https://test.pypi.org> 用同一账号添加一个对应的 pending publisher，Environment name 填 `testpypi`。TestPyPI 是独立索引，需要单独配置。
5. 在 GitHub 仓库 Settings → Environments 创建名为 `pypi` 与 `testpypi` 的环境；环境名必须与上面的 Environment name 一致。Required reviewers 是可选的部署审批：若要启用，勾选后还必须在下方搜索并添加至少一名有仓库写权限的具体审核者，再保存，否则规则不会保存。当前仓库的这两个环境都未设置保护规则，不影响可信发布。

工作流文件、环境名或仓库归属任何一项改变后，都要同步更新 PyPI 端配置，否则 OIDC 交换会失败。如果 `segreport` 已被他人注册，需要改用其它发行名并同步修改 `pyproject.toml`、导入名相关文档与 PyPI 配置；这是单独的命名变更，不能靠改工作流解决。

## 手动发布

1. 在 GitHub 仓库进入 Actions → **Publish** → **Run workflow**。
2. 选择目标：`testpypi`（默认）或 `pypi`，然后运行。工作流先构建 sdist/wheel、运行 `twine check`，再通过 OIDC 上传到所选索引；它不会在 push、tag 或 Release 时自动触发。
3. 首次先选 `testpypi`。成功后可在独立虚拟环境中验证安装：

   ```bash
   python -m pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ segreport==<version>
   segreport demo --out demo_check
   ```

4. 确认包内容、版本和安装后的报告正常，再手动运行一次并选择 `pypi`。
5. 正式发布后，更新 README 的状态行、安装说明与本文的当前状态；下一次发布会读取新的仓库状态。

说明：PyPI 项目页的说明来自上传时冻结的发行元数据。README 在发布后更新的内容（例如补充 `pip install segreport`）要等下一个版本上传才会显示在 PyPI 页面；已发布版本的安装不受影响。

## 故障排查

- `trusted publishing exchange failure` 或身份被拒绝：检查 PyPI 端的 owner、repository、workflow 文件名、environment 名是否与工作流完全一致，以及运行的工作流是否位于默认分支。
- `invalid-publisher`（valid token, but no corresponding publisher）：OIDC 身份已发出，但目标索引上没有与这些 claims 匹配的可信发布者。常见原因是正式 PyPI 与 TestPyPI 只配了一边、生产端留空或填错了 Environment name。首次发布正式版时曾因此失败；把 pypi.org 生产端配置改为 repository `Archon033/segreport`、workflow `publish.yml`、environment `pypi` 后重试即成功。GitHub 报错注解会列出实际 claims，可直接逐项对照。
- `File already exists`：该版本已上传，不能覆盖；提升版本号后重新发布。
- 构建产物缺少模板：确认 `pyproject.toml` 的 package-data 包含 `report/templates/*.j2` 与 `*.css`，并检查 `MANIFEST.in` 是否收录随 sdist 发布的文件。
- 发布过程不使用长期 token：工作流不读取 PyPI 密码或 API token；如果账号里曾生成过此类 token，可在 PyPI 账号设置中撤销。
