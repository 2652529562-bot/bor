#!/usr/bin/env python3
"""One-command Build/Edit -> Export -> Advisory Validate pipeline for Graphical Abstract."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def run_step(cmd: list[str]) -> int:
    print(f"[RUN] {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, text=True).returncode


def export_pptx_with_fallback(svg_out: Path, png_out: Path, pptx_out: Path) -> None:
    """Try native editable PPTX first; fall back to high-DPI PNG slide on unsupported SVG features."""
    res = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "export_editable_pptx.py"), str(svg_out), str(pptx_out), "--force"],
        text=True,
        capture_output=True,
    )
    if res.returncode == 0 and pptx_out.exists() and pptx_out.stat().st_size > 0:
        print(f"[PASS] 导出原生可编辑 PPTX: {pptx_out}")
        return

    print(f"[WARN] 原生 SVG->PPTX 转换受限（已自动降级为高分辨率 PNG 幻灯片）: {(res.stderr or res.stdout).strip()[:200]}")
    try:
        from PIL import Image
        from pptx import Presentation
        from pptx.util import Inches

        with Image.open(png_out) as im:
            w_px, h_px = im.size
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(13.333 * (h_px / max(1, w_px)))
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_picture(str(png_out), Inches(0), Inches(0), width=prs.slide_width, height=prs.slide_height)
        prs.save(str(pptx_out))
        print(f"[PASS] 已生成高分辨率 PPTX 兜底幻灯片: {pptx_out}")
    except Exception as e:
        print(f"[WARN] PPTX 导出失败（不影响 SVG/PNG/PDF 交付）: {e}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Graphical Abstract Build/Edit + Export + Advisory QA")
    ap.add_argument("--mode", choices=["build", "edit"], required=True)
    ap.add_argument("--result", help="result.json path (required for build mode)")
    ap.add_argument("--svg", help="input SVG path (required for edit mode)")
    ap.add_argument("--out-dir", required=True, help="output directory")
    ap.add_argument("--name", default="abstract", help="output filename stem")
    ap.add_argument("--dpi", type=int, default=300, help="PNG export DPI")
    ap.add_argument("--palette", default=None, help="optional journal palette ID or number 1-11")
    ap.add_argument("--pptx", action="store_true", help="also export .pptx slide")
    args, extra = ap.parse_known_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_out = out_dir / f"{args.name}.svg"
    png_out = out_dir / f"{args.name}.png"
    pdf_out = out_dir / f"{args.name}.pdf"
    pptx_out = out_dir / f"{args.name}.pptx"

    if args.mode == "build":
        if not args.result:
            print("[FAIL] --result is required for build mode")
            return 2
        cmd = [sys.executable, str(SCRIPTS_DIR / "build_abstract.py"), "--result", args.result, "-o", str(svg_out)]
        if args.palette:
            cmd.extend(["--palette", args.palette])
        rc = run_step(cmd)
        if rc != 0:
            return rc
    else:
        if not args.svg:
            print("[FAIL] --svg is required for edit mode")
            return 2
        extra = [a for a in extra if a != "--"]
        rc = run_step([sys.executable, str(SCRIPTS_DIR / "edit_svg.py"), args.svg, "-o", str(svg_out), *extra])
        if rc != 0:
            return rc

    rc = run_step([
        sys.executable, str(SCRIPTS_DIR / "export_diagram.py"),
        str(svg_out), "--png", str(png_out), "--pdf", str(pdf_out), "--dpi", str(args.dpi),
    ])
    if rc != 0:
        return rc

    if args.pptx:
        export_pptx_with_fallback(svg_out, png_out, pptx_out)

    qa_rc = 0
    if args.mode == "build" and args.result:
        qa_rc = run_step([sys.executable, str(SCRIPTS_DIR / "validate_abstract.py"), args.result, "--check-files"])

    outputs_exist = all(p.exists() and p.stat().st_size > 0 for p in (svg_out, png_out, pdf_out))
    if not outputs_exist:
        print("[FAIL] One or more expected deliverables are missing or empty.")
        return 1

    if qa_rc == 0:
        print(f"[PASS] Pipeline complete: svg={svg_out} png={png_out} pdf={pdf_out}")
    else:
        print(f"[WARN] Deliverables generated; post-build advisory QA reported exit code {qa_rc}. Deliverables preserved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
