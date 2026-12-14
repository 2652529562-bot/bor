#!/usr/bin/env python3
"""源码保留式 SVG 安全编辑工具（优先 lxml 保留命名空间与注释，自动降级标准库）。

支持：
  --rename-node ID=新标签          修改节点主标签（支持 \\n 换行生成 <tspan>，不误改 PTM 徽章）
  --replace-text 旧文本=新文本     通用文本替换（适配外部 SVG）
  --recolor-node ID=#hex           修改节点边框色
  --fill-node ID=#hex              修改节点填充色
  --relabel-edge REL_ID=新标注     修改边标注
  --set-edge-style REL_ID=类型     修改边语义样式（activation|inhibition|binding|causal|parallel|none）
  --remove-id ID                   安全移除指定 id 元素
  --title 新标题                   更新顶部标题 <text>
"""
from __future__ import annotations

import argparse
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

EDGE_STYLE_PRESETS = {
    "activation": ("#1e293b", "url(#arrow)", None),
    "inhibition": ("#b91c1c", "url(#bar)", None),
    "binding": ("#1e293b", None, "3,3"),
    "causal": ("#1e293b", "url(#open)", None),
    "upstream_downstream": ("#1e293b", "url(#open)", None),
    "temporal": ("#1e293b", "url(#open)", None),
    "parallel": ("#1e293b", None, "1.5,4"),
    "none": ("#1e293b", None, None),
}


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



_NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_TRANS_RE = re.compile(r"translate\(\s*([-+]?[\d.]+)(?:[\s,]+([-+]?[\d.]+))?\s*\)")


def set_svg_paint(el, prop: str, val: str) -> None:
    """Update SVG paint property on both attribute and inline CSS style if present."""
    style = el.attrib.get("style", "")
    if style and re.search(rf"(^|;)\s*{re.escape(prop)}\s*:", style):
        new_style = re.sub(
            rf"((?:^|;)\s*{re.escape(prop)}\s*:\s*)[^;]+",
            rf"\g<1>{val}",
            style,
        )
        el.set("style", new_style)
        if prop in el.attrib:
            el.set(prop, val)
    else:
        el.set(prop, val)


def _parse_float(v: str | None, default: float = 0.0) -> float:
    if not v:
        return default
    m = _NUM_RE.search(str(v))
    return float(m.group(0)) if m else default


def _translate_offset(el, parent_map: dict) -> tuple[float, float]:
    dx, dy = 0.0, 0.0
    cur = el
    while cur is not None:
        tr = cur.attrib.get("transform", "")
        for m in _TRANS_RE.finditer(tr):
            dx += float(m.group(1))
            dy += float(m.group(2) or 0.0)
        cur = parent_map.get(cur)
    return dx, dy


def _shape_bbox(el, parent_map: dict) -> tuple[float, float, float, float] | None:
    tag = local_tag(el)
    dx, dy = _translate_offset(el, parent_map)
    if tag == "rect":
        x = _parse_float(el.attrib.get("x")) + dx
        y = _parse_float(el.attrib.get("y")) + dy
        w = _parse_float(el.attrib.get("width"))
        h = _parse_float(el.attrib.get("height"))
        if w > 0 and h > 0:
            return x, y, x + w, y + h
    elif tag == "circle":
        cx = _parse_float(el.attrib.get("cx")) + dx
        cy = _parse_float(el.attrib.get("cy")) + dy
        r = _parse_float(el.attrib.get("r"))
        if r > 0:
            return cx - r, cy - r, cx + r, cy + r
    elif tag == "ellipse":
        cx = _parse_float(el.attrib.get("cx")) + dx
        cy = _parse_float(el.attrib.get("cy")) + dy
        rx = _parse_float(el.attrib.get("rx"))
        ry = _parse_float(el.attrib.get("ry"))
        if rx > 0 and ry > 0:
            return cx - rx, cy - ry, cx + rx, cy + ry
    elif tag in ("polygon", "polyline"):
        nums = [float(n) for n in _NUM_RE.findall(el.attrib.get("points", ""))]
        if len(nums) >= 4:
            xs = [nums[i] + dx for i in range(0, len(nums) - 1, 2)]
            ys = [nums[i + 1] + dy for i in range(0, len(nums) - 1, 2)]
            return min(xs), min(ys), max(xs), max(ys)
    elif tag == "path":
        nums = [float(n) for n in _NUM_RE.findall(el.attrib.get("d", ""))]
        if len(nums) >= 4:
            xs = [nums[i] + dx for i in range(0, len(nums) - 1, 2)]
            ys = [nums[i + 1] + dy for i in range(0, len(nums) - 1, 2)]
            if max(xs) > min(xs) and max(ys) > min(ys):
                return min(xs), min(ys), max(xs), max(ys)
    return None


def _text_center(el, parent_map: dict) -> tuple[float, float]:
    dx, dy = _translate_offset(el, parent_map)
    x = _parse_float(el.attrib.get("x")) + dx
    y = _parse_float(el.attrib.get("y")) + dy
    if x == dx and y == dy:
        ts = next((c for c in el if local_tag(c) == "tspan"), None)
        if ts is not None:
            x = _parse_float(ts.attrib.get("x")) + dx
            y = _parse_float(ts.attrib.get("y")) + dy
    return x, y


def _find_matching_text_el(root, query: str):
    q = query.strip().lower()
    exact, substr = [], []
    for el in root.iter():
        if local_tag(el) == "text":
            txt = "".join(el.itertext()).strip().lower()
            if txt == q:
                exact.append(el)
            elif q and q in txt:
                substr.append(el)
    if exact:
        return exact[0]
    if len(substr) == 1:
        return substr[0]
    return substr[0] if substr else None


def _find_enclosing_shape(root, text_el, parent_map: dict):
    tx, ty = _text_center(text_el, parent_map)
    # 1. Check same parent <g> first
    parent = parent_map.get(text_el)
    if parent is not None and local_tag(parent) == "g":
        for ch in parent.iter():
            if local_tag(ch) in ("rect", "circle", "ellipse", "polygon", "path"):
                bb = _shape_bbox(ch, parent_map)
                if bb and (bb[2] - bb[0]) < 1200 and (bb[3] - bb[1]) < 900:
                    return ch
    # 2. Spatial search across all shapes: smallest enclosing bbox, else nearest center
    enclosing = []
    nearest = []
    for el in root.iter():
        if local_tag(el) in ("rect", "circle", "ellipse", "polygon", "path"):
            bb = _shape_bbox(el, parent_map)
            if not bb:
                continue
            w, h = bb[2] - bb[0], bb[3] - bb[1]
            if w <= 2 or h <= 2 or (w > 1200 and h > 900):
                continue
            area = w * h
            if bb[0] - 8 <= tx <= bb[2] + 8 and bb[1] - 12 <= ty <= bb[3] + 12:
                enclosing.append((area, el))
            else:
                cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
                dist = (cx - tx) ** 2 + (cy - ty) ** 2
                nearest.append((dist, el))
    if enclosing:
        enclosing.sort(key=lambda x: x[0])
        return enclosing[0][1]
    if nearest:
        nearest.sort(key=lambda x: x[0])
        if nearest[0][0] <= 180 ** 2:
            return nearest[0][1]
    return None

def local_tag(el) -> str:
    tag = getattr(el, "tag", "")
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def set_text_element(el, new_text: str) -> None:
    lines = [ln for ln in clean_str(new_text).split("\n")]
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

    # 多行文本：生成或复用 <tspan>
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


def ensure_marker_defs(root, needed: set[str]) -> None:
    if not needed:
        return
    ns = f"{{{SVG_NS}}}" if "}" in str(root.tag) else ""
    defs = next((c for c in root if local_tag(c) == "defs"), None)
    if defs is None:
        defs = ET.Element(f"{ns}defs")
        root.insert(0, defs)
    existing_ids = {el.attrib.get("id") for el in defs.iter() if el.attrib.get("id")}
    if "arrow" in needed and "arrow" not in existing_ids:
        m = ET.SubElement(defs, f"{ns}marker", id="arrow", markerWidth="10", markerHeight="10", refX="8", refY="3", orient="auto", markerUnits="strokeWidth")
        ET.SubElement(m, f"{ns}path", d="M0,0 L8,3 L0,6 z", fill="#1e293b")
    if "open" in needed and "open" not in existing_ids:
        m = ET.SubElement(defs, f"{ns}marker", id="open", markerWidth="10", markerHeight="10", refX="8", refY="3", orient="auto", markerUnits="strokeWidth")
        ET.SubElement(m, f"{ns}path", d="M0,0 L8,3 L0,6 z", fill="#ffffff", stroke="#1e293b")
    if "bar" in needed and "bar" not in existing_ids:
        m = ET.SubElement(defs, f"{ns}marker", id="bar", markerWidth="12", markerHeight="12", refX="7", refY="6", orient="auto", markerUnits="strokeWidth")
        p = ET.SubElement(m, f"{ns}path", d="M7,1 L7,11", stroke="#b91c1c", fill="none")
        p.set("stroke-width", "2.4")


def main() -> int:
    ap = argparse.ArgumentParser(description="源码保留式 SVG 安全编辑工具")
    ap.add_argument("svg", help="输入 SVG 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 SVG 路径")
    ap.add_argument("--rename-node", action="append", default=[], help="按 entity_id 修改节点文字: entity_id=新标签")
    ap.add_argument("--replace-text", action="append", default=[], help="通用文本替换（适配外部 SVG）: 旧文本=新文本")
    ap.add_argument("--recolor-node", action="append", default=[], help="修改节点边框色: entity_id=#hex")
    ap.add_argument("--fill-node", action="append", default=[], help="修改节点填充色: entity_id=#hex")
    ap.add_argument("--relabel-edge", action="append", default=[], help="修改边标注: rel_id=新标注")
    ap.add_argument("--set-edge-style", action="append", default=[], help="修改边语义类型: rel_id=activation|inhibition|binding|causal|parallel|none")
    ap.add_argument("--remove-id", action="append", default=[], help="安全移除指定 id 元素")
    ap.add_argument("--title", help="更新图标题（若原图含顶部标题 <text>）")
    args = ap.parse_args()

    in_path = Path(args.svg)
    if not in_path.exists():
        print(f"[FAIL] SVG 不存在: {in_path}")
        return 2

    try:
        renames = parse_kv(args.rename_node)
        replaces = parse_kv(args.replace_text)
        recolors = parse_kv(args.recolor_node)
        fills = parse_kv(args.fill_node)
        relabels = parse_kv(args.relabel_edge)
        edge_styles = parse_kv(args.set_edge_style)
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
    changes: list[str] = []

    if remove_ids:
        for parent in list(root.iter()):
            for child in list(parent):
                cid = child.attrib.get("id", "")
                if cid in remove_ids or (cid.startswith("node-") and cid[5:] in remove_ids) or (cid.startswith("edge-") and cid[5:] in remove_ids):
                    parent.remove(child)
                    changes.append(f"remove {cid}")

    matched_renames, matched_recolors, matched_fills = set(), set(), set()
    for el in root.iter():
        eid = el.attrib.get("id", "")
        if eid.startswith("node-") or eid in renames or eid in recolors or eid in fills:
            node_key = eid[len("node-"):] if eid.startswith("node-") else eid
            if node_key in renames:
                label_el = next(
                    (child for child in el.iter() if local_tag(child) == "text" and child.attrib.get("id") == f"label-{node_key}"),
                    None,
                )
                if label_el is None:
                    label_el = next((child for child in el.iter() if local_tag(child) == "text"), None)
                if label_el is not None:
                    set_text_element(label_el, renames[node_key])
                    matched_renames.add(node_key)
                    changes.append(f"rename {node_key} -> {renames[node_key]}")
            if node_key in recolors:
                for child in el.iter():
                    if local_tag(child) in ("rect", "circle", "ellipse", "polygon", "path"):
                        set_svg_paint(child, "stroke", recolors[node_key])
                        matched_recolors.add(node_key)
                        changes.append(f"recolor {node_key} -> {recolors[node_key]}")
                        break
            if node_key in fills:
                for child in el.iter():
                    if local_tag(child) in ("rect", "circle", "ellipse", "polygon", "path"):
                        set_svg_paint(child, "fill", fills[node_key])
                        matched_fills.add(node_key)
                        changes.append(f"fill {node_key} -> {fills[node_key]}")
                        break

    # Spatial-semantic fallback for external SVGs without node-<id>
    unmatched_keys = (
        set(renames.keys()) - matched_renames
        | set(recolors.keys()) - matched_recolors
        | set(fills.keys()) - matched_fills
    )
    if unmatched_keys:
        parent_map = {c: p for p in root.iter() for c in p}
        for k, new_lbl in renames.items():
            if k not in matched_renames:
                t_el = _find_matching_text_el(root, k)
                if t_el is not None:
                    set_text_element(t_el, new_lbl)
                    changes.append(f"rename(spatial) '{k}' -> '{new_lbl}'")
        for k, col in recolors.items():
            if k not in matched_recolors:
                t_el = _find_matching_text_el(root, k)
                shp = _find_enclosing_shape(root, t_el, parent_map) if t_el is not None else None
                if shp is not None:
                    set_svg_paint(shp, "stroke", col)
                    changes.append(f"recolor(spatial) '{k}' -> {col}")
        for k, col in fills.items():
            if k not in matched_fills:
                t_el = _find_matching_text_el(root, k)
                shp = _find_enclosing_shape(root, t_el, parent_map) if t_el is not None else None
                if shp is not None:
                    set_svg_paint(shp, "fill", col)
                    changes.append(f"fill(spatial) '{k}' -> {col}")

        if replaces and local_tag(el) == "text":
            cur_txt = "".join(el.itertext()).strip()
            if cur_txt in replaces:
                set_text_element(el, replaces[cur_txt])
                changes.append(f"replace '{cur_txt}' -> '{replaces[cur_txt]}'")

    if edge_styles:
        needed_markers: set[str] = set()
        for el in root.iter():
            eid = el.attrib.get("id", "")
            if eid.startswith("edge-") or eid in edge_styles:
                rkey = eid[len("edge-"):] if eid.startswith("edge-") else eid
                if rkey in edge_styles:
                    st_name = edge_styles[rkey].lower()
                    if st_name not in EDGE_STYLE_PRESETS:
                        print(f"[FAIL] 不支持的 edge style: {st_name}")
                        return 2
                    stroke_c, marker_end, dash = EDGE_STYLE_PRESETS[st_name]
                    el.set("stroke", stroke_c)
                    if marker_end:
                        el.set("marker-end", marker_end)
                        m_id = marker_end.replace("url(#", "").rstrip(")")
                        needed_markers.add(m_id)
                    elif "marker-end" in el.attrib:
                        del el.attrib["marker-end"]
                    if dash:
                        el.set("stroke-dasharray", dash)
                    elif "stroke-dasharray" in el.attrib:
                        del el.attrib["stroke-dasharray"]
                    changes.append(f"set-edge-style {rkey} -> {st_name}")
        ensure_marker_defs(root, needed_markers)

    if relabels:
        matched_edge_labels = set()
        for el in root.iter():
            eid = el.attrib.get("id", "")
            if eid.startswith("label-edge-"):
                rkey = eid[len("label-edge-"):]
                if rkey in relabels:
                    set_text_element(el, relabels[rkey])
                    matched_edge_labels.add(rkey)
                    changes.append(f"relabel {rkey} -> {relabels[rkey]}")
        for parent in root.iter():
            children = list(parent)
            for idx, child in enumerate(children):
                cid = child.attrib.get("id", "")
                if cid.startswith("edge-"):
                    rkey = cid[len("edge-"):]
                    if rkey in relabels and rkey not in matched_edge_labels:
                        for k in range(idx + 1, min(len(children), idx + 4)):
                            if local_tag(children[k]) == "text":
                                set_text_element(children[k], relabels[rkey])
                                changes.append(f"relabel {rkey} -> {relabels[rkey]}")
                                break

    if args.title:
        clean_t = clean_str(args.title)
        title_done = False
        for child in list(root):
            if local_tag(child) == "g" and child.attrib.get("id") == "title":
                for sub in child.iter():
                    if local_tag(sub) == "text":
                        set_text_element(sub, clean_t)
                        changes.append(f"title -> {clean_t}")
                        title_done = True
                        break
            if title_done:
                break
        if not title_done:
            for child in list(root):
                if local_tag(child) == "text" and child.attrib.get("text-anchor") == "middle":
                    set_text_element(child, clean_t)
                    changes.append(f"title -> {clean_t}")
                    break

    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if HAS_LXML:
        tree.write(str(out_p), encoding="utf-8", xml_declaration=False)
    else:
        tree.write(out_p, encoding="utf-8", xml_declaration=False)

    requested = len(renames) + len(replaces) + len(recolors) + len(fills) + len(relabels) + len(edge_styles) + len(remove_ids) + (1 if args.title else 0)
    if requested > 0 and not changes:
        print(f"[WARN] 未匹配到任何目标元素（请求 {requested} 项，实际变更 0 项），请改用 --replace-text 或核对元素 id: {out_p}")
        return 1

    print(f"[PASS] 源码保留式编辑完成（共 {len(changes)} 项变更，engine={'lxml' if HAS_LXML else 'stdlib'}）: {out_p}")
    for c in changes:
        print(f"  - {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
