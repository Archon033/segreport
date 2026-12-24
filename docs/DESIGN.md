# segreport — Design

## Goal
Turn segmentation ground truth (GT) and predictions into a self-contained evaluation report: metrics, confidence intervals, worst-case examples and error analysis.

## Status
v0.3.0 is in development on top of the released v0.2.2. It adds optional DICOM SEG input and strengthens the Kvasir-SEG case study with a multi-seed full factorial and cross-validation; the package remains pre-1.0, so the public CLI, configuration fields and output schemas may still evolve. The core evaluation CLI and CSV/JSON contracts remain the basis of the 0.x releases.

## Non-goals
No training/inference inside the package, no LLM integration, no multi-model comparison beyond paired A/B. The evaluation target is a segmentation label mask, not boxes, class scores or geospatial map products: detection/classification metrics and GeoTIFF/remote-sensing adapters are out of scope. No desktop GUI or web application; the CLI and the self-contained HTML report are the interface. No resampling, registration or orientation correction. The Kvasir-SEG example trains models with PyTorch in `examples/` only; PyTorch is not a package dependency.

DICOM input is a deliberately narrow, optional reader for segmentation masks: native uncompressed BINARY DICOM SEG, a single frame or a complete regularly spaced stack along the slice normal. It is not a viewer, PACS client, RTSTRUCT importer or general converter, and it does not add resampling or reorientation. The detailed contract is in the README input section. Native DOCX/PDF export remains a candidate with an explicit entry condition in [`docs/BACKLOG.md`](BACKLOG.md); current document outputs remain HTML plus CSV/JSON.

## Data flow
CLI -> config validation -> case discovery/pairing -> per-case loading (PNG/NIfTI/DICOM SEG) -> per-label binary masks -> metrics -> analysis -> charts/overlays -> HTML + CSV/JSON.

## Modules
- `io/pairing.py`: discover GT/pred/image files; pair by relative stem; reject unmatched cases.
- `io/png.py`, `io/nifti.py`: read label masks/images, validate dtype, shape, spacing, orientation.
- `io/dicom.py`: optional pydicom-based reader for native uncompressed BINARY DICOM SEG objects; rebuilds a frame stack from slice positions, returns integer `SegmentNumber` labels and millimetre geometry; rejects fractional/compressed/irregular/misaligned inputs.
- `io/loader.py`: per-case validation, ignore-label handling, binary mask helper.
- `metrics.py`: DSC, IoU, Precision, Recall, HD95, ASD with explicit empty-case policy.
- `analysis.py`: aggregation, bootstrap CI, worst-case selection.
- `pipeline.py`: orchestrate a run, collect warnings, call renderer.
- `compare.py`: paired comparison of prediction sets A (baseline) and B (candidate); reuses discovery/loading/metrics from report mode, adds paired summaries with a paired bootstrap CI, win/tie and undefined counts, degradation ranking.
- `report/`: Jinja2 HTML templates (`report.html.j2`, `compare.html.j2`) sharing `paper.css`, matplotlib charts (inline SVG), overlays (PNG), `render.py` / `render_compare.py`, demo generator, i18n strings.
- `cli.py`: `segreport report`, `segreport compare`, `segreport demo`.
- `examples/kvasir_seg/`: optional real-data case study scripts (download, train, predict, evaluate, plus `study.py` for the multi-seed factorial and cross-validation); not part of the installable package.

## Key decisions
- Per-label one-vs-rest evaluation; ignore labels are removed (set to background) before metrics.
- Empty-case convention and HD95/ASD definitions are documented in `docs/METRICS.md` and covered by tests.
- 2D: PNG integer label masks; spacing optional (`--spacing row,col`, default 1x1 px, marked assumed). 3D: NIfTI label volumes; spacing from header; shape/spacing mismatch is an error; affine difference is a warning (no resampling).
- DICOM SEG (optional `dicom` extra): label values are positive `SegmentNumber` values; geometry comes from PixelSpacing, ImageOrientationPatient and ImagePositionPatient. A single frame is 2D; multiple frames must form a complete regular stack and are ordered by position along the normal. GT/pred spacing, orientation, origin/slice positions and shape must match within documented tolerances; geometry differences are errors, overlapping segments and missing slices are errors (no resampling or imputation).
- Outputs: `report.html` (self-contained, offline), `metrics.csv`, `summary.csv`, `metrics.json`, `overlays/*.png`; compare mode writes `compare.html`, `compare.csv`, `compare.json`, `overlays/*.png` (A/B side by side).
- Report visual language: single-column paper/technical report, no gradients/shadows/rounded cards/scripts/external assets; tokens and banned list in `docs/STYLE.md`, guarded by `tests/test_report_style.py`. The single report has six numbered sections (summary, charts, worst cases, per-case metrics, methods, limitations); compare has four (summary, degradation cases, per-case pairs, methods and limits).
- Report language: `--lang en|zh`.
- Dependencies: numpy, scipy, nibabel, Pillow, Jinja2, matplotlib; optional extra `dicom` adds pydicom>=2.4 (lazy import). No GPU, no network at runtime.
