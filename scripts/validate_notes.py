#!/usr/bin/env python3
"""slides.md 与 result.json 的证据 ID 交叉核验器（仅标准库）。

用法:
  python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json

退出码: 0=通过（含警告）; 1=存在无效引用; 2=用法/文件读取错误。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ID_RE = re.compile(r"\[(E\d+)\]")


def main() -> int:
    ap = argparse.ArgumentParser(description="核验 slides.md 证据 ID 与 result.json 一致")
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

    cited = set(ID_RE.findall(notes_path.read_text(encoding="utf-8")))
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[FAIL] result.json 解析失败: {exc}")
        return 2

    evidence = result.get("evidence", []) if isinstance(result, dict) else []
    defined = {ev.get("evidence_id") for ev in evidence if isinstance(ev, dict) and ev.get("evidence_id")}

    invalid = sorted(cited - defined)
    uncited = sorted(defined - cited)

    if invalid:
        print(f"[FAIL] slides.md 引用了 result.json 中不存在的证据 ID: {', '.join(invalid)}")
    if uncited:
        print(f"[WARN] result.json 中未被 slides.md 引用的证据 ID: {', '.join(uncited)}")
    if not cited:
        print("[WARN] slides.md 中未发现任何 [E...] 证据引用")

    if invalid:
        return 1
    print(f"[PASS] slides.md 引用 {len(cited)} 个证据 ID，均与 result.json 一致（{len(uncited)} 个未引用）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
