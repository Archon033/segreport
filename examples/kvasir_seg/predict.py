#!/usr/bin/env python3
"""Run a trained Kvasir-SEG checkpoint on the fixed test split and write 0/1 PNG masks.

Outputs one PNG per test case (values 0 and 1) that segreport can read directly.
With --gt-out the binarised reference masks for the same test cases are exported too.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from train import DEFAULT_DATA, HERE, UNet


def predict_run(
    *,
    checkpoint: Path,
    out: Path,
    test_ids: list[str],
    data: Path = DEFAULT_DATA,
    gt_out: Path | None = None,
    images_out: Path | None = None,
    threshold: float = 0.5,
    batch_size: int = 16,
    device: str = "auto",
    log_path: Path | None = None,
    split_json: Path | str | None = None,
    split_seed: int | None = None,
    extra_log: dict | None = None,
    verbose: bool = True,
) -> dict:
    """Run a checkpoint on ``test_ids`` and write 0/1 PNG masks plus a JSON log.

    This is the original prediction loop extracted from :func:`main`; the CLI
    defaults, filenames, threshold and log fields are unchanged. ``study.py``
    passes the held-out ids of each factorial/CV run directly. The log is
    written last (atomically), so its presence marks a complete prediction.
    """
    checkpoint = Path(checkpoint)
    out = Path(out)
    data = Path(data)
    test_ids = list(test_ids)
    if not checkpoint.is_file():
        raise FileNotFoundError(f"checkpoint not found: {checkpoint}")
    device_name = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
    if device_name == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA was requested but is not available")
    resolved = torch.device(device_name)

    ckpt = torch.load(checkpoint, map_location=resolved, weights_only=True)
    size = int(ckpt["size"])
    model = UNet(base=int(ckpt.get("base_channels", 16))).to(resolved)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    out.mkdir(parents=True, exist_ok=True)
    if gt_out is not None:
        gt_out = Path(gt_out)
        gt_out.mkdir(parents=True, exist_ok=True)
    if images_out is not None:
        images_out = Path(images_out)
        images_out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    positives: list[float] = []
    gt_positives: list[float] = []
    empty_predictions = 0

    def load_image(stem: str) -> np.ndarray:
        img = Image.open(data / "images" / f"{stem}.jpg").convert("RGB").resize((size, size), Image.Resampling.BILINEAR)
        return np.asarray(img, dtype=np.float32) / 255.0

    with torch.inference_mode():
        for start in range(0, len(test_ids), batch_size):
            batch_ids = test_ids[start:start + batch_size]
            batch = np.stack([load_image(stem) for stem in batch_ids])
            if images_out is not None:
                for stem in batch_ids:
                    frame = Image.open(data / "images" / f"{stem}.jpg").convert("RGB").resize((size, size), Image.Resampling.BILINEAR)
                    frame.save(images_out / f"{stem}.png")
            x = torch.from_numpy(batch).permute(0, 3, 1, 2).sub(0.5).div(0.5).to(resolved)
            prob = torch.sigmoid(model(x)).float().cpu().numpy()[:, 0]
            for stem, p in zip(batch_ids, prob):
                mask = (p >= threshold).astype(np.uint8)
                Image.fromarray(mask).save(out / f"{stem}.png")
                frac = float(mask.mean())
                positives.append(frac)
                if not mask.any():
                    empty_predictions += 1
                if gt_out is not None:
                    ref = Image.open(data / "masks" / f"{stem}.jpg").convert("L").resize((size, size), Image.Resampling.NEAREST)
                    gt_mask = (np.asarray(ref) > 127).astype(np.uint8)
                    Image.fromarray(gt_mask).save(gt_out / f"{stem}.png")
                    gt_positives.append(float(gt_mask.mean()))
    elapsed = time.time() - started
    log = {
        "checkpoint": str(checkpoint),
        "mode": ckpt.get("mode"),
        "split_json": str(split_json) if split_json is not None else None,
        "split_seed": split_seed,
        "n_images": len(test_ids),
        "input_size": size,
        "threshold": threshold,
        "device": str(resolved),
        "gpu": torch.cuda.get_device_name(0) if resolved.type == "cuda" else None,
        "torch": torch.__version__,
        "elapsed_sec": round(elapsed, 2),
        "empty_predictions": empty_predictions,
        "mean_predicted_foreground_fraction": float(np.mean(positives)) if positives else None,
        "mean_gt_foreground_fraction": float(np.mean(gt_positives)) if gt_positives else None,
        "gt_out": str(gt_out) if gt_out is not None else None,
        "images_out": str(images_out) if images_out is not None else None,
        "prediction_values": [0, 1],
        "note": "Predicted masks are written at the training/evaluation size (256x256), not at original image resolution.",
    }
    if extra_log:
        overlap = sorted(set(extra_log) & set(log))
        if overlap:
            raise ValueError(f"extra_log keys collide with prediction log fields: {overlap}")
        log.update(extra_log)
    if log_path is not None:
        log_path = Path(log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = log_path.with_name(log_path.name + ".tmp")
        tmp.write_text(json.dumps(log, indent=2), encoding="utf-8")
        os.replace(tmp, log_path)
    if verbose:
        print(f"predicted {len(test_ids)} masks -> {out} in {elapsed:.1f}s ({device_name}); empty predictions: {empty_predictions}", flush=True)
        if gt_out is not None:
            print(f"exported {len(test_ids)} binary reference masks -> {gt_out}")
        if images_out is not None:
            print(f"exported {len(test_ids)} resized RGB frames -> {images_out}")
    return log


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", type=Path, required=True, help="model.pt written by train.py")
    ap.add_argument("--out", type=Path, required=True, help="directory for predicted 0/1 PNG masks")
    ap.add_argument("--gt-out", type=Path, default=None, help="optional directory for binarised ground-truth 0/1 PNG masks")
    ap.add_argument("--images-out", type=Path, default=None, help="optional directory for the resized RGB inputs (overlay backgrounds)")
    ap.add_argument("--split-json", type=Path, default=HERE / "runs" / "split.json")
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--threshold", type=float, default=0.5)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    ap.add_argument("--log", type=Path, default=None, help="optional JSON log path")
    args = ap.parse_args()

    if not args.split_json.is_file():
        raise SystemExit(f"split file not found: {args.split_json}; run train.py first")
    split = json.loads(args.split_json.read_text(encoding="utf-8"))
    test_ids: list[str] = list(split["test_ids"])
    try:
        predict_run(
            checkpoint=args.checkpoint,
            out=args.out,
            test_ids=test_ids,
            data=args.data,
            gt_out=args.gt_out,
            images_out=args.images_out,
            threshold=args.threshold,
            batch_size=args.batch_size,
            device=args.device,
            log_path=args.log,
            split_json=args.split_json,
            split_seed=split.get("seed"),
        )
    except (FileNotFoundError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
    return 0


if __name__ == "__main__":
    sys.exit(main())
