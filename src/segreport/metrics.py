from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi

METRIC_KEYS = ('dsc', 'iou', 'precision', 'recall', 'hd95', 'asd')


def surface_mask(mask: np.ndarray) -> np.ndarray:
    mask = np.asarray(mask, dtype=bool)
    structure = ndi.generate_binary_structure(mask.ndim, 1)
    eroded = ndi.binary_erosion(mask, structure=structure, border_value=0)
    return mask & ~eroded


def boundary_distances(gt: np.ndarray, pred: np.ndarray, spacing: tuple[float, ...]) -> tuple[float, float]:
    gt = np.asarray(gt, dtype=bool)
    pred = np.asarray(pred, dtype=bool)
    if gt.shape != pred.shape:
        raise ValueError(f'mask shape mismatch: {gt.shape} vs {pred.shape}')
    if len(spacing) != gt.ndim:
        raise ValueError(f'spacing must have {gt.ndim} values, got {len(spacing)}')
    gt_s = surface_mask(gt)
    pred_s = surface_mask(pred)
    if not gt_s.any():
        gt_s = gt
    if not pred_s.any():
        pred_s = pred
    dt_pred = ndi.distance_transform_edt(~pred_s, sampling=spacing)
    d_gp = dt_pred[gt_s]
    dt_gt = ndi.distance_transform_edt(~gt_s, sampling=spacing)
    d_pg = dt_gt[pred_s]
    pooled = np.concatenate([np.asarray(d_gp, dtype=np.float64), np.asarray(d_pg, dtype=np.float64)])
    hd95 = float(np.percentile(pooled, 95))
    asd = float(pooled.mean())
    return hd95, asd


def compute_metrics(gt: np.ndarray, pred: np.ndarray, spacing: tuple[float, ...]) -> dict:
    gt = np.asarray(gt, dtype=bool)
    pred = np.asarray(pred, dtype=bool)
    if gt.shape != pred.shape:
        raise ValueError(f'mask shape mismatch: {gt.shape} vs {pred.shape}')
    tp = int(np.count_nonzero(gt & pred))
    fp = int(np.count_nonzero(pred & ~gt))
    fn = int(np.count_nonzero(gt & ~pred))
    gt_n = tp + fn
    pred_n = tp + fp

    denom = 2 * tp + fp + fn
    dsc = 1.0 if denom == 0 else (2.0 * tp) / denom
    union = tp + fp + fn
    iou = 1.0 if union == 0 else tp / union

    undefined: dict[str, str] = {}
    if tp + fp == 0:
        precision: float | None = None
        undefined['precision'] = 'no_predicted_positives'
    else:
        precision = tp / (tp + fp)
    if tp + fn == 0:
        recall: float | None = None
        undefined['recall'] = 'no_ground_truth_positives'
    else:
        recall = tp / (tp + fn)

    if gt_n == 0 and pred_n == 0:
        hd95: float | None = 0.0
        asd: float | None = 0.0
    elif gt_n == 0:
        hd95 = None
        asd = None
        undefined['hd95'] = 'empty_ground_truth'
        undefined['asd'] = 'empty_ground_truth'
    elif pred_n == 0:
        hd95 = None
        asd = None
        undefined['hd95'] = 'empty_prediction'
        undefined['asd'] = 'empty_prediction'
    else:
        hd95, asd = boundary_distances(gt, pred, spacing)

    return {
        'gt_voxels': gt_n,
        'pred_voxels': pred_n,
        'tp': tp,
        'fp': fp,
        'fn': fn,
        'dsc': float(dsc),
        'iou': float(iou),
        'precision': precision,
        'recall': recall,
        'hd95': hd95,
        'asd': asd,
        'undefined': undefined,
    }
