#!/usr/bin/env python3
"""源码保留式数据图表 SVG 安全编辑工具（优先 lxml 保留命名空间与 data-source 溯源属性）。

支持：
  --replace-text 旧文本=新文本       精确替换轴标签/图例/标题/数值标注等 <text>
  --title 新标题                     更新顶部主标题
  --recolor-series 前缀=#hex         按 data-source 前缀（如 data.csv.col2）重着色系列图元
  --recolor-hex 旧色=新色            替换指定 #hex 颜色（同时更新系列与对应图例色块）
  --remove-id ID                     安全移除指定 id 元素
  --report PATH                      输出源码保留对比报告（retained / changed / removed）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    from lxml import etree as ET  # type: ignore
    HAS_LXML = True
except ImportError:
    import xml.etree.ElementTree as ET  # type: ignore
    HAS_LXML = False

SVG_NS = "http://www.w3.org/2000/svg"
if not HAS_LXML:
    ET.register_namespace("", SVG_NS)

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_str(s: str) -> str:
    return _CTRL_RE.sub("", str(s)).replace("\\n", "\n")


def parse_kv(items: list[str]) -> dict[str, str]:
    out = {}
    for item in items or []:
        if "=" not in item:
            raise ValueError(f"参数格式应为 KEY=VALUE，实际为: {item}")
        k, v = item.split("=", 1)
        out[k.strip()] = clean_str(v.strip())
    return out


def local_tag(el) -> str:
    tag = getattr(el, "tag", "")
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def set_text_element(el, new_text: str) -> None:
    lines = clean_str(new_text).split("\n")
    tspans = [c for c in el if local_tag(c) == "tspan"]
    if len(lines) <= 1:
        txt = lines[0] if lines else ""
        if tspans:
            tspans[0].text = txt
            for extra in tspans[1:]:
                el.remove(extra)
        else:
            el.text = txt
        return
    ns = f"{{{SVG_NS}}}" if "}" in str(el.tag) else ""
    x_attr = el.attrib.get("x") or (tspans[0].attrib.get("x") if tspans else "0")
    for extra in tspans:
        el.remove(extra)
    el.text = None
    for idx, ln in enumerate(lines):
        ts = ET.SubElement(el, f"{ns}tspan")
        ts.set("x", x_attr)
        ts.set("dy", "0" if idx == 0 else "14")
        ts.text = ln


def _replace_style_prop(style_str: str, prop: str, new_val: str) -> tuple[str, bool]:
    pat = re.compile(rf"(^|;\s*){re.escape(prop)}\s*:\s*([^;]+)", re.IGNORECASE)
    if pat.search(style_str):
        return pat.sub(rf"\1{prop}: {new_val}", style_str, count=1), True
    return style_str, False


def _recolor_element(el, new_color: str) -> bool:
    changed = False
    for attr in ("fill", "stroke"):
        cur = el.attrib.get(attr, "")
        if cur and cur.lower() != "none":
            el.set(attr, new_color)
            changed = True
    st = el.attrib.get("style", "")
    if st:
        for prop in ("fill", "stroke"):
            if re.search(rf"{prop}\s*:\s*(?!none)[^;]+", st, re.IGNORECASE):
                st, ok = _replace_style_prop(st, prop, new_color)
                if ok:
                    changed = True
        el.set("style", st)
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description="源码保留式数据图表 SVG 编辑工具")
    ap.add_argument("svg", help="输入 SVG 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 SVG 路径")
    ap.add_argument("--replace-text", action="append", default=[], help="替换文本: 旧文本=新文本")
    ap.add_argument("--title", help="更新顶部主标题")
    ap.add_argument("--recolor-series", action="append", default=[], help="按 data-source 前缀重着色: 前缀=#hex")
    ap.add_argument("--recolor-hex", action="append", default=[], help="按颜色替换（含图例色块）: 旧#hex=新#hex")
    ap.add_argument("--remove-id", action="append", default=[], help="移除指定 id 元素")
    ap.add_argument("--report", help="输出保留与变更审计 JSON 路径")
    args = ap.parse_args()

    in_path = Path(args.svg)
    if not in_path.exists():
        print(f"[FAIL] SVG 不存在: {in_path}")
        return 2

    try:
        replaces = parse_kv(args.replace_text)
        recolor_src = parse_kv(args.recolor_series)
        recolor_hex = {k.lower(): v for k, v in parse_kv(args.recolor_hex).items()}
    except ValueError as e:
        print(f"[FAIL] {e}")
        return 2
    remove_ids = {s.strip() for s in (args.remove_id or []) if s.strip()}

    if HAS_LXML:
        parser = ET.XMLParser(remove_comments=False, resolve_entities=False)
        tree = ET.parse(str(in_path), parser)
    else:
        tree = ET.parse(in_path)
    root = tree.getroot()

    before_ids = {el.attrib.get("id") for el in root.iter() if el.attrib.get("id")}
    before_ds = {el.attrib.get("data-source") for el in root.iter() if el.attrib.get("data-source")}
    changes: list[str] = []

    if remove_ids:
        for parent in list(root.iter()):
            for child in list(parent):
                if child.attrib.get("id", "") in remove_ids:
                    changes.append(f"remove id={child.attrib.get('id')}")
                    parent.remove(child)

    for el in root.iter():
        tag = local_tag(el)
        if replaces and tag == "text":
            cur_txt = "".join(el.itertext()).strip()
            if cur_txt in replaces:
                set_text_element(el, replaces[cur_txt])
                changes.append(f"replace '{cur_txt}' -> '{replaces[cur_txt]}'")

        ds = el.attrib.get("data-source", "")
        if recolor_src and ds:
            for prefix, new_c in recolor_src.items():
                if ds.startswith(prefix):
                    for sub in el.iter():
                        if local_tag(sub) in ("path", "rect", "circle", "polygon", "line"):
                            if _recolor_element(sub, new_c):
                                changes.append(f"recolor data-source={ds} -> {new_c}")

        if recolor_hex and tag in ("path", "rect", "circle", "polygon", "line"):
            for attr in ("fill", "stroke"):
                val = el.attrib.get(attr, "").lower()
                if val in recolor_hex:
                    el.set(attr, recolor_hex[val])
                    changes.append(f"recolor {attr}:{val} -> {recolor_hex[val]}")
            st = el.attrib.get("style", "")
            if st:
                for old_c, new_c in recolor_hex.items():
                    if old_c in st.lower():
                        st2 = re.sub(re.escape(old_c), new_c, st, flags=re.IGNORECASE)
                        if st2 != st:
                            el.set("style", st2)
                            st = st2
                            changes.append(f"recolor style:{old_c} -> {new_c}")

    if args.title:
        clean_t = clean_str(args.title)
        # 优先匹配 id="text_*" 中字号最大或位于顶部的标题，或首个居中 <text>
        candidates = [el for el in root.iter() if local_tag(el) == "text" and "".join(el.itertext()).strip()]
        if candidates:
            target_el = next(
                (el for el in candidates if "font-weight: 700" in el.attrib.get("style", "") or el.attrib.get("font-weight") == "bold" or el.attrib.get("text-anchor") == "middle"),
                candidates[0],
            )
            old_t = "".join(target_el.itertext()).strip()
            set_text_element(target_el, clean_t)
            changes.append(f"title '{old_t}' -> '{clean_t}'")

    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if HAS_LXML:
        tree.write(str(out_p), encoding="utf-8", xml_declaration=False)
    else:
        tree.write(out_p, encoding="utf-8", xml_declaration=False)

    after_ids = {el.attrib.get("id") for el in root.iter() if el.attrib.get("id")}
    after_ds = {el.attrib.get("data-source") for el in root.iter() if el.attrib.get("data-source")}
    if args.report:
        rep = {
            "source_svg": str(in_path),
            "output_svg": str(out_p),
            "engine": "lxml" if HAS_LXML else "stdlib",
            "retained_id_count": len(before_ids & after_ids),
            "removed_ids": sorted(before_ids - after_ids),
            "retained_data_source_count": len(before_ds & after_ds),
            "changes": changes,
        }
        Path(args.report).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")

    requested = len(replaces) + len(recolor_src) + len(recolor_hex) + len(remove_ids) + (1 if args.title else 0)
    if requested > 0 and not changes:
        print(f"[WARN] 未匹配到任何目标元素（请求 {requested} 项，实际变更 0 项）: {out_p}")
        return 1

    print(f"[PASS] 源码保留式编辑完成（共 {len(changes)} 项变更，保留 data-source {len(before_ds & after_ds)} 处）: {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
