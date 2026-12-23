# Changelog

## 0.2.0
- Paper/technical-report visual redesign for single reports: single column, warm paper, serif text, tabular figures, one restraint accent colour; charts restyled with muted journal palette and transparent background. Shared stylesheet in `src/segreport/report/templates/paper.css`, rules in `docs/STYLE.md`.
- `segreport compare`: paired baseline (A) vs candidate (B) comparison on identical ground truth. Per-label, per-metric paired means, Δ = B − A, case-level bootstrap 95% CI of the paired mean difference, B-better / A-better / tie counts, and separate counts for A-only, B-only and both-undefined cases.
- Comparison outputs: self-contained `compare.html` in the same paper style, `compare.csv`, `compare.json`, and A/B side-by-side overlays of the largest ΔDSC drops and ΔHD95 increases per label. 3D shows each side's own worst slice with its label.
- `segreport demo` also writes `report_compare.html` and `demo_out/2d/compare/`; demo prediction set B is a second controlled perturbation, not a model output.
- 25 new tests (report style guard rails and paired comparison); 100 tests total.

## 0.1.0
- Initial MVP: 2D PNG and 3D NIfTI segmentation evaluation, error analysis, self-contained HTML report, CSV/JSON outputs, synthetic demo.