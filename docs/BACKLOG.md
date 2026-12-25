# Backlog

Directions under consideration for segreport. Nothing here is scheduled or a commitment unless stated; each item explains what would justify it and what is out of scope. Released work is recorded in [`CHANGELOG.md`](../CHANGELOG.md).

## No open candidates

v0.3.2 is a correctness patch: a post-release audit found and reproduced two validation gaps, now fixed with regression tests. DICOM slice stacks whose origins drift in the imaging plane are rejected instead of being accepted as a regular grid with misreported spacing; explicit foreground labels may not include background label 0. Legal axial and oblique stacks keep their existing output. This patch adds no feature or queued direction and does not widen the DICOM contract. v0.3.1 fixed the PDF summary note pagination defect found in a real public-data trial. v0.3.0 completed the three directions selected for this cycle: the multi-seed factorial and cross-validation evidence study in [`examples/kvasir_seg`](../examples/kvasir_seg), optional DICOM SEG input, and optional native DOCX/PDF export. All three are implemented, documented and covered by tests; there is no in-progress or queued item for the next release.

New proposals must fit the focused evaluation-report scope and start from a concrete user need. GUI/web applications, detection/classification metrics, geospatial adapters, training/inference and general-purpose DICOM viewers or PACS clients are non-goals in [`DESIGN.md`](DESIGN.md), not backlog items. Intermediate metric arcs or clDice/NSD, resampling/registration and interactive report editing are not planned.
