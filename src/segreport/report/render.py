from __future__ import annotations

import base64
import csv
import json
import re
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING

from jinja2 import Environment, FileSystemLoader

from ..io.loader import binary_mask, load_case
from ..metrics import METRIC_KEYS
from . import charts, i18n
from .export import normalize_export_formats

if TYPE_CHECKING:
    from ..pipeline import ReportBundle

METRIC_NAMES = {
    'dsc': 'DSC',
    'iou': 'IoU',
    'precision': 'Precision',
    'recall': 'Recall',
    'hd95': 'HD95',
    'asd': 'ASD',
}
DASH = '\u2013'


def paper_css() -> str:
    """Shared stylesheet for the single-report and comparison templates."""
    return (Path(__file__).parent / 'templates' / 'paper.css').read_text(encoding='utf-8')


def _fmt(value: float | None, nd: int = 4) -> str:
    return DASH if value is None else f'{float(value):.{nd}f}'


def _fmt6(value: float | None) -> str:
    return '' if value is None else f'{float(value):.6f}'


def _quote_arg(value: str) -> str:
    return f'"{value}"' if any(ch.isspace() for ch in value) else value


def _display_path(value: Path, placeholder: str) -> str:
    """Keep relative inputs usable; do not publish machine-specific roots."""
    text = str(value)
    windows = PureWindowsPath(text)
    if Path(text).is_absolute() or windows.drive or windows.root:
        return f'./path/to/{placeholder}'
    return text


def _reproduce_command(bundle: ReportBundle) -> str:
    cfg = bundle.config
    parts = [
        'segreport', 'report',
        '--gt', _quote_arg(_display_path(cfg.gt_dir, 'gt')),
        '--pred', _quote_arg(_display_path(cfg.pred_dir, 'pred')),
        '--out', _quote_arg(_display_path(cfg.out_dir, 'out')),
    ]
    if cfg.images_dir is not None:
        parts += ['--images', _quote_arg(_display_path(cfg.images_dir, 'images'))]
    if cfg.labels is not None:
        parts += ['--labels', ','.join(str(v) for v in cfg.labels)]
    if cfg.ignore_labels:
        parts += ['--ignore', ','.join(str(v) for v in cfg.ignore_labels)]
    if cfg.spacing is not None:
        parts += ['--spacing', ','.join(f'{v:g}' for v in cfg.spacing)]
    if cfg.top_k != 5:
        parts += ['--top-k', str(cfg.top_k)]
    if cfg.bootstrap != 1000:
        parts += ['--bootstrap', str(cfg.bootstrap)]
    if cfg.seed != 0:
        parts += ['--seed', str(cfg.seed)]
    if cfg.lang != 'en':
        parts += ['--lang', cfg.lang]
    if getattr(cfg, 'export_formats', ()):
        parts += ['--export', ','.join(normalize_export_formats(cfg.export_formats))]
    if getattr(cfg, 'pdf_font', None) is not None:
        parts += ['--pdf-font', _quote_arg(_display_path(cfg.pdf_font, 'font.ttf'))]
    return ' '.join(parts)


def _spacing_text(bundle: ReportBundle, t: dict) -> str:
    if bundle.spacing_assumed:
        return t['spacing_assumed']
    return ' × '.join(f'{v:g}' for v in bundle.spacing) + ' mm'


def _summary_rows(bundle: ReportBundle) -> list[dict]:
    rows: list[dict] = []
    for ls in bundle.summaries:
        metric_rows: list[dict] = []
        for key in METRIC_KEYS:
            ms = ls.metrics[key]
            ci = DASH
            if ms.ci_low is not None and ms.ci_high is not None:
                ci = f'{_fmt(ms.ci_low)}–{_fmt(ms.ci_high)}'
            metric_rows.append({
                'name': METRIC_NAMES.get(key, key),
                'mean': _fmt(ms.mean),
                'sd': _fmt(ms.sd),
                'ci': ci,
                'n': ms.n,
                'n_undefined': ms.n_undefined,
            })
        rows.append({
            'label': ls.label,
            'n_cases': ls.n_cases,
            'metrics': metric_rows,
            'empty_gt': ls.empty_gt_cases,
            'empty_pred': ls.empty_pred_cases,
        })
    return rows


def _case_rows(bundle: ReportBundle, t: dict) -> list[list[str]]:
    rows: list[list[str]] = []
    reasons_map = t.get('reasons', {})
    for r in bundle.results:
        reasons = []
        for key in METRIC_KEYS:
            if key in r.undefined:
                code = r.undefined[key]
                reasons.append(f'{METRIC_NAMES.get(key, key)}: {reasons_map.get(code, code)}')
        rows.append([
            r.case_id,
            str(r.label),
            str(r.gt_voxels),
            str(r.pred_voxels),
            str(r.tp),
            str(r.fp),
            str(r.fn),
            _fmt(r.dsc),
            _fmt(r.iou),
            _fmt(r.precision),
            _fmt(r.recall),
            _fmt(r.hd95),
            _fmt(r.asd),
            '; '.join(reasons) if reasons else DASH,
        ])
    return rows


def _build_view(bundle: ReportBundle, out_dir: Path) -> dict:
    cfg = bundle.config
    t = i18n.get_strings(cfg.lang)
    overlays_dir = out_dir / 'overlays'
    overlays_dir.mkdir(parents=True, exist_ok=True)
    ignore = tuple(sorted(set(int(v) for v in cfg.ignore_labels)))
    case_map = {c.case_id: c for c in bundle.case_paths}
    cache: dict[tuple[str, int], dict] = {}

    def overlay_for(case_id: str, label: int) -> dict:
        key = (case_id, label)
        if key in cache:
            return cache[key]
        loaded = load_case(case_map[case_id], bundle.kind, cfg)
        gt_b = binary_mask(loaded.gt, label, ignore)
        pred_b = binary_mask(loaded.pred, label, ignore)
        png, slice_i, slice_n = charts.make_overlay_png(gt_b, pred_b, loaded.image)
        idx = len(cache) + 1
        safe = re.sub(r'[^A-Za-z0-9._-]+', '_', case_id).strip('_') or 'case'
        fname = f'{idx:02d}_{safe}_label{label}.png'
        (overlays_dir / fname).write_bytes(png)
        note = t['slice_note'].format(index=slice_i, count=slice_n) if slice_i is not None else ''
        entry = {
            'uri': 'data:image/png;base64,' + base64.b64encode(png).decode('ascii'),
            'file': fname,
            'note': note,
        }
        cache[key] = entry
        return entry

    def worst_section(entries, metric_name: str, title: str) -> dict:
        items = []
        for e in entries:
            ov = overlay_for(e.case_id, e.label)
            items.append({
                'case_id': e.case_id,
                'label': e.label,
                'metric_name': metric_name,
                'value': _fmt(e.value),
                'uri': ov['uri'],
                'overlay_note': ov['note'],
            })
        return {'title': title, 'entries': items}

    worst_sections = [
        worst_section(bundle.worst['by_dsc'], 'DSC', t['worst_by_dsc_desc'].format(k=cfg.top_k)),
        worst_section(bundle.worst['by_hd95'], 'HD95', t['worst_by_hd95_desc'].format(k=cfg.top_k)),
    ]

    charts_view: list[dict] = []
    caption = t['chart_metrics']
    svg = charts.metrics_bar_svg(bundle.summaries, ('dsc', 'iou'), ylim=(0.0, 1.08), ylabel='score', aria_label=caption)
    if svg:
        charts_view.append({'svg': svg, 'caption': caption})
    dist_unit = 'pixels / voxels' if bundle.spacing_assumed else 'mm'
    caption = t['chart_distance']
    svg = charts.metrics_bar_svg(bundle.summaries, ('hd95', 'asd'), ylim=None, ylabel=f'distance ({dist_unit})', aria_label=caption)
    if svg:
        charts_view.append({'svg': svg, 'caption': caption})
    caption = t['chart_dsc_dist']
    svg = charts.dsc_boxplot_svg(bundle.summaries, bundle.results, aria_label=caption)
    if svg:
        charts_view.append({'svg': svg, 'caption': caption})
    caption = t['chart_size_scatter']
    svg = charts.size_scatter_svg(bundle.summaries, bundle.results, aria_label=caption)
    if svg:
        charts_view.append({'svg': svg, 'caption': caption})

    case_headers = [
        t['case'], t['label'], t['gt_size'], t['pred_size'], t['tp'], t['fp'], t['fn'],
        'DSC', 'IoU', 'Precision', 'Recall', 'HD95', 'ASD', t['undefined_reasons'],
    ]
    methods = [m.format(bootstrap=cfg.bootstrap, seed=cfg.seed) for m in t['methods']]
    limitations = list(t['limitations'])
    return {
        'lang': cfg.lang,
        't': t,
        'paper_css': paper_css(),
        'generated_at': bundle.generated_at,
        'version': bundle.tool_version,
        'kind': bundle.kind,
        'labels_text': ', '.join(str(v) for v in bundle.labels),
        'spacing_text': _spacing_text(bundle, t),
        'note': bundle.note,
        'warnings': list(bundle.warnings),
        'summary_rows': _summary_rows(bundle),
        'charts': charts_view,
        'worst_sections': worst_sections,
        'case_headers': case_headers,
        'cases': _case_rows(bundle, t),
        'methods': methods,
        'limitations': limitations,
        'reproduce': _reproduce_command(bundle),
        'footer': t['footer'].format(version=bundle.tool_version),
    }


def _json_data(bundle: ReportBundle) -> dict:
    cfg = bundle.config
    return {
        'tool': {'name': 'segreport', 'version': bundle.tool_version},
        'generated_at': bundle.generated_at,
        'kind': bundle.kind,
        'labels': list(bundle.labels),
        'note': bundle.note,
        'warnings': list(bundle.warnings),
        'config': {
            'gt_dir': _display_path(cfg.gt_dir, 'gt'),
            'pred_dir': _display_path(cfg.pred_dir, 'pred'),
            'images_dir': _display_path(cfg.images_dir, 'images') if cfg.images_dir is not None else None,
            'labels': list(bundle.labels),
            'ignore_labels': [int(v) for v in cfg.ignore_labels],
            'spacing': [float(v) for v in bundle.spacing],
            'spacing_assumed': bundle.spacing_assumed,
            'top_k': cfg.top_k,
            'bootstrap': cfg.bootstrap,
            'seed': cfg.seed,
            'lang': cfg.lang,
            'export_formats': list(getattr(cfg, 'export_formats', ())),
            'pdf_font': _display_path(cfg.pdf_font, 'font.ttf') if getattr(cfg, 'pdf_font', None) is not None else None,
        },
        'summary': {
            str(ls.label): {
                'n_cases': ls.n_cases,
                'empty_gt_cases': ls.empty_gt_cases,
                'empty_pred_cases': ls.empty_pred_cases,
                'metrics': {
                    key: {
                        'mean': ms.mean,
                        'sd': ms.sd,
                        'ci_low': ms.ci_low,
                        'ci_high': ms.ci_high,
                        'n': ms.n,
                        'n_undefined': ms.n_undefined,
                    }
                    for key, ms in ls.metrics.items()
                },
            }
            for ls in bundle.summaries
        },
        'cases': [
            {
                'case_id': r.case_id,
                'label': r.label,
                'gt_voxels': r.gt_voxels,
                'pred_voxels': r.pred_voxels,
                'tp': r.tp,
                'fp': r.fp,
                'fn': r.fn,
                'dsc': r.dsc,
                'iou': r.iou,
                'precision': r.precision,
                'recall': r.recall,
                'hd95': r.hd95,
                'asd': r.asd,
                'undefined': dict(r.undefined),
                'empty_gt': r.empty_gt,
                'empty_pred': r.empty_pred,
            }
            for r in bundle.results
        ],
    }


def write_outputs(bundle: ReportBundle) -> dict[str, Path]:
    cfg = bundle.config
    out_dir = Path(cfg.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    overlays_dir = out_dir / 'overlays'
    overlays_dir.mkdir(parents=True, exist_ok=True)
    view = _build_view(bundle, out_dir)

    env = Environment(loader=FileSystemLoader(str(Path(__file__).parent / 'templates')), autoescape=True)
    template = env.get_template('report.html.j2')
    html = template.render(**view)
    report_path = out_dir / 'report.html'
    report_path.write_text(html, encoding='utf-8')

    metrics_csv = out_dir / 'metrics.csv'
    with metrics_csv.open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['case_id', 'label', 'gt_voxels', 'pred_voxels', 'tp', 'fp', 'fn', 'dsc', 'iou', 'precision', 'recall', 'hd95', 'asd', 'undefined_reasons'])
        for r in bundle.results:
            reasons = '; '.join(
                f'{k}: {v}' for k, v in sorted(r.undefined.items(), key=lambda kv: METRIC_KEYS.index(kv[0]))
            )
            writer.writerow([
                r.case_id, r.label, r.gt_voxels, r.pred_voxels, r.tp, r.fp, r.fn,
                _fmt6(r.dsc), _fmt6(r.iou), _fmt6(r.precision), _fmt6(r.recall), _fmt6(r.hd95), _fmt6(r.asd), reasons,
            ])

    summary_csv = out_dir / 'summary.csv'
    with summary_csv.open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['label', 'n_cases', 'empty_gt_cases', 'empty_pred_cases', 'metric', 'mean', 'sd', 'ci_low', 'ci_high', 'n_defined', 'n_undefined'])
        for ls in bundle.summaries:
            for key in METRIC_KEYS:
                ms = ls.metrics[key]
                writer.writerow([
                    ls.label, ls.n_cases, ls.empty_gt_cases, ls.empty_pred_cases, key,
                    _fmt6(ms.mean), _fmt6(ms.sd), _fmt6(ms.ci_low), _fmt6(ms.ci_high), ms.n, ms.n_undefined,
                ])

    metrics_json = out_dir / 'metrics.json'
    metrics_json.write_text(json.dumps(_json_data(bundle), ensure_ascii=False, indent=2), encoding='utf-8')

    from .export import write_exports

    export_paths = write_exports(bundle, view, 'report')
    return {
        'report': report_path,
        'metrics_csv': metrics_csv,
        'summary_csv': summary_csv,
        'metrics_json': metrics_json,
        'overlays_dir': overlays_dir,
        'out_dir': out_dir,
        **export_paths,
    }
