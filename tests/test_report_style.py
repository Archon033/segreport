from __future__ import annotations

import re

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
def test_report_avoids_landing_page_styles(tmp_path, lang):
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
    for n in range(1, 7):
        assert f'<span class="secno">{n}</span>' in html
    assert '<span class="secno">7</span>' not in html
    assert '@page { size: A4' in html


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_report_has_six_ordered_sections_with_limitations_last(tmp_path, lang):
    html = _report(tmp_path, lang)
    positions = [html.index(f'<span class="secno">{n}</span>') for n in range(1, 7)]
    assert positions == sorted(positions)
    assert '<section id="limitations">' in html
    methods = html.split('<section id="methods">', 1)[1].split('</section>', 1)[0]
    assert 'segreport report' in methods
    assert 'class="secno">6</span>' not in methods
    limitations = html.split('<section id="limitations">', 1)[1].split('</section>', 1)[0]
    assert '<ol>' in limitations and '<li>' in limitations
    assert 'segreport report' not in limitations


def test_inline_svg_ids_are_unique_and_named(tmp_path):
    html = _report(tmp_path, 'en')
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) > 20
    assert len(ids) == len(set(ids))
    svg_tags = re.findall(r'<svg\b[^>]*>', html)
    assert len(svg_tags) >= 3
    for tag in svg_tags:
        assert 'role="img"' in tag
        assert 'aria-label="' in tag
    assert 'aria-label="DSC distribution per label"' in html
    assert 'aria-label="DSC vs ground-truth foreground size"' in html


def test_table_scroll_regions_and_print_rules(tmp_path):
    html = _report(tmp_path, 'en')
    assert 'role="region" tabindex="0" aria-label="Label 1 · Summary"' in html
    assert 'role="region" tabindex="0" aria-label="Per-case metrics"' in html
    assert '.table-wrap:focus-visible' in html
    assert 'thead { display: table-header-group; }' in html
    assert 'tr { break-inside: avoid; }' in html
    assert 'figure, pre, .note, .warnings, tr { break-inside: avoid; }' in html
    assert '.table-wrap { overflow: visible; }' in html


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
