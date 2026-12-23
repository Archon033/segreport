from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .metrics import METRIC_KEYS


@dataclass
class MetricSummary:
    mean: float | None
    sd: float | None
    ci_low: float | None
    ci_high: float | None
    n: int
    n_undefined: int


@dataclass
class LabelSummary:
    label: int
    n_cases: int
    metrics: dict[str, MetricSummary]
    empty_gt_cases: int
    empty_pred_cases: int
    undefined_counts: dict[str, int]


@dataclass
class CaseLabelResult:
    case_id: str
    label: int
    gt_voxels: int
    pred_voxels: int
    tp: int
    fp: int
    fn: int
    dsc: float | None
    iou: float | None
    precision: float | None
    recall: float | None
    hd95: float | None
    asd: float | None
    undefined: dict[str, str]
    empty_gt: bool
    empty_pred: bool


@dataclass(frozen=True)
class WorstEntry:
    case_id: str
    label: int
    metric: str
    value: float


def bootstrap_ci(values: list[float], n_resamples: int, seed: int, confidence: float = 95.0) -> tuple[float | None, float | None]:
    n = len(values)
    if n < 2 or n_resamples <= 0:
        return None, None
    arr = np.asarray(values, dtype=np.float64)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(int(n_resamples), n))
    means = arr[idx].mean(axis=1)
    tail = (100.0 - confidence) / 2.0
    lo, hi = np.percentile(means, [tail, 100.0 - tail])
    return float(lo), float(hi)


def summarize_label(label: int, results: list[CaseLabelResult], bootstrap: int = 1000, seed: int = 0) -> LabelSummary:
    rows = [r for r in results if r.label == label]
    metrics: dict[str, MetricSummary] = {}
    for key in METRIC_KEYS:
        vals: list[float] = []
        for r in rows:
            v = getattr(r, key)
            if v is not None:
                vals.append(float(v))
        n_def = len(vals)
        mean = float(np.mean(vals)) if n_def else None
        sd = float(np.std(vals, ddof=1)) if n_def >= 2 else None
        lo, hi = bootstrap_ci(vals, bootstrap, seed) if n_def >= 2 else (None, None)
        metrics[key] = MetricSummary(mean=mean, sd=sd, ci_low=lo, ci_high=hi, n=n_def, n_undefined=len(rows) - n_def)
    return LabelSummary(
        label=label,
        n_cases=len(rows),
        metrics=metrics,
        empty_gt_cases=sum(1 for r in rows if r.empty_gt),
        empty_pred_cases=sum(1 for r in rows if r.empty_pred),
        undefined_counts={k: metrics[k].n_undefined for k in METRIC_KEYS},
    )


def select_worst(results: list[CaseLabelResult], labels: list[int], top_k: int) -> dict[str, list[WorstEntry]]:
    by_dsc: list[WorstEntry] = []
    by_hd95: list[WorstEntry] = []
    for label in labels:
        rows = [r for r in results if r.label == label]
        dsc_rows = sorted([r for r in rows if r.dsc is not None], key=lambda r: (float(r.dsc), r.case_id))
        hd_rows = sorted([r for r in rows if r.hd95 is not None], key=lambda r: (-float(r.hd95), r.case_id))
        for r in dsc_rows[:top_k]:
            by_dsc.append(WorstEntry(case_id=r.case_id, label=label, metric='dsc', value=float(r.dsc)))
        for r in hd_rows[:top_k]:
            by_hd95.append(WorstEntry(case_id=r.case_id, label=label, metric='hd95', value=float(r.hd95)))
    return {'by_dsc': by_dsc, 'by_hd95': by_hd95}
