# segreport

**Turn segmentation masks into an error-analysis report you can present with confidence.**

`segreport` is an offline CLI for **medical image segmentation researchers and graduate students**. It goes beyond one mean Dice score: inspect each label's metrics with bootstrap confidence intervals, then open the worst cases and see where the prediction over-segmented, missed a region or failed on an empty mask. Use it for lab meetings, a thesis or paper appendix, and model-iteration reviews.

Bring 2D PNG masks, 3D NIfTI volumes or optional native DICOM SEG. Get a **self-contained HTML report** plus CSV/JSON, or add native **DOCX/PDF** exports. No account, upload, model inference or network connection is needed to read the result.

![Python](https://img.shields.io/badge/python-3.10–3.13-blue) ![License](https://img.shields.io/badge/license-MIT-green) ![Status](https://img.shields.io/badge/status-v0.3.3%20%C2%B7%20pre--1.0-informational)

> **Status:** v0.3.3, pre-1.0. Research/engineering software, not a medical device. The hosted demos use synthetic, controlled perturbations of ground truth — not model predictions.

### See the output first

| Open in your browser | What it shows |
| --- | --- |
| **[English 2D report](https://archon033.github.io/segreport/demo/en/report_2d.html)** · [中文报告](https://archon033.github.io/segreport/demo/zh/report_2d.html) | Per-label summary, charts and worst-case overlays |
| **[English comparison](https://archon033.github.io/segreport/demo/en/report_compare.html)** · [中文对比](https://archon033.github.io/segreport/demo/zh/report_compare.html) | Baseline A vs candidate B: where B improved and where it regressed |

![English 2D evaluation report in the paper-style layout](https://archon033.github.io/segreport/screenshots/report_2d_en.png)

<sub>Full-page v0.3.3 screenshot of `segreport demo --out demo_out --lang en` (synthetic demo data). [Chinese screenshot](https://archon033.github.io/segreport/screenshots/report_2d.png).</sub>

### Try it in 30 seconds

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |    macOS/Linux: source .venv/bin/activate
pip install "segreport[dicom,export]"   # or pip install segreport for PNG/NIfTI HTML, CSV and JSON only
segreport demo --out demo_out --lang en  # use --lang zh for Chinese
# Open demo_out/report_2d.html, demo_out/report_3d.html or demo_out/report_compare.html
```

The demo is deterministic and synthetic; it is not evidence of model quality. Ready for your own masks? Jump to [Evaluate your own predictions](#evaluate-your-own-predictions).

### Who is it for — and when is it not enough?

- **Good fit:** you have ground-truth and predicted segmentation masks and need to explain model behaviour beyond an aggregate score, compare two iterations on the same cases, or hand a reviewer an offline report with methods and failure examples.
- **Not the right tool for:** training or running models, serving as an official challenge leaderboard implementation, replacing a PACS/viewer or DICOM converter, image registration, or any clinical diagnosis or treatment decision. `segreport` does not resample or reorient masks and does not add clinical validation.
- **Need help or a format that is missing?** [Ask a usage question](https://github.com/Archon033/segreport/discussions) or [open a feedback issue](https://github.com/Archon033/segreport/issues/new/choose). Please never upload patient data or identifiable medical images to GitHub.

**Evidence, not just claims:** the metric definitions and empty-case rules are [written down and tested](docs/METRICS.md); read the [real public-data trial](docs/REAL_WORLD_TRIAL.md) (six small non-random IDC DICOM SEG research objects: three accepted, three explicitly rejected) and the [Kvasir-SEG study](docs/CASE_STUDY_KVASIR.md), including unstable boundary metrics and a negative augmentation effect. **v0.3.3** adds real Microsoft Word 2021 review and fixes for DOCX table/notes pagination; it adds no metrics or input formats.

## Features

- **Inputs**: 2D single-channel PNG label maps and 3D NIfTI (`.nii` / `.nii.gz`) volumes, integer labels, paired by relative path without extension. Optional DICOM SEG input (native uncompressed BINARY segmentation objects) is available through the `dicom` extra.
- **Metrics** (per label, one-vs-rest): DSC, IoU, Precision, Recall, HD95, ASD.
- **Explicit edge-case rules** for empty ground truth / empty prediction / ignore labels. Undefined values never enter aggregates, but they are counted and explained.
- **Aggregates**: mean, sample SD (n >= 2), and a case-level bootstrap 95% CI with a fixed seed (default 1000 resamples).
- **Worst-case analysis**: lowest-DSC and highest-HD95 cases per label, with TP/FP/FN overlays. For 3D volumes the slice along the last axis with the most errors is shown.
- **Baseline vs candidate comparison** (`segreport compare`): paired, per-label, per-metric comparison of prediction sets A and B on the same ground truth, with paired means, Δ = B − A, a paired bootstrap 95% CI, win/tie counts, undefined counts, and A/B side-by-side degradation cases.
- **One offline HTML file**: charts are inline SVG, overlays are embedded base64 PNGs; no scripts, no fonts or assets fetched from the network.
- **Optional native DOCX / PDF exports**: `--export docx,pdf` writes an editable Word document and/or a directly produced PDF alongside the unchanged HTML, CSV and JSON.
- **English / Chinese** report (`--lang en|zh`).
- **CSV + JSON** outputs (`metrics.csv`, `summary.csv`, `metrics.json`) for further analysis.
- **Deterministic synthetic demo**: `segreport demo` generates 2D and 3D cases, both single reports and a comparison report in a few seconds.
- **Real public-data case study**: [`examples/kvasir_seg`](examples/kvasir_seg) trains small U-Nets on Kvasir-SEG polyps and evaluates them with `report` and `compare`. Beyond the original single A/B observation, a 2×2×2 factorial study across three training seeds (24 runs) and a 5-fold cross-validation of A/B (10 runs) examine variability and attribution. Results, including the unstable Precision/HD95 effects and the negative main effect of the original augmentation in this setup, are in [`docs/CASE_STUDY_KVASIR.md`](docs/CASE_STUDY_KVASIR.md). Data, weights and predictions are not committed; the dataset is for research and education only.

## Install

Requires Python 3.10+.

```bash
pip install segreport
```

This installs the published release from PyPI, including the `segreport` command. PNG and NIfTI inputs need nothing else. To read DICOM SEG masks, add the optional extra:

```bash
pip install "segreport[dicom]"
```

To write native DOCX and PDF files, add the export extra:

```bash
pip install "segreport[export]"
```

Both extras can be combined: `pip install "segreport[dicom,export]"`.

To work from a source checkout instead (the `dev` extra includes the optional readers and test tools):

```bash
git clone https://github.com/Archon033/segreport.git
cd segreport
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS / Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

## Quick start (demo)

```bash
segreport demo --out demo_out --lang zh
```

Outputs:

| Path | What |
| --- | --- |
| `demo_out/report_2d.html` | 2D report, 6 cases x 2 labels (256x256 PNG, spacing 0.25 mm) |
| `demo_out/report_3d.html` | 3D report, 4 cases x 1 label (64x64x48 NIfTI, spacing 1x1x2.5 mm) |
| `demo_out/report_compare.html` | 2D comparison report: baseline A is `pred`, candidate B is a second perturbation set `pred_b` |
| `demo_out/2d/report/` | `metrics.csv`, `summary.csv`, `metrics.json`, `overlays/` for the 2D run |
| `demo_out/2d/compare/` | `compare.csv`, `compare.json`, `overlays/` for the 2D comparison, plus an identical copy of `compare.html` |
| `demo_out/3d/report/` | same files for the 3D run |
| `demo_out/2d/gt|pred/`, `demo_out/3d/gt|pred/` | the generated synthetic masks |

The demo predictions are controlled perturbations of the ground truth (missing part, over-segmentation, shift, empty prediction, false positive). They are **not** model outputs; the report says so on the first screen. In the comparison demo, B is also a controlled perturbation, not a trained model: it is closer to the truth on the missing-part and over-segmented cases and deliberately worse on the shifted case, so both improvement and regression are shown.

## Evaluate your own predictions

```bash
segreport report \\
  --gt data/gt --pred data/pred --out out \\
  --images data/images \\
  --labels 1,2 --ignore 255 \\
  --spacing 0.25,0.25 \\
  --top-k 5 --bootstrap 1000 --seed 0 --lang en
```

### Input contract

- **Pairing**: masks are matched by relative path without the extension. `gt/case_01.png` pairs with `pred/case_01.png`; `gt/sub/a.nii.gz` pairs with `pred/sub/a.nii.gz`; `gt/sub/a.dcm` pairs with `pred/sub/a.dcm`. Files are found recursively. Missing or extra masks are an error, not silently skipped.
- **One modality per run**: all masks are PNG, all are NIfTI or all are DICOM SEG; mixing is rejected.
- **PNG masks**: 2D single-channel integer images (modes `1`, `L`, `I`, `I;16`, `P`). RGB / RGBA files are rejected. Labels 0..65535 are supported; use NIfTI for larger label ids.
- **NIfTI masks**: strictly 3D, integer dtype. Spacing is read from the header and must agree between GT and pred (relative tolerance 0.1%). Orientation/affine differences are reported as warnings; nothing is resampled.
- **DICOM SEG masks** (optional `dicom` extra, requires `pydicom`): `.dcm` files that are DICOM Segmentation Storage objects with segmentation type `BINARY`, modality `SEG` and native (uncompressed) pixel data. Fractional/probability maps, compressed or encapsulated pixels, RTSTRUCT and other SOP classes are rejected. A single frame is evaluated as 2D; multiple frames must form a complete, regularly spaced stack that is rebuilt into a volume along the slice normal. Each label is the integer `SegmentNumber`; segment text is not used for label mapping. Pixel spacing, direction and slice positions come from the DICOM geometry in millimetres; overlapping segments, missing frames or irregular spacing are errors. GT and pred (and A/B in compare) must have identical shape, spacing, orientation, origin and slice positions; there is no resampling or reorientation. Slice origins must advance purely along the slice normal: in-plane drift between levels (tilted or sheared stacks) is rejected.
- **2D spacing**: `--spacing row,col` in millimetres. If omitted, 1x1 pixel is assumed and the report says so (distances are then in pixels). `--spacing` is rejected for NIfTI and DICOM SEG runs.
- **Images** (optional): only for 2D PNG runs; RGB or RGBA images with the same height x width as the masks, converted to RGB for the overlay background. Every case needs an image.
- **Labels**: `--labels` selects foreground label ids (comma-separated). Without it, labels are auto-detected as the union of non-zero, non-ignored values in GT and predictions. Values outside `--labels` are an error, not silently ignored. Label 0 is background and may not be listed in `--labels`.
- **`--ignore`**: labels removed (treated as background) before any metric is computed.

### CLI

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

Exit codes: `0` success, `1` data or validation error, `2` command-line usage error.

### Outputs

| File | Content |
| --- | --- |
| `report.html` | Self-contained report (inline CSS, inline SVG charts, base64 overlays). No network access needed. |
| `metrics.csv` | One row per case x label: counts, six metrics, undefined reasons. Numbers with 6 decimals; empty cell when undefined. |
| `summary.csv` | One row per label x metric: mean, SD, bootstrap CI, n defined, n undefined. |
| `metrics.json` | The same data plus config, labels, spacing, warnings, note, tool version. |
| `overlays/*.png` | Worst-case overlays, also embedded in the HTML. |

### Native DOCX and PDF exports

HTML remains the primary output and is unchanged. With the optional export extra, add `--export` to either `report` or `compare`:

```bash
segreport report --gt data/gt --pred data/pred --out out --export docx,pdf
segreport report --gt data/gt --pred data/pred --out out --lang zh --export pdf --pdf-font /path/to/NotoSerifSC-Regular.ttf
segreport compare --gt data/gt --pred-a baseline --pred-b candidate --out out_compare --export docx
```

| File | Content |
| --- | --- |
| `report.docx` / `compare.docx` | Native editable Word document (requires `python-docx` from the `export` extra): real headings, tables and embedded images with alt text. |
| `report.pdf` / `compare.pdf` | Directly produced PDF (requires `ReportLab` from the `export` extra) with selectable text, embedded font subsets and embedded images. |

- The single report keeps its six numbered sections (summary, charts, worst cases, per-case metrics, methods and reproduction, limitations); `compare` keeps its four sections (paired summary, degradation gallery with A/B side by side, per-case pairs, methods/limitations/reproduction). Wording, numbers, tables and overlays come from the same evaluation bundle as the HTML report.
- A4 portrait pages are used for narrative; wide tables (per-case tables and the compare summary/pairs tables) use landscape pages. Table headers repeat across pages. PDF summary groups move as one unit: a label's heading, metrics table and following empty-case note stay together at page breaks, as does a note directly after a compare summary table.
- **DOCX pagination (v0.3.3):** a Microsoft Word 2021 review of real reports showed small summary tables splitting across pages and their following note becoming an orphan, while the compare summary's trailing note was pushed into a new portrait section alone. Small summary tables now stay together as a unit with their note, and a trailing note stays in the same landscape section. Large per-case tables remain breakable and repeat their headers. DOCX and PDF are not pixel-identical copies of the HTML layout, and the PDF exporter's layout is unchanged by this DOCX fix.
- English PDFs use the DejaVu Serif fonts shipped with matplotlib. Chinese PDFs need a CJK-capable TrueType font: common system fonts are detected automatically, or pass an explicit `--pdf-font PATH`. If no suitable font or glyph coverage is available, export fails with an actionable error and no native file is left behind. DOCX stores Unicode text and sets East Asian fonts for Word; it does not embed fonts.
- Export support is optional and lazily imported. If a requested backend is missing, the command fails before evaluation and suggests `pip install "segreport[export]"`. `--pdf-font` is only valid together with PDF export. `--export` accepts the comma-separated values `docx` and/or `pdf`.
- `segreport demo` keeps generating HTML/CSV/JSON only. Native exports do not replace the self-contained HTML; the PDF is a normal PDF with selectable text, not a certified tagged/accessible PDF.

## Comparing two prediction sets (compare)

When you have a baseline A and a candidate B and want to know **where B got better and where it got worse on the same cases and the same ground truth**, use `compare`:

```bash
segreport compare --gt data/gt --pred-a runs/baseline --pred-b runs/candidate --out out_compare \
  --labels 1,2 --spacing 0.25,0.25 --top-k 5 --bootstrap 1000 --seed 0 --lang en
```

A is the baseline, B the candidate, and every difference is Δ = B − A.

![English comparison report](docs/screenshots/compare_2d_en.png)

<sub>Full-page screenshot of the English 2D comparison report generated by `segreport demo` (synthetic demo data). Chinese version: [`compare_2d.png`](docs/screenshots/compare_2d.png).</sub>

- **Only cases where both sides are defined are paired.** If A or B leaves a metric undefined, that case does not enter the paired mean, CI or win counts for that metric; it is counted and shown separately as "A only defined", "B only defined" or "both undefined".
- **95% CI of the paired difference:** cases are resampled with replacement (default 1000 resamples, seed 0), keeping A and B paired inside each resample. No interval when n_pairs < 2 or with `--bootstrap 0`.
- **Direction:** higher is better for DSC, IoU, Precision and Recall; lower is better for HD95 and ASD. A negative ΔHD95 therefore means smaller boundary distances for B.
- **Better / worse / tie:** counts compare Δ strictly with 0, with no tolerance; only Δ == 0 is a tie, so tiny floating-point differences count as a win for one side. The direction flips with the metric.
- **Degradation gallery:** per label, the top `--top-k` lowest ΔDSC and highest ΔHD95 among pairs where both values are defined. A and B overlays sit side by side on the same ground truth, and each caption gives the A metric, the B metric and Δ. For 3D, each side shows its own last-axis slice with the most errors. If fewer than k cases actually got worse, the ranking still lists the lowest or highest deltas, which may be 0 (tie) or even an improvement; read the sign.
- **Validation:** GT, A and B must share one modality (all PNG or all NIfTI) and exactly the same case ids; within each case the shapes and spacings of GT, A and B must agree. `--images` is 2D-only. Without `--labels`, labels are the union of non-zero, non-ignore labels in GT, A and B; an undeclared foreground label is an error that names the side(s).

| File | Content |
| --- | --- |
| `compare.html` | Self-contained paper-style report: 1 Summary (paired statistics per label), 2 Degradation cases (A/B side by side), 3 Paired per-case metrics, 4 Methods and definitions, 5 Limitations. |
| `compare.csv` | One row per label x metric: n_pairs, mean_a, mean_b, mean_delta, CI, win/tie counts and the three undefined counts. |
| `compare.json` | The same summaries plus every paired case (A and B for all six metrics, Δ, undefined reasons), the gallery selection, config and warnings. |
| `overlays/*.png` | A/B overlays for the degradation gallery, also embedded in the HTML. |

Pass `--export docx`, `--export pdf` or `--export docx,pdf` to also write `compare.docx` and/or `compare.pdf` in the output directory. See [Native DOCX and PDF exports](#native-docx-and-pdf-exports).

Definitions, direction of wins and tie handling are in [`docs/METRICS.md`](docs/METRICS.md).

## Real public-data case study: Kvasir-SEG polyp segmentation

[`examples/kvasir_seg`](examples/kvasir_seg) evaluates real predictions on the public Kvasir-SEG dataset (1000 endoscopic images + 1000 masks) with one small **482,737-parameter** U-Net. The original single paired comparison used one fixed 800/200 case-level split (seed 0) and two configurations:

- **A**: BCE, 15 epochs, no augmentation;
- **B**: BCE + soft Dice, 25 epochs, horizontal/vertical flips and 90° rotations.

![Kvasir-SEG comparison report, first screen](docs/screenshots/kvasir_compare.png)

The v0.3.0 evidence study keeps the same model, optimizer, resolution and threshold and adds:

- a full **2×2×2 factorial** on the original split: BCE vs BCE + 1.0×soft Dice, 15 vs 25 epochs, original flips/rot90 off vs on, each for training seeds 0, 1 and 2 (24 runs);
- **5-fold cross-validation**: a deterministic partition into five disjoint 200-case test folds (fold 0 equals the original test set), train on the other 800 cases, with A and B at training seed 0 (10 runs).

Original single observation measured on the 200 test cases (Windows + RTX 4070, torch 2.11.0+cu128; endoscopy has no physical pixel spacing, so HD95/ASD are in pixels of the 256×256 evaluation grid):

| Metric | n_pairs | Mean A | Mean B | Δ = B − A | Paired 95% CI | B better / A better / tie |
| --- | --- | --- | --- | --- | --- | --- |
| DSC (higher is better) | 200 | 0.5491 | 0.6817 | **+0.1326** | [+0.0978, +0.1692] | 140 / 57 / 3 |
| HD95 (px, lower is better) | 196 | 58.1454 | 59.7378 | +1.5924 | [−4.4135, +7.3222] | 105 / 91 / 0 |
| ASD (px, lower is better) | 196 | 23.1402 | 20.5715 | −2.5687 | [−5.3210, +0.0264] | 119 / 77 / 0 |

B clearly improves the overlap metrics in that run (the paired Δ 95% CIs for DSC, IoU, Recall and Precision all exclude 0), **but the boundary metrics do not improve in step**: mean HD95 is slightly higher and its CI crosses 0. B does have a lower HD95 in 105 of 196 pairs, yet a few large regressions pull the mean up. The real overlays show that B produced small red false-positive islands far from the lesions; in one case B's DSC improved from 0.0263 to 0.7442 while HD95 got worse from 39.00 px to 154.90 px.

The additional 34 runs show that the DSC gain is repeatable in direction but not in size: B−A ranges from +0.0743 to +0.2726 across the three seeds (mean +0.1598, sample SD 0.1019), and ΔDSC is positive in all five CV folds (+0.0639 to +0.2736; pooled out-of-fold +0.1300, CI [+0.1158, +0.1436]). In the factorial decomposition, longer training (epochs main effect on DSC +0.1035) and soft Dice (+0.0977) contribute positively in this setup, while the original augmentation has a **negative** main effect (−0.0489 on DSC, same direction in all three seeds). Precision and HD95 are not consistently improved. These are descriptive findings from three seeds, one small model and one dataset; configuration 110 (Dice, 25 epochs, no augmentation) was the observed best on the same test split, not an independently confirmed winner. All six metrics, seed-level and fold-level results, attribution, negative outcomes and limitations are in [`docs/CASE_STUDY_KVASIR.md`](docs/CASE_STUDY_KVASIR.md).

> This is a small single-dataset study with a 482,737-parameter U-Net, not a state-of-the-art result or clinical evidence. Only three training seeds and a fixed selection-free final-epoch policy were studied; the test cases were reused to compare configurations, the reported intervals are descriptive (no p-values or multiple-comparison correction), and the original augmentation result is specific to this setup. Data, weights and raw prediction PNGs are not committed; only the metrics tables, reports, overlays and compact study aggregates under `results/` are.

## Metrics and rules

Full definitions, formulas, and the empty-case decision table are in [`docs/METRICS.md`](docs/METRICS.md). The short version:

- **DSC** = 2TP / (2TP + FP + FN); **IoU** = TP / (TP + FP + FN); **Precision** = TP / (TP + FP); **Recall** = TP / (TP + FN).
- **HD95 / ASD** use surface pixels/voxels (foreground minus its 4/6-neighbourhood erosion), a Euclidean distance transform with voxel spacing, and distances pooled over both directions. HD95 is the 95th percentile, ASD the mean; both in mm (or pixels when 2D spacing is assumed).
- **Both empty**: DSC = IoU = 1, HD95 = ASD = 0; precision and recall are undefined.
- **GT empty, prediction non-empty**: precision = 0; recall, HD95, ASD undefined.
- **Prediction empty, GT non-empty**: recall = 0; precision, HD95, ASD undefined.
- **Undefined** values are excluded from aggregates and counted per metric; the report explains why each value is undefined.
- **Aggregates**: mean over defined values; sample SD (ddof=1) when n >= 2; bootstrap 95% CI over cases when n >= 2. Ties in worst-case rankings are broken by case id.

## Report contents

The masthead holds the timestamp (UTC), tool version, input type, labels, spacing (with an explicit 'assumed' note when applicable), the optional note used by `demo`, and any warnings. Below it are six numbered sections:

1. Per-label summary: mean, SD, 95% CI, n defined, n undefined, and empty-case counts.
2. Charts: overlap metrics and boundary distances with CI error bars, DSC distribution box plot, DSC vs GT foreground size scatter.
3. Worst cases: lowest DSC and highest HD95 per label, with TP (grey) / FP (red) / FN (blue) overlays. 3D overlays show the last-axis slice with the most errors and label it (e.g. `slice 23/48`).
4. Per-case metrics: counts, all six metrics, and undefined reasons.
5. Methods, metric definitions, and the exact reproduce command.
6. Limitations.

The layout is a single-column paper/technical report: warm paper background, serif body text, tabular figures, hairline rules, and one dark-red accent reserved for section numbers; no gradients, shadows, scripts or external assets. Colour and font tokens, the banned-pattern list, and how to re-check with Impeccable and Playwright screenshots are in [`docs/STYLE.md`](docs/STYLE.md).

## Limitations

- No resampling, registration, or orientation correction. Shape mismatch or spacing mismatch is an error. NIfTI affine/orientation differences are warnings only; for DICOM SEG, spacing, direction, origin and slice-position differences are errors. A 3D DICOM stack must be a regular grid along the slice normal; tilted or sheared stacks, including in-plane drift of slice origins, are rejected.
- No model inference; predictions are evaluated exactly as provided.
- 2D PNG spacing is a user input; without `--spacing` it is assumed to be 1x1 pixel and flagged.
- DICOM support is a narrow reader for segmentation masks, not a general DICOM viewer, PACS client or converter. It has been checked on programmatically generated objects and three accepted small public research objects from IDC (a four-segment HCC stack, a single-segment mediastinal stack and an oblique brain stack). Three other IDC objects were rejected by contract (sparse segment extents, overlapping segments and FRACTIONAL type). Those six files were selected for small size, not sampled at random, and were research exports rather than hospital PACS/vendor output; real-vendor, compressed, large-volume and clinical validation remain untested. See [`docs/REAL_WORLD_TRIAL.md`](docs/REAL_WORLD_TRIAL.md).
- HD95/ASD follow the surface convention above; other tools (e.g. DeepMind surface-distance or medpy) may differ, especially on one-voxel-thick structures.
- 3D overlays show a single slice; the gallery is for triage, not a full 3D viewer.
- The paired CI in compare mode only describes the evaluated pairs. If undefinedness differs between A and B (for example a candidate predicts empty masks more often), the paired mean covers only cases where both values exist; read it together with the undefined counts.
- The demo is synthetic and not evidence of model quality. segreport is a research/engineering tool, not a medical device.

## Development

```bash
pip install -e ".[dev]"
pytest            # 266 tests, no network needed
python -m build   # sdist + wheel in dist/
```

CI (`.github/workflows/ci.yml`) runs the full suite on Ubuntu with Python 3.10, 3.11, 3.12 and 3.13, plus Windows and macOS with Python 3.12. A separate job builds the sdist/wheel once, checks metadata with twine, then installs the **built wheel** with `[dicom,export]` in a fresh venv and smoke-tests the CLI, optional imports and native exports. The font used for CJK PDF tests is provisioned on each OS and checksum-pinned where downloaded. GitHub Actions are pinned to commits. Dependency upgrades are reviewed manually against every supported Python version; automatic version-update PRs are disabled for now.

```text
src/segreport/
  cli.py            command line and exit codes
  config.py         RunConfig dataclass
  pipeline.py       discovery -> metrics -> analysis -> report bundle
  compare.py        paired statistics, paired bootstrap, degradation ranking
  metrics.py        DSC/IoU/Precision/Recall/HD95/ASD and surface distances
  analysis.py       bootstrap CI, summaries, worst-case selection
  io/               pairing, PNG, NIfTI, optional DICOM SEG, mask loading
  report/           i18n, charts, render, compare render, demo, optional DOCX/PDF export backends, HTML templates and shared paper.css
examples/kvasir_seg/  Kvasir-SEG real case study: download, train, predict, evaluate, results/
docs/               DESIGN.md, METRICS.md, STYLE.md, CASE_STUDY_KVASIR.md, DESIGN_FAQ.md, RELEASING.md, BACKLOG.md
tests/              266 pytest tests
```

## Documentation

- [`docs/DESIGN_FAQ.md`](docs/DESIGN_FAQ.md) (Chinese): design questions and answers, a walkthrough of the metrics and data flow, implementation notes, and measured results.
- [`docs/CASE_STUDY_KVASIR.md`](docs/CASE_STUDY_KVASIR.md): real-data case study, failure analysis and its limits.
- [`docs/STYLE.md`](docs/STYLE.md): report visual rules; [`docs/RELEASING.md`](docs/RELEASING.md): release and PyPI publishing setup.

## Roadmap

Released changes are recorded in [`CHANGELOG.md`](CHANGELOG.md); directions under consideration, each with its entry conditions, are listed in [`docs/BACKLOG.md`](docs/BACKLOG.md).

## License

`segreport` source code is licensed under MIT (see [`LICENSE`](LICENSE)). The 35 overlay PNGs and three HTML reports with embedded overlays under `examples/kvasir_seg/results/`, plus `docs/screenshots/kvasir_compare.png`, derive from real endoscopy frames in the public [Kvasir-SEG dataset](https://datasets.simula.no/kvasir-seg/). These assets are excluded from this repository's MIT license and remain subject to the original dataset terms. They are provided for **non-commercial research and educational purposes only** and must not be used for clinical diagnosis. Reuse allowed by the dataset terms must retain the Jha et al. (2020) citation and Simula attribution. Public availability and citation alone do not grant redistribution rights.

Rights holders may [open an issue](https://github.com/Archon033/segreport/issues/new) to request removal; the maintainers will promptly take down the affected displays and replace them with synthetic examples.

See the [third-party notices](THIRD_PARTY_NOTICES.md#kvasir-seg-citation) for the full citation and BibTeX.
