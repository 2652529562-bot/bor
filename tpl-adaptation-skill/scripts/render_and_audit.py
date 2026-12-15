#!/usr/bin/env python3
"""Render PPTX via LibreOffice + pdftoppm, build contact_sheet.png, and run pure-OOXML + OpenCV + pdftotext audits."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from deck import EMU, NS, Package, attr, resolve_shape_bounds, slide_tree, tag


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def make_contact_sheet(pngs: list[Path], out_path: Path, cols: int = 3) -> dict | None:
    if not pngs:
        return None
    from PIL import Image, ImageDraw
    thumbs = []
    tw, th = 480, 270
    for idx, p in enumerate(pngs, 1):
        with Image.open(p) as im:
            r = min(tw / im.width, th / im.height)
            nw, nh = max(1, int(im.width * r)), max(1, int(im.height * r))
            resized = im.convert("RGB").resize((nw, nh), Image.Resampling.LANCZOS)
            thumbs.append((idx, resized))
    rows = math.ceil(len(thumbs) / cols)
    pad, label_h = 20, 24
    cw = cols * (tw + pad) + pad
    ch = rows * (th + label_h + pad) + pad
    sheet = Image.new("RGB", (cw, ch), (244, 246, 249))
    draw = ImageDraw.Draw(sheet)
    for k, (idx, im) in enumerate(thumbs):
        r, c = divmod(k, cols)
        x0 = pad + c * (tw + pad)
        y0 = pad + r * (th + label_h + pad)
        draw.text((x0, y0), f"Slide {idx}", fill=(30, 41, 59))
        sheet.paste(im, (x0, y0 + label_h))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(str(out_path))
    return {"path": str(out_path), "pixel_size": [cw, ch]}


def _shape_name_and_text(el) -> tuple[str, bool, bool]:
    """Return (name, has_text, is_placeholder) for p:sp, p:pic, or p:graphicFrame."""
    if el.tag == tag("p:sp"):
        nv = el.find("p:nvSpPr/p:cNvPr", NS)
        ph = el.find("p:nvSpPr/p:nvPr/p:ph", NS)
        txt = "".join("".join(p.itertext()) for p in el.findall("p:txBody/a:p", NS)).strip()
        return (attr(nv, "name", "Shape"), bool(txt), ph is not None)
    if el.tag == tag("p:pic"):
        nv = el.find("p:nvPicPr/p:cNvPr", NS)
        return (attr(nv, "name", "Picture"), False, False)
    if el.tag == tag("p:graphicFrame"):
        nv = el.find("p:nvGraphicFramePr/p:cNvPr", NS)
        return (attr(nv, "name", "GraphicFrame"), False, False)
    return ("Element", False, False)


def _has_notes_text(pkg: Package, slide_part: str) -> bool:
    note_part = pkg.related(slide_part, "notesSlide")
    if not note_part or note_part not in pkg.parts:
        return False
    tree = slide_tree(pkg.read(note_part))
    if tree is None:
        return False
    for sh in tree.findall("p:sp", NS):
        ph = sh.find("p:nvSpPr/p:nvPr/p:ph", NS)
        if ph is not None and ph.get("type") == "body":
            txt = "".join("".join(p.itertext()) for p in sh.findall("p:txBody/a:p", NS)).strip()
            if txt:
                return True
    return False


def audit_geometry(pkg: Package) -> tuple[list[dict], list[str], Counter, float]:
    w_in = pkg.width / EMU
    h_in = pkg.height / EMU
    slide_area = max(0.1, w_in * h_in)
    per_slide = []
    warns = []
    masters = Counter()
    title_tops = []

    for idx, (_, _, part) in enumerate(pkg.slides, 1):
        layout = pkg.related(part, "slideLayout")
        master = pkg.related(layout, "slideMaster") if layout else None
        if master:
            masters[master] += 1
        doc = pkg.read(part)
        tree = slide_tree(doc)
        boxes = []
        clipped = []
        overlaps = []
        slide_text_chars = 0

        if tree is not None:
            for sh in list(tree):
                if sh.tag not in (tag("p:sp"), tag("p:pic"), tag("p:graphicFrame")):
                    continue
                b = resolve_shape_bounds(pkg, part, sh)
                name, has_txt, is_ph = _shape_name_and_text(sh)
                if sh.tag == tag("p:sp"):
                    slide_text_chars += len("".join("".join(p.itertext()) for p in sh.findall("p:txBody/a:p", NS)).strip())
                    ph = sh.find("p:nvSpPr/p:nvPr/p:ph", NS)
                    if idx > 1 and ph is not None and ph.get("type") in ("title", "ctrTitle") and b is not None:
                        title_tops.append(round(b[1], 2))
                if b is None:
                    continue
                x, y, w, h = b
                if x < -0.05 or y < -0.05 or x + w > w_in + 0.05 or y + h > h_in + 0.05:
                    clipped.append(name)
                if is_ph and not has_txt:
                    continue
                if (w * h) < 0.70 * slide_area and (has_txt or sh.tag != tag("p:sp")):
                    boxes.append((name, x, y, w, h))

        for i in range(len(boxes)):
            n1, x1, y1, w1, h1 = boxes[i]
            for j in range(i + 1, len(boxes)):
                n2, x2, y2, w2, h2 = boxes[j]
                ix = max(0.0, min(x1 + w1, x2 + w2) - max(x1, x2))
                iy = max(0.0, min(y1 + h1, y2 + h2) - max(y1, y2))
                if ix * iy > 0 and (ix * iy) / max(1e-6, min(w1 * h1, w2 * h2)) > 0.12:
                    overlaps.append(f"{n1} & {n2}")
        if overlaps:
            warns.append(f"Slide {idx}: shape overlap(s): {overlaps[:3]}")
        if clipped:
            warns.append(f"Slide {idx}: clipped shape(s): {clipped[:3]}")
        per_slide.append({
            "page": idx,
            "overlaps": overlaps,
            "clipped": clipped,
            "pptx_text_chars": slide_text_chars,
            "notes_present": _has_notes_text(pkg, part),
        })

    title_spread = round(max(title_tops) - min(title_tops), 2) if len(title_tops) >= 2 else 0.0
    return per_slide, warns, masters, title_spread


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pptx", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--dpi", type=int, default=120)
    ap.add_argument("--out-report", type=Path, default=None)
    args = ap.parse_args()

    src = args.pptx.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = args.out_report or (out_dir / "render_audit.json")

    try:
        pkg = Package(src)
    except Exception as exc:
        rep = {
            "verdict": "FAIL", "pptx": str(src), "pdf": None,
            "slides_total": 0, "masters_used": {}, "title_top_spread_in": None,
            "pdf_fonts": [], "pdf_page_text_chars": [], "contact_sheet": None,
            "geometry_checks": [], "pixel_qa": [],
            "errors": [f"Unable to parse PPTX package: {type(exc).__name__}: {exc}"],
            "warnings": [],
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"verdict": "FAIL", "slides_total": 0, "errors": rep["errors"]}, ensure_ascii=False), file=sys.stderr)
        return 2
    n_slides = len(pkg.slides)

    office = shutil.which("libreoffice") or shutil.which("soffice")
    pdftoppm = shutil.which("pdftoppm")
    if not office or not pdftoppm:
        geom_checks, warns, masters, title_spread = audit_geometry(pkg)
        missing = [name for name, bin_p in (("libreoffice", office), ("pdftoppm", pdftoppm)) if not bin_p]
        warns.append(f"Renderer unavailable ({', '.join(missing)}); PDF/PNG visual audit skipped")
        rep = {
            "verdict": "WARN",
            "pptx": str(src),
            "pdf": None,
            "slides_total": n_slides,
            "masters_used": dict(masters),
            "title_top_spread_in": title_spread,
            "pdf_fonts": [],
            "pdf_page_text_chars": [],
            "contact_sheet": None,
            "geometry_checks": geom_checks,
            "pixel_qa": [],
            "errors": [],
            "warnings": warns,
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"verdict": "WARN", "slides_total": n_slides, "pdf": None, "warnings": warns}, ensure_ascii=False, indent=2))
        return 0

    pdf_path = out_dir / f"{src.stem}.pdf"
    with tempfile.TemporaryDirectory(prefix="tpl-render-") as td:
        prof = Path(td) / "profile"
        exp = Path(td) / "exp"
        exp.mkdir()
        proc = subprocess.run(
            [office, f"-env:UserInstallation={prof.as_uri()}", "--headless", "--convert-to", "pdf:impress_pdf_Export", "--outdir", str(exp), str(src)],
            capture_output=True, text=True, timeout=120,
        )
        fresh = exp / f"{src.stem}.pdf"
        if proc.returncode != 0 or not fresh.is_file():
            print(f"[FAIL] LibreOffice export failed: {proc.stderr}", file=sys.stderr)
            return 2
        shutil.copyfile(fresh, pdf_path)

    for old in out_dir.glob("slide-*.png"):
        old.unlink()
    pref = out_dir / "_raw"
    subprocess.run([pdftoppm, "-png", "-r", str(args.dpi), str(pdf_path), str(pref)], check=True, timeout=120)
    raws = sorted(out_dir.glob("_raw-*.png"), key=lambda x: int(re.search(r"-(\d+)\.png$", x.name).group(1)))
    pngs = []
    pixel_qa = []
    errors = []
    geom_checks, warns, masters, title_spread = audit_geometry(pkg)

    if len(raws) != n_slides:
        errors.append(f"PDF page count {len(raws)} != PPTX slide count {n_slides}")

    for idx, r_img in enumerate(raws, 1):
        dst = out_dir / f"slide-{idx:02d}.png"
        r_img.rename(dst)
        pngs.append(dst)
        try:
            import cv2, numpy as np
            arr = cv2.imread(str(dst), cv2.IMREAD_GRAYSCALE)
            ink = float(np.mean(arr < 248)) if arr is not None else 0.0
            blank = ink < 0.002
            b = max(1, min(2, min(arr.shape) // 50)) if arr is not None else 1
            edge = np.zeros_like(arr, dtype=bool)
            edge[:b, :] = True; edge[-b:, :] = True; edge[:, :b] = True; edge[:, -b:] = True
            edge_ink = float(np.mean((arr < 248)[edge])) if arr is not None else 0.0
            clipped_px = edge_ink > 0.03
            pixel_qa.append({"page": idx, "ink_ratio": round(ink, 5), "edge_ink_ratio": round(edge_ink, 5), "blank": blank, "edge_clipped": clipped_px})
            if blank:
                errors.append(f"Slide {idx}: rendered PNG appears blank")
            if clipped_px:
                warns.append(f"Slide {idx}: possible edge clipping (edge_ink={edge_ink:.4f})")
        except Exception as exc:
            warns.append(f"Slide {idx}: OpenCV pixel QA skipped ({exc})")

    pdf_page_chars = []
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        pt = subprocess.run([pdftotext, "-enc", "UTF-8", str(pdf_path), "-"], capture_output=True, timeout=30)
        if pt.returncode == 0:
            raw_pgs = pt.stdout.decode("utf-8", "replace").split("\f")
            if raw_pgs and not raw_pgs[-1].strip():
                raw_pgs.pop()
            pdf_page_chars = [len(pg.strip()) for pg in raw_pgs]
            for gc, pchars in zip(geom_checks, pdf_page_chars):
                if gc["pptx_text_chars"] > 0 and pchars == 0:
                    warns.append(f"Slide {gc['page']}: PPTX has text ({gc['pptx_text_chars']} chars) but pdftotext extracted 0 chars")

    fonts = []
    if shutil.which("pdffonts"):
        pf = subprocess.run(["pdffonts", str(pdf_path)], capture_output=True, text=True, timeout=20).stdout.splitlines()
        for line in pf[2:]:
            cols = line.split()
            if cols:
                fonts.append(cols[0])

    contact = make_contact_sheet(pngs, out_dir / "contact_sheet.png")
    verdict = "FAIL" if errors else ("WARN" if warns else "PASS")
    rep = {
        "verdict": verdict,
        "pptx": str(src),
        "pdf": str(pdf_path),
        "slides_total": n_slides,
        "masters_used": dict(masters),
        "title_top_spread_in": title_spread,
        "pdf_fonts": sorted(set(fonts)),
        "pdf_page_text_chars": pdf_page_chars,
        "contact_sheet": contact,
        "geometry_checks": geom_checks,
        "pixel_qa": pixel_qa,
        "errors": errors,
        "warnings": warns,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": verdict, "slides_total": n_slides, "pdf": str(pdf_path), "contact_sheet": contact["path"] if contact else None, "errors": errors, "warnings": warns}, ensure_ascii=False, indent=2))
    return 2 if verdict == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
