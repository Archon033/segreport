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
- Units: mm when spacing is supplied/read from NIfTI; otherwise pixel/voxel units (2D default spacing 1×1 is marked assumed in the report).

## Aggregation and CI
- Per-label statistics over cases with defined values: mean, sample standard deviation (n-1; omitted if n < 2).
- 95% CI: nonparametric bootstrap over cases with replacement (default 1,000 resamples, fixed seed 0), percentile interval; omitted when defined n < 2.
- `summary.csv` and `metrics.json` include n defined, n undefined, empty GT/pred case counts.

## Known limitations
- No resampling, registration or orientation correction. Shape mismatch and spacing mismatch (> 0.1% relative) are errors; affine/orientation differences are warnings.
- HD95/ASD depend on the surface definition above; other tools may use a different boundary/percentile convention.
- 3D overlays show the slice along the last axis with the most errors (not all slices).
- No model inference: predictions are evaluated as provided.