#!/usr/bin/env python3
"""One-command Build-First -> Render + OpenCV Audit -> Advisory Verify -> Result Assembly."""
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


def main() -> int:
    ap = argparse.ArgumentParser(description="Build-First Template Adaptation Pipeline")
    ap.add_argument("--plan", required=True, help="plan.json path")
    ap.add_argument("--out-dir", required=True, help="output directory (e.g. /app/output)")
    ap.add_argument("--name", default="adapted", help="output PPTX stem")
    ap.add_argument("--dpi", type=int, default=120, help="PNG preview DPI")
    ap.add_argument("--case", default=None, help="optional /input/case.json for result.json assembly")
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    pptx_out = out_dir / f"{args.name}.pptx"
    evidence_out = out_dir / "slide-evidence.json"
    fidelity_out = out_dir / "template-fidelity.json"
    preview_dir = out_dir / "preview"
    render_report = out_dir / "render-audit.json"

    # 1. Build-First via adapter.py adapt
    rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "adapter.py"),
        "adapt", str(plan_path), "--pptx", str(pptx_out), "--audit", str(evidence_out),
    ])
    if rc != 0 or not pptx_out.exists() or pptx_out.stat().st_size == 0:
        print(f"[FAIL] adapter.py adapt failed (rc={rc})")
        return rc or 1

    # 2. Render PDF/PNG + contact_sheet + OpenCV/OOXML audit (non-blocking)
    render_rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "render_and_audit.py"),
        str(pptx_out), str(preview_dir), "--dpi", str(args.dpi), "--out-report", str(render_report),
    ])

    # 3. Post-build advisory verify
    verify_rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "adapter.py"),
        "verify", str(plan_path), "--pptx", str(pptx_out), "--audit", str(fidelity_out),
    ])

    # 4. Assemble result.json preserving original case.json contract keys
    if args.case and Path(args.case).is_file():
        case_data = json.loads(Path(args.case).read_text(encoding="utf-8"))
        pdf_p = preview_dir / f"{args.name}.pdf"
        rr = json.loads(render_report.read_text(encoding="utf-8")) if render_report.is_file() else {}
        exceptions = []
        if render_rc != 0 or rr.get("verdict") == "FAIL":
            exceptions.append("Render/audit reported issues; inspect render-audit.json")
        if verify_rc != 0:
            exceptions.append("Post-build template verify reported issues")
        res_obj = {
            "case_id": case_data.get("case_id"),
            "status": "completed" if (pptx_out.exists() and pdf_p.exists() and not exceptions) else "partial",
            "editable_source": str(pptx_out.relative_to(out_dir)),
            "export_artifact": str(pdf_p.relative_to(out_dir)) if pdf_p.exists() else None,
            "content_map": str(evidence_out.relative_to(out_dir)),
            "template_fidelity": str(fidelity_out.relative_to(out_dir)) if fidelity_out.exists() else None,
            "render_audit": str(render_report.relative_to(out_dir)) if render_report.exists() else None,
            "contact_sheet": "preview/contact_sheet.png" if (preview_dir / "contact_sheet.png").is_file() else None,
            "exceptions": exceptions,
        }
        (out_dir / "result.json").write_text(json.dumps(res_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"[PASS] Pipeline complete: pptx={pptx_out} (render_rc={render_rc}, verify_rc={verify_rc})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
