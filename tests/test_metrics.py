from __future__ import annotations

import numpy as np
import pytest
from scipy.spatial.distance import cdist

from segreport.io.loader import binary_mask, known_labels
from segreport.metrics import boundary_distances, compute_metrics, surface_mask


def _brute_surface(mask: np.ndarray) -> np.ndarray:
    m = np.asarray(mask, dtype=bool)
    surf = np.zeros_like(m)
    for idx in np.argwhere(m):
        interior = True
        for ax in range(m.ndim):
            for delta in (-1, 1):
                nb = idx.copy()
                nb[ax] += delta
                if nb[ax] < 0 or nb[ax] >= m.shape[ax] or not m[tuple(nb)]:
                    interior = False
                    break
            if not interior:
                break
        if not interior:
            surf[tuple(idx)] = True
    return surf


def _brute_distances(gt: np.ndarray, pred: np.ndarray, spacing: tuple[float, ...]) -> tuple[float, float]:
    gs = _brute_surface(gt)
    ps = _brute_surface(pred)
    gc = np.argwhere(gs).astype(float) * np.asarray(spacing, dtype=float)
    pc = np.argwhere(ps).astype(float) * np.asarray(spacing, dtype=float)
    dist = cdist(gc, pc)
    pooled = np.concatenate([dist.min(axis=1), dist.min(axis=0)])
    return float(np.percentile(pooled, 95)), float(pooled.mean())


def test_exact_overlap_scores():
    gt = np.zeros((10, 10), dtype=bool)
    gt[2:6, 2:6] = True
    pred = np.zeros((10, 10), dtype=bool)
    pred[2:5, 2:5] = True
    m = compute_metrics(gt, pred, (1.0, 1.0))
    assert (m['tp'], m['fp'], m['fn']) == (9, 0, 7)
    assert m['gt_voxels'] == 16 and m['pred_voxels'] == 9
    assert m['dsc'] == pytest.approx(2 * 9 / 25)
    assert m['iou'] == pytest.approx(9 / 16)
    assert m['precision'] == pytest.approx(1.0)
    assert m['recall'] == pytest.approx(9 / 16)
    assert m['undefined'] == {}


def test_perfect_match_identical():
    mask = np.zeros((8, 8), dtype=bool)
    mask[1:5, 2:7] = True
    m = compute_metrics(mask, mask.copy(), (1.0, 1.0))
    assert m['dsc'] == pytest.approx(1.0)
    assert m['iou'] == pytest.approx(1.0)
    assert m['precision'] == pytest.approx(1.0)
    assert m['recall'] == pytest.approx(1.0)
    assert m['hd95'] == pytest.approx(0.0)
    assert m['asd'] == pytest.approx(0.0)
    assert m['undefined'] == {}


def test_both_empty_rules():
    empty = np.zeros((5, 5), dtype=bool)
    m = compute_metrics(empty, empty.copy(), (1.0, 1.0))
    assert m['dsc'] == 1.0 and m['iou'] == 1.0
    assert m['hd95'] == 0.0 and m['asd'] == 0.0
    assert m['precision'] is None and m['recall'] is None
    assert m['undefined'] == {
        'precision': 'no_predicted_positives',
        'recall': 'no_ground_truth_positives',
    }


def test_empty_ground_truth_with_prediction():
    empty = np.zeros((6, 6), dtype=bool)
    pred = np.zeros((6, 6), dtype=bool)
    pred[1:3, 1:3] = True
    m = compute_metrics(empty, pred, (1.0, 1.0))
    assert m['tp'] == 0 and m['fp'] == 4 and m['fn'] == 0
    assert m['dsc'] == 0.0 and m['iou'] == 0.0
    assert m['precision'] == 0.0 and m['recall'] is None
    assert m['hd95'] is None and m['asd'] is None
    assert m['undefined'] == {
        'recall': 'no_ground_truth_positives',
        'hd95': 'empty_ground_truth',
        'asd': 'empty_ground_truth',
    }


def test_empty_prediction_with_ground_truth():
    gt = np.zeros((6, 6), dtype=bool)
    gt[1:3, 1:3] = True
    empty = np.zeros((6, 6), dtype=bool)
    m = compute_metrics(gt, empty, (1.0, 1.0))
    assert m['tp'] == 0 and m['fp'] == 0 and m['fn'] == 4
    assert m['dsc'] == 0.0 and m['iou'] == 0.0
    assert m['precision'] is None and m['recall'] == 0.0
    assert m['hd95'] is None and m['asd'] is None
    assert m['undefined'] == {
        'precision': 'no_predicted_positives',
        'hd95': 'empty_prediction',
        'asd': 'empty_prediction',
    }


def test_disjoint_masks():
    gt = np.zeros((10, 10), dtype=bool)
    gt[0:3, 0:3] = True
    pred = np.zeros((10, 10), dtype=bool)
    pred[5:8, 5:8] = True
    m = compute_metrics(gt, pred, (1.0, 1.0))
    assert (m['tp'], m['fp'], m['fn']) == (0, 9, 9)
    assert m['dsc'] == 0.0 and m['iou'] == 0.0
    assert m['precision'] == 0.0 and m['recall'] == 0.0
    assert m['hd95'] is not None and m['hd95'] > 0
    assert m['asd'] is not None and m['asd'] > 0


def test_single_pixel_shift_2d_with_spacing():
    gt = np.zeros((11, 11), dtype=bool)
    gt[5, 5] = True
    pred = np.zeros((11, 11), dtype=bool)
    pred[5, 7] = True
    m = compute_metrics(gt, pred, (1.0, 1.0))
    assert m['hd95'] == pytest.approx(2.0)
    assert m['asd'] == pytest.approx(2.0)
    m2 = compute_metrics(gt, pred, (0.5, 0.5))
    assert m2['hd95'] == pytest.approx(1.0)
    assert m2['asd'] == pytest.approx(1.0)


def test_single_voxel_shift_3d_anisotropic():
    gt = np.zeros((7, 7, 7), dtype=bool)
    gt[3, 3, 3] = True
    pred = np.zeros((7, 7, 7), dtype=bool)
    pred[3, 3, 4] = True
    m = compute_metrics(gt, pred, (1.0, 1.0, 2.5))
    assert m['hd95'] == pytest.approx(2.5)
    assert m['asd'] == pytest.approx(2.5)
    m2 = compute_metrics(gt, pred, (1.0, 1.0, 1.0))
    assert m2['hd95'] == pytest.approx(1.0)
    assert m2['asd'] == pytest.approx(1.0)


def test_hd95_matches_bruteforce_2d_random():
    rng = np.random.default_rng(20261224)
    checked = 0
    for _ in range(20):
        gt = rng.random((12, 12)) < 0.3
        pred = rng.random((12, 12)) < 0.3
        if not gt.any() or not pred.any():
            continue
        spacing = (0.8, 1.3)
        hd95, asd = _brute_distances(gt, pred, spacing)
        m = compute_metrics(gt, pred, spacing)
        assert m['hd95'] == pytest.approx(hd95, rel=1e-6, abs=1e-9)
        assert m['asd'] == pytest.approx(asd, rel=1e-6, abs=1e-9)
        checked += 1
    assert checked >= 8


def test_hd95_matches_bruteforce_3d_random():
    rng = np.random.default_rng(7)
    checked = 0
    for _ in range(15):
        gt = rng.random((6, 6, 5)) < 0.35
        pred = rng.random((6, 6, 5)) < 0.35
        if not gt.any() or not pred.any():
            continue
        spacing = (1.0, 0.7, 2.5)
        hd95, asd = _brute_distances(gt, pred, spacing)
        m = compute_metrics(gt, pred, spacing)
        assert m['hd95'] == pytest.approx(hd95, rel=1e-6, abs=1e-9)
        assert m['asd'] == pytest.approx(asd, rel=1e-6, abs=1e-9)
        checked += 1
    assert checked >= 5


def test_surface_of_single_voxel_is_itself():
    mask = np.zeros((5, 5), dtype=bool)
    mask[2, 2] = True
    assert surface_mask(mask).tolist() == mask.tolist()
    m = compute_metrics(mask, mask.copy(), (1.0, 1.0))
    assert m['hd95'] == 0.0 and m['asd'] == 0.0


def test_spacing_and_shape_validation():
    a = np.ones((4, 4), dtype=bool)
    b = np.ones((4, 4), dtype=bool)
    with pytest.raises(ValueError):
        boundary_distances(a, b, (1.0,))
    with pytest.raises(ValueError):
        boundary_distances(a, np.ones((4, 5), dtype=bool), (1.0, 1.0))
    with pytest.raises(ValueError):
        compute_metrics(a, np.ones((4, 5), dtype=bool), (1.0, 1.0))


def test_ignore_removes_label_before_metrics_and_autodetect():
    mask = np.array([[0, 1, 255], [1, 255, 0], [2, 2, 0]], dtype=np.int64)
    ignore = (255,)
    fg = binary_mask(mask, 1, ignore)
    assert fg.tolist() == [[False, True, False], [True, False, False], [False, False, False]]
    assert known_labels(mask, ignore) == {1, 2}
    assert known_labels(mask, ()) == {1, 2, 255}
    assert known_labels(np.zeros((3, 3), dtype=np.int64), ()) == set()


def test_3d_identical_volume_zero_distance():
    vol = np.zeros((8, 8, 6), dtype=bool)
    vol[2:6, 2:6, 1:5] = True
    m = compute_metrics(vol, vol.copy(), (1.0, 1.0, 2.5))
    assert m['dsc'] == 1.0
    assert m['hd95'] == 0.0 and m['asd'] == 0.0
