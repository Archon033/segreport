from __future__ import annotations

"""Native, editable DOCX rendering for segreport export documents.

python-docx is imported lazily inside render_docx so importing the core
package (or this module) never requires the optional dependency.

The renderer only consumes segreport.report.export_model blocks; it never
recomputes metrics. All wording, numbers and captions come from the localized
export document built from the HTML report view.
"""

import io
import re
import struct
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .export_model import ExportDocument

# --- palette (warm technical-paper look) ---------------------------------
INK = '1C1917'
ACCENT = '8A2F1F'
MUTED = '6B625A'
RULE = 'D9D0C1'
HEADER_FILL = 'F4EEE2'
NOTE_FILL = 'F4EEE2'
NOTE_BORDER = 'D8CCB8'
WARN_FILL = 'FBEFE4'
WARN_BORDER = 'D9AE92'
WARN_ACCENT = 'C07A4A'
CODE_FILL = 'F0EBE1'
CODE_BORDER = 'D8CCB8'
ZEBRA_FILL = 'FAF7F0'
SERIF = 'Georgia'
MONO = 'Consolas'
EAST_ASIA = 'SimSun'

# OOXML child order (Word is strict about schema order inside property elements).
_W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def _w(tag: str) -> str:
    return '{%s}%s' % (_W, tag)


PPR_ORDER = [_w(t) for t in (
    'pStyle', 'keepNext', 'keepLines', 'pageBreakBefore', 'framePr', 'widowControl', 'numPr',
    'suppressLineNumbers', 'pBdr', 'shd', 'tabs', 'suppressAutoHyphens', 'kinsoku', 'wordWrap',
    'overflowPunct', 'topLinePunct', 'autoSpaceDE', 'autoSpaceDN', 'bidi', 'adjustRightInd',
    'snapToGrid', 'spacing', 'ind', 'contextualSpacing', 'mirrorIndents', 'suppressOverlap', 'jc',
    'textDirection', 'textAlignment', 'textboxTightWrap', 'outlineLvl', 'divId', 'cnfStyle', 'rPr',
    'sectPr', 'pPrChange',
)]
RPR_ORDER = [_w(t) for t in (
    'rStyle', 'rFonts', 'b', 'bCs', 'i', 'iCs', 'caps', 'smallCaps', 'strike', 'dstrike', 'outline',
    'shadow', 'emboss', 'imprint', 'noProof', 'snapToGrid', 'vanish', 'webHidden', 'color', 'spacing',
    'w', 'kern', 'position', 'sz', 'szCs', 'highlight', 'u', 'effect', 'bdr', 'shd', 'fitText',
    'vertAlign', 'rtl', 'cs', 'em', 'lang', 'eastAsianLayout', 'specVanish', 'oMath',
)]
TBLPR_ORDER = [_w(t) for t in (
    'tblStyle', 'tblpPr', 'tblOverlap', 'bidiVisual', 'tblStyleRowBandSize', 'tblStyleColBandSize',
    'tblW', 'jc', 'tblCellSpacing', 'tblInd', 'tblBorders', 'shd', 'tblLayout', 'tblCellMar',
    'tblLook', 'tblCaption', 'tblDescription',
)]
TRPR_ORDER = [_w(t) for t in (
    'cnfStyle', 'divId', 'gridBefore', 'gridAfter', 'wBefore', 'wAfter', 'cantSplit', 'trHeight',
    'tblHeader', 'tblCellSpacing', 'jc', 'hidden',
)]
TCPR_ORDER = [_w(t) for t in (
    'cnfStyle', 'tcW', 'gridSpan', 'hMerge', 'vMerge', 'tcBorders', 'shd', 'noWrap', 'tcMar',
    'textDirection', 'tcFitText', 'vAlign', 'hideMark', 'headers', 'cellIns', 'cellDel', 'cellMerge',
    'tcPrChange',
)]
PBDR_ORDER = [_w(t) for t in ('top', 'left', 'bottom', 'right', 'between', 'bar')]
TBLBORDERS_ORDER = [_w(t) for t in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')]
CELLMARGINS_ORDER = [_w(t) for t in ('top', 'left', 'bottom', 'right')]
TCBORDERS_ORDER = [_w(t) for t in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV', 'tl2br', 'tr2bl')]


# --- small pure helpers ----------------------------------------------------
def _display_width(text: object) -> int:
    """Approximate rendered width in half-em units (CJK counts double)."""
    total = 0
    for ch in str(text):
        total += 2 if ord(ch) >= 0x2E80 else 1
    return total


_TEXT_HEADER_MARKERS = ('reason', 'note', 'comment', 'description', 'undefined', '说明', '原因', '备注', '描述', '未定义')
_NUMERIC_RE = re.compile(r'^[+\-−]?[0-9.,%–—:()\s/]+$|^[—–\-]+$|^N/?A$')


def _looks_textual(header: str, values: list[str]) -> bool:
    head = str(header).strip().lower()
    if any(marker in head for marker in _TEXT_HEADER_MARKERS):
        return True
    nonempty = [str(v).strip() for v in values if str(v).strip() != '']
    if not nonempty:
        return False
    numeric = sum(1 for v in nonempty if _NUMERIC_RE.match(v))
    if numeric / len(nonempty) >= 0.6:
        return False
    long_text = sum(1 for v in nonempty if _display_width(v) >= 14)
    return long_text / len(nonempty) >= 0.5


def _column_widths(headers: list[str], rows: list[list[str]], total_cm: float) -> tuple[list[float], list[bool]]:
    """Return (column widths in cm, left-aligned flags) proportional to content."""
    cols = max([len(headers)] + [len(r) for r in rows]) if (headers or rows) else 0
    if cols == 0:
        return [], []
    weights: list[float] = []
    left_flags: list[bool] = []
    for c in range(cols):
        h = str(headers[c]) if c < len(headers) else ''
        vals = [str(r[c]) if c < len(r) else '' for r in rows]
        max_data = max((_display_width(v) for v in vals), default=0)
        head_width = min(_display_width(h), 24)
        weight = float(max(max_data, head_width, 3))
        left = (c == 0) or _looks_textual(h, vals)
        if left:
            weight = max(weight, 9.0)
        weight = min(weight, 46.0 if left else 14.0)
        weights.append(weight)
        left_flags.append(left)
    widths = [total_cm * w / sum(weights) for w in weights]
    # Guarantee every column is readable; take the difference from the wide ones.
    minimum = 0.82
    for _ in range(cols):
        short = [i for i, w in enumerate(widths) if w < minimum - 1e-9]
        if not short:
            break
        need = sum(minimum - widths[i] for i in short)
        donors = [i for i, w in enumerate(widths) if w > minimum + 0.2]
        if not donors:
            break
        pool = sum(widths[i] - minimum for i in donors)
        for i in short:
            widths[i] = minimum
        for i in donors:
            widths[i] -= need * (widths[i] - minimum) / pool
    return widths, left_flags


def _png_dimensions(blob: bytes) -> tuple[int, int] | None:
    try:
        if len(blob) < 24 or blob[:8] != b'\x89PNG\r\n\x1a\n':
            return None
        width, height = struct.unpack('>II', blob[16:24])
        if width <= 0 or height <= 0:
            return None
        return int(width), int(height)
    except Exception:
        return None


def _split_ab_note(note: str) -> tuple[str, str, str]:
    """Split 'A: ... · B: ...' into per-panel notes, or return a combined note."""
    text = str(note or '').strip()
    if not text:
        return '', '', ''
    parts = [p.strip() for p in text.split(' · ') if p.strip()]
    a = next((p for p in parts if p.startswith('A:')), '')
    b = next((p for p in parts if p.startswith('B:')), '')
    if a or b:
        return a, b, ''
    return '', '', text


def _looks_like_path(value: str) -> bool:
    return len(value) > 3 and bool(re.search(r'[\\/]', value)) and not value.startswith('http')


# --- renderer --------------------------------------------------------------
def render_docx(doc: ExportDocument) -> bytes:
    """Render an ExportDocument to native DOCX bytes using python-docx."""
    from docx import Document
    from docx.enum.section import WD_ORIENT, WD_SECTION
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    from .export_model import ExportBullets, ExportFigure, ExportHeading, ExportParagraph, ExportTable

    PAGE_W = 21.0
    PAGE_H = 29.7
    MARGIN = 2.0
    PORTRAIT_TEXT_W = PAGE_W - 2 * MARGIN          # 17.0 cm
    LANDSCAPE_TEXT_W = PAGE_H - 2 * MARGIN         # 25.7 cm
    CENTER = WD_ALIGN_PARAGRAPH.CENTER
    LEFT = WD_ALIGN_PARAGRAPH.LEFT
    RIGHT = WD_ALIGN_PARAGRAPH.RIGHT

    def rgb(hex_color: str) -> RGBColor:
        return RGBColor.from_string(hex_color)

    # ---- low level XML helpers
    def insert_ordered(parent, el, order):
        try:
            idx = order.index(el.tag)
        except ValueError:
            parent.append(el)
            return el
        for existing in parent:
            if existing is el:
                continue
            if existing.tag in order and order.index(existing.tag) > idx:
                existing.addprevious(el)
                return el
        parent.append(el)
        return el

    def upsert(parent, tag, order):
        for old in list(parent.findall(tag)):
            parent.remove(old)
        local = tag.rsplit('}', 1)[-1]
        el = OxmlElement('w:' + local)
        return insert_ordered(parent, el, order)

    def make(tag, attrs=None):
        el = OxmlElement(tag)
        for key, value in (attrs or {}).items():
            el.set(qn(key), str(value))
        return el

    def set_pbdr(pPr, edges):
        pBdr = upsert(pPr, _w('pBdr'), PPR_ORDER)
        for edge, spec in edges.items():
            val, sz, color, space = spec
            e = make('w:' + edge, {'w:val': val})
            if val != 'nil':
                e.set(qn('w:sz'), str(sz))
                e.set(qn('w:space'), str(space))
                e.set(qn('w:color'), color)
            insert_ordered(pBdr, e, PBDR_ORDER)

    def set_pshd(pPr, fill):
        shd = upsert(pPr, _w('shd'), PPR_ORDER)
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), fill)

    def set_wordwrap(pPr):
        el = upsert(pPr, _w('wordWrap'), PPR_ORDER)
        el.set(qn('w:val'), '1')

    def remove_children(parent, tags):
        for tag in tags:
            for el in list(parent.findall(_w(tag))):
                parent.remove(el)

    # ---- style helpers
    def force_rfonts(rPr, font):
        rFonts = rPr.get_or_add_rFonts()
        for attr in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):
            rFonts.attrib.pop(qn('w:' + attr), None)
        for attr in ('ascii', 'hAnsi', 'cs'):
            rFonts.set(qn('w:' + attr), font)
        rFonts.set(qn('w:eastAsia'), EAST_ASIA)
        return rFonts

    def sanitize_color(rPr):
        color = rPr.find(qn('w:color'))
        if color is not None:
            for attr in ('themeColor', 'themeShade', 'themeTint'):
                color.attrib.pop(qn('w:' + attr), None)

    def style_run(run, *, font=SERIF, size=None, color=None, bold=None, italic=None, char_spacing=None):
        run.font.name = font
        rPr = run._element.get_or_add_rPr()
        force_rfonts(rPr, font)
        if size is not None:
            run.font.size = Pt(size)
        if color is not None:
            run.font.color.rgb = rgb(color)
            sanitize_color(rPr)
        if bold is not None:
            run.font.bold = bold
        if italic is not None:
            run.font.italic = italic
        if char_spacing is not None:
            spacing = upsert(rPr, _w('spacing'), RPR_ORDER)
            spacing.set(qn('w:val'), str(int(char_spacing)))
        return run

    def write_text(paragraph, text, *, font=SERIF, size=10.5, color=INK, bold=None, italic=None):
        text = '' if text is None else str(text)
        lines = text.split('\n')
        for i, line in enumerate(lines):
            if i:
                br_run = paragraph.add_run()
                style_run(br_run, font=font, size=size, color=color, bold=bold, italic=italic)
                br_run.add_break()
            if line or len(lines) == 1:
                run = paragraph.add_run(line)
                style_run(run, font=font, size=size, color=color, bold=bold, italic=italic)

    def configure_style(style, *, font=SERIF, size=None, color=None, bold=None, italic=None,
                        strippable=()):
        rPr = style.element.get_or_add_rPr()
        force_rfonts(rPr, font)
        remove_children(rPr, strippable)
        if size is not None:
            style.font.size = Pt(size)
        if color is not None:
            style.font.color.rgb = rgb(color)
            sanitize_color(rPr)
        if bold is not None:
            style.font.bold = bold
        if italic is not None:
            style.font.italic = italic

    # ---- document setup ---------------------------------------------------
    document = Document()
    styles = document.styles
    styles_el = styles.element

    # Make the document defaults match the paper palette as well.
    defaults = styles_el.find(qn('w:docDefaults'))
    if defaults is not None:
        rpr_default = defaults.find(qn('w:rPrDefault'))
        if rpr_default is not None:
            rpr = rpr_default.find(qn('w:rPr'))
            if rpr is not None:
                rfonts = rpr.find(qn('w:rFonts'))
                if rfonts is not None:
                    for attr in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):
                        rfonts.attrib.pop(qn('w:' + attr), None)
                    for attr in ('ascii', 'hAnsi', 'cs'):
                        rfonts.set(qn('w:' + attr), SERIF)
                    rfonts.set(qn('w:eastAsia'), EAST_ASIA)

    # Normal: Georgia + SimSun, 10.5pt, comfortable leading.
    normal = styles['Normal']
    configure_style(normal, font=SERIF, size=10.5, color=INK)
    pf = normal.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(6)
    pf.line_spacing = 1.35

    # Title: dark serif, bold, 24pt, no default blue rule/letter spacing.
    title_style = styles['Title']
    remove_children(title_style.element.get_or_add_pPr(), ('pBdr', 'contextualSpacing'))
    configure_style(title_style, font=SERIF, size=24, color=INK, bold=True, strippable=('spacing', 'kern'))
    pf = title_style.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(4)
    pf.line_spacing = 1.05
    pf.keep_with_next = True

    # Subtitle: normal italic serif (remove the template's outline numbering).
    subtitle_style = styles['Subtitle']
    remove_children(subtitle_style.element.get_or_add_pPr(), ('numPr',))
    configure_style(subtitle_style, font=SERIF, size=11.5, color=MUTED, bold=False, italic=True, strippable=('spacing',))
    pf = subtitle_style.paragraph_format
    pf.space_before = Pt(2)
    pf.space_after = Pt(10)
    pf.line_spacing = 1.15
    pf.keep_with_next = True

    # Heading 1: 16pt bold serif with a fine bottom rule, outline level kept.
    h1 = styles['Heading 1']
    configure_style(h1, font=SERIF, size=16, color=INK, bold=True, italic=False)
    pf = h1.paragraph_format
    pf.space_before = Pt(20)
    pf.space_after = Pt(8)
    pf.line_spacing = 1.1
    pf.keep_with_next = True
    pf.keep_together = True
    set_pbdr(h1.element.get_or_add_pPr(), {'bottom': ('single', 6, 'B8A992', 4)})

    # Heading 2: 12pt bold serif.
    h2 = styles['Heading 2']
    configure_style(h2, font=SERIF, size=12, color=INK, bold=True, italic=False)
    pf = h2.paragraph_format
    pf.space_before = Pt(12)
    pf.space_after = Pt(4)
    pf.line_spacing = 1.1
    pf.keep_with_next = True
    pf.keep_together = True

    # Caption: 9pt muted serif, not bold/blue.
    caption_style = styles['Caption']
    configure_style(caption_style, font=SERIF, size=9, color=MUTED, bold=False, italic=False)
    pf = caption_style.paragraph_format
    pf.space_before = Pt(3)
    pf.space_after = Pt(2)
    pf.line_spacing = 1.15

    # ---- core properties --------------------------------------------------
    props = document.core_properties
    lang = str(getattr(doc, 'lang', '') or 'en')
    props.title = str(doc.title or '')
    props.author = 'segreport'
    props.last_modified_by = 'segreport'
    props.subject = str(doc.subtitle or '')
    props.keywords = 'segreport; segmentation evaluation; ' + str(doc.kind or 'report')
    props.category = str(doc.kind or 'report')
    props.comments = str(doc.footer or 'Generated by segreport')
    props.language = 'zh-CN' if lang.lower().startswith('zh') else 'en-US'
    props.revision = 1

    # ---- page / section helpers ------------------------------------------
    def apply_page(section, landscape):
        if landscape:
            section.orientation = WD_ORIENT.LANDSCAPE
            section.page_width = Cm(PAGE_H)
            section.page_height = Cm(PAGE_W)
        else:
            section.orientation = WD_ORIENT.PORTRAIT
            section.page_width = Cm(PAGE_W)
            section.page_height = Cm(PAGE_H)
        section.left_margin = Cm(MARGIN)
        section.right_margin = Cm(MARGIN)
        section.top_margin = Cm(MARGIN)
        section.bottom_margin = Cm(MARGIN)
        section.header_distance = Cm(1.0)
        section.footer_distance = Cm(1.0)
        section.gutter = Cm(0)

    apply_page(document.sections[0], False)

    # ---- title block ------------------------------------------------------
    title_p = document.add_paragraph(style='Title')
    title_run = title_p.add_run(str(doc.title or ''))
    style_run(title_run, font=SERIF, size=24, color=INK, bold=True)

    if doc.subtitle:
        sub_p = document.add_paragraph(style='Subtitle')
        sub_run = sub_p.add_run(str(doc.subtitle))
        style_run(sub_run, font=SERIF, size=11.5, color=MUTED, bold=False, italic=True)

    if doc.brand_line:
        brand_p = document.add_paragraph(style='Normal')
        bpf = brand_p.paragraph_format
        bpf.space_before = Pt(2)
        bpf.space_after = Pt(9)
        bpf.line_spacing = 1.0
        bpf.keep_with_next = True
        brand_run = brand_p.add_run(str(doc.brand_line))
        style_run(brand_run, font=SERIF, size=8.5, color=MUTED, bold=True, char_spacing=16)
        set_pbdr(brand_p._p.get_or_add_pPr(), {'bottom': ('single', 6, RULE, 6)})

    for label, value in list(doc.metadata or []):
        label_text = '' if label is None else str(label)
        value_text = '' if value is None else str(value)
        meta_p = document.add_paragraph(style='Normal')
        mpf = meta_p.paragraph_format
        mpf.space_before = Pt(0)
        mpf.space_after = Pt(1.5)
        mpf.line_spacing = 1.15
        mpf.tab_stops.add_tab_stop(Cm(4.2), WD_TAB_ALIGNMENT.LEFT)
        label_run = meta_p.add_run(label_text)
        style_run(label_run, font=SERIF, size=8.5, color=MUTED, bold=True)
        tab_run = meta_p.add_run('\t')
        style_run(tab_run, font=SERIF, size=8.5, color=MUTED)
        if _looks_like_path(value_text):
            write_text(meta_p, value_text, font=MONO, size=8.5, color=INK)
        else:
            write_text(meta_p, value_text, font=SERIF, size=9.5, color=INK)
        # Long paths and identifiers may break at any character instead of overflowing.
        set_wordwrap(meta_p._p.get_or_add_pPr())

    # ---- callouts ---------------------------------------------------------
    def add_callout(text, fill, border, *, accent=None, size=9.5, first_prefix=None,
                    left_cm=0.1, right_cm=0.1, hanging=False):
        p = document.add_paragraph(style='Normal')
        ppf = p.paragraph_format
        ppf.space_before = Pt(3)
        ppf.space_after = Pt(5)
        ppf.line_spacing = 1.25
        if hanging:
            ppf.left_indent = Cm(0.6)
            ppf.first_line_indent = Cm(-0.35)
            ppf.right_indent = Cm(right_cm)
            ppf.tab_stops.add_tab_stop(Cm(0.6), WD_TAB_ALIGNMENT.LEFT)
        else:
            ppf.left_indent = Cm(left_cm)
            ppf.right_indent = Cm(right_cm)
        pPr = p._p.get_or_add_pPr()
        edges = {
            'top': ('single', 4, border, 5),
            'left': ('single', 20 if accent else 4, accent or border, 5),
            'bottom': ('single', 4, border, 5),
            'right': ('single', 4, border, 5),
        }
        set_pbdr(pPr, edges)
        set_pshd(pPr, fill)
        set_wordwrap(pPr)
        if hanging:
            pre = p.add_run(first_prefix or '•')
            style_run(pre, font=SERIF, size=size, color=accent or INK, bold=True)
            tab = p.add_run('\t')
            style_run(tab, font=SERIF, size=size, color=INK)
        write_text(p, text, font=SERIF, size=size, color=INK)
        return p

    if doc.note:
        add_callout(doc.note, NOTE_FILL, NOTE_BORDER, accent=None, size=9.5)

    warning_items = [str(w) for w in (doc.warnings or []) if str(w).strip()]
    if warning_items:
        wt_p = document.add_paragraph(style='Heading 2')
        wt_run = wt_p.add_run(str(doc.warnings_title or 'Warnings'))
        style_run(wt_run, font=SERIF, size=12, color=INK, bold=True)
        for item in warning_items:
            add_callout(item, WARN_FILL, WARN_BORDER, accent=WARN_ACCENT, size=9.5, first_prefix='•', hanging=True)

    # ---- block renderers --------------------------------------------------
    def add_heading1(number, text):
        p = document.add_paragraph(style='Heading 1')
        num_run = p.add_run(str(number))
        style_run(num_run, font=SERIF, size=16, color=ACCENT, bold=True)
        title_run = p.add_run('  ' + str(text))
        style_run(title_run, font=SERIF, size=16, color=INK, bold=True)
        set_pbdr(p._p.get_or_add_pPr(), {'bottom': ('single', 6, 'B8A992', 4)})
        return p

    def add_heading2(text):
        p = document.add_paragraph(style='Heading 2')
        run = p.add_run(str(text))
        style_run(run, font=SERIF, size=12, color=INK, bold=True)
        return p

    def add_bullets(block):
        ordered = bool(getattr(block, 'ordered', True))
        for idx, item in enumerate(list(block.items or []), start=1):
            prefix = f'{idx}.' if ordered else '•'
            p = document.add_paragraph(style='Normal')
            ppf = p.paragraph_format
            ppf.left_indent = Cm(0.78)
            ppf.first_line_indent = Cm(-0.78)
            ppf.space_before = Pt(0)
            ppf.space_after = Pt(3)
            ppf.line_spacing = 1.3
            ppf.tab_stops.add_tab_stop(Cm(0.78), WD_TAB_ALIGNMENT.LEFT)
            pre = p.add_run(prefix)
            style_run(pre, font=SERIF, size=10.5, color=INK, bold=ordered)
            tab = p.add_run('\t')
            style_run(tab, font=SERIF, size=10.5, color=INK)
            write_text(p, item, font=SERIF, size=10.5, color=INK)

    def add_paragraph_block(block):
        role = str(getattr(block, 'role', 'body') or 'body')
        text = str(getattr(block, 'text', '') or '')
        if role == 'note':
            add_callout(text, NOTE_FILL, NOTE_BORDER, accent=None, size=9.5)
        elif role == 'warning':
            add_callout(text, WARN_FILL, WARN_BORDER, accent=WARN_ACCENT, size=9.5)
        elif role == 'command':
            p = document.add_paragraph(style='Normal')
            ppf = p.paragraph_format
            ppf.space_before = Pt(2)
            ppf.space_after = Pt(10)
            ppf.line_spacing = 1.2
            ppf.left_indent = Cm(0.1)
            ppf.right_indent = Cm(0.1)
            pPr = p._p.get_or_add_pPr()
            set_pbdr(pPr, {
                'top': ('single', 4, CODE_BORDER, 5),
                'left': ('single', 4, CODE_BORDER, 5),
                'bottom': ('single', 4, CODE_BORDER, 5),
                'right': ('single', 4, CODE_BORDER, 5),
            })
            set_pshd(pPr, CODE_FILL)
            set_wordwrap(pPr)
            write_text(p, text, font=MONO, size=9, color=INK)
        elif role == 'muted':
            p = document.add_paragraph(style='Normal')
            ppf = p.paragraph_format
            ppf.space_before = Pt(0)
            ppf.space_after = Pt(5)
            ppf.line_spacing = 1.25
            write_text(p, text, font=SERIF, size=9, color=MUTED)
        else:
            p = document.add_paragraph(style='Normal')
            write_text(p, text, font=SERIF, size=10.5, color=INK)

    def table_borders(table, spec):
        tblPr = table._tbl.tblPr
        borders = upsert(tblPr, _w('tblBorders'), TBLPR_ORDER)
        for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
            val, sz, color = spec.get(edge, ('nil', 0, 'auto'))
            e = make('w:' + edge, {'w:val': val})
            if val != 'nil':
                e.set(qn('w:sz'), str(sz))
                e.set(qn('w:space'), '0')
                e.set(qn('w:color'), color)
            insert_ordered(borders, e, TBLBORDERS_ORDER)

    def table_cell_margins(table, top, left, bottom, right):
        tblPr = table._tbl.tblPr
        mar = upsert(tblPr, _w('tblCellMar'), TBLPR_ORDER)
        for edge, value in (('top', top), ('left', left), ('bottom', bottom), ('right', right)):
            e = make('w:' + edge, {'w:w': value, 'w:type': 'dxa'})
            insert_ordered(mar, e, CELLMARGINS_ORDER)

    def table_width(table, width_cm):
        tblPr = table._tbl.tblPr
        tblW = upsert(tblPr, _w('tblW'), TBLPR_ORDER)
        tblW.set(qn('w:w'), str(int(round(width_cm * 566.929))))
        tblW.set(qn('w:type'), 'dxa')

    def row_properties(row, header=False):
        trPr = row._tr.get_or_add_trPr()
        cant = make('w:cantSplit', {'w:val': 'true'})
        insert_ordered(trPr, cant, TRPR_ORDER)
        if header:
            th = make('w:tblHeader', {'w:val': 'true'})
            insert_ordered(trPr, th, TRPR_ORDER)

    def cell_shade(cell, fill):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = upsert(tcPr, _w('shd'), TCPR_ORDER)
        shd.set(qn('w:val'), 'clear')
        shd.set(qn('w:color'), 'auto')
        shd.set(qn('w:fill'), fill)

    def cell_bottom_border(cell, color, sz=8):
        tcPr = cell._tc.get_or_add_tcPr()
        borders = upsert(tcPr, _w('tcBorders'), TCPR_ORDER)
        e = make('w:bottom', {'w:val': 'single', 'w:sz': sz, 'w:space': 0, 'w:color': color})
        insert_ordered(borders, e, TCBORDERS_ORDER)

    def add_table_block(block, landscape, *, keep_next_after=False):
        headers = ['' if h is None else str(h) for h in list(getattr(block, 'headers', []) or [])]
        raw_rows = list(getattr(block, 'rows', []) or [])
        rows = [['' if v is None else str(v) for v in list(r or [])] for r in raw_rows]
        ncols = max([len(headers)] + [len(r) for r in rows]) if (headers or rows) else 0
        if ncols == 0:
            p = document.add_paragraph(style='Normal')
            write_text(p, '—', font=SERIF, size=9, color=MUTED)
            return
        padded_headers = headers + [''] * (ncols - len(headers))
        padded_rows = [r + [''] * (ncols - len(r)) for r in rows]
        has_header = bool(headers)
        nrows = (1 if has_header else 0) + len(rows)
        if nrows == 0:
            p = document.add_paragraph(style='Normal')
            write_text(p, '—', font=SERIF, size=9, color=MUTED)
            return
        usable = LANDSCAPE_TEXT_W if landscape else PORTRAIT_TEXT_W
        widths, left_flags = _column_widths(padded_headers, padded_rows, usable)

        table = document.add_table(rows=nrows, cols=ncols)
        table.style = 'Table Grid'
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = True
        table_width(table, usable)
        table_cell_margins(table, 42, 85, 42, 85)
        table_borders(table, {
            'top': ('single', 10, INK),
            'bottom': ('single', 10, INK),
            'left': ('nil', 0, 'auto'),
            'right': ('nil', 0, 'auto'),
            'insideH': ('single', 4, RULE),
            'insideV': ('nil', 0, 'auto'),
        })
        for j, w in enumerate(widths):
            table.columns[j].width = Cm(w)

        for ri, row in enumerate(table.rows):
            is_header = has_header and ri == 0
            data_index = ri - (1 if has_header else 0)
            row_properties(row, header=is_header)
            for ci, cell in enumerate(row.cells):
                cell.width = Cm(widths[ci])
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                if is_header:
                    cell_shade(cell, HEADER_FILL)
                    cell_bottom_border(cell, INK, sz=8)
                elif data_index % 2 == 1:
                    cell_shade(cell, ZEBRA_FILL)
                p = cell.paragraphs[0]
                ppf = p.paragraph_format
                ppf.space_before = Pt(1)
                ppf.space_after = Pt(1)
                ppf.line_spacing = 1.0
                ppf.alignment = LEFT if left_flags[ci] else RIGHT
                value = padded_headers[ci] if is_header else padded_rows[data_index][ci]
                if value == '':
                    continue
                if is_header:
                    write_text(p, value, font=SERIF, size=9, color=INK, bold=True)
                else:
                    write_text(p, value, font=SERIF, size=8.5, color=INK)
        if bool(getattr(block, 'keep_together', False)):
            # w:keepNext on a row's paragraphs binds that row to the following row
            # in Word's layout. Keep every small summary row together; only bind
            # the final row to the next block when that block is its note. Binding
            # every last row would chain separate label tables into one unbreakable
            # run. Ordinary large tables keep their normal pagination.
            for ri, row in enumerate(table.rows):
                if ri < len(table.rows) - 1 or keep_next_after:
                    for cell in row.cells:
                        for paragraph in cell.paragraphs:
                            paragraph.paragraph_format.keep_with_next = True
        return table

    figure_counter = {'n': 0}

    def add_picture_to(paragraph, png, width_cm, alt, title):
        blob = png if isinstance(png, (bytes, bytearray)) else b''
        if not blob:
            return None
        run = paragraph.add_run()
        try:
            inline = run.add_picture(io.BytesIO(bytes(blob)), width=Cm(width_cm))
        except Exception:
            parent = run._r.getparent()
            if parent is not None:
                parent.remove(run._r)
            return None
        try:
            docPr = inline._inline.docPr
            docPr.set('descr', str(alt or title or 'Figure'))
            docPr.set('title', str(title or alt or 'Figure'))
        except Exception:
            pass
        return inline

    def add_caption(paragraph, number, caption, *, align=CENTER, keep_next=False):
        paragraph.style = document.styles['Caption']
        paragraph.alignment = align
        ppf = paragraph.paragraph_format
        ppf.space_before = Pt(3)
        ppf.space_after = Pt(2)
        ppf.line_spacing = 1.15
        ppf.keep_with_next = keep_next
        word = str(getattr(doc, 'figure_word', '') or 'Figure')
        num_run = paragraph.add_run(f'{word} {number}.')
        style_run(num_run, font=SERIF, size=9, color=INK, bold=True)
        if caption:
            cap_run = paragraph.add_run(' ' + str(caption))
            style_run(cap_run, font=SERIF, size=9, color=MUTED, bold=False, italic=False)
        return paragraph

    current = {'landscape': False, 'has_content': True}

    def add_figure_block(block):
        figure_counter['n'] += 1
        number = figure_counter['n']
        caption = str(getattr(block, 'caption', '') or '')
        note = str(getattr(block, 'note', '') or '')
        alt = str(getattr(block, 'alt', '') or '')
        second = getattr(block, 'second_png', None)
        landscape = current['landscape']
        word = str(getattr(doc, 'figure_word', '') or 'Figure')

        if not second:
            # Single figure: centred, at most ~15.5 cm wide, aspect preserved.
            max_w, max_h = 15.5, (12.0 if landscape else 18.5)
            dims = _png_dimensions(bytes(block.png) if isinstance(block.png, (bytes, bytearray)) else b'')
            width = max_w
            if dims:
                pw, ph = dims
                width = min(max_w, max_h * pw / ph)
            p = document.add_paragraph(style='Normal')
            p.alignment = CENTER
            ppf = p.paragraph_format
            ppf.space_before = Pt(8)
            ppf.space_after = Pt(2)
            ppf.line_spacing = 1.0
            ppf.keep_with_next = bool(caption or note)
            inline = add_picture_to(p, getattr(block, 'png', b''), width, alt or caption or f'{word} {number}', caption or alt or f'{word} {number}')
            if inline is None:
                write_text(p, '(figure unavailable)' if not lang.lower().startswith('zh') else '（图片不可用）', font=SERIF, size=9, color=MUTED, italic=True)
            if caption:
                cap_p = document.add_paragraph(style='Caption')
                add_caption(cap_p, number, caption, align=CENTER, keep_next=bool(note))
            if note:
                note_p = document.add_paragraph(style='Normal')
                note_p.alignment = CENTER
                npf = note_p.paragraph_format
                npf.space_before = Pt(0)
                npf.space_after = Pt(10)
                npf.line_spacing = 1.15
                write_text(note_p, note, font=SERIF, size=8.5, color=MUTED)
            return

        # Paired A/B figure: borderless two-column table, equal image widths.
        first_label = str(getattr(block, 'first_label', '') or 'A')
        second_label = str(getattr(block, 'second_label', '') or 'B')
        note_a, note_b, combined = _split_ab_note(note)
        has_combined = bool(combined)
        n_rows = 2 + (1 if note and not has_combined else 0) + (1 if has_combined else 0)
        col_w = 8.4
        table = document.add_table(rows=n_rows, cols=2)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        table_width(table, col_w * 2)
        table_cell_margins(table, 20, 55, 20, 55)
        table_borders(table, {e: ('nil', 0, 'auto') for e in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')})
        for c in range(2):
            table.columns[c].width = Cm(col_w)
        for ri, row in enumerate(table.rows):
            row_properties(row, header=False)
            for c in range(2):
                table.cell(ri, c).width = Cm(col_w)

        # common width, about 7.6 cm, both reduced together only for very tall images
        max_pair_w, max_pair_h = 7.6, 10.5
        pair_width = max_pair_w
        for blob in (block.png, second):
            dims = _png_dimensions(bytes(blob) if isinstance(blob, (bytes, bytearray)) else b'')
            if dims:
                pw, ph = dims
                pair_width = min(pair_width, max_pair_h * pw / ph)

        label_cells = [table.cell(0, 0), table.cell(0, 1)]
        for cell, label in zip(label_cells, (first_label, second_label)):
            p = cell.paragraphs[0]
            p.alignment = CENTER
            ppf = p.paragraph_format
            ppf.space_before = Pt(4)
            ppf.space_after = Pt(1)
            ppf.line_spacing = 1.0
            ppf.keep_with_next = True
            run = p.add_run(label)
            style_run(run, font=SERIF, size=9.5, color=INK, bold=True, char_spacing=12)

        img_cells = [table.cell(1, 0), table.cell(1, 1)]
        blobs = [block.png, second]
        alts = [alt or f'{word} {number} (A)', str(getattr(block, 'second_alt', '') or '') or f'{word} {number} (B)']
        for cell, blob, alty in zip(img_cells, blobs, alts):
            p = cell.paragraphs[0]
            p.alignment = CENTER
            ppf = p.paragraph_format
            ppf.space_before = Pt(2)
            ppf.space_after = Pt(2)
            ppf.line_spacing = 1.0
            ppf.keep_with_next = bool(note or caption)
            inline = add_picture_to(p, blob, pair_width, alty, caption or alty)
            if inline is None:
                write_text(p, '(image unavailable)' if not lang.lower().startswith('zh') else '（图片不可用）', font=SERIF, size=9, color=MUTED, italic=True)

        row_idx = 2
        if note and not has_combined:
            for c, part in enumerate((note_a, note_b)):
                p = table.cell(row_idx, c).paragraphs[0]
                p.alignment = CENTER
                ppf = p.paragraph_format
                ppf.space_before = Pt(0)
                ppf.space_after = Pt(4)
                ppf.line_spacing = 1.15
                if part:
                    write_text(p, part, font=SERIF, size=8.5, color=MUTED)
            row_idx += 1
        if has_combined:
            merged = table.cell(row_idx, 0).merge(table.cell(row_idx, 1))
            p = merged.paragraphs[0]
            p.alignment = CENTER
            ppf = p.paragraph_format
            ppf.space_before = Pt(0)
            ppf.space_after = Pt(4)
            ppf.line_spacing = 1.15
            write_text(p, combined, font=SERIF, size=8.5, color=MUTED)
            row_idx += 1

        if caption:
            cap_p = document.add_paragraph(style='Caption')
            add_caption(cap_p, number, caption, align=CENTER, keep_next=False)

    # ---- orientation planning --------------------------------------------
    def is_table_block(block):
        return isinstance(block, ExportTable)

    def table_is_usable(block):
        headers = list(getattr(block, 'headers', []) or [])
        rows = list(getattr(block, 'rows', []) or [])
        return bool(headers or rows)

    blocks_by_section = [list(sec.blocks or []) for sec in doc.sections]
    plan = []
    for blocks in blocks_by_section:
        wants = [False] * len(blocks)
        next_table_landscape = None
        for i in range(len(blocks) - 1, -1, -1):
            b = blocks[i]
            if is_table_block(b) and table_is_usable(b):
                flag = bool(getattr(b, 'landscape', False))
                wants[i] = flag
                next_table_landscape = flag
            elif is_table_block(b):
                # an empty table degrades to a placeholder paragraph
                wants[i] = False if next_table_landscape is None else next_table_landscape
            else:
                wants[i] = False if next_table_landscape is None else next_table_landscape
        # Keep trailing notes/callouts after a landscape table on the same
        # landscape page(s). The backward pass above only looks at following
        # tables; without this, the compare summary note starts a new portrait
        # section and Word renders it alone on an otherwise blank page before
        # the portrait gallery. Orientation still resets at the next ExportSection.
        last_table_i = next((i for i in range(len(blocks) - 1, -1, -1)
                              if is_table_block(blocks[i]) and table_is_usable(blocks[i])), None)
        if last_table_i is not None:
            for i in range(last_table_i + 1, len(blocks)):
                wants[i] = wants[last_table_i]
        plan.append(wants)

    def ensure_orientation(want_landscape):
        if want_landscape == current['landscape']:
            return
        if not current['has_content']:
            apply_page(document.sections[-1], want_landscape)
        else:
            new_section = document.add_section(WD_SECTION.NEW_PAGE)
            apply_page(new_section, want_landscape)
        current['landscape'] = want_landscape
        current['has_content'] = False

    # ---- sections in order ------------------------------------------------
    for si, export_section in enumerate(list(doc.sections or [])):
        blocks = blocks_by_section[si]
        wants = plan[si]
        first_want = wants[0] if wants else False
        ensure_orientation(first_want)
        add_heading1(si + 1, export_section.title)
        current['has_content'] = True
        for bi, block in enumerate(blocks):
            ensure_orientation(wants[bi])
            if isinstance(block, ExportTable):
                following = blocks[bi + 1] if bi + 1 < len(blocks) else None
                keep_next_after = isinstance(following, ExportParagraph) and getattr(following, 'role', '') == 'note'
                add_table_block(block, wants[bi], keep_next_after=keep_next_after)
            elif isinstance(block, ExportFigure):
                add_figure_block(block)
            elif isinstance(block, ExportHeading):
                add_heading2(block.text)
            elif isinstance(block, ExportBullets):
                add_bullets(block)
            elif isinstance(block, ExportParagraph):
                add_paragraph_block(block)
            else:
                # Unknown block: preserve its text rather than dropping content.
                p = document.add_paragraph(style='Normal')
                write_text(p, str(getattr(block, 'text', '') or getattr(block, 'caption', '') or ''))
            current['has_content'] = True

    # Word expects a paragraph after a table at the very end of the body.
    body = document.element.body
    content_children = [c for c in body if c.tag != qn('w:sectPr')]
    if content_children and content_children[-1].tag == qn('w:tbl'):
        tail = document.add_paragraph(style='Normal')
        tail.paragraph_format.space_before = Pt(0)
        tail.paragraph_format.space_after = Pt(0)

    # ---- footers (explicit for every section, portrait and landscape) ----
    def add_page_field(paragraph, placeholder='1'):
        begin_run = paragraph.add_run()
        style_run(begin_run, font=SERIF, size=8, color=MUTED)
        begin = make('w:fldChar', {'w:fldCharType': 'begin'})
        begin_run._r.append(begin)
        instr_run = paragraph.add_run()
        style_run(instr_run, font=SERIF, size=8, color=MUTED)
        instr = OxmlElement('w:instrText')
        instr.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
        instr.text = ' PAGE '
        instr_run._r.append(instr)
        sep_run = paragraph.add_run()
        style_run(sep_run, font=SERIF, size=8, color=MUTED)
        sep = make('w:fldChar', {'w:fldCharType': 'separate'})
        sep_run._r.append(sep)
        result_run = paragraph.add_run(placeholder)
        style_run(result_run, font=SERIF, size=8, color=MUTED)
        end_run = paragraph.add_run()
        style_run(end_run, font=SERIF, size=8, color=MUTED)
        end = make('w:fldChar', {'w:fldCharType': 'end'})
        end_run._r.append(end)

    footer_text = str(getattr(doc, 'footer', '') or '')
    is_zh = lang.lower().startswith('zh')
    for section in list(document.sections):
        footer = section.footer
        if footer.is_linked_to_previous:
            footer.is_linked_to_previous = False
        fps = footer.paragraphs
        if not fps:
            fps = [footer.add_paragraph()]
        p = fps[0]
        for extra in list(fps[1:]):
            extra._element.getparent().remove(extra._element)
        for child in list(p._p):
            if child.tag != _w('pPr'):
                p._p.remove(child)
        p.style = document.styles['Normal']
        p.alignment = LEFT
        ppf = p.paragraph_format
        ppf.space_before = Pt(2)
        ppf.space_after = Pt(0)
        ppf.line_spacing = 1.0
        ppf.first_line_indent = Cm(0)
        ppf.left_indent = Cm(0)
        ppf.right_indent = Cm(0)
        usable = int(section.page_width - section.left_margin - section.right_margin)
        ppf.tab_stops.add_tab_stop(usable, WD_TAB_ALIGNMENT.RIGHT)
        set_pbdr(p._p.get_or_add_pPr(), {'top': ('single', 4, RULE, 6)})
        if footer_text:
            run = p.add_run(footer_text)
            style_run(run, font=SERIF, size=8, color=MUTED)
        tab_run = p.add_run('\t')
        style_run(tab_run, font=SERIF, size=8, color=MUTED)
        if is_zh:
            pre = p.add_run('第 ')
            style_run(pre, font=SERIF, size=8, color=MUTED)
            add_page_field(p, '1')
            post = p.add_run(' 页')
            style_run(post, font=SERIF, size=8, color=MUTED)
        else:
            pre = p.add_run('Page ')
            style_run(pre, font=SERIF, size=8, color=MUTED)
            add_page_field(p, '1')

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
