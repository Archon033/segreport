from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..errors import PairingError

IMAGE_EXTS = ('.png', '.jpg', '.jpeg')


@dataclass(frozen=True)
class CasePaths:
    case_id: str
    gt_path: Path
    pred_path: Path
    image_path: Path | None = None


@dataclass(frozen=True)
class Discovery:
    kind: str
    cases: list[CasePaths]


def _mask_kind(path: Path) -> str | None:
    name = path.name.lower()
    if name.endswith('.nii.gz') or name.endswith('.nii'):
        return 'nifti'
    if name.endswith('.png'):
        return 'png'
    if name.endswith('.dcm'):
        return 'dicom'
    return None


def _stem_key(rel: Path) -> str:
    s = rel.as_posix()
    low = s.lower()
    if low.endswith('.nii.gz'):
        return s[:-7]
    suffix = Path(s).suffix
    return s[: -len(suffix)] if suffix else s


def _short_list(items: list[str], limit: int = 10) -> str:
    shown = ', '.join(items[:limit])
    if len(items) > limit:
        shown += f', ... (+{len(items) - limit} more)'
    return shown


def _scan_masks(root: Path) -> dict[str, tuple[str, Path]]:
    if not root.exists():
        raise PairingError(f'input directory does not exist: {root}')
    if not root.is_dir():
        raise PairingError(f'not a directory: {root}')
    found: dict[str, tuple[str, Path]] = {}
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part.startswith('.') for part in rel.parts):
            continue
        kind = _mask_kind(path)
        if kind is None:
            continue
        key = _stem_key(rel)
        if key in found:
            raise PairingError(f'duplicate case id {key!r} in {root}: {found[key][1].name} and {path.name}')
        found[key] = (kind, path)
    if not found:
        raise PairingError(f'no .png / .nii / .nii.gz / .dcm mask files found under {root} (PNG, NIfTI or DICOM SEG)')
    kinds = sorted({k for k, _ in found.values()})
    if len(kinds) > 1:
        raise PairingError(f'mixed mask types in {root}: {kinds}; use PNG, NIfTI or DICOM masks, not a mix of formats')
    return found


def _scan_images(root: Path) -> dict[str, Path]:
    if not root.exists():
        raise PairingError(f'images directory does not exist: {root}')
    if not root.is_dir():
        raise PairingError(f'not a directory: {root}')
    found: dict[str, Path] = {}
    for path in sorted(root.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part.startswith('.') for part in rel.parts):
            continue
        if path.suffix.lower() not in IMAGE_EXTS:
            continue
        key = _stem_key(rel)
        if key in found:
            raise PairingError(f'duplicate image case id {key!r} in {root}: {found[key].name} and {path.name}')
        found[key] = path
    if not found:
        raise PairingError(f'no image files found under {root}')
    return found


def discover(gt_dir: Path, pred_dir: Path, images_dir: Path | None = None) -> Discovery:
    gt_files = _scan_masks(gt_dir)
    pred_files = _scan_masks(pred_dir)
    gt_kind = next(iter({k for k, _ in gt_files.values()}))
    pred_kind = next(iter({k for k, _ in pred_files.values()}))
    if gt_kind != pred_kind:
        raise PairingError(f'GT masks are {gt_kind} but prediction masks are {pred_kind}')
    kind = gt_kind
    missing_in_pred = sorted(set(gt_files) - set(pred_files))
    missing_in_gt = sorted(set(pred_files) - set(gt_files))
    if missing_in_pred or missing_in_gt:
        parts: list[str] = []
        if missing_in_pred:
            parts.append(f'missing predictions for {len(missing_in_pred)} case(s): {_short_list(missing_in_pred)}')
        if missing_in_gt:
            parts.append(f'missing ground truth for {len(missing_in_gt)} case(s): {_short_list(missing_in_gt)}')
        raise PairingError('; '.join(parts))
    images: dict[str, Path] = {}
    if images_dir is not None:
        if kind != 'png':
            raise PairingError('--images is only supported for 2D PNG runs')
        images = _scan_images(images_dir)
        missing_images = sorted(set(gt_files) - set(images))
        if missing_images:
            raise PairingError(f'missing images for {len(missing_images)} case(s): {_short_list(missing_images)}')
    cases = [
        CasePaths(
            case_id=key,
            gt_path=gt_files[key][1],
            pred_path=pred_files[key][1],
            image_path=images.get(key),
        )
        for key in sorted(gt_files)
    ]
    return Discovery(kind=kind, cases=cases)
