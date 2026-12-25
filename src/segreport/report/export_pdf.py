from __future__ import annotations

"""Native PDF export backend built on ReportLab platypus.

The backend renders the already-localized export_model document. It never
recomputes metrics. ReportLab, fontTools, matplotlib and Pillow are imported
lazily so the core install keeps working without the export extra.
"""

import hashlib
import io
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence
from xml.sax.saxutils import escape as _xml_escape

from ..errors import ExportError
from .export_model import (
    ExportBullets,
    ExportDocument,
    ExportFigure,
    ExportHeading,
    ExportParagraph,
    ExportSection,
    ExportTable,
)


# ---------------------------------------------------------------------------
# Font discovery and registration
# ---------------------------------------------------------------------------

# (regular path, optional bold path). Only plain TrueType files are listed:
# ReportLab cannot embed TrueType collections (.ttc), so those are deliberately
# skipped. Tests monkeypatch this tuple to simulate a machine without CJK fonts.
CJK_FONT_CANDIDATES: tuple[tuple[str, str | None], ...] = (
    # Windows: DengXian (regular + bold) is the primary choice, then Noto SC.
    ('C:/Windows/Fonts/Deng.ttf', 'C:/Windows/Fonts/Dengb.ttf'),
    ('C:/Windows/Fonts/NotoSerifSC-VF.ttf', None),
    ('C:/Windows/Fonts/NotoSansSC-VF.ttf', None),
    ('C:/Windows/Fonts/simhei.ttf', None),
    # CJK-only fallback used by the Windows CI runner when DengXian is absent;
    # DejaVu supplies Latin, digits and symbols it lacks.
    ('C:/Windows/Fonts/DroidSansFallbackFull.ttf', None),
    # Linux distributions / CI images.
    ('/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf', None),
    ('/usr/share/fonts/truetype/wqy/wqy-zenhei.ttf', None),
    ('/usr/share/fonts/truetype/wqy/wqy-microhei.ttf', None),
    ('/usr/share/fonts/truetype/arphic/uming.ttf', None),
    ('/usr/share/fonts/truetype/arphic/ukai.ttf', None),
    ('/usr/share/fonts/truetype/noto/NotoSansCJKsc-Regular.ttf', None),
    ('/usr/share/fonts/truetype/noto/NotoSerifCJKsc-Regular.ttf', None),
    # macOS user-installed plain TrueType fallbacks (collections are skipped).
    ('/Library/Fonts/Arial Unicode.ttf', None),
    ('/System/Library/Fonts/Supplemental/Arial Unicode.ttf', None),
)

_CJK_MISSING_MESSAGE = (
    'No CJK-capable TrueType font was found for Chinese PDF export. '
    'Install a CJK font package (for example fonts-droid-fallback / fonts-noto-cjk / '
    'fonts-wqy-zenhei on Linux, or DengXian on Windows) or pass --pdf-font PATH '
    'pointing to a TrueType (.ttf) font file that covers Chinese characters.'
)


@dataclass(frozen=True)
class PdfFace:
    """One registered ReportLab TTFont plus its Unicode coverage set."""

    name: str
    path: Path
    covers: frozenset[int] = field(repr=False, compare=False, default=frozenset())


@dataclass(frozen=True)
class PdfFonts:
    """Resolved font set consumed by render_pdf.

    Each face carries the registered ReportLab font name (face.name) and the
    TrueType file it came from (face.path). fallbacks lists additional families
    tried automatically for characters missing from the primary face;
    explicitly supplied fonts never get automatic fallbacks.
    """

    lang: str
    regular: PdfFace
    bold: PdfFace
    italic: PdfFace
    bold_italic: PdfFace
    mono: PdfFace
    mono_bold: PdfFace
    fallbacks: tuple[PdfFace, ...] = ()
    explicit: bool = False


# Process-wide registration cache. ReportLab keeps registered fonts globally,
# so re-resolving a font in the same interpreter reuses the embedded subset
# source instead of parsing multi-megabyte CJK files again.
_FACE_CACHE: dict[str, PdfFace] = {}
_FAMILY_CACHE: set[tuple[str, str, str, str, str]] = set()


def _cache_key(path: Path) -> str:
    return os.path.normcase(str(path.resolve()))


def _register_face(path: Path) -> PdfFace:
    """Register *path* with ReportLab and return its cached face.

    Raises the original exception from ReportLab/fontTools on failure; callers
    decide whether that is fatal (explicit font) or a skipped candidate.
    """
    key = _cache_key(path)
    cached = _FACE_CACHE.get(key)
    if cached is not None:
        return cached

    from fontTools.ttLib import TTFont as FTFont
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    digest = hashlib.sha1(key.encode('utf-8')).hexdigest()[:10]
    name = f'SRFont{digest}'
    # Constructing TTFont parses and validates the TrueType tables. If this
    # throws, nothing is registered under the name.
    face_font = TTFont(name, str(path))
    pdfmetrics.registerFont(face_font)

    ft = FTFont(str(path), lazy=True)
    try:
        cmap = ft.getBestCmap() or {}
        covers = frozenset(int(cp) for cp in cmap.keys())
    finally:
        ft.close()

    face = PdfFace(name=name, path=Path(path).resolve(), covers=covers)
    _FACE_CACHE[key] = face
    return face


def _register_family(
    regular: PdfFace,
    bold: PdfFace,
    italic: PdfFace,
    bold_italic: PdfFace,
    family: str | None = None,
) -> str:
    """Register a ReportLab font family mapping normal/bold/italic/boldItalic.

    Explicit single-face fonts use their own family name so they can never
    overwrite the four-style mapping of auto-detected DejaVu/CJK families.
    """
    from reportlab.pdfbase import pdfmetrics

    family = family or f'{regular.name}Family'
    key = (family, regular.name, bold.name, italic.name, bold_italic.name)
    if key in _FAMILY_CACHE:
        return family
    pdfmetrics.registerFontFamily(
        family,
        normal=regular.name,
        bold=bold.name,
        italic=italic.name,
        boldItalic=bold_italic.name,
    )
    _FAMILY_CACHE.add(key)
    return family


def _dejavu_fonts(lang: str) -> PdfFonts:
    """Build the bundled DejaVu Serif/Mono font set from matplotlib."""
    import matplotlib

    base = Path(matplotlib.__file__).resolve().parent / 'mpl-data' / 'fonts' / 'ttf'

    def load(filename: str) -> PdfFace | None:
        p = base / filename
        if not p.is_file():
            return None
        try:
            return _register_face(p)
        except ImportError:
            raise
        except Exception:
            return None

    regular = load('DejaVuSerif.ttf')
    if regular is None:
        raise ExportError(
            'The bundled DejaVu Serif fonts shipped with matplotlib were not found '
            f'under {base}. Reinstall matplotlib (or the segreport dependencies) and retry.'
        )
    bold = load('DejaVuSerif-Bold.ttf') or regular
    italic = load('DejaVuSerif-Italic.ttf') or regular
    bold_italic = load('DejaVuSerif-BoldItalic.ttf') or bold
    _register_family(regular, bold, italic, bold_italic)

    mono = load('DejaVuSansMono.ttf') or regular
    mono_bold = load('DejaVuSansMono-Bold.ttf') or mono
    if mono is not regular:
        _register_family(mono, mono_bold, mono, mono_bold)

    return PdfFonts(
        lang=lang,
        regular=regular,
        bold=bold,
        italic=italic,
        bold_italic=bold_italic,
        mono=mono,
        mono_bold=mono_bold,
        fallbacks=(),
        explicit=False,
    )


def _auto_cjk_font() -> tuple[PdfFace, PdfFace, PdfFace, PdfFace] | None:
    """Register the first available, loadable CJK TrueType candidate."""
    for entry in CJK_FONT_CANDIDATES:
        if isinstance(entry, str):
            regular_path, bold_path = entry, None
        else:
            regular_path = entry[0]
            bold_path = entry[1] if len(entry) > 1 else None
        p = Path(regular_path)
        try:
            if not p.is_file():
                continue
            regular = _register_face(p)
        except ImportError:
            raise
        except Exception:
            # Not loadable by ReportLab (corrupt, CFF/OTF, collection, ...):
            # simply try the next candidate.
            continue
        # Guard against a file with the right name but no CJK coverage.
        if ord('中') not in regular.covers:
            continue
        bold = regular
        if bold_path:
            bp = Path(bold_path)
            if bp.is_file():
                try:
                    bold = _register_face(bp)
                except ImportError:
                    raise
                except Exception:
                    bold = regular
        _register_family(regular, bold, regular, bold)
        return regular, bold, regular, bold
    return None


def _explicit_fonts(lang: str, pdf_font: str | Path) -> PdfFonts:
    path = Path(pdf_font).expanduser()
    try:
        exists = path.is_file()
    except OSError:
        exists = False
    if not exists:
        raise ExportError(
            f'PDF font cannot be loaded: {path} does not exist or is not a regular file. '
            '--pdf-font expects a TrueType (.ttf) font file; pass an existing .ttf path '
            'or omit --pdf-font to auto-detect fonts.'
        )
    try:
        with path.open('rb') as fh:
            magic = fh.read(4)
        if magic == b'ttcf':
            raise ValueError('TrueType collections (.ttc/.otc) are not supported')
        face = _register_face(path)
    except ImportError:
        raise
    except Exception as exc:
        raise ExportError(
            f'PDF font cannot be loaded: {path} is not a TrueType (.ttf) font that '
            f'ReportLab can embed ({type(exc).__name__}: {exc}). '
            '--pdf-font expects a single TrueType (.ttf) font file; try another .ttf font.'
        ) from exc
    _register_family(face, face, face, face, family=f'{face.name}ExplicitFamily')
    return PdfFonts(
        lang=lang,
        regular=face,
        bold=face,
        italic=face,
        bold_italic=face,
        mono=face,
        mono_bold=face,
        fallbacks=(),
        explicit=True,
    )


def resolve_pdf_font(lang: str, pdf_font: str | Path | None = None) -> PdfFonts:
    """Resolve and register fonts for a PDF export.

    English documents use matplotlib's bundled DejaVu Serif (with real bold,
    italic and bold-italic faces) and DejaVu Sans Mono for command blocks.
    Chinese documents auto-detect a CJK TrueType font (DengXian on Windows,
    DroidSansFallbackFull or WenQuanYi on Linux) and keep DejaVu as a symbol
    fallback. An explicit pdf_font is the only face used for every role;
    characters it lacks are reported as ExportError at render time.
    """
    # Imported here (not at module import) so core installs never need ReportLab.
    import reportlab  # noqa: F401

    lang_code = str(lang or 'en').lower()
    is_zh = lang_code.startswith('zh')

    if pdf_font is not None:
        return _explicit_fonts(lang_code, pdf_font)

    serif = _dejavu_fonts(lang_code)
    cjk = _auto_cjk_font()
    if is_zh:
        if cjk is None:
            raise ExportError(_CJK_MISSING_MESSAGE)
        reg, bold, italic, bold_italic = cjk
        # DejaVu supplies symbols such as U+2212 MINUS SIGN that DengXian lacks.
        serif_only: tuple[PdfFace, ...] = (serif.regular,)
        return PdfFonts(
            lang=lang_code,
            regular=reg,
            bold=bold,
            italic=italic,
            bold_italic=bold_italic,
            mono=serif.mono,
            mono_bold=serif.mono_bold,
            fallbacks=serif_only,
            explicit=False,
        )

    # English: DejaVu is primary; an available CJK face catches CJK case names
    # or notes embedded in an otherwise English document.
    fallback = (cjk[0],) if cjk is not None else ()
    return PdfFonts(
        lang=lang_code,
        regular=serif.regular,
        bold=serif.bold,
        italic=serif.italic,
        bold_italic=serif.bold_italic,
        mono=serif.mono,
        mono_bold=serif.mono_bold,
        fallbacks=fallback,
        explicit=False,
    )


# ---------------------------------------------------------------------------
# Styling constants
# ---------------------------------------------------------------------------

_INK = '#1c1917'
_MUTED = '#57534e'
_ACCENT = '#8a2f1f'
_RULE = '#cfc7ba'
_RULE_DARK = '#a8a29e'
_RULE_STRONG = '#8b8378'
_HAIR = '#e4ddd2'
_NOTE_BG = '#f4eee2'
_NOTE_BORDER = '#e2d6c0'
_CMD_BG = '#f0ebe1'
_CMD_BORDER = '#dcd1be'
_WARN_BG = '#fdf2df'
_WARN_BORDER = '#eacfa6'
_WARN_TITLE_BG = '#f9e8cd'
_TABLE_HEAD_BG = '#ece6dc'
_TABLE_ALT_BG = '#fbf9f5'

_MARGIN_X = 46.0
_MARGIN_TOP = 46.0
_MARGIN_BOTTOM = 72.0


def _c(value: str):
    from reportlab.lib.colors import HexColor

    return HexColor(value)


# ---------------------------------------------------------------------------
# Text cleaning, escaping and per-glyph font fallback
# ---------------------------------------------------------------------------


def _clean_text(text: object) -> str:
    """Normalise controls while keeping all visible characters intact."""
    s = '' if text is None else str(text)
    s = s.replace('\r\n', '\n').replace('\r', '\n').replace('\t', '    ')
    out: list[str] = []
    for ch in s:
        if ch == '\n':
            out.append(ch)
            continue
        code = ord(ch)
        if code < 32 or code == 127:
            continue
        if 0xD800 <= code <= 0xDFFF:
            continue
        cat = unicodedata.category(ch)
        if cat == 'Cf':
            continue
        if 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF:
            continue
        if 0xFDD0 <= code <= 0xFDEF or (code & 0xFFFE) == 0xFFFE:
            continue
        out.append(ch)
    return ''.join(out)


class _Composer:
    """Escapes text for ReportLab Paragraph and resolves fallback fonts."""

    def __init__(self, fonts: PdfFonts) -> None:
        self.fonts = fonts
        self.missing: set[str] = set()
        self._alt_cache: dict[str, tuple[PdfFace, ...]] = {}

    def _alternates(self, primary: PdfFace) -> tuple[PdfFace, ...]:
        cached = self._alt_cache.get(primary.name)
        if cached is not None:
            return cached
        seen = {primary.name}
        ordered: list[PdfFace] = []
        candidates = (
            self.fonts.regular,
            self.fonts.bold,
            self.fonts.italic,
            self.fonts.bold_italic,
            *self.fonts.fallbacks,
            self.fonts.mono,
            self.fonts.mono_bold,
        )
        for face in candidates:
            if face.name not in seen:
                seen.add(face.name)
                ordered.append(face)
        result = tuple(ordered)
        self._alt_cache[primary.name] = result
        return result

    def face_for(self, ch: str, primary: PdfFace) -> PdfFace:
        code = ord(ch)
        if ch.isspace():
            return primary
        if code in primary.covers:
            return primary
        for face in self._alternates(primary):
            if code in face.covers:
                return face
        self.missing.add(ch)
        return primary

    def _runs(self, text: object, primary: PdfFace) -> list[tuple[PdfFace | None, str]]:
        s = _clean_text(text)
        runs: list[tuple[PdfFace | None, str]] = []
        current: PdfFace | None = None
        buf: list[str] = []

        def flush() -> None:
            nonlocal current, buf
            if buf:
                runs.append((current, ''.join(buf)))
                buf = []
            current = None

        for ch in s:
            if ch == '\n':
                flush()
                runs.append((None, '\n'))
                continue
            face = self.face_for(ch, primary)
            if current is None or face.name != current.name:
                flush()
                current = face
            buf.append(ch)
        flush()
        return runs

    def markup(self, text: object, primary: PdfFace) -> str:
        """Return Paragraph mini-HTML with every character escaped."""
        pieces: list[str] = []
        for face, segment in self._runs(text, primary):
            if face is None:
                pieces.append('<br/>')
                continue
            escaped = _xml_escape(segment)
            if face.name == primary.name:
                pieces.append(escaped)
            else:
                pieces.append(f'<font name="{face.name}">{escaped}</font>')
        return ''.join(pieces)

    def text_width(self, text: object, primary: PdfFace, size: float) -> float:
        from reportlab.pdfbase.pdfmetrics import stringWidth

        total = 0.0
        for face, segment in self._runs(text, primary):
            if face is None:
                continue
            total += stringWidth(segment, face.name, size)
        return total


def _is_cjk_char(ch: str) -> bool:
    code = ord(ch)
    return (
        0x2E80 <= code <= 0x9FFF
        or 0xAC00 <= code <= 0xD7AF
        or 0xF900 <= code <= 0xFAFF
        or 0xFE30 <= code <= 0xFE4F
        or 0xFF00 <= code <= 0xFFEF
        or 0x20000 <= code <= 0x3FFFF
    )


def _numeric_like(text: str) -> bool:
    s = str(text).strip()
    if not s:
        return True
    if s in {'–', '—', '-', '−', 'N/A', 'NA', 'n/a', 'nan', 'NaN'}:
        return True
    return re.fullmatch(r'[+\-−–—()\[\]\s]*\d[\d\s.,:%+\-−–—eE()\[\]]*', s) is not None


def _split_pair_note(note: object) -> tuple[str, str, str]:
    """Split 'A: ... · B: ...' into two column notes, preserving the text.

    Returns (note_a, note_b, unparsed). Unparseable notes are returned as
    unparsed so the caller can still show every character under the caption.
    """
    text = '' if note is None else str(note).strip()
    if not text:
        return '', '', ''
    m = re.match(r'^(A\s*[:：].*?)\s*·\s*(B\s*[:：].*)$', text, re.S)
    if m:
        return m.group(1).strip(), m.group(2).strip(), ''
    if re.match(r'^A\s*[:：]', text) and not re.search(r'·\s*B\s*[:：]', text):
        return text, '', ''
    if re.match(r'^B\s*[:：]', text):
        return '', text, ''
    return '', '', text


def _build_styles(fonts: PdfFonts) -> dict:
    from reportlab.lib.styles import ParagraphStyle

    def ps(name: str, **kw):
        params = dict(
            fontName=fonts.regular.name,
            fontSize=10.0,
            leading=14.7,
            textColor=_c(_INK),
            wordWrap='CJK',
            splitLongWords=1,
        )
        params.update(kw)
        return ParagraphStyle(name, **params)

    styles = {}
    styles['title'] = ps('SRTitle', fontName=fonts.bold.name, fontSize=22.0, leading=27.6, textColor=_c(_INK), spaceAfter=6.0)
    styles['subtitle'] = ps('SRSubtitle', fontName=fonts.italic.name, fontSize=11.6, leading=16.2, textColor=_c(_MUTED), spaceAfter=6.0)
    styles['brand'] = ps('SRBrand', fontName=fonts.regular.name, fontSize=8.6, leading=11.6, textColor=_c(_MUTED), spaceAfter=13.0)
    styles['meta_label'] = ps('SRMetaLabel', fontName=fonts.regular.name, fontSize=8.0, leading=10.8, textColor=_c(_MUTED))
    styles['meta_value'] = ps('SRMetaValue', fontName=fonts.regular.name, fontSize=9.0, leading=12.4, textColor=_c(_INK))
    styles['note'] = ps(
        'SRNote', fontSize=9.3, leading=13.3, spaceBefore=8.0, spaceAfter=9.0,
        backColor=_c(_NOTE_BG), borderColor=_c(_NOTE_BORDER), borderWidth=0.6, borderPadding=7.0,
    )
    styles['warning_title'] = ps(
        'SRWarningTitle', fontName=fonts.bold.name, fontSize=9.8, leading=13.2,
        textColor=_c(_ACCENT), backColor=_c(_WARN_TITLE_BG), borderColor=_c(_WARN_BORDER),
        borderWidth=0.5, borderPadding=6.0, spaceBefore=8.0, spaceAfter=2.0,
    )
    styles['warning_item'] = ps(
        'SRWarningItem', fontSize=9.0, leading=12.8, textColor=_c('#3f2d1d'),
        backColor=_c(_WARN_BG), borderColor=_c(_WARN_BORDER), borderWidth=0.5,
        borderPadding=5.5, spaceBefore=1.5, spaceAfter=1.5,
    )
    styles['section'] = ps('SRSection', fontName=fonts.bold.name, fontSize=15.5, leading=20.5, textColor=_c(_INK), spaceBefore=0.0, spaceAfter=1.0)
    styles['subheading'] = ps(
        'SRSubheading', fontName=fonts.bold.name, fontSize=10.8, leading=14.8,
        textColor=_c('#292524'), spaceBefore=8.0, spaceAfter=4.0, keepWithNext=1,
    )
    styles['body'] = ps('SRBody', fontSize=10.0, leading=14.7, spaceBefore=0.0, spaceAfter=5.0)
    styles['muted'] = ps('SRMuted', fontSize=8.7, leading=12.4, textColor=_c(_MUTED), spaceBefore=0.0, spaceAfter=4.0)
    styles['bullet'] = ps(
        'SRBullet', fontSize=10.0, leading=14.7, leftIndent=21.0, firstLineIndent=-21.0,
        spaceBefore=0.0, spaceAfter=3.2,
    )
    styles['command'] = ps(
        'SRCommand', fontName=fonts.mono.name, fontSize=8.5, leading=12.2, textColor=_c('#292524'),
        backColor=_c(_CMD_BG), borderColor=_c(_CMD_BORDER), borderWidth=0.6, borderPadding=8.0,
        spaceBefore=6.0, spaceAfter=8.0,
    )
    styles['caption'] = ps(
        'SRCaption', fontName=fonts.italic.name, fontSize=8.9, leading=12.6,
        textColor=_c('#44403c'), alignment=1, spaceBefore=4.0, spaceAfter=1.5,
    )
    styles['fig_note'] = ps(
        'SRFigureNote', fontName=fonts.regular.name, fontSize=8.2, leading=11.4,
        textColor=_c(_MUTED), alignment=1, spaceBefore=0.0, spaceAfter=2.0,
    )
    styles['pair_label'] = ps(
        'SRPairLabel', fontName=fonts.bold.name, fontSize=9.4, leading=12.6,
        textColor=_c(_INK), alignment=1, spaceBefore=0.0, spaceAfter=0.0,
    )
    styles['pair_note'] = ps(
        'SRPairNote', fontName=fonts.regular.name, fontSize=8.2, leading=11.3,
        textColor=_c(_MUTED), alignment=0, spaceBefore=0.0, spaceAfter=0.0,
    )
    return styles


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------


class _PdfRenderer:
    def __init__(self, doc: ExportDocument, fonts: PdfFonts) -> None:
        self.doc = doc
        self.fonts = fonts
        self.composer = _Composer(fonts)
        self.styles = _build_styles(fonts)
        self.figure_counter = 0
        self._footer_markup: str | None = None
        self._footer_cache: dict[tuple[int, float], tuple[object, float]] = {}
        self._page_label_cache: dict[int, str] = {}
        self._is_zh = str(getattr(doc, 'lang', '') or '').lower().startswith('zh')

    # -- geometry ---------------------------------------------------------
    def _content_size(self, orientation: str) -> tuple[float, float]:
        from reportlab.lib.pagesizes import A4, landscape

        w, h = landscape(A4) if orientation == 'landscape' else A4
        return w - 2.0 * _MARGIN_X, h - _MARGIN_TOP - _MARGIN_BOTTOM

    # -- page footer ------------------------------------------------------
    def _page_label(self, page: int) -> str:
        cached = self._page_label_cache.get(page)
        if cached is None:
            cached = f'第 {page} 页' if self._is_zh else f'page {page}'
            self._page_label_cache[page] = cached
        return cached

    def _make_footer_paragraph(self, avail_w: float, max_h: float):
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import Paragraph

        markup = self._footer_markup or ''
        sizes = (8.2, 7.8, 7.4, 7.0, 6.6, 6.2, 5.8, 5.4, 5.0, 4.6, 4.3)
        last = None
        for size in sizes:
            leading = max(size + 1.8, size * 1.34)
            style = ParagraphStyle(
                f'SRFooter{str(size).replace(".", "_")}',
                fontName=self.fonts.regular.name,
                fontSize=size,
                leading=leading,
                textColor=_c(_MUTED),
                alignment=0,
                wordWrap='CJK',
                splitLongWords=1,
                spaceBefore=0,
                spaceAfter=0,
            )
            para = Paragraph(markup, style)
            _, h = para.wrap(avail_w, 10000.0)
            last = (para, h)
            if h <= max_h:
                return para, h
        return last

    def _on_page(self, canvas, doc) -> None:
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import Paragraph

        # Document metadata (applied on every page; the last write wins, same values).
        canvas.setTitle(str(self.doc.title or 'segreport'))
        canvas.setAuthor('segreport')
        canvas.setSubject(str(self.doc.subtitle or self.doc.title or 'segreport report'))
        canvas.setCreator('segreport')

        pagesize = getattr(canvas, '_pagesize', None)
        if pagesize is None:
            from reportlab.lib.pagesizes import A4

            pagesize = A4
        w, h = float(pagesize[0]), float(pagesize[1])
        left = _MARGIN_X
        right = w - _MARGIN_X
        content_w = w - 2.0 * _MARGIN_X

        canvas.saveState()
        rule_y = _MARGIN_BOTTOM - 20.0
        canvas.setStrokeColor(_c(_RULE))
        canvas.setLineWidth(0.55)
        canvas.line(left, rule_y, right, rule_y)

        top_y = rule_y - 6.0
        # Right-aligned page number rendered as a Paragraph so fallback fonts
        # also work when an explicit font lacks a glyph in the localized label.
        label_markup = self.composer.markup(self._page_label(int(doc.page)), self.fonts.regular)
        label_style = ParagraphStyle(
            'SRPageLabel', fontName=self.fonts.regular.name, fontSize=8.2, leading=10.4,
            textColor=_c(_MUTED), alignment=2, wordWrap='CJK', splitLongWords=1,
        )
        label_box_w = 128.0
        label = Paragraph(label_markup, label_style)
        _, label_h = label.wrap(label_box_w, 100.0)
        label.drawOn(canvas, right - label_box_w, top_y - label_h)

        footer_text = str(self.doc.footer or '')
        if footer_text.strip():
            footer_avail = content_w - label_box_w - 10.0
            max_h = max(8.0, top_y - 8.0)
            key = (int(round(footer_avail * 100)), round(max_h, 2))
            cached = self._footer_cache.get(key)
            if cached is None:
                cached = self._make_footer_paragraph(footer_avail, max_h)
                self._footer_cache[key] = cached
            footer_para, footer_h = cached
            # Clip to the footer band above the bottom margin: even a
            # pathological footer can never overpaint body content or slip
            # off the physical page edge.
            canvas.saveState()
            clip = canvas.beginPath()
            clip.rect(left - 1.0, 4.0, content_w + 2.0, max(1.0, top_y - 4.0))
            canvas.clipPath(clip, stroke=0, fill=0)
            footer_para.drawOn(canvas, left, top_y - footer_h)
            canvas.restoreState()
        canvas.restoreState()

    # -- generic helpers --------------------------------------------------
    @staticmethod
    def _flowables_height(flowables: list, avail_w: float) -> float | None:
        """Measure a block group at a human-infinite height; None if unmeasurable."""
        total = 0.0
        try:
            for f in flowables:
                _, h = f.wrap(avail_w, 100000.0)
                total += float(h) + float(f.getSpaceBefore()) + float(f.getSpaceAfter())
        except Exception:
            return None
        return total

    def _maybe_keep(self, flowables: list, avail_w: float, avail_h: float) -> list:
        from reportlab.platypus import KeepTogether

        if len(flowables) <= 1:
            return list(flowables)
        total = self._flowables_height(flowables, avail_w)
        if total is not None and total <= avail_h * 0.97:
            return [KeepTogether(flowables)]
        return list(flowables)

    # -- cover ------------------------------------------------------------
    def _metadata_flowables(self) -> list:
        from reportlab.platypus import Paragraph, Table, TableStyle

        entries = [(str(k), str(v)) for k, v in (self.doc.metadata or [])]
        if not entries:
            return []
        fonts = self.fonts
        reg = fonts.regular
        avail_w, _ = self._content_size('portrait')
        max_label_w = max(self.composer.text_width(k, reg, 8.0) for k, _ in entries)
        label_w = max(84.0, min(150.0, max_label_w + 16.0))
        label_w = min(label_w, avail_w * 0.32)
        value_w = avail_w - label_w
        rows = []
        for key, value in entries:
            rows.append([
                Paragraph(self.composer.markup(key or '\u00a0', reg), self.styles['meta_label']),
                Paragraph(self.composer.markup(value if value != '' else '\u00a0', reg), self.styles['meta_value']),
            ])
        table = Table(rows, colWidths=[label_w, value_w], hAlign='LEFT')
        table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), reg.name),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (0, -1), 0.0),
            ('RIGHTPADDING', (0, 0), (0, -1), 8.0),
            ('LEFTPADDING', (1, 0), (1, -1), 10.0),
            ('RIGHTPADDING', (1, 0), (1, -1), 0.0),
            ('TOPPADDING', (0, 0), (-1, -1), 4.0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4.0),
            ('LINEABOVE', (0, 0), (-1, 0), 0.55, _c(_RULE_DARK)),
            ('LINEBELOW', (0, -1), (-1, -1), 0.55, _c(_RULE_DARK)),
        ]))
        return [table]

    def _cover_flowables(self) -> list:
        from reportlab.platypus import Paragraph

        doc = self.doc
        fonts = self.fonts
        story: list = []
        title = str(doc.title or '')
        if title.strip():
            story.append(Paragraph(self.composer.markup(title.strip(), fonts.bold), self.styles['title']))
        subtitle = str(doc.subtitle or '')
        if subtitle.strip():
            story.append(Paragraph(self.composer.markup(subtitle.strip(), fonts.italic), self.styles['subtitle']))
        brand = str(doc.brand_line or '')
        if brand.strip():
            story.append(Paragraph(self.composer.markup(brand.strip(), fonts.regular), self.styles['brand']))
        story.extend(self._metadata_flowables())
        note = str(doc.note or '')
        if note.strip():
            story.append(Paragraph(self.composer.markup(note, fonts.regular), self.styles['note']))
        warnings = [str(w) for w in (doc.warnings or []) if str(w).strip()]
        if warnings:
            title_text = str(doc.warnings_title or '').strip()
            if title_text:
                story.append(Paragraph(self.composer.markup(title_text, fonts.bold), self.styles['warning_title']))
            bullet = self.composer.markup('•  ', fonts.regular)
            for item in warnings:
                story.append(Paragraph(bullet + self.composer.markup(item, fonts.regular), self.styles['warning_item']))
        return story

    # -- headings ---------------------------------------------------------
    def _section_heading(self, number: int, title: str):
        from reportlab.platypus import Paragraph

        class _OutlineParagraph(Paragraph):
            _outline_key = None
            _outline_title = ''

            def draw(self):
                canv = self.canv
                if self._outline_key:
                    try:
                        canv.bookmarkPage(self._outline_key)
                        canv.addOutlineEntry(self._outline_title, self._outline_key, level=0)
                    except Exception:
                        # Bookmarks are a convenience; never fail the export for them.
                        pass
                super().draw()

        plain_title = _clean_text(title).strip()
        number_markup = self.composer.markup(str(number), self.fonts.bold)
        title_markup = self.composer.markup(title, self.fonts.bold)
        markup = f'<font color="{_ACCENT}">{number_markup}</font>  {title_markup}'
        para = _OutlineParagraph(markup, self.styles['section'])
        para._outline_key = f'segreport-section-{number}'
        para._outline_title = (f'{number} {plain_title}').strip()
        return para

    def _section_rule(self):
        from reportlab.platypus import HRFlowable

        return HRFlowable(width='100%', thickness=0.65, color=_c(_RULE_DARK), spaceBefore=2.0, spaceAfter=10.0, hAlign='LEFT')

    def _subheading_flowable(self, text: str):
        from reportlab.platypus import Paragraph

        return Paragraph(self.composer.markup(str(text or ''), self.fonts.bold), self.styles['subheading'])

    def _heading_with_following(self, heading, next_flows: list, avail_w: float, avail_h: float) -> list:
        """Bind a subheading to the raw flows of the block or group that follows it.

        ReportLab's built-in keepWithNext explicitly refuses to wrap a following
        KeepTogether (it is a container flowable), which used to leave gallery
        subheadings alone at the bottom of a page while their figure group moved
        on. Instead we build ONE flat KeepTogether containing the heading and
        the group's raw flows when the whole group fits on a page, or fall back
        to the raw flows (with keepWithNext still active) for oversized groups so
        that ReportLab can paginate them naturally. A group is a figure's raw
        parts or a summary table followed by its explanatory note.
        No KeepTogether is nested.
        """
        from reportlab.platypus import KeepTogether

        if not next_flows:
            return [heading]
        total = self._flowables_height([heading] + list(next_flows), avail_w)
        if total is not None and total <= avail_h * 0.97:
            # The outer KeepTogether owns the binding; disable the paragraph's
            # own keepWithNext so ReportLab does not wrap it a second time.
            heading.keepWithNext = 0
            return [KeepTogether([heading] + list(next_flows))]
        # Degrade for tall/oversized content: do not force a giant KeepTogether.
        # Raw flows remain splittable page by page; the heading's keepWithNext
        # binds it to the first raw flowable (image / pair table), not to a
        # container. If even that first unit cannot share a fresh page with the
        # heading it simply starts the next page together.
        heading.keepWithNext = 1
        return [heading] + list(next_flows)

    # -- blocks -----------------------------------------------------------
    def _block_flowables(self, block, avail_w: float, avail_h: float) -> list:
        from reportlab.platypus import Paragraph

        fonts = self.fonts
        if isinstance(block, ExportParagraph):
            text = str(block.text or '')
            if not text.strip():
                return []
            role = str(block.role or 'body')
            if role == 'command':
                return [Paragraph(self.composer.markup(text, fonts.mono), self.styles['command'])]
            if role == 'note':
                return [Paragraph(self.composer.markup(text, fonts.regular), self.styles['note'])]
            if role == 'muted':
                return [Paragraph(self.composer.markup(text, fonts.regular), self.styles['muted'])]
            if role == 'warning':
                bullet = self.composer.markup('•  ', fonts.regular)
                return [Paragraph(bullet + self.composer.markup(text, fonts.regular), self.styles['warning_item'])]
            return [Paragraph(self.composer.markup(text, fonts.regular), self.styles['body'])]

        if isinstance(block, ExportBullets):
            ordered = bool(block.ordered)
            flows: list = []
            counter = 0
            for raw in (block.items or []):
                item = '' if raw is None else str(raw)
                if not item.strip():
                    continue
                counter += 1
                prefix = f'{counter}.' if ordered else '•'
                markup = self.composer.markup(prefix, fonts.regular) + '  ' + self.composer.markup(item, fonts.regular)
                flows.append(Paragraph(markup, self.styles['bullet']))
            return flows

        if isinstance(block, ExportHeading):
            text = str(block.text or '')
            if not text.strip():
                return []
            return [self._subheading_flowable(text)]

        if isinstance(block, ExportTable):
            return self._table_flowable(block, avail_w)

        if isinstance(block, ExportFigure):
            return self._figure_flowables(block, avail_w, avail_h)

        raise ExportError(f'Unsupported export block for PDF: {type(block).__name__}')

    # -- tables -----------------------------------------------------------
    def _max_token_width(self, text: str, face: PdfFace, size: float) -> float:
        from reportlab.pdfbase.pdfmetrics import stringWidth

        cleaned = _clean_text(text)
        best = 0.0
        buf: list[str] = []

        def flush() -> None:
            nonlocal best, buf
            if buf:
                width = self.composer.text_width(''.join(buf), face, size)
                if width > best:
                    best = width
                buf = []

        for ch in cleaned:
            if ch == '\n' or ch.isspace():
                flush()
                continue
            if _is_cjk_char(ch):
                flush()
                real_face = self.composer.face_for(ch, face)
                width = stringWidth(ch, real_face.name, size)
                if width > best:
                    best = width
                continue
            buf.append(ch)
        flush()
        return best

    def _table_widths(self, headers: list[str], rows: list[list[str]], has_header: bool, avail_w: float,
                      body_size: float, header_size: float, numeric: list[bool]) -> tuple[list[float], bool]:
        fonts = self.fonts
        reg = fonts.regular
        bold = fonts.bold
        pad = 8.0  # 4pt left + 4pt right padding
        slack = 1.3  # protects words/numbers from being split by rounding at the wrap boundary
        n = len(numeric)
        mins: list[float] = []
        prefs: list[float] = []
        for j in range(n):
            body_cells = [r[j] for r in rows] if rows else []
            max_body = max((self.composer.text_width(c if c != '' else '\u00a0', reg, body_size) for c in body_cells), default=0.0)
            tok_body = max((self._max_token_width(c, reg, body_size) for c in body_cells), default=0.0)
            htext = headers[j] if has_header else ''
            max_header = self.composer.text_width(htext, bold, header_size) if htext else 0.0
            tok_header = self._max_token_width(htext, bold, header_size) if htext else 0.0
            # Prefer keeping a whole header on one line. Only genuinely long
            # headers (wider than 30% of the frame) are allowed to wrap.
            header_need = 0.0
            if htext:
                header_cap = max(tok_header + pad + slack, avail_w * 0.30)
                header_need = min(max_header + pad + slack, header_cap)
            if numeric[j]:
                # Numeric values stay on one line (no truncation or wrapping).
                body_min = max_body + pad + slack
                pref_c = max(max_body, max_header) + pad + slack
            else:
                # Allow very long unbroken text to wrap instead of demanding the page.
                body_min = min(tok_body + pad + slack, max(24.0, avail_w * 0.5))
                pref_c = max(max_body, max_header) + pad + slack
                pref_c = min(pref_c, max(avail_w * 0.45, header_need, body_min))
            min_c = max(16.0, body_min, header_need)
            pref_c = max(min_c, pref_c)
            mins.append(min_c)
            prefs.append(pref_c)
        total_min = sum(mins)
        total_pref = sum(prefs)
        feasible = total_min <= avail_w + 0.01
        if total_pref <= avail_w and total_pref > 0:
            extra = avail_w - total_pref
            widths = [p + extra * (p / total_pref) for p in prefs]
        elif total_min <= avail_w:
            rem = avail_w - total_min
            wants = [max(0.0, prefs[i] - mins[i]) for i in range(n)]
            tw = sum(wants)
            if tw > 0:
                widths = [mins[i] + rem * wants[i] / tw for i in range(n)]
            elif total_min > 0:
                widths = [mins[i] + rem * mins[i] / total_min for i in range(n)]
            else:
                widths = [avail_w / n] * n
        else:
            widths = [m * avail_w / total_min for m in mins]
        # Guard against floating point drift: widths must sum exactly to avail_w.
        drift = avail_w - sum(widths)
        if widths:
            widths[-1] += drift
        return widths, feasible

    def _table_flowable(self, block: ExportTable, avail_w: float) -> list:
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import Paragraph, Table, TableStyle

        raw_headers = ['' if h is None else str(h) for h in (block.headers or [])]
        raw_rows = [['' if c is None else str(c) for c in row] for row in (block.rows or [])]
        ncols = max([len(raw_headers)] + [len(r) for r in raw_rows], default=0)
        if ncols == 0:
            return []
        has_header = len(raw_headers) > 0
        headers = raw_headers + [''] * (ncols - len(raw_headers))
        rows = [r + [''] * (ncols - len(r)) for r in raw_rows]
        if not has_header and not rows:
            return []

        numeric: list[bool] = []
        for j in range(ncols):
            values = [r[j].strip() for r in rows if r[j].strip() != '']
            numeric.append(bool(values) and all(_numeric_like(v) for v in values))

        if ncols <= 6:
            body_size, header_size = 8.8, 8.0
        elif ncols <= 8:
            body_size, header_size = 8.3, 7.7
        elif ncols <= 10:
            body_size, header_size = 7.9, 7.4
        elif ncols <= 12:
            body_size, header_size = 7.7, 7.25
        else:
            body_size, header_size = 7.4, 7.05

        widths: list[float] = []
        for _ in range(10):
            widths, feasible = self._table_widths(headers, rows, has_header, avail_w, body_size, header_size, numeric)
            if feasible:
                break
            body_size *= 0.94
            header_size *= 0.94
            if body_size < 6.0:
                break

        fonts = self.fonts
        ink = _c(_INK)
        has_cjk = any(_is_cjk_char(ch) for text in (headers + [c for row in rows for c in row]) for ch in text)
        wrap_mode = 'CJK' if has_cjk else 'LTR'
        header_styles: dict[int, object] = {}
        body_styles: dict[int, object] = {}
        for alignment in (0, 2):
            header_styles[alignment] = ParagraphStyle(
                f'SRTableHead{alignment}', fontName=fonts.bold.name, fontSize=header_size,
                leading=header_size * 1.3, textColor=ink, alignment=alignment, wordWrap=wrap_mode, splitLongWords=1,
            )
            body_styles[alignment] = ParagraphStyle(
                f'SRTableBody{alignment}', fontName=fonts.regular.name, fontSize=body_size,
                leading=body_size * 1.32, textColor=ink, alignment=alignment, wordWrap=wrap_mode, splitLongWords=1,
            )
        # First column is always left-aligned; numeric columns right-aligned; text columns left.
        aligns = [0 if j == 0 else (2 if numeric[j] else 0) for j in range(ncols)]

        data: list[list] = []
        if has_header:
            header_row = []
            for j in range(ncols):
                text = headers[j] if headers[j] != '' else '\u00a0'
                header_row.append(Paragraph(self.composer.markup(text, fonts.bold), header_styles[aligns[j]]))
            data.append(header_row)
        for row in rows:
            cells = []
            for j in range(ncols):
                text = row[j] if row[j] != '' else '\u00a0'
                cells.append(Paragraph(self.composer.markup(text, fonts.regular), body_styles[aligns[j]]))
            data.append(cells)
        if not data:
            return []

        table = Table(data, colWidths=widths, repeatRows=1 if has_header else 0, hAlign='LEFT')
        cmds: list = [
            ('FONTNAME', (0, 0), (-1, -1), fonts.regular.name),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 4.0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4.0),
            ('TOPPADDING', (0, 0), (-1, -1), 3.1),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3.3),
            ('LINEABOVE', (0, 0), (-1, 0), 0.65, _c(_RULE_DARK)),
        ]
        if has_header:
            cmds.append(('BACKGROUND', (0, 0), (-1, 0), _c(_TABLE_HEAD_BG)))
            cmds.append(('LINEBELOW', (0, 0), (-1, 0), 0.7, _c(_RULE_STRONG)))
        data_start = 1 if has_header else 0
        if len(data) > data_start:
            cmds.append(('ROWBACKGROUNDS', (0, data_start), (-1, -1), [_c('#ffffff'), _c(_TABLE_ALT_BG)]))
            # Light hairline between every pair of data rows.
            cmds.append(('LINEBELOW', (0, data_start), (-1, -1), 0.3, _c(_HAIR)))
        cmds.append(('LINEBELOW', (0, -1), (-1, -1), 0.65, _c(_RULE_DARK)))
        table.setStyle(TableStyle(cmds))
        return [table]

    # -- figures ----------------------------------------------------------
    @staticmethod
    def _png_size(png: object) -> tuple[float, float]:
        try:
            from PIL import Image as PILImage

            with PILImage.open(io.BytesIO(png)) as im:  # type: ignore[arg-type]
                w, h = im.size
        except Exception as exc:
            raise ExportError(f'PDF export could not read an embedded PNG figure: {exc}') from exc
        if w <= 0 or h <= 0:
            raise ExportError('PDF export received an embedded PNG figure with zero width or height')
        return float(w), float(h)

    def _figure_parts(self, fig: ExportFigure, avail_w: float, avail_h: float) -> list:
        """Build the raw, ungrouped flowables for one figure and its caption."""
        from reportlab.platypus import Image as RLImage
        from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

        fonts = self.fonts
        self.figure_counter += 1
        number = self.figure_counter
        word = str(self.doc.figure_word or '').strip()
        prefix = f'{word} {number}.' if word else f'{number}.'
        caption = '' if fig.caption is None else str(fig.caption)
        caption_text = prefix + (f' {caption}' if caption.strip() else '')
        caption_para = Paragraph(self.composer.markup(caption_text, fonts.italic), self.styles['caption'])

        if fig.second_png is None:
            img_w, img_h = self._png_size(fig.png)
            max_w = min(360.0, avail_w)
            max_h = min(470.0, max(72.0, avail_h - 160.0))
            scale = min(max_w / img_w, max_h / img_h)
            draw_w = max(1.0, img_w * scale)
            draw_h = max(1.0, img_h * scale)
            image = RLImage(io.BytesIO(fig.png), width=draw_w, height=draw_h)
            image.hAlign = 'CENTER'
            flows: list = [image, caption_para]
            note = str(fig.note or '')
            if note.strip():
                flows.append(Paragraph(self.composer.markup(note, fonts.regular), self.styles['fig_note']))
            return flows

        # Paired A/B gallery figure: two columns, per-column label and note,
        # one shared caption below.
        img_a_w, img_a_h = self._png_size(fig.png)
        img_b_w, img_b_h = self._png_size(fig.second_png)
        label_a = str(fig.first_label or 'A')
        label_b = str(fig.second_label or 'B')
        note_a, note_b, unparsed_note = _split_pair_note(fig.note)

        col_w = avail_w / 2.0
        cell_pad = 5.0
        max_img_w = max(24.0, col_w - 2.0 * cell_pad)
        max_img_h = min(470.0, max(72.0, avail_h - 180.0))

        def fitted(png: bytes, w: float, h: float):
            scale = min(max_img_w / w, max_img_h / h)
            dw = max(1.0, w * scale)
            dh = max(1.0, h * scale)
            image = RLImage(io.BytesIO(png), width=dw, height=dh)
            image.hAlign = 'CENTER'
            return image

        def cell(label: str, png: bytes, w: float, h: float, note: str) -> list:
            content: list = []
            if label.strip():
                content.append(Paragraph(self.composer.markup(label, fonts.bold), self.styles['pair_label']))
                content.append(Spacer(1, 2.5))
            content.append(fitted(png, w, h))
            if note.strip():
                content.append(Spacer(1, 2.5))
                content.append(Paragraph(self.composer.markup(note, fonts.regular), self.styles['pair_note']))
            return content

        cells = [
            cell(label_a, fig.png, img_a_w, img_a_h, note_a),
            cell(label_b, fig.second_png, img_b_w, img_b_h, note_b),
        ]
        pair_table = Table([cells], colWidths=[col_w, avail_w - col_w], hAlign='LEFT')
        pair_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), fonts.regular.name),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), cell_pad),
            ('RIGHTPADDING', (0, 0), (-1, -1), cell_pad),
            ('TOPPADDING', (0, 0), (-1, -1), 0.0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0.0),
        ]))

        flows = [pair_table, caption_para]
        if unparsed_note:
            flows.append(Paragraph(self.composer.markup(unparsed_note, fonts.regular), self.styles['fig_note']))
        return flows

    def _figure_flowables(self, fig: ExportFigure, avail_w: float, avail_h: float) -> list:
        """A standalone figure: its raw parts wrapped in KeepTogether when they fit."""
        return self._maybe_keep(self._figure_parts(fig, avail_w, avail_h), avail_w, avail_h)

    # -- document ---------------------------------------------------------
    def _build_story(self) -> list:
        from reportlab.platypus import NextPageTemplate, PageBreak, Spacer

        story: list = []
        story.extend(self._cover_flowables())
        current = 'portrait'
        number = 0
        for section in (self.doc.sections or []):
            landscape_section = any(
                isinstance(b, ExportTable) and bool(getattr(b, 'landscape', False))
                for b in (section.blocks or [])
            )
            want = 'landscape' if landscape_section else 'portrait'
            avail_w, avail_h = self._content_size(want)
            # Render each block to raw flowables first. Figures stay ungrouped
            # here so a preceding ExportHeading can be placed in the SAME flat
            # KeepTogether instead of sitting orphaned above a KeepTogether
            # that ReportLab's keepWithNext refuses to bind to. A label heading
            # also owns its table and an immediately following note paragraph:
            # the summary builder emits those three blocks as one visual group,
            # and the note must not be left alone after the table fills a page.
            entries: list[tuple[object, list]] = []
            for block in (section.blocks or []):
                if isinstance(block, ExportFigure):
                    flows = self._figure_parts(block, avail_w, avail_h)
                else:
                    flows = self._block_flowables(block, avail_w, avail_h)
                if flows:
                    entries.append((block, flows))
            block_flows: list = []
            i = 0
            while i < len(entries):
                block, flows = entries[i]
                if isinstance(block, ExportHeading) and i + 1 < len(entries):
                    next_block, next_flows = entries[i + 1]
                    if not isinstance(next_block, ExportHeading):
                        # Keep a label heading, its export table and an optional
                        # trailing note together as one block. The note is only
                        # bound to a table: it remains an ordinary paragraph
                        # elsewhere (for example the section-level muted intro).
                        following = list(next_flows)
                        consumed = 1
                        if isinstance(next_block, ExportTable) and i + 2 < len(entries):
                            after_block, after_flows = entries[i + 2]
                            if (
                                isinstance(after_block, ExportParagraph)
                                and str(getattr(after_block, 'role', '') or '').strip() == 'note'
                            ):
                                following.extend(after_flows)
                                consumed = 2
                        block_flows.extend(self._heading_with_following(flows[0], following, avail_w, avail_h))
                        i += 1 + consumed
                        continue
                if isinstance(block, ExportFigure):
                    block_flows.extend(self._maybe_keep(flows, avail_w, avail_h))
                else:
                    block_flows.extend(flows)
                i += 1
            if not block_flows:
                # Never emit a page that contains only a heading.
                continue
            if want != current:
                story.append(NextPageTemplate(want))
                current = want
            story.append(PageBreak())
            number += 1
            story.append(self._section_heading(number, str(section.title or '')))
            story.append(self._section_rule())
            story.extend(block_flows)
        if not story:
            # Never emit a zero-page PDF for an empty document: a single minimal
            # page still carries the configured footer and page number.
            story.append(Spacer(1, 1.0))
        return story

    def _missing_error(self) -> ExportError:
        missing = sorted(self.composer.missing, key=ord)
        shown = missing[:24]
        detail = ', '.join(f'{ch!r} (U+{ord(ch):04X})' for ch in shown)
        if len(missing) > len(shown):
            detail += f', ... and {len(missing) - len(shown)} more'
        if self.fonts.explicit:
            source = f'the selected PDF font {self.fonts.regular.path}'
        else:
            source = 'the available PDF fonts'
        return ExportError(
            f'PDF export cannot render {len(missing)} character(s) missing from {source}: {detail}. '
            'No silent replacement boxes were emitted. Pass --pdf-font PATH with a TrueType (.ttf) '
            'font that covers these characters (for Chinese text install a CJK font or choose a CJK-capable .ttf).'
        )

    def render(self) -> bytes:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate

        doc = self.doc
        story = self._build_story()
        # Pre-compose the footer and validate every character the canvas-side
        # footer/page number will need before any PDF bytes are produced.
        self._footer_markup = self.composer.markup(str(doc.footer or ''), self.fonts.regular)
        self.composer.markup(''.join(str(d) for d in range(10)), self.fonts.regular)
        self.composer.markup('第页' if self._is_zh else 'page', self.fonts.regular)
        if self.composer.missing:
            raise self._missing_error()

        buf = io.BytesIO()
        portrait_w, portrait_h = A4
        land_w, land_h = landscape(A4)
        portrait_frame = Frame(
            _MARGIN_X, _MARGIN_BOTTOM,
            portrait_w - 2.0 * _MARGIN_X, portrait_h - _MARGIN_TOP - _MARGIN_BOTTOM,
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id='sr_portrait_frame',
        )
        landscape_frame = Frame(
            _MARGIN_X, _MARGIN_BOTTOM,
            land_w - 2.0 * _MARGIN_X, land_h - _MARGIN_TOP - _MARGIN_BOTTOM,
            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id='sr_landscape_frame',
        )
        templates = [
            PageTemplate(id='portrait', frames=[portrait_frame], onPage=self._on_page, pagesize=A4),
            PageTemplate(id='landscape', frames=[landscape_frame], onPage=self._on_page, pagesize=landscape(A4)),
        ]
        doc_template = BaseDocTemplate(
            buf,
            pagesize=A4,
            pageTemplates=templates,
            leftMargin=_MARGIN_X,
            rightMargin=_MARGIN_X,
            topMargin=_MARGIN_TOP,
            bottomMargin=_MARGIN_BOTTOM,
            title=str(doc.title or 'segreport'),
            author='segreport',
            subject=str(doc.subtitle or doc.title or 'segreport report'),
            creator='segreport',
            allowSplitting=1,
            initialFontName=self.fonts.regular.name,
            initialFontSize=10.0,
            initialLeading=12.0,
        )
        doc_template.build(story)
        data = buf.getvalue()
        if not data.startswith(b'%PDF-'):
            raise ExportError('PDF backend did not produce a PDF document')
        return bytes(data)


def render_pdf(doc: ExportDocument, fonts: PdfFonts) -> bytes:
    """Render an ExportDocument to PDF bytes using fonts from resolve_pdf_font.

    Raises ExportError when the resolved fonts lack glyphs for visible text or
    when an embedded figure cannot be read.
    """
    if fonts is None or not isinstance(fonts, PdfFonts):
        raise ExportError('render_pdf expects the PdfFonts object returned by resolve_pdf_font')
    return _PdfRenderer(doc, fonts).render()
