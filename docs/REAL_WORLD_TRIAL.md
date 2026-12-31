# segreport v0.3.x 真实试用与加固记录

记录日期：2026-12-25。基线是正式 PyPI 发布的 **v0.3.0**；本轮先取证、后修复。唯一确认的 PDF 分页缺陷由补丁版本 **v0.3.1** 修复。下面第 2–4 节及第 6 节第 1、3、4 条保留基线与修复验证的原始实测记录；最终发布状态、索引文件与从索引实测的结果见 [`RELEASING.md`](RELEASING.md)。

## 1. 试用环境与方法

- 仓库、editable 安装之外的干净 venv：`../segmentation-trial/venv`，Python 3.12.14。
- 安装正式 PyPI wheel `segreport-0.3.0-py3-none-any.whl`（93,117 字节，SHA-256 `9026779b657ef7ee6cfaefc55761496932e0ed4583e68ab75d52e242d19f13d1`，与正式索引元数据一致）及其 `[dicom,export]` 全部依赖。官方索引本次下载超时；wheel 用此前从正式 PyPI 下载并核对过摘要的文件，依赖从清华 PyPI 镜像解析，在全新 venv 完整安装。`pip check`：无损坏依赖；`segreport.__version__ == '0.3.0'` 且 `segreport.__file__` 指向试用 venv 的 `site-packages`。
- 主要运行依赖：numpy 2.5.5、scipy 1.18.1、nibabel 5.5.0、Pillow 13.0.0、Jinja2 3.1.6、matplotlib 3.11.2、pydicom 3.0.2、python-docx 1.2.0、reportlab 5.2.0、lxml 6.2.1、fonttools 4.69.1。
- 试用工具与产品依赖隔离：`idc-index` 0.14.0 / `idc-index-data` 26.0.0 安装在单独的 `tooling` 目录用于定位和下载公开数据；PyMuPDF、pypdf、python-docx、pywin32 等 QA 库取自项目开发 venv。它们都不是 segreport 声明依赖。
- 原始数据、输出、栅格图与分析脚本均在仓库外 `../segmentation-trial`，未提交。下面的证据可在该试用目录复查；仓库只保留本记录、修复与回归测试。

## 2. 真实 Kvasir 端到端

使用 `examples/kvasir_seg/eval` 中已有的真实固定留出集，不重新训练、不改写 GT 或预测：`gt`、`pred_a`、`pred_b`、`images` 各 200 个文件。核对用目录摘要定义为“排序后各文件 SHA-256 的十六进制串再取 SHA-256”：

| 目录 | 文件数 | 摘要 |
| --- | ---: | --- |
| `eval/gt` | 200 | `78575a5f1c1012c492ab854c86799d6ea121e03ab5ec59a767ca20d5470889d0` |
| `eval/pred_a` | 200 | `43963c407cb3379bc572f5b2cb25eb5a0f4420494d5c5a84b0c4c92c6a01fa27` |
| `eval/pred_b` | 200 | `9292aeedd93f8a8872ee31510d09eeed4018423bb3266b9ed208ce521c9b6dd4` |
| `eval/images` | 200 | `23c673ea42045b9da32cdfea69e75fd62deefeae1647817f1e1dd0c263742976` |

在 `examples/kvasir_seg` 下用试用 venv 安装的 `segreport.exe` 运行四条命令，均返回 0：

- `report --gt eval/gt --pred eval/pred_b --images eval/images --out <trial>/out/report_b_en --labels 1 --bootstrap 1000 --seed 0 --lang en --export docx,pdf`；中文仅把输出目录与 `--lang` 改为 `zh`。
- `compare --gt eval/gt --pred-a eval/pred_a --pred-b eval/pred_b --images eval/images --out <trial>/out/compare_en --labels 1 --bootstrap 1000 --seed 0 --lang en --export docx,pdf`；中文同理。

每条均输出预期 HTML、CSV、JSON、`overlays/`、DOCX、PDF，无警告。与仓库内同配置的历史聚合结果核对：

- `report_b_en`、`report_b_zh` 的 `tool` 版本为 0.3.0；`summary`、`cases` 与 `results/report_b/metrics.json` **完全相等**；`metrics.csv`、`summary.csv` 与历史文件**逐字节相同**。DSC 均值 0.681657119268，95% CI [0.645495222109, 0.715365349435]，200 例、2 例空预测。
- `compare_en`、`compare_zh` 的 `summary`、`pairs`、`degradation_gallery` 与 `results/compare/compare.json` **完全相等**；`compare.csv` 与历史文件**逐字节相同**。DSC：A 均值 0.549089779543，B 均值 0.681657119268，Δ 0.132567339725，配对 95% CI [0.097812675374, 0.169199500835]；与其他五项指标及全部 200 个配对案例均一致。
- 中英文两份输出的全部指标内容相等，仅语言与复现命令选项不同。新增的 JSON `config.export_formats`、`pdf_font` 是 v0.3.0 已记录的可加字段。

### 原生导出实检

- **DOCX 结构回读**（python-docx）：`report.docx` 中英文均 63 段、2 个原生表（汇总 7×6；逐例 201×14）、14 张内嵌图、3 个真实节（纵向—横向—纵向），标题样式、表头与 200 个案例齐全，内嵌图有本地化替代文本。`compare.docx` 中英文均 50 段、12 个表（汇总 7×12；10 个并排 A/B 2×2；逐例 201×9）、20 张内嵌图、5 个节（纵—横—纵—横—纵）。
- **直接生成的 PDF**（ReportLab 5.2.0，PDF 1.4）：英文/中文 report 及 compare 均嵌入字体子集，文本可提取；页脚、页码、中文字符、±/Δ/→/− 等符号正常。全部页栅格化并核对每页尺寸、图像数和文本边界；人工目检了封面、摘要、图表、最差/退化案例、横向逐例表的起始/续页/末页、方法与限制、末页页脚。未见截断、重叠、缺字或空白损坏页。真实内容也暴露了一个多标签分页缺陷，见第 4 节。
- **未能完成的一项环境限制**：本轮真实 DOCX 的 Microsoft Word 自动打开/转 PDF 目检没有完成。本次会话中 Word COM 启动在 Dispatch/New-Object 阶段反复挂起并超时，已强制结束本次自行启动的 WINWORD 进程，未改动 Office 配置，也未把挂起当作产品错误。真实 DOCX 因此只有结构回读，不是 Word 实际渲染结论；v0.3.0 开发阶段曾对同一生成器产生的合成文档做过 Word 渲染目检，但那不替代本轮真实内容的 Word 复查。

## 3. 真实公开 DICOM SEG

先用 `idc-index` 查询公开 IDC 索引，只选无需登录、体量小的原始 SEG 系列（`analysis_result_id IS NULL`），从 IDC 公共存储下载。取得 6 个文件，许可均为 CC BY（使用时须保留归属；本仓库不重分发）。来源 DOI、系列 UID 与原文件摘要：

| collection / PatientID | 许可与 DOI | SeriesInstanceUID | 原文件字节 / SHA-256 |
| --- | --- | --- | --- |
| `mediastinal_lymph_node_seg` / case_0820 | CC BY 4.0 · 10.7937/qvaz-ja09 | `1.3.6.1.4.1.14519.5.2.1.86276341264468834352127460262027935175` | 404,482 · `86193ecc94fcee5696c258e282a142cdb776d4c5b32dda1cd21fa7520a6f5aa5` |
| `qin_prostate_repeatability` / PCAMPMRI-00005 | CC BY 4.0 · `10.7937/k9/tcia.2018.mr1ckgnd` | `1.2.276.0.7230010.3.1.3.1426846371.3376.1513205138.187` | 425,848 · `3df673cbc68dc91c81b6cee01740782e792841eb1ba809dafbff5ba2a04436e6` |
| `qiba_ct_1c` / QIBA_CT_1C | CC BY 3.0 · `10.7937/k9/tcia.2016.yxgr4blu` | `1.2.276.0.7230010.3.1.3.3496549722.3672.1315772037.632` | 366,926 · `fd7a3445f46ba33bb03be135011bf7f9ac73d9d3907c7768ebe56196f5d3b33f` |
| `hcc_tace_seg` / HCC_001 | CC BY 4.0 · 10.7937/tcia.5fna-0924 | `1.2.276.0.7230010.3.1.3.8323329.719.1600928570.399942` | 4,967,274 · `1cbae8849f1a8b7574ab867e80008d72cc36811efe2f1b70724e775a455bcde5` |
| `ct_lymph_nodes` / MED_LYMPH_044 | CC BY 3.0 · `10.7937/k9/tcia.2015.aqiidcnm` | `1.2.276.0.7230010.3.1.3.0.23170.1674507270.591652` | 370,814 · `b9e1338285e28916337873c6b29a72c9c2164a46e94bfc8cd0bd0de16786dcfb` |
| `remind` / ReMIND-004 | CC BY 4.0 · 10.7937/3rag-d070 | `1.3.6.1.4.1.14519.5.2.1.27661008822762431370973483522020876264` | 4,188 · `27b2132aad76a2c1fed06aef62b9a1cdfcf774ca588012a3b7a4789328ec2f64` |

六个文件都是 Explicit VR Little Endian、SOP Class UID `1.2.840.10008.5.1.4.1.1.66.4`、Modality SEG。独立核验脚本不调用 segreport 的几何或解码函数：直接以 pydicom 读取原始 `SegmentSequence`、`PixelData`、共享/逐帧功能组，自行解码像素、按 SegmentNumber 组装参考标签体积，计算方向法向与位置投影，再与试用 venv 中正式 0.3.0 返回的 `DicomMask` 逐项比较。

### 接受的对象（3 个）

| 对象 | 真实结构 | segreport 0.3.0 返回 | 独立参考结果 |
| --- | --- | --- | --- |
| HCC_001（肝癌 TACE 研究，4 个解剖/病变结构） | BINARY；512×512；148 帧，4 段各 37 层，轴向，PixelSpacing 0.78125×0.78125 mm，层间距 5 mm | 3D `(512,512,37)`，int64，标签 (1,2,3,4)；spacing `(0.78125,0.78125,5.0)` mm，法向 (0,0,1)，原点 `(-224.8,-200,-420)`，37 个等距位置 | 整块数组 **完全相等**；各标签体素数 481874 / 11715 / 7736 / 5529 与独立解码逐段一致；间距、方向余弦、原点、均值化位置一致 |
| case_0820 纵隔淋巴结（单标签） | BINARY；512×512；12 帧，单段，轴向，PixelSpacing 0.945312 mm，层间距 2.5 mm | 3D `(512,512,12)`，标签 (1)；spacing `(0.945312,0.945312,2.5)` mm，法向 (0,0,1)，原点 `(-242,-242,-265.75)` | 数组完全相等；3028 个体素；几何与原始头一致 |
| ReMIND-004（脑胶质瘤随访，斜向小视野） | BINARY；7×10；5 帧，单段；方向余弦带有限小数精度，原始向量范数约 1.000000017/1.000000024，点积约 1.13e-9 | 3D `(7,10,5)`，标签 (1)；spacing `(1.0,1.0,0.999987454462655)` mm，斜向法向，方向余弦单位化后返回，原点为投影坐标最低的帧的 IPP | 数组完全相等；141 个体素；按模块声明的单位化/误差口径，spacing、法向、两方向向量、原点与位置均与独立参考一致；小数舍入没有造成误拒 |

用正式安装的 0.3.0 对三个对象继续跑完整 `report`：每个对象把同一份真实 SEG 分别放入 `gt/` 与 `pred/`，输出到仓库外。HCC 跑中英文，纵隔与 ReMIND 跑中文，均 `--export docx,pdf`，退出码 0；HCC 另跑一次中英文 `compare`（A、B 为同一真实对象）也退出码 0。HCC 报告 `config.spacing=[0.78125,0.78125,5.0]`、`spacing_assumed=false`、labels `[1,2,3,4]`，无警告，四个标签的 DSC/IoU/Precision/Recall 为 1、HD95/ASD 为 0。

**这些自配对报告只证明真实 SEG 的读取、几何、标签聚合、渲染与原生导出链路可工作，不是模型在 DICOM 上的性能评测。** 因为没有背景图像，完美自配对时叠加页是暗底加 TP 灰区，边界图为 0，这是 GT=pred 的预期显示，不据此评价模型的错误分析能力。

### 按文档明确拒绝的对象（3 个）

| 对象 | 原始头事实 | 安装版行为 | 分诊 |
| --- | --- | --- | --- |
| MED_LYMPH_044（ct_lymph_nodes） | BINARY、512×512、11 帧、2 个 SegmentNumber；各段并不覆盖全部 11 层 | `DataValidationError`：segment 1 在层位 [5..10] 缺帧，明确说明稀疏 SEG 会被拒绝且不补零；CLI 退出 1，输出目录 0 个文件 | 当前契约只接受每段在每层都有帧的完整网格，属明确不支持，不是崩溃或静默错读 |
| PCAMPMRI-00005（前列腺重复性，ADC 分割） | BINARY、256×256、48 帧、3 段：NormalROI、PeripheralZone、WholeGland；解剖上存在嵌套/重叠 | `DataValidationError`：段 1 和 2、1 和 3、2 和 3 在部分层重叠；CLI 退出 1，输出目录 0 个文件 | 当前单标签掩膜要求同一体素至多一个段；真实多结构嵌套超出“互斥标签图”契约，拒绝清楚 |
| QIBA_CT_1C（Philips） | FRACTIONAL / PROBABILITY，BitsAllocated 8，88×102、40 帧；pydicom 解码值 0/255 | `DataValidationError`：不支持 SegmentationType FRACTIONAL，仅 BINARY；CLI 退出 1，输出目录 0 个文件（没有生成 HTML/原生文档） | 明确不支持；即使存储值恰好是二值的，也不在未声明的情况下把概率对象当 BINARY 接受 |

这是 6 个按体量选出的真实公开对象，不是随机抽样，不能据此估计真实 SEG 的接受率。被接受者都是 dcmqi（QIICR）生成的 BINARY 研究导出，不是医院 PACS 或厂商工作站的原始输出；没有覆盖压缩 SEG、真实大体积性能、Python 3.10、PACS 集成或 macOS。拒绝的三种形态是后续需求信号，本轮不扩展契约。

## 4. 唯一确认缺陷、修复与复验

**现象。** 正式 0.3.0 生成的 HCC 多标签报告 `report.pdf`（中英文均 16 页）中，第 2 页放下四个标签的标题与指标表，但前三个标签的暖底说明（“空 GT 案例数: 0 · 空预测案例数: 0”）跟在各自表后，第 4 个标签的同一条说明被单独挤到第 3 页。该页只有这一条说明，与所属的标签 4 表分离；第 4 页才另起图表。英文同样复现。数据、指标、表值、DOCX、HTML、CSV、JSON 都正确，属于支持范围内的分页版式缺陷。

**根因。** `report/export_pdf.py` 的 `_build_story` 只把 `ExportHeading` 与紧随其后的单个块放入同一个 `KeepTogether`。报告摘要构建器 `report/export_model.py` 为每个标签依次输出标题、`ExportTable`、角色为 `note` 的说明。标题与表被绑定，说明却是独立 Paragraph；当一组表的末尾恰好接近页底时，说明就成为孤儿。

**修复。** 在 `_build_story` 中，当标题后是 `ExportTable`，且表后紧跟 `ExportParagraph(role='note')` 时，把标题、表、说明作为同一组交给现有的 `_heading_with_following`：整组放得下则一起移动，放不下则沿用原有可拆分回退，不嵌套 `KeepTogether`。这同时覆盖报告每标签的说明和 compare 摘要末尾紧跟在最后一个表后的总说明。只改 PDF 的组装；不重算或改动任何指标，不改 DOCX、HTML、CSV、JSON、CLI、配置、依赖或错误策略。

**回归测试。** `tests/test_export_pdf.py::test_summary_notes_stay_with_their_label_table_at_page_boundary` 用四个标签的标题/6 行表/说明组填充摘要页，要求每组说明与其标题在同一页。修复前在 Windows 实测失败：`summary note for label group 4 is orphaned on page 3 while its heading/table are on page 2`；修复后通过。PDF 模块 22 项通过；完整本地套件 **254 passed in 35.30s**（原 253 项＋1 项回归）。

**真实验证。** 用含修复的工作树重新生成：

- 正式 0.3.0 的基线产物保留在 `out_dicom/`；修复后产物在 `verified_fix/`。HCC 中文/英文 PDF 仍各 16 页：第 2 页为标签 1–3 各自完整的标题＋表＋说明（3 条），第 3 页为标签 4 的标题＋表＋说明；修复后的中文第 2/3 页与英文第 3 页已栅格化目检，无分离或裁切。
- HCC 多标签 `compare.pdf`（中文）仍 9 页，第 2 页标签 1–3、第 3 页标签 4 与其后的排除案例说明仍在一起，未引入回归。
- 重新生成四条真实 Kvasir 输出：页数保持 report 英文 24 / 中文 24、compare 英文 16 / 中文 16；PDF 大小变化仅来自新的分页绑定与生成时间戳。报告 `summary/cases`、比较 `summary/pairs/gallery` 与修复前及历史同配置结果仍相等；HCC JSON 仅 `generated_at` 因重跑不同。

## 5. 结论与发布

1. **数据与代码层没有发现错漏。** 3 个合法真实 SEG 的整套体素和几何与独立 pydicom 参考一致；3 个不支持的对象按文档被明确、原子地拒绝；真实 Kvasir 200 例的六指标、配对 Δ、CI、排名及全部可机读输出与历史结果一致。
2. **修复一个已复现的 PDF 分页问题。** 低风险、仅表现层，已有先失败后通过的回归测试和真实多标签 DICOM 报告复验。经维护者决定作为小型补丁版本 `v0.3.1` 发布；版本、发行包、CI/PyPI 运行与实测记录集中在 [`RELEASING.md`](RELEASING.md)。
3. **真实试用暴露的边界不是待偷偷修复的 bug。** 稀疏分段 SEG、解剖上重叠的多段 SEG、FRACTIONAL SEG 在本版本范围外。若未来有真实需求，应分别设计缺层/部分标注语义、多标签重叠或概率图评测契约，并作为独立版本讨论。
4. **剩余未验证项。** 真实 DOCX 的 Word 本次未完成目检（结构回读通过）；未测试真实厂商/PACS、压缩 SEG、超大体积、macOS、Python 3.10。没有真实模型在真实 DICOM SEG 上的预测可用于非平凡的性能或错误定位评测。

上文 IDC/TCIA 试用对象的许可以各自 DOI 和 CC BY 标注为准；本仓库不包含这些 DICOM 原始文件或其截图。仓库另行保留的 Kvasir-SEG 真实内镜衍生叠加图、内嵌报告和案例截图不在此 CC BY 说明范围内，详见[第三方素材声明](../THIRD_PARTY_NOTICES.md)。

## 6. 发布后审计补记（v0.3.2）

v0.3.1 发布后的只读审计用测试构造器在内存中创建 SEG 对象，发现旧解析器存在一处未被上述六个真实对象触发的漏检：它只检查组内同一层各帧的原点一致和所有帧在法向的投影间距，没有检查组间原点是否只在法向推进。因此切片原点逐层面内倾斜（如 `[(0,0,0),(1,0,2),(2,0,4)]` mm）或整体平移（如 `[(0,0,0),(0,3,2),(0,6,4)]` mm）的合成堆叠也会被接受，并都报成投影间距 2 mm；其相邻原点的实际位移分别是 √5 mm 和 √13 mm，若用于毫米距离会失真。这不是六个真实试用文件中的错读：3 个接受对象与独立参考一致的结论不变，3 个拒绝对象仍按原契约拒绝；没有把合成探针混入真实统计。

v0.3.2 在解码像素前校验每层参考原点相对首层在单位行、列方向上的面内残差，超过既有 0.001 mm 位置容差就明确拒绝；合法轴位与斜向规则堆叠保持不变。同时显式 `--labels` 不得包含背景 0。回归测试先失败后通过、完整套件与发布后安装产物的实测见 [`CHANGELOG.md`](../CHANGELOG.md) 和 [`RELEASING.md`](RELEASING.md)。真实临床多样性、压缩 SEG、大体积性能、macOS、Python 3.10 及本轮 Word 渲染等未验证项与 v0.3.1 相同，本补丁不声称扩大已验证范围。
## 7. v0.3.3 真实 Word 复查与 DOCX 分页修复

v0.3.1 留下的真实 DOCX 渲染复查在 v0.3.3 补做完成。用本机 Microsoft Word 2021（自动化报告版本 16.0，构建 16.0.20326）打开正式 PyPI v0.3.2 真实安装生成的中英文 HCC 四标签 `report.docx` 与中文 `compare.docx`；不是用 LibreOffice、PDF 转换器或合成文档代替。逐份在 Word 中查看并让 Word 自己导出为 PDF，再将其逐页栅格检查（Word 导出元数据 creator/producer 为 Microsoft® Word 2021）。真实租户数据来自前述公开 HCC 研究导出，原始文件与含真实影像的渲染图都留在仓库外，不入库、不做宣传截图。

- **复查前实测（v0.3.2 正式产物）**：Word 中中英文报告各 13 页，中文对比 9 页；中文字体与标题、图表、最多 14 列的横向逐例表、内嵌叠加图、页码域均可见，没有发现文字截断或图片缺失。但 Word 的自然分页暴露了三处 DOCX 版式缺陷：① 报告的小结表可以跨页，且英文标签 3 的小结表留在上一页底部时，其“Empty GT cases / Empty prediction cases”说明被单独放到第 2 页页首；中文摘要也把标签 3 的表拆到两页。② 中文对比的横排小结中，标签 3 的 DSC、IoU、Precision 在第 2 页，Recall、HD95、ASD 虽在第 3 页正确重复了表头，但同一个六行小表被拆开不便于阅读。③ 对比最后的“仅 A 有定义 / 仅 B 有定义 / 均未定义”说明被文档生成器的方向规划分到新的纵向节，在第 4 页单独成一个注释框，而横排第 3 页还有大片空白。
- **修复**：`ExportTable.keep_together` 标记报告与对比的短摘要表；DOCX 为其中各行设置 Word 的 `w:keepNext`，使小表整块排版，并只把最后一张表与紧随其后的注释相连，避免把多个标签表串成一个不可拆分的巨大块。行级 `w:cantSplit`、跨页重复表头、大型逐例表可跨页的规则不变。方向规划让一个节中位于最后一张表之后的尾注沿用该表的纸张方向，不再另起纵向节。HTML、CSV、JSON、指标、PDF 版式和输入/校验规则均未改。
- **回归先红后绿**：新增 `test_keep_together_tables_hold_rows_and_following_note`，并扩展现有集成/方向测试。实现表/注释整组前首次运行 5 项失败：单元测试 1 项、中英文报告集成各 1 项、中英文对比集成各 1 项。表整组修复后这三类通过；加入方向尾注断言时又有 3 项失败（方向集成 1 项、中英文对比集成各 1 项，后者是第二次失败）。两个先红阶段合计 8 次失败、涉及 6 个不同测试项；方向修复后全部转绿。最终本地完整套件 **266 项通过**（详见 [`RELEASING.md`](RELEASING.md)）。
- **修复后用真实 HCC 再渲染**：用修复源码重新生成中英文报告与中文对比（对比使用真实 GT 作 A、预测作 B，与正式 v0.3.2 的配对一致），再次经 Word 实际打开/导出。英文与中文报告仍各 13 页：第 1 页完整显示标签 1、2 的小结表与各自紧邻的说明，标签 3、4 整体移到后面的页面，没有孤立的空案例说明；第 2 页末尾的图表标题与首张图保持相邻。中文对比仍 9 页：第 2 页是标签 1、2，第 3 页是完整标签 3、4 并在最后一张表下方紧接说明，第 4 页直接从“2 退化案例（A/B 并排）”及图库开始，不再有单独注释的空白页。
- **结论边界**：这完成了 v0.3.1 当时未完成的真实 DOCX 目检，并修复了发现的真实版式问题；它是同一公开 HCC 数据的四标签报告和配对报告，不是多中心、厂商 PACS 或更多模板的评测。图表背景为深色标签画布是生成器的既有配色，不是 Word 丢图：Word 渲染的图表、每页一个的最差案例叠加图、替代文本、分页与字体均由该复查或已有结构测试覆盖。最终 v0.3.3 正式安装产物与 CI 结果记录在 [`RELEASING.md`](RELEASING.md)。