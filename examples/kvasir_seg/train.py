#!/usr/bin/env python3
"""Train lightweight U-Net baselines on Kvasir-SEG.

Two presets (a small controlled case study for segreport, not a benchmark entry):
  a: BCE loss, 15 epochs, no augmentation          (baseline A)
  b: BCE + soft Dice loss, 25 epochs, flip/rot90   (candidate B)

The comparison B - A changes loss, schedule length and augmentation together;
it is not an ablation of any single factor. One fixed random split (seed 0).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset

HERE = Path(__file__).resolve().parent
DEFAULT_DATA = HERE / "data" / "Kvasir-SEG"
PRESETS = {
    "a": {"epochs": 15, "dice_weight": 0.0, "augment": False},
    "b": {"epochs": 25, "dice_weight": 1.0, "augment": True},
}


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True


def make_split(stems: list[str], seed: int, n_test: int) -> tuple[list[str], list[str]]:
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(stems))
    test_idx = set(int(i) for i in order[:n_test])
    train_ids = [s for i, s in enumerate(stems) if i not in test_idx]
    test_ids = [s for i, s in enumerate(stems) if i in test_idx]
    return train_ids, test_ids


class KvasirDataset(Dataset):
    def __init__(self, root: Path, ids: list[str], size: int = 256, augment: bool = False):
        self.augment = augment
        self.size = size
        self.images: list[np.ndarray] = []
        self.masks: list[np.ndarray] = []
        for stem in ids:
            img = Image.open(root / "images" / f"{stem}.jpg").convert("RGB").resize((size, size), Image.Resampling.BILINEAR)
            self.images.append(np.asarray(img, dtype=np.uint8).copy())
            mask = Image.open(root / "masks" / f"{stem}.jpg").convert("L").resize((size, size), Image.Resampling.NEAREST)
            self.masks.append((np.asarray(mask) > 127).astype(np.uint8).copy())
        self.ids = list(ids)

    def __len__(self) -> int:
        return len(self.ids)

    def __getitem__(self, index: int):
        img = self.images[index]
        mask = self.masks[index]
        if self.augment:
            if random.random() < 0.5:
                img = np.ascontiguousarray(img[:, ::-1])
                mask = np.ascontiguousarray(mask[:, ::-1])
            if random.random() < 0.5:
                img = np.ascontiguousarray(img[::-1, :])
                mask = np.ascontiguousarray(mask[::-1, :])
            k = random.randrange(4)
            if k:
                img = np.ascontiguousarray(np.rot90(img, k))
                mask = np.ascontiguousarray(np.rot90(mask, k))
        x = torch.from_numpy(img).float().permute(2, 0, 1).div(255.0).sub(0.5).div(0.5)
        y = torch.from_numpy(mask).float().unsqueeze(0)
        return x, y


def conv_block(cin: int, cout: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(cin, cout, 3, padding=1, bias=False),
        nn.BatchNorm2d(cout),
        nn.ReLU(inplace=True),
        nn.Conv2d(cout, cout, 3, padding=1, bias=False),
        nn.BatchNorm2d(cout),
        nn.ReLU(inplace=True),
    )


class UNet(nn.Module):
    """Small U-Net: three downsampling stages, base 16 channels, one logit output."""

    def __init__(self, base: int = 16):
        super().__init__()
        self.pool = nn.MaxPool2d(2)
        self.e1 = conv_block(3, base)
        self.e2 = conv_block(base, base * 2)
        self.e3 = conv_block(base * 2, base * 4)
        self.b = conv_block(base * 4, base * 8)
        self.u3 = nn.ConvTranspose2d(base * 8, base * 4, 2, stride=2)
        self.d3 = conv_block(base * 8, base * 4)
        self.u2 = nn.ConvTranspose2d(base * 4, base * 2, 2, stride=2)
        self.d2 = conv_block(base * 4, base * 2)
        self.u1 = nn.ConvTranspose2d(base * 2, base, 2, stride=2)
        self.d1 = conv_block(base * 2, base)
        self.head = nn.Conv2d(base, 1, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        c1 = self.e1(x)
        c2 = self.e2(self.pool(c1))
        c3 = self.e3(self.pool(c2))
        b = self.b(self.pool(c3))
        x = self.d3(torch.cat([self.u3(b), c3], dim=1))
        x = self.d2(torch.cat([self.u2(x), c2], dim=1))
        x = self.d1(torch.cat([self.u1(x), c1], dim=1))
        return self.head(x)


def soft_dice_loss(logits: torch.Tensor, target: torch.Tensor, eps: float = 1.0) -> torch.Tensor:
    prob = torch.sigmoid(logits)
    dims = (1, 2, 3)
    inter = 2.0 * (prob * target).sum(dim=dims) + eps
    denom = prob.sum(dim=dims) + target.sum(dim=dims) + eps
    return (1.0 - inter / denom).mean()


@torch.inference_mode()
def mean_dice(model: nn.Module, dataset: KvasirDataset, device: torch.device, batch_size: int = 16, threshold: float = 0.5) -> float:
    model.eval()
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False)
    scores: list[float] = []
    for x, y in loader:
        logits = model(x.to(device))
        pred = (torch.sigmoid(logits) >= threshold).float().cpu()
        dims = (1, 2, 3)
        inter = (pred * y).sum(dim=dims)
        dice = (2.0 * inter + 1.0) / (pred.sum(dim=dims) + y.sum(dim=dims) + 1.0)
        scores.extend(float(v) for v in dice)
    return float(np.mean(scores)) if scores else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=sorted(PRESETS), required=True, help="a = BCE baseline; b = BCE+Dice augmented candidate")
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA, help="extracted Kvasir-SEG folder containing images/ and masks/")
    ap.add_argument("--runs-dir", type=Path, default=HERE / "runs", help="output root; writes <runs-dir>/<mode>/model.pt and train_log.json")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--epochs", type=int, default=None, help="override preset epochs")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--size", type=int, default=256, help="square input size (must be divisible by 8)")
    ap.add_argument("--test-size", type=int, default=200)
    ap.add_argument("--cpu", action="store_true", help="force CPU even when CUDA is available")
    args = ap.parse_args()
    preset = PRESETS[args.mode]
    epochs = args.epochs if args.epochs is not None else preset["epochs"]
    if args.size % 8 != 0:
        raise SystemExit("--size must be divisible by 8")
    image_dir, mask_dir = args.data / "images", args.data / "masks"
    if not image_dir.is_dir() or not mask_dir.is_dir():
        raise SystemExit(f"data not found under {args.data}; run download_data.py first")
    stems = sorted(p.stem for p in image_dir.glob("*.jpg") if (mask_dir / f"{p.stem}.jpg").is_file())
    if len(stems) != 1000:
        raise SystemExit(f"expected 1000 image/mask pairs, found {len(stems)}; re-run download_data.py")

    seed_everything(args.seed)
    device = torch.device("cpu" if args.cpu or not torch.cuda.is_available() else "cuda")
    train_ids, test_ids = make_split(stems, args.seed, args.test_size)
    runs_dir = args.runs_dir
    out_dir = runs_dir / args.mode
    out_dir.mkdir(parents=True, exist_ok=True)
    split = {
        "seed": args.seed,
        "n_total": len(stems),
        "n_train": len(train_ids),
        "n_test": len(test_ids),
        "note": "Fixed random case-level split made for this case study; Kvasir-SEG ships no official train/test split.",
        "train_ids": train_ids,
        "test_ids": test_ids,
    }
    split_path = runs_dir / "split.json"
    if split_path.exists():
        old = json.loads(split_path.read_text(encoding="utf-8"))
        if old.get("test_ids") != test_ids:
            raise SystemExit(f"existing {split_path} has a different split; remove it or use the same --seed/--test-size")
    split_path.write_text(json.dumps(split, indent=2), encoding="utf-8")

    print(f"[{args.mode}] loading {len(train_ids)} train / {len(test_ids)} test images at {args.size}x{args.size} (resized once, cached in RAM) ...", flush=True)
    load_started = time.time()
    train_ds = KvasirDataset(args.data, train_ids, size=args.size, augment=bool(preset["augment"]))
    test_ds = KvasirDataset(args.data, test_ids, size=args.size, augment=False)
    print(f"[{args.mode}] loaded in {time.time() - load_started:.1f}s; device={device}", flush=True)

    model = UNet(base=16).to(device)
    n_params = sum(p.numel() for p in model.parameters())
    opt = torch.optim.Adam(model.parameters(), lr=args.lr)
    bce = nn.BCEWithLogitsLoss()
    loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, num_workers=0, pin_memory=(device.type == "cuda"))
    started = time.time()
    epoch_log: list[dict] = []
    for epoch in range(1, epochs + 1):
        model.train()
        t0 = time.time()
        total_loss, total_n = 0.0, 0
        for x, y in loader:
            x = x.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)
            opt.zero_grad(set_to_none=True)
            logits = model(x)
            loss = bce(logits, y)
            if preset["dice_weight"] > 0:
                loss = loss + preset["dice_weight"] * soft_dice_loss(logits, y)
            loss.backward()
            opt.step()
            total_loss += float(loss.item()) * x.size(0)
            total_n += x.size(0)
        row = {"epoch": epoch, "train_loss": total_loss / max(total_n, 1), "seconds": round(time.time() - t0, 2)}
        epoch_log.append(row)
        print(f"[{args.mode}] epoch {epoch:02d}/{epochs} loss={row['train_loss']:.4f} ({row['seconds']:.1f}s)", flush=True)
    elapsed = time.time() - started
    test_dice = mean_dice(model, test_ds, device, batch_size=16, threshold=0.5)

    ckpt_path = out_dir / "model.pt"
    torch.save({"state_dict": model.state_dict(), "base_channels": 16, "size": args.size, "mode": args.mode}, ckpt_path)
    log = {
        "mode": args.mode,
        "preset": {"epochs": epochs, "dice_weight": preset["dice_weight"], "augment": bool(preset["augment"])},
        "seed": args.seed,
        "data": str(args.data),
        "n_train": len(train_ids),
        "n_test": len(test_ids),
        "input_size": args.size,
        "batch_size": args.batch_size,
        "lr": args.lr,
        "optimizer": "Adam",
        "param_count": n_params,
        "device": str(device),
        "gpu": torch.cuda.get_device_name(0) if device.type == "cuda" else None,
        "torch": torch.__version__,
        "torch_cuda": torch.version.cuda,
        "elapsed_train_sec": round(elapsed, 2),
        "final_test_mean_dice_at_0.5": round(test_dice, 6),
        "epochs_log": epoch_log,
        "note": "Single seed, single split. Final weights only; the test split was not used for model selection.",
    }
    (out_dir / "train_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
    print(f"[{args.mode}] saved {ckpt_path}; params={n_params}; train {elapsed:.1f}s; test mean Dice@0.5={test_dice:.4f}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
