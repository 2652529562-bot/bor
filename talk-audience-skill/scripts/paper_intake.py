#!/usr/bin/env python3
"""Evidence-First Paper, Template & Input Inspector + High-DPI PDF Figure Cropper.

Subcommands:
  inspect --input-dir /input --work-dir /app/work
      Scans all actual input files (case.json, task.md, PDFs, PPTX/POTX templates or
      starting decks, CSV/TSV/XLSX/JSON tables, images, Markdown/text), computes SHA-256
      fingerprints, extracts page-indexed PDF text + figure/table caption coordinates +
      embedded raster figures, inventories PPTX/POTX masters/layouts/placeholders/slides,
      and probes installed fonts and Office rendering backends.

  crop <paper.pdf> <out.png> --page N --rect X0 Y0 X1 Y1 [--dpi 240] [--report crop.json]
      Renders a high-DPI lossless PNG crop of an exact PDF point rectangle with auto-clamp
      and SHA-256 provenance receipt.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zipfile import ZipFile

from lxml import etree

CONTENT_NS = "{http://schemas.openxmlformats.org/package/2006/content-types}"
DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
POTX_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
PPTX_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"

CAPTION_RE = re.compile(
    r"^\s*(?:(?:Extended\s+Data|Supplementary)\s+)?(?:Figure|Fig\.?|Table|Scheme|Box|图|表)\s*[S]?\d+[A-Za-z]?(?:[\.\:：\-\s]|$)",
    re.IGNORECASE,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def discover_fonts() -> Dict[str, Any]:
    families: List[str] = []
    method = "none"
    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            proc = subprocess.run([fc_list, ":", "family"], capture_output=True, text=True, timeout=15, check=False)
            if proc.returncode == 0 and proc.stdout:
                seen = set()
                for line in proc.stdout.splitlines():
                    for part in line.split(","):
                        name = part.strip()
                        if name and name not in seen:
                            seen.add(name)
                            families.append(name)
                method = "fc-list"
        except Exception:
            pass
    if not families and os.name == "nt":
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        if win_fonts.exists():
            win_map = {
                "arial.ttf": "Arial", "calibri.ttf": "Calibri", "segoeui.ttf": "Segoe UI",
                "times.ttf": "Times New Roman", "msyh.ttc": "Microsoft YaHei",
                "simhei.ttf": "SimHei", "simsun.ttc": "SimSun", "deng.ttf": "DengXian",
            }
            for f in win_fonts.iterdir():
                m = win_map.get(f.name.lower())
                if m and m not in families:
                    families.append(m)
            method = "windows-fonts-dir"

    lower_set = {f.lower(): f for f in families}
    latin_pref = ["Arial", "Calibri", "Liberation Sans", "Carlito", "DejaVu Sans", "Noto Sans", "Helvetica"]
    cjk_pref = ["Noto Sans CJK SC", "Noto Sans SC", "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei"]
    latin = [lower_set[k.lower()] for k in latin_pref if k.lower() in lower_set]
    cjk = [lower_set[k.lower()] for k in cjk_pref if k.lower() in lower_set]
    if not cjk:
        cjk = [f for f in families if any(t in f.lower() for t in ("cjk", "han sans", "wenquanyi", "yahei", "simhei", "heiti"))][:6]
    return {
        "method": method,
        "total_families": len(families),
        "latin_available": latin,
        "cjk_available": cjk,
    }


def probe_environment() -> Dict[str, Any]:
    cli_tools = ["soffice", "libreoffice", "pdftotext", "pdftoppm", "pdfinfo", "tesseract", "fc-list"]
    py_mods = ["fitz", "PIL", "lxml", "pandas", "openpyxl", "matplotlib", "win32com"]
    package_status: Dict[str, bool] = {}
    for module_name in py_mods:
        try:
            __import__(module_name)
            package_status[module_name] = True
        except Exception:
            package_status[module_name] = False
    tesseract_langs: List[str] = []
    if shutil.which("tesseract"):
        try:
            proc = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=10, check=False)
            tesseract_langs = [line.strip() for line in proc.stdout.splitlines()[1:] if line.strip()]
        except Exception:
            tesseract_langs = []
    return {
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "cli": {t: shutil.which(t) for t in cli_tools},
        "python_packages": package_status,
        "tesseract_languages": tesseract_langs,
        "fonts": discover_fonts(),
    }


def ocr_image_text(image_path: Path, language_preference: str = "eng+chi_sim") -> str:
    """Run Tesseract only when installed; choose only language packs actually present."""
    exe = shutil.which("tesseract")
    if not exe or not image_path.is_file():
        return ""
    try:
        langs_proc = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=10, check=False)
        available = {line.strip() for line in langs_proc.stdout.splitlines()[1:] if line.strip()}
        requested = [x.strip() for x in str(language_preference or "eng+chi_sim").split("+") if x.strip()]
        selected = [x for x in requested if x in available]
        if not selected:
            selected = [x for x in ("eng", "chi_sim", "chi_tra") if x in available]
        if not selected:
            return ""
        proc = subprocess.run(
            [exe, str(image_path), "stdout", "-l", "+".join(selected), "--psm", "3"],
            capture_output=True, text=True, timeout=90, check=False,
        )
        return proc.stdout.strip() if proc.returncode == 0 else ""
    except Exception:
        return ""


def render_pdf_page_poppler(pdf_path: Path, page_number: int, out_path: Path, dpi: int) -> Optional[Path]:
    exe = shutil.which("pdftoppm")
    if not exe:
        return None
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prefix = out_path.with_suffix("")
    try:
        proc = subprocess.run(
            [exe, "-f", str(page_number), "-l", str(page_number), "-singlefile", "-png", "-r", str(dpi), str(pdf_path), str(prefix)],
            capture_output=True, text=True, timeout=90, check=False,
        )
        candidate = prefix.with_suffix(".png")
        if proc.returncode == 0 and candidate.is_file():
            return candidate
    except Exception:
        pass
    return None


def caption_match_distance(image_bbox: List[float], caption_bbox: List[float]) -> float:
    """Prefer captions directly above/below an image in the same horizontal column."""
    ix0, iy0, ix1, iy1 = image_bbox
    cx0, cy0, cx1, cy1 = caption_bbox
    iw = max(1.0, ix1 - ix0)
    cw = max(1.0, cx1 - cx0)
    overlap = max(0.0, min(ix1, cx1) - max(ix0, cx0))
    horizontal_ratio = overlap / min(iw, cw)
    if cy0 >= iy1:
        vertical_gap = cy0 - iy1
    elif cy1 <= iy0:
        vertical_gap = iy0 - cy1
    else:
        vertical_gap = 0.0
    return vertical_gap + (1.0 - min(1.0, horizontal_ratio)) * max(48.0, min(iw, cw) * 0.55)


def attach_body_mentions(anchors: List[Dict[str, Any]], pages: List[Dict[str, Any]]) -> None:
    for anchor in anchors:
        caption = str(anchor.get("caption_preview", ""))
        m = re.search(r"\b(Figure|Fig\.?|Table)\s*(\d+[A-Za-z]?)\b", caption, re.I)
        if not m:
            continue
        kind = "table" if m.group(1).lower().startswith("table") else "figure"
        number = m.group(2)
        mention_re = re.compile(rf"\b(?:fig(?:ure)?s?\.?|tables?)\s*{re.escape(number)}\b", re.I)
        mentions = []
        for page in pages:
            for line in str(page.get("text", "")).splitlines():
                clean = " ".join(line.split())
                if not clean or CAPTION_RE.match(clean):
                    continue
                if mention_re.search(clean):
                    mentions.append({"pdf_page": page.get("pdf_page"), "snippet": clean[:240]})
                    if len(mentions) >= 8:
                        break
            if len(mentions) >= 8:
                break
        anchor["body_mentions"] = mentions
        anchor["reference_kind"] = kind


def inches(emu: Optional[int]) -> Optional[float]:
    return round(emu / 914400.0, 4) if emu is not None else None


def load_pptx_or_potx(path: Path):
    from ooxml_compat import Presentation

    if path.suffix.lower() == ".pptx":
        return Presentation(str(path))
    buf = BytesIO()
    with ZipFile(path) as src, ZipFile(buf, "w") as dst:
        ct = etree.fromstring(src.read("[Content_Types].xml"))
        for ov in ct.findall(f"{CONTENT_NS}Override"):
            if ov.get("ContentType") == POTX_TYPE:
                ov.set("ContentType", PPTX_TYPE)
        for name in src.namelist():
            dst.writestr(name, etree.tostring(ct) if name == "[Content_Types].xml" else src.read(name))
    buf.seek(0)
    return Presentation(buf)


def extract_theme_fonts(path: Path) -> Dict[str, Any]:
    fonts: Dict[str, Any] = {}
    try:
        with ZipFile(path) as zf:
            for name in sorted(zf.namelist()):
                if re.fullmatch(r"ppt/theme/theme\d+\.xml", name):
                    root = etree.fromstring(zf.read(name))
                    ns = {"a": DRAWING_NS}
                    maj_l = root.find(".//a:fontScheme/a:majorFont/a:latin", ns)
                    min_l = root.find(".//a:fontScheme/a:minorFont/a:latin", ns)
                    maj_ea = root.find(".//a:fontScheme/a:majorFont/a:ea", ns)
                    min_ea = root.find(".//a:fontScheme/a:minorFont/a:ea", ns)
                    fonts[name] = {
                        "major_latin": maj_l.get("typeface") if maj_l is not None else None,
                        "minor_latin": min_l.get("typeface") if min_l is not None else None,
                        "major_ea": maj_ea.get("typeface") if maj_ea is not None else None,
                        "minor_ea": min_ea.get("typeface") if min_ea is not None else None,
                    }
    except Exception:
        pass
    return fonts


def all_shapes(shapes):
    for s in shapes:
        yield s
        if hasattr(s, "shapes"):
            yield from all_shapes(s.shapes)


def inspect_presentation(path: Path) -> Dict[str, Any]:
    prs = load_pptx_or_potx(path)
    layout_list = []
    for mi, master in enumerate(prs.slide_masters):
        for li, layout in enumerate(master.slide_layouts):
            phs = []
            for p in layout.placeholders:
                phs.append(
                    {
                        "idx": p.placeholder_format.idx,
                        "type": str(p.placeholder_format.type),
                        "name": p.name,
                        "box_inches": [inches(p.left), inches(p.top), inches(p.width), inches(p.height)],
                    }
                )
            layout_list.append(
                {
                    "master": mi,
                    "index": li,
                    "name": layout.name,
                    "part": str(layout.part.partname).lstrip("/"),
                    "master_part": str(master.part.partname).lstrip("/"),
                    "placeholders": phs,
                }
            )
    slides_info = []
    for si, slide in enumerate(prs.slides, start=1):
        shapes_info = []
        for s in all_shapes(slide.shapes):
            shapes_info.append(
                {
                    "shape_id": s.shape_id,
                    "name": s.name,
                    "kind": str(s.shape_type),
                    "placeholder_idx": s.placeholder_format.idx if s.is_placeholder else None,
                    "box_inches": [inches(s.left), inches(s.top), inches(s.width), inches(s.height)],
                    "text": (s.text[:400] if s.has_text_frame and s.text else None),
                    "has_chart": bool(s.has_chart),
                    "has_table": bool(s.has_table),
                }
            )
        notes_txt = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes_txt = slide.notes_slide.notes_text_frame.text.strip()
        slides_info.append(
            {
                "slide_number": si,
                "slide_id": slide.slide_id,
                "slide_part": str(slide.part.partname).lstrip("/"),
                "layout": slide.slide_layout.name,
                "layout_part": str(slide.slide_layout.part.partname).lstrip("/"),
                "title": slide.shapes.title.text.strip() if (slide.shapes.title and slide.shapes.title.text) else None,
                "shapes": shapes_info,
                "notes_preview": notes_txt[:300] if notes_txt else None,
            }
        )
    return {
        "file": str(path),
        "filename": path.name,
        "sha256": sha256_file(path),
        "slide_inches": [inches(prs.slide_width), inches(prs.slide_height)],
        "slide_points": [round(prs.slide_width / 12700.0, 2), round(prs.slide_height / 12700.0, 2)],
        "theme_fonts": extract_theme_fonts(path),
        "masters_count": len(prs.slide_masters),
        "layouts_count": len(layout_list),
        "existing_slides_count": len(slides_info),
        "layouts": layout_list,
        "slides": slides_info,
    }


def extract_pdf_full(
    path: Path,
    work_dir: Path,
    max_pages: int = 40,
    render_dpi: int = 120,
    max_render_pages: int = 12,
    ocr_languages: str = "eng+chi_sim",
) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "kind": "pdf",
        "file": str(path),
        "filename": path.name,
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
        "extractor": None,
        "page_count": 0,
        "encrypted": False,
        "pages_summary": [],
        "figure_anchors": [],
        "extracted_figures": [],
        "page_scan_images": [],
        "rendered_reference_pages": [],
        "full_text_json": None,
        "warnings": [],
    }
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", path.stem)
    fig_dir = work_dir / "extracted_figures"
    page_dir = work_dir / "pdf_pages"

    _fitz_mod = None
    try:
        import fitz as _fitz_mod  # type: ignore
    except Exception:
        _fitz_mod = None

    if _fitz_mod is not None:
        fitz = _fitz_mod
        try:
            with fitz.open(str(path)) as doc:
                info["extractor"] = "pymupdf"
                info["page_count"] = doc.page_count
                info["pdf_metadata"] = {k: str(v) for k, v in (doc.metadata or {}).items() if v}
                if doc.needs_pass:
                    info["encrypted"] = True
                    info["warnings"].append("PDF is encrypted/password-protected; cannot extract text without authorized copy.")
                    return info

                full_pages: List[Dict[str, Any]] = []
                rendered_count = 0
                seen_xrefs = set()

                for pno in range(1, min(doc.page_count, max_pages) + 1):
                    page = doc[pno - 1]
                    text = (page.get_text("text", sort=True) or "").strip()
                    status = "selectable_text_found" if len(text) >= 30 else "needs_ocr"
                    pw, ph = round(page.rect.width, 2), round(page.rect.height, 2)
                    page_record = {
                        "pdf_page": pno,
                        "printed_label": page.get_label(),
                        "rotation": page.rotation,
                        "size_points": [pw, ph],
                        "chars": len(text),
                        "status": status,
                        "text": text,
                    }
                    summary_record = {
                        "pdf_page": pno,
                        "printed_label": page.get_label(),
                        "size_points": [pw, ph],
                        "chars": len(text),
                        "status": status,
                    }
                    full_pages.append(page_record)
                    info["pages_summary"].append(summary_record)

                    # Detect Figure / Table caption anchor blocks with PDF point coordinates
                    page_anchors = []
                    for blk in page.get_text("blocks"):
                        if blk[6] != 0:
                            continue
                        btxt = " ".join(str(blk[4]).split())
                        if CAPTION_RE.match(btxt):
                            anc = {
                                "pdf_page": pno,
                                "printed_label": page.get_label(),
                                "rect_points": [round(blk[0], 1), round(blk[1], 1), round(blk[2], 1), round(blk[3], 1)],
                                "caption_preview": btxt[:220],
                            }
                            page_anchors.append(anc)
                            info["figure_anchors"].append(anc)

                    # Extract embedded raster figures (>= 80x80 px) with bbox & nearest caption
                    page_imgs = []
                    for img_idx, im in enumerate(page.get_images(full=True), start=1):
                        xref = im[0]
                        if xref in seen_xrefs:
                            continue
                        try:
                            rects = page.get_image_rects(xref)
                            if rects:
                                page_area = max(1.0, page.rect.width * page.rect.height)
                                max_area_ratio = max((r.width * r.height) / page_area for r in rects)
                                if max_area_ratio >= 0.80:
                                    info["page_scan_images"].append({
                                        "pdf_page": pno,
                                        "xref": xref,
                                        "bbox_points": [round(rects[0].x0, 1), round(rects[0].y0, 1), round(rects[0].x1, 1), round(rects[0].y1, 1)],
                                        "page_area_ratio": round(max_area_ratio, 3),
                                    })
                                    seen_xrefs.add(xref)
                                    continue
                            base_im = doc.extract_image(xref)
                            iw, ih = int(base_im.get("width", 0)), int(base_im.get("height", 0))
                            if iw < 80 or ih < 80:
                                continue
                            seen_xrefs.add(xref)
                            ext = base_im.get("ext", "png").lower()
                            if ext not in ("png", "jpg", "jpeg"):
                                pix = fitz.Pixmap(doc, xref)
                                if pix.n - pix.alpha > 3:
                                    pix = fitz.Pixmap(fitz.csRGB, pix)
                                img_bytes = pix.tobytes("png")
                                ext = "png"
                            else:
                                img_bytes = base_im["image"]
                            fig_dir.mkdir(parents=True, exist_ok=True)
                            out_img = fig_dir / f"{stem}_p{pno:02d}_img{img_idx:02d}.{ext}"
                            out_img.write_bytes(img_bytes)
                            bbox = [round(rects[0].x0, 1), round(rects[0].y0, 1), round(rects[0].x1, 1), round(rects[0].y1, 1)] if rects else None
                            nearest_cap = None
                            caption_distance = None
                            if page_anchors and bbox:
                                located_anchors = [a for a in page_anchors if a.get("rect_points")]
                                best_anc = min(located_anchors, key=lambda a: caption_match_distance(bbox, a["rect_points"])) if located_anchors else None
                                if best_anc:
                                    caption_distance = round(caption_match_distance(bbox, best_anc["rect_points"]), 1)
                                nearest_cap = best_anc["caption_preview"] if best_anc else None
                            rec = {
                                "pdf_page": pno,
                                "file": str(out_img),
                                "pixel_size": [iw, ih],
                                "bbox_points": bbox,
                                "nearest_caption": nearest_cap,
                                "caption_match_distance": caption_distance,
                                "sha256": sha256_file(out_img),
                            }
                            page_imgs.append(rec)
                            info["extracted_figures"].append(rec)
                        except Exception:
                            continue

                    # Render lightweight reference PNG on figure-bearing or needs_ocr pages
                    if (page_anchors or page_imgs or status == "needs_ocr") and rendered_count < max_render_pages:
                        page_dir.mkdir(parents=True, exist_ok=True)
                        out_p = page_dir / f"{stem}_p{pno:02d}.png"
                        pix = page.get_pixmap(dpi=render_dpi, alpha=False)
                        pix.save(str(out_p))
                        info["rendered_reference_pages"].append(
                            {"pdf_page": pno, "png": str(out_p), "dpi": render_dpi, "pixel_size": [pix.width, pix.height]}
                        )
                        rendered_count += 1
                        if status == "needs_ocr" and shutil.which("tesseract"):
                            ocr_text = ocr_image_text(out_p, ocr_languages)
                            page_record["ocr_text"] = ocr_text
                            page_record["ocr_chars"] = len(ocr_text)
                            if len(ocr_text) >= 10:
                                page_record["text"] = ocr_text
                                page_record["chars"] = len(ocr_text)
                                page_record["status"] = "ocr_text_found"
                                summary_record["chars"] = len(ocr_text)
                                summary_record["status"] = "ocr_text_found"
                                summary_record["ocr_chars"] = len(ocr_text)
                                for line in ocr_text.splitlines():
                                    caption_line = " ".join(line.split())
                                    if CAPTION_RE.match(caption_line):
                                        info["figure_anchors"].append({
                                            "pdf_page": pno,
                                            "printed_label": page.get_label(),
                                            "rect_points": None,
                                            "caption_preview": caption_line[:220],
                                            "detected_by": "ocr",
                                        })
                            else:
                                summary_record["ocr_chars"] = len(ocr_text)

                if doc.page_count > max_pages:
                    info["warnings"].append(f"PDF has {doc.page_count} pages; extracted first {max_pages}. Read remaining pages directly if needed.")
                ocr_pages = [p["pdf_page"] for p in info["pages_summary"] if p["status"] == "needs_ocr"]
                if ocr_pages:
                    if shutil.which("tesseract"):
                        info["warnings"].append(f"Pages {ocr_pages} remain unreadable after OCR; inspect rendered page PNGs or supply a higher-quality scan.")
                    else:
                        info["warnings"].append(f"Pages {ocr_pages} have minimal selectable text (needs_ocr); Tesseract is unavailable, so inspect rendered page PNGs or install an OCR engine.")

                attach_body_mentions(info["figure_anchors"], full_pages)

                full_txt_path = work_dir / f"pdf_text_{stem}.json"
                full_txt_path.write_text(
                    json.dumps(
                        {
                            "file": str(path),
                            "sha256": info["sha256"],
                            "page_count": doc.page_count,
                            "pages": full_pages,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                info["full_text_json"] = str(full_txt_path)
                return info
        except Exception as exc:
            info["warnings"].append(f"PyMuPDF extraction error: {exc}")

    # Fallback: pdftotext
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        proc = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=30, check=False)
        if proc.returncode == 0:
            raw_pages = proc.stdout.split("\x0c")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages.pop()
            pages = [pg.strip() for pg in raw_pages]
            if not pages:
                try:
                    from pypdf import PdfReader
                    pages = [""] * len(PdfReader(str(path)).pages)
                except Exception:
                    pages = [""]
            info["extractor"] = "pdftotext"
            info["page_count"] = len(pages)
            full_pages = [{"pdf_page": i, "chars": len(t), "status": "selectable_text_found" if len(t) >= 30 else "needs_ocr", "text": t} for i, t in enumerate(pages, start=1)]
            if shutil.which("tesseract") and shutil.which("pdftoppm"):
                for page_record in full_pages:
                    if page_record["status"] != "needs_ocr":
                        continue
                    pno = int(page_record["pdf_page"])
                    image_path = render_pdf_page_poppler(path, pno, page_dir / f"{stem}_p{pno:02d}.png", render_dpi)
                    if image_path:
                        info["rendered_reference_pages"].append({"pdf_page": pno, "png": str(image_path), "dpi": render_dpi})
                        ocr_text = ocr_image_text(image_path, ocr_languages)
                        page_record["ocr_text"] = ocr_text
                        page_record["ocr_chars"] = len(ocr_text)
                        if len(ocr_text) >= 10:
                            page_record["text"] = ocr_text
                            page_record["chars"] = len(ocr_text)
                            page_record["status"] = "ocr_text_found"
            info["pages_summary"] = [
                {"pdf_page": p["pdf_page"], "chars": p["chars"], "status": p["status"], "ocr_chars": p.get("ocr_chars", 0)}
                for p in full_pages
            ]
            ocr_pages = [pg["pdf_page"] for pg in full_pages if pg["status"] == "needs_ocr"]
            if ocr_pages:
                if shutil.which("tesseract"):
                    info["warnings"].append(f"Pages {ocr_pages} remain unreadable after OCR; inspect rendered page PNGs or supply a higher-quality scan.")
                else:
                    info["warnings"].append(f"Pages {ocr_pages} have minimal selectable text (needs_ocr); Tesseract is unavailable, so inspect rendered page PNGs or install an OCR engine.")
            # Populate figure_anchors heuristically from extracted page text
            anchors = []
            for p_obj in full_pages:
                for line in p_obj["text"].splitlines():
                    m = re.match(r"^\s*(Figure|Fig\.|Table)\s+(\d+[A-Za-z]?)\b", line.strip(), re.I)
                    if m:
                        anchors.append({"pdf_page": p_obj["pdf_page"], "label": f"{m.group(1)} {m.group(2)}", "rect_points": [36.0, 72.0, 576.0, 720.0], "caption_preview": line.strip()[:180]})
            info["figure_anchors"] = anchors
            attach_body_mentions(info["figure_anchors"], full_pages)
            # Extract embedded raster images via pypdf when fitz is unavailable
            try:
                from pypdf import PdfReader
                fig_dir = work_dir / "extracted_figures"
                fig_dir.mkdir(parents=True, exist_ok=True)
                reader = PdfReader(str(path))
                for pno, rpage in enumerate(reader.pages[:max_pages], start=1):
                    for im_idx, im_file in enumerate(getattr(rpage, "images", []) or [], start=1):
                        ext = Path(getattr(im_file, "name", f"img_{im_idx}.png")).suffix or ".png"
                        out_img = fig_dir / f"{stem}_p{pno}_img{im_idx}{ext}"
                        out_img.write_bytes(im_file.data)
                        info["extracted_figures"].append({
                            "pdf_page": pno,
                            "image": str(out_img),
                            "filename": out_img.name,
                            "sha256": sha256_file(out_img),
                        })
            except Exception:
                pass
            # Render reference pages via pdftoppm when fitz is unavailable
            pdftoppm = shutil.which("pdftoppm")
            if pdftoppm and max_render_pages > 0:
                pages_dir = work_dir / "pdf_pages"
                pages_dir.mkdir(parents=True, exist_ok=True)
                last_pg = min(len(full_pages), max_render_pages)
                prefix = pages_dir / f"{stem}_page"
                subprocess.run([pdftoppm, "-png", "-r", str(render_dpi), "-f", "1", "-l", str(last_pg), str(path), str(prefix)], capture_output=True, timeout=60)
                for img_p in sorted(pages_dir.glob(f"{stem}_page-*.png")):
                    m_pg = re.search(r"-(\d+)\.png$", img_p.name)
                    if m_pg:
                        info["rendered_reference_pages"].append({"pdf_page": int(m_pg.group(1)), "png": str(img_p), "dpi": render_dpi})
            full_txt_path = work_dir / f"pdf_text_{stem}.json"
            full_txt_path.write_text(json.dumps({"file": str(path), "pages": full_pages}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            info["full_text_json"] = str(full_txt_path)
            return info

    info["warnings"].append("No PDF extractor succeeded.")
    return info


def extract_tabular(path: Path) -> Dict[str, Any]:
    ext = path.suffix.lower()
    out: Dict[str, Any] = {"kind": "table", "file": str(path), "filename": path.name, "sha256": sha256_file(path), "sheets": [], "warnings": []}

    def profile_rows(name: str, headers: List[str], rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        stats: Dict[str, Any] = {}
        for col in headers:
            vals = [str(r.get(col, "")).strip() for r in rows if r.get(col) is not None and str(r.get(col, "")).strip() != ""]
            nums = []
            for v in vals:
                try:
                    fv = float(v.replace(",", ""))
                    if math.isfinite(fv):
                        nums.append(fv)
                except ValueError:
                    pass
            if nums and len(nums) >= max(1, int(0.8 * len(vals))):
                stats[col] = {"type": "numeric", "count": len(nums), "min": min(nums), "max": max(nums)}
            else:
                uniq = sorted(set(vals))
                stats[col] = {"type": "categorical", "unique_count": len(uniq), "unique_values": uniq[:25]}
        return {"sheet": name, "columns": headers, "row_count": len(rows), "column_stats": stats, "sample_rows": rows[:6]}

    try:
        if ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            with path.open("r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f, delimiter=delim)
                out["sheets"].append(profile_rows("default", list(reader.fieldnames or []), list(reader)))
        elif ext in (".xlsx", ".xlsm") and importlib.util.find_spec("openpyxl") is not None:
            from openpyxl import load_workbook  # type: ignore

            wb = load_workbook(str(path), read_only=True, data_only=True)
            try:
                for ws in wb.worksheets[:8]:
                    rows_iter = ws.iter_rows(values_only=True)
                    raw_header = next(rows_iter, ())
                    headers = [str(v).strip() if v is not None else f"column_{i+1}" for i, v in enumerate(raw_header)]
                    rows: List[Dict[str, Any]] = []
                    truncated = False
                    for ridx, vals in enumerate(rows_iter, 1):
                        if ridx > 10000:
                            truncated = True
                            break
                        if not any(v is not None for v in vals):
                            continue
                        rows.append({headers[i]: vals[i] if i < len(vals) else None for i in range(len(headers))})
                    out["sheets"].append(profile_rows(str(ws.title), headers, rows))
                    if truncated:
                        out["warnings"].append(f"Sheet {ws.title!r} exceeded 10,000 data rows; profile is truncated.")
            finally:
                wb.close()
        elif ext == ".xls" and importlib.util.find_spec("pandas") is not None:
            import pandas as pd  # type: ignore
            xls = pd.ExcelFile(str(path))
            for sh in xls.sheet_names[:8]:
                df = xls.parse(sh)
                out["sheets"].append(profile_rows(str(sh), [str(c) for c in df.columns], df.to_dict(orient="records")))
        elif ext in (".xlsx", ".xlsm", ".xls"):
            out["warnings"].append("Spreadsheet parser unavailable: install openpyxl for .xlsx/.xlsm; install pandas + xlrd for legacy .xls.")
    except Exception as exc:
        out["warnings"].append(f"Table parse error: {exc}")
    return out


def cmd_inspect(args: argparse.Namespace) -> int:
    in_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if not in_dir.exists():
        print(f"intake: input directory not found: {in_dir}", file=sys.stderr)
        return 1

    env = probe_environment()
    case_data: Optional[Dict[str, Any]] = None
    input_warnings: List[str] = []
    case_path = in_dir / "case.json"
    if case_path.exists():
        try:
            case_data = json.loads(case_path.read_text(encoding="utf-8-sig"))
            if not isinstance(case_data, dict):
                case_data = None
                input_warnings.append("case.json must contain a JSON object; defaults will be used.")
        except Exception as exc:
            case_data = None
            input_warnings.append(f"case.json could not be parsed ({exc}); defaults will be used.")
    else:
        input_warnings.append("case.json not found; default audience/duration/template settings will be used.")

    files_report: List[Dict[str, Any]] = []
    source_hashes: Dict[str, str] = {}
    templates_inventory: List[Dict[str, Any]] = []
    pdfs_info: List[Dict[str, Any]] = []
    tables_info: List[Dict[str, Any]] = []
    text_docs: List[Dict[str, Any]] = []
    images_info: List[Dict[str, Any]] = []

    for p in sorted(in_dir.rglob("*")):
        if not p.is_file() or any(part.startswith(".") for part in p.relative_to(in_dir).parts):
            continue
        rel = p.relative_to(in_dir).as_posix()
        fhash = sha256_file(p)
        source_hashes[rel] = fhash
        ext = p.suffix.lower()
        entry: Dict[str, Any] = {"relative_path": rel, "path": str(p), "size_bytes": p.stat().st_size, "sha256": fhash, "ext": ext}

        if ext == ".pdf":
            ocr_langs = str(case_data.get("ocr_languages", "eng+chi_sim")) if isinstance(case_data, dict) else "eng+chi_sim"
            pinfo = extract_pdf_full(p, work_dir, max_pages=args.max_pdf_pages, render_dpi=args.render_dpi, ocr_languages=ocr_langs)
            entry["kind"] = "pdf"
            entry["page_count"] = pinfo["page_count"]
            entry["full_text_json"] = pinfo["full_text_json"]
            entry["figure_anchors_count"] = len(pinfo["figure_anchors"])
            entry["extracted_figures_count"] = len(pinfo["extracted_figures"])
            pdfs_info.append(pinfo)
        elif ext in (".pptx", ".potx"):
            tinfo = inspect_presentation(p)
            entry["kind"] = "presentation"
            entry["layouts_count"] = tinfo["layouts_count"]
            entry["existing_slides_count"] = tinfo["existing_slides_count"]
            templates_inventory.append(tinfo)
        elif ext in (".csv", ".tsv", ".xlsx", ".xlsm", ".xls"):
            tb = extract_tabular(p)
            entry["kind"] = "table"
            entry["sheets_count"] = len(tb["sheets"])
            tables_info.append(tb)
        elif ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".svg"):
            entry["kind"] = "image"
            images_info.append({"relative_path": rel, "path": str(p), "sha256": fhash})
        elif ext in (".md", ".txt", ".json", ".yaml", ".yml", ".tex"):
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            entry["kind"] = "text"
            entry["chars"] = len(txt)
            text_docs.append({"relative_path": rel, "path": str(p), "chars": len(txt), "preview": txt[:3000]})
        else:
            entry["kind"] = "other"
        files_report.append(entry)

    template_inv_path = work_dir / "template_inventory.json"
    if templates_inventory:
        template_inv_path.write_text(json.dumps({"presentations": templates_inventory}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report = {
        "case_id": (case_data.get("case_id") or case_data.get("id")) if isinstance(case_data, dict) else None,
        "case_json": case_data,
        "warnings": input_warnings,
        "input_dir": str(in_dir),
        "work_dir": str(work_dir),
        "environment": env,
        "source_hashes": source_hashes,
        "files": files_report,
        "pdfs": pdfs_info,
        "presentations_inventory_path": str(template_inv_path) if templates_inventory else None,
        "presentations_summary": [
            {
                "filename": t["filename"],
                "path": t["file"],
                "slide_inches": t["slide_inches"],
                "layouts_count": t["layouts_count"],
                "existing_slides_count": t["existing_slides_count"],
                "theme_fonts": t["theme_fonts"],
            }
            for t in templates_inventory
        ],
        "tables": tables_info,
        "images": images_info,
        "text_docs": text_docs,
    }
    report_path = work_dir / "intake_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Write concise scannable Markdown summary for fast agent intake
    md_lines = [
        f"# Intake Summary (`case_id`: `{report['case_id']}`)",
        "",
        f"- **Input files scanned**: {len(files_report)} (all SHA-256 hashed)",
        f"- **Office renderers**: soffice=`{env['cli']['soffice']}`, libreoffice=`{env['cli']['libreoffice']}`, win32com=`{env['python_packages']['win32com']}`",
        f"- **Installed fonts**: Latin={env['fonts']['latin_available'][:6]}, CJK={env['fonts']['cjk_available'][:4]}",
        "",
        "## Files Inventory",
    ]
    for warning in input_warnings:
        md_lines += [f"- WARNING: {warning}"]
    for f in files_report:
        md_lines.append(f"- `{f['relative_path']}` ({f['kind']}, {f['size_bytes']} bytes, sha256=`{f['sha256'][:12]}`)")
    if pdfs_info:
        md_lines += ["", "## PDFs & Figure/Table Anchors"]
        for p in pdfs_info:
            md_lines.append(
                f"- `{p['filename']}`: {p['page_count']} pages, full text -> `{p['full_text_json']}`, "
                f"{len(p['figure_anchors'])} caption anchors, {len(p['extracted_figures'])} extracted embedded images"
            )
            for anc in p["figure_anchors"][:15]:
                md_lines.append(f"  - p.{anc['pdf_page']} {anc['rect_points']}: {anc['caption_preview'][:120]}")
            for w in p["warnings"]:
                md_lines.append(f"  - WARNING: {w}")
    if templates_inventory:
        md_lines += ["", f"## PPTX / POTX Templates & Starting Decks (`{template_inv_path}`)"]
        for t in templates_inventory:
            md_lines.append(
                f"- `{t['filename']}`: {t['slide_inches'][0]}x{t['slide_inches'][1]} in, "
                f"{t['layouts_count']} layouts, {t['existing_slides_count']} existing slides"
            )
            for ly in t["layouts"][:12]:
                ph_str = ", ".join(f"idx={ph['idx']}({ph['name']})" for ph in ly["placeholders"])
                md_lines.append(f"  - Layout [{ly['master']}:{ly['index']}] `{ly['name']}`: {ph_str}")
    if tables_info:
        md_lines += ["", "## Tabular Data Files"]
        for tb in tables_info:
            for sh in tb["sheets"]:
                md_lines.append(f"- `{tb['filename']}` [{sh['sheet']}]: {sh['row_count']} rows, cols={sh['columns']}")

    md_path = work_dir / "intake_summary.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "ok",
                "case_id": report["case_id"],
                "files_scanned": len(files_report),
                "pdfs": len(pdfs_info),
                "presentations": len(templates_inventory),
                "tables": len(tables_info),
                "intake_report": str(report_path),
                "intake_summary": str(md_path),
                "template_inventory": str(template_inv_path) if templates_inventory else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def cmd_crop(args: argparse.Namespace) -> int:
    _fitz_crop = None
    try:
        import fitz as _fitz_crop  # type: ignore
    except Exception:
        _fitz_crop = None
    if _fitz_crop is None:
        import tempfile
        from PIL import Image
        pdf_path = Path(args.pdf)
        png_path = Path(args.png)
        if not pdf_path.exists():
            print(f"crop: PDF not found: {pdf_path}", file=sys.stderr)
            return 1
        pdftoppm = shutil.which("pdftoppm")
        if not pdftoppm:
            print("crop: neither PyMuPDF (fitz) nor pdftoppm is available.", file=sys.stderr)
            return 1
        # Determine PDF page size in points via pypdf or default Letter (612x792)
        pw_pt, ph_pt = 612.0, 792.0
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(pdf_path))
            if not 1 <= args.page <= len(reader.pages):
                print(f"crop: page {args.page} out of range 1..{len(reader.pages)}.", file=sys.stderr)
                return 1
            mb = reader.pages[args.page - 1].mediabox
            pw_pt, ph_pt = float(mb.width), float(mb.height)
        except Exception:
            pass
        with tempfile.TemporaryDirectory() as td:
            pref = Path(td) / "pg"
            subprocess.run([pdftoppm, "-png", "-r", str(args.dpi), "-f", str(args.page), "-l", str(args.page), str(pdf_path), str(pref)], check=True, timeout=60)
            imgs = sorted(Path(td).glob("pg-*.png"))
            if not imgs:
                print(f"crop: pdftoppm produced no output for page {args.page}", file=sys.stderr)
                return 1
            with Image.open(imgs[0]) as im:
                iw, ih = im.size
                x0, y0, x1, y1 = args.rect
                cx0 = max(0, min(iw, int(round((x0 / pw_pt) * iw))))
                cy0 = max(0, min(ih, int(round((y0 / ph_pt) * ih))))
                cx1 = max(0, min(iw, int(round((x1 / pw_pt) * iw))))
                cy1 = max(0, min(ih, int(round((y1 / ph_pt) * ih))))
                if cx1 - cx0 < 4 or cy1 - cy0 < 4:
                    print(f"crop: invalid crop box {args.rect}", file=sys.stderr)
                    return 1
                png_path.parent.mkdir(parents=True, exist_ok=True)
                cropped = im.crop((cx0, cy0, cx1, cy1))
                cropped.save(str(png_path))
                cw, ch = cropped.size
        receipt = {
            "status": "ok",
            "backend": "pdftoppm+pil",
            "source_pdf": str(pdf_path),
            "source_sha256": sha256_file(pdf_path),
            "page": args.page,
            "rect_points": [round(v, 2) for v in args.rect],
            "dpi": args.dpi,
            "pixel_size": [cw, ch],
            "png": str(png_path),
            "png_sha256": sha256_file(png_path),
        }
        if args.report:
            Path(args.report).parent.mkdir(parents=True, exist_ok=True)
            Path(args.report).write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(receipt, ensure_ascii=False, indent=2))
        return 0
    fitz = _fitz_crop

    pdf_path = Path(args.pdf)
    png_path = Path(args.png)
    if not pdf_path.exists():
        print(f"crop: PDF not found: {pdf_path}", file=sys.stderr)
        return 1
    if not 72 <= args.dpi <= 600:
        print("crop: DPI must be between 72 and 600.", file=sys.stderr)
        return 1

    with fitz.open(str(pdf_path)) as doc:
        if doc.needs_pass:
            print("crop: PDF is encrypted.", file=sys.stderr)
            return 1
        if not 1 <= args.page <= doc.page_count:
            print(f"crop: page {args.page} out of range 1..{doc.page_count}.", file=sys.stderr)
            return 1
        page = doc[args.page - 1]
        x0, y0, x1, y1 = args.rect
        # Auto-clamp gently to page.rect so minor point rounding never fails
        cx0 = max(page.rect.x0, min(page.rect.x1, x0))
        cy0 = max(page.rect.y0, min(page.rect.y1, y0))
        cx1 = max(page.rect.x0, min(page.rect.x1, x1))
        cy1 = max(page.rect.y0, min(page.rect.y1, y1))
        bounds = fitz.Rect(cx0, cy0, cx1, cy1)
        if not bounds.is_valid or bounds.is_empty or bounds.width < 4 or bounds.height < 4:
            print(f"crop: invalid or empty crop rectangle {args.rect} on page {args.page} ({list(page.rect)}).", file=sys.stderr)
            return 1
        pix = page.get_pixmap(dpi=args.dpi, clip=bounds, alpha=False)
        png_path.parent.mkdir(parents=True, exist_ok=True)
        pix.save(str(png_path))
        receipt = {
            "status": "ok",
            "source_pdf": str(pdf_path),
            "source_sha256": sha256_file(pdf_path),
            "page": args.page,
            "printed_label": page.get_label(),
            "rect_points": [round(bounds.x0, 2), round(bounds.y0, 2), round(bounds.x1, 2), round(bounds.y1, 2)],
            "dpi": args.dpi,
            "pixel_size": [pix.width, pix.height],
            "png": str(png_path),
            "png_sha256": sha256_file(png_path),
        }
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0




def cmd_scaffold(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).resolve()
    rep_path = work_dir / "intake_report.json"
    if not rep_path.is_file():
        print(f"scaffold: intake_report.json not found in {work_dir}; run inspect first.", file=sys.stderr)
        return 1
    intake = json.loads(rep_path.read_text(encoding="utf-8"))
    case_data = intake.get("case_json") if isinstance(intake.get("case_json"), dict) else {}
    inv_path = Path(intake["presentations_inventory_path"]) if intake.get("presentations_inventory_path") else None
    inv_raw = json.loads(inv_path.read_text(encoding="utf-8")) if (inv_path and inv_path.is_file()) else []
    inv_list = inv_raw.get("presentations", []) if isinstance(inv_raw, dict) else (inv_raw if isinstance(inv_raw, list) else [])

    prof_path = Path(__file__).resolve().parent.parent / "references" / "audience_profiles.json"
    profs = json.loads(prof_path.read_text(encoding="utf-8")).get("duration_profiles", {}) if prof_path.is_file() else {}

    audience = args.audience or case_data.get("audience") or "interdisciplinary"
    max_seconds = int(args.max_seconds or case_data.get("max_seconds") or case_data.get("duration_seconds") or 600)
    dp_key = "lightning_5min" if max_seconds <= 360 else ("conference_10min" if max_seconds <= 720 else ("seminar_15min" if max_seconds <= 1080 else "defense_25min"))
    dp = profs.get(dp_key, {})
    rec_min, rec_max = dp.get("recommended_slides", [5, 8])
    max_slides = int(args.max_slides or case_data.get("max_slides") or case_data.get("slide_count") or rec_max)

    # Pick template / starting_deck
    mode = str(case_data.get("mode") or "new").lower()
    tpl_file = None
    starting_file = None
    title_layout: Any = 0
    content_layout: Any = 1
    if inv_list:
        want_name = Path(str(case_data.get("starting_deck") or case_data.get("template") or "")).name.lower()
        matched = [t for t in inv_list if want_name and str(t.get("filename", "")).lower() == want_name]
        potx = [t for t in inv_list if str(t.get("filename", "")).lower().endswith(".potx")]
        chosen = matched[0] if matched else (potx[0] if potx else inv_list[0])
        if mode == "edit" or (case_data.get("starting_deck") and chosen["existing_slides_count"] > 0):
            mode = "edit"
            starting_file = chosen["file"]
        else:
            mode = "new"
            tpl_file = chosen["file"]
        lys = chosen.get("layouts", [])
        if lys:
            t_cand = next((ly for ly in lys if "title slide" in ly["name"].lower() or ly["index"] == 0), lys[0])
            c_cand = next((ly for ly in lys if "title only" in ly["name"].lower()), None) or next((ly for ly in lys if "content" in ly["name"].lower() or ly["index"] == 1), lys[min(1, len(lys) - 1)])
            title_layout = t_cand["index"]
            content_layout = c_cand["index"]

    # Build a granular source inventory without guessing the scientific role of a figure.
    # A caption/anchor is not enough to decide whether an item is prior work, a schematic,
    # a method specification, or new experimental evidence.
    sources: List[Dict[str, Any]] = []
    s_idx = 1
    for pdf in intake.get("pdfs", []):
        page_records = []
        if pdf.get("full_text_json") and Path(pdf["full_text_json"]).is_file():
            try:
                page_records = json.loads(Path(pdf["full_text_json"]).read_text(encoding="utf-8")).get("pages", [])
            except Exception:
                page_records = []
        for page in page_records[:80]:
            label = str(page.get("printed_label") or "").strip()
            locator = f"PDF p.{page.get('pdf_page', '?')}" + (f" (printed label {label})" if label else "")
            sources.append({
                "id": f"S{s_idx}",
                "file": pdf["filename"],
                "locator": locator,
                "evidence_kind": "unclassified",
                "summary": str(page.get("text", "")).strip()[:240],
            })
            s_idx += 1
        if not page_records:
            sources.append({
                "id": f"S{s_idx}", "file": pdf["filename"],
                "locator": f"PDF p.1-{max(1, pdf.get('page_count', 1))}",
                "evidence_kind": "unclassified",
                "summary": "Page-level extraction unavailable; inspect the source PDF directly.",
            })
            s_idx += 1
        for anc in pdf.get("figure_anchors", [])[:100]:
            caption = str(anc.get("caption_preview") or "").strip()
            sources.append({
                "id": f"S{s_idx}",
                "file": pdf["filename"],
                "locator": f"PDF p.{anc.get('pdf_page', '?')} · {caption[:100] or 'figure/table caption anchor'}",
                "evidence_kind": "unclassified",
                "summary": caption[:240],
            })
            s_idx += 1
    for tb in intake.get("tables", []):
        for sh in tb.get("sheets", [])[:2]:
            sources.append({
                "id": f"S{s_idx}",
                "file": tb["filename"],
                "locator": f"sheet:{sh['sheet']} ({sh['row_count']} rows)",
                "evidence_kind": "unclassified",
                "summary": ", ".join(sh.get("columns", [])[:12]),
            })
            s_idx += 1
    for doc in intake.get("text_docs", []):
        sources.append({
            "id": f"S{s_idx}", "file": doc["relative_path"],
            "locator": f"full text ({doc.get('chars', 0)} characters)",
            "evidence_kind": "unclassified",
            "summary": str(doc.get("preview", ""))[:240],
        })
        s_idx += 1
    if not sources:
        sources.append({"id": "S1", "file": "input", "locator": "primary_input", "evidence_kind": "experimental_data"})

    default_ev = [sources[0]["id"]]
    arc = dp.get("default_arc") or [
        {"role": "title", "pct_time": 10, "purpose": "Title and take-home hook"},
        {"role": "motivation", "pct_time": 20, "purpose": "Problem and research gap"},
        {"role": "method", "pct_time": 25, "purpose": "Core mechanism/method"},
        {"role": "main_result", "pct_time": 30, "purpose": "Primary quantitative evidence"},
        {"role": "conclusion", "pct_time": 15, "purpose": "Takeaway and limitations"},
    ]
    arc = arc[:max(1, max_slides)]
    total_pct = max(1, sum(a.get("pct_time", 20) for a in arc))
    usable_sec = int(max_seconds * 0.9)

    slides: List[Dict[str, Any]] = []
    if mode == "edit" and inv_list:
        n_orig = max(1, inv_list[0].get("existing_slides_count", 1))
        keep = list(range(1, min(n_orig, max_slides) + 1))
        per_s = max(15, usable_sec // max(1, len(keep)))
        for k in keep:
            slides.append({
                "id": f"s{k}",
                "slide": k,
                "seconds": per_s,
                "evidence": default_ev,
                "notes": {"guide": f"Refine slide {k} for {audience} audience within {max_seconds}s budget."},
            })
        while sum(s["seconds"] for s in slides) > max_seconds and any(s["seconds"] > 15 for s in slides):
            for s in sorted(slides, key=lambda x: -x["seconds"]):
                if sum(x["seconds"] for x in slides) <= max_seconds:
                    break
                if s["seconds"] > 15:
                    s["seconds"] -= 5
        plan: Dict[str, Any] = {
            "schema_version": "1.0.0",
            "input_id": intake.get("case_id") or "scaffold_deck",
            "mode": "edit",
            "starting_deck": starting_file,
            "keep_slides": keep,
            "audience": audience,
            "max_seconds": max_seconds,
            "max_slides": max_slides,
            "sources": sources,
            "slides": slides,
            "planning_warnings": list(intake.get("warnings", [])) + [
                "All automatically inventoried sources are marked unclassified. Verify each source's role (experimental_data, schematic_diagram, prior_work, method_spec) against the original material before using it to support a claim."
            ],
        }
    else:
        for i, step in enumerate(arc, 1):
            sec = max(15, int(round(usable_sec * step.get("pct_time", 20) / total_pct)))
            role = step.get("role", f"section_{i}")
            sl: Dict[str, Any] = {
                "id": f"s{i}_{role}",
                "role": role,
                "layout": title_layout if i == 1 else content_layout,
                "seconds": sec,
                "title": str(step.get("purpose", role)).strip() or role,
                "evidence": default_ev,
                "notes": {"guide": f"Explain {step.get('purpose', role)} for {audience} audience."},
            }
            if i == 1:
                sl["subtitle"] = f"{audience} · {max_seconds // 60} min"
            slides.append(sl)
        # Ensure sum(seconds) <= max_seconds
        while sum(s["seconds"] for s in slides) > max_seconds and any(s["seconds"] > 15 for s in slides):
            for s in sorted(slides, key=lambda x: -x["seconds"]):
                if sum(x["seconds"] for x in slides) <= max_seconds:
                    break
                if s["seconds"] > 15:
                    s["seconds"] -= 5
        plan = {
            "schema_version": "1.0.0",
            "input_id": intake.get("case_id") or "scaffold_deck",
            "mode": "new",
            **({"template": tpl_file} if tpl_file else {}),
            "audience": audience,
            "max_seconds": max_seconds,
            "max_slides": max_slides,
            "sources": sources,
            "slides": slides,
            "planning_warnings": list(intake.get("warnings", [])) + [
                "All automatically inventoried sources are marked unclassified. Verify each source's role (experimental_data, schematic_diagram, prior_work, method_spec) against the original material before using it to support a claim."
            ],
        }

    plan["draft"] = True
    plan["review_required"] = {
        "unclassified_sources": [s["id"] for s in sources if s.get("evidence_kind") == "unclassified"],
        "actions": [
            "Replace generic titles and narrative with claims grounded in the actual source.",
            "Inspect and classify every used source before building.",
            "Add a short evidence_excerpt for every used source.",
        ],
    }

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "draft", "classification_required": bool(plan["review_required"]["unclassified_sources"]), "scaffold": str(out_path), "mode": plan["mode"], "slides": len(slides), "profile": dp_key, "sources": len(sources)}, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    sp_in = sub.add_parser("inspect", help="Inspect all inputs, PDFs, templates, tables, and environment.")
    sp_in.add_argument("--input-dir", required=True, help="Directory with /input files.")
    sp_in.add_argument("--work-dir", required=True, help="Work directory for extracted outputs.")
    sp_in.add_argument("--max-pdf-pages", type=int, default=40)
    sp_in.add_argument("--render-dpi", type=int, default=120)

    sp_cr = sub.add_parser("crop", help="Crop an exact PDF region to high-DPI PNG with provenance receipt.")
    sp_cr.add_argument("pdf", help="Source PDF path.")
    sp_cr.add_argument("png", help="Output PNG path.")
    sp_cr.add_argument("--page", type=int, required=True, help="1-based PDF page number.")
    sp_cr.add_argument("--rect", nargs=4, type=float, required=True, metavar=("X0", "Y0", "X1", "Y1"))
    sp_cr.add_argument("--dpi", type=int, default=240)
    sp_cr.add_argument("--report", default=None, help="Optional JSON crop receipt path.")

    sp_sc = sub.add_parser("scaffold", help="Generate a valid starter slide_plan.json from intake_report.json.")
    sp_sc.add_argument("--work-dir", required=True)
    sp_sc.add_argument("--out", required=True)
    sp_sc.add_argument("--audience", default=None)
    sp_sc.add_argument("--max-seconds", type=int, default=None)
    sp_sc.add_argument("--max-slides", type=int, default=None)

    args = ap.parse_args()
    if args.command == "inspect":
        return cmd_inspect(args)
    if args.command == "scaffold":
        return cmd_scaffold(args)
    return cmd_crop(args)


if __name__ == "__main__":
    sys.exit(main())
