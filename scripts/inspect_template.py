#!/usr/bin/env python3
"""模板 PPTX 母版、布局与占位符测绘工具。

支持 python-pptx（完整属性提取）及纯标准库 zipfile+xml 降级解析，确保在任何 Python 3.9+ 环境均可运行。

用法:
  python scripts/inspect_template.py /input/template.pptx [-o /app/work/template_map.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

EMU_PER_INCH = 914400.0


def emu_to_in(val: int | None) -> float | None:
    if val is None:
        return None
    return round(val / EMU_PER_INCH, 3)


def inspect_with_pptx(pptx_path: Path) -> dict:
    from pptx import Presentation

    prs = Presentation(str(pptx_path))
    data = {
        "parser": "python-pptx",
        "file": str(pptx_path),
        "slide_width_in": emu_to_in(prs.slide_width),
        "slide_height_in": emu_to_in(prs.slide_height),
        "existing_slides_count": len(prs.slides),
        "existing_slides": [],
        "masters": [],
    }

    for idx, slide in enumerate(prs.slides, start=1):
        title_text = ""
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            title_text = slide.shapes.title.text.strip()
        data["existing_slides"].append({
            "index": idx,
            "layout_name": slide.slide_layout.name if slide.slide_layout else None,
            "title": title_text,
            "shapes_count": len(slide.shapes),
        })

    for m_idx, master in enumerate(prs.slide_masters):
        layouts_info = []
        for l_idx, layout in enumerate(master.slide_layouts):
            phs = []
            for ph in layout.placeholders:
                ph_fmt = ph.placeholder_format
                phs.append({
                    "idx": ph_fmt.idx,
                    "type": str(ph_fmt.type),
                    "name": ph.name,
                    "left_in": emu_to_in(ph.left),
                    "top_in": emu_to_in(ph.top),
                    "width_in": emu_to_in(ph.width),
                    "height_in": emu_to_in(ph.height),
                })
            layouts_info.append({
                "layout_index": l_idx,
                "name": layout.name,
                "placeholders": phs,
            })
        data["masters"].append({
            "master_index": m_idx,
            "layouts": layouts_info,
        })
    return data


def inspect_with_stdlib(pptx_path: Path) -> dict:
    ns = {
        "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
        "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    }
    data = {
        "parser": "stdlib-xml",
        "file": str(pptx_path),
        "slide_width_in": None,
        "slide_height_in": None,
        "existing_slides_count": 0,
        "layouts": [],
    }
    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = zf.namelist()
        if "ppt/presentation.xml" in names:
            root = ET.fromstring(zf.read("ppt/presentation.xml"))
            sld_sz = root.find("p:sldSz", ns)
            if sld_sz is not None:
                cx = sld_sz.attrib.get("cx")
                cy = sld_sz.attrib.get("cy")
                data["slide_width_in"] = emu_to_in(int(cx)) if cx else None
                data["slide_height_in"] = emu_to_in(int(cy)) if cy else None
            sld_ids = root.findall("p:sldIdLst/p:sldId", ns)
            data["existing_slides_count"] = len(sld_ids)

        layout_files = sorted(
            [n for n in names if n.startswith("ppt/slideLayouts/slideLayout") and n.endswith(".xml")]
        )
        for lf in layout_files:
            lroot = ET.fromstring(zf.read(lf))
            c_sld = lroot.find("p:cSld", ns)
            lname = c_sld.attrib.get("name", Path(lf).stem) if c_sld is not None else Path(lf).stem
            phs = []
            for sp in lroot.findall(".//p:sp", ns):
                nv = sp.find("p:nvSpPr", ns)
                ph_el = nv.find("p:nvPr/p:ph", ns) if nv is not None else None
                if ph_el is None:
                    continue
                c_nv = nv.find("p:cNvPr", ns)
                sp_name = c_nv.attrib.get("name", "") if c_nv is not None else ""
                phs.append({
                    "idx": int(ph_el.attrib["idx"]) if "idx" in ph_el.attrib else 0,
                    "type": ph_el.attrib.get("type", "body"),
                    "name": sp_name,
                })
            data["layouts"].append({"file": lf, "name": lname, "placeholders": phs})
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description="提取模板 PPTX 布局与占位符结构")
    ap.add_argument("template", help="模板或起始 PPTX 路径")
    ap.add_argument("-o", "--output", help="输出 JSON 路径（不传则打印到标准输出）")
    args = ap.parse_args()

    p = Path(args.template)
    if not p.exists():
        print(f"[FAIL] 模板文件不存在: {p}", file=sys.stderr)
        return 2

    try:
        info = inspect_with_pptx(p)
    except Exception as exc:
        if not isinstance(exc, ImportError):
            print(f"[WARN] python-pptx 解析失败（{exc}），回退标准库解析", file=sys.stderr)
        try:
            info = inspect_with_stdlib(p)
        except Exception as exc2:
            print(f"[FAIL] 标准库解析模板也失败: {exc2}", file=sys.stderr)
            return 1

    rendered = json.dumps(info, ensure_ascii=False, indent=2)
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(rendered + "\n", encoding="utf-8")
        print(f"[PASS] 模板测绘完成 ({info['parser']}): {out_p}")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main())
