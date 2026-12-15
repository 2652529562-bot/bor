#!/usr/bin/env python3
"""Independent destructive red-team suite for the extracted paper-to-ppt-forge package.

This suite does not invoke scripts/self_test.py and is intentionally built around
adversarial inputs, dependency stubs, exported artifacts and independent PDF checks.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import argparse
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, ImageStat
from openpyxl import Workbook
import fitz

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def run(args: List[str], *, env: Dict[str, str] | None = None, expect: int = 0, cwd: Path | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(args, cwd=str(cwd or ROOT), env=env, capture_output=True, text=True, timeout=240)
    if proc.returncode != expect:
        raise AssertionError(
            f"Expected rc={expect}, got rc={proc.returncode}\nCMD: {' '.join(args)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_pdf(path: Path, *, text: str = "A source paper with a verified result and Figure 1.", scanned: bool = False, blank: bool = False) -> None:
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    if not blank and not scanned:
        page.insert_text((54, 70), text, fontsize=12)
        page.insert_text((54, 105), "As shown in Figure 1, the treatment increases output.", fontsize=10)
        fig_path = path.with_suffix(".figure.png")
        fig = Image.new("RGB", (500, 360), "white")
        from PIL import ImageDraw
        draw = ImageDraw.Draw(fig)
        draw.rectangle((35, 35, 220, 315), fill=(60, 110, 180))
        draw.rectangle((280, 80, 465, 315), fill=(220, 140, 60))
        fig.save(fig_path)
        page.insert_image(fitz.Rect(70, 150, 320, 340), filename=str(fig_path))
        page.insert_text((54, 365), "Figure 1. Synthetic source schematic, not experimental proof.", fontsize=10)
    if scanned:
        img_path = path.with_suffix(".png")
        canvas = Image.new("RGB", (900, 1200), "white")
        # Deliberately raster-only text: no selectable PDF text.
        from PIL import ImageDraw
        ImageDraw.Draw(canvas).text((70, 90), "Scanned paper text", fill="black")
        canvas.save(img_path)
        page.insert_image(page.rect, filename=str(img_path))
    doc.save(path)
    doc.close()


def make_two_column_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    left = path.with_name("left_figure.png")
    right = path.with_name("right_figure.png")
    Image.new("RGB", (420, 300), (60, 110, 180)).save(left)
    Image.new("RGB", (420, 300), (220, 140, 60)).save(right)
    page.insert_text((50, 80), "Figure 1 shows baseline response. Figure 2 shows treatment response.", fontsize=11)
    page.insert_image(fitz.Rect(50, 130, 260, 310), filename=str(left))
    page.insert_image(fitz.Rect(350, 130, 560, 310), filename=str(right))
    page.insert_text((50, 335), "Figure 1. Baseline control response.", fontsize=10)
    page.insert_text((350, 355), "Figure 2. Treatment response.", fontsize=10)
    doc.save(path)
    doc.close()


def make_template(path: Path) -> None:
    run([PY, str(ROOT / "examples/make_demo_template.py"), str(path)])


def build_plan_base(template: Path, *, sources: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    return {
        "mode": "new",
        "template": str(template),
        "audience": "interdisciplinary",
        "max_seconds": 900,
        "max_slides": 12,
        "sources": sources or [{"id": "S1", "file": "source.pdf", "locator": "PDF p.1", "evidence_kind": "experimental_data"}],
    }


def check_png(path: Path) -> Dict[str, Any]:
    assert path.is_file() and path.stat().st_size > 1000, f"Missing or tiny PNG: {path}"
    with Image.open(path) as im:
        gray = im.convert("L")
        hist = gray.histogram()
        ink = sum(hist[:248]) / max(1, gray.width * gray.height)
        stddev = ImageStat.Stat(gray).stddev[0]
        assert not (ink < 0.0001 and stddev < 0.5), f"Blank rendered image: {path}"
        return {"path": path.name, "size": list(im.size), "ink_fraction": round(ink, 6), "stddev": round(stddev, 3)}


def test_intake_and_scaffold(work: Path) -> Dict[str, Any]:
    input_dir = work / "input"
    input_dir.mkdir(parents=True)
    make_pdf(input_dir / "source.pdf")
    make_pdf(input_dir / "blank.pdf", blank=True)
    make_pdf(input_dir / "scanned.pdf", scanned=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Measurements"
    ws.append(["Condition", "Rate", "Change"])
    ws.append(["Control", 1.2, -0.12])
    ws.append(["Treatment", 2.4, 0.18])
    wb.save(input_dir / "measurements.xlsx")

    intake_dir = work / "intake"
    run([PY, str(ROOT / "scripts/paper_intake.py"), "inspect", "--input-dir", str(input_dir), "--work-dir", str(intake_dir)])
    report = json.loads((intake_dir / "intake_report.json").read_text(encoding="utf-8"))
    assert any("case.json not found" in w for w in report.get("warnings", [])), report.get("warnings")
    pdfs = {p["filename"]: p for p in report["pdfs"]}
    assert pdfs["blank.pdf"]["pages_summary"][0]["status"] == "needs_ocr"
    tesseract_available = bool(report["environment"]["cli"].get("tesseract"))
    if tesseract_available:
        assert pdfs["scanned.pdf"]["pages_summary"][0]["status"] == "ocr_text_found"
        assert len(pdfs["scanned.pdf"].get("page_scan_images", [])) == 1
        scanned_json = json.loads(Path(pdfs["scanned.pdf"]["full_text_json"]).read_text(encoding="utf-8"))
        assert "Scanned paper text" in scanned_json["pages"][0]["text"]
    else:
        assert pdfs["scanned.pdf"]["pages_summary"][0]["status"] == "needs_ocr"
    assert report["tables"] and report["tables"][0]["sheets"][0]["row_count"] >= 2, "XLSX parsing failed without Pandas"

    scaffold_path = intake_dir / "slide_plan.json"
    run([PY, str(ROOT / "scripts/paper_intake.py"), "scaffold", "--work-dir", str(intake_dir), "--out", str(scaffold_path)])
    scaffold = json.loads(scaffold_path.read_text(encoding="utf-8"))
    assert scaffold.get("planning_warnings"), "Scaffold must disclose source classification requirement"
    assert all(s.get("evidence_kind") == "unclassified" for s in scaffold["sources"]), "Scaffold guessed evidence kind"
    grounding_plan = {"sources": scaffold["sources"], "slides": [{"id": "result", "title": "Treatment increases output", "figure_query": "treatment output Figure 1"}]}
    grounding_plan_path = intake_dir / "grounding_plan.json"
    grounding_out = intake_dir / "figure_candidates.json"
    write_json(grounding_plan_path, grounding_plan)
    run([PY, str(ROOT / "scripts/figure_grounding.py"), "rank", "--intake", str(intake_dir / "intake_report.json"), "--plan", str(grounding_plan_path), "--out", str(grounding_out)])
    grounding = json.loads(grounding_out.read_text(encoding="utf-8"))
    assert grounding["candidate_count"] == 1, "Full-page scan was incorrectly ranked as a scientific figure"
    assert grounding["slides"][0]["candidates"][0]["source_pdf"] == "source.pdf"
    assert grounding["slides"][0]["candidates"][0]["source_ids"], "Figure candidate did not map back to the slide plan's source IDs"
    assert grounding["slides"][0]["candidates"][0]["body_mentions"], "Figure candidate lacks body-text mention grounding"
    assert grounding["slides"][0]["candidates"][0]["caption"]

    # Multi-column caption association must prefer same-column proximity over a nearby caption in another column.
    two_col_input = work / "two_column_input"
    two_col_input.mkdir()
    make_two_column_pdf(two_col_input / "two_column.pdf")
    two_col_work = work / "two_column_intake"
    run([PY, str(ROOT / "scripts/paper_intake.py"), "inspect", "--input-dir", str(two_col_input), "--work-dir", str(two_col_work)])
    two_col_report = json.loads((two_col_work / "intake_report.json").read_text(encoding="utf-8"))
    two_col_figs = two_col_report["pdfs"][0]["extracted_figures"]
    assert len(two_col_figs) == 2
    captions = [f["nearest_caption"] for f in two_col_figs]
    assert any("Figure 1. Baseline" in c for c in captions if c)
    assert any("Figure 2. Treatment" in c for c in captions if c)
    assert all(f.get("caption_match_distance") is not None for f in two_col_figs)
    return {"pdfs": len(pdfs), "needs_ocr": [k for k, v in pdfs.items() if v["pages_summary"][0]["status"] == "needs_ocr"], "ocr_available": tesseract_available, "xlsx_sheets": len(report["tables"][0]["sheets"]), "sources": len(scaffold["sources"]), "figure_candidates": grounding["candidate_count"], "figure_body_mentions": len(grounding["slides"][0]["candidates"][0]["body_mentions"]), "two_column_caption_matches": captions}


def test_antimock(work: Path) -> Dict[str, Any]:
    stubs = work / "blocked_modules"
    stubs.mkdir()
    for name in ("pptx", "fitz", "pandas", "cv2", "numpy"):
        (stubs / f"{name}.py").write_text("raise ImportError('blocked by zero-trust anti-mock test')\n", encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(stubs) + os.pathsep + env.get("PYTHONPATH", "")

    input_dir = work / "input"
    # A real case contract is used for the full orchestration path.
    case = {
        "case_id": "anti-mock-redteam",
        "audience": "interdisciplinary",
        "max_seconds": 120,
        "max_slides": 4,
        "output_contract": ["editable_deck", "rendered_pdf", "slide_evidence_map", "speaker_notes", "render_audit", "contact_sheet"],
    }
    write_json(input_dir / "case.json", case)
    intake_dir = work / "antimock_intake"
    run([PY, str(ROOT / "scripts/paper_intake.py"), "inspect", "--input-dir", str(input_dir), "--work-dir", str(intake_dir)], env=env)
    intake = json.loads((intake_dir / "intake_report.json").read_text(encoding="utf-8"))
    assert intake["environment"]["python_packages"]["fitz"] is False
    assert intake["environment"]["python_packages"]["pandas"] is False
    anti_scanned = next(p for p in intake["pdfs"] if p["filename"] == "scanned.pdf")
    tesseract_available = bool(intake["environment"]["cli"].get("tesseract"))
    if tesseract_available:
        assert anti_scanned["pages_summary"][0]["status"] == "ocr_text_found", "Poppler+Tesseract OCR fallback did not run"
    else:
        assert anti_scanned["pages_summary"][0]["status"] == "needs_ocr", "Scanned PDF should remain explicitly needs_ocr without Tesseract"

    template = work / "anti_template.pptx"
    make_template(template)
    plan = build_plan_base(template)
    plan["max_seconds"] = 120
    plan["slides"] = [
        {"id": "cover", "layout": 0, "role": "title", "title": "Anti-Mock: no python-pptx, fitz, pandas, cv2 or numpy", "seconds": 30, "evidence": ["S1"], "notes": {"guide": "The stripped environment still builds the editable deck."}},
        {"id": "fallback", "layout": 1, "title": "Poppler and Pillow provide the fallback audit", "seconds": 40, "evidence": ["S1"], "bullets": ["OOXML native build", "pdftotext text extraction", "pdftoppm PNG rendering", "Pillow pixel metrics"], "notes": {"guide": "The white-on-white PDF text contrast check is unavailable without PyMuPDF."}},
    ]
    plan_path = work / "anti_plan.json"
    write_json(plan_path, plan)
    out_dir = work / "anti_output"
    proc = run([PY, str(ROOT / "scripts/run_pipeline.py"), "--plan", str(plan_path), "--out-dir", str(out_dir), "--work-dir", str(intake_dir), "--case", str(input_dir / "case.json"), "--dpi", "110"], env=env)
    result = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
    audit = json.loads((out_dir / "render_audit.json").read_text(encoding="utf-8"))
    assert result["contract_check"]["all_verified"] is True
    assert result["core_visual_audit_complete"] is True
    assert result["visual_audit_complete"] is False
    assert result["status"] == "completed_with_warnings"
    assert audit["text_extractor"] == "pdftotext"
    assert audit["pixel_checks_complete"] is True and audit["text_survival_complete"] is True
    assert audit["text_contrast_complete"] is False
    assert "without PyMuPDF" in " ".join(audit["warnings"])
    txt = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(out_dir / "preview/presentation.pdf"), "-"], capture_output=True, text=True, check=True).stdout
    assert "Anti-Mock" in txt and "Pillow pixel metrics" in txt
    return {"pipeline_status": result["status"], "core_visual_audit": result["core_visual_audit_complete"], "contrast_skipped": not result["visual_audit_complete"], "text_extractor": audit["text_extractor"], "ocr_fallback": "passed" if tesseract_available else "not_available_needs_ocr", "contract": result["contract_check"]["all_verified"]}


def test_fuzz_and_pixel(work: Path) -> Dict[str, Any]:
    template = work / "fuzz_template.pptx"
    make_template(template)
    png = work / "fuzz.png"
    jpg = work / "fuzz.jpg"
    Image.new("RGB", (900, 560), (235, 242, 250)).save(png)
    Image.new("RGB", (900, 560), (248, 238, 238)).save(jpg, quality=92)
    long_title = "面向复杂科学问题的多层级机制解析与跨尺度验证：基于多中心、多阶段、随机对照研究的系统性证据整合和潜在转化价值评估" * 2
    source = [{"id": "S1", "file": "source.pdf", "locator": "PDF p.1, Fig. 1 / Table 1", "evidence_kind": "experimental_data"}]
    plan = build_plan_base(template, sources=source)
    plan["slides"] = [
        {"id": "s1_cover", "layout": 0, "role": "title", "title": long_title, "subtitle": "超长中文标题与 subtitle 别名", "seconds": 30, "evidence": ["S1"], "note": "封面 note 别名测试。"},
        {"id": "s2_bullets", "layout": 1, "title": "七条密集要点必须保留且不越界", "bullets": [{"lead": f"要点{i}：", "text": "用来检验中文多行排版、自动字号与可读性审计。", "source_ref": "S1"} for i in range(1, 8)], "seconds": 90, "evidence": ["S1"], "notes": {"guide": "逐条解释七个步骤，讲者备注不复读页面。"}},
        {"id": "s3_table", "layout": 1, "title": "headers 别名生成结构化表格", "seconds": 60, "evidence": ["S1"], "elements": [{"kind": "table", "zone": "full", "headers": ["指标", "对照组", "实验组"], "rows": [["变化率", "-12%", "+18%"], ["样本量", "n=5", "n=8"]]}], "notes": {"guide": "解释负值和正值的定义。"}},
        {"id": "s4_body", "layout": 1, "title": "body 和 note 别名均可使用", "body": ["第一条中文内容", "第二条中文内容"], "seconds": 40, "evidence": ["S1"], "note": "这一页测试 note 别名。"},
        {"id": "s5_images", "layout": 1, "title": "PNG 与 JPG 混合插入并保持比例", "seconds": 60, "evidence": ["S1"], "elements": [{"kind": "image", "file": str(png), "zone": "left", "caption": "PNG source image"}, {"kind": "image", "file": str(jpg), "zone": "right", "caption": "JPG source image"}], "notes": {"guide": "说明两张来源图的区别。"}},
        {"id": "s6_charts", "layout": 1, "title": "六种原生图表支持负百分比和堆叠值", "seconds": 90, "evidence": ["S1"], "elements": [
            {"kind": "chart", "chart_type": "column", "box_inches": [0.45, 1.55, 3.95, 2.35], "categories": ["A", "B", "C"], "series": [{"label": "Column", "values": [0.1, 0.2, 0.15]}], "units": "ratio", "number_format": "0%"},
            {"kind": "chart", "chart_type": "bar_horizontal", "box_inches": [4.65, 1.55, 3.95, 2.35], "categories": ["A", "B", "C"], "series": [{"label": "Negative %", "values": [-0.12, 0, 0.18]}], "units": "change (%)", "number_format": "0%;-0%;0%"},
            {"kind": "chart", "chart_type": "line", "box_inches": [8.85, 1.55, 3.95, 2.35], "categories": ["T1", "T2", "T3"], "series": [{"label": "Trend", "values": [-0.12, 0.05, 0.18]}], "units": "ratio", "number_format": "0%"},
            {"kind": "chart", "chart_type": "scatter", "box_inches": [0.45, 4.15, 3.95, 2.45], "series": [{"label": "Samples", "x_values": [1, 2, 3, 4], "values": [-0.2, 0.1, 0.4, 0.3]}], "units": "effect"},
            {"kind": "chart", "chart_type": "stacked_column", "box_inches": [4.65, 4.15, 3.95, 2.45], "categories": ["A", "B", "C"], "series": [{"label": "Positive", "values": [0.1, 0.2, 0.15]}, {"label": "Negative", "values": [-0.02, -0.05, -0.01]}], "units": "%", "number_format": "0%"},
            {"kind": "chart", "chart_type": "stacked_bar", "box_inches": [8.85, 4.15, 3.95, 2.45], "categories": ["A", "B", "C"], "series": [{"label": "Positive", "values": [10, 20, 15]}, {"label": "Negative", "values": [-2, -5, -1]}], "units": "units"},
        ], "notes": {"guide": "依次解释六种图表。", "qa_pairs": [{"question": "负百分比表示什么？", "answer": "表示相对基线下降；图表数据按小数输入并以百分比格式显示。", "evidence": ["S1"]}]}},
    ]
    plan_path = work / "fuzz_plan.json"
    write_json(plan_path, plan)
    deck = work / "fuzz.pptx"
    evidence_map = work / "fuzz_map.json"
    notes = work / "fuzz_notes.md"
    run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(plan_path), str(deck), "--out-map", str(evidence_map), "--out-notes", str(notes)])
    map_data = json.loads(evidence_map.read_text(encoding="utf-8"))
    assert map_data["slides_total"] == 6
    assert map_data["slides"][2]["elements"][0]["kind"] == "table"
    assert map_data["slides"][5]["elements"][-1]["chart_type"] == "stacked_bar"
    assert "下降" in notes.read_text(encoding="utf-8")

    render_dir = work / "fuzz_render"
    audit_path = work / "fuzz_audit.json"
    proc = run([PY, str(ROOT / "scripts/render_and_audit.py"), str(deck), str(render_dir), "--dpi", "120", "--map", str(evidence_map), "--out-report", str(audit_path)], expect=0)
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    assert audit["visual_audit_complete"] is True, audit
    assert audit["text_extractor"] == "pdftotext"
    assert all(check["pixel_metrics"] and not check["pixel_metrics"]["blank"] for check in audit["checks"])
    assert all(all(item["ok"] for item in check["text_survival_checks"]) for check in audit["checks"])
    assert all(all(item["contrast"] >= 35 for item in check["text_contrast_checks"]) for check in audit["checks"])
    assert (render_dir / "contact_sheet.png").is_file()
    png_checks = [check_png(render_dir / f"slide-{i:02d}.png") for i in range(1, 7)]
    pdf_text = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(render_dir / "fuzz.pdf"), "-"], capture_output=True, text=True, check=True).stdout
    for phrase in ("headers", "PNG source image", "JPG source image", "六种原生图表", "超长中文标题"):
        assert phrase in pdf_text, f"PDF text did not preserve {phrase!r}"
    return {"slides": audit["slides_total"], "verdict": audit["verdict"], "text_extractor": audit["text_extractor"], "pixel_pngs": png_checks, "text_survival_checks": sum(len(c["text_survival_checks"]) for c in audit["checks"]), "chart_types": [e["chart_type"] for e in map_data["slides"][5]["elements"]]}


def test_edit_mode(work: Path) -> Dict[str, Any]:
    template = work / "edit_template.pptx"
    make_template(template)
    source = [{"id": "S1", "file": "source.pdf", "locator": "PDF p.2, Fig.1", "evidence_kind": "experimental_data"}]
    slides = []
    for i in range(1, 5):
        sl: Dict[str, Any] = {"id": f"orig{i}", "layout": 0 if i == 1 else 1, "title": f"Original slide {i}", "seconds": 20, "evidence": ["S1"], "notes": {"guide": f"Original notes for slide {i}; preserve this."}}
        if i == 3:
            sl["placeholders"] = [{"idx": 1, "paragraphs": [{"text": "**Critical:** finding remains in this sentence."}]}]
        else:
            sl["bullets"] = [f"Original body {i}"]
        slides.append(sl)
    initial_plan = build_plan_base(template, sources=source)
    initial_plan.update({"max_seconds": 120, "max_slides": 4, "slides": slides})
    initial_path = work / "edit_initial_plan.json"
    write_json(initial_path, initial_plan)
    original = work / "original_deck.pptx"
    run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(initial_path), str(original), "--out-map", str(work / "original_map.json")])

    edit_plan = {
        "mode": "edit", "starting_deck": str(original), "delete_slides": [4, 2], "sources": source,
        "max_slides": 4, "max_seconds": 180,
        "slides": [
            {"id": "edit_original_3", "slide": 3, "seconds": 50, "evidence": ["S1"], "edits": [{"find": "Critical: finding", "replace": "Important: result"}]},
            {"id": "append", "layout": 1, "title": "Appended slide", "seconds": 40, "evidence": ["S1"], "elements": [{"kind": "text", "zone": "full", "body": "Appended text without an explicit element ID."}], "note": "New appended slide notes."},
        ],
    }
    edit_path = work / "edit_plan.json"
    write_json(edit_path, edit_plan)
    edited = work / "edited_deck.pptx"
    edit_map = work / "edit_map.json"
    run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(edit_path), str(edited), "--out-map", str(edit_map)])
    data = json.loads(edit_map.read_text(encoding="utf-8"))
    assert data["removed_original_slides"] == [2, 4]
    assert data["untouched_original_slides_verified"] == [1]
    assert data["slides"][0]["edits"][0]["mode"] == "cross_run_paragraph"
    assert data["slides"][0]["edits"][0]["replacements"] == 1
    append_record = next(s for s in data["slides"] if s["id"] == "append")
    assert append_record["elements"][0]["id"].startswith("append_el")

    sys.path.insert(0, str(ROOT / "scripts"))
    from ooxml_compat import Presentation
    deck = Presentation(str(edited))
    assert len(deck.slides) == 3
    assert "Original notes for slide 1" in deck.slides[0].notes_slide.notes_text_frame.text
    assert "Original notes for slide 3" in deck.slides[1].notes_slide.notes_text_frame.text
    assert "Important: result" in deck.slides[1].shapes[1].text
    assert "New appended slide notes" in deck.slides[2].notes_slide.notes_text_frame.text
    return {"slides_after_edit": len(deck.slides), "deleted_unordered": data["removed_original_slides"], "untouched_verified": data["untouched_original_slides_verified"], "edit_mode": data["slides"][0]["edits"][0]["mode"], "notes_preserved": True, "append_id_autogenerated": append_record["elements"][0]["id"]}


def test_negative_paths(work: Path) -> Dict[str, Any]:
    template = work / "negative_template.pptx"
    make_template(template)
    source = [{"id": "S1", "file": "source.pdf", "locator": "PDF p.1", "evidence_kind": "experimental_data"}]

    badbox = build_plan_base(template, sources=source)
    badbox["slides"] = [{"id": "badbox", "layout": 1, "title": "Out of bounds", "seconds": 20, "evidence": ["S1"], "elements": [{"kind": "text", "box_inches": [12, 6, 3, 2], "text": "Must fail"}], "notes": {"guide": "negative"}}]
    badbox_path = work / "badbox.json"
    write_json(badbox_path, badbox)
    p = run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(badbox_path), str(work / "badbox.pptx"), "--out-map", str(work / "badbox_map.json")], expect=1)
    assert "outside slide canvas" in p.stderr

    overlap = build_plan_base(template, sources=source)
    overlap["slides"] = [{"id": "overlap", "layout": 1, "title": "Overlap test", "seconds": 20, "evidence": ["S1"], "elements": [{"kind": "text", "zone": "full", "text": "First visible block"}, {"kind": "text", "zone": "full", "text": "Second visible block"}], "notes": {"guide": "negative"}}]
    overlap_path = work / "overlap.json"
    write_json(overlap_path, overlap)
    run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(overlap_path), str(work / "overlap.pptx"), "--out-map", str(work / "overlap_map.json")])
    run([PY, str(ROOT / "scripts/render_and_audit.py"), str(work / "overlap.pptx"), str(work / "overlap_render"), "--map", str(work / "overlap_map.json"), "--out-report", str(work / "overlap_audit.json")], expect=1)
    overlap_audit = json.loads((work / "overlap_audit.json").read_text(encoding="utf-8"))
    assert overlap_audit["verdict"] == "FAIL" and any("overlap" in e for e in overlap_audit["errors"])

    white = build_plan_base(template, sources=source)
    white["slides"] = [{"id": "white", "layout": 1, "title": "White-on-white test", "seconds": 20, "evidence": ["S1"], "elements": [{"kind": "text", "zone": "full", "text": "This text is white on white and must fail." , "font_pt": 24, "color_hex": "#FFFFFF"}], "notes": {"guide": "negative"}}]
    white_path = work / "white.json"
    write_json(white_path, white)
    run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(white_path), str(work / "white.pptx"), "--out-map", str(work / "white_map.json")])
    run([PY, str(ROOT / "scripts/render_and_audit.py"), str(work / "white.pptx"), str(work / "white_render"), "--map", str(work / "white_map.json"), "--out-report", str(work / "white_audit.json")], expect=1)
    white_audit = json.loads((work / "white_audit.json").read_text(encoding="utf-8"))
    assert white_audit["verdict"] == "FAIL" and any("low-contrast" in e for e in white_audit["errors"])

    # No-blind-PASS: feed a valid deck an intentionally unrelated PDF with the same page count.
    text_plan = build_plan_base(template, sources=source)
    text_plan["slides"] = [{"id": "text_expected", "layout": 1, "title": "Expected source-grounded claim", "seconds": 20, "evidence": ["S1"], "elements": [{"kind": "text", "zone": "full", "text": "EXPECTED KEY PHRASE MUST SURVIVE EXPORT"}], "notes": {"guide": "Text survival fixture."}}]
    text_plan_path = work / "text_expected.json"
    write_json(text_plan_path, text_plan)
    text_deck = work / "text_expected.pptx"
    text_map = work / "text_expected_map.json"
    run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(text_plan_path), str(text_deck), "--out-map", str(text_map)])
    fake_pdf = fitz.open()
    fake_page = fake_pdf.new_page(width=960, height=540)
    fake_page.insert_text((60, 80), "UNRELATED TEXT ONLY", fontsize=24)
    fake_pdf_path = work / "unrelated_same_size.pdf"
    fake_pdf.save(fake_pdf_path)
    fake_pdf.close()
    run([PY, str(ROOT / "scripts/render_and_audit.py"), str(text_deck), str(work / "text_loss_render"), "--existing-pdf", str(fake_pdf_path), "--map", str(text_map), "--out-report", str(work / "text_loss_audit.json")], expect=1)
    text_loss = json.loads((work / "text_loss_audit.json").read_text(encoding="utf-8"))
    assert text_loss["verdict"] == "FAIL" and any("missing or truncating text" in e for e in text_loss["errors"])

    # No renderer available: editable PPTX survives, but the pipeline must downgrade to partial.
    no_tools = work / "no_external_tools"
    no_tools.mkdir()
    env_no_tools = os.environ.copy()
    env_no_tools["PATH"] = str(no_tools)
    partial_plan = build_plan_base(template, sources=source)
    partial_plan["slides"] = [{"id": "partial", "layout": 1, "title": "Renderer missing fallback", "seconds": 20, "evidence": ["S1"], "notes": {"guide": "Only editable PPTX and OOXML audit are available."}}]
    partial_plan_path = work / "partial_plan.json"
    write_json(partial_plan_path, partial_plan)
    partial_out = work / "partial_out"
    run([PY, str(ROOT / "scripts/run_pipeline.py"), "--plan", str(partial_plan_path), "--out-dir", str(partial_out), "--dpi", "100"], env=env_no_tools, expect=2)
    partial_result = json.loads((partial_out / "result.json").read_text(encoding="utf-8"))
    assert partial_result["status"] == "partial" and (partial_out / "presentation.pptx").is_file()

    unknown = build_plan_base(template, sources=source)
    unknown["slides"] = [{"id": "unknown", "layout": 1, "title": "Unknown evidence", "seconds": 20, "evidence": ["MISSING"], "notes": {"guide": "negative"}}]
    unknown_path = work / "unknown.json"
    write_json(unknown_path, unknown)
    u = run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(unknown_path), str(work / "unknown.pptx"), "--out-map", str(work / "unknown_map.json")], expect=1)
    assert "unknown evidence" in u.stderr.lower() or "unknown" in u.stderr.lower()

    unclassified = build_plan_base(template, sources=[{"id": "S1", "file": "source.pdf", "locator": "PDF p.1", "evidence_kind": "unclassified"}])
    unclassified["slides"] = [{"id": "unclassified", "layout": 1, "title": "Unclassified evidence", "seconds": 20, "evidence": ["S1"], "notes": {"guide": "negative"}}]
    unclassified_path = work / "unclassified.json"
    write_json(unclassified_path, unclassified)
    uc = run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(unclassified_path), str(work / "unclassified.pptx"), "--out-map", str(work / "unclassified_map.json")], expect=1)
    assert "intake-only" in uc.stderr

    malformed_evidence = build_plan_base(template, sources=source)
    malformed_evidence["slides"] = [{"id": "bad_evidence_type", "layout": 1, "title": "Malformed evidence ID", "seconds": 20, "evidence": [{"not": "a string"}], "notes": {"guide": "negative"}}]
    malformed_path = work / "malformed_evidence.json"
    write_json(malformed_path, malformed_evidence)
    me = run([PY, str(ROOT / "scripts/build_deck.py"), "build", str(malformed_path), str(work / "malformed_evidence.pptx"), "--out-map", str(work / "malformed_evidence_map.json")], expect=1)
    assert "evidence IDs must be non-empty strings" in me.stderr

    bad_args = run([PY, str(ROOT / "scripts/render_and_audit.py")], expect=2)
    assert "usage:" in bad_args.stderr.lower()
    return {"out_of_bounds": "caught", "overlap": overlap_audit["verdict"], "white_on_white": white_audit["verdict"], "text_truncation": text_loss["verdict"], "missing_renderer": partial_result["status"], "unknown_evidence": "caught", "unclassified_evidence": "caught", "malformed_evidence_id": "caught", "invalid_cli": "argparse rc=2"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep-work", type=Path, default=None, help="keep all generated red-team artifacts in this directory for manual inspection")
    args = parser.parse_args()
    required = ["soffice", "pdftotext", "pdftoppm"]
    missing = [name for name in required if shutil.which(name) is None]
    if missing:
        raise SystemExit(f"Required external test tools missing: {missing}. Install LibreOffice and Poppler to run the full red-team suite.")
    if args.keep_work:
        work = args.keep_work.resolve()
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        cleanup = False
    else:
        td = tempfile.TemporaryDirectory(prefix="paper_to_ppt_zero_trust_")
        work = Path(td.name)
        cleanup = True
    try:
        results = {}
        for label, test_fn in (
            ("intake_and_scaffold", test_intake_and_scaffold),
            ("anti_mock_environment", test_antimock),
            ("fuzz_and_pixel_content", test_fuzz_and_pixel),
            ("edit_mode_and_notes", test_edit_mode),
            ("negative_paths", test_negative_paths),
        ):
            print(f"[RUN] {label}", flush=True)
            results[label] = test_fn(work)
            print(f"[PASS] {label}", flush=True)
        print(json.dumps({"status": "PASS", "test_suite": "zero_trust_redteam", "work_dir": str(work) if not cleanup else None, "results": results}, ensure_ascii=False, indent=2))
    finally:
        if cleanup:
            td.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
