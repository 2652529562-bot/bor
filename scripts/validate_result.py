#!/usr/bin/env python3
"""result.json 深度结构与语义闭环校验器（仅标准库，Python 3.9+）。

校验项：
1. JSON 可解析性、顶层封套字段、case_id 一致性、status/status_reason 规则；
2. narrative_outline 五段式完整性及 key_evidence 证据引用闭环；
3. slides 数组一页一主张结构、要点数量（2-4条）、role 合法性、evidence_refs 闭环；
4. evidence 数组 ID 唯一性、kind（reported/inferred）推理依赖闭环、anchor 必填检查；
5. uncertainty 四分类完整性及 inferred 证据同步检查；
6. output_contract 强契约字段全覆盖检查。

用法:
  python scripts/validate_result.py /app/output/result.json [--case /input/case.json]

退出码: 0=通过（含警告）; 1=存在错误; 2=用法/文件读取错误。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ALLOWED_STATUS = {"success", "partial", "failed", "stuck"}
ALLOWED_KIND = {"reported", "inferred"}
ALLOWED_ROLE = {"title", "background", "method", "result", "discussion", "conclusion"}
UNCERTAINTY_KEYS = ("not_reported", "uncertain", "inferred", "conflicts")
ENVELOPE_KEYS = (
    "case_id",
    "status",
    "status_reason",
    "result",
    "evidence",
    "uncertainty",
    "sources",
    "change_record",
)
NARRATIVE_KEYS = (
    "research_question",
    "background_gap",
    "methods",
    "key_evidence",
    "conclusions",
    "limitations",
)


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
    ap = argparse.ArgumentParser(description="校验论文转 PPT 的 result.json 结构与语义闭环")
    ap.add_argument("result", help="result.json 路径")
    ap.add_argument("--case", help="case.json 路径（可选）")
    args = ap.parse_args()

    errors: list[str] = []
    warnings: list[str] = []

    result = load_json(args.result)
    if not isinstance(result, dict):
        print("[FAIL] result.json 顶层必须是 JSON 对象")
        return 1

    # 1. 顶层封套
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
        errors.append(f"status 非法: {status!r}（允许: {sorted(ALLOWED_STATUS)}）")
    if status != "success" and not str(result.get("status_reason") or "").strip():
        errors.append("status != 'success' 时 status_reason 必须非空")

    # 2. 先收集 evidence 集合以便做闭环核验
    evidence = result.get("evidence")
    defined_eids: set[str] = set()
    inferred_eids: set[str] = set()
    if not isinstance(evidence, list):
        errors.append("evidence 必须是数组")
    else:
        if status == "success" and len(evidence) == 0:
            errors.append("status == 'success' 时 evidence 数组不能为空")
        for i, ev in enumerate(evidence):
            if not isinstance(ev, dict):
                errors.append(f"evidence[{i}] 必须是对象")
                continue
            eid = ev.get("evidence_id")
            if not isinstance(eid, str) or not eid.strip():
                errors.append(f"evidence[{i}] 缺少有效 evidence_id")
            elif eid in defined_eids:
                errors.append(f"evidence_id 重复: {eid}")
            else:
                defined_eids.add(eid)

            if not str(ev.get("claim") or "").strip():
                errors.append(f"evidence[{i}] ({eid}) 缺少 claim")

            kind = ev.get("kind")
            if kind not in ALLOWED_KIND:
                errors.append(f"evidence[{i}] ({eid}) kind 非法: {kind!r}")
            elif kind == "inferred":
                inferred_eids.add(str(eid))
                deps = ev.get("depends_on")
                if not isinstance(deps, list) or len(deps) == 0:
                    errors.append(f"evidence[{i}] ({eid}) kind=inferred 时 depends_on 必须为非空数组")
                if not str(ev.get("reasoning") or "").strip():
                    errors.append(f"evidence[{i}] ({eid}) kind=inferred 时 reasoning 必须非空")

            anchor = ev.get("anchor")
            if not isinstance(anchor, dict) or (anchor.get("page") is None and not str(anchor.get("section") or "").strip()):
                errors.append(f"evidence[{i}] ({eid}) anchor 至少需要 page 或 section")

        # 二次检查 inferred depends_on 引用有效性
        for i, ev in enumerate(evidence):
            if isinstance(ev, dict) and ev.get("kind") == "inferred":
                eid = ev.get("evidence_id")
                for dep in ev.get("depends_on") or []:
                    if dep not in defined_eids:
                        errors.append(f"evidence[{i}] ({eid}) depends_on 引用了不存在的 ID: {dep!r}")
                    elif dep == eid:
                        errors.append(f"evidence[{i}] ({eid}) depends_on 不能自引用")

    # 3. result 内层检查
    res = result.get("result")
    if not isinstance(res, dict):
        errors.append("result 必须是对象")
    else:
        task_type = res.get("task_type")
        if task_type != "paper_to_ppt":
            warnings.append(f"result.task_type 应为 'paper_to_ppt'，当前为 {task_type!r}")

        no = res.get("narrative_outline")
        if not isinstance(no, dict):
            errors.append("result.narrative_outline 必须是对象")
        else:
            for k in NARRATIVE_KEYS:
                if k not in no or not no.get(k):
                    warnings.append(f"narrative_outline 缺少或为空: {k}")
            ke_list = no.get("key_evidence")
            if isinstance(ke_list, list):
                for j, ke in enumerate(ke_list):
                    if isinstance(ke, dict):
                        for eref in ke.get("evidence_refs") or []:
                            if eref not in defined_eids:
                                errors.append(f"narrative_outline.key_evidence[{j}] 引用了不存在的证据 ID: {eref!r}")

        slides = res.get("slides")
        if not isinstance(slides, list):
            errors.append("result.slides 必须是数组")
        else:
            if status == "success" and len(slides) == 0:
                errors.append("status == 'success' 时 result.slides 不能为空")

            max_slides = None
            if isinstance(case, dict) and isinstance(case.get("max_slides"), int):
                max_slides = case["max_slides"]
            elif isinstance(res.get("max_slides"), int):
                max_slides = res["max_slides"]
            if max_slides is not None and len(slides) > max_slides:
                errors.append(f"页数超出上限: 当前 {len(slides)} 页 > max_slides={max_slides}")

            seen_slide: set[str] = set()
            cited_in_slides: set[str] = set()
            for i, s in enumerate(slides):
                if not isinstance(s, dict):
                    errors.append(f"slides[{i}] 必须是对象")
                    continue
                sid = s.get("slide_id")
                if not isinstance(sid, str) or not sid.strip():
                    errors.append(f"slides[{i}] 缺少有效 slide_id")
                elif sid in seen_slide:
                    errors.append(f"slide_id 重复: {sid}")
                else:
                    seen_slide.add(sid)

                for k in ("title", "claim", "speaker_notes"):
                    if not str(s.get(k) or "").strip():
                        errors.append(f"slides[{i}] ({sid}) 缺少非空字段: {k}")

                role = s.get("role")
                if role is not None and role not in ALLOWED_ROLE:
                    errors.append(f"slides[{i}] ({sid}) role 非法: {role!r}")

                kps = s.get("key_points")
                if not isinstance(kps, list):
                    errors.append(f"slides[{i}] ({sid}) key_points 必须是数组")
                elif role != "title" and not (2 <= len(kps) <= 4):
                    warnings.append(f"slides[{i}] ({sid}) key_points 数量为 {len(kps)}（推荐 2–4 条）")

                erefs = s.get("evidence_refs")
                if not isinstance(erefs, list):
                    errors.append(f"slides[{i}] ({sid}) evidence_refs 必须是数组")
                else:
                    if len(erefs) == 0 and role != "title":
                        warnings.append(f"slides[{i}] ({sid}) evidence_refs 为空，缺少证据锚定")
                    for eref in erefs:
                        if eref not in defined_eids:
                            errors.append(f"slides[{i}] ({sid}) 引用了不存在的证据 ID: {eref!r}")
                        else:
                            cited_in_slides.add(eref)

            unused_eids = sorted(defined_eids - cited_in_slides)
            if unused_eids:
                warnings.append(f"evidence 中存在未被任何 slide 引用的条目: {', '.join(unused_eids)}")

        if not str(res.get("deck_file") or "").strip():
            warnings.append("result.deck_file 未填")

    # 4. uncertainty 四分类检查
    unc = result.get("uncertainty")
    if not isinstance(unc, dict):
        errors.append("uncertainty 必须是对象")
    else:
        for k in UNCERTAINTY_KEYS:
            if k not in unc:
                errors.append(f"uncertainty 缺少分类: {k}")
            elif not isinstance(unc[k], list):
                errors.append(f"uncertainty.{k} 必须是数组")
        if inferred_eids and isinstance(unc.get("inferred"), list) and len(unc["inferred"]) == 0:
            warnings.append(f"存在 inferred 证据 ({', '.join(sorted(inferred_eids))})，建议在 uncertainty.inferred 中同步汇总")

    # 5. output_contract 强约束检查
    if isinstance(case, dict):
        oc = case.get("output_contract")
        if isinstance(oc, dict):
            for f in oc:
                if f not in res and f not in result:
                    errors.append(f"缺少 output_contract 声明字段: {f}")

    for k in ("sources", "change_record"):
        if not isinstance(result.get(k), list):
            errors.append(f"{k} 必须是数组")

    for e in errors:
        print(f"[FAIL] {e}")
    for w in warnings:
        print(f"[WARN] {w}")

    if errors:
        print(f"\n校验失败: {len(errors)} 个错误, {len(warnings)} 个警告")
        return 1
    print(f"[PASS] result.json 结构与证据闭环校验通过（{len(warnings)} 个警告）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
