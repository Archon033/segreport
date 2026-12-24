# segreport — Metrics and edge-case policy

All metrics are computed per label (one-vs-rest) over pixels/voxels that are not ignore labels. Ignore labels are set to background before any computation.

## Core counts
- TP = |GT_fg ∩ Pred_fg|; FP = |Pred_fg \ GT_fg|; FN = |GT_fg \ Pred_fg|.
- DSC = 2·TP / (2·TP + FP + FN).
- IoU = TP / (TP + FP + FN).
- Precision = TP / (TP + FP).
- Recall = TP / (TP + FN).

## Empty-case policy
| GT | Pred | DSC | IoU | Precision | Recall | HD95 / ASD |
|---|---|---|---|---|---|---|
| empty | empty | 1 | 1 | undefined | undefined | 0 |
| empty | non-empty | 0 | 0 | 0 | undefined | undefined |
| non-empty | empty | 0 | 0 | undefined | 0 | undefined |
| non-empty | non-empty | formula | formula | formula | formula | distance |

Undefined reasons are recorded per case/label in CSV (`undefined_reasons`) and JSON (`undefined`). Aggregates use defined values only and report the undefined counts.

## HD95 and ASD
- Surface voxels = foreground minus its erosion with 4-neighbourhood (2D) or 6-neighbourhood (3D) connectivity (`scipy.ndimage.binary_erosion` with `border_value=0`).
- Directed distances: for every GT surface voxel, Euclidean distance to the nearest Pred surface voxel; and vice versa. Distances use voxel spacing via `scipy.ndimage.distance_transform_edt(..., sampling=spacing)`.
- Pooled distances = concatenation of both directions.
- HD95 = 95th percentile of pooled distances (numpy linear interpolation).
- ASD = mean of pooled distances.
- Both empty: HD95 = ASD = 0. Either empty: undefined.
- Units: mm when spacing is supplied for PNG, read from NIfTI, or read from DICOM SEG geometry (both the row/column spacing and, for multi-frame stacks, the slice spacing along the normal); otherwise pixel/voxel units (2D PNG default spacing 1×1 is marked assumed in the report). DICOM SEG distances are therefore in mm even for a single frame.

## Aggregation and CI
- Per-label statistics over cases with defined values: mean, sample standard deviation (n-1; omitted if n < 2).
- 95% CI: nonparametric bootstrap over cases with replacement (default 1,000 resamples, fixed seed 0), percentile interval; omitted when defined n < 2.
- `summary.csv` and `metrics.json` include n defined, n undefined, empty GT/pred case counts.

## Paired comparison (segreport compare)
- Same GT, two prediction sets: A is the baseline, B the candidate. Every row is one case x label; Δ = B − A.
- A metric enters the paired statistic for a case only when both A and B define it. Otherwise the case is excluded from that metric and counted as: only A defined, only B defined, or both undefined. Undefined values are never imputed.
- Per label and metric: n_pairs (cases with both defined), mean_A, mean_B, mean_delta (all on the same n_pairs cases), and case-level percentile bootstrap 95% CI of the paired mean difference (default 1000 resamples, seed 0; omitted when n_pairs < 2 or bootstrap = 0). The bootstrap resamples cases, so A and B stay paired within each resample.
- Direction: higher is better for DSC, IoU, Precision, Recall; lower is better for HD95, ASD. A negative ΔHD95 means B has smaller boundary distances.
- Win counts use a strict comparison with zero, no tolerance: Δ > 0 is a win for B on higher-is-better metrics and a loss on distance metrics; Δ < 0 the reverse; Δ == 0 is a tie. Tiny floating-point differences count as wins or losses, not ties.
- Degradation gallery: per label, the top-k lowest ΔDSC and top-k highest ΔHD95 among pairs where both values are defined. Ties in Δ are ordered by case id. Cases with an undefined side do not enter the gallery ranking; they remain visible in the per-case table and undefined counts. When fewer than k cases actually got worse, the ranking still lists the lowest/highest deltas, which may be zero (tie) or an improvement; read the sign.
- Overlays for A and B use the same GT (TP grey, FP red, FN blue). 2D uses the optional background image for both. 3D overlays pick the last-axis slice with the most errors for each side separately and label it (A and B can show different slices).
- Validation: GT, A and B must share one modality (all PNG, all NIfTI or all DICOM SEG) and exactly the same case ids; within every case GT/A/B shapes and spacings must agree under the same rules as report mode. DICOM SEG additionally requires matching orientation, origin and slice positions, and actual A/B prediction spacings are checked against each other as well as against GT. --images is 2D-only. Auto labels are the union of non-zero, non-ignore labels in GT, A and B; a label outside --labels is an error naming the side(s).
- Outputs: compare.csv and compare.json summary fields n_pairs, n_total, mean_a, mean_b, mean_delta, ci_low, ci_high, b_better, a_better, ties, n_only_a, n_only_b, n_both_undefined. compare.json also stores every pair (a, b, delta for all six metrics) and the gallery selection.

## Known limitations
- No resampling, registration or orientation correction. Shape mismatch and spacing mismatch (outside rtol=1e-3, atol=1e-4 mm) are errors. NIfTI affine/orientation differences are warnings only; DICOM SEG geometry differences (spacing, direction, origin, slice positions) are errors.
- DICOM SEG support is limited to native uncompressed BINARY segmentation objects on a regular grid (single frame or a complete stack along the slice normal). Fractional maps, compressed/encapsulated pixel data, RTSTRUCT and other SOP classes are rejected; frames are labelled by SegmentNumber and may not overlap. No DICOM viewer or clinical validation is implied.
- HD95/ASD depend on the surface definition above; other tools may use a different boundary/percentile convention.
- 3D overlays show the slice along the last axis with the most errors (not all slices).
- No model inference: predictions are evaluated as provided.
