#!/usr/bin/env python3
"""源码保留式 SVG 编辑工具（纯标准库）：支持按 node/edge ID 或直接按文本内容精确修改外部/自研 SVG。

用法示例:
  python scripts/edit_svg.py /app/output/diagram.svg -o /app/output/diagram_edited.svg \
    --rename-node "N03=激酶 A (p-Kinase A)" \
    --replace-text "Kinase A=p-Kinase A" \
    --recolor-node "N06=#dc2626" \
    --relabel-edge "R05=直接抑制"
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)


def parse_kv(items: list[str]) -> dict[str, str]:
    out = {}
    for item in items or []:
        if "=" not in item:
            raise ValueError(f"参数格式应为 KEY=VALUE，实际为: {item}")
        k, v = item.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def set_text_element(el: ET.Element, new_text: str) -> None:
    tspans = [c for c in el if c.tag.split("}")[-1] == "tspan"]
    if tspans:
        tspans[0].text = new_text
        for extra in tspans[1:]:
            el.remove(extra)
    else:
        el.text = new_text


def main() -> int:
    ap = argparse.ArgumentParser(description="源码保留式 SVG 安全编辑工具")
    ap.add_argument("svg", help="输入 SVG 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 SVG 路径")
    ap.add_argument("--rename-node", action="append", default=[], help="按 entity_id 修改节点文字: entity_id=新标签")
    ap.add_argument("--replace-text", action="append", default=[], help="通用文本替换（适配外部 SVG）: 旧文本=新文本")
    ap.add_argument("--recolor-node", action="append", default=[], help="修改节点边框色: entity_id=#hex")
    ap.add_argument("--relabel-edge", action="append", default=[], help="修改边标注: rel_id=新标注")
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
        relabels = parse_kv(args.relabel_edge)
    except ValueError as e:
        print(f"[FAIL] {e}")
        return 2

    tree = ET.parse(in_path)
    root = tree.getroot()
    changes = []

    for el in root.iter():
        eid = el.attrib.get("id", "")
        if eid.startswith("node-") or eid in renames or eid in recolors:
            node_key = eid[len("node-"):] if eid.startswith("node-") else eid
            if node_key in renames:
                # Prefer the explicitly identified primary label; do not overwrite PTM badges
                # or secondary annotations inside the same node group.
                label_el = next((child for child in el.iter()
                                 if child.tag.split("}")[-1] == "text"
                                 and child.attrib.get("id") == f"label-{node_key}"), None)
                if label_el is None:
                    label_el = next((child for child in el.iter()
                                     if child.tag.split("}")[-1] == "text"), None)
                if label_el is not None:
                    set_text_element(label_el, renames[node_key])
                    changes.append(f"rename {node_key} -> {renames[node_key]}")
            if node_key in recolors:
                for child in el.iter():
                    if child.tag.split("}")[-1] in ("rect", "circle", "ellipse", "polygon"):
                        child.set("stroke", recolors[node_key])
                        changes.append(f"recolor {node_key} -> {recolors[node_key]}")

        if replaces and el.tag.split("}")[-1] == "text":
            cur_txt = "".join(el.itertext()).strip()
            if cur_txt in replaces:
                set_text_element(el, replaces[cur_txt])
                changes.append(f"replace '{cur_txt}' -> '{replaces[cur_txt]}'")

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
                            if children[k].tag.split("}")[-1] == "text":
                                children[k].text = relabels[rkey]
                                changes.append(f"relabel {rkey} -> {relabels[rkey]}")
                                break

    if args.title:
        for child in list(root):
            if child.tag.split("}")[-1] == "text" and child.attrib.get("text-anchor") == "middle":
                set_text_element(child, args.title)
                changes.append(f"title -> {args.title}")
                break

    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_p, encoding="utf-8", xml_declaration=False)

    requested = len(renames) + len(replaces) + len(recolors) + len(relabels) + (1 if args.title else 0)
    if requested > 0 and not changes:
        print(f"[WARN] 未匹配到任何目标元素（请求 {requested} 项，实际变更 0 项），请改用 --replace-text 或核对元素 id: {out_p}")
        return 1

    print(f"[PASS] 源码保留式编辑完成（共 {len(changes)} 项变更）: {out_p}")
    for c in changes:
        print(f"  - {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
