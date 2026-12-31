from __future__ import annotations

import base64
import csv
import json
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from ..compare import METRIC_KEYS, CompareBundle, is_higher_better
from ..io.loader import binary_mask, load_case
from . import charts, i18n
from .render import DASH, METRIC_NAMES, _display_path, _fmt, _fmt6, _quote_arg, paper_css
from .export import normalize_export_formats


def _fmt_signed(value: float | None, nd: int = 4) -> str:
    if value is None:
        return DASH
    v = float(value)
    if v == 0.0:
        return f'{0.0:.{nd}f}'
    return f'{v:+.{nd}f}'


def _ci_text(lo: float | None, hi: float | None) -> str:
    if lo is None or hi is None:
        return DASH
    return f'[{_fmt_signed(lo)}, {_fmt_signed(hi)}]'


def _reproduce_command(bundle: CompareBundle) -> str:
    cfg = bundle.config
    parts = [
        'segreport', 'compare',
        '--gt', _quote_arg(_display_path(cfg.gt_dir, 'gt')),
        '--pred-a', _quote_arg(_display_path(cfg.pred_a_dir, 'pred_a')),
        '--pred-b', _quote_arg(_display_path(cfg.pred_b_dir, 'pred_b')),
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
        parts += ['--export', ','.join(cfg.export_formats)]
    if getattr(cfg, 'pdf_font', None) is not None:
        parts += ['--pdf-font', _quote_arg(_display_path(cfg.pdf_font, 'font.ttf'))]
    return ' '.join(parts)


def _reasons_text(result, side: str, t: dict) -> str:
    reasons_map = t.get('reasons', {})
    groups: dict[str, list[str]] = {}
    for key in METRIC_KEYS:
        if key in result.undefined:
            code = result.undefined[key]
            groups.setdefault(code, []).append(METRIC_NAMES.get(key, key))
    if not groups:
        return ''
    parts = [f"{', '.join(names)}: {reasons_map.get(code, code)}" for code, names in groups.items()]
    return f'{side}: ' + '; '.join(parts)


def _summary_views(bundle: CompareBundle) -> list[dict]:
    rows: list[dict] = []
    for ls in bundle.summaries:
        metric_rows: list[dict] = []
        for key in METRIC_KEYS:
            ms = ls.metrics[key]
            metric_rows.append({
                'name': METRIC_NAMES.get(key, key),
                'direction': 'higher' if is_higher_better(key) else 'lower',
                'n_pairs': ms.n_pairs,
                'n_total': ms.n_total,
                'mean_a': _fmt(ms.mean_a),
                'mean_b': _fmt(ms.mean_b),
                'mean_delta': _fmt_signed(ms.mean_delta),
                'delta_ci': _ci_text(ms.ci_low, ms.ci_high),
                'a_better': ms.a_better,
                'b_better': ms.b_better,
                'ties': ms.ties,
                'only_a': ms.n_only_a,
                'only_b': ms.n_only_b,
                'both_undefined': ms.n_both_undefined,
            })
        rows.append({'label': ls.label, 'n_cases': ls.n_cases, 'metrics': metric_rows})
    return rows


def _build_view(bundle: CompareBundle) -> dict:
    cfg = bundle.config
    t = {**i18n.get_strings(cfg.lang), **i18n.get_compare_strings(cfg.lang)}
    out_dir = Path(cfg.out_dir)
    overlays_dir = out_dir / 'overlays'
    overlays_dir.mkdir(parents=True, exist_ok=True)
    ignore = tuple(sorted(set(int(v) for v in cfg.ignore_labels)))
    maps = {'a': {c.case_id: c for c in bundle.paths_a}, 'b': {c.case_id: c for c in bundle.paths_b}}
    cache: dict[tuple[str, int, str], dict] = {}

    def overlay_for(case_id: str, label: int, side: str) -> dict:
        key = (case_id, label, side)
        if key in cache:
            return cache[key]
        loaded = load_case(maps[side][case_id], bundle.kind, cfg)
        gt_b = binary_mask(loaded.gt, label, ignore)
        pred_b = binary_mask(loaded.pred, label, ignore)
        png, slice_i, slice_n = charts.make_overlay_png(gt_b, pred_b, loaded.image)
        idx = len(cache) + 1
        safe = re.sub(r'[^A-Za-z0-9._-]+', '_', case_id).strip('_') or 'case'
        fname = f'{idx:02d}_{safe}_label{label}_{side.upper()}.png'
        (overlays_dir / fname).write_bytes(png)
        note = t['slice_note'].format(index=slice_i, count=slice_n) if slice_i is not None else ''
        entry = {'uri': 'data:image/png;base64,' + base64.b64encode(png).decode('ascii'), 'file': fname, 'note': note}
        cache[key] = entry
        return entry

    unit = 'px' if bundle.spacing_assumed else 'mm'
    hd95_header = f'HD95 ({unit})'
    pair_map = {(r.label, r.case_id): r for r in bundle.pairs}

    gallery_sections: list[dict] = []
    for metric_key, entries_key, title_key, metric_name in (
        ('dsc', 'by_dsc', 'paired_dsc_title', 'DSC'),
        ('hd95', 'by_hd95', 'paired_hd95_title', 'HD95'),
    ):
        for label in bundle.labels:
            entries = []
            for e in bundle.worst[entries_key]:
                if e.label != label:
                    continue
                row = pair_map[(label, e.case_id)]
                va = getattr(row.a, metric_key)
                vb = getattr(row.b, metric_key)
                ov_a = overlay_for(e.case_id, label, 'a')
                ov_b = overlay_for(e.case_id, label, 'b')
                entries.append({
                    'case_id': e.case_id,
                    'label': label,
                    'metric': metric_name,
                    'unit': unit if metric_key == 'hd95' else '',
                    'a_text': _fmt(va),
                    'b_text': _fmt(vb),
                    'delta_text': _fmt_signed(e.value),
                    'uri_a': ov_a['uri'],
                    'uri_b': ov_b['uri'],
                    'note_a': ov_a['note'],
                    'note_b': ov_b['note'],
                })
            gallery_sections.append({'title': t[title_key].format(label=label, k=cfg.top_k), 'entries': entries})

    pair_rows: list[list[str]] = []
    for r in bundle.pairs:
        dsc_delta = None if r.a.dsc is None or r.b.dsc is None else float(r.b.dsc) - float(r.a.dsc)
        hd_delta = None if r.a.hd95 is None or r.b.hd95 is None else float(r.b.hd95) - float(r.a.hd95)
        reasons = [part for part in (_reasons_text(r.a, 'A', t), _reasons_text(r.b, 'B', t)) if part]
        pair_rows.append([
            r.case_id,
            str(r.label),
            _fmt(r.a.dsc),
            _fmt(r.b.dsc),
            _fmt_signed(dsc_delta),
            _fmt(r.a.hd95),
            _fmt(r.b.hd95),
            _fmt_signed(hd_delta),
            ' | '.join(reasons) if reasons else DASH,
        ])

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
        'spacing_text': t['spacing_assumed'] if bundle.spacing_assumed else ' × '.join(f'{v:g}' for v in bundle.spacing) + ' mm',
        'baseline_dir': _display_path(cfg.pred_a_dir, 'pred_a'),
        'candidate_dir': _display_path(cfg.pred_b_dir, 'pred_b'),
        'note': bundle.note,
        'warnings': list(bundle.warnings),
        'summary_rows': _summary_views(bundle),
        'gallery_sections': gallery_sections,
        'pair_rows': pair_rows,
        'hd95_header': hd95_header,
        'methods': methods,
        'limitations': limitations,
        'reproduce': _reproduce_command(bundle),
        'footer': t['footer'].format(version=bundle.tool_version),
    }


def _json_data(bundle: CompareBundle) -> dict:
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
            'pred_a_dir': _display_path(cfg.pred_a_dir, 'pred_a'),
            'pred_b_dir': _display_path(cfg.pred_b_dir, 'pred_b'),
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
                'metrics': {
                    key: {
                        'direction': 'higher_is_better' if is_higher_better(key) else 'lower_is_better',
                        'n_pairs': ms.n_pairs,
                        'n_total': ms.n_total,
                        'mean_a': ms.mean_a,
                        'mean_b': ms.mean_b,
                        'mean_delta': ms.mean_delta,
                        'ci_low': ms.ci_low,
                        'ci_high': ms.ci_high,
                        'b_better': ms.b_better,
                        'a_better': ms.a_better,
                        'ties': ms.ties,
                        'n_only_a': ms.n_only_a,
                        'n_only_b': ms.n_only_b,
                        'n_both_undefined': ms.n_both_undefined,
                    }
                    for key, ms in ls.metrics.items()
                },
            }
            for ls in bundle.summaries
        },
        'pairs': [
            {
                'case_id': r.case_id,
                'label': r.label,
                'a': {**{k: getattr(r.a, k) for k in METRIC_KEYS}, 'undefined': dict(r.a.undefined)},
                'b': {**{k: getattr(r.b, k) for k in METRIC_KEYS}, 'undefined': dict(r.b.undefined)},
                'delta': {
                    k: (None if getattr(r.a, k) is None or getattr(r.b, k) is None else float(getattr(r.b, k)) - float(getattr(r.a, k)))
                    for k in METRIC_KEYS
                },
            }
            for r in bundle.pairs
        ],
        'degradation_gallery': {
            'by_dsc': [{'case_id': e.case_id, 'label': e.label, 'delta_dsc': e.value} for e in bundle.worst['by_dsc']],
            'by_hd95': [{'case_id': e.case_id, 'label': e.label, 'delta_hd95': e.value} for e in bundle.worst['by_hd95']],
        },
    }


def write_compare_outputs(bundle: CompareBundle) -> dict[str, Path]:
    cfg = bundle.config
    out_dir = Path(cfg.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    view = _build_view(bundle)

    env = Environment(loader=FileSystemLoader(str(Path(__file__).parent / 'templates')), autoescape=True)
    template = env.get_template('compare.html.j2')
    html = template.render(**view)
    report_path = out_dir / 'compare.html'
    report_path.write_text(html, encoding='utf-8')

    compare_csv = out_dir / 'compare.csv'
    with compare_csv.open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow([
            'label', 'metric', 'n_pairs', 'n_total', 'mean_a', 'mean_b', 'mean_delta', 'ci_low', 'ci_high',
            'b_better', 'a_better', 'ties', 'n_only_a', 'n_only_b', 'n_both_undefined',
        ])
        for ls in bundle.summaries:
            for key in METRIC_KEYS:
                ms = ls.metrics[key]
                writer.writerow([
                    ls.label, key, ms.n_pairs, ms.n_total, _fmt6(ms.mean_a), _fmt6(ms.mean_b), _fmt6(ms.mean_delta),
                    _fmt6(ms.ci_low), _fmt6(ms.ci_high), ms.b_better, ms.a_better, ms.ties,
                    ms.n_only_a, ms.n_only_b, ms.n_both_undefined,
                ])

    compare_json = out_dir / 'compare.json'
    compare_json.write_text(json.dumps(_json_data(bundle), ensure_ascii=False, indent=2), encoding='utf-8')
    from .export import write_exports

    export_paths = write_exports(bundle, view, 'compare')
    return {
        'compare_html': report_path,
        'compare_csv': compare_csv,
        'compare_json': compare_json,
        'overlays_dir': out_dir / 'overlays',
        'out_dir': out_dir,
        **export_paths,
    }
