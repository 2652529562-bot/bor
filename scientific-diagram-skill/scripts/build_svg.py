#!/usr/bin/env python3
"""从 result.json 生成期刊级可编辑分层科研示意图 SVG（零第三方依赖，纯标准库）。

核心算法与特性：
- Sugiyama 拓扑分层 + Barycenter 重心交叉最小化：同一分组内节点按因果拓扑自动分列，
  并通过重心排序最小化连线交叉，彻底避免单列过长或连线乱穿；
- 碰撞感知智能路由：检测直线是否穿过第三方节点矩形，若存在遮挡自动改用弧形贝塞尔绕行；
- 生物医学语义图形：按 type 区分胶囊（molecule）、膜受体双线（receptor）、切角基因盒（gene）、
  六边形（step/condition）、虚线观测框（measurement），并支持 P/Ub/Ac/Me 等修饰徽章（badge）；
- 亚细胞分区视觉增强：Membrane/Nucleus 等分区自动应用期刊级柔和底色与边界风格；
- 完整保留 <g id="groups"> / <g id="nodes"> / <g id="edges"> / <g id="legend">，文字全用 <text>（可选可改）。

用法:
  python scripts/build_svg.py --result /app/output/result.json -o /app/output/diagram.svg
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

MIN_NODE_W = 144
NODE_H = 48
INTRA_GAP_X = 64
GROUP_GAP_X = 68
GAP_Y = 38
GROUP_PAD = 30
MARGIN = 44

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

ARROW_STYLE = {
    "activation": "arrow",
    "inhibition": "bar",
    "binding": "none",
    "causal": "open",
    "upstream_downstream": "open",
    "temporal": "open",
    "parallel": "none",
    "containment": "none",
}

TYPE_STYLE = {
    "molecule": ("#eff6ff", "#2563eb"),
    "ligand": ("#eff6ff", "#2563eb"),
    "receptor": ("#f0fdf4", "#15803d"),
    "protein": ("#eef2ff", "#3730a3"),
    "kinase": ("#eef2ff", "#3730a3"),
    "gene": ("#fefce8", "#a16207"),
    "step": ("#f8fafc", "#334155"),
    "condition": ("#fff7ed", "#c2410c"),
    "measurement": ("#fdf2f8", "#be185d"),
    "complex": ("#f5f3ff", "#6d28d9"),
    "organelle": ("#ecfeff", "#0e7490"),
    "cell": ("#f0fdfa", "#0f766e"),
}


def esc(s: str) -> str:
    cleaned = _CTRL_RE.sub("", str(s))
    return (
        cleaned
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def equiv_len(s: str) -> float:
    return sum(1.0 if ord(c) > 127 else 0.58 for c in s)


def wrap_label(label: str, max_equiv: float = 16.0) -> list[str]:
    if equiv_len(label) <= max_equiv:
        return [label]
    if " " in label:
        words = label.split(" ")
        best_i, best_diff = 1, 1e9
        for i in range(1, len(words)):
            diff = abs(equiv_len(" ".join(words[:i])) - equiv_len(" ".join(words[i:])))
            if diff < best_diff:
                best_diff, best_i = diff, i
        return [" ".join(words[:best_i]), " ".join(words[best_i:])]
    mid = len(label) // 2
    return [label[:mid], label[mid:]]


def group_entities(entities: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for e in entities:
        g = (e.get("group") or "default").strip() or "default"
        groups.setdefault(g, []).append(e)
    return groups


def sugiyama_intra_group(ents: list[dict], relationships: list[dict]) -> list[list[dict]]:
    """组内 Sugiyama 拓扑分层（含 DFS 破环保留反馈边）+ Barycenter 重心排序。"""
    if len(ents) <= 2:
        return [ents] if ents else []

    eids = {e["entity_id"] for e in ents}
    ent_map = {e["entity_id"]: e for e in ents}
    raw_adj: dict[str, list[str]] = {eid: [] for eid in eids}
    raw_indeg: dict[str, int] = {eid: 0 for eid in eids}
    ext_in: set[str] = set()

    for r in relationships:
        # Undirected association/binding must not invent a topological direction.
        # Containment is represented by grouping, and parallel edges do not order nodes.
        if r.get("rel_type") in ("containment", "parallel", "binding"):
            continue
        direction = r.get("direction")
        if direction not in ("A->B", "A-|B", "A<->B"):
            continue
        u, v = r.get("from"), r.get("to")
        if u not in eids and v in eids:
            ext_in.add(v)
        if u in eids and v in eids and u != v and v not in raw_adj[u]:
            raw_adj[u].append(v)
            raw_indeg[v] += 1

    # DFS 破环：优先从外部输入节点和入度为0的节点出发，剔除回边（反馈环）
    dfs_vis: set[str] = set()
    on_stack: set[str] = set()
    back_edges: set[tuple[str, str]] = set()

    def dfs(u: str) -> None:
        dfs_vis.add(u)
        on_stack.add(u)
        for v in raw_adj[u]:
            if v in on_stack:
                back_edges.add((u, v))
            elif v not in dfs_vis:
                dfs(v)
        on_stack.remove(u)

    seeds = [e["entity_id"] for e in ents if e["entity_id"] in ext_in]
    seeds += [e["entity_id"] for e in ents if raw_indeg[e["entity_id"]] == 0 and e["entity_id"] not in ext_in]
    seeds += [e["entity_id"] for e in ents if e["entity_id"] not in seeds]
    for s in seeds:
        if s not in dfs_vis:
            dfs(s)

    adj: dict[str, list[str]] = {eid: [] for eid in eids}
    rev_adj: dict[str, list[str]] = {eid: [] for eid in eids}
    indeg: dict[str, int] = {eid: 0 for eid in eids}
    for u in raw_adj:
        for v in raw_adj[u]:
            if (u, v) not in back_edges:
                adj[u].append(v)
                rev_adj[v].append(u)
                indeg[v] += 1

    # Kahn + 最长路径分层（无环 DAG）
    layer: dict[str, int] = {eid: 0 for eid in eids}
    q = [e["entity_id"] for e in ents if indeg[e["entity_id"]] == 0]
    visited = set()
    order_seq: list[str] = []
    while q:
        u = q.pop(0)
        visited.add(u)
        order_seq.append(u)
        for v in adj[u]:
            layer[v] = max(layer[v], layer[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    for e in ents:
        if e["entity_id"] not in visited:
            order_seq.append(e["entity_id"])

    max_l = max(layer.values(), default=0)
    cols: list[list[dict]] = [[] for _ in range(max_l + 1)]
    for eid in order_seq:
        cols[layer[eid]].append(ent_map[eid])
    cols = [c for c in cols if c]

    balanced: list[list[dict]] = []
    for c in cols:
        if len(c) <= 4:
            balanced.append(c)
        else:
            for i in range(0, len(c), 3):
                balanced.append(c[i : i + 3])

    for _ in range(2):
        for ci in range(1, len(balanced)):
            prev_pos = {e["entity_id"]: idx for idx, e in enumerate(balanced[ci - 1])}
            def bary(e):
                nbrs = [prev_pos[u] for u in rev_adj[e["entity_id"]] if u in prev_pos]
                return sum(nbrs) / len(nbrs) if nbrs else 1e6
            balanced[ci].sort(key=bary)

    return balanced


def layout_graph(groups: dict[str, list[dict]], relationships: list[dict], hierarchy: list[str] | None, direction_flow: str, top_margin: int):
    order = hierarchy if hierarchy else list(groups.keys())
    order = [g for g in order if g in groups] + [g for g in groups if g not in order]

    group_node_w: dict[str, int] = {}
    for g, ents in groups.items():
        max_eq = max((equiv_len(str(e.get("label") or e.get("entity_id") or "")) for e in ents), default=8.0)
        eff_eq = max_eq if max_eq <= 14.0 else max(11.0, max_eq * 0.56)
        group_node_w[g] = max(MIN_NODE_W, min(240, int(eff_eq * 12.5 + 32)))

    positions: dict[str, tuple[float, float]] = {}
    node_sizes: dict[str, tuple[int, int]] = {}
    node_col_idx: dict[str, int] = {}
    group_boxes: dict[str, tuple[float, float, float, float]] = {}

    if direction_flow == "top_to_bottom":
        cur_y = float(top_margin)
        max_right = float(MARGIN + 220)
        for g_idx, g in enumerate(order):
            ents = groups[g]
            nw = group_node_w[g]
            cur_x = float(MARGIN + GROUP_PAD)
            for e in ents:
                cx = cur_x + nw / 2.0
                cy = cur_y + GROUP_PAD + NODE_H / 2.0
                eid = e["entity_id"]
                positions[eid] = (cx, cy)
                node_sizes[eid] = (nw, NODE_H)
                node_col_idx[eid] = g_idx
                cur_x += nw + INTRA_GAP_X * 0.75
            row_w = (len(ents) * nw + max(0, len(ents) - 1) * INTRA_GAP_X * 0.75 + 2 * GROUP_PAD) if ents else 2 * GROUP_PAD
            row_h = NODE_H + 2 * GROUP_PAD
            group_boxes[g] = (float(MARGIN), cur_y, row_w, row_h)
            max_right = max(max_right, MARGIN + row_w)
            cur_y += row_h + GAP_Y * 1.2
        width = max_right + MARGIN
        height = cur_y - GAP_Y * 1.2 + MARGIN
    else:
        cur_x = float(MARGIN)
        global_col = 0
        for g in order:
            ents = groups[g]
            nw = group_node_w[g]
            sub_cols = sugiyama_intra_group(ents, relationships)
            n_sub = max(1, len(sub_cols))
            max_rows = max((len(sc) for sc in sub_cols), default=1)
            col_w = n_sub * nw + max(0, n_sub - 1) * INTRA_GAP_X + 2 * GROUP_PAD
            col_h = max_rows * NODE_H + max(0, max_rows - 1) * GAP_Y + 2 * GROUP_PAD

            for sc_idx, sc in enumerate(sub_cols):
                sc_x = cur_x + GROUP_PAD + sc_idx * (nw + INTRA_GAP_X)
                # 垂直居中对齐
                sc_total_h = len(sc) * NODE_H + max(0, len(sc) - 1) * GAP_Y
                sc_top = float(top_margin) + (col_h - sc_total_h) / 2.0
                for r_idx, e in enumerate(sc):
                    cx = sc_x + nw / 2.0
                    cy = sc_top + r_idx * (NODE_H + GAP_Y) + NODE_H / 2.0
                    eid = e["entity_id"]
                    positions[eid] = (cx, cy)
                    node_sizes[eid] = (nw, NODE_H)
                    node_col_idx[eid] = global_col
                global_col += 1

            group_boxes[g] = (cur_x, float(top_margin), float(col_w), float(col_h))
            cur_x += col_w + GROUP_GAP_X

        width = cur_x - GROUP_GAP_X + MARGIN
        max_bottom = max((b[1] + b[3] for b in group_boxes.values()), default=top_margin + 200)
        height = max_bottom + MARGIN

    return positions, node_sizes, node_col_idx, group_boxes, order, width, height


def segment_hits_rect(p1: tuple[float, float], p2: tuple[float, float], rcx: float, rcy: float, rw: float, rh: float) -> bool:
    """检查线段 p1->p2 是否穿过矩形 (rcx, rcy, rw, rh)。"""
    x0, y0, x1, y1 = rcx - rw / 2.0 - 4, rcy - rh / 2.0 - 4, rcx + rw / 2.0 + 4, rcy + rh / 2.0 + 4
    steps = 12
    for k in range(1, steps):
        t = k / steps
        x = p1[0] + (p2[0] - p1[0]) * t
        y = p1[1] + (p2[1] - p1[1]) * t
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False


def clip_to_rect_edge(cx: float, cy: float, w: float, h: float, target_x: float, target_y: float, pad: float = 4.0) -> tuple[float, float]:
    dx, dy = target_x - cx, target_y - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return cx, cy
    hw, hh = w / 2.0 + pad, h / 2.0 + pad
    tx = hw / abs(dx) if abs(dx) > 1e-6 else 1e9
    ty = hh / abs(dy) if abs(dy) > 1e-6 else 1e9
    t = min(tx, ty)
    return cx + dx * t, cy + dy * t


def build_legend_color_map(legend: list[dict]) -> dict[str, str]:
    cmap: dict[str, str] = {}
    for lg in legend:
        color = lg.get("color")
        if not color:
            continue
        for key in (lg.get("data_key"), lg.get("label")):
            if key:
                cmap[str(key).strip().lower()] = str(color)
    return cmap


def resolve_node_style(entity: dict, legend_map: dict[str, str]) -> tuple[str, str]:
    for field in ("group", "type", "role", "entity_id"):
        val = entity.get(field)
        if val and str(val).strip().lower() in legend_map:
            return "#f8fafc", legend_map[str(val).strip().lower()]
    etype = str(entity.get("type") or "").strip().lower()
    return TYPE_STYLE.get(etype, ("#eef3fb", "#3a6ea5"))


def render_node_shape(etype: str, x: float, y: float, nw: int, nh: int, fill_c: str, stroke_c: str, role: str = "") -> str:
    if etype in ("molecule", "ligand"):
        return f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="{nh // 2}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.8"/>'
    if etype == "receptor" or role.lower() == "receptor":
        return (
            f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="6" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.8"/>'
            f'<line x1="{int(x + 8)}" y1="{int(y)}" x2="{int(x + 8)}" y2="{int(y + nh)}" stroke="{esc(stroke_c)}" stroke-width="1.4"/>'
            f'<line x1="{int(x + nw - 8)}" y1="{int(y)}" x2="{int(x + nw - 8)}" y2="{int(y + nh)}" stroke="{esc(stroke_c)}" stroke-width="1.4"/>'
        )
    if etype == "gene":
        d = 10
        pts = f"{int(x+d)},{int(y)} {int(x+nw)},{int(y)} {int(x+nw-d)},{int(y+nh)} {int(x)},{int(y+nh)}"
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.8"/>'
    if etype in ("step", "condition"):
        d = 12
        pts = f"{int(x+d)},{int(y)} {int(x+nw-d)},{int(y)} {int(x+nw)},{int(y+nh/2)} {int(x+nw-d)},{int(y+nh)} {int(x+d)},{int(y+nh)} {int(x)},{int(y+nh/2)}"
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>'
    if etype == "measurement":
        return f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="4" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.5" stroke-dasharray="4,2"/>'
    return f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="8" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.7"/>'


def group_box_style(g_name: str) -> tuple[str, str]:
    low = g_name.lower()
    if "membrane" in low or "膜" in g_name:
        return "#f0fdf4", "#86efac"
    if "nucleus" in low or "核" in g_name:
        return "#fefce8", "#ca8a04"
    if "extra" in low or "胞外" in g_name:
        return "#eff6ff", "#93c5fd"
    return "#f8fafc", "#94a3b8"


def build_svg(data: dict) -> str:
    res = data.get("result") or {}
    entities = [dict(e, entity_id=e.get("entity_id") or e.get("id") or f"E{idx}") for idx, e in enumerate(res.get("entities") or [], 1)]
    relationships = res.get("relationships") or []
    legend = res.get("legend_mapping") or []
    layout_meta = res.get("layout") or {}
    title = (res.get("title") or "").strip()
    direction_flow = (layout_meta.get("direction_flow") or "left_to_right").strip()

    ent_by_id = {e.get("entity_id"): e for e in entities if e.get("entity_id")}
    for r in relationships:
        if r.get("rel_type") == "containment":
            parent_e = ent_by_id.get(r.get("from"))
            child_e = ent_by_id.get(r.get("to"))
            if parent_e and child_e and not (child_e.get("group") or "").strip():
                child_e["group"] = parent_e.get("label") or parent_e.get("entity_id")

    groups = group_entities(entities)
    hierarchy = layout_meta.get("hierarchy") or None
    top_margin = 92 if title else 66
    positions, node_sizes, node_col_idx, group_boxes, group_order, width, height = layout_graph(
        groups, relationships, hierarchy, direction_flow, top_margin
    )

    if legend:
        height += 46
        width = max(width, 460)

    legend_cmap = build_legend_color_map(legend)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(width)}" height="{int(height)}" '
        f'viewBox="0 0 {int(width)} {int(height)}" font-family="Arial, Helvetica, sans-serif" font-size="14">',
        "<defs>",
        '<marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" '
        'orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,3 L0,6 z" fill="#1e293b"/></marker>',
        '<marker id="arrow-start" markerWidth="10" markerHeight="10" refX="0" refY="3" '
        'orient="auto" markerUnits="strokeWidth"><path d="M8,0 L0,3 L8,6 z" fill="#1e293b"/></marker>',
        '<marker id="open" markerWidth="10" markerHeight="10" refX="8" refY="3" '
        'orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,3 L0,6 z" fill="#fff" stroke="#1e293b" stroke-width="0.9"/></marker>',
        '<marker id="bar" markerWidth="12" markerHeight="12" refX="7" refY="6" '
        'orient="auto" markerUnits="strokeWidth"><path d="M7,1 L7,11" stroke="#b91c1c" stroke-width="2.4" fill="none"/></marker>',
        "</defs>",
        # Opaque white canvas: avoids transparent/black backgrounds in downstream renderers.
        f'<rect id="canvas-background" x="0" y="0" width="{int(width)}" height="{int(height)}" fill="#ffffff"/>',
    ]

    if title:
        parts.append(
            f'<text x="{int(width / 2)}" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">{esc(title)}</text>'
        )

    parts.append('<g id="groups">')
    for g in group_order:
        if g == "default":
            continue
        x, y, w, h = group_boxes[g]
        g_fill, g_stroke = group_box_style(g)
        parts.append(f'<rect x="{int(x)}" y="{int(y)}" width="{int(w)}" height="{int(h)}" rx="10" fill="{g_fill}" fill-opacity="0.55" stroke="{g_stroke}" stroke-width="1.3" stroke-dasharray="5,3"/>')
        parts.append(f'<text x="{int(x + 12)}" y="{int(y - 8)}" font-size="12" font-weight="bold" fill="#475569" stroke="none">{esc(g)}</text>')
    parts.append("</g>")

    parts.append('<g id="nodes">')
    for e in entities:
        eid = e.get("entity_id")
        pos = positions.get(eid)
        if pos is None:
            continue
        cx, cy = pos
        nw, nh = node_sizes[eid]
        x, y = cx - nw / 2.0, cy - nh / 2.0
        label = str(e.get("label") or eid)
        etype = str(e.get("type") or "").strip().lower()
        fill_c, stroke_c = resolve_node_style(e, legend_cmap)
        lines = wrap_label(label, max_equiv=max(10.0, (nw - 24) / 11.5))
        parts.append(f'<g id="node-{esc(eid)}">')
        parts.append(render_node_shape(etype, x, y, nw, nh, fill_c, stroke_c, str(e.get("role") or "")))
        if len(lines) == 1:
            parts.append(f'<text id="label-{esc(eid)}" x="{int(cx)}" y="{int(cy + 5)}" text-anchor="middle" font-size="13" font-weight="500" fill="#0f172a">{esc(lines[0])}</text>')
        else:
            parts.append(
                f'<text id="label-{esc(eid)}" x="{int(cx)}" y="{int(cy - 2)}" text-anchor="middle" font-size="12" font-weight="500" fill="#0f172a">'
                f'<tspan x="{int(cx)}" dy="0">{esc(lines[0])}</tspan>'
                f'<tspan x="{int(cx)}" dy="14">{esc(lines[1])}</tspan></text>'
            )
        # 生物修饰徽章（如 P 磷酸化 / Ub 泛素化 / Ac / Me）
        badge = str(e.get("badge") or e.get("ptm") or "").strip()
        if badge:
            bx, by = int(x + nw - 4), int(y + 2)
            parts.append(f'<circle cx="{bx}" cy="{by}" r="10" fill="#facc15" stroke="#854d0e" stroke-width="1.3"/>')
            parts.append(f'<text id="badge-{esc(eid)}" x="{bx}" y="{by + 4}" text-anchor="middle" font-size="10" font-weight="bold" fill="#422006">{esc(badge)}</text>')
        parts.append("</g>")
    parts.append("</g>")

    def quad_hits_any_node(sx: float, sy: float, cx_m: float, cy_m: float, tx: float, ty: float, fid: str, tid: str) -> bool:
        for k in range(1, 32):
            t_v = k / 32.0
            mt = 1.0 - t_v
            px = mt * mt * sx + 2 * mt * t_v * cx_m + t_v * t_v * tx
            py = mt * mt * sy + 2 * mt * t_v * cy_m + t_v * t_v * ty
            for oid, opos in positions.items():
                if oid in (fid, tid):
                    continue
                ow, oh = node_sizes[oid]
                if (opos[0] - ow / 2.0 - 14) <= px <= (opos[0] + ow / 2.0 + 14) and (opos[1] - oh / 2.0 - 14) <= py <= (opos[1] + oh / 2.0 + 14):
                    return True
        return False

    parts.append('<g id="edges" stroke-width="1.7" fill="none">')
    bypass_lane = 0
    cross_lane = 0
    placed_label_boxes: list[tuple[float, float, float, float]] = []

    for r in relationships:
        fid, tid = r.get("from"), r.get("to")
        f, t = positions.get(fid), positions.get(tid)
        if f is None or t is None:
            continue
        fw, fh = node_sizes[fid]
        tw, th = node_sizes[tid]
        rel_type = r.get("rel_type")
        if rel_type == "containment":
            continue
        direction = r.get("direction") or ""
        style = ARROW_STYLE.get(rel_type, "arrow")
        # Never let a contradictory or unspecified direction become a visually asserted arrow.
        if rel_type == "activation" and direction != "A->B":
            style = "none"
        elif rel_type == "inhibition" and direction != "A-|B":
            style = "none"
        elif rel_type in ("binding", "parallel") and direction not in ("A--B", "A<->B"):
            style = "none"
        elif rel_type in ("causal", "upstream_downstream", "temporal") and direction not in ("A->B", "A<->B"):
            style = "none"
        stroke_col = "#b91c1c" if style == "bar" else "#1e293b"
        marker_end = "" if style == "none" else f' marker-end="url(#{style})"'
        marker_start = ' marker-start="url(#arrow-start)"' if direction == "A<->B" and style != "none" else ""
        # Non-directional relations remain visually distinct without implying activation.
        dash = ' stroke-dasharray="3,3"' if rel_type == "binding" else (
            ' stroke-dasharray="1.5,4"' if rel_type == "parallel" else ""
        )
        rid_attr = f' id="edge-{esc(r.get("rel_id") or "")}"' if r.get("rel_id") else ""

        same_col = abs(f[0] - t[0]) < 10.0
        far_vert = abs(f[1] - t[1]) > (NODE_H + GAP_Y + 8)
        col_span = abs(node_col_idx.get(fid, 0) - node_col_idx.get(tid, 0))
        hits_other = any(
            oid not in (fid, tid) and segment_hits_rect(f, t, opos[0], opos[1], node_sizes[oid][0], node_sizes[oid][1])
            for oid, opos in positions.items()
        )
        is_backward = f[0] > t[0] + 10.0

        if same_col and far_vert:
            sx, sy = f[0] + fw / 2.0 + 2.0, f[1]
            tx, ty = t[0] + tw / 2.0 + 4.0, t[1]
            ctrl_x = max(sx, tx) + 38.0 + bypass_lane * 22.0
            bypass_lane += 1
            parts.append(
                f'<path{rid_attr} d="M {sx:.1f},{sy:.1f} C {ctrl_x:.1f},{sy:.1f} {ctrl_x:.1f},{ty:.1f} {tx:.1f},{ty:.1f}" '
                f'stroke="{stroke_col}"{dash}{marker_start}{marker_end}/>'
            )
            mx, my = ctrl_x - 6.0, (sy + ty) / 2.0
        elif (col_span >= 2 or hits_other or is_backward) and direction_flow != "top_to_bottom":
            cx_mid = (f[0] + t[0]) / 2.0
            candidates = []
            for delta in (58.0, 105.0, 155.0):
                # 优先尝试下方绕行（适合反馈环）或上方绕行
                if is_backward or f[1] > t[1] + 20.0:
                    candidates.append(("bottom", max(f[1] + fh / 2.0, t[1] + th / 2.0) + delta + cross_lane * 16.0))
                    candidates.append(("top", max(46.0, min(f[1] - fh / 2.0, t[1] - th / 2.0) - delta - cross_lane * 16.0)))
                else:
                    candidates.append(("top", max(46.0, min(f[1] - fh / 2.0, t[1] - th / 2.0) - delta - cross_lane * 16.0)))
                    candidates.append(("bottom", max(f[1] + fh / 2.0, t[1] + th / 2.0) + delta + cross_lane * 16.0))
            chosen = None
            for side, arc_y in candidates:
                if side == "top":
                    sx_c, sy_c = f[0], f[1] - fh / 2.0 - 2.0
                    tx_c, ty_c = t[0], t[1] - th / 2.0 - 4.0
                else:
                    sx_c, sy_c = f[0], f[1] + fh / 2.0 + 2.0
                    tx_c, ty_c = t[0], t[1] + th / 2.0 + 4.0
                if not quad_hits_any_node(sx_c, sy_c, cx_mid, arc_y, tx_c, ty_c, fid, tid):
                    chosen = (sx_c, sy_c, arc_y, tx_c, ty_c)
                    break
            if chosen is None:
                sx_c, sy_c = f[0], f[1] - fh / 2.0 - 2.0
                tx_c, ty_c = t[0], t[1] - th / 2.0 - 4.0
                arc_y = max(46.0, min(sy_c, ty_c) - 65.0 - cross_lane * 18.0)
            else:
                sx_c, sy_c, arc_y, tx_c, ty_c = chosen
            cross_lane += 1
            parts.append(
                f'<path{rid_attr} d="M {sx_c:.1f},{sy_c:.1f} Q {cx_mid:.1f},{arc_y:.1f} {tx_c:.1f},{ty_c:.1f}" '
                f'stroke="{stroke_col}"{dash}{marker_start}{marker_end}/>'
            )
            mx, my = cx_mid, (0.25 * sy_c + 0.5 * arc_y + 0.25 * ty_c)
        else:
            sx, sy = clip_to_rect_edge(f[0], f[1], fw, fh, t[0], t[1], pad=2.0)
            tx, ty = clip_to_rect_edge(t[0], t[1], tw, th, f[0], f[1], pad=4.0)
            parts.append(
                f'<line{rid_attr} x1="{sx:.1f}" y1="{sy:.1f}" x2="{tx:.1f}" y2="{ty:.1f}" '
                f'stroke="{stroke_col}"{dash}{marker_start}{marker_end}/>'
            )
            mx, my = (sx + tx) / 2.0, (sy + ty) / 2.0

        lbl = r.get("label")
        if lbl:
            lw = max(24, int(equiv_len(str(lbl)) * 11 + 10))
            for dy in (0, -17, 17, -34, 34, -51, 51):
                cand_my = my + dy
                bx0, by0, bx1, by1 = mx - lw / 2.0, cand_my - 14.0, mx + lw / 2.0, cand_my + 2.0
                if not any(not (bx1 < ob[0] or bx0 > ob[2] or by1 < ob[1] or by0 > ob[3]) for ob in placed_label_boxes):
                    my = cand_my
                    placed_label_boxes.append((bx0, by0, bx1, by1))
                    break
            parts.append(
                f'<rect x="{mx - lw / 2:.1f}" y="{my - 14:.1f}" width="{lw}" height="16" rx="3" fill="#ffffff" fill-opacity="0.94" stroke="none"/>'
            )
            parts.append(
                f'<text id="label-edge-{esc(r.get("rel_id") or "")}" x="{mx:.1f}" y="{my - 2:.1f}" font-size="11" fill="#334155" stroke="none" text-anchor="middle">{esc(lbl)}</text>'
            )
    parts.append("</g>")

    if legend:
        lg_y = int(height - 42)
        parts.append(f'<g id="legend" transform="translate({MARGIN},{lg_y})">')
        cur_lx = 12
        items_svg = []
        for lg in legend:
            color = lg.get("color") or "#3a6ea5"
            shape = lg.get("shape") or "circle"
            lbl_txt = str(lg.get("label") or lg.get("data_key") or "")
            if shape == "square":
                items_svg.append(f'<rect x="{cur_lx}" y="10" width="11" height="11" fill="{esc(color)}"/>')
            else:
                items_svg.append(f'<circle cx="{cur_lx + 5}" cy="15" r="5" fill="{esc(color)}"/>')
            items_svg.append(f'<text x="{cur_lx + 18}" y="19" font-size="12" fill="#0f172a">{esc(lbl_txt)}</text>')
            cur_lx += 24 + int(equiv_len(lbl_txt) * 12) + 20
        lg_w = max(200, min(int(width) - 2 * MARGIN, cur_lx))
        parts.append(f'<rect x="0" y="0" width="{lg_w}" height="30" rx="5" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1"/>')
        parts.extend(items_svg)
        parts.append("</g>")

    parts.append("</svg>")
    return "\n".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description="从 result.json 生成期刊级可编辑科研示意图 SVG")
    ap.add_argument("--result", required=True, help="result.json 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 SVG 路径")
    args = ap.parse_args()

    rp = Path(args.result)
    if not rp.exists():
        print(f"[FAIL] result.json 不存在: {rp}")
        return 2
    try:
        data = json.loads(rp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[FAIL] result.json 解析失败: {e}")
        return 2

    res = data.get("result") or {}
    if not (res.get("entities") or []):
        print("[FAIL] result.json 中无 entities 数据")
        return 1

    svg = build_svg(data)
    op = Path(args.output)
    op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(svg, encoding="utf-8")
    print(f"[PASS] 已生成期刊级可编辑 SVG（实体 {len(res.get('entities', []))} 个，关系 {len(res.get('relationships', []))} 条）: {op}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
