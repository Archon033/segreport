from __future__ import annotations

from pathlib import Path

import numpy as np

from segreport.io.nifti import save_nifti_mask
from segreport.io.png import save_png_mask


def write_png_pair(root: Path, cases: dict[str, tuple[np.ndarray, np.ndarray]]) -> tuple[Path, Path]:
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    for case_id, (gt, pred) in cases.items():
        save_png_mask(gt_dir / f'{case_id}.png', gt)
        save_png_mask(pred_dir / f'{case_id}.png', pred)
    return gt_dir, pred_dir


def write_nifti_pair(
    root: Path,
    cases: dict[str, tuple[np.ndarray, np.ndarray]],
    spacing: tuple[float, float, float] = (1.0, 1.0, 2.5),
) -> tuple[Path, Path]:
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    for case_id, (gt, pred) in cases.items():
        save_nifti_mask(gt_dir / f'{case_id}.nii.gz', gt, spacing)
        save_nifti_mask(pred_dir / f'{case_id}.nii.gz', pred, spacing)
    return gt_dir, pred_dir
