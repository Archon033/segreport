# Changelog

## 0.2.0
- Paper/technical-report visual redesign for single reports: single column, warm paper, serif text, tabular figures, one restraint accent colour; charts restyled with muted journal palette and transparent background. Shared stylesheet in `src/segreport/report/templates/paper.css`, rules in `docs/STYLE.md`.
- `segreport compare`: paired baseline (A) vs candidate (B) comparison on identical ground truth. Per-label, per-metric paired means, Δ = B − A, case-level bootstrap 95% CI of the paired mean difference, B-better / A-better / tie counts, and separate counts for A-only, B-only and both-undefined cases.
- Comparison outputs: self-contained `compare.html` in the same paper style, `compare.csv`, `compare.json`, and A/B side-by-side overlays of the largest ΔDSC drops and ΔHD95 increases per label. 3D shows each side's own worst slice with its label.
- `segreport demo` also writes `report_compare.html` and `demo_out/2d/compare/`; demo prediction set B is a second controlled perturbation, not a model output.
- Real public-data case study in `examples/kvasir_seg/`: download/verify Kvasir-SEG, train a 482,737-parameter U-Net baseline A (BCE, 15 epochs) and candidate B (BCE + soft Dice, 25 epochs, flip/rot90 augmentation) on a fixed 800/200 split, predict 0/1 PNG masks, and evaluate with report A, report B and compare. Measured results, real-overlay failure analysis and limitations in `docs/CASE_STUDY_KVASIR.md`; dataset, weights and predictions are git-ignored (research/education licence).
- 25 new tests in total for this release (report style guard rails and paired comparison); 100 tests total, version bumped to 0.2.0.

## 0.1.0
- Initial MVP: 2D PNG and 3D NIfTI segmentation evaluation, error analysis, self-contained HTML report, CSV/JSON outputs, synthetic demo.