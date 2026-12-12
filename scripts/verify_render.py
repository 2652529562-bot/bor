#!/usr/bin/env python3
"""渲染巡检闭环校验器：PPTX 几何碰撞检测 + LibreOffice 导出 PDF + 逐页像素级溢出/空白巡检。

用法:
  python scripts/verify_render.py /app/output/deck.pptx -o /app/work/render_report.json [--pdf-out /app/output/deck.pdf]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], tol: float = 0.05) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    if ax1 <= bx0 + tol or bx1 <= ax0 + tol:
        return False
    if ay1 <= by0 + tol or by1 <= ay0 + tol:
        return False
    return True


def check_pptx_geometry(pptx_path: Path) -> list[dict]:
    from pptx import Presentation

    prs = Presentation(str(pptx_path))
    sw = prs.slide_width / 914400.0
    sh = prs.slide_height / 914400.0
    issues: list[dict] = []

    for idx, slide in enumerate(prs.slides, 1):
        boxes = []
        for shape in slide.shapes:
            # 忽略空占位符
            if shape.has_text_frame and not shape.text_frame.text.strip():
                continue
            x0 = shape.left / 914400.0
            y0 = shape.top / 914400.0
            x1 = x0 + shape.width / 914400.0
            y1 = y0 + shape.height / 914400.0
            if x0 < -0.05 or y0 < -0.05 or x1 > sw + 0.05 or y1 > sh + 0.05:
                issues.append({"slide": idx, "type": "shape_out_of_bounds", "name": shape.name, "box_in": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]})
            boxes.append((shape.name, (x0, y0, x1, y1)))

        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                n1, b1 = boxes[i]
                n2, b2 = boxes[j]
                if boxes_overlap(b1, b2):
                    issues.append({"slide": idx, "type": "shape_overlap", "shapes": [n1, n2]})
    return issues


def inspect_rendered_png(png_path: Path, slide_idx: int) -> dict:
    from PIL import Image

    with Image.open(png_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        # 采样步长加速纯 Python 统计
        step = max(1, min(w, h) // 300)
        bg = rgb.getpixel((2, 2))
        non_bg = 0
        total = 0
        edge_hits = {"top": 0, "bottom": 0, "left": 0, "right": 0}
        margin_x = max(4, int(w * 0.025))
        margin_y = max(4, int(h * 0.025))

        for y in range(0, h, step):
            for x in range(0, w, step):
                total += 1
                px = rgb.getpixel((x, y))
                if abs(px[0] - bg[0]) + abs(px[1] - bg[1]) + abs(px[2] - bg[2]) > 28:
                    non_bg += 1
                    if y < margin_y:
                        edge_hits["top"] += 1
                    elif y > h - margin_y:
                        edge_hits["bottom"] += 1
                    if x < margin_x:
                        edge_hits["left"] += 1
                    elif x > w - margin_x:
                        edge_hits["right"] += 1

        fill_ratio = round(non_bg / max(1, total), 4)
        edge_overflow = [k for k, v in edge_hits.items() if v > 15]
        return {
            "slide": slide_idx,
            "width_px": w,
            "height_px": h,
            "non_bg_ratio": fill_ratio,
            "is_blank_suspect": fill_ratio < 0.005,
            "edge_overflow": edge_overflow,
        }


def main() -> int:
    ap = argparse.ArgumentParser(description="PPTX 几何碰撞 + LibreOffice 渲染像素级巡检")
    ap.add_argument("pptx", help="待巡检的 deck.pptx 路径")
    ap.add_argument("-o", "--output", help="输出巡检报告 JSON 路径")
    ap.add_argument("--pdf-out", help="可选：保存导出的 deck.pdf 路径")
    ap.add_argument("--dpi", type=int, default=120, help="渲染巡检 DPI，默认 120")
    args = ap.parse_args()

    pptx_path = Path(args.pptx)
    if not pptx_path.exists():
        print(f"[FAIL] PPTX 文件不存在: {pptx_path}")
        return 2

    geom_issues = check_pptx_geometry(pptx_path)
    render_pages = []
    pdf_exported = False

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    pdftoppm = shutil.which("pdftoppm")

    if soffice and pdftoppm:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(tmp_dir), str(pptx_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            pdf_file = tmp_dir / f"{pptx_path.stem}.pdf"
            if pdf_file.exists():
                pdf_exported = True
                if args.pdf_out:
                    out_pdf = Path(args.pdf_out)
                    out_pdf.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(pdf_file, out_pdf)

                subprocess.run(
                    [pdftoppm, "-png", "-r", str(args.dpi), str(pdf_file), str(tmp_dir / "slide")],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                for idx, png in enumerate(sorted(tmp_dir.glob("slide-*.png")), 1):
                    render_pages.append(inspect_rendered_png(png, idx))

    warnings = []
    for g in geom_issues:
        warnings.append(f"第 {g['slide']} 页几何异常: {g['type']} ({g.get('shapes') or g.get('name')})")
    for rp in render_pages:
        if rp["is_blank_suspect"]:
            warnings.append(f"第 {rp['slide']} 页疑似空白页（非背景像素占比 {rp['non_bg_ratio']}）")
        if rp["edge_overflow"]:
            warnings.append(f"第 {rp['slide']} 页渲染贴边溢出风险: {rp['edge_overflow']}")

    report = {
        "pptx": str(pptx_path),
        "pdf_exported": pdf_exported,
        "geometry_issues": geom_issues,
        "rendered_pages": render_pages,
        "warnings": warnings,
        "status": "PASS" if not warnings else "WARN",
    }

    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[{report['status']}] 几何问题 {len(geom_issues)} 项 | 渲染巡检 {len(render_pages)} 页 | 告警 {len(warnings)} 项")
    for w in warnings:
        print(f"  - {w}")
    return 0 if not warnings else 1


if __name__ == "__main__":
    sys.exit(main())