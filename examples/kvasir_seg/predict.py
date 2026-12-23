#!/usr/bin/env python3
"""Run a trained Kvasir-SEG checkpoint on the fixed test split and write 0/1 PNG masks.

Outputs one PNG per test case (values 0 and 1) that segreport can read directly.
With --gt-out the binarised reference masks for the same test cases are exported too.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from train import DEFAULT_DATA, HERE, UNet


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
    if not args.checkpoint.is_file():
        raise SystemExit(f"checkpoint not found: {args.checkpoint}")
    device_name = ("cuda" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device
    if device_name == "cuda" and not torch.cuda.is_available():
        raise SystemExit("CUDA was requested but is not available")
    device = torch.device(device_name)

    ckpt = torch.load(args.checkpoint, map_location=device, weights_only=True)
    size = int(ckpt["size"])
    model = UNet(base=int(ckpt.get("base_channels", 16))).to(device)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    args.out.mkdir(parents=True, exist_ok=True)
    if args.gt_out is not None:
        args.gt_out.mkdir(parents=True, exist_ok=True)
    if args.images_out is not None:
        args.images_out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    positives: list[float] = []
    gt_positives: list[float] = []
    empty_predictions = 0

    def load_image(stem: str) -> np.ndarray:
        img = Image.open(args.data / "images" / f"{stem}.jpg").convert("RGB").resize((size, size), Image.Resampling.BILINEAR)
        return np.asarray(img, dtype=np.float32) / 255.0

    with torch.inference_mode():
        for start in range(0, len(test_ids), args.batch_size):
            batch_ids = test_ids[start:start + args.batch_size]
            batch = np.stack([load_image(stem) for stem in batch_ids])
            if args.images_out is not None:
                for stem in batch_ids:
                    frame = Image.open(args.data / "images" / f"{stem}.jpg").convert("RGB").resize((size, size), Image.Resampling.BILINEAR)
                    frame.save(args.images_out / f"{stem}.png")
            x = torch.from_numpy(batch).permute(0, 3, 1, 2).sub(0.5).div(0.5).to(device)
            prob = torch.sigmoid(model(x)).float().cpu().numpy()[:, 0]
            for stem, p in zip(batch_ids, prob):
                mask = (p >= args.threshold).astype(np.uint8)
                Image.fromarray(mask).save(args.out / f"{stem}.png")
                frac = float(mask.mean())
                positives.append(frac)
                if not mask.any():
                    empty_predictions += 1
                if args.gt_out is not None:
                    ref = Image.open(args.data / "masks" / f"{stem}.jpg").convert("L").resize((size, size), Image.Resampling.NEAREST)
                    gt_mask = (np.asarray(ref) > 127).astype(np.uint8)
                    Image.fromarray(gt_mask).save(args.gt_out / f"{stem}.png")
                    gt_positives.append(float(gt_mask.mean()))
    elapsed = time.time() - started
    log = {
        "checkpoint": str(args.checkpoint),
        "mode": ckpt.get("mode"),
        "split_json": str(args.split_json),
        "split_seed": split.get("seed"),
        "n_images": len(test_ids),
        "input_size": size,
        "threshold": args.threshold,
        "device": str(device),
        "gpu": torch.cuda.get_device_name(0) if device.type == "cuda" else None,
        "torch": torch.__version__,
        "elapsed_sec": round(elapsed, 2),
        "empty_predictions": empty_predictions,
        "mean_predicted_foreground_fraction": float(np.mean(positives)) if positives else None,
        "mean_gt_foreground_fraction": float(np.mean(gt_positives)) if gt_positives else None,
        "gt_out": str(args.gt_out) if args.gt_out is not None else None,
        "images_out": str(args.images_out) if args.images_out is not None else None,
        "prediction_values": [0, 1],
        "note": "Predicted masks are written at the training/evaluation size (256x256), not at original image resolution.",
    }
    if args.log is not None:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        args.log.write_text(json.dumps(log, indent=2), encoding="utf-8")
    print(f"predicted {len(test_ids)} masks -> {args.out} in {elapsed:.1f}s ({device_name}); empty predictions: {empty_predictions}", flush=True)
    if args.gt_out is not None:
        print(f"exported {len(test_ids)} binary reference masks -> {args.gt_out}")
    if args.images_out is not None:
        print(f"exported {len(test_ids)} resized RGB frames -> {args.images_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
