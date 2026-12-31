# Kvasir-SEG 真实案例（segreport 示例）

在公开的 **Kvasir-SEG** 息肉分割数据上训练小型 U-Net，用 segreport 的 `report` 与 `compare` 做真实数据评测。最初是一次 A/B 配对观察；v0.3.0 在同一示例内补做了可续跑的 **2³ 全因子 × 3 训练种子（24 次）** 与 **5 折互斥 CV × {A,B}（10 次）** 共 34 次训练，用来拆开损失 / 训练轮数 / 增强的混杂并量化训练与划分随机性。完整的结果、逐案例错误分析与限制见 [`docs/CASE_STUDY_KVASIR.md`](../../docs/CASE_STUDY_KVASIR.md)；研究派生表口径见 [`results/study/README.md`](results/study/README.md)；这里只放怎么跑和实测摘要。

> 数据、训练权重、预测 PNG 与原始训练日志都被 `.gitignore` 排除；仓库只提交 `results/` 里的指标表、报告与叠加图等派生结果（其中 `results/study/` 为小型聚合 CSV/JSON）。**这是一个很小的案例研究，不是 SOTA，也不是基准榜单或临床验证；实验结论只限本数据、本模型与本协议。**

## 环境

- Python 3.10+，先在仓库根目录安装 segreport：`pip install -e ".[dev]"`。
- PyTorch **只在这个示例里需要**，不是 segreport 的依赖。见 `requirements.txt`；本次实测用 Windows 11 + Python 3.12.14 + `torch 2.11.0+cu128`（CUDA 12.8）+ 单张 NVIDIA GeForce RTX 4070 12 GB（`pip install "torch==2.11.0+cu128" --index-url https://download.pytorch.org/whl/cu128`）。没有 NVIDIA GPU 时改装对应平台的 CPU wheel，脚本会自动用 CPU，速度慢很多；本案例未在 CPU 上计时或验证 34 次研究的稳定性。
- 评测通过子进程调用 **editable 安装**的 `segreport` 控制台脚本（本次为 `.venv/Scripts/segreport.exe`，版本 0.2.2）；`study.py` 会自动定位同 venv 的脚本，也可用 `SEGREPORT` 环境变量覆盖。

## 原始单次 A/B 一键复现（行为与路径不变）

````bash
cd examples/kvasir_seg
python download_data.py     # 下载约 46 MB 到 data/，CRC + 1000 图/1000 掩码校验
python train.py --mode a    # 基线 A（配置 000）：BCE，15 epochs，无增强
python train.py --mode b    # 候选 B（配置 111）：BCE + 1.0×soft Dice，25 epochs，水平/垂直翻转 + rot90
bash run_eval.sh            # 预测 200 个测试案例并生成 report A、report B、compare
````

Windows 上 `bash` 可用 Git Bash；虚拟环境未激活时：

````bash
PYTHON=/path/to/segreport/.venv/Scripts/python.exe SEGREPORT=/path/to/segreport/.venv/Scripts/segreport.exe bash run_eval.sh
````

`LANG_REPORT=en bash run_eval.sh` 可把报告语言换成英文（默认 zh）。下载脚本支持 `--force` 重新下载；训练脚本可加 `--cpu` 强制 CPU，`--seed` 默认 0（在原始 CLI 中同时充当划分种子与训练种子，行为保持）。注意重新运行原始命令会覆盖 `runs/a`、`runs/b`、`eval/pred_*` 与 `results/report_*`；证据加强研究只写独立的 `runs/study/`、`eval/study/`、`results/study/`，不覆盖它们。

## 证据加强研究（34 次运行）

从仓库根目录或 `examples/kvasir_seg` 均可（脚本用自身绝对位置定位），推荐使用项目 venv 的 python：

````bash
.venv/Scripts/python.exe examples/kvasir_seg/study.py status
.venv/Scripts/python.exe examples/kvasir_seg/study.py run --workers 2
.venv/Scripts/python.exe examples/kvasir_seg/study.py evaluate   # 可选：只重建缺失的 segreport 报告/OOF，不训练
.venv/Scripts/python.exe examples/kvasir_seg/study.py aggregate  # 可选：只从已保存日志/预测/report JSON 重算 results/study
````

Linux/macOS 将 `.venv/Scripts/python.exe` 换成 `.venv/bin/python`。也可以进入 `examples/kvasir_seg` 后直接 `python -u study.py run --workers 2`（本次实际执行方式，cwd 为该目录）。

- **协议**：固定 split seed 0。研究 A：原 800/200 划分 × 训练种子 0,1,2 × 完整 2×2×2 全因子 8 配置 = 24 次；配置三位编码 `(dice, epochs, augment)`：`dice` 0=BCE、1=BCE+1.0×soft Dice；`epochs` 0=15、1=25；`augment` 0=off、1=原 flip/rot90 增强。`000` 就是原预设 A，`111` 就是原预设 B。研究 B：对同一 `numpy.random.default_rng(0).permutation(1000)` 的连续 200 例块做 5 个互斥测试折（第 0 折等于原测试集），每折其余 800 例训练，固定训练种子 0，每折 A、B 各一次 = 10 次。合计 34 次，全部真实训练/预测/评测，无旧权重替代。
- **种子**：训练种子在模型创建前一次性固定 torch/numpy/python 随机状态，从而同时固定初始化、DataLoader 训练顺序与 Python 随机增强；`cudnn.deterministic=True`、`benchmark=False`。split seed 只决定案例划分；日志分别记录 `split_seed` 与 `train_seed`。其它设置保持：256×256、batch 8、Adam lr 1e-3、阈值 0.5、小型 U-Net base 16（482,737 参数）、无调度/早停、只取最后 epoch、无后处理。模型结构与默认行为未改。
- **可续跑**：`run` 先检查每个 run 的 `model.pt` + 匹配日志 + 恰好 200 张预测 PNG + 有效 segreport `metrics.json`；已有完整产物则跳过训练/预测/评测，只补缺失部分与后续 compare/OOF/聚合。中断后重跑同一命令即可，不会重复启动已完成的 run。本次批次一次跑完，未触发续跑。
- **并行与实测稳定性**：`--workers` 允许 1（串行，默认）或 2。本次在 RTX 4070 12 GB 上实测 `--workers 2` 全程稳定：34 个子任务全部 exit 0、无 OOM；每训练进程日志中的 CUDA 峰值已分配显存均为 732,017,152 字节（约 0.68 GiB），双进程训练时用 `nvidia-smi` 抽查到总显存约 3.57 / 12.0 GiB、GPU 利用率 94–99%。并发会争用 GPU/CPU，使单次训练比单进程时慢（同设置旧单进程日志 A 53.07 s / B 99.57 s；本次重叠运行时 A 93.18 s / B 162.56 s），没有做完整串行对照来量化加速比。显存较小、其它 torch/CUDA/CPU 环境请用 `--workers 1`；其它环境未验证 2 worker。
- **实际耗时**：`execution.json` 记录 34 次训练+各自预测+report 全部完成于 `2026-12-24T06:35:17Z–07:17:14Z`，墙钟 **41 分 57 秒（2517 s）**；剩余配对 compare、OOF 与聚合使派生表在 `07:18:38Z` 落盘（约 43 分 21 秒总计）。34 次训练循环合计 4246.86 s（单次 58.58–171.88 s），推理合计 64.14 s（单次 1.52–2.27 s）。耗时只代表本机本次批次。
- **每次评测**：200 张留出 0/1 预测经 `segreport report --labels 1 --top-k 5 --bootstrap 1000 --seed 0 --lang zh`（不传 `--images`/`--spacing`，HD95/ASD 为 256×256 网格像素）；每个训练种子的 A vs B 与每折 A vs B 经 `segreport compare` 配对；CV 的 1000 张 OOF 预测拼接后再整体跑 report/compare。派生表由 `aggregate` 从保存日志/预测/segreport JSON 重算，不手工改数。

## 脚本与产物

| 路径 | 作用 |
| --- | --- |
| `download_data.py` | 从 datasets.simula.no 下载 Kvasir-SEG 到 `data/`，校验 CRC、1000 张图像与 1000 张同名掩码。 |
| `train.py` | 固定划分（split seed 0，800/200）训练轻量 U-Net；CLI 保留 `--mode a/b`、预设与输出路径 `runs/<a|b>/model.pt`、`train_log.json`、`runs/split.json`。可配置训练循环抽取为 `train_run(...)`（epochs、dice_weight、augment、train_seed、split_seed 等），供 `study.py` 调用；默认数值行为与原实现逐张量一致。 |
| `predict.py` | 加载 checkpoint，在留出的 200 张图上以阈值 0.5 输出 0/1 PNG；可同时导出二值化 GT、256×256 RGB 底图和推理日志。CLI 行为与文件路径不变，核心抽取为可配置的 `predict_run(...)`（test_ids、阈值、输出与日志路径等）。 |
| `run_eval.sh` | 未改动；依次调用 `predict.py`（A、B）与 `segreport report` / `compare`，生成原始单次产物。 |
| `study.py` | **新增**。34 次研究运行的清单、确定性 5 折、`run`（续跑、最多 2 个独立子进程，训练→预测→report，随后 compare/OOF/聚合）、`run-one`、`evaluate`、`aggregate`、`status`。 |
| `tests/test_study.py` | **新增**。8 项轻量自检：34 运行/配置编码与预设对应、5 折确定性/互斥/第0折等于原划分、因子效应公式（加性/二阶/三阶合成）、种子级汇总 ddof=1 SD、3 种子效应聚合、compare JSON 字段解析、SD/t 区间辅助、CPU 合成 64×64 图像小回合 `train_run→predict_run`。 |
| `runs/`（忽略） | 原始 `a/`、`b/` 权重/日志/划分未动；`runs/study/runs/<run_id>/` 存每次的 `model.pt`、`train_log.json`、`pred_log.json`，`logs/<run_id>.log`、`execution.json`、`status.json`。 |
| `eval/`（忽略） | 原始 `gt/`、`pred_a/`、`pred_b/`、`images/` 保留；`eval/study/pred/<run_id>/`（200 PNG）、`gt/fold<k>/`、`reports/<run_id>/`、`compares/`、`oof/` 为研究输出。 |
| `results/`（提交） | 原始 `report_a/`、`report_b/`、`compare/` 的 HTML+CSV+JSON+overlays 与顶层 HTML 副本；**新增** `results/study/`：聚合 CSV/JSON 与口径说明 README（详见下）。 |

`results/study/` 文件：`runs.csv/.json`（34 行逐运行元数据与六指标）、`config_summary.csv/.json`（8 配置均值/样本 SD/逐种子值）、`ab_paired_by_seed.csv/.json` 与 `ab_paired_summary.csv/.json`（逐种子配对与跨种子汇总）、`factorial_effects.csv/.json`（7 效应 × 6 指标）、`cv_folds.csv/.json`、`cv_paired.csv/.json`、`cv_summary.csv/.json`、`cv_oof_paired.csv/.json`（逐折/OOF）、`study_manifest.json`（协议、环境、执行会话与耗时）。字段、公式与口径见 [`results/study/README.md`](results/study/README.md)。

## 关键口径

- 划分是**我们自己固定**的案例级随机 800/200（Kvasir-SEG 未提供本案例所用的划分）；原始 A、B 与最终评测共用同一测试集，测试集没有用于挑选模型，只保存最后一个 epoch。研究 B 的 5 折来自同一 `default_rng(0).permutation`，fold 0 就是原测试集，其余 4 折是原训练集内的互斥 200 例块；每折只用未参与训练的 800 例拟合。OOF 是 5 套折模型各预测自己留出的 200 例后拼接，不是单模型预测全部 1000 例。
- 掩码：原图 RGB JPG → `convert("L")` → `>127` 二值化 → 最近邻缩到 256×256；图像双线性缩到 256×256。推理与评测都在这个 256×256 网格上。
- 原始 B 相对 A 同时改变了损失（加入 Dice）、训练轮数（25 vs 15）和增强（翻转/旋转），所以**原始的 B − A 差异不能归因于单一因素**；新增的全因子把三者拆开后显示：epochs 25 与 soft Dice 对重叠指标有正向均值贡献，而原始增强在本设定下六项指标的平均主效应均为负，详见案例研究与 `factorial_effects.*`。这是本数据/本小模型/本预算下的平均结果，不外推为增强普遍有害。
- 内镜无物理间距，评测不传 `--spacing`，HD95/ASD 单位为像素，报告把 1×1 间距标为“假设”。
- Precision、HD95、ASD 只在预测非空的案例上有定义（空预测时未定义并计数）；DSC/IoU/Recall 对空预测仍有定义，Recall=0。配对比较只使用两方法都有定义的配对，因此各指标 `n_pairs` 可能小于 200/1000。
- 指标、配对 Δ（B − A）、配对 bootstrap CI、胜负方向与未定义计数的精确定义见 [`docs/METRICS.md`](../../docs/METRICS.md)。Bootstrap CI 是给定已训练模型对后的案例级描述区间，不包含训练种子波动，也不是 p 值；未做多重比较校正。研究中的 t 区间也只是 3 个种子估计的 df=2 描述性参考。

## 实测摘要

### 原始单次观察（split seed 0、训练种子 0；产物在 `results/report_a`、`report_b`、`compare`，未覆盖）

| 方案 | DSC 均值 | HD95（px）均值 | 空预测数 |
| --- | --- | --- | --- |
| A：BCE，15 epochs，无增强（配置 000） | 0.5491 | 58.06 | 3 / 200 |
| B：BCE + Dice，25 epochs，翻转/旋转（配置 111） | 0.6817 | 59.56 | 2 / 200 |

配对 ΔDSC = +0.1326，95% CI [+0.0978, +0.1692]，B 更好/A 更好/持平 = 140/57/3；ΔHD95 = +1.5924 px，95% CI [−4.4135, +7.3222]，方向是越低越好。完整表格、置信区间与真实最差叠加图分析见 [案例研究](../../docs/CASE_STUDY_KVASIR.md)。这是**单次训练**的结果；重构后独立重训的 `fac-t0-cfg000` / `fac-t0-cfg111` 与旧权重逐张量相等、200 张预测逐字节相同，但下表显示它只是种子波动中的一个点。

### 34 次证据加强研究的关键实测

**A/B 配对 ΔDSC（B − A，同一划分与训练种子配对）**：

| 设置 | ΔDSC 点估计（各次） | 汇总（跨种子为样本 SD） |
| --- | --- | --- |
| 原固定划分 × 训练种子 0 / 1 / 2 | +0.1326 / +0.0743 / +0.2726 | 均值 **+0.1598**，SD **0.1019**（范围 0.0743–0.2726），3/3 种子为正 |
| 5 折 CV（训练种子 0）第 0–4 折 | +0.1326 / +0.0639 / +0.2736 / +0.0822 / +0.0975 | 5/5 折为正；OOF（1000 例）**+0.1300**，95% CI [+0.1158, +0.1436] |

**8 配置在 3 个训练种子上的均值 ± 样本 SD（ddof=1；原固定 200 例留出集）**：

| 配置 | 损失 / epochs / 增强 | DSC | HD95 (px) | ASD (px) |
| --- | --- | --- | --- | --- |
| 000 (A) | BCE / 15 / off | 0.5307 ± 0.1108 | 63.2958 ± 7.0401 | 24.8685 ± 1.5149 |
| 001 | BCE / 15 / on | 0.4791 ± 0.1127 | 69.3319 ± 6.5956 | 28.1431 ± 1.4424 |
| 010 | BCE / 25 / off | 0.6805 ± 0.0480 | 60.5657 ± 4.0457 | 21.2634 ± 2.5306 |
| 011 | BCE / 25 / on | 0.6138 ± 0.0484 | 62.0144 ± 10.8672 | 22.6564 ± 4.4439 |
| 100 | BCE+Dice / 15 / off | 0.6644 ± 0.0178 | 64.9812 ± 7.9338 | 22.3840 ± 2.4049 |
| 101 | BCE+Dice / 15 / on | 0.6184 ± 0.0317 | 69.1564 ± 4.8956 | 24.9849 ± 2.3301 |
| 110 | BCE+Dice / 25 / off | **0.7217 ± 0.0233** | **57.8371 ± 4.4089** | **19.7437 ± 1.7021** |
| 111 (B) | BCE+Dice / 25 / on | 0.6906 ± 0.0130 | 62.6698 ± 3.2351 | 21.8950 ± 1.3184 |

（Precision、Recall、IoU 的完整六指标见 `results/study/config_summary.csv`；110 是同一测试集上的事后观测最优，没有独立确认集，不能当作已验证的最佳配置。）

**全因子主效应（分析单位 = 3 个训练种子的效应估计；均值 ± 跨种子样本 SD；正值对 HD95/ASD 表示更差）**：

| 因素（高 vs 低） | ΔDSC | ΔIoU | ΔRecall | ΔPrecision | ΔHD95 (px) | ΔASD (px) |
| --- | --- | --- | --- | --- | --- | --- |
| dice：BCE+1.0×Dice vs BCE | +0.0977 ± 0.0618 | +0.0947 ± 0.0549 | +0.1215 ± 0.0904 | +0.0220 ± 0.0280 | −0.1409 ± 4.8364 | −1.9810 ± 1.6250 |
| epochs：25 vs 15 | +0.1035 ± 0.0347 | +0.1069 ± 0.0277 | +0.0990 ± 0.1035 | +0.0603 ± 0.0621 | −5.9196 ± 3.4351 | −3.7055 ± 0.9791 |
| augment：on vs off | **−0.0489 ± 0.0048** | −0.0504 ± 0.0061 | −0.0353 ± 0.0081 | −0.0346 ± 0.0035 | **+4.1232 ± 0.1214** | **+2.3549 ± 0.0673** |

- epochs 延长是三项中对 DSC/IoU/ASD 最一致的正向贡献（3/3 种子；DSC 与 IoU 的 df=2 t 区间不含 0，HD95 点估计全为负但区间跨 0）；Dice 对 DSC/IoU/Recall 三个种子估计全正但跨种子变异较大，对 Precision/HD95 不明确；**原增强在本设定下六项指标的平均主效应全部不利且 3/3 种子方向一致**——这是负面结果，只适用于本协议，不能外推为增强普遍有害。交互大多小或不确定：dice:epochs 对 DSC 为 −0.0387 ± 0.0297（3/3 种子为负，提示收益递减）；dice:augment 对 DSC 为 +0.0103 ± 0.0034（3/3 正但很小，且 Dice 开/关两种情况下增强的条件效应仍都为负）。全部 42 个主/交互效应、逐种子估计与区间见 `factorial_effects.csv`。
- Precision、HD95 没有显示稳定收益：种子 2 的 B−A Precision 为 −0.0192，CV 第 2 折 B 更差 −0.0522（95% CI [−0.0903, −0.0143]）；HD95 在因子种子间 −4.5493 / +1.5924 / +2.7767 px 混合，CV 五折 Δ 全部区间跨 0，OOF +0.1673 px（CI [−2.2436, +2.6144]）。ASD 方向较一致（因子种子 −2.57 到 −3.10 px，OOF −2.0197 px，CI [−3.1081, −1.0419]），但折间 CI 多数跨 0、幅度小，只算温和的描述性信号，不称“显著改善”。
- **CV 稳定性**：DSC 上 B 的 5 折均值 0.7077、折间样本 SD 0.0166（范围 0.6817–0.7245），A 为 0.5777 ± 0.0922（范围 0.4285–0.6530）；IoU 与 Recall 也方向一致且 B 折间 SD 更小（完整六指标见 `cv_summary.csv`）。A 的空预测较多（因子种子 2 的 000/001 为 20/26 例；CV 共 23/1000 OOF 预测为空），B 为 3/1000；空预测使 Precision/HD95/ASD 的定义集合随运行变化，需连同 `n_pairs` 与未定义计数解读。

完整逐指标表格（六指标均值/样本 SD/逐种子值、逐种子 A/B 配对与胜负平、42 行因子效应、逐折配对与 OOF）见 [案例研究](../../docs/CASE_STUDY_KVASIR.md) 第 5–8 节；原始表为 `results/study/*.csv` / `*.json`。**限制**：仅 3 个训练种子、1 个数据集、1 种 482,737 参数的小 U-Net、固定 256 分辨率与 0.5 阈值、无早停/选模/后处理/TTA；CV 每折仅训练种子 0 且折间不独立，fold 0 即原测试集；固定测试集被重复用于 8 配置比较，没有独立确认集或外部验证；bootstrap/t 区间是描述性的，无 p 值、无多重比较校正。数字不可用于临床结论或商业宣称。

## 自检

````bash
# 仓库根目录；只跑本示例的轻量自检（纯算术 + 4 张合成 64×64 图 CPU 小回合；不读真实数据、不需要 GPU、不训练真实模型）
.venv/Scripts/python.exe -m pytest examples/kvasir_seg/tests -q
# 本次实测：8 passed
````

完整仓库测试与原始 `run_eval.sh` 流程由集成阶段统一运行；研究批次后 `study.py status` 显示 34/34 训练、权重、预测与报告齐全；`aggregate` 可从保存产物重算 `results/study`。

## 许可与引用

`segreport` 源代码采用 MIT 许可证（见 [`LICENSE`](../../LICENSE)）。`examples/kvasir_seg/results/` 中的 35 张叠加 PNG、3 份内嵌叠加图的 HTML 报告，以及 `docs/screenshots/kvasir_compare.png`，均源自公开 [Kvasir-SEG 数据集](https://datasets.simula.no/kvasir-seg/)的真实内镜帧。这些素材不适用本仓的 MIT 许可，仍受原数据集使用条款约束，仅供**非商业科研与教学演示（research and educational purposes only）**，严禁用于临床诊断。原条款允许的二次使用须保留 Jha et al. (2020) 的文献引用和 Simula 署名；公开可下载及注明引用本身并不授予再分发权。

权利人可[提交 Issue](https://github.com/Archon033/segreport/issues/new) 要求移除；维护者将立即下架相关展示并替换为合成示例。

官方数据源由 Simula Research Laboratory 托管；数据来源署名：Simula Research Laboratory / Vestre Viken Health Trust。引用数据或基于该数据的实验结果时，请使用以下文献：

> Debesh Jha, Pia H. Smedsrud, Michael A. Riegler, Pål Halvorsen, Thomas de Lange, Dag Johansen, and Håvard D. Johansen. “Kvasir-SEG: A Segmented Polyp Dataset.” In *MultiMedia Modeling (MMM 2020)*, Lecture Notes in Computer Science 11962, pp. 451–462. Springer, Cham, 2020. [DOI: 10.1007/978-3-030-37734-2_37](https://doi.org/10.1007/978-3-030-37734-2_37).

完整引用和 BibTeX 见[第三方素材声明](../../THIRD_PARTY_NOTICES.md#kvasir-seg-citation)。逐文件清单见 [IMAGE_INVENTORY.md](IMAGE_INVENTORY.md)。本仓声明不代表已取得单独的书面再分发授权；如对拟议的再使用或再分发有疑问，请先联系数据发布方。
