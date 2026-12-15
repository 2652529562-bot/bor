#!/usr/bin/env python3
"""Native PPTX Renderer, Contact-Sheet Builder & Whole-Deck Batch-Consistency Auditor.

Exports an editable PPTX via LibreOffice Impress or Microsoft PowerPoint COM, renders
per-slide PNGs + contact_sheet.png, and verifies:
  1. PPTX ZIP integrity & python-pptx round-trip readability
  2. PDF page count & physical canvas dimension parity (+/- 2.0 pt)
  3. Non-blank slide pixel check & PDF font inventory vs template theme fonts
  4. Native editability counts (text frames, charts, tables, pictures, speaker notes)
  5. Visible content shape overlap & canvas-clipping detection
  6. Whole-Deck Batch Consistency: master uniformity, cross-slide title position stability,
     consistent margins, and per-page expected text/font checks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zipfile import ZipFile

from lxml import etree
from PIL import Image, ImageDraw, ImageStat
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ooxml_compat import MSO_SHAPE_TYPE, Presentation

DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalize_render_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").casefold()
    value = value.translate(str.maketrans({"−": "-", "–": "-", "—": "-", " ": " "}))
    return re.sub(r"\s+", "", value)


def text_survival(expected: str, rendered_page: str) -> Dict[str, Any]:
    exp = normalize_render_text(expected)
    page = normalize_render_text(rendered_page)
    if not exp:
        return {"ok": True, "mode": "empty", "token_coverage": 1.0}
    if exp in page:
        return {"ok": True, "mode": "exact", "token_coverage": 1.0}
    raw_tokens = re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+(?:[./%+\-][a-z0-9]+)*", (expected or "").casefold())
    tokens: List[str] = []
    for raw_token in raw_tokens:
        token = normalize_render_text(raw_token)
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            tokens.extend([token[i:i+2] for i in range(max(1, len(token) - 1))] if len(token) > 1 else [token])
        elif len(token) >= 2:
            tokens.append(token)
    if not tokens:
        tokens = [exp]
    found = [token in page for token in tokens]
    coverage = sum(found) / max(1, len(found))
    # PDF extractors may interleave table/chart text blocks. Token coverage tolerates
    # reading-order changes but still catches missing beginnings/endings and truncation.
    ok = coverage >= 0.95 and found[0] and found[-1]
    return {"ok": ok, "mode": "token_coverage", "token_coverage": round(coverage, 3), "missing_tokens": [t for t, hit in zip(tokens, found) if not hit][:12]}


def slide_expected_text(slide: Any) -> List[Dict[str, str]]:
    """Collect authored text from the actual PPTX objects for rendered-PDF survival checks."""
    expected: List[Dict[str, str]] = []
    for sh in slide.shapes:
        name = sh.name or f"shape_{sh.shape_id}"
        if sh.has_text_frame and sh.text and sh.text.strip():
            expected.append({"shape": name, "text": sh.text.strip()})
        if sh.has_table:
            for ri, row in enumerate(sh.table.rows, 1):
                for ci, cell in enumerate(row.cells, 1):
                    if cell.text and cell.text.strip():
                        expected.append({"shape": f"{name}/r{ri}c{ci}", "text": cell.text.strip()})
    # De-duplicate repeated shape/table strings while preserving order.
    seen = set()
    result = []
    for rec in expected:
        key = normalize_render_text(rec["text"])
        if key and key not in seen:
            seen.add(key)
            result.append(rec)
    return result


def pixel_metrics(path: Path) -> Dict[str, Any]:
    """Dependency-light pixel check using Pillow only (no NumPy/OpenCV requirement)."""
    with Image.open(path) as im:
        gray = im.convert("L")
        width, height = gray.size
        hist = gray.histogram()
        total = max(1, width * height)
        ink = sum(hist[:248]) / total
        variance = ImageStat.Stat(gray).stddev[0]
        border = max(1, int(min(width, height) * 0.005))
        strips = [
            gray.crop((0, 0, width, border)),
            gray.crop((0, height - border, width, height)),
            gray.crop((0, border, border, max(border, height - border))),
            gray.crop((width - border, border, width, max(border, height - border))),
        ]
        edge_ink_pixels = sum(sum(strip.histogram()[:248]) for strip in strips)
        edge_pixels = max(1, sum(strip.width * strip.height for strip in strips))
        edge_ink = edge_ink_pixels / edge_pixels
        return {
            "width": width,
            "height": height,
            "ink_fraction": round(ink, 6),
            "grayscale_stddev": round(variance, 3),
            "edge_ink_fraction": round(edge_ink, 4),
            "blank": bool(ink < 0.0001 and variance < 0.5),
        }


def audit_text_contrast(page: Any, png_path: Path, dpi: int) -> List[Dict[str, Any]]:
    """Detect rendered text whose foreground is too close to the local background."""
    scale = dpi / 72.0
    checks: List[Dict[str, Any]] = []
    with Image.open(png_path) as im:
        gray = im.convert("L")
        for block in (page.get_text("dict") or {}).get("blocks", []):
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    txt = str(span.get("text", "")).strip()
                    if len(txt) < 2:
                        continue
                    color = int(span.get("color", 0))
                    fg = round(0.2126 * ((color >> 16) & 255) + 0.7152 * ((color >> 8) & 255) + 0.0722 * (color & 255))
                    x0, y0, x1, y1 = span.get("bbox", (0, 0, 0, 0))
                    box = (
                        max(0, int(x0 * scale)), max(0, int(y0 * scale)),
                        min(gray.width, max(1, int(x1 * scale))), min(gray.height, max(1, int(y1 * scale))),
                    )
                    if box[2] <= box[0] or box[3] <= box[1]:
                        continue
                    hist = gray.crop(box).histogram()
                    total = sum(hist)
                    acc = 0
                    bg = 255
                    for level, count in enumerate(hist):
                        acc += count
                        if acc >= total * 0.5:
                            bg = level
                            break
                    contrast = abs(bg - fg)
                    checks.append({"text": txt[:80], "foreground_luma": fg, "background_median_luma": bg, "contrast": contrast})
    return checks


def export_libreoffice(soffice: str, pptx: Path, pdf_out: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="ppt_lo_") as td:
        work = Path(td)
        cmd = [
            soffice,
            f"-env:UserInstallation={(work / 'profile').as_uri()}",
            "--headless",
            "--convert-to",
            "pdf:impress_pdf_Export",
            "--outdir",
            str(work),
            str(pptx),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=150, check=False)
        gen = work / f"{pptx.stem}.pdf"
        if proc.returncode != 0 or not gen.is_file() or gen.stat().st_size < 100:
            raise RuntimeError((proc.stderr or proc.stdout).strip() or "LibreOffice produced no PDF")
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(gen, pdf_out)


def export_powerpoint_win(pptx: Path, pdf_out: Path) -> str:
    import win32com.client  # type: ignore

    app = win32com.client.Dispatch("PowerPoint.Application")
    prior = app.Presentations.Count
    deck = None
    try:
        deck = app.Presentations.Open(str(pptx.resolve()), True, False, False)
        ver = str(app.Version)
        pdf_out.parent.mkdir(parents=True, exist_ok=True)
        deck.SaveAs(str(pdf_out.resolve()), 32)
        return ver
    finally:
        if deck is not None:
            deck.Close()
        if prior == 0 and app.Presentations.Count == 0:
            app.Quit()


def export_pdf(pptx: Path, pdf_out: Path, backend: str) -> Tuple[str, List[str]]:
    failures: List[str] = []
    if backend in ("auto", "libreoffice"):
        exe = shutil.which("soffice") or shutil.which("libreoffice")
        if exe:
            try:
                export_libreoffice(exe, pptx, pdf_out)
                return f"LibreOffice Impress ({Path(exe).name})", failures
            except Exception as exc:
                failures.append(f"LibreOffice: {exc}")
        else:
            failures.append("LibreOffice not found on PATH")
    if backend in ("auto", "powerpoint") and os.name == "nt":
        try:
            ver = export_powerpoint_win(pptx, pdf_out)
            if pdf_out.is_file() and pdf_out.stat().st_size > 100:
                return f"Microsoft PowerPoint {ver}", failures
            failures.append("PowerPoint produced no PDF")
        except Exception as exc:
            failures.append(f"PowerPoint COM: {exc}")
    raise RuntimeError("No native PPTX->PDF renderer succeeded. " + " | ".join(failures))


def extract_theme_font_names(pptx_path: Path) -> List[str]:
    names = []
    try:
        with ZipFile(pptx_path) as zf:
            for member in sorted(zf.namelist()):
                if re.fullmatch(r"ppt/theme/theme\d+\.xml", member):
                    root = etree.fromstring(zf.read(member))
                    ns = {"a": DRAWING_NS}
                    for xp_s in (".//a:fontScheme/a:majorFont/a:latin", ".//a:fontScheme/a:minorFont/a:latin"):
                        el = root.find(xp_s, ns)
                        if el is not None and el.get("typeface"):
                            names.append(el.get("typeface"))
    except Exception:
        pass
    return sorted(set(names))


def shape_is_visible_content(sh: Any, slide_w: float, slide_h: float) -> bool:
    if sh.left is None or sh.top is None or sh.width is None or sh.height is None:
        return False
    w, h = sh.width / 914400.0, sh.height / 914400.0
    if w <= 0.05 or h <= 0.05:
        return False
    if w >= slide_w * 0.88 and h >= slide_h * 0.78:
        return False
    if sh.has_chart or sh.has_table or sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
        return True
    if sh.has_text_frame and sh.text.strip():
        return True
    return False


def count_slide_visible_words(slide: Any, slide_h: float) -> int:
    import re as _re_w
    total = 0
    for sh in slide.shapes:
        if not sh.has_text_frame or not sh.text.strip():
            continue
        top_in = (sh.top / 914400.0) if sh.top is not None else 0.0
        if top_in >= slide_h - 0.55:
            continue
        txt = sh.text.strip()
        cjk = len(_re_w.findall(r"[\u4e00-\u9fff]", txt))
        non_cjk = _re_w.sub(r"[\u4e00-\u9fff]+", " ", txt)
        words = len([w for w in non_cjk.split() if w])
        total += words + int(round(cjk / 2.0))
    return total


def audit_slide_geometry(slide: Any, slide_w: float, slide_h: float) -> Tuple[List[Dict[str, Any]], List[str]]:
    boxes, clipped = [], []
    for sh in slide.shapes:
        if not shape_is_visible_content(sh, slide_w, slide_h):
            continue
        x, y = sh.left / 914400.0, sh.top / 914400.0
        w, h = sh.width / 914400.0, sh.height / 914400.0
        name = sh.name or f"shape_{sh.shape_id}"
        if x < -0.08 or y < -0.08 or x + w > slide_w + 0.08 or y + h > slide_h + 0.08:
            clipped.append(f"{name} [{x:.2f},{y:.2f},{w:.2f},{h:.2f}]")
        boxes.append((name, x, y, w, h))

    overlaps: List[Dict[str, Any]] = []
    for i in range(len(boxes)):
        na, ax, ay, aw, ah = boxes[i]
        area_a = aw * ah
        for j in range(i + 1, len(boxes)):
            nb, bx, by, bw, bh = boxes[j]
            ox = min(ax + aw, bx + bw) - max(ax, bx)
            oy = min(ay + ah, by + bh) - max(ay, by)
            if ox > 0.12 and oy > 0.12:
                ratio = (ox * oy) / max(1e-6, min(area_a, bw * bh))
                if ratio > 0.15:
                    overlaps.append({"a": na, "b": nb, "overlap_ratio": round(ratio, 3), "overlap_in": [round(ox, 2), round(oy, 2)]})
    return overlaps, clipped


def make_contact_sheet(png_paths: List[Path], out_path: Path, cols: int = 3, thumb_w: int = 480) -> Optional[Dict[str, Any]]:
    if not png_paths:
        return None
    thumbs = []
    for p in png_paths:
        with Image.open(p) as im:
            im = im.convert("RGB")
            th = max(1, int(round(im.height * (thumb_w / max(1, im.width)))))
            thumbs.append((p.stem, im.resize((thumb_w, th), Image.Resampling.LANCZOS)))
    max_th = max(im.height for _, im in thumbs)
    cols = min(cols, len(thumbs))
    rows = math.ceil(len(thumbs) / cols)
    pad, header_h = 22, 26
    sw = pad + cols * (thumb_w + pad)
    sh = pad + rows * (max_th + header_h + pad)
    sheet = Image.new("RGB", (sw, sh), (244, 247, 250))
    draw = ImageDraw.Draw(sheet)
    for idx, (lbl, im) in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x = pad + c * (thumb_w + pad)
        y = pad + r * (max_th + header_h + pad)
        draw.text((x + 4, y + 4), f"Slide {idx + 1} ({lbl})", fill=(15, 23, 42))
        sheet.paste(im, (x, y + header_h))
        draw.rectangle([x - 1, y + header_h - 1, x + im.width, y + header_h + im.height], outline=(148, 163, 184), width=1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out_path))
    return {"path": str(out_path), "pixel_size": [sw, sh], "slides_included": len(thumbs)}


def check_phrases(page: Any, phrases: List[str]) -> Dict[str, bool]:
    if not phrases:
        return {}
    norms = [" ".join((page.get_text(sort=s) or "").split()) for s in (False, True)]
    norms.extend(" ".join(str(b[4]).split()) for b in page.get_text("blocks") if b[6] == 0)
    return {ph: any(" ".join(ph.split()) in txt for txt in norms) for ph in phrases}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pptx", type=Path)
    ap.add_argument("output_dir", type=Path)
    ap.add_argument("--backend", choices=["auto", "libreoffice", "powerpoint"], default="auto")
    ap.add_argument("--existing-pdf", type=Path, default=None)
    ap.add_argument("--renderer", default=None)
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--expect", action="append", default=[], metavar="PAGE=TEXT")
    ap.add_argument("--map", dest="evidence_map", type=Path, default=None)
    ap.add_argument("--out-report", "--report", dest="out_report", type=Path, required=True)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()

    try:
        if not 72 <= args.dpi <= 300:
            raise ValueError("--dpi must be in 72..300")
        src = args.pptx.resolve()
        if not src.is_file():
            raise ValueError(f"PPTX not found: {src}")
        with ZipFile(src) as zf:
            bad = zf.testzip()
            if bad:
                raise ValueError(f"Corrupted PPTX zip entry: {bad}")

        prs = Presentation(str(src))
        n_slides = len(prs.slides)
        slide_w_in = prs.slide_width / 914400.0
        slide_h_in = prs.slide_height / 914400.0
        exp_pts = [prs.slide_width / 12700.0, prs.slide_height / 12700.0]
        theme_fonts = extract_theme_font_names(src)

        expected: Dict[int, List[str]] = {}
        for spec in args.expect:
            p_str, txt = spec.split("=", 1)
            p_idx = int(p_str)
            if not 1 <= p_idx <= n_slides or not txt.strip():
                raise ValueError(f"Invalid --expect '{spec}'")
            expected.setdefault(p_idx, []).append(txt)

        errors: List[str] = []
        warnings: List[str] = []
        map_data: Dict[str, Any] = {}
        if args.evidence_map:
            if not args.evidence_map.is_file():
                errors.append(f"Evidence map not found: {args.evidence_map}")
            else:
                try:
                    map_data = json.loads(args.evidence_map.read_text(encoding="utf-8-sig"))
                    map_hash = map_data.get("pptx_sha256")
                    if map_hash and map_hash != digest(src):
                        errors.append("Evidence map PPTX SHA-256 does not match the deck being rendered.")
                    if map_data.get("slides_total") is not None and int(map_data["slides_total"]) != n_slides:
                        errors.append(f"Evidence map lists {map_data['slides_total']} slides but PPTX contains {n_slides}.")
                except Exception as exc:
                    errors.append(f"Evidence map could not be parsed: {exc}")

        out_dir = args.output_dir.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = out_dir / f"{src.stem}.pdf"

        render_skipped_reason = None
        if args.existing_pdf:
            if not args.existing_pdf.is_file():
                raise ValueError(f"--existing-pdf not found: {args.existing_pdf}")
            if args.existing_pdf.resolve() != pdf_path:
                shutil.copyfile(args.existing_pdf, pdf_path)
            engine, fallbacks = args.renderer or "external_native_pdf", []
        else:
            try:
                engine, fallbacks = export_pdf(src, pdf_path, args.backend)
            except RuntimeError as exc:
                engine, fallbacks = None, [str(exc)]
                render_skipped_reason = str(exc)

        import importlib.util
        checks: List[Dict[str, Any]] = []
        png_paths: List[Path] = []
        master_parts: List[str] = []
        content_title_tops: List[float] = []
        all_pdf_fonts: set = set()

        _fitz_ra = None
        try:
            import fitz as _fitz_ra  # type: ignore
        except Exception:
            _fitz_ra = None
        pdftotext = shutil.which("pdftotext")
        poppler_page_texts: Optional[List[str]] = None
        text_extractor = "unavailable"
        if pdftotext and pdf_path.is_file():
            try:
                txt_proc = subprocess.run(
                    [pdftotext, "-layout", "-enc", "UTF-8", str(pdf_path), "-"],
                    capture_output=True, text=True, timeout=45, check=False,
                )
                if txt_proc.returncode == 0:
                    raw_pages = txt_proc.stdout.split("\f")
                    if raw_pages and not raw_pages[-1].strip():
                        raw_pages.pop()
                    poppler_page_texts = raw_pages
                    text_extractor = "pdftotext"
            except Exception as exc:
                warnings.append(f"pdftotext extraction failed: {exc}")
        if render_skipped_reason is not None:
            warnings.append(f"PDF/PNG visual audit skipped ({render_skipped_reason}); running OOXML-only geometry audit.")
            warnings.append("Rendered PDF text and pixel checks are unavailable; this is not a complete visual verification.")
            for idx, slide in enumerate(prs.slides, start=1):
                overlaps, clipped = audit_slide_geometry(slide, slide_w_in, slide_h_in)
                vis_words = count_slide_visible_words(slide, slide_h_in)
                if idx > 1 and vis_words > 95:
                    warnings.append(f"Slide {idx}: high visible text density ({vis_words} words-eq); consider condensing for audience readability.")
                if overlaps:
                    errors.append(f"Slide {idx}: visible content overlap(s): {overlaps[:5]}")
                if clipped:
                    errors.append(f"Slide {idx}: shape(s) clip beyond canvas: {clipped[:5]}")
                mpart = str(slide.slide_layout.slide_master.part.partname).lstrip("/")
                master_parts.append(mpart)
                if idx > 1 and slide.shapes.title and slide.shapes.title.top is not None:
                    content_title_tops.append(round(slide.shapes.title.top / 914400.0, 2))
                notes_tf = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
                checks.append({
                    "page": idx,
                    "title": slide.shapes.title.text.strip() if (slide.shapes.title and slide.shapes.title.text) else None,
                    "layout": slide.slide_layout.name,
                    "master_part": mpart,
                    "native_text_shapes": sum(1 for sh in slide.shapes if sh.has_text_frame and sh.text.strip()),
                    "native_charts": sum(1 for sh in slide.shapes if sh.has_chart),
                    "native_tables": sum(1 for sh in slide.shapes if sh.has_table),
                    "pictures": sum(1 for sh in slide.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE),
                    "speaker_notes_present": bool(notes_tf and notes_tf.text.strip()),
                    "visible_word_eq": vis_words,
                    "size_matches_native": True,
                    "shape_overlaps": overlaps,
                    "clipped_shapes": clipped,
                })
        elif _fitz_ra is not None:
            fitz = _fitz_ra
            if text_extractor == "unavailable":
                text_extractor = "pymupdf"
            page_texts: List[str] = []
            with fitz.open(str(pdf_path)) as doc:
                if not doc.is_pdf or len(doc) != n_slides:
                    errors.append(f"PDF has {len(doc)} pages for {n_slides} PPTX slides.")
                for idx, (page, slide) in enumerate(zip(doc, prs.slides), start=1):
                    page_text = (
                        poppler_page_texts[idx - 1]
                        if poppler_page_texts is not None and idx - 1 < len(poppler_page_texts)
                        else (page.get_text("text") or "")
                    )
                    page_texts.append(page_text)
                    pts = [round(page.rect.width, 2), round(page.rect.height, 2)]
                    size_ok = all(abs(a - b) <= 2.0 for a, b in zip(pts, exp_pts))
                    if not size_ok:
                        warnings.append(f"Slide {idx}: PDF size {pts} pt differs from PPTX canvas.")

                    pix = page.get_pixmap(dpi=args.dpi, alpha=False)
                    png_p = out_dir / f"slide-{idx:02d}.png"
                    pix.save(str(png_p))
                    png_paths.append(png_p)

                    px = pixel_metrics(png_p)
                    if px["blank"]:
                        errors.append(f"Slide {idx}: rendered PNG appears blank.")

                    overlaps, clipped = audit_slide_geometry(slide, slide_w_in, slide_h_in)
                    vis_words = count_slide_visible_words(slide, slide_h_in)
                    if idx > 1 and vis_words > 95:
                        warnings.append(f"Slide {idx}: high visible text density ({vis_words} words-eq); consider condensing for audience readability.")
                    if overlaps:
                        errors.append(f"Slide {idx}: visible content overlap(s): {overlaps[:5]}")
                    if clipped:
                        errors.append(f"Slide {idx}: shape(s) clip beyond canvas: {clipped[:5]}")

                    contrast_checks = audit_text_contrast(page, png_p, args.dpi)
                    low_contrast = [c for c in contrast_checks if c["contrast"] < 35]
                    if low_contrast:
                        errors.append(f"Slide {idx}: low-contrast/white-on-white text detected: {low_contrast[:5]}")

                    t_checks = check_phrases(page, expected.get(idx, []))
                    missing_txt = [k for k, ok in t_checks.items() if not ok]
                    if missing_txt:
                        errors.append(f"Slide {idx}: expected PDF text missing: {missing_txt}")

                    pdf_norm = normalize_render_text(page_text)
                    survival = []
                    for exp in slide_expected_text(slide):
                        sv = text_survival(exp["text"], page_text)
                        survival.append({"shape": exp["shape"], "chars": len(normalize_render_text(exp["text"])), **sv})
                        if not sv["ok"]:
                            errors.append(f"Slide {idx}: rendered PDF is missing or truncating text from {exp['shape']}: {exp['text'][:100]!r}")

                    mpart = str(slide.slide_layout.slide_master.part.partname).lstrip("/")
                    master_parts.append(mpart)
                    if idx > 1 and slide.shapes.title and slide.shapes.title.top is not None:
                        content_title_tops.append(round(slide.shapes.title.top / 914400.0, 2))

                    fonts = page.get_fonts()
                    p_fonts = sorted({f[3] for f in fonts if f[3]})
                    all_pdf_fonts.update(p_fonts)
                    notes_tf = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None

                    checks.append(
                        {
                            "page": idx,
                            "title": slide.shapes.title.text.strip() if (slide.shapes.title and slide.shapes.title.text) else None,
                            "layout": slide.slide_layout.name,
                            "master_part": mpart,
                            "native_text_shapes": sum(1 for s in slide.shapes if s.has_text_frame and s.text.strip()),
                            "native_charts": sum(1 for s in slide.shapes if s.has_chart),
                            "native_tables": sum(1 for s in slide.shapes if s.has_table),
                            "pictures": sum(1 for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE),
                            "speaker_notes_present": bool(notes_tf and notes_tf.text.strip()),
                            "visible_word_eq": vis_words,
                            "pdf_points": pts,
                            "size_matches_native": size_ok,
                            "pdf_selectable_chars": len((page.get_text("text") or "").strip()),
                            "pdf_fonts": p_fonts,
                            "embedded_fonts": sorted({f[3] for f in fonts if f[0] and f[3] and doc.extract_font(f[0])[-1]}),
                            "shape_overlaps": overlaps,
                            "clipped_shapes": clipped,
                            "text_checks": t_checks,
                            "text_survival_checks": survival,
                            "text_contrast_checks": contrast_checks,
                            "png": str(png_p),
                            "pixel_size": [pix.width, pix.height],
                            "pixel_metrics": px,
                            "png_sha256": digest(png_p),
                        }
                    )

        else:
            from PIL import Image
            import re as _re
            pdftoppm = shutil.which("pdftoppm")
            if not pdftoppm:
                raise RuntimeError("Neither PyMuPDF (fitz) nor pdftoppm is available.")
            # Page count & size via pdfinfo or pypdf
            pdf_pages_n = n_slides
            pts = list(exp_pts)
            if shutil.which("pdfinfo"):
                pinfo = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True, timeout=20).stdout
                m_pg = _re.search(r"^Pages:\s+(\d+)", pinfo, _re.M)
                if m_pg:
                    pdf_pages_n = int(m_pg.group(1))
                m_sz = _re.search(r"^Page size:\s+([0-9.]+)\s+x\s+([0-9.]+)\s+pts", pinfo, _re.M)
                if m_sz:
                    pts = [round(float(m_sz.group(1)), 2), round(float(m_sz.group(2)), 2)]
            if pdf_pages_n != n_slides:
                errors.append(f"PDF has {pdf_pages_n} pages for {n_slides} PPTX slides.")

            # Render all pages via pdftoppm and normalize names to slide-01.png ...
            raw_pref = out_dir / "_raw_slide"
            for old_f in out_dir.glob("_raw_slide*.png"):
                old_f.unlink()
            subprocess.run([pdftoppm, "-png", "-r", str(args.dpi), str(pdf_path), str(raw_pref)], check=True, timeout=120)
            raw_imgs = sorted(out_dir.glob("_raw_slide-*.png"), key=lambda x: int(_re.search(r"-(\d+)\.png$", x.name).group(1)))

            # Extract text per page via Poppler (independent of the renderer).
            page_texts = [""] * n_slides
            if poppler_page_texts is not None:
                for i in range(min(n_slides, len(poppler_page_texts))):
                    page_texts[i] = poppler_page_texts[i]
            else:
                warnings.append("PDF text extraction unavailable; slide text survival could not be independently verified.")

            # Extract PDF fonts via pdffonts
            pdf_font_names = []
            embedded_font_names = []
            if shutil.which("pdffonts"):
                pf_out = subprocess.run(["pdffonts", str(pdf_path)], capture_output=True, text=True, timeout=20).stdout.splitlines()
                for line in pf_out[2:]:
                    cols = line.split()
                    if len(cols) >= 5:
                        fname = cols[0]
                        pdf_font_names.append(fname)
                        if cols[4].lower() == "yes":
                            embedded_font_names.append(fname)
            all_pdf_fonts.update(pdf_font_names)

            for idx, slide in enumerate(prs.slides, start=1):
                png_p = out_dir / f"slide-{idx:02d}.png"
                if idx - 1 < len(raw_imgs):
                    if png_p.exists():
                        png_p.unlink()
                    raw_imgs[idx - 1].rename(png_p)
                png_paths.append(png_p)
                size_ok = all(abs(a - b) <= 2.0 for a, b in zip(pts, exp_pts))
                if not size_ok:
                    warnings.append(f"Slide {idx}: PDF size {pts} pt differs from PPTX canvas.")
                pw_px, ph_px = 0, 0
                px = None
                if png_p.exists():
                    with Image.open(png_p) as im:
                        pw_px, ph_px = im.size
                    px = pixel_metrics(png_p)
                if px is None or px["blank"]:
                    errors.append(f"Slide {idx}: rendered PNG appears blank.")

                overlaps, clipped = audit_slide_geometry(slide, slide_w_in, slide_h_in)
                vis_words = count_slide_visible_words(slide, slide_h_in)
                if idx > 1 and vis_words > 95:
                    warnings.append(f"Slide {idx}: high visible text density ({vis_words} words-eq); consider condensing for audience readability.")
                if overlaps:
                    errors.append(f"Slide {idx}: visible content overlap(s): {overlaps[:5]}")
                if clipped:
                    errors.append(f"Slide {idx}: shape(s) clip beyond canvas: {clipped[:5]}")

                pg_txt = page_texts[idx - 1] if idx - 1 < len(page_texts) else ""
                pg_norm = _re.sub(r"\s+", " ", pg_txt).lower()
                t_checks = {}
                for phrase in expected.get(idx, []):
                    p_norm = _re.sub(r"\s+", " ", str(phrase)).strip().lower()
                    t_checks[phrase] = (not p_norm) or (p_norm in pg_norm)
                missing_txt = [k for k, ok in t_checks.items() if not ok]
                if missing_txt:
                    errors.append(f"Slide {idx}: expected PDF text missing: {missing_txt}")

                pdf_norm = normalize_render_text(pg_txt)
                survival = []
                for exp in slide_expected_text(slide):
                    sv = text_survival(exp["text"], pg_txt)
                    survival.append({"shape": exp["shape"], "chars": len(normalize_render_text(exp["text"])), **sv})
                    if not sv["ok"]:
                        errors.append(f"Slide {idx}: rendered PDF is missing or truncating text from {exp['shape']}: {exp['text'][:100]!r}")
                warnings.append(f"Slide {idx}: text contrast/white-on-white check unavailable without PyMuPDF.")

                mpart = str(slide.slide_layout.slide_master.part.partname).lstrip("/")
                master_parts.append(mpart)
                if idx > 1 and slide.shapes.title and slide.shapes.title.top is not None:
                    content_title_tops.append(round(slide.shapes.title.top / 914400.0, 2))
                notes_tf = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
                checks.append({
                    "page": idx,
                    "title": slide.shapes.title.text.strip() if (slide.shapes.title and slide.shapes.title.text) else None,
                    "layout": slide.slide_layout.name,
                    "master_part": mpart,
                    "native_text_shapes": sum(1 for sh in slide.shapes if sh.has_text_frame and sh.text.strip()),
                    "native_charts": sum(1 for sh in slide.shapes if sh.has_chart),
                    "native_tables": sum(1 for sh in slide.shapes if sh.has_table),
                    "pictures": sum(1 for sh in slide.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE),
                    "speaker_notes_present": bool(notes_tf and notes_tf.text.strip()),
                    "visible_word_eq": vis_words,
                    "pdf_points": pts,
                    "size_matches_native": size_ok,
                    "pdf_selectable_chars": len(pg_txt.strip()),
                    "pdf_fonts": sorted(set(pdf_font_names)),
                    "embedded_fonts": sorted(set(embedded_font_names)),
                    "shape_overlaps": overlaps,
                    "clipped_shapes": clipped,
                    "text_checks": t_checks,
                    "text_survival_checks": survival,
                    "text_contrast_checks": None,
                    "png": str(png_p),
                    "pixel_size": [pw_px, ph_px],
                    "pixel_metrics": px,
                    "png_sha256": digest(png_p) if png_p.exists() else None,
                })

        # Whole-deck batch consistency audit (critical for #9 template & format adaptation!)
        master_counts = Counter(master_parts)
        dominant_master, dom_cnt = master_counts.most_common(1)[0] if master_counts else (None, 0)
        single_master_pct = round(100.0 * dom_cnt / max(1, len(master_parts)), 1)
        title_top_spread = round(max(content_title_tops) - min(content_title_tops), 2) if len(content_title_tops) >= 2 else 0.0
        if len(master_counts) > 1:
            warnings.append(f"Multiple slide masters active across deck ({dict(master_counts)}); verify whether intentional for scoped edit.")
        if title_top_spread > 0.35:
            warnings.append(f"Content slide title vertical top varies by {title_top_spread} in across slides; check cross-slide alignment.")

        batch_consistency = {
            "masters_used": dict(master_counts),
            "dominant_master": dominant_master,
            "single_master_coverage_pct": single_master_pct,
            "content_title_top_spread_in": title_top_spread,
            "template_theme_fonts": theme_fonts,
            "exported_pdf_fonts": sorted(all_pdf_fonts),
            "slides_with_notes": sum(1 for c in checks if c["speaker_notes_present"]),
            "all_canvas_match": all(c["size_matches_native"] for c in checks),
        }

        contact_info = make_contact_sheet(png_paths, out_dir / "contact_sheet.png")
        pixel_checks_complete = bool(checks) and all(c.get("pixel_metrics") for c in checks)
        text_survival_complete = bool(checks) and all(c.get("text_survival_checks") is not None for c in checks) and text_extractor != "unavailable"
        text_contrast_complete = bool(checks) and all(c.get("text_contrast_checks") is not None for c in checks)
        core_visual_audit_complete = bool(
            pdf_path.is_file() and contact_info and len(checks) == n_slides
            and pixel_checks_complete and text_survival_complete
        )
        visual_audit_complete = bool(core_visual_audit_complete and text_contrast_complete)
        verdict = "FAIL" if errors else ("WARN" if warnings else "PASS")
        report = {
            "verdict": verdict,
            "pptx": str(src),
            "pptx_sha256": digest(src),
            "pdf": str(pdf_path) if pdf_path.is_file() else None,
            "pdf_sha256": digest(pdf_path) if pdf_path.is_file() else None,
            "renderer": engine,
            "renderer_fallbacks": fallbacks,
            "text_extractor": text_extractor,
            "pixel_checks_complete": pixel_checks_complete,
            "text_survival_complete": text_survival_complete,
            "text_contrast_complete": text_contrast_complete,
            "core_visual_audit_complete": core_visual_audit_complete,
            "visual_audit_complete": visual_audit_complete,
            "slides_total": n_slides,
            "dpi": args.dpi,
            "batch_consistency": batch_consistency,
            "contact_sheet": contact_info,
            "checks": checks,
            "errors": errors,
            "warnings": warnings,
        }
        args.out_report.parent.mkdir(parents=True, exist_ok=True)
        args.out_report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    "verdict": verdict,
                    "renderer": engine,
                    "slides_total": n_slides,
                    "single_master_coverage_pct": single_master_pct,
                    "title_top_spread_in": title_top_spread,
                    "pdf": str(pdf_path) if pdf_path.is_file() else None,
                    "contact_sheet": contact_info["path"] if contact_info else None,
                    "errors": errors,
                    "warnings": warnings,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1 if (errors or (args.strict and warnings)) else 0
    except Exception as exc:
        print(f"render_and_audit error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
