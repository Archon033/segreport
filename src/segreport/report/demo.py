from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np

from ..config import CompareConfig, RunConfig
from ..io.nifti import save_nifti_mask
from ..io.png import save_png_mask
from ..pipeline import run_report
from ..compare import run_compare


def _ellipse2(shape: tuple[int, int], cy: int, cx: int, ry: float, rx: float) -> np.ndarray:
    yy, xx = np.ogrid[: shape[0], : shape[1]]
    return (((yy - cy) / ry) ** 2 + ((xx - cx) / rx) ** 2) <= 1.0


def _ellipsoid3(shape: tuple[int, int, int], c0: int, c1: int, c2: int, r0: float, r1: float, r2: float) -> np.ndarray:
    g0, g1, g2 = np.ogrid[: shape[0], : shape[1], : shape[2]]
    return (((g0 - c0) / r0) ** 2 + ((g1 - c1) / r1) ** 2 + ((g2 - c2) / r2) ** 2) <= 1.0


def _make_2d_cases() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    shape = (256, 256)
    base = np.zeros(shape, dtype=np.int64)
    base[_ellipse2(shape, 128, 128, 48, 70)] = 1
    base[_ellipse2(shape, 36, 214, 10, 10)] = 2
    cases: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    gt = base.copy()
    cases['case_01_good'] = (gt, base.copy())
    gt = base.copy()
    pred = base.copy()
    pred[_ellipse2(shape, 128, 100, 24, 30) & (pred == 1)] = 0
    cases['case_02_missing_part'] = (gt, pred)
    gt = base.copy()
    pred = np.zeros(shape, dtype=np.int64)
    pred[_ellipse2(shape, 128, 128, 56, 78)] = 1
    pred[_ellipse2(shape, 36, 214, 10, 10)] = 2
    cases['case_03_over_segmented'] = (gt, pred)
    gt = base.copy()
    cases['case_04_shifted'] = (gt, np.roll(base, shift=(6, -5), axis=(0, 1)))
    empty = np.zeros(shape, dtype=np.int64)
    cases['case_05_both_empty'] = (empty.copy(), empty.copy())
    gt = np.zeros(shape, dtype=np.int64)
    pred = np.zeros(shape, dtype=np.int64)
    pred[_ellipse2(shape, 190, 64, 16, 22)] = 1
    cases['case_06_false_positive'] = (gt, pred)
    return cases


def _make_2d_pred_b() -> dict[str, np.ndarray]:
    """Candidate B for the 2D comparison demo.

    B is a second set of controlled perturbations, not a model output. It is
    closer to the truth on the missing-part and over-segmented cases, leaves
    the good case untouched, fixes the false positive, and is deliberately
    worse on the shifted case so that the degradation gallery has something
    real to show.
    """
    shape = (256, 256)
    base = np.zeros(shape, dtype=np.int64)
    base[_ellipse2(shape, 128, 128, 48, 70)] = 1
    base[_ellipse2(shape, 36, 214, 10, 10)] = 2
    out: dict[str, np.ndarray] = {}
    out['case_01_good'] = base.copy()
    b = base.copy()
    b[_ellipse2(shape, 128, 112, 14, 16) & (b == 1)] = 0
    out['case_02_missing_part'] = b
    b = np.zeros(shape, dtype=np.int64)
    b[_ellipse2(shape, 128, 128, 52, 74)] = 1
    b[_ellipse2(shape, 36, 214, 10, 10)] = 2
    out['case_03_over_segmented'] = b
    out['case_04_shifted'] = np.roll(base, shift=(10, -8), axis=(0, 1))
    out['case_05_both_empty'] = np.zeros(shape, dtype=np.int64)
    out['case_06_false_positive'] = np.zeros(shape, dtype=np.int64)
    return out


def _make_3d_cases() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    shape = (64, 64, 48)
    base = np.zeros(shape, dtype=np.int64)
    base[_ellipsoid3(shape, 32, 32, 24, 16, 14, 10)] = 1
    cases: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    cases['case_01_good'] = (base.copy(), base.copy())
    pred = np.zeros(shape, dtype=np.int64)
    pred[_ellipsoid3(shape, 32, 32, 24, 19, 17, 12)] = 1
    cases['case_02_dilated'] = (base.copy(), pred)
    cases['case_03_shifted'] = (base.copy(), np.roll(base, shift=3, axis=2))
    cases['case_04_empty_prediction'] = (base.copy(), np.zeros(shape, dtype=np.int64))
    return cases


def make_demo(out_dir: Path, lang: str = 'en') -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if lang == 'zh':
        note = '演示预测是对真值的受控扰动，不是模型输出。'
    else:
        note = 'Demo predictions are controlled perturbations of the ground truth; they are not model outputs.'

    base2 = out_dir / '2d'
    gt_dir2 = base2 / 'gt'
    pred_dir2 = base2 / 'pred'
    pred_b_dir2 = base2 / 'pred_b'
    pred_b2 = _make_2d_pred_b()
    for case_id, (gt, pred) in _make_2d_cases().items():
        save_png_mask(gt_dir2 / f'{case_id}.png', gt)
        save_png_mask(pred_dir2 / f'{case_id}.png', pred)
        save_png_mask(pred_b_dir2 / f'{case_id}.png', pred_b2[case_id])
    cfg2 = RunConfig(
        gt_dir=gt_dir2,
        pred_dir=pred_dir2,
        out_dir=base2 / 'report',
        labels=(1, 2),
        spacing=(0.25, 0.25),
        top_k=3,
        bootstrap=500,
        seed=0,
        lang=lang,
    )
    run_report(cfg2, note=note)
    compare_note = (
        '演示预测 A、B 都是对真值的受控扰动，不是模型输出。B 在缺块、过分割上更接近真值，在平移案例上故意更差，用来同时演示改善与退化。'
        if lang == 'zh'
        else 'Demo predictions A and B are both controlled perturbations of the ground truth, not model outputs. B is closer on the missing-part and over-segmented cases and deliberately worse on the shifted case, so both improvement and regression are shown.'
    )
    run_compare(
        CompareConfig(
            gt_dir=gt_dir2,
            pred_a_dir=pred_dir2,
            pred_b_dir=pred_b_dir2,
            out_dir=base2 / 'compare',
            labels=(1, 2),
            spacing=(0.25, 0.25),
            top_k=3,
            bootstrap=500,
            seed=0,
            lang=lang,
        ),
        note=compare_note,
    )

    base3 = out_dir / '3d'
    gt_dir3 = base3 / 'gt'
    pred_dir3 = base3 / 'pred'
    spacing3: tuple[float, float, float] = (1.0, 1.0, 2.5)
    for case_id, (gt, pred) in _make_3d_cases().items():
        save_nifti_mask(gt_dir3 / f'{case_id}.nii.gz', gt, spacing3)
        save_nifti_mask(pred_dir3 / f'{case_id}.nii.gz', pred, spacing3)
    cfg3 = RunConfig(
        gt_dir=gt_dir3,
        pred_dir=pred_dir3,
        out_dir=base3 / 'report',
        labels=(1,),
        top_k=3,
        bootstrap=500,
        seed=0,
        lang=lang,
    )
    run_report(cfg3, note=note)

    report_2d = out_dir / 'report_2d.html'
    report_3d = out_dir / 'report_3d.html'
    report_compare = out_dir / 'report_compare.html'
    shutil.copyfile(base2 / 'report' / 'report.html', report_2d)
    shutil.copyfile(base3 / 'report' / 'report.html', report_3d)
    shutil.copyfile(base2 / 'compare' / 'compare.html', report_compare)
    return {
        'report_2d': report_2d,
        'report_3d': report_3d,
        'report_compare': report_compare,
        'data_2d': base2,
        'data_3d': base3,
    }
