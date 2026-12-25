# segreport — Design

## Goal
Turn segmentation ground truth (GT) and predictions into a self-contained evaluation report: metrics, confidence intervals, worst-case examples and error analysis.

## Status
v0.3.3 is the current release: a verification, tooling and presentation patch on top of v0.3.2. Real Microsoft Word 2021 review of reports produced from real HCC DICOM SEG data found DOCX pagination defects. v0.3.3 keeps small summary tables together with their trailing note and keeps the final compare summary note in its landscape section. This changes only DOCX layout; HTML, CSV/JSON, metrics, validation, PDF layout, inputs and dependencies are unchanged. The release also adds Word-verified regressions, a multi-OS/Python CI matrix with an isolated installed-wheel smoke job, immutable Action pins and lightweight repository protection. v0.3.2 rejected DICOM slice stacks whose origins drift in the imaging plane and explicit foreground label 0 in report/compare, without changing the metrics or outputs of valid inputs. v0.3.1 keeps PDF summary notes grouped with their label heading and table at page boundaries, without changing metrics, input contracts or output schemas. v0.3.0 strengthened the Kvasir-SEG case study with a multi-seed full factorial and cross-validation, adds optional DICOM SEG input, and adds optional native DOCX/PDF export for single and comparison reports. The package remains pre-1.0, so public CLI, configuration fields and output schemas may still evolve; HTML plus CSV/JSON remain the core contracts of the 0.x releases.

## Non-goals
No training/inference inside the package, no LLM integration, no multi-model comparison beyond paired A/B. The evaluation target is a segmentation label mask, not boxes, class scores or geospatial map products: detection/classification metrics and GeoTIFF/remote-sensing adapters are out of scope. No desktop GUI or web application; the CLI and the self-contained HTML report are the interface. No resampling, registration or orientation correction. The Kvasir-SEG example trains models with PyTorch in `examples/` only; PyTorch is not a package dependency.

DICOM input is a deliberately narrow, optional reader for segmentation masks: native uncompressed BINARY DICOM SEG, a single frame or a complete regularly spaced stack along the slice normal. Slice origins must advance purely along that normal; in-plane drift between levels (tilted or sheared stacks) is rejected. It is not a viewer, PACS client, RTSTRUCT importer or general converter, and it does not add resampling or reorientation. The detailed contract is in the README input section. Native DOCX/PDF export is an optional presentation path for the same evaluated content: it is not a general document templating engine, not a replacement for the self-contained HTML report and not a pixel-identical copy of it. HTML plus CSV/JSON remain the default outputs.

## Data flow
CLI -> config validation -> case discovery/pairing -> per-case loading (PNG/NIfTI/DICOM SEG) -> per-label binary masks -> metrics -> analysis -> charts/overlays -> HTML + CSV/JSON.

## Modules
- `io/pairing.py`: discover GT/pred/image files; pair by relative stem; reject unmatched cases.
- `io/png.py`, `io/nifti.py`: read label masks/images, validate dtype, shape, spacing, orientation.
- `io/dicom.py`: optional pydicom-based reader for native uncompressed BINARY DICOM SEG objects; rebuilds a frame stack from slice positions, returns integer `SegmentNumber` labels and millimetre geometry; rejects fractional/compressed/irregular/misaligned inputs, including in-plane drift between slice origins.
- `io/loader.py`: per-case validation, ignore-label handling, binary mask helper.
- `metrics.py`: DSC, IoU, Precision, Recall, HD95, ASD with explicit empty-case policy.
- `analysis.py`: aggregation, bootstrap CI, worst-case selection.
- `pipeline.py`: orchestrate a run, collect warnings, call renderer.
- `compare.py`: paired comparison of prediction sets A (baseline) and B (candidate); reuses discovery/loading/metrics from report mode, adds paired summaries with a paired bootstrap CI, win/tie and undefined counts, degradation ranking.
- `report/`: Jinja2 HTML templates (`report.html.j2`, `compare.html.j2`) sharing `paper.css`, matplotlib charts (inline SVG), overlays (PNG), `render.py` / `render_compare.py`, demo generator, i18n strings.
- `report/export_model.py`: backend-independent document model built from the same rendered view as the HTML (title, metadata, note/warnings, ordered sections of paragraphs, lists, tables and figures). It never recomputes metrics.
- `report/export.py`: option parsing (`--export`), dependency/font preflight before evaluation, lazy backend dispatch and file writing after the HTML/CSV/JSON succeed; raises `ExportError` with actionable messages.
- `report/export_docx.py`: python-docx backend. A4 portrait narrative with true landscape sections for wide tables, native heading styles, native tables with repeating header rows and un-split rows, embedded PNGs with alt text and numbered captions, page-number footer, Unicode text with East Asian font hints.
- `report/export_pdf.py`: ReportLab backend. A4 portrait/landscape page templates, embedded TTF font subsets (DejaVu Serif for English; a detected CJK TrueType or explicit `--pdf-font` for Chinese), glyph-coverage check, wrapped table cells with repeating headers, embedded PNGs, figure captions, page-number footer. Not a tagged/accessible-certified PDF.
- `cli.py`: `segreport report`, `segreport compare`, `segreport demo`.
- `examples/kvasir_seg/`: optional real-data case study scripts (download, train, predict, evaluate, plus `study.py` for the multi-seed factorial and cross-validation); not part of the installable package.

## Key decisions
- Per-label one-vs-rest evaluation; ignore labels are removed (set to background) before metrics. Label 0 is always background and cannot be declared as a foreground label.
- Empty-case convention and HD95/ASD definitions are documented in `docs/METRICS.md` and covered by tests.
- 2D: PNG integer label masks; spacing optional (`--spacing row,col`, default 1x1 px, marked assumed). 3D: NIfTI label volumes; spacing from header; shape/spacing mismatch is an error; affine difference is a warning (no resampling).
- DICOM SEG (optional `dicom` extra): label values are positive `SegmentNumber` values; geometry comes from PixelSpacing, ImageOrientationPatient and ImagePositionPatient. A single frame is 2D; multiple frames must form a complete regular stack, with origins advancing purely along the normal, and are ordered by position along the normal. GT/pred spacing, orientation, origin/slice positions and shape must match within documented tolerances; geometry differences are errors, overlapping segments and missing slices are errors (no resampling or imputation).
- Outputs: `report.html` (self-contained, offline), `metrics.csv`, `summary.csv`, `metrics.json`, `overlays/*.png`; compare mode writes `compare.html`, `compare.csv`, `compare.json`, `overlays/*.png` (A/B side by side).
- Native exports (optional `export` extra): `--export docx`, `--export pdf` or `--export docx,pdf` additionally writes `report.docx`/`report.pdf` or `compare.docx`/`compare.pdf` to the same output directory; existing outputs keep their formats and values (CSV files are identical; the reproduce command in HTML and the additive export fields in the JSON config record the requested options). Export formats and `--pdf-font` are recorded in the config and in the reproduce command.
- Report visual language: single-column paper/technical report, no gradients/shadows/rounded cards/scripts/external assets; tokens and banned list in `docs/STYLE.md`, guarded by `tests/test_report_style.py`. The single report has six numbered sections (summary, charts, worst cases, per-case metrics, methods, limitations); compare has four (summary, degradation cases, per-case pairs, methods and limits).
- Report language: `--lang en|zh`.
- Dependencies: numpy, scipy, nibabel, Pillow, Jinja2, matplotlib; optional extra `dicom` adds pydicom>=2.4 (lazy import); optional extra `export` adds python-docx>=1.1 and ReportLab>=4.0 (both lazy). No new core dependency, GPU or runtime network access.
