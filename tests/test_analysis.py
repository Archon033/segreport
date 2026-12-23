from __future__ import annotations

import numpy as np
import pytest

from segreport.analysis import CaseLabelResult, bootstrap_ci, select_worst, summarize_label


def _res(case_id: str, label: int = 1, **overrides) -> CaseLabelResult:
    base = dict(
        case_id=case_id,
        label=label,
        gt_voxels=10,
        pred_voxels=10,
        tp=8,
        fp=2,
        fn=2,
        dsc=0.8,
        iou=0.7,
        precision=0.8,
        recall=0.8,
        hd95=1.0,
        asd=0.5,
        undefined={},
        empty_gt=False,
        empty_pred=False,
    )
    base.update(overrides)
    return CaseLabelResult(**base)


def test_bootstrap_ci_is_deterministic_with_seed():
    values = [0.5, 0.7, 0.9, 0.4, 0.6]
    first = bootstrap_ci(values, 400, seed=0)
    second = bootstrap_ci(values, 400, seed=0)
    assert first == second
    assert first[0] is not None and first[1] is not None
    assert first[0] <= first[1]
    assert min(values) <= first[0] <= max(values)
    assert min(values) <= first[1] <= max(values)
    lo, hi = first
    assert lo <= float(np.mean(values)) <= hi


def test_bootstrap_ci_undefined_for_small_samples_or_zero_resamples():
    assert bootstrap_ci([], 1000, 0) == (None, None)
    assert bootstrap_ci([0.5], 1000, 0) == (None, None)
    assert bootstrap_ci([0.5, 0.7], 0, 0) == (None, None)


def test_bootstrap_ci_changes_with_seed_but_stays_valid():
    values = [0.1, 0.2, 0.3, 0.9, 0.95, 0.4]
    a = bootstrap_ci(values, 300, seed=1)
    b = bootstrap_ci(values, 300, seed=2)
    assert a[0] is not None and b[0] is not None
    assert a != b
    assert a[0] <= a[1] and b[0] <= b[1]


def test_summarize_label_mean_sd_and_ci():
    results = [
        _res('a', dsc=0.5),
        _res('b', dsc=1.0),
        _res('c', dsc=0.25),
    ]
    s = summarize_label(1, results, bootstrap=300, seed=0)
    assert s.label == 1 and s.n_cases == 3
    dsc = s.metrics['dsc']
    assert dsc.mean == pytest.approx(float(np.mean([0.5, 1.0, 0.25])))
    assert dsc.sd == pytest.approx(float(np.std([0.5, 1.0, 0.25], ddof=1)))
    assert dsc.n == 3 and dsc.n_undefined == 0
    assert dsc.ci_low is not None and dsc.ci_high is not None
    assert dsc.ci_low <= dsc.mean <= dsc.ci_high


def test_summarize_label_excludes_undefined_values_and_counts_them():
    results = [
        _res('a', precision=0.8),
        _res('b', precision=None, undefined={'precision': 'no_predicted_positives'}),
    ]
    s = summarize_label(1, results, bootstrap=200, seed=0)
    p = s.metrics['precision']
    assert p.n == 1 and p.n_undefined == 1
    assert p.mean == pytest.approx(0.8)
    assert p.sd is None and p.ci_low is None and p.ci_high is None
    assert s.undefined_counts['precision'] == 1
    assert s.undefined_counts['dsc'] == 0


def test_summarize_label_single_case_has_no_sd_or_ci():
    s = summarize_label(1, [_res('only')], bootstrap=200, seed=0)
    dsc = s.metrics['dsc']
    assert dsc.n == 1
    assert dsc.mean == pytest.approx(0.8)
    assert dsc.sd is None
    assert dsc.ci_low is None and dsc.ci_high is None


def test_summarize_label_counts_empty_cases_and_filters_label():
    results = [
        _res('a', empty_gt=True, dsc=0.0),
        _res('b', empty_pred=True, dsc=0.0),
        _res('c', dsc=0.9),
        _res('z', label=2, empty_gt=True),
    ]
    s = summarize_label(1, results, bootstrap=0, seed=0)
    assert s.n_cases == 3
    assert s.empty_gt_cases == 1
    assert s.empty_pred_cases == 1
    assert s.metrics['dsc'].mean == pytest.approx(0.3)


def test_select_worst_orders_by_dsc_and_hd95_with_tiebreak():
    results = [
        _res('c', dsc=0.9, hd95=0.2),
        _res('a', dsc=0.3, hd95=5.0),
        _res('b', dsc=0.5, hd95=1.0),
        _res('d', dsc=0.3, hd95=0.1),
    ]
    worst = select_worst(results, [1], top_k=2)
    assert [(e.case_id, e.value) for e in worst['by_dsc']] == [('a', 0.3), ('d', 0.3)]
    assert [e.case_id for e in worst['by_hd95']] == ['a', 'b']
    assert all(e.metric == 'dsc' for e in worst['by_dsc'])
    assert all(e.metric == 'hd95' for e in worst['by_hd95'])


def test_select_worst_skips_undefined_and_respects_labels_and_top_k():
    results = [
        _res('a', label=1, dsc=None, hd95=None, undefined={'dsc': 'x'}),
        _res('b', label=1, dsc=0.4, hd95=None),
        _res('c', label=1, dsc=0.5, hd95=None),
        _res('d', label=2, dsc=0.1, hd95=3.0),
        _res('e', label=2, dsc=0.2, hd95=4.0),
    ]
    worst = select_worst(results, [1, 2], top_k=1)
    assert [(e.case_id, e.label) for e in worst['by_dsc']] == [('b', 1), ('d', 2)]
    assert [e.case_id for e in worst['by_hd95']] == ['e']
    only2 = select_worst(results, [2], top_k=5)
    assert [e.case_id for e in only2['by_dsc']] == ['d', 'e']
    assert [e.case_id for e in only2['by_hd95']] == ['e', 'd']


def test_select_worst_empty_when_all_undefined():
    results = [_res('a', dsc=None, hd95=None)]
    worst = select_worst(results, [1], top_k=3)
    assert worst['by_dsc'] == [] and worst['by_hd95'] == []
