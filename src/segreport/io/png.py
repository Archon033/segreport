from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from ..errors import DataValidationError


def _check_mode(mode: str, path: Path) -> None:
    if mode in ('1', 'L', 'I', 'P') or mode.startswith('I;16'):
        return
    raise DataValidationError(
        f'{path}: unsupported PNG mode {mode!r} for a label mask; '
        'expected a single-channel integer PNG (1, L, I, I;16, P)'
    )


def load_png_mask(path: Path) -> np.ndarray:
    try:
        with Image.open(path) as im:
            _check_mode(im.mode, path)
            arr = np.asarray(im)
    except DataValidationError:
        raise
    except Exception as exc:
        raise DataValidationError(f'{path}: cannot read PNG mask: {exc}') from exc
    if arr.ndim != 2:
        raise DataValidationError(f'{path}: PNG mask must be 2D, got shape {arr.shape}')
    if arr.dtype.kind not in ('i', 'u', 'b'):
        raise DataValidationError(f'{path}: PNG mask must contain integer labels, got dtype {arr.dtype}')
    return arr.astype(np.int64, copy=False)


def load_rgb_image(path: Path) -> np.ndarray:
    try:
        with Image.open(path) as im:
            arr = np.asarray(im.convert('RGB'))
    except Exception as exc:
        raise DataValidationError(f'{path}: cannot read image: {exc}') from exc
    if arr.ndim != 3 or arr.shape[2] != 3:
        raise DataValidationError(f'{path}: image must decode to an RGB array')
    return arr


def save_png_mask(path: Path, mask: np.ndarray) -> None:
    arr = np.asarray(mask)
    if arr.ndim != 2:
        raise ValueError(f'mask must be 2D, got shape {arr.shape}')
    if arr.dtype.kind not in ('i', 'u'):
        raise ValueError('mask must contain integer labels')
    lo = int(arr.min()) if arr.size else 0
    hi = int(arr.max()) if arr.size else 0
    if lo < 0:
        raise ValueError('PNG mask labels must be non-negative; use NIfTI for negative labels')
    if hi <= 255:
        img = Image.fromarray(arr.astype(np.uint8))
    elif hi <= 65535:
        img = Image.fromarray(arr.astype(np.uint16))
    else:
        raise ValueError('PNG masks support labels 0..65535; use NIfTI for larger label ids')
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
