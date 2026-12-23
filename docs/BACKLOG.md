# Backlog

Possible directions for segreport that are not scheduled. This is a list of ideas for discussion, not a commitment or a release plan. Released changes are recorded in [`CHANGELOG.md`](../CHANGELOG.md).

## Evaluation

- **Detection and classification metrics.** `compare` currently covers paired segmentation scores only.
- **Multi-seed and cross-validation case study, plus an ablation.** The Kvasir-SEG candidate B changes three factors at once (soft-Dice loss, schedule length, augmentation). A follow-up experiment could separate their contributions and report variation across splits.

## Outputs and integrations

- **DOCX/PDF export** built on the existing report data and HTML layout.
- **GeoTIFF and remote-sensing adapters.**
- **DICOM input** with explicit spacing and orientation checks consistent with the NIfTI path.
- **Desktop GUI or web front-end.** The HTML report is the current interface.

## Notes

Each direction would need a concrete use case, a defined metric or output contract, and tests before it is added. New metrics must document their empty-case behaviour and be covered by hand-calculated checks.