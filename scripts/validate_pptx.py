#!/usr/bin/env python3
"""deck.pptx 实体文件结构、同步性与防溢出风险校验器。

支持 python-pptx（完整读取文本框、字体大小、备注栏与几何边界）及纯标准库 zipfile+xml 降级检查。

用法:
  python scripts/validate_pptx.py /app/output/deck.pptx --result /app/output/result.json [--case /input/case.json]

退出码: 0=通过（含警告）; 1=存在错误; 2=用法/文件读取错误。
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path


def load_json(path: str | None) -> dict | None:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        print(f"[FAIL] 文件不存在: {path}")
        sys.exit(2)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[FAIL] JSON 解析失败: {path}: {exc}")
        sys.exit(2)


def inspect_pptx_slides(pptx_path: Path) -> list[dict]:
    """返回每页幻灯片的提取元数据。"""
    try:
        from pptx import Presentation

        prs = Presentation(str(pptx_path))
        slides_info = []
        for idx, slide in enumerate(prs.slides, start=1):
            texts = []
            min_font_pt = None
            has_picture = False
            has_table = False
            for shape in slide.shapes:
                if shape.shape_type == 13:  # PICTURE
                    has_picture = True
                if shape.has_table:
                    has_table = True
                if shape.has_text_frame:
                    t = shape.text_frame.text.strip()
                    if t:
                        texts.append(t)
                    for para in shape.text_frame.paragraphs:
                        for run in para.runs:
                            if run.font.size is not None:
                                pt = round(run.font.size.pt, 1)
                                if min_font_pt is None or pt < min_font_pt:
                                    min_font_pt = pt
            notes_text = ""
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()
            slides_info.append({
                "index": idx,
                "full_text": "\n".join(texts),
                "char_count": sum(len(x) for x in texts),
                "min_font_pt": min_font_pt,
                "has_picture": has_picture,
                "has_table": has_table,
                "has_notes": bool(notes_text),
            })
        return slides_info
    except Exception as exc:
        # 标准库 XML 降级解析：python-pptx 未安装，或其解析失败（文件损坏/版本不兼容）时均降级
        if not isinstance(exc, ImportError):
            print(f"[WARN] python-pptx 解析失败（{exc}），回退标准库 XML 解析")
        ns = {
            "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
            "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        }
        slides_info = []
        with zipfile.ZipFile(pptx_path, "r") as zf:
            names = zf.namelist()
            slide_files = sorted(
                [n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml")],
                key=lambda s: int("".join(filter(str.isdigit, Path(s).stem)) or "0"),
            )
            for idx, sf in enumerate(slide_files, start=1):
                root = ET.fromstring(zf.read(sf))
                texts = [el.text for el in root.findall(".//a:t", ns) if el.text and el.text.strip()]
                has_pic = len(root.findall(".//p:pic", ns)) > 0
                has_tbl = len(root.findall(".//a:tbl", ns)) > 0
                note_file = f"ppt/notesSlides/notesSlide{idx}.xml"
                has_notes = False
                if note_file in names:
                    nroot = ET.fromstring(zf.read(note_file))
                    ntexts = [el.text for el in nroot.findall(".//a:t", ns) if el.text and el.text.strip()]
                    has_notes = len(ntexts) > 0
                joined = "\n".join(texts)
                slides_info.append({
                    "index": idx,
                    "full_text": joined,
                    "char_count": len(joined),
                    "min_font_pt": None,
                    "has_picture": has_pic,
                    "has_table": has_tbl,
                    "has_notes": has_notes,
                })
        return slides_info


def main() -> int:
    ap = argparse.ArgumentParser(description="校验 deck.pptx 实体文件完整性、同步性与排版风险")
    ap.add_argument("pptx", help="deck.pptx 路径")
    ap.add_argument("--result", help="result.json 路径（可选）")
    ap.add_argument("--case", help="case.json 路径（可选）")
    args = ap.parse_args()

    pptx_path = Path(args.pptx)
    if not pptx_path.exists():
        print(f"[FAIL] PPTX 文件不存在: {pptx_path}")
        return 2
    if pptx_path.stat().st_size == 0:
        print(f"[FAIL] PPTX 文件为空 (0 bytes): {pptx_path}")
        return 1

    result = load_json(args.result)
    case = load_json(args.case)

    errors: list[str] = []
    warnings: list[str] = []

    try:
        slides_info = inspect_pptx_slides(pptx_path)
    except Exception as exc:
        print(f"[FAIL] 读取 PPTX 结构失败（文件可能损坏）: {exc}")
        return 1

    if not slides_info:
        errors.append("deck.pptx 不包含任何幻灯片")

    # 1. 页数上限检查
    max_slides = None
    if isinstance(case, dict) and isinstance(case.get("max_slides"), int):
        max_slides = case["max_slides"]
    elif isinstance(result, dict) and isinstance(result.get("result"), dict):
        ms = result["result"].get("max_slides")
        if isinstance(ms, int):
            max_slides = ms
    if max_slides is not None and len(slides_info) > max_slides:
        errors.append(f"deck.pptx 实际页数 ({len(slides_info)}) 超出 max_slides={max_slides}")

    # 2. 与 result.json 页数同步检查
    if isinstance(result, dict) and isinstance(result.get("result"), dict):
        json_slides = result["result"].get("slides")
        if isinstance(json_slides, list) and len(json_slides) != len(slides_info):
            errors.append(
                f"deck.pptx 实际页数 ({len(slides_info)}) 与 result.json.slides ({len(json_slides)}) 不一致"
            )

    # 3. 单页内容密度、备注与最小字号风险巡检
    for s in slides_info:
        idx = s["index"]
        if s["char_count"] == 0 and not s["has_picture"] and not s["has_table"]:
            errors.append(f"第 {idx} 页为空白页（无文本、图片或表格）")
        if s["char_count"] > 420:
            warnings.append(f"第 {idx} 页字符数高达 {s['char_count']}，存在文本密集/溢出风险")
        if s["min_font_pt"] is not None:
            if s["min_font_pt"] < 11.0:
                warnings.append(
                    f"第 {idx} 页检测到过小字号 ({s['min_font_pt']} pt < 11pt 表格/图注底线)，存在可读性与溢出风险"
                )
            elif s["min_font_pt"] < 14.0:
                warnings.append(
                    f"第 {idx} 页存在低于 14pt 的字号 ({s['min_font_pt']} pt)，请核对是否为标题/页脚/图注或正文被压缩"
                )
        if not s["has_notes"]:
            warnings.append(f"第 {idx} 页未检测到演讲备注 (notes_slide)")

    for e in errors:
        print(f"[FAIL] {e}")
    for w in warnings:
        print(f"[WARN] {w}")

    if errors:
        print(f"\n校验失败: {len(errors)} 个错误, {len(warnings)} 个警告")
        return 1
    print(f"[PASS] deck.pptx 校验通过：共 {len(slides_info)} 页（{len(warnings)} 个警告）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
