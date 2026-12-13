#!/usr/bin/env python3
"""1-command scientific diagram pipeline: Build/Edit -> Export PNG+PDF -> Validate.

Examples:
  python scripts/run_pipeline.py --mode build --result result.json --out-dir out/ --name fig
  python scripts/run_pipeline.py --mode chart --result result.json --out-dir out/ --name chart
  python scripts/run_pipeline.py --mode edit --svg in.svg --out-dir out/ --name fig_edited -- --rename-node N1="JAK2 (P)"
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def run_step(cmd: list[str]) -> int:
    print(f"[RUN] {' '.join(cmd)}")
    res = subprocess.run(cmd, text=True)
    return res.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description="1-command Build/Edit + Export + Validate pipeline")
    ap.add_argument("--mode", choices=["build", "chart", "edit"], required=True)
    ap.add_argument("--result", help="result.json path (for build/chart, or optional validation in edit)")
    ap.add_argument("--svg", help="input SVG path (for edit mode)")
    ap.add_argument("--out-dir", required=True, help="output directory for SVG/PNG/PDF")
    ap.add_argument("--name", default="diagram", help="output filename stem (default: diagram)")
    ap.add_argument("--dpi", type=int, default=300, help="PNG export DPI")
    ap.add_argument("--task-kind", help="optional task kind passed to validate_result.py")
    ap.add_argument("extra", nargs=argparse.REMAINDER, help="extra flags forwarded to edit_svg.py after '--'")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_out = out_dir / f"{args.name}.svg"
    png_out = out_dir / f"{args.name}.png"
    pdf_out = out_dir / f"{args.name}.pdf"

    if args.mode in ("build", "chart"):
        if not args.result:
            print("[FAIL] --result is required for build/chart mode")
            return 2
        builder = "build_svg.py" if args.mode == "build" else "build_chart.py"
        rc = run_step([sys.executable, str(SCRIPTS_DIR / builder), "--result", args.result, "-o", str(svg_out)])
        if rc != 0:
            return rc
    else:
        if not args.svg:
            print("[FAIL] --svg is required for edit mode")
            return 2
        extra = [a for a in args.extra if a != "--"]
        rc = run_step([sys.executable, str(SCRIPTS_DIR / "edit_svg.py"), args.svg, "-o", str(svg_out), *extra])
        if rc != 0:
            return rc

    rc = run_step([
        sys.executable, str(SCRIPTS_DIR / "export_diagram.py"),
        str(svg_out), "--png", str(png_out), "--pdf", str(pdf_out), "--dpi", str(args.dpi),
    ])
    if rc != 0:
        return rc

    if args.result:
        vcmd = [
            sys.executable, str(SCRIPTS_DIR / "validate_result.py"),
            args.result, "--check-files",
        ]
        rc = run_step(vcmd)
        if rc != 0:
            return rc

    print(f"[PASS] Pipeline complete: svg={svg_out} png={png_out} pdf={pdf_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
