# segreport

**把分割掩码变成一份你可以拿来做组会汇报、放进论文附录的误差分析报告。**

`segreport` 是面向**医学图像分割研究者与研究生**的离线命令行工具。它不止给一个平均 Dice：逐标签给出指标与 bootstrap 置信区间，再打开最差案例叠加图，看清预测在哪里过分割、漏掉了一块，或在空掩码上失败。适合组会、学位论文/论文附录，以及模型迭代中的错误复盘。

输入可以是 2D PNG 掩码、3D NIfTI 体积，或可选的原始 DICOM SEG。输出**自包含 HTML 报告**及 CSV/JSON，也可导出原生 **DOCX/PDF**。查看报告无需账号、上传、模型推理或联网。

![Python](https://img.shields.io/badge/python-3.10–3.13-blue) ![License](https://img.shields.io/badge/license-MIT-green) ![Status](https://img.shields.io/badge/status-v0.3.3%20%C2%B7%20pre--1.0-informational)

> **状态：** v0.3.3，pre-1.0。研究与工程工具，不是医疗器械。线上演示使用合成的受控扰动，不是模型预测。

### 先直接看输出

| 在浏览器打开 | 能看到什么 |
| --- | --- |
| **[中文 2D 报告](https://archon033.github.io/segreport/demo/zh/report_2d.html)** · [English report](https://archon033.github.io/segreport/demo/en/report_2d.html) | 逐标签摘要、图表与最差案例叠加图 |
| **[中文对比报告](https://archon033.github.io/segreport/demo/zh/report_compare.html)** · [English comparison](https://archon033.github.io/segreport/demo/en/report_compare.html) | 基线 A 与候选 B：哪里改善、哪里退化 |

![论文风格的中文 2D 评测报告](https://archon033.github.io/segreport/screenshots/report_2d.png)

<sub>`segreport demo --out demo_out --lang zh` 生成的 v0.3.3 中文报告全页截图（合成演示数据）。[英文截图](https://archon033.github.io/segreport/screenshots/report_2d_en.png)。</sub>

### 30 秒试用

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |    macOS/Linux: source .venv/bin/activate
pip install "segreport[dicom,export]"   # 只处理 PNG/NIfTI 并输出 HTML、CSV、JSON 时可只装 pip install segreport
segreport demo --out demo_out --lang zh  # 英文用 --lang en
# 打开 demo_out/report_2d.html、demo_out/report_3d.html 或 demo_out/report_compare.html
```

演示是确定性的合成数据，不代表模型质量。已有自己的掩码？直接看[评测自己的预测](#评测自己的预测)。

### 适合谁，什么时候不适合？

- **适合：**你手上有真值与预测分割掩码，需要解释模型行为而不只是一个总分；需要在同一批案例上比较两次模型迭代；或需要交给审稿人一份带方法、可离线打开的误差报告。
- **不适合：**训练/推理模型，充当挑战赛官方指标实现，替代 PACS、阅片器或 DICOM 转换器，图像配准，或任何临床诊断与治疗决策。`segreport` 不做重采样或方向校正，也不提供临床验证。
- **需要帮助或缺少某种格式？** 欢迎在 [Discussions 提问](https://github.com/Archon033/segreport/discussions) 或 [提交反馈 Issue](https://github.com/Archon033/segreport/issues/new/choose)。请不要把患者数据或可识别的医学影像上传到 GitHub。

**证据而不只是口号：**指标公式与空集规则[写明并由测试锁定](docs/METRICS.md)；可以读[真实公开数据试用](docs/REAL_WORLD_TRIAL.md)（六个非随机抽取的小型 IDC DICOM SEG 研究导出：3 个接受、3 个按明确契约拒绝），以及 [Kvasir-SEG 研究](docs/CASE_STUDY_KVASIR.md)，其中如实报告了不稳定的边界指标与增强的负向主效应。**v0.3.3** 增加了真实 Microsoft Word 2021 复查并修复 DOCX 小结表和说明的分页；没有新增指标或输入格式。

## 功能

- **输入**：2D 单通道 PNG 标签图与 3D NIfTI（`.nii` / `.nii.gz`）体积；整数标签；按相对路径去扩展名配对。还可通过 `dicom` 可选依赖读取 DICOM SEG（原生未压缩 BINARY 分割对象）。
- **指标**（逐标签 one-vs-rest）：DSC、IoU、Precision、Recall、HD95、ASD。
- **明确的边界规则**：空真值、空预测、ignore 标签；未定义值不进入聚合，但会计数并说明原因。
- **聚合**：均值、样本标准差（n ≥ 2）、案例级 bootstrap 95% CI（固定随机种子，默认 1000 次重采样）。
- **最差案例分析**：每个标签 DSC 最低与 HD95 最高的案例，附 TP/FP/FN 叠加图；3D 体积显示最后一轴上错误最多的切片。
- **基线与候选对比**（`segreport compare`）：在同一真值上配对比较 A、B 两组预测，给出逐标签逐指标的配对均值、Δ = B − A、配对 bootstrap 95% CI、胜/负/平与未定义计数，以及 A/B 并排的退化案例。
- **单文件离线 HTML**：图表为内联 SVG，叠加图为 base64 内嵌 PNG；无脚本、无外部字体或资源请求。
- **可选原生 DOCX / PDF 导出**：`--export docx,pdf` 在原有 HTML、CSV、JSON 之旁写出可编辑 Word 文档和/或直接生成的 PDF，不改动 HTML 本身。
- **中英文报告**（`--lang en|zh`），默认英文。
- **CSV + JSON** 输出（`metrics.csv`、`summary.csv`、`metrics.json`）便于二次分析。
- **确定性合成演示**：`segreport demo` 几秒内生成 2D/3D 数据、两份单报告和一份对比报告。
- **真实公开数据案例**：[`examples/kvasir_seg`](examples/kvasir_seg) 在 Kvasir-SEG 息肉数据上训练小型 U-Net 并用 `report`/`compare` 评测。除原始的一次 A/B 观察外，还做了 3 个训练种子的 2×2×2 全因子（24 次）与 A/B 的 5 折交叉验证（10 次），用来检查波动与归因；Precision/HD95 的不稳定结果以及原始增强在本设定下的负向主效应都据实记录在 [`docs/CASE_STUDY_KVASIR.md`](docs/CASE_STUDY_KVASIR.md)。数据、权重与预测不入库，数据集仅限研究与教育用途。

## 安装

需要 Python 3.10 及以上。

```bash
pip install segreport
```

默认从 PyPI 安装最新发布版，包含 `segreport` 命令；PNG 与 NIfTI 输入无需额外安装。要读取 DICOM SEG 掩码，安装可选依赖：

```bash
pip install "segreport[dicom]"
```

如需写出原生 DOCX 与 PDF，再安装导出可选依赖：

```bash
pip install "segreport[export]"
```

两个可选依赖可以同时安装：`pip install "segreport[dicom,export]"`。

如需基于源码开发（`dev` 可选依赖包含可选读取器与测试工具）：

```bash
git clone https://github.com/Archon033/segreport.git
cd segreport
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS / Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

## 快速开始（演示）

```bash
segreport demo --out demo_out --lang zh
```

输出：

| 路径 | 内容 |
| --- | --- |
| `demo_out/report_2d.html` | 2D 报告：6 个案例 × 2 个标签（256×256 PNG，间距 0.25 mm） |
| `demo_out/report_3d.html` | 3D 报告：4 个案例 × 1 个标签（64×64×48 NIfTI，间距 1×1×2.5 mm） |
| `demo_out/report_compare.html` | 2D 对比报告：基线 A 为上面的 `pred`，候选 B 为另一组受控扰动 `pred_b` |
| `demo_out/2d/report/` | 2D 运行的 `metrics.csv`、`summary.csv`、`metrics.json`、`overlays/` |
| `demo_out/2d/compare/` | 2D 对比运行的 `compare.csv`、`compare.json`、`overlays/`，以及同内容的 `compare.html` |
| `demo_out/3d/report/` | 3D 运行的同类文件 |
| `demo_out/2d/gt|pred/`、`demo_out/3d/gt|pred/` | 生成的合成掩码 |

原始报告与对比报告都可以在 HTML 之外额外导出原生 DOCX 和/或 PDF。它们属于可选的 `export` 依赖，HTML 仍是默认且主要保证的呈现形式：

```bash
segreport report --gt data/gt --pred data/pred --out out --export docx,pdf
segreport compare --gt data/gt --pred-a baseline --pred-b candidate --out out_compare --lang zh --export pdf --pdf-font /path/to/NotoSerifSC-Regular.ttf
```

输出的 `report.docx` / `report.pdf`（或 `compare.docx` / `compare.pdf`）写在同一个输出目录。详见下文“原生 DOCX 与 PDF 导出”。

演示预测是对真值的受控扰动（缺块、过分割、平移、空预测、假阳性），**不是**模型输出；报告首屏会明确标注。对比演示里的 B 也是受控扰动：在缺块、过分割上更接近真值，在平移案例上故意更差，用来同时展示改善与退化；它不是训练得到的模型。

## 评测自己的预测

```bash
segreport report \\
  --gt data/gt --pred data/pred --out out \\
  --images data/images \\
  --labels 1,2 --ignore 255 \\
  --spacing 0.25,0.25 \\
  --top-k 5 --bootstrap 1000 --seed 0 --lang en
```

### 输入约定

- **配对**：按相对路径去掉扩展名配对，例如 `gt/case_01.png` 对 `pred/case_01.png`，`gt/sub/a.nii.gz` 对 `pred/sub/a.nii.gz`，`gt/sub/a.dcm` 对 `pred/sub/a.dcm`。递归扫描；缺失或多余掩码直接报错，不静默跳过。
- **同一次运行只允许一种模态**：全部 PNG、全部 NIfTI 或全部 DICOM SEG，混用会被拒绝。
- **PNG 掩码**：2D 单通道整数图（模式 `1`、`L`、`I`、`I;16`、`P`）。RGB / RGBA 文件被拒绝。支持 0..65535 的标签；更大的标签请用 NIfTI。
- **NIfTI 掩码**：严格 3D、整数 dtype；间距从文件头读取，GT 与预测必须一致（相对容差 0.1%）；方向/仿射差异仅记为警告，不做重采样。
- **DICOM SEG 掩码**（可选 `dicom` 依赖，需要 `pydicom`）：`.dcm` 文件必须是 DICOM Segmentation Storage 对象，分割类型 `BINARY`、模态 `SEG`、原生未压缩像素；FRACTIONAL/概率图、压缩或封装像素、RTSTRUCT 及其他 SOP 类会被拒绝。单帧按 2D 评测；多帧必须是完整、等距的堆叠，并沿切片法向重建为体积。标签取整数 `SegmentNumber`，不使用段文本猜映射。像素间距、方向和切片位置从头信息读取，单位为毫米；段重叠、缺帧、非等距都会报错。GT 与预测（以及 compare 中的 A/B）必须在形状、间距、方向、原点和切片位置上完全一致（容差内），不做重采样或重定向。各层切片原点相对首层只能沿切片法向位移；出现面内漂移的倾斜或剪切堆叠会被拒绝。
- **2D 间距**：`--spacing row,col`，单位毫米；不传时按 1×1 像素假设并在报告中标注（此时距离单位为像素）。NIfTI 与 DICOM SEG 运行禁止传 `--spacing`。
- **底图**（可选）：仅支持 2D PNG 运行；RGB/RGBA 图，尺寸与掩码相同，转换为 RGB 后用作叠加图背景；每个案例都必须有对应图片。
- **标签**：`--labels` 指定前景标签 id（逗号分隔）；不传时自动取 GT 与预测中所有非零、非 ignore 标签的并集。出现 `--labels` 之外的非零标签会报错，而不是静默忽略。标签 0 是背景，不得列在 `--labels` 中。
- **`--ignore`**：在计算任何指标前，这些标签被移除（视为背景）。

### 命令行

```text
segreport report --gt GT_DIR --pred PRED_DIR --out OUT_DIR
                 [--images IMG_DIR] [--labels 1,2] [--ignore 255]
                 [--spacing ROW,COL] [--top-k 5] [--bootstrap 1000]
                 [--seed 0] [--lang en|zh]
segreport compare --gt GT_DIR --pred-a PRED_A --pred-b PRED_B --out OUT_DIR
                 [--images IMG_DIR] [--labels 1,2] [--ignore 255]
                 [--spacing ROW,COL] [--top-k 5] [--bootstrap 1000]
                 [--seed 0] [--lang en|zh]
segreport demo --out OUT_DIR [--lang en|zh]
segreport --version
```

退出码：`0` 成功，`1` 数据/校验错误，`2` 命令行用法错误。

### 输出文件

| 文件 | 内容 |
| --- | --- |
| `report.html` | 自包含报告（内联 CSS、内联 SVG 图表、base64 叠加图），无需联网。 |
| `metrics.csv` | 每行一个「案例 × 标签」：计数、六项指标、未定义原因。数值保留 6 位小数；未定义为空。 |
| `summary.csv` | 每行一个「标签 × 指标」：均值、标准差、bootstrap CI、有定义数、未定义数。 |
| `metrics.json` | 同样的数据，外加配置、标签、间距、警告、备注、工具版本。 |
| `overlays/*.png` | 最差案例叠加图，同时内嵌在 HTML 中。 |

### 原生 DOCX 与 PDF 导出

HTML 仍是主要输出，且内容不变。安装可选的导出依赖后，在 `report` 或 `compare` 上加 `--export`：

```bash
segreport report --gt data/gt --pred data/pred --out out --export docx,pdf
segreport report --gt data/gt --pred data/pred --out out --lang zh --export pdf --pdf-font /path/to/NotoSerifSC-Regular.ttf
segreport compare --gt data/gt --pred-a baseline --pred-b candidate --out out_compare --export docx
```

| 文件 | 内容 |
| --- | --- |
| `report.docx` / `compare.docx` | 原生可编辑 Word 文档（需要 `export` 可选依赖中的 `python-docx`）：真实标题层级、原生表格、带替代文本的内嵌图片。 |
| `report.pdf` / `compare.pdf` | 直接生成的 PDF（需要 `export` 可选依赖中的 `ReportLab`），文本可选择复制、子集嵌入字体与图片。 |

- 单报告保持六个编号章节（摘要、图表、最差案例、逐例指标、方法与复现、局限）；`compare` 保持四个章节（配对摘要、并排 A/B 的退化画廊、逐例配对、方法/局限/复现）。文字、数字、表格与叠加图都与 HTML 报告来自同一份评测数据。
- 叙述部分用 A4 纵向，宽表（逐例表及对比摘要/配对表）用横向页。表头跨页重复。PDF 摘要按组保持完整：每个标签的标题、指标表与紧随其后的空案例说明在分页时一起移动；对比摘要表后紧跟的说明同理。
- **DOCX 分页（v0.3.3）：**用 Microsoft Word 2021 实际检查真实报告时，发现小结表会跨页、后面的说明会沦为下一页的孤儿；对比摘要最后的说明甚至被单独放进一张空白纵向页。现在小结表作为一个整体与紧随其后的说明保持在一起，尾注留在同一横向节；大型逐例表仍可跨页并重复表头。DOCX 与 PDF 不是 HTML 排版的逐像素复制品，这次 DOCX 修复不改动 PDF 版式。
- 英文 PDF 使用 matplotlib 随依赖附带的 DejaVu Serif 字体。中文 PDF 需要支持中日韩的 TrueType 字体：自动探测常见系统字体，或显式传入 `--pdf-font 路径`。若缺少合适字体或字形覆盖不足，导出会给出可操作的错误，不留下半成品原生文件。DOCX 以 Unicode 保存文本并设置东亚字体供 Word 排版，不嵌入字体。
- 导出是可选且延迟导入的。请求的后端不可用时，命令在开始评测前失败，并提示 `pip install "segreport[export]"`。`--pdf-font` 只能与 PDF 导出一起使用。`--export` 接受逗号分隔的 `docx` 和/或 `pdf`。
- `segreport demo` 仍只生成 HTML/CSV/JSON。原生导出不取代自包含 HTML；PDF 是普通 PDF，不宣称是经过认证的 tagged / 无障碍 PDF。

## 对比两组预测（compare）

已有基线 A 和候选 B，想在**同一批真值、同一批案例**上回答“B 到底哪里好了、哪里坏了”，用 `compare`：

```bash
segreport compare --gt data/gt --pred-a runs/baseline --pred-b runs/candidate --out out_compare \
  --labels 1,2 --spacing 0.25,0.25 --top-k 5 --bootstrap 1000 --seed 0 --lang zh
```

A 是基线，B 是候选，差值统一为 Δ = B − A。

![中文对比报告](docs/screenshots/compare_2d.png)

<sub>由 `segreport demo` 生成的中文 2D 对比报告全页截图（合成演示数据）。英文版见 [`compare_2d_en.png`](docs/screenshots/compare_2d_en.png)。</sub>

- **只比两边都有定义的案例**：某个指标在 A 或 B 上未定义，该案例就不进入这个指标的配对均值、CI 与胜负计数，但按“仅 A 有定义 / 仅 B 有定义 / 两边都未定义”分别计数并显示。
- **配对差值的 95% CI**：对案例做有放回重采样（默认 1000 次，随机种子 0），每次重采样保持同一案例的 A、B 成对；n_pairs < 2 或 `--bootstrap 0` 时不给区间。
- **方向**：DSC、IoU、Precision、Recall 越高越好；HD95、ASD 越低越好。所以 ΔHD95 为负表示 B 的边界距离更小。
- **胜 / 负 / 平**：按 Δ 与 0 的严格比较计数，不设容差；Δ == 0 才算持平，极小的浮点差异也会被计为一方更好，方向随指标翻转。
- **退化画廊**：每个标签按 ΔDSC 最低、ΔHD95 最高各取前 `--top-k` 个两边都有定义的配对；A、B 的叠加图并排、共用同一份真值，图注给出 A/B 指标与 Δ。3D 时每一侧各自取最后一轴上错误最多的切片并标注。若实际变差的案例不足 k 个，排名仍会列出最低/最高的差值，它们可能是 0（持平）甚至改善，请看符号。
- **校验**：GT、A、B 必须同为 PNG 或同为 NIfTI，案例集合完全一致；每个案例内三者形状、间距必须一致；`--images` 只支持 2D；`--labels` 不传时取 GT、A、B 非零非 ignore 标签的并集，声明之外的前景标签报错并指出是哪一侧。

| 文件 | 内容 |
| --- | --- |
| `compare.html` | 论文风自包含对比报告：1 摘要（逐标签配对统计）、2 退化案例（A/B 并排）、3 逐例配对指标、4 方法与口径、5 限制。 |
| `compare.csv` | 每行一个「标签 × 指标」：n_pairs、mean_a、mean_b、mean_delta、CI、胜/负/平、三类未定义计数。 |
| `compare.json` | 同样的汇总，加上每个配对案例 A、B 的六项指标、Δ 与未定义原因、画廊选中的案例、配置与警告。 |
| `overlays/*.png` | 退化画廊的 A/B 叠加图，同时内嵌在 HTML 中。 |

传入 `--export docx`、`--export pdf` 或 `--export docx,pdf`，即可在输出目录同时得到 `compare.docx` 和/或 `compare.pdf`。也可参见上文“原生 DOCX 与 PDF 导出”。

完整定义、胜负方向与并列规则见 [`docs/METRICS.md`](docs/METRICS.md)。

## 真实公开数据案例：Kvasir-SEG 息肉分割

[`examples/kvasir_seg`](examples/kvasir_seg) 在公开的 Kvasir-SEG（1000 张内镜图 + 1000 张掩码）上评测真实的模型预测，使用的是同一个 **482,737 参数**的小型 U-Net。最初的一次配对比较采用固定 800/200 案例级划分（随机种子 0），只比较两种配置：

- **A**：BCE，15 epochs，无增强；
- **B**：BCE + soft Dice，25 epochs，水平/垂直翻转与 90° 旋转增强。

![Kvasir-SEG 实测对比报告首屏](docs/screenshots/kvasir_compare.png)

v0.3.0 的证据加强研究保持同一模型、优化器、输入分辨率与阈值，另外做了：

- 原划分上的完整 **2×2×2 全因子**：BCE 对 BCE + 1.0×soft Dice、15 对 25 epochs、原始翻转/rot90 增强关对开，每个配置用训练种子 0、1、2（共 24 次）；
- **5 折交叉验证**：确定性地划成五个互斥的 200 例测试折（第 0 折就是原测试集），每次用其余 800 例训练，A、B 均用训练种子 0（共 10 次）。

原始单次观察的实测（200 个测试案例；Windows + RTX 4070，torch 2.11.0+cu128；内镜无物理间距，HD95/ASD 单位为 256×256 网格上的像素）：

| 指标 | n_pairs | A 均值 | B 均值 | Δ = B − A | 配对 95% CI | B 更好 / A 更好 / 持平 |
| --- | --- | --- | --- | --- | --- | --- |
| DSC（越高越好） | 200 | 0.5491 | 0.6817 | **+0.1326** | [+0.0978, +0.1692] | 140 / 57 / 3 |
| HD95（px，越低越好） | 196 | 58.1454 | 59.7378 | +1.5924 | [−4.4135, +7.3222] | 105 / 91 / 0 |
| ASD（px，越低越好） | 196 | 23.1402 | 20.5715 | −2.5687 | [−5.3210, +0.0264] | 119 / 77 / 0 |

B 在那一次运行中的重叠指标明显更好（DSC、IoU、Recall、Precision 的配对 Δ 95% CI 都不跨 0），**但边界指标没有同步变好**：平均 HD95 反而略高且 CI 跨 0；B 虽然在 105/196 对里 HD95 更低，但少数大幅变差的案例把均值拉高。真实叠加图显示，B 在部分案例中产生了远离病灶的红色假阳性小岛；有一个案例 B 的 DSC 从 0.0263 大幅提升到 0.7442，HD95 却从 39.00 px 恶化到 154.90 px。

新增的 34 次运行表明，DSC 的提升方向可重复，但幅度不可用一个数概括：三个训练种子的 B−A 在 +0.0743 到 +0.2726 之间（均值 +0.1598，样本 SD 0.1019），5 折交叉验证的 ΔDSC 全部为正（逐折 +0.0639 到 +0.2736；合并 OOF +0.1300，CI [+0.1158, +0.1436]）。全因子分解在本设定下显示：延长训练（对 DSC 的主效应 +0.1035）与 soft Dice（+0.0977）有正向贡献，而原始增强的主效应为**负**（DSC −0.0489，三个种子方向一致）。Precision 与 HD95 没有稳定收益。这些只是来自 3 个种子、一个小模型、一个数据集的描述性结果；配置 110（Dice、25 epochs、无增强）在同一测试划分上观测最好，但尚未经独立确认。完整六项指标、逐种子/逐折结果、归因、负面结果与限制见 [`docs/CASE_STUDY_KVASIR.md`](docs/CASE_STUDY_KVASIR.md)。

> 这是单个数据集、482,737 参数小型 U-Net 的小型研究，不是 SOTA 或临床证据。只研究了 3 个训练种子，并固定取最后一个 epoch、不用测试集选模；但同一测试集被反复用于比较多个配置，区间为描述性（没有 p 值或多重比较校正），增强的负面结果只适用于本设定。数据、权重与原始预测 PNG 不入库，仓库只提交 `results/` 中的指标表、报告、叠加图与紧凑的研究聚合表。

## 指标与口径

完整定义、公式和空集决策表见 [`docs/METRICS.md`](docs/METRICS.md)。简要版：

- **DSC** = 2TP / (2TP + FP + FN)；**IoU** = TP / (TP + FP + FN)；**Precision** = TP / (TP + FP)；**Recall** = TP / (TP + FN)。
- **HD95 / ASD** 使用表面像素/体素（前景减去其 4/6 邻域腐蚀结果），带间距的欧氏距离变换，两个方向的表面距离合并后：HD95 取第 95 百分位，ASD 取均值；单位 mm（2D 假设间距时为像素）。
- **两边都空**：DSC = IoU = 1，HD95 = ASD = 0；Precision/Recall 未定义。
- **GT 空、预测非空**：Precision = 0；Recall、HD95、ASD 未定义。
- **预测空、GT 非空**：Recall = 0；Precision、HD95、ASD 未定义。
- **未定义值**不进入聚合，但逐指标计数；报告会说明每个值未定义的原因。
- **聚合**：只对有定义的值求均值；n ≥ 2 时给出样本标准差（ddof=1）和案例级 bootstrap 95% CI；最差案例排序并列时按案例 id 打破平局。

## 报告内容

页头包含生成时间（UTC）、工具版本、输入类型、标签、间距（假设时明确标注）、可选备注（`demo` 使用）与警告。正文为六个编号章节：

1. 摘要：逐标签均值、标准差、95% CI、有定义数、未定义数与空 GT/空预测案例数。
2. 图表：重叠指标与边界距离（带 95% CI 误差棒）、DSC 分布箱线图、DSC 与 GT 前景大小散点图。
3. 最差案例：每个标签 DSC 最低与 HD95 最高，附 TP（灰）/ FP（红）/ FN（蓝）叠加图；3D 显示最后一轴上错误最多的切片并标注（如 `切片 23/48`）。
4. 逐例指标：计数、全部六项指标与未定义原因。
5. 方法与口径：指标定义与完整复现命令。
6. 限制与适用范围。

版式是单栏论文/技术报告风：暖纸底、衬线正文、等宽数字、细分隔线，一个暗红强调色只用于章节号；无渐变、无阴影、无脚本、无外部资源。颜色与字体 token、禁用清单以及用 Impeccable 检测和 Playwright 截图复核的方法见 [`docs/STYLE.md`](docs/STYLE.md)。

## 限制

- 不做重采样、配准或方向校正；形状不一致、间距不一致直接报错。NIfTI 的仿射/方向差异仅警告；DICOM SEG 的间距、方向、原点或切片位置差异直接报错，且只支持沿切片法向的规则网格：切片原点相对首层的位移必须纯沿法向，出现面内漂移的倾斜或剪切堆叠会被拒绝。
- 不做模型推理，预测按原样评测。
- 2D PNG 间距由 `--spacing` 给定；不传时假设 1×1 像素并明确标注。
- DICOM 支持只是分割掩码的窄读取器，不是通用 DICOM 阅片器、PACS 客户端或转换器；已用程序构造的对象与公开 IDC 的 3 个接受的小型研究 SEG 验证（四段 HCC、单段纵隔、斜向脑部堆叠）。另有 3 个 IDC 对象因稀疏分段、段重叠或 FRACTIONAL 类型按契约被拒绝。这 6 个文件按小体量选取，不是随机抽样，且是研究导出而非医院 PACS/厂商原始输出；真实厂商变体、压缩 SEG、大体积性能与临床验证仍未测试。详见 [`docs/REAL_WORLD_TRIAL.md`](docs/REAL_WORLD_TRIAL.md)。
- HD95/ASD 依赖上述表面定义；其他工具（如 DeepMind surface-distance、medpy）口径可能不同，在单像素厚结构上尤其明显。
- 3D 叠加图只展示一张切片，用于快速排查，不是完整的 3D 查看器。
- 对比模式的配对 CI 只描述被评测的配对案例。若 A、B 的未定义情况不同（例如候选更常输出空掩码），配对均值只代表两边都有定义的子集，需结合未定义计数阅读。
- 演示数据是合成的，不能作为模型能力证据。segreport 是研究与工程工具，不是医疗器械。

## 开发

```bash
pip install -e ".[dev]"
pytest            # 266 个测试，无需联网
python -m build   # 在 dist/ 生成 sdist 与 wheel
```

CI（`.github/workflows/ci.yml`）在 Ubuntu 上用 Python 3.10、3.11、3.12、3.13，以及 Windows、macOS 的 Python 3.12 运行完整测试。独立构建任务只构建一次 sdist/wheel、用 twine 检查元数据，再由新任务把**构建产物 wheel** 连同 `[dicom,export]` 安装进全新 venv，冒烟测试 CLI、可选依赖导入与原生导出。CJK PDF 测试字体会在各系统上提供，下载的字体校验 SHA-256。GitHub Actions 固定到提交。依赖升级暂不自动开版本更新 PR，由维护者按所有受支持的 Python 版本人工复核。

```text
src/segreport/
  cli.py            命令行与退出码
  config.py         RunConfig 数据类
  pipeline.py       发现数据 -> 指标 -> 分析 -> 报告数据包
  compare.py        配对比较：配对统计、配对 bootstrap、退化排序
  metrics.py        DSC/IoU/Precision/Recall/HD95/ASD 与表面距离
  analysis.py       bootstrap CI、汇总、最差案例选择
  io/               配对、PNG、NIfTI、可选 DICOM SEG、掩码加载
  report/           i18n、图表、渲染、演示、可选 DOCX/PDF 导出后端、HTML 模板（含 compare 渲染与共享样式）
examples/kvasir_seg/  Kvasir-SEG 真实案例：下载、训练、预测、评测脚本与 results/
docs/               DESIGN.md、METRICS.md、STYLE.md、CASE_STUDY_KVASIR.md、DESIGN_FAQ.md、RELEASING.md、BACKLOG.md
tests/              266 个 pytest 测试
```

## 文档

- [`docs/DESIGN_FAQ.md`](docs/DESIGN_FAQ.md)：设计问答、指标与数据流讲解、实现细节与实测记录。
- [`docs/CASE_STUDY_KVASIR.md`](docs/CASE_STUDY_KVASIR.md)：真实数据案例、失效分析与结论边界。
- [`docs/STYLE.md`](docs/STYLE.md)：报告视觉规范；[`docs/RELEASING.md`](docs/RELEASING.md)：版本发布与 PyPI 可信发布配置。

## 路线图

各版本变化记录在 [`CHANGELOG.md`](CHANGELOG.md)；正在考虑的方向及其进入条件列在 [`docs/BACKLOG.md`](docs/BACKLOG.md)。

## 许可证

`segreport` 源代码采用 MIT 许可证（见 [`LICENSE`](LICENSE)）。`examples/kvasir_seg/results/` 中的 35 张叠加 PNG、3 份内嵌叠加图的 HTML 报告，以及 `docs/screenshots/kvasir_compare.png`，均源自公开 [Kvasir-SEG 数据集](https://datasets.simula.no/kvasir-seg/)的真实内镜帧。这些素材不适用本仓的 MIT 许可，仍受原数据集使用条款约束，仅供**非商业科研与教学演示（research and educational purposes only）**，严禁用于临床诊断。原条款允许的二次使用须保留 Jha et al. (2020) 的文献引用和 Simula 署名；公开可下载及注明引用本身并不授予再分发权。

权利人可[提交 Issue](https://github.com/Archon033/segreport/issues/new) 要求移除；维护者将立即下架相关展示并替换为合成示例。

完整引用和 BibTeX 见[第三方素材声明](THIRD_PARTY_NOTICES.md#kvasir-seg-citation)。
