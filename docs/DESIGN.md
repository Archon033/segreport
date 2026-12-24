# segreport — Design

## Goal
Turn segmentation ground truth (GT) and predictions into a self-contained evaluation report: metrics, confidence intervals, worst-case examples and error analysis.

## Status
v0.2.2 updates the roadmap and scope documentation; runtime behaviour is unchanged from 0.2.1. The package is still pre-1.0; the public CLI, configuration fields and output schemas may evolve. The core evaluation CLI and CSV/JSON contracts are the basis for the first 0.x PyPI release.

## Non-goals
No training/inference inside the package, no LLM integration, no multi-model comparison beyond paired A/B. The evaluation target is a segmentation label mask, not boxes, class scores or geospatial map products: detection/classification metrics and GeoTIFF/remote-sensing adapters are out of scope. No desktop GUI or web application; the CLI and the self-contained HTML report are the interface. No resampling, registration or orientation correction. The Kvasir-SEG example trains models with PyTorch in `examples/` only; PyTorch is not a package dependency.

DICOM input and native DOCX/PDF export are deliberately not current features; unlike the non-goals above, they are deferred candidates with explicit entry conditions in [`docs/BACKLOG.md`](BACKLOG.md). Current inputs remain PNG and NIfTI, and current document outputs remain HTML plus CSV/JSON.

## Data flow
CLI -> config validation -> case discovery/pairing -> per-case loading (PNG/NIfTI) -> per-label binary masks -> metrics -> analysis -> charts/overlays -> HTML + CSV/JSON.

## Modules
- `io/pairing.py`: discover GT/pred/image files; pair by relative stem; reject unmatched cases.
- `io/png.py`, `io/nifti.py`: read label masks/images, validate dtype, shape, spacing, orientation.
- `io/loader.py`: per-case validation, ignore-label handling, binary mask helper.
- `metrics.py`: DSC, IoU, Precision, Recall, HD95, ASD with explicit empty-case policy.
- `analysis.py`: aggregation, bootstrap CI, worst-case selection.
- `pipeline.py`: orchestrate a run, collect warnings, call renderer.
- `compare.py`: paired comparison of prediction sets A (baseline) and B (candidate); reuses discovery/loading/metrics from report mode, adds paired summaries with a paired bootstrap CI, win/tie and undefined counts, degradation ranking.
- `report/`: Jinja2 HTML templates (`report.html.j2`, `compare.html.j2`) sharing `paper.css`, matplotlib charts (inline SVG), overlays (PNG), `render.py` / `render_compare.py`, demo generator, i18n strings.
- `cli.py`: `segreport report`, `segreport compare`, `segreport demo`.
- `examples/kvasir_seg/`: optional real-data case study scripts (download, train, predict, evaluate); not part of the installable package.

## Key decisions
- Per-label one-vs-rest evaluation; ignore labels are removed (set to background) before metrics.
- Empty-case convention and HD95/ASD definitions are documented in `docs/METRICS.md` and covered by tests.
- 2D: PNG integer label masks; spacing optional (`--spacing row,col`, default 1x1 px, marked assumed). 3D: NIfTI label volumes; spacing from header; shape/spacing mismatch is an error; affine difference is a warning (no resampling).
- Outputs: `report.html` (self-contained, offline), `metrics.csv`, `summary.csv`, `metrics.json`, `overlays/*.png`; compare mode writes `compare.html`, `compare.csv`, `compare.json`, `overlays/*.png` (A/B side by side).
- Report visual language: single-column paper/technical report, no gradients/shadows/rounded cards/scripts/external assets; tokens and banned list in `docs/STYLE.md`, guarded by `tests/test_report_style.py`. The single report has six numbered sections (summary, charts, worst cases, per-case metrics, methods, limitations); compare has four (summary, degradation cases, per-case pairs, methods and limits).
- Report language: `--lang en|zh`.
- Dependencies: numpy, scipy, nibabel, Pillow, Jinja2, matplotlib; no GPU, no network at runtime.