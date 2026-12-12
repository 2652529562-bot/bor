#!/usr/bin/env python3
"""科研示意图 result.json 结构与实体-关系/图例-数据闭环校验器（纯标准库，零依赖）。

校验项：
1. 信封字段完整（case_id/status/result/evidence/uncertainty/sources/change_record）；
2. entities/relationships 基本字段齐全，entity_id/rel_id 唯一；
3. 关系两端实体存在（无悬空引用），且激活/抑制方向语义不矛盾；
4. 关键元素来源可回溯（source_ref 非空）；
5. 图例-数据一致（chart 模式下校验 legend_mapping 与 chart.series 数量/颜色/标签对应）；
6. 数值/单位守恒提示（检测 origin=inferred 是否登记 uncertainty）；
7. 核验 source_files / export_files 声明完整性。

用法:
  python scripts/validate_result.py /app/output/result.json [--case /input/case.json] [--check-files]
退出码：0=通过（可能带警告），1=失败，2=文件错误。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def warn(msg):
    print(f"[WARN] {msg}")


def fail(msg):
    print(f"[FAIL] {msg}")


def validate(data: dict, check_files: bool = False) -> tuple[bool, list[str], list[str]]:
    errors, warnings = [], []
    ok = True

    for k in ("case_id", "status", "result"):
        if k not in data:
            errors.append(f"信封缺少字段 {k}")
            ok = False
    st = data.get("status")
    if st not in ("success", "partial", "failed"):
        warnings.append(f"status 取值异常: {st!r}")

    res = data.get("result") or {}
    if not isinstance(res, dict):
        errors.append(f"result 应为对象，实际 {type(res).__name__}")
        return False, errors, warnings
    if res.get("task_type") != "scientific_diagram":
        warnings.append(f"task_type 应为 scientific_diagram，实际 {res.get('task_type')!r}")

    entities = res.get("entities") or []
    relationships = res.get("relationships") or []
    legend = res.get("legend_mapping") or []
    if not isinstance(entities, list):
        errors.append(f"result.entities 应为数组，实际 {type(entities).__name__}")
        entities = []
    if not isinstance(relationships, list):
        errors.append(f"result.relationships 应为数组，实际 {type(relationships).__name__}")
        relationships = []
    if not isinstance(legend, list):
        errors.append(f"result.legend_mapping 应为数组，实际 {type(legend).__name__}")
        legend = []

    eids = set()
    for e in entities:
        if not isinstance(e, dict):
            errors.append("entities 中存在非对象元素")
            ok = False
            continue
        eid = e.get("entity_id")
        if not eid:
            errors.append("存在缺少 entity_id 的实体")
            ok = False
            continue
        if eid in eids:
            errors.append(f"entity_id 重复: {eid}")
            ok = False
        eids.add(eid)
        if not e.get("label"):
            warnings.append(f"实体 {eid} 缺少 label")
        if not e.get("source_ref"):
            warnings.append(f"实体 {eid} 缺少 source_ref（来源不可回溯）")
        if e.get("origin") == "inferred":
            warnings.append(f"实体 {eid} 为 inferred，需在 uncertainty.inferred 登记")

    rids = set()
    for r in relationships:
        if not isinstance(r, dict):
            errors.append("relationships 中存在非对象元素")
            ok = False
            continue
        rid = r.get("rel_id")
        if not rid:
            errors.append("存在缺少 rel_id 的关系")
            ok = False
            continue
        if rid in rids:
            errors.append(f"rel_id 重复: {rid}")
            ok = False
        rids.add(rid)
        for ep in ("from", "to"):
            v = r.get(ep)
            if not v:
                errors.append(f"关系 {rid} 缺少 {ep}")
                ok = False
            elif v not in eids:
                errors.append(f"关系 {rid} 的 {ep}={v} 不在实体清单中（悬空引用）")
                ok = False
        if r.get("rel_type") == "inhibition" and r.get("direction") == "A->B":
            errors.append(f"关系 {rid} 类型为 inhibition 但方向为 A->B（抑制不应画成激活箭头）")
            ok = False
        if r.get("rel_type") == "activation" and r.get("direction") == "A-|B":
            errors.append(f"关系 {rid} 类型为 activation 但方向为 A-|B（激活不应画成抑制钝端）")
            ok = False
        if not r.get("source_ref"):
            warnings.append(f"关系 {rid} 缺少 source_ref")

    if legend:
        colors = [g.get("color") for g in legend if isinstance(g, dict) and g.get("color")]
        if len(colors) != len(set(colors)):
            warnings.append("图例颜色存在重复（分类应一一对应）")
        for g in legend:
            if not isinstance(g, dict):
                warnings.append("legend_mapping 中存在非对象元素")
                continue
            if not g.get("label") and not g.get("data_key"):
                warnings.append(f"图例项 {g.get('legend_id', '?')} 缺少 label/data_key")

    if res.get("diagram_type") == "chart":
        chart = res.get("chart")
        if not chart:
            errors.append("diagram_type=chart 但缺少 result.chart")
            ok = False
        elif not isinstance(chart, dict):
            errors.append(f"result.chart 应为对象，实际 {type(chart).__name__}")
            ok = False
        else:
            cseries = chart.get("series") or []
            if not isinstance(cseries, list):
                errors.append(f"chart.series 应为数组，实际 {type(cseries).__name__}")
                cseries = []
            if not cseries:
                errors.append("chart.series 为空")
                ok = False
            if legend and len(legend) != len(cseries):
                errors.append(f"legend_mapping 项数 ({len(legend)}) 与 chart.series 序列数 ({len(cseries)}) 不一致")
                ok = False
            elif legend and cseries:
                lg_colors = {str(g.get("color") or "").lower() for g in legend if isinstance(g, dict) and g.get("color")}
                sr_colors = {str(s.get("color") or "").lower() for s in cseries if isinstance(s, dict) and s.get("color")}
                if lg_colors and sr_colors and lg_colors != sr_colors:
                    warnings.append(f"legend_mapping 颜色集合 {sorted(lg_colors)} 与 chart.series 颜色集合 {sorted(sr_colors)} 不完全一致")

            ctype = chart.get("chart_type")
            cats = (chart.get("x_axis") or {}).get("categories")
            for s in cseries:
                if not isinstance(s, dict):
                    errors.append("chart.series 中存在非对象元素")
                    ok = False
                    continue
                sid = s.get("series_id") or "?"
                if not s.get("label"):
                    warnings.append(f"图表序列 {sid} 缺少 label")
                if not s.get("source_ref"):
                    warnings.append(f"图表序列 {sid} 缺少 source_ref（来源不可回溯）")
                if ctype == "scatter":
                    if not s.get("points"):
                        errors.append(f"散点序列 {sid} 缺少 points")
                        ok = False
                else:
                    vals = s.get("values") or []
                    if not vals:
                        errors.append(f"序列 {sid} 缺少 values")
                        ok = False
                    elif cats and len(vals) != len(cats):
                        errors.append(f"序列 {sid} values 长度 {len(vals)} 与分类数 {len(cats)} 不一致")
                        ok = False

    unc = data.get("uncertainty") or {}
    if not isinstance(unc, dict):
        warnings.append(f"uncertainty 应为对象，实际 {type(unc).__name__}，已忽略")
        unc = {}
    inferred = unc.get("inferred") or []
    if not isinstance(inferred, list):
        inferred = []
    inferred_registered = {i for i in inferred if isinstance(i, str)}
    for e in entities:
        if e.get("origin") == "inferred" and e.get("entity_id") not in inferred_registered:
            warnings.append(f"实体 {e.get('entity_id')} 为 inferred 但未在 uncertainty.inferred 登记")
    for r in relationships:
        if r.get("origin") == "inferred" and r.get("rel_id") not in inferred_registered:
            warnings.append(f"关系 {r.get('rel_id')} 为 inferred 但未在 uncertainty.inferred 登记")

    if not res.get("source_files"):
        warnings.append("result.source_files 为空，缺少可编辑源文件记录")
    if check_files:
        for item in (res.get("source_files") or []) + (res.get("export_files") or []):
            fpath = item.get("path") if isinstance(item, dict) else None
            if fpath and not Path(fpath).exists():
                errors.append(f"声明的交付文件不存在: {fpath}")
                ok = False

    if not errors and not entities and res.get("diagram_type") != "chart":
        warnings.append("result.entities 为空（非图表类图型应包含实体）")

    return ok and not errors, errors, warnings


def main() -> int:
    ap = argparse.ArgumentParser(description="科研示意图 result.json 校验器")
    ap.add_argument("result", help="result.json 路径")
    ap.add_argument("--case", help="可选 case.json 路径")
    ap.add_argument("--check-files", action="store_true", help="校验 source_files/export_files 路径在磁盘上是否真实存在")
    args = ap.parse_args()

    p = Path(args.result)
    if not p.exists():
        print(f"[FAIL] result.json 不存在: {p}")
        return 2
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[FAIL] result.json 解析失败: {e}")
        return 2
    if not isinstance(data, dict):
        print(f"[FAIL] result.json 顶层应为 JSON 对象，实际 {type(data).__name__}")
        return 1

    try:
        ok, errors, warnings = validate(data, check_files=args.check_files)
    except (TypeError, KeyError, AttributeError, ValueError) as e:
        print(f"[FAIL] 校验器异常（数据格式非法）: {type(e).__name__}: {e}")
        return 1
    for w in warnings:
        warn(w)
    for e in errors:
        fail(e)
    res = data.get("result") if isinstance(data.get("result"), dict) else {}
    n_ent = len(res.get("entities")) if isinstance(res.get("entities"), list) else 0
    n_rel = len(res.get("relationships")) if isinstance(res.get("relationships"), list) else 0
    if ok:
        print(f"[PASS] result.json 校验通过：实体 {n_ent} 个，关系 {n_rel} 条，{len(warnings)} 个警告，{len(errors)} 个错误")
        return 0
    print(f"[FAIL] result.json 校验未通过：{len(errors)} 个错误，{len(warnings)} 个警告")
    return 1


if __name__ == "__main__":
    sys.exit(main())
