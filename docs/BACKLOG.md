# Backlog

Directions under consideration for segreport. Nothing here is scheduled or a commitment unless stated; each item explains what would justify it and what is out of scope. Released work, including the evidence study and DICOM SEG input in v0.3.0, is recorded in [`CHANGELOG.md`](../CHANGELOG.md).

## In progress for v0.3.0

### Native DOCX and PDF export

**Question.** The self-contained HTML report covers viewing, sharing and printing to PDF. A native editable DOCX or a PDF produced directly by segreport is being added as an optional export for `report` and `compare`, without changing the HTML/CSV/JSON contracts or the default install.

**Scope.** Optional `export` extra (python-docx and ReportLab, lazy imports); output files alongside the existing HTML in `--out`; English and Chinese; both single and comparison reports. Not a general document templating engine, not a new report layout, and not a replacement for the browser-printable HTML. Scope and acceptance criteria are recorded in the v0.3.0 changelog when released.

## No other open candidates

v0.3.0 completes the three directions previously tracked here (evidence strengthening, DICOM SEG input and native export). New proposals must fit the focused evaluation-report scope and start from a concrete user need; GUI/web applications, detection/classification metrics, geospatial adapters, training/inference and general-purpose DICOM viewers or PACS clients are non-goals in [`DESIGN.md`](DESIGN.md), not backlog items.