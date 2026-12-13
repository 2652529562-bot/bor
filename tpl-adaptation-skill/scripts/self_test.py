#!/usr/bin/env python3
"""End-to-end red-team self-test for academic-presentation-template-adaptation."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def _make_pptx_without_notes_master(path: Path, title_text: str, body_text: str, add_note: str | None = None) -> None:
    from pptx import Presentation
    prs = Presentation()
    prs.slide_width = 12192000   # 13.333 in (16:9)
    prs.slide_height = 6858000   # 7.5 in
    s1 = prs.slides.add_slide(prs.slide_layouts[0])
    s1.shapes.title.text = title_text
    if len(s1.placeholders) > 1:
        s1.placeholders[1].text = "Template Subtitle"
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Content Slide"
    s2.placeholders[1].text = body_text
    if add_note:
        s1.notes_slide.notes_text_frame.text = add_note
        s2.notes_slide.notes_text_frame.text = add_note
    prs.save(str(path))


def _make_synthetic_pdf(pdf_path: Path, png_path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    fig, ax = plt.subplots(figsize=(4.2, 2.4), dpi=160)
    ax.bar(["Baseline", "Adapted"], [71.2, 92.6], color=["#64748b", "#1d4ed8"])
    ax.set_ylabel("Efficiency (%)")
    ax.set_title("Figure 1. Efficiency Comparison (n=5)")
    fig.tight_layout()
    fig.savefig(str(png_path), dpi=160)
    plt.close(fig)

    with PdfPages(str(pdf_path)) as pdf:
        f1 = plt.figure(figsize=(8.5, 11.0))
        f1.text(0.1, 0.88, "Paper Title: Bi-Layer Hydrogel\nFigure 1. Efficiency reaches 92.6% vs 71.2% baseline (n=5).", fontsize=11, va="top")
        pdf.savefig(f1)
        plt.close(f1)


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        # Deliberately create target template WITHOUT notesMaster to test auto-injection!
        tpl = d / "target_template.pptx"
        _make_pptx_without_notes_master(tpl, "Target Cover", "Target Body", add_note=None)

        starter = d / "starting_deck.pptx"
        _make_pptx_without_notes_master(starter, "Bi-Layer Hydrogel Talk", "Efficiency reaches 92.6% under 1-sun (n=5).", add_note="Original speaker note.")

        pdf_p = d / "paper.pdf"
        fig_p = d / "fig1.png"
        _make_synthetic_pdf(pdf_p, fig_p)

        # 1. Test intake.py extract & crop
        work = d / "work"
        subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "extract", str(pdf_p), "--work-dir", str(work)], check=True)
        crop_p = d / "cropped_fig1.png"
        subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "crop", str(pdf_p), "--page", "1", "--bbox", "0.05,0.05,0.95,0.45", "--out", str(crop_p)], check=True)
        assert crop_p.is_file() and crop_p.stat().st_size > 1000

        # 2. Test adapter.py inspect
        subprocess.run([sys.executable, str(SCRIPTS / "adapter.py"), "inspect", str(tpl), "--audit", str(work / "tpl_inv.json")], check=True)
        inv = json.loads((work / "tpl_inv.json").read_text(encoding="utf-8"))
        assert len(inv["layouts"]) >= 2

        # 3. Test run_pipeline.py (Build-First + render_and_audit + contact_sheet + result.json)
        case_p = d / "case.json"
        case_p.write_text(json.dumps({"case_id": "tpl_redteam_01"}), encoding="utf-8")
        plan_p = d / "plan.json"
        plan_p.write_text(json.dumps({
            "template": str(tpl),
            "starting_deck": str(starter),
            "audience": "Domain Specialists",
            "slide_count": 2,
            "duration_seconds": 120,
            "sources": {
                "S1": {"source": str(pdf_p), "pdf_page": 1, "pdf_excerpt": "92.6%", "locator": "p.1 Fig.1", "statement": "Efficiency reaches 92.6% vs 71.2% baseline (n=5)."}
            },
            "slides": [
                {
                    "id": "cover", "source_slide": 1, "from_slide": 1,
                    "claim": "Bi-Layer Hydrogel Talk", "seconds": 30, "evidence": ["S1"],
                    "text": [{"from_placeholder": 0, "placeholder": 0}]
                },
                {
                    "id": "result", "source_slide": 2, "from_slide": 2,
                    "claim": "Efficiency reaches 92.6% under 1-sun (n=5).", "seconds": 90, "evidence": ["S1"],
                    "text": [{"from_placeholder": 0, "placeholder": 0}, {"from_placeholder": 1, "placeholder": 1}],
                    "figures": [{"id": "fig1", "source": str(fig_p), "box_in": [6.5, 2.0, 5.5, 3.2], "alt": "Figure 1 efficiency bar chart", "evidence": ["S1"]}]
                }
            ]
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        out_dir = d / "out"
        subprocess.run([
            sys.executable, str(SCRIPTS / "run_pipeline.py"),
            "--plan", str(plan_p), "--out-dir", str(out_dir), "--case", str(case_p), "--dpi", "110",
        ], check=True)

        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert res["status"] == "completed", res
        assert (out_dir / "preview/contact_sheet.png").is_file()
        assert (out_dir / "template-fidelity.json").is_file()
        print(json.dumps({"status": "ALL_PASS", "result": res}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
