#!/usr/bin/env python3
"""End-to-end red-team self-test for academic-presentation-template-adaptation v3."""
from __future__ import annotations

import json
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def _make_pptx_without_notes_master(path: Path, title_text: str, body_text: str, add_note: str | None = None, blank_body_slide: bool = False) -> None:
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
    s2.placeholders[1].text = "" if blank_body_slide else body_text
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
    if importlib.util.find_spec("pptx") is None:
        print(json.dumps({"status": "SKIPPED", "reason": "python-pptx not installed; test fixtures require it"}))
        return 0
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        # Target template WITHOUT notesMaster to test auto-injection
        tpl = d / "target_template.pptx"
        _make_pptx_without_notes_master(tpl, "Target Cover", "Target Body", add_note=None)

        # Starting deck with an intentionally blank placeholder on slide 2 to verify graceful skip
        starter = d / "starting_deck.pptx"
        _make_pptx_without_notes_master(starter, "Bi-Layer Hydrogel Talk", "", add_note="Original speaker note.", blank_body_slide=True)

        pdf_p = d / "paper.pdf"
        fig_p = d / "fig1.png"
        _make_synthetic_pdf(pdf_p, fig_p)

        work = d / "work"
        subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "extract", str(pdf_p), "--work-dir", str(work)], check=True)
        crop_p = d / "cropped_fig1.png"
        subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "crop", str(pdf_p), "--page", "1", "--bbox", "0.05,0.05,0.95,0.45", "--out", str(crop_p)], check=True)
        assert crop_p.is_file() and crop_p.stat().st_size > 1000

        subprocess.run([sys.executable, str(SCRIPTS / "adapter.py"), "inspect", str(tpl), "--audit", str(work / "tpl_inv.json")], check=True)
        inv = json.loads((work / "tpl_inv.json").read_text(encoding="utf-8"))
        assert len(inv["layouts"]) >= 2

        # Zero-ledger plan testing: source_slide, layout_index, blank slot skip, **bold**, textbox bullets, native table, native bar chart, PNG figure
        case_p = d / "case.json"
        case_p.write_text(json.dumps({
            "case_id": "tpl_redteam_v3",
            "output_contract": ["case_id", "status", "editable_source", "export_artifact", "content_map", "compliance_checks"],
        }), encoding="utf-8")

        plan_p = d / "plan.json"
        plan_p.write_text(json.dumps({
            "template": str(tpl),
            "starting_deck": str(starter),
            "slides": [
                {
                    "id": "cover",
                    "source_slide": 1,
                    "from_slide": 1,
                    "text": [
                        {"from_placeholder": 0, "placeholder": 0},
                        {"placeholder": 1, "paragraphs": "**Zero-Ledger Template Adaptation** · Native Style Preserved"},
                    ],
                },
                {
                    "id": "results_fig",
                    "source_slide": 2,
                    "from_slide": 2,
                    "text": [
                        {"placeholder": 0, "paragraphs": "Bi-Layer Hydrogel achieves **92.6%** efficiency (n=5)"},
                        {"from_placeholder": 1, "placeholder": 1},  # blank in starter -> graceful skip
                    ],
                    "figures": [
                        {"id": "fig1", "source": str(fig_p), "box_in": [0.7, 1.8, 6.2, 4.2], "alt": "Figure 1 efficiency bar chart"},
                    ],
                    "textboxes": [
                        {
                            "name": "Key Insights",
                            "box_in": [7.2, 1.9, 5.4, 4.0],
                            "fill": "F8FAFC",
                            "line": "CBD5E1",
                            "font_size": 17,
                            "bullets": [
                                "**Gain:** +21.4 percentage points over baseline",
                                "**Template:** Master, layout & theme bytes unchanged",
                                "**双语支持:** 自动解析加粗与文本框自适应缩放",
                            ],
                        }
                    ],
                },
                {
                    "id": "results_chart_table",
                    "layout_index": 2,
                    "notes": "Native chart and table instantiated directly from template layout 2.",
                    "text": [
                        {"placeholder": 0, "paragraphs": "Native Chart & Table Inherit Target Layout 2"},
                        {"placeholder": 1, "paragraphs": ""},
                    ],
                    "charts": [
                        {
                            "name": "Efficiency Chart",
                            "chart_type": "bar",
                            "show_values": True,
                            "box_in": [0.7, 1.8, 6.0, 4.5],
                            "categories": ["Baseline", "Adapted"],
                            "series": [{"name": "Efficiency (%)", "values": [71.2, 92.6]}],
                        }
                    ],
                    "tables": [
                        {
                            "name": "Summary Table",
                            "box_in": [7.0, 2.0, 5.6, 2.6],
                            "rows": [
                                ["Condition", "Efficiency", "Delta"],
                                ["Baseline", "71.2%", "—"],
                                ["**Adapted**", "**92.6%**", "**+21.4 pp**"],
                            ],
                        }
                    ],
                },
            ],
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
        fid = json.loads((out_dir / "template-fidelity.json").read_text(encoding="utf-8"))
        assert fid["status"] == "passed" and not fid["errors"], fid
        assert any("cleared target slot from blank source" in w for w in fid.get("warnings", [])), fid

        # Save contact_sheet & slide PNGs to a persistent inspectable path for visual verification
        inspect_dir = Path("/working_dir/c_8c5b36960281e8ef/artifacts/file_generation/ttl=63d/intermediate/tpl_v3_check")
        inspect_dir.mkdir(parents=True, exist_ok=True)
        import shutil
        shutil.copytree(out_dir / "preview", inspect_dir / "preview", dirs_exist_ok=True)

        # 4. Stress test: 4:3 (10x7.5 in) template + embedded logo image on source_slide cloned twice + clear_placeholders
        from pptx import Presentation
        from pptx.util import Inches
        from PIL import Image, ImageDraw
        logo_p = d / "logo.png"
        im = Image.new("RGB", (120, 40), "#1e3a8a")
        dr = ImageDraw.Draw(im)
        dr.text((12, 12), "LAB", fill="white")
        im.save(logo_p)

        tpl43 = d / "tpl_4x3.pptx"
        prs43 = Presentation()
        prs43.slide_width = 9144000   # 10.0 in (4:3)
        prs43.slide_height = 6858000  # 7.5 in
        s43_1 = prs43.slides.add_slide(prs43.slide_layouts[1])
        s43_1.shapes.title.text = "Template Sample Title"
        s43_1.placeholders[1].text = "Template sample text that must be cleared"
        s43_1.shapes.add_picture(str(logo_p), Inches(8.5), Inches(6.8), width=Inches(1.1))
        prs43.save(str(tpl43))

        subprocess.run([sys.executable, str(SCRIPTS / "adapter.py"), "inspect", str(tpl43), "--audit", str(work / "tpl43_inv.json")], check=True)
        inv43 = json.loads((work / "tpl43_inv.json").read_text(encoding="utf-8"))
        assert inv43["size_in"] == [10.0, 7.5] and len(inv43["layout_catalog"]) >= 2

        plan43_p = d / "plan43.json"
        plan43_p.write_text(json.dumps({
            "template": str(tpl43),
            "slides": [
                {
                    "id": "clone_a",
                    "source_slide": 1,
                    "clear_placeholders": True,
                    "text": [{"placeholder": 0, "paragraphs": "4:3 Slide A — **Logo Cloned Cleanly**"}],
                    "textboxes": [{"box_in": [0.6, 1.8, 8.8, 4.5], "bullets": ["**4:3 Safe:** Fits 10x7.5 in canvas", "**Clear:** Sample text removed"]}],
                },
                {
                    "id": "clone_b",
                    "source_slide": 1,
                    "clear_placeholders": True,
                    "text": [{"placeholder": 0, "paragraphs": "4:3 Slide B — **Second Clone Preserves Image Rel**"}],
                    "textboxes": [{"box_in": [0.6, 1.8, 8.8, 4.5], "bullets": ["**Rel Cloned:** Second clone keeps embedded logo PNG"]}],
                },
            ],
        }), encoding="utf-8")
        out43 = d / "out43"
        subprocess.run([sys.executable, str(SCRIPTS / "run_pipeline.py"), "--plan", str(plan43_p), "--out-dir", str(out43), "--dpi", "110"], check=True)
        rr43 = json.loads((out43 / "render-audit.json").read_text(encoding="utf-8"))
        assert rr43["verdict"] == "PASS" and rr43["slides_total"] == 2, rr43
        shutil.copytree(out43 / "preview", inspect_dir / "preview43", dirs_exist_ok=True)

        print(json.dumps({"status": "ALL_PASS", "slides": len(fid["slides"]), "result": res}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
