#!/usr/bin/env python3
"""One-command Build-First -> Render + Audit -> Result Assembly pipeline."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPTS_DIR = Path(__file__).resolve().parent


def _run(cmd: list[str]) -> tuple[int, str, str]:
    print(f"[RUN] {' '.join(cmd)}", flush=True)
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.stdout.strip():
        print(p.stdout.strip(), flush=True)
    if p.stderr.strip():
        print(p.stderr.strip(), file=sys.stderr, flush=True)
    return p.returncode, p.stdout, p.stderr


def _load_json(p: Optional[Path]) -> Optional[Dict[str, Any]]:
    if not p or not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _extract_contract_keys(oc: Any) -> List[str]:
    if isinstance(oc, list):
        return [str(k) for k in oc if isinstance(k, str)]
    if isinstance(oc, dict):
        if isinstance(oc.get("required"), list):
            return [str(k) for k in oc["required"]]
        if isinstance(oc.get("fields"), list):
            return [str(x["name"] if isinstance(x, dict) and x.get("name") else x) for x in oc["fields"]]
        if isinstance(oc.get("properties"), dict):
            return list(oc["properties"].keys())
    return []


def assemble_result(
    *,
    case_path: Optional[Path],
    plan_path: Path,
    pptx_out: Path,
    pdf_out: Path,
    preview_dir: Path,
    map_out: Path,
    notes_out: Path,
    audit_out: Path,
    intake_path: Optional[Path],
    extra_path: Optional[Path],
    result_out: Path,
    summary: str,
    render_rc: int,
) -> Dict[str, Any]:
    case_data = _load_json(case_path) or {}
    plan_data = _load_json(plan_path) or {}
    map_data = _load_json(map_out) or {}
    audit_data = _load_json(audit_out) or {}
    intake_data = _load_json(intake_path) or {}
    extra_data = _load_json(extra_path) or {}

    case_id = case_data.get("case_id") or case_data.get("id") or plan_data.get("input_id") or "unknown_case"
    slide_pngs = [str(p) for p in sorted(preview_dir.glob("slide-*.png"))] if preview_dir.is_dir() else []
    cs = preview_dir / "contact_sheet.png"
    contact_sheet = str(cs) if cs.is_file() else None

    uncertainties: List[Any] = []
    for sl in map_data.get("slides", []):
        if sl.get("uncertainty"):
            uncertainties.append({"slide": sl["page"], "id": sl["id"], "note": sl["uncertainty"]})
    for w in map_data.get("warnings", []):
        uncertainties.append({"source": "build_deck", "note": w})
    for w in audit_data.get("warnings", []):
        uncertainties.append({"source": "render_audit", "note": w})
    for e in audit_data.get("errors", []):
        uncertainties.append({"source": "render_audit_error", "note": e})

    status = "completed" if (pptx_out.is_file() and pdf_out.is_file() and render_rc == 0) else "partial"
    result: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "case_id": case_id,
        "status": status,
        "summary": summary,
        "editable_deck": str(pptx_out),
        "rendered_pdf": str(pdf_out) if pdf_out.is_file() else None,
        "slide_pngs": slide_pngs,
        "contact_sheet": contact_sheet,
        "slide_evidence_map": str(map_out) if map_out.is_file() else None,
        "speaker_notes": str(notes_out) if notes_out.is_file() else None,
        "render_audit": str(audit_out) if audit_out.is_file() else None,
        "template_preserved_intact": map_data.get("template_preserved_intact"),
        "slides_total": map_data.get("slides_total"),
        "timing": map_data.get("timing"),
        "source_hashes": intake_data.get("source_hashes"),
        "uncertainties": uncertainties,
    }
    aliases = {
        "pptx": result["editable_deck"],
        "output_pptx": result["editable_deck"],
        "pdf": result["rendered_pdf"],
        "output_pdf": result["rendered_pdf"],
        "evidence_map": result["slide_evidence_map"],
        "notes_md": result["speaker_notes"],
    }
    for k in _extract_contract_keys(case_data.get("output_contract")):
        if k not in result and k in aliases and aliases[k] is not None:
            result[k] = aliases[k]
    result.update(extra_data)

    contract_keys = _extract_contract_keys(case_data.get("output_contract"))
    missing = [k for k in contract_keys if k not in result or result[k] is None]
    result["contract_check"] = {
        "declared_contract_keys": contract_keys,
        "missing_contract_keys": missing,
        "all_verified": len(missing) == 0,
    }
    result_out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Build-First Audience & Duration Academic PPT Pipeline")
    ap.add_argument("--plan", required=True, help="slide_plan.json path")
    ap.add_argument("--out-dir", required=True, help="output directory (e.g. /app/output)")
    ap.add_argument("--work-dir", default=None, help="optional work directory containing intake_report.json")
    ap.add_argument("--case", default=None, help="optional /input/case.json")
    ap.add_argument("--name", default="presentation", help="PPTX filename stem")
    ap.add_argument("--dpi", type=int, default=150, help="PNG preview DPI")
    ap.add_argument("--summary", default="Audience- and duration-structured academic presentation with source-mapped evidence, complementary speaker notes, and rendered previews.")
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir = Path(args.work_dir).resolve() if args.work_dir else plan_path.parent

    pptx_out = out_dir / f"{args.name}.pptx"
    map_out = out_dir / "slide_evidence_map.json"
    notes_out = out_dir / "speaker_notes.md"
    preview_dir = out_dir / "preview"
    audit_out = out_dir / "render_audit.json"
    result_out = out_dir / "result.json"

    rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "build_deck.py"),
        "build", str(plan_path), str(pptx_out),
        "--out-map", str(map_out), "--out-notes", str(notes_out),
    ])
    if rc != 0 or not pptx_out.exists() or pptx_out.stat().st_size == 0:
        print(f"[FAIL] build_deck.py failed (rc={rc})")
        return rc or 1

    render_rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "render_and_audit.py"),
        str(pptx_out), str(preview_dir),
        "--dpi", str(args.dpi), "--map", str(map_out), "--out-report", str(audit_out),
    ])

    case_p = Path(args.case).resolve() if args.case else None
    intake_p = work_dir / "intake_report.json"
    extra_p = work_dir / "extra_fields.json"
    res = assemble_result(
        case_path=case_p,
        plan_path=plan_path,
        pptx_out=pptx_out,
        pdf_out=preview_dir / f"{args.name}.pdf",
        preview_dir=preview_dir,
        map_out=map_out,
        notes_out=notes_out,
        audit_out=audit_out,
        intake_path=intake_p if intake_p.is_file() else None,
        extra_path=extra_p if extra_p.is_file() else None,
        result_out=result_out,
        summary=args.summary,
        render_rc=render_rc,
    )
    print(f"[PASS] Pipeline complete: pptx={pptx_out} status={res['status']} (render_rc={render_rc})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
