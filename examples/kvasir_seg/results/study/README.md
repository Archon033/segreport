# Kvasir-SEG 证据加强研究：派生结果说明

本目录只包含**小型聚合表**（CSV/JSON），不含数据、权重、逐例 PNG、原始训练日志或 HTML。它们由 [`study.py`](../../study.py) 的 `aggregate` 从被 git 忽略的 `runs/study/`（checkpoint、训练/推理日志）与 `eval/study/`（每次运行的 200 张预测 PNG 与 segreport 原始 JSON）重算得到。协议全貌、数值解读、限制见 [案例研究](../../../../docs/CASE_STUDY_KVASIR.md)；运行方式见 [示例 README](../../README.md)。

## 协议速查

- 固定 split seed **0**；训练种子 **0,1,2**（因子部分）或 **0**（CV 部分）。训练种子固定参数初始化、DataLoader 打乱顺序与 Python 随机增强；split seed 只决定案例划分。
- 2×2×2 全因子共 8 配置，配置编号三位依次为 `dice`、`epochs`、`augment`：
  - dice: 0 = BCE；1 = BCE + 1.0 × soft Dice；
  - epochs: 0 = 15；1 = 25；
  - augment: 0 = off；1 = 原实现的水平/垂直翻转 + rot90。
  - `000` 即原预设 A，`111` 即原预设 B。原划分 × 3 训练种子 × 8 配置 = **24 runs**。
- 5 折案例级 CV：同一 `numpy.random.default_rng(0).permutation(1000)` 的连续 200 例块为测试折；第 0 折与原测试集完全相同，其余 4 折来自原 800 例训练集；每折用其余 800 例训练。每折 A/B 各一次，训练种子 0：5×2 = **10 runs**。合计 **34 runs**。
- 其它设置不变：小型 U-Net（base 16，482,737 参数）、输入 256×256、batch 8、Adam lr 1e-3、无调度/早停、只取最后 epoch、sigmoid 阈值 0.5、无后处理。每次训练只保存最后权重，留出案例从未用于选模型。
- 每次运行的 200 例留出预测都经子进程调用 editable 安装的 `segreport report`（labels=1、bootstrap 1000、seed 0）；配对比较调用 `segreport compare`。内镜无物理间距，未传 `--spacing`，HD95/ASD 单位为 256×256 网格像素。

## 文件

| 文件 | 行/条目 | 内容 |
| --- | --- | --- |
| `runs.csv` / `runs.json` | 34 次运行 | 逐运行元数据（part、split_kind、split_seed、train_seed、fold、config_id、因素水平、n_train、n_test、硬件、耗时、GPU 峰值分配、空预测数）与 segreport 的六指标 `_mean`、`_sd`（跨案例）、`_n`、`_n_undefined`、`_ci_low`、`_ci_high`。 |
| `config_summary.csv` / `.json` | 8 配置 | 固定原划分、每个因子配置在训练种子 0,1,2 上的六指标：逐种子运行均值、均值、**样本 SD（ddof=1）**、min/max、各指标有定义案例数。 |
| `ab_paired_by_seed.csv` / `.json` | 3 种子 × 6 指标 | 每个训练种子上 `segreport compare` 的 A=000 vs B=111 配对结果：n_pairs、mean_a、mean_b、mean_delta、bootstrap 95% CI、B 更好/A 更好/持平及未定义计数。 |
| `ab_paired_summary.csv` / `.json` | 6 指标 | 跨 3 个训练种子的配对 Δ 汇总：delta_mean、delta_sd（ddof=1）、min/max、逐种子 Δ、正/负/零种子数；胜负平为各种子计数之和。 |
| `factorial_effects.csv` / `.json` | 7 效应 × 6 指标 | 全因子主效应（dice、epochs、augment）、二阶交互（dice:epochs、dice:augment、epochs:augment）与三阶交互。 |
| `cv_folds.csv` / `.json` | 5 折 × A/B | 每折留出 200 例上 A/B 各自的六指标均值、跨案例 SD、n、bootstrap CI、空预测数与训练耗时。 |
| `cv_paired.csv` / `.json` | 5 折 × 6 指标 | 每折 A vs B 的 segreport 配对 Δ、CI、胜负平、未定义计数。 |
| `cv_summary.csv` / `.json` | A/B × 6 指标 | CV 汇总：5 个折均值的均值/样本 SD/min/max/逐折值/各折有定义数，以及合并 OOF（1000 例）的 segreport report 均值、SD、n、bootstrap CI；JSON 还含 OOF 配对。 |
| `cv_oof_paired.csv` / `.json` | 6 指标 | 合并 OOF A vs B 的 segreport compare：每例只由没见过该例的折模型预测。 |
| `study_manifest.json` | — | 协议、因子编码、环境、计时汇总、每次运行索引与执行会话（worker 数、每个子任务退出码/墙钟）；`generated_at_utc` 是聚合时间。 |

## 统计口径与注意

- 所有均值/default 均为实际保存的预测经 segreport 计算后直接汇总；没有手工改数或四舍五入后参与再计算（导出时保留 6 位小数；OOF 与配对 CI 来自 segreport 自身）。
- **每配置的 SD 是 3 个训练种子运行均值之间的样本 SD（ddof=1）**，不是 200 个案例之间的 SD；后者在 `runs.csv` 的 `<metric>_sd`。3 个种子的 SD 本身很不稳定，只描述训练随机性量级。
- **因子效应**：对每个训练种子，记 8 个格子中某指标运行均值为 y(cell)，则对因子集合 S 的效应为 `(1/4) * Σ_cell sign_S(cell) * y(cell)`，其中 sign 是对应位为 1 取 +、为 0 取 − 的乘积。主效应=高水平均值−低水平均值（对其余因子平均）；交互效应=条件效应之差的一半。正值表示命名因子取高编码时该指标更高：对 DSC/IoU/Precision/Recall 正值有利，对 HD95/ASD 正值表示更差（负值有利）。`estimate_mean` 是三个种子估计的均值，`sd_across_seeds` 为样本 SD，`ci95_t_*` 是 df=2 的 t 区间，仅作描述性波动参考，不是显著性检验。
- **配对 Δ** 始终为 B − A（或因子对比的高−低），来自 segreport `compare`；方向列 `higher_is_better` / `lower_is_better` 对 HD95/ASD 为越低越好，胜负计数按方向定义。CI 是案例级配对 bootstrap 1000 次（seed 0）的描述性区间，不是 p 值；未做多重比较校正。
- Precision、HD95、ASD 只在预测非空的案例上有定义；空预测时未定义（DSC/IoU/Recall 仍有定义，空预测 Recall=0）。因此这些指标的运行均值基于略有差异的有定义案例集合，详见每次运行的 `*_n` / `*_n_undefined`。
- OOF 汇总把 5 折各自的 200 张留出预测拼成 A、B 各 1000 张，再整体跑 segreport report/compare；每一例都只被未在其上训练的折模型预测一次。折模型共有 5 套（每折 A/B），不是单一模型在 1000 例上的预测。

## 重算

在仓库根目录、使用已安装 segreport 与 torch 的项目 venv：

```bash
# 只从已保存的 runs/study 日志、eval/study 预测与 segreport JSON 重算本目录全部 CSV/JSON
.venv/Scripts/python.exe examples/kvasir_seg/study.py aggregate
# 若删了 eval/study/reports、compares 或 oof：只重跑 segreport，不重训
.venv/Scripts/python.exe examples/kvasir_seg/study.py evaluate
# 完整/续跑：已有 checkpoint+日志+200 张预测+report 的运行会跳过
.venv/Scripts/python.exe examples/kvasir_seg/study.py run --workers 2
```

Linux/macOS 将 `.venv/Scripts/python.exe` 换成 `.venv/bin/python`。`run --workers 2` 仅在本案例的 RTX 4070 12 GB 上实测；显存不足时用 `--workers 1`。若要完全从原始数据重建，还需先按示例 README 准备 Kvasir-SEG 数据与 torch。原始产物均被 `.gitignore` 排除（`examples/kvasir_seg/runs/`、`eval/`），本目录是唯一提交的 study 派生结果。
