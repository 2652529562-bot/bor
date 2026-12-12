#!/usr/bin/env python3
"""从学术论文 PDF 中自动定位图注（Figure/Fig.）并高分辨率裁切插图。

实现原理：
1. 使用 pdfplumber 解析每页词/行坐标，匹配 "Figure N" / "Fig. N" / "图 N" 图注起始行；
2. 结合同页图像对象（page.images）、矢量矩形/曲线（page.rects/curves）与上方正文行间隙，推算图表区域边界框；
3. 使用 pdftoppm（200 DPI）将对应页转为高清 PNG，再用 Pillow 按比例裁切并自动去除多余白边；
4. 输出裁剪后的 PNG 与 figures_manifest.json（含 figure_id、page、caption、image_path、宽高）。

用法:
  python scripts/extract_figures.py /input/paper.pdf -o /app/work/figures [--dpi 200]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CAPTION_RE = re.compile(r"^(?:Figure|Fig\.?|图)\s*(\d+[A-Za-z]?)\s*[:.：]?\s*(.*)$", re.IGNORECASE)


def trim_whitespace(im, bg_thresh: int = 248, pad_px: int = 12):
    from PIL import ImageChops

    rgb = im.convert("RGB")
    bg = rgb.copy()
    bg.paste((255, 255, 255), (0, 0, rgb.width, rgb.height))
    diff = ImageChops.difference(rgb, bg).convert("L")
    bw = diff.point(lambda p: 255 if p > (255 - bg_thresh) else 0)
    bbox = bw.getbbox()
    if not bbox:
        return im
    left = max(0, bbox[0] - pad_px)
    top = max(0, bbox[1] - pad_px)
    right = min(im.width, bbox[2] + pad_px)
    bottom = min(im.height, bbox[3] + pad_px)
    return im.crop((left, top, right, bottom))


def group_words_into_lines(words: list[dict], y_tol: float = 3.5) -> list[dict]:
    if not words:
        return []
    sorted_w = sorted(words, key=lambda w: (round(w["top"] / y_tol), w["x0"]))
    lines: list[list[dict]] = []
    for w in sorted_w:
        if not lines or abs(w["top"] - lines[-1][0]["top"]) > y_tol:
            lines.append([w])
        else:
            lines[-1].append(w)
    result = []
    for grp in lines:
        grp.sort(key=lambda w: w["x0"])
        result.append(
            {
                "text": " ".join(w["text"] for w in grp).strip(),
                "x0": min(w["x0"] for w in grp),
                "top": min(w["top"] for w in grp),
                "x1": max(w["x1"] for w in grp),
                "bottom": max(w["bottom"] for w in grp),
            }
        )
    result.sort(key=lambda ln: ln["top"])
    return result


def infer_figure_bbox(page, cap_line: dict, all_lines: list[dict]) -> tuple[float, float, float, float]:
    pw, ph = float(page.width), float(page.height)
    cap_top = cap_line["top"]
    cap_x0, cap_x1 = cap_line["x0"], cap_line["x1"]

    # 判断单栏还是通栏
    is_two_col = (cap_x1 - cap_x0) < pw * 0.48
    if is_two_col:
        if cap_x0 < pw * 0.45:
            col_x0, col_x1 = pw * 0.04, pw * 0.50
        else:
            col_x0, col_x1 = pw * 0.50, pw * 0.96
    else:
        col_x0, col_x1 = pw * 0.05, pw * 0.95

    # 1. 优先用图注上方同一栏内的 PDF 嵌入图像或矢量图边界
    candidates = []
    for im in (page.images or []):
        if float(im["bottom"]) <= cap_top + 6 and float(im["top"]) >= 20:
            if float(im["x1"]) > col_x0 and float(im["x0"]) < col_x1:
                candidates.append((float(im["x0"]), float(im["top"]), float(im["x1"]), float(im["bottom"])))
    for rect in (page.rects or []):
        w = float(rect["x1"]) - float(rect["x0"])
        h = float(rect["bottom"]) - float(rect["top"])
        if w > pw * 0.15 and h > 35 and float(rect["bottom"]) <= cap_top + 6:
            if float(rect["x1"]) > col_x0 and float(rect["x0"]) < col_x1:
                candidates.append((float(rect["x0"]), float(rect["top"]), float(rect["x1"]), float(rect["bottom"])))

    if candidates:
        fx0 = max(col_x0, min(c[0] for c in candidates) - 8)
        fy0 = max(20.0, min(c[1] for c in candidates) - 8)
        fx1 = min(col_x1, max(c[2] for c in candidates) + 8)
        fy1 = min(cap_top - 2.0, max(c[3] for c in candidates) + 6)
        if fy1 - fy0 >= 40 and fx1 - fx0 >= 60:
            return (fx0, fy0, fx1, fy1)

    # 2. 回退：查找图注上方最近的正文段落（字符较多且非短图内标签），取两者之间区域
    above_text_bottom = ph * 0.06
    for ln in reversed(all_lines):
        if ln["bottom"] >= cap_top - 12:
            continue
        if ln["x1"] < col_x0 or ln["x0"] > col_x1:
            continue
        # 认为连续长文本行（>= 28 字符）是正文段落边界
        if len(ln["text"]) >= 28:
            above_text_bottom = max(above_text_bottom, ln["bottom"] + 4)
            break

    fy0 = above_text_bottom
    fy1 = max(fy0 + 60, cap_top - 4)
    return (col_x0, fy0, col_x1, fy1)


def main() -> int:
    ap = argparse.ArgumentParser(description="从论文 PDF 自动提取高清图表 PNG 与清单")
    ap.add_argument("pdf", help="输入论文 PDF 路径")
    ap.add_argument("-o", "--output", required=True, help="输出目录（保存 PNG 与 figures_manifest.json）")
    ap.add_argument("--dpi", type=int, default=200, help="渲染 DPI，默认 200")
    args = ap.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        print(f"[FAIL] PDF 文件不存在: {pdf_path}")
        return 2

    try:
        import pdfplumber
        from PIL import Image
    except ImportError as e:
        print(f"[FAIL] 缺少依赖 ({e})，需要 pdfplumber 与 Pillow")
        return 2

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        with pdfplumber.open(str(pdf_path)) as pdf:
            for p_idx, page in enumerate(pdf.pages, 1):
                words = page.extract_words(use_text_flow=True) or []
                lines = group_words_into_lines(words)
                cap_hits = []
                for ln in lines:
                    m = CAPTION_RE.match(ln["text"])
                    if m:
                        cap_hits.append((m.group(1), ln))

                if not cap_hits:
                    continue

                # 仅对含图注的页面调用 pdftoppm 渲染，节省开销
                prefix = tmp_dir / f"page_{p_idx}"
                res = subprocess.run(
                    ["pdftoppm", "-png", "-r", str(args.dpi), "-f", str(p_idx), "-l", str(p_idx), str(pdf_path), str(prefix)],
                    capture_output=True,
                    text=True,
                )
                if res.returncode != 0:
                    print(f"[WARN] 第 {p_idx} 页 pdftoppm 渲染失败: {res.stderr.strip()}")
                    continue
                png_candidates = sorted(tmp_dir.glob(f"page_{p_idx}*.png"))
                if not png_candidates:
                    continue

                with Image.open(png_candidates[0]) as page_im:
                    scale_x = page_im.width / float(page.width)
                    scale_y = page_im.height / float(page.height)
                    for fig_num, cap_ln in cap_hits:
                        fx0, fy0, fx1, fy1 = infer_figure_bbox(page, cap_ln, lines)
                        crop_box = (
                            max(0, int(fx0 * scale_x)),
                            max(0, int(fy0 * scale_y)),
                            min(page_im.width, int(fx1 * scale_x)),
                            min(page_im.height, int(fy1 * scale_y)),
                        )
                        if crop_box[2] - crop_box[0] < 40 or crop_box[3] - crop_box[1] < 40:
                            continue
                        cropped = trim_whitespace(page_im.crop(crop_box))
                        fig_id = f"fig_{fig_num.lower()}"
                        fig_path = out_dir / f"{fig_id}_p{p_idx}.png"
                        cropped.save(fig_path)
                        manifest.append(
                            {
                                "figure_id": fig_id,
                                "page": p_idx,
                                "caption": cap_ln["text"],
                                "bbox_pt": [round(fx0, 1), round(fy0, 1), round(fx1, 1), round(fy1, 1)],
                                "image_path": str(fig_path),
                                "width_px": cropped.width,
                                "height_px": cropped.height,
                            }
                        )

    manifest_path = out_dir / "figures_manifest.json"
    manifest_path.write_text(json.dumps({"pdf": str(pdf_path), "figures": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[PASS] 提取完成：共 {len(manifest)} 张插图，清单已写入 {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
