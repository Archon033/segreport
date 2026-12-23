#!/usr/bin/env bash
# Predict the fixed Kvasir-SEG test split with both checkpoints and build all reports.
# Prerequisites: download_data.py, train.py --mode a, train.py --mode b (see README.md).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Run from the example directory with relative paths so report metadata and the
# reproduce command do not embed a machine-specific checkout location.
cd "$HERE"
PY="${PYTHON:-python}"
SEGREPORT="${SEGREPORT:-segreport}"
LANG_REPORT="${LANG_REPORT:-zh}"
DATA="data/Kvasir-SEG"
RUNS="runs"
EVAL="eval"
RESULTS="results"

for ckpt in "$RUNS/a/model.pt" "$RUNS/b/model.pt"; do
  if [[ ! -f "$ckpt" ]]; then
    echo "missing $ckpt; run: $PY $HERE/train.py --mode a (and --mode b)" >&2
    exit 1
  fi
done
if [[ ! -d "$DATA/images" ]]; then
  echo "missing data under $DATA; run: $PY $HERE/download_data.py" >&2
  exit 1
fi

mkdir -p "$EVAL" "$RESULTS"
"$PY" "$HERE/predict.py" --checkpoint "$RUNS/a/model.pt" --out "$EVAL/pred_a" --gt-out "$EVAL/gt" --images-out "$EVAL/images" --log "$RUNS/pred_a_log.json"
"$PY" "$HERE/predict.py" --checkpoint "$RUNS/b/model.pt" --out "$EVAL/pred_b" --log "$RUNS/pred_b_log.json"

# Endoscopic images carry no physical pixel spacing: omit --spacing, so HD95/ASD are in pixels of the 256x256 grid
# and the reports mark the 1x1 spacing as assumed. --images points to the real test frames resized to 256x256 by predict.py.
COMMON=(--gt "$EVAL/gt" --images "$EVAL/images" --labels 1 --top-k 5 --bootstrap 1000 --seed 0 --lang "$LANG_REPORT")
"$SEGREPORT" report --pred "$EVAL/pred_a" --out "$RESULTS/report_a" "${COMMON[@]}"
"$SEGREPORT" report --pred "$EVAL/pred_b" --out "$RESULTS/report_b" "${COMMON[@]}"
"$SEGREPORT" compare --pred-a "$EVAL/pred_a" --pred-b "$EVAL/pred_b" --out "$RESULTS/compare" "${COMMON[@]}"

cp "$RESULTS/report_a/report.html" "$RESULTS/report_a.html"
cp "$RESULTS/report_b/report.html" "$RESULTS/report_b.html"
cp "$RESULTS/compare/compare.html" "$RESULTS/compare.html"
echo "done. Reports:"
echo "  A (BCE baseline):    $RESULTS/report_a.html"
echo "  B (BCE+Dice, aug):   $RESULTS/report_b.html"
echo "  Paired comparison:   $RESULTS/compare.html"
