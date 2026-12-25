from __future__ import annotations

"""Backend-independent document model for native DOCX/PDF exports.

The HTML report remains the source of truth for wording, tables and figures.
Report/compare views already contain localized headings and pre-formatted cells;
this module rearranges them into ordered sections and blocks. The two native
backends only render these blocks and never recompute metrics.
"""

import base64
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import charts, i18n

if TYPE_CHECKING:
    from ..compare import CompareBundle
    from ..pipeline import ReportBundle


@dataclass(frozen=True)
class ExportParagraph:
    """role: 'body' | 'muted' | 'note' | 'warning' | 'command'."""

    text: str
    role: str = 'body'


@dataclass(frozen=True)
class ExportBullets:
    items: list[str]
    ordered: bool = True


@dataclass(frozen=True)
class ExportHeading:
    text: str


@dataclass(frozen=True)
class ExportTable:
    headers: list[str]
    rows: list[list[str]]
    landscape: bool = False
    # Keep short tables intact in flowing backends (currently DOCX). In Word, a
    # small summary table otherwise splits an orphan row or its trailing note
    # onto the next page. Large per-case tables stay breakable and repeat headers.
    keep_together: bool = False


@dataclass(frozen=True)
class ExportFigure:
    """An embedded PNG figure; a second image makes an A/B paired figure."""

    png: bytes
    alt: str
    caption: str = ''
    note: str = ''
    second_png: bytes | None = None
    second_alt: str | None = None
    first_label: str | None = None
    second_label: str | None = None


ExportBlock = ExportParagraph | ExportBullets | ExportHeading | ExportTable | ExportFigure


@dataclass(frozen=True)
class ExportSection:
    title: str
    blocks: list[ExportBlock] = field(default_factory=list)


@dataclass(frozen=True)
class ExportDocument:
    kind: str
    lang: str
    filename_base: str
    title: str
    subtitle: str
    brand_line: str
    metadata: list[tuple[str, str]]
    note: str | None
    warnings_title: str
    warnings: list[str]
    sections: list[ExportSection]
    footer: str
    figure_word: str


def _data_png(uri: str) -> bytes:
    prefix = 'data:image/png;base64,'
    if not uri.startswith(prefix):
        raise ValueError('expected an embedded PNG data URI')
    return base64.b64decode(uri[len(prefix):])


def _report_chart_figures(bundle: ReportBundle, t: dict) -> list[ExportFigure]:
    figures: list[ExportFigure] = []

    def add(png: object, caption: str) -> None:
        if png is None:
            return
        if not isinstance(png, bytes):
            raise TypeError('chart PNG renderer did not return bytes')
        figures.append(ExportFigure(png=png, alt=caption, caption=caption))

    caption = t['chart_metrics']
    add(charts.metrics_bar_svg(bundle.summaries, ('dsc', 'iou'), ylim=(0.0, 1.08), ylabel='score', aria_label=caption, as_png=True), caption)
    dist_unit = 'pixels / voxels' if bundle.spacing_assumed else 'mm'
    caption = t['chart_distance']
    add(charts.metrics_bar_svg(bundle.summaries, ('hd95', 'asd'), ylim=None, ylabel=f'distance ({dist_unit})', aria_label=caption, as_png=True), caption)
    caption = t['chart_dsc_dist']
    add(charts.dsc_boxplot_svg(bundle.summaries, bundle.results, aria_label=caption, as_png=True), caption)
    caption = t['chart_size_scatter']
    add(charts.size_scatter_svg(bundle.summaries, bundle.results, aria_label=caption, as_png=True), caption)
    return figures


def _report_document(bundle: ReportBundle, view: dict) -> ExportDocument:
    t = view['t']
    metadata = [
        (t['generated'], view['generated_at']),
        (t['version'], view['version']),
        (t['input_type'], view['kind']),
        (t['labels'], view['labels_text']),
        (t['spacing'], view['spacing_text']),
    ]

    summary: list[ExportBlock] = [ExportParagraph(t['summary_note'], 'muted')]
    for row in view['summary_rows']:
        summary.append(ExportHeading(f"{t['label']} {row['label']} · {t['cases']}: {row['n_cases']}"))
        headers = [t['metric'], t['mean'], t['sd'], t['ci95'], t['n_defined'], t['n_undefined']]
        rows = [[m['name'], m['mean'], m['sd'], m['ci'], str(m['n']), str(m['n_undefined'])] for m in row['metrics']]
        summary.append(ExportTable(headers=headers, rows=rows, keep_together=True))
        summary.append(ExportParagraph(f"{t['empty_gt']}: {row['empty_gt']} · {t['empty_pred']}: {row['empty_pred']}", 'note'))

    chart_figures = _report_chart_figures(bundle, t)
    chart_blocks: list[ExportBlock] = list(chart_figures) if chart_figures else [ExportParagraph(t['no_defined'], 'muted')]

    gallery: list[ExportBlock] = [ExportParagraph(t['overlay_legend'], 'muted')]
    for sec in view['worst_sections']:
        gallery.append(ExportHeading(sec['title']))
        if not sec['entries']:
            gallery.append(ExportParagraph(t['no_defined'], 'muted'))
        for e in sec['entries']:
            caption = f"{t['case']} {e['case_id']} · {t['label']} {e['label']} · {e['metric_name']} = {e['value']}"
            alt = f"{t['case']} {e['case_id']}, {t['label']} {e['label']}, {e['metric_name']} {e['value']}, overlay"
            gallery.append(ExportFigure(png=_data_png(e['uri']), alt=alt, caption=caption, note=e.get('overlay_note') or ''))

    per_case: list[ExportBlock] = [ExportTable(headers=list(view['case_headers']), rows=[list(r) for r in view['cases']], landscape=True)]

    methods: list[ExportBlock] = [
        ExportBullets(list(view['methods'])),
        ExportHeading(t['reproduce']),
        ExportParagraph(view['reproduce'], 'command'),
    ]
    limitations: list[ExportBlock] = [ExportBullets(list(view['limitations']))]

    sections = [
        ExportSection(t['summary'], summary),
        ExportSection(t['charts'], chart_blocks),
        ExportSection(t['worst_cases'], gallery),
        ExportSection(t['per_case'], per_case),
        ExportSection(t['methods_title'], methods),
        ExportSection(t['limitations_title'], limitations),
    ]
    return ExportDocument(
        kind='report',
        lang=view['lang'],
        filename_base='report',
        title=t['title'],
        subtitle=t['subtitle'],
        brand_line=f"segreport · {t['masthead']}",
        metadata=metadata,
        note=view.get('note'),
        warnings_title=t['warnings'],
        warnings=list(view.get('warnings') or []),
        sections=sections,
        footer=view['footer'],
        figure_word=t['figure'],
    )


def _compare_document(bundle: CompareBundle, view: dict) -> ExportDocument:
    t = view['t']
    metadata = [
        (t['generated'], view['generated_at']),
        (t['version'], view['version']),
        (t['input_type'], view['kind']),
        (t['labels'], view['labels_text']),
        (t['baseline'], view['baseline_dir']),
        (t['candidate'], view['candidate_dir']),
        (t['spacing'], view['spacing_text']),
    ]

    summary: list[ExportBlock] = [ExportParagraph(t['direction_note'], 'muted')]
    headers = [
        t['metric'], t['n_pairs'], t['mean_a'], t['mean_b'], t['delta'], t['delta_ci'],
        t['b_better'], t['a_better'], t['tie'], t['only_a'], t['only_b'], t['both_undefined'],
    ]
    for row in view['summary_rows']:
        summary.append(ExportHeading(f"{t['label']} {row['label']} · {t['cases']}: {row['n_cases']}"))
        rows = [
            [
                m['name'], str(m['n_pairs']), m['mean_a'], m['mean_b'], m['mean_delta'], m['delta_ci'],
                str(m['b_better']), str(m['a_better']), str(m['ties']), str(m['only_a']), str(m['only_b']), str(m['both_undefined']),
            ]
            for m in row['metrics']
        ]
        summary.append(ExportTable(headers=list(headers), rows=rows, landscape=True, keep_together=True))
    summary.append(ExportParagraph(t['excluded_note'], 'note'))

    gallery: list[ExportBlock] = [ExportParagraph(t['overlay_legend'], 'muted')]
    for sec in view['gallery_sections']:
        gallery.append(ExportHeading(sec['title']))
        if not sec['entries']:
            gallery.append(ExportParagraph(t['no_defined'], 'muted'))
        for e in sec['entries']:
            unit = f" {e['unit']}" if e.get('unit') else ''
            caption = (
                f"{t['case']} {e['case_id']} · {t['label']} {e['label']} · {e['metric']}: "
                f"A {e['a_text']}{unit} → B {e['b_text']}{unit}; Δ{e['metric']} = {e['delta_text']}{unit}"
            )
            notes = []
            if e.get('note_a'):
                notes.append(f"A: {e['note_a']}")
            if e.get('note_b'):
                notes.append(f"B: {e['note_b']}")
            gallery.append(ExportFigure(
                png=_data_png(e['uri_a']),
                alt=f"A: {t['case']} {e['case_id']} / {t['label']} {e['label']}",
                caption=caption,
                note=' · '.join(notes),
                second_png=_data_png(e['uri_b']),
                second_alt=f"B: {t['case']} {e['case_id']} / {t['label']} {e['label']}",
                first_label='A',
                second_label='B',
            ))

    pair_headers = [
        t['case'], t['label'], 'DSC A', 'DSC B', 'ΔDSC',
        f"{view['hd95_header']} A", f"{view['hd95_header']} B", 'ΔHD95', t['undefined_reasons'],
    ]
    pairs: list[ExportBlock] = [
        ExportParagraph(t['pairs_table_note'], 'muted'),
        ExportTable(headers=pair_headers, rows=[list(r) for r in view['pair_rows']], landscape=True),
    ]

    methods: list[ExportBlock] = [
        ExportBullets(list(view['methods'])),
        ExportHeading(t['limitations_title']),
        ExportBullets(list(view['limitations'])),
        ExportHeading(t['reproduce']),
        ExportParagraph(view['reproduce'], 'command'),
    ]
    sections = [
        ExportSection(t['summary'], summary),
        ExportSection(t['degrade_title'], gallery),
        ExportSection(t['pairs_title'], pairs),
        ExportSection(t['methods_title'], methods),
    ]
    return ExportDocument(
        kind='compare',
        lang=view['lang'],
        filename_base='compare',
        title=t['title'],
        subtitle=t['subtitle'],
        brand_line=f"segreport · {t['masthead']}",
        metadata=metadata,
        note=view.get('note'),
        warnings_title=t['warnings'],
        warnings=list(view.get('warnings') or []),
        sections=sections,
        footer=view['footer'],
        figure_word=t['figure'],
    )


def build_export_document(bundle, view: dict, kind: str) -> ExportDocument:
    """Build the native-export document from an already rendered report view."""
    if kind == 'report':
        return _report_document(bundle, view)
    if kind == 'compare':
        return _compare_document(bundle, view)
    raise ValueError(f'unknown export document kind: {kind!r}')
