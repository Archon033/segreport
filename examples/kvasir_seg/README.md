# Kvasir-SEG 真实案例（segreport 示例）

在公开的 **Kvasir-SEG** 息肉分割数据上训练两个小型 U-Net，用 segreport 的 `report` 与 `compare` 做真实数据评测。完整的结果、逐案例错误分析与限制见 [`docs/CASE_STUDY_KVASIR.md`](../../docs/CASE_STUDY_KVASIR.md)；这里只放怎么跑。

> 数据集仅限研究与教育用途；商业使用需向发布方申请书面许可。请引用 Jha et al., *Kvasir-SEG: A Segmented Polyp Dataset*, MMM 2020。数据、训练权重和预测 PNG 都被 `.gitignore` 排除；仓库只提交 `results/` 里的指标表、报告与叠加图等派生结果。**很小的案例研究，不是 SOTA，也不是消融实验。**

## 环境

- Python 3.10+，先在仓库根目录安装 segreport：`pip install -e ".[dev]"`。
- PyTorch **只在这个示例里需要**，不是 segreport 的依赖。见 `requirements.txt`；本次实测用 Windows + `torch 2.11.0+cu128` + RTX 4070（`pip install "torch==2.11.0+cu128" --index-url https://download.pytorch.org/whl/cu128`）。没有 NVIDIA GPU 时改装 CPU wheel，脚本会自动用 CPU，速度慢很多；本案例未在 CPU 上计时。

## 一键复现

```bash
cd examples/kvasir_seg
python download_data.py     # 下载约 46 MB 到 data/，CRC + 1000 图/1000 掩码校验
python train.py --mode a    # 基线 A：BCE，15 epochs，无增强
python train.py --mode b    # 候选 B：BCE + soft Dice，25 epochs，水平/垂直翻转 + 90° 旋转
bash run_eval.sh            # 预测 200 个测试案例并生成 report A、report B、compare
```

Windows 上 `bash` 可用 Git Bash；虚拟环境未激活时：

```bash
PYTHON=/path/to/segreport/.venv/Scripts/python.exe SEGREPORT=/path/to/segreport/.venv/Scripts/segreport.exe bash run_eval.sh
```

`LANG_REPORT=en bash run_eval.sh` 可把报告语言换成英文（默认 zh）。下载脚本支持 `--force` 重新下载；训练脚本可加 `--cpu` 强制 CPU。

## 脚本与产物

| 路径 | 作用 |
| --- | --- |
| `download_data.py` | 从 datasets.simula.no 下载 Kvasir-SEG 到 `data/`，校验 CRC、1000 张图像与 1000 张同名掩码。 |
| `train.py` | 固定划分（种子 0，800/200）、训练轻量 U-Net（482,737 参数）；写 `runs/<a|b>/model.pt`、`train_log.json` 和 `runs/split.json`。 |
| `predict.py` | 加载某个 checkpoint，在固定测试集的 200 张图上以阈值 0.5 输出 0/1 PNG；可同时导出二值化 GT、256×256 的 RGB 底图和 JSON 推理日志。 |
| `run_eval.sh` | 依次调用 `predict.py`（A、B）与 `segreport report` / `segreport compare`。 |
| `runs/`（忽略） | 权重、划分与训练/推理日志。 |
| `eval/`（忽略） | `gt/`、`pred_a/`、`pred_b/`、`images/`，每个 200 张 PNG。 |
| `results/`（提交） | `report_a/`、`report_b/`、`compare/` 各自的 HTML + CSV + JSON + overlays，以及 `run_eval.sh` 在顶层复制的三份 HTML（副本被 git 忽略）。 |

## 关键口径

- 划分是**我们自己固定**的案例级随机 800/200（Kvasir-SEG 未提供本案例所用的划分）；A、B、最终评测共用同一测试集，测试集没有用于挑选模型，只保存最后一个 epoch。
- 掩码：原图 RGB JPG → `convert("L")` → `>127` 二值化 → 最近邻缩到 256×256；图像双线性缩到 256×256。推理与评测都在这个 256×256 网格上。
- B 相对 A 同时改变了损失（加入 Dice）、训练轮数（25 vs 15）和增强（翻转/旋转），所以差异不能归因于单一因素。
- 内镜无物理间距，评测不传 `--spacing`，HD95/ASD 单位为像素，报告把 1×1 间距标为“假设”。
- 指标、配对 Δ（B − A）、配对 bootstrap CI、胜负方向与未定义计数的精确定义见 [`docs/METRICS.md`](../../docs/METRICS.md)。

## 实测摘要

| 方案 | DSC 均值 | HD95（px）均值 | 空预测数 |
| --- | --- | --- | --- |
| A：BCE，15 epochs，无增强 | 0.5491 | 58.06 | 3 / 200 |
| B：BCE + Dice，25 epochs，翻转/旋转 | 0.6817 | 59.56 | 2 / 200 |

配对 ΔDSC = +0.1326，95% CI [+0.0978, +0.1692]，B 更好/A 更好/持平 = 140/57/3；ΔHD95 = +1.5924 px，95% CI [−4.4135, +7.3222]，方向是越低越好。完整表格、置信区间与真实最差叠加图分析见 [案例研究](../../docs/CASE_STUDY_KVASIR.md)。

## 许可与引用

Kvasir-SEG 仅限研究与教育用途，商业使用需书面许可。引用：Jha, D., Smedsrud, P.H., Riegler, M.A., Halvorsen, P., de Lange, T., Johansen, D., Johansen, H.D. *Kvasir-SEG: A Segmented Polyp Dataset.* MMM 2020.
