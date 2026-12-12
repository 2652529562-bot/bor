#!/usr/bin/env python3
"""可复用评分器：对一份「论文转学术 PPT」产物按 6 维评分表量化打分（仅标准库）。

用途（增益可验证性 / 创新证据 / 生态贡献）：
  1. 对基础 Agent 产物打分 → baseline_score
  2. 对本 Skill 产物打分 → skill_score
  3. 增益 = skill_score - baseline_score，同输入、同模板、同版本公平对照。

用法:
  python scripts/compare_gain.py --result /path/result.json \
      [--pptx /path/deck.pptx] [--notes /path/slides.md] [--case /input/case.json]

退出码: 0=正常; 2=文件读取错误。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 6 维评分表（与 references/scoring-rubric.md 对齐，满分 100）
DIMENSIONS = [
    ("mainline",        "主线成立（页序沿背景→方法→结果→讨论→结论）", 20),
    ("one_claim",       "一页一主张（标题=主张，要点2-4条短语化）", 20),
    ("evidence",        "证据可回溯（每页回链图/表/章节/页码+quote）", 20),
    ("notes",           "讲解备注分离（过渡+解读+Q&A，不照念）", 10),
    ("template",        "模板合规（占位符/母版/配色/无溢出）", 15),
    ("render",          "可编辑+可渲染（PPTX可编辑，PDF不崩版）", 15),
]


def load_json(path: str | None) -> dict | None:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        print(f"[WARN] 文件不存在，跳过: {path}")
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"[WARN] JSON 解析失败: {path}: {exc}")
        return None


def score_result(result: dict | None, pptx_ok: bool | None, notes_ok: bool | None) -> dict:
    scores = {}
    if not result or not isinstance(result, dict):
        return {k: 0 for k, _, _ in DIMENSIONS}

    res = result.get("result", {})
    evidence = result.get("evidence", [])
    uncertainty = result.get("uncertainty", {})
    slides = res.get("slides", []) if isinstance(res, dict) else []

    # 主线：narrative_outline 六要素
    no = res.get("narrative_outline", {}) if isinstance(res, dict) else {}
    no_keys = ["research_question", "background_gap", "methods", "key_evidence", "conclusions", "limitations"]
    scores["mainline"] = round(20 * sum(1 for k in no_keys if no.get(k)) / len(no_keys), 1)

    # 一页一主张：标题/主张/要点
    if slides:
        ok = 0
        for s in slides:
            if not isinstance(s, dict):
                continue
            pts = s.get("key_points") or []
            if s.get("title") and s.get("claim") and 2 <= len(pts) <= 4:
                ok += 1
        scores["one_claim"] = round(20 * ok / len(slides), 1)
    else:
        scores["one_claim"] = 0

    # 证据可回溯：evidence 有 anchor，且 slides 引用 evidence_refs
    if evidence:
        anchored = sum(1 for e in evidence if isinstance(e, dict)
                       and isinstance(e.get("anchor"), dict)
                       and (e["anchor"].get("page") is not None or e["anchor"].get("section")))
        refs = sum(1 for s in slides if isinstance(s, dict) and (s.get("evidence_refs")))
        scores["evidence"] = round(20 * (anchored / len(evidence)) * (0.5 + 0.5 * (refs / len(slides) if slides else 1)), 1)
    else:
        scores["evidence"] = 0

    # 讲解备注分离：有 speaker_notes 且非空
    if slides:
        noted = sum(1 for s in slides if isinstance(s, dict) and (s.get("speaker_notes") or "").strip())
        scores["notes"] = round(10 * noted / len(slides), 1)
    else:
        scores["notes"] = 0

    # 模板合规：有 layout_ref 且 deck_file 存在
    if slides:
        layout_ok = sum(1 for s in slides if isinstance(s, dict) and s.get("layout_ref"))
        scores["template"] = round(15 * (layout_ok / len(slides)) * (0.7 + 0.3 * (1 if res.get("deck_file") else 0)), 1)
    else:
        scores["template"] = 0

    # 可编辑+可渲染：deck_file + render_file 声明 + 实体 PPTX 核验（防字符串骗分）
    declared = bool(res.get("deck_file")) and bool(res.get("render_file"))
    if pptx_ok is True:
        scores["render"] = 15.0 if declared else 7.5
    elif pptx_ok is None:
        scores["render"] = 7.5 if declared else 0  # 未核验实体 PPTX，封顶 7.5
    else:
        scores["render"] = 0

    return scores


def main() -> int:
    ap = argparse.ArgumentParser(description="按 6 维评分表量化论文转 PPT 产物，并计算 baseline→skill 增益")
    ap.add_argument("--result", help="Skill 产物的 result.json 路径")
    ap.add_argument("--pptx", help="Skill 产物的 deck.pptx 路径（可选，校验实体文件）")
    ap.add_argument("--notes", help="Skill 产物的 slides.md 路径（可选）")
    ap.add_argument("--baseline-result", help="基础 Agent 产物的 result.json 路径（提供后计算增益 Δ）")
    ap.add_argument("--baseline-pptx", help="基础 Agent 产物的 deck.pptx 路径（可选）")
    ap.add_argument("--json", help="可选：将增益报告落盘到该 JSON 路径")
    ap.add_argument("--case", help="case.json 路径（可选）")
    args = ap.parse_args()

    def _pptx_ok(p):
        if not p:
            return None
        path = Path(p)
        return path.exists() and path.stat().st_size > 0

    skill_result = load_json(args.result)
    skill_scores = score_result(skill_result, _pptx_ok(args.pptx), None)
    skill_total = round(sum(skill_scores.values()), 1)

    baseline_scores = None
    baseline_total = None
    delta = None
    if args.baseline_result:
        base_result = load_json(args.baseline_result)
        baseline_scores = score_result(base_result, _pptx_ok(args.baseline_pptx), None)
        baseline_total = round(sum(baseline_scores.values()), 1)
        delta = {k: round(skill_scores[k] - baseline_scores[k], 1) for k, _, _ in DIMENSIONS}

    print("维度评分（满分 100）:")
    for key, label, full in DIMENSIONS:
        bar = "█" * int(skill_scores[key] / full * 20)
        line = f"  {label:<40} {skill_scores[key]:>5.1f}/{full}  {bar}"
        if delta is not None:
            d = delta[key]
            line += f"  Δ{'+' if d >= 0 else ''}{d:.1f}"
        print(line)
    print(f"  总计: {skill_total}/100", end="")
    if baseline_total is not None:
        print(f"  | 基础 Agent: {baseline_total}/100  | 增益 Δ: {skill_total - baseline_total:+.1f}", end="")
    print()

    if args.json:
        out = {
            "skill_score": skill_total,
            "skill_dims": skill_scores,
            "baseline_score": baseline_total,
            "baseline_dims": baseline_scores,
            "delta": delta,
            "gain": round(skill_total - baseline_total, 1) if baseline_total is not None else None,
            "note": "公平对照需同输入/同模板/同版本；本报告仅来自产物文件，非平台实测。",
        }
        Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[PASS] 增益报告已落盘: {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
