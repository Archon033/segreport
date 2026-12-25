from __future__ import annotations

import numpy as np
import pytest

from segreport import __version__
from segreport.cli import main
from segreport.io.png import save_png_mask

from conftest import write_png_pair


def _dataset(root):
    gt = np.zeros((16, 16), dtype=np.int64)
    gt[2:10, 2:10] = 1
    pred = gt.copy()
    pred[2:6, 2:10] = 0
    cases = {f'case_{i:02d}': (gt.copy(), pred.copy()) for i in range(2)}
    return write_png_pair(root, cases)


def _args(root, gt_dir, pred_dir, out_dir, extra=()):
    return [
        'report', '--gt', str(gt_dir), '--pred', str(pred_dir), '--out', str(out_dir),
        '--top-k', '1', '--bootstrap', '0', *extra,
    ]


def test_version_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(['--version'])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert f'segreport {__version__}' in out


def test_no_args_is_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    assert 'usage' in capsys.readouterr().err.lower()


def test_report_requires_paths(capsys):
    with pytest.raises(SystemExit) as exc:
        main(['report'])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert '--gt' in err or 'required' in err


def test_invalid_labels_is_usage_error(capsys, tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(_args(tmp_path, 'gt', 'pred', 'out', ('--labels', 'one,two')))
    assert exc.value.code == 2
    assert '--labels' in capsys.readouterr().err


def test_invalid_spacing_is_usage_error(capsys, tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(_args(tmp_path, 'gt', 'pred', 'out', ('--spacing', '1,2,3')))
    assert exc.value.code == 2
    assert '--spacing' in capsys.readouterr().err


def test_unknown_command_is_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        main(['frobnicate'])
    assert exc.value.code == 2


def test_report_success_returns_zero(capsys, tmp_path):
    root = tmp_path / 'ok'
    gt_dir, pred_dir = _dataset(root)
    rc = main(_args(root, gt_dir, pred_dir, root / 'out', ('--lang', 'en')))
    assert rc == 0
    out = capsys.readouterr().out
    assert 'report:' in out and 'metrics:' in out and 'summary:' in out and 'json:' in out
    assert (root / 'out' / 'report.html').is_file()
    assert (root / 'out' / 'metrics.csv').is_file()
    assert (root / 'out' / 'summary.csv').is_file()
    assert (root / 'out' / 'metrics.json').is_file()


def test_report_missing_input_returns_one(capsys, tmp_path):
    root = tmp_path / 'missing'
    rc = main(_args(root, root / 'no_gt', root / 'no_pred', root / 'out'))
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith('error:')
    assert 'does not exist' in err
    assert not (root / 'out' / 'report.html').exists()


@pytest.mark.parametrize('command', ['report', 'compare'])
def test_zero_label_is_a_data_error_with_no_output(capsys, tmp_path, command):
    root = tmp_path / command
    gt_dir, pred_dir = _dataset(root)
    out = root / 'out'
    if command == 'report':
        args = _args(root, gt_dir, pred_dir, out, ('--labels', '0,1'))
    else:
        args = ['compare', '--gt', str(gt_dir), '--pred-a', str(pred_dir), '--pred-b', str(pred_dir), '--out', str(out), '--labels', '0,1']
    rc = main(args)
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith('error:') and 'label 0 is background' in err and '--labels' in err
    assert not out.exists()


def test_report_shape_mismatch_returns_one(capsys, tmp_path):
    root = tmp_path / 'shape'
    gt_dir = root / 'gt'
    pred_dir = root / 'pred'
    save_png_mask(gt_dir / 'a.png', np.zeros((12, 12), dtype=np.int64))
    save_png_mask(pred_dir / 'a.png', np.zeros((10, 10), dtype=np.int64))
    rc = main(_args(root, gt_dir, pred_dir, root / 'out'))
    assert rc == 1
    err = capsys.readouterr().err
    assert 'shape' in err


def test_demo_returns_zero(capsys, tmp_path):
    out = tmp_path / 'demo'
    rc = main(['demo', '--out', str(out), '--lang', 'en'])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert 'report_2d:' in stdout and 'report_3d:' in stdout
    assert (out / 'report_2d.html').is_file()
    assert (out / 'report_3d.html').is_file()
