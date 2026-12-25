from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from . import __version__
from .analysis import CaseLabelResult, LabelSummary, WorstEntry, select_worst, summarize_label
from .config import RunConfig
from .errors import DataValidationError
from .io.loader import binary_mask, known_labels, load_case
from .io.pairing import CasePaths, discover
from .metrics import compute_metrics
from .report.render import write_outputs


@dataclass
class ReportBundle:
    config: RunConfig
    kind: str
    labels: list[int]
    results: list[CaseLabelResult]
    summaries: list[LabelSummary]
    warnings: list[str]
    worst: dict[str, list[WorstEntry]]
    case_paths: list[CasePaths]
    spacing: tuple[float, ...]
    spacing_assumed: bool
    generated_at: str
    tool_version: str
    note: str | None = None


def _validate_config(config: RunConfig) -> None:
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


def build_bundle(config: RunConfig, note: str | None = None) -> ReportBundle:
    _validate_config(config)
    discovery = discover(config.gt_dir, config.pred_dir, config.images_dir)
    kind = discovery.kind
    case_paths = discovery.cases
    ignore = tuple(sorted(set(int(v) for v in config.ignore_labels)))
    warnings: list[str] = []

    if config.labels is not None:
        labels = sorted(set(int(v) for v in config.labels))
        if not labels:
            raise DataValidationError('labels list is empty')
        overlap = sorted(set(labels) & set(ignore))
        if overlap:
            raise DataValidationError(f'labels and ignore labels overlap: {overlap}')
    else:
        found: set[int] = set()
        for case in case_paths:
            loaded = load_case(case, kind, config)
            found |= known_labels(loaded.gt, ignore)
            found |= known_labels(loaded.pred, ignore)
        labels = sorted(found)
        if not labels:
            raise DataValidationError('no foreground labels found in GT or predictions; pass --labels to declare labels explicitly')

    results: list[CaseLabelResult] = []
    # PNG without --spacing assumes 1x1; NIfTI and DICOM spacing comes from the loaded files (first case).
    spacing: tuple[float, ...] = (1.0, 1.0) if kind == 'png' else (1.0, 1.0, 1.0)
    for idx, case in enumerate(case_paths):
        loaded = load_case(case, kind, config)
        if idx == 0:
            spacing = loaded.spacing
        warnings.extend(loaded.warnings)
        present_gt = known_labels(loaded.gt, ignore)
        present_pred = known_labels(loaded.pred, ignore)
        unknown_gt = sorted(present_gt - set(labels))
        unknown_pred = sorted(present_pred - set(labels))
        if unknown_gt or unknown_pred:
            raise DataValidationError(
                f'{case.case_id}: labels not declared via --labels: gt={unknown_gt}, pred={unknown_pred}'
            )
        for label in labels:
            gt_b = binary_mask(loaded.gt, label, ignore)
            pred_b = binary_mask(loaded.pred, label, ignore)
            m = compute_metrics(gt_b, pred_b, loaded.spacing)
            results.append(
                CaseLabelResult(
                    case_id=case.case_id,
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
            )

    summaries = [summarize_label(label, results, config.bootstrap, config.seed) for label in labels]
    worst = select_worst(results, labels, config.top_k)
    generated_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    spacing_assumed = bool(kind == 'png' and config.spacing is None)
    return ReportBundle(
        config=config,
        kind=kind,
        labels=labels,
        results=results,
        summaries=summaries,
        warnings=warnings,
        worst=worst,
        case_paths=case_paths,
        spacing=tuple(float(v) for v in spacing),
        spacing_assumed=spacing_assumed,
        generated_at=generated_at,
        tool_version=__version__,
        note=note,
    )


def run_report(config: RunConfig, note: str | None = None) -> dict[str, object]:
    from .report.export import ensure_export_ready

    ensure_export_ready(config.lang, config.export_formats, config.pdf_font)
    bundle = build_bundle(config, note=note)
    return write_outputs(bundle)
