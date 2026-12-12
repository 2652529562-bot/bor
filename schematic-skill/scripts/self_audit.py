#!/usr/bin/env python3
"""科研示意图交付物量化自检打分器（100分制，纯标准库）：在最终交付前定位扣分短板。

用法:
  python scripts/self_audit.py --result /app/output/result.json --svg /app/output/diagram.svg [--export-report /app/work/export_report.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="科研示意图 100 分制量化自检器")
    ap.add_argument("--result", required=True, help="result.json 路径")
    ap.add_argument("--svg", required=True, help="diagram.svg 路径")
    ap.add_argument("--export-report", help="export_report.json 路径")
    args = ap.parse_args()

    rp = Path(args.result)
    sp = Path(args.svg)
    if not rp.exists() or not sp.exists():
        print("[FAIL] 缺少 result.json 或 diagram.svg，无法完成自评")
        return 2

    data = json.loads(rp.read_text(encoding="utf-8"))
    res = data.get("result") or {}
    svg_txt = sp.read_text(encoding="utf-8")
    root = ET.fromstring(svg_txt)

    score = 0
    findings: list[str] = []

    # 1. 实际效果 (40 分)
    eff = 0
    entities = res.get("entities") or []
    rels = res.get("relationships") or []
    is_chart = res.get("diagram_type") == "chart"
    if (entities and rels) or (is_chart and (res.get("chart") or {}).get("series")):
        eff += 15
    else:
        findings.append("[实际效果 -15] 缺少有效实体-关系或图表数据序列")

    # 来源回溯
    items = entities + rels if not is_chart else ((res.get("chart") or {}).get("series") or [])
    sourced = sum(1 for x in items if x.get("source_ref"))
    if items and sourced == len(items):
        eff += 15
    elif sourced > 0:
        eff += 8
        findings.append(f"[实际效果 -7] 仅 {sourced}/{len(items)} 项带 source_ref 来源锚点")
    else:
        findings.append("[实际效果 -15] 关键元素缺少 source_ref")

    if data.get("evidence") and data.get("sources"):
        eff += 10
    else:
        findings.append("[实际效果 -10] evidence 或 sources 列表不完整")
    score += eff

    # 2. 使用增益 (25 分)
    gain = 0
    text_cnt = sum(1 for el in root.iter() if el.tag.split("}")[-1] == "text" and "".join(el.itertext()).strip())
    layer_cnt = sum(1 for el in root.iter() if el.tag.split("}")[-1] == "g" and el.attrib.get("id"))
    if text_cnt > 0:
        gain += 10
    else:
        findings.append("[使用增益 -10] SVG 中无 <text> 元素（文字不可编辑）")
    if layer_cnt >= 2:
        gain += 10
    else:
        findings.append("[使用增益 -10] SVG 缺少分层 <g id='...'> 结构")
    if res.get("title"):
        gain += 5
    else:
        findings.append("[使用增益 -5] 缺少图标题 title")
    score += gain

    # 3. 创新增益 (15 分)
    innov = 10 if (layer_cnt >= 3 and text_cnt >= 3) else 5
    if (res.get("legend_mapping") or []) or any(el.tag.split("}")[-1] == "marker" for el in root.iter()):
        innov += 5
    score += innov

    # 4. 可靠体验 (10 分)
    rel_score = 0
    if args.export_report and Path(args.export_report).exists():
        rep = json.loads(Path(args.export_report).read_text(encoding="utf-8"))
        if rep.get("png") and rep.get("pdf"):
            rel_score += 7
        elif rep.get("png") or rep.get("pdf"):
            rel_score += 4
            findings.append("[可靠体验 -3] 仅导出 PNG 或 PDF 之一")
        else:
            findings.append("[可靠体验 -7] 未成功导出 PNG 与 PDF")
    else:
        findings.append("[可靠体验 -7] 未运行 export_diagram.py 导出验证")
    if isinstance(data.get("uncertainty"), dict) and isinstance(data.get("change_record"), list):
        rel_score += 3
    score += rel_score

    # 5. 生态贡献 (10 分)
    eco = 0
    if res.get("source_files") and res.get("export_files"):
        eco += 5
    else:
        findings.append("[生态贡献 -5] source_files/export_files 记录不完整")
    if data.get("status") in ("success", "partial"):
        eco += 5
    score += eco

    print(f"[AUDIT] 自检量化得分: {score}/100 (实际效果={eff}/40, 使用增益={gain}/25, 创新增益={innov}/15, 可靠体验={rel_score}/10, 生态贡献={eco}/10)")
    for f in findings:
        print(f"  - {f}")
    return 0  # 仅作参考告警，不设硬门槛


if __name__ == "__main__":
    sys.exit(main())
