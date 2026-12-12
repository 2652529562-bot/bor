#!/usr/bin/env python3
"""slides.md 与 result.json 的页序与证据 ID 双向交叉核验器（仅标准库）。

校验项：
1. slides.md 中所有 [E...] 引用均存在于 result.json 的 evidence 数组；
2. slides.md 中声明的页码标题（### S01 ...）与 result.json.result.slides 的 slide_id 列表一致；
3. 检查不存在未替换的占位符（如 {research_question}）。

用法:
  python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json

退出码: 0=通过（含警告）; 1=存在错误; 2=用法/文件读取错误。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ID_RE = re.compile(r"\[(E\d+)\]")
SLIDE_HDR_RE = re.compile(r"^###\s+(S\d+)\b", re.MULTILINE)
PLACEHOLDER_RE = re.compile(
    r"\{(?:research_question|background_gap|methods|conclusions|limitations|"
    r"key_evidence_summary|claim|role|layout_ref|页标题.*|要点[一二三四]?|Fig\.\s*1.*)\}|\[E00X\]"
)


def main() -> int:
    ap = argparse.ArgumentParser(description="核验 slides.md 与 result.json 的页序及证据 ID 一致性")
    ap.add_argument("--notes", required=True, help="slides.md 路径")
    ap.add_argument("--result", required=True, help="result.json 路径")
    args = ap.parse_args()

    notes_path = Path(args.notes)
    result_path = Path(args.result)
    if not notes_path.exists():
        print(f"[FAIL] 文件不存在: {args.notes}")
        return 2
    if not result_path.exists():
        print(f"[FAIL] 文件不存在: {args.result}")
        return 2

    try:
        notes_text = notes_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        print(f"[FAIL] slides.md 读取失败: {notes_path}: {exc}")
        return 2
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        print(f"[FAIL] result.json 解析失败: {exc}")
        return 2

    errors: list[str] = []
    warnings: list[str] = []

    # 1. 未替换模板占位符检查
    unfilled = sorted(set(PLACEHOLDER_RE.findall(notes_text)))
    if unfilled:
        errors.append(f"slides.md 存在未替换的模板占位符: {', '.join(unfilled)}")

    # 2. 证据 ID 交叉核验
    cited = set(ID_RE.findall(notes_text))
    evidence = result.get("evidence", []) if isinstance(result, dict) else []
    defined = {
        str(ev.get("evidence_id"))
        for ev in evidence
        if isinstance(ev, dict) and ev.get("evidence_id")
    }

    invalid = sorted(cited - defined)
    uncited = sorted(defined - cited)

    if invalid:
        errors.append(f"slides.md 引用了 result.json 中不存在的证据 ID: {', '.join(invalid)}")
    if uncited:
        warnings.append(f"result.json 中未被 slides.md 引用的证据 ID: {', '.join(uncited)}")
    if not cited and defined:
        warnings.append("slides.md 中未发现任何 [E...] 证据引用")

    # 3. 页级 ID 同步检查
    md_slides = SLIDE_HDR_RE.findall(notes_text)
    res_tmp = result.get("result", {}) if isinstance(result, dict) else {}
    res_obj = res_tmp if isinstance(res_tmp, dict) else {}
    json_slides = [
        s.get("slide_id")
        for s in (res_obj.get("slides") or [])
        if isinstance(s, dict) and s.get("slide_id")
    ]
    if json_slides and md_slides != json_slides:
        warnings.append(f"slides.md 页序 ({md_slides}) 与 result.json ({json_slides}) 不完全一致")

    for e in errors:
        print(f"[FAIL] {e}")
    for w in warnings:
        print(f"[WARN] {w}")

    if errors:
        return 1
    print(f"[PASS] slides.md 校验通过：引用 {len(cited)} 个有效证据 ID，覆盖 {len(md_slides)} 页（{len(warnings)} 个警告）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
