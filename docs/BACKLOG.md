# Backlog

Delivered in 0.2.0 (kept for history):
- Real public dataset case study on Kvasir-SEG — `examples/kvasir_seg/`, results in `docs/CASE_STUDY_KVASIR.md`.
- Paired baseline-vs-candidate comparison report — `segreport compare` (paired Δ, paired bootstrap CI, win/tie and undefined counts, A/B degradation gallery).
- Paper/technical-report visual redesign — `docs/STYLE.md`.

Still open (not implemented unless approved):
- Detection/classification metrics (the paired compare mode covers paired segmentation scores only).
- Multi-seed/cross-validation case study and an ablation separating Dice loss, schedule length and augmentation (current B changes all three).
- DOCX/PDF export using the existing report pipeline.
- GeoTIFF / remote-sensing adapters and DICOM support.
- GUI or web front-end.
- PyPI trusted publishing / release automation.
- Resume and interview material (separate task after MVP).