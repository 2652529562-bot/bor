#!/usr/bin/env python3
"""Inventory SVG structure and compare source/output for source-preserving edits."""
from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path
import xml.etree.ElementTree as ET

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def local(tag: str) -> str:
    return tag.split("}")[-1]

def inventory(path: Path) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    ids, groups, defs, texts, images, external = [], [], [], [], [], []
    for el in root.iter():
        tag = local(el.tag)
        eid = el.attrib.get("id")
        if eid:
            ids.append(eid)
            if tag == "g": groups.append(eid)
            if tag == "defs": defs.append(eid)
        if tag == "text":
            value = "".join(el.itertext()).strip()
            if value: texts.append(value)
        if tag == "image":
            href = el.attrib.get("{http://www.w3.org/1999/xlink}href") or el.attrib.get("href")
            images.append(href or "")
            if href and re.match(r"^(https?:|file:|//)", href):
                external.append(href)
        for key, value in el.attrib.items():
            if key.lower() in ("href", "src") and re.match(r"^(https?:|file:|//)", value):
                external.append(value)
    duplicates = sorted({x for x in ids if ids.count(x) > 1})
    return {
        "path": str(path), "sha256": sha256(path),
        "root": {"tag": local(root.tag), "width": root.attrib.get("width"),
                 "height": root.attrib.get("height"), "viewBox": root.attrib.get("viewBox")},
        "element_count": sum(1 for _ in root.iter()),
        "id_count": len(ids), "ids": ids, "duplicate_ids": duplicates,
        "group_ids": groups, "defs_ids": defs, "text_count": len(texts),
        "texts": texts, "image_hrefs": images, "external_references": sorted(set(external)),
    }

def compare(before: dict, after: dict) -> dict:
    b, a = set(before["ids"]), set(after["ids"])
    bg, ag = set(before["group_ids"]), set(after["group_ids"])
    bd, ad = set(before["defs_ids"]), set(after["defs_ids"])
    return {
        "source_sha256": before["sha256"], "output_sha256": after["sha256"],
        "source_ids": len(b), "output_ids": len(a),
        "retained_ids": sorted(b & a), "removed_ids": sorted(b - a),
        "added_ids": sorted(a - b),
        "retained_group_ids": sorted(bg & ag), "removed_group_ids": sorted(bg - ag),
        "retained_defs_ids": sorted(bd & ad), "removed_defs_ids": sorted(bd - ad),
        "source_text_count": before["text_count"], "output_text_count": after["text_count"],
        "source_viewBox": before["root"]["viewBox"], "output_viewBox": after["root"]["viewBox"],
        "duplicate_ids": after["duplicate_ids"],
        "preservation_status": "PASS" if not (b-a or bg-ag or bd-ad or after["duplicate_ids"]) else "WARN",
        "note": "ID retention is a structural check only; inspect changed geometry and rendered output separately."
    }

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("svg")
    ap.add_argument("--compare", help="optional original SVG to compare against")
    ap.add_argument("-o", "--output", help="write JSON report")
    args = ap.parse_args()
    p = Path(args.svg)
    if not p.is_file():
        ap.error(f"SVG not found: {p}")
    current = inventory(p)
    report = {"inventory": current}
    if args.compare:
        src = Path(args.compare)
        if not src.is_file():
            ap.error(f"comparison SVG not found: {src}")
        report["preservation"] = compare(inventory(src), current)
    out = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        op = Path(args.output); op.parent.mkdir(parents=True, exist_ok=True); op.write_text(out, encoding="utf-8")
    print(out)
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
