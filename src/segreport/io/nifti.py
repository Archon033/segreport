from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import nibabel as nib
import numpy as np

from ..errors import DataValidationError


@dataclass(frozen=True)
class NiftiMask:
    data: np.ndarray
    spacing: tuple[float, float, float]
    affine: np.ndarray
    orientation: tuple


def load_nifti_mask(path: Path) -> NiftiMask:
    try:
        img = nib.load(str(path))
        data = np.asanyarray(img.dataobj)
        affine = np.asarray(img.affine, dtype=float).copy()
        zooms = tuple(float(v) for v in img.header.get_zooms())
    except Exception as exc:
        raise DataValidationError(f'{path}: cannot read NIfTI mask: {exc}') from exc
    if data.ndim != 3:
        raise DataValidationError(f'{path}: NIfTI mask must be 3D, got shape {data.shape}')
    if data.dtype.kind not in ('i', 'u'):
        raise DataValidationError(
            f'{path}: NIfTI mask must contain integer labels, got dtype {data.dtype}; '
            'save label volumes as an integer dtype'
        )
    if len(zooms) < 3:
        raise DataValidationError(f'{path}: NIfTI header does not provide 3D spacing')
    spacing = zooms[:3]
    if any((not np.isfinite(v)) or v <= 0 for v in spacing):
        raise DataValidationError(f'{path}: invalid NIfTI spacing {spacing}')
    orientation = tuple(nib.aff2axcodes(affine))
    return NiftiMask(data=data.astype(np.int64, copy=False), spacing=spacing, affine=affine, orientation=orientation)


def save_nifti_mask(path: Path, mask: np.ndarray, spacing: tuple[float, float, float]) -> None:
    arr = np.asarray(mask)
    if arr.ndim != 3:
        raise ValueError(f'mask must be 3D, got shape {arr.shape}')
    if arr.dtype.kind not in ('i', 'u'):
        raise ValueError('mask must contain integer labels')
    affine = np.diag([float(spacing[0]), float(spacing[1]), float(spacing[2]), 1.0])
    img = nib.Nifti1Image(arr.astype(np.int16), affine)
    img.header.set_zooms(tuple(float(v) for v in spacing))
    path.parent.mkdir(parents=True, exist_ok=True)
    nib.save(img, str(path))
