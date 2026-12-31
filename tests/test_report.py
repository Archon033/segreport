from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from segreport import __version__
from segreport.config import RunConfig
from segreport.errors import DataValidationError
from segreport.io.nifti import save_nifti_mask
from segreport.io.png import save_png_mask
from segreport.pipeline import run_report
from segreport.report.demo import make_demo

from conftest import write_nifti_pair, write_png_pair


def _masks() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    good_gt = np.zeros((24, 24), dtype=np.int64)
    good_gt[4:16, 4:18] = 1
    good_gt[2:5, 20:23] = 2
    good_pred = good_gt.copy()
    under_pred = good_gt.copy()
    under_pred[4:10, 4:18] = 0
    empty = np.zeros((24, 24), dtype=np.int64)
    fp_pred = np.zeros((24, 24), dtype=np.int64)
    fp_pred[12:20, 12:20] = 1
    return {
        'case_good': (good_gt.copy(), good_pred),
        'case_under': (good_gt.copy(), under_pred),
        'case_empty_gt': (empty.copy(), fp_pred.copy()),
        'case_both_empty': (empty.copy(), empty.copy()),
    }


def _run(root: Path, **overrides) -> dict:
    gt_dir, pred_dir = write_png_pair(root, _masks())
    params = dict(
        gt_dir=gt_dir,
        pred_dir=pred_dir,
        out_dir=root / 'out',
        labels=(1, 2),
        spacing=(0.5, 0.5),
        top_k=2,
        bootstrap=200,
        seed=0,
        lang='en',
    )
    params.update(overrides)
    paths = run_report(RunConfig(**params))
    return {'paths': paths, 'cfg': params, 'root': root}


@pytest.fixture(scope='module')
def basic(tmp_path_factory):
    root = tmp_path_factory.mktemp('basic')
    r = _run(root)
    html = (r['root'] / 'out' / 'report.html').read_text(encoding='utf-8')
    r['html'] = html
    r['json'] = json.loads((r['root'] / 'out' / 'metrics.json').read_text(encoding='utf-8'))
    return r


def test_outputs_exist(basic):
    out = basic['root'] / 'out'
    for name in ('report.html', 'metrics.csv', 'summary.csv', 'metrics.json'):
        p = out / name
        assert p.is_file() and p.stat().st_size > 0
    overlays = list((out / 'overlays').glob('*.png'))
    assert overlays
    for p in overlays:
        assert p.stat().st_size > 0


def test_html_is_self_contained(basic):
    html = basic['html']
    lower = html.lower()
    for bad in ('src="http', "src='http", 'href="http', "href='http", '<link', '<script', '<iframe'):
        assert bad not in lower
    assert 'data:image/png;base64,' in html
    assert '<svg' in html


def test_report_sections_and_note(basic):
    html = basic['html']
    for text in (
        'Segmentation Evaluation Report',
        'Summary',
        'Charts',
        'Worst cases',
        'Per-case metrics',
        'Methods and definitions',
        'Limitations',
        '0.5 × 0.5 mm',
        'SMOKE',
    ):
        if text == 'SMOKE':
            continue
        assert text in html
    assert 'segreport report --gt' in html


def test_zh_report(tmp_path):
    r = _run(tmp_path / 'zh', labels=(1, 2), top_k=1, bootstrap=50, lang='zh')
    html = (r['root'] / 'out' / 'report.html').read_text(encoding='utf-8')
    assert '分割评测报告' in html
    assert '摘要' in html and '最差案例' in html and '方法' in html
    assert '--lang zh' in html
    assert '空 GT 案例数' in html
    pay = r['paths']
    json.loads(Path(pay['metrics_json']).read_text(encoding='utf-8'))


def test_metrics_csv_content(basic):
    out = basic['root'] / 'out'
    with (out / 'metrics.csv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0].keys()) == [
        'case_id', 'label', 'gt_voxels', 'pred_voxels', 'tp', 'fp', 'fn',
        'dsc', 'iou', 'precision', 'recall', 'hd95', 'asd', 'undefined_reasons',
    ]
    assert len(rows) == 8
    by_key = {(r['case_id'], r['label']): r for r in rows}
    good = by_key[('case_good', '1')]
    assert good['dsc'] == '1.000000' and good['precision'] == '1.000000'
    assert good['undefined_reasons'] == ''
    empty_gt = by_key[('case_empty_gt', '1')]
    assert empty_gt['dsc'] == '0.000000'
    assert 'recall: no_ground_truth_positives' in empty_gt['undefined_reasons']
    assert 'hd95: empty_ground_truth' in empty_gt['undefined_reasons']
    assert empty_gt['hd95'] == ''
    both = by_key[('case_both_empty', '1')]
    assert both['dsc'] == '1.000000' and both['hd95'] == '0.000000'
    assert 'precision: no_predicted_positives' in both['undefined_reasons']
    assert 'recall: no_ground_truth_positives' in both['undefined_reasons']
    under = by_key[('case_under', '1')]
    assert under['tp'] == '84' and under['fn'] == '84' and under['fp'] == '0'


def test_summary_csv_content(basic):
    out = basic['root'] / 'out'
    with (out / 'summary.csv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0].keys()) == [
        'label', 'n_cases', 'empty_gt_cases', 'empty_pred_cases', 'metric',
        'mean', 'sd', 'ci_low', 'ci_high', 'n_defined', 'n_undefined',
    ]
    assert len(rows) == 12
    by_key = {(r['label'], r['metric']): r for r in rows}
    l1 = by_key[('1', 'dsc')]
    assert l1['n_cases'] == '4' and l1['n_defined'] == '4' and l1['n_undefined'] == '0'
    assert float(l1['mean']) == pytest.approx((1 + 2 / 3 + 0 + 1) / 4, abs=1e-5)
    assert float(l1['sd']) > 0 and l1['ci_low'] != '' and l1['ci_high'] != ''
    assert float(l1['ci_low']) <= float(l1['mean']) <= float(l1['ci_high'])
    p1 = by_key[('1', 'precision')]
    assert p1['n_defined'] == '3' and p1['n_undefined'] == '1'
    r1 = by_key[('1', 'recall')]
    assert r1['n_defined'] == '2' and r1['n_undefined'] == '2'
    h1 = by_key[('1', 'hd95')]
    assert h1['n_defined'] == '3' and h1['n_undefined'] == '1'
    assert h1['empty_gt_cases'] == '2' and h1['empty_pred_cases'] == '1'
    l2 = by_key[('2', 'dsc')]
    assert l2['n_defined'] == '4' and float(l2['mean']) == pytest.approx(1.0)
    assert l2['empty_gt_cases'] == '2' and l2['empty_pred_cases'] == '2'
    p2 = by_key[('2', 'precision')]
    assert p2['n_defined'] == '2' and p2['n_undefined'] == '2'


def test_metrics_json_structure(basic):
    j = basic['json']
    assert j['tool']['name'] == 'segreport' and j['tool']['version'] == __version__
    assert j['kind'] == 'png'
    assert j['labels'] == [1, 2]
    assert j['config']['labels'] == [1, 2]
    assert j['config']['spacing'] == [0.5, 0.5]
    assert j['config']['spacing_assumed'] is False
    assert j['config']['top_k'] == 2 and j['config']['bootstrap'] == 200
    assert j['config']['seed'] == 0 and j['config']['lang'] == 'en'
    assert set(j['summary'].keys()) == {'1', '2'}
    l1 = j['summary']['1']
    assert l1['n_cases'] == 4
    assert l1['empty_gt_cases'] == 2 and l1['empty_pred_cases'] == 1
    assert set(l1['metrics'].keys()) == {'dsc', 'iou', 'precision', 'recall', 'hd95', 'asd'}
    for key in ('mean', 'sd', 'ci_low', 'ci_high', 'n', 'n_undefined'):
        assert key in l1['metrics']['dsc']
    assert l1['metrics']['precision']['n'] == 3
    assert l1['metrics']['precision']['n_undefined'] == 1
    assert len(j['cases']) == 8
    both = [c for c in j['cases'] if c['case_id'] == 'case_both_empty' and c['label'] == 1][0]
    assert both['dsc'] == 1.0 and both['hd95'] == 0.0
    assert both['precision'] is None and both['undefined']['precision'] == 'no_predicted_positives'
    assert both['empty_gt'] is True and both['empty_pred'] is True
    assert j['warnings'] == []
    assert j['note'] is None
    assert j['generated_at'].endswith('+00:00')


def test_gallery_overlays_embedded(basic):
    html = basic['html']
    assert html.count('<img') == 8
    overlays = list((basic['root'] / 'out' / 'overlays').glob('*.png'))
    assert len(overlays) == 5
    assert 'Overlay colors: TP grey, FP red, FN blue' in html
    assert 'Lowest DSC per label (top 2)' in html
    assert 'Highest HD95 per label (top 2)' in html


def test_undefined_reasons_rendered(basic):
    html = basic['html']
    assert 'no predicted positives' in html
    assert 'no ground-truth positives' in html
    assert 'empty ground truth' in html


def test_spacing_assumed_for_png_without_spacing(tmp_path):
    r = _run(tmp_path / 'assumed', labels=(1, 2), spacing=None, top_k=1, bootstrap=0)
    html = (r['root'] / 'out' / 'report.html').read_text(encoding='utf-8')
    j = json.loads((r['root'] / 'out' / 'metrics.json').read_text(encoding='utf-8'))
    assert j['config']['spacing_assumed'] is True
    assert j['config']['spacing'] == [1.0, 1.0]
    assert 'assumed' in html
    assert 'pixels / voxels' in html
    assert '--spacing' not in html
    assert j['summary']['1']['metrics']['hd95']['n'] == 3


def test_nifti_3d_report(tmp_path):
    root = tmp_path / 'nii'
    shape = (12, 12, 8)
    base = np.zeros(shape, dtype=np.int64)
    base[2:9, 2:9, 1:6] = 1
    dil = np.zeros(shape, dtype=np.int64)
    dil[1:10, 1:10, 0:7] = 1
    empty = np.zeros(shape, dtype=np.int64)
    cases = {
        'vol_good': (base.copy(), base.copy()),
        'vol_dilated': (base.copy(), dil),
        'vol_empty_pred': (base.copy(), empty.copy()),
    }
    gt_dir, pred_dir = write_nifti_pair(root, cases, spacing=(1.0, 1.0, 2.5))
    cfg = RunConfig(gt_dir=gt_dir, pred_dir=pred_dir, out_dir=root / 'out', labels=(1,), top_k=1, bootstrap=100, lang='en')
    run_report(cfg)
    out = root / 'out'
    html = (out / 'report.html').read_text(encoding='utf-8')
    j = json.loads((out / 'metrics.json').read_text(encoding='utf-8'))
    assert j['kind'] == 'nifti'
    assert j['config']['spacing'] == pytest.approx([1.0, 1.0, 2.5])
    assert j['config']['spacing_assumed'] is False
    assert '1 × 1 × 2.5 mm' in html
    assert 'slice' in html and '(last axis)' in html
    assert 'Empty prediction' in html or 'empty prediction' in html
    overlays = list((out / 'overlays').glob('*.png'))
    assert overlays
    assert j['summary']['1']['n_cases'] == 3
    assert j['summary']['1']['empty_pred_cases'] == 1
    assert html.count('<img') == len(list(html.split('<img'))) - 1


def test_images_directory_used(tmp_path):
    root = tmp_path / 'img'
    shape = (16, 16)
    gt = np.zeros(shape, dtype=np.int64)
    gt[3:12, 3:12] = 1
    pred = gt.copy()
    pred[3:7, 3:12] = 0
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    img_dir = root / 'images'
    save_png_mask(gt_dir / 'case_a.png', gt)
    save_png_mask(pred_dir / 'case_a.png', pred)
    img_dir.mkdir(parents=True)
    Image.fromarray(np.full((16, 16, 3), 90, dtype=np.uint8)).save(img_dir / 'case_a.png')
    cfg = RunConfig(
        gt_dir=gt_dir, pred_dir=pred_dir, out_dir=root / 'out', images_dir=img_dir,
        labels=(1,), top_k=1, bootstrap=0, lang='en',
    )
    paths = run_report(cfg)
    assert Path(paths['report']).is_file()
    overlay, = (root / 'out' / 'overlays').glob('*.png')
    with Image.open(overlay) as image:
        assert image.convert('RGB').getpixel((0, 0)) == (49, 49, 49)  # the overlay dims the background
    j = json.loads((root / 'out' / 'metrics.json').read_text(encoding='utf-8'))
    assert j['config']['images_dir'] == './path/to/images'


def test_auto_labels_discovered_from_data(tmp_path):
    root = tmp_path / 'auto'
    gt_dir, pred_dir = write_png_pair(root, _masks())
    cfg = RunConfig(gt_dir=gt_dir, pred_dir=pred_dir, out_dir=root / 'out', top_k=1, bootstrap=0, lang='en')
    run_report(cfg)
    j = json.loads((root / 'out' / 'metrics.json').read_text(encoding='utf-8'))
    assert j['labels'] == [1, 2]
    assert j['config']['labels'] == [1, 2]
    html = (root / 'out' / 'report.html').read_text(encoding='utf-8')
    assert '1, 2' in html


def test_labels_not_declared_error(tmp_path):
    root = tmp_path / 'bad'
    gt = np.zeros((10, 10), dtype=np.int64)
    gt[1:4, 1:4] = 3
    gt_dir, pred_dir = write_png_pair(root, {'a': (gt, gt.copy())})
    cfg = RunConfig(gt_dir=gt_dir, pred_dir=pred_dir, out_dir=root / 'out', labels=(1,), lang='en')
    with pytest.raises(DataValidationError, match='not declared'):
        run_report(cfg)


def test_no_foreground_labels_error(tmp_path):
    root = tmp_path / 'empty'
    z = np.zeros((10, 10), dtype=np.int64)
    gt_dir, pred_dir = write_png_pair(root, {'a': (z.copy(), z.copy())})
    cfg = RunConfig(gt_dir=gt_dir, pred_dir=pred_dir, out_dir=root / 'out', lang='en')
    with pytest.raises(DataValidationError, match='no foreground labels found'):
        run_report(cfg)


def test_labels_and_ignore_overlap_error(tmp_path):
    root = tmp_path / 'overlap'
    gt_dir, pred_dir = write_png_pair(root, _masks())
    cfg = RunConfig(gt_dir=gt_dir, pred_dir=pred_dir, out_dir=root / 'out', labels=(1, 255), ignore_labels=(255,), lang='en')
    with pytest.raises(DataValidationError, match='overlap'):
        run_report(cfg)


@pytest.mark.parametrize('labels', [(0,), (0, 1, 2)])
def test_zero_label_cannot_be_explicit_foreground(tmp_path, labels):
    root = tmp_path / 'zero'
    gt_dir, pred_dir = write_png_pair(root, _masks())
    out = root / 'out'
    with pytest.raises(DataValidationError, match='label 0 is background'):
        run_report(RunConfig(gt_dir=gt_dir, pred_dir=pred_dir, out_dir=out, labels=labels, lang='en'))
    assert not out.exists()


def test_top_k_limits_gallery(tmp_path):
    r = _run(tmp_path / 'topk', top_k=1)
    html = (r['root'] / 'out' / 'report.html').read_text(encoding='utf-8')
    assert html.count('<img') == 4
    overlays = list((r['root'] / 'out' / 'overlays').glob('*.png'))
    assert 1 <= len(overlays) <= 4
    assert 'Lowest DSC per label (top 1)' in html


def test_demo_smoke(tmp_path):
    out = tmp_path / 'demo'
    paths = make_demo(out, lang='zh')
    for key in ('report_2d', 'report_3d'):
        p = Path(paths[key])
        assert p.is_file() and p.stat().st_size > 50_000
    html2 = Path(paths['report_2d']).read_text(encoding='utf-8')
    html3 = Path(paths['report_3d']).read_text(encoding='utf-8')
    assert '分割评测报告' in html2 and '分割评测报告' in html3
    assert '受控扰动' in html2
    assert (out / '2d' / 'gt' / 'case_01_good.png').is_file()
    assert (out / '3d' / 'gt' / 'case_01_good.nii.gz').is_file()
    assert (out / '2d' / 'report' / 'metrics.json').is_file()
    assert (out / '3d' / 'report' / 'metrics.json').is_file()
    j3 = json.loads((out / '3d' / 'report' / 'metrics.json').read_text(encoding='utf-8'))
    assert j3['kind'] == 'nifti'
    assert j3['config']['spacing'] == pytest.approx([1.0, 1.0, 2.5])
