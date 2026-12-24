from __future__ import annotations

import html
import io
import itertools
import os
import re
import tempfile
from pathlib import Path

_MPL_CONFIG = Path(tempfile.gettempdir()) / 'segreport-mpl-cache'
try:
    _MPL_CONFIG.mkdir(parents=True, exist_ok=True)
    _probe = _MPL_CONFIG / '.write-test'
    _probe.write_text('ok', encoding='utf-8')
    _probe.unlink()
except OSError:
    _MPL_CONFIG = Path.cwd() / '.segreport-mpl-cache'
    _MPL_CONFIG.mkdir(parents=True, exist_ok=True)
os.environ.setdefault('MPLCONFIGDIR', str(_MPL_CONFIG))

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from ..analysis import CaseLabelResult, LabelSummary

METRIC_NAMES = {
    'dsc': 'DSC',
    'iou': 'IoU',
    'precision': 'Precision',
    'recall': 'Recall',
    'hd95': 'HD95',
    'asd': 'ASD',
}

METRIC_COLORS = {
    'dsc': '#1f3a5f',
    'iou': '#5b84a8',
    'precision': '#3f6b4f',
    'recall': '#7fa08a',
    'hd95': '#8a2f1f',
    'asd': '#c08552',
}

LABEL_COLORS = ['#1f3a5f', '#8a2f1f', '#3f6b4f', '#6b5b95', '#8a6d1f', '#4a6b7c', '#7a4e5a', '#55606b']

INK = '#44403c'
GRID = '#e3ded5'

_SVG_COUNTER = itertools.count(1)

matplotlib.rcParams.update({
    'font.family': 'serif',
    'font.serif': ['DejaVu Serif', 'Times New Roman', 'Georgia', 'serif'],
    'font.size': 9.0,
    'axes.edgecolor': '#57534e',
    'axes.linewidth': 0.8,
    'axes.labelcolor': INK,
    'xtick.color': INK,
    'ytick.color': INK,
    'text.color': INK,
    'svg.fonttype': 'path',
})


def _fig_to_svg(fig, aria_label: str | None = None) -> str:
    """Serialise a figure as inline SVG with document-unique ids and an accessible name.

    Matplotlib numbers its internal ids from ``figure_1`` for every call, so several
    charts in one HTML report would otherwise repeat ids. Each serialised figure gets
    a counter prefix; id declarations and local references are rewritten together.
    """
    buf = io.BytesIO()
    fig.savefig(buf, format='svg', bbox_inches='tight', metadata={'Date': None}, transparent=True)
    plt.close(fig)
    svg = buf.getvalue().decode('utf-8')
    start = svg.find('<svg')
    svg = svg[start:] if start >= 0 else svg
    prefix = f'fig{next(_SVG_COUNTER)}'
    ids = set(re.findall(r'\bid="([^"]+)"', svg))
    if ids:
        pattern = re.compile(r'(\bid="|url\(#|href="#)([^"\)]+)')

        def _rename(match: re.Match[str]) -> str:
            head, value = match.group(1), match.group(2)
            if value not in ids:
                return match.group(0)
            new = f'{prefix}-{value}'
            if head.startswith('url'):
                return f'url(#{new}'
            if head.startswith('href'):
                return f'href="#{new}'
            return f'id="{new}'

        svg = pattern.sub(_rename, svg)
    attrs = ' role="img"'
    if aria_label:
        attrs += f' aria-label="{html.escape(aria_label, quote=True)}"'
    return svg.replace('<svg', '<svg' + attrs, 1)


def _fig_to_png(fig, dpi: int = 200) -> bytes:
    """Serialise a figure as an RGB PNG for native DOCX/PDF exports.

    The HTML report keeps using inline SVG; native formats embed this raster
    rendering of the same matplotlib figure, so labels and colours stay shared.
    """
    buf = io.BytesIO()
    fig.savefig(buf, format='png', bbox_inches='tight', dpi=dpi, facecolor='white')
    plt.close(fig)
    return buf.getvalue()


def _style(ax) -> None:
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.spines['left'].set_color('#57534e')
    ax.spines['bottom'].set_color('#57534e')
    ax.grid(axis='y', color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)
    ax.tick_params(axis='both', labelsize=8.5, colors=INK, length=3, width=0.7)
    ax.yaxis.label.set_size(9)
    ax.xaxis.label.set_size(9)


def metrics_bar_svg(
    summaries: list[LabelSummary],
    metrics: tuple[str, ...],
    ylim: tuple[float, float] | None = None,
    ylabel: str = 'score',
    aria_label: str | None = None,
    as_png: bool = False,
) -> str | bytes | None:
    any_data = any(any(s.metrics[m].mean is not None for m in metrics) for s in summaries)
    if not any_data:
        return None
    labels = [s.label for s in summaries]
    fig, ax = plt.subplots(figsize=(max(5.2, 1.2 * len(labels) + 2.6), 3.2))
    x = np.arange(len(labels))
    width = 0.8 / len(metrics)
    annotations: list[tuple[float, float, float]] = []
    for i, m in enumerate(metrics):
        vals: list[float] = []
        errs: list[list[float]] = []
        defined: list[bool] = []
        for s in summaries:
            ms = s.metrics[m]
            if ms.mean is None:
                vals.append(0.0)
                errs.append([0.0, 0.0])
                defined.append(False)
            else:
                vals.append(float(ms.mean))
                defined.append(True)
                if ms.ci_low is not None and ms.ci_high is not None:
                    errs.append([max(0.0, float(ms.mean) - float(ms.ci_low)), max(0.0, float(ms.ci_high) - float(ms.mean))])
                else:
                    errs.append([0.0, 0.0])
        offsets = x + (i - (len(metrics) - 1) / 2.0) * width
        has_err = any((e[0] > 0 or e[1] > 0) for e in errs)
        yerr = np.asarray(errs, dtype=float).T if has_err else None
        ax.bar(offsets, vals, width=width, color=METRIC_COLORS.get(m, '#57534e'), label=METRIC_NAMES.get(m, m), edgecolor='none', yerr=yerr, capsize=3, error_kw={'elinewidth': 0.9, 'ecolor': INK})
        for xi, v, ok, err in zip(offsets, vals, defined, errs):
            if ok:
                # Anchor labels above the upper error-bar cap, not on top of the bar.
                annotations.append((xi, v + float(err[1]), v))
    ax.set_xticks(x)
    ax.set_xticklabels([f'label {n}' for n in labels])
    ax.set_ylabel(ylabel)
    if ylim is not None:
        lo, hi = ylim
        ax.set_ylim(lo, hi)
        pad = (hi - lo) * 0.015
    else:
        top = max((a[1] for a in annotations), default=0.0)
        if top > 0:
            ax.set_ylim(0.0, top * 1.12)
            pad = top * 0.018
        else:
            pad = 0.015
    for xi, top, value in annotations:
        ax.text(xi, top + pad, f'{value:.2f}', ha='center', va='bottom', fontsize=7.2, color=INK)
    ax.legend(frameon=False, fontsize=8, ncol=len(metrics), loc='upper center', bbox_to_anchor=(0.5, 1.14))
    _style(ax)
    fig.tight_layout()
    return _fig_to_png(fig) if as_png else _fig_to_svg(fig, aria_label)


def dsc_boxplot_svg(summaries: list[LabelSummary], results: list[CaseLabelResult], aria_label: str | None = None, as_png: bool = False) -> str | bytes | None:
    data: list[list[float]] = []
    ticks: list[str] = []
    for s in summaries:
        vals = [float(r.dsc) for r in results if r.label == s.label and r.dsc is not None]
        if vals:
            data.append(vals)
            ticks.append(f'label {s.label}')
    if not data:
        return None
    fig, ax = plt.subplots(figsize=(max(4.8, 1.1 * len(data) + 2.2), 3.0))
    bp = ax.boxplot(
        data,
        patch_artist=True,
        widths=0.5,
        boxprops={'facecolor': '#e7e1d5', 'edgecolor': '#57534e', 'linewidth': 0.8},
        whiskerprops={'color': '#57534e', 'linewidth': 0.8},
        capprops={'color': '#57534e', 'linewidth': 0.8},
        medianprops={'color': '#8a2f1f', 'linewidth': 1.4},
        flierprops={'marker': 'o', 'markersize': 3.5, 'markerfacecolor': '#fbfaf7', 'markeredgecolor': '#57534e', 'markeredgewidth': 0.7},
    )
    ax.set_xticks(range(1, len(ticks) + 1))
    ax.set_xticklabels(ticks)
    ax.set_ylabel('DSC')
    ax.set_ylim(0.0, 1.05)
    _style(ax)
    fig.tight_layout()
    return _fig_to_png(fig) if as_png else _fig_to_svg(fig, aria_label)


def size_scatter_svg(summaries: list[LabelSummary], results: list[CaseLabelResult], aria_label: str | None = None, as_png: bool = False) -> str | bytes | None:
    fig, ax = plt.subplots(figsize=(5.6, 3.2))
    any_pts = False
    for i, s in enumerate(summaries):
        pts = [(int(r.gt_voxels), float(r.dsc)) for r in results if r.label == s.label and r.dsc is not None and r.gt_voxels > 0]
        if not pts:
            continue
        any_pts = True
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.scatter(xs, ys, s=24, alpha=0.9, label=f'label {s.label}', color=LABEL_COLORS[i % len(LABEL_COLORS)], edgecolors='#fbfaf7', linewidths=0.6)
    if not any_pts:
        plt.close(fig)
        return None
    ax.set_xscale('log')
    ax.set_xlabel('GT foreground size (voxels / pixels, log scale)')
    ax.set_ylabel('DSC')
    ax.set_ylim(0.0, 1.05)
    ax.legend(frameon=False, fontsize=8)
    _style(ax)
    fig.tight_layout()
    return _fig_to_png(fig) if as_png else _fig_to_svg(fig, aria_label)


def make_overlay_png(gt: np.ndarray, pred: np.ndarray, image: np.ndarray | None = None) -> tuple[bytes, int | None, int | None]:
    gt = np.asarray(gt, dtype=bool)
    pred = np.asarray(pred, dtype=bool)
    if gt.shape != pred.shape:
        raise ValueError(f'mask shape mismatch: {gt.shape} vs {pred.shape}')
    slice_index: int | None = None
    slice_count: int | None = None
    image2: np.ndarray | None = image
    if gt.ndim == 3:
        err = gt ^ pred
        counts = err.sum(axis=(0, 1))
        k = int(np.argmax(counts)) if counts.size else 0
        gt2 = gt[:, :, k]
        pred2 = pred[:, :, k]
        image2 = None
        slice_index = k + 1
        slice_count = int(gt.shape[2])
    elif gt.ndim == 2:
        gt2 = gt
        pred2 = pred
    else:
        raise ValueError(f'overlay expects 2D or 3D masks, got shape {gt.shape}')
    h, w = gt2.shape
    if image2 is not None and image2.shape[:2] == (h, w):
        base = image2.astype(np.float64) * 0.55
    else:
        base = np.empty((h, w, 3), dtype=np.float64)
        base[:] = np.array([17.0, 24.0, 39.0])
    tp = gt2 & pred2
    fp = pred2 & ~gt2
    fn = gt2 & ~pred2
    for mask, color, alpha in (
        (tp, (100.0, 116.0, 139.0), 0.55),
        (fp, (239.0, 68.0, 68.0), 0.68),
        (fn, (59.0, 130.0, 246.0), 0.72),
    ):
        if mask.any():
            base[mask] = base[mask] * (1.0 - alpha) + np.array(color) * alpha
    img = Image.fromarray(np.clip(base, 0.0, 255.0).astype(np.uint8))
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue(), slice_index, slice_count
