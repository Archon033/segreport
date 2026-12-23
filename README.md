# segreport

Turn segmentation predictions into one **self-contained HTML report**: per-label metrics, bootstrap confidence intervals, worst-case error overlays, and CSV/JSON tables.

Most evaluation scripts stop at a mean Dice. `segreport` is a small CLI for the step after training: it handles the awkward cases explicitly (empty ground truth, empty prediction, ignore labels, missing pairs), quantifies uncertainty with a case-level bootstrap, and shows the errors that matter in a gallery you can open offline or attach to a PR, paper appendix, or portfolio.

![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![License](https://img.shields.io/badge/license-MIT-green)

> Status: v0.1.0. The package is not on PyPI yet; install from source for now. Demo data is synthetic (predictions are controlled perturbations of the ground truth), not model output.

## Features

- **Inputs**: 2D single-channel PNG label maps and 3D NIfTI (`.nii` / `.nii.gz`) volumes, integer labels, paired by relative path without extension.
- **Metrics** (per label, one-vs-rest): DSC, IoU, Precision, Recall, HD95, ASD.
- **Explicit edge-case rules** for empty ground truth / empty prediction / ignore labels. Undefined values never enter aggregates, but they are counted and explained.
- **Aggregates**: mean, sample SD (n >= 2), and a case-level bootstrap 95% CI with a fixed seed (default 1000 resamples).
- **Worst-case analysis**: lowest-DSC and highest-HD95 cases per label, with TP/FP/FN overlays. For 3D volumes the slice along the last axis with the most errors is shown.
- **One offline HTML file**: charts are inline SVG, overlays are embedded base64 PNGs; no scripts, no fonts or assets fetched from the network.
- **English / Chinese** report (`--lang en|zh`).
- **CSV + JSON** outputs (`metrics.csv`, `summary.csv`, `metrics.json`) for further analysis.
- **Deterministic synthetic demo**: `segreport demo` generates 2D and 3D cases and both reports in a few seconds.

## Install

Requires Python 3.10+.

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
| `demo_out/2d/report/` | `metrics.csv`, `summary.csv`, `metrics.json`, `overlays/` for the 2D run |
| `demo_out/3d/report/` | same files for the 3D run |
| `demo_out/2d/gt|pred/`, `demo_out/3d/gt|pred/` | the generated synthetic masks |

The demo predictions are controlled perturbations of the ground truth (missing part, over-segmentation, shift, empty prediction, false positive). They are **not** model outputs; the report says so on the first screen.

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

- **Pairing**: masks are matched by relative path without the extension. `gt/case_01.png` pairs with `pred/case_01.png`; `gt/sub/a.nii.gz` pairs with `pred/sub/a.nii.gz`. Files are found recursively. Missing or extra masks are an error, not silently skipped.
- **One modality per run**: all masks are PNG or all are NIfTI; mixing is rejected.
- **PNG masks**: 2D single-channel integer images (modes `1`, `L`, `I`, `I;16`, `P`). RGB / RGBA files are rejected. Labels 0..65535 are supported; use NIfTI for larger label ids.
- **NIfTI masks**: strictly 3D, integer dtype. Spacing is read from the header and must agree between GT and pred (relative tolerance 0.1%). Orientation/affine differences are reported as warnings; nothing is resampled.
- **2D spacing**: `--spacing row,col` in millimetres. If omitted, 1x1 pixel is assumed and the report says so (distances are then in pixels). `--spacing` is rejected for NIfTI runs.
- **Images** (optional): only for 2D PNG runs; RGB or RGBA images with the same height x width as the masks, converted to RGB for the overlay background. Every case needs an image.
- **Labels**: `--labels` selects foreground label ids (comma-separated). Without it, labels are auto-detected as the union of non-zero, non-ignored values in GT and predictions. Values outside `--labels` are an error, not silently ignored.
- **`--ignore`**: labels removed (treated as background) before any metric is computed.

### CLI

```text
segreport report --gt GT_DIR --pred PRED_DIR --out OUT_DIR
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

1. Header: timestamp (UTC), tool version, input type, labels, spacing (with an explicit 'assumed' note when applicable), the optional note (used by `demo`), and warnings.
2. Per-label summary table with mean, SD, 95% CI, n defined, n undefined, and empty-case counts.
3. Charts: overlap metrics and boundary distances with CI error bars, DSC distribution box plot, DSC vs GT foreground size scatter.
4. Worst cases: lowest DSC and highest HD95 per label, with TP (grey) / FP (red) / FN (blue) overlays. 3D overlays show the last-axis slice with the most errors and label it (e.g. `slice 23/48`).
5. Per-case table with counts, all metrics, and undefined reasons.
6. Methods, limitations, and the exact reproduce command.

## Limitations

- No resampling, registration, or orientation correction. Shape mismatch or spacing mismatch is an error; affine/orientation differences are warnings only.
- No model inference; predictions are evaluated exactly as provided.
- 2D PNG spacing is a user input; without `--spacing` it is assumed to be 1x1 pixel and flagged.
- HD95/ASD follow the surface convention above; other tools (e.g. DeepMind surface-distance or medpy) may differ, especially on one-voxel-thick structures.
- 3D overlays show a single slice; the gallery is for triage, not a full 3D viewer.
- The demo is synthetic and not evidence of model quality. segreport is a research/engineering tool, not a medical device.

## Development

```bash
pip install -e ".[dev]"
pytest            # 75 tests, no network needed
python -m build   # sdist + wheel in dist/
```

CI (`.github/workflows/ci.yml`) runs the test suite on Ubuntu with Python 3.11 and 3.12 and builds the distributions.

```text
src/segreport/
  cli.py            command line and exit codes
  config.py         RunConfig dataclass
  pipeline.py       discovery -> metrics -> analysis -> report bundle
  metrics.py        DSC/IoU/Precision/Recall/HD95/ASD and surface distances
  analysis.py       bootstrap CI, summaries, worst-case selection
  io/               pairing, PNG, NIfTI, mask loading
  report/           i18n, charts, render, demo, HTML template
docs/               DESIGN.md, METRICS.md, ORAL_DEFENSE.md, BACKLOG.md
tests/              75 pytest tests
```

## Roadmap

Planned ideas that are deliberately out of scope for v0.1.0 live in [`docs/BACKLOG.md`](docs/BACKLOG.md). Nothing is accepted into a release without a concrete user need.

## License

MIT. See [`LICENSE`](LICENSE).
