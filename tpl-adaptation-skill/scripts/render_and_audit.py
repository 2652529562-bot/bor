#!/usr/bin/env python3
"""Render PPTX via LibreOffice + pdftoppm, build contact_sheet.png, and run OpenCV + OOXML audits."""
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deck import Package, inventory  # noqa: E402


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


def audit_geometry(slides, w_in, h_in) -> tuple[list[dict], list[str]]:
    slide_area = max(0.1, w_in * h_in)
    per_slide = []
    warns = []
    for idx, slide in enumerate(slides, 1):
        boxes = []
        clipped = []
        overlaps = []
        for sh in slide.get("shapes", []):
            b = sh.get("bounds_in")
            if not b or len(b) < 4 or None in b:
                continue
            x, y, w, h = [float(v) for v in b[:4]]
            name = sh.get("name") or f"shape_{sh.get('shape_id', idx)}"
            if x < -0.05 or y < -0.05 or x + w > w_in + 0.05 or y + h > h_in + 0.05:
                clipped.append(name)
            has_txt = bool((sh.get("text") or "").strip())
            is_placeholder = sh.get("placeholder") is not None
            if is_placeholder and not has_txt:
                continue
            if (w * h) < 0.70 * slide_area and (has_txt or sh.get("placeholder_type") in ("pic", "chart", "tbl")):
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
        per_slide.append({"page": idx, "overlaps": overlaps, "clipped": clipped, "notes_present": bool(slide.get("notes_part"))})
    return per_slide, warns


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

    office = shutil.which("libreoffice") or shutil.which("soffice")
    pdftoppm = shutil.which("pdftoppm")
    if not office or not pdftoppm:
        print("[FAIL] libreoffice or pdftoppm unavailable", file=sys.stderr)
        return 2

    pkg = Package(str(src))
    inv = inventory(pkg)
    n_slides = len(inv["slides"])
    w_in, h_in = inv["size_in"]
    layout_master = {l["part"]: l["master"] for l in inv["layouts"]}
    masters = Counter(layout_master.get(s["layout"], "?") for s in inv["slides"])
    title_tops = []
    for s in inv["slides"][1:]:
        for sh in s.get("shapes", []):
            if sh.get("placeholder_type") in ("title", "ctrTitle") and sh.get("bounds_in"):
                title_tops.append(round(float(sh["bounds_in"][1]), 2))
                break
    title_spread = round(max(title_tops) - min(title_tops), 2) if len(title_tops) >= 2 else 0.0

    pdf_path = out_dir / f"{src.stem}.pdf"
    with tempfile.TemporaryDirectory(prefix="tpl-render-") as td:
        prof = Path(td) / "profile"
        exp = Path(td) / "exp"
        exp.mkdir()
        proc = subprocess.run([office, f"-env:UserInstallation={prof.as_uri()}", "--headless", "--convert-to", "pdf:impress_pdf_Export", "--outdir", str(exp), str(src)], capture_output=True, text=True, timeout=120)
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
    geom_checks, warns = audit_geometry(inv["slides"], w_in, h_in)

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
        except Exception:
            pass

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
        "contact_sheet": contact,
        "geometry_checks": geom_checks,
        "pixel_qa": pixel_qa,
        "errors": errors,
        "warnings": warns,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": verdict, "slides_total": n_slides, "pdf": str(pdf_path), "contact_sheet": contact["path"] if contact else None, "errors": errors, "warnings": warns}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
