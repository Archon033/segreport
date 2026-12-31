from __future__ import annotations

import builtins
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

from segreport import __version__
from segreport.cli import main
from segreport.compare import run_compare
from segreport.config import CompareConfig, RunConfig
from segreport.errors import ExportError
from segreport.io.png import save_png_mask
from segreport.metrics import METRIC_KEYS
from segreport.pipeline import run_report
from segreport.report import i18n
from segreport.report.export import (
    ensure_export_ready,
    normalize_export_formats,
    parse_export_option,
)

DASH = '\u2013'
METRIC_ORDER = ['DSC', 'IoU', 'Precision', 'Recall', 'HD95', 'ASD']
CJK_FONT_CANDIDATES = [
    r'C:/Windows/Fonts/Deng.ttf',
    '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf',
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf',
]


# --------------------------------------------------------------------------- helpers


def _fmt(value):
    return DASH if value is None else f'{float(value):.4f}'


def _fmt_signed(value):
    if value is None:
        return DASH
    value = float(value)
    if value == 0.0:
        return f'{0.0:.4f}'
    return f'{value:+.4f}'


def _norm(text) -> str:
    return ' '.join(str(text).split())


def _dataset(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    gt1 = np.zeros((32, 32), dtype=np.int64)
    gt1[4:28, 4:28] = 1
    a1 = np.zeros_like(gt1)
    a1[4:28, 4:17] = 1  # under-segmented yet fairly accurate
    b1 = np.zeros_like(gt1)
    b1[9:28, 11:28] = 1  # shifted: worse overlap than A

    gt2 = np.zeros((32, 32), dtype=np.int64)
    gt2[6:26, 6:26] = 1
    a2 = np.zeros_like(gt2)
    a2[5:27, 5:27] = 1  # slightly over-segmented
    b2 = np.zeros_like(gt2)
    b2[11:21, 11:21] = 1  # much smaller: a degradation

    gt3 = np.zeros((32, 32), dtype=np.int64)
    gt3[8:24, 8:24] = 1
    a3 = gt3.copy()
    b3 = np.zeros_like(gt3)  # empty candidate: undefined precision and distances for B

    cases_a = {'case_alpha': (gt1, a1), 'case_beta': (gt2, a2), 'case_gamma': (gt3, a3)}
    cases_b = {'case_alpha': (gt1, b1), 'case_beta': (gt2, b2), 'case_gamma': (gt3, b3)}
    for sub, cases in (('gt', cases_a), ('pred_a', cases_a), ('pred_b', cases_b)):
        if sub == 'gt':
            for case_id, (gt, _) in cases.items():
                save_png_mask(root / sub / f'{case_id}.png', gt)
        elif sub == 'pred_a':
            for case_id, (_, pred) in cases.items():
                save_png_mask(root / sub / f'{case_id}.png', pred)
        else:
            for case_id, (_, pred) in cases.items():
                save_png_mask(root / sub / f'{case_id}.png', pred)
    return root / 'gt', root / 'pred_a', root / 'pred_b'


@pytest.fixture(scope='module')
def dataset(tmp_path_factory):
    base = tmp_path_factory.mktemp('native_export_data')
    return _dataset(base)


@pytest.fixture(scope='module')
def exported(tmp_path_factory, dataset):
    gt, pred_a, pred_b = dataset
    base = tmp_path_factory.mktemp('native_export_out')
    builds = [
        ('report_en', 'report', 'en', 'docx,pdf'),
        ('report_zh', 'report', 'zh', 'PDF,docx'),
        ('compare_en', 'compare', 'en', 'docx,pdf'),
        ('compare_zh', 'compare', 'zh', 'pdf, DOCX, pdf'),
    ]
    result = {}
    for name, kind, lang, export_arg in builds:
        out = base / name
        if kind == 'report':
            argv = ['report', '--gt', str(gt), '--pred', str(pred_a)]
        else:
            argv = ['compare', '--gt', str(gt), '--pred-a', str(pred_a), '--pred-b', str(pred_b)]
        argv += [
            '--out', str(out), '--labels', '1', '--top-k', '2', '--bootstrap', '100',
            '--seed', '0', '--lang', lang, '--export', export_arg,
        ]
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = main(argv)
        assert rc == 0, stderr.getvalue()
        result[name] = {
            'out': out, 'kind': kind, 'lang': lang, 'rc': rc,
            'stdout': stdout.getvalue(), 'stderr': stderr.getvalue(),
        }
    return result


def _load_docx(path: Path):
    from docx import Document

    return Document(str(path))


def _find_table(doc, headers):
    want = [_norm(h) for h in headers]
    for table in doc.tables:
        if not table.rows:
            continue
        got = [_norm(cell.text) for cell in table.rows[0].cells]
        if got == want:
            return table
    return None


def _table_rows(table):
    return [[_norm(cell.text) for cell in row.cells] for row in table.rows]


def _docx_text(doc) -> str:
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return '\n'.join(parts)


def _h1_texts(doc):
    return [_norm(p.text) for p in doc.paragraphs if p.style is not None and p.style.name == 'Heading 1']


def _h2_texts(doc):
    return [_norm(p.text) for p in doc.paragraphs if p.style is not None and p.style.name == 'Heading 2']


def _caption_numbers(doc, figure_word):
    pattern = re.compile(rf'^{re.escape(figure_word)}\s*(\d+)')
    numbers = []
    for p in doc.paragraphs:
        m = pattern.match(_norm(p.text))
        if m:
            numbers.append(int(m.group(1)))
    return numbers


def _assert_docx_page_setup_and_footers(doc):
    sections = doc.sections
    assert len(sections) >= 2
    widthss = [(float(s.page_width.cm), float(s.page_height.cm)) for s in sections]
    assert any(w > h for w, h in widthss), 'expected a real landscape section'
    assert any(h > w for w, h in widthss), 'expected a portrait section'
    for w, h in widthss:
        assert sorted([w, h]) == pytest.approx([21.0, 29.7], abs=0.15)
    for section in sections:
        footer_text = ' '.join(_norm(p.text) for p in section.footer.paragraphs)
        assert __version__ in footer_text, footer_text
    assert any('PAGE' in s.footer._element.xml for s in sections), 'expected a PAGE field'


def _pdf_open(path: Path):
    from pypdf import PdfReader

    raw = path.read_bytes()
    assert raw.startswith(b'%PDF-')
    assert raw.rstrip().endswith(b'%%EOF')
    reader = PdfReader(io.BytesIO(raw))
    return raw, reader


def _pdf_fonts(reader):
    names: list[str] = []
    embedded: list[str] = []
    for page in reader.pages:
        resources = page.get('/Resources')
        if resources is None:
            continue
        resources = resources.get_object()
        fonts = resources.get('/Font')
        if fonts is None:
            continue
        fonts = fonts.get_object()
        for ref in fonts.values():
            font = ref.get_object()
            name = str(font.get('/BaseFont', ''))
            names.append(name)
            descriptor = None
            if '/DescendantFonts' in font:
                descendants = font['/DescendantFonts']
                descendant = descendants[0].get_object() if hasattr(descendants, '__getitem__') else descendants.get_object()[0]
                descriptor = descendant.get('/FontDescriptor')
            else:
                descriptor = font.get('/FontDescriptor')
            if descriptor is not None:
                descriptor = descriptor.get_object()
                if any(k in descriptor for k in ('/FontFile', '/FontFile2', '/FontFile3')):
                    embedded.append(name)
    return names, embedded


def _pdf_images(reader):
    try:
        return sum(len(page.images) for page in reader.pages)
    except Exception as exc:  # pragma: no cover - diagnostic aid
        raise AssertionError(f'could not enumerate embedded PDF images: {exc!r}') from exc


# --------------------------------------------------------------------------- option parsing / preflight


def test_parse_export_option_normalizes_order_case_and_duplicates():
    assert parse_export_option('docx') == ('docx',)
    assert parse_export_option('pdf') == ('pdf',)
    assert parse_export_option('pdf,docx') == ('docx', 'pdf')
    assert parse_export_option(' PDF , DOCX, docx ') == ('docx', 'pdf')
    assert normalize_export_formats(('pdf', 'docx')) == ('docx', 'pdf')
    assert normalize_export_formats('pdf, docx') == ('docx', 'pdf')
    assert normalize_export_formats(None) == ()
    assert normalize_export_formats([]) == ()
    assert normalize_export_formats(('DOCX', 'docx')) == ('docx',)


@pytest.mark.parametrize('value', ['', '   ', ',', 'png', 'docx,html', 'pdf;docx', 'odt'])
def test_parse_export_option_rejects_empty_and_unknown(value):
    with pytest.raises(ValueError, match='export'):
        parse_export_option(value)
    with pytest.raises(ValueError, match='export'):
        normalize_export_formats((value,))


def test_export_option_is_documented_in_help(capsys):
    with pytest.raises(SystemExit) as exc:
        main(['report', '--help'])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert '--export' in out and '--pdf-font' in out
    with pytest.raises(SystemExit) as exc:
        main(['compare', '--help'])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert '--export' in out and '--pdf-font' in out


@pytest.mark.parametrize('export_value', ['', 'png', 'docx,png', 'pdf;docx'])
def test_cli_rejects_invalid_export_before_evaluation(tmp_path, dataset, capsys, export_value):
    gt, pred_a, _ = dataset
    out = tmp_path / 'out'
    with pytest.raises(SystemExit) as exc:
        main(['report', '--gt', str(gt), '--pred', str(pred_a), '--out', str(out), '--export', export_value])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert '--export' in err
    assert not out.exists()


@pytest.mark.parametrize('extra', [['--pdf-font', 'some-font.ttf'], ['--export', 'docx', '--pdf-font', 'some-font.ttf']])
def test_pdf_font_requires_pdf_export(tmp_path, dataset, capsys, extra):
    gt, pred_a, _ = dataset
    out = tmp_path / 'out'
    with pytest.raises(SystemExit) as exc:
        main(['report', '--gt', str(gt), '--pred', str(pred_a), '--out', str(out), *extra])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert '--pdf-font' in err and 'PDF' in err
    assert not out.exists()


def test_compare_pdf_font_requires_pdf_export(tmp_path, dataset, capsys):
    gt, pred_a, pred_b = dataset
    out = tmp_path / 'out'
    with pytest.raises(SystemExit) as exc:
        main(['compare', '--gt', str(gt), '--pred-a', str(pred_a), '--pred-b', str(pred_b), '--out', str(out), '--export', 'docx', '--pdf-font', 'some-font.ttf'])
    assert exc.value.code == 2
    assert '--pdf-font' in capsys.readouterr().err
    assert not out.exists()


def test_ensure_export_ready_api_contract(tmp_path):
    assert ensure_export_ready('en', ()) == ()
    assert ensure_export_ready('en', None) == ()
    assert ensure_export_ready('en', 'docx') == ('docx',)
    assert ensure_export_ready('en', ['PDF', 'docx', 'pdf']) == ('docx', 'pdf')
    with pytest.raises(ExportError, match='unknown export format'):
        ensure_export_ready('en', ('gif',))
    with pytest.raises(ExportError, match='unknown export format'):
        ensure_export_ready('en', ('docx', 'gif'))
    f = tmp_path / 'font.ttf'
    f.write_bytes(b'not-a-font')
    with pytest.raises(ExportError, match='--pdf-font'):
        ensure_export_ready('en', ('docx',), f)
    with pytest.raises(ExportError):
        ensure_export_ready('en', (), f)


@pytest.mark.parametrize('backend, label', [('docx', 'python-docx'), ('reportlab', 'ReportLab')])
def test_missing_backend_fails_with_install_hint_before_evaluation(tmp_path, dataset, capsys, monkeypatch, backend, label):
    gt, pred_a, _ = dataset
    out = tmp_path / 'out'
    real_import = builtins.__import__

    def blocker(name, *args, **kwargs):
        if name == backend or name.startswith(backend + '.'):
            raise ImportError(f'blocked optional dependency {backend} for this test')
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, '__import__', blocker)
    rc = main(['report', '--gt', str(gt), '--pred', str(pred_a), '--out', str(out), '--export', 'docx,pdf'])
    assert rc == 1
    err = capsys.readouterr().err
    assert 'error:' in err
    assert 'segreport[export]' in err
    assert label in err
    assert not out.exists(), 'preflight must run before evaluation or any output'


def test_invalid_api_formats_are_rejected_before_output(tmp_path, dataset):
    gt, pred_a, _ = dataset
    out = tmp_path / 'out'
    with pytest.raises(ExportError):
        run_report(RunConfig(gt_dir=gt, pred_dir=pred_a, out_dir=out, labels=(1,), top_k=1, bootstrap=0, export_formats=('gif',)))
    assert not out.exists()
    with pytest.raises(ExportError, match='--pdf-font'):
        run_report(RunConfig(gt_dir=gt, pred_dir=pred_a, out_dir=out, labels=(1,), top_k=1, bootstrap=0, export_formats=('docx',), pdf_font=tmp_path / 'x.ttf'))
    assert not out.exists()


def test_missing_explicit_pdf_font_fails_before_evaluation(tmp_path, dataset, capsys):
    gt, pred_a, _ = dataset
    out = tmp_path / 'out'
    missing = tmp_path / 'no-such-folder' / 'missing.ttf'
    rc = main(['report', '--gt', str(gt), '--pred', str(pred_a), '--out', str(out), '--export', 'pdf', '--pdf-font', str(missing)])
    assert rc == 1
    err = capsys.readouterr().err
    assert 'error:' in err
    assert 'font' in err.lower()
    assert not out.exists()


def test_export_backends_are_not_imported_for_plain_runs():
    code = (
        'import json, sys; import segreport.cli, segreport.pipeline; '
        "from segreport.report.export import ensure_export_ready; ensure_export_ready('en', ()); "
        "print(json.dumps({m: m in sys.modules for m in ('docx', 'reportlab')}))"
    )
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, encoding='utf-8', env=env)
    assert proc.returncode == 0, proc.stderr
    loaded = json.loads(proc.stdout.strip().splitlines()[-1])
    assert loaded == {'docx': False, 'reportlab': False}


# --------------------------------------------------------------------------- CLI success paths / format selection


@pytest.mark.parametrize('name', ['report_en', 'report_zh', 'compare_en', 'compare_zh'])
def test_exported_artifacts_exist_and_cli_lists_them_in_canonical_order(exported, name):
    entry = exported[name]
    out, kind, lang = entry['out'], entry['kind'], entry['lang']
    docx_path = out / f'{kind}.docx'
    pdf_path = out / f'{kind}.pdf'
    assert docx_path.is_file() and docx_path.stat().st_size > 2000
    assert pdf_path.is_file() and pdf_path.stat().st_size > 5000
    assert docx_path.read_bytes()[:2] == b'PK'
    assert pdf_path.read_bytes().startswith(b'%PDF-')
    stdout = entry['stdout']
    assert f'docx: {docx_path}' in stdout
    assert f'pdf: {pdf_path}' in stdout
    assert stdout.index('docx:') < stdout.index('pdf:')

    json_name = 'metrics.json' if kind == 'report' else 'compare.json'
    j = json.loads((out / json_name).read_text(encoding='utf-8'))
    assert j['config']['export_formats'] == ['docx', 'pdf']
    assert j['config']['pdf_font'] is None
    html_path = out / ('report.html' if kind == 'report' else 'compare.html')
    html = html_path.read_text(encoding='utf-8')
    assert '--export docx,pdf' in html, 'reproduce command must record normalized export formats'
    assert '--pdf-font' not in html


def test_single_format_export_only_writes_what_was_requested(tmp_path, dataset, capsys):
    gt, pred_a, _ = dataset
    out = tmp_path / 'docx_only'
    rc = main(['report', '--gt', str(gt), '--pred', str(pred_a), '--out', str(out), '--labels', '1', '--top-k', '1', '--bootstrap', '0', '--export', 'DOCX'])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert f'docx: {out / "report.docx"}' in stdout
    assert 'pdf:' not in stdout
    assert (out / 'report.docx').is_file()
    assert not (out / 'report.pdf').exists()
    j = json.loads((out / 'metrics.json').read_text(encoding='utf-8'))
    assert j['config']['export_formats'] == ['docx']
    html = (out / 'report.html').read_text(encoding='utf-8')
    assert '--export docx' in html and '--export docx,pdf' not in html


def test_explicit_pdf_font_with_path_containing_spaces(tmp_path, dataset, capsys):
    # An explicit font is used alone (no per-glyph fallback). Prefer a CJK font
    # with full Latin+CJK coverage such as Windows DengXian; on Linux CI only
    # Droid Sans Fallback is installed via apt and it lacks basic ASCII, so in
    # that environment exercise the explicit path with DejaVu Serif on an
    # English report instead. Chinese auto-detection is covered separately.
    full_cjk = [p for p in CJK_FONT_CANDIDATES if 'Droid' not in p and 'DejaVu' not in p]
    source = next((Path(p) for p in full_cjk if Path(p).is_file()), None)
    if source is not None:
        lang = 'zh'
        font_filename = 'chosen-cjk.ttf'
    else:
        import matplotlib

        source = Path(matplotlib.__file__).parent / 'mpl-data' / 'fonts' / 'ttf' / 'DejaVuSerif.ttf'
        assert source.is_file(), 'the matplotlib DejaVu Serif font needed for this test is missing'
        lang = 'en'
        font_filename = 'chosen serif.ttf'
    gt, pred_a, _ = dataset
    font_dir = tmp_path / 'my fonts'
    font_dir.mkdir()
    font = font_dir / font_filename
    shutil.copyfile(source, font)
    out = tmp_path / 'pdf_only'
    rc = main([
        'report', '--gt', str(gt), '--pred', str(pred_a), '--out', str(out), '--labels', '1',
        '--top-k', '1', '--bootstrap', '0', '--lang', lang, '--export', 'pdf', '--pdf-font', str(font),
    ])
    assert rc == 0
    stdout = capsys.readouterr().out
    assert f'pdf: {out / "report.pdf"}' in stdout
    assert 'docx:' not in stdout
    assert (out / 'report.pdf').is_file()
    assert not (out / 'report.docx').exists()
    j = json.loads((out / 'metrics.json').read_text(encoding='utf-8'))
    assert j['config']['export_formats'] == ['pdf']
    assert j['config']['pdf_font'] == './path/to/font.ttf'
    html = (out / 'report.html').read_text(encoding='utf-8')
    assert '--export pdf' in html and '--pdf-font ./path/to/font.ttf' in html
    raw, reader = _pdf_open(out / 'report.pdf')
    text = _norm('\n'.join(page.extract_text() or '' for page in reader.pages))
    assert i18n.get_strings(lang)['title'] in text
    assert __version__ in text


# --------------------------------------------------------------------------- DOCX document structure


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_report_docx_is_editable_native_document_with_same_content(exported, lang):
    entry = exported[f'report_{lang}']
    out = entry['out']
    t = i18n.get_strings(lang)
    j = json.loads((out / 'metrics.json').read_text(encoding='utf-8'))
    doc = _load_docx(out / 'report.docx')

    titles = [t[k] for k in ('summary', 'charts', 'worst_cases', 'per_case', 'methods_title', 'limitations_title')]
    headings = _h1_texts(doc)
    assert len(headings) == 6
    for got, want in zip(headings, titles):
        assert want in got
    assert len(_h2_texts(doc)) >= 2, 'expected summary label headings and the reproduce subheading as Heading 2'
    title_paragraphs = [p for p in doc.paragraphs if p.style is not None and p.style.name == 'Title']
    assert len(title_paragraphs) == 1 and _norm(title_paragraphs[0].text) == t['title']
    paragraphs = [_norm(p.text) for p in doc.paragraphs]
    assert any(t['subtitle'] in p for p in paragraphs)
    assert any(p.startswith('segreport') and t['masthead'] in p for p in paragraphs)

    combined = _docx_text(doc)
    normalized_all = _norm(combined)
    assert t['summary_note'] in normalized_all
    assert t['overlay_legend'] in normalized_all
    assert j['generated_at'] in normalized_all
    assert __version__ in normalized_all
    assert 'png' in normalized_all

    headers = [t[k] for k in ('metric', 'mean', 'sd', 'ci95', 'n_defined', 'n_undefined')]
    table = _find_table(doc, headers)
    assert table is not None, 'summary table was not found as a real Word table'
    rows = _table_rows(table)
    assert len(rows) == 1 + 6
    assert [r[0] for r in rows[1:]] == METRIC_ORDER
    for row, key in zip(rows[1:], METRIC_KEYS):
        ms = j['summary']['1']['metrics'][key]
        assert len(row) == 6
        assert row[1] == _fmt(ms['mean'])
        assert row[2] == _fmt(ms['sd'])
        if ms['ci_low'] is None or ms['ci_high'] is None:
            assert row[3] == DASH
        else:
            assert row[3] == f"{_fmt(ms['ci_low'])}\u2013{_fmt(ms['ci_high'])}"
        assert row[4] == str(ms['n'])
        assert row[5] == str(ms['n_undefined'])

    case_headers = [
        t['case'], t['label'], t['gt_size'], t['pred_size'], t['tp'], t['fp'], t['fn'],
        'DSC', 'IoU', 'Precision', 'Recall', 'HD95', 'ASD', t['undefined_reasons'],
    ]
    table = _find_table(doc, case_headers)
    assert table is not None, 'per-case metrics must be a real Word table with all 14 columns'
    rows = _table_rows(table)
    assert len(rows) == 1 + len(j['cases'])
    for row, case in zip(rows[1:], j['cases']):
        assert len(row) == 14
        assert row[0] == case['case_id'] and row[1] == str(case['label'])
        assert row[2] == str(case['gt_voxels']) and row[3] == str(case['pred_voxels'])
        assert [row[4], row[5], row[6]] == [str(case['tp']), str(case['fp']), str(case['fn'])]
        for idx, key in ((7, 'dsc'), (8, 'iou'), (9, 'precision'), (10, 'recall'), (11, 'hd95'), (12, 'asd')):
            assert row[idx] == _fmt(case[key]), (case['case_id'], key)
        assert row[13] != ''

    command = next((p for p in paragraphs if p.startswith('segreport report')), None)
    assert command is not None and '--export docx,pdf' in command
    assert '--pdf-font' not in command

    html = (out / 'report.html').read_text(encoding='utf-8')
    expected_images = 4 + html.count('data:image/png;base64,')
    assert len(doc.inline_shapes) == expected_images
    alts = [shape._inline.docPr.get('descr') or '' for shape in doc.inline_shapes]
    assert all(len(alt.strip()) >= 4 for alt in alts), 'every embedded DOCX image needs alt text'
    assert any('DSC' in alt for alt in alts)
    assert any('case_alpha' in alt or 'case_beta' in alt or 'case_gamma' in alt for alt in alts)
    with zipfile.ZipFile(out / 'report.docx') as zf:
        media = [n for n in zf.namelist() if n.startswith('word/media/')]
    # python-docx stores identical PNG blobs once even when a figure is referenced twice.
    assert 4 <= len(media) <= expected_images

    numbers = _caption_numbers(doc, t['figure'])
    assert numbers == list(range(1, expected_images + 1))
    captions = [_norm(p.text) for p in doc.paragraphs if re.match(rf'^{re.escape(t["figure"])}\s*\d+', _norm(p.text))]
    assert any(t['chart_metrics'] in caption for caption in captions)
    assert any('case_alpha' in caption and 'DSC' in caption for caption in captions)

    _assert_docx_page_setup_and_footers(doc)


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_compare_docx_has_paired_tables_gallery_and_methods(exported, lang):
    entry = exported[f'compare_{lang}']
    out = entry['out']
    t = {**i18n.get_strings(lang), **i18n.get_compare_strings(lang)}
    j = json.loads((out / 'compare.json').read_text(encoding='utf-8'))
    doc = _load_docx(out / 'compare.docx')

    titles = [t[k] for k in ('summary', 'degrade_title', 'pairs_title', 'methods_title')]
    headings = _h1_texts(doc)
    assert len(headings) == 4
    for got, want in zip(headings, titles):
        assert want in got
    h2 = _h2_texts(doc)
    assert len(h2) >= 5, 'summary/gallery label headings, limitations and reproduce are Heading 2'
    assert any(t['limitations_title'] in h for h in h2)
    assert any(t['reproduce'] in h for h in h2)
    title_paragraphs = [p for p in doc.paragraphs if p.style is not None and p.style.name == 'Title']
    assert len(title_paragraphs) == 1 and _norm(title_paragraphs[0].text) == t['title']
    paragraphs = [_norm(p.text) for p in doc.paragraphs]
    assert any(t['subtitle'] in p for p in paragraphs)
    assert any(p.startswith('segreport') and t['masthead'] in p for p in paragraphs)

    combined = _norm(_docx_text(doc))
    for key in ('direction_note', 'excluded_note', 'pairs_table_note', 'overlay_legend'):
        assert t[key] in combined, key
    assert j['generated_at'] in combined
    assert __version__ in combined

    headers = [t[k] for k in ('metric', 'n_pairs', 'mean_a', 'mean_b', 'delta', 'delta_ci', 'b_better', 'a_better', 'tie', 'only_a', 'only_b', 'both_undefined')]
    table = _find_table(doc, headers)
    assert table is not None, 'compare summary must be a real Word table with all 12 columns'
    rows = _table_rows(table)
    assert len(rows) == 1 + 6
    assert [r[0] for r in rows[1:]] == METRIC_ORDER
    for row, key in zip(rows[1:], METRIC_KEYS):
        ms = j['summary']['1']['metrics'][key]
        assert len(row) == 12
        assert row[1] == str(ms['n_pairs'])
        assert row[2] == _fmt(ms['mean_a'])
        assert row[3] == _fmt(ms['mean_b'])
        assert row[4] == _fmt_signed(ms['mean_delta'])
        if ms['ci_low'] is None or ms['ci_high'] is None:
            assert row[5] == DASH
        else:
            assert row[5] == f'[{_fmt_signed(ms["ci_low"])}, {_fmt_signed(ms["ci_high"])}]'
        counts = [str(ms[k]) for k in ('b_better', 'a_better', 'ties', 'n_only_a', 'n_only_b', 'n_both_undefined')]
        assert row[6:12] == counts, key

    unit = 'px' if j['config']['spacing_assumed'] else 'mm'
    hd95_header = f'HD95 ({unit})'
    pair_headers = [t['case'], t['label'], 'DSC A', 'DSC B', '\u0394DSC', f'{hd95_header} A', f'{hd95_header} B', '\u0394HD95', t['undefined_reasons']]
    table = _find_table(doc, pair_headers)
    assert table is not None, 'paired per-case metrics must be a real Word table with all 9 columns'
    rows = _table_rows(table)
    assert len(rows) == 1 + len(j['pairs'])
    for row, pair in zip(rows[1:], j['pairs']):
        a, b = pair['a'], pair['b']
        dsc_delta = None if a['dsc'] is None or b['dsc'] is None else float(b['dsc']) - float(a['dsc'])
        hd_delta = None if a['hd95'] is None or b['hd95'] is None else float(b['hd95']) - float(a['hd95'])
        expected = [pair['case_id'], str(pair['label']), _fmt(a['dsc']), _fmt(b['dsc']), _fmt_signed(dsc_delta), _fmt(a['hd95']), _fmt(b['hd95']), _fmt_signed(hd_delta)]
        assert len(row) == 9
        assert row[:8] == expected, pair['case_id']
        assert row[8] != ''
    gamma = next(row for row in rows[1:] if row[0] == 'case_gamma')
    assert gamma[8].startswith('B:') and 'Precision' in gamma[8], 'undefined reasons for the empty candidate must be shown'

    command = next((p for p in paragraphs if p.startswith('segreport compare')), None)
    assert command is not None and '--export docx,pdf' in command
    limitations_text = _norm(' '.join(t['limitations']))
    assert _norm(t['limitations'][0])[:24] in combined

    html = (out / 'compare.html').read_text(encoding='utf-8')
    expected_images = html.count('data:image/png;base64,')
    gallery_entries = len(j['degradation_gallery']['by_dsc']) + len(j['degradation_gallery']['by_hd95'])
    assert expected_images == 2 * gallery_entries
    assert len(doc.inline_shapes) == expected_images
    alts = [shape._inline.docPr.get('descr') or '' for shape in doc.inline_shapes]
    assert all(alt.strip() for alt in alts)
    assert sum(alt.startswith('A:') for alt in alts) == gallery_entries
    assert sum(alt.startswith('B:') for alt in alts) == gallery_entries
    assert any('case_gamma' in alt for alt in alts)
    with zipfile.ZipFile(out / 'compare.docx') as zf:
        media = [n for n in zf.namelist() if n.startswith('word/media/')]
    assert 1 <= len(media) <= expected_images

    numbers = _caption_numbers(doc, t['figure'])
    assert numbers == list(range(1, gallery_entries + 1))
    captions = [_norm(p.text) for p in doc.paragraphs if re.match(rf'^{re.escape(t["figure"])}\s*\d+', _norm(p.text))]
    assert any('DSC' in c and '\u2192' in c and '\u0394DSC' in c for c in captions)
    assert any('HD95' in c and '\u0394HD95' in c for c in captions)

    _assert_docx_page_setup_and_footers(doc)


# --------------------------------------------------------------------------- PDF structure and content


@pytest.mark.parametrize('name', ['report_en', 'report_zh', 'compare_en', 'compare_zh'])
def test_pdf_is_real_embedded_font_document_with_same_content(exported, name):
    entry = exported[name]
    out, kind, lang = entry['out'], entry['kind'], entry['lang']
    t = i18n.get_strings(lang)
    if kind == 'compare':
        t = {**t, **i18n.get_compare_strings(lang)}
    json_name = 'metrics.json' if kind == 'report' else 'compare.json'
    j = json.loads((out / json_name).read_text(encoding='utf-8'))
    raw, reader = _pdf_open(out / f'{kind}.pdf')
    assert len(raw) > 5000
    assert len(reader.pages) >= 1
    metadata = reader.metadata
    assert metadata is not None
    assert _norm(metadata.title) == t['title']
    assert _norm(metadata.author) == 'segreport'
    assert 'segreport' in str(metadata.creator).lower() or 'segreport' in _norm(str(metadata.subject)).lower() or _norm(str(metadata.subject)) == t['subtitle']

    per_page = [_norm(page.extract_text() or '') for page in reader.pages]
    text = ' '.join(per_page)
    for key in (('summary', 'charts', 'worst_cases', 'per_case', 'methods_title', 'limitations_title') if kind == 'report' else ('summary', 'degrade_title', 'pairs_title', 'methods_title')):
        assert t[key] in text, f'missing section title {key}={t[key]!r}'
    for page_text in per_page:
        assert __version__ in page_text, 'footer text must appear on every page'
    assert '--export' in text and 'docx' in text and 'pdf' in text
    assert '--pdf-font' not in text

    boxes = [(float(page.mediabox.width), float(page.mediabox.height)) for page in reader.pages]
    for w, h in boxes:
        assert min(w, h) == pytest.approx(595.28, abs=1.5)
        assert max(w, h) == pytest.approx(841.89, abs=1.5)
    assert any(w > h for w, h in boxes), 'expected landscape pages for wide tables'
    assert any(h > w for w, h in boxes), 'expected portrait pages for narrative'

    names, embedded = _pdf_fonts(reader)
    assert names, 'PDF must declare its fonts'
    assert embedded, 'PDF fonts must be embedded subsets'
    assert raw.count(b'/FontFile') >= 1
    if lang == 'en':
        assert any('dejavu' in n.lower() for n in embedded)

    html_name = 'report.html' if kind == 'report' else 'compare.html'
    html = (out / html_name).read_text(encoding='utf-8')
    expected_images = html.count('data:image/png;base64,') + (4 if kind == 'report' else 0)
    assert _pdf_images(reader) == expected_images

    case_ids = [case['case_id'] for case in j['cases']] if kind == 'report' else sorted({pair['case_id'] for pair in j['pairs']})
    for case_id in case_ids:
        assert case_id in text, case_id

    if kind == 'report':
        ms = j['summary']['1']['metrics']['dsc']
        assert _fmt(ms['mean']) in text
        # Four charts plus one gallery figure per overlay, numbered consecutively.
        numbers = [int(n) for n in re.findall(rf'{re.escape(t["figure"])}\s*(\d+)', text)]
        assert numbers[:expected_images] == list(range(1, expected_images + 1)), numbers
    else:
        ms = j['summary']['1']['metrics']['dsc']
        assert _fmt(ms['mean_a']) in text and _fmt(ms['mean_b']) in text and _fmt_signed(ms['mean_delta']) in text
        gallery_entries = len(j['degradation_gallery']['by_dsc']) + len(j['degradation_gallery']['by_hd95'])
        numbers = [int(n) for n in re.findall(rf'{re.escape(t["figure"])}\s*(\d+)', text)]
        assert numbers[:gallery_entries] == list(range(1, gallery_entries + 1)), numbers


# --------------------------------------------------------------------------- existing contract / failure atomicity


def test_default_outputs_stay_unchanged_without_or_with_exports(tmp_path, dataset, exported):
    gt, pred_a, pred_b = dataset
    base_report = tmp_path / 'base_report'
    paths = run_report(RunConfig(gt_dir=gt, pred_dir=pred_a, out_dir=base_report, labels=(1,), top_k=2, bootstrap=100, seed=0, lang='en'))
    assert set(paths) == {'report', 'metrics_csv', 'summary_csv', 'metrics_json', 'overlays_dir', 'out_dir'}
    assert sorted(p.name for p in base_report.iterdir()) == ['metrics.csv', 'metrics.json', 'overlays', 'report.html', 'summary.csv']
    exported_report = exported['report_en']['out']
    for csv_name in ('metrics.csv', 'summary.csv'):
        assert (base_report / csv_name).read_bytes() == (exported_report / csv_name).read_bytes()
    base_j = json.loads((base_report / 'metrics.json').read_text(encoding='utf-8'))
    exp_j = json.loads((exported_report / 'metrics.json').read_text(encoding='utf-8'))
    assert base_j['summary'] == exp_j['summary'] and base_j['cases'] == exp_j['cases']
    base_cfg = {k: v for k, v in base_j['config'].items() if k not in ('export_formats', 'pdf_font')}
    exp_cfg = {k: v for k, v in exp_j['config'].items() if k not in ('export_formats', 'pdf_font')}
    assert base_cfg == exp_cfg
    assert base_j['config']['export_formats'] == [] and base_j['config']['pdf_font'] is None
    base_html = (base_report / 'report.html').read_text(encoding='utf-8')
    assert '--export' not in base_html

    base_cmp = tmp_path / 'base_compare'
    paths = run_compare(CompareConfig(gt_dir=gt, pred_a_dir=pred_a, pred_b_dir=pred_b, out_dir=base_cmp, labels=(1,), top_k=2, bootstrap=100, seed=0, lang='en'))
    assert set(paths) == {'compare_html', 'compare_csv', 'compare_json', 'overlays_dir', 'out_dir'}
    assert sorted(p.name for p in base_cmp.iterdir()) == ['compare.csv', 'compare.html', 'compare.json', 'overlays']
    exported_cmp = exported['compare_en']['out']
    assert (base_cmp / 'compare.csv').read_bytes() == (exported_cmp / 'compare.csv').read_bytes()
    base_j = json.loads((base_cmp / 'compare.json').read_text(encoding='utf-8'))
    exp_j = json.loads((exported_cmp / 'compare.json').read_text(encoding='utf-8'))
    assert base_j['summary'] == exp_j['summary'] and base_j['pairs'] == exp_j['pairs'] and base_j['degradation_gallery'] == exp_j['degradation_gallery']
    base_cfg = {k: v for k, v in base_j['config'].items() if k not in ('export_formats', 'pdf_font')}
    exp_cfg = {k: v for k, v in exp_j['config'].items() if k not in ('export_formats', 'pdf_font')}
    assert base_cfg == exp_cfg
    assert '--export' not in (base_cmp / 'compare.html').read_text(encoding='utf-8')


def test_render_failure_leaves_no_partial_native_files(tmp_path, dataset, monkeypatch):
    import segreport.report.export_pdf as export_pdf

    gt, pred_a, _ = dataset
    out = tmp_path / 'out'
    real_render = export_pdf.render_pdf

    def boom(doc, fonts):
        raise RuntimeError('simulated renderer failure')

    monkeypatch.setattr(export_pdf, 'render_pdf', boom)
    with pytest.raises(ExportError, match='PDF export failed'):
        run_report(RunConfig(gt_dir=gt, pred_dir=pred_a, out_dir=out, labels=(1,), top_k=1, bootstrap=0, export_formats=('docx', 'pdf')))
    assert export_pdf.render_pdf is boom
    assert (out / 'report.html').is_file() and (out / 'metrics.csv').is_file() and (out / 'metrics.json').is_file()
    assert not (out / 'report.docx').exists(), 'all requested native files are all-or-nothing'
    assert not (out / 'report.pdf').exists()
    monkeypatch.setattr(export_pdf, 'render_pdf', real_render)
    paths = run_report(RunConfig(gt_dir=gt, pred_dir=pred_a, out_dir=tmp_path / 'docs', labels=(1,), top_k=1, bootstrap=0, export_formats=('docx',)))
    assert set(paths) == {'report', 'metrics_csv', 'summary_csv', 'metrics_json', 'overlays_dir', 'out_dir', 'report_docx'}
    assert (tmp_path / 'docs' / 'report.docx').is_file() and not (tmp_path / 'docs' / 'report.pdf').exists()
