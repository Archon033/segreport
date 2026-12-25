from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from . import __version__
from .analysis import CaseLabelResult, WorstEntry, bootstrap_ci
from .config import CompareConfig
from .errors import DataValidationError
from .io.loader import binary_mask, known_labels, load_case
from .io.pairing import CasePaths, discover
from .metrics import METRIC_KEYS, compute_metrics

HIGHER_IS_BETTER = ('dsc', 'iou', 'precision', 'recall')
LOWER_IS_BETTER = ('hd95', 'asd')


@dataclass
class PairedMetricSummary:
    metric: str
    n_pairs: int
    mean_a: float | None
    mean_b: float | None
    mean_delta: float | None
    ci_low: float | None
    ci_high: float | None
    a_better: int
    b_better: int
    ties: int
    n_only_a: int
    n_only_b: int
    n_both_undefined: int
    n_total: int


@dataclass
class PairedLabelSummary:
    label: int
    n_cases: int
    metrics: dict[str, PairedMetricSummary]


@dataclass
class PairRow:
    case_id: str
    label: int
    a: CaseLabelResult
    b: CaseLabelResult


@dataclass
class CompareBundle:
    config: CompareConfig
    kind: str
    labels: list[int]
    pairs: list[PairRow]
    summaries: list[PairedLabelSummary]
    warnings: list[str]
    worst: dict[str, list[WorstEntry]]
    paths_a: list[CasePaths]
    paths_b: list[CasePaths]
    spacing: tuple[float, ...]
    spacing_assumed: bool
    generated_at: str
    tool_version: str
    note: str | None = None


def is_higher_better(metric: str) -> bool:
    return metric in HIGHER_IS_BETTER


def paired_metric_summary(rows: list[PairRow], metric: str, bootstrap: int, seed: int) -> PairedMetricSummary:
    """Paired statistics for one metric over rows that share a label.

    Only cases where both A and B define the metric enter the means, the
    bootstrap CI over paired deltas (B - A), and the win/tie counts. Cases
    that are undefined on one or both sides are counted separately.
    """
    higher = is_higher_better(metric)
    a_vals: list[float] = []
    b_vals: list[float] = []
    deltas: list[float] = []
    a_better = b_better = ties = only_a = only_b = both_undefined = 0
    for row in rows:
        va = getattr(row.a, metric)
        vb = getattr(row.b, metric)
        if va is None and vb is None:
            both_undefined += 1
            continue
        if vb is None:
            only_a += 1
            continue
        if va is None:
            only_b += 1
            continue
        fa, fb = float(va), float(vb)
        delta = fb - fa
        a_vals.append(fa)
        b_vals.append(fb)
        deltas.append(delta)
        if delta == 0.0:
            ties += 1
        elif (delta > 0.0) == higher:
            b_better += 1
        else:
            a_better += 1
    n = len(deltas)
    mean_a = float(np.mean(a_vals)) if n else None
    mean_b = float(np.mean(b_vals)) if n else None
    mean_delta = float(np.mean(deltas)) if n else None
    lo, hi = bootstrap_ci(deltas, bootstrap, seed) if n >= 2 else (None, None)
    return PairedMetricSummary(
        metric=metric,
        n_pairs=n,
        mean_a=mean_a,
        mean_b=mean_b,
        mean_delta=mean_delta,
        ci_low=lo,
        ci_high=hi,
        a_better=a_better,
        b_better=b_better,
        ties=ties,
        n_only_a=only_a,
        n_only_b=only_b,
        n_both_undefined=both_undefined,
        n_total=len(rows),
    )


def select_degradations(pairs: list[PairRow], labels: list[int], top_k: int) -> dict[str, list[WorstEntry]]:
    """Rank degradations B versus A among pairs where both values are defined.

    by_dsc: lowest delta DSC (B - A) first. by_hd95: highest delta HD95 first.
    Ties are broken by case id. value is the paired delta.
    """
    by_dsc: list[WorstEntry] = []
    by_hd95: list[WorstEntry] = []
    for label in labels:
        rows = [r for r in pairs if r.label == label]
        dsc_rows = [(r, float(r.b.dsc) - float(r.a.dsc)) for r in rows if r.a.dsc is not None and r.b.dsc is not None]
        dsc_rows.sort(key=lambda item: (item[1], item[0].case_id))
        for r, delta in dsc_rows[:top_k]:
            by_dsc.append(WorstEntry(case_id=r.case_id, label=label, metric='dsc', value=delta))
        hd_rows = [(r, float(r.b.hd95) - float(r.a.hd95)) for r in rows if r.a.hd95 is not None and r.b.hd95 is not None]
        hd_rows.sort(key=lambda item: (-item[1], item[0].case_id))
        for r, delta in hd_rows[:top_k]:
            by_hd95.append(WorstEntry(case_id=r.case_id, label=label, metric='hd95', value=delta))
    return {'by_dsc': by_dsc, 'by_hd95': by_hd95}


def _validate_config(config: CompareConfig) -> None:
    if config.labels is not None:
        if len(config.labels) == 0:
            raise DataValidationError('labels list is empty')
        if any(int(v) == 0 for v in config.labels):
            raise DataValidationError('label 0 is background and cannot be evaluated as a foreground label; omit 0 from --labels')
        overlap = sorted(set(int(v) for v in config.labels) & set(int(v) for v in config.ignore_labels))
        if overlap:
            raise DataValidationError(f'labels and ignore labels overlap: {overlap}')
    if config.top_k < 1:
        raise DataValidationError('--top-k must be >= 1')
    if config.bootstrap < 0:
        raise DataValidationError('--bootstrap must be >= 0')
    if config.lang not in ('en', 'zh'):
        raise DataValidationError(f'unsupported language: {config.lang}')
    if config.spacing is not None:
        if len(config.spacing) not in (1, 2):
            raise DataValidationError('--spacing expects one or two positive numbers')
        if any((not np.isfinite(v)) or v <= 0 for v in config.spacing):
            raise DataValidationError('spacing values must be finite and positive')


def _result(case_id: str, label: int, m: dict) -> CaseLabelResult:
    return CaseLabelResult(
        case_id=case_id,
        label=label,
        gt_voxels=int(m['gt_voxels']),
        pred_voxels=int(m['pred_voxels']),
        tp=int(m['tp']),
        fp=int(m['fp']),
        fn=int(m['fn']),
        dsc=m['dsc'],
        iou=m['iou'],
        precision=m['precision'],
        recall=m['recall'],
        hd95=m['hd95'],
        asd=m['asd'],
        undefined=dict(m['undefined']),
        empty_gt=(int(m['gt_voxels']) == 0),
        empty_pred=(int(m['pred_voxels']) == 0),
    )


def build_compare_bundle(config: CompareConfig, note: str | None = None) -> CompareBundle:
    _validate_config(config)
    # discover() validates that GT / pred-a / pred-b all use the same mask
    # format, that GT and each prediction set cover exactly the same cases,
    # and that --images (2D only) has an image for every case.
    first = discover(config.gt_dir, config.pred_a_dir, config.images_dir)
    kind = first.kind
    second = discover(config.gt_dir, config.pred_b_dir, None)
    paths_a = {c.case_id: c for c in first.cases}
    keys_a, keys_b = set(paths_a), {c.case_id for c in second.cases}
    if keys_a != keys_b:
        raise DataValidationError(
            f'pred-a and pred-b cover different cases: only in A {sorted(keys_a - keys_b)}, only in B {sorted(keys_b - keys_a)}'
        )
    paths_b = {
        c.case_id: CasePaths(
            case_id=c.case_id,
            gt_path=paths_a[c.case_id].gt_path,
            pred_path=c.pred_path,
            image_path=paths_a[c.case_id].image_path,
        )
        for c in second.cases
    }
    ordered = sorted(paths_a)
    ignore = tuple(sorted(set(int(v) for v in config.ignore_labels)))
    warnings: list[str] = []

    if config.labels is not None:
        labels = sorted(set(int(v) for v in config.labels))
        overlap = sorted(set(labels) & set(ignore))
        if overlap:
            raise DataValidationError(f'labels and ignore labels overlap: {overlap}')
    else:
        found: set[int] = set()
        for case_id in ordered:
            la = load_case(paths_a[case_id], kind, config)
            lb = load_case(paths_b[case_id], kind, config)
            found |= known_labels(la.gt, ignore)
            found |= known_labels(la.pred, ignore)
            found |= known_labels(lb.pred, ignore)
        labels = sorted(found)
        if not labels:
            raise DataValidationError(
                'no foreground labels found in GT, pred-a or pred-b; pass --labels to declare labels explicitly'
            )

    pairs: list[PairRow] = []
    spacing: tuple[float, ...] = (1.0, 1.0) if kind == 'png' else (1.0, 1.0, 1.0)
    for idx, case_id in enumerate(ordered):
        la = load_case(paths_a[case_id], kind, config)
        lb = load_case(paths_b[case_id], kind, config)
        if la.gt.shape != lb.gt.shape or la.gt.shape != lb.pred.shape or la.gt.shape != la.pred.shape:
            raise DataValidationError(
                f'{case_id}: shapes differ: GT {la.gt.shape}, A {la.pred.shape}, B {lb.pred.shape}'
            )
        if kind in ('nifti', 'dicom') and not np.allclose(la.spacing, lb.spacing, rtol=1e-3, atol=1e-4):
            raise DataValidationError(
                f'{case_id}: A spacing {tuple(la.spacing)} != B spacing {tuple(lb.spacing)}; resampling is not supported'
            )
        if kind == 'dicom':
            # load_case already ties each prediction to the GT spacing within tolerance; for DICOM
            # also compare the actual A and B spacing so slightly different predictions cannot slip through.
            a_spacing = la.pred_spacing if la.pred_spacing is not None else la.spacing
            b_spacing = lb.pred_spacing if lb.pred_spacing is not None else lb.spacing
            if not np.allclose(a_spacing, b_spacing, rtol=1e-3, atol=1e-4):
                raise DataValidationError(
                    f'{case_id}: A spacing {tuple(a_spacing)} != B spacing {tuple(b_spacing)}; resampling is not supported'
                )
        if idx == 0:
            spacing = la.spacing
        warnings.extend(la.warnings)
        warnings.extend(lb.warnings)
        present_gt = known_labels(la.gt, ignore)
        present_a = known_labels(la.pred, ignore)
        present_b = known_labels(lb.pred, ignore)
        unknown_gt = sorted(present_gt - set(labels))
        unknown_a = sorted(present_a - set(labels))
        unknown_b = sorted(present_b - set(labels))
        if unknown_gt or unknown_a or unknown_b:
            raise DataValidationError(
                f'{case_id}: labels not declared via --labels: gt={unknown_gt}, pred-a={unknown_a}, pred-b={unknown_b}'
            )
        for label in labels:
            gt_b = binary_mask(la.gt, label, ignore)
            ma = compute_metrics(gt_b, binary_mask(la.pred, label, ignore), la.spacing)
            mb = compute_metrics(gt_b, binary_mask(lb.pred, label, ignore), lb.spacing)
            pairs.append(PairRow(case_id=case_id, label=label, a=_result(case_id, label, ma), b=_result(case_id, label, mb)))

    summaries: list[PairedLabelSummary] = []
    for label in labels:
        rows = [r for r in pairs if r.label == label]
        summaries.append(
            PairedLabelSummary(
                label=label,
                n_cases=len(rows),
                metrics={key: paired_metric_summary(rows, key, config.bootstrap, config.seed) for key in METRIC_KEYS},
            )
        )
    worst = select_degradations(pairs, labels, config.top_k)
    spacing_assumed = bool(kind == 'png' and config.spacing is None)
    return CompareBundle(
        config=config,
        kind=kind,
        labels=labels,
        pairs=pairs,
        summaries=summaries,
        warnings=warnings,
        worst=worst,
        paths_a=[paths_a[k] for k in ordered],
        paths_b=[paths_b[k] for k in ordered],
        spacing=tuple(float(v) for v in spacing),
        spacing_assumed=spacing_assumed,
        generated_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
        tool_version=__version__,
        note=note,
    )


def run_compare(config: CompareConfig, note: str | None = None) -> dict[str, object]:
    from .report.export import ensure_export_ready
    from .report.render_compare import write_compare_outputs

    ensure_export_ready(config.lang, config.export_formats, config.pdf_font)
    bundle = build_compare_bundle(config, note=note)
    return write_compare_outputs(bundle)
