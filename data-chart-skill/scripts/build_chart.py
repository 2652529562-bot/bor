#!/usr/bin/env python3
"""从 result.json 生成期刊级可编辑数据图表 SVG。

支持 chart_type：bar / barh / stacked_bar / line / scatter / box / heatmap / multi_panel。

双引擎架构：
1. 主引擎（matplotlib，需已安装 matplotlib）：使用 svg.fonttype='none' 保留全部 <text> 可选可编辑，
   提供出版级排版、误差棒、显著性括号、对数坐标、自动防重叠图例与去顶右边框（despine）。
2. 备选引擎（纯标准库 SVG）：当容器未安装 matplotlib 时自动降级，零外部依赖，
   提供柱/线/散点/热图/箱线的最小实现。

源数据溯源（赛题 #1）：
- 每个图元（柱/点/箱/热图单元格）在其 SVG 元素上写 data-source 属性，
  例如 data-source="S1.col2.r3"；
- 构建时回写 result.json，确保每个 series 都有 source_ref 与 row_refs 字段
  （row_refs 与数据点一一对应）。

用法:
  python scripts/build_chart.py --result /app/output/result.json -o /app/output/chart.svg
  python scripts/build_chart.py --result /app/output/result.json -o /app/output/chart.svg --engine stdlib
"""
from __future__ import annotations

import argparse
import io
import json
import math
import re
from pathlib import Path

W = 780
ML = 88
MR = 44

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# ---------------------------------------------------------------------------
# 基础文本 / 数值工具（与基座保持一致）
# ---------------------------------------------------------------------------


def clean_str(s: object) -> str:
    return _CTRL_RE.sub("", str(s))


def esc(s: object) -> str:
    cleaned = clean_str(s)
    return (
        cleaned
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def equiv_len(s: str) -> float:
    return sum(1.0 if ord(c) > 127 else 0.58 for c in s)


def is_valid_num(v) -> bool:
    if v is None or isinstance(v, bool):
        return False
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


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


def fmt(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.4g}"


def _as_int(v, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def sync_series_with_legend(series: list[dict], legend_mapping: list[dict]) -> list[dict]:
    if not legend_mapping:
        return series
    by_key = {}
    for lg in legend_mapping:
        for k in (lg.get("data_key"), lg.get("label")):
            if k:
                by_key[clean_str(k).strip().lower()] = lg
    synced = []
    for s in series:
        s_copy = dict(s)
        for k in (s.get("series_id"), s.get("label")):
            if k and clean_str(k).strip().lower() in by_key:
                lg = by_key[clean_str(k).strip().lower()]
                if lg.get("color"):
                    s_copy["color"] = lg["color"]
                if lg.get("shape"):
                    s_copy["shape"] = lg["shape"]
                if lg.get("label") and not s_copy.get("label"):
                    s_copy["label"] = lg["label"]
                break
        synced.append(s_copy)
    return synced


# ---------------------------------------------------------------------------
# 源数据溯源辅助函数
# ---------------------------------------------------------------------------

def series_source_ref(s: dict, si: int) -> str:
    """Return only a source anchor explicitly supplied by source evidence."""
    return clean_str(s.get("source_ref") or "").strip()


def series_errors(s: dict) -> list:
    for k in ("errors", "errors_sd", "errors_sem", "sd", "sem"):
        v = s.get(k)
        if isinstance(v, (list, tuple)):
            return list(v)
    return []


def series_row_refs(s: dict, n: int) -> list[str]:
    """Return supplied row anchors only; missing anchors remain missing."""
    refs = s.get("row_refs")
    if not isinstance(refs, list):
        return [""] * max(0, int(n))
    return [
        clean_str(refs[i]).strip() if i < len(refs) and refs[i] not in (None, "") else ""
        for i in range(max(0, int(n)))
    ]


def point_tag(source_ref: str, col_idx: int, row_ref: str) -> str:
    """柱/线/箱的溯源标签：S1.col2.r3。col 为 1 基列号。"""
    return f"{source_ref}.col{col_idx + 1}.{row_ref}"


def scatter_tag(source_ref: str, idx: int, row_ref: str) -> str:
    return f"{source_ref}.pt{idx + 1}.{row_ref}"


def cell_tag(source_ref: str, ri: int, ci: int) -> str:
    """热图单元格溯源标签：matrix.r1.c2。"""
    return f"{source_ref}.r{ri + 1}.c{ci + 1}"


def source_attr(source_ref: str, tag: str) -> str:
    """SVG source metadata is emitted only when an explicit source anchor exists."""
    return f' data-source="{esc(tag)}"' if source_ref else ""


def _series_data_len(s: dict) -> int:
    for key in ("values", "raw_groups", "groups", "summaries", "points"):
        v = s.get(key)
        if isinstance(v, list):
            return len(v)
    if isinstance(s.get("summary"), dict):
        return 1
    return 0


def ensure_traceability(data: dict) -> int:
    """Count series with explicit source anchors; never fabricate provenance."""
    res = data.get("result") or {}
    if not isinstance(res, dict):
        return 0
    chart = res.get("chart") or {}
    count = 0

    def inspect(series_list):
        nonlocal count
        for s in series_list or []:
            if not isinstance(s, dict):
                continue
            n = _series_data_len(s)
            refs = s.get("row_refs")
            if s.get("source_ref") and isinstance(refs, list) and len(refs) == n and all(
                isinstance(x, str) and x.strip() for x in refs
            ):
                count += 1

    if isinstance(chart, dict):
        inspect(chart.get("series"))
        for panel in chart.get("panels") or []:
            if isinstance(panel, dict):
                inspect(panel.get("series"))
    return count




# ---------------------------------------------------------------------------
# 箱线图统计工具（纯 Python，确定性）
# ---------------------------------------------------------------------------

def _median_of_sorted(vs: list[float]):
    n = len(vs)
    if n == 0:
        return None
    if n % 2 == 1:
        return float(vs[n // 2])
    return float((vs[n // 2 - 1] + vs[n // 2]) / 2.0)


def _summary_from_raw(raw) -> dict | None:
    if not isinstance(raw, (list, tuple)):
        return None
    vs = sorted(float(x) for x in raw if is_valid_num(x))
    if not vs:
        return None
    n = len(vs)
    med = _median_of_sorted(vs)
    if n % 2 == 1:
        q1 = _median_of_sorted(vs[: n // 2])
        q3 = _median_of_sorted(vs[n // 2 + 1:])
    else:
        q1 = _median_of_sorted(vs[: n // 2])
        q3 = _median_of_sorted(vs[n // 2:])
    q1 = float(q1)
    q3 = float(q3)
    iqr = q3 - q1
    lo = q1 - 1.5 * iqr
    hi = q3 + 1.5 * iqr
    outliers = [v for v in vs if v < lo or v > hi]
    whisker_lo = next((v for v in vs if v >= lo), vs[0])
    whisker_hi = next((v for v in reversed(vs) if v <= hi), vs[-1])
    return {
        "min": float(vs[0]),
        "q1": q1,
        "median": float(med),
        "q3": q3,
        "max": float(vs[-1]),
        "outliers": outliers,
        "whisker_lo": float(whisker_lo),
        "whisker_hi": float(whisker_hi),
    }


def _summary_from_dict(d) -> dict | None:
    if not isinstance(d, dict):
        return None
    keys = ("min", "q1", "median", "q3", "max")
    if not all(is_valid_num(d.get(k)) for k in keys):
        return None
    mn = float(d["min"])
    q1 = float(d["q1"])
    med = float(d["median"])
    q3 = float(d["q3"])
    mx = float(d["max"])
    # Never rewrite reported summary statistics to make an invalid record drawable.
    if not (mn <= q1 <= med <= q3 <= mx):
        return None
    iqr = q3 - q1
    whisker_lo = max(mn, q1 - 1.5 * iqr)
    whisker_hi = min(mx, q3 + 1.5 * iqr)
    outliers = [float(x) for x in (d.get("outliers") or []) if is_valid_num(x)]
    return {
        "min": mn,
        "q1": q1,
        "median": med,
        "q3": q3,
        "max": mx,
        "outliers": outliers,
        "whisker_lo": whisker_lo,
        "whisker_hi": whisker_hi,
    }


def _resolve_box_summaries(s: dict) -> list[dict]:
    """从 raw_groups 或 summary/groups/summaries 解析每组的五数概括。"""
    out = []
    raw = s.get("raw_groups")
    if isinstance(raw, list):
        for g in raw:
            if isinstance(g, dict):
                out.append(_summary_from_dict(g))
            elif isinstance(g, (list, tuple)):
                out.append(_summary_from_raw(g))
        return out
    gs = s.get("groups") or s.get("summaries")
    if isinstance(gs, list):
        for g in gs:
            if isinstance(g, dict):
                out.append(_summary_from_dict(g))
            elif isinstance(g, (list, tuple)):
                out.append(_summary_from_raw(g))
        return out
    if isinstance(s.get("summary"), dict):
        out.append(_summary_from_dict(s.get("summary")))
    return out


# ---------------------------------------------------------------------------
# 引擎 1：Matplotlib 出版级可编辑 SVG（svg.fonttype='none'）
# ---------------------------------------------------------------------------

def _mpl_marker(shape: str) -> str:
    return {
        "circle": "o",
        "square": "s",
        "triangle": "^",
        "diamond": "D",
    }.get((shape or "circle").lower(), "o")


def _preferred_cjk_fonts() -> list[str]:
    """动态检测容器内可用的 CJK 字体，保证中文文字以正确字形渲染（不乱码）。"""
    try:
        from matplotlib import font_manager
        available = {f.name for f in font_manager.fontManager.ttflist}
    except Exception:
        return []
    found = []
    for cand in ("Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK TC",
                 "Noto Serif CJK SC", "Droid Sans Fallback", "AR PL SungtiL GB",
                 "AR PL UMing CN", "WenQuanYi Zen Hei", "SimHei", "Microsoft YaHei"):
        if cand in available:
            found.append(cand)
    return found


def _gid_for(value: str, gid_map: dict[str, str]) -> str:
    token = f"dsrc-{len(gid_map)}"
    gid_map[token] = value
    return token


def _inject_data_sources(svg: str, gid_map: dict[str, str]) -> str:
    """把 matplotlib 通过 gid 打标的图元转成 data-source 属性（纯字符串注入，
    避免重新序列化 XML 破坏命名空间）。"""
    for token, val in gid_map.items():
        needle = f'id="{token}"'
        idx = svg.find(needle)
        if idx < 0:
            continue
        start = svg.rfind("<", 0, idx)
        if start < 0:
            continue
        end = svg.find(">", idx)
        if end < 0:
            continue
        tag = svg[start:end + 1]
        if "data-source=" in tag:
            continue
        attr = f' data-source="{esc(val)}"'
        if tag.endswith("/>"):
            new_tag = tag[:-2] + attr + "/>"
        else:
            new_tag = tag[:-1] + attr + ">"
        svg = svg[:start] + new_tag + svg[end + 1:]
    return svg


def _empty_legend_handle(ax, color: str, lbl: str):
    ax.plot([], [], color=color, label=lbl, marker="s", linestyle="none")


def _draw_heatmap_mpl(ax, chart: dict, gid_map: dict[str, str]) -> None:
    import matplotlib.pyplot as plt
    from matplotlib import colormaps as mpl_colormaps
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize, TwoSlopeNorm
    from matplotlib.patches import Rectangle

    matrix = chart.get("matrix") or []
    rows = [r for r in matrix if isinstance(r, (list, tuple))]
    if not rows:
        raise ValueError("chart.matrix 为空")
    nrows = len(rows)
    ncols = max((len(r) for r in rows), default=0)
    if ncols == 0:
        raise ValueError("chart.matrix 无列")

    cells = []
    flat = []
    for ri in range(nrows):
        row = rows[ri]
        for ci in range(ncols):
            v = row[ci] if ci < len(row) else None
            if is_valid_num(v):
                fv = float(v)
                cells.append((ri, ci, fv))
                flat.append(fv)
    if not cells:
        raise ValueError("chart.matrix 无有效数值")

    vmin = float(chart["vmin"]) if is_valid_num(chart.get("vmin")) else min(flat)
    vmax = float(chart["vmax"]) if is_valid_num(chart.get("vmax")) else max(flat)
    if vmax <= vmin:
        vmax = vmin + 1.0
    user_cmap = clean_str(chart.get("cmap") or "").strip()
    is_diverging = (vmin < 0.0 < vmax)
    cmap_name = user_cmap or ("RdBu_r" if is_diverging else "viridis")
    try:
        cmap = mpl_colormaps.get_cmap(cmap_name)
    except Exception:
        cmap = plt.get_cmap("viridis")
    if is_diverging and not user_cmap:
        norm = TwoSlopeNorm(vmin=vmin, vcenter=0.0, vmax=vmax)
    else:
        norm = Normalize(vmin=vmin, vmax=vmax)
    src = clean_str(chart.get("source_ref") or "").strip()
    annotate = bool(chart.get("show_values", True))

    for ri, ci, fv in cells:
        rgba = cmap(norm(fv))
        rect = Rectangle((ci, ri), 1.0, 1.0, facecolor=rgba, edgecolor="#ffffff", linewidth=0.6)
        ax.add_patch(rect)
        if src:
            rect.set_gid(_gid_for(cell_tag(src, ri, ci), gid_map))
        if annotate:
            lum = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]
            tc = "#0f172a" if lum > 0.6 else "#ffffff"
            ax.text(ci + 0.5, ri + 0.5, fmt(fv), ha="center", va="center", fontsize=9, color=tc)

    ax.set_xlim(0, ncols)
    ax.set_ylim(0, nrows)
    ax.invert_yaxis()
    ax.set_xticks([ci + 0.5 for ci in range(ncols)])
    ax.set_yticks([ri + 0.5 for ri in range(nrows)])
    row_labels = chart.get("row_labels") or []
    col_labels = chart.get("col_labels") or []

    def lab(seq, i, dflt):
        return clean_str(seq[i]) if i < len(seq) and seq[i] not in (None, "") else dflt

    ax.set_xticklabels([lab(col_labels, ci, f"C{ci + 1}") for ci in range(ncols)])
    ax.set_yticklabels([lab(row_labels, ri, f"R{ri + 1}") for ri in range(nrows)])
    xax = chart.get("x_axis") or {}
    yax = chart.get("y_axis") or {}
    xlabel = clean_str(xax.get("label") or "") + (f" ({clean_str(xax.get('unit'))})" if xax.get("unit") else "")
    ylabel = clean_str(yax.get("label") or "") + (f" ({clean_str(yax.get('unit'))})" if yax.get("unit") else "")
    if xlabel:
        ax.set_xlabel(xlabel, fontweight="semibold", color="#0f172a")
    if ylabel:
        ax.set_ylabel(ylabel, fontweight="semibold", color="#0f172a")
    sm = ScalarMappable(norm=norm, cmap=cmap)
    sm.set_array([])
    cbar = ax.figure.colorbar(sm, ax=ax, fraction=0.046, pad=0.04)
    cbar.outline.set_linewidth(0.8)
    cbar.outline.set_edgecolor("#334155")
    cbar_lbl = clean_str(yax.get("unit") or chart.get("colorbar_label") or "")
    if cbar_lbl:
        cbar.set_label(cbar_lbl, fontsize=10, color="#0f172a")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)


def _render_axes_mpl(ax, chart: dict, gid_map: dict[str, str], lm: list[dict] = ()) -> None:
    """把任意单面板子 chart 画进给定 Axes（multi_panel 与单图共用）。"""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    ctype = clean_str(chart.get("chart_type") or "bar").strip().lower()
    xax = chart.get("x_axis") or {}
    yax = chart.get("y_axis") or {}
    series = sync_series_with_legend(chart.get("series") or [], list(lm))
    show_values = bool(chart.get("show_values"))
    annotations = chart.get("annotations") or []
    log_y = bool(chart.get("log_y") or yax.get("scale") == "log")

    if ctype == "heatmap":
        _draw_heatmap_mpl(ax, chart, gid_map)
        return

    if not series:
        raise ValueError("chart.series 为空")

    categories = None
    if ctype != "scatter":
        categories = [clean_str(c) for c in (xax.get("categories") or [])]
        if ctype in ("box", "violin"):
            maxlen = max((len(_resolve_box_summaries(s)) for s in series), default=0)
        else:
            maxlen = max((len(s.get("values") or []) for s in series), default=0)
        if not categories:
            categories = [str(i + 1) for i in range(maxlen)]

    n_cat = len(categories or [])
    _PALETTES = {
        "okabe_ito": ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#332288"],
        "nature":    ["#3C5488", "#E64B35", "#00A087", "#4DBBD5", "#F39B7F", "#8491B4", "#91D1C2"],
        "science":   ["#3B4992", "#EE0000", "#008B45", "#631879", "#008280", "#BB0021", "#5F559B"],
    }
    pal_name = clean_str(chart.get("palette") or "okabe_ito").strip().lower()
    default_palette = _PALETTES.get(pal_name, _PALETTES["okabe_ito"])
    all_y_vals: list[float] = []

    if ctype == "barh":
        n_s = len(series)
        bar_h = 0.72 / max(1, n_s)
        y_indices = list(range(n_cat))
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si + 1}")
            vals = s.get("values") or []
            errs = series_errors(s)
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(vals))
            items = []
            for i in range(min(n_cat, len(vals))):
                if is_valid_num(vals[i]):
                    fv = float(vals[i])
                    e_val = abs(float(errs[i])) if i < len(errs) and is_valid_num(errs[i]) else 0.0
                    items.append((i, fv, e_val))
                    all_y_vals.extend([fv + e_val, fv - e_val])
            if items:
                xs = [fv for _, fv, _ in items]
                ys = [i - 0.36 + (si + 0.5) * bar_h for i, _, _ in items]
                es = [ev for _, _, ev in items]
                bars = ax.barh(
                    ys, xs, height=bar_h * 0.92, color=color, label=lbl,
                    xerr=es if any(e > 0 for e in es) else None,
                    error_kw={"ecolor": "#0f172a", "elinewidth": 1.1, "capsize": 3},
                    zorder=3,
                )
                for b, (i, fv, _ev) in zip(bars, items):
                    if src and i < len(rows) and rows[i]:
                        b.set_gid(_gid_for(point_tag(src, i, rows[i]), gid_map))
                    if show_values:
                        ax.text(
                            b.get_width() + (max(all_y_vals or [1.0]) * 0.015),
                            b.get_y() + b.get_height() / 2.0,
                            fmt(fv), va="center", ha="left", fontsize=9, color="#334155",
                        )
            else:
                _empty_legend_handle(ax, color, lbl)
        ax.set_yticks(y_indices)
        ax.set_yticklabels(categories)
        ax.invert_yaxis()
        ax.xaxis.grid(True, zorder=0)
        ylabel = clean_str(yax.get("label") or "") + (f" ({clean_str(yax.get('unit'))})" if yax.get("unit") else "")
        if ylabel:
            ax.set_xlabel(ylabel, fontweight="semibold", color="#0f172a")

    elif ctype == "stacked_bar":
        x_indices = list(range(n_cat))
        pos_bottom = [0.0] * n_cat
        neg_bottom = [0.0] * n_cat
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si + 1}")
            vals = s.get("values") or []
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(vals))
            heights = []
            bottoms = []
            positions = []
            items = []
            for i in range(min(n_cat, len(vals))):
                if not is_valid_num(vals[i]):
                    continue
                v = float(vals[i])
                positions.append(i)
                heights.append(v)
                if v >= 0:
                    bottoms.append(pos_bottom[i])
                    pos_bottom[i] += v
                else:
                    bottoms.append(neg_bottom[i])
                    neg_bottom[i] += v
                all_y_vals.extend([pos_bottom[i], neg_bottom[i]])
                items.append((i, v))
            bars = ax.bar(positions, heights, bottom=bottoms, width=0.56, color=color,
                          edgecolor="#ffffff", linewidth=0.6, label=lbl, zorder=3)
            for bar, (i, v_val) in zip(bars, items):
                if src and i < len(rows) and rows[i]:
                    bar.set_gid(_gid_for(point_tag(src, i, rows[i]), gid_map))
                if show_values and abs(v_val) > 0:
                    cy = bar.get_y() + bar.get_height() / 2.0
                    ax.text(bar.get_x() + bar.get_width() / 2.0, cy, fmt(v_val),
                            ha="center", va="center", fontsize=8.5, fontweight="semibold", color="#ffffff", zorder=5)
        ax.set_xticks(x_indices)
        ax.set_xticklabels(categories)
        ax.yaxis.grid(True, zorder=0)

    elif ctype == "bar":
        n_s = len(series)
        bar_w = 0.72 / max(1, n_s)
        x_indices = list(range(n_cat))
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si + 1}")
            vals = s.get("values") or []
            errs = series_errors(s)
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(vals))
            items = []
            for i in range(min(n_cat, len(vals))):
                if is_valid_num(vals[i]):
                    fv = float(vals[i])
                    e_val = abs(float(errs[i])) if i < len(errs) and is_valid_num(errs[i]) else 0.0
                    items.append((i, fv, e_val))
                    all_y_vals.extend([fv + e_val, fv - e_val])
            if items:
                xs = [i - 0.36 + (si + 0.5) * bar_w for i, _, _ in items]
                ys = [fv for _, fv, _ in items]
                es = [ev for _, _, ev in items]
                bars = ax.bar(
                    xs, ys, width=bar_w * 0.92, color=color, label=lbl,
                    yerr=es if any(e > 0 for e in es) else None,
                    error_kw={"ecolor": "#0f172a", "elinewidth": 1.1, "capsize": 3},
                    zorder=3,
                )
                for b, (i, fv, ev) in zip(bars, items):
                    if src and i < len(rows) and rows[i]:
                        b.set_gid(_gid_for(point_tag(src, i, rows[i]), gid_map))
                    if show_values:
                        y_top = (fv + ev) if fv >= 0 else fv
                        ax.text(
                            b.get_x() + b.get_width() / 2.0,
                            y_top + (max(all_y_vals or [1.0]) * 0.02),
                            fmt(fv), ha="center", va="bottom", fontsize=9, color="#334155",
                        )
            else:
                _empty_legend_handle(ax, color, lbl)
        ax.set_xticks(x_indices)
        ax.set_xticklabels(categories)
        ax.yaxis.grid(True, zorder=0)

    elif ctype == "line":
        x_indices = list(range(n_cat))
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si + 1}")
            marker = _mpl_marker(s.get("shape") or "circle")
            vals = s.get("values") or []
            errs = series_errors(s)
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(vals))
            valid = []
            for i in range(min(n_cat, len(vals))):
                if is_valid_num(vals[i]):
                    fv = float(vals[i])
                    ev = abs(float(errs[i])) if i < len(errs) and is_valid_num(errs[i]) else 0.0
                    valid.append((i, fv, ev))
                    all_y_vals.extend([fv + ev, fv - ev])
            if not valid:
                _empty_legend_handle(ax, color, lbl)
                continue
            segments = []
            seg = []
            for item in valid:
                if seg and item[0] != seg[-1][0] + 1:
                    segments.append(seg)
                    seg = []
                seg.append(item)
            if seg:
                segments.append(seg)
            first = True
            for seg in segments:
                sx = [it[0] for it in seg]
                sy = [it[1] for it in seg]
                se = [it[2] for it in seg]
                if len(sx) >= 2:
                    ax.plot(sx, sy, color=color, linewidth=2.0, zorder=3)
                use_band = bool(s.get("band") or chart.get("error_style") == "band")
                ci_lo = s.get("ci_low") if isinstance(s.get("ci_low"), list) else None
                ci_hi = s.get("ci_high") if isinstance(s.get("ci_high"), list) else None
                if ci_lo and ci_hi and len(ci_lo) >= len(sx) and len(ci_hi) >= len(sx):
                    lo_v = [float(ci_lo[it[0]]) for it in seg]
                    hi_v = [float(ci_hi[it[0]]) for it in seg]
                    ax.fill_between(sx, lo_v, hi_v, color=color, alpha=0.16, linewidth=0, zorder=2)
                    all_y_vals.extend(lo_v + hi_v)
                elif any(e > 0 for e in se):
                    if use_band and len(sx) >= 2:
                        lo_v = [y - e for y, e in zip(sy, se)]
                        hi_v = [y + e for y, e in zip(sy, se)]
                        ax.fill_between(sx, lo_v, hi_v, color=color, alpha=0.16, linewidth=0, zorder=2)
                    else:
                        ax.errorbar(sx, sy, yerr=se, fmt="none", ecolor=color,
                                    elinewidth=1.1, capsize=3, zorder=3)
                for it in seg:
                    i, fv, _ev = it
                    p = ax.plot([i], [fv], marker=marker, markersize=5.5, linestyle="none",
                                color=color, markeredgecolor="#ffffff", markeredgewidth=0.5,
                                label=lbl if first else None, zorder=4)
                    if src and i < len(rows) and rows[i]:
                        p[0].set_gid(_gid_for(point_tag(src, i, rows[i]), gid_map))
                    first = False
        ax.set_xticks(x_indices)
        ax.set_xticklabels(categories)
        ax.yaxis.grid(True, zorder=0)

    elif ctype == "scatter":
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si + 1}")
            marker = _mpl_marker(s.get("shape") or "circle")
            pts = [(float(pt[0]), float(pt[1])) for pt in (s.get("points") or [])
                   if len(pt) >= 2 and is_valid_num(pt[0]) and is_valid_num(pt[1])]
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(pts))
            if pts:
                for idx, (px, py) in enumerate(pts):
                    p = ax.plot([px], [py], marker=marker, markersize=6.5, linestyle="none",
                                color=color, markeredgecolor="#ffffff", markeredgewidth=0.5,
                                label=lbl if idx == 0 else None, zorder=3)
                    if src and idx < len(rows) and rows[idx]:
                        p[0].set_gid(_gid_for(scatter_tag(src, idx, rows[idx]), gid_map))
                    all_y_vals.append(py)
                if (s.get("trendline") or chart.get("trendline")) and len(pts) >= 3:
                    try:
                        import numpy as np
                        from scipy.stats import linregress
                        xs_arr = np.array([pt[0] for pt in pts], dtype=float)
                        ys_arr = np.array([pt[1] for pt in pts], dtype=float)
                        res_lr = linregress(xs_arr, ys_arr)
                        x_fit = np.linspace(xs_arr.min(), xs_arr.max(), 80)
                        y_fit = res_lr.slope * x_fit + res_lr.intercept
                        ax.plot(x_fit, y_fit, color=color, linestyle="--", linewidth=1.6, alpha=0.85, zorder=2)
                        r2 = res_lr.rvalue ** 2
                        p_str = f"p={res_lr.pvalue:.2e}" if res_lr.pvalue < 0.001 else f"p={res_lr.pvalue:.3f}"
                        ax.text(0.03, 0.95 - si * 0.08, f"{lbl}: $R^2$={r2:.3f}, {p_str}",
                                transform=ax.transAxes, fontsize=8.5, color=color, fontweight="semibold", va="top")
                    except Exception:
                        pass
            else:
                _empty_legend_handle(ax, color, lbl)
        ax.grid(True, zorder=0)

    elif ctype == "box":
        n_s = len(series)
        box_w = 0.6 / max(1, n_s)
        x_indices = list(range(n_cat))
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si + 1}")
            summaries = _resolve_box_summaries(s)
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(summaries))
            first = True
            drew = False
            for gi, sm in enumerate(summaries):
                if not sm:
                    continue
                cx = gi - 0.3 + (si + 0.5) * box_w
                half = box_w * 0.5
                q1, q3, med = sm["q1"], sm["q3"], sm["median"]
                wlo, whi = sm["whisker_lo"], sm["whisker_hi"]
                tag = point_tag(src, gi, rows[gi])
                rect = Rectangle((cx - half, q1), box_w, q3 - q1, facecolor=color, alpha=0.22,
                                 edgecolor=color, linewidth=1.4, label=lbl if first else None, zorder=3)
                ax.add_patch(rect)
                rect.set_gid(_gid_for(tag, gid_map))
                med_line = ax.plot([cx - half, cx + half], [med, med], color=color,
                                   linewidth=2.0, zorder=4)[0]
                med_line.set_gid(_gid_for(tag, gid_map))
                ax.plot([cx, cx], [q3, whi], color=color, linewidth=1.1, zorder=3)
                ax.plot([cx, cx], [q1, wlo], color=color, linewidth=1.1, zorder=3)
                cap = half * 0.6
                ax.plot([cx - cap, cx + cap], [whi, whi], color=color, linewidth=1.1, zorder=3)
                ax.plot([cx - cap, cx + cap], [wlo, wlo], color=color, linewidth=1.1, zorder=3)
                for o in (sm.get("outliers") or []):
                    if is_valid_num(o):
                        p = ax.plot([cx], [float(o)], marker="o", markersize=4.5, linestyle="none",
                                    markerfacecolor=color, markeredgecolor="#ffffff",
                                    markeredgewidth=0.4, zorder=5)[0]
                        p.set_gid(_gid_for(tag, gid_map))
                        all_y_vals.append(float(o))
                all_y_vals.extend([q1, q3, med, wlo, whi, sm["min"], sm["max"]])
                first = False
                drew = True
            if not drew:
                _empty_legend_handle(ax, color, lbl)
        ax.set_xticks(x_indices)
        ax.set_xticklabels(categories)
        ax.yaxis.grid(True, zorder=0)
    elif ctype == "violin":
        import numpy as np
        rng = np.random.default_rng(42)
        n_s = len(series)
        box_w = 0.62 / max(1, n_s)
        x_indices = list(range(n_cat))
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si + 1}")
            raw_list = s.get("raw_groups") or s.get("groups") or []
            summaries = _resolve_box_summaries(s)
            src = series_source_ref(s, si)
            rows = series_row_refs(s, max(len(raw_list), len(summaries)))
            first = True
            drew = False
            for gi in range(max(len(raw_list), len(summaries))):
                cx = gi - 0.31 + (si + 0.5) * box_w
                raw_vals = [float(v) for v in raw_list[gi] if is_valid_num(v)] if gi < len(raw_list) and isinstance(raw_list[gi], list) else []
                sm = summaries[gi] if gi < len(summaries) else None
                tag = point_tag(src, gi, rows[gi]) if gi < len(rows) else ""
                if len(raw_vals) >= 3:
                    vp = ax.violinplot([raw_vals], positions=[cx], widths=box_w * 0.85, showmeans=False, showmedians=False, showextrema=False)
                    for body in vp["bodies"]:
                        body.set_facecolor(color)
                        body.set_edgecolor(color)
                        body.set_alpha(0.28)
                        body.set_linewidth(1.1)
                        if src and gi < len(rows) and rows[gi]:
                            body.set_gid(_gid_for(tag, gid_map))
                    jitter = rng.uniform(-box_w * 0.16, box_w * 0.16, size=len(raw_vals))
                    ax.scatter([cx + j for j in jitter], raw_vals, s=16, color=color, alpha=0.65, edgecolors="#ffffff", linewidths=0.4, zorder=4)
                if sm:
                    q1, q3, med = sm["q1"], sm["q3"], sm["median"]
                    ibw = box_w * 0.24
                    rect = Rectangle((cx - ibw / 2, q1), ibw, max(1e-9, q3 - q1), facecolor=color, alpha=0.55,
                                     edgecolor="#0f172a", linewidth=0.9, label=lbl if first else None, zorder=5)
                    ax.add_patch(rect)
                    if src and gi < len(rows) and rows[gi]:
                        rect.set_gid(_gid_for(tag, gid_map))
                    ax.plot([cx - ibw / 2, cx + ibw / 2], [med, med], color="#ffffff", linewidth=1.8, zorder=6)
                    all_y_vals.extend([sm["min"], sm["max"], q1, q3, med])
                    first = False
                    drew = True
            if not drew:
                _empty_legend_handle(ax, color, lbl)
        ax.set_xticks(x_indices)
        ax.set_xticklabels(categories)
        ax.yaxis.grid(True, zorder=0)
    else:
        raise ValueError(f"不支持的 chart_type: {ctype}")

    if not all_y_vals:
        raise ValueError("chart 无有效数值数据")

    # 轴标题与旋转 / 对数坐标 / 0 基线
    if ctype != "barh":
        xlabel = clean_str(xax.get("label") or "") + (f" ({clean_str(xax.get('unit'))})" if xax.get("unit") else "")
        ylabel = clean_str(yax.get("label") or "") + (f" ({clean_str(yax.get('unit'))})" if yax.get("unit") else "")
        if xlabel:
            ax.set_xlabel(xlabel, fontweight="semibold", color="#0f172a")
        if ylabel:
            ax.set_ylabel(ylabel, fontweight="semibold", color="#0f172a")
        if categories and (len(categories) > 6 or max((equiv_len(c) for c in categories), default=1.0) > 8.0):
            plt.setp(ax.get_xticklabels(), rotation=28, ha="right")
        if log_y and min(all_y_vals) > 0:
            ax.set_yscale("log")
        elif ctype in ("bar", "stacked_bar"):
            y_min_val = min(0.0, min(all_y_vals) * 1.12)
            y_max_val = max(0.0, max(all_y_vals) * (1.24 if (show_values or annotations) else 1.15))
            if y_max_val > y_min_val:
                ax.set_ylim(y_min_val, y_max_val)
            ax.axhline(0, color="#334155", linewidth=1.0, zorder=2)
        elif ctype == "box":
            lo, hi = min(all_y_vals), max(all_y_vals)
            if lo == hi:
                lo, hi = lo - 1.0, hi + 1.0
            else:
                pad = (hi - lo) * 0.08
                lo, hi = lo - pad, hi + pad
            ax.set_ylim(lo, hi)

    # 显著性括号（annotations）
    if annotations and categories and ctype not in ("barh", "heatmap"):
        top_y = max(all_y_vals)
        span = max(1e-6, top_y - min(0.0, min(all_y_vals)))
        for a_idx, ann in enumerate(annotations):
            c1, c2 = int(ann.get("from_idx", 0)), int(ann.get("to_idx", 0))
            lbl = clean_str(ann.get("label") or "").strip()
            if 0 <= c1 < len(categories) and 0 <= c2 < len(categories) and lbl:
                y_b = top_y + span * ((0.18 if show_values else 0.12) + a_idx * 0.12)
                ax.plot([c1, c1, c2, c2], [y_b - span * 0.02, y_b, y_b, y_b - span * 0.02],
                        color="#0f172a", linewidth=1.1, zorder=4)
                ax.text((c1 + c2) / 2.0, y_b + span * 0.012, lbl, ha="center", va="bottom",
                        fontsize=10, fontweight="bold", color="#0f172a")
        cur_lo, cur_hi = ax.get_ylim()
        need_hi = top_y + span * (0.20 + len(annotations) * 0.11)
        if need_hi > cur_hi:
            ax.set_ylim(cur_lo, need_hi)

    # 去顶右边框
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    # 面板标题与面板内图例（避免两者碰撞）
    panel_title = clean_str(chart.get("title") or "").strip()
    handles, labels = ax.get_legend_handles_labels()
    if panel_title and handles:
        ax.set_title(panel_title, loc="left", fontsize=11, fontweight="bold", color="#0f172a", pad=24)
        ncol = min(len(handles), 3)
        ax.legend(
            handles, labels,
            loc="lower left",
            bbox_to_anchor=(0.0, 1.005),
            ncol=ncol,
            frameon=False,
            fontsize=9,
        )
    elif panel_title:
        ax.set_title(panel_title, loc="left", fontsize=11, fontweight="bold", color="#0f172a", pad=10)
    elif handles:
        ncol = min(len(handles), 4)
        ax.legend(
            handles, labels,
            loc="lower center",
            bbox_to_anchor=(0.5, 1.02),
            ncol=ncol,
            frameon=False,
        )


def _mpl_figsize_for(chart: dict, ctype: str) -> tuple[float, float]:
    series = chart.get("series") or []
    fig_h = 5.0
    if ctype == "barh":
        n = max((len(s.get("values") or []) for s in series), default=0)
        if n > 6:
            fig_h = max(4.6, 0.48 * n + 1.8)
    return 8.2, fig_h


def _build_multi_mpl(chart: dict, title: str, gid_map: dict[str, str], png_out: Path | None = None, pdf_out: Path | None = None, dpi: int = 300) -> str:
    import matplotlib.pyplot as plt

    panels = chart.get("panels") or []
    if not panels:
        raise ValueError("multi_panel 的 panels 为空")
    n = len(panels)
    ncols = _as_int(chart.get("ncols"), 0) or max(1, min(n, math.ceil(n ** 0.5)))
    nrows = _as_int(chart.get("nrows"), 0) or max(1, math.ceil(n / ncols))
    sharex = bool(chart.get("share_x") or chart.get("sharex"))
    sharey = bool(chart.get("share_y") or chart.get("sharey"))
    fig_w = max(8.6, ncols * 4.6)
    fig_h = max(5.4, nrows * 4.2)
    fig, axes = plt.subplots(nrows, ncols, figsize=(fig_w, fig_h), dpi=150,
                             sharex=sharex, sharey=sharey, squeeze=False)
    fig.patch.set_facecolor("#ffffff")
    flat = [ax for row in axes for ax in row]
    lm = chart.get("legend_mapping") or []
    for i, panel in enumerate(panels):
        if i >= len(flat):
            break
        ax = flat[i]
        ax.set_facecolor("#fdfdfd")
        if not isinstance(panel, dict):
            ax.text(0.5, 0.5, f"面板 {i + 1} 无效", transform=ax.transAxes,
                    ha="center", va="center", fontsize=11, color="#94a3b8")
            continue
        try:
            _render_axes_mpl(ax, panel, gid_map, lm)
            plbl = clean_str(panel.get("panel_label") or chr(65 + i)).strip()
            if plbl:
                has_handles = bool(ax.get_legend_handles_labels()[0])
                has_ptitle = bool(clean_str(panel.get("title") or "").strip())
                py = 1.135 if (has_handles and has_ptitle) else 1.06
                ax.text(-0.10, py, plbl, transform=ax.transAxes, fontsize=13, fontweight="bold", color="#0f172a", va="bottom", ha="right")
        except ValueError as e:
            ax.text(0.5, 0.5, f"面板 {i + 1} 数据无效", transform=ax.transAxes,
                    ha="center", va="center", fontsize=11, color="#94a3b8")
    for ax in flat[n:]:
        ax.set_visible(False)
    if title:
        fig.suptitle(title, fontsize=13, fontweight="bold", color="#0f172a", y=0.98)
    fig.tight_layout(rect=[0, 0, 1, 0.93 if title else 0.97], h_pad=1.8, w_pad=1.6)
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    if png_out:
        png_out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(png_out), format="png", dpi=dpi, bbox_inches="tight")
    if pdf_out:
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(pdf_out), format="pdf", bbox_inches="tight")
    plt.close(fig)
    return _inject_data_sources(clean_str(buf.getvalue()), gid_map)


def build_chart_matplotlib(data: dict, png_out: Path | None = None, pdf_out: Path | None = None, dpi: int = 300) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cjk_fonts = _preferred_cjk_fonts()
    sans_fonts = cjk_fonts + ["DejaVu Sans", "Arial", "Helvetica", "Noto Sans CJK SC", "SimHei"]
    plt.rcParams.update({
        "svg.fonttype": "none",  # 关键：保留全部文字为 SVG <text>，绝不转路径
        "font.family": "sans-serif",
        "font.sans-serif": sans_fonts,
        "axes.edgecolor": "#334155",
        "axes.linewidth": 1.1,
        "grid.color": "#e2e8f0",
        "grid.linewidth": 0.7,
        "xtick.color": "#374151",
        "ytick.color": "#374151",
        "axes.labelsize": 11,
        "axes.titlesize": 13,
        "legend.fontsize": 10,
        "xtick.labelsize": 10,
        "ytick.labelsize": 10,
    })

    res = data.get("result") or {}
    chart = res.get("chart") or {}
    if not isinstance(chart, dict):
        raise ValueError("result.chart 需为对象")
    ctype = clean_str(chart.get("chart_type") or "bar").strip().lower()
    title = clean_str(res.get("title") or "").strip()
    gid_map: dict[str, str] = {}

    if ctype == "multi_panel":
        return _build_multi_mpl(chart, title, gid_map, png_out=png_out, pdf_out=pdf_out, dpi=dpi)

    fig_w, fig_h = _mpl_figsize_for(chart, ctype)
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=150)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#fdfdfd")

    _render_axes_mpl(ax, chart, gid_map, res.get("legend_mapping") or [])

    if title:
        fig.suptitle(title, fontsize=13, fontweight="bold", color="#0f172a", y=0.98)
    fig.tight_layout(rect=[0, 0, 1, 0.93 if title else 0.98])

    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    if png_out:
        png_out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(png_out), format="png", dpi=dpi, bbox_inches="tight")
    if pdf_out:
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(pdf_out), format="pdf", bbox_inches="tight")
    plt.close(fig)
    return _inject_data_sources(clean_str(buf.getvalue()), gid_map)


# ---------------------------------------------------------------------------
# 引擎 2：纯标准库 SVG 备选引擎
# ---------------------------------------------------------------------------

def layout_legend_rows(series: list[dict], start_x: int, max_x: int) -> list[tuple[int, int, dict]]:
    placed = []
    cur_x = start_x
    row = 0
    for s in series:
        lbl = clean_str(s.get("label") or s.get("series_id") or "")
        item_w = 22 + int(equiv_len(lbl) * 12) + 24
        if cur_x > start_x and cur_x + item_w > max_x:
            row += 1
            cur_x = start_x
        placed.append((cur_x, row, s))
        cur_x += item_w
    return placed


def _marker(x: float, y: float, shape: str, color: str, r: float, extra: str = "") -> str:
    attr = f' {extra}' if extra else ""
    if shape == "square":
        return f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" fill="{esc(color)}"{attr}/>'
    if shape == "triangle":
        return f'<polygon points="{x:.1f},{y - r:.1f} {x - r:.1f},{y + r:.1f} {x + r:.1f},{y + r:.1f}" fill="{esc(color)}"{attr}/>'
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{esc(color)}"{attr}/>'


# 精简 viridis 色阶锚点（纯 Python，无 numpy 依赖）
_VIRIDIS = [
    (0.0, (68, 1, 84)),
    (0.25, (59, 82, 139)),
    (0.5, (33, 145, 140)),
    (0.75, (94, 201, 98)),
    (1.0, (253, 231, 37)),
]


def _viridis_rgb(t: float) -> tuple[int, int, int]:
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


def _rgb_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02x}{g:02x}{b:02x}"


def _stdlib_heatmap(chart: dict) -> tuple[list[str], int]:
    matrix = chart.get("matrix") or []
    rows = [r for r in matrix if isinstance(r, (list, tuple))]
    if not rows:
        raise ValueError("chart.matrix 为空")
    nrows = len(rows)
    ncols = max((len(r) for r in rows), default=0)
    if ncols == 0:
        raise ValueError("chart.matrix 无列")
    cells = []
    flat = []
    for ri in range(nrows):
        row = rows[ri]
        for ci in range(ncols):
            v = row[ci] if ci < len(row) else None
            if is_valid_num(v):
                fv = float(v)
                cells.append((ri, ci, fv))
                flat.append(fv)
    if not cells:
        raise ValueError("chart.matrix 无有效数值")

    vmin = float(chart["vmin"]) if is_valid_num(chart.get("vmin")) else min(flat)
    vmax = float(chart["vmax"]) if is_valid_num(chart.get("vmax")) else max(flat)
    if vmax <= vmin:
        vmax = vmin + 1.0

    row_labels = chart.get("row_labels") or []
    col_labels = chart.get("col_labels") or []

    def lab(seq, i, dflt):
        return clean_str(seq[i]) if i < len(seq) and seq[i] not in (None, "") else dflt

    ml = 46
    max_row_px = max((int(equiv_len(lab(row_labels, i, f"R{i + 1}")) * 9) for i in range(nrows)), default=30)
    ml = max(46, min(240, max_row_px + 20))
    mt = 44
    mb = 52
    cell = max(24.0, float(chart.get("cell_size") or 44.0))
    max_cell = (W - ml - MR - 12) / ncols if ncols else cell
    cell = min(cell, max_cell)
    cell = max(18.0, cell)
    font = int(max(9, min(12, cell * 0.3)))
    plot_w = ncols * cell
    plot_h = nrows * cell
    H = mt + plot_h + mb

    parts = [f'<rect x="{ml}" y="{mt}" width="{plot_w:.1f}" height="{plot_h:.1f}" fill="#fdfdfd" stroke="#cbd5e1" stroke-width="1"/>']
    src = clean_str(chart.get("source_ref") or "").strip()
    annotate = bool(chart.get("show_values", True))
    for ri, ci, fv in cells:
        t = (fv - vmin) / (vmax - vmin) if vmax > vmin else 0.5
        r, g, b = _viridis_rgb(t)
        color = _rgb_hex(r, g, b)
        x = ml + ci * cell
        y = mt + ri * cell
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" '
            f'fill="{color}" stroke="#ffffff" stroke-width="1" {source_attr(src, cell_tag(src, ri, ci))}/>'
        )
        if annotate:
            lum = 0.299 * r / 255.0 + 0.587 * g / 255.0 + 0.114 * b / 255.0
            tc = "#0f172a" if lum > 0.6 else "#ffffff"
            parts.append(
                f'<text x="{x + cell / 2:.1f}" y="{y + cell / 2 + font * 0.35:.1f}" '
                f'text-anchor="middle" font-size="{font}" fill="{tc}">{fmt(fv)}</text>'
            )
    for ci in range(ncols):
        cx = ml + (ci + 0.5) * cell
        parts.append(f'<text x="{cx:.1f}" y="{mt - 12}" text-anchor="middle" font-size="11" fill="#374151">{esc(lab(col_labels, ci, f"C{ci + 1}"))}</text>')
    for ri in range(nrows):
        cy = mt + (ri + 0.5) * cell + 4
        parts.append(f'<text x="{ml - 8}" y="{cy:.1f}" text-anchor="end" font-size="11" fill="#374151">{esc(lab(row_labels, ri, f"R{ri + 1}"))}</text>')

    xax = chart.get("x_axis") or {}
    yax = chart.get("y_axis") or {}
    xlabel = clean_str(xax.get("label") or "") + (f" ({clean_str(xax.get('unit'))})" if xax.get("unit") else "")
    ylabel = clean_str(yax.get("label") or "") + (f" ({clean_str(yax.get('unit'))})" if yax.get("unit") else "")
    if xlabel:
        parts.append(f'<text x="{ml + plot_w / 2:.1f}" y="{mt + plot_h + 30}" text-anchor="middle" font-size="13" fill="#0f172a">{esc(xlabel)}</text>')
    if ylabel:
        parts.append(f'<text x="20" y="{mt + plot_h / 2:.1f}" text-anchor="middle" font-size="13" fill="#0f172a" transform="rotate(-90 20 {mt + plot_h / 2:.1f})">{esc(ylabel)}</text>')
    return parts, H


def _stdlib_panel(chart: dict, lm: list[dict] = ()) -> tuple[list[str], int]:
    """渲染单面板为 (parts, H)，parts 使用 0..W × 0..H 局部坐标（不含外框 <svg>）。"""
    ctype = clean_str(chart.get("chart_type") or "bar").strip().lower()
    xax = chart.get("x_axis") or {}
    yax = chart.get("y_axis") or {}
    series = sync_series_with_legend(chart.get("series") or [], list(lm))
    show_values = bool(chart.get("show_values"))
    annotations = chart.get("annotations") or []

    if ctype == "heatmap":
        return _stdlib_heatmap(chart)

    if not series:
        raise ValueError("chart.series 为空")

    all_y: list[float] = []
    if ctype == "stacked_bar":
        maxlen = max((len(s.get("values") or []) for s in series), default=0)
        for i in range(maxlen):
            pos_sum = sum(max(0.0, float(s["values"][i])) for s in series if i < len(s.get("values") or []) and is_valid_num(s["values"][i]))
            neg_sum = sum(min(0.0, float(s["values"][i])) for s in series if i < len(s.get("values") or []) and is_valid_num(s["values"][i]))
            all_y.extend([pos_sum, neg_sum])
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
            if ctype == "scatter":
                for pt in (s.get("points") or []):
                    if len(pt) >= 2 and is_valid_num(pt[0]) and is_valid_num(pt[1]):
                        all_y.append(float(pt[1]))
            else:
                for idx_v, v in enumerate(s.get("values") or []):
                    if is_valid_num(v):
                        fv = float(v)
                        e_val = float(errs[idx_v]) if idx_v < len(errs) and is_valid_num(errs[idx_v]) else 0.0
                        all_y.extend([fv + abs(e_val), fv - abs(e_val)])

    if not all_y:
        raise ValueError("chart 无有效数值数据")

    if ctype in ("bar", "barh", "stacked_bar"):
        ymin = min(0.0, min(all_y) * 1.15)
        ymax = max(0.0, max(all_y) * (1.22 if (show_values or annotations) else 1.15))
        if ymax == ymin:
            ymax = ymin + 1.0
    else:
        ymin = min(min(all_y), 0.0) * 1.1 if min(all_y) < 0 else min(all_y) * 0.9
        ymax = max(all_y) * 1.12
    if ymax <= ymin:
        ymax = ymin + 1.0

    ticks, step = nice_ticks(ymin, ymax, 5)
    ymin_t, ymax_t = ticks[0], ticks[-1]
    if ymax_t < ymax:
        ymax_t += step
        ticks.append(ymax_t)
    if ymin_t > ymin:
        ymin_t -= step
        ticks.insert(0, ymin_t)
    if ymin_t == ymax_t:
        ymax_t = ymin_t + step

    categories = None
    if ctype != "scatter":
        categories = xax.get("categories") or []
        if ctype in ("box", "violin"):
            maxlen = max((len(_resolve_box_summaries(s)) for s in series), default=0)
        else:
            maxlen = max((len(s.get("values") or []) for s in series), default=0)
        if not categories:
            categories = [str(i + 1) for i in range(maxlen)]

    ml = ML
    if ctype == "barh" and categories:
        max_cat_px = max((int(equiv_len(str(c)) * 11.5) for c in categories), default=60)
        ml = max(ML, min(210, max_cat_px + 24))

    legend_placed = layout_legend_rows(series, ml, W - MR)
    n_legend_rows = (max(r for _, r, _ in legend_placed) + 1) if legend_placed else 0
    MT = 20 + n_legend_rows * 22 + 12

    rotate_x = False
    if ctype not in ("scatter", "barh") and categories:
        max_cat_len = max((equiv_len(str(c)) for c in categories), default=1.0)
        rotate_x = len(categories) > 6 or max_cat_len > 8.0

    MB = 98 if rotate_x else 76
    PLOT_H = max(360, len(categories) * 44) if (ctype == "barh" and categories) else 380
    H = MT + PLOT_H + MB
    PLOT_W = W - ml - MR

    parts = [f'<rect x="{ml}" y="{MT}" width="{PLOT_W}" height="{PLOT_H}" fill="#fdfdfd" stroke="#cbd5e1" stroke-width="1"/>']

    if ctype == "barh":
        def xpos_v(v: float) -> float:
            return ml + (v - ymin_t) / (ymax_t - ymin_t) * PLOT_W

        n_cat = len(categories or [])
        cat_h = PLOT_H / n_cat if n_cat else PLOT_H
        base_x = xpos_v(0.0) if (ymin_t <= 0.0 <= ymax_t) else xpos_v(ymin_t)

        parts.append('<g id="axes">')
        for t in ticks:
            x = xpos_v(t)
            parts.append(f'<line x1="{x:.1f}" y1="{MT}" x2="{x:.1f}" y2="{MT + PLOT_H}" stroke="#e5e7eb" stroke-width="1"/>')
            parts.append(f'<text x="{x:.1f}" y="{MT + PLOT_H + 18}" text-anchor="middle" font-size="12" fill="#374151">{fmt(t)}</text>')
        parts.append(f'<line x1="{base_x:.1f}" y1="{MT}" x2="{base_x:.1f}" y2="{MT + PLOT_H}" stroke="#334155" stroke-width="1.4"/>')
        parts.append(f'<line x1="{ml}" y1="{MT + PLOT_H}" x2="{W - MR}" y2="{MT + PLOT_H}" stroke="#334155" stroke-width="1.4"/>')
        for i, c in enumerate(categories or []):
            cy = MT + (i + 0.5) * cat_h
            parts.append(f'<text x="{ml - 8}" y="{cy + 4:.1f}" text-anchor="end" font-size="12" fill="#374151">{esc(c)}</text>')
        ylabel = clean_str(yax.get("label") or "") + (f" ({clean_str(yax.get('unit'))})" if yax.get("unit") else "")
        if ylabel:
            parts.append(f'<text x="{int(ml + PLOT_W / 2)}" y="{H - 22}" text-anchor="middle" font-size="13" fill="#0f172a">{esc(ylabel)}</text>')
        parts.append("</g>")

        parts.append('<g id="data">')
        n_series = len(series)
        for si, s in enumerate(series):
            color = s.get("color") or "#3a6ea5"
            vals = s.get("values") or []
            src = series_source_ref(s, si)
            rows = series_row_refs(s, len(vals))
            bar_h = (cat_h * 0.72) / n_series
            for i, v in enumerate(vals):
                if not is_valid_num(v):
                    continue
                fv = float(v)
                y0 = MT + i * cat_h + cat_h * 0.14 + si * bar_h
                x0 = xpos_v(fv)
                tag = point_tag(src, i, rows[i])
                parts.append(f'<rect x="{min(x0, base_x):.1f}" y="{y0:.1f}" width="{abs(x0 - base_x):.1f}" height="{bar_h:.1f}" fill="{esc(color)}" stroke="none" {source_attr(src, tag)}/>')
                if show_values:
                    parts.append(f'<text x="{max(x0, base_x) + 4:.1f}" y="{y0 + bar_h / 2 + 4:.1f}" font-size="11" fill="#334155">{fmt(fv)}</text>')
        parts.append("</g>")
    else:
        def ypos(v: float) -> float:
            return MT + PLOT_H - (v - ymin_t) / (ymax_t - ymin_t) * PLOT_H

        if ctype == "scatter":
            all_x = [float(pt[0]) for s in series for pt in (s.get("points") or []) if len(pt) >= 2 and is_valid_num(pt[0]) and is_valid_num(pt[1])]
            xmin = min(all_x) if all_x else 0.0
            xmax = max(all_x) if all_x else 1.0
            if xmin == xmax:
                xmax = xmin + 1.0

            def xpos(v: float) -> float:
                return ml + (v - xmin) / (xmax - xmin) * PLOT_W

            cat_w = PLOT_W
        else:
            n_cat = len(categories or [])
            cat_w = PLOT_W / n_cat if n_cat else PLOT_W

            def xpos(i: float) -> float:
                return ml + (i + 0.5) * cat_w

        parts.append('<g id="axes">')
        for t in ticks:
            y = ypos(t)
            parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{W - MR}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
            parts.append(f'<text x="{ml - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="12" fill="#374151">{fmt(t)}</text>')

        base_y = ypos(0.0) if (ymin_t <= 0.0 <= ymax_t) else ypos(ymin_t)
        parts.append(f'<line x1="{ml}" y1="{base_y:.1f}" x2="{W - MR}" y2="{base_y:.1f}" stroke="#334155" stroke-width="1.4"/>')
        parts.append(f'<line x1="{ml}" y1="{MT}" x2="{ml}" y2="{MT + PLOT_H}" stroke="#334155" stroke-width="1.4"/>')

        ylabel = clean_str(yax.get("label") or "") + (f" ({clean_str(yax.get('unit'))})" if yax.get("unit") else "")
        if ylabel:
            parts.append(f'<text x="20" y="{int(MT + PLOT_H / 2)}" text-anchor="middle" font-size="13" fill="#0f172a" transform="rotate(-90 20 {int(MT + PLOT_H / 2)})">{esc(ylabel)}</text>')
        xlabel = clean_str(xax.get("label") or "") + (f" ({clean_str(xax.get('unit'))})" if xax.get("unit") else "")
        if xlabel:
            parts.append(f'<text x="{int(ml + PLOT_W / 2)}" y="{H - 22}" text-anchor="middle" font-size="13" fill="#0f172a">{esc(xlabel)}</text>')

        if categories is not None:
            tick_y = MT + PLOT_H + 18
            for i, c in enumerate(categories):
                tx = xpos(i)
                if rotate_x:
                    parts.append(f'<text x="{tx:.1f}" y="{tick_y}" text-anchor="end" font-size="11" fill="#374151" transform="rotate(-30 {tx:.1f} {tick_y})">{esc(c)}</text>')
                else:
                    parts.append(f'<text x="{tx:.1f}" y="{tick_y}" text-anchor="middle" font-size="12" fill="#374151">{esc(c)}</text>')
        else:
            tick_y = MT + PLOT_H + 18
            for t in nice_ticks(xmin, xmax, 6)[0]:
                parts.append(f'<text x="{xpos(t):.1f}" y="{tick_y}" text-anchor="middle" font-size="12" fill="#374151">{fmt(t)}</text>')
        parts.append("</g>")

        parts.append('<g id="data">')
        n_series = len(series)
        if ctype == "stacked_bar":
            bar_w = cat_w * 0.56
            pos_acc = [0.0] * len(categories or [])
            neg_acc = [0.0] * len(categories or [])
            for si, s in enumerate(series):
                color = s.get("color") or "#3a6ea5"
                vals = s.get("values") or []
                src = series_source_ref(s, si)
                rows = series_row_refs(s, len(vals))
                for i, v in enumerate(vals):
                    if not is_valid_num(v) or i >= len(pos_acc):
                        continue
                    fv = float(v)
                    x0 = xpos(i) - bar_w / 2.0
                    if fv >= 0:
                        y_bot, y_top = ypos(pos_acc[i]), ypos(pos_acc[i] + fv)
                        pos_acc[i] += fv
                    else:
                        y_top, y_bot = ypos(neg_acc[i]), ypos(neg_acc[i] + fv)
                        neg_acc[i] += fv
                    tag = point_tag(src, i, rows[i])
                    parts.append(f'<rect x="{x0:.1f}" y="{min(y_top, y_bot):.1f}" width="{bar_w:.1f}" height="{abs(y_bot - y_top):.1f}" fill="{esc(color)}" stroke="#ffffff" stroke-width="0.6" {source_attr(src, tag)}/>')
        else:
            for si, s in enumerate(series):
                color = s.get("color") or "#3a6ea5"
                shape = s.get("shape") or "circle"
                errs = series_errors(s)
                src = series_source_ref(s, si)

                if ctype == "bar":
                    vals = s.get("values") or []
                    rows = series_row_refs(s, len(vals))
                    bar_w = (cat_w * 0.72) / n_series
                    for i, v in enumerate(vals):
                        if not is_valid_num(v):
                            continue
                        fv = float(v)
                        x0 = xpos(i) - cat_w * 0.36 + si * bar_w
                        cx = x0 + bar_w / 2.0
                        y0 = ypos(fv)
                        tag = point_tag(src, i, rows[i])
                        parts.append(f'<rect x="{x0:.1f}" y="{min(y0, base_y):.1f}" width="{bar_w:.1f}" height="{abs(base_y - y0):.1f}" fill="{esc(color)}" stroke="none" {source_attr(src, tag)}/>')
                        top_y = min(y0, base_y)
                        if i < len(errs) and is_valid_num(errs[i]) and float(errs[i]) > 0:
                            e = abs(float(errs[i]))
                            ye_top, ye_bot = ypos(fv + e), ypos(fv - e)
                            top_y = min(top_y, ye_top)
                            parts.append(f'<line x1="{cx:.1f}" y1="{ye_top:.1f}" x2="{cx:.1f}" y2="{ye_bot:.1f}" stroke="#0f172a" stroke-width="1.2"/>')
                            parts.append(f'<line x1="{cx - 4:.1f}" y1="{ye_top:.1f}" x2="{cx + 4:.1f}" y2="{ye_top:.1f}" stroke="#0f172a" stroke-width="1.2"/>')
                            parts.append(f'<line x1="{cx - 4:.1f}" y1="{ye_bot:.1f}" x2="{cx + 4:.1f}" y2="{ye_bot:.1f}" stroke="#0f172a" stroke-width="1.2"/>')
                        if show_values:
                            parts.append(f'<text x="{cx:.1f}" y="{top_y - 5:.1f}" text-anchor="middle" font-size="11" fill="#334155">{fmt(fv)}</text>')
                elif ctype == "line":
                    vals = s.get("values") or []
                    rows = series_row_refs(s, len(vals))
                    seg_pts: list[str] = []
                    for i, v in enumerate(vals):
                        if not is_valid_num(v):
                            if len(seg_pts) >= 2:
                                parts.append(f'<polyline points="{" ".join(seg_pts)}" fill="none" stroke="{esc(color)}" stroke-width="2"/>')
                            seg_pts = []
                            continue
                        seg_pts.append(f"{xpos(i):.1f},{ypos(float(v)):.1f}")
                    if len(seg_pts) >= 2:
                        parts.append(f'<polyline points="{" ".join(seg_pts)}" fill="none" stroke="{esc(color)}" stroke-width="2"/>')
                    for i, v in enumerate(vals):
                        if not is_valid_num(v):
                            continue
                        fv = float(v)
                        px_x, px_y = xpos(i), ypos(fv)
                        if i < len(errs) and is_valid_num(errs[i]) and float(errs[i]) > 0:
                            e = abs(float(errs[i]))
                            ye_top, ye_bot = ypos(fv + e), ypos(fv - e)
                            parts.append(f'<line x1="{px_x:.1f}" y1="{ye_top:.1f}" x2="{px_x:.1f}" y2="{ye_bot:.1f}" stroke="{esc(color)}" stroke-width="1.2"/>')
                            parts.append(f'<line x1="{px_x - 3.5:.1f}" y1="{ye_top:.1f}" x2="{px_x + 3.5:.1f}" y2="{ye_top:.1f}" stroke="{esc(color)}" stroke-width="1.2"/>')
                            parts.append(f'<line x1="{px_x - 3.5:.1f}" y1="{ye_bot:.1f}" x2="{px_x + 3.5:.1f}" y2="{ye_bot:.1f}" stroke="{esc(color)}" stroke-width="1.2"/>')
                        tag = point_tag(src, i, rows[i])
                        parts.append(_marker(px_x, px_y, shape, color, 4, f'{source_attr(src, tag)}'))
                elif ctype == "scatter":
                    pts = s.get("points") or []
                    rows = series_row_refs(s, len(pts))
                    for idx, pt in enumerate(pts):
                        if len(pt) >= 2 and is_valid_num(pt[0]) and is_valid_num(pt[1]):
                            tag = scatter_tag(src, idx, rows[idx])
                            parts.append(_marker(xpos(float(pt[0])), ypos(float(pt[1])), shape, color, 4.5, f'{source_attr(src, tag)}'))
                elif ctype == "box":
                    summaries = _resolve_box_summaries(s)
                    rows = series_row_refs(s, len(summaries))
                    box_w = (cat_w * 0.6) / n_series
                    for gi, sm in enumerate(summaries):
                        if not sm:
                            continue
                        cx = xpos(gi) - cat_w * 0.3 + (si + 0.5) * box_w
                        half = box_w * 0.5
                        y_q1, y_q3 = ypos(sm["q1"]), ypos(sm["q3"])
                        y_med = ypos(sm["median"])
                        y_wlo, y_whi = ypos(sm["whisker_lo"]), ypos(sm["whisker_hi"])
                        tag = point_tag(src, gi, rows[gi])
                        parts.append(f'<rect x="{cx - half:.1f}" y="{min(y_q1, y_q3):.1f}" width="{box_w:.1f}" height="{abs(y_q3 - y_q1):.1f}" fill="#f8fafc" stroke="{esc(color)}" stroke-width="1.3" {source_attr(src, tag)}/>')
                        parts.append(f'<line x1="{cx - half:.1f}" y1="{y_med:.1f}" x2="{cx + half:.1f}" y2="{y_med:.1f}" stroke="{esc(color)}" stroke-width="2" {source_attr(src, tag)}/>')
                        parts.append(f'<line x1="{cx:.1f}" y1="{y_q3:.1f}" x2="{cx:.1f}" y2="{y_whi:.1f}" stroke="{esc(color)}" stroke-width="1.1"/>')
                        parts.append(f'<line x1="{cx:.1f}" y1="{y_q1:.1f}" x2="{cx:.1f}" y2="{y_wlo:.1f}" stroke="{esc(color)}" stroke-width="1.1"/>')
                        cap = half * 0.6
                        parts.append(f'<line x1="{cx - cap:.1f}" y1="{y_whi:.1f}" x2="{cx + cap:.1f}" y2="{y_whi:.1f}" stroke="{esc(color)}" stroke-width="1.1"/>')
                        parts.append(f'<line x1="{cx - cap:.1f}" y1="{y_wlo:.1f}" x2="{cx + cap:.1f}" y2="{y_wlo:.1f}" stroke="{esc(color)}" stroke-width="1.1"/>')
                        for o in (sm.get("outliers") or []):
                            if is_valid_num(o):
                                parts.append(f'<circle cx="{cx:.1f}" cy="{ypos(float(o)):.1f}" r="3.5" fill="{esc(color)}" stroke="#ffffff" stroke-width="0.4" {source_attr(src, tag)}/>')
        parts.append("</g>")

        if annotations and categories:
            parts.append('<g id="annotations">')
            for a_idx, ann in enumerate(annotations):
                c1, c2 = ann.get("from_idx", 0), ann.get("to_idx", 0)
                lbl = clean_str(ann.get("label") or "")
                if 0 <= c1 < len(categories) and 0 <= c2 < len(categories) and lbl:
                    ax1, ax2 = xpos(c1), xpos(c2)
                    ay = max(MT + 18, ypos(max(all_y)) - 20 - a_idx * 20)
                    parts.append(f'<line x1="{ax1:.1f}" y1="{ay:.1f}" x2="{ax2:.1f}" y2="{ay:.1f}" stroke="#0f172a" stroke-width="1.2"/>')
                    parts.append(f'<text x="{(ax1 + ax2) / 2:.1f}" y="{ay - 3:.1f}" text-anchor="middle" font-size="12" font-weight="bold" fill="#0f172a">{esc(lbl)}</text>')
            parts.append("</g>")

    if legend_placed:
        parts.append('<g id="legend">')
        legend_top = 18
        for lx, row_idx, s in legend_placed:
            color = s.get("color") or "#3a6ea5"
            shape = s.get("shape") or "circle"
            ly = legend_top + row_idx * 22
            if shape == "square":
                parts.append(f'<rect x="{lx}" y="{ly - 5}" width="10" height="10" fill="{esc(color)}"/>')
            elif shape == "line":
                parts.append(f'<line x1="{lx}" y1="{ly}" x2="{lx + 10}" y2="{ly}" stroke="{esc(color)}" stroke-width="2"/>')
            else:
                parts.append(f'<circle cx="{lx + 5}" cy="{ly}" r="4.5" fill="{esc(color)}"/>')
            parts.append(f'<text x="{lx + 16}" y="{ly + 4}" font-size="12" fill="#0f172a">{esc(s.get("label") or s.get("series_id") or "")}</text>')
        parts.append("</g>")

    return parts, H


def _stdlib_multi(chart: dict, title: str) -> str:
    panels = chart.get("panels") or []
    if not panels:
        raise ValueError("multi_panel 的 panels 为空")
    top = 48 if title else 8
    blocks: list[str] = []
    for i, panel in enumerate(panels):
        try:
            lm = (panel.get("legend_mapping") or ()) if isinstance(panel, dict) else ()
            pp, ph = _stdlib_panel(panel, lm)
        except ValueError:
            pp = [f'<text x="{int(W / 2)}" y="30" text-anchor="middle" font-size="12" fill="#94a3b8">{esc("面板 " + str(i + 1) + " 数据无效")}</text>']
            ph = 60
        blocks.append(f'<g transform="translate(0 {top})">')
        blocks.extend(pp)
        blocks.append("</g>")
        top += ph + 18
    H = top
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="Arial, Helvetica, sans-serif" font-size="14">',
        f'<rect id="canvas-background" x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>'
    ]
    if title:
        out.append(f'<text x="{int(W / 2)}" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">{esc(title)}</text>')
    out.extend(blocks)
    out.append("</svg>")
    return clean_str("\n".join(out))


def build_chart_stdlib(data: dict) -> str:
    res = data.get("result") or {}
    chart = res.get("chart") or {}
    if not isinstance(chart, dict):
        raise ValueError("result.chart 需为对象")
    ctype = clean_str(chart.get("chart_type") or "bar").strip().lower()
    title = clean_str(res.get("title") or "").strip()

    if ctype == "multi_panel":
        return _stdlib_multi(chart, title)

    parts, ph = _stdlib_panel(chart, res.get("legend_mapping") or [])
    top = 44 if title else 0
    H = top + ph
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="Arial, Helvetica, sans-serif" font-size="14">',
        f'<rect id="canvas-background" x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>'
    ]
    if title:
        out.append(f'<text x="{int(W / 2)}" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">{esc(title)}</text>')
    out.append(f'<g transform="translate(0 {top})">')
    out.extend(parts)
    out.append("</g>")
    out.append("</svg>")
    return clean_str("\n".join(out))


# ---------------------------------------------------------------------------
# 引擎选择 / 入口
# ---------------------------------------------------------------------------

def build_chart_svg(data: dict, engine: str = "auto", png_out: Path | None = None, pdf_out: Path | None = None, dpi: int = 300) -> tuple[str, str]:
    if engine == "stdlib":
        return build_chart_stdlib(data), "stdlib"
    try:
        import matplotlib  # noqa: F401
        return build_chart_matplotlib(data, png_out=png_out, pdf_out=pdf_out, dpi=dpi), "matplotlib"
    except ImportError:
        if engine == "matplotlib":
            raise
        return build_chart_stdlib(data), "stdlib"


def main() -> int:
    ap = argparse.ArgumentParser(description="从 result.json 生成期刊级可编辑数据图表 SVG")
    ap.add_argument("--result", required=True, help="result.json 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 SVG 路径")
    ap.add_argument("--engine", choices=["auto", "matplotlib", "stdlib"], default="auto", help="渲染引擎")
    ap.add_argument("--png", help="可选：matplotlib 同步直接导出高分 PNG")
    ap.add_argument("--pdf", help="可选：matplotlib 同步直接导出矢量 PDF")
    ap.add_argument("--dpi", type=int, default=300, help="PNG 导出 DPI（默认 300）")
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

    if not isinstance(data, dict):
        print("[FAIL] result.json 顶层应为 JSON 对象")
        return 1
    res = data.get("result") or {}
    chart = res.get("chart") if isinstance(res, dict) else None
    if not isinstance(chart, dict):
        print("[FAIL] result.json 无 result.chart（图表类需 chart 对象）")
        return 1

    # Provenance is never fabricated. Count complete, explicit anchors for diagnostics only.
    try:
        traced = ensure_traceability(data)
        if traced:
            print(f"[TRACE] {traced} 个 series 含完整显式来源锚点")
    except Exception as e:
        print(f"[WARN] 来源锚点检查失败（不阻断出图）: {e}")

    try:
        png_p = Path(args.png) if args.png else None
        pdf_p = Path(args.pdf) if args.pdf else None
        svg, used_engine = build_chart_svg(data, engine=args.engine, png_out=png_p, pdf_out=pdf_p, dpi=args.dpi)
    except Exception as e:
        print(f"[FAIL] 图表构建失败: {e}")
        return 1

    op = Path(args.output)
    op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(svg, encoding="utf-8")
    n_series = len(chart.get("series") or [])
    print(f"[PASS] 已生成期刊级图表 SVG（引擎 {used_engine}，类型 {chart.get('chart_type')}，{n_series} 个序列）: {op}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
