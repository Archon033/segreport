# Backlog

Directions under consideration for segreport. Nothing here is scheduled or a commitment; each item states what would justify it and what is out of scope. Released work is recorded in [`CHANGELOG.md`](../CHANGELOG.md).

## Next technical investigation

### Multi-seed, cross-validation and ablation study

**Question.** In the Kvasir-SEG case study, candidate B changes three factors at once (soft-Dice loss, schedule length, augmentation), and the result comes from one 800/200 split. The current evidence cannot say which change contributed how much, or how stable the paired difference is across data splits.

**Scope.** `examples/kvasir_seg/` and the case-study document only. This is an evidence-strengthening study; it adds no runtime options, package features or dependencies.

- Repeat baseline and candidate training across multiple seeds and/or folds, reporting the variability of per-label metrics and paired deltas together with win/tie counts. Keep the configurations deterministic and record them with the results.
- Add an ablation that separates the contributions of soft-Dice loss, schedule length and augmentation.
- Completion means the measured results, including variation and any ambiguous or negative outcomes, are written into the case study and the claims are revised to match the evidence.

## Candidates gated on a concrete need

These directions fit the evaluation-report scope but are not current features. They should be considered only when a specific user need defines the data or delivery contract; they are not prerequisites for the first PyPI release.

### DICOM input

**Why it fits.** Medical segmentation masks are close to the existing NIfTI path and the Kvasir-SEG example. The package currently accepts only PNG label maps and NIfTI volumes.

**Entry condition.** A concrete dataset or workflow delivers segmentation masks only as DICOM. Before implementation, define which segmentation representation is in scope, and how spacing, orientation and inconsistent geometry are reported without silently resampling. This would be a focused input reader, not a general DICOM viewer, PACS client or clinical workflow.

### Native DOCX and PDF export

**Why it fits.** It is an output-layer extension of the same evaluation report for readers who need an editable document or a file produced directly by the tool.

**Entry condition.** A concrete delivery or editing requirement that the self-contained HTML report cannot meet. Printing HTML to PDF already covers ordinary viewing and archiving; PDF export should be scoped against that baseline. DOCX would need its own template with comparable tables, figures, captions and accessibility, kept consistent with the HTML report. Until then, HTML and browser printing remain the supported outputs.