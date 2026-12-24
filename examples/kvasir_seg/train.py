#!/usr/bin/env python3
"""Train lightweight U-Net baselines on Kvasir-SEG.

Two presets for the original case study (not a benchmark entry):
  a: BCE loss, 15 epochs, no augmentation          (baseline A)
  b: BCE + soft Dice loss, 25 epochs, flip/rot90   (candidate B)

The CLI presets and output paths are unchanged. ``train_run`` is the same
training loop with each study factor (epochs, soft-Dice weight, augmentation)
and the training seed exposed separately, so ``study.py`` can run the full
2x2x2 factorial design and cross-validation without touching this CLI.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from datetime import datetime, timezone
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
ORIGINAL_LOG_NOTE = "Single seed, single split. Final weights only; the test split was not used for model selection."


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


def resolve_stems(data: Path, expected: int = 1000) -> list[str]:
    """Return sorted image/mask stems, refusing a missing or incomplete download."""
    image_dir, mask_dir = Path(data) / "images", Path(data) / "masks"
    if not image_dir.is_dir() or not mask_dir.is_dir():
        raise FileNotFoundError(f"data not found under {data}; run download_data.py first")
    stems = sorted(p.stem for p in image_dir.glob("*.jpg") if (mask_dir / f"{p.stem}.jpg").is_file())
    if len(stems) != expected:
        raise ValueError(f"expected {expected} image/mask pairs, found {len(stems)}; re-run download_data.py")
    return stems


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


def _atomic_write_json(path: Path, payload: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _atomic_torch_save(payload: dict, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    torch.save(payload, tmp)
    os.replace(tmp, path)


def train_run(
    *,
    data: Path,
    train_ids: list[str],
    test_ids: list[str],
    out_dir: Path,
    epochs: int = 15,
    dice_weight: float = 0.0,
    augment: bool = False,
    train_seed: int = 0,
    split_seed: int | None = None,
    mode: str | None = None,
    batch_size: int = 8,
    lr: float = 1e-3,
    size: int = 256,
    base: int = 16,
    device: str | torch.device | None = None,
    checkpoint_name: str = "model.pt",
    log_name: str = "train_log.json",
    note: str = ORIGINAL_LOG_NOTE,
    extra_log: dict | None = None,
    verbose: bool = True,
) -> dict:
    """Train one U-Net run with configurable factors and write checkpoint + log.

    ``train_seed`` is passed to :func:`seed_everything` once before the model
    is created, so it fixes parameter initialisation, the shuffled training
    order and the Python-random augmentation draws. The caller owns the split
    (``train_ids`` / ``test_ids``) and records its seed separately through
    ``split_seed`` / ``extra_log``. The model, optimizer, loss terms, epoch
    loop and evaluation-at-0.5 are the original case-study implementation.

    Writes ``<out_dir>/<checkpoint_name>`` first and ``<out_dir>/<log_name>``
    last, both atomically; a run without both files is incomplete.
    """
    if size % 8 != 0:
        raise ValueError("size must be divisible by 8")
    if epochs < 1:
        raise ValueError("epochs must be >= 1")
    if dice_weight < 0:
        raise ValueError("dice_weight must be >= 0")
    data = Path(data)
    out_dir = Path(out_dir)
    train_ids = list(train_ids)
    test_ids = list(test_ids)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_started = time.time()
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if device is None or str(device) == "auto":
        resolved = torch.device("cpu" if not torch.cuda.is_available() else "cuda")
    else:
        resolved = torch.device(device)
        if resolved.type == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA was requested but is not available")
    if resolved.type == "cuda":
        torch.cuda.reset_peak_memory_stats(resolved)

    # The order of these calls is the original one: seed first, then build data/model/optimizer/loader.
    seed_everything(train_seed)
    if split_seed is None:
        split_seed = train_seed
    label = mode or "run"

    if verbose:
        print(f"[{label}] loading {len(train_ids)} train / {len(test_ids)} test images at {size}x{size} (resized once, cached in RAM) ...", flush=True)
    load_started = time.time()
    train_ds = KvasirDataset(data, train_ids, size=size, augment=bool(augment))
    test_ds = KvasirDataset(data, test_ids, size=size, augment=False)
    dataset_load_sec = time.time() - load_started
    if verbose:
        print(f"[{label}] loaded in {dataset_load_sec:.1f}s; device={resolved}", flush=True)

    model = UNet(base=base).to(resolved)
    n_params = sum(p.numel() for p in model.parameters())
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    bce = nn.BCEWithLogitsLoss()
    loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=0, pin_memory=(resolved.type == "cuda"))
    train_started = time.time()
    epoch_log: list[dict] = []
    for epoch in range(1, epochs + 1):
        model.train()
        t0 = time.time()
        total_loss, total_n = 0.0, 0
        for x, y in loader:
            x = x.to(resolved, non_blocking=True)
            y = y.to(resolved, non_blocking=True)
            opt.zero_grad(set_to_none=True)
            logits = model(x)
            loss = bce(logits, y)
            if dice_weight > 0:
                loss = loss + dice_weight * soft_dice_loss(logits, y)
            loss.backward()
            opt.step()
            total_loss += float(loss.item()) * x.size(0)
            total_n += x.size(0)
        row = {"epoch": epoch, "train_loss": total_loss / max(total_n, 1), "seconds": round(time.time() - t0, 2)}
        epoch_log.append(row)
        if verbose:
            print(f"[{label}] epoch {epoch:02d}/{epochs} loss={row['train_loss']:.4f} ({row['seconds']:.1f}s)", flush=True)
    elapsed = time.time() - train_started
    test_dice = mean_dice(model, test_ds, resolved, batch_size=16, threshold=0.5)
    peak_allocated = int(torch.cuda.max_memory_allocated(resolved)) if resolved.type == "cuda" else None

    ckpt_path = out_dir / checkpoint_name
    _atomic_torch_save(
        {"state_dict": model.state_dict(), "base_channels": base, "size": size, "mode": mode,
         "train_seed": train_seed, "dice_weight": float(dice_weight), "epochs": epochs, "augment": bool(augment)},
        ckpt_path,
    )
    log = {
        "mode": mode,
        "preset": {"epochs": epochs, "dice_weight": float(dice_weight), "augment": bool(augment)},
        "seed": train_seed,
        "data": str(data),
        "n_train": len(train_ids),
        "n_test": len(test_ids),
        "input_size": size,
        "batch_size": batch_size,
        "lr": lr,
        "optimizer": "Adam",
        "param_count": n_params,
        "device": str(resolved),
        "gpu": torch.cuda.get_device_name(0) if resolved.type == "cuda" else None,
        "torch": torch.__version__,
        "torch_cuda": torch.version.cuda,
        "elapsed_train_sec": round(elapsed, 2),
        "final_test_mean_dice_at_0.5": round(test_dice, 6),
        "epochs_log": epoch_log,
        "note": note,
        # Additive fields used by study.py; the original keys above keep their meaning.
        "train_seed": train_seed,
        "split_seed": split_seed,
        "base_channels": base,
        "epochs": epochs,
        "dice_weight": float(dice_weight),
        "augment": bool(augment),
        "loss": "bce" if dice_weight == 0 else "bce+soft_dice",
        "threshold": 0.5,
        "dataset_load_sec": round(dataset_load_sec, 2),
        "elapsed_total_sec": round(time.time() - run_started, 2),
        "gpu_peak_allocated_bytes": peak_allocated,
        "started_at_utc": started_at,
        "finished_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if extra_log:
        overlap = sorted(set(extra_log) & set(log))
        if overlap:
            raise ValueError(f"extra_log keys collide with train log fields: {overlap}")
        log.update(extra_log)
    _atomic_write_json(out_dir / log_name, log)
    if verbose:
        print(f"[{label}] saved {ckpt_path}; params={n_params}; train {elapsed:.1f}s; test mean Dice@0.5={test_dice:.4f}", flush=True)
    return log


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
    try:
        stems = resolve_stems(args.data)
    except (FileNotFoundError, ValueError) as exc:
        raise SystemExit(str(exc)) from None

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

    train_run(
        data=args.data,
        train_ids=train_ids,
        test_ids=test_ids,
        out_dir=out_dir,
        epochs=epochs,
        dice_weight=float(preset["dice_weight"]),
        augment=bool(preset["augment"]),
        train_seed=args.seed,
        split_seed=args.seed,
        mode=args.mode,
        batch_size=args.batch_size,
        lr=args.lr,
        size=args.size,
        base=16,
        device="cpu" if args.cpu else None,
        note=ORIGINAL_LOG_NOTE,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
