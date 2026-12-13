#!/usr/bin/env python3
"""从 result.json 生成期刊级可编辑数据图表 SVG（bar/barh/stacked_bar/line/scatter）。

双引擎架构：
1. 主引擎（matplotlib，需已安装 matplotlib）：使用 svg.fonttype='none' 保留全部 <text> 可选可编辑，
   提供出版级排版、误差棒、显著性括号、对数坐标、自动防重叠图例与去顶右边框（despine）。
2. 备选引擎（纯标准库 SVG）：当容器未安装 matplotlib 时自动降级，零外部依赖。

用法:
  python scripts/build_chart.py --result /app/output/result.json -o /app/output/diagram.svg
  python scripts/build_chart.py --result /app/output/result.json -o /app/output/diagram.svg --engine stdlib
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
# Engine 1: Matplotlib Publication-Grade Editable SVG (svg.fonttype = 'none')
# ---------------------------------------------------------------------------

def _mpl_marker(shape: str) -> str:
    return {
        "circle": "o",
        "square": "s",
        "triangle": "^",
        "diamond": "D",
    }.get((shape or "circle").lower(), "o")


def build_chart_matplotlib(data: dict) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "svg.fonttype": "none",  # 关键：保留全部文字为 SVG <text>，绝不转路径
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans", "Arial", "Helvetica", "Noto Sans CJK SC", "SimHei"],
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
    ctype = clean_str(chart.get("chart_type") or "bar").strip().lower()
    xax = chart.get("x_axis") or {}
    yax = chart.get("y_axis") or {}
    series = sync_series_with_legend(chart.get("series") or [], res.get("legend_mapping") or [])
    title = clean_str(res.get("title") or "").strip()
    show_values = bool(chart.get("show_values"))
    annotations = chart.get("annotations") or []
    log_y = bool(chart.get("log_y") or yax.get("scale") == "log")

    if not series:
        raise ValueError("chart.series 为空")

    categories = None
    if ctype != "scatter":
        categories = [clean_str(c) for c in (xax.get("categories") or [])]
        maxlen = max((len(s.get("values") or []) for s in series), default=0)
        if not categories:
            categories = [str(i + 1) for i in range(maxlen)]

    n_cat = len(categories or [])
    fig_w = 8.2
    fig_h = max(4.6, 0.48 * n_cat + 1.8) if (ctype == "barh" and n_cat > 6) else 5.0
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=150)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#fdfdfd")

    default_palette = ["#3a6ea5", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b"]
    all_y_vals: list[float] = []

    if ctype == "barh":
        n_s = len(series)
        bar_h = 0.72 / max(1, n_s)
        y_indices = list(range(n_cat))
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si+1}")
            vals = s.get("values") or []
            errs = s.get("errors") or s.get("sd") or s.get("sem") or []
            xs, ys, es = [], [], []
            for i in range(min(n_cat, len(vals))):
                if is_valid_num(vals[i]):
                    fv = float(vals[i])
                    xs.append(fv)
                    ys.append(i - 0.36 + (si + 0.5) * bar_h)
                    e_val = abs(float(errs[i])) if i < len(errs) and is_valid_num(errs[i]) else 0.0
                    es.append(e_val)
                    all_y_vals.extend([fv + e_val, fv - e_val])
            if xs:
                bars = ax.barh(
                    ys, xs, height=bar_h * 0.92, color=color, label=lbl,
                    xerr=es if any(e > 0 for e in es) else None,
                    error_kw={"ecolor": "#0f172a", "elinewidth": 1.1, "capsize": 3},
                    zorder=3,
                )
                if show_values:
                    for b, fv in zip(bars, xs):
                        ax.text(
                            b.get_width() + (max(all_y_vals or [1.0]) * 0.015),
                            b.get_y() + b.get_height() / 2.0,
                            fmt(fv), va="center", ha="left", fontsize=9, color="#334155",
                        )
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
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si+1}")
            vals = s.get("values") or []
            heights = []
            bottoms = []
            for i in range(n_cat):
                v = float(vals[i]) if i < len(vals) and is_valid_num(vals[i]) else 0.0
                heights.append(v)
                if v >= 0:
                    bottoms.append(pos_bottom[i])
                    pos_bottom[i] += v
                else:
                    bottoms.append(neg_bottom[i])
                    neg_bottom[i] += v
                all_y_vals.extend([pos_bottom[i], neg_bottom[i]])
            ax.bar(x_indices, heights, bottom=bottoms, width=0.56, color=color, edgecolor="#ffffff", linewidth=0.6, label=lbl, zorder=3)
        ax.set_xticks(x_indices)
        ax.set_xticklabels(categories)
        ax.yaxis.grid(True, zorder=0)

    elif ctype == "bar":
        n_s = len(series)
        bar_w = 0.72 / max(1, n_s)
        x_indices = list(range(n_cat))
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si+1}")
            vals = s.get("values") or []
            errs = s.get("errors") or s.get("sd") or s.get("sem") or []
            xs, ys, es = [], [], []
            for i in range(min(n_cat, len(vals))):
                if is_valid_num(vals[i]):
                    fv = float(vals[i])
                    xs.append(i - 0.36 + (si + 0.5) * bar_w)
                    ys.append(fv)
                    e_val = abs(float(errs[i])) if i < len(errs) and is_valid_num(errs[i]) else 0.0
                    es.append(e_val)
                    all_y_vals.extend([fv + e_val, fv - e_val])
            if ys:
                bars = ax.bar(
                    xs, ys, width=bar_w * 0.92, color=color, label=lbl,
                    yerr=es if any(e > 0 for e in es) else None,
                    error_kw={"ecolor": "#0f172a", "elinewidth": 1.1, "capsize": 3},
                    zorder=3,
                )
                if show_values:
                    for b, fv, ev in zip(bars, ys, es):
                        y_top = (b.get_height() + ev) if b.get_height() >= 0 else b.get_height()
                        ax.text(
                            b.get_x() + b.get_width() / 2.0,
                            y_top + (max(all_y_vals or [1.0]) * 0.02),
                            fmt(fv), ha="center", va="bottom", fontsize=9, color="#334155",
                        )
        ax.set_xticks(x_indices)
        ax.set_xticklabels(categories)
        ax.yaxis.grid(True, zorder=0)

    elif ctype == "line":
        x_indices = list(range(n_cat))
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si+1}")
            marker = _mpl_marker(s.get("shape") or "circle")
            vals = s.get("values") or []
            errs = s.get("errors") or s.get("sd") or s.get("sem") or []
            xs, ys, es = [], [], []
            for i in range(min(n_cat, len(vals))):
                if is_valid_num(vals[i]):
                    fv = float(vals[i])
                    xs.append(i)
                    ys.append(fv)
                    e_val = abs(float(errs[i])) if i < len(errs) and is_valid_num(errs[i]) else 0.0
                    es.append(e_val)
                    all_y_vals.extend([fv + e_val, fv - e_val])
                else:
                    if xs:
                        ax.errorbar(xs, ys, yerr=es if any(e > 0 for e in es) else None, color=color, marker=marker, markersize=5.5, linewidth=2.0, capsize=3, label=lbl, zorder=3)
                        lbl = "_nolegend_"
                        xs, ys, es = [], [], []
            if xs:
                ax.errorbar(xs, ys, yerr=es if any(e > 0 for e in es) else None, color=color, marker=marker, markersize=5.5, linewidth=2.0, capsize=3, label=lbl, zorder=3)
        ax.set_xticks(x_indices)
        ax.set_xticklabels(categories)
        ax.yaxis.grid(True, zorder=0)

    elif ctype == "scatter":
        for si, s in enumerate(series):
            color = clean_str(s.get("color") or default_palette[si % len(default_palette)])
            lbl = clean_str(s.get("label") or s.get("series_id") or f"S{si+1}")
            marker = _mpl_marker(s.get("shape") or "circle")
            pts = [(float(pt[0]), float(pt[1])) for pt in (s.get("points") or []) if len(pt) >= 2 and is_valid_num(pt[0]) and is_valid_num(pt[1])]
            if pts:
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                all_y_vals.extend(ys)
                ax.scatter(xs, ys, c=color, marker=marker, s=42, label=lbl, zorder=3, edgecolors="#ffffff", linewidths=0.5)
        ax.grid(True, zorder=0)
    else:
        raise ValueError(f"不支持的 chart_type: {ctype}")

    if not all_y_vals:
        plt.close(fig)
        raise ValueError("chart 无有效数值数据")

    # Axis labels & rotation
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

    # Significance brackets (annotations)
    if annotations and categories and ctype != "barh":
        top_y = max(all_y_vals)
        span = max(1e-6, top_y - min(0.0, min(all_y_vals)))
        for a_idx, ann in enumerate(annotations):
            c1, c2 = int(ann.get("from_idx", 0)), int(ann.get("to_idx", 0))
            lbl = clean_str(ann.get("label") or "").strip()
            if 0 <= c1 < len(categories) and 0 <= c2 < len(categories) and lbl:
                y_b = top_y + span * (0.09 + a_idx * 0.09)
                ax.plot([c1, c1, c2, c2], [y_b - span * 0.02, y_b, y_b, y_b - span * 0.02], color="#0f172a", linewidth=1.1, zorder=4)
                ax.text((c1 + c2) / 2.0, y_b + span * 0.01, lbl, ha="center", va="bottom", fontsize=10, fontweight="bold", color="#0f172a")
        cur_lo, cur_hi = ax.get_ylim()
        need_hi = top_y + span * (0.14 + len(annotations) * 0.09)
        if need_hi > cur_hi:
            ax.set_ylim(cur_lo, need_hi)

    # Despine top & right
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    # Title & Legend above plot
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ncol = min(len(handles), 4)
        ax.legend(
            handles, labels,
            loc="lower center",
            bbox_to_anchor=(0.5, 1.02),
            ncol=ncol,
            frameon=False,
        )
    if title:
        fig.suptitle(title, fontsize=13, fontweight="bold", color="#0f172a", y=0.98)

    fig.tight_layout(rect=[0, 0, 1, 0.93 if title else 0.98])

    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    plt.close(fig)
    return clean_str(buf.getvalue())


# ---------------------------------------------------------------------------
# Engine 2: Pure-Stdlib SVG Fallback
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


def _marker(x: float, y: float, shape: str, color: str, r: float) -> str:
    if shape == "square":
        return f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r:.1f}" height="{2 * r:.1f}" fill="{esc(color)}"/>'
    if shape == "triangle":
        return f'<polygon points="{x:.1f},{y - r:.1f} {x - r:.1f},{y + r:.1f} {x + r:.1f},{y + r:.1f}" fill="{esc(color)}"/>'
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{esc(color)}"/>'


def build_chart_stdlib(data: dict) -> str:
    res = data.get("result") or {}
    chart = res.get("chart") or {}
    ctype = clean_str(chart.get("chart_type") or "bar").strip().lower()
    xax = chart.get("x_axis") or {}
    yax = chart.get("y_axis") or {}
    series = sync_series_with_legend(chart.get("series") or [], res.get("legend_mapping") or [])
    title = clean_str(res.get("title") or "").strip()
    show_values = bool(chart.get("show_values"))
    annotations = chart.get("annotations") or []

    if not series:
        raise ValueError("chart.series 为空")

    all_y: list[float] = []
    if ctype == "stacked_bar":
        maxlen = max((len(s.get("values") or []) for s in series), default=0)
        for i in range(maxlen):
            pos_sum = sum(max(0.0, float(s["values"][i])) for s in series if i < len(s.get("values") or []) and is_valid_num(s["values"][i]))
            neg_sum = sum(min(0.0, float(s["values"][i])) for s in series if i < len(s.get("values") or []) and is_valid_num(s["values"][i]))
            all_y.extend([pos_sum, neg_sum])
    else:
        for s in series:
            errs = s.get("errors") or s.get("sd") or s.get("sem") or []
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
        maxlen = max((len(s.get("values") or []) for s in series), default=0)
        if not categories:
            categories = [str(i + 1) for i in range(maxlen)]

    ml = ML
    if ctype == "barh" and categories:
        max_cat_px = max((int(equiv_len(str(c)) * 11.5) for c in categories), default=60)
        ml = max(ML, min(210, max_cat_px + 24))

    legend_placed = layout_legend_rows(series, ml, W - MR)
    n_legend_rows = (max(r for _, r, _ in legend_placed) + 1) if legend_placed else 0
    MT = (42 if title else 20) + n_legend_rows * 22 + 12

    rotate_x = False
    if ctype != "scatter" and ctype != "barh" and categories:
        max_cat_len = max((equiv_len(str(c)) for c in categories), default=1.0)
        rotate_x = len(categories) > 6 or max_cat_len > 8.0

    MB = 98 if rotate_x else 76
    PLOT_H = max(360, len(categories) * 44) if (ctype == "barh" and categories) else 380
    H = MT + PLOT_H + MB
    PLOT_W = W - ml - MR

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="Arial, Helvetica, sans-serif" font-size="14">',
        f'<rect id="canvas-background" x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>'
    ]
    if title:
        parts.append(f'<text x="{int(W / 2)}" y="28" text-anchor="middle" font-size="16" font-weight="bold" fill="#0f172a">{esc(title)}</text>')

    parts.append(f'<rect x="{ml}" y="{MT}" width="{PLOT_W}" height="{PLOT_H}" fill="#fdfdfd" stroke="#cbd5e1" stroke-width="1"/>')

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
            bar_h = (cat_h * 0.72) / n_series
            for i, v in enumerate(s.get("values") or []):
                if not is_valid_num(v):
                    continue
                fv = float(v)
                y0 = MT + i * cat_h + cat_h * 0.14 + si * bar_h
                x0 = xpos_v(fv)
                parts.append(f'<rect x="{min(x0, base_x):.1f}" y="{y0:.1f}" width="{abs(x0 - base_x):.1f}" height="{bar_h:.1f}" fill="{esc(color)}" stroke="none"/>')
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
            for s in series:
                color = s.get("color") or "#3a6ea5"
                for i, v in enumerate(s.get("values") or []):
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
                    parts.append(f'<rect x="{x0:.1f}" y="{min(y_top, y_bot):.1f}" width="{bar_w:.1f}" height="{abs(y_bot - y_top):.1f}" fill="{esc(color)}" stroke="#ffffff" stroke-width="0.6"/>')
        else:
            for si, s in enumerate(series):
                color = s.get("color") or "#3a6ea5"
                shape = s.get("shape") or "circle"
                errs = s.get("errors") or s.get("sd") or s.get("sem") or []

                if ctype == "bar":
                    bar_w = (cat_w * 0.72) / n_series
                    for i, v in enumerate(s.get("values") or []):
                        if not is_valid_num(v):
                            continue
                        fv = float(v)
                        x0 = xpos(i) - cat_w * 0.36 + si * bar_w
                        cx = x0 + bar_w / 2.0
                        y0 = ypos(fv)
                        parts.append(f'<rect x="{x0:.1f}" y="{min(y0, base_y):.1f}" width="{bar_w:.1f}" height="{abs(base_y - y0):.1f}" fill="{esc(color)}" stroke="none"/>')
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
                    seg_pts: list[str] = []
                    for i, v in enumerate(s.get("values") or []):
                        if not is_valid_num(v):
                            if len(seg_pts) >= 2:
                                parts.append(f'<polyline points="{" ".join(seg_pts)}" fill="none" stroke="{esc(color)}" stroke-width="2"/>')
                            seg_pts = []
                            continue
                        seg_pts.append(f"{xpos(i):.1f},{ypos(float(v)):.1f}")
                    if len(seg_pts) >= 2:
                        parts.append(f'<polyline points="{" ".join(seg_pts)}" fill="none" stroke="{esc(color)}" stroke-width="2"/>')
                    for i, v in enumerate(s.get("values") or []):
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
                        parts.append(_marker(px_x, px_y, shape, color, 4))
                elif ctype == "scatter":
                    for pt in (s.get("points") or []):
                        if len(pt) >= 2 and is_valid_num(pt[0]) and is_valid_num(pt[1]):
                            parts.append(_marker(xpos(float(pt[0])), ypos(float(pt[1])), shape, color, 4.5))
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
        legend_top = 44 if title else 18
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

    parts.append("</svg>")
    return clean_str("\n".join(parts))


def build_chart_svg(data: dict, engine: str = "auto") -> tuple[str, str]:
    if engine == "stdlib":
        return build_chart_stdlib(data), "stdlib"
    try:
        import matplotlib  # noqa: F401
        return build_chart_matplotlib(data), "matplotlib"
    except ImportError:
        if engine == "matplotlib":
            raise
        return build_chart_stdlib(data), "stdlib"


def main() -> int:
    ap = argparse.ArgumentParser(description="从 result.json 生成期刊级可编辑数据图表 SVG")
    ap.add_argument("--result", required=True, help="result.json 路径")
    ap.add_argument("-o", "--output", required=True, help="输出 SVG 路径")
    ap.add_argument("--engine", choices=["auto", "matplotlib", "stdlib"], default="auto", help="渲染引擎")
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

    chart = (data.get("result") or {}).get("chart")
    if not chart:
        print("[FAIL] result.json 无 result.chart（图表类需 chart 对象）")
        return 1
    try:
        svg, used_engine = build_chart_svg(data, engine=args.engine)
    except ValueError as e:
        print(f"[FAIL] {e}")
        return 1

    op = Path(args.output)
    op.parent.mkdir(parents=True, exist_ok=True)
    op.write_text(svg, encoding="utf-8")
    print(f"[PASS] 已生成期刊级图表 SVG（引擎 {used_engine}，类型 {chart.get('chart_type')}，{len(chart.get('series', []))} 个序列）: {op}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
