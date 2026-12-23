from __future__ import annotations

import io
import os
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
    'dsc': '#0f766e',
    'iou': '#14b8a6',
    'precision': '#4d7c0f',
    'recall': '#0e7490',
    'hd95': '#b45309',
    'asd': '#f59e0b',
}

LABEL_COLORS = ['#0f766e', '#7c3aed', '#b45309', '#be123c', '#1d4ed8', '#4d7c0f', '#0e7490', '#a21caf']


def _fig_to_svg(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format='svg', bbox_inches='tight', metadata={'Date': None})
    plt.close(fig)
    svg = buf.getvalue().decode('utf-8')
    start = svg.find('<svg')
    return svg[start:] if start >= 0 else svg


def _style(ax) -> None:
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='y', color='#e2e8f0', linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(axis='both', labelsize=9)


def metrics_bar_svg(
    summaries: list[LabelSummary],
    metrics: tuple[str, ...],
    ylim: tuple[float, float] | None = None,
    ylabel: str = 'score',
) -> str | None:
    any_data = any(any(s.metrics[m].mean is not None for m in metrics) for s in summaries)
    if not any_data:
        return None
    labels = [s.label for s in summaries]
    fig, ax = plt.subplots(figsize=(max(5.2, 1.2 * len(labels) + 2.6), 3.2))
    x = np.arange(len(labels))
    width = 0.8 / len(metrics)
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
        ax.bar(offsets, vals, width=width, color=METRIC_COLORS.get(m, '#0f766e'), label=METRIC_NAMES.get(m, m), yerr=yerr, capsize=3, error_kw={'elinewidth': 1.0, 'ecolor': '#334155'})
        for xi, v, ok in zip(offsets, vals, defined):
            if ok:
                ax.text(xi, v + 0.015, f'{v:.2f}', ha='center', va='bottom', fontsize=7.5, color='#334155')
    ax.set_xticks(x)
    ax.set_xticklabels([f'label {n}' for n in labels])
    ax.set_ylabel(ylabel)
    if ylim is not None:
        ax.set_ylim(*ylim)
    ax.legend(frameon=False, fontsize=8, ncol=len(metrics), loc='upper center', bbox_to_anchor=(0.5, 1.14))
    _style(ax)
    fig.tight_layout()
    return _fig_to_svg(fig)


def dsc_boxplot_svg(summaries: list[LabelSummary], results: list[CaseLabelResult]) -> str | None:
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
    bp = ax.boxplot(data, patch_artist=True, widths=0.5)
    for patch in bp['boxes']:
        patch.set_facecolor('#99f6e4')
        patch.set_edgecolor('#0f766e')
    for med in bp['medians']:
        med.set_color('#0f766e')
    ax.set_xticks(range(1, len(ticks) + 1))
    ax.set_xticklabels(ticks)
    ax.set_ylabel('DSC')
    ax.set_ylim(0.0, 1.05)
    _style(ax)
    fig.tight_layout()
    return _fig_to_svg(fig)


def size_scatter_svg(summaries: list[LabelSummary], results: list[CaseLabelResult]) -> str | None:
    fig, ax = plt.subplots(figsize=(5.6, 3.2))
    any_pts = False
    for i, s in enumerate(summaries):
        pts = [(int(r.gt_voxels), float(r.dsc)) for r in results if r.label == s.label and r.dsc is not None and r.gt_voxels > 0]
        if not pts:
            continue
        any_pts = True
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.scatter(xs, ys, s=26, alpha=0.8, label=f'label {s.label}', color=LABEL_COLORS[i % len(LABEL_COLORS)], edgecolors='white', linewidths=0.5)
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
    return _fig_to_svg(fig)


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
