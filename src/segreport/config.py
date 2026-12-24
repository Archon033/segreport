from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RunConfig:
    gt_dir: Path
    pred_dir: Path
    out_dir: Path
    images_dir: Path | None = None
    labels: tuple[int, ...] | None = None
    ignore_labels: tuple[int, ...] = ()
    spacing: tuple[float, ...] | None = None
    top_k: int = 5
    bootstrap: int = 1000
    seed: int = 0
    lang: str = 'en'
    export_formats: tuple[str, ...] = ()
    pdf_font: Path | None = None


@dataclass(frozen=True)
class CompareConfig:
    gt_dir: Path
    pred_a_dir: Path
    pred_b_dir: Path
    out_dir: Path
    images_dir: Path | None = None
    labels: tuple[int, ...] | None = None
    ignore_labels: tuple[int, ...] = ()
    spacing: tuple[float, ...] | None = None
    top_k: int = 5
    bootstrap: int = 1000
    seed: int = 0
    lang: str = 'en'
    export_formats: tuple[str, ...] = ()
    pdf_font: Path | None = None
