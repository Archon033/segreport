# Changelog

## 0.2.2
- Roadmap and scope: [`docs/BACKLOG.md`](docs/BACKLOG.md) now lists only the directions selected for consideration, each with its scope and entry conditions: a multi-seed/cross-validation and ablation study under `examples/`, DICOM input gated on a concrete dataset, and native DOCX/PDF export gated on a concrete delivery requirement. Detection/classification metrics, GeoTIFF/remote-sensing adapters and GUI/web front-ends are not candidates.
- Design boundaries: GUI/web applications and geospatial adapters are explicit non-goals; DICOM and DOCX/PDF are recorded as deferred candidates rather than simultaneously listed as non-goals. Release notes state the core CLI and CSV/JSON contracts as the basis for the first 0.x PyPI release.
- Documentation and metadata: README status, design FAQ, style guide and releasing guide updated for 0.2.2; demos, screenshots and committed Kvasir-SEG reports regenerated at 0.2.2. No runtime code, dependency, CLI, metric, template or output-schema changes; tests remain at 106.
- Release: v0.2.2 is the first release published to package indexes. The manual Publish workflow built and twine-checked the distributions, uploaded them via OIDC trusted publishing to TestPyPI, and then to PyPI; both indexes list 0.2.2 and an isolated install from PyPI ran the demo successfully. Earlier releases remain GitHub Releases only. README install instructions now use `pip install segreport`.

## 0.2.1
- Single-report structure: limitations are now the standalone sixth numbered section; methods and reproduce command stay in section 5. Charts put value labels above the upper error-bar cap with headroom; inline SVG ids are unique per figure and each chart carries `role="img"` with a localized `aria-label`.
- Compare summary: two-level grouped headers (means, paired Δ, better-case counts, not-paired counts) with group rules; data columns and values are unchanged. Numeric cells do not wrap, and the first column stays visible while scrolling on narrow screens.
- Tables and print: wide tables are focusable, labelled scroll regions; per-case padding lets the single-report table fit a 1000 px page; printed tables repeat their header on each page and rows are not split; the footer stays with content; degradation captions separate side values and Δ with tabular figures.
- Documentation: README editions reorganised around installation, usage, report contents and documentation links. `docs/ORAL_DEFENSE.md` is replaced by `docs/DESIGN_FAQ.md` (Chinese engineering Q&A covering design decisions, implementation notes and measured results). Backlog, design non-goals and style guide now describe only the project and its product directions.
- Release tooling: `.github/workflows/publish.yml` builds and checks distributions, then publishes manually to TestPyPI or PyPI via OIDC trusted publishing; `docs/RELEASING.md` documents the one-time account setup. No PyPI or TestPyPI upload was performed for this release.
- Kvasir-SEG example: `run_eval.sh` uses paths relative to the example directory, so committed reports and reproduce commands are portable. Reports, CSV/JSON and overlays were regenerated from the existing checkpoints; metrics are numerically identical to 0.2.0 (CSV files are byte-identical).
- 6 additional tests for section structure, SVG ids/accessible names, scroll regions, print rules and grouped compare headers; 106 tests total, version bumped to 0.2.1.

## 0.2.0
- Paper/technical-report visual redesign for single reports: single column, warm paper, serif text, tabular figures, one restraint accent colour; charts restyled with muted journal palette and transparent background. Shared stylesheet in `src/segreport/report/templates/paper.css`, rules in `docs/STYLE.md`.
- `segreport compare`: paired baseline (A) vs candidate (B) comparison on identical ground truth. Per-label, per-metric paired means, Δ = B − A, case-level bootstrap 95% CI of the paired mean difference, B-better / A-better / tie counts, and separate counts for A-only, B-only and both-undefined cases.
- Comparison outputs: self-contained `compare.html` in the same paper style, `compare.csv`, `compare.json`, and A/B side-by-side overlays of the largest ΔDSC drops and ΔHD95 increases per label. 3D shows each side's own worst slice with its label.
- `segreport demo` also writes `report_compare.html` and `demo_out/2d/compare/`; demo prediction set B is a second controlled perturbation, not a model output.
- Real public-data case study in `examples/kvasir_seg/`: download/verify Kvasir-SEG, train a 482,737-parameter U-Net baseline A (BCE, 15 epochs) and candidate B (BCE + soft Dice, 25 epochs, flip/rot90 augmentation) on a fixed 800/200 split, predict 0/1 PNG masks, and evaluate with report A, report B and compare. Measured results, real-overlay failure analysis and limitations in `docs/CASE_STUDY_KVASIR.md`; dataset, weights and predictions are git-ignored (research/education licence).
- 25 new tests in total for this release (report style guard rails and paired comparison); 100 tests total, version bumped to 0.2.0.

## 0.1.0
- Initial MVP: 2D PNG and 3D NIfTI segmentation evaluation, error analysis, self-contained HTML report, CSV/JSON outputs, synthetic demo.
