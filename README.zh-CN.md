# segreport

把分割预测结果变成一份**自包含的 HTML 评测报告**：逐标签指标、bootstrap 置信区间、最差案例错误叠加图，以及 CSV / JSON 表格。

很多评测脚本只给出一个平均 Dice。`segreport` 面向训练之后的环节：显式处理边界情况（空真值、空预测、ignore 标签、配对缺失），用案例级 bootstrap 量化不确定性，并把需要优先排查的错误案例做成可离线打开的画廊，方便贴在 PR、论文附录或个人作品集里。

> 状态：v0.1.0，尚未发布到 PyPI，目前从源码安装。演示数据是合成的（预测是真值的受控扰动），不是模型输出。

![论文风格的中文 2D 评测报告](docs/screenshots/report_2d.png)

<sub>由 `segreport demo --out demo_out --lang zh` 生成的中文 2D 报告全页截图（v0.2 论文/技术报告版式，合成演示数据）。英文版见 [`report_2d_en.png`](docs/screenshots/report_2d_en.png)。</sub>

## 功能

- **输入**：2D 单通道 PNG 标签图与 3D NIfTI（`.nii` / `.nii.gz`）体积；整数标签；按相对路径去扩展名配对。
- **指标**（逐标签 one-vs-rest）：DSC、IoU、Precision、Recall、HD95、ASD。
- **明确的边界规则**：空真值、空预测、ignore 标签；未定义值不进入聚合，但会计数并说明原因。
- **聚合**：均值、样本标准差（n ≥ 2）、案例级 bootstrap 95% CI（固定随机种子，默认 1000 次重采样）。
- **最差案例分析**：每个标签 DSC 最低与 HD95 最高的案例，附 TP/FP/FN 叠加图；3D 体积显示最后一轴上错误最多的切片。
- **单文件离线 HTML**：图表为内联 SVG，叠加图为 base64 内嵌 PNG；无脚本、无外部字体或资源请求。
- **中英文报告**（`--lang en|zh`），默认英文。
- **CSV + JSON** 输出（`metrics.csv`、`summary.csv`、`metrics.json`）便于二次分析。
- **确定性合成演示**：`segreport demo` 几秒内生成 2D/3D 数据与两份报告。

## 安装

需要 Python 3.10 及以上。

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
| `demo_out/2d/report/` | 2D 运行的 `metrics.csv`、`summary.csv`、`metrics.json`、`overlays/` |
| `demo_out/3d/report/` | 3D 运行的同类文件 |
| `demo_out/2d/gt|pred/`、`demo_out/3d/gt|pred/` | 生成的合成掩码 |

演示预测是对真值的受控扰动（缺块、过分割、平移、空预测、假阳性），**不是**模型输出；报告首屏会明确标注。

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

- **配对**：按相对路径去掉扩展名配对，例如 `gt/case_01.png` 对 `pred/case_01.png`，`gt/sub/a.nii.gz` 对 `pred/sub/a.nii.gz`。递归扫描；缺失或多余掩码直接报错，不静默跳过。
- **同一次运行只允许一种模态**：全部 PNG 或全部 NIfTI，混用会被拒绝。
- **PNG 掩码**：2D 单通道整数图（模式 `1`、`L`、`I`、`I;16`、`P`）。RGB / RGBA 文件被拒绝。支持 0..65535 的标签；更大的标签请用 NIfTI。
- **NIfTI 掩码**：严格 3D、整数 dtype；间距从文件头读取，GT 与预测必须一致（相对容差 0.1%）；方向/仿射差异仅记为警告，不做重采样。
- **2D 间距**：`--spacing row,col`，单位毫米；不传时按 1×1 像素假设并在报告中标注（此时距离单位为像素）。NIfTI 运行禁止传 `--spacing`。
- **底图**（可选）：仅支持 2D PNG 运行；RGB/RGBA 图，尺寸与掩码相同，转换为 RGB 后用作叠加图背景；每个案例都必须有对应图片。
- **标签**：`--labels` 指定前景标签 id（逗号分隔）；不传时自动取 GT 与预测中所有非零、非 ignore 标签的并集。出现 `--labels` 之外的非零标签会报错，而不是静默忽略。
- **`--ignore`**：在计算任何指标前，这些标签被移除（视为背景）。

### 命令行

```text
segreport report --gt GT_DIR --pred PRED_DIR --out OUT_DIR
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

1. 页头：生成时间（UTC）、工具版本、输入类型、标签、间距（假设时明确标注）、可选备注（`demo` 使用）与警告。
2. 逐标签摘要表：均值、标准差、95% CI、有定义数、未定义数、空 GT/空预测案例数。
3. 图表：重叠指标与边界距离（带 95% CI 误差棒）、DSC 分布箱线图、DSC 与 GT 前景大小散点图。
4. 最差案例：每个标签 DSC 最低与 HD95 最高，附 TP（灰）/ FP（红）/ FN（蓝）叠加图；3D 显示最后一轴上错误最多的切片并标注（如 `切片 23/48`）。
5. 逐例指标表：计数、全部指标、未定义原因。
6. 方法、限制与完整复现命令。

版式是单栏论文/技术报告风：暖纸底、衬线正文、等宽数字、细分隔线，一个暗红强调色只用于章节号；无渐变、无阴影、无脚本、无外部资源。颜色与字体 token、禁用清单以及用 Impeccable 检测和 Playwright 截图复核的方法见 [`docs/STYLE.md`](docs/STYLE.md)。

## 限制

- 不做重采样、配准或方向校正；形状不一致、间距不一致直接报错；仿射/方向差异仅警告。
- 不做模型推理，预测按原样评测。
- 2D PNG 间距由用户给定；不传时假设 1×1 像素并明确标注。
- HD95/ASD 依赖上述表面定义；其他工具（如 DeepMind surface-distance、medpy）口径可能不同，在单像素厚结构上尤其明显。
- 3D 叠加图只展示一张切片，用于快速排查，不是完整的 3D 查看器。
- 演示数据是合成的，不能作为模型能力证据。segreport 是研究与工程工具，不是医疗器械。

## 开发

```bash
pip install -e ".[dev]"
pytest            # 82 个测试，无需联网
python -m build   # 在 dist/ 生成 sdist 与 wheel
```

CI（`.github/workflows/ci.yml`）在 Ubuntu 上使用 Python 3.11/3.12 运行测试并构建分发包。

```text
src/segreport/
  cli.py            命令行与退出码
  config.py         RunConfig 数据类
  pipeline.py       发现数据 -> 指标 -> 分析 -> 报告数据包
  metrics.py        DSC/IoU/Precision/Recall/HD95/ASD 与表面距离
  analysis.py       bootstrap CI、汇总、最差案例选择
  io/               配对、PNG、NIfTI、掩码加载
  report/           i18n、图表、渲染、演示、HTML 模板
docs/               DESIGN.md、METRICS.md、ORAL_DEFENSE.md、BACKLOG.md
tests/              82 个 pytest 测试
```

## 路线图

v0.1.0 刻意不做的想法记录在 [`docs/BACKLOG.md`](docs/BACKLOG.md)；没有具体需求不进入版本。

## 许可证

MIT，见 [`LICENSE`](LICENSE)。
