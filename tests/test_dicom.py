from __future__ import annotations

import builtins
import importlib
import json
from pathlib import Path

import numpy as np
import pytest

pydicom = pytest.importorskip('pydicom')
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.pixels import pack_bits
from pydicom.sequence import Sequence
from pydicom.uid import ExplicitVRLittleEndian, RLELossless, generate_uid

from segreport.cli import main
from segreport.compare import run_compare
from segreport.config import CompareConfig, RunConfig
from segreport.errors import DataValidationError, PairingError
from segreport.io import dicom as dicom_module
from segreport.io.dicom import SEG_SOP_CLASS_UID, load_dicom_mask
from segreport.io.loader import load_case
from segreport.io.nifti import save_nifti_mask
from segreport.io.pairing import CasePaths, discover
from segreport.io.png import save_png_mask
from segreport.metrics import compute_metrics
from segreport.pipeline import run_report
from segreport.report.i18n import COMPARE, STRINGS

from conftest import write_nifti_pair

IOP_AXIAL = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
RT_STRUCT_UID = '1.2.840.10008.5.1.4.1.1.481.3'
SR_UID = '1.2.840.10008.5.1.4.1.1.88.33'
SC_UID = '1.2.840.10008.5.1.4.1.1.7'


# ---------------------------------------------------------------------------
# Programmatic SEG fixtures (no binary blobs, no network, no external data)
# ---------------------------------------------------------------------------


def _make_dataset(
    path: Path,
    frames: list[dict],
    *,
    spacing: tuple[float, float] = (1.0, 1.0),
    iop: tuple[float, ...] = IOP_AXIAL,
    shared_geometry: bool = True,
    shared_position: tuple[float, float, float] | None = None,
) -> tuple[FileDataset, tuple[int, int]]:
    """Build a minimal native Explicit VR LE BINARY SEG dataset in memory.

    Each frame dict has 'segment', 'pixels' (2D binary array) and 'position'
    (or inherits 'shared_position'). Optional 'spacing'/'iop' keys are written
    as per-frame PixelMeasures/PlaneOrientation overrides.
    """
    pixels_list = [np.asarray(frame['pixels'], dtype=np.uint8) for frame in frames]
    if not pixels_list:
        raise ValueError('at least one frame is required')
    rows, cols = pixels_list[0].shape
    for pixels in pixels_list:
        if pixels.shape != (rows, cols):
            raise ValueError('all frames must have the same shape')
        if np.any((pixels != 0) & (pixels != 1)):
            raise ValueError('pixels must be binary')
    path = Path(path)
    sop_instance = generate_uid()
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SEG_SOP_CLASS_UID
    meta.MediaStorageSOPInstanceUID = sop_instance
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.ImplementationClassUID = generate_uid()
    ds = FileDataset(str(path), {}, file_meta=meta, preamble=b'\x00' * 128)
    ds.SOPClassUID = SEG_SOP_CLASS_UID
    ds.SOPInstanceUID = sop_instance
    ds.Modality = 'SEG'
    ds.SegmentationType = 'BINARY'
    ds.Rows = rows
    ds.Columns = cols
    ds.NumberOfFrames = len(frames)
    ds.BitsAllocated = 1
    ds.BitsStored = 1
    ds.HighBit = 0
    ds.PixelRepresentation = 0
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = 'MONOCHROME2'

    ds.SegmentSequence = Sequence()
    for number in sorted({int(frame['segment']) for frame in frames}):
        segment = Dataset()
        segment.SegmentNumber = number
        segment.SegmentLabel = f'text-label-{number}'
        segment.SegmentAlgorithmType = 'MANUAL'
        ds.SegmentSequence.append(segment)

    if shared_geometry:
        shared = Dataset()
        pm = Dataset()
        pm.PixelSpacing = [float(spacing[0]), float(spacing[1])]
        shared.PixelMeasuresSequence = Sequence([pm])
        po = Dataset()
        po.ImageOrientationPatient = [float(v) for v in iop]
        shared.PlaneOrientationSequence = Sequence([po])
        if shared_position is not None:
            pp = Dataset()
            pp.ImagePositionPatient = [float(v) for v in shared_position]
            shared.PlanePositionSequence = Sequence([pp])
        ds.SharedFunctionalGroupsSequence = Sequence([shared])

    per_frame = []
    for frame in frames:
        item = Dataset()
        seg_id = Dataset()
        seg_id.ReferencedSegmentNumber = int(frame['segment'])
        item.SegmentIdentificationSequence = Sequence([seg_id])
        frame_spacing = frame.get('spacing', spacing)
        frame_iop = frame.get('iop', iop)
        if not shared_geometry or 'spacing' in frame:
            pm = Dataset()
            pm.PixelSpacing = [float(frame_spacing[0]), float(frame_spacing[1])]
            item.PixelMeasuresSequence = Sequence([pm])
        if not shared_geometry or 'iop' in frame:
            po = Dataset()
            po.ImageOrientationPatient = [float(v) for v in frame_iop]
            item.PlaneOrientationSequence = Sequence([po])
        if 'position' in frame:
            pp = Dataset()
            pp.ImagePositionPatient = [float(v) for v in frame['position']]
            item.PlanePositionSequence = Sequence([pp])
        elif shared_position is None:
            raise ValueError('frame position missing and no shared position')
        per_frame.append(item)
    ds.PerFrameFunctionalGroupsSequence = Sequence(per_frame)
    ds.PixelData = pack_bits(np.stack(pixels_list, axis=0))
    return ds, (rows, cols)


def _save(ds: FileDataset, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(str(path), enforce_file_format=True)
    return path


def _make_seg(path: Path, frames: list[dict], **kwargs) -> Path:
    ds, _ = _make_dataset(path, frames, **kwargs)
    return _save(ds, path)


def _frames_for(
    mask: np.ndarray,
    positions: list[tuple[float, float, float]],
    *,
    iop: tuple[float, ...] = IOP_AXIAL,
    segments: list[int] | None = None,
) -> list[dict]:
    arr = np.asarray(mask, dtype=np.int64)
    if arr.ndim == 2:
        arr = arr[:, :, None]
    if arr.ndim != 3 or len(positions) != arr.shape[2]:
        raise ValueError('positions must match the slice axis')
    if arr.size and int(arr.min()) < 0:
        raise ValueError('labels must be non-negative')
    found = {int(v) for v in np.unique(arr) if int(v) > 0}
    declared = sorted(found | {int(v) for v in (segments or [])})
    frames: list[dict] = []
    for k in range(arr.shape[2]):
        for seg in declared:
            pixels = (arr[:, :, k] == seg).astype(np.uint8)
            frames.append({'segment': seg, 'pixels': pixels, 'position': tuple(float(v) for v in positions[k])})
    return frames


def _write_mask_seg(
    path: Path,
    mask: np.ndarray,
    *,
    spacing: tuple[float, ...],
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    iop: tuple[float, ...] = IOP_AXIAL,
    segments: list[int] | None = None,
    shared_geometry: bool = True,
    order: list[int] | None = None,
) -> Path:
    arr = np.asarray(mask, dtype=np.int64)
    origin_arr = np.asarray(origin, dtype=float)
    if arr.ndim == 2:
        if len(spacing) != 2:
            raise ValueError('2D spacing must be (row, col)')
        row, col = spacing
        positions = [tuple(float(v) for v in origin_arr)]
    elif arr.ndim == 3:
        if len(spacing) != 3:
            raise ValueError('3D spacing must be (row, col, z)')
        row, col, z = spacing
        normal = np.cross(np.asarray(iop[:3], dtype=float), np.asarray(iop[3:], dtype=float))
        normal = normal / np.linalg.norm(normal)
        positions = [tuple(float(v) for v in (origin_arr + k * float(z) * normal)) for k in range(arr.shape[2])]
    else:
        raise ValueError('mask must be 2D or 3D')
    frames = _frames_for(arr, positions, iop=iop, segments=segments)
    if order is not None:
        frames = [frames[i] for i in order]
    return _make_seg(path, frames, spacing=(float(row), float(col)), iop=iop, shared_geometry=shared_geometry)


def write_dicom_pair(
    root: Path,
    cases: dict[str, tuple[np.ndarray, np.ndarray]],
    *,
    spacing: tuple[float, ...],
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    iop: tuple[float, ...] = IOP_AXIAL,
) -> tuple[Path, Path]:
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    for case_id, (gt, pred) in cases.items():
        labels: set[int] = set()
        for arr in (gt, pred):
            labels |= {int(v) for v in np.unique(arr) if int(v) > 0}
        declared = sorted(labels)
        _write_mask_seg(gt_dir / f'{case_id}.dcm', gt, spacing=spacing, origin=origin, iop=iop, segments=declared)
        _write_mask_seg(pred_dir / f'{case_id}.dcm', pred, spacing=spacing, origin=origin, iop=iop, segments=declared)
    return gt_dir, pred_dir


def _cfg(root: Path, **kw) -> RunConfig:
    base = dict(gt_dir=root / 'gt', pred_dir=root / 'pred', out_dir=root / 'out')
    base.update(kw)
    return RunConfig(**base)


def _one_frame_dataset(path: Path, mask: np.ndarray | None = None) -> tuple[FileDataset, Path]:
    if mask is None:
        mask = np.zeros((4, 5), dtype=np.uint8)
        mask[1:3, 1:4] = 1
    frames = _frames_for(mask, [(0.0, 0.0, 0.0)])
    ds, _ = _make_dataset(path, frames, spacing=(1.0, 1.0))
    return ds, path


# ---------------------------------------------------------------------------
# Discovery, pairing and CLI flags
# ---------------------------------------------------------------------------


def test_discover_dicom_extension_case_insensitive_and_nested(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((4, 5), dtype=np.int64)
    arr[1:3, 1:4] = 1
    for side in ('gt', 'pred'):
        _write_mask_seg(root / side / 'CaseA.DCM', arr, spacing=(0.8, 0.5))
        _write_mask_seg(root / side / 'sub' / 'CaseB.dcm', arr, spacing=(0.8, 0.5))
    d = discover(root / 'gt', root / 'pred')
    assert d.kind == 'dicom'
    assert [c.case_id for c in d.cases] == ['CaseA', 'sub/CaseB']
    assert all(c.image_path is None for c in d.cases)
    loaded = load_case(d.cases[0], 'dicom', _cfg(root))
    assert loaded.gt.tolist() == arr.tolist()
    assert loaded.spacing == pytest.approx((0.8, 0.5))


def test_discover_empty_message_lists_dicom(tmp_path):
    gt = tmp_path / 'gt'
    pred = tmp_path / 'pred'
    gt.mkdir()
    pred.mkdir()
    with pytest.raises(PairingError, match='no .png') as exc:
        discover(gt, pred)
    msg = str(exc.value)
    assert '.dcm' in msg and 'DICOM' in msg


@pytest.mark.parametrize('other', ['png', 'nifti'])
def test_discover_mixed_dicom_with_other_formats_rejected(tmp_path, other):
    root = tmp_path / 'ds'
    arr2d = np.zeros((4, 4), dtype=np.int64)
    arr2d[1:3, 1:3] = 1
    vol = np.zeros((4, 4, 3), dtype=np.int64)
    vol[1:3, 1:3, 1:2] = 1
    for side in ('gt', 'pred'):
        d = root / side
        _write_mask_seg(d / 'a.dcm', arr2d, spacing=(1.0, 1.0))
        if other == 'png':
            save_png_mask(d / 'b.png', arr2d)
        else:
            save_nifti_mask(d / 'b.nii.gz', vol, (1.0, 1.0, 1.0))
    with pytest.raises(PairingError, match='mixed mask types') as exc:
        discover(root / 'gt', root / 'pred')
    msg = str(exc.value)
    assert 'dicom' in msg and other in msg and 'DICOM' in msg


def test_discover_gt_pred_kind_mismatch_with_dicom(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((4, 4), dtype=np.int64)
    arr[1:3, 1:3] = 1
    _write_mask_seg(root / 'gt' / 'a.dcm', arr, spacing=(1.0, 1.0))
    save_png_mask(root / 'pred' / 'a.png', arr)
    with pytest.raises(PairingError, match='GT masks are dicom but prediction masks are png'):
        discover(root / 'gt', root / 'pred')


def test_discover_images_flag_rejected_for_dicom(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((4, 4), dtype=np.int64)
    arr[1:3, 1:3] = 1
    write_dicom_pair(root, {'a': (arr, arr.copy())}, spacing=(1.0, 1.0))
    img_dir = root / 'images'
    save_png_mask(img_dir / 'a.png', arr)
    with pytest.raises(PairingError, match='only supported for 2D PNG') as exc:
        discover(root / 'gt', root / 'pred', img_dir)
    assert '--images' in str(exc.value)


def test_load_case_dicom_rejects_spacing_and_images(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((4, 4), dtype=np.int64)
    arr[1:3, 1:3] = 1
    write_dicom_pair(root, {'a': (arr, arr.copy())}, spacing=(1.0, 1.0))
    case = discover(root / 'gt', root / 'pred').cases[0]
    with pytest.raises(DataValidationError, match='--spacing is only for 2D PNG') as exc:
        load_case(case, 'dicom', _cfg(root, spacing=(1.0, 1.0)))
    assert 'DICOM' in str(exc.value)
    with_image = CasePaths(case_id=case.case_id, gt_path=case.gt_path, pred_path=case.pred_path, image_path=case.gt_path)
    with pytest.raises(DataValidationError, match='images are only supported'):
        load_case(with_image, 'dicom', _cfg(root))


# ---------------------------------------------------------------------------
# Frame reconstruction and geometry
# ---------------------------------------------------------------------------


def test_read_2d_single_segment_values_spacing_and_normal(tmp_path):
    # row direction +x, column direction +z => normal = cross(row, col) = -y
    mask = np.array(
        [[0, 1, 1, 0, 0], [0, 1, 0, 0, 0], [0, 0, 0, 0, 1], [1, 0, 0, 0, 1]], dtype=np.int64
    )
    iop = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    origin = (3.5, -2.0, 7.25)
    path = tmp_path / 'single.dcm'
    _write_mask_seg(path, mask, spacing=(0.8, 0.5), origin=origin, iop=iop)
    loaded = load_dicom_mask(path)
    assert loaded.data.dtype == np.int64 and loaded.data.ndim == 2
    assert loaded.data.tolist() == mask.tolist()
    assert loaded.spacing == pytest.approx((0.8, 0.5))
    assert loaded.orientation == pytest.approx((0.0, -1.0, 0.0), abs=1e-12)
    assert loaded.row_direction == pytest.approx((1.0, 0.0, 0.0), abs=1e-12)
    assert loaded.col_direction == pytest.approx((0.0, 0.0, 1.0), abs=1e-12)
    assert loaded.origin == pytest.approx(origin, abs=1e-12)
    assert loaded.positions == pytest.approx((2.0,), abs=1e-12)
    assert loaded.segments == (1,)


def test_read_2d_multi_segment_uses_segment_numbers_not_text(tmp_path):
    mask = np.zeros((6, 7), dtype=np.int64)
    mask[1:3, 1:4] = 7
    mask[4:6, 2:7] = 3
    path = tmp_path / 'multi.dcm'
    ds, _ = _make_dataset(path, _frames_for(mask, [(0.0, 0.0, 0.0)]), spacing=(0.4, 0.6))
    # Misleading text labels must be ignored: labels are always SegmentNumber.
    for segment in ds.SegmentSequence:
        segment.SegmentLabel = {3: 'seven-text', 7: 'three-text'}[int(segment.SegmentNumber)]
    _save(ds, path)
    loaded = load_dicom_mask(path)
    assert loaded.data.dtype == np.int64 and loaded.data.ndim == 2
    assert loaded.data.tolist() == mask.tolist()
    assert set(np.unique(loaded.data).tolist()) == {0, 3, 7}
    assert loaded.spacing == pytest.approx((0.4, 0.6))
    assert loaded.segments == (3, 7)


def test_read_3d_shuffled_frames_multi_segment_sorted_by_position(tmp_path):
    mask = np.zeros((8, 10, 5), dtype=np.int64)
    mask[1:4, 2:6, 0:4] = 1
    mask[5:8, 4:9, 1:5] = 2
    spacing = (0.9, 1.1, 2.5)
    origin = (10.0, -20.0, 5.0)
    n_frames = 5 * 2
    order = np.random.default_rng(7).permutation(n_frames).tolist()
    assert order != list(range(n_frames))
    path = tmp_path / 'stack.dcm'
    _write_mask_seg(path, mask, spacing=spacing, origin=origin, order=order)
    loaded = load_dicom_mask(path)
    assert loaded.data.dtype == np.int64 and loaded.data.shape == mask.shape
    assert loaded.data.tolist() == mask.tolist()
    assert loaded.spacing == pytest.approx((0.9, 1.1, 2.5))
    assert loaded.orientation == pytest.approx((0.0, 0.0, 1.0), abs=1e-12)
    assert loaded.origin == pytest.approx(origin, abs=1e-12)
    assert loaded.positions == pytest.approx((5.0, 7.5, 10.0, 12.5, 15.0), abs=1e-12)
    assert loaded.row_direction == pytest.approx((1.0, 0.0, 0.0), abs=1e-12)
    assert loaded.col_direction == pytest.approx((0.0, 1.0, 0.0), abs=1e-12)
    assert loaded.segments == (1, 2)


def test_read_3d_with_rotated_orientation_projects_positions_onto_normal(tmp_path):
    # row +y, col +x => normal = cross(row, col) = -z; positions run downwards in z
    iop = (0.0, 1.0, 0.0, 1.0, 0.0, 0.0)
    mask = np.zeros((6, 7, 3), dtype=np.int64)
    mask[1:4, 2:5, 0] = 1
    mask[2:5, 3:6, 1] = 1
    mask[3:6, 4:7, 2] = 1
    origin = (2.0, 4.0, 10.0)
    path = tmp_path / 'rotated.dcm'
    _write_mask_seg(path, mask, spacing=(0.7, 1.3, 2.0), origin=origin, iop=iop)
    loaded = load_dicom_mask(path)
    assert loaded.data.tolist() == mask.tolist()
    assert loaded.orientation == pytest.approx((0.0, 0.0, -1.0), abs=1e-12)
    assert loaded.origin == pytest.approx(origin, abs=1e-12)
    # dot(IPP, normal) = -z: IPPs at z=10, 8, 6 -> projected coordinates -10, -8, -6
    assert loaded.positions == pytest.approx((-10.0, -8.0, -6.0), abs=1e-12)
    assert loaded.spacing == pytest.approx((0.7, 1.3, 2.0))


def test_read_3d_with_oblique_regular_stack_is_accepted(tmp_path):
    # Row along x, column tilted in y/z: normal = (0, -0.6, 0.8).
    iop = (1.0, 0.0, 0.0, 0.0, 0.8, 0.6)
    mask = np.zeros((6, 7, 3), dtype=np.int64)
    mask[1:4, 2:5, :] = 1
    path = tmp_path / 'oblique_regular.dcm'
    _write_mask_seg(path, mask, spacing=(0.7, 1.3, 2.5), origin=(1.0, 2.0, 3.0), iop=iop)
    loaded = load_dicom_mask(path)
    assert loaded.data.tolist() == mask.tolist()
    assert loaded.orientation == pytest.approx((0.0, -0.6, 0.8), abs=1e-12)
    assert loaded.spacing == pytest.approx((0.7, 1.3, 2.5))
    assert loaded.positions == pytest.approx(tuple(1.2 + 2.5 * k for k in range(3)), abs=1e-12)


@pytest.mark.parametrize(
    ('positions', 'labels', 'iop', 'fragments'),
    [
        # Projected gaps look uniform and the in-plane component grows with each slice.
        ([(0.0, 0.0, 0.0), (1.0, 0.0, 2.0), (2.0, 0.0, 4.0)], (1,), IOP_AXIAL,
         ('in-plane', 'slice level 1', 'row 1', 'column 0', 'tilted or sheared')),
        # Every segment on a level shares the shifted origin, so only the cross-level check can catch it.
        ([(0.0, 0.0, 0.0), (0.0, 3.0, 2.0), (0.0, 6.0, 4.0)], (1, 2), IOP_AXIAL,
         ('in-plane', 'slice level 1', 'row 0', 'column 3', 'tilted or sheared')),
        # Oblique normal (0, -0.6, 0.8): lateral drift along the row direction leaves projected positions unchanged.
        ([(0.0, 0.0, 0.0), (0.4, -1.5, 2.0), (0.8, -3.0, 4.0)], (1,), (1.0, 0.0, 0.0, 0.0, 0.8, 0.6),
         ('in-plane', 'slice level 1', 'row 0.4', 'tilted or sheared')),
    ],
    ids=['axial-shear', 'axial-uniform-shift-multisegment', 'oblique-lateral-drift'],
)
def test_slice_origins_that_drift_in_plane_are_rejected(tmp_path, positions, labels, iop, fragments):
    mask = np.zeros((7, 8, 3), dtype=np.int64)
    mask[1:4, 1:4, :] = 1
    if 2 in labels:
        mask[4:7, 5:8, :] = 2
    frames = _frames_for(mask, positions, iop=iop, segments=list(labels))
    path = tmp_path / 'in_plane_drift.dcm'
    _make_seg(path, frames, spacing=(1.0, 1.0), iop=iop)
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and all(fragment in msg for fragment in fragments)


def test_tiny_in_plane_rounding_within_tolerance_is_still_accepted(tmp_path):
    mask = np.zeros((6, 7, 3), dtype=np.int64)
    mask[1:4, 2:5, :] = 1
    # 0.0004 mm of rounding drift is well inside the declared 0.001 mm position tolerance.
    positions = [(0.0, 0.0, 0.0), (0.0004, 0.0, 2.0), (-0.0004, 0.0, 4.0)]
    frames = _frames_for(mask, positions)
    path = tmp_path / 'rounding.dcm'
    _make_seg(path, frames, spacing=(1.0, 1.0))
    loaded = load_dicom_mask(path)
    assert loaded.data.tolist() == mask.tolist()
    assert loaded.spacing == pytest.approx((1.0, 1.0, 2.0))
    assert loaded.positions == pytest.approx((0.0, 2.0, 4.0))


def test_read_per_frame_geometry_only(tmp_path):
    mask = np.zeros((5, 6, 2), dtype=np.int64)
    mask[1:4, 2:5, 0] = 1
    mask[2:4, 1:4, 1] = 1
    iop = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    path = tmp_path / 'perframe.dcm'
    _write_mask_seg(path, mask, spacing=(0.7, 0.3, 2.0), origin=(1.0, 2.0, 3.0), iop=iop, shared_geometry=False)
    raw = pydicom.dcmread(str(path))
    assert not hasattr(raw, 'SharedFunctionalGroupsSequence')
    first = raw.PerFrameFunctionalGroupsSequence[0]
    assert hasattr(first, 'PixelMeasuresSequence') and hasattr(first, 'PlaneOrientationSequence')
    loaded = load_dicom_mask(path)
    assert loaded.data.tolist() == mask.tolist()
    assert loaded.spacing == pytest.approx((0.7, 0.3, 2.0))
    assert loaded.orientation == pytest.approx((0.0, -1.0, 0.0), abs=1e-12)
    assert loaded.origin == pytest.approx((1.0, 2.0, 3.0), abs=1e-12)
    # normal -y: the two slice origins project to -y = -2 and 0 (spacing 2 mm along -y)
    assert loaded.positions == pytest.approx((-2.0, 0.0), abs=1e-12)


def test_geometry_macros_can_be_split_between_shared_and_per_frame(tmp_path):
    mask = np.zeros((5, 6, 3), dtype=np.int64)
    mask[1:4, 1:5, 0:2] = 1
    mask[2:4, 2:5, 1:3] = 1
    path = tmp_path / 'split.dcm'
    frames = _frames_for(mask, [(0.0, 0.0, 0.0), (0.0, 0.0, 2.5), (0.0, 0.0, 5.0)])
    ds, _ = _make_dataset(path, frames, spacing=(0.9, 0.5))
    shared = ds.SharedFunctionalGroupsSequence[0]
    orientation = shared.PlaneOrientationSequence
    del shared.PlaneOrientationSequence
    for item in ds.PerFrameFunctionalGroupsSequence:
        item.PlaneOrientationSequence = orientation
    _save(ds, path)
    loaded = load_dicom_mask(path)
    assert loaded.data.tolist() == mask.tolist()
    assert loaded.spacing == pytest.approx((0.9, 0.5, 2.5))
    assert loaded.orientation == pytest.approx((0.0, 0.0, 1.0))


def test_shared_plane_position_is_inherited(tmp_path):
    mask = np.array([[0, 1, 1], [1, 1, 0], [0, 0, 0]], dtype=np.int64)
    path = tmp_path / 'sharedpos.dcm'
    frames = _frames_for(mask, [(0.0, 0.0, 0.0)])
    del frames[0]['position']
    ds, _ = _make_dataset(path, frames, spacing=(0.5, 0.75), shared_geometry=True, shared_position=(4.0, -1.0, 2.0))
    _save(ds, path)
    loaded = load_dicom_mask(path)
    assert loaded.data.tolist() == mask.tolist()
    assert loaded.origin == pytest.approx((4.0, -1.0, 2.0))
    assert loaded.positions == pytest.approx((2.0,))


# ---------------------------------------------------------------------------
# load_case: GT/pred agreement
# ---------------------------------------------------------------------------


def test_load_case_dicom_uses_geometry_and_matches(tmp_path):
    root = tmp_path / 'ds'
    gt = np.zeros((6, 8, 4), dtype=np.int64)
    gt[1:4, 2:6, 1:3] = 1
    pred = gt.copy()
    pred[1:2, 2:3, 2:3] = 0
    gt_dir, pred_dir = write_dicom_pair(root, {'vol': (gt, pred)}, spacing=(0.9, 1.1, 2.5), origin=(1.0, 2.0, 3.0))
    case = discover(gt_dir, pred_dir).cases[0]
    loaded = load_case(case, 'dicom', _cfg(root))
    assert loaded.spacing == pytest.approx((0.9, 1.1, 2.5))
    assert loaded.warnings == []
    assert loaded.image is None
    assert loaded.gt.dtype == np.int64 and loaded.pred.dtype == np.int64
    assert loaded.gt.tolist() == gt.tolist()
    assert loaded.pred.tolist() == pred.tolist()


def test_load_case_dicom_spacing_mismatch_is_rejected(tmp_path):
    root = tmp_path / 'ds'
    gt = np.zeros((6, 8, 4), dtype=np.int64)
    gt[1:4, 2:6, 1:3] = 1
    _write_mask_seg(root / 'gt' / 'vol.dcm', gt, spacing=(1.0, 1.0, 2.5))
    _write_mask_seg(root / 'pred' / 'vol.dcm', gt, spacing=(1.0, 1.0, 3.0))
    case = discover(root / 'gt', root / 'pred').cases[0]
    with pytest.raises(DataValidationError, match='resampling is not supported') as exc:
        load_case(case, 'dicom', _cfg(root))
    msg = str(exc.value)
    assert 'vol' in msg and 'spacing' in msg and '2.5' in msg and '3.0' in msg


def test_load_case_dicom_shape_mismatch_is_rejected(tmp_path):
    root = tmp_path / 'ds'
    gt = np.zeros((6, 8, 4), dtype=np.int64)
    gt[1:4, 2:6, 1:3] = 1
    pred = gt[:, :, :3].copy()
    _write_mask_seg(root / 'gt' / 'vol.dcm', gt, spacing=(1.0, 1.0, 2.5))
    _write_mask_seg(root / 'pred' / 'vol.dcm', pred, spacing=(1.0, 1.0, 2.5))
    case = discover(root / 'gt', root / 'pred').cases[0]
    with pytest.raises(DataValidationError, match='shape') as exc:
        load_case(case, 'dicom', _cfg(root))
    msg = str(exc.value)
    assert 'vol' in msg and '(6, 8, 4)' in msg and '(6, 8, 3)' in msg


@pytest.mark.parametrize(
    'pred_iop',
    [
        (0.0, 1.0, 0.0, -1.0, 0.0, 0.0),  # in-plane rotation: normal unchanged
        (1.0, 0.0, 0.0, 0.0, -1.0, 0.0),  # flipped column direction: normal flips
    ],
)
def test_load_case_dicom_orientation_mismatch_is_rejected(tmp_path, pred_iop):
    root = tmp_path / 'ds'
    mask = np.zeros((5, 6), dtype=np.int64)
    mask[1:4, 1:5] = 1
    _write_mask_seg(root / 'gt' / 'a.dcm', mask, spacing=(1.0, 1.0), origin=(0.0, 0.0, 0.0))
    _write_mask_seg(root / 'pred' / 'a.dcm', mask, spacing=(1.0, 1.0), origin=(0.0, 0.0, 0.0), iop=pred_iop)
    case = discover(root / 'gt', root / 'pred').cases[0]
    with pytest.raises(DataValidationError) as exc:
        load_case(case, 'dicom', _cfg(root))
    msg = str(exc.value)
    assert 'orientation' in msg and 'normal' in msg and 'resampling is not supported' in msg and 'a:' in msg


def test_load_case_dicom_origin_mismatch_is_rejected(tmp_path):
    root = tmp_path / 'ds'
    mask = np.zeros((5, 6), dtype=np.int64)
    mask[1:4, 1:5] = 1
    _write_mask_seg(root / 'gt' / 'a.dcm', mask, spacing=(1.0, 1.0), origin=(0.0, 0.0, 0.0))
    # Shifted in plane: projected slice coordinate stays 0, the origin does not.
    _write_mask_seg(root / 'pred' / 'a.dcm', mask, spacing=(1.0, 1.0), origin=(5.0, 0.0, 0.0))
    case = discover(root / 'gt', root / 'pred').cases[0]
    with pytest.raises(DataValidationError) as exc:
        load_case(case, 'dicom', _cfg(root))
    msg = str(exc.value)
    assert 'origin' in msg and 'resampling is not supported' in msg and 'a:' in msg


def test_load_case_dicom_slice_position_mismatch_is_rejected(tmp_path):
    root = tmp_path / 'ds'
    gt = np.zeros((5, 6, 3), dtype=np.int64)
    gt[1:4, 1:5, 0:2] = 1
    pred = gt.copy()
    # Same origin and orientation; spacing is within the spacing tolerance but
    # the third slice position differs by more than POSITION_ATOL (1e-3 mm).
    _write_mask_seg(root / 'gt' / 'vol.dcm', gt, spacing=(1.0, 1.0, 2.0))
    _write_mask_seg(root / 'pred' / 'vol.dcm', pred, spacing=(1.0, 1.0, 2.001))
    case = discover(root / 'gt', root / 'pred').cases[0]
    with pytest.raises(DataValidationError) as exc:
        load_case(case, 'dicom', _cfg(root))
    msg = str(exc.value)
    assert 'slice positions' in msg and 'origin' in msg and 'resampling is not supported' in msg and 'vol:' in msg


# ---------------------------------------------------------------------------
# End-to-end report, compare and CLI
# ---------------------------------------------------------------------------


def test_report_dicom_3d_kind_mm_and_metrics_match_nifti(tmp_path):
    shape = (10, 12, 6)
    spacing = (0.8, 1.2, 2.5)
    base = np.zeros(shape, dtype=np.int64)
    base[2:8, 3:10, 1:5] = 1
    dil = base.copy()
    dil[1:9, 2:11, 0:6] = 1
    empty = np.zeros(shape, dtype=np.int64)
    cases = {
        'vol_good': (base.copy(), base.copy()),
        'vol_dilated': (base.copy(), dil),
        'vol_empty': (base.copy(), empty),
    }
    dcm_root = tmp_path / 'dcm'
    dcm_gt, dcm_pred = write_dicom_pair(dcm_root, cases, spacing=spacing, origin=(5.0, -3.0, 7.0))
    run_report(RunConfig(gt_dir=dcm_gt, pred_dir=dcm_pred, out_dir=dcm_root / 'out', labels=(1,), top_k=1, bootstrap=0, lang='en'))
    html = (dcm_root / 'out' / 'report.html').read_text(encoding='utf-8')
    j = json.loads((dcm_root / 'out' / 'metrics.json').read_text(encoding='utf-8'))
    assert j['kind'] == 'dicom'
    assert j['config']['spacing'] == pytest.approx([0.8, 1.2, 2.5])
    assert j['config']['spacing_assumed'] is False
    assert j['warnings'] == []
    assert '<dd>dicom</dd>' in html
    assert '0.8 × 1.2 × 2.5 mm' in html
    assert 'distance (mm)' in html
    assert 'pixels / voxels' not in html
    assert 'DICOM SEG input requires' in html
    assert j['summary']['1']['n_cases'] == 3
    assert j['summary']['1']['empty_pred_cases'] == 1

    nii_root = tmp_path / 'nii'
    nii_gt, nii_pred = write_nifti_pair(nii_root, cases, spacing=spacing)
    run_report(RunConfig(gt_dir=nii_gt, pred_dir=nii_pred, out_dir=nii_root / 'out', labels=(1,), top_k=1, bootstrap=0, lang='en'))
    k = json.loads((nii_root / 'out' / 'metrics.json').read_text(encoding='utf-8'))
    assert k['kind'] == 'nifti'
    dcm_cases = {(c['case_id'], c['label']): c for c in j['cases']}
    nii_cases = {(c['case_id'], c['label']): c for c in k['cases']}
    assert set(dcm_cases) == set(nii_cases) == {('vol_good', 1), ('vol_dilated', 1), ('vol_empty', 1)}
    for key, dcm_case in dcm_cases.items():
        nii_case = nii_cases[key]
        for field in ('gt_voxels', 'pred_voxels', 'tp', 'fp', 'fn', 'dsc', 'iou', 'precision', 'recall', 'hd95', 'asd'):
            if dcm_case[field] is None:
                assert nii_case[field] is None
            else:
                # NIfTI stores spacing as float32 while DICOM DS is float64; allow ~1e-7 relative noise.
                assert dcm_case[field] == pytest.approx(nii_case[field], abs=1e-6), (key, field)
        expected = compute_metrics(cases[key[0]][0] == 1, cases[key[0]][1] == 1, spacing)
        for field in ('dsc', 'hd95', 'asd'):
            if expected[field] is not None:
                assert dcm_case[field] == pytest.approx(expected[field], abs=1e-9), (key, field)
    assert dcm_cases[('vol_good', 1)]['dsc'] == pytest.approx(1.0)
    assert dcm_cases[('vol_empty', 1)]['dsc'] == pytest.approx(0.0)


def test_report_dicom_2d_multi_label_uses_mm_without_assumed_spacing(tmp_path):
    spacing = (0.5, 0.75)
    gt = np.zeros((12, 14), dtype=np.int64)
    gt[2:8, 2:9] = 1
    gt[8:11, 9:13] = 2
    pred = gt.copy()
    pred[2:5, 2:9] = 0
    pred[8:9, 9:13] = 0
    root = tmp_path / 'd2'
    gt_dir, pred_dir = write_dicom_pair(root, {'slice': (gt, pred)}, spacing=spacing)
    run_report(RunConfig(gt_dir=gt_dir, pred_dir=pred_dir, out_dir=root / 'out', top_k=1, bootstrap=0, lang='en'))
    html = (root / 'out' / 'report.html').read_text(encoding='utf-8')
    j = json.loads((root / 'out' / 'metrics.json').read_text(encoding='utf-8'))
    assert j['kind'] == 'dicom'
    assert j['labels'] == [1, 2]
    assert j['config']['spacing'] == pytest.approx([0.5, 0.75])
    assert j['config']['spacing_assumed'] is False
    assert '<dd>dicom</dd>' in html
    assert '0.5 × 0.75 mm' in html
    assert 'distance (mm)' in html
    assert '1 × 1 px' not in html
    by_key = {(c['label']): c for c in j['cases']}
    for label in (1, 2):
        expected = compute_metrics(gt == label, pred == label, spacing)
        assert by_key[label]['dsc'] == pytest.approx(expected['dsc'])
        assert by_key[label]['hd95'] == pytest.approx(expected['hd95'])
        assert by_key[label]['asd'] == pytest.approx(expected['asd'])


def test_compare_dicom_end_to_end(tmp_path):
    spacing = (0.8, 1.2, 2.5)
    root = tmp_path / 'cmp'
    gt_dir, a_dir, b_dir = root / 'gt', root / 'a', root / 'b'
    gt1 = np.zeros((9, 10, 4), dtype=np.int64)
    gt1[2:7, 2:8, 1:3] = 1
    a1 = gt1.copy()
    b1 = gt1.copy()
    b1[2:4, 2:8, 1:3] = 0  # B misses part of the object
    gt2 = np.zeros((9, 10, 4), dtype=np.int64)
    gt2[1:6, 3:9, 0:3] = 1
    a2 = gt2.copy()
    a2[1:2, 3:9, 0:3] = 0
    b2 = gt2.copy()
    cases = {'case_a': (gt1, a1, b1), 'case_b': (gt2, a2, b2)}
    for case_id, (gt, a, b) in cases.items():
        _write_mask_seg(gt_dir / f'{case_id}.dcm', gt, spacing=spacing, origin=(1.0, 2.0, 3.0))
        _write_mask_seg(a_dir / f'{case_id}.dcm', a, spacing=spacing, origin=(1.0, 2.0, 3.0))
        _write_mask_seg(b_dir / f'{case_id}.dcm', b, spacing=spacing, origin=(1.0, 2.0, 3.0))
    out = root / 'out'
    paths = run_compare(
        CompareConfig(gt_dir=gt_dir, pred_a_dir=a_dir, pred_b_dir=b_dir, out_dir=out, labels=(1,), top_k=1, bootstrap=0, lang='en')
    )
    j = json.loads(Path(paths['compare_json']).read_text(encoding='utf-8'))
    html = Path(paths['compare_html']).read_text(encoding='utf-8')
    assert j['kind'] == 'dicom'
    assert j['config']['spacing'] == pytest.approx([0.8, 1.2, 2.5])
    assert j['config']['spacing_assumed'] is False
    assert j['warnings'] == []
    assert '<dd>dicom</dd>' in html
    assert 'DICOM SEG comparison requires' in html
    assert 'HD95 (mm)' in html
    # The compare JSON keeps A/B per-case results under 'pairs'; locate them by case id.
    pairs = j['pairs']
    by_case = {}
    for pair in pairs:
        by_case[(pair['case_id'], pair['label'])] = pair
        gt, a, b = cases[pair['case_id']]
        expected_a = compute_metrics(gt == 1, a == 1, spacing)
        expected_b = compute_metrics(gt == 1, b == 1, spacing)
        for side, expected in (('a', expected_a), ('b', expected_b)):
            for field in ('dsc', 'hd95', 'asd'):
                if expected[field] is not None:
                    assert pair[side][field] == pytest.approx(expected[field], abs=1e-9)
    assert by_case[('case_a', 1)]['a']['dsc'] == pytest.approx(1.0)
    assert by_case[('case_a', 1)]['b']['dsc'] < 1.0
    assert by_case[('case_b', 1)]['b']['dsc'] == pytest.approx(1.0)
    assert by_case[('case_b', 1)]['a']['dsc'] < 1.0
    assert len(list(Path(paths['overlays_dir']).glob('*.png'))) > 0


def test_compare_dicom_rejects_actual_a_b_spacing_mismatch_even_if_each_matches_gt(tmp_path):
    root = tmp_path / 'cmp_spacing'
    gt_dir, a_dir, b_dir = root / 'gt', root / 'a', root / 'b'
    gt = np.zeros((8, 10), dtype=np.int64)
    gt[2:6, 2:8] = 1
    a = gt.copy()
    b = gt.copy()
    b[2:4, 2:8] = 0
    # Each prediction is within rtol=1e-3 / atol=1e-4 of the GT spacing (1.0, 1.0),
    # but A and B differ from each other by 0.0018 (> 0.0011 tolerance).
    _write_mask_seg(gt_dir / 'slice.dcm', gt, spacing=(1.0, 1.0))
    _write_mask_seg(a_dir / 'slice.dcm', a, spacing=(1.0009, 1.0))
    _write_mask_seg(b_dir / 'slice.dcm', b, spacing=(0.9991, 1.0))
    with pytest.raises(DataValidationError) as exc:
        run_compare(
            CompareConfig(
                gt_dir=gt_dir, pred_a_dir=a_dir, pred_b_dir=b_dir, out_dir=root / 'out', labels=(1,), top_k=1, bootstrap=0
            )
        )
    msg = str(exc.value)
    assert 'slice' in msg and 'A spacing' in msg and 'B spacing' in msg and 'resampling is not supported' in msg
    assert '1.0009' in msg and '0.9991' in msg


def test_cli_dicom_report_and_flag_errors(tmp_path, capsys):
    root = tmp_path / 'cli'
    gt = np.zeros((10, 12), dtype=np.int64)
    gt[2:8, 2:9] = 1
    pred = gt.copy()
    pred[2:4, 2:9] = 0
    gt_dir, pred_dir = write_dicom_pair(root, {'a': (gt, pred)}, spacing=(0.5, 0.5))
    out = root / 'out'
    base = ['report', '--gt', str(gt_dir), '--pred', str(pred_dir), '--top-k', '1', '--bootstrap', '0']
    rc = main(base + ['--out', str(out)])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert 'report:' in stdout and 'json:' in stdout
    j = json.loads((out / 'metrics.json').read_text(encoding='utf-8'))
    assert j['kind'] == 'dicom' and j['config']['spacing'] == pytest.approx([0.5, 0.5])

    rc = main(base + ['--out', str(root / 'out_spacing'), '--spacing', '0.5,0.5'])
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith('error:') and '--spacing' in err and 'DICOM' in err
    assert not (root / 'out_spacing' / 'report.html').exists()

    img_dir = root / 'images'
    img_dir.mkdir()
    rc = main(base + ['--out', str(root / 'out_images'), '--images', str(img_dir)])
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith('error:') and '--images' in err and 'only supported for 2D PNG' in err
    assert not (root / 'out_images' / 'report.html').exists()


# ---------------------------------------------------------------------------
# Rejected DICOM objects and malformed fields
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ('uid', 'label'),
    [
        (RT_STRUCT_UID, 'RT Structure Set Storage'),
        (SR_UID, 'Comprehensive SR Storage'),
        (SC_UID, 'Secondary Capture Image Storage'),
    ],
)
def test_wrong_sop_class_uid_rejected(tmp_path, uid, label):
    path = tmp_path / 'wrong_sop.dcm'
    ds, _ = _one_frame_dataset(path)
    ds.SOPClassUID = uid
    ds.file_meta.MediaStorageSOPClassUID = uid
    _save(ds, path)
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and 'SOP Class UID' in msg and uid in msg and label in msg
    assert 'only DICOM Segmentation Storage' in msg


def test_missing_sop_class_uid_rejected(tmp_path):
    path = tmp_path / 'no_sop.dcm'
    ds, _ = _one_frame_dataset(path)
    del ds.SOPClassUID
    _save(ds, path)
    with pytest.raises(DataValidationError, match='missing SOPClassUID') as exc:
        load_dicom_mask(path)
    assert SEG_SOP_CLASS_UID in str(exc.value)


@pytest.mark.parametrize(('modality', 'fragment'), [('CT', 'unsupported Modality'), (None, 'missing Modality')])
def test_wrong_or_missing_modality_rejected(tmp_path, modality, fragment):
    path = tmp_path / 'modality.dcm'
    ds, _ = _one_frame_dataset(path)
    if modality is None:
        del ds.Modality
    else:
        ds.Modality = modality
    _save(ds, path)
    with pytest.raises(DataValidationError, match=fragment) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert 'Modality' in msg and str(path) in msg
    if modality is not None:
        assert 'CT' in msg and 'SEG' in msg


@pytest.mark.parametrize('seg_type', ['FRACTIONAL', 'OTHER'])
def test_non_binary_segmentation_type_rejected(tmp_path, seg_type):
    path = tmp_path / 'segtype.dcm'
    ds, _ = _one_frame_dataset(path)
    ds.SegmentationType = seg_type
    _save(ds, path)
    with pytest.raises(DataValidationError, match='SegmentationType') as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert seg_type in msg and 'BINARY' in msg and str(path) in msg


def test_fractional_message_names_fractional(tmp_path):
    path = tmp_path / 'fractional.dcm'
    ds, _ = _one_frame_dataset(path)
    ds.SegmentationType = 'FRACTIONAL'
    _save(ds, path)
    with pytest.raises(DataValidationError, match='unsupported SegmentationType FRACTIONAL') as exc:
        load_dicom_mask(path)
    assert 'only BINARY DICOM SEG is supported' in str(exc.value)


def test_compressed_encapsulated_transfer_syntax_rejected(tmp_path):
    good = tmp_path / 'good.dcm'
    ds, _ = _one_frame_dataset(good)
    _save(ds, good)
    raw = good.read_bytes()
    old = str(ExplicitVRLittleEndian).encode('ascii')
    new = str(RLELossless).encode('ascii')
    assert len(old) == len(new) and raw.count(old) == 1
    path = tmp_path / 'rle.dcm'
    path.write_bytes(raw.replace(old, new))
    # pydicom can still parse the dataset; the reader must reject by transfer syntax.
    parsed = pydicom.dcmread(str(path))
    assert parsed.file_meta.TransferSyntaxUID.is_compressed and parsed.file_meta.TransferSyntaxUID.is_encapsulated
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and 'unsupported TransferSyntaxUID' in msg
    assert str(RLELossless) in msg and 'compressed or encapsulated' in msg
    assert 'native uncompressed' in msg


def test_deflated_transfer_syntax_rejected(tmp_path):
    from pydicom.uid import DeflatedExplicitVRLittleEndian

    good = tmp_path / 'good.dcm'
    ds, _ = _one_frame_dataset(good)
    ds.file_meta.TransferSyntaxUID = DeflatedExplicitVRLittleEndian
    path = _save(ds, tmp_path / 'deflated.dcm')
    # dcmread transparently inflates the dataset, so the transfer syntax itself must be checked.
    parsed = pydicom.dcmread(str(path))
    assert parsed.file_meta.TransferSyntaxUID == DeflatedExplicitVRLittleEndian
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert 'unsupported TransferSyntaxUID' in msg and str(DeflatedExplicitVRLittleEndian) in msg
    assert 'native uncompressed' in msg


def test_non_binary_pixel_values_rejected(tmp_path, monkeypatch):
    path = tmp_path / 'nonbinary.dcm'
    mask = np.zeros((4, 5), dtype=np.uint8)
    mask[1:3, 1:4] = 1
    ds, _ = _make_dataset(path, _frames_for(mask, [(0.0, 0.0, 0.0)]))
    _save(ds, path)
    bad = np.array([[0, 2, 1, 0, 0], [0, 1, 0, 0, 4], [0, 0, 0, 0, 1], [0, 0, 0, 0, 0]], dtype=np.uint8)
    monkeypatch.setattr(pydicom.Dataset, 'pixel_array', property(lambda self: bad))
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and 'binary' in msg and 'only 0 and 1' in msg
    assert '2' in msg and '4' in msg


def test_overlapping_segments_rejected(tmp_path):
    rows, cols = 4, 5
    seg1 = np.zeros((rows, cols), dtype=np.uint8)
    seg1[1:3, 1:4] = 1
    seg2 = np.zeros((rows, cols), dtype=np.uint8)
    seg2[2:4, 2:5] = 1  # overlaps seg1 at row 2, columns 2..3
    frames = [
        {'segment': 1, 'pixels': seg1, 'position': (0.0, 0.0, 0.0)},
        {'segment': 2, 'pixels': seg2, 'position': (0.0, 0.0, 0.0)},
    ]
    path = tmp_path / 'overlap_case.dcm'
    _make_seg(path, frames, spacing=(1.0, 1.0))
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert 'overlap' in msg and 'overlap_case.dcm' in msg and '1 and 2' in msg
    assert 'at most one segment' in msg


def test_duplicate_frame_for_same_segment_and_slice_rejected(tmp_path):
    pixels = np.zeros((4, 5), dtype=np.uint8)
    pixels[1:3, 1:4] = 1
    # Second frame is 0.0005 mm away: inside POSITION_ATOL (1e-3 mm), so same slice.
    frames = [
        {'segment': 1, 'pixels': pixels, 'position': (0.0, 0.0, 0.0)},
        {'segment': 1, 'pixels': pixels, 'position': (0.0, 0.0, 0.0005)},
    ]
    path = tmp_path / 'duplicate.dcm'
    _make_seg(path, frames, spacing=(1.0, 1.0))
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and 'duplicate frame for segment 1' in msg and 'slice position' in msg


def test_non_uniform_slice_positions_rejected(tmp_path):
    mask = np.zeros((5, 6, 3), dtype=np.int64)
    mask[1:4, 1:5, :] = 1
    frames = _frames_for(mask, [(0.0, 0.0, 0.0), (0.0, 0.0, 2.0), (0.0, 0.0, 4.2)])
    path = tmp_path / 'nonuniform.dcm'
    _make_seg(path, frames, spacing=(1.0, 1.0))
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and 'not uniformly spaced' in msg and 'adjacent gaps' in msg
    assert '2.0' in msg and '2.2' in msg


def test_sparse_missing_frames_rejected_not_zero_filled(tmp_path):
    mask = np.zeros((4, 5, 3), dtype=np.int64)
    mask[1:3, 1:4, :] = 1
    mask[0:2, 3:5, :] = 2
    positions = [(0.0, 0.0, 0.0), (0.0, 0.0, 2.5), (0.0, 0.0, 5.0)]
    frames = _frames_for(mask, positions)
    # Drop segment 2 on the middle slice level; it must not be silently filled with zeros.
    kept = [f for f in frames if not (f['segment'] == 2 and f['position'][2] == pytest.approx(2.5))]
    assert len(kept) == len(frames) - 1
    path = tmp_path / 'sparse.dcm'
    _make_seg(path, kept, spacing=(1.0, 1.0))
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and 'segment 2' in msg and 'missing frames at slice level(s) [1]' in msg
    assert 'never filled with zeros' in msg


def _mutate_illegal_segment(ds: FileDataset, kind: str) -> None:
    if kind == 'zero_segment_number':
        ds.SegmentSequence[0].SegmentNumber = 0
    elif kind == 'duplicate_segment_number':
        dup = Dataset()
        dup.SegmentNumber = 1
        dup.SegmentLabel = 'duplicate'
        ds.SegmentSequence.append(dup)
    elif kind == 'zero_referenced_segment':
        ds.PerFrameFunctionalGroupsSequence[0].SegmentIdentificationSequence[0].ReferencedSegmentNumber = 0
    elif kind == 'undeclared_referenced_segment':
        ds.PerFrameFunctionalGroupsSequence[0].SegmentIdentificationSequence[0].ReferencedSegmentNumber = 7
    else:
        raise AssertionError(kind)


@pytest.mark.parametrize(
    ('kind', 'fragments'),
    [
        ('zero_segment_number', ('SegmentNumber', 'positive integer')),
        ('duplicate_segment_number', ('duplicate SegmentNumber 1', 'SegmentSequence')),
        ('zero_referenced_segment', ('ReferencedSegmentNumber', 'positive integer')),
        ('undeclared_referenced_segment', ('ReferencedSegmentNumber 7', 'not declared in SegmentSequence')),
    ],
)
def test_illegal_segment_numbers_rejected(tmp_path, kind, fragments):
    path = tmp_path / f'{kind}.dcm'
    ds, _ = _one_frame_dataset(path)
    _mutate_illegal_segment(ds, kind)
    _save(ds, path)
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg
    for fragment in fragments:
        assert fragment in msg


def _delete_required(ds: FileDataset, name: str) -> None:
    shared = ds.SharedFunctionalGroupsSequence[0]
    frame = ds.PerFrameFunctionalGroupsSequence[0]
    if name == 'PixelSpacing':
        del shared.PixelMeasuresSequence[0].PixelSpacing
    elif name == 'ImageOrientationPatient':
        del shared.PlaneOrientationSequence[0].ImageOrientationPatient
    elif name == 'ImagePositionPatient':
        del frame.PlanePositionSequence[0].ImagePositionPatient
    elif name in ('PixelMeasuresSequence', 'PlaneOrientationSequence'):
        delattr(shared, name)
    elif name == 'PlanePositionSequence':
        delattr(frame, name)
    elif name == 'SegmentIdentificationSequence':
        del frame.SegmentIdentificationSequence
    elif name == 'ReferencedSegmentNumber':
        del frame.SegmentIdentificationSequence[0].ReferencedSegmentNumber
    else:
        delattr(ds, name)


@pytest.mark.parametrize(
    'name',
    [
        'PixelSpacing',
        'ImageOrientationPatient',
        'ImagePositionPatient',
        'PixelMeasuresSequence',
        'PlaneOrientationSequence',
        'PlanePositionSequence',
        'SegmentIdentificationSequence',
        'ReferencedSegmentNumber',
        'SegmentSequence',
        'SOPClassUID',
        'Modality',
        'SegmentationType',
        'BitsAllocated',
        'PixelData',
    ],
)
def test_missing_required_fields_rejected(tmp_path, name):
    path = tmp_path / f'missing_{name}.dcm'
    ds, _ = _one_frame_dataset(path)
    _delete_required(ds, name)
    _save(ds, path)
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and name in msg and 'missing' in msg


@pytest.mark.parametrize(
    ('target', 'value', 'fragments'),
    [
        ('PixelSpacing', [0.0, 1.0], ('PixelSpacing', 'finite and positive')),
        ('PixelSpacing', [-1.0, 1.0], ('PixelSpacing', 'finite and positive')),
        ('PixelSpacing', [1.0, 1.0, 1.0], ('PixelSpacing', 'exactly 2 numbers')),
        ('ImageOrientationPatient', [2.0, 0.0, 0.0, 0.0, 1.0, 0.0], ('ImageOrientationPatient', 'orthonormal')),
        ('ImageOrientationPatient', [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0], ('ImageOrientationPatient', 'exactly 6 numbers')),
    ],
)
def test_invalid_geometry_values_rejected(tmp_path, target, value, fragments):
    path = tmp_path / f'bad_{target}.dcm'
    ds, _ = _one_frame_dataset(path)
    shared = ds.SharedFunctionalGroupsSequence[0]
    if target == 'PixelSpacing':
        shared.PixelMeasuresSequence[0].PixelSpacing = value
    else:
        shared.PlaneOrientationSequence[0].ImageOrientationPatient = value
    _save(ds, path)
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg
    for fragment in fragments:
        assert fragment in msg


def test_inconsistent_orientation_across_frames_rejected(tmp_path):
    mask = np.zeros((4, 5, 3), dtype=np.int64)
    mask[1:3, 1:4, :] = 1
    frames = _frames_for(mask, [(0.0, 0.0, 0.0), (0.0, 0.0, 2.0), (0.0, 0.0, 4.0)])
    frames[1]['iop'] = (0.0, 1.0, 0.0, -1.0, 0.0, 0.0)
    path = tmp_path / 'rotframe.dcm'
    _make_seg(path, frames, spacing=(1.0, 1.0))
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and 'orientation differs from frame 0' in msg and 'no reorientation' in msg


def test_inconsistent_pixel_spacing_across_frames_rejected(tmp_path):
    mask = np.zeros((4, 5, 2), dtype=np.int64)
    mask[1:3, 1:4, :] = 1
    frames = _frames_for(mask, [(0.0, 0.0, 0.0), (0.0, 0.0, 2.0)])
    frames[1]['spacing'] = (2.0, 2.0)
    path = tmp_path / 'varspacing.dcm'
    _make_seg(path, frames, spacing=(1.0, 1.0))
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(path)
    msg = str(exc.value)
    assert str(path) in msg and 'PixelSpacing' in msg and 'must be uniform' in msg


def test_corrupt_and_non_dicom_files_wrapped(tmp_path):
    bad = tmp_path / 'not_dicom.dcm'
    bad.write_bytes(b'this is definitely not a DICOM file')
    with pytest.raises(DataValidationError) as exc:
        load_dicom_mask(bad)
    msg = str(exc.value)
    assert str(bad) in msg and 'cannot read DICOM file' in msg

    good = tmp_path / 'good.dcm'
    ds, _ = _one_frame_dataset(good)
    _save(ds, good)
    raw = good.read_bytes()

    short = tmp_path / 'truncated_header.dcm'
    short.write_bytes(raw[:20])
    with pytest.raises(DataValidationError) as exc2:
        load_dicom_mask(short)
    msg2 = str(exc2.value)
    assert str(short) in msg2 and 'DICOM' in msg2

    cut = tmp_path / 'truncated_pixels.dcm'
    cut.write_bytes(raw[:-4])
    with pytest.raises(DataValidationError) as exc3:
        load_dicom_mask(cut)
    msg3 = str(exc3.value)
    assert str(cut) in msg3 and ('cannot decode DICOM SEG pixel data' in msg3 or 'cannot read DICOM file' in msg3)


# ---------------------------------------------------------------------------
# Optional dependency and documentation
# ---------------------------------------------------------------------------


def test_missing_pydicom_raises_install_hint_and_import_is_lazy(tmp_path, monkeypatch):
    real_import = builtins.__import__

    def blocked(name, globals=None, locals=None, fromlist=(), level=0):
        if name == 'pydicom' or name.startswith('pydicom.'):
            raise ImportError('simulated missing pydicom')
        return real_import(name, globals, locals, fromlist, level)

    with monkeypatch.context() as m:
        m.setattr(builtins, '__import__', blocked)
        # Importing the reader module (and reloading it) must not import pydicom.
        importlib.reload(dicom_module)
        with pytest.raises(DataValidationError) as exc:
            dicom_module.load_dicom_mask(tmp_path / 'missing.dcm')
        msg = str(exc.value)
        assert 'pydicom' in msg and 'pip install "segreport[dicom]"' in msg
        assert 'optional dependency' in msg
    # The real installation is untouched; normal loading works again.
    importlib.reload(dicom_module)
    mask = np.zeros((4, 5), dtype=np.int64)
    mask[1:3, 1:4] = 1
    path = tmp_path / 'ok.dcm'
    _write_mask_seg(path, mask, spacing=(1.0, 1.0))
    assert dicom_module.load_dicom_mask(path).data.tolist() == mask.tolist()


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_limitations_mention_dicom_contract_in_both_languages(lang):
    texts = [' '.join(STRINGS[lang]['limitations']), ' '.join(COMPARE[lang]['limitations'])]
    for text in texts:
        assert 'DICOM SEG' in text and 'BINARY' in text
        assert ('uncompressed' in text) or ('未压缩' in text)
        assert ('regular grid' in text) or ('规则网格' in text)
        assert ('resampling' in text) or ('重采样' in text)
        assert ('pydicom' in text) and ('optional' in text or '可选' in text)


def test_cli_help_documents_dicom(capsys):
    for cmd in ('report', 'compare'):
        with pytest.raises(SystemExit) as exc:
            main([cmd, '--help'])
        assert exc.value.code == 0
        out = capsys.readouterr().out
        flat = ' '.join(out.split())
        assert '.dcm' in flat and 'DICOM SEG' in flat
        assert 'PNG masks only' in flat and 'not supported for NIfTI or DICOM SEG' in flat
        assert '--spacing' in flat and 'do not pass --spacing' in flat and 'DICOM SEG spacing' in flat
