#!/usr/bin/env python3
"""result.json 结构校验器（论文转学术 PPT，仅标准库，Python 3.9+）。

校验：JSON 可解析、顶层封套、case_id、status、narrative_outline、slides（一页一主张）、
evidence（锚点/kind）、uncertainty 四分类、output_contract 字段。

用法:
  python scripts/validate_result.py /app/output/result.json [--case /input/case.json]

退出码: 0=通过（含警告）; 1=有错误; 2=用法/文件读取错误。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ALLOWED_STATUS = {"success", "partial", "failed", "stuck"}
ALLOWED_KIND = {"reported", "inferred"}
ALLOWED_ROLE = {"background", "method", "result", "discussion", "conclusion"}
UNCERTAINTY_KEYS = ("not_reported", "uncertain", "inferred", "conflicts")
ENVELOPE_KEYS = ("case_id", "status", "status_reason", "result",
                 "evidence", "uncertainty", "sources", "change_record")
NARRATIVE_KEYS = ("research_question", "background_gap", "methods",
                  "key_evidence", "conclusions", "limitations")
SLIDE_KEYS = ("slide_id", "title", "claim", "key_points",
              "figures_tables_refs", "evidence_refs", "speaker_notes", "layout_ref", "role")


def load_json(path: str):
    p = Path(path)
    if not p.exists():
        print(f"[FAIL] 文件不存在: {path}")
        sys.exit(2)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[FAIL] JSON 解析失败: {path}: {exc}")
        sys.exit(2)


def main() -> int:
    ap = argparse.ArgumentParser(description="校验论文转 PPT 的 result.json 结构")
    ap.add_argument("result", help="result.json 路径")
    ap.add_argument("--case", help="case.json 路径（可选）")
    args = ap.parse_args()

    errors: list[str] = []
    warnings: list[str] = []

    result = load_json(args.result)
    if not isinstance(result, dict):
        print("[FAIL] result.json 顶层必须是对象")
        return 1

    missing = [k for k in ENVELOPE_KEYS if k not in result]
    if missing:
        errors.append(f"缺少顶层字段: {', '.join(missing)}")

    case_id = result.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        errors.append("case_id 必须为非空字符串")

    case = None
    if args.case:
        case = load_json(args.case)
        if isinstance(case, dict):
            ref = case.get("case_id")
            if ref and case_id != ref:
                errors.append(f"case_id 不一致: result={case_id!r} vs case={ref!r}")

    status = result.get("status")
    if status not in ALLOWED_STATUS:
        errors.append(f"status 非法: {status!r}")
    if status != "success" and not result.get("status_reason"):
        errors.append("status != success 时 status_reason 必须非空")

    # result 内层
    res = result.get("result")
    if not isinstance(res, dict):
        errors.append("result 必须是对象")
    else:
        task_type = res.get("task_type")
        if task_type != "paper_to_ppt":
            warnings.append(f"task_type 应为 paper_to_ppt，当前 {task_type!r}")
        no = res.get("narrative_outline")
        if not isinstance(no, dict):
            errors.append("result.narrative_outline 必须是对象")
        else:
            for k in NARRATIVE_KEYS:
                if k not in no:
                    warnings.append(f"narrative_outline 缺少字段: {k}")
        slides = res.get("slides")
        if not isinstance(slides, list):
            errors.append("result.slides 必须是数组")
        else:
            seen_slide = set()
            for i, s in enumerate(slides):
                if not isinstance(s, dict):
                    errors.append(f"slides[{i}] 必须是对象"); continue
                sid = s.get("slide_id")
                if not sid:
                    errors.append(f"slides[{i}] 缺少 slide_id")
                elif sid in seen_slide:
                    errors.append(f"slide_id 重复: {sid}")
                else:
                    seen_slide.add(sid)
                for k in ("title", "claim", "speaker_notes"):
                    if not s.get(k):
                        errors.append(f"slides[{i}] ({sid}) 缺少 {k}")
                role = s.get("role")
                if role is not None and role not in ALLOWED_ROLE:
                    errors.append(f"slides[{i}] ({sid}) role 非法: {role!r}")
        if not res.get("deck_file"):
            warnings.append("result.deck_file 未填")

    # evidence
    evidence = result.get("evidence")
    if not isinstance(evidence, list):
        errors.append("evidence 必须是数组")
    else:
        seen = set()
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{i}] 必须是对象"); continue
            eid = ev.get("evidence_id")
            if not eid:
                errors.append(f"evidence[{i}] 缺少 evidence_id")
            elif eid in seen:
                errors.append(f"evidence_id 重复: {eid}")
            else:
                seen.add(eid)
            kind = ev.get("kind")
            if kind not in ALLOWED_KIND:
                errors.append(f"evidence[{i}] kind 非法: {kind!r}")
            if kind == "inferred" and (not ev.get("depends_on") or not ev.get("reasoning")):
                errors.append(f"evidence[{i}] ({eid}) inferred 缺少 depends_on/reasoning")
            anchor = ev.get("anchor")
            if not isinstance(anchor, dict) or (anchor.get("page") is None and not anchor.get("section")):
                errors.append(f"evidence[{i}] ({eid}) anchor 至少需要 page 或 section")

    # uncertainty
    unc = result.get("uncertainty")
    if not isinstance(unc, dict):
        errors.append("uncertainty 必须是对象")
    else:
        for k in UNCERTAINTY_KEYS:
            if k not in unc:
                errors.append(f"uncertainty 缺少分类: {k}")

    # output_contract
    if isinstance(case, dict):
        oc = case.get("output_contract")
        if isinstance(oc, dict):
            for f in oc:
                if f not in res:
                    errors.append(f"result 缺少 output_contract 字段: {f}")

    for k in ("sources", "change_record"):
        if not isinstance(result.get(k), list):
            errors.append(f"{k} 必须是数组")

    for e in errors:
        print(f"[FAIL] {e}")
    for w in warnings:
        print(f"[WARN] {w}")
    if errors:
        print(f"\n结果: {len(errors)} 个错误, {len(warnings)} 个警告")
        return 1
    print(f"[PASS] result.json 结构校验通过（{len(warnings)} 个警告）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
