#!/usr/bin/env python3
"""One-command Build-First -> Render + Pixel QA -> Advisory Audit -> Contract Result pipeline."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def _run(cmd: list[str]) -> tuple[int, str, str]:
    print(f"[RUN] {' '.join(cmd)}", flush=True)
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.stdout.strip():
        print(p.stdout.strip(), flush=True)
    if p.stderr.strip():
        print(p.stderr.strip(), file=sys.stderr, flush=True)
    return p.returncode, p.stdout, p.stderr


def _build_content_map(plan: dict) -> dict:
    slides_map = []
    for i, s in enumerate(plan.get("slides") or [], 1):
        slides_map.append({
            "slide_index": s.get("slide", i),
            "id": s.get("id", f"s{i}"),
            "role": s.get("role"),
            "claim": s.get("claim"),
            "seconds": s.get("seconds"),
            "evidence": s.get("evidence") or [],
            "ops_count": len(s.get("ops") or []),
            "has_notes": bool(str(s.get("notes") or "").strip()),
        })
    return {
        "case_id": plan.get("case_id"),
        "mode": plan.get("mode", "build"),
        "total_slides": plan.get("total_slides") or len(slides_map),
        "sources": plan.get("sources") or [],
        "slides": slides_map,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build-First Academic PPTX Pipeline")
    ap.add_argument("--plan", required=True, help="slide-plan.json path")
    ap.add_argument("--out-dir", required=True, help="output directory (e.g. /app/output)")
    ap.add_argument("--name", default="presentation", help="PPTX filename stem")
    ap.add_argument("--dpi", type=int, default=120, help="PNG preview DPI")
    ap.add_argument("--case", default=None, help="optional case.json for contract-preserving result.json")
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    pptx_out = out_dir / f"{args.name}.pptx"
    preview_dir = out_dir / "preview"
    struct_out = out_dir / "structure-checks.json"

    # 1. Build-First (deterministic OOXML build)
    rc, _, _ = _run([sys.executable, str(SCRIPTS_DIR / "deck.py"), "build", str(plan_path), "--out", str(pptx_out)])
    if rc != 0 or not pptx_out.exists() or pptx_out.stat().st_size == 0:
        print(f"[FAIL] deck.py build failed (rc={rc})")
        return rc or 1

    # 2. Render PDF/PNG + OpenCV Pixel QA
    render_rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "render.py"),
        str(pptx_out), "--out-dir", str(preview_dir), "--dpi", str(args.dpi),
    ])

    # 3. Post-build Advisory OOXML Audit
    audit_rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "deck.py"),
        "audit", str(pptx_out), "--plan", str(plan_path), "--out", str(struct_out),
    ])

    # 4. Contract-aware result.json
    if args.case and Path(args.case).is_file():
        from workflow import required_fields
        case_data = json.loads(Path(args.case).read_text(encoding="utf-8"))
        req = set(required_fields(case_data.get("output_contract", [])))
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        result_out = out_dir / "result.json"
        existing = json.loads(result_out.read_text(encoding="utf-8")) if result_out.is_file() else {}
        render_rep = json.loads((preview_dir / "render-report.json").read_text(encoding="utf-8")) if (preview_dir / "render-report.json").is_file() else {}
        pdf_rel = f"preview/{args.name}.pdf" if (preview_dir / f"{args.name}.pdf").is_file() else None
        previews_rel = [str(Path(p).relative_to(out_dir)) for p in (render_rep.get("previews") or []) if Path(p).exists()]

        exceptions = []
        if render_rc != 0:
            exceptions.append("LibreOffice render failed or incomplete")
        if audit_rc != 0:
            exceptions.append("Post-build OOXML audit reported errors; inspect structure-checks.json")

        existing.setdefault("case_id", case_data.get("case_id", plan.get("case_id")))
        existing["status"] = "success" if (pptx_out.exists() and pdf_rel and not exceptions) else "partial"
        existing["editable_source"] = str(pptx_out.relative_to(out_dir))
        existing["export_artifact"] = pdf_rel
        existing["previews"] = previews_rel
        if "content_map" in req:
            cmap_out = out_dir / "content-map.json"
            cmap_out.write_text(json.dumps(_build_content_map(plan), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            existing["content_map"] = str(cmap_out.relative_to(out_dir))
        existing["compliance_checks"] = {
            "structure_checks": str(struct_out.relative_to(out_dir)),
            "render_report": "preview/render-report.json",
        }
        existing["exceptions"] = exceptions
        result_out.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _run([sys.executable, str(SCRIPTS_DIR / "workflow.py"), "check-result", "--case", str(Path(args.case).resolve()), "--result", str(result_out)])

    print(f"[PASS] Pipeline complete: pptx={pptx_out} (render_rc={render_rc}, audit_rc={audit_rc})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
