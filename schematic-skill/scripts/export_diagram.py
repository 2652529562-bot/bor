#!/usr/bin/env python3
"""SVG 可编辑性与期刊导出合规审计 + 多引擎 PNG(>=300 DPI)/PDF 导出工具。

功能：
1. 静态审计 SVG：验证存在可选 <text>（非全转路径）、检查可见线条 stroke-width >= 0.5、核验 width/height/viewBox；
2. 自动探测可用渲染引擎（rsvg-convert → inkscape → cairosvg → libreoffice+pdftoppm → chromium），
   全部子进程均带超时保护（防止无头浏览器在无 dbus 容器内挂起），生成高分辨率 PNG（默认 300 DPI）与 PDF；
3. 输出结构化 export_report.json，便于回填 result.json 的 export_files 与合规状态。

用法:
  python scripts/export_diagram.py /app/output/diagram.svg --png /app/output/diagram.png --pdf /app/output/diagram.pdf --dpi 300 -o /app/work/export_report.json
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


def parse_svg_size(svg_path: Path) -> tuple[float, float]:
    tree = ET.parse(svg_path)
    root = tree.getroot()
    w_raw = root.attrib.get("width", "")
    h_raw = root.attrib.get("height", "")

    def to_px(val: str) -> float | None:
        m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(px|pt|mm|cm|in)?\s*$", val)
        if not m:
            return None
        num = float(m.group(1))
        unit = (m.group(2) or "px").lower()
        factors = {"px": 1.0, "pt": 96.0 / 72.0, "in": 96.0, "cm": 96.0 / 2.54, "mm": 96.0 / 25.4}
        return num * factors.get(unit, 1.0)

    w = to_px(w_raw)
    h = to_px(h_raw)
    if (w is None or h is None) and root.attrib.get("viewBox"):
        parts = re.split(r"[\s,]+", root.attrib["viewBox"].strip())
        if len(parts) == 4:
            w = w or float(parts[2])
            h = h or float(parts[3])
    return (w or 800.0, h or 600.0)


def audit_svg(svg_path: Path) -> dict:
    tree = ET.parse(svg_path)
    root = tree.getroot()
    texts = []
    paths = []
    groups = []
    thin_strokes = []
    fonts = set()

    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "text":
            txt = "".join(el.itertext()).strip()
            if txt:
                texts.append(txt)
        elif tag == "path":
            paths.append(el)
        elif tag == "g" and el.attrib.get("id"):
            groups.append(el.attrib["id"])

        ff = el.attrib.get("font-family")
        if ff:
            fonts.add(ff)
        sw = el.attrib.get("stroke-width")
        stroke = el.attrib.get("stroke")
        if sw and stroke and stroke.lower() != "none":
            try:
                val = float(re.sub(r"[a-zA-Z]+$", "", sw.strip()))
                if 0 < val < 0.5:
                    thin_strokes.append((tag, val))
            except ValueError:
                pass

    w_px, h_px = parse_svg_size(svg_path)
    warnings = []
    if not texts:
        warnings.append("SVG 中未检测到 <text> 元素，文字可能缺失或已被转为路径（不可编辑）")
    if thin_strokes:
        warnings.append(f"检测到 {len(thin_strokes)} 处过细线宽（<0.5）：{thin_strokes[:3]}")
    if not groups:
        warnings.append("SVG 中未检测到带 id 的 <g> 图层分组")

    return {
        "width_px": round(w_px, 1),
        "height_px": round(h_px, 1),
        "text_count": len(texts),
        "path_count": len(paths),
        "layer_ids": groups,
        "font_families": sorted(fonts),
        "editable_text_ok": len(texts) > 0,
        "line_width_ok": len(thin_strokes) == 0,
        "warnings": warnings,
    }


def trim_png_whitespace(png_path: Path, pad_px: int = 24) -> None:
    try:
        from PIL import Image, ImageChops

        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            bg = rgb.copy()
            bg.paste((255, 255, 255), (0, 0, rgb.width, rgb.height))
            diff = ImageChops.difference(rgb, bg).convert("L")
            bw = diff.point(lambda p: 255 if p > 8 else 0)
            bbox = bw.getbbox()
            if bbox:
                crop_box = (
                    max(0, bbox[0] - pad_px),
                    max(0, bbox[1] - pad_px),
                    min(rgb.width, bbox[2] + pad_px),
                    min(rgb.height, bbox[3] + pad_px),
                )
                rgb.crop(crop_box).save(png_path)
    except ImportError:
        pass


def export_with_rsvg(svg_path: Path, png_out: Path | None, pdf_out: Path | None, dpi: int, w_px: float, h_px: float) -> str | None:
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        return None
    scale = dpi / 96.0
    if png_out:
        png_out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([rsvg, "-w", str(int(w_px * scale)), "-h", str(int(h_px * scale)), "-o", str(png_out), str(svg_path)], check=True, timeout=30)
    if pdf_out:
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf_out), str(svg_path)], check=True, timeout=30)
    return "rsvg-convert"


def export_with_inkscape(svg_path: Path, png_out: Path | None, pdf_out: Path | None, dpi: int) -> str | None:
    ink = shutil.which("inkscape")
    if not ink:
        return None
    if png_out:
        png_out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ink, str(svg_path), "--export-type=png", f"--export-dpi={dpi}", f"--export-filename={png_out}"], check=True, timeout=30)
    if pdf_out:
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ink, str(svg_path), "--export-type=pdf", f"--export-filename={pdf_out}"], check=True, timeout=30)
    return "inkscape"


def export_with_cairosvg(svg_path: Path, png_out: Path | None, pdf_out: Path | None, dpi: int) -> str | None:
    try:
        import cairosvg
    except ImportError:
        return None
    if png_out:
        png_out.parent.mkdir(parents=True, exist_ok=True)
        cairosvg.svg2png(url=str(svg_path), write_to=str(png_out), dpi=dpi)
    if pdf_out:
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_out))
    return "cairosvg"


def export_with_libreoffice(svg_path: Path, png_out: Path | None, pdf_out: Path | None, dpi: int) -> str | None:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    pdftoppm = shutil.which("pdftoppm")
    if png_out and not pdftoppm:
        return None

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(tmp_dir), str(svg_path)],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        gen_pdf = tmp_dir / f"{svg_path.stem}.pdf"
        if not gen_pdf.exists():
            return None
        if pdf_out:
            pdf_out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(gen_pdf, pdf_out)
        if png_out and pdftoppm:
            png_out.parent.mkdir(parents=True, exist_ok=True)
            stem_out = png_out.with_suffix("")
            subprocess.run(
                [pdftoppm, "-png", "-r", str(dpi), "-singlefile", str(gen_pdf), str(stem_out)],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            if png_out.exists():
                trim_png_whitespace(png_out)
    return "libreoffice+pdftoppm"


def export_with_chromium(svg_path: Path, png_out: Path | None, pdf_out: Path | None, dpi: int, w_px: float, h_px: float) -> str | None:
    chrome = shutil.which("chromium") or shutil.which("google-chrome")
    if not chrome:
        return None
    scale = max(1.0, dpi / 96.0)
    win_w = max(100, int(round(w_px)))
    win_h = max(100, int(round(h_px)))

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        html_path = tmp_dir / "render.html"
        svg_text = svg_path.read_text(encoding="utf-8")
        html_path.write_text(
            f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<style>html,body{{margin:0;padding:0;background:#fff;width:{win_w}px;height:{win_h}px;overflow:hidden;}}"
            f"svg{{display:block;width:{win_w}px;height:{win_h}px;}}</style></head>"
            f"<body>{svg_text}</body></html>",
            encoding="utf-8",
        )
        url = html_path.resolve().as_uri()
        base_flags = ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", "--hide-scrollbars"]

        if png_out:
            png_out.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [chrome, *base_flags, f"--window-size={win_w},{win_h}", f"--force-device-scale-factor={scale:.3f}", f"--screenshot={png_out}", url],
                capture_output=True,
                text=True,
                check=True,
                timeout=12,
            )
        if pdf_out:
            pdf_out.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                [chrome, *base_flags, "--no-pdf-header-footer", f"--print-to-pdf={pdf_out}", url],
                capture_output=True,
                text=True,
                check=True,
                timeout=12,
            )
    return "chromium"


def main() -> int:
    ap = argparse.ArgumentParser(description="SVG 合规审计与 PNG/PDF 导出工具")
    ap.add_argument("svg", help="输入 SVG 文件路径")
    ap.add_argument("--png", help="输出 PNG 路径")
    ap.add_argument("--pdf", help="输出 PDF 路径")
    ap.add_argument("--dpi", type=int, default=300, help="PNG 目标分辨率 DPI（默认 300）")
    ap.add_argument("-o", "--output", help="输出导出审计报告 JSON 路径")
    args = ap.parse_args()

    svg_path = Path(args.svg)
    if not svg_path.exists():
        print(f"[FAIL] SVG 文件不存在: {svg_path}")
        return 2

    audit = audit_svg(svg_path)
    png_out = Path(args.png) if args.png else None
    pdf_out = Path(args.pdf) if args.pdf else None

    engine = None
    errors: list[str] = []
    if png_out or pdf_out:
        attempts = [
            lambda: export_with_rsvg(svg_path, png_out, pdf_out, args.dpi, audit["width_px"], audit["height_px"]),
            lambda: export_with_inkscape(svg_path, png_out, pdf_out, args.dpi),
            lambda: export_with_cairosvg(svg_path, png_out, pdf_out, args.dpi),
            lambda: export_with_libreoffice(svg_path, png_out, pdf_out, args.dpi),
            lambda: export_with_chromium(svg_path, png_out, pdf_out, args.dpi, audit["width_px"], audit["height_px"]),
        ]
        for fn in attempts:
            try:
                eng = fn()
                if eng:
                    engine = eng
                    break
            except Exception as e:
                errors.append(str(e))

    png_info = None
    if png_out and png_out.exists():
        try:
            from PIL import Image

            with Image.open(png_out) as im:
                png_info = {"path": str(png_out), "width_px": im.width, "height_px": im.height, "dpi": args.dpi}
        except ImportError:
            png_info = {"path": str(png_out), "dpi": args.dpi}

    pdf_info = {"path": str(pdf_out), "size_bytes": pdf_out.stat().st_size} if (pdf_out and pdf_out.exists()) else None

    status = "PASS"
    if (png_out and not png_info) or (pdf_out and not pdf_info):
        status = "PARTIAL"
    elif audit["warnings"]:
        status = "WARN"

    report = {
        "svg": str(svg_path),
        "status": status,
        "engine": engine,
        "audit": audit,
        "png": png_info,
        "pdf": pdf_info,
        "export_errors": errors,
    }

    if args.output:
        op = Path(args.output)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[{status}] 导出引擎={engine or 'none'} | 可编辑文本={audit['text_count']}处 | PNG={'OK' if png_info else 'N/A'} | PDF={'OK' if pdf_info else 'N/A'}")
    for w in audit["warnings"]:
        print(f"  [WARN] {w}")
    return 0 if status in ("PASS", "WARN") else 1


if __name__ == "__main__":
    sys.exit(main())
