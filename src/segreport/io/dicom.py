"""Optional reader for native, uncompressed BINARY DICOM SEG objects.

pydicom is imported lazily inside :func:`load_dicom_mask`, so importing
segreport never requires the optional ``dicom`` extra.

Supported geometry: one slice (returned as 2D rows x columns) or a complete,
uniformly spaced multi-slice stack (returned as 3D rows x columns x slices).
Functional group macros may live in the shared or the per-frame functional
groups; a per-frame macro takes precedence over the shared one.

Tolerances (all documented on purpose, see the module constants below):
spacing and slice uniformity use rtol=1e-3 / atol=1e-4 mm, direction cosines
are compared with atol=1e-4, and origins/slice positions with atol=1e-3 mm.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ..errors import DataValidationError

SEG_SOP_CLASS_UID = '1.2.840.10008.5.1.4.1.1.66.4'

# Tolerances for geometry validation and GT/pred agreement.
SPACING_RTOL = 1e-3
SPACING_ATOL = 1e-4
UNIFORMITY_RTOL = 1e-3
UNIFORMITY_ATOL = 1e-4
DIRECTION_ATOL = 1e-4
NORMAL_ATOL = 2e-4
ORTHONORMAL_ATOL = 1e-3
POSITION_ATOL = 1e-3

_OTHER_SOP_NAMES = {
    '1.2.840.10008.5.1.4.1.1.481.3': 'RT Structure Set Storage',
    '1.2.840.10008.5.1.4.1.1.88.11': 'Basic Text SR Storage',
    '1.2.840.10008.5.1.4.1.1.88.22': 'Enhanced SR Storage',
    '1.2.840.10008.5.1.4.1.1.88.33': 'Comprehensive SR Storage',
    '1.2.840.10008.5.1.4.1.1.7': 'Secondary Capture Image Storage',
}


@dataclass(frozen=True)
class DicomMask:
    """Decoded binary segmentation on a regular grid.

    ``data`` is int64 and holds SegmentNumber values (0 background):
    (rows, cols) for a single slice, (rows, cols, slices) for a stack.
    ``spacing`` is (row, col) or (row, col, z) in mm. ``orientation`` is the
    unit normal cross(row_direction, col_direction); ``origin`` is the
    ImagePositionPatient of the lowest slice; ``positions`` are the frame
    positions projected onto that normal, sorted ascending (one per slice).
    """

    data: np.ndarray
    spacing: tuple[float, ...]
    orientation: tuple[float, float, float]
    origin: tuple[float, float, float]
    positions: tuple[float, ...]
    row_direction: tuple[float, float, float]
    col_direction: tuple[float, float, float]
    segments: tuple[int, ...]


def _fail(path: Path, message: str) -> DataValidationError:
    return DataValidationError(f'{path}: {message}')


def _import_pydicom() -> Any:
    try:
        import pydicom
    except ImportError as exc:
        raise DataValidationError(
            'DICOM SEG input requires the optional dependency pydicom, which is not installed; '
            'install it with: pip install "segreport[dicom]"'
        ) from exc
    return pydicom


def _to_int(value: Any, field: str, path: Path) -> int:
    if isinstance(value, (bool, np.bool_)):
        raise _fail(path, f'{field} must be an integer, got {value!r}')
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text and (text.isdigit() or (text[0] in '+-' and text[1:].isdigit())):
            return int(text)
    raise _fail(path, f'{field} must be an integer, got {value!r}')


def _positive_int(value: Any, field: str, path: Path) -> int:
    number = _to_int(value, field, path)
    if number <= 0:
        raise _fail(path, f'{field} must be a positive integer, got {value!r}')
    return number


def _to_float(value: Any, field: str, path: Path) -> float:
    if isinstance(value, (bool, np.bool_)):
        raise _fail(path, f'{field} must be a number, got {value!r}')
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise _fail(path, f'{field} must be a number, got {value!r}') from exc
    if not np.isfinite(number):
        raise _fail(path, f'{field} must be finite, got {value!r}')
    return number


def _numbers(value: Any, count: int, field: str, path: Path) -> list[float]:
    if isinstance(value, (str, bytes)):
        raw: list[Any] = [value]
    else:
        try:
            raw = list(value)
        except TypeError:
            raw = [value]
    if len(raw) != count:
        raise _fail(path, f'{field} must contain exactly {count} numbers, got {len(raw)}')
    return [_to_float(item, field, path) for item in raw]


def _present(ds: Any, name: str, path: Path) -> Any:
    value = getattr(ds, name, None)
    if value is None or (isinstance(value, str) and not value.strip()):
        raise _fail(path, f'missing required DICOM attribute {name}')
    return value


def _sequence_items(parent: Any, name: str, path: Path, owner: str) -> list[Any]:
    seq = getattr(parent, name, None)
    if seq is None:
        raise _fail(path, f'{owner}: missing {name}')
    try:
        items = list(seq)
    except TypeError as exc:
        raise _fail(path, f'{owner}.{name} is not a valid DICOM sequence') from exc
    if not items:
        raise _fail(path, f'{owner}.{name} is empty')
    if any(item is None for item in items):
        raise _fail(path, f'{owner}.{name} contains an empty item')
    return items


def _optional_single_item(parent: Any, name: str, path: Path, owner: str) -> Any | None:
    seq = getattr(parent, name, None)
    if seq is None:
        return None
    try:
        items = list(seq)
    except TypeError as exc:
        raise _fail(path, f'{owner}.{name} is not a valid DICOM sequence') from exc
    if not items:
        return None
    if len(items) != 1:
        raise _fail(path, f'{owner}.{name} must contain exactly one item, got {len(items)}')
    if items[0] is None:
        raise _fail(path, f'{owner}.{name}[0] is empty')
    return items[0]


def _frame_geometry(
    item: Any, shared: Any | None, index: int, path: Path
) -> tuple[float, float, np.ndarray, np.ndarray, np.ndarray]:
    where = f'PerFrameFunctionalGroupsSequence[{index}]'

    def macro(name: str) -> Any:
        found = _optional_single_item(item, name, path, where)
        if found is None and shared is not None:
            found = _optional_single_item(shared, name, path, 'SharedFunctionalGroupsSequence[0]')
        if found is None:
            raise _fail(path, f'frame {index}: {name} is missing from both the per-frame and shared functional groups')
        return found

    measures = macro('PixelMeasuresSequence')
    raw_spacing = getattr(measures, 'PixelSpacing', None)
    if raw_spacing is None:
        raise _fail(path, f'frame {index}: missing PixelSpacing in PixelMeasuresSequence')
    row_spacing, col_spacing = _numbers(raw_spacing, 2, f'frame {index}: PixelSpacing', path)
    if row_spacing <= 0 or col_spacing <= 0:
        raise _fail(path, f'frame {index}: PixelSpacing must be finite and positive, got {(row_spacing, col_spacing)}')

    orientation = macro('PlaneOrientationSequence')
    raw_iop = getattr(orientation, 'ImageOrientationPatient', None)
    if raw_iop is None:
        raise _fail(path, f'frame {index}: missing ImageOrientationPatient in PlaneOrientationSequence')
    iop = _numbers(raw_iop, 6, f'frame {index}: ImageOrientationPatient', path)
    row_dir = np.asarray(iop[:3], dtype=float)
    col_dir = np.asarray(iop[3:], dtype=float)
    row_norm = float(np.linalg.norm(row_dir))
    col_norm = float(np.linalg.norm(col_dir))
    dot = float(np.dot(row_dir, col_dir))
    if abs(row_norm - 1.0) > ORTHONORMAL_ATOL or abs(col_norm - 1.0) > ORTHONORMAL_ATOL or abs(dot) > ORTHONORMAL_ATOL:
        raise _fail(
            path,
            f'frame {index}: invalid ImageOrientationPatient {tuple(iop)} (row norm {row_norm:.6g}, '
            f'column norm {col_norm:.6g}, dot {dot:.6g}); direction cosines must be orthonormal',
        )
    row_unit = row_dir / row_norm
    col_unit = col_dir / col_norm

    position = macro('PlanePositionSequence')
    raw_ipp = getattr(position, 'ImagePositionPatient', None)
    if raw_ipp is None:
        raise _fail(path, f'frame {index}: missing ImagePositionPatient in PlanePositionSequence')
    ipp = np.asarray(_numbers(raw_ipp, 3, f'frame {index}: ImagePositionPatient', path), dtype=float)
    return row_spacing, col_spacing, row_unit, col_unit, ipp


def _parse_seg(ds: Any, path: Path, pydicom: Any) -> DicomMask:
    if ds is None:
        raise _fail(path, 'cannot read DICOM SEG: dcmread returned no dataset')

    file_meta = getattr(ds, 'file_meta', None)
    if file_meta is None:
        raise _fail(path, 'missing DICOM file meta information (TransferSyntaxUID); only native uncompressed DICOM SEG is supported')
    raw_ts = getattr(file_meta, 'TransferSyntaxUID', None)
    if raw_ts is None or not str(raw_ts).strip():
        raise _fail(path, 'missing TransferSyntaxUID in DICOM file meta information; only native uncompressed DICOM SEG is supported')
    try:
        ts = pydicom.uid.UID(str(raw_ts).strip())
    except Exception as exc:
        raise _fail(path, f'invalid TransferSyntaxUID {raw_ts!r}: {exc}') from exc
    deflated = getattr(pydicom.uid, 'DeflatedExplicitVRLittleEndian', None)
    is_compressed = bool(getattr(ts, 'is_compressed', False))
    is_encapsulated = bool(getattr(ts, 'is_encapsulated', False))
    if is_compressed or is_encapsulated or (deflated is not None and ts == deflated):
        raise _fail(
            path,
            f'unsupported TransferSyntaxUID {str(ts)!r} ({getattr(ts, "name", "unknown")}): compressed or encapsulated '
            'pixel data is not supported; only native uncompressed DICOM SEG is supported',
        )

    raw_sop = getattr(ds, 'SOPClassUID', None)
    if raw_sop is None or not str(raw_sop).strip():
        raise _fail(path, f'missing SOPClassUID; expected DICOM Segmentation Storage ({SEG_SOP_CLASS_UID})')
    sop = str(raw_sop).strip()
    if sop != SEG_SOP_CLASS_UID:
        known = _OTHER_SOP_NAMES.get(sop)
        label = f' ({known})' if known else ''
        raise _fail(
            path,
            f'unsupported SOP Class UID {sop!r}{label}; only DICOM Segmentation Storage '
            f'(SOP Class UID {SEG_SOP_CLASS_UID}) is supported',
        )

    raw_modality = getattr(ds, 'Modality', None)
    if raw_modality is None or not str(raw_modality).strip():
        raise _fail(path, f"missing Modality; expected 'SEG' for a DICOM SEG object")
    modality = str(raw_modality).strip()
    if modality != 'SEG':
        raise _fail(path, f"unsupported Modality {modality!r}; expected 'SEG' for a DICOM SEG object")

    raw_seg_type = getattr(ds, 'SegmentationType', None)
    if raw_seg_type is None or not str(raw_seg_type).strip():
        raise _fail(path, "missing SegmentationType; expected 'BINARY'")
    seg_type = str(raw_seg_type).strip()
    if seg_type != 'BINARY':
        if seg_type == 'FRACTIONAL':
            raise _fail(path, 'unsupported SegmentationType FRACTIONAL; only BINARY DICOM SEG is supported')
        raise _fail(path, f'unsupported SegmentationType {seg_type!r}; only BINARY DICOM SEG is supported')

    rows = _positive_int(_present(ds, 'Rows', path), 'Rows', path)
    cols = _positive_int(_present(ds, 'Columns', path), 'Columns', path)
    frame_count = _positive_int(_present(ds, 'NumberOfFrames', path), 'NumberOfFrames', path)

    checks = (
        ('BitsAllocated', 1),
        ('BitsStored', 1),
        ('HighBit', 0),
        ('PixelRepresentation', 0),
        ('SamplesPerPixel', 1),
    )
    for name, expected in checks:
        value = _to_int(_present(ds, name, path), name, path)
        if value != expected:
            raise _fail(path, f'{name} must be {expected} for a BINARY DICOM SEG, got {value}')
    photometric = str(_present(ds, 'PhotometricInterpretation', path)).strip()
    if photometric != 'MONOCHROME2':
        raise _fail(path, f'unsupported PhotometricInterpretation {photometric!r}; expected MONOCHROME2 for a BINARY DICOM SEG')
    if getattr(ds, 'PixelData', None) is None:
        raise _fail(path, 'missing PixelData')

    segment_items = _sequence_items(ds, 'SegmentSequence', path, 'DICOM SEG dataset')
    segments: list[int] = []
    for idx, segment in enumerate(segment_items):
        raw_number = getattr(segment, 'SegmentNumber', None)
        if raw_number is None:
            raise _fail(path, f'SegmentSequence[{idx}] is missing SegmentNumber')
        number = _positive_int(raw_number, f'SegmentSequence[{idx}].SegmentNumber', path)
        if number in segments:
            raise _fail(path, f'duplicate SegmentNumber {number} in SegmentSequence')
        segments.append(number)
    declared = set(segments)

    shared = _optional_single_item(ds, 'SharedFunctionalGroupsSequence', path, 'DICOM SEG dataset')
    per_frame_items = _sequence_items(ds, 'PerFrameFunctionalGroupsSequence', path, 'DICOM SEG dataset')
    if len(per_frame_items) != frame_count:
        raise _fail(
            path,
            f'NumberOfFrames is {frame_count} but PerFrameFunctionalGroupsSequence has {len(per_frame_items)} item(s)',
        )

    frame_segments: list[int] = []
    row_spacings: list[float] = []
    col_spacings: list[float] = []
    row_dirs: list[np.ndarray] = []
    col_dirs: list[np.ndarray] = []
    ipps: list[np.ndarray] = []
    for index, item in enumerate(per_frame_items):
        where = f'PerFrameFunctionalGroupsSequence[{index}]'
        seg_item = _optional_single_item(item, 'SegmentIdentificationSequence', path, where)
        if seg_item is None:
            raise _fail(path, f'frame {index}: missing SegmentIdentificationSequence')
        raw_ref = getattr(seg_item, 'ReferencedSegmentNumber', None)
        if raw_ref is None:
            raise _fail(path, f'frame {index}: missing ReferencedSegmentNumber in SegmentIdentificationSequence')
        referenced = _positive_int(raw_ref, f'frame {index}: ReferencedSegmentNumber', path)
        if referenced not in declared:
            raise _fail(
                path,
                f'frame {index}: ReferencedSegmentNumber {referenced} is not declared in SegmentSequence {tuple(segments)}',
            )
        row_spacing, col_spacing, row_dir, col_dir, ipp = _frame_geometry(item, shared, index, path)
        frame_segments.append(referenced)
        row_spacings.append(row_spacing)
        col_spacings.append(col_spacing)
        row_dirs.append(row_dir)
        col_dirs.append(col_dir)
        ipps.append(ipp)

    base_row, base_col = row_spacings[0], col_spacings[0]
    for index in range(1, frame_count):
        if not np.allclose(
            (row_spacings[index], col_spacings[index]), (base_row, base_col), rtol=SPACING_RTOL, atol=SPACING_ATOL
        ):
            raise _fail(
                path,
                f'frame {index} PixelSpacing ({row_spacings[index]!r}, {col_spacings[index]!r}) differs from frame 0 '
                f'({base_row!r}, {base_col!r}); per-frame pixel spacing must be uniform',
            )
    for index in range(1, frame_count):
        if not (
            np.allclose(row_dirs[index], row_dirs[0], rtol=0.0, atol=DIRECTION_ATOL)
            and np.allclose(col_dirs[index], col_dirs[0], rtol=0.0, atol=DIRECTION_ATOL)
        ):
            raise _fail(
                path,
                f'frame {index} orientation differs from frame 0 (row direction {tuple(row_dirs[index])} vs '
                f'{tuple(row_dirs[0])}, column direction {tuple(col_dirs[index])} vs {tuple(col_dirs[0])}); '
                'all frames must share one orientation and no reorientation is attempted',
            )

    normal_raw = np.cross(row_dirs[0], col_dirs[0])
    normal_len = float(np.linalg.norm(normal_raw))
    if not np.isfinite(normal_len) or normal_len <= 0:
        raise _fail(path, 'invalid ImageOrientationPatient: row and column directions have no well-defined normal')
    normal = normal_raw / normal_len

    coords = [float(np.dot(ipp, normal)) for ipp in ipps]
    order = sorted(range(frame_count), key=lambda i: coords[i])

    levels: list[list[int]] = []
    for fi in order:
        if not levels or abs(coords[fi] - coords[levels[-1][0]]) > POSITION_ATOL:
            levels.append([fi])
        else:
            levels[-1].append(fi)
    level_coords = [float(np.mean([coords[fi] for fi in level])) for level in levels]
    num_levels = len(levels)

    # For a regular stack every slice origin must advance purely along the slice
    # normal. Projected positions alone cannot see an in-plane drift: a sheared
    # stack can have perfectly uniform projected gaps while its physical slice
    # spacing (and therefore distances in mm) is larger. Reject any in-plane
    # displacement relative to the first level before inspecting or decoding pixels.
    base_ipp = ipps[levels[0][0]]
    for li in range(1, num_levels):
        shift = ipps[levels[li][0]] - base_ipp
        in_row = float(np.dot(shift, row_dirs[0]))
        in_col = float(np.dot(shift, col_dirs[0]))
        if abs(in_row) > POSITION_ATOL or abs(in_col) > POSITION_ATOL:
            raise _fail(
                path,
                f'slice level {li} (position {level_coords[li]:.6g} mm) is displaced in-plane relative to the first '
                f'slice level by (row {in_row:.6g} mm, column {in_col:.6g} mm); slice origins must advance purely '
                f'along the slice normal, so tilted or sheared stacks are rejected (position tolerance {POSITION_ATOL} mm)',
            )

    level_seen: list[dict[int, int]] = []
    for li, level in enumerate(levels):
        seen: dict[int, int] = {}
        for fi in level:
            seg = frame_segments[fi]
            if seg in seen:
                raise _fail(
                    path,
                    f'duplicate frame for segment {seg} at slice position {level_coords[li]:.6g} mm '
                    f'(frames {seen[seg]} and {fi}); at most one frame per segment per slice position is allowed',
                )
            seen[seg] = fi
        ref_ipp = ipps[level[0]]
        for fi in level[1:]:
            if not np.allclose(ipps[fi], ref_ipp, rtol=0.0, atol=POSITION_ATOL):
                raise _fail(
                    path,
                    f'frames at slice position {level_coords[li]:.6g} mm have inconsistent ImagePositionPatient '
                    f'({tuple(float(v) for v in ref_ipp)} vs {tuple(float(v) for v in ipps[fi])}); segments on one '
                    'slice must share the same in-plane origin',
                )
        level_seen.append(seen)

    all_levels = set(range(num_levels))
    frame_at: dict[tuple[int, int], int] = {}
    for seg in sorted(segments):
        present_levels: set[int] = set()
        for li in range(num_levels):
            fi = level_seen[li].get(seg)
            if fi is not None:
                present_levels.add(li)
                frame_at[(seg, li)] = fi
        missing = sorted(all_levels - present_levels)
        if missing:
            missing_pos = ', '.join(f'{level_coords[li]:.6g}' for li in missing)
            raise _fail(
                path,
                f'segment {seg} is missing frames at slice level(s) {missing} (positions in mm: {missing_pos}); '
                f'every segment must have one frame at each of the {num_levels} global slice positions; '
                'sparse SEGs are rejected and are never filled with zeros',
            )

    if num_levels >= 2:
        diffs = np.diff(np.asarray(level_coords, dtype=float))
        if np.any(diffs <= 0) or not np.all(np.isfinite(diffs)):
            raise _fail(path, f'slice positions are not strictly increasing: {tuple(level_coords)}')
        if not np.allclose(diffs, diffs[0], rtol=UNIFORMITY_RTOL, atol=UNIFORMITY_ATOL):
            raise _fail(
                path,
                f'slice positions are not uniformly spaced: adjacent gaps {tuple(float(d) for d in diffs)} mm '
                f'(rtol={UNIFORMITY_RTOL}, atol={UNIFORMITY_ATOL} mm); only equidistant multi-slice grids are supported',
            )
        z_spacing = float(np.mean(diffs))
        if not np.isfinite(z_spacing) or z_spacing <= 0:
            raise _fail(path, f'invalid slice spacing computed from slice positions: {z_spacing!r}')

    try:
        decoded = ds.pixel_array
    except Exception as exc:
        raise _fail(path, f'cannot decode DICOM SEG pixel data: {exc}') from exc
    try:
        frames = np.asarray(decoded)
    except Exception as exc:
        raise _fail(path, f'cannot decode DICOM SEG pixel data into an array: {exc}') from exc
    if frames.shape == (rows, cols) and frame_count == 1:
        frames = frames.reshape(1, rows, cols)
    elif frames.shape != (frame_count, rows, cols):
        raise _fail(
            path,
            f'decoded pixel data shape {frames.shape} does not match NumberOfFrames={frame_count}, '
            f'Rows={rows}, Columns={cols}',
        )
    if frames.dtype.kind not in ('b', 'i', 'u', 'f'):
        raise _fail(path, f'decoded pixel data must be numeric binary values (0/1), got dtype {frames.dtype}')
    values = np.unique(frames)
    if not bool(np.all(np.isin(values, (0, 1)))):
        shown = [v.item() if isinstance(v, np.generic) else v for v in values[:10].tolist()]
        more = '' if len(values) <= 10 else f' ... (+{len(values) - 10} more)'
        raise _fail(path, f'decoded pixel values must be binary (only 0 and 1); found {shown}{more}')
    frames_binary = frames.astype(np.int64, copy=False)

    volume = np.zeros((rows, cols, num_levels), dtype=np.int64)
    overlap_pairs: set[tuple[int, int]] = set()
    for li in range(num_levels):
        owner = np.zeros((rows, cols), dtype=np.int64)
        for seg in sorted(segments):
            fg = frames_binary[frame_at[(seg, li)]] != 0
            clash = (owner != 0) & fg
            if bool(clash.any()):
                for other in np.unique(owner[clash]).tolist():
                    overlap_pairs.add((min(int(other), seg), max(int(other), seg)))
            owner[fg & (owner == 0)] = seg
        volume[:, :, li] = owner
    if overlap_pairs:
        pairs_text = ', '.join(f'{a} and {b}' for a, b in sorted(overlap_pairs))
        raise _fail(
            path,
            f'segments overlap within one or more slices ({pairs_text}); each voxel may belong to at most one segment',
        )

    origin = tuple(float(v) for v in ipps[order[0]])
    positions = tuple(float(c) for c in level_coords)
    orientation = tuple(float(v) for v in normal)
    row_direction = tuple(float(v) for v in row_dirs[0])
    col_direction = tuple(float(v) for v in col_dirs[0])
    if num_levels == 1:
        return DicomMask(
            data=volume[:, :, 0].copy(),
            spacing=(float(base_row), float(base_col)),
            orientation=orientation,
            origin=origin,
            positions=positions,
            row_direction=row_direction,
            col_direction=col_direction,
            segments=tuple(sorted(segments)),
        )
    return DicomMask(
        data=volume,
        spacing=(float(base_row), float(base_col), float(z_spacing)),
        orientation=orientation,
        origin=origin,
        positions=positions,
        row_direction=row_direction,
        col_direction=col_direction,
        segments=tuple(sorted(segments)),
    )


def load_dicom_mask(path: Path) -> DicomMask:
    """Read one native, uncompressed BINARY DICOM SEG file.

    Raises DataValidationError with a path-qualified message for a missing
    pydicom dependency, unreadable files, unsupported objects and invalid or
    irregular segmentation geometry.
    """
    pydicom = _import_pydicom()
    try:
        ds = pydicom.dcmread(str(path))
    except Exception as exc:
        raise _fail(path, f'cannot read DICOM file: {exc}') from exc
    return _parse_seg(ds, path, pydicom)
