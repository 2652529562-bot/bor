#!/usr/bin/env python3
"""科研来源材料确定性解析器：支持 PDF（带页/段锚点文本提取 + 精确 Figure 边界裁切）与 CSV/TSV/JSON/XLSX 数据表解析。

用法:
  python scripts/extract_sources.py --input /input/paper.pdf -o /app/work/extracted [--dpi 200]
  python scripts/extract_sources.py --input /input/data.csv -o /app/work/extracted
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CAPTION_RE = re.compile(r"^(?:Figure|Fig\.?|图)\s*(\d+[A-Za-z]?)\s*[:.：]?\s*(.*)$", re.IGNORECASE)


def _table_sheet_summary(sheet_name: str, rows: list[list[str]], source_name: str) -> dict:
    if not rows:
        return {"sheet_name": sheet_name, "rows": 0, "error": "表格为空"}
    headers = rows[0]
    data_rows = rows[1:]
    categories = [r[0] if len(r) > 0 else "" for r in data_rows]
    palette = ["#3a6ea5", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b"]
    shapes = ["circle", "square", "triangle", "circle", "square", "triangle"]
    series = []
    for col_idx in range(1, len(headers)):
        col_vals, numeric_hits = [], 0
        for r in data_rows:
            raw = r[col_idx] if col_idx < len(r) else ""
            try:
                v = float(raw)
                col_vals.append(v)
                numeric_hits += 1
            except (TypeError, ValueError):
                col_vals.append(None)
        if numeric_hits > 0:
            series.append({
                "series_id": f"S{col_idx}", "label": headers[col_idx], "values": col_vals,
                "color": palette[(col_idx - 1) % len(palette)],
                "shape": shapes[(col_idx - 1) % len(shapes)],
                "source_ref": f"{source_name}#{sheet_name}.col{col_idx + 1}",
            })
    return {
        "sheet_name": sheet_name, "headers": headers, "row_count": len(data_rows),
        "rows": data_rows, "preview_rows": data_rows[:10],
        "chart_candidate_only": True,
        "chart_skeleton": {
            "chart_type": "bar",
            "x_axis": {"label": headers[0] if headers else "", "categories": categories},
            "y_axis": {"label": "", "unit": ""},
            "series": series,
        },
    }


def parse_tabular(path: Path, out_dir: Path) -> dict:
    """Parse all available rows/sheets; chart_skeleton is a candidate, not a scientific decision."""
    ext = path.suffix.lower()
    sheets: list[dict] = []
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
            rows = [[c.strip() for c in r] for r in csv.reader(f, delimiter=delim) if any(c.strip() for c in r)]
        sheets = [_table_sheet_summary("data", rows, path.name)]
    elif ext == ".json":
        obj = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(obj, list) and obj and isinstance(obj[0], dict):
            headers = list(obj[0].keys())
            rows = [headers] + [[str(item.get(h, "")) for h in headers] for item in obj]
            sheets = [_table_sheet_summary("data", rows, path.name)]
        else:
            out_file = out_dir / f"{path.stem}_parsed.json"
            out_file.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"kind": "json", "path": str(path), "parsed_path": str(out_file), "note": "非行对象表；未自动推断图表"}
    elif ext in (".xlsx", ".xlsm"):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
            for ws in wb.worksheets:
                rows = []
                for r in ws.iter_rows(values_only=True):
                    vals = ["" if v is None else str(v).strip() for v in r]
                    if any(vals): rows.append(vals)
                sheets.append(_table_sheet_summary(ws.title, rows, path.name))
            wb.close()
        except ImportError:
            return {"kind": "xlsx", "path": str(path), "error": "缺少 openpyxl，无法解析 xlsx"}
    if not sheets:
        return {"kind": "table", "path": str(path), "rows": 0, "error": "表格为空"}
    valid = [x for x in sheets if not x.get("error")]
    out = {
        "kind": "table", "path": str(path), "sheet_count": len(sheets),
        "active_sheet_or_first": sheets[0].get("sheet_name"),
        "sheets": sheets,
        "selection_required": len(sheets) > 1,
        "note": "chart_skeleton 仅为机械解析候选；必须依据 task.md 选择正确 sheet/列，并核对单位、分类与缺失值。",
    }
    # Keep a top-level candidate for simple single-sheet files only.
    if len(valid) == 1 and len(sheets) == 1:
        out["chart_skeleton"] = valid[0].get("chart_skeleton")
    out_file = out_dir / f"{path.stem}_table.json"
    out_file.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return {k: v for k, v in out.items() if k != "sheets"} | {"parsed_path": str(out_file), "sheet_summaries": [
        {"sheet_name": x.get("sheet_name"), "row_count": x.get("row_count"), "headers": x.get("headers"), "error": x.get("error")}
        for x in sheets
    ]}

def group_words_into_lines(words: list[dict], y_tol: float = 3.5) -> list[dict]:
    if not words:
        return []
    sorted_w = sorted(words, key=lambda w: (round(w["top"] / y_tol), w["x0"]))
    lines: list[list[dict]] = []
    for w in sorted_w:
        if not lines or abs(w["top"] - lines[-1][0]["top"]) > y_tol:
            lines.append([w])
        else:
            lines[-1].append(w)
    out = []
    for grp in lines:
        grp.sort(key=lambda w: w["x0"])
        out.append(
            {
                "text": " ".join(w["text"] for w in grp).strip(),
                "x0": min(w["x0"] for w in grp),
                "top": min(w["top"] for w in grp),
                "x1": max(w["x1"] for w in grp),
                "bottom": max(w["bottom"] for w in grp),
                "word_count": len(grp),
            }
        )
    out.sort(key=lambda ln: ln["top"])
    return out



def extract_figure_topology(page, fx0: float, fy0: float, fx1: float, fy1: float, words: list[dict]) -> dict:
    """提取 Figure bbox 内的文字坐标与矢量几何图元（辅助纯文本/弱视觉模型精确还原拓扑）。"""
    fig_words = []
    for w in words:
        wx0, wy0, wx1, wy1 = float(w["x0"]), float(w["top"]), float(w["x1"]), float(w["bottom"])
        cx, cy = (wx0 + wx1) / 2.0, (wy0 + wy1) / 2.0
        if fx0 <= cx <= fx1 and fy0 <= cy <= fy1:
            fig_words.append({
                "text": w["text"],
                "cx": round(cx, 1),
                "cy": round(cy, 1),
                "bbox_pt": [round(wx0, 1), round(wy0, 1), round(wx1, 1), round(wy1, 1)],
            })
    rects = []
    for r in (getattr(page, "rects", None) or []):
        rx0, ry0, rx1, ry1 = float(r.get("x0", 0)), float(r.get("top", 0)), float(r.get("x1", 0)), float(r.get("bottom", 0))
        if rx1 >= fx0 and rx0 <= fx1 and ry1 >= fy0 and ry0 <= fy1:
            rects.append([round(rx0, 1), round(ry0, 1), round(rx1, 1), round(ry1, 1)])
    lines_v = []
    for ln in (getattr(page, "lines", None) or []):
        lx0, ly0, lx1, ly1 = float(ln.get("x0", 0)), float(ln.get("top", 0)), float(ln.get("x1", 0)), float(ln.get("bottom", 0))
        if lx1 >= fx0 and lx0 <= fx1 and ly1 >= fy0 and ly0 <= fy1:
            lines_v.append([round(lx0, 1), round(ly0, 1), round(lx1, 1), round(ly1, 1)])
    curves_n = 0
    for cv in (getattr(page, "curves", None) or []):
        cx0, cy0, cx1, cy1 = float(cv.get("x0", 0)), float(cv.get("top", 0)), float(cv.get("x1", 0)), float(cv.get("bottom", 0))
        if cx1 >= fx0 and cx0 <= fx1 and cy1 >= fy0 and cy0 <= fy1:
            curves_n += 1
    return {
        "bbox_pt": [round(fx0, 1), round(fy0, 1), round(fx1, 1), round(fy1, 1)],
        "labels": fig_words[:200],
        "vector_counts": {"rects": len(rects), "lines": len(lines_v), "curves": curves_n},
        "rects_pt": rects[:80],
        "lines_pt": lines_v[:120],
    }

def infer_figure_bbox(page, cap_ln: dict, all_lines: list[dict]) -> tuple[float, float, float, float]:
    """利用 page.images + page.rects + page.curves + 上方正文段落边界精确推断 Figure 区域。"""
    pw, ph = float(page.width), float(page.height)
    cap_top = float(cap_ln["top"])

    # 判断跨栏或单栏图注
    if cap_ln["x0"] < pw * 0.35 and cap_ln["x1"] > pw * 0.55:
        col_x0, col_x1 = pw * 0.04, pw * 0.96
    elif cap_ln["x0"] >= pw * 0.45:
        col_x0, col_x1 = pw * 0.48, pw * 0.96
    else:
        col_x0, col_x1 = pw * 0.04, pw * 0.52

    # 寻找图注上方最近的正文段落底边作为上界（避免把正文裁进来）
    prose_bottom = 20.0
    for ln in all_lines:
        if ln["bottom"] < cap_top - 12:
            # 宽度较大且词数较多的连续行更可能是正文，而非图中短标签
            if ln["x1"] > col_x0 and ln["x0"] < col_x1:
                if (ln["x1"] - ln["x0"]) > pw * 0.25 and ln.get("word_count", 0) >= 6:
                    if not CAPTION_RE.match(ln["text"]):
                        prose_bottom = max(prose_bottom, float(ln["bottom"]) + 4.0)

    # 收集图注上方、水平有重叠的图像与矢量框/曲线
    boxes: list[tuple[float, float, float, float]] = []
    for obj in (getattr(page, "images", None) or []) + (getattr(page, "rects", None) or []) + (getattr(page, "curves", None) or []):
        ox0 = float(obj.get("x0", 0))
        oy0 = float(obj.get("top", 0))
        ox1 = float(obj.get("x1", 0))
        oy1 = float(obj.get("bottom", 0))
        if oy1 <= cap_top + 4.0 and oy0 < cap_top - 8.0 and oy1 > prose_bottom:
            if ox1 > col_x0 and ox0 < col_x1 and (ox1 - ox0) > 12.0 and (oy1 - oy0) > 12.0:
                boxes.append((ox0, oy0, ox1, oy1))

    if boxes:
        bx0 = max(pw * 0.03, min(b[0] for b in boxes) - 8.0)
        by0 = max(prose_bottom, min(b[1] for b in boxes) - 8.0)
        bx1 = min(pw * 0.97, max(b[2] for b in boxes) + 8.0)
        by1 = min(cap_top - 3.0, max(b[3] for b in boxes) + 6.0)
        if bx1 - bx0 >= 40.0 and by1 - by0 >= 40.0:
            return bx0, by0, bx1, by1

    # 兜底：使用栏宽与上方正文边界之间的区域
    fy0 = max(prose_bottom, cap_top - ph * 0.42)
    fy1 = max(fy0 + 40.0, cap_top - 4.0)
    return col_x0, fy0, col_x1, fy1


def parse_pdf(pdf_path: Path, out_dir: Path, dpi: int) -> dict:
    try:
        import pdfplumber
    except ImportError:
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(pdf_path))
            pages = []
            for idx, pg in enumerate(reader.pages, 1):
                pages.append({"page": idx, "anchor": f"P1.p{idx}", "text": (pg.extract_text() or "").strip()})
            txt_path = out_dir / f"{pdf_path.stem}_text.json"
            txt_path.write_text(json.dumps({"pdf": str(pdf_path), "pages": pages}, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"kind": "pdf", "path": str(pdf_path), "pages": len(pages), "text_json": str(txt_path),
                    "figures": [], "figure_extraction_status": "text_only",
                    "figure_errors": ["pdfplumber unavailable; page text extracted via pypdf, no figure crops generated"]}
        except ImportError:
            return {"kind": "pdf", "path": str(pdf_path), "error": "缺少 pdfplumber 与 pypdf"}

    pages_text = []
    figures = []
    figure_errors = []
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        with pdfplumber.open(str(pdf_path)) as pdf:
            for p_idx, page in enumerate(pdf.pages, 1):
                raw_text = (page.extract_text() or "").strip()
                paras = [p.strip() for p in re.split(r"\n\s*\n", raw_text) if p.strip()]
                pages_text.append(
                    {
                        "page": p_idx,
                        "paragraphs": [{"anchor": f"P1.p{p_idx}.¶{i + 1}", "text": p} for i, p in enumerate(paras)],
                    }
                )

                words = page.extract_words(use_text_flow=True) or []
                lines = group_words_into_lines(words)
                pages_text[-1]["line_anchors"] = [
                    {"anchor": f"P1.p{p_idx}.L{i + 1}", "text": ln["text"],
                     "bbox_pt": [round(ln["x0"], 1), round(ln["top"], 1),
                                 round(ln["x1"], 1), round(ln["bottom"], 1)]}
                    for i, ln in enumerate(lines)
                ]
                cap_hits = [(m.group(1), ln) for ln in lines if (m := CAPTION_RE.match(ln["text"]))]
                if not cap_hits:
                    continue

                try:
                    from PIL import Image, ImageChops

                    prefix = tmp_dir / f"p_{p_idx}"
                    res = subprocess.run(
                        ["pdftoppm", "-png", "-r", str(dpi), "-f", str(p_idx), "-l", str(p_idx), str(pdf_path), str(prefix)],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    pngs = sorted(tmp_dir.glob(f"p_{p_idx}*.png"))
                    if res.returncode != 0 or not pngs:
                        figure_errors.append({"page": p_idx, "figure_ids": [f"fig_{n.lower()}" for n, _ in cap_hits],
                                              "error": "pdftoppm render failed or produced no page image",
                                              "stderr": (res.stderr or "")[-500:]})
                    if res.returncode == 0 and pngs:
                        with Image.open(pngs[0]) as page_im:
                            sx = page_im.width / float(page.width)
                            sy = page_im.height / float(page.height)
                            for fig_num, cap_ln in cap_hits:
                                fx0, fy0, fx1, fy1 = infer_figure_bbox(page, cap_ln, lines)
                                crop = page_im.crop((int(fx0 * sx), int(fy0 * sy), int(fx1 * sx), int(fy1 * sy))).convert("RGB")
                                bg = crop.copy()
                                bg.paste((255, 255, 255), (0, 0, crop.width, crop.height))
                                diff = ImageChops.difference(crop, bg).convert("L").point(lambda p: 255 if p > 8 else 0)
                                bbox = diff.getbbox()
                                if bbox:
                                    crop = crop.crop((max(0, bbox[0] - 12), max(0, bbox[1] - 12), min(crop.width, bbox[2] + 12), min(crop.height, bbox[3] + 12)))
                                fpath = fig_dir / f"fig_{fig_num.lower()}_p{p_idx}.png"
                                crop.save(fpath)
                                topo = extract_figure_topology(page, fx0, fy0, fx1, fy1, words)
                                topo_path = fig_dir / f"fig_{fig_num.lower()}_p{p_idx}_topology.json"
                                topo_path.write_text(json.dumps(topo, ensure_ascii=False, indent=2), encoding="utf-8")
                                figures.append(
                                    {
                                        "figure_id": f"fig_{fig_num.lower()}",
                                        "page": p_idx,
                                        "caption": cap_ln["text"],
                                        "bbox_pt": [round(fx0, 1), round(fy0, 1), round(fx1, 1), round(fy1, 1)],
                                        "image_path": str(fpath),
                                        "topology_json": str(topo_path),
                                    }
                                )
                except Exception as exc:
                    figure_errors.append({"page": p_idx, "error": f"{type(exc).__name__}: {exc}"})

    txt_path = out_dir / f"{pdf_path.stem}_text.json"
    txt_path.write_text(json.dumps({"pdf": str(pdf_path), "pages": pages_text, "figures": figures}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"kind": "pdf", "path": str(pdf_path), "pages": len(pages_text), "text_json": str(txt_path),
            "figures": figures, "figure_errors": figure_errors,
            "figure_extraction_status": "complete" if figures and not figure_errors else ("partial" if figures or figure_errors else "no_caption_detected")}


def main() -> int:
    ap = argparse.ArgumentParser(description="解析 PDF 与数据表，输出带来源锚点的结构化材料")
    ap.add_argument("--input", required=True, help="输入文件路径（PDF/CSV/TSV/JSON/XLSX）")
    ap.add_argument("-o", "--output", required=True, help="输出目录")
    ap.add_argument("--dpi", type=int, default=200, help="PDF 图表提取 DPI")
    args = ap.parse_args()

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"[FAIL] 输入文件不存在: {in_path}")
        return 2

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    ext = in_path.suffix.lower()

    if ext == ".pdf":
        info = parse_pdf(in_path, out_dir, args.dpi)
    elif ext in (".csv", ".tsv", ".json", ".xlsx", ".xlsm"):
        info = parse_tabular(in_path, out_dir)
    else:
        txt = in_path.read_text(encoding="utf-8", errors="replace")
        paras = [p.strip() for p in re.split(r"\n\s*\n", txt) if p.strip()]
        out_f = out_dir / f"{in_path.stem}_text.json"
        out_f.write_text(json.dumps({"paragraphs": [{"anchor": f"S1.¶{i + 1}", "text": p} for i, p in enumerate(paras)]}, ensure_ascii=False, indent=2), encoding="utf-8")
        info = {"kind": "text", "path": str(in_path), "paragraphs": len(paras), "text_json": str(out_f)}

    print(f"[PASS] 材料解析完成: {json.dumps(info, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
