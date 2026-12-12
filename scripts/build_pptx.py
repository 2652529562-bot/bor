#!/usr/bin/env python3
"""从 result.json 生成原生可编辑 deck.pptx（需安装 python-pptx）。

特性：
- 支持指定模板 template.pptx（自动匹配 Title Slide / Two Content / Title and Content）；
- 自动开启 word_wrap，正文一级要点默认 16pt 且不低于 14pt；
- 支持按原始宽高比等比嵌入插图（若 slide 项提供 image_path）；
- 自动写入 speaker_notes 至 slide.notes_slide。

用法:
  python scripts/build_pptx.py --result /app/output/result.json -o /app/output/deck.pptx [--template /input/template.pptx]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def pick_layout(prs, preferred_name: str | None, has_image: bool):
    layouts = list(prs.slide_layouts)
    if preferred_name:
        for lyt in layouts:
            if lyt.name and lyt.name.lower() == preferred_name.strip().lower():
                return lyt
    if has_image:
        for lyt in layouts:
            if lyt.name and any(k in lyt.name.lower() for k in ("two content", "comparison", "content with caption")):
                return lyt
    for lyt in layouts:
        if lyt.name and "title and content" in lyt.name.lower():
            return lyt
    return layouts[min(1, len(layouts) - 1)] if layouts else None


def add_picture_aspect_fit(slide, img_path: Path, left_in: float, top_in: float, box_w_in: float, box_h_in: float):
    from pptx.util import Inches

    try:
        from PIL import Image
        with Image.open(img_path) as im:
            iw, ih = im.size
        if iw <= 0 or ih <= 0:
            return
        scale = min(box_w_in / iw, box_h_in / ih)
        w = iw * scale
        h = ih * scale
        x = left_in + (box_w_in - w) / 2.0
        y = top_in + (box_h_in - h) / 2.0
        slide.shapes.add_picture(str(img_path), Inches(x), Inches(y), width=Inches(w), height=Inches(h))
    except ImportError:
        slide.shapes.add_picture(str(img_path), Inches(left_in), Inches(top_in), width=Inches(box_w_in))


def main() -> int:
    ap = argparse.ArgumentParser(description="从 result.json 构建原生可编辑 deck.pptx")
    ap.add_argument("--result", required=True, help="result.json 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 deck.pptx 路径")
    ap.add_argument("--template", help="可选模板 PPTX 路径")
    args = ap.parse_args()

    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
    except ImportError:
        print("[WARN] 当前环境未安装 python-pptx，无法生成 deck.pptx（请按 exception-handling.md 降级或安装 python-pptx）")
        return 2

    res_path = Path(args.result)
    if not res_path.exists():
        print(f"[FAIL] result.json 不存在: {res_path}")
        return 2

    data = json.loads(res_path.read_text(encoding="utf-8"))
    slides_data = ((data.get("result") or {}).get("slides")) or []
    if not slides_data:
        print("[FAIL] result.json 中无 slides 数据")
        return 1

    prs = Presentation(args.template) if (args.template and Path(args.template).exists()) else Presentation()
    slide_w_in = prs.slide_width / 914400.0
    slide_h_in = prs.slide_height / 914400.0

    for idx, s in enumerate(slides_data):
        img_raw = s.get("image_path")
        img_path = Path(img_raw) if img_raw and Path(img_raw).exists() else None

        if idx == 0 and s.get("role") == "title" and len(prs.slide_layouts) > 0:
            layout = prs.slide_layouts[0]
        else:
            layout = pick_layout(prs, s.get("layout_ref"), img_path is not None)

        slide = prs.slides.add_slide(layout)

        title_text = (s.get("title") or "").strip()
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            tf = slide.shapes.title.text_frame
            tf.word_wrap = True
            tf.text = title_text
            for p in tf.paragraphs:
                for r in p.runs:
                    if r.font.size is None or r.font.size.pt < 20:
                        r.font.size = Pt(24 if idx > 0 else 28)

        kps = [str(x).strip() for x in (s.get("key_points") or []) if str(x).strip()]
        body_ph = None
        for ph in slide.placeholders:
            if ph.placeholder_format.idx != 0 and ph.has_text_frame:
                body_ph = ph
                break

        if body_ph is not None:
            tf = body_ph.text_frame
            tf.word_wrap = True
            tf.clear()
            for i_kp, kp in enumerate(kps):
                p = tf.paragraphs[0] if i_kp == 0 else tf.add_paragraph()
                p.text = f"• {kp}"
                p.level = 0
                for r in p.runs:
                    r.font.size = Pt(16)
        else:
            box_w = (slide_w_in * 0.42 - 0.7) if img_path else (slide_w_in - 1.2)
            tb = slide.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(box_w), Inches(slide_h_in - 2.1))
            tf = tb.text_frame
            tf.word_wrap = True
            for i_kp, kp in enumerate(kps):
                p = tf.paragraphs[0] if i_kp == 0 else tf.add_paragraph()
                p.text = f"• {kp}"
                for r in p.runs:
                    r.font.size = Pt(16)

        if img_path is not None:
            right_left = slide_w_in * 0.48
            right_w = max(2.0, slide_w_in - right_left - 0.6)
            right_h = max(2.0, slide_h_in - 2.15)
            add_picture_aspect_fit(slide, img_path, right_left, 1.5, right_w, right_h)

        notes = (s.get("speaker_notes") or "").strip()
        if notes:
            notes_slide = slide.notes_slide
            ntf = notes_slide.notes_text_frame
            ntf.word_wrap = True
            ntf.text = notes

    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_p))
    print(f"[PASS] 已生成 deck.pptx（共 {len(slides_data)} 页）: {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
