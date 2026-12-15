#!/usr/bin/env python3
"""Multi-backend PDF intake (pdftotext -> pypdf -> optional pdfplumber), anchor extraction, PNG rendering, and cropping."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf(pdf_path: Path, work_dir: Path, dpi: int = 130, max_render_pages: int = 12) -> dict:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    work_dir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", pdf_path.stem)
    pages_text: list[str] = []
    backend = "none"

    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        p = subprocess.run([pdftotext, "-layout", "-enc", "UTF-8", str(pdf_path), "-"], capture_output=True, timeout=60)
        if p.returncode == 0:
            raw_pages = p.stdout.decode("utf-8", "replace").split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages.pop()
            if any(t.strip() for t in raw_pages):
                pages_text = raw_pages
                backend = "pdftotext"

    if not pages_text:
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(pdf_path))
            pages_text = [pg.extract_text() or "" for pg in reader.pages]
            backend = "pypdf"
        except Exception:
            pass

    if not pages_text:
        try:
            import pdfplumber
            with pdfplumber.open(str(pdf_path)) as pdf:
                cand = [pg.extract_text() or "" for pg in pdf.pages]
            if cand:
                pages_text = cand
                backend = "pdfplumber"
        except Exception:
            pass

    full_pages = [
        {"pdf_page": i, "chars": len(t.strip()), "status": "ok" if len(t.strip()) >= 30 else "needs_ocr", "text": t, "text_origin": backend}
        for i, t in enumerate(pages_text, start=1)
    ]

    rendered_pages = []
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm and full_pages:
        pg_dir = work_dir / "pdf_pages"
        pg_dir.mkdir(parents=True, exist_ok=True)
        last_pg = min(len(full_pages), max_render_pages)
        pref = pg_dir / f"{stem}_page"
        proc = subprocess.run([pdftoppm, "-png", "-r", str(dpi), "-f", "1", "-l", str(last_pg), str(pdf_path), str(pref)], capture_output=True, timeout=90)
        if proc.returncode == 0:
            for img_p in sorted(pg_dir.glob(f"{stem}_page-*.png")):
                m_pg = re.search(r"-(\d+)\.png$", img_p.name)
                if m_pg:
                    rendered_pages.append({"pdf_page": int(m_pg.group(1)), "png": str(img_p), "dpi": dpi})

    ocr_attempted_pages = []
    ocr_applied_pages = []
    warnings = []
    tesseract = shutil.which("tesseract")
    rendered_by_page = {item["pdf_page"]: Path(item["png"]) for item in rendered_pages}
    needs_ocr_before = [pg["pdf_page"] for pg in full_pages if pg["status"] == "needs_ocr"]
    if needs_ocr_before and tesseract:
        try:
            lang_proc = subprocess.run([tesseract, "--list-langs"], capture_output=True, text=True, timeout=15)
            available = set((lang_proc.stdout + lang_proc.stderr).split())
            langs = "+".join(x for x in ("eng", "chi_sim") if x in available) or ("eng" if "eng" in available else None)
        except Exception:
            langs = None
        if langs:
            for pg in full_pages:
                if pg["status"] != "needs_ocr":
                    continue
                img_path = rendered_by_page.get(pg["pdf_page"])
                if not img_path or not img_path.is_file():
                    continue
                ocr_attempted_pages.append(pg["pdf_page"])
                try:
                    proc = subprocess.run([tesseract, str(img_path), "stdout", "-l", langs, "--psm", "6"], capture_output=True, text=True, timeout=90)
                    recognized = proc.stdout.strip() if proc.returncode == 0 else ""
                    if len(recognized) >= 30:
                        pg["text"] = recognized
                        pg["chars"] = len(recognized)
                        pg["status"] = "ocr" 
                        pg["text_origin"] = "tesseract"
                        pg["ocr_language"] = langs
                        ocr_applied_pages.append(pg["pdf_page"])
                except Exception as exc:
                    warnings.append(f"OCR failed on page {pg['pdf_page']}: {type(exc).__name__}: {exc}")
        else:
            warnings.append("Tesseract is present but no usable OCR language pack (eng/chi_sim) was found")
    elif needs_ocr_before and not tesseract:
        warnings.append("Tesseract unavailable; OCR was not performed")

    needs_ocr_pages = [pg["pdf_page"] for pg in full_pages if pg["status"] == "needs_ocr"]
    ocr_recommended = bool(needs_ocr_pages)
    if needs_ocr_pages:
        warnings.append(f"OCR remains required for pages {needs_ocr_pages}; extracted text is incomplete")
    if needs_ocr_before and not pdftoppm:
        warnings.append("pdftoppm unavailable; scanned pages could not be rendered for OCR")

    anchors = []
    section_anchors = []
    for p_obj in full_pages:
        pg_num = p_obj["pdf_page"]
        for line in p_obj["text"].splitlines():
            s_line = line.strip()
            if not s_line:
                continue
            m = re.match(r"^(Figure|Fig\.|Table|图|表)\s*(\d+[A-Za-z]?)\b", s_line, re.I)
            if m:
                lbl = f"{m.group(1)} {m.group(2)}"
                anchors.append({
                    "pdf_page": pg_num,
                    "label": lbl,
                    "source_locator": f"{pdf_path.name}#p{pg_num} ({lbl})",
                    "caption_preview": s_line[:180],
                    "text_origin": p_obj.get("text_origin"),
                })
                continue
            ms = re.match(r"^(?:(\d+(?:\.\d+)?)\s+[A-Z\u4e00-\u9fff].{2,60}|(Abstract|Introduction|Methods|Results|Discussion|Conclusion|References|摘要|引言|方法|结果|讨论|结论))$", s_line)
            if ms and len(s_line) <= 80:
                section_anchors.append({
                    "pdf_page": pg_num,
                    "heading": s_line,
                    "source_locator": f"{pdf_path.name}#p{pg_num} (§{s_line[:40]})",
                    "text_origin": p_obj.get("text_origin"),
                })

    pdf_sha = sha256_file(pdf_path)

    text_out = work_dir / f"pdf_text_{stem}.json"
    text_out.write_text(json.dumps({
        "file": str(pdf_path),
        "sha256": pdf_sha,
        "backend": backend,
        "ocr_recommended": ocr_recommended,
        "needs_ocr_pages": needs_ocr_pages,
        "ocr_attempted_pages": ocr_attempted_pages,
        "ocr_applied_pages": ocr_applied_pages,
        "warnings": warnings,
        "figure_anchors": anchors,
        "section_anchors": section_anchors,
        "pages": full_pages,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    manifest_path = work_dir / "intake-manifest.json"
    manifest = {"pdfs": []}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {"pdfs": []}
    entry = {
        "file": str(pdf_path),
        "name": pdf_path.name,
        "sha256": pdf_sha,
        "backend": backend,
        "page_count": len(full_pages),
        "ocr_recommended": ocr_recommended,
        "needs_ocr_pages": needs_ocr_pages,
        "ocr_attempted_pages": ocr_attempted_pages,
        "ocr_applied_pages": ocr_applied_pages,
        "warnings": warnings,
        "text_json": str(text_out),
        "figure_anchors": anchors,
        "section_anchors": section_anchors,
    }
    manifest["pdfs"] = [x for x in manifest.get("pdfs", []) if x.get("file") != str(pdf_path)] + [entry]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "file": str(pdf_path),
        "sha256": pdf_sha,
        "backend": backend,
        "page_count": len(full_pages),
        "ocr_recommended": ocr_recommended,
        "needs_ocr_pages": needs_ocr_pages,
        "ocr_attempted_pages": ocr_attempted_pages,
        "ocr_applied_pages": ocr_applied_pages,
        "warnings": warnings,
        "text_json": str(text_out),
        "intake_manifest": str(manifest_path),
        "figure_anchors": anchors,
        "section_anchors": section_anchors,
        "rendered_pages": rendered_pages,
    }


def crop_pdf(pdf_path: Path, page: int, bbox_norm: list[float], out_png: Path, dpi: int = 200) -> dict:
    from PIL import Image
    if page < 1:
        raise ValueError(f"page must be >= 1, got {page}")
    if len(bbox_norm) != 4:
        raise ValueError("bbox must be x0,y0,x1,y1 in normalized [0,1] coordinates")
    x0, y0, x1, y1 = bbox_norm
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        raise ValueError("bbox must satisfy 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1")
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("pdftoppm unavailable for PDF cropping")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        pref = Path(td) / "pg"
        proc = subprocess.run([pdftoppm, "-png", "-r", str(dpi), "-f", str(page), "-l", str(page), str(pdf_path), str(pref)], capture_output=True, text=True, timeout=60)
        imgs = sorted(Path(td).glob("pg-*.png"))
        if proc.returncode != 0 or not imgs:
            raise ValueError(f"pdftoppm produced no image for page {page}")
        with Image.open(imgs[0]) as im:
            w, h = im.size
            crop_box = (int(round(x0 * w)), int(round(y0 * h)), int(round(x1 * w)), int(round(y1 * h)))
            cropped = im.crop(crop_box)
            cropped.save(str(out_png))
            cw, ch = cropped.size
    return {"status": "ok", "source_pdf": str(pdf_path), "page": page, "bbox_norm": bbox_norm, "dpi": dpi, "pixel_size": [cw, ch], "png": str(out_png), "png_sha256": sha256_file(out_png)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("extract")
    p1.add_argument("pdf", type=Path)
    p1.add_argument("--work-dir", type=Path, required=True)
    p1.add_argument("--dpi", type=int, default=130)
    p2 = sub.add_parser("crop")
    p2.add_argument("pdf", type=Path)
    p2.add_argument("--page", type=int, required=True)
    p2.add_argument("--bbox", required=True, help="x0,y0,x1,y1 normalized 0..1")
    p2.add_argument("--out", type=Path, required=True)
    p2.add_argument("--dpi", type=int, default=200)
    args = ap.parse_args()
    try:
        if args.cmd == "extract":
            res = extract_pdf(args.pdf, args.work_dir, dpi=args.dpi)
        else:
            bbox = [float(v.strip()) for v in args.bbox.split(",")]
            res = crop_pdf(args.pdf, args.page, bbox, args.out, dpi=args.dpi)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"intake: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
