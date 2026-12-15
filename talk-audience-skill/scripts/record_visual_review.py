#!/usr/bin/env python3
"""Record an Agent's hash-bound visual-inspection attestation after real image review.

This command validates checklist completeness and artifact hashes. It cannot and does not
certify scientific correctness, aesthetic quality, or that a model actually inspected images.
"""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from datetime import datetime, timezone
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--reviewer", default="Skill Agent (visual inspection attestation)")
    args = ap.parse_args()
    out = args.out_dir.resolve()
    result_path = out / "result.json"
    audit_path = out / "render_audit.json"
    checklist_path = out / "preview" / "visual_review.md"
    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        text = checklist_path.read_text(encoding="utf-8")
        if result.get("status") in ("failed", "partial") or audit.get("verdict") == "FAIL":
            raise ValueError("Visual review cannot close a failed/partial run; repair and rerun the pipeline first.")
        if not result.get("core_visual_audit_complete"):
            raise ValueError("Core rendered audit is incomplete; visual review cannot be recorded as complete.")
        if "PENDING" in text or re.search(r"^- \[ \]", text, re.M):
            raise ValueError("Checklist still contains unchecked slides or PENDING notes.")
        pngs = sorted((out / "preview").glob("slide-*.png"))
        entries = re.findall(r"^- \[x\] Slide (\d+) \| file=([^ |]+) \| sha256=([0-9a-f]{64})$", text, re.M)
        if len(entries) != len(pngs) or not pngs:
            raise ValueError(f"Checked entries ({len(entries)}) do not match rendered PNG count ({len(pngs)}).")
        reviewed = []
        for expected_idx, (idx, filename, expected_sha), png in zip(range(1, len(pngs) + 1), entries, pngs):
            actual_sha = hashlib.sha256(png.read_bytes()).hexdigest()
            if int(idx) != expected_idx or filename != png.name or expected_sha != actual_sha:
                raise ValueError(f"Slide {expected_idx} checklist does not match the current rendered PNG/hash.")
            reviewed.append({"slide": expected_idx, "png": str(png), "sha256": actual_sha})
        defects = text.split("## Defects found and repairs made", 1)[1].split("## Remaining limitations", 1)[0].strip()
        limitations = text.split("## Remaining limitations or unavailable checks", 1)[1].strip()
        receipt = {
            "schema_version": "1.0.0",
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "reviewer": args.reviewer,
            "attestation": "The reviewer marked every current rendered slide as inspected.",
            "scientific_correctness_certified": False,
            "automated_visual_correctness_certified": False,
            "slides": reviewed,
            "defects_and_repairs": defects,
            "remaining_limitations": limitations,
        }
        receipt_path = out / "preview" / "visual_review.json"
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["agent_visual_review"] = {
            "required": True,
            "completed": True,
            "checklist": str(checklist_path),
            "receipt": str(receipt_path),
            "slides_reviewed": len(reviewed),
            "note": "Inspection attestation bound to current PNG hashes; not automated scientific or visual correctness proof.",
        }
        result["visual_review"] = str(receipt_path)
        audit["agent_visual_review"] = result["agent_visual_review"]
        no_warnings = not any((result.get("warnings") or {}).values()) and not result.get("uncertainties")
        if (result.get("render_verdict") == "PASS" and result.get("visual_audit_complete")
                and result.get("contract_check", {}).get("all_verified") and no_warnings):
            result["status"] = "completed"
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "recorded", "slides_reviewed": len(reviewed), "receipt": str(receipt_path)}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(f"visual review error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
