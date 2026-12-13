#!/usr/bin/env python3
"""科研数据图表 result.json 确定性校验器（纯标准库，零依赖）。

把「画得像但不准」的失败模式用确定性检查拦截：
- 数值对不上（② 数值↔源数据逐列逐行比对，需要 --data 提供 extract_data.py 的 *_table.json）
- 图例错配（③ 图例项数/标签/颜色集合）
- 单位错（④ y_axis.unit 存在性 + 与源表 detected_units 比对 + 量级异常）
- 误差棒缺失（⑤ 声明 errors/errors_sd/errors_sem 但缺字段/长度不符）
- 溯源缺失（⑥ 每 series source_ref + row_refs 长度一致）
- 实体拼错/乱码占位（⑦ □、连续问号、U+FFFD、{gene} 占位 → error；⑧ 中文 mojibake → warning）
- 结构自洽（⑨ multi_panel/box 五分位数/heatmap 矩阵维度）

校验项：
① 信封 + result.chart 结构（顶层对象、result/chart/series 类型守卫、chart_type 支持性）
② 数值↔源数据一致（--data 提供时逐列逐行比对；无 --data 时跳过）
③ 图例项数 == series 数；图例 label 可映射到 series；颜色集合对应
④ y_axis 存在；y_axis.unit 存在（缺失告警）；单位与源表不一致→error；数值量级异常→warning
⑤ 声明 errors/errors_sd/errors_sem（或 error_bars 标志）但缺字段/空/类型错/长度不符→error
⑥ 每 series 有 source_ref；row_refs 长度 == 数据点长度
⑦ 命名含 □ / 连续问号 / U+FFFD / {占位符} / TODO 等→error
⑧ 中文 mojibake 模式→warning
⑨ multi_panel 各 panel series 长度一致；box 五分位数单调；heatmap 矩阵行列与标签数一致

用法:
  python scripts/validate_result.py /app/output/result.json [--data /app/work/extracted/*_table.json] [--check-files]
退出码：0=通过（可带警告）；1=校验失败；2=文件错误。
"""
from __future__ import annotations

import argparse
import glob as _glob
import json
import math
import re
import sys
from pathlib import Path

SUPPORTED_CHART_TYPES = {"bar", "barh", "stacked_bar", "line", "scatter", "box", "violin", "heatmap", "multi_panel"}
ERROR_KEYS = ("errors", "errors_sd", "errors_sem", "sd", "sem")

# ⑦ 占位/乱码
_PLACEHOLDER_TMPL_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
_GARBLED_RE = re.compile(r"[□\ufffd]|\?{2,}")
_PLACEHOLDER_TOKENS = ("todo", "tbd", "lorem", "placeholder", "待定", "占位", "占位符", "xxx")

# ⑧ 中文 mojibake（UTF-8 被按 Latin-1 解码的典型字节序列；仅告警）
_MOJIBAKE_SURE_RE = re.compile(r"锟斤拷|锟|烫烫烫|屯屯屯")
_MOJIBAKE_LEAD_RE = re.compile(r"[\u00c2\u00c3][\u0080-\u00ff]")
_MOJIBAKE_RUN_RE = re.compile(r"[\u0080-\u00ff]{3,}")

_MISSING_TOKENS = {
    "", "none", "null", "na", "n/a", "n.a.", "nan", "n.d.", "nd", "nil",
    "-", "--", "—", "–", "−", "..", "...", "∞",
}
_THOUSAND_SPACE_RE = re.compile(r"[\s\u00a0\u202f\u2009]")


# ---------------------------------------------------------------------------
# 数值 / 工具
# ---------------------------------------------------------------------------

def parse_number(value):
    """与 extract_data.parse_number 保持一致。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            f = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return f if math.isfinite(f) else None
    s = str(value).strip()
    if s.casefold() in _MISSING_TOKENS:
        return None
    if s.endswith("%"):
        s = s[:-1].strip()
    s = s.replace(",", "").replace("，", "")
    s = _THOUSAND_SPACE_RE.sub("", s)
    if s.casefold() in _MISSING_TOKENS:
        return None
    try:
        f = float(s)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def close(a, b):
    if a is None or b is None:
        return False
    return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=1e-9)


def norm_unit(u):
    s = str(u or "").strip().lower()
    s = s.replace("\u00b5", "\u03bc").replace("µ", "\u03bc")
    s = re.sub(r"[\s\u00a0\u202f]", "", s)
    return s


def warn(msg):
    print(f"[WARN] {msg}")


def fail(msg):
    print(f"[FAIL] {msg}")


def has_mojibake(s: str) -> bool:
    if not s:
        return False
    return bool(_MOJIBAKE_SURE_RE.search(s) or _MOJIBAKE_LEAD_RE.search(s) or _MOJIBAKE_RUN_RE.search(s))


def check_text(value, where, errors, warnings):
    """⑦ 占位/乱码 → error；⑧ 中文 mojibake → warning。"""
    if value is None:
        return
    s = str(value)
    if not s:
        return
    low = s.casefold()
    if _PLACEHOLDER_TMPL_RE.search(s) or _GARBLED_RE.search(s) or any(tok in low for tok in _PLACEHOLDER_TOKENS):
        errors.append(f"{where} 含乱码/占位符: {s!r}")
    if has_mojibake(s):
        warnings.append(f"{where} 疑似中文乱码(mojibake): {s!r}")


# ---------------------------------------------------------------------------
# 系列数据形状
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
    vs = sorted(float(x) for x in raw if parse_number(x) is not None)
    if not vs:
        return None
    n = len(vs)
    med = _median_of_sorted(vs)
    q1 = _median_of_sorted(vs[: n // 2]) if n % 2 == 1 else _median_of_sorted(vs[: n // 2])
    q3 = _median_of_sorted(vs[n // 2 + 1:]) if n % 2 == 1 else _median_of_sorted(vs[n // 2:])
    return {"min": float(vs[0]), "q1": float(q1), "median": float(med),
            "q3": float(q3), "max": float(vs[-1])}


def _summary_from_dict(d):
    if not isinstance(d, dict):
        return None
    keys = ("min", "q1", "median", "q3", "max")
    if not all(parse_number(d.get(k)) is not None for k in keys):
        return None
    return {k: float(d[k]) for k in keys}


def resolve_box_summaries(series):
    out = []
    raw = series.get("raw_groups")
    if isinstance(raw, list):
        for g in raw:
            out.append(_summary_from_raw(g) if isinstance(g, (list, tuple)) else _summary_from_dict(g))
        return out
    gs = series.get("groups") or series.get("summaries")
    if isinstance(gs, list):
        for g in gs:
            out.append(_summary_from_raw(g) if isinstance(g, (list, tuple)) else _summary_from_dict(g))
        return out
    if isinstance(series.get("summary"), dict):
        out.append(_summary_from_dict(series["summary"]))
    return out


def series_data(series, chart_type):
    """返回该 series 的数据点列表（bar/line→values；scatter→points；box→summaries）。"""
    if chart_type == "scatter":
        pts = series.get("points")
        return pts if isinstance(pts, list) else []
    if chart_type == "box":
        return resolve_box_summaries(series)
    vals = series.get("values")
    return vals if isinstance(vals, list) else []


def series_values(series, chart_type):
    """数值序列（仅用于量级检查）。"""
    data = series_data(series, chart_type)
    out = []
    if chart_type == "scatter":
        for pt in data:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                for v in pt[:2]:
                    f = parse_number(v)
                    if f is not None:
                        out.append(f)
    elif chart_type == "box":
        for sm in data:
            if isinstance(sm, dict):
                out.extend(f for f in (parse_number(sm.get(k)) for k in ("min", "q1", "median", "q3", "max")) if f is not None)
    else:
        out = [f for f in (parse_number(v) for v in data) if f is not None]
    return out


# ---------------------------------------------------------------------------
# 源数据注册表与锚点解析
# ---------------------------------------------------------------------------

def load_data_tables(data_args):
    """加载 --data 提供的 *_table.json，返回 {(source_name, sheet_name): table}。"""
    registry = {}
    files = []
    for arg in data_args or []:
        files.extend(_glob.glob(arg) or ([arg] if "*" not in arg and "?" not in arg else []))
    for f in files:
        p = Path(f)
        if not p.is_file():
            continue
        try:
            obj = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(obj, dict):
            continue
        if obj.get("kind") == "table_collection":
            for t in obj.get("sheets") or []:
                _register_table(t, registry)
        elif obj.get("kind") == "table" or ("headers" in obj and "rows" in obj):
            _register_table(obj, registry)
    return registry


def _register_table(t, registry):
    if not isinstance(t, dict):
        return
    sn = str(t.get("source_name") or Path(str(t.get("path") or "table")).name)
    sh = t.get("sheet_name")
    registry[(sn, sh)] = t


def find_table(registry, source_name, sheet_name):
    if not source_name:
        return None
    if (source_name, sheet_name) in registry:
        return registry[(source_name, sheet_name)]
    for (sn, sh), t in registry.items():
        if sn == source_name and (sheet_name is None or sh == sheet_name or sh is None):
            return t
    for (sn, sh), t in registry.items():
        if Path(sn).name == Path(source_name).name and (sheet_name is None or sh == sheet_name):
            return t
    return None


def parse_source_ref(source_ref):
    """解析 "data.csv.col2" / "data.xlsx#Sheet1.col2" → (file, sheet, ('col', n))。

    无法解析时返回 (None, None, (None, None))，调用方以 fname 是否为空判断。
    """
    s = str(source_ref or "").strip()
    if not s:
        return None, None, (None, None)
    m = re.match(r"^(.*?)\.(col|r|pt|c)(\d+)$", s)
    if not m:
        return None, None, (None, None)
    file_part, kind, num = m.group(1), m.group(2), int(m.group(3))
    if "#" in file_part:
        fname, sheet = file_part.split("#", 1)
    else:
        fname, sheet = file_part, None
    return fname, sheet, (kind, num)


def parse_row_ref(row_ref):
    s = str(row_ref or "").strip()
    m = re.match(r"^(.*?)\.r(\d+)$", s)
    if m:
        return m.group(1), int(m.group(2))
    m = re.match(r"^r(\d+)$", s)
    if m:
        return None, int(m.group(1))
    return None, None


# ---------------------------------------------------------------------------
# 各校验项
# ---------------------------------------------------------------------------

def _sid(s, si):
    return str(s.get("series_id") or s.get("label") or f"S{si + 1}")


def validate_legend(chart, legend_mapping, series, errors, warnings, path):
    lm = legend_mapping
    if lm is None:
        return
    if not isinstance(lm, list):
        errors.append(f"{path}.legend_mapping 应为数组，实际 {type(lm).__name__}")
        return
    if not lm:
        return
    if not isinstance(series, list):
        return
    if len(lm) != len(series):
        errors.append(f"{path} 图例项数 ({len(lm)}) 与 series 序列数 ({len(series)}) 不一致")

    series_keys = set()
    for s in series:
        if isinstance(s, dict):
            for k in ("label", "series_id", "data_key"):
                v = s.get(k)
                if v not in (None, ""):
                    series_keys.add(str(v).strip().lower())

    lg_colors = []
    for g in lm:
        if not isinstance(g, dict):
            errors.append(f"{path}.legend_mapping 中存在非对象元素")
            continue
        keys = [str(g.get(k)).strip().lower() for k in ("label", "data_key", "series_id") if g.get(k) not in (None, "")]
        if not keys:
            warnings.append(f"{path} 图例项缺少 label/data_key")
            continue
        if series_keys and not any(k in series_keys for k in keys):
            errors.append(f"{path} 图例项 {keys[0]!r} 无法对应到任何 series（图例错配）")
        if g.get("color"):
            lg_colors.append(str(g["color"]).strip().lower())

    if len(lg_colors) != len(set(lg_colors)):
        warnings.append(f"{path} 图例颜色存在重复")
    sr_colors = []
    for s in series:
        if isinstance(s, dict) and s.get("color"):
            sr_colors.append(str(s["color"]).strip().lower())
    if lg_colors and sr_colors and set(lg_colors) != set(sr_colors):
        warnings.append(f"{path} 图例颜色集合 {sorted(set(lg_colors))} 与 series 颜色集合 {sorted(set(sr_colors))} 不完全一致")


def validate_axes(chart, errors, warnings, path):
    yax = chart.get("y_axis")
    if not isinstance(yax, dict):
        errors.append(f"{path}.y_axis 缺失或类型错误")
    else:
        unit = yax.get("unit")
        if unit is None or str(unit).strip() == "":
            warnings.append(f"{path}.y_axis.unit 缺失或为空")


def magnitude_anomaly(values, warnings, path):
    if not values:
        return
    mx = max(abs(float(v)) for v in values)
    if mx != 0.0 and (mx > 1e12 or mx < 1e-9):
        warnings.append(f"{path} 数值量级异常（|值| 极值 {mx:.3g}），请核对单位是否错位（如把 nM 当 M）")


def validate_traceability(series, data_len, errors, warnings, path, si):
    sid = _sid(series, si)
    src = str(series.get("source_ref") or "").strip()
    if not src:
        errors.append(f"{path}.series[{si}] ({sid}) 缺少 source_ref（来源不可回溯）")
    refs = series.get("row_refs")
    if refs is None:
        errors.append(f"{path}.series[{si}] ({sid}) 缺少 row_refs")
    elif not isinstance(refs, list):
        errors.append(f"{path}.series[{si}] ({sid}) 的 row_refs 应为数组，实际 {type(refs).__name__}")
    elif data_len and len(refs) < data_len:
        errors.append(f"{path}.series[{si}] ({sid}) 的 row_refs 长度 ({len(refs)}) 小于数据长度 ({data_len})")


def validate_error_fields(series, data_len, errors, warnings, path, si):
    sid = _sid(series, si)
    declared = [k for k in ERROR_KEYS if k in series]
    has_flag = bool(series.get("error_bars") or series.get("has_errors") or series.get("show_errors"))
    if not declared and has_flag:
        errors.append(f"{path}.series[{si}] ({sid}) 声明误差棒但缺少 errors/errors_sd/errors_sem 字段")
        return
    if not declared:
        return
    for k in declared:
        v = series.get(k)
        if v is None or (isinstance(v, list) and len(v) == 0):
            errors.append(f"{path}.series[{si}] ({sid}) 声明了 {k} 但字段为空")
            continue
        if not isinstance(v, list):
            errors.append(f"{path}.series[{si}] ({sid}) 的 {k} 应为数组，实际 {type(v).__name__}")
            continue
        if data_len and len(v) != data_len:
            errors.append(f"{path}.series[{si}] ({sid}) 的 {k} 长度 ({len(v)}) 与数据长度 ({data_len}) 不一致")
        for x in v:
            if isinstance(x, (int, float)) and not isinstance(x, bool) and float(x) < 0:
                warnings.append(f"{path}.series[{si}] ({sid}) 的 {k} 含负值（SD/SEM 应为非负）")


def validate_box(series, summaries, errors, warnings, path, si):
    sid = _sid(series, si)
    for gi, sm in enumerate(summaries):
        if not isinstance(sm, dict):
            errors.append(f"{path}.series[{si}] ({sid}) 第 {gi + 1} 组缺少五分位数 summary")
            continue
        seq = [sm.get("min"), sm.get("q1"), sm.get("median"), sm.get("q3"), sm.get("max")]
        if any(parse_number(v) is None for v in seq):
            errors.append(f"{path}.series[{si}] ({sid}) 第 {gi + 1} 组五分位数不完整")
            continue
        mn, q1, med, q3, mx = (float(v) for v in seq)
        if not (mn <= q1 <= med <= q3 <= mx):
            errors.append(f"{path}.series[{si}] ({sid}) 第 {gi + 1} 组五分位数不单调 (min<=q1<=median<=q3<=max)")
            continue
        if q1 > q3:
            errors.append(f"{path}.series[{si}] ({sid}) 第 {gi + 1} 组 q1 > q3")


# ---------------------------------------------------------------------------
# ② 数值↔源数据闭环比对
# ---------------------------------------------------------------------------

def compare_categories(chart, series, registry, errors, warnings, path):
    if not isinstance(series, list) or not series:
        return
    xax = chart.get("x_axis")
    cats = xax.get("categories") if isinstance(xax, dict) else None
    if not isinstance(cats, list) or not cats:
        return
    # 用第一条 series 的 source_ref 定位文件
    first = series[0] if isinstance(series[0], dict) else None
    if not first:
        return
    fname, sheet, (kind, _num) = parse_source_ref(first.get("source_ref"))
    if not fname:
        return
    table = find_table(registry, fname, sheet)
    if table is None:
        return
    headers = table.get("headers") or []
    if not headers:
        return
    rows_by_id = {r.get("row"): r.get("values") for r in (table.get("rows") or []) if isinstance(r, dict)}
    skel = table.get("chart_skeleton") or {}
    if skel.get("table_layout") == "tidy_pivoted":
        valid_cats = {str(vals[0]).strip() for vals in rows_by_id.values() if vals}
        for i, cat in enumerate(cats):
            if str(cat).strip() not in valid_cats:
                errors.append(f"{path}.x_axis.categories[{i}] = {cat!r} 未出现在源表第1列中")
                break
        return
    refs = first.get("row_refs")
    for i, cat in enumerate(cats):
        ref = refs[i] if isinstance(refs, list) and i < len(refs) else None
        _rf, rn = parse_row_ref(ref)
        row_id = f"r{rn}" if rn else f"r{i + 1}"
        if row_id not in rows_by_id:
            continue
        cell = rows_by_id[row_id][0] if rows_by_id[row_id] else ""
        if str(cat).strip() != str(cell).strip():
            errors.append(f"{path}.x_axis.categories[{i}] = {cat!r} 与源表第1列 {row_id} = {cell!r} 不一致")
            break


def compare_series(series, chart_type, data, registry, errors, warnings, path, si):
    sid = _sid(series, si)
    src = str(series.get("source_ref") or "").strip()
    fname, sheet, (kind, num) = parse_source_ref(src)
    if not fname:
        if src:
            warnings.append(f"{path}.series[{si}] ({sid}) 的 source_ref {src!r} 无法解析为 <file>.col<N>，跳过数值比对")
        return
    table = find_table(registry, fname, sheet)
    if table is None:
        warnings.append(f"{path}.series[{si}] ({sid}) 的 source_ref {src!r} 未在 --data 表格中找到，跳过数值比对")
        return
    headers = table.get("headers") or []
    rows_by_id = {r.get("row"): r.get("values") for r in (table.get("rows") or []) if isinstance(r, dict)}

    if chart_type == "box":
        return  # 箱线图是原始数据汇总，不逐点比对（结构校验见 ⑨）
    skel = table.get("chart_skeleton") or {}
    if skel.get("table_layout") == "tidy_pivoted":
        skel_series = skel.get("series") or []
        lbl = str(series.get("label") or "").strip().lower()
        matched_s = next(
            (ss for ss in skel_series if str(ss.get("label") or "").strip().lower() == lbl or ss.get("series_id") == series.get("series_id")),
            None,
        )
        if matched_s is None:
            warnings.append(f"{path}.series[{si}] ({sid}) 未在 tidy_pivoted 透视序列中匹配到同名分组")
            return
        src_vals = matched_s.get("values") or []
        for i, v in enumerate(data):
            if i < len(src_vals):
                s_num, v_num = parse_number(src_vals[i]), parse_number(v)
                if s_num is not None and v_num is not None and not close(s_num, v_num):
                    errors.append(f"{path}.series[{si}] ({sid})[{i}] 均值 {v_num} 与 tidy 源表分组均值 {s_num} 不一致")
        return
    if kind != "col" or not (1 <= num <= len(headers)):
        errors.append(f"{path}.series[{si}] ({sid}) 的 source_ref 列号 col{num} 超出源表列数 {len(headers)}")
        return
    col_idx = num - 1
    refs = series.get("row_refs")

    if chart_type == "scatter":
        for i, pt in enumerate(data):
            if not isinstance(pt, (list, tuple)) or len(pt) < 2:
                continue
            ref = refs[i] if isinstance(refs, list) and i < len(refs) else None
            _rf, rn = parse_row_ref(ref)
            row_id = f"r{rn}" if rn else f"r{i + 1}"
            if row_id not in rows_by_id:
                errors.append(f"{path}.series[{si}] ({sid}) 的 row_ref {row_id} 在源表中不存在")
                continue
            cells = rows_by_id[row_id]
            x_cell = cells[0] if cells else ""
            y_cell = cells[col_idx] if col_idx < len(cells) else ""
            x_src, y_src = parse_number(x_cell), parse_number(y_cell)
            x_val, y_val = parse_number(pt[0]), parse_number(pt[1])
            if x_src is not None and x_val is not None and not close(x_src, x_val):
                errors.append(f"{path}.series[{si}] ({sid}) 点 {i + 1} x={x_val} 与源表 {row_id} 第1列 {x_src} 不一致")
            if y_src is None and y_val is not None:
                errors.append(f"{path}.series[{si}] ({sid}) 点 {i + 1} y={y_val} 但源表 {row_id}.col{num} 为空/非数值")
            elif y_src is not None and y_val is None:
                errors.append(f"{path}.series[{si}] ({sid}) 点 {i + 1} 源表值为 {y_src}，但结果为非数值")
            elif y_src is not None and not close(y_src, y_val):
                errors.append(f"{path}.series[{si}] ({sid}) 点 {i + 1} y={y_val} 与源表 {row_id}.col{num} 值 {y_src} 不一致")
        return

    for i, val in enumerate(data):
        ref = refs[i] if isinstance(refs, list) and i < len(refs) else None
        _rf, rn = parse_row_ref(ref)
        row_id = f"r{rn}" if rn else f"r{i + 1}"
        if row_id not in rows_by_id:
            errors.append(f"{path}.series[{si}] ({sid}) 的 row_ref {row_id} 在源表中不存在")
            continue
        cells = rows_by_id[row_id]
        cell = cells[col_idx] if col_idx < len(cells) else ""
        src_num = parse_number(cell)
        val_num = parse_number(val)
        if src_num is None and val_num is not None:
            errors.append(f"{path}.series[{si}] ({sid})[{i}] 结果值 {val!r}，但源表 {row_id}.col{num} 为空/非数值")
        elif src_num is not None and val_num is None:
            errors.append(f"{path}.series[{si}] ({sid})[{i}] 源表值 {src_num}，但结果为非数值 {val!r}")
        elif src_num is not None and not close(src_num, val_num):
            errors.append(f"{path}.series[{si}] ({sid})[{i}] 结果值 {val_num} 与源表 {row_id}.col{num} 值 {src_num} 不一致")


def compare_unit_with_source(chart, series, registry, errors, warnings, path):
    yax = chart.get("y_axis")
    decl_unit = yax.get("unit") if isinstance(yax, dict) else None
    nd = norm_unit(decl_unit) if decl_unit else ""
    for si, s in enumerate(series):
        if not isinstance(s, dict):
            continue
        fname, sheet, (kind, num) = parse_source_ref(s.get("source_ref"))
        if not fname or kind != "col":
            continue
        table = find_table(registry, fname, sheet)
        if table is None:
            continue
        headers = table.get("headers") or []
        if not (1 <= num <= len(headers)):
            continue
        detected = (table.get("detected_units") or {}).get(headers[num - 1])
        if detected and norm_unit(detected):
            if not nd:
                errors.append(f"{path}.y_axis.unit 缺失，但源表 {headers[num - 1]!r} 有单位 {detected!r}")
            elif norm_unit(detected) != nd:
                errors.append(f"{path}.y_axis.unit={decl_unit!r} 与源表 {headers[num - 1]!r} 的单位 {detected!r} 不一致")


# ---------------------------------------------------------------------------
# 图表对象校验（单图 / multi_panel 面板复用）
# ---------------------------------------------------------------------------

def validate_chart_object(chart, legend_mapping, registry, errors, warnings, path, depth=0):
    if depth > 8:
        errors.append(f"{path} 嵌套过深（>8），已停止递归")
        return
    if not isinstance(chart, dict):
        errors.append(f"{path} 应为对象，实际 {type(chart).__name__}")
        return
    ctype = str(chart.get("chart_type") or "bar").strip().lower()
    if not ctype:
        errors.append(f"{path}.chart_type 缺失")
        ctype = "bar"
    if ctype not in SUPPORTED_CHART_TYPES:
        errors.append(f"{path}.chart_type 不支持: {chart.get('chart_type')!r}")
        return

    # 轴标题文本检查
    for ax_name in ("x_axis", "y_axis"):
        ax = chart.get(ax_name)
        if isinstance(ax, dict):
            check_text(ax.get("label"), f"{path}.{ax_name}.label", errors, warnings)
            check_text(ax.get("unit"), f"{path}.{ax_name}.unit", errors, warnings)

    if ctype == "multi_panel":
        panels = chart.get("panels")
        if not isinstance(panels, list) or not panels:
            errors.append(f"{path}.panels 缺失或为空")
            return
        prev_counts = None
        for pi, panel in enumerate(panels):
            if not isinstance(panel, dict):
                errors.append(f"{path}.panels[{pi}] 应为对象")
                continue
            p_lm = panel.get("legend_mapping") if isinstance(panel.get("legend_mapping"), list) else legend_mapping
            validate_chart_object(panel, p_lm, registry, errors, warnings, f"{path}.panels[{pi}]", depth + 1)
            pseries = panel.get("series")
            counts = tuple(len(series_data(s, str(panel.get("chart_type") or "bar").lower()))
                           for s in pseries if isinstance(s, dict)) if isinstance(pseries, list) else ()
            if counts and len(set(counts)) != 1:
                errors.append(f"{path}.panels[{pi}] 内 series 数据长度不一致: {list(counts)}")
            if prev_counts is not None and counts and prev_counts != counts:
                warnings.append(f"{path}.panels[{pi}] series 长度 {list(counts)} 与其它面板不一致")
            if counts:
                prev_counts = counts
        return

    if ctype == "heatmap":
        validate_heatmap(chart, errors, warnings, path)
        validate_axes(chart, errors, warnings, path)
        return

    series = chart.get("series")
    if not isinstance(series, list):
        errors.append(f"{path}.series 应为数组，实际 {type(series).__name__}")
        return
    if not series:
        errors.append(f"{path}.series 为空")
        return

    validate_legend(chart, legend_mapping, series, errors, warnings, path)
    validate_axes(chart, errors, warnings, path)

    cats = None
    xax = chart.get("x_axis")
    if isinstance(xax, dict):
        cats = xax.get("categories")
        if isinstance(cats, list):
            for ci, c in enumerate(cats):
                check_text(c, f"{path}.x_axis.categories[{ci}]", errors, warnings)

    all_values = []
    for si, s in enumerate(series):
        if not isinstance(s, dict):
            errors.append(f"{path}.series[{si}] 应为对象，实际 {type(s).__name__}")
            continue
        sid = _sid(s, si)
        check_text(s.get("label"), f"{path}.series[{si}] ({sid}).label", errors, warnings)
        check_text(s.get("series_id"), f"{path}.series[{si}] ({sid}).series_id", errors, warnings)
        data = series_data(s, ctype)
        data_len = len(data)
        validate_traceability(s, data_len, errors, warnings, path, si)
        validate_error_fields(s, data_len, errors, warnings, path, si)
        if ctype in ("box", "violin"):
            validate_box(s, data, errors, warnings, path, si)
        else:
            compare_series(s, ctype, data, registry, errors, warnings, path, si)
        all_values.extend(series_values(s, ctype))

        if ctype != "scatter" and cats and data_len and data_len != len(cats):
            errors.append(f"{path}.series[{si}] ({sid}) 数据长度 ({data_len}) 与 x_axis.categories 数 ({len(cats)}) 不一致")

    magnitude_anomaly(all_values, warnings, path)
    if registry:
        compare_categories(chart, series, registry, errors, warnings, path)
        compare_unit_with_source(chart, series, registry, errors, warnings, path)


def validate_heatmap(chart, errors, warnings, path):
    matrix = chart.get("matrix")
    if not isinstance(matrix, list) or not matrix:
        errors.append(f"{path}.matrix 缺失或为空")
        return
    rows = [r for r in matrix if isinstance(r, (list, tuple))]
    if not rows:
        errors.append(f"{path}.matrix 应包含行数组")
        return
    nrows = len(rows)
    ncols = max((len(r) for r in rows), default=0)
    if any(len(r) != ncols for r in rows):
        errors.append(f"{path}.matrix 各行长度不一致")
    row_labels = chart.get("row_labels")
    col_labels = chart.get("col_labels")
    if isinstance(row_labels, list) and row_labels and len(row_labels) != nrows:
        errors.append(f"{path}.row_labels 数 ({len(row_labels)}) 与 matrix 行数 ({nrows}) 不一致")
    if isinstance(col_labels, list) and col_labels and len(col_labels) != ncols:
        errors.append(f"{path}.col_labels 数 ({len(col_labels)}) 与 matrix 列数 ({ncols}) 不一致")
    for lab in (row_labels or []) + (col_labels or []):
        check_text(lab, f"{path} 标签", errors, warnings)
    check_text(chart.get("source_ref"), f"{path}.source_ref", errors, warnings)


# ---------------------------------------------------------------------------
# 主校验
# ---------------------------------------------------------------------------

def validate(data, check_files, registry):
    errors, warnings = [], []

    if not isinstance(data, dict):
        return False, ["result.json 顶层应为 JSON 对象"], warnings

    for k in ("case_id", "status"):
        if k not in data:
            warnings.append(f"信封缺少字段 {k}")
    st = data.get("status")
    if st is not None and st not in ("success", "partial", "failed"):
        warnings.append(f"status 取值异常: {st!r}")

    result = data.get("result")
    if not isinstance(result, dict):
        return False, [f"result 应为对象，实际 {type(result).__name__}"], warnings

    check_text(result.get("title"), "result.title", errors, warnings)

    chart = result.get("chart")
    if not isinstance(chart, dict):
        errors.append(f"result.chart 应为对象，实际 {type(chart).__name__}")
        return bool(not errors), errors, warnings

    legend_mapping = result.get("legend_mapping")
    validate_chart_object(chart, legend_mapping, registry, errors, warnings, "result.chart")

    if not result.get("source_files"):
        warnings.append("result.source_files 为空，缺少可编辑源文件记录")
    if check_files:
        for item in (result.get("source_files") or []) + (result.get("export_files") or []):
            fpath = item.get("path") if isinstance(item, dict) else None
            if fpath and not Path(fpath).exists():
                errors.append(f"声明的交付文件不存在: {fpath}")

    return (not errors), errors, warnings


def main() -> int:
    ap = argparse.ArgumentParser(description="科研数据图表 result.json 校验器")
    ap.add_argument("result", help="result.json 路径")
    ap.add_argument("--data", action="append", default=[],
                    help="extract_data.py 输出的 *_table.json（可给多次或 glob）")
    ap.add_argument("--check-files", action="store_true",
                    help="校验 source_files/export_files 路径在磁盘上是否真实存在")
    args = ap.parse_args()

    p = Path(args.result)
    if not p.exists():
        print(f"[FAIL] result.json 不存在: {p}")
        return 2
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        print(f"[FAIL] result.json 解析失败: {e}")
        return 2
    except OSError as e:
        print(f"[FAIL] 读取失败: {e}")
        return 2

    if not isinstance(data, dict):
        print("[FAIL] result.json 顶层应为 JSON 对象")
        return 1

    registry = load_data_tables(args.data)
    try:
        ok, errors, warnings = validate(data, args.check_files, registry)
    except (TypeError, KeyError, AttributeError, ValueError, IndexError) as e:
        print(f"[FAIL] 校验器异常（数据格式非法）: {type(e).__name__}: {e}")
        return 1

    for w in warnings:
        warn(w)
    for e in errors:
        fail(e)

    if ok:
        print(f"[PASS] result.json 校验通过：{len(warnings)} 个警告，{len(errors)} 个错误"
              f"{f'，比对源表 {len(registry)} 个' if registry else ''}")
        return 0
    print(f"[FAIL] result.json 校验未通过：{len(errors)} 个错误，{len(warnings)} 个警告")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:  # 兜底：绝不裸 traceback
        print(f"[FAIL] 未捕获异常: {type(e).__name__}: {e}")
        sys.exit(1)
