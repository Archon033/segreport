from __future__ import annotations

import csv
import json

import numpy as np
import pytest

from segreport.analysis import CaseLabelResult
from segreport.cli import main
from segreport.compare import (
    PairRow,
    build_compare_bundle,
    paired_metric_summary,
    run_compare,
    select_degradations,
)
from segreport.config import CompareConfig
from segreport.errors import DataValidationError, SegreportError
from segreport.io.nifti import save_nifti_mask
from segreport.io.png import save_png_mask
from segreport.report.demo import make_demo


def _res(case_id: str, label: int, **vals) -> CaseLabelResult:
    fields = dict(
        gt_voxels=10, pred_voxels=10, tp=5, fp=0, fn=0,
        dsc=None, iou=None, precision=None, recall=None, hd95=None, asd=None,
        undefined={}, empty_gt=False, empty_pred=False,
    )
    fields.update(vals)
    return CaseLabelResult(case_id=case_id, label=label, **fields)


def _png_triplet(root, cases):
    root.mkdir(parents=True, exist_ok=True)
    gt_dir, a_dir, b_dir = root / 'gt', root / 'pred_a', root / 'pred_b'
    for case_id, (gt, a, b) in cases.items():
        save_png_mask(gt_dir / f'{case_id}.png', gt)
        save_png_mask(a_dir / f'{case_id}.png', a)
        save_png_mask(b_dir / f'{case_id}.png', b)
    return gt_dir, a_dir, b_dir


def _nifti_triplet(root, cases, spacing=(1.0, 1.0, 2.5), b_spacing=None):
    root.mkdir(parents=True, exist_ok=True)
    gt_dir, a_dir, b_dir = root / 'gt', root / 'pred_a', root / 'pred_b'
    for case_id, (gt, a, b) in cases.items():
        save_nifti_mask(gt_dir / f'{case_id}.nii.gz', gt, spacing)
        save_nifti_mask(a_dir / f'{case_id}.nii.gz', a, spacing)
        save_nifti_mask(b_dir / f'{case_id}.nii.gz', b, spacing if b_spacing is None else b_spacing)
    return gt_dir, a_dir, b_dir


def _dsc_rows():
    return [
        PairRow('c1', 1, _res('c1', 1, dsc=0.5), _res('c1', 1, dsc=0.75)),
        PairRow('c2', 1, _res('c2', 1, dsc=0.8), _res('c2', 1, dsc=0.6)),
        PairRow('c3', 1, _res('c3', 1, dsc=0.7), _res('c3', 1, dsc=0.7)),
        PairRow('c4', 1, _res('c4', 1, dsc=0.9), _res('c4', 1)),
        PairRow('c5', 1, _res('c5', 1), _res('c5', 1, dsc=0.4)),
        PairRow('c6', 1, _res('c6', 1), _res('c6', 1)),
    ]


def test_paired_dsc_hand_computed_with_undefined_counts():
    s = paired_metric_summary(_dsc_rows(), 'dsc', bootstrap=0, seed=0)
    assert s.n_pairs == 3 and s.n_total == 6
    assert s.mean_a == pytest.approx((0.5 + 0.8 + 0.7) / 3)
    assert s.mean_b == pytest.approx((0.75 + 0.6 + 0.7) / 3)
    assert s.mean_delta == pytest.approx((0.25 - 0.20 + 0.0) / 3)
    assert (s.b_better, s.a_better, s.ties) == (1, 1, 1)
    assert (s.n_only_a, s.n_only_b, s.n_both_undefined) == (1, 1, 1)
    assert s.ci_low is None and s.ci_high is None


def test_paired_distance_metric_reverses_win_direction():
    rows = [
        PairRow('c1', 1, _res('c1', 1, hd95=2.0), _res('c1', 1, hd95=1.5)),
        PairRow('c2', 1, _res('c2', 1, hd95=1.0), _res('c2', 1, hd95=2.0)),
        PairRow('c3', 1, _res('c3', 1, hd95=1.0), _res('c3', 1, hd95=1.0)),
        PairRow('c4', 1, _res('c4', 1, hd95=3.0), _res('c4', 1)),
        PairRow('c5', 1, _res('c5', 1), _res('c5', 1, hd95=2.0)),
        PairRow('c6', 1, _res('c6', 1), _res('c6', 1)),
    ]
    s = paired_metric_summary(rows, 'hd95', bootstrap=0, seed=0)
    assert s.n_pairs == 3
    assert s.mean_a == pytest.approx((2.0 + 1.0 + 1.0) / 3)
    assert s.mean_b == pytest.approx((1.5 + 2.0 + 1.0) / 3)
    assert s.mean_delta == pytest.approx((-0.5 + 1.0 + 0.0) / 3)
    # lower HD95 is better: -0.5 is a win for B, +1.0 a win for A, 0 is a tie
    assert (s.b_better, s.a_better, s.ties) == (1, 1, 1)
    assert (s.n_only_a, s.n_only_b, s.n_both_undefined) == (1, 1, 1)


def test_paired_bootstrap_is_deterministic_and_optional():
    first = paired_metric_summary(_dsc_rows(), 'dsc', bootstrap=200, seed=7)
    second = paired_metric_summary(_dsc_rows(), 'dsc', bootstrap=200, seed=7)
    assert first.ci_low is not None and first.ci_high is not None
    assert (first.ci_low, first.ci_high) == (second.ci_low, second.ci_high)
    assert first.ci_low <= first.ci_high
    assert first.mean_delta == second.mean_delta
    off = paired_metric_summary(_dsc_rows(), 'dsc', bootstrap=0, seed=7)
    assert off.mean_delta == pytest.approx(first.mean_delta)
    assert off.ci_low is None and off.ci_high is None


def test_single_pair_and_all_undefined_have_no_interval():
    rows = [PairRow('c1', 1, _res('c1', 1, dsc=0.5), _res('c1', 1, dsc=0.75))]
    one = paired_metric_summary(rows, 'dsc', bootstrap=1000, seed=0)
    assert one.n_pairs == 1
    assert one.mean_delta == pytest.approx(0.25)
    assert one.b_better == 1 and one.a_better == 0 and one.ties == 0
    assert one.ci_low is None and one.ci_high is None
    none = paired_metric_summary(rows, 'hd95', bootstrap=1000, seed=0)
    assert none.n_pairs == 0
    assert none.mean_a is None and none.mean_b is None and none.mean_delta is None
    assert none.ci_low is None and none.ci_high is None
    assert (none.b_better, none.a_better, none.ties) == (0, 0, 0)
    assert none.n_both_undefined == 1 and none.n_total == 1


def test_degradation_ranking_excludes_undefined_and_breaks_ties_by_case_id():
    rows = [
        PairRow('c1', 1, _res('c1', 1, dsc=0.8, hd95=1.0), _res('c1', 1, dsc=0.6, hd95=1.5)),
        PairRow('c2', 1, _res('c2', 1, dsc=0.5, hd95=2.0), _res('c2', 1, dsc=0.7, hd95=2.5)),
        PairRow('c3', 1, _res('c3', 1, dsc=0.7, hd95=1.0), _res('c3', 1, dsc=0.7, hd95=1.0)),
        PairRow('c4', 1, _res('c4', 1, dsc=0.6), _res('c4', 1, hd95=3.0)),
        PairRow('c5', 1, _res('c5', 1, dsc=0.8, hd95=1.0), _res('c5', 1, dsc=0.6, hd95=3.0)),
        PairRow('c1', 2, _res('c1', 2, dsc=0.9, hd95=0.5), _res('c1', 2, dsc=0.9, hd95=0.5)),
    ]
    worst = select_degradations(rows, [1, 2], top_k=2)
    assert [(e.label, e.case_id) for e in worst['by_dsc']] == [(1, 'c1'), (1, 'c5'), (2, 'c1')]
    assert [e.value for e in worst['by_dsc']] == pytest.approx([-0.2, -0.2, 0.0])
    # highest HD95 increase first: c5 (+2.0), then c1 (+0.5) beats c2 (+0.5) on case id
    assert [(e.label, e.case_id) for e in worst['by_hd95']] == [(1, 'c5'), (1, 'c1'), (2, 'c1')]
    assert [e.value for e in worst['by_hd95']] == pytest.approx([2.0, 0.5, 0.0])
    assert all(e.case_id != 'c4' for e in worst['by_dsc'] + worst['by_hd95'])


def _basic_cases():
    gt = np.zeros((24, 24), dtype=np.int64)
    gt[4:16, 4:18] = 1
    gt[2:5, 20:23] = 2
    empty = np.zeros((24, 24), dtype=np.int64)
    good = gt.copy()
    under = gt.copy()
    under[4:10, 4:18] = 0
    fp = np.zeros((24, 24), dtype=np.int64)
    fp[12:20, 12:20] = 1
    return {
        'case_good': (gt.copy(), good.copy(), good.copy()),
        'case_under': (gt.copy(), under.copy(), good.copy()),
        'case_empty_gt': (empty.copy(), fp.copy(), empty.copy()),
        'case_both_empty': (empty.copy(), empty.copy(), empty.copy()),
    }


def _compare(root, gt_dir, a_dir, b_dir, **overrides):
    params = dict(
        gt_dir=gt_dir, pred_a_dir=a_dir, pred_b_dir=b_dir, out_dir=root / 'out',
        labels=(1, 2), spacing=(0.5, 0.5), top_k=1, bootstrap=100, seed=0, lang='en',
    )
    params.update(overrides)
    return run_compare(CompareConfig(**params))


@pytest.fixture(scope='module')
def basic(tmp_path_factory):
    root = tmp_path_factory.mktemp('compare_basic')
    gt_dir, a_dir, b_dir = _png_triplet(root / 'data', _basic_cases())
    paths = _compare(root, gt_dir, a_dir, b_dir)
    out = root / 'out'
    return {
        'root': root, 'paths': paths, 'out': out,
        'html': (out / 'compare.html').read_text(encoding='utf-8'),
        'json': json.loads((out / 'compare.json').read_text(encoding='utf-8')),
    }


def test_compare_writes_html_csv_json_and_overlays(basic):
    out = basic['out']
    for name in ('compare.html', 'compare.csv', 'compare.json'):
        p = out / name
        assert p.is_file() and p.stat().st_size > 0
    overlays = sorted((out / 'overlays').glob('*.png'))
    assert overlays
    assert all(p.stat().st_size > 0 for p in overlays)
    assert {p.name.rsplit('_', 1)[-1] for p in overlays} == {'A.png', 'B.png'}


def test_compare_html_is_self_contained_and_paper_styled(basic):
    html = basic['html']
    lower = html.lower()
    assert 'Model Comparison Report' in html
    assert 'Degradation cases (A and B side by side)' in html
    assert 'Paired per-case metrics' in html
    assert 'Methods and definitions' in html and 'Limitations' in html
    assert 'DSC A' in html and 'DSC B' in html and 'HD95 (mm) A' in html and 'HD95 (mm) B' in html
    assert 'data:image/png;base64,' in html
    assert html.count('<img') == 8
    for token in ('<script', '<link', '<iframe', 'src="http', 'href="http', 'linear-gradient', 'box-shadow', 'border-radius'):
        assert token not in lower, token
    assert '@media print' in html and '@page' in html
    assert 'baseline (A)' not in lower  # metadata uses the human label, not a raw key
    assert 'Baseline A' in html and 'Candidate B' in html
    assert '<dd>./path/to/pred_a</dd>' in html and '<dd>./path/to/pred_b</dd>' in html


def test_compare_csv_rows_and_hand_checked_values(basic):
    with (basic['out'] / 'compare.csv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2 * 6  # two labels x six metrics
    dsc = next(r for r in rows if r['label'] == '1' and r['metric'] == 'dsc')
    assert dsc['n_pairs'] == '4' and dsc['n_total'] == '4'
    assert float(dsc['mean_b']) == pytest.approx(1.0)
    # A: good=1.0, under=2*84/(168+84)=0.6667, empty-GT false positive=0.0, both empty=1.0
    assert float(dsc['mean_a']) == pytest.approx((1.0 + 0.6666666666666666 + 0.0 + 1.0) / 4)
    assert float(dsc['mean_delta']) == pytest.approx(1.0 - float(dsc['mean_a']))
    assert float(dsc['ci_low']) == 0.0 and float(dsc['ci_high']) == pytest.approx(0.8333333333333333, abs=1e-5)
    assert (dsc['b_better'], dsc['a_better'], dsc['ties']) == ('2', '0', '2')
    hd = next(r for r in rows if r['label'] == '1' and r['metric'] == 'hd95')
    assert hd['n_pairs'] == '3' and hd['n_only_a'] == '0' and hd['n_only_b'] == '1'
    assert hd['ci_low'] != '' and float(hd['ci_low']) <= float(hd['ci_high'])
    prec = next(r for r in rows if r['label'] == '1' and r['metric'] == 'precision')
    assert (prec['n_pairs'], prec['n_only_a'], prec['n_only_b'], prec['n_both_undefined']) == ('2', '1', '0', '1')
    tied = next(r for r in rows if r['label'] == '2' and r['metric'] == 'dsc')
    assert (tied['n_pairs'], tied['b_better'], tied['a_better'], tied['ties']) == ('4', '0', '0', '4')
    assert float(tied['mean_delta']) == 0.0 and float(tied['ci_low']) == 0.0 and float(tied['ci_high']) == 0.0


def test_compare_json_structure_and_pair_deltas(basic):
    data = basic['json']
    assert data['tool']['name'] == 'segreport'
    assert data['labels'] == [1, 2] and data['kind'] == 'png'
    cfg = data['config']
    assert cfg['spacing'] == [0.5, 0.5] and cfg['spacing_assumed'] is False
    assert cfg['top_k'] == 1 and cfg['bootstrap'] == 100 and cfg['seed'] == 0
    assert cfg['pred_a_dir'].endswith('pred_a') and cfg['pred_b_dir'].endswith('pred_b')
    metrics = data['summary']['1']['metrics']
    assert metrics['dsc']['direction'] == 'higher_is_better'
    assert metrics['hd95']['direction'] == 'lower_is_better'
    assert metrics['dsc']['n_pairs'] == 4 and metrics['dsc']['b_better'] == 2 and metrics['dsc']['ties'] == 2
    assert metrics['hd95']['n_only_b'] == 1
    assert metrics['precision']['n_only_a'] == 1 and metrics['precision']['n_both_undefined'] == 1
    assert metrics['dsc']['ci_low'] is not None and metrics['dsc']['ci_low'] <= metrics['dsc']['ci_high']
    precision_label2 = data['summary']['2']['metrics']['precision']
    assert precision_label2['n_pairs'] == 2 and precision_label2['n_only_a'] == 0 and precision_label2['n_only_b'] == 0
    assert precision_label2['n_both_undefined'] == 2 and precision_label2['ties'] == 2
    assert precision_label2['mean_delta'] == 0.0
    assert len(data['pairs']) == 8
    p = next(r for r in data['pairs'] if r['case_id'] == 'case_under' and r['label'] == 1)
    assert p['delta']['dsc'] == pytest.approx(p['b']['dsc'] - p['a']['dsc'])
    assert p['delta']['dsc'] == pytest.approx(1.0 / 3.0)
    fp = next(r for r in data['pairs'] if r['case_id'] == 'case_empty_gt' and r['label'] == 1)
    assert fp['a']['hd95'] is None and fp['delta']['hd95'] is None
    assert 'hd95' in fp['a']['undefined'] and 'precision' in fp['b']['undefined']
    assert fp['b']['dsc'] == pytest.approx(1.0)
    gallery = data['degradation_gallery']
    # no case got worse for label 1 in this fixture, so the lowest delta is a tie at 0 (by case id)
    assert gallery['by_dsc'][0]['case_id'] == 'case_both_empty' and gallery['by_dsc'][0]['label'] == 1
    assert gallery['by_dsc'][0]['delta_dsc'] == 0.0
    assert len(gallery['by_dsc']) == 2 and len(gallery['by_hd95']) == 2
    assert all(e['case_id'] != 'case_under' for e in gallery['by_hd95'])  # -1.0 is an improvement, not a degradation


def test_compare_auto_labels_union_ignore_and_declared_labels_error(tmp_path):
    gt = np.zeros((16, 16), dtype=np.int64)
    gt[2:8, 2:8] = 1
    a = gt.copy()
    b = gt.copy()
    b[10:12, 10:12] = 2
    b[0, 0] = 255
    gt_dir, a_dir, b_dir = _png_triplet(tmp_path / 'data', {'case': (gt, a, b)})
    root = tmp_path / 'out'
    cfg = dict(gt_dir=gt_dir, pred_a_dir=a_dir, pred_b_dir=b_dir, out_dir=root / 'auto', top_k=1, bootstrap=20, seed=0, lang='en')
    bundle = build_compare_bundle(CompareConfig(ignore_labels=(255,), **cfg))
    assert bundle.labels == [1, 2]
    d2 = bundle.summaries[1].metrics['dsc']
    assert d2.n_pairs == 1 and d2.a_better == 1 and d2.b_better == 0
    assert d2.mean_delta == pytest.approx(-1.0)
    with pytest.raises(SegreportError) as exc:
        run_compare(CompareConfig(labels=(1,), ignore_labels=(255,), **cfg))
    assert 'not declared' in str(exc.value) and 'pred-b' in str(exc.value) and '[2]' in str(exc.value)


@pytest.mark.parametrize('labels', [(0,), (0, 1, 2)])
def test_compare_zero_label_cannot_be_explicit_foreground(tmp_path, labels):
    gt_dir, a_dir, b_dir = _png_triplet(tmp_path / 'data', _basic_cases())
    out = tmp_path / 'out'
    with pytest.raises(DataValidationError, match='label 0 is background'):
        _compare(tmp_path, gt_dir, a_dir, b_dir, out_dir=out, labels=labels)
    assert not out.exists()


def test_compare_rejects_missing_case_in_candidate(tmp_path):
    gt_dir, a_dir, b_dir = _png_triplet(tmp_path / 'data', _basic_cases())
    (b_dir / 'case_under.png').unlink()
    with pytest.raises(SegreportError) as exc:
        _compare(tmp_path, gt_dir, a_dir, b_dir)
    msg = str(exc.value)
    assert 'missing predictions' in msg and 'case_under' in msg
    assert not (tmp_path / 'out' / 'compare.html').exists()


def test_compare_rejects_mixed_modality(tmp_path):
    gt_dir, a_dir, _ = _png_triplet(tmp_path / 'data', _basic_cases())
    b_dir = tmp_path / 'data' / 'pred_b_nifti'
    empty = np.zeros((8, 8, 4), dtype=np.int64)
    for case_id in _basic_cases():
        save_nifti_mask(b_dir / f'{case_id}.nii.gz', empty, (1.0, 1.0, 2.5))
    with pytest.raises(SegreportError) as exc:
        _compare(tmp_path, gt_dir, a_dir, b_dir)
    assert 'png' in str(exc.value) and 'nifti' in str(exc.value)


def test_compare_rejects_shape_mismatch_in_candidate(tmp_path):
    cases = {'case_under': (np.zeros((24, 24), dtype=np.int64), np.zeros((24, 24), dtype=np.int64), np.zeros((20, 20), dtype=np.int64))}
    gt_dir, a_dir, b_dir = _png_triplet(tmp_path / 'data', cases)
    with pytest.raises(DataValidationError) as exc:
        _compare(tmp_path, gt_dir, a_dir, b_dir)
    assert 'shape' in str(exc.value) and 'case_under' in str(exc.value)


def test_compare_rejects_spacing_mismatch_in_candidate(tmp_path):
    gt = np.zeros((8, 8, 6), dtype=np.int64)
    gt[2:6, 2:6, 2:4] = 1
    gt_dir, a_dir, b_dir = _nifti_triplet(tmp_path / 'data', {'vol': (gt, gt.copy(), gt.copy())}, b_spacing=(1.0, 1.0, 3.0))
    with pytest.raises(DataValidationError) as exc:
        _compare(tmp_path, gt_dir, a_dir, b_dir, spacing=None)
    assert 'spacing' in str(exc.value) and 'vol' in str(exc.value)


def test_compare_images_flag_is_rejected_for_3d(tmp_path):
    gt = np.zeros((8, 8, 6), dtype=np.int64)
    gt[2:6, 2:6, 2:4] = 1
    gt_dir, a_dir, b_dir = _nifti_triplet(tmp_path / 'data', {'vol': (gt, gt.copy(), gt.copy())})
    with pytest.raises(SegreportError) as exc:
        _compare(tmp_path, gt_dir, a_dir, b_dir, labels=(1,), spacing=None, images_dir=tmp_path / 'images')
    assert '--images' in str(exc.value)


def test_compare_3d_overlays_show_each_sides_worst_slice(tmp_path):
    gt = np.zeros((8, 8, 6), dtype=np.int64)
    gt[2:6, 2:6, 2:4] = 1
    a = gt.copy()
    a[1:2, 2:6, 4:5] = 1  # one error cluster on slice index 4 -> displayed as 5/6
    b = gt.copy()
    b[2:6, 2:6, 0:1] = 1  # error cluster on slice index 0 -> displayed as 1/6
    gt_dir, a_dir, b_dir = _nifti_triplet(tmp_path / 'data', {'vol': (gt, a, b)})
    paths = _compare(tmp_path, gt_dir, a_dir, b_dir, labels=(1,), spacing=None, bootstrap=0)
    html = paths['compare_html'].read_text(encoding='utf-8')
    assert 'A: slice 5/6 (last axis)' in html
    assert 'B: slice 1/6 (last axis)' in html
    assert html.count('<img') == 4  # top-1 DSC and top-1 HD95 entries, each with A and B
    assert len(list(paths['overlays_dir'].glob('*.png'))) == 2
    assert 'HD95 (mm)' in html
    data = json.loads(paths['compare_json'].read_text(encoding='utf-8'))
    assert data['kind'] == 'nifti' and data['config']['spacing_assumed'] is False
    assert data['config']['spacing'] == [1.0, 1.0, 2.5]


def test_compare_cli_success_and_errors(tmp_path, capsys):
    gt_dir, a_dir, b_dir = _png_triplet(tmp_path / 'data', _basic_cases())
    out = tmp_path / 'out'
    base = ['compare', '--gt', str(gt_dir), '--pred-a', str(a_dir), '--pred-b', str(b_dir), '--out', str(out), '--top-k', '1', '--bootstrap', '0']
    rc = main(base + ['--lang', 'zh'])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert 'compare:' in stdout and 'csv:' in stdout and 'json:' in stdout
    assert (out / 'compare.html').is_file() and (out / 'compare.csv').is_file() and (out / 'compare.json').is_file()
    html = (out / 'compare.html').read_text(encoding='utf-8')
    assert '分割结果对比报告' in html and '退化案例（A/B 并排）' in html and 'ΔDSC 最低（前 1）' in html

    rc = main(['compare', '--gt', str(tmp_path / 'no_gt'), '--pred-a', str(a_dir), '--pred-b', str(b_dir), '--out', str(tmp_path / 'out2')])
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith('error:') and 'does not exist' in err

    (b_dir / 'case_good.png').unlink()
    rc = main(base)
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith('error:') and 'missing predictions' in err

    with pytest.raises(SystemExit) as exc:
        main(['compare', '--gt', str(gt_dir), '--pred-a', str(a_dir), '--out', str(out)])
    assert exc.value.code == 2

    with pytest.raises(SystemExit) as exc:
        main(base + ['--labels', 'one,two'])
    assert exc.value.code == 2
    assert '--labels' in capsys.readouterr().err


def test_demo_includes_controlled_2d_comparison(tmp_path):
    paths = make_demo(tmp_path / 'demo', lang='zh')
    assert 'report_compare' in paths
    report_compare = paths['report_compare']
    assert report_compare.is_file() and report_compare.name == 'report_compare.html'
    cmp_dir = paths['data_2d'] / 'compare'
    assert (cmp_dir / 'compare.csv').is_file() and (cmp_dir / 'compare.json').is_file()
    data = json.loads((cmp_dir / 'compare.json').read_text(encoding='utf-8'))
    assert data['labels'] == [1, 2] and len(data['pairs']) == 12
    d1 = data['summary']['1']['metrics']['dsc']
    assert d1['n_pairs'] == 6 and d1['mean_delta'] > 0
    p = next(r for r in data['pairs'] if r['case_id'] == 'case_04_shifted' and r['label'] == 1)
    assert p['delta']['dsc'] < 0 and p['delta']['hd95'] > 0  # deliberate regression
    p2 = next(r for r in data['pairs'] if r['case_id'] == 'case_02_missing_part' and r['label'] == 1)
    assert p2['delta']['dsc'] > 0 and p2['delta']['hd95'] > 0  # overlap improves, boundary outlier does not
    html = report_compare.read_text(encoding='utf-8')
    lower = html.lower()
    for token in ('<script', '<link', '<iframe', 'src="http', 'href="http', 'linear-gradient', 'box-shadow'):
        assert token not in lower, token
    assert '分割结果对比报告' in html and '受控扰动' in html and 'data:image/png;base64,' in html
    assert html.count('<img') == 24
    assert '(last axis)' not in html  # 2D demo has no 3D slice notes


def test_compare_summary_has_grouped_headers_and_scroll_regions(basic):
    html = basic['html']
    for label in ('Means', 'Paired difference Δ (B − A)', 'Better cases', 'Not paired', 'Baseline A', 'Candidate B'):
        assert f'>{label}</th>' in html
    assert html.count('scope="colgroup"') == 8
    assert html.count('rowspan="2" scope="col"') == 4
    assert html.count('class="group group-start"') == 8
    assert 'tr class="subheads"' in html
    assert 'role="region" tabindex="0" aria-label="Label 1 · Summary"' in html
    assert 'role="region" tabindex="0" aria-label="Paired per-case metrics"' in html
    assert 'position: sticky; left: 0; background: var(--paper);' in html
    assert '@media screen and (max-width: 900px)' in html
    assert 'position: static;' in html
    assert 'thead { display: table-header-group; }' in html
    # Group boundaries sit before columns 3, 5, 7 and 10 in every metric row.
    first_row = html.split('<tbody>', 1)[1].split('</tr>', 1)[0]
    assert first_row.count('class="group-start"') == 4
    assert '<td class="group-start">' in first_row
    assert 'class="delta-line"' in html


def test_compare_grouped_headers_in_chinese(tmp_path):
    gt_dir, a_dir, b_dir = _png_triplet(tmp_path / 'data', _basic_cases())
    paths = _compare(tmp_path, gt_dir, a_dir, b_dir, bootstrap=0, lang='zh')
    html = paths['compare_html'].read_text(encoding='utf-8')
    for label in ('均值', '配对差 Δ（B − A）', '更优案例数', '未配对', '基线 A', '候选 B'):
        assert f'>{label}</th>' in html
    assert 'aria-label="标签 1 · 摘要"' in html
    assert 'aria-label="逐例配对指标"' in html
    assert html.count('scope="colgroup"') == 8
    assert 'ΔDSC' in html and '(last axis)' not in html
