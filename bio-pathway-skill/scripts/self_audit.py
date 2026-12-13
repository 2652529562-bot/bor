#!/usr/bin/env python3
"""Non-scoring advisory QA audit for scientific-diagram artifacts.

This tool reports concrete checks and findings. It is not the organizer's rubric,
does not predict the benchmark score, and never emits a percentage or score.
"""
from __future__ import annotations
import argparse, json, xml.etree.ElementTree as ET
from pathlib import Path

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--result", required=True)
    ap.add_argument("--svg", required=True)
    ap.add_argument("--export-report")
    ap.add_argument("--preservation-report")
    args = ap.parse_args()
    findings, passed, unverified = [], [], []
    rp, sp = Path(args.result), Path(args.svg)
    if not rp.is_file():
        findings.append("result.json missing")
    if not sp.is_file():
        findings.append("editable SVG missing")
    if findings:
        print("[QA] REVIEW REQUIRED")
        for f in findings: print(" -", f)
        return 0  # missing or malformed artifacts are reported, never a hard gate
    try:
        data = json.loads(rp.read_text(encoding="utf-8"))
        res = data.get("result") or {}
        root = ET.parse(sp).getroot()
    except Exception as exc:
        print(f"[QA] REVIEW REQUIRED: cannot parse artifact: {type(exc).__name__}: {exc}")
        return 0  # missing or malformed artifacts are reported, never a hard gate

    ids = [el.attrib["id"] for el in root.iter() if el.attrib.get("id")]
    texts = [el for el in root.iter() if el.tag.split("}")[-1] == "text" and "".join(el.itertext()).strip()]
    groups = [el for el in root.iter() if el.tag.split("}")[-1] == "g" and el.attrib.get("id")]
    if len(ids) == len(set(ids)): passed.append("SVG element IDs are unique")
    else: findings.append("SVG has duplicate element IDs")
    if texts: passed.append(f"editable SVG text elements present ({len(texts)})")
    else: findings.append("SVG contains no selectable text elements")
    if groups: passed.append(f"SVG layer groups present ({len(groups)})")
    else: findings.append("SVG has no identified layer groups")

    entities = res.get("entities") or []
    relationships = res.get("relationships") or []
    eids = {e.get("entity_id") for e in entities if isinstance(e, dict)}
    dangling = [r.get("rel_id") for r in relationships if isinstance(r, dict)
                and (r.get("from") not in eids or r.get("to") not in eids)]
    if dangling: findings.append(f"dangling relationship endpoints: {dangling}")
    else: passed.append(f"relationship endpoints resolve ({len(relationships)} edges)")
    bad_semantics = []
    for r in relationships:
        if not isinstance(r, dict): continue
        if r.get("rel_type") == "activation" and r.get("direction") != "A->B":
            bad_semantics.append(r.get("rel_id"))
        if r.get("rel_type") == "inhibition" and r.get("direction") != "A-|B":
            bad_semantics.append(r.get("rel_id"))
    if bad_semantics: findings.append(f"activation/inhibition direction mismatch: {bad_semantics}")
    else: passed.append("activation/inhibition direction fields are consistent")

    for item in entities + relationships:
        if isinstance(item, dict) and not item.get("source_ref"):
            findings.append(f"missing source_ref: {item.get('entity_id') or item.get('rel_id')}")
    if not any("missing source_ref" in x for x in findings):
        passed.append("all listed entities/edges have source_ref")

    if args.export_report:
        ep = Path(args.export_report)
        if not ep.is_file():
            findings.append("export report missing")
        else:
            try:
                report = json.loads(ep.read_text(encoding="utf-8"))
                for key in ("png", "pdf"):
                    if report.get(key): passed.append(f"{key.upper()} export file recorded")
                    else: findings.append(f"{key.upper()} export not verified")
                if report.get("audit", {}).get("warnings"):
                    for item in report["audit"]["warnings"]:
                        if "not verified" in item.lower() or "not_verified" in item.lower():
                            unverified.append("SVG export audit: " + item)
                        else:
                            findings.append("SVG export audit: " + item)
            except Exception as exc:
                findings.append(f"cannot parse export report: {exc}")
    if args.preservation_report:
        pp = Path(args.preservation_report)
        if not pp.is_file():
            findings.append("preservation report missing")
        else:
            try:
                pr = json.loads(pp.read_text(encoding="utf-8")).get("preservation", {})
                if pr.get("preservation_status") == "PASS":
                    passed.append("source SVG IDs/groups/defs preserved")
                else:
                    findings.append(f"source preservation requires review: removed_ids={pr.get('removed_ids')}, removed_groups={pr.get('removed_group_ids')}")
            except Exception as exc:
                findings.append(f"cannot parse preservation report: {exc}")

    print("[QA] PASS" if not findings else "[QA] REVIEW REQUIRED")
    for x in passed: print(" [PASS]", x)
    for x in unverified: print(" [NOT VERIFIED]", x)
    for x in findings: print(" [CHECK]", x)
    print("Note: structural QA is not scientific peer review and is not an organizer score.")
    return 0  # advisory findings never act as a hard delivery gate

if __name__ == "__main__":
    raise SystemExit(main())
