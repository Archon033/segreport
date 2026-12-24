from __future__ import annotations

"""Optional native DOCX/PDF export orchestration.

Backends are imported lazily so the core install has no new dependencies.
Preflight validation runs before evaluation starts; rendering happens after
the HTML/CSV/JSON outputs are written, and bytes are written only after every
requested backend succeeded."""

from pathlib import Path

from ..errors import ExportError
from .export_model import ExportDocument, build_export_document

EXPORT_FORMATS = ('docx', 'pdf')


def parse_export_option(value: str) -> tuple[str, ...]:
    """Parse --export VALUE (comma-separated: docx, pdf) into canonical order."""
    parts = [p.strip().lower() for p in str(value).split(',') if p.strip()]
    if not parts:
        raise ValueError('--export expects a comma-separated list: docx, pdf')
    unknown = sorted(set(parts) - set(EXPORT_FORMATS))
    if unknown:
        raise ValueError(f'--export accepts only docx and pdf, got: {", ".join(unknown)}')
    return tuple(fmt for fmt in EXPORT_FORMATS if fmt in set(parts))


def normalize_export_formats(formats) -> tuple[str, ...]:
    if formats is None:
        return ()
    if isinstance(formats, str):
        return parse_export_option(formats)
    items = list(formats)
    if not items:
        return ()
    raw = [str(v).strip().lower() for v in items if str(v).strip()]
    if not raw:
        raise ValueError('--export expects a comma-separated list: docx, pdf')
    unknown = sorted(set(raw) - set(EXPORT_FORMATS))
    if unknown:
        raise ValueError(f'unknown export format(s): {", ".join(unknown)}')
    return tuple(fmt for fmt in EXPORT_FORMATS if fmt in set(raw))


def _require_module(module: str, fmt: str, exc: ImportError):
    labels = {'docx': 'DOCX (python-docx)', 'pdf': 'PDF (ReportLab)'}
    raise ExportError(
        f'{labels[fmt]} export needs an optional dependency that is not installed ({exc}). '
        'Install native export support with: pip install "segreport[export]"'
    ) from exc


def ensure_export_ready(lang: str, formats, pdf_font: str | Path | None = None) -> tuple[str, ...]:
    """Validate requested native exports before any evaluation work starts.

    Raises ExportError with an actionable message for unknown formats, a
    --pdf-font without PDF, missing optional dependencies, or a missing
    Chinese-capable font for a Chinese PDF.
    """
    try:
        normalized = normalize_export_formats(formats)
    except ValueError as exc:
        raise ExportError(str(exc)) from exc
    pdf_font = Path(pdf_font) if pdf_font is not None else None
    if pdf_font is not None and 'pdf' not in normalized:
        raise ExportError('--pdf-font is only valid together with PDF export (--export pdf or --export docx,pdf)')
    if not normalized:
        return normalized
    if 'docx' in normalized:
        try:
            import docx  # noqa: F401
        except ImportError as exc:
            _require_module('docx', 'docx', exc)
    if 'pdf' in normalized:
        try:
            import reportlab  # noqa: F401
        except ImportError as exc:
            _require_module('reportlab', 'pdf', exc)
        from .export_pdf import resolve_pdf_font

        resolve_pdf_font(lang, pdf_font)
    return normalized


def write_exports(bundle, view: dict, kind: str) -> dict[str, Path]:
    """Render and write requested native exports; returns CLI path keys."""
    cfg = bundle.config
    formats = normalize_export_formats(getattr(cfg, 'export_formats', ()))
    if not formats:
        return {}
    doc: ExportDocument = build_export_document(bundle, view, kind)
    rendered: dict[str, bytes] = {}
    if 'docx' in formats:
        try:
            from .export_docx import render_docx

            docx_bytes = render_docx(doc)
        except ImportError as exc:
            _require_module('docx', 'docx', exc)
        except ExportError:
            raise
        except Exception as exc:
            raise ExportError(f'DOCX export failed: {exc}') from exc
        if not isinstance(docx_bytes, (bytes, bytearray)):
            raise ExportError('DOCX backend did not return bytes')
        rendered['docx'] = bytes(docx_bytes)
    if 'pdf' in formats:
        try:
            from .export_pdf import render_pdf, resolve_pdf_font

            fonts = resolve_pdf_font(cfg.lang, getattr(cfg, 'pdf_font', None))
            pdf_bytes = render_pdf(doc, fonts)
        except ImportError as exc:
            _require_module('reportlab', 'pdf', exc)
        except ExportError:
            raise
        except Exception as exc:
            raise ExportError(f'PDF export failed: {exc}') from exc
        if not isinstance(pdf_bytes, (bytes, bytearray)):
            raise ExportError('PDF backend did not return bytes')
        rendered['pdf'] = bytes(pdf_bytes)
    out_dir = Path(cfg.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for fmt in formats:
        path = out_dir / f'{doc.filename_base}.{fmt}'
        path.write_bytes(rendered[fmt])
        paths[f'{kind}_{fmt}'] = path
    return paths