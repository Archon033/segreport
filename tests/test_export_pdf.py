from __future__ import annotations

"""Tests for the native ReportLab PDF backend (export_pdf)."""

import io
import json
import re
from pathlib import Path

import matplotlib
import numpy as np
import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from conftest import write_png_pair
from segreport.compare import run_compare
from segreport.config import CompareConfig, RunConfig
from segreport.errors import ExportError
from segreport.pipeline import run_report
from segreport.report import export_pdf, i18n
from segreport.report.export_model import (
    ExportBullets,
    ExportDocument,
    ExportFigure,
    ExportHeading,
    ExportParagraph,
    ExportSection,
    ExportTable,
)

DASH = '\u2013'
SYMBOLS = 'Δ × − – → · ± ≤ ≥'


# ---------------------------------------------------------------------------
# Helpers and handmade documents
# ---------------------------------------------------------------------------


def _norm(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip()


def _compact(text: str) -> str:
    return re.sub(r'\s+', '', text)


def _png(color, stripes: int = 0, size: tuple[int, int] = (240, 160)) -> bytes:
    """A distinct RGB PNG; colours/stripes keep ReportLab from deduplicating."""
    width, height = size
    im = Image.new('RGB', (width, height), color)
    d = ImageDraw.Draw(im)
    d.rectangle([4, 4, width - 5, height - 5], outline=(250, 250, 250), width=2)
    for k in range(stripes):
        d.line([(12, 12 + k * 9), (width - 12, height - 10 - k * 5)], fill=(255, 255, 255), width=2)
    buf = io.BytesIO()
    im.save(buf, format='PNG')
    return buf.getvalue()


def _embedded_font_names(reader: PdfReader) -> list[tuple[str, bool]]:
    """Return (BaseFont, embedded FontFile2?) for every font resource in the PDF."""
    found: dict[str, bool] = {}
    for page in reader.pages:
        fonts = (page.get('/Resources') or {}).get('/Font', {})
        for ref in fonts.values():
            fo = ref.get_object()
            desc = fo.get('/FontDescriptor')
            if desc is None and fo.get('/DescendantFonts'):
                desc = fo['/DescendantFonts'][0].get_object().get('/FontDescriptor')
            d = desc.get_object() if desc is not None else {}
            name = str(fo.get('/BaseFont'))
            found[name] = bool(d.get('/FontFile2'))
    return sorted(found.items())


def _wide_headers(lang: str) -> list[str]:
    if lang == 'zh':
        return ['指标', '配对例数', 'A 均值', 'B 均值', 'Δ 均值', 'Δ 的 95% CI', 'B 更好', 'A 更好', '平局', '仅 A 有定义', '仅 B 有定义', '均未定义']
    return ['Metric', 'Paired cases', 'Mean A', 'Mean B', 'Δ (B − A)', '95% CI of Δ', 'B better', 'A better', 'Tie', 'Only A defined', 'Only B defined', 'Both undefined']


def _long_headers(lang: str) -> list[str]:
    if lang == 'zh':
        return ['案例', '标签', 'GT 体素', '预测体素', 'TP', 'FP', 'FN', 'DSC', 'IoU', 'Precision', 'Recall', 'HD95', 'ASD', '未定义原因']
    return ['Case', 'Label', 'GT voxels', 'Pred voxels', 'TP', 'FP', 'FN', 'DSC', 'IoU', 'Precision', 'Recall', 'HD95', 'ASD', 'Undefined reasons']


def _long_rows() -> list[list[str]]:
    rows: list[list[str]] = []
    for i in range(70):
        rows.append([
            f'row_{i:03d}', str(1 + (i % 2)), str(1000 + i), str(900 + i), str(500 + i), str(i), str(50 + i),
            f'{0.5000 + i / 1000:.4f}', f'{0.4000 + i / 1000:.4f}', f'{0.6000 + i / 1000:.4f}', f'{0.7000 + i / 1000:.4f}',
            f'{1.0000 + i / 100:.4f}', f'{0.1000 + i / 1000:.4f}',
            f'DSC: empty prediction; HD95: empty ground truth note_{i:02d}',
        ])
    return rows


def _sample_footer(lang: str) -> str:
    if lang == 'zh':
        return (
            'segreport v9.9.9 · 技术报告页脚：所有图表与图片已内嵌 — μ ± σ · '
            + '页脚说明文字用于检验自动换行与缩小字号而不会溢出页面。' * 4
            + ' 页脚结束标记'
        )
    return (
        'segreport v9.9.9 · Technical report footer: generated locally with embedded charts — μ ± σ · '
        + 'Long footer sentence used to verify wrapping without overflow. ' * 4
        + 'FOOTER-END-MARKER'
    )


def _sample_doc(lang: str) -> ExportDocument:
    zh = lang == 'zh'
    wide_row = ['DSC', '12', '0.9123', '0.8456', '+0.0667', '[-0.1234, +0.2568]', '7', '9', '11', '13', '15', '17']
    small_headers = ['指标', '均值', '标准差', '95% CI', 'n', '未定义'] if zh else ['Metric', 'Mean', 'SD', '95% CI', 'n', 'Undefined']
    title = '手造 PDF 报告：<报告> & Δ' if zh else 'Handmade PDF <Report> & Δ'
    subtitle = '斜体副标题 — μ ± σ → 数值' if zh else 'Italic subtitle — μ ± σ → value'
    metadata = [
        ('生成时间（UTC）' if zh else 'Generated (UTC)', '2026-01-02T03:04:05+00:00'),
        ('输入路径' if zh else 'Very long input path', 'F:/data/' + 'nested_directory/' * 10 + 'case.nii.gz'),
        ('间距' if zh else 'Spacing', '1 × 1 × 2.5 mm'),
    ]
    overview = [
        ExportParagraph('OVERVIEW_PORTRAIT_MARKER ' + ('概览段落' if zh else 'Overview paragraph'), 'body'),
        ExportParagraph(
            'Body with markup-like <b>not bold</b> & raw ampersand <tag attr="x"> and symbols ' + SYMBOLS + '.\nSecond line after newline.',
            'body',
        ),
        ExportParagraph(
            'Mixed-script fallback: 中文案例名 stays visible.' if not zh else '正文：混合 English and 中文，符号 Δ × − – → · ± ≤ ≥。',
            'body',
        ),
        ExportParagraph('Muted small note text.', 'muted'),
        ExportParagraph('Warm <note> & 提示 with symbols ±.', 'note'),
        ExportParagraph('Inline warning paragraph <warn> & ok.', 'warning'),
        ExportBullets([
            'Ordered <item> & one',
            'Ordered second item with enough words to wrap across a line in a narrow portrait frame and still keep all of its text intact for extraction.',
            'Ordered third item',
        ], ordered=True),
        ExportBullets(['Bullet <one> & alpha', 'Bullet beta'], ordered=False),
        ExportHeading('Subheading <label> & 1' if not zh else '子标题 <label> & 1'),
        ExportTable(headers=small_headers, rows=[
            ['<cell> & value', '0.9231', '0.0123', '0.9000–0.9462', '4', '0'],
            ['HD95', '1.2345', '0.4567', '0.8000–1.9000', '4', '1'],
            ['ASD', '-0.1234', '0.0000', '–', '0', '4'],
        ]),
        ExportParagraph(
            'segreport report --gt "F:/data/<draft> & more" --pred '
            + ('very_long_path_segment_' * 24)
            + ' --tail-marker',
            'command',
        ),
    ]
    wide_blocks = [
        ExportParagraph('WIDE_LANDSCAPE_MARKER ' + ('宽表区域' if zh else 'Wide tables area'), 'muted'),
        ExportTable(headers=_wide_headers(lang), rows=[wide_row], landscape=True),
        ExportHeading('逐例长表 <rows> & 70' if zh else 'Per-case long table <rows> & 70'),
        ExportTable(headers=_long_headers(lang), rows=_long_rows(), landscape=True),
    ]
    closing = [ExportBullets(['Closing item <&>.' if not zh else '结语条目 <&>。'], ordered=True), ExportParagraph('CLOSING_PORTRAIT_MARKER', 'body')]
    sections = [
        ExportSection('概览 <&>' if zh else 'Overview <&>', overview),
        ExportSection('空章节：不应出现' if zh else 'ORPHAN_EMPTY_SECTION', []),
        ExportSection('ORPHAN_WHITESPACE_SECTION', [ExportParagraph('   ', 'body')]),
        ExportSection('宽表逐例指标 <&>' if zh else 'Wide per-case tables <&>', wide_blocks),
        ExportSection('结语' if zh else 'Closing notes', closing),
    ]
    return ExportDocument(
        kind='report',
        lang=lang,
        filename_base='report',
        title=title,
        subtitle=subtitle,
        brand_line='segreport · 技术报告' if zh else 'segreport · Technical report',
        metadata=metadata,
        note='说明：浅暖底提示 <note> & Δ × − – → · ± ≤ ≥。' if zh else 'Warm note <b>&amp;</b> with Δ × − – → · ± ≤ ≥.',
        warnings_title='警告' if zh else 'Warnings',
        warnings=[
            '第一条警告：<warn> & 缺少' if zh else 'First warning <warn> & missing',
            '第二条较长的警告说明用于检验自动换行与完整显示 WARN_END_MARKER' if zh else 'Second warning with a long explanation that should wrap gracefully and still end with WARN_END_MARKER',
        ],
        sections=sections,
        footer=_sample_footer(lang),
        figure_word='图' if zh else 'Figure',
    )


_SAMPLE_CACHE: dict[str, tuple[ExportDocument, object, bytes]] = {}


def _render_sample(lang: str):
    if lang not in _SAMPLE_CACHE:
        doc = _sample_doc(lang)
        fonts = export_pdf.resolve_pdf_font(lang)
        data = export_pdf.render_pdf(doc, fonts)
        _SAMPLE_CACHE[lang] = (doc, fonts, data)
    return _SAMPLE_CACHE[lang]


def _figure_doc() -> ExportDocument:
    return ExportDocument(
        kind='report', lang='en', filename_base='figures', title='Figure embedding check',
        subtitle='', brand_line='', metadata=[], note=None, warnings_title='', warnings=[],
        sections=[ExportSection('Gallery', [
            ExportFigure(
                png=_png((30, 80, 140), 1), alt='single chart',
                caption='Solo <one> & Δ → μ ± σ', note='Single note μ ± σ.',
            ),
            ExportFigure(
                png=_png((160, 60, 40), 2), alt='A overlay',
                caption='Paired A 0.8123 → B 0.7456; ΔDSC = −0.0667',
                note='A: slice 1 of 4 · B: slice 2 of 4',
                second_png=_png((20, 130, 80), 3), second_alt='B overlay',
                first_label='A', second_label='B',
            ),
            ExportFigure(png=_png((90, 60, 160), 4), alt='empty caption', caption=''),
        ])],
        footer='Figure footer', figure_word='Figure',
    )


_FIGURE_CACHE: dict[str, object] = {}


def _render_figures():
    if 'data' not in _FIGURE_CACHE:
        _FIGURE_CACHE['fonts'] = export_pdf.resolve_pdf_font('en')
        _FIGURE_CACHE['data'] = export_pdf.render_pdf(_figure_doc(), _FIGURE_CACHE['fonts'])
    return _FIGURE_CACHE['fonts'], _FIGURE_CACHE['data']


# ---------------------------------------------------------------------------
# Font resolution
# ---------------------------------------------------------------------------


def _dejavu(name: str = 'DejaVuSerif.ttf') -> Path:
    path = Path(matplotlib.__file__).resolve().parent / 'mpl-data' / 'fonts' / 'ttf' / name
    assert path.is_file(), path
    return path


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_resolve_auto_fonts_registers_embedded_family(lang):
    fonts = export_pdf.resolve_pdf_font(lang)
    assert fonts.explicit is False
    assert fonts.regular.name and fonts.bold.name and fonts.italic.name and fonts.bold_italic.name
    assert fonts.regular.path.is_file()
    if lang == 'en':
        assert fonts.regular.path.name == 'DejaVuSerif.ttf'
        assert fonts.bold.path.name == 'DejaVuSerif-Bold.ttf'
        assert fonts.italic.path.name == 'DejaVuSerif-Italic.ttf'
        assert fonts.bold_italic.path.name == 'DejaVuSerif-BoldItalic.ttf'
        assert fonts.mono.path.name == 'DejaVuSansMono.ttf'
    else:
        # Auto-detected on Windows (DengXian/Noto) or Linux CI (DroidSansFallback/WenQuanYi).
        assert ord('中') in fonts.regular.covers
        assert fonts.regular.path != fonts.mono.path
    # Every style name must be registered with ReportLab and embeddable.
    from reportlab.pdfbase import pdfmetrics

    for face in (fonts.regular, fonts.bold, fonts.italic, fonts.bold_italic, fonts.mono, fonts.mono_bold):
        assert pdfmetrics.getFont(face.name) is not None
    # The family maps bold/italic requests to real registered faces.
    from reportlab.lib.fonts import tt2ps

    family = f'{fonts.regular.name}Family'
    assert tt2ps(family, 0, 0) == fonts.regular.name
    assert tt2ps(family, 1, 0) == fonts.bold.name
    assert tt2ps(family, 0, 1) == fonts.italic.name
    assert tt2ps(family, 1, 1) == fonts.bold_italic.name


def test_resolve_explicit_font_single_file():
    path = _dejavu('DejaVuSerif.ttf')
    fonts = export_pdf.resolve_pdf_font('en', path)
    assert fonts.explicit is True
    for face in (fonts.regular, fonts.bold, fonts.italic, fonts.bold_italic, fonts.mono, fonts.mono_bold):
        assert face.path == path.resolve()
        assert face.name == fonts.regular.name
    assert fonts.fallbacks == ()
    # Explicit font as str works too and can render a simple document.
    fonts2 = export_pdf.resolve_pdf_font('zh', str(path))
    assert fonts2.explicit is True and fonts2.regular.path == path.resolve()
    doc = ExportDocument(
        'report', 'en', 'report', 'Explicit font report', 'Subtitle', 'segreport', [('Key', 'Value')],
        None, 'Warnings', [],
        [ExportSection('Only section', [
            ExportParagraph('ASCII body with symbols Δ × − – → · ±.', 'body'),
            ExportParagraph('segreport report --flag', 'command'),
        ])],
        'Explicit footer', 'Figure',
    )
    data = export_pdf.render_pdf(doc, fonts)
    assert data.startswith(b'%PDF-')
    reader = PdfReader(io.BytesIO(data))
    text = _norm('\n'.join(p.extract_text() or '' for p in reader.pages))
    assert 'Explicit font report' in text and 'ASCII body with symbols' in text
    assert 'segreport report --flag' in text


def test_resolve_explicit_missing_or_invalid_font_raises_export_error(tmp_path):
    missing = tmp_path / 'no_such_font.ttf'
    with pytest.raises(ExportError) as exc:
        export_pdf.resolve_pdf_font('en', missing)
    msg = str(exc.value)
    assert 'cannot be loaded' in msg.lower()
    assert '.ttf' in msg and '--pdf-font' in msg

    garbage = tmp_path / 'broken.ttf'
    garbage.write_bytes(b'this is definitely not a TrueType font' * 8)
    with pytest.raises(ExportError) as exc:
        export_pdf.resolve_pdf_font('en', garbage)
    msg = str(exc.value)
    assert 'cannot be loaded' in msg.lower()
    assert '.ttf' in msg and '--pdf-font' in msg
    assert 'TTFError' not in msg or 'cannot be loaded' in msg

    # A TrueType collection must be rejected with an actionable message, not a raw exception.
    ttc = tmp_path / 'collection.ttc'
    ttc.write_bytes(b'ttcf' + b'\x00' * 128)
    with pytest.raises(ExportError) as exc:
        export_pdf.resolve_pdf_font('en', ttc)
    assert 'cannot be loaded' in str(exc.value).lower() and '.ttf' in str(exc.value)

    directory = tmp_path / 'a_directory.ttf'
    directory.mkdir()
    with pytest.raises(ExportError):
        export_pdf.resolve_pdf_font('en', directory)


def test_resolve_zh_without_any_cjk_candidate_raises_export_error(monkeypatch):
    monkeypatch.setattr(export_pdf, 'CJK_FONT_CANDIDATES', ())
    with pytest.raises(ExportError) as exc:
        export_pdf.resolve_pdf_font('zh')
    msg = str(exc.value)
    assert 'CJK' in msg and '--pdf-font' in msg and '.ttf' in msg
    # English does not require a CJK font to resolve.
    en = export_pdf.resolve_pdf_font('en')
    assert en.regular.path.name == 'DejaVuSerif.ttf'


def test_auto_zh_skips_unloadable_candidates(tmp_path, monkeypatch):
    bad = tmp_path / 'corrupt_candidate.ttf'
    bad.write_bytes(b'not a font')
    # No real candidate remains: corrupt file is skipped and the error is the missing-CJK one.
    monkeypatch.setattr(export_pdf, 'CJK_FONT_CANDIDATES', ((str(bad), None), (str(tmp_path / 'absent.ttf'), None)))
    with pytest.raises(ExportError) as exc:
        export_pdf.resolve_pdf_font('zh')
    assert 'CJK' in str(exc.value) and '--pdf-font' in str(exc.value)


def test_explicit_font_missing_glyphs_raise_export_error_with_characters():
    fonts = export_pdf.resolve_pdf_font('en', _dejavu('DejaVuSerif.ttf'))
    # 1) Missing Chinese in title/body.
    doc = ExportDocument(
        'report', 'zh', 'report', '中文标题测试', 'Subtitle', 'segreport', [], None, '', [],
        [ExportSection('1', [ExportParagraph('正文包含中文。', 'body')])], 'footer', '图',
    )
    with pytest.raises(ExportError) as exc:
        export_pdf.render_pdf(doc, fonts)
    msg = str(exc.value)
    assert '中' in msg and '--pdf-font' in msg and '.ttf' in msg and 'missing' in msg.lower()

    # 2) Missing glyph only in a footer is still detected before producing PDF bytes.
    def make(footer='plain footer', blocks=None, warnings=None, caption=None):
        blocks = blocks if blocks is not None else [ExportParagraph('ASCII only body.', 'body')]
        return ExportDocument(
            'report', 'en', 'report', 'ASCII title', 'Subtitle', 'segreport', [('k', 'v')], None, 'Warnings', warnings or [],
            [ExportSection('Section', blocks)], footer, 'Figure',
        )

    with pytest.raises(ExportError) as exc:
        export_pdf.render_pdf(make(footer='页脚中文'), fonts)
    assert '页' in str(exc.value) and '--pdf-font' in str(exc.value)
    # 3) Missing glyph in table cell / figure caption is detected as well.
    with pytest.raises(ExportError) as exc:
        export_pdf.render_pdf(make(blocks=[ExportTable(headers=['a', 'b'], rows=[['ok', '单元']])]), fonts)
    assert '单' in str(exc.value)
    with pytest.raises(ExportError) as exc:
        export_pdf.render_pdf(make(blocks=[ExportFigure(png=_png((1, 2, 3)), alt='x', caption='check ✓ glyph')]), fonts)
    assert '✓' in str(exc.value)


def test_en_document_falls_back_to_cjk_for_chinese_text():
    fonts = export_pdf.resolve_pdf_font('en')
    if not fonts.fallbacks:
        pytest.skip('no auto-detected CJK fallback on this machine')
    doc = ExportDocument(
        'report', 'en', 'report', 'English title', 'Subtitle', 'segreport', [], None, '', [],
        [ExportSection('1 English section', [
            ExportParagraph('Patient 中文案例名 with Δ × − → · ± symbols.', 'body'),
            ExportParagraph('segreport report --out "F:/数据/结果" --export pdf', 'command'),
        ])],
        'footer', 'Figure',
    )
    data = export_pdf.render_pdf(doc, fonts)
    reader = PdfReader(io.BytesIO(data))
    text = _norm('\n'.join(p.extract_text() or '' for p in reader.pages))
    assert '中文案例名' in text
    assert 'Patient' in text and 'symbols.' in text
    assert 'Δ × − → · ±' in text
    assert 'F:/数据/结果' in text


# ---------------------------------------------------------------------------
# Handmade document rendering (English + Chinese)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_handmade_pdf_structure_metadata_text_and_footer(lang):
    doc, fonts, data = _render_sample(lang)
    assert isinstance(data, bytes)
    assert data.startswith(b'%PDF-')
    assert data.rstrip().endswith(b'%%EOF')
    assert b'%%EOF' in data[-2048:]

    reader = PdfReader(io.BytesIO(data))
    assert len(reader.pages) >= 4
    meta = reader.metadata
    assert meta.title == doc.title
    assert meta.author == 'segreport'
    assert meta.creator == 'segreport'
    assert meta.subject == doc.subtitle

    texts = [p.extract_text() or '' for p in reader.pages]
    full = '\n'.join(texts)
    norm = _norm(full)
    compact = _compact(full)

    # Title/subtitle/brand/metadata and HTML-like user text is escaped, not swallowed.
    assert _compact(doc.title) in compact
    assert _compact(doc.subtitle) in compact
    assert 'segreport · ' in norm
    assert '2026-01-02T03:04:05+00:00' in norm
    assert 'nested_directory/nested_directory' in norm
    assert '1 × 1 × 2.5 mm' in norm
    assert '<b>not bold</b> & raw ampersand <tag attr="x">' in norm
    assert 'Body with markup-like' in norm
    assert 'Second line after newline.' in norm
    if lang == 'en':
        assert 'Mixed-script fallback: 中文案例名 stays visible.' in norm
    else:
        assert '正文：混合 English and 中文，符号 Δ × − – → · ± ≤ ≥。' in norm
    assert 'Warm <note> & 提示 with symbols ±.' in norm
    assert 'Inline warning paragraph <warn> & ok.' in norm
    assert 'Warm note <b>&amp;</b> with' in norm or '说明：浅暖底提示 <note> &' in norm
    assert 'First warning <warn> & missing' in norm or '第一条警告：<warn> & 缺少' in norm
    assert 'WARN_END_MARKER' in norm
    assert 'Subheading <label> & 1' in norm or '子标题 <label> & 1' in norm
    assert 'Ordered <item> & one' in norm
    assert 'Ordered second item with enough words to wrap' in norm
    assert 'incomplete' not in norm  # sanity: no accidental truncation marker
    assert 'Bullet <one> & alpha' in norm and 'Bullet beta' in norm
    # Ordered list retains visible numbers and all items.
    for n in ('1.', '2.', '3.'):
        assert n in norm
    assert 'Ordered third item' in norm
    # Symbols and mixed-script extraction.
    for ch in 'Δ×−–→·±≤≥':
        assert ch in norm, ch
    if lang == 'zh':
        assert '手造 PDF 报告：<报告> & Δ' in norm
        assert '混合 English and 中文' in norm
        assert '子标题 <label> & 1' in norm
    # Generated-text validation must not count invisible/whitespace-only things as missing glyphs.
    assert 'ORPHAN_EMPTY_SECTION' not in norm
    assert 'ORPHAN_WHITESPACE_SECTION' not in norm

    # Command block preserves start/end even when it wraps many times.
    assert '"F:/data/<draft> & more"' in norm
    assert '--tail-marker' in norm
    assert '--export' not in norm  # not present in this handmade command

    # Long footer is present in full on every portrait and landscape page.
    footer_compact = _compact(doc.footer)
    for i, txt in enumerate(texts):
        compact_page = _compact(txt)
        assert footer_compact in compact_page, f'footer missing/truncated on page {i + 1}'
    if lang == 'zh':
        assert '页脚结束标记' in norm
    else:
        assert 'FOOTER-END-MARKER' in norm

    # Page numbers on every page in the document language.
    for i, txt in enumerate(texts):
        label = f'第 {i + 1} 页' if lang == 'zh' else f'page {i + 1}'
        assert label in _norm(txt), f'page label {label!r} missing on page {i + 1}'

    # Every font resource is an embedded TrueType subset (no Helvetica fallback for visible text).
    fonts_found = _embedded_font_names(reader)
    assert fonts_found, 'no font resources found'
    assert all(embedded for _, embedded in fonts_found), fonts_found
    names = [n for n, _ in fonts_found]
    assert not any('Helvetica' in n for n in names), names
    if lang == 'en':
        assert any('DejaVuSerif' in n for n in names)
    else:
        # A full-coverage CJK face (macOS Arial Unicode) can render every
        # character alone, so DejaVu is a fallback here, not a requirement.
        assert any('DejaVu' not in n for n in names), names


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_handmade_tables_landscape_repeat_headers_and_no_truncation(lang):
    doc, fonts, data = _render_sample(lang)
    reader = PdfReader(io.BytesIO(data))
    texts = [p.extract_text() or '' for p in reader.pages]
    dims = [(float(p.mediabox.width), float(p.mediabox.height)) for p in reader.pages]
    # All pages are A4 in either orientation.
    for w, h in dims:
        assert sorted((round(w, 1), round(h, 1))) == [595.3, 841.9], (w, h)

    # Cover and Overview are portrait; wide-table pages are landscape; closing returns to portrait.
    def page_with(marker: str) -> int:
        for i, txt in enumerate(texts):
            if marker in _norm(txt) or marker in _compact(txt):
                return i
        raise AssertionError(f'marker not found: {marker}')

    p_cover = 0
    p_overview = page_with('OVERVIEW_PORTRAIT_MARKER')
    p_wide = page_with('WIDE_LANDSCAPE_MARKER')
    p_close = page_with('CLOSING_PORTRAIT_MARKER')
    assert dims[p_cover][0] < dims[p_cover][1]
    assert dims[p_overview][0] < dims[p_overview][1]
    assert dims[p_wide][0] > dims[p_wide][1]
    assert dims[p_close][0] < dims[p_close][1]

    norm_wide = _norm(texts[p_wide])
    # 12-column summary table: every header and value remains visible/extractable on the landscape page.
    for h in _wide_headers(lang):
        assert h in norm_wide, h
    for value in ('0.9123', '0.8456', '+0.0667', '[-0.1234, +0.2568]', '7', '9', '11', '13', '15', '17'):
        assert value in norm_wide, value

    # 14-column long table: 70 rows, headers repeated on each landscape page, values intact.
    table_pages = [i for i, txt in enumerate(texts) if re.search(r'row_\d{3}', txt)]
    assert len(table_pages) >= 2
    # The wide section's first landscape page may hold only the 12-column table;
    # the 14-column table starts on it or on the following landscape page.
    assert p_wide <= table_pages[0]
    for i in table_pages:
        assert dims[i][0] > dims[i][1], f'table page {i + 1} is not landscape'
        ptxt = _norm(texts[i])
        assert 'Undefined reasons' in ptxt or '未定义原因' in ptxt, f'header not repeated on page {i + 1}'
        assert 'Case' in ptxt or '案例' in ptxt
    all_rows = re.findall(r'row_\d{3}', '\n'.join(texts))
    assert len(all_rows) == 70
    assert set(all_rows) == {f'row_{i:03d}' for i in range(70)}
    last_page = _norm(texts[table_pages[-1]])
    for value in ('row_069', '1069', '969', '569', '119', '0.5690', '0.4690', '0.6690', '0.7690', '1.6900', '0.1690', 'note_69'):
        assert value in last_page, value
    assert 'note_00' in _norm(texts[table_pages[0]])

    # Small portrait summary table values/escaping remain intact.
    norm_overview = _norm('\n'.join(texts[: p_wide] if p_wide > p_overview else texts[p_overview:p_wide]))
    assert '<cell> & value' in norm_overview
    for value in ('0.9231', '0.0123', '0.9000–0.9462', '1.2345', '0.4567', '0.8000–1.9000', '-0.1234', '0.0000'):
        assert value in norm_overview, value


# ---------------------------------------------------------------------------
# Figures: single, A/B pair, numbering, notes, empty captions
# ---------------------------------------------------------------------------


def test_figures_embedded_and_numbered_with_captions_notes():
    fonts, data = _render_figures()
    assert data.startswith(b'%PDF-') and data.rstrip().endswith(b'%%EOF')
    reader = PdfReader(io.BytesIO(data))
    texts = [p.extract_text() or '' for p in reader.pages]
    texts_norm = [_norm(t) for t in texts]
    # Cover page has no images; the gallery starts on page 2.
    assert len(reader.pages) == 3
    assert len(reader.pages[0].images) == 0
    # Page 2 holds the single + paired figure: 1 + 2 = 3 separately embedded images.
    assert len(reader.pages[1].images) == 3
    # Page 3 holds the figure with an empty caption: still embedded and still numbered.
    assert len(reader.pages[2].images) == 1

    p2 = texts_norm[1]
    p3 = texts_norm[2]
    # Global figure numbering and escaped/unicode captions.
    assert 'Figure 1. Solo <one> & Δ → μ ± σ' in p2
    assert 'Single note μ ± σ.' in p2
    assert 'Figure 2. Paired A 0.8123 → B 0.7456; ΔDSC = −0.0667' in p2
    # Paired notes preserve both halves, under their respective A/B labels.
    assert 'A: slice 1 of 4' in p2 and 'B: slice 2 of 4' in p2
    # Bold A/B labels appear; order A before B before the shared caption.
    assert p2.index('A: slice 1 of 4') < p2.index('B: slice 2 of 4') < p2.index('Figure 2.')
    # Empty caption still shows only the number, and does not invent a caption.
    assert 'Figure 3.' in p3
    assert 'Figure 4.' not in p2 and 'Figure 4.' not in p3
    assert 'Figure footer' in p2 and 'Figure footer' in p3

    # All fonts used by image/caption pages are embedded subsets too.
    fonts_found = _embedded_font_names(reader)
    assert fonts_found and all(embedded for _, embedded in fonts_found)


def test_empty_document_still_yields_single_page_pdf():
    fonts = export_pdf.resolve_pdf_font('en')
    doc = ExportDocument('report', 'en', 'report', '', '', '', [], None, '', [], [], 'Empty document footer', 'Figure')
    data = export_pdf.render_pdf(doc, fonts)
    assert data.startswith(b'%PDF-') and data.rstrip().endswith(b'%%EOF')
    reader = PdfReader(io.BytesIO(data))
    assert len(reader.pages) == 1
    text = _norm(reader.pages[0].extract_text() or '')
    assert 'Empty document footer' in text
    assert 'page 1' in text


def test_gallery_subheading_stays_on_same_page_as_its_figure():
    """A gallery subheading near the page bottom must move with its whole figure group.

    Regression: ReportLab's keepWithNext refuses to bind to a KeepTogether, so
    the heading used to stay alone at the bottom of page 1 while its image and
    caption moved to page 2.
    """
    colors = [(40, 80, 150), (150, 80, 40), (60, 130, 90), (110, 70, 160)]
    blocks = []
    for i, color in enumerate(colors):
        blocks.append(ExportHeading(f'Gallery subheading {i + 1}'))
        blocks.append(ExportFigure(
            png=_png(color, i + 1, size=(360, 280)),
            alt=f'gallery image {i + 1}',
            caption=f'Gallery caption {i + 1}',
        ))
    doc = ExportDocument(
        'report', 'en', 'gallery', 'Gallery pagination check', '', '', [], None, '', [],
        [ExportSection('Worst cases', blocks)], 'Gallery footer', 'Figure',
    )
    fonts = export_pdf.resolve_pdf_font('en')
    data = export_pdf.render_pdf(doc, fonts)
    reader = PdfReader(io.BytesIO(data))
    texts = [_norm(p.extract_text() or '') for p in reader.pages]
    # Page 1 is the cover; each figure group is 360pt wide -> 280pt tall plus
    # heading/caption (~325pt): two groups fit on the first content page and
    # the remaining two have to start a fresh page.
    assert len(reader.pages) == 3
    for i in range(1, len(colors) + 1):
        heading_pages = [idx for idx, text in enumerate(texts) if f'Gallery subheading {i}' in text]
        caption_pages = [idx for idx, text in enumerate(texts) if f'Gallery caption {i}' in text]
        assert len(heading_pages) == 1 and len(caption_pages) == 1
        assert heading_pages[0] == caption_pages[0], (
            f'gallery subheading {i} is orphaned on page {heading_pages[0] + 1} '
            f'while its figure/caption is on page {caption_pages[0] + 1}'
        )
        assert len(reader.pages[heading_pages[0]].images) >= 1
    # First two groups share content page 1 (physical page 2).
    assert 'Gallery subheading 1' in texts[1] and 'Gallery caption 1' in texts[1]
    assert 'Gallery subheading 2' in texts[1] and 'Gallery caption 2' in texts[1]
    # The third heading must not trail at the bottom of content page 1: it
    # starts content page 2 (physical page 3) together with its image/caption.
    assert 'Gallery subheading 3' not in texts[1]
    assert 'Gallery subheading 3' in texts[2] and 'Gallery caption 3' in texts[2]
    assert 'Gallery subheading 4' in texts[2] and 'Gallery caption 4' in texts[2]


def test_oversized_gallery_group_falls_back_to_splittable_flows():
    """Very tall groups must degrade to raw flows without LayoutError or orphan heading."""
    huge_caption = 'Long gallery caption sentence that wraps across many lines. ' * 60
    doc = ExportDocument(
        'report', 'en', 'gallery', 'Oversized gallery', '', '', [], None, '', [],
        [ExportSection('Tall gallery', [
            ExportHeading('Tall group subheading'),
            ExportFigure(png=_png((20, 100, 160), 1, size=(360, 360)), alt='tall', caption=huge_caption),
            ExportParagraph('AFTER_TALL_GALLERY_MARKER', 'body'),
        ])], 'Tall footer', 'Figure',
    )
    fonts = export_pdf.resolve_pdf_font('en')
    data = export_pdf.render_pdf(doc, fonts)  # must not raise LayoutError / UnboundLocalError
    assert data.startswith(b'%PDF-') and data.rstrip().endswith(b'%%EOF')
    reader = PdfReader(io.BytesIO(data))
    texts = [_norm(p.extract_text() or '') for p in reader.pages]
    assert len(reader.pages) >= 3  # heading+360pt image, then long caption split, then trailing paragraph
    heading_pages = [idx for idx, text in enumerate(texts) if 'Tall group subheading' in text]
    assert len(heading_pages) == 1
    # Heading is bound to its first raw figure flowable (the image), never left alone.
    assert len(reader.pages[heading_pages[0]].images) >= 1
    assert 'Long gallery caption sentence' in '\n'.join(texts)
    assert 'AFTER_TALL_GALLERY_MARKER' in '\n'.join(texts)


def test_summary_notes_stay_with_their_label_table_at_page_boundary():
    """Regression: each label's summary note must move with its heading and table.

    Real multi-label DICOM trial input (4 segments, one case) filled the first
    summary page with all four heading+table pairs, then left the fourth label's
    warm note box alone on the next page. The summary builder emits
    heading/table/note triples, so the note is part of that label's block.
    """
    headers = ['Metric', 'Mean', 'SD', '95% CI (bootstrap)', 'n defined', 'n undefined']
    metric_names = ['DSC', 'IoU', 'Precision', 'Recall', 'HD95', 'ASD']
    blocks = [ExportParagraph('Per-label statistics over cases.', 'muted')]
    for group in range(1, 5):
        blocks.append(ExportHeading(f'Summary label group {group} - Cases: 1'))
        blocks.append(ExportTable(
            headers=headers,
            rows=[[name, '1.0000', '0.0000', '0.0000-1.0000', '1', '0'] for name in metric_names],
        ))
        blocks.append(ExportParagraph(f'LABEL_NOTE_MARKER_{group}: empty GT 0; empty predictions 0', 'note'))
    doc = ExportDocument(
        'report', 'en', 'summary_notes', 'Summary notes pagination check', '', '', [], None, '', [],
        [ExportSection('Summary', blocks)], 'Summary footer', 'Figure',
    )
    data = export_pdf.render_pdf(doc, export_pdf.resolve_pdf_font('en'))
    reader = PdfReader(io.BytesIO(data))
    texts = [_norm(p.extract_text() or '') for p in reader.pages]
    # The first content page fills up before the last label group: at least the
    # cover and two content pages are needed, so the boundary case is exercised.
    assert len(reader.pages) >= 3
    for group in range(1, 5):
        heading_pages = [idx for idx, text in enumerate(texts) if f'Summary label group {group} - Cases: 1' in text]
        note_pages = [idx for idx, text in enumerate(texts) if f'LABEL_NOTE_MARKER_{group}:' in text]
        assert len(heading_pages) == 1 and len(note_pages) == 1
        assert heading_pages[0] == note_pages[0], (
            f'summary note for label group {group} is orphaned on page {note_pages[0] + 1} '
            f'while its heading/table are on page {heading_pages[0] + 1}'
        )
        # The table's last row metric is on the same page as the heading and note.
        assert 'empty GT 0; empty predictions 0' in texts[note_pages[0]]

def test_render_rejects_bad_figures_and_bad_fonts_object():
    fonts = export_pdf.resolve_pdf_font('en')
    bad = ExportDocument(
        'report', 'en', 'report', 'Bad image', '', '', [], None, '', [],
        [ExportSection('S', [ExportFigure(png=b'not a png', alt='x', caption='c')])], '', 'Figure',
    )
    with pytest.raises(ExportError):
        export_pdf.render_pdf(bad, fonts)
    with pytest.raises(ExportError):
        export_pdf.render_pdf(bad, None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Real integration: report and compare, en + zh
# ---------------------------------------------------------------------------


def _report_cases():
    gt = np.zeros((24, 24), dtype=np.int64)
    gt[4:16, 4:18] = 1
    gt[2:5, 20:23] = 2
    good = gt.copy()
    under = gt.copy()
    under[4:10, 4:18] = 0
    empty = np.zeros((24, 24), dtype=np.int64)
    fp = np.zeros((24, 24), dtype=np.int64)
    fp[12:20, 12:20] = 1
    return {
        'case_good': (gt.copy(), good.copy()),
        'case_under': (gt.copy(), under.copy()),
        'case_empty_gt': (empty.copy(), fp.copy()),
        'case_both_empty': (empty.copy(), empty.copy()),
    }


def _compare_cases():
    gt = np.zeros((24, 24), dtype=np.int64)
    gt[4:16, 4:18] = 1
    gt[2:5, 20:23] = 2
    good = gt.copy()
    under = gt.copy()
    under[4:10, 4:18] = 0
    empty = np.zeros((24, 24), dtype=np.int64)
    fp = np.zeros((24, 24), dtype=np.int64)
    fp[12:20, 12:20] = 1
    a = {
        'case_good': (gt.copy(), good.copy()),
        'case_under': (gt.copy(), under.copy()),
        'case_empty_gt': (empty.copy(), fp.copy()),
        'case_both_empty': (empty.copy(), empty.copy()),
    }
    b = {
        'case_good': (gt.copy(), under.copy()),
        'case_under': (gt.copy(), good.copy()),
        'case_empty_gt': (empty.copy(), empty.copy()),
        'case_both_empty': (empty.copy(), fp.copy()),
    }
    return a, b


@pytest.fixture(scope='module')
def real_exports(tmp_path_factory):
    root = tmp_path_factory.mktemp('pdf_real')
    data = root / 'data'
    report_gt, report_pred = write_png_pair(data / 'report', _report_cases())
    a_cases, b_cases = _compare_cases()
    gt_a, pred_a = write_png_pair(data / 'cmp_a', a_cases)
    _, pred_b = write_png_pair(data / 'cmp_b', b_cases)
    # gt_a and cmp_b gt are byte-identical copies of the same masks.
    result: dict[str, dict] = {}
    for lang in ('en', 'zh'):
        report_out = root / lang / 'report_out'
        report_paths = run_report(RunConfig(
            gt_dir=report_gt, pred_dir=report_pred, out_dir=report_out,
            labels=(1, 2), spacing=(0.5, 0.5), top_k=2, bootstrap=100, seed=0,
            lang=lang, export_formats=('pdf',),
        ))
        compare_out = root / lang / 'compare_out'
        compare_paths = run_compare(CompareConfig(
            gt_dir=gt_a, pred_a_dir=pred_a, pred_b_dir=pred_b, out_dir=compare_out,
            labels=(1, 2), spacing=(0.5, 0.5), top_k=1, bootstrap=100, seed=0,
            lang=lang, export_formats=('pdf',),
        ))
        result[lang] = {
            'report_pdf': Path(report_paths['report_pdf']),
            'compare_pdf': Path(compare_paths['compare_pdf']),
            'report_json': json.loads((report_out / 'metrics.json').read_text(encoding='utf-8')),
            'compare_json': json.loads((compare_out / 'compare.json').read_text(encoding='utf-8')),
            'root': root,
        }
    return result


def _fmt4(value) -> str:
    return DASH if value is None else f'{float(value):.4f}'


def _fmt_signed(value) -> str:
    if value is None:
        return DASH
    v = float(value)
    return '0.0000' if v == 0.0 else f'{v:+.4f}'


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_real_report_pdf_en_zh(real_exports, lang):
    item = real_exports[lang]
    pdf_path: Path = item['report_pdf']
    data_json = item['report_json']
    assert pdf_path.is_file() and pdf_path.name == 'report.pdf'
    raw = pdf_path.read_bytes()
    assert raw.startswith(b'%PDF-') and raw.rstrip().endswith(b'%%EOF')
    assert len(raw) > 20_000

    reader = PdfReader(str(pdf_path))
    t = i18n.get_strings(lang)
    texts = [p.extract_text() or '' for p in reader.pages]
    full = '\n'.join(texts)
    norm = _norm(full)
    compact = _compact(full)
    assert len(reader.pages) >= 6
    assert _compact(t['title']) in compact
    assert t['summary'] in norm
    assert t['per_case'] in norm

    # Summary table values agree with metrics.json (means, SD, CI, counts).
    for label, summary in data_json['summary'].items():
        assert f"{t['label']} {label}" in norm
        for key, metric in summary['metrics'].items():
            if metric['mean'] is not None:
                assert _fmt4(metric['mean']) in norm, (label, key, 'mean')
            if metric['sd'] is not None:
                assert _fmt4(metric['sd']) in norm, (label, key, 'sd')
            if metric['ci_low'] is not None and metric['ci_high'] is not None:
                assert f"{_fmt4(metric['ci_low'])}–{_fmt4(metric['ci_high'])}" in norm, (label, key, 'ci')
            assert str(metric['n_undefined']) in norm
    # Per-case table values are present on a landscape page.
    landscape = [i for i, p in enumerate(reader.pages) if float(p.mediabox.width) > float(p.mediabox.height)]
    portrait = [i for i, p in enumerate(reader.pages) if float(p.mediabox.width) < float(p.mediabox.height)]
    assert landscape and portrait
    per_case_pages = [i for i in landscape if 'row' not in texts[i] and _norm(texts[i]).find(t['case']) != -1 and t['undefined_reasons'] in _norm(texts[i])]
    assert per_case_pages, 'landscape per-case table page not found'
    pc_text = _norm('\n'.join(texts[i] for i in per_case_pages))
    for case in data_json['cases']:
        assert case['case_id'] in pc_text
        if case['dsc'] is not None:
            assert _fmt4(case['dsc']) in pc_text
    assert t['undefined_reasons'] in pc_text

    # Figures/tables were really embedded (charts + worst-case overlays).
    assert sum(len(p.images) for p in reader.pages) >= 4

    # Footer on every page.
    footer = t['footer'].format(version=data_json['tool']['version'])
    for i, txt in enumerate(texts):
        assert _compact(footer) in _compact(txt), f'footer missing on page {i + 1}'
    # Embedded subset fonts only, and a CJK face for Chinese.
    fonts_found = _embedded_font_names(reader)
    assert fonts_found and all(embedded for _, embedded in fonts_found), fonts_found
    names = [n for n, _ in fonts_found]
    assert not any('Helvetica' in n for n in names), names
    if lang == 'zh':
        assert '分割评测报告' in norm
        assert '摘要' in norm and '图 1.' in norm
        assert any('DejaVu' not in n for n in names), names
    else:
        assert 'Segmentation Evaluation Report' in norm
        assert 'Figure 1.' in norm


@pytest.mark.parametrize('lang', ['en', 'zh'])
def test_real_compare_pdf_en_zh(real_exports, lang):
    item = real_exports[lang]
    pdf_path: Path = item['compare_pdf']
    data_json = item['compare_json']
    assert pdf_path.is_file() and pdf_path.name == 'compare.pdf'
    raw = pdf_path.read_bytes()
    assert raw.startswith(b'%PDF-') and raw.rstrip().endswith(b'%%EOF')
    assert len(raw) > 20_000

    reader = PdfReader(str(pdf_path))
    t = {**i18n.get_strings(lang), **i18n.get_compare_strings(lang)}
    texts = [p.extract_text() or '' for p in reader.pages]
    full = '\n'.join(texts)
    norm = _norm(full)
    compact = _compact(full)
    assert len(reader.pages) >= 5
    assert _compact(t['title']) in compact
    assert t['summary'] in norm
    assert t['pairs_title'] in norm

    # Summary table values agree with compare.json.
    for label, summary in data_json['summary'].items():
        assert f"{t['label']} {label}" in norm
        for key, metric in summary['metrics'].items():
            for field in ('mean_a', 'mean_b'):
                if metric[field] is not None:
                    assert _fmt4(metric[field]) in norm, (label, key, field)
            if metric['mean_delta'] is not None:
                assert _fmt_signed(metric['mean_delta']) in norm, (label, key, 'delta')
            if metric['ci_low'] is not None and metric['ci_high'] is not None:
                ci = f"[{_fmt_signed(metric['ci_low'])}, {_fmt_signed(metric['ci_high'])}]"
                assert ci in norm, (label, key, ci)
    # Paired per-case rows and deltas from JSON are present on landscape pages.
    for pair in data_json['pairs']:
        assert pair['case_id'] in norm
        for side in ('a', 'b'):
            val = pair[side]['dsc']
            if val is not None:
                assert _fmt4(val) in norm
        if pair['delta']['dsc'] is not None:
            assert _fmt_signed(pair['delta']['dsc']) in norm

    landscape = [i for i, p in enumerate(reader.pages) if float(p.mediabox.width) > float(p.mediabox.height)]
    portrait = [i for i, p in enumerate(reader.pages) if float(p.mediabox.width) < float(p.mediabox.height)]
    assert len(landscape) >= 2, 'compare summary and pairs sections must both be landscape'
    assert portrait
    # Both landscape pages carry the footer and page number.
    for i in landscape:
        assert _compact(t['footer'].format(version=data_json['tool']['version'])) in _compact(texts[i])
        assert (f'第 {i + 1} 页' if lang == 'zh' else f'page {i + 1}') in norm

    # Gallery pairs embed both A and B images; multiple pairs paginate naturally.
    total_images = sum(len(p.images) for p in reader.pages)
    assert total_images >= 4
    assert any(len(p.images) >= 2 for p in reader.pages)
    # Shared captions with A→B values and delta are present.
    assert any('→ B' in _norm(t) and 'ΔDSC' in _norm(t) for t in texts if t)
    fonts_found = _embedded_font_names(reader)
    assert fonts_found and all(embedded for _, embedded in fonts_found), fonts_found
    names = [n for n, _ in fonts_found]
    assert not any('Helvetica' in n for n in names), names
    if lang == 'zh':
        assert '分割结果对比报告' in norm
        assert '退化案例' in norm and '图 1.' in norm
        assert any('DejaVu' not in n for n in names), names
    else:
        assert 'Model Comparison Report' in norm
        assert 'Degradation cases' in norm and 'Figure 1.' in norm
