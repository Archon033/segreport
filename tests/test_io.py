from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from segreport.config import RunConfig
from segreport.errors import DataValidationError, PairingError
from segreport.io.loader import binary_mask, load_case
from segreport.io.nifti import load_nifti_mask, save_nifti_mask
from segreport.io.pairing import CasePaths, discover
from segreport.io.png import load_png_mask, save_png_mask
from segreport.io.png import load_rgb_image

from conftest import write_nifti_pair, write_png_pair


def _cfg(root, **kw) -> RunConfig:
    base = dict(gt_dir=root / 'gt', pred_dir=root / 'pred', out_dir=root / 'out')
    base.update(kw)
    return RunConfig(**base)


def _png_pair(root, shape=(8, 8), gt_value=0, pred_value=0):
    gt = np.full(shape, gt_value, dtype=np.int64)
    pred = np.full(shape, pred_value, dtype=np.int64)
    gt_dir, pred_dir = write_png_pair(root, {'case_a': (gt, pred)})
    return gt_dir, pred_dir


def test_discover_pairs_nested_png_and_sorts_by_id(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((6, 6), dtype=np.int64)
    arr[1:4, 1:4] = 1
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    save_png_mask(gt_dir / 'caseA.png', arr)
    save_png_mask(gt_dir / 'sub' / 'caseB.png', arr)
    save_png_mask(pred_dir / 'caseA.png', arr)
    save_png_mask(pred_dir / 'sub' / 'caseB.png', arr)
    d = discover(gt_dir, pred_dir)
    assert d.kind == 'png'
    assert [c.case_id for c in d.cases] == ['caseA', 'sub/caseB']
    assert all(c.image_path is None for c in d.cases)


def test_discover_missing_prediction(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((6, 6), dtype=np.int64)
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    save_png_mask(gt_dir / 'a.png', arr)
    save_png_mask(gt_dir / 'b.png', arr)
    save_png_mask(pred_dir / 'a.png', arr)
    with pytest.raises(PairingError, match='missing predictions for 1 case') as exc:
        discover(gt_dir, pred_dir)
    assert 'b' in str(exc.value)


def test_discover_missing_ground_truth(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((6, 6), dtype=np.int64)
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    save_png_mask(gt_dir / 'a.png', arr)
    save_png_mask(pred_dir / 'a.png', arr)
    save_png_mask(pred_dir / 'extra.png', arr)
    with pytest.raises(PairingError, match='missing ground truth for 1 case') as exc:
        discover(gt_dir, pred_dir)
    assert 'extra' in str(exc.value)


def test_discover_duplicate_case_id(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((6, 6), dtype=np.int64)
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    save_png_mask(gt_dir / 'a.png', arr)
    save_nifti_mask(gt_dir / 'a.nii.gz', np.zeros((4, 4, 4), dtype=np.int64), (1.0, 1.0, 1.0))
    save_png_mask(pred_dir / 'a.png', arr)
    with pytest.raises(PairingError, match='duplicate case id'):
        discover(gt_dir, pred_dir)


def test_discover_mixed_mask_types(tmp_path):
    root = tmp_path / 'ds'
    arr = np.zeros((6, 6), dtype=np.int64)
    vol = np.zeros((4, 4, 4), dtype=np.int64)
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    save_png_mask(gt_dir / 'a.png', arr)
    save_png_mask(pred_dir / 'a.png', arr)
    save_nifti_mask(gt_dir / 'b.nii.gz', vol, (1.0, 1.0, 1.0))
    save_nifti_mask(pred_dir / 'b.nii.gz', vol, (1.0, 1.0, 1.0))
    with pytest.raises(PairingError, match='mixed mask types'):
        discover(gt_dir, pred_dir)


def test_discover_empty_and_missing_dirs(tmp_path):
    empty_gt = tmp_path / 'gt'
    empty_pred = tmp_path / 'pred'
    empty_gt.mkdir()
    empty_pred.mkdir()
    with pytest.raises(PairingError, match='no .png'):
        discover(empty_gt, empty_pred)
    with pytest.raises(PairingError, match='does not exist'):
        discover(tmp_path / 'nope', empty_pred)
    save_png_mask(empty_gt / 'a.png', np.zeros((4, 4), dtype=np.int64))
    with pytest.raises(PairingError, match='does not exist'):
        discover(empty_gt, tmp_path / 'nope')


def test_discover_images_optional_and_missing_image_rejected(tmp_path):
    root = tmp_path / 'ds'
    gt_dir, pred_dir = _png_pair(root, shape=(6, 6))
    img_dir = root / 'images'
    img_dir.mkdir()
    Image.fromarray(np.zeros((6, 6, 3), dtype=np.uint8)).save(img_dir / 'case_a.jpg')
    d = discover(gt_dir, pred_dir, img_dir)
    assert d.cases[0].image_path is not None and d.cases[0].image_path.name == 'case_a.jpg'
    img_dir2 = root / 'images2'
    img_dir2.mkdir()
    Image.fromarray(np.zeros((6, 6, 3), dtype=np.uint8)).save(img_dir2 / 'other.png')
    with pytest.raises(PairingError, match='missing images for 1 case'):
        discover(gt_dir, pred_dir, img_dir2)


def test_discover_images_with_nifti_rejected(tmp_path):
    root = tmp_path / 'ds'
    vol = np.zeros((4, 4, 4), dtype=np.int64)
    gt_dir, pred_dir = write_nifti_pair(root, {'a': (vol, vol)}, spacing=(1.0, 1.0, 1.0))
    img_dir = root / 'images'
    img_dir.mkdir()
    Image.fromarray(np.zeros((6, 6, 3), dtype=np.uint8)).save(img_dir / 'a.png')
    with pytest.raises(PairingError, match='only supported for 2D PNG'):
        discover(gt_dir, pred_dir, img_dir)


def test_png_mask_roundtrip_and_label_range(tmp_path):
    arr = np.array([[0, 1, 2], [255, 1, 0]], dtype=np.int64)
    path = tmp_path / 'mask.png'
    save_png_mask(path, arr)
    assert load_png_mask(path).tolist() == arr.tolist()
    big = np.array([[0, 300], [1000, 7]], dtype=np.int64)
    path2 = tmp_path / 'big.png'
    save_png_mask(path2, big)
    assert load_png_mask(path2).tolist() == big.tolist()


def test_png_mask_rejects_rgb_and_multichannel(tmp_path):
    path = tmp_path / 'rgb.png'
    Image.fromarray(np.zeros((5, 5, 3), dtype=np.uint8)).save(path)
    with pytest.raises(DataValidationError, match='unsupported PNG mode'):
        load_png_mask(path)
    path2 = tmp_path / 'rgba.png'
    Image.fromarray(np.zeros((5, 5, 4), dtype=np.uint8)).save(path2)
    with pytest.raises(DataValidationError, match='unsupported PNG mode'):
        load_png_mask(path2)


def test_png_save_rejects_bad_arrays(tmp_path):
    with pytest.raises(ValueError):
        save_png_mask(tmp_path / 'x.png', np.zeros((3, 3, 3), dtype=np.int64))
    with pytest.raises(ValueError):
        save_png_mask(tmp_path / 'y.png', np.zeros((3, 3), dtype=np.float64))


def test_load_rgb_image(tmp_path):
    path = tmp_path / 'img.png'
    Image.fromarray(np.full((5, 6, 3), 200, dtype=np.uint8)).save(path)
    img = load_rgb_image(path)
    assert img.shape == (5, 6, 3)
    with pytest.raises(DataValidationError):
        load_rgb_image(tmp_path / 'missing.png')


def test_load_case_png_default_spacing_and_no_warnings(tmp_path):
    root = tmp_path / 'ds'
    gt_dir, pred_dir = _png_pair(root)
    case = discover(gt_dir, pred_dir).cases[0]
    loaded = load_case(case, 'png', _cfg(root))
    assert loaded.spacing == (1.0, 1.0)
    assert loaded.image is None
    assert loaded.warnings == []
    assert loaded.gt.shape == (8, 8)


def test_load_case_png_spacing_variants(tmp_path):
    root = tmp_path / 'ds'
    gt_dir, pred_dir = _png_pair(root)
    case = discover(gt_dir, pred_dir).cases[0]
    loaded = load_case(case, 'png', _cfg(root, spacing=(0.5,)))
    assert loaded.spacing == (0.5, 0.5)
    loaded = load_case(case, 'png', _cfg(root, spacing=(0.5, 0.75)))
    assert loaded.spacing == (0.5, 0.75)
    with pytest.raises(DataValidationError, match='spacing'):
        load_case(case, 'png', _cfg(root, spacing=(0.5, 0.0)))
    with pytest.raises(DataValidationError, match='spacing'):
        load_case(case, 'png', _cfg(root, spacing=(0.5, 0.5, 0.5)))


def test_load_case_png_shape_mismatch(tmp_path):
    root = tmp_path / 'ds'
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    save_png_mask(gt_dir / 'a.png', np.zeros((8, 8), dtype=np.int64))
    save_png_mask(pred_dir / 'a.png', np.zeros((8, 9), dtype=np.int64))
    case = discover(gt_dir, pred_dir).cases[0]
    with pytest.raises(DataValidationError, match='shape'):
        load_case(case, 'png', _cfg(root))


def test_load_case_png_image_ok_and_shape_mismatch(tmp_path):
    root = tmp_path / 'ds'
    gt_dir, pred_dir = _png_pair(root)
    img_dir = root / 'images'
    img_dir.mkdir()
    Image.fromarray(np.full((8, 8, 3), 10, dtype=np.uint8)).save(img_dir / 'case_a.png')
    case = discover(gt_dir, pred_dir, img_dir).cases[0]
    loaded = load_case(case, 'png', _cfg(root))
    assert loaded.image is not None and loaded.image.shape == (8, 8, 3)
    (img_dir / 'case_a.png').unlink()
    Image.fromarray(np.full((6, 6, 3), 10, dtype=np.uint8)).save(img_dir / 'case_a.jpg')
    case = discover(gt_dir, pred_dir, img_dir).cases[0]
    with pytest.raises(DataValidationError, match='image shape'):
        load_case(case, 'png', _cfg(root))


def test_nifti_roundtrip_spacing(tmp_path):
    vol = np.zeros((5, 5, 4), dtype=np.int64)
    vol[1:4, 1:4, 1:3] = 1
    path = tmp_path / 'mask.nii.gz'
    save_nifti_mask(path, vol, (1.0, 0.8, 2.5))
    loaded = load_nifti_mask(path)
    assert loaded.data.tolist() == vol.tolist()
    assert loaded.spacing == pytest.approx((1.0, 0.8, 2.5))
    assert len(loaded.orientation) == 3
    assert loaded.affine.shape == (4, 4)


def test_nifti_rejects_4d_and_float_dtype(tmp_path):
    import nibabel as nib

    affine = np.diag([1.0, 1.0, 1.0, 1.0])
    p4 = tmp_path / 'four_d.nii.gz'
    nib.save(nib.Nifti1Image(np.zeros((4, 4, 4, 2), dtype=np.int16), affine), str(p4))
    with pytest.raises(DataValidationError, match='must be 3D'):
        load_nifti_mask(p4)
    pf = tmp_path / 'float.nii.gz'
    nib.save(nib.Nifti1Image(np.zeros((4, 4, 4), dtype=np.float32), affine), str(pf))
    with pytest.raises(DataValidationError, match='integer labels'):
        load_nifti_mask(pf)


def test_load_case_nifti_spacing_from_header(tmp_path):
    root = tmp_path / 'ds'
    gt = np.zeros((6, 6, 5), dtype=np.int64)
    gt[1:5, 1:5, 1:4] = 1
    gt_dir, pred_dir = write_nifti_pair(root, {'vol': (gt, gt.copy())}, spacing=(1.0, 1.0, 2.5))
    case = discover(gt_dir, pred_dir).cases[0]
    loaded = load_case(case, 'nifti', _cfg(root))
    assert loaded.spacing == pytest.approx((1.0, 1.0, 2.5))
    assert loaded.image is None
    assert loaded.warnings == []


def test_load_case_nifti_rejects_config_spacing_and_images(tmp_path):
    root = tmp_path / 'ds'
    gt = np.zeros((5, 5, 4), dtype=np.int64)
    gt_dir, pred_dir = write_nifti_pair(root, {'vol': (gt, gt.copy())})
    case = discover(gt_dir, pred_dir).cases[0]
    with pytest.raises(DataValidationError, match='--spacing is only for 2D'):
        load_case(case, 'nifti', _cfg(root, spacing=(1.0, 1.0)))
    with_image = CasePaths(case_id=case.case_id, gt_path=case.gt_path, pred_path=case.pred_path, image_path=case.gt_path)
    with pytest.raises(DataValidationError, match='images are only supported'):
        load_case(with_image, 'nifti', _cfg(root))


def test_load_case_nifti_shape_and_spacing_mismatch(tmp_path):
    root = tmp_path / 'ds'
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    save_nifti_mask(gt_dir / 'a.nii.gz', np.zeros((5, 5, 4), dtype=np.int64), (1.0, 1.0, 2.0))
    save_nifti_mask(pred_dir / 'a.nii.gz', np.zeros((5, 5, 4), dtype=np.int64), (1.0, 1.0, 3.0))
    case = discover(gt_dir, pred_dir).cases[0]
    with pytest.raises(DataValidationError, match='spacing'):
        load_case(case, 'nifti', _cfg(root))
    save_nifti_mask(pred_dir / 'a.nii.gz', np.zeros((5, 5, 5), dtype=np.int64), (1.0, 1.0, 2.0))
    with pytest.raises(DataValidationError, match='shape'):
        load_case(case, 'nifti', _cfg(root))


def test_load_case_nifti_orientation_and_affine_warnings(tmp_path):
    import nibabel as nib

    root = tmp_path / 'ds'
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    data = np.zeros((4, 4, 4), dtype=np.int16)
    data[1:3, 1:3, 1:3] = 1
    gt_dir.mkdir(parents=True)
    pred_dir.mkdir(parents=True)
    affine_gt = np.diag([1.0, 1.0, 1.0, 1.0])
    affine_pred = np.diag([-1.0, 1.0, 1.0, 1.0])
    nib.save(nib.Nifti1Image(data, affine_gt), str(gt_dir / 'a.nii.gz'))
    nib.save(nib.Nifti1Image(data, affine_pred), str(pred_dir / 'a.nii.gz'))
    case = discover(gt_dir, pred_dir).cases[0]
    loaded = load_case(case, 'nifti', _cfg(root))
    assert len(loaded.warnings) == 2
    assert any('orientation differ' in w for w in loaded.warnings)
    assert any('affine matrices differ' in w for w in loaded.warnings)


def test_binary_mask_without_ignore():
    mask = np.array([[0, 1, 2], [1, 1, 0]], dtype=np.int64)
    assert binary_mask(mask, 1, ()).tolist() == [[False, True, False], [True, True, False]]
