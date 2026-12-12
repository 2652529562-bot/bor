#!/usr/bin/env python3
"""从 result.json 生成原生可编辑 deck.pptx（需安装 python-pptx）。

特性：
- 支持指定模板 template.pptx（自动匹配 Title Slide / Two Content / Title and Content）；
- 严格过滤 DATE / FOOTER / SLIDE_NUMBER / HEADER 占位符，避免误写母版页脚；
- 双栏图文防重叠：若有右栏占位符则精准落位并移除空占位符；若仅单栏占位符则自动收窄左栏宽度；
- 自适应字号重排闭环：根据标题/正文框面积与字符等效宽度自动选择字号（标题 24→22→20pt，正文 16→15→14pt），严守 14pt 底线并在超载时输出拆页告警；
- 区分原生占位符与手动文本框的列表符号，避免出现“• •”双项目符号；
- Blank 等无标题占位符版式自动补建标题文本框，不丢标题；
- 支持按原始宽高比等比嵌入插图（image_path）、原生表格（table）与证据标签（evidence_ids）；
- 自动写入 speaker_notes 至 slide.notes_slide。

用法:
  python scripts/build_pptx.py --result /app/output/result.json -o /app/output/deck.pptx [--template /input/template.pptx]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


def equiv_len(text: str) -> float:
    return sum(1.0 if ord(c) > 127 else 0.55 for c in text)


def choose_title_pt(title: str, box_w_in: float, is_cover: bool) -> int:
    base = 28 if is_cover else 24
    # 估算单行可容纳等效字符数（72 pt = 1 inch，经验系数 1.05）
    for pt in ([28, 24, 22] if is_cover else [24, 22, 20]):
        chars_per_line = max(8.0, (box_w_in * 72.0) / (pt * 1.05))
        if equiv_len(title) <= chars_per_line * 2.0:
            return pt
    return 20 if not is_cover else 22


def choose_body_pt(kps: list[str], box_w_in: float, box_h_in: float) -> tuple[int, bool]:
    """返回 (推荐正文字号 pt, 是否存在溢出风险建议拆页)。"""
    for pt in (16, 15, 14):
        chars_per_line = max(8.0, (box_w_in * 72.0) / (pt * 1.08))
        line_h_in = (pt * 1.38) / 72.0
        total_lines = 0
        for kp in kps:
            total_lines += max(1, math.ceil(equiv_len(kp) / chars_per_line))
        est_h = total_lines * line_h_in + max(0, len(kps) - 1) * 0.08
        if est_h <= box_h_in * 0.92:
            return pt, False
    return 14, True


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


def get_content_placeholders(slide):
    from pptx.enum.shapes import PP_PLACEHOLDER

    excluded = {
        PP_PLACEHOLDER.TITLE,
        PP_PLACEHOLDER.CENTER_TITLE,
        PP_PLACEHOLDER.SUBTITLE,
        PP_PLACEHOLDER.DATE,
        PP_PLACEHOLDER.FOOTER,
        PP_PLACEHOLDER.SLIDE_NUMBER,
        PP_PLACEHOLDER.HEADER,
    }
    candidates = []
    for ph in slide.placeholders:
        ph_type = ph.placeholder_format.type
        if ph_type in excluded:
            continue
        if ph.has_text_frame or ph_type == PP_PLACEHOLDER.PICTURE:
            candidates.append(ph)
    candidates.sort(key=lambda p: (p.left, p.top))
    return candidates


def remove_shape(shape) -> None:
    el = shape._element
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def add_picture_aspect_fit(slide, img_path: Path, left_in: float, top_in: float, box_w_in: float, box_h_in: float):
    from pptx.util import Inches

    try:
        from PIL import Image

        with Image.open(img_path) as im:
            iw, ih = im.size
        if iw <= 0 or ih <= 0:
            raise ValueError("invalid image size")
        scale = min(box_w_in / iw, box_h_in / ih)
        w = iw * scale
        h = ih * scale
        x = left_in + (box_w_in - w) / 2.0
        y = top_in + (box_h_in - h) / 2.0
        slide.shapes.add_picture(str(img_path), Inches(x), Inches(y), width=Inches(w), height=Inches(h))
    except Exception as exc:
        print(f"[WARN] 无法按宽高比嵌入，降级为按宽度嵌入: {img_path}: {exc}")
        try:
            slide.shapes.add_picture(str(img_path), Inches(left_in), Inches(top_in), width=Inches(box_w_in))
        except Exception as exc2:
            print(f"[WARN] 无法嵌入图片，已跳过: {img_path}: {exc2}")


def add_native_table(slide, table_data: dict, left_in: float, top_in: float, width_in: float, height_in: float):
    from pptx.util import Inches, Pt

    headers = [str(h) for h in (table_data.get("headers") or [])]
    rows = [[str(c) for c in r] for r in (table_data.get("rows") or [])]
    if not headers and not rows:
        return
    ncols = len(headers) if headers else max(len(r) for r in rows)
    nrows = (1 if headers else 0) + len(rows)
    if ncols <= 0 or nrows <= 0:
        return

    tbl_shape = slide.shapes.add_table(
        nrows, ncols, Inches(left_in), Inches(top_in), Inches(width_in), Inches(min(height_in, 0.45 * nrows + 0.2))
    )
    tbl = tbl_shape.table
    row_offset = 0
    if headers:
        for c_idx, h in enumerate(headers[:ncols]):
            cell = tbl.cell(0, c_idx)
            cell.text = h
            for p in cell.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(12)
                    r.font.bold = True
        row_offset = 1
    for r_idx, row in enumerate(rows):
        for c_idx in range(min(ncols, len(row))):
            cell = tbl.cell(row_offset + r_idx, c_idx)
            cell.text = row[c_idx]
            for p in cell.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(11)


def main() -> int:
    ap = argparse.ArgumentParser(description="从 result.json 构建原生可编辑 deck.pptx")
    ap.add_argument("--result", required=True, help="result.json 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 deck.pptx 路径")
    ap.add_argument("--template", help="可选模板 PPTX 路径")
    args = ap.parse_args()

    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Inches, Pt
    except ImportError:
        print("[WARN] 当前环境未安装 python-pptx，无法生成 deck.pptx（请按 exception-handling.md 降级或安装 python-pptx）")
        return 2

    res_path = Path(args.result)
    if not res_path.exists():
        print(f"[FAIL] result.json 不存在: {res_path}")
        return 2
    try:
        data = json.loads(res_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        print(f"[FAIL] result.json 读取/解析失败: {res_path}: {exc}")
        return 2
    if not isinstance(data, dict):
        print(f"[FAIL] result.json 顶层必须是对象: {res_path}")
        return 1
    res_obj = data.get("result")
    slides_data = res_obj.get("slides") if isinstance(res_obj, dict) else None
    if not isinstance(slides_data, list) or not slides_data:
        print("[FAIL] result.json 中无 slides 数据")
        return 1

    # 模板加载（缺失/损坏均回退默认版式，不静默）
    prs = None
    if args.template:
        tpl = Path(args.template)
        if not tpl.exists():
            print(f"[WARN] 模板不存在，已回退默认版式（请核对路径）: {tpl}")
        else:
            try:
                prs = Presentation(str(tpl))
            except Exception as exc:
                print(f"[WARN] 模板解析失败，已回退默认版式: {exc}")
    if prs is None:
        prs = Presentation()

    slide_w_in = prs.slide_width / 914400.0
    slide_h_in = prs.slide_height / 914400.0
    overflow_warnings: list[str] = []
    built = 0

    for idx, s in enumerate(slides_data):
        if not isinstance(s, dict):
            print(f"[WARN] 跳过非对象 slide 项 [{idx}]: {s!r}")
            continue
        # 图嵌入：优先 figure_files[].path，兼容旧字段 image_path
        figs = [f for f in (s.get("figure_files") or []) if isinstance(f, dict) and f.get("path")]
        img_raw = figs[0].get("path") if figs else s.get("image_path")
        img_path = Path(img_raw) if isinstance(img_raw, str) and img_raw and Path(img_raw).exists() else None
        if s.get("figures_tables_refs") and img_path is None:
            print(f"[WARN] S{idx + 1} 声明图表 {s.get('figures_tables_refs')} 但未提供 figure_files，本页无图")
        table_data = s.get("table") if isinstance(s.get("table"), dict) else None
        has_right_visual = (img_path is not None) or (table_data is not None)

        if idx == 0 and s.get("role") == "title" and len(prs.slide_layouts) > 0:
            layout = prs.slide_layouts[0]
        else:
            layout = pick_layout(prs, s.get("layout_ref"), has_right_visual)

        if layout is None:
            print(f"[FAIL] 模板不含任何可用版式，无法添加第 {idx + 1} 页")
            return 1
        slide = prs.slides.add_slide(layout)

        # 1. 填充标题（自适应字号 + Blank 版式补建标题框）
        title_text = (s.get("title") or "").strip()
        if title_text:
            if slide.shapes.title and slide.shapes.title.has_text_frame:
                t_shape = slide.shapes.title
                t_pt = choose_title_pt(title_text, t_shape.width / 914400.0, idx == 0)
                tf = t_shape.text_frame
                tf.word_wrap = True
                tf.text = title_text
                for p in tf.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(t_pt)
            else:
                t_w = slide_w_in - 1.2
                t_pt = choose_title_pt(title_text, t_w, idx == 0)
                tb_t = slide.shapes.add_textbox(Inches(0.6), Inches(0.4), Inches(t_w), Inches(0.85))
                tf = tb_t.text_frame
                tf.word_wrap = True
                tf.text = title_text
                for p in tf.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(t_pt)
                        r.font.bold = True

        # 2. 解析内容占位符，区分封面副标题、左栏文本与右栏视觉区
        kps = [str(x).strip() for x in (s.get("key_points") or []) if str(x).strip()]
        content_phs = get_content_placeholders(slide)
        text_phs = [ph for ph in content_phs if ph.has_text_frame]

        body_ph = text_phs[0] if text_phs else None
        if body_ph is None and idx == 0 and s.get("role") == "title":
            from pptx.enum.shapes import PP_PLACEHOLDER
            for ph in slide.placeholders:
                if ph.placeholder_format.type == PP_PLACEHOLDER.SUBTITLE and ph.has_text_frame:
                    body_ph = ph
                    break
        right_ph = content_phs[1] if (has_right_visual and len(content_phs) >= 2) else None

        if right_ph is not None:
            right_left = right_ph.left / 914400.0
            right_top = right_ph.top / 914400.0
            right_w = max(2.0, right_ph.width / 914400.0)
            right_h = max(2.0, right_ph.height / 914400.0)
            remove_shape(right_ph)
        else:
            right_left = slide_w_in * 0.48
            right_top = 1.5
            right_w = max(2.0, slide_w_in - right_left - 0.6)
            right_h = max(2.0, slide_h_in - 2.15)

        # 3. 填充要点（自适应字号 16→15→14pt + 单栏模板自动收窄左栏防重叠）
        if body_ph is not None:
            if has_right_visual and right_ph is None:
                left_in = body_ph.left / 914400.0
                max_left_w = max(2.2, right_left - left_in - 0.25)
                if (body_ph.width / 914400.0) > max_left_w:
                    body_ph.width = Inches(max_left_w)

            body_pt, overflow = choose_body_pt(kps, body_ph.width / 914400.0, body_ph.height / 914400.0)
            if overflow:
                overflow_warnings.append(f"第 {idx + 1} 页要点文本较密，已自动降档至 {body_pt}pt（建议拆页或精简短语）")

            tf = body_ph.text_frame
            tf.word_wrap = True
            tf.clear()
            for i_kp, kp in enumerate(kps):
                p = tf.paragraphs[0] if i_kp == 0 else tf.add_paragraph()
                p.text = kp
                p.level = 0
                p.space_after = Pt(4 if overflow else 8)
                for r in p.runs:
                    r.font.size = Pt(body_pt)
        elif kps:
            box_w = max(2.2, right_left - 0.85) if has_right_visual else (slide_w_in - 1.2)
            box_h = slide_h_in - 2.25
            body_pt, overflow = choose_body_pt(kps, box_w, box_h)
            if overflow:
                overflow_warnings.append(f"第 {idx + 1} 页要点文本较密，已自动降档至 {body_pt}pt（建议拆页或精简短语）")

            top_in = 1.5
            if slide.shapes.title:
                top_in = max(top_in, (slide.shapes.title.top + slide.shapes.title.height) / 914400.0 + 0.25)
            tb = slide.shapes.add_textbox(Inches(0.6), Inches(top_in), Inches(box_w), Inches(max(1.5, slide_h_in - top_in - 0.75)))
            tf = tb.text_frame
            tf.word_wrap = True
            for i_kp, kp in enumerate(kps):
                p = tf.paragraphs[0] if i_kp == 0 else tf.add_paragraph()
                p.text = f"• {kp}"
                p.space_after = Pt(4 if overflow else 8)
                for r in p.runs:
                    r.font.size = Pt(body_pt)

        for extra_ph in content_phs[2:] if has_right_visual else content_phs[1:]:
            remove_shape(extra_ph)

        # 4. 嵌入插图或原生表格
        if img_path is not None:
            add_picture_aspect_fit(slide, img_path, right_left, right_top, right_w, right_h)
        elif table_data is not None:
            add_native_table(slide, table_data, right_left, right_top, right_w, right_h)

        # 5. 写入页脚证据锚点标签（如有 evidence_ids）
        ev_ids = [str(e).strip() for e in (s.get("evidence_ids") or []) if str(e).strip()]
        if ev_ids:
            ev_box = slide.shapes.add_textbox(Inches(0.6), Inches(slide_h_in - 0.5), Inches(slide_w_in - 1.2), Inches(0.32))
            etf = ev_box.text_frame
            etf.word_wrap = True
            etf.text = f"Evidence: {', '.join(f'[{e}]' for e in ev_ids)}"
            for p in etf.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(11)
                    r.font.color.rgb = RGBColor(110, 118, 129)

        # 6. 写入演讲备注
        notes = (s.get("speaker_notes") or "").strip()
        if notes:
            notes_slide = slide.notes_slide
            ntf = notes_slide.notes_text_frame
            ntf.word_wrap = True
            ntf.text = notes

        built += 1

    out_p = Path(args.output)
    try:
        out_p.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(out_p))
    except OSError as exc:
        print(f"[FAIL] 保存 deck.pptx 失败: {out_p}: {exc}")
        return 1
    print(f"[PASS] 已生成 deck.pptx（共 {built} 页）: {out_p}")
    for w in overflow_warnings:
        print(f"[WARN] {w}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[FAIL] 构建过程异常终止: {type(exc).__name__}: {exc}")
        sys.exit(1)