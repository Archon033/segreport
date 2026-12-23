#!/usr/bin/env python3
"""Download and verify the public Kvasir-SEG dataset.

Source: https://datasets.simula.no/downloads/kvasir-seg.zip (Jha et al., MMM 2020).
The archive stays under data/ (git-ignored) and is used for research/education only.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://datasets.simula.no/downloads/kvasir-seg.zip"
EXPECTED_BYTES = 46_227_172
HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
ARCHIVE = DATA / "kvasir-seg.zip"


def download(force: bool = False) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    if ARCHIVE.exists() and not force and ARCHIVE.stat().st_size == EXPECTED_BYTES:
        print(f"archive already present: {ARCHIVE} ({EXPECTED_BYTES} bytes)")
        return
    part = ARCHIVE.with_suffix(".zip.part")
    req = urllib.request.Request(URL, headers={"User-Agent": "segreport-kvasir-downloader/1.0"})
    print(f"downloading {URL} ...")
    with urllib.request.urlopen(req, timeout=120) as resp, part.open("wb") as fh:
        shutil.copyfileobj(resp, fh, length=1 << 20)
    size = part.stat().st_size
    if size != EXPECTED_BYTES:
        raise SystemExit(f"unexpected archive size: got {size} bytes, expected {EXPECTED_BYTES}; delete {part} and retry")
    part.replace(ARCHIVE)
    print(f"saved {ARCHIVE} ({size} bytes)")


def extract_and_verify() -> Path:
    root = DATA / "Kvasir-SEG"
    images, masks = root / "images", root / "masks"
    if not (images.is_dir() and masks.is_dir() and len(list(images.glob("*.jpg"))) == 1000 and len(list(masks.glob("*.jpg"))) == 1000):
        if not ARCHIVE.is_file():
            raise SystemExit(f"archive not found: {ARCHIVE}")
        with zipfile.ZipFile(ARCHIVE) as zf:
            bad = zf.testzip()
            if bad is not None:
                raise SystemExit(f"corrupt archive member: {bad}")
            for name in zf.namelist():
                target = (DATA / name).resolve()
                if target != DATA.resolve() and DATA.resolve() not in target.parents:
                    raise SystemExit(f"refusing unsafe archive member: {name}")
            zf.extractall(DATA)
    img_ids = {p.stem for p in images.glob("*.jpg")}
    msk_ids = {p.stem for p in masks.glob("*.jpg")}
    if len(img_ids) != 1000 or len(msk_ids) != 1000:
        raise SystemExit(f"expected 1000 images and 1000 masks, found {len(img_ids)} and {len(msk_ids)}")
    if img_ids != msk_ids:
        raise SystemExit(f"image/mask names differ: only images {len(img_ids - msk_ids)}, only masks {len(msk_ids - img_ids)}")
    print(f"verified 1000 images + 1000 matching masks under {root}")
    return root


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="download again even if the archive is already present")
    args = ap.parse_args()
    download(force=args.force)
    extract_and_verify()
    print("Kvasir-SEG: 1000 images / 1000 masks. Research and education use only; cite Jha et al., MMM 2020.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
