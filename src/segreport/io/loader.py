from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..config import RunConfig
from ..errors import DataValidationError
from .dicom import DIRECTION_ATOL, NORMAL_ATOL, POSITION_ATOL, load_dicom_mask
from .nifti import load_nifti_mask
from .pairing import CasePaths
from .png import load_png_mask, load_rgb_image


@dataclass
class LoadedCase:
    gt: np.ndarray
    pred: np.ndarray
    spacing: tuple[float, ...]
    image: np.ndarray | None
    warnings: list[str]
    # Actual prediction spacing when it can differ from the reference spacing (DICOM only).
    pred_spacing: tuple[float, ...] | None = None


def binary_mask(mask: np.ndarray, label: int, ignore: tuple[int, ...]) -> np.ndarray:
    if ignore:
        valid = ~np.isin(mask, ignore)
        return (mask == label) & valid
    return mask == label


def known_labels(mask: np.ndarray, ignore: tuple[int, ...]) -> set[int]:
    vals = np.unique(mask)
    vals = vals[vals != 0]
    if ignore:
        vals = vals[~np.isin(vals, ignore)]
    return {int(v) for v in vals.tolist()}


def load_case(case: CasePaths, kind: str, config: RunConfig) -> LoadedCase:
    warnings: list[str] = []
    if kind == 'png':
        gt = load_png_mask(case.gt_path)
        pred = load_png_mask(case.pred_path)
        if gt.shape != pred.shape:
            raise DataValidationError(f'{case.case_id}: GT shape {gt.shape} != pred shape {pred.shape}')
        if config.spacing is None:
            spacing: tuple[float, ...] = (1.0, 1.0)
        else:
            raw = tuple(float(v) for v in config.spacing)
            if len(raw) == 1:
                spacing = (raw[0], raw[0])
            elif len(raw) == 2:
                spacing = raw
            else:
                raise DataValidationError('2D --spacing expects one or two positive numbers (row[,col])')
            if any((not np.isfinite(v)) or v <= 0 for v in spacing):
                raise DataValidationError('spacing values must be finite and positive')
        image = None
        if case.image_path is not None:
            image = load_rgb_image(case.image_path)
            if image.shape[:2] != gt.shape:
                raise DataValidationError(f'{case.case_id}: image shape {image.shape[:2]} != mask shape {gt.shape}')
        return LoadedCase(gt=gt, pred=pred, spacing=spacing, image=image, warnings=warnings)
    if kind == 'dicom':
        if config.spacing is not None:
            raise DataValidationError(
                '--spacing is only for 2D PNG runs; DICOM SEG spacing is read from the object geometry'
            )
        if case.image_path is not None:
            raise DataValidationError('images are only supported for 2D PNG runs')
        gt_m = load_dicom_mask(case.gt_path)
        pred_m = load_dicom_mask(case.pred_path)
        if gt_m.data.shape != pred_m.data.shape:
            raise DataValidationError(f'{case.case_id}: GT shape {gt_m.data.shape} != pred shape {pred_m.data.shape}')
        gt_s = np.asarray(gt_m.spacing, dtype=float)
        pred_s = np.asarray(pred_m.spacing, dtype=float)
        if not np.allclose(gt_s, pred_s, rtol=1e-3, atol=1e-4):
            raise DataValidationError(
                f'{case.case_id}: GT spacing {tuple(gt_s)} != pred spacing {tuple(pred_s)}; resampling is not supported'
            )
        if not (
            np.allclose(gt_m.row_direction, pred_m.row_direction, rtol=0.0, atol=DIRECTION_ATOL)
            and np.allclose(gt_m.col_direction, pred_m.col_direction, rtol=0.0, atol=DIRECTION_ATOL)
            and np.allclose(gt_m.orientation, pred_m.orientation, rtol=0.0, atol=NORMAL_ATOL)
        ):
            raise DataValidationError(
                f'{case.case_id}: GT and pred DICOM orientation differs (GT row/column directions '
                f'{gt_m.row_direction}/{gt_m.col_direction}, normal {gt_m.orientation}; pred '
                f'{pred_m.row_direction}/{pred_m.col_direction}, normal {pred_m.orientation}); '
                'DICOM inputs must share the same orientation; reorientation is not applied and resampling is not supported'
            )
        if not np.allclose(np.asarray(gt_m.origin), np.asarray(pred_m.origin), rtol=0.0, atol=POSITION_ATOL):
            raise DataValidationError(
                f'{case.case_id}: GT and pred DICOM origin differs (GT origin {gt_m.origin}, slice positions '
                f'{gt_m.positions}; pred origin {pred_m.origin}, slice positions {pred_m.positions}); '
                'DICOM inputs must share the same origin; resampling is not supported'
            )
        if len(gt_m.positions) != len(pred_m.positions) or not np.allclose(
            gt_m.positions, pred_m.positions, rtol=0.0, atol=POSITION_ATOL
        ):
            raise DataValidationError(
                f'{case.case_id}: GT and pred DICOM slice positions differ (GT origin {gt_m.origin}, slice positions '
                f'{gt_m.positions}; pred origin {pred_m.origin}, slice positions {pred_m.positions}); '
                'DICOM inputs must share the same slice positions; resampling is not supported'
            )
        return LoadedCase(
            gt=gt_m.data,
            pred=pred_m.data,
            spacing=tuple(float(v) for v in gt_s),
            image=None,
            warnings=warnings,
            pred_spacing=tuple(float(v) for v in pred_s),
        )
    if kind == 'nifti':
        if config.spacing is not None:
            raise DataValidationError('--spacing is only for 2D PNG runs; NIfTI spacing is read from the header')
        if case.image_path is not None:
            raise DataValidationError('images are only supported for 2D PNG runs')
        gt_m = load_nifti_mask(case.gt_path)
        pred_m = load_nifti_mask(case.pred_path)
        if gt_m.data.shape != pred_m.data.shape:
            raise DataValidationError(f'{case.case_id}: GT shape {gt_m.data.shape} != pred shape {pred_m.data.shape}')
        gt_s = np.asarray(gt_m.spacing, dtype=float)
        pred_s = np.asarray(pred_m.spacing, dtype=float)
        if not np.allclose(gt_s, pred_s, rtol=1e-3, atol=1e-4):
            raise DataValidationError(
                f'{case.case_id}: GT spacing {tuple(gt_s)} != pred spacing {tuple(pred_s)}; resampling is not supported'
            )
        if tuple(gt_m.orientation) != tuple(pred_m.orientation):
            warnings.append(
                f'{case.case_id}: GT and pred orientation differ ({gt_m.orientation} vs {pred_m.orientation}); no resampling applied'
            )
        if not np.allclose(gt_m.affine, pred_m.affine, rtol=1e-3, atol=1e-3):
            warnings.append(f'{case.case_id}: GT and pred affine matrices differ; no resampling applied')
        return LoadedCase(gt=gt_m.data, pred=pred_m.data, spacing=tuple(float(v) for v in gt_s), image=None, warnings=warnings)
    raise DataValidationError(f'unsupported input kind: {kind}')
