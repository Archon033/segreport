# segreport — Design

## Goal
Turn segmentation ground truth (GT) and predictions into a self-contained evaluation report: metrics, confidence intervals, worst-case examples and error analysis.

## Non-goals (v0.1)
No training/inference, no DICOM, no GeoTIFF, no detection, no multi-model comparison, no DOCX/PDF export, no GUI, no LLM integration, no resampling/registration.

## Data flow
CLI -> config validation -> case discovery/pairing -> per-case loading (PNG/NIfTI) -> per-label binary masks -> metrics -> analysis -> charts/overlays -> HTML + CSV/JSON.

## Modules
- `io/pairing.py`: discover GT/pred/image files; pair by relative stem; reject unmatched cases.
- `io/png.py`, `io/nifti.py`: read label masks/images, validate dtype, shape, spacing, orientation.
- `io/loader.py`: per-case validation, ignore-label handling, binary mask helper.
- `metrics.py`: DSC, IoU, Precision, Recall, HD95, ASD with explicit empty-case policy.
- `analysis.py`: aggregation, bootstrap CI, worst-case selection.
- `pipeline.py`: orchestrate a run, collect warnings, call renderer.
- `report/`: Jinja2 HTML template, matplotlib charts (inline SVG), overlays (PNG), demo generator, i18n strings.
- `cli.py`: `segreport report`, `segreport demo`.

## Key decisions
- Per-label one-vs-rest evaluation; ignore labels are removed (set to background) before metrics.
- Empty-case convention and HD95/ASD definitions are documented in `docs/METRICS.md` and covered by tests.
- 2D: PNG integer label masks; spacing optional (`--spacing row,col`, default 1x1 px, marked assumed). 3D: NIfTI label volumes; spacing from header; shape/spacing mismatch is an error; affine difference is a warning (no resampling).
- Outputs: `report.html` (self-contained, offline), `metrics.csv`, `summary.csv`, `metrics.json`, `overlays/*.png`.
- Report language: `--lang en|zh`.
- Dependencies: numpy, scipy, nibabel, Pillow, Jinja2, matplotlib; no GPU, no network at runtime.

## Out of scope for this MVP
Resume/interview material, job applications, promotion, DICOM/GeoTIFF/DOCX/PDF/GUI/multi-model compare, ACDC/company data.