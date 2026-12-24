"""Lightweight self-checks for the Kvasir-SEG evidence study.

Run from the repository root with the example environment:

    .venv/Scripts/python.exe -m pytest examples/kvasir_seg/tests -q

The arithmetic tests are pure Python. The tiny train/predict round-trip uses
four synthetic 64x64 images on CPU (base channels 4, one epoch) and never
touches the real dataset or GPU.
"""
from __future__ import annotations

import csv
import json
import statistics
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import predict as predict_module  # noqa: E402
import study  # noqa: E402
import train as train_module  # noqa: E402


def test_manifest_is_exactly_34_runs_and_presets_match_corners():
    specs = study.all_run_specs()
    assert len(specs) == 34
    assert len({s["run_id"] for s in specs}) == 34
    fac = [s for s in specs if s["part"] == "factorial"]
    cv = [s for s in specs if s["part"] == "cv"]
    assert len(fac) == 24 and len(cv) == 10
    assert len(study.FACTORIAL_CONFIGS) == 8
    assert [c["config_id"] for c in study.FACTORIAL_CONFIGS] == ["000", "001", "010", "011", "100", "101", "110", "111"]
    # Each training seed gets every one of the 8 cells exactly once.
    for seed in (0, 1, 2):
        cells = sorted(s["config_id"] for s in fac if s["train_seed"] == seed)
        assert cells == [c["config_id"] for c in study.FACTORIAL_CONFIGS]
    # 000 is exactly preset A and 111 is exactly preset B of the original CLI.
    a, b = study.CONFIG_BY_ID["000"], study.CONFIG_BY_ID["111"]
    assert a["label"] == "A" and b["label"] == "B"
    assert (a["dice_weight"], a["epochs"], a["augment"]) == (train_module.PRESETS["a"]["dice_weight"], train_module.PRESETS["a"]["epochs"], train_module.PRESETS["a"]["augment"])
    assert (b["dice_weight"], b["epochs"], b["augment"]) == (train_module.PRESETS["b"]["dice_weight"], train_module.PRESETS["b"]["epochs"], train_module.PRESETS["b"]["augment"])
    # Digit order is dice, epochs, augment; every other cell is a single-factor variant.
    for c in study.FACTORIAL_CONFIGS:
        d, e, au = (int(ch) for ch in c["config_id"])
        assert c["dice_weight"] == (1.0 if d else 0.0)
        assert c["epochs"] == (25 if e else 15)
        assert c["augment"] is bool(au)
    # CV: 5 folds x {A, B}, always split seed 0 and training seed 0.
    assert sorted((s["fold"], s["ab_label"]) for s in cv) == [(f, lab) for f in range(5) for lab in ("A", "B")]
    assert all(s["train_seed"] == 0 and s["split_seed"] == 0 for s in cv)
    assert all(s["config_id"] == ("000" if s["ab_label"] == "A" else "111") for s in cv)
    # Constants documented in the protocol.
    assert study.INPUT_SIZE == 256 and study.BATCH_SIZE == 8 and study.BASE_CHANNELS == 16
    assert study.LR == 1e-3 and study.THRESHOLD == 0.5 and study.PARAM_COUNT == 482737


def test_cv_folds_are_deterministic_disjoint_cover_and_fold0_is_original_split():
    stems = [f"case_{i:04d}" for i in range(1000)]
    folds = study.make_cv_folds(stems)
    assert len(folds) == 5
    original_train, original_test = train_module.make_split(stems, 0, 200)
    assert folds[0][0] == original_train and folds[0][1] == original_test
    seen: set[str] = set()
    for train_ids, test_ids in folds:
        assert len(train_ids) == 800 and len(test_ids) == 200
        s = set(test_ids)
        assert len(s) == 200 and not (s & seen)
        assert not (set(train_ids) & s) and len(set(train_ids) | s) == 1000
        # Same stable sorted-stem order as make_split.
        assert train_ids == [x for x in stems if x in set(train_ids)]
        assert test_ids == [x for x in stems if x in s]
        seen |= s
    assert seen == set(stems)
    # Calling again gives the identical partition.
    assert study.make_cv_folds(stems) == folds
    # Different split seeds only affect CV folds, never the train seed recorded for them.
    with pytest.raises(ValueError):
        study.make_cv_folds(stems[:999])


def test_factorial_effect_formula_on_synthetic_responses():
    # Pure additive response: main effects equal the additive contributions, interactions vanish.
    cells = {}
    for c in study.FACTORIAL_CONFIGS:
        d, e, a = c["dice_bit"], c["epochs_bit"], c["augment_bit"]
        cells[c["config_id"]] = 10.0 + 2.0 * d - 3.0 * e + 0.5 * a
    got = {name: study.factorial_effect(cells, idx) for name, idx, _ in study.EFFECTS}
    assert got["dice"] == pytest.approx(2.0)
    assert got["epochs"] == pytest.approx(-3.0)
    assert got["augment"] == pytest.approx(0.5)
    assert got["dice:epochs"] == pytest.approx(0.0)
    assert got["dice:augment"] == pytest.approx(0.0)
    assert got["epochs:augment"] == pytest.approx(0.0)
    assert got["dice:epochs:augment"] == pytest.approx(0.0)
    # Pure two-way synergy y = dice_bit * epochs_bit: standard effect is half the conditional-effect difference.
    cells = {c["config_id"]: float(c["dice_bit"] * c["epochs_bit"]) for c in study.FACTORIAL_CONFIGS}
    got = {name: study.factorial_effect(cells, idx) for name, idx, _ in study.EFFECTS}
    assert got["dice"] == pytest.approx(0.5)
    assert got["epochs"] == pytest.approx(0.5)
    assert got["augment"] == pytest.approx(0.0)
    assert got["dice:epochs"] == pytest.approx(0.5)
    assert got["dice:augment"] == pytest.approx(0.0)
    assert got["epochs:augment"] == pytest.approx(0.0)
    assert got["dice:epochs:augment"] == pytest.approx(0.0)
    # A pure three-way term only makes cell 111 positive. The three-way contrast is (1/4) * 1 = 0.25;
    # the dependent main effects of the other factors are also 0.25 because only their high half contains it.
    cells = {c["config_id"]: float(c["dice_bit"] * c["epochs_bit"] * c["augment_bit"]) for c in study.FACTORIAL_CONFIGS}
    got = {name: study.factorial_effect(cells, idx) for name, idx, _ in study.EFFECTS}
    assert got["augment"] == pytest.approx(0.25)
    assert got["dice"] == pytest.approx(0.25) and got["epochs"] == pytest.approx(0.25)
    assert got["dice:epochs"] == pytest.approx(0.25)
    assert got["dice:epochs:augment"] == pytest.approx(0.25)


def _fake_records():
    records = []
    for spec in study.RUN_SPECS:
        base = 0.5 + 0.1 * int(spec["config_id"][0]) + 0.01 * int(spec["config_id"][1]) + 0.001 * int(spec["config_id"][2])
        value = base + 0.02 * spec["train_seed"] + (0.0 if spec["part"] == "factorial" else 0.05 * (spec["fold"] + 1))
        records.append({
            "run_id": spec["run_id"], "part": spec["part"], "split_kind": spec["split_kind"], "split_seed": 0,
            "train_seed": spec["train_seed"], "fold": spec["fold"], "config_id": spec["config_id"], "ab_label": spec["ab_label"] or None,
            "dice_weight": spec["dice_weight"], "epochs": spec["epochs"], "augment": spec["augment"],
            "metrics": {m: {"mean": value + i * 0.001, "sd": 0.1, "n": 200, "n_undefined": 0, "ci_low": value - 0.01, "ci_high": value + 0.01} for i, m in enumerate(study.METRICS)},
        })
    return records


def test_config_summary_uses_seed_level_means_and_sample_sd():
    records = _fake_records()
    rows = study.build_config_summary(records)
    assert len(rows) == 8
    row = rows[0]
    assert row["config_id"] == "000" and row["label"] == "A" and row["n_seeds"] == 3
    vals = [r["metrics"]["dsc"]["mean"] for r in records if r["part"] == "factorial" and r["config_id"] == "000"]
    assert vals == sorted(vals) and len(set(vals)) == 3
    md = row["metrics"]["dsc"]
    assert md["values_by_seed"] == {"0": vals[0], "1": vals[1], "2": vals[2]}
    assert md["mean"] == pytest.approx(statistics.fmean(vals))
    assert md["sd"] == pytest.approx(statistics.stdev(vals))  # ddof=1, not population SD
    assert md["min"] == min(vals) and md["max"] == max(vals)
    flat = study._flatten_config_summary(rows)
    assert len(flat) == 8 and "dsc_seed0" in flat[0] and flat[0]["dsc_n_defined_seed0"] == 200


def test_factorial_effects_aggregate_three_seed_estimates():
    records = _fake_records()
    rows = study.build_factorial_effects(records)
    assert len(rows) == 7 * len(study.METRICS)
    dice_dsc = next(r for r in rows if r["effect"] == "dice" and r["metric"] == "dsc")
    # Fake DSC rises by 0.1 when dice bit is high, at every seed and other-factor combination.
    assert dice_dsc["estimate_mean"] == pytest.approx(0.1)
    assert dice_dsc["sd_across_seeds"] == pytest.approx(0.0)
    assert dice_dsc["seeds_positive"] == 3 and dice_dsc["n_seeds"] == 3
    assert dice_dsc["estimate_seed0"] == pytest.approx(0.1)
    aug = next(r for r in rows if r["effect"] == "augment" and r["metric"] == "dsc")
    assert aug["estimate_mean"] == pytest.approx(0.001)
    inter = next(r for r in rows if r["effect"] == "dice:epochs" and r["metric"] == "dsc")
    assert inter["kind"] == "interaction" and inter["order"] == 2 and inter["estimate_mean"] == pytest.approx(0.0)
    assert next(r for r in rows if r["effect"] == "dice:epochs:augment" and r["metric"] == "dsc")["order"] == 3
    # For hd95/asd lower is better; direction is carried through for interpretation.
    hd = next(r for r in rows if r["effect"] == "dice" and r["metric"] == "hd95")
    assert hd["direction"] == "lower_is_better" and hd["estimate_mean"] == pytest.approx(0.1)


def test_paired_rows_parse_segreport_compare_schema():
    md = {}
    for m, direction in study.DIRECTIONS.items():
        md[m] = {"direction": direction, "n_pairs": 196, "n_total": 200, "mean_a": 0.5, "mean_b": 0.6, "mean_delta": 0.1,
                 "ci_low": 0.05, "ci_high": 0.15, "b_better": 100, "a_better": 80, "ties": 16, "n_only_a": 1, "n_only_b": 2, "n_both_undefined": 1}
    rows = study._paired_rows_from_compare({"summary": {"1": {"metrics": md}}}, {"train_seed": 0, "comparison": "B-A"})
    assert len(rows) == 6 and rows[0]["train_seed"] == 0 and rows[0]["mean_delta"] == 0.1
    assert next(r for r in rows if r["metric"] == "hd95")["direction"] == "lower_is_better"
    assert rows[0]["b_better"] == 100 and rows[0]["a_better"] == 80 and rows[0]["ties"] == 16


def test_mean_sd_and_t_interval_helpers():
    vals = [1.0, 2.0, 3.0]
    assert study._sample_sd(vals) == pytest.approx(1.0)
    assert study._round(None) is None and study._round(float("nan")) is None
    lo, hi = study._t_interval(vals)
    assert lo == pytest.approx(2.0 - study.T975[2] / np.sqrt(3))
    assert hi == pytest.approx(2.0 + study.T975[2] / np.sqrt(3))
    assert study._t_interval([1.0]) == (None, None)


def test_tiny_train_run_and_predict_run_cpu_roundtrip(tmp_path):
    data = tmp_path / "toy"
    (data / "images").mkdir(parents=True)
    (data / "masks").mkdir(parents=True)
    rng = np.random.default_rng(7)
    ids = ["case_a", "case_b", "case_c", "case_d"]
    for i, stem in enumerate(ids):
        arr = rng.integers(0, 256, size=(64, 64, 3), dtype=np.uint8)
        Image.fromarray(arr, mode="RGB").save(data / "images" / f"{stem}.jpg", quality=95)
        mask = np.zeros((64, 64), dtype=np.uint8)
        mask[16 + i:48, 12:52] = 255
        Image.fromarray(mask, mode="L").save(data / "masks" / f"{stem}.jpg", quality=95)

    common = dict(data=data, out_dir=tmp_path / "run", epochs=1, dice_weight=1.0, augment=True, train_seed=0, split_seed=7,
                  mode="toy", batch_size=2, size=64, base=4, device="cpu", verbose=False)
    log = train_module.train_run(train_ids=ids[:3], test_ids=ids[3:], **common)
    rd = tmp_path / "run"
    assert (rd / "model.pt").is_file() and (rd / "train_log.json").is_file()
    saved = json.loads((rd / "train_log.json").read_text(encoding="utf-8"))
    assert saved["mode"] == "toy" and saved["train_seed"] == 0 and saved["split_seed"] == 7
    assert saved["epochs"] == 1 and saved["dice_weight"] == 1.0 and saved["augment"] is True
    assert saved["n_train"] == 3 and saved["n_test"] == 1 and saved["input_size"] == 64 and saved["batch_size"] == 2
    assert len(saved["epochs_log"]) == 1 and saved["param_count"] == log["param_count"]
    assert saved["preset"] == {"epochs": 1, "dice_weight": 1.0, "augment": True}
    assert saved["final_test_mean_dice_at_0.5"] == pytest.approx(log["final_test_mean_dice_at_0.5"])

    out_dir = tmp_path / "pred"
    plog = predict_module.predict_run(checkpoint=rd / "model.pt", out=out_dir, test_ids=ids[3:], data=data, gt_out=tmp_path / "gt",
                                      threshold=0.5, batch_size=2, device="cpu", log_path=rd / "pred_log.json", split_seed=7, verbose=False)
    assert (out_dir / "case_d.png").is_file() and (tmp_path / "gt" / "case_d.png").is_file()
    arr = np.asarray(Image.open(out_dir / "case_d.png"))
    assert arr.shape == (64, 64) and set(np.unique(arr).tolist()) <= {0, 1}
    gt = np.asarray(Image.open(tmp_path / "gt" / "case_d.png"))
    assert gt.shape == (64, 64) and set(np.unique(gt).tolist()) <= {0, 1}
    saved_plog = json.loads((rd / "pred_log.json").read_text(encoding="utf-8"))
    assert saved_plog["n_images"] == 1 and saved_plog["threshold"] == 0.5 and saved_plog["mode"] == "toy"
    assert saved_plog["split_seed"] == 7 and plog["prediction_values"] == [0, 1]
