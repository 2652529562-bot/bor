#!/usr/bin/env python3
"""科研数据图表「源数据」确定性解析器（纯标准库；XLSX 需 openpyxl）。

把 CSV / TSV / XLSX / JSON 数据表解析成带逐格来源锚点的结构化表
`<stem>_table.json`，供 validate_result.py 做「数值↔源数据」闭环比对，
从而在生成图表之前就把“数值对不上、单位错、行错位”等问题拦截下来。

输出字段（表对象）：
- headers           原始表头（含表头中嵌入的单位，如 "浓度 (μM)"）
- row_count         数据行数
- rows              [{"row": "r1", "values": [原始字符串...], "parsed": [数值/None/字符串...]}]
- column_types      {列名: "numeric"|"string"}（numeric 表示该列全部非空单元格均为数值）
- detected_units    {列名: "μM"}（从 "浓度 (μM)"、"[单位]" 或独立单位行检测）
- chart_skeleton    机械候选图（第一列作 x_axis.categories，其余数值列作 series，
                    每列带 source_ref="data.csv.col2" 与 row_refs=["data.csv.r1",...]）

数值解析规则（与 validate_result.py 保持一致）：
- 支持逗号/中文逗号千分位、空格千分位、百分号（"12.5%"→12.5，单位 "%" 另行检测）、
  科学计数法（"1.2e3"）、None/NaN/N/A 等缺失标记；
- 空值与非数值原样保留为字符串 / null，绝不静默填 0。

用法:
  python scripts/extract_data.py --input data.csv -o /app/work/extracted
退出码：0=成功；1=降级（表为空 / 缺 openpyxl / 非行对象 JSON）；2=文件错误。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 数值解析
# ---------------------------------------------------------------------------

_MISSING_TOKENS = {
    "", "none", "null", "na", "n/a", "n.a.", "nan", "n.d.", "nd", "nil",
    "-", "--", "—", "–", "−", "..", "...", "∞",
}
_THOUSAND_SPACE_RE = re.compile(r"[\s\u00a0\u202f\u2009]")
_UNIT_SUFFIX_RE = re.compile(r"[\(\[]\s*([^\)\]]+?)\s*[\)\]]\s*$")
# 单位形如 "μM / mg/mL / % / °C / ×10^6 cells"；禁止纯标识符如 "A"/"B"/"n"。
_UNIT_TOKEN_RE = re.compile(r"^[a-zA-Z°µμ%][a-zA-Z0-9°µμ%/\^\-\.·×\s]*$")
_UNIT_BLACKLIST = {
    "sd", "se", "sem", "s.d.", "s.e.", "s.e.m.", "n", "count", "mean",
    "median", "min", "max", "std", "n=", "p", "pvalue", "p-value",
}


def parse_number(value):
    """把单元格解析为 float；空值/缺失/非数值返回 None。百分号仅剥离符号（值语义按图表惯例）。"""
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


def classify_cell(value):
    """返回 (kind, value)：kind ∈ {"number","empty","text"}。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        f = parse_number(value)
        return ("number", f) if f is not None else ("empty", None)
    num = parse_number(value)
    if num is not None:
        return "number", num
    s = "" if value is None else str(value).strip()
    if s == "" or s.casefold() in _MISSING_TOKENS:
        return "empty", None
    return "text", str(value)


def looks_like_unit(candidate: str) -> bool:
    c = candidate.strip()
    if not c or len(c) > 40:
        return False
    if c.casefold() in _UNIT_BLACKLIST:
        return False
    if any("\u4e00" <= ch <= "\u9fff" for ch in c):
        return False  # 含中文，非单位
    return bool(_UNIT_TOKEN_RE.match(c))


def split_header(header):
    """从表头抽取 (清洗后标签, 单位)。如 "浓度 (μM)" → ("浓度", "μM")。"""
    h = str(header).strip()
    m = _UNIT_SUFFIX_RE.search(h)
    if m and looks_like_unit(m.group(1)):
        label = h[: m.start()].strip()
        label = re.sub(r"[\s\(（\[\[]+$", "", label).strip()
        return (label or h), m.group(1).strip()
    return h, None


def _strong_unit_indicator(s: str) -> bool:
    """独立单位行检测用：要求出现强单位符号，避免把 "A,B,C" 误判为单位。"""
    if any(ch in s for ch in ("%", "°", "µ", "μ", "/", "^", "·", "×")):
        return True
    return bool(re.match(
        r"^(mg|ug|μg|ng|pg|kg|g|ml|μl|µl|ul|nl|l|m|cm|mm|nm|μm|µm|um|mol|mm|"
        r"mM|uM|μM|µM|nM|s|sec|min|h|hr|hrs|day|days|Pa|kPa|MPa|Hz|kHz|MHz|GHz|"
        r"IU|U|mU|cells)([/.]|$)",
        s, re.IGNORECASE))


def detect_unit_row(row):
    """识别“表头下一行”是否为单位行；是则返回该行（列表），否则 None。"""
    cells = [c for c in row if str(c).strip() != ""]
    if not cells:
        return None
    if not all(looks_like_unit(str(c).strip()) for c in cells):
        return None
    if not any(_strong_unit_indicator(str(c).strip()) for c in cells):
        return None
    return row


def infer_column_type(cells):
    """cells 为某列的所有原始单元格（数据行）。返回 "numeric"/"string"。"""
    n_num = n_text = 0
    for c in cells:
        kind, _ = classify_cell(c)
        if kind == "number":
            n_num += 1
        elif kind == "text":
            n_text += 1
    if n_num > 0 and n_text == 0:
        return "numeric"
    return "string"


# ---------------------------------------------------------------------------
# 表对象构建
# ---------------------------------------------------------------------------

def _build_table(source_name, sheet_name, delimiter, headers, data_rows):
    """由表头 + 数据行构造规范表对象（含 chart_skeleton）。"""
    headers = [str(h) for h in headers]
    # 清理：表头去首尾空白
    headers = [h.strip() if h.strip() else h for h in headers]

    units = {}
    labels = []
    for h in headers:
        label, unit = split_header(h)
        labels.append(label)
        if unit:
            units[h] = unit

    row_count = len(data_rows)
    rows = []
    for i, r in enumerate(data_rows, 1):
        values = ["" if c is None else str(c) for c in r]
        parsed = []
        for c in values:
            kind, v = classify_cell(c)
            if kind == "number":
                parsed.append(v)
            elif kind == "empty":
                parsed.append(None)
            else:
                parsed.append(v)
        rows.append({"row": f"r{i}", "values": values, "parsed": parsed})

    column_types = {}
    for ci, h in enumerate(headers):
        col_cells = [r[ci] if ci < len(r) else "" for r in data_rows]
        column_types[h] = infer_column_type(col_cells)

    skeleton = build_chart_skeleton(source_name, sheet_name, headers, labels,
                                    data_rows, column_types, units)

    out = {
        "kind": "table",
        "source_name": source_name,
        "sheet_name": sheet_name,
        "delimiter": delimiter,
        "headers": headers,
        "header_labels": labels,
        "row_count": row_count,
        "rows": rows,
        "column_types": column_types,
        "detected_units": units,
        "chart_skeleton": skeleton,
        "note": "chart_skeleton 仅为机械解析候选；请依据 task.md 核对单位、分类与缺失值后再生成图表。",
    }
    return out


_ERR_SUFFIX_RE = re.compile(r"^(.+?)[_\s\-]+(sd|sem|se|std|ci|err|error)$", re.IGNORECASE)
_ERR_PREFIX_RE = re.compile(r"^(sd|sem|se|std|ci)\s*[\(\[](.+?)[\)\]]$", re.IGNORECASE)


def _match_error_col(lbl: str, prev_label: str | None) -> tuple[str | None, str | None]:
    """Return (base_label, error_kind) if lbl is an error-bar column."""
    m = _ERR_SUFFIX_RE.match(lbl.strip())
    if m:
        return m.group(1).strip(), m.group(2).upper()
    m2 = _ERR_PREFIX_RE.match(lbl.strip())
    if m2:
        return m2.group(2).strip(), m2.group(1).upper()
    low = lbl.strip().lower()
    if low in ("sd", "sem", "se", "std", "ci", "err", "error") and prev_label:
        return prev_label, low.upper()
    return None, None


def build_chart_skeleton(source_name, sheet_name, headers, labels, data_rows,
                         column_types, units):
    """智能构建 chart_skeleton：支持配对误差列(SD/SEM/CI)绑定与长表(Tidy)自动识别透视。"""
    def anchor(col_idx, row_idx):
        base = source_name if not sheet_name else f"{source_name}#{sheet_name}"
        return f"{base}.col{col_idx}", f"{base}.r{row_idx}"

    # 1. 检测 Tidy / Long-format 表：至少 3 列，前两列含重复分类字符串，第 3+ 列为数值
    if len(headers) >= 3 and len(data_rows) >= 3:
        c0_vals = [str(r[0]).strip() if len(r) > 0 else "" for r in data_rows]
        c1_vals = [str(r[1]).strip() if len(r) > 1 else "" for r in data_rows]
        if (
            column_types.get(headers[0]) == "string"
            and column_types.get(headers[1]) == "string"
            and column_types.get(headers[2]) == "numeric"
            and len(set(c0_vals)) < len(c0_vals)
            and len(set(c1_vals)) < len(c1_vals)
            and len(set(c1_vals)) <= 12
        ):
            import math
            cats = list(dict.fromkeys(c0_vals))
            grps = list(dict.fromkeys(c1_vals))
            buckets: dict[tuple[str, str], list[tuple[float, str]]] = {}
            for ri, r in enumerate(data_rows, 1):
                k0 = str(r[0]).strip()
                k1 = str(r[1]).strip()
                val = parse_number(r[2] if len(r) > 2 else "")
                _, rref = anchor(3, ri)
                if val is not None:
                    buckets.setdefault((k0, k1), []).append((val, rref))
            series = []
            col_ref, _ = anchor(3, 1)
            unit = units.get(headers[2])
            for gi, g in enumerate(grps, 1):
                means, sds, raw_grps, rrefs = [], [], [], []
                for cat in cats:
                    pts = buckets.get((cat, g), [])
                    vals = [p[0] for p in pts]
                    rrefs.extend(p[1] for p in pts)
                    raw_grps.append(vals)
                    if vals:
                        mu = sum(vals) / len(vals)
                        sd = math.sqrt(sum((x - mu) ** 2 for x in vals) / max(1, len(vals) - 1)) if len(vals) > 1 else 0.0
                        means.append(round(mu, 6))
                        sds.append(round(sd, 6))
                    else:
                        means.append(None)
                        sds.append(0.0)
                item = {
                    "series_id": f"S{gi}",
                    "label": g,
                    "values": means,
                    "errors": sds,
                    "error_type": "SD",
                    "raw_groups": raw_grps,
                    "source_ref": col_ref,
                    "row_refs": rrefs,
                }
                if unit:
                    item["unit"] = unit
                series.append(item)
            x_label = labels[0] if labels else headers[0]
            y_label = labels[2] if len(labels) > 2 else headers[2]
            return {
                "chart_type": "bar",
                "table_layout": "tidy_pivoted",
                "x_axis": {"label": x_label, "categories": cats},
                "y_axis": {"label": y_label, "unit": unit or ""},
                "series": series,
            }

    # 2. 宽表模式：第一列作 x_axis.categories，自动识别并绑定配对 *_SD / *_SEM / *_CI 误差列
    categories = []
    for r in data_rows:
        categories.append(str(r[0]).strip() if r and str(r[0]).strip() != "" else "")

    series = []
    by_norm_label: dict[str, dict] = {}
    for ci in range(1, len(headers)):
        if column_types.get(headers[ci]) != "numeric":
            continue
        lbl = labels[ci] if ci < len(labels) else headers[ci]
        values = []
        refs = []
        for ri, r in enumerate(data_rows, 1):
            cell = r[ci] if ci < len(r) else ""
            values.append(parse_number(cell))
            _, row_ref = anchor(ci + 1, ri)
            refs.append(row_ref)
        col_ref, _ = anchor(ci + 1, 1)

        prev_lbl = series[-1]["label"] if series else None
        base_lbl, err_kind = _match_error_col(lbl, prev_lbl)
        if base_lbl is not None and series:
            target = by_norm_label.get(base_lbl.lower()) or series[-1]
            target["errors"] = values
            target["error_type"] = err_kind
            target["error_source_ref"] = col_ref
            continue

        unit = units.get(headers[ci])
        item = {
            "series_id": f"S{len(series) + 1}",
            "label": lbl,
            "values": values,
            "source_ref": col_ref,
            "row_refs": refs,
        }
        if unit:
            item["unit"] = unit
        series.append(item)
        by_norm_label[lbl.lower()] = item

    x_label = labels[0] if labels else (headers[0] if headers else "")
    return {
        "chart_type": "bar",
        "x_axis": {"label": x_label, "categories": categories},
        "y_axis": {"label": "", "unit": ""},
        "series": series,
    }


# ---------------------------------------------------------------------------
# 各格式读取
# ---------------------------------------------------------------------------

def _read_delimited(path, delimiter):
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        rows = [[str(c).strip() for c in r]
                for r in csv.reader(f, delimiter=delimiter)
                if any(str(c).strip() for c in r)]
    return rows


def _split_header_and_unit(rows):
    """返回 (headers, unit_row_or_None, data_rows)。"""
    if not rows:
        return [], None, []
    headers = rows[0]
    unit_row = None
    data_start = 1
    if len(rows) >= 2:
        candidate = detect_unit_row(rows[1])
        if candidate is not None:
            unit_row = candidate
            data_start = 2
    return headers, unit_row, rows[data_start:]


def _apply_unit_row(units, headers, unit_row):
    for ci, h in enumerate(headers):
        if h not in units and ci < len(unit_row):
            cand = str(unit_row[ci]).strip()
            if cand and looks_like_unit(cand):
                units[h] = cand


def parse_delimited(path, delimiter, source_name):
    raw_rows = _read_delimited(path, delimiter)
    headers, unit_row, data_rows = _split_header_and_unit(raw_rows)
    if not headers:
        return None, "表格为空（无表头）"
    # 统一列宽：不足补空
    width = len(headers)
    data_rows = [list(r) + [""] * (width - len(r)) if len(r) < width else list(r)[:width] for r in data_rows]
    return (headers, unit_row, data_rows), None


def parse_xlsx(path, source_name):
    try:
        import openpyxl
    except ImportError:
        return None, "缺少 openpyxl，无法解析 xlsx（请 pip install openpyxl）"
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    sheets = []
    for ws in wb.worksheets:
        raw_rows = []
        for r in ws.iter_rows(values_only=True):
            vals = ["" if v is None else str(v).strip() for v in r]
            if any(vals):
                raw_rows.append(vals)
        headers, unit_row, data_rows = _split_header_and_unit(raw_rows)
        if not headers:
            sheets.append({"sheet_name": ws.title, "error": "表格为空"})
            continue
        width = len(headers)
        data_rows = [list(r) + [""] * (width - len(r)) if len(r) < width else list(r)[:width] for r in data_rows]
        sheets.append({"sheet_name": ws.title, "headers": headers,
                       "unit_row": unit_row, "data_rows": data_rows})
    wb.close()
    return sheets, None


def parse_json(path, source_name):
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    # 1) 记录数组
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        headers = list(obj[0].keys())
        data_rows = [[str(item.get(h, "")) for h in headers] for item in obj]
        return (headers, None, data_rows), None
    # 2) 行数组（首行为表头）
    if isinstance(obj, list) and obj and all(isinstance(x, (list, tuple)) for x in obj):
        headers = [str(c) for c in obj[0]]
        width = len(headers)
        data_rows = [list(r) + [""] * (width - len(r)) if len(r) < width else list(r)[:width]
                     for r in obj[1:]]
        data_rows = [[str(c) for c in r] for r in data_rows]
        return (headers, None, data_rows), None
    # 3) 显式表对象
    if isinstance(obj, dict) and isinstance(obj.get("headers"), list) and isinstance(obj.get("rows"), list):
        headers = [str(h) for h in obj["headers"]]
        width = len(headers)
        data_rows = [list(r) + [""] * (width - len(r)) if len(r) < width else list(r)[:width]
                     for r in obj["rows"] if isinstance(r, (list, tuple))]
        data_rows = [[str(c) for c in r] for r in data_rows]
        return (headers, None, data_rows), None
    # 4) 列向对象 {"col1": [...], "col2": [...]}
    if isinstance(obj, dict) and obj and all(isinstance(v, list) for v in obj.values()):
        keys = list(obj.keys())
        n = min((len(obj[k]) for k in keys), default=0)
        headers = keys
        data_rows = [[str(obj[k][i]) for k in keys] for i in range(n)]
        return (headers, None, data_rows), None
    return None, "非行对象/表结构 JSON，未自动推断图表"



def parse_file(path: Path, out_dir: Path) -> dict:
    ext = path.suffix.lower()
    source_name = path.name

    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        table_parts, err = parse_delimited(path, delim, source_name)
        if err:
            return {"kind": "table", "path": str(path), "source_name": source_name, "error": err}
        headers, unit_row, data_rows = table_parts
        table = _build_table(source_name, None, delim, headers, data_rows)
        units = dict(table["detected_units"])
        _apply_unit_row(units, headers, unit_row or [])
        table["detected_units"] = units
        _reapply_units(table, units)
        return table

    if ext in (".xlsx", ".xlsm"):
        sheets, err = parse_xlsx(path, source_name)
        if err:
            return {"kind": "table", "path": str(path), "source_name": source_name, "error": err}
        valid = [s for s in sheets if "headers" in s]
        if not valid:
            return {"kind": "table", "path": str(path), "source_name": source_name,
                    "sheet_count": len(sheets), "error": "所有工作表均为空"}
        if len(valid) == 1:
            s = valid[0]
            table = _build_table(source_name, s["sheet_name"], None, s["headers"], s["data_rows"])
            units = dict(table["detected_units"])
            _apply_unit_row(units, s["headers"], s["unit_row"] or [])
            table["detected_units"] = units
            _reapply_units(table, units)
            return table
        # 多 sheet：集合对象（每 sheet 一个表对象嵌套）
        sheet_objs = []
        for s in valid:
            t = _build_table(source_name, s["sheet_name"], None, s["headers"], s["data_rows"])
            units = dict(t["detected_units"])
            _apply_unit_row(units, s["headers"], s["unit_row"] or [])
            t["detected_units"] = units
            _reapply_units(t, units)
            sheet_objs.append(t)
        return {"kind": "table_collection", "path": str(path), "source_name": source_name,
                "sheet_count": len(sheet_objs), "sheets": sheet_objs,
                "note": "多工作表：chart_skeleton 位于每个 sheet 对象内；请按 task.md 选择正确 sheet。"}

    if ext == ".json":
        table_parts, err = parse_json(path, source_name)
        if err:
            parsed_path = out_dir / f"{path.stem}_parsed.json"
            try:
                obj = json.loads(path.read_text(encoding="utf-8-sig"))
                parsed_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                parsed_path = None
            return {"kind": "json_non_tabular", "path": str(path), "source_name": source_name,
                    "error": err, "parsed_path": str(parsed_path) if parsed_path else None}
        headers, unit_row, data_rows = table_parts
        table = _build_table(source_name, None, None, headers, data_rows)
        units = dict(table["detected_units"])
        _apply_unit_row(units, headers, unit_row or [])
        table["detected_units"] = units
        _reapply_units(table, units)
        return table

    return {"kind": "unknown", "path": str(path), "source_name": source_name,
            "error": f"不支持的扩展名: {ext}"}


def _reapply_units(table, units):
    """把 detected_units 回填到 chart_skeleton 的每个 series。"""
    sk = table.get("chart_skeleton")
    if not isinstance(sk, dict):
        return
    headers = table.get("headers") or []
    labels = table.get("header_labels") or headers
    for si, s in enumerate(sk.get("series") or []):
        if not isinstance(s, dict):
            continue
        if not s.get("unit"):
            # 用 label 反查 header → unit
            for h, u in units.items():
                hi = headers.index(h) if h in headers else -1
                if hi >= 0 and hi < len(labels) and labels[hi] == s.get("label"):
                    s["unit"] = u
                    break


def main() -> int:
    ap = argparse.ArgumentParser(description="解析数据表并输出带来源锚点的 <stem>_table.json")
    ap.add_argument("--input", required=True, help="输入文件（CSV/TSV/XLSX/JSON）")
    ap.add_argument("-o", "--output", required=True, help="输出目录")
    args = ap.parse_args()

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"[FAIL] 输入文件不存在: {in_path}")
        return 2
    if not in_path.is_file():
        print(f"[FAIL] 输入不是文件: {in_path}")
        return 2

    out_dir = Path(args.output)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"[FAIL] 无法创建输出目录: {e}")
        return 2

    try:
        info = parse_file(in_path, out_dir)
    except Exception as e:
        print(f"[FAIL] 解析异常（数据格式非法）: {type(e).__name__}: {e}")
        return 1

    out_file = out_dir / f"{in_path.stem}_table.json"
    try:
        out_file.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        print(f"[FAIL] 写入失败: {e}")
        return 2

    if info.get("kind") in ("table", "table_collection"):
        n_rows = info.get("row_count")
        if info.get("kind") == "table_collection":
            n_rows = sum(t.get("row_count", 0) for t in info.get("sheets", []))
        n_series = len(info.get("chart_skeleton", {}).get("series", [])) if info.get("kind") == "table" else 0
        print(f"[PASS] 表解析完成: {json.dumps({'kind': info.get('kind'), 'source_name': info.get('source_name'), 'row_count': n_rows, 'series': n_series, 'out': str(out_file)}, ensure_ascii=False)}")
        return 0
    if info.get("kind") == "json_non_tabular":
        print(f"[PASS] JSON 已解析但非表结构: {info.get('error')} -> {out_file}")
        return 0
    print(f"[FAIL] {info.get('error', '未知错误')} -> {out_file}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
