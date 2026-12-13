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

try:
    from shapely.geometry import LineString as _ShapelyLine, box as _shapely_box  # type: ignore
    HAS_SHAPELY = True
except ImportError:
    HAS_SHAPELY = False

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
    "phosphorylation": "arrow",
    "modification": "arrow",
    "catalysis": "arrow",
    "ubiquitination": "arrow",
    "recruitment": "arrow",
    "transcription": "arrow",
    "expression": "arrow",
    "translocation": "open",
    "transport": "open",
    "inhibition": "bar",
    # Transformation/process arcs are not inhibition glyphs; only regulatory
    # negative edges use the blunt bar. Use open arrowheads for process outcomes.
    "degradation": "open",
    "cleavage": "open",
    "maturation": "open",
    "conversion": "open",
    "production": "arrow",
    "consumption": "open",
    "secretion": "open",
    "import": "open",
    "export": "open",
    "endocytosis": "open",
    "exocytosis": "open",
    "translation": "arrow",
    "repression": "bar",
    "positive_regulation": "arrow",
    "negative_regulation": "bar",
    "association": "none",
    "co_localization": "none",
    "dissociation": "open",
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
    "metabolite": ("#fffbeb", "#d97706"),
    "ion": ("#fffbeb", "#d97706"),
    "small_molecule": ("#fffbeb", "#d97706"),
    "inhibitor": ("#fef2f2", "#dc2626"),
    "drug": ("#fef2f2", "#dc2626"),
    "receptor": ("#f0fdf4", "#15803d"),
    "protein": ("#eef2ff", "#3730a3"),
    "kinase": ("#eef2ff", "#3730a3"),
    "enzyme": ("#eef2ff", "#4338ca"),
    "gene": ("#fefce8", "#a16207"),
    "promoter": ("#fefce8", "#a16207"),
    "rna": ("#ecfeff", "#0891b2"),
    "mrna": ("#ecfeff", "#0891b2"),
    "mirna": ("#ecfeff", "#0891b2"),
    "lncrna": ("#ecfeff", "#0891b2"),
    "pathway": ("#f0f9ff", "#0369a1"),
    "process": ("#f0f9ff", "#0369a1"),
    "phenotype": ("#f0f9ff", "#0369a1"),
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
        grp_sub_rows: dict[str, list[list[dict]]] = {}
        grp_dims: dict[str, tuple[float, float]] = {}
        max_box_w = 240.0
        for g in order:
            ents = groups[g]
            nw = group_node_w[g]
            sub_rows = sugiyama_intra_group(ents, relationships)
            grp_sub_rows[g] = sub_rows
            max_cols = max((len(sr) for sr in sub_rows), default=1)
            n_sr = max(1, len(sub_rows))
            bw = max_cols * nw + max(0, max_cols - 1) * (INTRA_GAP_X * 0.85) + 2 * GROUP_PAD
            bh = n_sr * NODE_H + max(0, n_sr - 1) * GAP_Y + 2 * GROUP_PAD
            grp_dims[g] = (float(bw), float(bh))
            max_box_w = max(max_box_w, float(bw))

        global_row = 0
        for g in order:
            sub_rows = grp_sub_rows[g]
            nw = group_node_w[g]
            bw, bh = grp_dims[g]
            box_w = max(bw, max_box_w)
            for sr_idx, sr in enumerate(sub_rows):
                sr_w = len(sr) * nw + max(0, len(sr) - 1) * (INTRA_GAP_X * 0.85)
                sr_left = float(MARGIN) + (box_w - sr_w) / 2.0
                cy = cur_y + GROUP_PAD + sr_idx * (NODE_H + GAP_Y) + NODE_H / 2.0
                for c_idx, e in enumerate(sr):
                    cx = sr_left + c_idx * (nw + INTRA_GAP_X * 0.85) + nw / 2.0
                    eid = e["entity_id"]
                    positions[eid] = (cx, cy)
                    node_sizes[eid] = (nw, NODE_H)
                    node_col_idx[eid] = global_row
                global_row += 1
            group_boxes[g] = (float(MARGIN), cur_y, box_w, bh)
            cur_y += bh + GAP_Y * 1.15
        width = float(MARGIN) + max_box_w + float(MARGIN)
        height = cur_y - GAP_Y * 1.15 + MARGIN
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
    etype = str(entity.get("type") or "").strip().lower()
    base_fill, base_stroke = TYPE_STYLE.get(etype, ("#eef3fb", "#3a6ea5"))
    for field in ("group", "type", "role", "entity_id"):
        val = entity.get(field)
        if val and str(val).strip().lower() in legend_map:
            base_stroke = legend_map[str(val).strip().lower()]
            base_fill = "#f8fafc"
            break
    if entity.get("fill"):
        base_fill = str(entity["fill"])
    elif entity.get("color") and not entity.get("stroke"):
        base_fill = str(entity["color"])
    if entity.get("stroke"):
        base_stroke = str(entity["stroke"])
    return base_fill, base_stroke


def render_node_shape(etype: str, x: float, y: float, nw: int, nh: int, fill_c: str, stroke_c: str, role: str = "") -> str:
    if etype in ("molecule", "ligand"):
        return f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="{nh // 2}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.8"/>'
    if etype == "receptor" or role.lower() == "receptor":
        return (
            f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="6" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.8"/>'
            f'<line x1="{int(x + 8)}" y1="{int(y)}" x2="{int(x + 8)}" y2="{int(y + nh)}" stroke="{esc(stroke_c)}" stroke-width="1.4"/>'
            f'<line x1="{int(x + nw - 8)}" y1="{int(y)}" x2="{int(x + nw - 8)}" y2="{int(y + nh)}" stroke="{esc(stroke_c)}" stroke-width="1.4"/>'
        )
    if etype in ("gene", "promoter"):
        d = 10
        pts = f"{int(x+d)},{int(y)} {int(x+nw)},{int(y)} {int(x+nw-d)},{int(y+nh)} {int(x)},{int(y+nh)}"
        # Classic transcription start site (TSS) bent promoter arrow above gene box
        tss_x = int(x + 16)
        tss_y0 = int(y)
        tss_y1 = int(y - 12)
        tss_x1 = int(x + 34)
        tss = (
            f'<path d="M{tss_x},{tss_y0} L{tss_x},{tss_y1} L{tss_x1},{tss_y1}" '
            f'fill="none" stroke="{esc(stroke_c)}" stroke-width="1.6" marker-end="url(#arrow)"/>'
        )
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.8"/>{tss}'
    if etype in ("step", "condition"):
        d = 12
        pts = f"{int(x+d)},{int(y)} {int(x+nw-d)},{int(y)} {int(x+nw)},{int(y+nh/2)} {int(x+nw-d)},{int(y+nh)} {int(x+d)},{int(y+nh)} {int(x)},{int(y+nh/2)}"
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>'
    if etype in ("rna", "mrna", "mirna", "lncrna"):
        # RNA / transcript capsule with subtle 5'->3' base underline
        return (
            f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="12" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>'
            f'<line x1="{int(x + 12)}" y1="{int(y + nh - 5)}" x2="{int(x + nw - 12)}" y2="{int(y + nh - 5)}" stroke="{esc(stroke_c)}" stroke-width="1.2" stroke-dasharray="4,2"/>'
        )
    if etype in ("inhibitor", "drug"):
        # Octagon pill for pharmacological inhibitor / drug
        d = 9
        pts = (
            f"{int(x+d)},{int(y)} {int(x+nw-d)},{int(y)} {int(x+nw)},{int(y+d)} {int(x+nw)},{int(y+nh-d)} "
            f"{int(x+nw-d)},{int(y+nh)} {int(x+d)},{int(y+nh)} {int(x)},{int(y+nh-d)} {int(x)},{int(y+d)}"
        )
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.8"/>'
    if etype in ("metabolite", "ion", "small_molecule"):
        # Chamfered diamond-pill for small metabolites / ions
        d = 14
        pts = f"{int(x+d)},{int(y)} {int(x+nw-d)},{int(y)} {int(x+nw)},{int(y+nh/2)} {int(x+nw-d)},{int(y+nh)} {int(x+d)},{int(y+nh)} {int(x)},{int(y+nh/2)}"
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>'
    if etype in ("pathway", "process", "phenotype"):
        # Double-bordered outcome banner
        return (
            f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="10" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.8"/>'
            f'<rect x="{int(x+3)}" y="{int(y+3)}" width="{int(nw-6)}" height="{int(nh-6)}" rx="7" fill="none" stroke="{esc(stroke_c)}" stroke-width="0.9"/>'
        )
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


def sbgn_class_for_entity(entity: dict) -> str:
    """Best-effort SBGN Process Description class annotation; not an SBGN-ML claim."""
    explicit = entity.get("sbgn_class")
    if explicit:
        return str(explicit)
    typ = str(entity.get("type") or "").strip().lower()
    mapping = {
        "protein": "macromolecule", "kinase": "macromolecule", "enzyme": "macromolecule",
        "receptor": "macromolecule", "complex": "complex", "gene": "nucleic acid feature",
        "promoter": "nucleic acid feature", "rna": "nucleic acid feature",
        "mrna": "nucleic acid feature", "mirna": "nucleic acid feature",
        "lncrna": "nucleic acid feature", "molecule": "simple chemical",
        "ligand": "simple chemical", "metabolite": "simple chemical", "ion": "simple chemical",
        "small_molecule": "simple chemical", "drug": "simple chemical",
        "inhibitor": "simple chemical", "phenotype": "phenotype",
        "process": "process", "step": "process", "measurement": "unit of information",
        "organelle": "compartment", "cell": "compartment",
    }
    return mapping.get(typ, "unspecified entity")


def build_svg(data: dict) -> str:
    res = data.get("result") or {}
    entities = [dict(e, entity_id=e.get("entity_id") or e.get("id") or f"E{idx}") for idx, e in enumerate(res.get("entities") or [], 1)]
    relationships = res.get("relationships") or []
    legend = res.get("legend_mapping") or []
    layout_meta = res.get("layout") or {}
    title = (res.get("title") or "").strip()
    direction_flow = (layout_meta.get("direction_flow") or "left_to_right").strip()

    ent_by_id = {e.get("entity_id"): e for e in entities if e.get("entity_id")}

    # 构建嵌套 containment 树：parent_id -> [child_id, ...]
    containment_children: dict[str, list[str]] = {}
    child_to_parent: dict[str, str] = {}
    for r in relationships:
        if r.get("rel_type") == "containment":
            pid, cid = r.get("from"), r.get("to")
            if pid in ent_by_id and cid in ent_by_id and pid != cid:
                containment_children.setdefault(pid, [])
                if cid not in containment_children[pid]:
                    containment_children[pid].append(cid)
                child_to_parent[cid] = pid

    # 将父容器的 group 继承给未显式分组的子节点，保证子节点留在同一亚细胞分区内实现真嵌套
    def root_group(eid: str, seen: set[str] | None = None) -> str:
        seen = seen or set()
        if eid in seen:
            return ""
        seen.add(eid)
        g = (ent_by_id[eid].get("group") or "").strip()
        if g:
            return g
        if eid in child_to_parent:
            return root_group(child_to_parent[eid], seen)
        return ""

    for eid, e in ent_by_id.items():
        if not (e.get("group") or "").strip():
            rg = root_group(eid)
            if rg:
                e["group"] = rg
            elif eid in child_to_parent:
                pe = ent_by_id[child_to_parent[eid]]
                e["group"] = pe.get("label") or pe.get("entity_id")

    # 仅对叶子实体（非父容器）做节点网格布局，父容器随后包裹其全部子孙节点
    container_ids = set(containment_children.keys())
    layout_entities = [e for e in entities if e.get("entity_id") not in container_ids]
    # 按父容器聚类排序，使同容器子节点在列内相邻
    layout_entities.sort(key=lambda e: (child_to_parent.get(e["entity_id"], ""), e["entity_id"]))

    # 将指向/源自父容器的关系映射到其叶子子节点，使容器及其子节点在拓扑分层中处于正确上下游位置
    layout_rels = []
    for r in relationships:
        if r.get("rel_type") == "containment":
            layout_rels.append(r)
            continue
        fu, tv = r.get("from"), r.get("to")
        f_list = containment_children.get(fu, [fu]) if fu in container_ids else [fu]
        t_list = containment_children.get(tv, [tv]) if tv in container_ids else [tv]
        for ff in f_list:
            for tt in t_list:
                layout_rels.append(dict(r, **{"from": ff, "to": tt}))

    groups = group_entities(layout_entities)
    hierarchy = layout_meta.get("hierarchy") or None
    top_margin = 92 if title else 66
    positions, node_sizes, node_col_idx, group_boxes, group_order, width, height = layout_graph(
        groups, layout_rels, hierarchy, direction_flow, top_margin
    )

    # 递归计算嵌套父容器的包围盒（支持 2+ 层嵌套）
    container_boxes: dict[str, tuple[float, float, float, float]] = {}

    def compute_container_box(pid: str, depth: int = 0) -> tuple[float, float, float, float] | None:
        if pid in container_boxes:
            return container_boxes[pid]
        if depth > 8:
            return None
        c_boxes = []
        for cid in containment_children.get(pid, []):
            if cid in container_ids:
                sub = compute_container_box(cid, depth + 1)
                if sub:
                    c_boxes.append(sub)
            elif cid in positions:
                cx, cy = positions[cid]
                cw, ch = node_sizes[cid]
                c_boxes.append((cx - cw / 2.0, cy - ch / 2.0, cw, ch))
        if not c_boxes:
            return None
        pad_x, pad_top, pad_bot = 14.0, 26.0, 14.0
        min_x = min(b[0] for b in c_boxes) - pad_x
        min_y = min(b[1] for b in c_boxes) - pad_top
        max_x = max(b[0] + b[2] for b in c_boxes) + pad_x
        max_y = max(b[1] + b[3] for b in c_boxes) + pad_bot
        box = (min_x, min_y, max_x - min_x, max_y - min_y)
        container_boxes[pid] = box
        positions[pid] = (min_x + box[2] / 2.0, min_y + box[3] / 2.0)
        node_sizes[pid] = (int(box[2]), int(box[3]))
        return box

    for pid in sorted(container_ids):
        compute_container_box(pid)

    # 扩大外层亚细胞 group_box 以完整包住内部嵌套容器
    for g, (gx, gy, gw, gh) in list(group_boxes.items()):
        g_members = [e["entity_id"] for e in entities if (e.get("group") or "default").strip() == g]
        for mid in g_members:
            if mid in container_boxes:
                bx, by, bw, bh = container_boxes[mid]
                nx0 = min(gx, bx - 10.0)
                ny0 = min(gy, by - 14.0)
                nx1 = max(gx + gw, bx + bw + 10.0)
                ny1 = max(gy + gh, by + bh + 10.0)
                gx, gy, gw, gh = nx0, ny0, nx1 - nx0, ny1 - ny0
        group_boxes[g] = (gx, gy, gw, gh)
        width = max(width, gx + gw + MARGIN)
        height = max(height, gy + gh + MARGIN)

    if legend:
        width = max(width, 460)

    legend_cmap = build_legend_color_map(legend)

    # 先构建分组、嵌套容器、节点、边，记录最大 y 坐标后再回填最终画布高度与图例位置
    body_parts: list[str] = []

    if title:
        body_parts.append(
            f'<text x="{int(width / 2)}" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">{esc(title)}</text>'
        )

    body_parts.append('<g id="groups">')
    for g in group_order:
        if g == "default":
            continue
        x, y, w, h = group_boxes[g]
        g_fill, g_stroke = group_box_style(g)
        glow = g.lower()
        if "membrane" in glow or "膜" in g or "lipid" in glow:
            # Phospholipid bilayer compartment: soft bilayer band + polar head beads along top & bottom edges
            body_parts.append(f'<rect x="{int(x)}" y="{int(y)}" width="{int(w)}" height="{int(h)}" rx="10" fill="{g_fill}" fill-opacity="0.45" stroke="{g_stroke}" stroke-width="1.6"/>')
            body_parts.append(f'<rect x="{int(x + 2)}" y="{int(y + 2)}" width="{int(max(4, w - 4))}" height="{int(max(4, h - 4))}" rx="8" fill="none" stroke="{g_stroke}" stroke-width="0.9" stroke-opacity="0.7"/>')
            step_bx = 12
            for bx in range(int(x + 10), int(x + w - 8), step_bx):
                body_parts.append(f'<circle cx="{bx}" cy="{int(y)}" r="2.8" fill="#86efac" stroke="#16a34a" stroke-width="0.8"/>')
                body_parts.append(f'<circle cx="{bx}" cy="{int(y + h)}" r="2.8" fill="#86efac" stroke="#16a34a" stroke-width="0.8"/>')
        elif "nucleus" in glow or "核" in g:
            # Double-membrane nuclear envelope
            body_parts.append(f'<rect x="{int(x)}" y="{int(y)}" width="{int(w)}" height="{int(h)}" rx="14" fill="{g_fill}" fill-opacity="0.55" stroke="{g_stroke}" stroke-width="1.8" stroke-dasharray="10,4"/>')
            body_parts.append(f'<rect x="{int(x + 4)}" y="{int(y + 4)}" width="{int(max(4, w - 8))}" height="{int(max(4, h - 8))}" rx="11" fill="none" stroke="{g_stroke}" stroke-width="1.1" stroke-dasharray="10,4"/>')
        else:
            body_parts.append(f'<rect x="{int(x)}" y="{int(y)}" width="{int(w)}" height="{int(h)}" rx="10" fill="{g_fill}" fill-opacity="0.55" stroke="{g_stroke}" stroke-width="1.3" stroke-dasharray="5,3"/>')
        body_parts.append(f'<text x="{int(x + 12)}" y="{int(y - 8)}" font-size="12" font-weight="bold" fill="#475569" stroke="none">{esc(g)}</text>')
    # 渲染嵌套 containment 子容器
    for pid, (bx, by, bw, bh) in container_boxes.items():
        pe = ent_by_id[pid]
        fill_c, stroke_c = resolve_node_style(pe, legend_cmap)
        plabel = str(pe.get("label") or pid)
        body_parts.append(f'<g id="node-{esc(pid)}">')
        body_parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="8" fill="{fill_c}" fill-opacity="0.35" stroke="{stroke_c}" stroke-width="1.5" stroke-dasharray="4,2"/>')
        body_parts.append(f'<text id="label-{esc(pid)}" x="{bx + 10:.1f}" y="{by + 16:.1f}" font-size="11.5" font-weight="bold" fill="#1e293b" stroke="none">{esc(plabel)}</text>')
        body_parts.append("</g>")
    body_parts.append("</g>")

    body_parts.append('<g id="nodes">')
    for e in layout_entities:
        eid = e.get("entity_id")
        pos = positions.get(eid)
        if pos is None:
            continue
        cx, cy = pos
        nw, nh = node_sizes[eid]
        sc_raw = e.get("size_scale")
        if isinstance(sc_raw, (int, float)) and not isinstance(sc_raw, bool):
            sc = max(0.8, min(1.4, float(sc_raw)))
            nw, nh = int(round(nw * sc)), int(round(nh * sc))
        x, y = cx - nw / 2.0, cy - nh / 2.0
        label = str(e.get("label") or eid)
        etype = str(e.get("type") or "").strip().lower()
        fill_c, stroke_c = resolve_node_style(e, legend_cmap)
        lines = wrap_label(label, max_equiv=max(10.0, (nw - 24) / 11.5))
        data_attrs = f' data-entity-type="{esc(etype)}" data-sbgn-class="{esc(sbgn_class_for_entity(e))}"'
        if e.get("evidence_refs"):
            evrefs = e.get("evidence_refs")
            evrefs = ",".join(str(x) for x in evrefs) if isinstance(evrefs, list) else str(evrefs)
            data_attrs += f' data-evidence-refs="{esc(evrefs)}"'
        if e.get("compartment"):
            data_attrs += f' data-compartment="{esc(str(e["compartment"]))}"'
        if e.get("source_ref"):
            data_attrs += f' data-source="{esc(str(e["source_ref"]))}"'
        if e.get("species"):
            data_attrs += f' data-species="{esc(str(e["species"]))}"'
        if e.get("synonyms"):
            syn_val = ",".join(str(s) for s in e["synonyms"]) if isinstance(e["synonyms"], list) else str(e["synonyms"])
            data_attrs += f' data-synonyms="{esc(syn_val)}"'
        is_italic = bool(e.get("italic")) or etype in ("gene", "promoter", "mrna", "mirna", "lncrna")
        font_style = ' font-style="italic"' if is_italic else ""
        body_parts.append(f'<g id="node-{esc(eid)}"{data_attrs}>')
        body_parts.append(render_node_shape(etype, x, y, nw, nh, fill_c, stroke_c, str(e.get("role") or "")))
        if len(lines) == 1:
            body_parts.append(f'<text id="label-{esc(eid)}" x="{int(cx)}" y="{int(cy + 5)}" text-anchor="middle" font-size="13" font-weight="500"{font_style} fill="#0f172a">{esc(lines[0])}</text>')
        else:
            body_parts.append(
                f'<text id="label-{esc(eid)}" x="{int(cx)}" y="{int(cy - 2)}" text-anchor="middle" font-size="12" font-weight="500"{font_style} fill="#0f172a">'
                f'<tspan x="{int(cx)}" dy="0">{esc(lines[0])}</tspan>'
                f'<tspan x="{int(cx)}" dy="14">{esc(lines[1])}</tspan></text>'
            )
        badge = str(e.get("badge") or e.get("ptm") or "").strip()
        if badge:
            bx, by = int(x + nw - 4), int(y + 2)
            body_parts.append(f'<circle cx="{bx}" cy="{by}" r="10" fill="#facc15" stroke="#854d0e" stroke-width="1.3"/>')
            body_parts.append(f'<text id="badge-{esc(eid)}" x="{bx}" y="{by + 4}" text-anchor="middle" font-size="10" font-weight="bold" fill="#422006">{esc(badge)}</text>')
        body_parts.append("</g>")
    body_parts.append("</g>")

    # 构建障碍物包围盒（排除父容器自身避免误判内部连线）
    leaf_ids = {e["entity_id"] for e in layout_entities}
    obs_boxes_shapely = {}
    if HAS_SHAPELY:
        for oid in leaf_ids:
            if oid in positions:
                opos = positions[oid]
                ow, oh = node_sizes[oid]
                obs_boxes_shapely[oid] = _shapely_box(
                    opos[0] - ow / 2.0 - 14, opos[1] - oh / 2.0 - 14,
                    opos[0] + ow / 2.0 + 14, opos[1] + oh / 2.0 + 14,
                )

    def quad_hits_any_node(sx: float, sy: float, cx_m: float, cy_m: float, tx: float, ty: float, fid: str, tid: str) -> bool:
        pts = []
        for k in range(1, 32):
            t_v = k / 32.0
            mt = 1.0 - t_v
            pts.append((
                mt * mt * sx + 2 * mt * t_v * cx_m + t_v * t_v * tx,
                mt * mt * sy + 2 * mt * t_v * cy_m + t_v * t_v * ty,
            ))
        if HAS_SHAPELY:
            line = _ShapelyLine(pts)
            for oid, box in obs_boxes_shapely.items():
                if oid not in (fid, tid) and line.intersects(box):
                    return True
            return False
        for px, py in pts:
            for oid in leaf_ids:
                if oid in (fid, tid) or oid not in positions:
                    continue
                opos = positions[oid]
                ow, oh = node_sizes[oid]
                if (opos[0] - ow / 2.0 - 14) <= px <= (opos[0] + ow / 2.0 + 14) and (opos[1] - oh / 2.0 - 14) <= py <= (opos[1] + oh / 2.0 + 14):
                    return True
        return False

    # 统计同一节点对间的多重边/双向反馈边，做对称通道分离
    pair_totals: dict[frozenset[str], int] = {}
    for r in relationships:
        if r.get("rel_type") != "containment" and r.get("from") and r.get("to"):
            k = frozenset((r["from"], r["to"]))
            pair_totals[k] = pair_totals.get(k, 0) + 1
    pair_seen: dict[frozenset[str], int] = {}

    body_parts.append('<g id="edges" stroke-width="1.7" fill="none">')
    bypass_lane = 0
    cross_lane = 0
    max_drawn_y = height - MARGIN
    max_drawn_x = width - MARGIN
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
        style = ARROW_STYLE.get(rel_type, "none")
        if rel_type in ("activation", "phosphorylation", "ubiquitination", "acetylation",
                        "methylation", "sumoylation", "catalysis", "recruitment",
                        "transcription", "translation", "expression", "translocation",
                        "transport", "import", "export", "secretion", "degradation",
                        "cleavage", "maturation", "conversion", "production", "consumption",
                        "causal", "upstream_downstream", "temporal", "positive_regulation", "dissociation") and direction not in ("A->B", "A<->B"):
            style = "none"
        elif rel_type in ("inhibition", "repression", "negative_regulation") and direction != "A-|B":
            style = "none"
        elif rel_type in ("binding", "association", "co_localization", "parallel") and direction not in ("A--B", "A<->B"):
            style = "none"
        stroke_col = str(r.get("color")) if r.get("color") else ("#b91c1c" if style == "bar" else "#1e293b")
        marker_end = "" if style == "none" else f' marker-end="url(#{style})"'
        marker_start = ' marker-start="url(#arrow-start)"' if direction == "A<->B" and style != "none" else ""
        ev_str = str(r.get("evidence_strength") or "").strip().lower()
        is_inferred = (r.get("origin") == "inferred") or (ev_str in ("proposed", "low", "uncertain", "inferred"))
        if rel_type in ("binding",):
            dash = ' stroke-dasharray="3,3"'
        elif rel_type in ("transcription", "expression", "translocation", "transport") or is_inferred:
            dash = ' stroke-dasharray="6,3"'
        elif rel_type in ("degradation", "cleavage"):
            dash = ' stroke-dasharray="4,2"'
        elif rel_type == "parallel":
            dash = ' stroke-dasharray="1.5,4"'
        else:
            dash = ""
        sw_raw = r.get("stroke_width") or r.get("weight")
        sw_attr = ""
        if isinstance(sw_raw, (int, float)) and not isinstance(sw_raw, bool):
            sw_val = max(1.0, min(4.2, float(sw_raw)))
            sw_attr = f' stroke-width="{sw_val:.2f}"'
        op_attr = ' stroke-opacity="0.78"' if is_inferred else ""
        rid_attr = f' id="edge-{esc(r.get("rel_id") or "")}"' if r.get("rel_id") else ""
        rid_attr += f' data-rel-type="{esc(str(rel_type or ""))}"'
        if r.get("source_ref"):
            rid_attr += f' data-source="{esc(str(r["source_ref"]))}"'
        if r.get("evidence_refs"):
            evrefs = r.get("evidence_refs")
            evrefs = ",".join(str(x) for x in evrefs) if isinstance(evrefs, list) else str(evrefs)
            rid_attr += f' data-evidence-refs="{esc(evrefs)}"'
        if r.get("context"):
            rid_attr += f' data-context="{esc(str(r["context"]))}"'
        if r.get("origin"):
            rid_attr += f' data-origin="{esc(str(r["origin"]))}"'
        rid_attr += sw_attr + op_attr

        pk = frozenset((fid, tid))
        p_idx = pair_seen.get(pk, 0)
        pair_seen[pk] = p_idx + 1
        is_multi_pair = pair_totals.get(pk, 1) > 1

        same_col = abs(f[0] - t[0]) < 10.0
        far_vert = abs(f[1] - t[1]) > (NODE_H + GAP_Y + 8)
        col_span = abs(node_col_idx.get(fid, 0) - node_col_idx.get(tid, 0))
        hits_other = any(
            oid in leaf_ids and oid not in (fid, tid) and segment_hits_rect(f, t, positions[oid][0], positions[oid][1], node_sizes[oid][0], node_sizes[oid][1])
            for oid in leaf_ids if oid in positions
        )
        is_backward = f[0] > t[0] + 10.0

        t2b_feedback = direction_flow == "top_to_bottom" and (f[1] > t[1] + 10.0 or (col_span >= 2 and hits_other))
        if (same_col and far_vert and direction_flow != "top_to_bottom") or t2b_feedback:
            sx, sy = f[0] + fw / 2.0 + 2.0, f[1]
            tx, ty = t[0] + tw / 2.0 + 4.0, t[1]
            y_lo, y_hi = min(sy, ty) - 20.0, max(sy, ty) + 20.0
            max_obs_x = max(sx, tx)
            for oid in leaf_ids:
                if oid not in (fid, tid) and oid in positions:
                    ox, oy = positions[oid]
                    ow, oh = node_sizes[oid]
                    if y_lo <= oy <= y_hi:
                        max_obs_x = max(max_obs_x, ox + ow / 2.0)
            ctrl_x = max_obs_x + 42.0 + bypass_lane * 24.0
            bypass_lane += 1
            body_parts.append(
                f'<path{rid_attr} d="M {sx:.1f},{sy:.1f} C {ctrl_x:.1f},{sy:.1f} {ctrl_x:.1f},{ty:.1f} {tx:.1f},{ty:.1f}" '
                f'stroke="{stroke_col}"{dash}{marker_start}{marker_end}/>'
            )
            mx, my = ctrl_x - 6.0, (sy + ty) / 2.0
            max_drawn_y = max(max_drawn_y, sy, ty)
            max_drawn_x = max(max_drawn_x, ctrl_x + 24.0)
        elif (col_span >= 2 or hits_other or is_backward or (is_multi_pair and p_idx > 0)) and direction_flow != "top_to_bottom":
            cx_mid = (f[0] + t[0]) / 2.0
            candidates = []
            for delta in (58.0, 105.0, 155.0):
                if is_backward or f[1] > t[1] + 20.0:
                    candidates.append(("bottom", max(f[1] + fh / 2.0, t[1] + th / 2.0) + delta + cross_lane * 14.0))
                    candidates.append(("top", max(46.0, min(f[1] - fh / 2.0, t[1] - th / 2.0) - delta - cross_lane * 14.0)))
                else:
                    candidates.append(("top", max(46.0, min(f[1] - fh / 2.0, t[1] - th / 2.0) - delta - cross_lane * 14.0)))
                    candidates.append(("bottom", max(f[1] + fh / 2.0, t[1] + th / 2.0) + delta + cross_lane * 14.0))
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
                arc_y = max(46.0, min(sy_c, ty_c) - 65.0 - cross_lane * 16.0)
            else:
                sx_c, sy_c, arc_y, tx_c, ty_c = chosen
            cross_lane += 1
            body_parts.append(
                f'<path{rid_attr} d="M {sx_c:.1f},{sy_c:.1f} Q {cx_mid:.1f},{arc_y:.1f} {tx_c:.1f},{ty_c:.1f}" '
                f'stroke="{stroke_col}"{dash}{marker_start}{marker_end}/>'
            )
            mx, my = cx_mid, (0.25 * sy_c + 0.5 * arc_y + 0.25 * ty_c)
            max_drawn_y = max(max_drawn_y, sy_c, ty_c, my + 12.0)
        else:
            sx, sy = clip_to_rect_edge(f[0], f[1], fw, fh, t[0], t[1], pad=2.0)
            tx, ty = clip_to_rect_edge(t[0], t[1], tw, th, f[0], f[1], pad=4.0)
            body_parts.append(
                f'<line{rid_attr} x1="{sx:.1f}" y1="{sy:.1f}" x2="{tx:.1f}" y2="{ty:.1f}" '
                f'stroke="{stroke_col}"{dash}{marker_start}{marker_end}/>'
            )
            mx, my = (sx + tx) / 2.0, (sy + ty) / 2.0
            max_drawn_y = max(max_drawn_y, sy, ty)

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
            lbl_id_attr = f' id="label-edge-{esc(r.get("rel_id") or "")}"' if r.get("rel_id") else ""
            body_parts.append(
                f'<rect x="{mx - lw / 2:.1f}" y="{my - 14:.1f}" width="{lw}" height="16" rx="3" fill="#ffffff" fill-opacity="0.94" stroke="none"/>'
            )
            body_parts.append(
                f'<text{lbl_id_attr} x="{mx:.1f}" y="{my - 2:.1f}" font-size="11" fill="#334155" stroke="none" text-anchor="middle">{esc(lbl)}</text>'
            )
            max_drawn_y = max(max_drawn_y, my + 8.0)
            max_drawn_x = max(max_drawn_x, mx + lw / 2.0 + 10.0)
    body_parts.append("</g>")

    width = max(width, max_drawn_x + MARGIN)

    if legend:
        lg_y = max(int(height), int(max_drawn_y + 18))
        final_height = lg_y + 46
        body_parts.append(f'<g id="legend" transform="translate({MARGIN},{lg_y})">')
        cur_lx = 12
        items_svg = []
        for lg in legend:
            color = lg.get("color") or "#3a6ea5"
            shape = lg.get("shape") or "circle"
            lbl_txt = str(lg.get("label") or lg.get("data_key") or "")
            lg_sw = lg.get("stroke_width")
            lg_sw_val = max(1.2, min(4.0, float(lg_sw))) if isinstance(lg_sw, (int, float)) else 2.0
            if shape == "square":
                items_svg.append(f'<rect x="{cur_lx}" y="10" width="11" height="11" fill="{esc(color)}"/>')
            elif shape in ("arrow", "dashed_arrow", "line"):
                lg_dash = ' stroke-dasharray="4,2"' if shape == "dashed_arrow" else ""
                items_svg.append(f'<line x1="{cur_lx}" y1="15" x2="{cur_lx + 14}" y2="15" stroke="{esc(color)}" stroke-width="{lg_sw_val:.1f}"{lg_dash}/>')
            elif shape == "blunt":
                items_svg.append(f'<line x1="{cur_lx}" y1="15" x2="{cur_lx + 10}" y2="15" stroke="{esc(color)}" stroke-width="2"/><line x1="{cur_lx + 10}" y1="10" x2="{cur_lx + 10}" y2="20" stroke="{esc(color)}" stroke-width="2.2"/>')
            else:
                items_svg.append(f'<circle cx="{cur_lx + 5}" cy="15" r="5" fill="{esc(color)}"/>')
            items_svg.append(f'<text x="{cur_lx + 18}" y="19" font-size="12" fill="#0f172a">{esc(lbl_txt)}</text>')
            cur_lx += 24 + int(equiv_len(lbl_txt) * 12) + 20
        lg_w = max(200, min(int(width) - 2 * MARGIN, cur_lx))
        body_parts.append(f'<rect x="0" y="0" width="{lg_w}" height="30" rx="5" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1"/>')
        body_parts.extend(items_svg)
        body_parts.append("</g>")
    else:
        final_height = max(int(height), int(max_drawn_y + 24))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(width)}" height="{int(final_height)}" '
        f'viewBox="0 0 {int(width)} {int(final_height)}" font-family="Arial, Helvetica, sans-serif" font-size="14">',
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
        f'<rect id="canvas-background" x="0" y="0" width="{int(width)}" height="{int(final_height)}" fill="#ffffff"/>',
    ] + body_parts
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
