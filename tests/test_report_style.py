from __future__ import annotations

import numpy as np
import pytest

from segreport.config import RunConfig
from segreport.io.png import save_png_mask
from segreport.pipeline import run_report
from segreport.report.demo import make_demo

from conftest import write_png_pair


FORBIDDEN = ('linear-gradient', 'box-shadow', 'border-radius', '<script', '<iframe', '<link', 'backdrop-filter')


def _report(tmp_path, lang: str) -> str:
    gt = np.zeros((24, 24), dtype=np.int64)
    gt[3:15, 4:18] = 1
    pred = gt.copy()
    pred[3:8, 4:18] = 0
    gt2 = np.zeros((24, 24), dtype=np.int64)
    gt2[6:16, 6:16] = 1
    cases = {'a': (gt.copy(), pred.copy()), 'b': (gt2.copy(), gt2.copy())}
    root = tmp_path / lang
    gt_dir, pred_dir = write_png_pair(root, cases)
    cfg = RunConfig(gt_dir=gt_dir, pred_dir=pred_dir, out_dir=root / 'out', labels=(1,), top_k=2, bootstrap=50, lang=lang)
    run_report(cfg)
    return (root / 'out' / 'report.html').read_text(encoding='utf-8')


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_report_has_no_ai_landing_page_styles(tmp_path, lang):
    html = _report(tmp_path, lang)
    lower = html.lower()
    for token in FORBIDDEN:
        assert token not in lower, token
    assert '@media print' in html
    assert '@page' in html
    assert 'prefers-color-scheme' not in lower


def test_report_uses_figure_numbering(tmp_path):
    en = _report(tmp_path, 'en')
    assert 'Figure 1.' in en and 'Figure 2.' in en
    assert '<svg' in en


def test_zh_report_uses_chinese_figure_numbering(tmp_path):
    zh = _report(tmp_path, 'zh')
    assert '图 1.' in zh and '图 2.' in zh
    assert '技术报告' in zh


def test_report_has_section_numbers_and_print_sheet(tmp_path):
    html = _report(tmp_path, 'en')
    for n in range(1, 6):
        assert f'<span class="secno">{n}</span>' in html
    assert '@page { size: A4' in html


def test_report_keeps_methods_and_reproduce_block(tmp_path):
    html = _report(tmp_path, 'en')
    assert '<pre><code>segreport report' in html
    assert '<ol>' in html
    assert 'Technical report' in html


def test_demo_reports_are_paper_style(tmp_path):
    paths = make_demo(tmp_path / 'demo', lang='zh')
    html = open(paths['report_2d'], encoding='utf-8').read().lower()
    for token in FORBIDDEN:
        assert token not in html, token
