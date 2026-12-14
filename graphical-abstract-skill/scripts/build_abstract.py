#!/usr/bin/env python3
"""确定性单页图形摘要合成器（Graphical Abstract）。

把「问题 → 方法 → 结果 → 结论」四要素渲染为一张可编辑、可溯源、可复现的
单页 SVG。主框架（标题 / 面板 / 文字 / 图例）全部使用 Python 标准库直接生成
<text>/<rect>/<circle> 等矢量元素，保证两次运行 byte-identical（零随机、零时间戳、
零外部布局引擎）。迷你数据图同样用纯标准库绘制，保留 <text> 可编辑与 data-source
溯源属性。

布局与绘图原语复用自 bio-pathway-skill-v2/scripts/build_svg.py：
- Sugiyama 拓扑分层 + Barycenter 重心交叉最小化（方法面板迷你机制图）；
- 生物医学语义形状（molecule/receptor/gene/protein/...）与箭头语义（ARROW_STYLE）；
- _CTRL_RE 控制字符过滤、CJK 字体族回退、类型守卫。
数据图数值工具（nice_ticks / fmt / 误差 / point_tag 溯源标签）复用自
data-chart-skill-v3/scripts/build_chart.py 的纯标准库实现。

用法:
  python scripts/build_abstract.py --result /app/output/result.json -o /app/output/abstract.svg
"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

# ---------------------------------------------------------------------------
# 常量（全部固定，保证确定性）
# ---------------------------------------------------------------------------

# Okabe-Ito 色盲安全调色板（视觉通道确定性映射）
OKABE_ITO = [
    "#E69F00",
    "#56B4E9",
    "#009E73",
    "#F0E442",
    "#0072B2",
    "#D55E00",
    "#CC79A7",
]

# 字号层级：title > header > body > annotation
FONT_TITLE = 20.0
FONT_HEADER = 15.0
FONT_BODY = 12.5
FONT_ANNOT = 10.0

# 版式常量（px）
LINE_H = 18.0          # 正文行高
BULLET_INDENT = 14.0   # 要点圆点缩进
BULLET_GAP = 8.0       # 要点之间额外留白
MAX_BODY_W = 340.0     # 面板正文最大宽度（超出换行/等比缩放）
MAX_BODY_H = 300.0     # 面板正文最大高度（超出等比缩放）
CHART_W = 330.0        # 迷你数据图自然宽度
CHART_PLOT_H = 150.0   # 迷你数据图绘图区自然高度
HEADER_H = 26.0        # 面板标题带高度
PAD_X = 14.0           # 面板左右内边距
PAD_Y = 10.0           # 面板上下内边距
FOOTER_H = 14.0        # 面板底部来源注记带
MARGIN = 36.0          # 画布外边距
GAP_X = 30.0           # 面板横向间距
GAP_Y = 18.0           # 面板纵向间距
TITLE_TOP = 46.0       # 标题下方、面板区起始 y（无标题时 = MARGIN）
LEGEND_LINE_H = 22.0   # 图例行高
LEGEND_TOP_PAD = 16.0  # 图例与面板区之间的额外留白

# 迷你机制图常量（布局层）
MINI_NODE_W = 96.0
MINI_NODE_H = 32.0
MINI_INTRA_GAP = 26.0
MINI_GROUP_GAP = 30.0
MINI_GAP_Y = 18.0
MINI_GROUP_PAD = 12.0
MINI_MARGIN = 16.0

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

ROLE_ORDER = ("question", "method", "result", "conclusion")

ROLE_META = {
    "question": {"color": "#0072B2", "glyph": "?"},
    "method": {"color": "#009E73", "glyph": "M"},
    "result": {"color": "#E69F00", "glyph": "R"},
    "conclusion": {"color": "#CC79A7", "glyph": "√"},
}
DEFAULT_ROLE_META = {"color": "#94a3b8", "glyph": "•"}

def load_palette_theme(palette_spec: str | int | None) -> dict | None:
    """Load curated journal palette from references/palettes.json by ID or atlas_number (1-11)."""
    if not palette_spec:
        return None
    spec = str(palette_spec).strip().lower()
    if not spec or spec in ("default", "okabe-ito"):
        return None
    pjson = Path(__file__).resolve().parent.parent / "references" / "palettes.json"
    if not pjson.exists():
        return None
    try:
        data = json.loads(pjson.read_text(encoding="utf-8"))
    except Exception:
        return None
    palettes = data.get("palettes") or {}
    entry = palettes.get(spec)
    if entry is None and spec.isdigit():
        num = int(spec)
        for pid, cand in palettes.items():
            if cand.get("atlas_number") == num:
                entry = cand
                spec = pid
                break
    if not isinstance(entry, dict):
        return None

    gr = entry.get("gradient_roles") or {}
    sr = entry.get("solid_roles") or {}
    da = entry.get("data_accents") or {}

    def _stop(role_name: str, idx: int, fallback: str) -> str:
        stops = (gr.get(role_name) or {}).get("stops") or []
        if not stops:
            return fallback
        return stops[idx].get("color", fallback)

    role_colors = {
        "question": _stop("header-left", 0, "#0072B2"),
        "method": _stop("header-middle", 0, "#009E73"),
        "result": _stop("header-right", 0, "#E69F00"),
        "conclusion": sr.get("highlight") or _stop("header-right", -1, "#CC79A7"),
    }
    role_fills = {
        "question": _stop("left-wash", 0, "#ffffff"),
        "method": _stop("mid-wash", 0, "#ffffff"),
        "result": _stop("right-wash", 0, "#ffffff"),
        "conclusion": _stop("conclusion-wash", 0, _stop("right-wash", -1, "#ffffff")),
    }
    chart_colors = [
        c for c in (da.get("primary"), da.get("comparator"), da.get("secondary"), sr.get("highlight"))
        if isinstance(c, str) and c.startswith("#")
    ]
    for c in OKABE_ITO:
        if c not in chart_colors:
            chart_colors.append(c)

    return {
        "id": spec,
        "role_colors": role_colors,
        "role_fills": role_fills,
        "panel_rule": sr.get("panel-rule", "#cbd5e1"),
        "chart_colors": chart_colors,
    }


# 关系类型 → 箭头语义（复用 bio-pathway）
ARROW_STYLE = {
    "activation": "arrow", "phosphorylation": "arrow", "modification": "arrow",
    "catalysis": "arrow", "ubiquitination": "arrow", "recruitment": "arrow",
    "transcription": "arrow", "expression": "arrow", "translocation": "open",
    "transport": "open", "inhibition": "bar", "degradation": "bar",
    "cleavage": "bar", "binding": "none", "causal": "open",
    "upstream_downstream": "open", "temporal": "open", "parallel": "none",
    "containment": "none",
}

# 实体语义形状（复用 bio-pathway）
TYPE_STYLE = {
    "molecule": ("#eff6ff", "#2563eb"), "ligand": ("#eff6ff", "#2563eb"),
    "metabolite": ("#fffbeb", "#d97706"), "ion": ("#fffbeb", "#d97706"),
    "small_molecule": ("#fffbeb", "#d97706"), "inhibitor": ("#fef2f2", "#dc2626"),
    "drug": ("#fef2f2", "#dc2626"), "receptor": ("#f0fdf4", "#15803d"),
    "protein": ("#eef2ff", "#3730a3"), "kinase": ("#eef2ff", "#3730a3"),
    "enzyme": ("#eef2ff", "#4338ca"), "gene": ("#fefce8", "#a16207"),
    "promoter": ("#fefce8", "#a16207"), "rna": ("#ecfeff", "#0891b2"),
    "mrna": ("#ecfeff", "#0891b2"), "mirna": ("#ecfeff", "#0891b2"),
    "lncrna": ("#ecfeff", "#0891b2"), "pathway": ("#f0f9ff", "#0369a1"),
    "process": ("#f0f9ff", "#0369a1"), "phenotype": ("#f0f9ff", "#0369a1"),
    "step": ("#f8fafc", "#334155"), "condition": ("#fff7ed", "#c2410c"),
    "measurement": ("#fdf2f8", "#be185d"), "complex": ("#f5f3ff", "#6d28d9"),
    "organelle": ("#ecfeff", "#0e7490"), "cell": ("#f0fdfa", "#0f766e"),
}

# 精简 viridis 色阶锚点（热图用，纯 Python）
_VIRIDIS = [
    (0.0, (68, 1, 84)),
    (0.25, (59, 82, 139)),
    (0.5, (33, 145, 140)),
    (0.75, (94, 201, 98)),
    (1.0, (253, 231, 37)),
]


# ---------------------------------------------------------------------------
# 基础文本 / 数值工具（与基座保持一致）
# ---------------------------------------------------------------------------

def clean_str(s: object) -> str:
    return _CTRL_RE.sub("", str(s))


def esc(s: object) -> str:
    cleaned = clean_str(s)
    return (
        cleaned.replace("&", "&amp;").replace("<", "&lt;")
        .replace(">", "&gt;").replace('"', "&quot;")
    )


def txt(v: object, default: str = "") -> str:
    """非空字符串取值：None / 空串回退 default，并过滤控制字符。"""
    if v is None:
        return default
    s = clean_str(v).strip()
    return s if s else default


def equiv_len(s: str) -> float:
    """估算文本视觉宽度：CJK 记 1.0，拉丁记 0.58。"""
    return sum(1.0 if ord(c) > 127 else 0.58 for c in s)


def tw(s: str, size: float) -> float:
    """保守文本宽度估算（px），用于先量内容再定画布。"""
    return equiv_len(s) * size * 1.08


def is_valid_num(v) -> bool:
    if v is None or isinstance(v, bool):
        return False
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def fmt(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.4g}"


def ff(v: float, nd: int = 1) -> str:
    """确定性浮点格式化（用于坐标输出）。"""
    return f"{v:.{nd}f}"


def truncate(s: str, max_eq: float, ellipsis: str = "…") -> str:
    if equiv_len(s) <= max_eq:
        return s
    out = ""
    acc = 0.0
    tail = equiv_len(ellipsis)
    for ch in s:
        w = 1.0 if ord(ch) > 127 else 0.58
        if acc + w + tail > max_eq:
            break
        out += ch
        acc += w
    return out + ellipsis


def _hard_break(token: str, max_eq: float) -> list[str]:
    pieces: list[str] = []
    cur = ""
    acc = 0.0
    for ch in token:
        w = 1.0 if ord(ch) > 127 else 0.58
        if cur and acc + w > max_eq:
            pieces.append(cur)
            cur = ch
            acc = w
        else:
            cur += ch
            acc += w
    if cur:
        pieces.append(cur)
    return pieces


def wrap_text(text: str, max_eq: float) -> list[str]:
    """确定性折行：优先空格边界；超长 token 逐字硬折。"""
    text = text.strip()
    if not text:
        return [""]
    if equiv_len(text) <= max_eq:
        return [text]
    lines: list[str] = []
    cur = ""
    cur_len = 0.0
    for token in text.split(" "):
        if not token:
            continue
        wlen = equiv_len(token)
        if not cur:
            if wlen > max_eq:
                lines.extend(_hard_break(token, max_eq))
                cur, cur_len = "", 0.0
            else:
                cur, cur_len = token, wlen
            continue
        added = wlen + 0.58  # 空格宽度
        if cur_len + added <= max_eq:
            cur += " " + token
            cur_len += added
        else:
            lines.append(cur)
            if wlen > max_eq:
                lines.extend(_hard_break(token, max_eq))
                cur, cur_len = "", 0.0
            else:
                cur, cur_len = token, wlen
    if cur:
        lines.append(cur)
    return lines or [text]


def nice_ticks(vmin: float, vmax: float, n: int = 5):
    if vmax <= vmin:
        vmax = vmin + 1
    span = vmax - vmin
    raw_step = span / max(1, n)
    mag = 10 ** math.floor(math.log10(raw_step)) if raw_step > 0 else 1
    step = mag * 10
    for s in (1, 2, 2.5, 5, 10):
        if mag * s >= raw_step - 1e-12:
            step = mag * s
            break
    ticks = []
    t = math.ceil(vmin / step) * step
    while t <= vmax + 1e-9:
        ticks.append(t)
        t += step
    return ticks, step


# ---------------------------------------------------------------------------
# 溯源辅助
# ---------------------------------------------------------------------------

def series_source_ref(s: dict, si: int) -> str:
    return txt(s.get("source_ref") or s.get("series_id") or f"S{si + 1}")


def series_errors(s: dict) -> list:
    for k in ("errors", "errors_sd", "errors_sem", "sd", "sem"):
        v = s.get(k)
        if isinstance(v, (list, tuple)):
            return list(v)
    return []


def series_row_refs(s: dict, n: int) -> list[str]:
    refs = s.get("row_refs")
    out = []
    for i in range(max(0, int(n))):
        if isinstance(refs, list) and i < len(refs) and refs[i] not in (None, ""):
            out.append(clean_str(refs[i]).strip())
        else:
            out.append(f"r{i + 1}")
    return out


def point_tag(source_ref: str, col_idx: int, row_ref: str) -> str:
    return f"{source_ref}.col{col_idx + 1}.{row_ref}"


def scatter_tag(source_ref: str, idx: int, row_ref: str) -> str:
    return f"{source_ref}.pt{idx + 1}.{row_ref}"


def cell_tag(source_ref: str, ri: int, ci: int) -> str:
    return f"{source_ref}.r{ri + 1}.c{ci + 1}"


def _dedupe(seq: list) -> list:
    out = []
    for x in seq:
        if x not in out:
            out.append(x)
    return out


# ---------------------------------------------------------------------------
# 视觉通道：Okabe-Ito 确定性映射
# ---------------------------------------------------------------------------

def build_legend_map(legend: list) -> dict:
    """label/data_key → 图例项（颜色/形状）。"""
    cmap: dict = {}
    for lg in legend:
        if not isinstance(lg, dict):
            continue
        for k in (lg.get("label"), lg.get("data_key"), lg.get("legend_id")):
            if k:
                cmap[clean_str(k).strip().lower()] = lg
    return cmap


def series_color(s: dict, si: int, legend_map: dict, chart_palette: list[str] | None = None) -> str:
    c = txt(s.get("color"))
    if c:
        return c
    key = txt(s.get("label") or s.get("series_id")).lower()
    if key and key in legend_map and txt(legend_map[key].get("color")):
        return txt(legend_map[key].get("color"))
    pal = chart_palette or OKABE_ITO
    return pal[si % len(pal)]


def encoding_color(i: int) -> str:
    """视觉通道编码的规范性颜色：始终取 Okabe-Ito 色盲安全调色板。"""
    return OKABE_ITO[i % len(OKABE_ITO)]


# ---------------------------------------------------------------------------
# Sugiyama + Barycenter（复用 bio-pathway build_svg.py 的算法）
# ---------------------------------------------------------------------------

def group_entities(entities: list) -> dict:
    groups: dict = {}
    for e in entities:
        g = txt(e.get("group") or "default", "default")
        groups.setdefault(g, []).append(e)
    return groups


def sugiyama_intra_group(ents: list, relationships: list) -> list:
    """组内 Sugiyama 拓扑分层 + Barycenter 交叉最小化。"""
    if len(ents) <= 2:
        return [ents] if ents else []

    eids = {e["entity_id"] for e in ents}
    ent_map = {e["entity_id"]: e for e in ents}
    raw_adj = {eid: [] for eid in eids}
    raw_indeg = {eid: 0 for eid in eids}
    ext_in = set()

    for r in relationships:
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

    dfs_vis = set()
    on_stack = set()
    back_edges = set()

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

    adj = {eid: [] for eid in eids}
    rev_adj = {eid: [] for eid in eids}
    indeg = {eid: 0 for eid in eids}
    for u in raw_adj:
        for v in raw_adj[u]:
            if (u, v) not in back_edges:
                adj[u].append(v)
                rev_adj[v].append(u)
                indeg[v] += 1

    layer = {eid: 0 for eid in eids}
    q = [e["entity_id"] for e in ents if indeg[e["entity_id"]] == 0]
    visited = set()
    order_seq = []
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
    cols = [[] for _ in range(max_l + 1)]
    for eid in order_seq:
        cols[layer[eid]].append(ent_map[eid])
    cols = [c for c in cols if c]

    balanced = []
    for c in cols:
        if len(c) <= 4:
            balanced.append(c)
        else:
            for i in range(0, len(c), 3):
                balanced.append(c[i:i + 3])

    for _ in range(2):
        for ci in range(1, len(balanced)):
            prev_pos = {e["entity_id"]: idx for idx, e in enumerate(balanced[ci - 1])}

            def bary(e):
                nbrs = [prev_pos[u] for u in rev_adj[e["entity_id"]] if u in prev_pos]
                return sum(nbrs) / len(nbrs) if nbrs else 1e6

            balanced[ci].sort(key=bary)

    return balanced


def layout_mini(entities: list, relationships: list):
    """迷你机制图：left_to_right 的 Sugiyama 分层布局（单/多分组）。"""
    groups = group_entities(entities)
    order = list(groups.keys())

    group_node_w = {}
    for g, ents in groups.items():
        max_eq = max((equiv_len(txt(e.get("label"), e.get("entity_id"))) for e in ents), default=6.0)
        eff_eq = max_eq if max_eq <= 11.0 else max(8.0, max_eq * 0.55)
        group_node_w[g] = max(MINI_NODE_W, min(190.0, eff_eq * 10.0 + 24.0))

    positions = {}
    node_sizes = {}
    group_boxes = {}
    cur_x = float(MINI_MARGIN)
    top_y = float(MINI_MARGIN + 10)  # 给 gene 的 TSS 箭头留出上方空间

    for g in order:
        ents = groups[g]
        nw = group_node_w[g]
        sub_cols = sugiyama_intra_group(ents, relationships)
        n_sub = max(1, len(sub_cols))
        max_rows = max((len(sc) for sc in sub_cols), default=1)
        col_w = n_sub * nw + max(0, n_sub - 1) * MINI_INTRA_GAP + 2 * MINI_GROUP_PAD
        col_h = max_rows * MINI_NODE_H + max(0, max_rows - 1) * MINI_GAP_Y + 2 * MINI_GROUP_PAD

        for sc_idx, sc in enumerate(sub_cols):
            sc_x = cur_x + MINI_GROUP_PAD + sc_idx * (nw + MINI_INTRA_GAP)
            sc_total_h = len(sc) * MINI_NODE_H + max(0, len(sc) - 1) * MINI_GAP_Y
            sc_top = top_y + (col_h - sc_total_h) / 2.0
            for r_idx, e in enumerate(sc):
                cx = sc_x + nw / 2.0
                cy = sc_top + r_idx * (MINI_NODE_H + MINI_GAP_Y) + MINI_NODE_H / 2.0
                positions[e["entity_id"]] = (cx, cy)
                node_sizes[e["entity_id"]] = (nw, MINI_NODE_H)
        group_boxes[g] = (cur_x, top_y, col_w, col_h)
        cur_x += col_w + MINI_GROUP_GAP

    width = cur_x - MINI_GROUP_GAP + MINI_MARGIN
    height = max((b[1] + b[3] for b in group_boxes.values()), default=MINI_MARGIN + 60) + MINI_MARGIN
    return positions, node_sizes, group_boxes, order, width, height


def resolve_node_style(entity: dict, legend_map: dict) -> tuple:
    etype = txt(entity.get("type")).lower()
    base_fill, base_stroke = TYPE_STYLE.get(etype, ("#eef3fb", "#3a6ea5"))
    for field in ("group", "type", "role", "entity_id"):
        val = entity.get(field)
        if val and txt(val).lower() in legend_map and txt(legend_map[txt(val).lower()].get("color")):
            base_stroke = txt(legend_map[txt(val).lower()].get("color"))
            base_fill = "#f8fafc"
            break
    if txt(entity.get("fill")):
        base_fill = txt(entity.get("fill"))
    elif txt(entity.get("color")) and not txt(entity.get("stroke")):
        base_fill = txt(entity.get("color"))
    if txt(entity.get("stroke")):
        base_stroke = txt(entity.get("stroke"))
    return base_fill, base_stroke


def render_node_shape(etype: str, x: float, y: float, nw: int, nh: int, fill_c: str, stroke_c: str, role: str = "") -> str:
    """实体语义形状（复用 bio-pathway 绘图原语）。"""
    if etype in ("molecule", "ligand"):
        return f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="{nh // 2}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>'
    if etype == "receptor" or role.lower() == "receptor":
        return (
            f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="6" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>'
            f'<line x1="{int(x + 8)}" y1="{int(y)}" x2="{int(x + 8)}" y2="{int(y + nh)}" stroke="{esc(stroke_c)}" stroke-width="1.3"/>'
            f'<line x1="{int(x + nw - 8)}" y1="{int(y)}" x2="{int(x + nw - 8)}" y2="{int(y + nh)}" stroke="{esc(stroke_c)}" stroke-width="1.3"/>'
        )
    if etype in ("gene", "promoter"):
        d = 9
        pts = f"{int(x+d)},{int(y)} {int(x+nw)},{int(y)} {int(x+nw-d)},{int(y+nh)} {int(x)},{int(y+nh)}"
        tss_x, tss_y0, tss_y1, tss_x1 = int(x + 14), int(y), int(y - 11), int(x + 30)
        tss = (
            f'<path d="M{tss_x},{tss_y0} L{tss_x},{tss_y1} L{tss_x1},{tss_y1}" '
            f'fill="none" stroke="{esc(stroke_c)}" stroke-width="1.4" marker-end="url(#arrow)"/>'
        )
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>{tss}'
    if etype in ("step", "condition"):
        d = 10
        pts = f"{int(x+d)},{int(y)} {int(x+nw-d)},{int(y)} {int(x+nw)},{int(y+nh/2)} {int(x+nw-d)},{int(y+nh)} {int(x+d)},{int(y+nh)} {int(x)},{int(y+nh/2)}"
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.4"/>'
    if etype in ("rna", "mrna", "mirna", "lncrna"):
        return (
            f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="11" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.4"/>'
            f'<line x1="{int(x + 11)}" y1="{int(y + nh - 4)}" x2="{int(x + nw - 11)}" y2="{int(y + nh - 4)}" stroke="{esc(stroke_c)}" stroke-width="1.1" stroke-dasharray="3,2"/>'
        )
    if etype in ("inhibitor", "drug"):
        d = 8
        pts = (
            f"{int(x+d)},{int(y)} {int(x+nw-d)},{int(y)} {int(x+nw)},{int(y+d)} {int(x+nw)},{int(y+nh-d)} "
            f"{int(x+nw-d)},{int(y+nh)} {int(x+d)},{int(y+nh)} {int(x)},{int(y+nh-d)} {int(x)},{int(y+d)}"
        )
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>'
    if etype in ("metabolite", "ion", "small_molecule"):
        d = 11
        pts = f"{int(x+d)},{int(y)} {int(x+nw-d)},{int(y)} {int(x+nw)},{int(y+nh/2)} {int(x+nw-d)},{int(y+nh)} {int(x+d)},{int(y+nh)} {int(x)},{int(y+nh/2)}"
        return f'<polygon points="{pts}" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.4"/>'
    if etype in ("pathway", "process", "phenotype"):
        return (
            f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="9" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.6"/>'
            f'<rect x="{int(x+3)}" y="{int(y+3)}" width="{int(nw-6)}" height="{int(nh-6)}" rx="6" fill="none" stroke="{esc(stroke_c)}" stroke-width="0.8"/>'
        )
    if etype == "measurement":
        return f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="4" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.4" stroke-dasharray="3,2"/>'
    return f'<rect x="{int(x)}" y="{int(y)}" width="{nw}" height="{nh}" rx="7" fill="{esc(fill_c)}" stroke="{esc(stroke_c)}" stroke-width="1.5"/>'


def wrap_label(label: str, max_equiv: float = 14.0) -> list:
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


def clip_to_rect_edge(cx, cy, w, h, target_x, target_y, pad=3.0):
    dx, dy = target_x - cx, target_y - cy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return cx, cy
    hw, hh = w / 2.0 + pad, h / 2.0 + pad
    tx = hw / abs(dx) if abs(dx) > 1e-6 else 1e9
    ty = hh / abs(dy) if abs(dy) > 1e-6 else 1e9
    t = min(tx, ty)
    return cx + dx * t, cy + dy * t


# ---------------------------------------------------------------------------
# 迷你机制图渲染（method 面板）
# ---------------------------------------------------------------------------

def render_mini_diagram(diagram: dict, legend_map: dict):
    """返回 (svg_fragment_list, natural_w, natural_h)。"""
    ents_raw = [e for e in (diagram.get("entities") or []) if isinstance(e, dict)]
    rels_raw = [r for r in (diagram.get("relationships") or []) if isinstance(r, dict)]

    entities = []
    for idx, e in enumerate(ents_raw, 1):
        e2 = dict(e)
        e2["entity_id"] = txt(e2.get("entity_id") or e2.get("id"), f"E{idx}")
        entities.append(e2)
    relationships = [dict(r) for r in rels_raw]

    if not entities:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（无机制图数据）")}</text>'], 120.0, 30.0

    positions, node_sizes, group_boxes, order, width, height = layout_mini(entities, relationships)
    src_fallback = txt(diagram.get("source_ref"))
    parts = []

    # 分组背景框
    if len(order) > 1 or (order and order[0] != "default"):
        for g in order:
            if g == "default":
                continue
            x, y, w, h = group_boxes[g]
            parts.append(
                f'<rect x="{ff(x)}" y="{ff(y)}" width="{ff(w)}" height="{ff(h)}" rx="8" '
                f'fill="#f8fafc" fill-opacity="0.6" stroke="#94a3b8" stroke-width="1.1" stroke-dasharray="4,3"/>'
            )
            parts.append(f'<text x="{ff(x + 8)}" y="{ff(y - 5)}" font-size="10.5" font-weight="bold" fill="#475569">{esc(g)}</text>')

    # 边（先画，保证在节点下方）
    parts.append('<g id="edges" stroke-width="1.5" fill="none">')
    for r in relationships:
        fid, tid = r.get("from"), r.get("to")
        f, t = positions.get(fid), positions.get(tid)
        if f is None or t is None or r.get("rel_type") == "containment":
            continue
        fw, fh = node_sizes[fid]
        tw_, th = node_sizes[tid]
        rel_type = r.get("rel_type")
        style = ARROW_STYLE.get(rel_type, "arrow")
        direction = r.get("direction") or ""
        stroke_col = txt(r.get("color"), "#b91c1c" if style == "bar" else "#1e293b")
        marker_end = "" if style == "none" else f' marker-end="url(#{style})"'
        marker_start = ' marker-start="url(#arrow-start)"' if direction == "A<->B" and style != "none" else ""
        dash = ""
        if rel_type == "binding":
            dash = ' stroke-dasharray="3,3"'
        elif rel_type in ("degradation", "cleavage"):
            dash = ' stroke-dasharray="4,2"'
        elif rel_type == "parallel":
            dash = ' stroke-dasharray="1.5,4"'
        attrs = ""
        if r.get("rel_id"):
            attrs += f' id="edge-{esc(r.get("rel_id"))}"'
        attrs += f' data-rel-type="{esc(txt(rel_type))}"'
        if txt(r.get("source_ref")):
            attrs += f' data-source="{esc(txt(r.get("source_ref")))}"'
        elif src_fallback:
            attrs += f' data-source="{esc(src_fallback)}"'
        sx, sy = clip_to_rect_edge(f[0], f[1], fw, fh, t[0], t[1], pad=2.0)
        tx, ty = clip_to_rect_edge(t[0], t[1], tw_, th, f[0], f[1], pad=3.0)
        parts.append(
            f'<line{attrs} x1="{ff(sx)}" y1="{ff(sy)}" x2="{ff(tx)}" y2="{ff(ty)}" '
            f'stroke="{esc(stroke_col)}"{dash}{marker_start}{marker_end}/>'
        )
        elbl = txt(r.get("label"))
        if elbl:
            mx, my = (sx + tx) / 2.0, (sy + ty) / 2.0
            elw = max(20.0, tw(elbl, 9.5) + 8.0)
            parts.append(f'<rect x="{ff(mx - elw / 2.0)}" y="{ff(my - 11.0)}" width="{ff(elw)}" height="13" rx="3" fill="#ffffff" fill-opacity="0.92" stroke="none"/>')
            parts.append(f'<text x="{ff(mx)}" y="{ff(my - 1.5)}" text-anchor="middle" font-size="9.5" fill="#334155" stroke="none">{esc(truncate(elbl, 14.0))}</text>')
    parts.append("</g>")

    # 节点
    parts.append('<g id="nodes">')
    for e in entities:
        eid = e["entity_id"]
        pos = positions.get(eid)
        if pos is None:
            continue
        cx, cy = pos
        nw, nh = node_sizes[eid]
        x, y = cx - nw / 2.0, cy - nh / 2.0
        label = txt(e.get("label"), eid)
        etype = txt(e.get("type")).lower()
        fill_c, stroke_c = resolve_node_style(e, legend_map)
        lines = wrap_label(label, max_equiv=max(8.0, (nw - 20) / 10.0))
        attrs = f' data-entity-type="{esc(etype)}"'
        if txt(e.get("source_ref")):
            attrs += f' data-source="{esc(txt(e.get("source_ref")))}"'
        elif src_fallback:
            attrs += f' data-source="{esc(src_fallback)}"'
        is_italic = bool(e.get("italic")) or etype in ("gene", "promoter", "mrna", "mirna", "lncrna")
        font_style = ' font-style="italic"' if is_italic else ""
        parts.append(f'<g id="node-{esc(eid)}"{attrs}>')
        parts.append(render_node_shape(etype, x, y, int(nw), int(nh), fill_c, stroke_c, txt(e.get("role"))))
        if len(lines) == 1:
            parts.append(
                f'<text id="label-{esc(eid)}" x="{ff(cx)}" y="{ff(cy + 4)}" text-anchor="middle" '
                f'font-size="11" font-weight="500"{font_style} fill="#0f172a">{esc(lines[0])}</text>'
            )
        else:
            parts.append(
                f'<text id="label-{esc(eid)}" x="{ff(cx)}" y="{ff(cy - 2)}" text-anchor="middle" '
                f'font-size="10.5" font-weight="500"{font_style} fill="#0f172a">'
                f'<tspan x="{ff(cx)}" dy="0">{esc(lines[0])}</tspan>'
                f'<tspan x="{ff(cx)}" dy="12">{esc(lines[1])}</tspan></text>'
            )
        parts.append("</g>")
    parts.append("</g>")

    return parts, float(width), float(height)


# ---------------------------------------------------------------------------
# 迷你数据图渲染（result 面板，纯 stdlib 可编辑 SVG）
# ---------------------------------------------------------------------------

def _median_of_sorted(vs):
    n = len(vs)
    if n == 0:
        return None
    if n % 2 == 1:
        return float(vs[n // 2])
    return float((vs[n // 2 - 1] + vs[n // 2]) / 2.0)


def _summary_from_raw(raw):
    if not isinstance(raw, (list, tuple)):
        return None
    vs = sorted(float(x) for x in raw if is_valid_num(x))
    if not vs:
        return None
    n = len(vs)
    med = _median_of_sorted(vs)
    q1 = _median_of_sorted(vs[: n // 2])
    q3 = _median_of_sorted(vs[n // 2 + 1:]) if n % 2 == 1 else _median_of_sorted(vs[n // 2:])
    q1, q3 = float(q1), float(q3)
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    whisker_lo = next((v for v in vs if v >= lo), vs[0])
    whisker_hi = next((v for v in reversed(vs) if v <= hi), vs[-1])
    return {
        "min": float(vs[0]), "q1": q1, "median": float(med), "q3": q3, "max": float(vs[-1]),
        "outliers": [v for v in vs if v < lo or v > hi],
        "whisker_lo": float(whisker_lo), "whisker_hi": float(whisker_hi),
    }


def _summary_from_dict(d):
    if not isinstance(d, dict):
        return None
    if not all(is_valid_num(d.get(k)) for k in ("min", "q1", "median", "q3", "max")):
        return None
    mn, q1, med, q3, mx = (float(d[k]) for k in ("min", "q1", "median", "q3", "max"))
    q1 = min(max(q1, mn), med)
    q3 = max(min(q3, mx), med)
    iqr = q3 - q1
    outliers = [float(x) for x in (d.get("outliers") or []) if is_valid_num(x)]
    return {
        "min": mn, "q1": q1, "median": med, "q3": q3, "max": mx,
        "outliers": outliers,
        "whisker_lo": max(mn, q1 - 1.5 * iqr), "whisker_hi": min(mx, q3 + 1.5 * iqr),
    }


def _resolve_box_summaries(s: dict) -> list:
    out = []
    raw = s.get("raw_groups")
    if isinstance(raw, list):
        for g in raw:
            out.append(_summary_from_dict(g) if isinstance(g, dict) else _summary_from_raw(g))
        return out
    gs = s.get("groups") or s.get("summaries")
    if isinstance(gs, list):
        for g in gs:
            out.append(_summary_from_dict(g) if isinstance(g, dict) else _summary_from_raw(g))
        return out
    if isinstance(s.get("summary"), dict):
        out.append(_summary_from_dict(s.get("summary")))
    return out


def _viridis_rgb(t: float) -> tuple:
    t = min(max(t, 0.0), 1.0)
    for i in range(len(_VIRIDIS) - 1):
        t0, c0 = _VIRIDIS[i]
        t1, c1 = _VIRIDIS[i + 1]
        if t <= t1:
            f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            return (
                int(round(c0[0] + (c1[0] - c0[0]) * f)),
                int(round(c0[1] + (c1[1] - c0[1]) * f)),
                int(round(c0[2] + (c1[2] - c0[2]) * f)),
            )
    return _VIRIDIS[-1][1]


def _rgb_hex(r, g, b):
    return f"#{r:02x}{g:02x}{b:02x}"


def _layout_chart_legend(series: list, max_w: float) -> tuple:
    """返回 (placed, n_rows)，placed 每项为 (x, row, series_index, series)。"""
    placed = []
    cur_x = 0.0
    row = 0
    for si, s in enumerate(series):
        lbl = txt(s.get("label") or s.get("series_id") or "")
        item_w = 20.0 + tw(lbl, 11.0) + 18.0
        if cur_x > 0 and cur_x + item_w > max_w:
            row += 1
            cur_x = 0.0
        placed.append((cur_x, row, si, s))
        cur_x += item_w
    return placed, (row + 1) if placed else 0


def _swatch(x: float, y: float, color: str, shape: str, r: float = 4.5, data_source: str = "") -> str:
    shape = (shape or "circle").lower()
    ds = f' data-source="{esc(data_source)}"' if data_source else ""
    if shape == "square":
        return f'<rect x="{ff(x)}" y="{ff(y - r)}" width="{ff(2 * r)}" height="{ff(2 * r)}" fill="{esc(color)}"{ds}/>'
    if shape == "triangle":
        return f'<polygon points="{ff(x)},{ff(y - r)} {ff(x - r)},{ff(y + r)} {ff(x + r)},{ff(y + r)}" fill="{esc(color)}"{ds}/>'
    if shape in ("line", "dashed_arrow", "arrow"):
        dash = ' stroke-dasharray="3,2"' if shape == "dashed_arrow" else ""
        return f'<line x1="{ff(x)}" y1="{ff(y)}" x2="{ff(x + 2 * r + 3)}" y2="{ff(y)}" stroke="{esc(color)}" stroke-width="2"{dash}{ds}/>'
    return f'<circle cx="{ff(x + r)}" cy="{ff(y)}" r="{ff(r)}" fill="{esc(color)}"{ds}/>'


def render_chart(chart: dict, legend_map: dict, chart_palette: list[str] | None = None):
    """迷你数据图：返回 (parts, W, H)。支持 bar/line/scatter/box/heatmap。"""
    ctype = txt(chart.get("chart_type") or "bar").lower()
    W = CHART_W

    if ctype == "heatmap":
        return _render_heatmap_mini(chart)

    series = [s for s in (chart.get("series") or []) if isinstance(s, dict)]
    if not series:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（图表无数据）")}</text>'], W, 30.0

    xax = chart.get("x_axis") or {}
    yax = chart.get("y_axis") or {}

    xlabel_pre = txt(xax.get("label")) + (f" ({txt(xax.get('unit'))})" if txt(xax.get("unit")) else "")
    MR = 8.0
    MB = 44.0 if xlabel_pre else 28.0
    PLOT_H = CHART_PLOT_H
    # ML 与 PLOT_W 在刻度与轴标题确定后动态计算（见下方），
    # 避免 Y 轴标题与刻度数字重叠。

    # 数值范围
    all_y = []
    if ctype == "scatter":
        for s in series:
            for pt in (s.get("points") or []):
                if isinstance(pt, (list, tuple)) and len(pt) >= 2 and is_valid_num(pt[1]):
                    all_y.append(float(pt[1]))
    elif ctype == "box":
        for s in series:
            for sm in _resolve_box_summaries(s):
                if not sm:
                    continue
                all_y.extend([sm["q1"], sm["q3"], sm["median"], sm["whisker_lo"], sm["whisker_hi"], sm["min"], sm["max"]])
                all_y.extend(float(o) for o in (sm.get("outliers") or []) if is_valid_num(o))
    else:
        for s in series:
            errs = series_errors(s)
            for i, v in enumerate(s.get("values") or []):
                if is_valid_num(v):
                    fv = float(v)
                    e = abs(float(errs[i])) if i < len(errs) and is_valid_num(errs[i]) else 0.0
                    all_y.extend([fv + e, fv - e])
    if not all_y:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（图表无数值）")}</text>'], W, 30.0

    if ctype in ("bar", "line", "box"):
        ymin = min(0.0, min(all_y) * 1.1) if min(all_y) < 0 else 0.0
        ymax = max(0.0, max(all_y) * 1.18)
    else:  # scatter
        lo, hi = min(all_y), max(all_y)
        if lo == hi:
            lo, hi = lo - 1.0, hi + 1.0
        else:
            pad = (hi - lo) * 0.08
            lo, hi = lo - pad, hi + pad
        ymin, ymax = lo, hi
    if ymax <= ymin:
        ymax = ymin + 1.0
    ticks, _step = nice_ticks(ymin, ymax, 5)
    if ticks[-1] < ymax:
        ticks.append(ticks[-1] + _step)
    if ticks[0] > ymin:
        ticks.insert(0, ticks[0] - _step)
    ymin_t, ymax_t = ticks[0], ticks[-1]

    # 轴标题 + 动态左边距：Y 轴标题放最左，刻度数字右移，避免重叠。
    ylabel = txt(yax.get("label")) + (f" ({txt(yax.get('unit'))})" if txt(yax.get("unit")) else "")
    xlabel = txt(xax.get("label")) + (f" ({txt(xax.get('unit'))})" if txt(xax.get("unit")) else "")
    _tick_chars = max((len(fmt(t)) for t in ticks), default=3)
    _tick_w = _tick_chars * 7.0
    ML = max(36.0, _tick_w + (16.0 if ylabel else 0.0) + 16.0)
    PLOT_W = W - ML - MR

    # 图例置于绘图区上方（x 从 ML 开始，绝不压住 Y 轴刻度）
    legend_placed, n_legend_rows = _layout_chart_legend(series, max(120.0, PLOT_W))
    legend_parts = []
    for lx, row_idx, si, s in legend_placed:
        ly = 10.0 + row_idx * 17.0
        color = series_color(s, si, legend_map, chart_palette)
        legend_parts.append(_swatch(ML + lx, ly, color, txt(s.get("shape"), "circle")))
        legend_parts.append(f'<text x="{ff(ML + lx + 15)}" y="{ff(ly + 4)}" font-size="11" fill="#0f172a">{esc(txt(s.get("label") or s.get("series_id")))}</text>')
    MT = 12.0 + max(0, n_legend_rows) * 18.0
    H = MT + PLOT_H + MB

    def ypos(v):
        return MT + PLOT_H - (v - ymin_t) / (ymax_t - ymin_t) * PLOT_H

    categories = None
    x_min = x_max = 0.0
    if ctype == "scatter":
        all_x = [float(pt[0]) for s in series for pt in (s.get("points") or [])
                 if isinstance(pt, (list, tuple)) and len(pt) >= 2 and is_valid_num(pt[0]) and is_valid_num(pt[1])]
        x_min = min(all_x) if all_x else 0.0
        x_max = max(all_x) if all_x else 1.0
        if x_min == x_max:
            x_max = x_min + 1.0
    else:
        categories = [txt(c, str(i + 1)) for i, c in enumerate(xax.get("categories") or [])]
        if not categories:
            maxlen = max((len(_resolve_box_summaries(s)) if ctype == "box" else len(s.get("values") or [])) for s in series)
            categories = [str(i + 1) for i in range(max(1, maxlen))]
        n_cat = len(categories)
        cat_w = PLOT_W / n_cat
        cat_max_eq = max(2.0, cat_w / (11.0 * 1.08) - 1.0)
        categories = [truncate(c, cat_max_eq) for c in categories]

    parts = []
    parts.append(f'<rect x="{ff(ML)}" y="{ff(MT)}" width="{ff(PLOT_W)}" height="{ff(PLOT_H)}" fill="#fdfdfd" stroke="#cbd5e1" stroke-width="1"/>')

    # 网格 + y 刻度
    for t in ticks:
        y = ypos(t)
        parts.append(f'<line x1="{ff(ML)}" y1="{ff(y)}" x2="{ff(W - MR)}" y2="{ff(y)}" stroke="#e5e7eb" stroke-width="1"/>')
        parts.append(f'<text x="{ff(ML - 6)}" y="{ff(y + 4)}" text-anchor="end" font-size="11" fill="#374151">{fmt(t)}</text>')

    base_y = ypos(0.0) if (ymin_t <= 0.0 <= ymax_t) else ypos(ymin_t)
    parts.append(f'<line x1="{ff(ML)}" y1="{ff(base_y)}" x2="{ff(W - MR)}" y2="{ff(base_y)}" stroke="#334155" stroke-width="1.2"/>')
    parts.append(f'<line x1="{ff(ML)}" y1="{ff(MT)}" x2="{ff(ML)}" y2="{ff(MT + PLOT_H)}" stroke="#334155" stroke-width="1.2"/>')

    def xpos(i):
        return ML + (i + 0.5) * cat_w

    def xpos_scatter(v):
        return ML + (v - x_min) / (x_max - x_min) * PLOT_W

    # x 刻度
    tick_y = MT + PLOT_H + 16.0
    if ctype == "scatter":
        for t in nice_ticks(x_min, x_max, 5)[0]:
            parts.append(f'<text x="{ff(xpos_scatter(t))}" y="{ff(tick_y)}" text-anchor="middle" font-size="11" fill="#374151">{fmt(t)}</text>')
    else:
        for i, c in enumerate(categories):
            parts.append(f'<text x="{ff(xpos(i))}" y="{ff(tick_y)}" text-anchor="middle" font-size="11" fill="#374151">{esc(c)}</text>')

    if ylabel:
        _ylx = 8.0
        parts.append(f'<text x="{ff(_ylx)}" y="{ff(MT + PLOT_H / 2)}" text-anchor="middle" font-size="11.5" fill="#0f172a" transform="rotate(-90 {ff(_ylx)} {ff(MT + PLOT_H / 2)})">{esc(truncate(ylabel, 16))}</text>')
    if xlabel:
        parts.append(f'<text x="{ff(ML + PLOT_W / 2)}" y="{ff(H - 8)}" text-anchor="middle" font-size="11.5" fill="#0f172a">{esc(truncate(xlabel, 26))}</text>')

    # 数据图元
    parts.append('<g id="data">')
    n_series = len(series)
    if ctype == "bar":
        bar_w = (cat_w * 0.72) / n_series
        for si, s in enumerate(series):
            color = series_color(s, si, legend_map, chart_palette)
            vals = s.get("values") or []
            errs = series_errors(s)
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(vals))
            for i, v in enumerate(vals):
                if not is_valid_num(v) or i >= len(categories):
                    continue
                fv = float(v)
                x0 = xpos(i) - cat_w * 0.36 + si * bar_w
                cx = x0 + bar_w / 2.0
                y0 = ypos(fv)
                tag = point_tag(src, i, rows[i])
                parts.append(f'<rect x="{ff(x0)}" y="{ff(min(y0, base_y))}" width="{ff(bar_w)}" height="{ff(abs(base_y - y0))}" fill="{esc(color)}" stroke="none" data-source="{esc(tag)}"/>')
                if i < len(errs) and is_valid_num(errs[i]) and float(errs[i]) > 0:
                    e = abs(float(errs[i]))
                    ye_top, ye_bot = ypos(fv + e), ypos(fv - e)
                    parts.append(f'<line x1="{ff(cx)}" y1="{ff(ye_top)}" x2="{ff(cx)}" y2="{ff(ye_bot)}" stroke="#0f172a" stroke-width="1.1"/>')
                    parts.append(f'<line x1="{ff(cx - 3.5)}" y1="{ff(ye_top)}" x2="{ff(cx + 3.5)}" y2="{ff(ye_top)}" stroke="#0f172a" stroke-width="1.1"/>')
                    parts.append(f'<line x1="{ff(cx - 3.5)}" y1="{ff(ye_bot)}" x2="{ff(cx + 3.5)}" y2="{ff(ye_bot)}" stroke="#0f172a" stroke-width="1.1"/>')
    elif ctype == "line":
        for si, s in enumerate(series):
            color = series_color(s, si, legend_map, chart_palette)
            vals = s.get("values") or []
            errs = series_errors(s)
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(vals))
            seg_pts = []
            for i, v in enumerate(vals):
                if not is_valid_num(v) or i >= len(categories):
                    if len(seg_pts) >= 2:
                        parts.append(f'<polyline points="{" ".join(seg_pts)}" fill="none" stroke="{esc(color)}" stroke-width="2"/>')
                    seg_pts = []
                    continue
                seg_pts.append(f"{ff(xpos(i))},{ff(ypos(float(v)))}")
            if len(seg_pts) >= 2:
                parts.append(f'<polyline points="{" ".join(seg_pts)}" fill="none" stroke="{esc(color)}" stroke-width="2"/>')
            for i, v in enumerate(vals):
                if not is_valid_num(v) or i >= len(categories):
                    continue
                fv = float(v)
                px, py = xpos(i), ypos(fv)
                if i < len(errs) and is_valid_num(errs[i]) and float(errs[i]) > 0:
                    e = abs(float(errs[i]))
                    ye_top, ye_bot = ypos(fv + e), ypos(fv - e)
                    parts.append(f'<line x1="{ff(px)}" y1="{ff(ye_top)}" x2="{ff(px)}" y2="{ff(ye_bot)}" stroke="{esc(color)}" stroke-width="1.1"/>')
                tag = point_tag(src, i, rows[i])
                parts.append(_swatch(px - 3.5, py, color, txt(s.get("shape"), "circle"), 3.5, data_source=tag))
    elif ctype == "scatter":
        for si, s in enumerate(series):
            color = series_color(s, si, legend_map, chart_palette)
            pts = [(float(pt[0]), float(pt[1])) for pt in (s.get("points") or [])
                   if isinstance(pt, (list, tuple)) and len(pt) >= 2 and is_valid_num(pt[0]) and is_valid_num(pt[1])]
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(pts))
            for idx, (px, py) in enumerate(pts):
                tag = scatter_tag(src, idx, rows[idx])
                cx, cy = xpos_scatter(px), ypos(py)
                parts.append(f'<circle cx="{ff(cx)}" cy="{ff(cy)}" r="4" fill="{esc(color)}" stroke="#ffffff" stroke-width="0.6" data-source="{esc(tag)}"/>')
    elif ctype == "box":
        box_w = (cat_w * 0.6) / n_series
        for si, s in enumerate(series):
            color = series_color(s, si, legend_map, chart_palette)
            summaries = _resolve_box_summaries(s)
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(summaries))
            for gi, sm in enumerate(summaries):
                if not sm or gi >= len(categories):
                    continue
                cx = xpos(gi) - cat_w * 0.3 + (si + 0.5) * box_w
                half = box_w * 0.5
                y_q1, y_q3 = ypos(sm["q1"]), ypos(sm["q3"])
                y_med = ypos(sm["median"])
                y_wlo, y_whi = ypos(sm["whisker_lo"]), ypos(sm["whisker_hi"])
                tag = point_tag(src, gi, rows[gi])
                parts.append(f'<rect x="{ff(cx - half)}" y="{ff(min(y_q1, y_q3))}" width="{ff(box_w)}" height="{ff(abs(y_q3 - y_q1))}" fill="#f8fafc" stroke="{esc(color)}" stroke-width="1.2" data-source="{esc(tag)}"/>')
                parts.append(f'<line x1="{ff(cx - half)}" y1="{ff(y_med)}" x2="{ff(cx + half)}" y2="{ff(y_med)}" stroke="{esc(color)}" stroke-width="1.8" data-source="{esc(tag)}"/>')
                parts.append(f'<line x1="{ff(cx)}" y1="{ff(y_q3)}" x2="{ff(cx)}" y2="{ff(y_whi)}" stroke="{esc(color)}" stroke-width="1.1"/>')
                parts.append(f'<line x1="{ff(cx)}" y1="{ff(y_q1)}" x2="{ff(cx)}" y2="{ff(y_wlo)}" stroke="{esc(color)}" stroke-width="1.1"/>')
                cap = half * 0.6
                parts.append(f'<line x1="{ff(cx - cap)}" y1="{ff(y_whi)}" x2="{ff(cx + cap)}" y2="{ff(y_whi)}" stroke="{esc(color)}" stroke-width="1.1"/>')
                parts.append(f'<line x1="{ff(cx - cap)}" y1="{ff(y_wlo)}" x2="{ff(cx + cap)}" y2="{ff(y_wlo)}" stroke="{esc(color)}" stroke-width="1.1"/>')
    parts.append("</g>")

    # 图内图例
    if legend_placed:
        parts.append('<g id="chart-legend">')
        for lx, row_idx, si, s in legend_placed:
            ly = 14.0 + row_idx * 15.0
            color = series_color(s, si, legend_map, chart_palette)
            parts.append(_swatch(lx, ly, color, txt(s.get("shape"), "circle")))
            parts.append(f'<text x="{ff(lx + 16)}" y="{ff(ly + 4)}" font-size="11" fill="#0f172a">{esc(txt(s.get("label") or s.get("series_id")))}</text>')
        parts.append("</g>")

    return parts, W, H


def _render_heatmap_mini(chart: dict):
    matrix = [r for r in (chart.get("matrix") or []) if isinstance(r, (list, tuple))]
    if not matrix:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（热图无数据）")}</text>'], CHART_W, 30.0
    nrows = len(matrix)
    ncols = max((len(r) for r in matrix), default=0)
    if ncols == 0:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（热图无数据）")}</text>'], CHART_W, 30.0

    cells = []
    flat = []
    for ri in range(nrows):
        row = matrix[ri]
        for ci in range(ncols):
            v = row[ci] if ci < len(row) else None
            if is_valid_num(v):
                fv = float(v)
                cells.append((ri, ci, fv))
                flat.append(fv)
    if not cells:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（热图无有效数值）")}</text>'], CHART_W, 30.0

    vmin = float(chart["vmin"]) if is_valid_num(chart.get("vmin")) else min(flat)
    vmax = float(chart["vmax"]) if is_valid_num(chart.get("vmax")) else max(flat)
    if vmax <= vmin:
        vmax = vmin + 1.0
    row_labels = chart.get("row_labels") or []
    col_labels = chart.get("col_labels") or []

    def lab(seq, i, dflt):
        return txt(seq[i], dflt) if i < len(seq) else dflt

    ML = 30.0
    MT = 14.0
    MB = 30.0
    W = CHART_W
    cell = max(14.0, min(44.0, (W - ML - 8.0) / ncols))
    plot_w = ncols * cell
    plot_h = nrows * cell
    H = MT + plot_h + MB
    src = txt(chart.get("source_ref") or "matrix")

    parts = [f'<rect x="{ff(ML)}" y="{ff(MT)}" width="{ff(plot_w)}" height="{ff(plot_h)}" fill="#fdfdfd" stroke="#cbd5e1" stroke-width="1"/>']
    for ri, ci, fv in cells:
        t = (fv - vmin) / (vmax - vmin) if vmax > vmin else 0.5
        r, g, b = _viridis_rgb(t)
        color = _rgb_hex(r, g, b)
        x = ML + ci * cell
        y = MT + ri * cell
        parts.append(f'<rect x="{ff(x)}" y="{ff(y)}" width="{ff(cell)}" height="{ff(cell)}" fill="{color}" stroke="#ffffff" stroke-width="1" data-source="{esc(cell_tag(src, ri, ci))}"/>')
        lum = 0.299 * r / 255.0 + 0.587 * g / 255.0 + 0.114 * b / 255.0
        tc = "#0f172a" if lum > 0.6 else "#ffffff"
        parts.append(f'<text x="{ff(x + cell / 2)}" y="{ff(y + cell / 2 + 3.5)}" text-anchor="middle" font-size="9" fill="{tc}">{fmt(fv)}</text>')
    for ci in range(ncols):
        cx = ML + (ci + 0.5) * cell
        parts.append(f'<text x="{ff(cx)}" y="{ff(MT - 5)}" text-anchor="middle" font-size="10" fill="#374151">{esc(truncate(lab(col_labels, ci, f"C{ci + 1}"), cell / 9.0))}</text>')
    for ri in range(nrows):
        cy = MT + (ri + 0.5) * cell + 3.5
        parts.append(f'<text x="{ff(ML - 6)}" y="{ff(cy)}" text-anchor="end" font-size="10" fill="#374151">{esc(truncate(lab(row_labels, ri, f"R{ri + 1}"), ML / 9.0))}</text>')
    return parts, W, H


# ---------------------------------------------------------------------------
# 视觉通道编码渲染（result 面板）
# ---------------------------------------------------------------------------

def render_encoding(enc: dict, legend: list, legend_map: dict):
    channel = txt(enc.get("channel") or "color").lower()
    if channel == "size":
        channel = "area"
    items = [it for it in (enc.get("items") or []) if isinstance(it, dict)]
    unit = txt(enc.get("unit"))
    src_fallback = txt(enc.get("source_ref"))
    if not items:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（编码无条目）")}</text>'], 200.0, 30.0

    label_x = 6.0
    label_w = 84.0
    visual_x = 100.0
    value_x = 226.0
    row_h = 24.0

    values = [float(it.get("value")) if is_valid_num(it.get("value")) else 0.0 for it in items]
    vmax = max((abs(v) for v in values), default=1.0)
    if vmax <= 0:
        vmax = 1.0

    parts = []
    for i, it in enumerate(items):
        y = 6.0 + i * row_h
        color = encoding_color(i)
        label = truncate(txt(it.get("label"), f"item{i + 1}"), label_w / 11.0)
        val = float(it.get("value")) if is_valid_num(it.get("value")) else 0.0
        attrs = ""
        if txt(it.get("source_ref")):
            attrs += f' data-source="{esc(txt(it.get("source_ref")))}"'
        elif src_fallback:
            attrs += f' data-source="{esc(src_fallback)}"'

        parts.append(f'<text x="{ff(label_x)}" y="{ff(y + 14)}" font-size="11.5" fill="#0f172a">{esc(label)}</text>')
        if channel == "color":
            parts.append(f'<rect{attrs} x="{ff(visual_x)}" y="{ff(y + 2)}" width="16" height="16" fill="{esc(color)}" stroke="#334155" stroke-width="0.8"/>')
        elif channel == "length":
            bar_len = 118.0 * (abs(val) / vmax)
            if val < 0:
                x0, x1 = visual_x - bar_len, visual_x
            else:
                x0, x1 = visual_x, visual_x + bar_len
            parts.append(f'<rect{attrs} x="{ff(min(x0, x1))}" y="{ff(y + 5)}" width="{ff(abs(x1 - x0))}" height="10" fill="{esc(color)}" stroke="none"/>')
            parts.append(f'<line x1="{ff(visual_x)}" y1="{ff(y + 1)}" x2="{ff(visual_x)}" y2="{ff(y + 19)}" stroke="#94a3b8" stroke-width="0.8" stroke-dasharray="2,2"/>')
        elif channel in ("area", "size"):
            r = 13.0 * math.sqrt(abs(val) / vmax)
            parts.append(f'<circle{attrs} cx="{ff(visual_x + 8)}" cy="{ff(y + 10)}" r="{ff(r)}" fill="{esc(color)}" stroke="none"/>')
        else:  # 未知 channel 退化为色块
            parts.append(f'<rect{attrs} x="{ff(visual_x)}" y="{ff(y + 2)}" width="16" height="16" fill="{esc(color)}" stroke="#334155" stroke-width="0.8"/>')

        val_txt = fmt(val) + (f" {unit}" if unit else "")
        parts.append(f'<text x="{ff(value_x)}" y="{ff(y + 14)}" font-size="11" fill="#334155">{esc(truncate(val_txt, 18))}</text>')

    h = 6.0 + len(items) * row_h + 2.0
    if unit and channel in ("color", "area", "length", "size"):
        parts.append(f'<text x="{ff(label_x)}" y="{ff(h + 14)}" font-size="10" fill="#64748b">{esc("单位: " + unit)}</text>')
        h += 16.0
    return parts, 300.0, h


# ---------------------------------------------------------------------------
# 文字要点面板（question / conclusion）
# ---------------------------------------------------------------------------

def render_bullets(bullets: list, role_color: str, src_fallback: str):
    bullets = [b for b in bullets if isinstance(b, dict)]
    if not bullets:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（无内容）")}</text>'], 120.0, 26.0

    max_eq = (MAX_BODY_W - BULLET_INDENT - 10.0) / (FONT_BODY * 1.08)
    parts = []
    y = 14.0
    max_w = 0.0
    for b in bullets:
        text = txt(b.get("text"))
        if not text:
            continue
        lines = wrap_text(text, max_eq)
        attrs = ""
        if txt(b.get("source_ref")):
            attrs = f' data-source="{esc(txt(b.get("source_ref")))}"'
        elif src_fallback:
            attrs = f' data-source="{esc(src_fallback)}"'
        parts.append(f'<g{attrs}>')
        parts.append(f'<circle cx="{ff(BULLET_INDENT - 6)}" cy="{ff(y - 4)}" r="2.6" fill="{esc(role_color)}"/>')
        for li, line in enumerate(lines):
            parts.append(f'<text x="{ff(BULLET_INDENT + 6)}" y="{ff(y)}" font-size="{FONT_BODY:.1f}" fill="#1e293b">{esc(line)}</text>')
            max_w = max(max_w, BULLET_INDENT + 6 + tw(line, FONT_BODY))
            y += LINE_H
        y += BULLET_GAP
        parts.append("</g>")
    if not parts:
        return [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（无内容）")}</text>'], 120.0, 26.0
    h = max(y - BULLET_GAP + 2.0, 26.0)
    return parts, min(max_w, MAX_BODY_W), h


# ---------------------------------------------------------------------------
# 面板测量与分发
# ---------------------------------------------------------------------------

def _panel_content_kind(panel: dict) -> str:
    role = txt(panel.get("role")).lower()
    chart = panel.get("chart")
    enc = panel.get("encoding")
    diagram = panel.get("diagram")
    bullets = panel.get("bullets")

    if role in ("question", "conclusion"):
        return "bullets"
    if role == "method":
        d = diagram if isinstance(diagram, dict) else {}
        if (d.get("entities") or []):
            return "diagram"
        return "bullets" if isinstance(bullets, list) and bullets else "placeholder"
    if role == "result":
        c = chart if isinstance(chart, dict) else {}
        if (c.get("series") or c.get("matrix") or c.get("chart_type")):
            return "chart"
        e = enc if isinstance(enc, dict) else {}
        if (e.get("items") or e.get("channel")):
            return "encoding"
        return "bullets" if isinstance(bullets, list) and bullets else "placeholder"
    # 未知角色：按可用内容降级
    c = chart if isinstance(chart, dict) else {}
    if c.get("series") or c.get("matrix") or c.get("chart_type"):
        return "chart"
    e = enc if isinstance(enc, dict) else {}
    if e.get("items") or e.get("channel"):
        return "encoding"
    d = diagram if isinstance(diagram, dict) else {}
    if d.get("entities"):
        return "diagram"
    if isinstance(bullets, list) and bullets:
        return "bullets"
    return "placeholder"


def measure_panel(panel: dict, legend: list, legend_map: dict, theme: dict | None = None) -> dict:
    role = txt(panel.get("role")).lower()
    header = txt(panel.get("header"), {"question": "研究问题", "method": "研究方法", "result": "研究结果", "conclusion": "研究结论"}.get(role, "面板"))
    header = truncate(header, 16.0)
    src_fallback = txt(panel.get("source_ref"))
    kind = _panel_content_kind(panel)
    role_color = (theme["role_colors"].get(role) if theme else None) or ROLE_META.get(role, DEFAULT_ROLE_META)["color"]
    role_fill = (theme["role_fills"].get(role) if theme else None) or "#ffffff"

    enc_n = 0
    if kind == "diagram":
        fragment, nat_w, nat_h = render_mini_diagram(panel.get("diagram") or {}, legend_map)
        body_w = min(nat_w, MAX_BODY_W)
        body_h = min(nat_h, MAX_BODY_H)
    elif kind == "chart":
        fragment, nat_w, nat_h = render_chart(panel.get("chart") or {}, legend_map, theme["chart_colors"] if theme else None)
        body_w = min(nat_w, MAX_BODY_W)
        body_h = min(nat_h, MAX_BODY_H)
    elif kind == "encoding":
        enc = panel.get("encoding") if isinstance(panel.get("encoding"), dict) else {}
        enc_items = [it for it in (enc.get("items") or []) if isinstance(it, dict)]
        fragment, nat_w, nat_h = render_encoding(enc, legend, legend_map)
        body_w = min(nat_w, MAX_BODY_W)
        body_h = min(nat_h, MAX_BODY_H)
        enc_n = len(enc_items)
    elif kind == "bullets":
        fragment, body_w, body_h = render_bullets(panel.get("bullets") or [], role_color, src_fallback)
        nat_w, nat_h = body_w, body_h
    else:
        fragment = [f'<text x="6" y="18" font-size="{FONT_ANNOT:.1f}" fill="#94a3b8">{esc("（本面板无内容）")}</text>']
        body_w, body_h = 120.0, 26.0
        nat_w, nat_h = body_w, body_h

    header_w = tw(header, FONT_HEADER) + 26.0  # 角色徽章 + 间距
    return {
        "role": role, "header": header, "color": role_color, "fill": role_fill,
        "fragment": fragment, "kind": kind, "src": src_fallback,
        "body_w": body_w, "body_h": body_h, "header_w": header_w,
        "nat_w": nat_w, "nat_h": nat_h,
        "enc_n": enc_n,
    }


# ---------------------------------------------------------------------------
# 主 SVG 组装
# ---------------------------------------------------------------------------

def _normalize_panels(panels) -> list:
    out = []
    if isinstance(panels, list):
        out = [p for p in panels if isinstance(p, dict)]
    # 按问题→方法→结果→结论排序；未知角色保持原相对顺序排末尾
    def key(p):
        role = txt(p.get("role")).lower()
        return ROLE_ORDER.index(role) if role in ROLE_ORDER else 99

    return sorted(out, key=key)


def _normalize_legend(legend) -> list:
    return [lg for lg in (legend or []) if isinstance(lg, dict)] if isinstance(legend, list) else []


def build_abstract_svg(abstract: dict, palette_override: str | None = None) -> str:
    theme = load_palette_theme(palette_override or abstract.get("palette"))
    """抽象入口：从 abstract dict 生成完整 SVG 字符串（内部逐面板兜底）。"""
    title = truncate(txt(abstract.get("title")), 60.0)
    panels = _normalize_panels(abstract.get("panels"))
    legend = _normalize_legend(abstract.get("legend"))
    layout = abstract.get("layout") if isinstance(abstract.get("layout"), dict) else {}
    direction = txt(layout.get("direction") or "left_to_right").lower()
    columns_raw = layout.get("columns")

    legend_map = build_legend_map(legend)

    # 先量内容
    meas = [measure_panel(p, legend, legend_map, theme) for p in panels]
    n = len(meas)
    encoding_n = max((m.get("enc_n", 0) for m in meas), default=0)

    if n == 0:
        placeholder = (
            f'<g id="panel-P1" data-panel="empty">'
            f'<rect x="0" y="0" width="360" height="90" rx="8" fill="#ffffff" stroke="#cbd5e1" stroke-width="1"/>'
            f'<text x="18" y="34" font-size="{FONT_HEADER:.1f}" font-weight="bold" fill="#0f172a">{esc("图形摘要")}</text>'
            f'<text x="18" y="62" font-size="{FONT_BODY:.1f}" fill="#64748b">{esc("（abstract.panels 为空，无面板可渲染）")}</text>'
            f'</g>'
        )
        body = [f'<g id="panels" transform="translate({int(MARGIN)} {int(MARGIN if not title else TITLE_TOP)})">', placeholder, "</g>"]
        canvas_w = 360.0 + 2 * MARGIN
        panels_bottom = (MARGIN if not title else TITLE_TOP) + 90.0
        return _assemble(title, legend, legend_map, body, canvas_w, panels_bottom, encoding_n)

    # 列数解析：columns 决定横向排列数
    try:
        columns = int(columns_raw) if columns_raw is not None else 0
    except (TypeError, ValueError):
        columns = 0
    if columns <= 0:
        columns = 1 if direction == "top_to_bottom" else min(n, 4)
    columns = max(1, min(columns, n))
    rows = max(1, math.ceil(n / columns))

    # 面板放置顺序
    placement = []  # (panel_idx, row, col)
    if direction == "top_to_bottom":
        for i in range(n):
            col = i // rows
            row = i % rows
            placement.append((i, row, col))
    else:
        for i in range(n):
            row = i // columns
            col = i % columns
            placement.append((i, row, col))

    # 列宽 / 行高（先量内容再定网格）
    col_w = [0.0] * columns
    row_h = [0.0] * rows
    for i, r, c in placement:
        m = meas[i]
        panel_w = max(m["header_w"], m["body_w"]) + 2 * PAD_X
        panel_h = HEADER_H + PAD_Y + m["body_h"] + PAD_Y + FOOTER_H
        col_w[c] = max(col_w[c], panel_w)
        row_h[r] = max(row_h[r], panel_h)

    col_x = [0.0] * columns
    for j in range(1, columns):
        col_x[j] = col_x[j - 1] + col_w[j - 1] + GAP_X
    row_y = [0.0] * rows
    for i in range(1, rows):
        row_y[i] = row_y[i - 1] + row_h[i - 1] + GAP_Y

    panels_total_w = sum(col_w) + (columns - 1) * GAP_X
    panels_total_h = sum(row_h) + (rows - 1) * GAP_Y
    canvas_w = MARGIN + panels_total_w + MARGIN
    panels_top = TITLE_TOP if title else MARGIN
    panels_bottom = panels_top + panels_total_h

    # 面板渲染
    panel_parts = [f'<g id="panels" transform="translate({int(MARGIN)} {int(panels_top)})">']
    for i, r, c in placement:
        m = meas[i]
        px = col_x[c]
        py = row_y[r]
        pw = col_w[c]
        ph = row_h[r]
        role = m["role"] or "unknown"
        color = m["color"]
        src_attr = f' data-source="{esc(m["src"])}"' if m["src"] else ""

        panel_parts.append(f'<g id="panel-P{i + 1}" data-panel="{esc(role)}"{src_attr}>')
        panel_stroke = theme["panel_rule"] if theme else "#cbd5e1"
        panel_parts.append(f'<rect x="{ff(px)}" y="{ff(py)}" width="{ff(pw)}" height="{ff(ph)}" rx="8" fill="{esc(m["fill"])}" stroke="{esc(panel_stroke)}" stroke-width="1"/>')
        panel_parts.append(f'<rect x="{ff(px + 1)}" y="{ff(py + 8)}" width="4" height="{ff(max(10.0, ph - 16))}" rx="2" fill="{esc(color)}"/>')

        # 头部：角色徽章 + 面板标题
        gy = py + HEADER_H / 2.0
        glyph = ROLE_META.get(role, DEFAULT_ROLE_META)["glyph"]
        panel_parts.append(f'<circle cx="{ff(px + PAD_X + 9)}" cy="{ff(gy)}" r="9" fill="{esc(color)}"/>')
        panel_parts.append(f'<text x="{ff(px + PAD_X + 9)}" y="{ff(gy + 3.5)}" text-anchor="middle" font-size="10.5" font-weight="bold" fill="#ffffff">{esc(glyph)}</text>')
        panel_parts.append(f'<text x="{ff(px + PAD_X + 24)}" y="{ff(gy + 5)}" font-size="{FONT_HEADER:.1f}" font-weight="bold" fill="#0f172a">{esc(m["header"])}</text>')

        # 正文
        body_x = px + PAD_X
        body_y = py + HEADER_H + PAD_Y
        body_w = pw - 2 * PAD_X
        body_h = ph - HEADER_H - 2 * PAD_Y - FOOTER_H

        if m["kind"] in ("diagram", "chart"):
            _, nw, nh = _natural_size(m)
            s = min(1.0, body_w / nw if nw > 0 else 1.0, body_h / nh if nh > 0 else 1.0)
            tx = body_x + (body_w - nw * s) / 2.0
            ty = body_y + (body_h - nh * s) / 2.0
            panel_parts.append(f'<g transform="translate({ff(tx)} {ff(ty)}) scale({ff(s, 4)})">')
            panel_parts.extend(m["fragment"])
            panel_parts.append("</g>")
        else:
            panel_parts.append(f'<g transform="translate({ff(body_x)} {ff(body_y)})">')
            panel_parts.extend(m["fragment"])
            panel_parts.append("</g>")

        # 底部来源注记
        if m["src"]:
            panel_parts.append(f'<text x="{ff(px + pw - PAD_X)}" y="{ff(py + ph - 4)}" text-anchor="end" font-size="{FONT_ANNOT:.1f}" fill="#64748b">{esc("源: " + truncate(m["src"], 40))}</text>')
        panel_parts.append("</g>")
    if direction == "left_to_right" and columns >= 2:
        for i, r, c in placement:
            if c + 1 < columns:
                ax_x0 = col_x[c] + col_w[c] + 5.0
                ax_x1 = col_x[c + 1] - 5.0
                ax_y = row_y[r] + row_h[r] / 2.0
                panel_parts.append(
                    f'<line x1="{ff(ax_x0)}" y1="{ff(ax_y)}" x2="{ff(ax_x1 - 3.0)}" y2="{ff(ax_y)}" '
                    f'stroke="#64748b" stroke-width="2.0" marker-end="url(#flow-arrow)"/>'
                )
    panel_parts.append("</g>")

    body = panel_parts
    return _assemble(title, legend, legend_map, body, canvas_w, panels_bottom, encoding_n)


def _natural_size(m: dict):
    """返回面板正文片段的自然尺寸（未按面板上限压缩的原始尺寸）。"""
    return (None, m["nat_w"], m["nat_h"])


def _assemble(title: str, legend: list, legend_map: dict, body: list, canvas_w: float, panels_bottom: float, encoding_n: int = 0) -> str:
    # 图例布局（在已知宽度下折行）
    legend_parts = []
    n_legend_rows = 0
    legend_w = 0.0
    if legend:
        cur_x = 0.0
        row = 0
        max_w = canvas_w - 2 * MARGIN
        for i, lg in enumerate(legend):
            label = txt(lg.get("label") or lg.get("data_key") or lg.get("legend_id") or "")
            item_w = 22.0 + tw(label, 11.5) + 20.0
            if cur_x > 0 and cur_x + item_w > max_w:
                row += 1
                cur_x = 0.0
            legend_parts.append((cur_x, row, i, lg, label, item_w))
            cur_x += item_w
            legend_w = max(legend_w, cur_x)
        n_legend_rows = row + 1

    legend_top = panels_bottom + LEGEND_TOP_PAD
    final_h = (legend_top + n_legend_rows * LEGEND_LINE_H + MARGIN) if legend else (panels_bottom + MARGIN)
    final_w = max(canvas_w, legend_w + 2 * MARGIN, (tw(title, FONT_TITLE) if title else 0.0) + 2 * MARGIN, 280.0)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(round(final_w))}" height="{int(round(final_h))}" '
        f'viewBox="0 0 {int(round(final_w))} {int(round(final_h))}" '
        f'font-family="Noto Sans CJK SC, Noto Sans CJK JP, Droid Sans Fallback, DejaVu Sans, Arial, Helvetica, sans-serif" font-size="14">',
        "<defs>",
        '<marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,3 L0,6 z" fill="#1e293b"/></marker>',
        '<marker id="flow-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L6,3 L0,6 z" fill="#64748b"/></marker>',
        '<marker id="arrow-start" markerWidth="10" markerHeight="10" refX="0" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M8,0 L0,3 L8,6 z" fill="#1e293b"/></marker>',
        '<marker id="open" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,3 L0,6 z" fill="#fff" stroke="#1e293b" stroke-width="0.9"/></marker>',
        '<marker id="bar" markerWidth="12" markerHeight="12" refX="7" refY="6" orient="auto" markerUnits="strokeWidth"><path d="M7,1 L7,11" stroke="#b91c1c" stroke-width="2.2" fill="none"/></marker>',
        "</defs>",
        f'<rect id="canvas-background" x="0" y="0" width="{int(round(final_w))}" height="{int(round(final_h))}" fill="#ffffff"/>',
    ]

    if title:
        parts.append(f'<g id="title">')
        parts.append(f'<text x="{int(round(final_w / 2))}" y="27" text-anchor="middle" font-size="{FONT_TITLE:.1f}" font-weight="bold" fill="#0f172a">{esc(title)}</text>')
        parts.append("</g>")

    parts.extend(body)

    if legend:
        parts.append(f'<g id="legend" transform="translate({int(MARGIN)} {int(legend_top)})">')
        for lx, row_idx, li, lg, label, item_w in legend_parts:
            ly = row_idx * LEGEND_LINE_H
            # 视觉通道编码的图例与编码一一对应：前 encoding_n 项强制取 Okabe-Ito
            color = encoding_color(li) if li < encoding_n else txt(lg.get("color"), OKABE_ITO[0])
            shape = txt(lg.get("shape") or "circle").lower()
            lsrc = txt(lg.get("source_ref"))
            lattr = f' data-source="{esc(lsrc)}"' if lsrc else ""
            parts.append(f'<g{lattr}>')
            if shape == "square":
                parts.append(f'<rect x="{ff(lx)}" y="{ff(ly + 5)}" width="11" height="11" fill="{esc(color)}"/>')
            elif shape == "triangle":
                parts.append(f'<polygon points="{ff(lx + 5.5)},{ff(ly + 4)} {ff(lx)},{ff(ly + 15)} {ff(lx + 11)},{ff(ly + 15)}" fill="{esc(color)}"/>')
            elif shape in ("line", "dashed_arrow", "arrow"):
                dash = ' stroke-dasharray="4,2"' if shape == "dashed_arrow" else ""
                parts.append(f'<line x1="{ff(lx)}" y1="{ff(ly + 10)}" x2="{ff(lx + 14)}" y2="{ff(ly + 10)}" stroke="{esc(color)}" stroke-width="2"{dash}/>')
            else:
                parts.append(f'<circle cx="{ff(lx + 5.5)}" cy="{ff(ly + 10)}" r="5" fill="{esc(color)}"/>')
            parts.append(f'<text x="{ff(lx + 18)}" y="{ff(ly + 14)}" font-size="11.5" fill="#0f172a">{esc(label)}</text>')
            parts.append("</g>")
        parts.append("</g>")

    parts.append("</svg>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# result.json 解析 / 回写
# ---------------------------------------------------------------------------

def resolve_abstract(data) -> tuple:
    """定位 abstract dict，返回 (abstract_dict, container_dict)。"""
    if not isinstance(data, dict):
        return {}, None
    res = data.get("result")
    if isinstance(res, dict):
        if isinstance(res.get("abstract"), dict):
            return res["abstract"], res
        if isinstance(res.get("result"), dict) and isinstance(res["result"].get("abstract"), dict):
            return res["result"]["abstract"], res["result"]
    if isinstance(data.get("abstract"), dict):
        return data["abstract"], data
    if isinstance(res, dict):
        obj = {}
        res["abstract"] = obj
        return obj, res
    return {}, data


def write_back(data, result_path: str, svg_abs: str, abstract_obj, container) -> bool:
    try:
        src = [svg_abs]
        if isinstance(abstract_obj, dict):
            abstract_obj["source_files"] = _dedupe(list(abstract_obj.get("source_files") or []) + src)
            abstract_obj.setdefault("export_files", [])
        if isinstance(container, dict) and container is not abstract_obj:
            container["source_files"] = _dedupe(list(container.get("source_files") or []) + src)
            container.setdefault("export_files", [])
        if isinstance(data, dict):
            Path(result_path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            return True
    except OSError as e:
        print(f"[WARN] 回写 result.json 失败: {e}")
    return False


def _minimal_error_svg(msg: str) -> str:
    m = truncate(clean_str(msg), 120)
    w, h = 620, 120
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'font-family="Noto Sans CJK SC, Droid Sans Fallback, sans-serif" font-size="14">',
        f'<rect id="canvas-background" x="0" y="0" width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="20" y="34" font-size="16" font-weight="bold" fill="#0f172a">{esc("图形摘要生成失败")}</text>',
        f'<text x="20" y="62" font-size="12.5" fill="#64748b">{esc(m)}</text>',
        "</svg>",
    ])


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="从 result.json 生成确定性单页图形摘要 SVG")
    ap.add_argument("--result", required=True, help="result.json 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 SVG 路径")
    ap.add_argument("--palette", default=None, help="可选期刊配色 ID 或编号 1-11（见 references/palette-guide.md）")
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

    degraded = not isinstance(data, dict)
    if degraded:
        print("[WARN] result.json 顶层非对象，降级为空白摘要（不裸 traceback）")
        data = {}

    abstract_obj, container = resolve_abstract(data)
    if not isinstance(abstract_obj, dict):
        abstract_obj = {}

    op = Path(args.output)
    op.parent.mkdir(parents=True, exist_ok=True)

    try:
        svg = build_abstract_svg(abstract_obj, palette_override=args.palette)
        op.write_text(svg, encoding="utf-8")
    except Exception as e:  # 兜底：绝不裸 traceback
        svg = _minimal_error_svg(str(e))
        op.write_text(svg, encoding="utf-8")
        print(f"[FAIL] 摘要构建异常，已写出降级 SVG: {e}")
        return 1

    raw_panels = abstract_obj.get("panels") if isinstance(abstract_obj.get("panels"), list) else []
    n_panels = sum(1 for p in raw_panels if isinstance(p, dict))
    svg_abs = str(op.resolve())
    if degraded:
        print("[WARN] 顶层非对象，跳过 result.json 回写（避免覆盖原始文件）")
    else:
        written = write_back(data, args.result, svg_abs, abstract_obj, container)
        if written:
            print("[TRACE] 已回写 source_files/export_files 到 result.json")
        else:
            print("[WARN] 未回写 result.json（不影响出图）")
    print(f"[PASS] 已生成图形摘要 SVG（面板 {n_panels} 个）: {op}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
