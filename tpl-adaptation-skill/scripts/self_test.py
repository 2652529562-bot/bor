#!/usr/bin/env python3
"""Pure-OOXML end-to-end self-test for academic-presentation-template-adaptation v8 (zero python-pptx dependency)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as E

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from deck import DOC_REL, EMU, NS, PML_TYPES, new_document, sub, tag  # noqa: E402


def _xml_bytes(el) -> bytes:
    return E.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)


def _add_ph_shape(tree, sid: int, name: str, ph_type: str, ph_idx: int, box_in: tuple[float, float, float, float], text: str = "", font_sz_pt: int = 18):
    sp = sub(tree, "p:sp")
    nv = sub(sp, "p:nvSpPr")
    sub(nv, "p:cNvPr", id=sid, name=name)
    sub(sub(nv, "p:cNvSpPr"), "a:spLocks", noGrp="1")
    nvpr = sub(nv, "p:nvPr")
    ph_attrs = {"type": ph_type}
    if ph_idx != 0:
        ph_attrs["idx"] = str(ph_idx)
    sub(nvpr, "p:ph", **ph_attrs)
    pr = sub(sp, "p:spPr")
    xfrm = sub(pr, "a:xfrm")
    sub(xfrm, "a:off", x=round(box_in[0] * EMU), y=round(box_in[1] * EMU))
    sub(xfrm, "a:ext", cx=round(box_in[2] * EMU), cy=round(box_in[3] * EMU))
    sub(sub(pr, "a:prstGeom", prst="rect"), "a:avLst")
    body = sub(sp, "p:txBody")
    sub(body, "a:bodyPr")
    sub(body, "a:lstStyle")
    p = sub(body, "a:p")
    r = sub(p, "a:r")
    rpr = sub(r, "a:rPr", lang="en-US", sz=str(font_sz_pt * 100))
    sub(sub(rpr, "a:solidFill"), "a:srgbClr", val="0F172A")
    sub(r, "a:t").text = text
    return sp


def make_pure_ooxml_deck(
    path: Path,
    width_in: float = 13.3333,
    height_in: float = 7.5,
    is_potx: bool = False,
    notes_list: list[str] | None = None,
    blank_slide2_body: bool = False,
) -> None:
    """Create a valid minimal PPTX or POTX package using only lxml + zipfile (zero python-pptx)."""
    parts: dict[str, bytes] = {}
    w_emu = round(width_in * EMU)
    h_emu = round(height_in * EMU)

    # [Content_Types].xml
    ct = E.Element(tag("ct:Types"), nsmap={None: NS["ct"]})
    sub(ct, "ct:Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
    sub(ct, "ct:Default", Extension="xml", ContentType="application/xml")
    main_mime = PML_TYPES + ("template.main+xml" if is_potx else "presentation.main+xml")
    sub(ct, "ct:Override", PartName="/ppt/presentation.xml", ContentType=main_mime)
    sub(ct, "ct:Override", PartName="/ppt/slideMasters/slideMaster1.xml", ContentType=PML_TYPES + "slideMaster+xml")
    sub(ct, "ct:Override", PartName="/ppt/slideLayouts/slideLayout1.xml", ContentType=PML_TYPES + "slideLayout+xml")
    sub(ct, "ct:Override", PartName="/ppt/slideLayouts/slideLayout2.xml", ContentType=PML_TYPES + "slideLayout+xml")
    sub(ct, "ct:Override", PartName="/ppt/slides/slide1.xml", ContentType=PML_TYPES + "slide+xml")
    sub(ct, "ct:Override", PartName="/ppt/slides/slide2.xml", ContentType=PML_TYPES + "slide+xml")
    sub(ct, "ct:Override", PartName="/ppt/theme/theme1.xml", ContentType="application/vnd.openxmlformats-officedocument.theme+xml")
    parts["[Content_Types].xml"] = _xml_bytes(ct)

    # _rels/.rels
    root_rels = E.Element(tag("rel:Relationships"), nsmap={None: NS["rel"]})
    sub(root_rels, "rel:Relationship", Id="rId1", Type=DOC_REL + "officeDocument", Target="ppt/presentation.xml")
    parts["_rels/.rels"] = _xml_bytes(root_rels)

    # ppt/theme/theme1.xml
    theme = E.Element(tag("a:theme"), nsmap={"a": NS["a"]}, name="AcademicTheme")
    te = sub(theme, "a:themeElements")
    cs = sub(te, "a:clrScheme", name="Academic")
    for k, val in [
        ("dk1", "0F172A"), ("lt1", "FFFFFF"), ("dk2", "334155"), ("lt2", "F1F5F9"),
        ("accent1", "1D4ED8"), ("accent2", "0F766E"), ("accent3", "D97706"), ("accent4", "7C3AED"),
        ("accent5", "BE123C"), ("accent6", "0284C7"), ("hlink", "2563EB"), ("folHlink", "7C3AED"),
    ]:
        sub(sub(cs, f"a:{k}"), "a:srgbClr", val=val)
    fs = sub(te, "a:fontScheme", name="AcademicFonts")
    maj = sub(fs, "a:majorFont")
    sub(maj, "a:latin", typeface="DejaVu Sans")
    sub(maj, "a:ea", typeface="Noto Sans CJK SC")
    sub(maj, "a:cs", typeface="DejaVu Sans")
    minf = sub(fs, "a:minorFont")
    sub(minf, "a:latin", typeface="DejaVu Sans")
    sub(minf, "a:ea", typeface="Noto Sans CJK SC")
    sub(minf, "a:cs", typeface="DejaVu Sans")
    sub(te, "a:fmtScheme", name="Office")
    parts["ppt/theme/theme1.xml"] = _xml_bytes(theme)

    # ppt/slideMasters/slideMaster1.xml
    sm = new_document("sldMaster")
    sm.remove(sm.find("p:clrMapOvr", NS))
    sub(sm, "p:clrMap", bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2", **{f"accent{i}": f"accent{i}" for i in range(1, 7)}, hlink="hlink", folHlink="folHlink")
    llst = sub(sm, "p:sldLayoutIdLst")
    sub(llst, "p:sldLayoutId", id="2147483649", **{tag("r:id"): "rId1"})
    sub(llst, "p:sldLayoutId", id="2147483650", **{tag("r:id"): "rId2"})
    parts["ppt/slideMasters/slideMaster1.xml"] = _xml_bytes(sm)

    sm_rels = E.Element(tag("rel:Relationships"), nsmap={None: NS["rel"]})
    sub(sm_rels, "rel:Relationship", Id="rId1", Type=DOC_REL + "slideLayout", Target="../slideLayouts/slideLayout1.xml")
    sub(sm_rels, "rel:Relationship", Id="rId2", Type=DOC_REL + "slideLayout", Target="../slideLayouts/slideLayout2.xml")
    sub(sm_rels, "rel:Relationship", Id="rId3", Type=DOC_REL + "theme", Target="../theme/theme1.xml")
    parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = _xml_bytes(sm_rels)

    # slideLayout1 (Title Slide) & slideLayout2 (Title and Content)
    for lidx, (lname, ltype, phs) in enumerate([
        ("Title Slide", "title", [
            ("Title 1", "ctrTitle", 0, (0.8, 1.8, width_in - 1.6, 1.4), "Template Title", 34),
            ("Subtitle 2", "subTitle", 1, (0.8, 3.5, width_in - 1.6, 1.2), "Template Subtitle", 20),
        ]),
        ("Title and Content", "obj", [
            ("Title 1", "title", 0, (0.6, 0.4, width_in - 1.2, 0.9), "Content Title", 24),
            ("Content Placeholder 2", "body", 1, (0.6, 1.5, width_in - 1.2, height_in - 2.1), "Body text", 16),
        ]),
    ], 1):
        sl = new_document("sldLayout")
        sl.set("type", ltype)
        sl.find("p:cSld", NS).set("name", lname)
        stree = sl.find("p:cSld/p:spTree", NS)
        for sid, (nm, pt, pidx, bx, txt, fsz) in enumerate(phs, 2):
            _add_ph_shape(stree, sid, nm, pt, pidx, bx, txt, fsz)
        parts[f"ppt/slideLayouts/slideLayout{lidx}.xml"] = _xml_bytes(sl)
        sl_rels = E.Element(tag("rel:Relationships"), nsmap={None: NS["rel"]})
        sub(sl_rels, "rel:Relationship", Id="rId1", Type=DOC_REL + "slideMaster", Target="../slideMasters/slideMaster1.xml")
        parts[f"ppt/slideLayouts/_rels/slideLayout{lidx}.xml.rels"] = _xml_bytes(sl_rels)

    # slide1 & slide2
    slide_configs = [
        (1, [
            ("Title 1", "ctrTitle", 0, (0.8, 1.8, width_in - 1.6, 1.4), "Target Cover", 34),
            ("Subtitle 2", "subTitle", 1, (0.8, 3.5, width_in - 1.6, 1.2), "Target Subtitle", 20),
        ]),
        (2, [
            ("Title 1", "title", 0, (0.6, 0.4, width_in - 1.2, 0.9), "Content Slide", 24),
            ("Content Placeholder 2", "body", 1, (0.6, 1.5, width_in - 1.2, height_in - 2.1), "" if blank_slide2_body else "Sample body content", 16),
        ]),
    ]
    for sidx, phs in slide_configs:
        sd = new_document("sld")
        stree = sd.find("p:cSld/p:spTree", NS)
        for sid, (nm, pt, pidx, bx, txt, fsz) in enumerate(phs, 2):
            _add_ph_shape(stree, sid, nm, pt, pidx, bx, txt, fsz)
        parts[f"ppt/slides/slide{sidx}.xml"] = _xml_bytes(sd)
        sd_rels = E.Element(tag("rel:Relationships"), nsmap={None: NS["rel"]})
        sub(sd_rels, "rel:Relationship", Id="rId1", Type=DOC_REL + "slideLayout", Target=f"../slideLayouts/slideLayout{sidx}.xml")
        parts[f"ppt/slides/_rels/slide{sidx}.xml.rels"] = _xml_bytes(sd_rels)

    # presentation.xml
    prs = E.Element(tag("p:presentation"), nsmap={k: NS[k] for k in ("p", "r", "a")})
    ml = sub(prs, "p:sldMasterIdLst")
    sub(ml, "p:sldMasterId", id="2147483648", **{tag("r:id"): "rId1"})
    slst = sub(prs, "p:sldIdLst")
    sub(slst, "p:sldId", id="256", **{tag("r:id"): "rId2"})
    sub(slst, "p:sldId", id="257", **{tag("r:id"): "rId3"})
    sub(prs, "p:sldSz", cx=w_emu, cy=h_emu)
    sub(prs, "p:notesSz", cx=6858000, cy=9144000)
    parts["ppt/presentation.xml"] = _xml_bytes(prs)

    prs_rels = E.Element(tag("rel:Relationships"), nsmap={None: NS["rel"]})
    sub(prs_rels, "rel:Relationship", Id="rId1", Type=DOC_REL + "slideMaster", Target="slideMasters/slideMaster1.xml")
    sub(prs_rels, "rel:Relationship", Id="rId2", Type=DOC_REL + "slide", Target="slides/slide1.xml")
    sub(prs_rels, "rel:Relationship", Id="rId3", Type=DOC_REL + "slide", Target="slides/slide2.xml")
    sub(prs_rels, "rel:Relationship", Id="rId4", Type=DOC_REL + "theme", Target="theme/theme1.xml")
    parts["ppt/_rels/presentation.xml.rels"] = _xml_bytes(prs_rels)

    with ZipFile(path, "w", ZIP_DEFLATED) as zf:
        for k, v in sorted(parts.items()):
            zf.writestr(k, v)


def _make_synthetic_pdf(pdf_path: Path, png_path: Path) -> None:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (640, 360), (248, 250, 252))
    dr = ImageDraw.Draw(im)
    dr.rectangle([40, 40, 260, 300], fill=(100, 116, 139))
    dr.rectangle([320, 20, 540, 300], fill=(29, 78, 216))
    dr.text((40, 320), "Figure 1. Efficiency Comparison", fill=(15, 23, 42))
    im.save(png_path)

    # Dependency-free single-page PDF with a real text layer (so intake extracts
    # text and figure/section anchors instead of flagging the page as scanned).
    lines = [
        "Paper Title: Bi-Layer Hydrogel Doubles Synthetic Flux",
        "Abstract",
        "We report a bi-layer hydrogel that reaches 92.6% efficiency, up from 71.2% for the control (n=5).",
        "1 Results",
        "Figure 1. Efficiency reaches 92.6% under 10 suns.",
        "Variant B: 92.6 +/- 1.1 %. Control: 71.2 +/- 0.9 %.",
    ]
    content = b"BT /F1 12 Tf 60 720 Td 14 TL\n"
    for ln in lines:
        safe = ln.encode("latin-1", "replace").decode("latin-1")
        content += f"({safe}) Tj T*\n".encode("latin-1")
    content += b"ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    pdf_path.write_bytes(bytes(out))


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        tpl = d / "target_template.potx"
        make_pure_ooxml_deck(tpl, is_potx=True)

        starter = d / "starting_deck.pptx"
        make_pure_ooxml_deck(starter, is_potx=False, blank_slide2_body=True)

        pdf_p = d / "paper.pdf"
        fig_p = d / "fig1.png"
        _make_synthetic_pdf(pdf_p, fig_p)

        work = d / "work"
        subprocess.run([sys.executable, str(SCRIPTS / "intake.py"), "extract", str(pdf_p), "--work-dir", str(work)], check=True)
        subprocess.run([sys.executable, str(SCRIPTS / "adapter.py"), "inspect", str(tpl), "--audit", str(work / "tpl_inv.json")], check=True)

        plan_p = d / "plan.json"
        plan_p.write_text(json.dumps({
            "template": str(tpl),
            "starting_deck": str(starter),
            "slides": [
                {
                    "id": "cover",
                    "source_slide": 1,
                    "from_slide": 1,
                    "notes": "Opening cover slide.",
                    "text": [
                        {"placeholder": 0, "paragraphs": "Bi-Layer Hydrogel Achieves **92.6%** Efficiency"},
                        {"placeholder": 1, "paragraphs": "**Zero-Dependency Pure OOXML** · POTX Template Preserved"},
                    ],
                },
                {
                    "id": "results",
                    "layout_index": 2,
                    "notes": "Native bar chart and summary table.",
                    "title": "Variant B Raises Efficiency to **92.6%** (n=5)",
                    "source_ref": "paper.pdf#p1 (§1 Results)",
                    "figures": [{"id": "fig1", "source": str(fig_p), "source_ref": "paper.pdf#p1 (Figure 1)", "box": [0.6, 1.6, 5.8, 4.2]}],
                    "textboxes": [{
                        "box_in": [6.8, 1.6, 5.8, 4.2],
                        "fill": "#F8FAFC",
                        "line": "#CBD5E1",
                        "bullets": [
                            "**核心提升:** 效率提升 +21.4 个百分点",
                            "**模板保真:** 母版、版式与主题字节 100% 不变",
                        ],
                    }],
                },
            ],
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        out_dir = d / "out"
        run_proc = subprocess.run([sys.executable, str(SCRIPTS / "run_pipeline.py"), "--plan", str(plan_p), "--out-dir", str(out_dir), "--dpi", "100", "--intake", str(work / "intake-manifest.json")])
        assert run_proc.returncode in (0, 3), f"run_pipeline rc={run_proc.returncode}"
        fid = json.loads((out_dir / "template-fidelity.json").read_text(encoding="utf-8"))
        rr = json.loads((out_dir / "render-audit.json").read_text(encoding="utf-8"))
        res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        assert fid["status"] == "passed" and not fid["errors"], fid
        assert rr["verdict"] in ("PASS", "WARN") and rr["slides_total"] == 2 and not rr["errors"], rr
        for k in ("case_id", "status", "sources", "evidence_map", "change_records", "uncertainty"):
            assert k in res, f"missing {k} in result.json"
        assert len(res["evidence_map"]) == 2 and all(e["mapped"] for e in res["evidence_map"]), res["evidence_map"]
        assert res["change_records"]["shared_masters_sha256"] and len(res["change_records"]["per_slide_changes"]) == 2, res["change_records"]
        print(json.dumps({"status": "ALL_PASS", "slides": len(fid["slides"]), "verdict": rr["verdict"], "mapped_pages": sum(1 for e in res["evidence_map"] if e["mapped"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
