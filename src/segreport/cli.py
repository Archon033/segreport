from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .config import CompareConfig, RunConfig
from .errors import SegreportError
from .pipeline import run_report
from .compare import run_compare
from .report.demo import make_demo
from .report.export import parse_export_option


def _parse_int_list(value: str | None, name: str) -> tuple[int, ...] | None:
    if value is None:
        return None
    parts = [p.strip() for p in value.split(',') if p.strip()]
    if not parts:
        raise ValueError(f'{name} expects a comma-separated list of integers')
    try:
        return tuple(int(p) for p in parts)
    except ValueError as exc:
        raise ValueError(f'{name} expects comma-separated integers, got {value!r}') from exc


def _parse_float_list(value: str | None) -> tuple[float, ...] | None:
    if value is None:
        return None
    parts = [p.strip() for p in value.split(',') if p.strip()]
    if not parts:
        raise ValueError('--spacing expects one or two positive numbers')
    try:
        return tuple(float(p) for p in parts)
    except ValueError as exc:
        raise ValueError(f'--spacing expects numbers, got {value!r}') from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='segreport',
        description='Turn segmentation predictions into a self-contained evaluation report.',
    )
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    sub = parser.add_subparsers(dest='command', required=True)

    r = sub.add_parser('report', help='Evaluate GT/pred mask directories and write a report.')
    r.add_argument('--gt', required=True, type=Path, help='Directory with ground-truth masks (.png, .nii/.nii.gz, or DICOM SEG .dcm).')
    r.add_argument('--pred', required=True, type=Path, help='Directory with predicted masks in the same format as GT; paired by relative path without extension.')
    r.add_argument('--out', required=True, type=Path, help='Output directory for report.html and tables.')
    r.add_argument('--images', type=Path, default=None, help='Optional 2D PNG image directory used as overlay background (PNG masks only; not supported for NIfTI or DICOM SEG).')
    r.add_argument('--labels', default=None, help='Comma-separated foreground label ids (0 is background and not allowed here); default: union of non-ignore labels in the data.')
    r.add_argument('--ignore', default=None, help='Comma-separated labels to exclude from evaluation.')
    r.add_argument('--spacing', default=None, help='2D PNG spacing row[,col] in mm; default 1,1 px (assumed). NIfTI and DICOM SEG spacing comes from the files; do not pass --spacing for them.')
    r.add_argument('--top-k', type=int, default=5, help='Number of worst cases per label for each ranking (default 5).')
    r.add_argument('--bootstrap', type=int, default=1000, help='Bootstrap resamples for 95%% CI (default 1000; 0 disables).')
    r.add_argument('--seed', type=int, default=0, help='Random seed for bootstrap (default 0).')
    r.add_argument('--lang', choices=['en', 'zh'], default='en', help='Report language (default en).')
    r.add_argument('--export', default=None, metavar='FORMATS', help='Also write native DOCX/PDF files next to the HTML: comma-separated docx and/or pdf (for example --export docx,pdf). Requires the export extra; HTML/CSV/JSON are unchanged.')
    r.add_argument('--pdf-font', type=Path, default=None, metavar='PATH', help='Optional TrueType font file for text in a PDF export (Chinese PDFs need a CJK-capable font; one is auto-detected when omitted). Only valid with PDF export.')

    c = sub.add_parser('compare', help='Paired comparison of a baseline (A) and a candidate (B) against the same GT.')
    c.add_argument('--gt', required=True, type=Path, help='Directory with ground-truth masks (.png, .nii/.nii.gz, or DICOM SEG .dcm).')
    c.add_argument('--pred-a', required=True, type=Path, dest='pred_a', help='Baseline prediction directory (A); same mask format as GT.')
    c.add_argument('--pred-b', required=True, type=Path, dest='pred_b', help='Candidate prediction directory (B); same mask format as GT.')
    c.add_argument('--out', required=True, type=Path, help='Output directory for compare.html, compare.csv, compare.json and overlays/.')
    c.add_argument('--images', type=Path, default=None, help='Optional 2D PNG image directory used as overlay background for both A and B (PNG masks only; not supported for NIfTI or DICOM SEG).')
    c.add_argument('--labels', default=None, help='Comma-separated foreground label ids (0 is background and not allowed here); default: union of non-ignore labels in GT, A and B.')
    c.add_argument('--ignore', default=None, help='Comma-separated labels to exclude from evaluation.')
    c.add_argument('--spacing', default=None, help='2D PNG spacing row[,col] in mm; default 1,1 px (assumed). NIfTI and DICOM SEG spacing comes from the files; do not pass --spacing for them.')
    c.add_argument('--top-k', type=int, default=5, help='Number of degradation cases per label for each ranking (default 5).')
    c.add_argument('--bootstrap', type=int, default=1000, help='Bootstrap resamples for the 95%% CI of the paired delta (default 1000; 0 disables).')
    c.add_argument('--seed', type=int, default=0, help='Random seed for bootstrap (default 0).')
    c.add_argument('--lang', choices=['en', 'zh'], default='en', help='Report language (default en).')
    c.add_argument('--export', default=None, metavar='FORMATS', help='Also write native compare.docx/compare.pdf next to the HTML: comma-separated docx and/or pdf. Requires the export extra; HTML/CSV/JSON are unchanged.')
    c.add_argument('--pdf-font', type=Path, default=None, metavar='PATH', help='Optional TrueType font file for text in a PDF export (Chinese PDFs need a CJK-capable font; one is auto-detected when omitted). Only valid with PDF export.')

    d = sub.add_parser('demo', help='Generate deterministic synthetic demo data and reports.')
    d.add_argument('--out', required=True, type=Path, help='Output directory for demo data and reports.')
    d.add_argument('--lang', choices=['en', 'zh'], default='en', help='Report language (default en).')
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == 'report':
        try:
            labels = _parse_int_list(args.labels, '--labels')
            ignore = _parse_int_list(args.ignore, '--ignore') or ()
            spacing = _parse_float_list(args.spacing)
            export_formats = parse_export_option(args.export) if args.export is not None else ()
            if args.pdf_font is not None and 'pdf' not in export_formats:
                raise ValueError('--pdf-font requires PDF export (--export pdf or --export docx,pdf)')
            if spacing is not None and len(spacing) not in (1, 2):
                raise ValueError('--spacing expects one or two positive numbers')
            if args.top_k < 1:
                raise ValueError('--top-k must be >= 1')
            if args.bootstrap < 0:
                raise ValueError('--bootstrap must be >= 0')
        except ValueError as exc:
            parser.error(str(exc))
        config = RunConfig(
            gt_dir=args.gt,
            pred_dir=args.pred,
            out_dir=args.out,
            images_dir=args.images,
            labels=labels,
            ignore_labels=ignore,
            spacing=spacing,
            top_k=args.top_k,
            bootstrap=args.bootstrap,
            seed=args.seed,
            lang=args.lang,
            export_formats=export_formats,
            pdf_font=args.pdf_font,
        )
        try:
            paths = run_report(config)
        except SegreportError as exc:
            print(f'error: {exc}', file=sys.stderr)
            return 1
        print(f'report: {paths["report"]}')
        print(f'metrics: {paths["metrics_csv"]}')
        print(f'summary: {paths["summary_csv"]}')
        print(f'json: {paths["metrics_json"]}')
        for fmt in export_formats:
            print(f'{fmt}: {paths[f"report_{fmt}"]}')
        return 0

    if args.command == 'compare':
        try:
            labels = _parse_int_list(args.labels, '--labels')
            ignore = _parse_int_list(args.ignore, '--ignore') or ()
            spacing = _parse_float_list(args.spacing)
            export_formats = parse_export_option(args.export) if args.export is not None else ()
            if args.pdf_font is not None and 'pdf' not in export_formats:
                raise ValueError('--pdf-font requires PDF export (--export pdf or --export docx,pdf)')
            if spacing is not None and len(spacing) not in (1, 2):
                raise ValueError('--spacing expects one or two positive numbers')
            if args.top_k < 1:
                raise ValueError('--top-k must be >= 1')
            if args.bootstrap < 0:
                raise ValueError('--bootstrap must be >= 0')
        except ValueError as exc:
            parser.error(str(exc))
        config = CompareConfig(
            gt_dir=args.gt,
            pred_a_dir=args.pred_a,
            pred_b_dir=args.pred_b,
            out_dir=args.out,
            images_dir=args.images,
            labels=labels,
            ignore_labels=ignore,
            spacing=spacing,
            top_k=args.top_k,
            bootstrap=args.bootstrap,
            seed=args.seed,
            lang=args.lang,
            export_formats=export_formats,
            pdf_font=args.pdf_font,
        )
        try:
            paths = run_compare(config)
        except SegreportError as exc:
            print(f'error: {exc}', file=sys.stderr)
            return 1
        print(f'compare: {paths["compare_html"]}')
        print(f'csv: {paths["compare_csv"]}')
        print(f'json: {paths["compare_json"]}')
        for fmt in export_formats:
            print(f'{fmt}: {paths[f"compare_{fmt}"]}')
        return 0

    if args.command == 'demo':
        try:
            paths = make_demo(args.out, lang=args.lang)
        except SegreportError as exc:
            print(f'error: {exc}', file=sys.stderr)
            return 1
        print(f'report_2d: {paths["report_2d"]}')
        print(f'report_3d: {paths["report_3d"]}')
        print(f'report_compare: {paths["report_compare"]}')
        return 0

    parser.error(f'unknown command: {args.command}')
    return 2
