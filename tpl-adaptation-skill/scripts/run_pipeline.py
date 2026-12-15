#!/usr/bin/env python3
"""One-command Build-First Template Adaptation -> Render + OpenCV Audit -> Contract Result."""
from __future__ import annotations

import argparse
import json
import re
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


def _required_keys(contract) -> set[str]:
    if isinstance(contract, list):
        return {x if isinstance(x, str) else x.get("name", "") for x in contract}
    if isinstance(contract, dict):
        if isinstance(contract.get("required"), list):
            return set(contract["required"])
        if isinstance(contract.get("properties"), dict):
            return set(contract["properties"])
        return set(contract)
    return set()


def _load_intake(intake_arg: str | None, plan_path: Path, out_dir: Path) -> list[dict]:
    candidates: list[Path] = []
    if intake_arg:
        candidates.append(Path(intake_arg).resolve())
    else:
        for base in (plan_path.parent, out_dir, out_dir.parent / "work", plan_path.parent / "work"):
            m = base / "intake-manifest.json"
            if m.is_file():
                candidates.append(m)
                break
        if not candidates:
            for base in (plan_path.parent, out_dir, out_dir.parent / "work", plan_path.parent / "work"):
                if base.is_dir():
                    candidates.extend(sorted(base.glob("pdf_text_*.json")))
                if candidates:
                    break

    pdfs: list[dict] = []
    for p in candidates:
        if not p.is_file():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data.get("pdfs"), list):
            pdfs.extend(data["pdfs"])
        elif "file" in data and "pages" in data:
            pdfs.append({
                "file": data.get("file"),
                "name": Path(data["file"]).name if data.get("file") else p.name,
                "sha256": data.get("sha256"),
                "backend": data.get("backend"),
                "page_count": len(data.get("pages", [])),
                "ocr_recommended": data.get("ocr_recommended", False),
                "needs_ocr_pages": data.get("needs_ocr_pages", []),
                "warnings": data.get("warnings", []),
                "figure_anchors": data.get("figure_anchors", []),
                "section_anchors": data.get("section_anchors", []),
            })
    return pdfs


def _match_anchor(ref_text: str, anchors: list[dict]) -> str | None:
    norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", ref_text.lower())
    for a in anchors:
        lbl = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(a.get("label", "")).lower())
        if lbl and lbl in norm:
            return a.get("source_locator")
    return None


def _build_evidence_and_uncertainty(
    plan_data: dict,
    fidelity: dict,
    rr: dict,
    intake_pdfs: list[dict],
    pdf_exists: bool,
) -> tuple[dict, list[dict], list[str]]:
    all_fig_anchors = [a for pdf in intake_pdfs for a in pdf.get("figure_anchors", [])]
    all_sec_anchors = [a for pdf in intake_pdfs for a in pdf.get("section_anchors", [])]

    sources_pdfs = [
        {
            "file": pdf.get("file"),
            "name": pdf.get("name"),
            "sha256": pdf.get("sha256"),
            "page_count": pdf.get("page_count"),
            "ocr_recommended": bool(pdf.get("ocr_recommended")),
            "needs_ocr_pages": pdf.get("needs_ocr_pages", []),
            "ocr_attempted_pages": pdf.get("ocr_attempted_pages", []),
            "ocr_applied_pages": pdf.get("ocr_applied_pages", []),
            "figure_anchors_count": len(pdf.get("figure_anchors", [])),
            "section_anchors_count": len(pdf.get("section_anchors", [])),
        }
        for pdf in intake_pdfs
    ]

    seen_figs: list[dict] = []
    seen_fig_keys: set[tuple[str, str | None]] = set()
    evidence_map: list[dict] = []
    uncertainty: list[str] = []

    for pdf in intake_pdfs:
        if pdf.get("ocr_recommended"):
            uncertainty.append(
                f"PDF '{pdf.get('name', pdf.get('file'))}' still needs OCR on pages {pdf.get('needs_ocr_pages', [])}; treat its extracted text and auto-anchors as incomplete"
            )
        elif pdf.get("needs_ocr_pages"):
            uncertainty.append(
                f"PDF '{pdf.get('name', pdf.get('file'))}' has low-text pages requiring OCR check: {pdf['needs_ocr_pages']}"
            )

    for w in fidelity.get("warnings", []):
        uncertainty.append(f"template-fidelity: {w}")
    for w in rr.get("warnings", []):
        uncertainty.append(f"render-audit: {w}")
    if not pdf_exists:
        uncertainty.append("PDF/PNG export missing; visual and font rendering audit incomplete")

    plan_slides = plan_data.get("slides", [])
    for idx, sl in enumerate(fidelity.get("slides", []), 1):
        locators: list[str] = []
        for ref in sl.get("plan_source_refs", []):
            matched = _match_anchor(ref, all_fig_anchors)
            locators.append(matched if matched and matched not in ref else ref)
        for fig in sl.get("figures", []):
            fname = fig.get("source", "")
            sref = fig.get("source_ref")
            fkey = (fname, sref)
            if fkey not in seen_fig_keys:
                seen_fig_keys.add(fkey)
                seen_figs.append({"source": fname, **({"source_ref": sref} if sref else {})})
            if sref:
                locators.append(sref)
            else:
                matched = _match_anchor(fname, all_fig_anchors)
                locators.append(matched or f"asset:{fname}")

        st = sl.get("source_transfer", {})
        from_slide = st.get("from_slide")
        if from_slide is not None:
            locators.append(f"starting_deck#slide-{from_slide}")

        # Auto-match Figure/Table/Section mentions in slide title/text if no explicit refs yet
        if not locators and idx <= len(plan_slides):
            ps = plan_slides[idx - 1]
            blob = " ".join(
                [str(ps.get("title") or ""), str(ps.get("subtitle") or ""), str(ps.get("body") or "")]
                + [str(p) for op in ps.get("text", []) for p in (op.get("paragraphs") or [])]
            )
            for a in all_fig_anchors:
                if a.get("label") and re.search(rf"\b{re.escape(a['label'])}\b", blob, re.I):
                    locators.append(a["source_locator"])
            if not locators:
                for sa in all_sec_anchors:
                    hd = str(sa.get("heading", ""))
                    if len(hd) >= 4 and hd.lower() in blob.lower():
                        locators.append(sa["source_locator"])
                        break

        # Deduplicate preserving order
        dedup_locs = list(dict.fromkeys(locators))
        mapped = bool(dedup_locs)
        if not mapped:
            uncertainty.append(
                f"Slide {sl.get('position')} ({sl.get('id')}): no explicit paper/source locator mapped"
            )
        evidence_map.append({
            "position": sl.get("position"),
            "id": sl.get("id"),
            "slide_part": sl.get("slide_part"),
            "from_slide": from_slide,
            "template_source_slide": sl.get("source_slide"),
            "source_locators": dedup_locs,
            "mapped": mapped,
        })

    sources = {
        "pdfs": sources_pdfs,
        "template": {
            "file": plan_data.get("template"),
            "sha256": fidelity.get("template_sha256"),
        },
        "starting_deck": (
            {"sha256": fidelity.get("starting_pptx_sha256")}
            if fidelity.get("starting_pptx_sha256")
            else None
        ),
        "figures": seen_figs,
    }
    return sources, evidence_map, list(dict.fromkeys(uncertainty))


def main() -> int:
    ap = argparse.ArgumentParser(description="Build-First Template Adaptation Pipeline")
    ap.add_argument("--plan", required=True, help="plan.json path")
    ap.add_argument("--out-dir", required=True, help="output directory (e.g. /app/output)")
    ap.add_argument("--name", default="adapted", help="output PPTX stem")
    ap.add_argument("--dpi", type=int, default=120, help="PNG preview DPI")
    ap.add_argument("--case", default=None, help="optional /input/case.json for result.json assembly")
    ap.add_argument("--intake", default=None, help="optional intake-manifest.json or pdf_text_*.json")
    args = ap.parse_args()

    plan_path = Path(args.plan).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    pptx_out = out_dir / f"{args.name}.pptx"
    fidelity_out = out_dir / "template-fidelity.json"
    preview_dir = out_dir / "preview"
    render_report = out_dir / "render-audit.json"

    # 1. Build-First via adapter.py adapt
    rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "adapter.py"),
        "adapt", str(plan_path), "--pptx", str(pptx_out), "--audit", str(fidelity_out),
    ])
    if rc != 0 or not pptx_out.exists() or pptx_out.stat().st_size == 0:
        print(f"[FAIL] adapter.py adapt failed (rc={rc})")
        return rc or 1

    # 2. Render PDF/PNG + contact_sheet + OpenCV/OOXML audit
    render_rc, _, _ = _run([
        sys.executable, str(SCRIPTS_DIR / "render_and_audit.py"),
        str(pptx_out), str(preview_dir), "--dpi", str(args.dpi), "--out-report", str(render_report),
    ])

    rr = json.loads(render_report.read_text(encoding="utf-8")) if render_report.is_file() else {}
    fidelity = json.loads(fidelity_out.read_text(encoding="utf-8")) if fidelity_out.is_file() else {}
    plan_data = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    intake_pdfs = _load_intake(args.intake, plan_path, out_dir)

    render_verdict = rr.get("verdict", "FAIL")
    failed = render_rc != 0 or render_verdict == "FAIL"
    pdf_p = preview_dir / f"{args.name}.pdf"
    incomplete = failed or render_verdict == "WARN" or not (preview_dir / "contact_sheet.png").is_file() or not pdf_p.is_file()

    # 3. Assemble unified result.json (always emitted, preserving case.json contract keys when provided)
    case_data = json.loads(Path(args.case).read_text(encoding="utf-8")) if (args.case and Path(args.case).is_file()) else {}
    req = _required_keys(case_data.get("output_contract", []))
    exceptions = []
    if failed:
        exceptions.append("Render/audit reported FAIL; inspect render-audit.json")
    elif incomplete:
        exceptions.append("Render/audit was WARN or required visual artifacts are missing; visual verification is incomplete")

    sources, evidence_map, uncertainty = _build_evidence_and_uncertainty(
        plan_data, fidelity, rr, intake_pdfs, pdf_p.exists()
    )
    ocr_incomplete = any(bool(pdf.get("needs_ocr_pages")) for pdf in intake_pdfs)
    if ocr_incomplete:
        incomplete = True
        exceptions.append("One or more source PDF pages remain unreadable after OCR fallback; scientific content review is incomplete")

    change_records = {
        "template_sha256": fidelity.get("template_sha256"),
        "starting_pptx_sha256": fidelity.get("starting_pptx_sha256"),
        "output_sha256": fidelity.get("output_sha256"),
        "shared_masters_sha256": fidelity.get("shared_masters_sha256", {}),
        "shared_template_parts_verified": fidelity.get("shared_template_parts_verified"),
        "template_slide_count": fidelity.get("template_slide_count"),
        "output_slide_count": len(fidelity.get("slides", [])),
        "deleted_template_slides": fidelity.get("deleted_template_slides", []),
        "appended_slides": fidelity.get("appended_slides", []),
        "fonts_rendered": rr.get("pdf_fonts", []),
        "masters_used": rr.get("masters_used", {}),
        "per_slide_changes": [
            {
                "position": sl.get("position"),
                "id": sl.get("id"),
                "action": sl.get("action"),
                "reordered": sl.get("reordered", False),
                "source_slide": sl.get("source_slide"),
                "layout": sl.get("layout"),
                "master": sl.get("master"),
                "editable_slots_updated": sl.get("editable_slots"),
                "cleared_placeholders": sl.get("cleared_placeholders", []),
                "replacements": sl.get("replacements", []),
                "added_elements": sl.get("added_elements", {}),
                "notes_updated": sl.get("notes_updated", False),
            }
            for sl in fidelity.get("slides", [])
        ],
    }

    res_obj = {
        "case_id": case_data.get("case_id") or args.name,
        "status": "completed" if (pptx_out.exists() and pdf_p.exists() and not incomplete and not exceptions) else "partial",
        "editable_source": str(pptx_out.relative_to(out_dir)),
        "export_artifact": str(pdf_p.relative_to(out_dir)) if pdf_p.exists() else None,
        "template_fidelity": str(fidelity_out.relative_to(out_dir)) if fidelity_out.exists() else None,
        "render_audit": str(render_report.relative_to(out_dir)) if render_report.exists() else None,
        "contact_sheet": "preview/contact_sheet.png" if (preview_dir / "contact_sheet.png").is_file() else None,
        "sources": sources,
        "evidence_map": evidence_map,
        "change_records": change_records,
        "uncertainty": uncertainty,
        "exceptions": exceptions,
    }
    if "content_map" in req:
        res_obj["content_map"] = str(fidelity_out.relative_to(out_dir))
    if "compliance_checks" in req:
        res_obj["compliance_checks"] = [
            str(fidelity_out.relative_to(out_dir)),
            str(render_report.relative_to(out_dir)),
        ]
    (out_dir / "result.json").write_text(json.dumps(res_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if failed:
        print(f"[FAIL] Render/audit failed (render_rc={render_rc}, verdict={render_verdict})", file=sys.stderr)
        return render_rc or 2
    if incomplete:
        print(f"[PARTIAL] PPTX built, but visual verification is incomplete (verdict={render_verdict}); inspect result.json and render-audit.json", file=sys.stderr)
        return 3

    print(f"[PASS] Pipeline complete: pptx={pptx_out} (verdict={render_verdict})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
