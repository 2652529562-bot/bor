#!/usr/bin/env python3
"""Evidence-Bound Native Academic PPTX Builder & Source-Preserving Editor.

Features:
  - Preserves supplied .pptx / .potx masters, layouts, themes, logos & footers byte-for-byte
    (verified via canonical C14N SHA-256 checksums before and after save).
  - Clean 16:9 widescreen native fallback when no template is supplied.
  - Full edit/adapt mode: keep_slides / delete_slides / reordering, cross-run safe targeted
    text edits (never crashes when PowerPoint splits text across XML runs), untouched slide
    XML byte-identity verification, and appending new slides.
  - Rich native objects: 5 chart types (column, stacked_column, bar, line, scatter) with
    Okabe-Ito colorblind-safe styling, publication-styled native tables, aspect-preserving
    images with clean caption bars, inline **bold lead-in:** paragraph styling, and optional
    subtle slide-level source citation footers.
  - Structured complementary speaker notes written to PPTX notes pane AND standalone
    speaker_notes.md, with automated speaking-rate pacing & notes-vs-slide redundancy audits.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zipfile import ZipFile

from lxml import etree
from PIL import Image
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from ooxml_compat import (  # noqa: E402
    CategoryChartData,
    Inches,
    MSO_ANCHOR,
    MSO_AUTO_SIZE,
    MSO_SHAPE,
    PP_ALIGN,
    Presentation,
    Pt,
    REL_NOTES,
    RGBColor,
    XL_CHART_TYPE,
    XL_LABEL_POSITION,
    XL_LEGEND_POSITION,
    XyChartData,
    _rels_path,
    _resolve_target,
)
from paper_intake import inspect_presentation, load_pptx_or_potx  # noqa: E402

VERSION = "2.1.0"
FIG_TAB_REF_RE = re.compile(r"\b(Fig(?:ure|\.)?|Table|Eq(?:uation|\.)?)\s*(\d+[A-Za-z]?)\b", re.IGNORECASE)
ID_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*\Z")
TEMPLATE_PART_RE = re.compile(r"ppt/(slideMasters|slideLayouts|theme)/.*\.(xml|rels)\Z")
SLIDE_PART_RE = re.compile(r"ppt/slides/slide\d+\.xml\Z")
CJK_RE = re.compile(r"[\u3000-\u303F\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]")
BOLD_LEAD_RE = re.compile(r"^\*\*([^*]+)\*\*(.*)$", re.DOTALL)

OKABE_ITO_HEX = ["0072B2", "D55E00", "009E73", "CC79A7", "E69F00", "56B4E9", "334155"]


def require(ok: bool, msg: str) -> None:
    if not ok:
        raise ValueError(msg)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_rgb(hex_str: str) -> RGBColor:
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return RGBColor(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def inches(emu: Optional[int]) -> Optional[float]:
    return round(emu / 914400.0, 4) if emu is not None else None


def geometry(shape: Any) -> List[Optional[float]]:
    return [inches(getattr(shape, k, None)) for k in ("left", "top", "width", "height")]


def finite_nums(vals: List[Any]) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in vals)


def canonical_parts(path: Path, pattern: re.Pattern) -> Dict[str, str]:
    with ZipFile(path) as zf:
        return {
            name: hashlib.sha256(etree.tostring(etree.fromstring(zf.read(name)), method="c14n")).hexdigest()
            for name in zf.namelist()
            if pattern.fullmatch(name)
        }


def all_shapes(shapes):
    for s in shapes:
        yield s
        if hasattr(s, "shapes"):
            yield from all_shapes(s.shapes)


def index_items(items: List[Dict[str, Any]], label: str) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    require(isinstance(items, list), f"{label} must be a list of objects")
    for idx, item in enumerate(items, 1):
        require(isinstance(item, dict), f"{label}[{idx}] must be an object")
        ident = item.get("id")
        require(isinstance(ident, str) and bool(ID_RE.fullmatch(ident)), f"{label}: invalid id {ident!r}")
        require(ident not in out, f"{label}: duplicate id {ident!r}")
        out[ident] = item
    return out


ALLOWED_EVIDENCE_KINDS = {"experimental_data", "schematic_diagram", "prior_work", "method_spec"}


def require_classified_source(source_id: str, sources: Dict[str, Dict[str, Any]], label: str) -> None:
    require(isinstance(source_id, str) and bool(source_id.strip()), f"{label}: evidence IDs must be non-empty strings")
    require(source_id in sources, f"{label}: unknown evidence ID '{source_id}'")
    kind = str(sources[source_id].get("evidence_kind", "")).strip()
    require(
        kind in ALLOWED_EVIDENCE_KINDS,
        f"{label}: source '{source_id}' has evidence_kind={kind!r}; classify it as one of {sorted(ALLOWED_EVIDENCE_KINDS)} before building. 'unclassified' is intake-only.",
    )


def resolve_refs(item: Dict[str, Any], sources: Dict[str, Dict[str, Any]], label: str) -> List[str]:
    ids = item.get("evidence", [])
    require(isinstance(ids, list), f"{label}: evidence must be a list of source IDs")
    for source_id in ids:
        require_classified_source(source_id, sources, label)
    require(bool(ids) or bool(item.get("uncertainty")), f"{label}: provide evidence IDs or an explicit uncertainty note")
    return ids


def resolve_layout(prs: Presentation, target: Any):
    require(target is not None, "Specify a layout index, name, or {master, index/name} from template_inventory.json")
    if isinstance(target, int) and not isinstance(target, bool):
        require(0 <= target < len(prs.slide_masters[0].slide_layouts), f"Layout index {target} out of range")
        return prs.slide_masters[0].slide_layouts[target]
    if isinstance(target, str):
        target = {"name": target}
    require(isinstance(target, dict), f"Invalid layout specifier: {target!r}")
    mi = target.get("master", 0)
    require(isinstance(mi, int) and 0 <= mi < len(prs.slide_masters), f"Master index {mi} out of range")
    cands = prs.slide_masters[mi].slide_layouts
    if "index" in target:
        li = target["index"]
        require(isinstance(li, int) and 0 <= li < len(cands), f"Layout index {li} out of range")
        chosen = cands[li]
        require("name" not in target or target["name"] == chosen.name, "Layout index and name disagree")
        return chosen
    matches = [ly for ly in cands if ly.name == target.get("name")]
    if not matches:
        # Case-insensitive fallback
        matches = [ly for ly in cands if ly.name.lower() == str(target.get("name", "")).lower()]
    require(len(matches) == 1, f"Layout name must match uniquely: {target.get('name')!r}")
    return matches[0]


def discard_all_slides(prs: Presentation) -> None:
    sld_ids = prs.slides._sldIdLst
    for sid in list(sld_ids):
        sld_ids.remove(sid)
        prs.part.drop_rel(sid.rId)


def filter_and_reorder_slides(prs: Presentation, keep_1based: List[int]) -> Dict[int, Any]:
    """Keep only specified 1-based original slide indices in exact requested order."""
    sld_ids = prs.slides._sldIdLst
    orig_entries = list(sld_ids)
    total = len(orig_entries)
    require(all(isinstance(i, int) and 1 <= i <= total for i in keep_1based), f"keep_slides indices out of range 1..{total}")
    require(len(set(keep_1based)) == len(keep_1based), "keep_slides contains duplicate slide numbers")

    keep_set = set(keep_1based)
    # Map original 1-based slide index -> Slide object before mutation
    orig_slides = {i + 1: prs.slides[i] for i in range(total)}

    # Detach all entries cleanly; drop package relationships only for removed slides
    for idx_1, entry in enumerate(orig_entries, start=1):
        sld_ids.remove(entry)
        if idx_1 not in keep_set:
            prs.part.drop_rel(entry.rId)
    for idx_1 in keep_1based:
        sld_ids.append(orig_entries[idx_1 - 1])

    return {idx_1: orig_slides[idx_1] for idx_1 in keep_1based}


def remove_orphan_slide_parts(prs: Presentation) -> None:
    """Remove slide, notes, relationship and content-type parts no longer in sldIdLst."""
    pkg = prs.part._pkg
    pres_part = prs.part.partname.lstrip("/")
    referenced = {
        target.lstrip("/")
        for rel_type, target in pkg.rel_targets(pres_part).values()
        if rel_type.endswith("/slide")
    }
    orphans = [
        name for name in (set(pkg.files) | set(pkg.xml_cache))
        if SLIDE_PART_RE.match(name) and name not in referenced
    ]
    for orphan in orphans:
        to_remove = {orphan, _rels_path(orphan)}
        try:
            for rel in list(pkg.get_rels(orphan)):
                if rel.get("Type") == REL_NOTES:
                    note = _resolve_target(orphan, rel.get("Target", "")).lstrip("/")
                    to_remove.update((note, _rels_path(note)))
        except Exception:
            pass
        for name in to_remove:
            pkg.files.pop(name, None)
            pkg.xml_cache.pop(name, None)
        for override in list(pkg.ct_el):
            if override.get("PartName") in {"/" + name for name in to_remove}:
                pkg.ct_el.remove(override)


def find_placeholder(slide: Any, idx: int):
    require(isinstance(idx, int) and not isinstance(idx, bool), "Placeholder idx must be an integer")
    matches = [sh for sh in slide.placeholders if sh.placeholder_format.idx == idx]
    require(len(matches) == 1, f"Placeholder idx={idx} not found uniquely on layout '{slide.slide_layout.name}'")
    return matches[0]


def estimate_crowding(text: str, box: List[Optional[float]], font_pt: float, warnings: List[str], label: str) -> None:
    if not text or not box or box[2] is None or box[3] is None:
        return
    w_pt = max((box[2] - 0.18) * 72.0, 20.0)
    h_pt = max((box[3] - 0.12) * 72.0, 14.0)
    lines = 0
    for para in text.split("\n"):
        if not para.strip():
            lines += 1
            continue
        pw = sum(1.02 if ord(ch) > 0x2E80 else 0.54 for ch in para) * font_pt
        lines += max(1, math.ceil(pw / w_pt))
    if lines * font_pt * 1.28 > h_pt * 1.08:
        warnings.append(f"{label}: estimated text height ({lines} lines @ {font_pt}pt) may crowd box ({box[2]:.2f}x{box[3]:.2f} in); inspect rendered PNG.")


def write_rich_paragraphs(
    shape: Any,
    records: List[Dict[str, Any]],
    warnings: List[str],
    label: str,
    fallback_pt: float = 18.0,
    is_title: bool = False,
) -> str:
    require(shape.has_text_frame, f"{label}: target shape has no text frame")
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.clear()
    box = geometry(shape)
    plain_lines: List[str] = []

    for i, rec in enumerate(records):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = int(rec.get("level", 0))
        if not is_title:
            p.space_after = Pt(5 if len(records) <= 5 else 3)
        raw_txt = str(rec.get("text", ""))
        fpt = rec.get("font_pt")
        col_hex = rec.get("color_hex")
        bold_flag = rec.get("bold")

        if fpt is not None:
            require(finite_nums([fpt]) and fpt > 0, f"{label}: invalid font_pt {fpt}")
            if fpt < 12 and not rec.get("allow_small_font"):
                warnings.append(f"{label}: explicit font_pt={fpt} < 12pt; check projection legibility.")

        m_bold = BOLD_LEAD_RE.match(raw_txt) if not is_title else None
        if m_bold:
            r1 = p.add_run()
            r1.text = m_bold.group(1)
            r1.font.bold = True
            r2 = p.add_run()
            r2.text = m_bold.group(2)
            for run in (r1, r2):
                if fpt is not None:
                    run.font.size = Pt(fpt)
                if col_hex:
                    run.font.color.rgb = parse_rgb(col_hex)
            plain_lines.append(m_bold.group(1) + m_bold.group(2))
        else:
            p.text = raw_txt
            if fpt is not None:
                p.font.size = Pt(fpt)
            if bold_flag is not None:
                p.font.bold = bool(bold_flag)
            if col_hex:
                p.font.color.rgb = parse_rgb(col_hex)
            plain_lines.append(raw_txt)

    est_pt = max((float(r["font_pt"] if r.get("font_pt") is not None else fallback_pt) for r in records), default=fallback_pt)
    combined = "\n".join(plain_lines)

    # Deterministic fit-to-box. Cover titles need a stricter height budget because
    # title-slide subtitle placeholders often sit immediately below the title box.
    if box[2] and box[3] and est_pt > 13.0 and not all(r.get("lock_font") for r in records):
        w_pt = max((float(box[2]) - 0.25) * 72.0, 72.0)
        h_pt = max((float(box[3]) - 0.16) * 72.0, 24.0)
        def _est_h(pt_sz: float) -> float:
            total_ln = 0
            for ln in combined.split("\n"):
                if not ln.strip():
                    continue
                lw = sum(1.06 if ord(c) > 0x2E80 else 0.56 for c in ln) * pt_sz
                total_ln += max(1, math.ceil(lw / w_pt))
            return total_ln * pt_sz * (1.28 if is_title else 1.34) + max(0, len(records) - 1) * (0.0 if is_title else 5.0)

        fit_ratio = 0.97 if is_title else 1.05
        min_pt = 14.0 if is_title else 13.0
        if _est_h(est_pt) > h_pt * fit_ratio:
            target_pt = est_pt
            while target_pt > min_pt and _est_h(target_pt) > h_pt * fit_ratio:
                target_pt = max(min_pt, target_pt - 1.0)
            if target_pt < est_pt:
                for p, rec in zip(tf.paragraphs, records):
                    if rec.get("lock_font"):
                        continue
                    cur = float(rec["font_pt"] if rec.get("font_pt") is not None else est_pt)
                    new_sz = min(cur, target_pt)
                    if p.runs:
                        for run in p.runs:
                            run.font.size = Pt(new_sz)
                    else:
                        p.font.size = Pt(new_sz)
                est_pt = target_pt
                if is_title and target_pt <= 16.0:
                    warnings.append(f"{label}: title auto-shrunk to {target_pt:.0f}pt; consider shortening the title for projection readability.")

    estimate_crowding(combined, box, est_pt, warnings, label)
    return combined


def apply_targeted_edit(slide: Any, item: Dict[str, Any]) -> Dict[str, Any]:
    """Apply exact single-run or cross-run paragraph text replacement on a native shape."""
    old = str(item.get("before") if item.get("before") is not None else item.get("find", ""))
    new = str(item.get("after") if item.get("after") is not None else item.get("replace", ""))
    if item.get("shape_id") is not None:
        sid = item["shape_id"]
        matches = [s for s in all_shapes(slide.shapes) if s.shape_id == sid]
        require(len(matches) == 1 and matches[0].has_text_frame, f"shape_id={sid} must identify one editable text shape")
        target = matches[0]
    else:
        matches = [
            s for s in all_shapes(slide.shapes)
            if s.has_text_frame and old and any(old in "".join(r.text for r in p.runs) for p in s.text_frame.paragraphs)
        ]
        require(len(matches) == 1, f"Targeted edit without shape_id matched {len(matches)} shapes for '{old}'; specify shape_id.")
        target = matches[0]
        sid = target.shape_id
    replace_all = bool(item.get("replace_all", False))
    require(bool(old) and old != new, "Edit requires non-empty 'before' distinct from 'after'")

    # 1. Preferred: exact single-run match (100% run formatting fidelity)
    single_runs = [r for p in target.text_frame.paragraphs for r in p.runs if old in r.text]
    if single_runs:
        if replace_all:
            cnt = 0
            for r in single_runs:
                cnt += r.text.count(old)
                r.text = r.text.replace(old, new)
            return {"shape_id": sid, "mode": "single_run_all", "replacements": cnt, "before": old, "after": new}
        total_occ = sum(r.text.count(old) for r in single_runs)
        require(total_occ == 1, f"shape_id={sid}: '{old}' occurs {total_occ} times; narrow 'before' or set replace_all=true")
        single_runs[0].text = single_runs[0].text.replace(old, new, 1)
        return {"shape_id": sid, "mode": "single_run", "replacements": 1, "before": old, "after": new}

    # 2. Fallback: cross-run paragraph match (handles PowerPoint splitting text across adjacent <a:r> runs!)
    matched_paras = []
    for p in target.text_frame.paragraphs:
        full_p = "".join(r.text for r in p.runs)
        if old in full_p:
            matched_paras.append((p, full_p))
    require(bool(matched_paras), f"shape_id={sid}: text '{old}' not found in shape")
    if not replace_all:
        total_occ = sum(fp.count(old) for _, fp in matched_paras)
        require(total_occ == 1, f"shape_id={sid}: '{old}' occurs {total_occ} times across paragraphs; set replace_all=true")

    replaced = 0
    for p, full_p in matched_paras:
        runs = list(p.runs)
        while old in "".join(r.text for r in runs):
            cur_full = "".join(r.text for r in runs)
            start = cur_full.index(old)
            end = start + len(old)
            pos = 0
            inserted = False
            for r in runs:
                rlen = len(r.text)
                r_end = pos + rlen
                if r_end > start and pos < end:
                    pre = r.text[: max(0, start - pos)]
                    post = r.text[max(0, end - pos) :] if r_end > end else ""
                    if not inserted:
                        r.text = pre + new + post
                        inserted = True
                    else:
                        r.text = post
                pos = r_end
            replaced += 1
            if not replace_all:
                break
    return {"shape_id": sid, "mode": "cross_run_paragraph", "replacements": replaced, "before": old, "after": new}


def _coerce_num_list(vals: Any) -> List[Any]:
    if not isinstance(vals, (list, tuple)):
        return []
    out: List[Any] = []
    for v in vals:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(v)
        elif isinstance(v, str):
            s = v.strip().replace(",", "")
            try:
                out.append(float(s))
            except ValueError:
                out.append(v)
        else:
            out.append(v)
    return out


_SEMANTIC_ZONES = {
    "full": (0.045, 0.19, 0.91, 0.72),
    "left": (0.045, 0.19, 0.44, 0.72),
    "right": (0.515, 0.19, 0.44, 0.72),
    "top": (0.045, 0.19, 0.91, 0.34),
    "bottom": (0.045, 0.56, 0.91, 0.35),
    "left_top": (0.045, 0.19, 0.44, 0.34),
    "left_bottom": (0.045, 0.56, 0.44, 0.35),
    "top_right": (0.515, 0.19, 0.44, 0.34),
    "right_top": (0.515, 0.19, 0.44, 0.34),
    "bottom_right": (0.515, 0.56, 0.44, 0.35),
    "right_bottom": (0.515, 0.56, 0.44, 0.35),
    "wide_left": (0.045, 0.19, 0.56, 0.72),
    "narrow_right": (0.625, 0.19, 0.33, 0.72),
    "narrow_right_top": (0.625, 0.19, 0.33, 0.34),
    "narrow_right_bottom": (0.625, 0.56, 0.33, 0.35),
}


def resolve_box(slide: Any, element: Dict[str, Any], prs: Presentation) -> Tuple[int, int, int, int]:
    sw = prs.slide_width / 914400.0
    sh_h = prs.slide_height / 914400.0
    has_ph = "placeholder" in element
    has_box = "box_inches" in element
    has_zone = "zone" in element
    if has_zone and not has_ph and not has_box:
        z_key = str(element["zone"]).strip().lower()
        require(z_key in _SEMANTIC_ZONES, f"{element['id']}: unknown zone '{element['zone']}'; valid: {sorted(_SEMANTIC_ZONES)}")
        fx, fy, fw, fh = _SEMANTIC_ZONES[z_key]
        box = [round(fx * sw, 3), round(fy * sh_h, 3), round(fw * sw, 3), round(fh * sh_h, 3)]
    else:
        require(has_ph != has_box, f"{element['id']}: provide 'placeholder', 'box_inches', or 'zone'")
        if has_ph:
            sh = find_placeholder(slide, element["placeholder"])
            require(not sh.has_text_frame or not sh.text.strip(), f"{element['id']}: placeholder {element['placeholder']} already contains text")
            box = geometry(sh)
        else:
            box = element["box_inches"]
    require(isinstance(box, (list, tuple)) and len(box) == 4 and finite_nums(list(box)), f"{element['id']}: box_inches must be [l, t, w, h]")
    x, y, w, h = [float(v) for v in box]
    require(x >= -0.01 and y >= -0.01 and w > 0.05 and h > 0.05 and x + w <= sw + 0.02 and y + h <= sh_h + 0.02, f"{element['id']}: box {box} outside slide canvas ({sw:.2f}x{sh_h:.2f} in)")
    return (Inches(max(0.0, x)), Inches(max(0.0, y)), Inches(w), Inches(h))


def add_native_chart(slide: Any, bounds: Tuple[int, int, int, int], item: Dict[str, Any], sources: Dict[str, Dict[str, Any]], fallback_ev: Optional[List[str]] = None, warnings: Optional[List[str]] = None):
    ctype_key = str(item.get("chart_type", "column")).lower()
    chart_types = {
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "stacked_column": XL_CHART_TYPE.COLUMN_STACKED,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "stacked_bar": XL_CHART_TYPE.BAR_STACKED,
        "line": XL_CHART_TYPE.LINE_MARKERS,
        "scatter": XL_CHART_TYPE.XY_SCATTER,
    }
    xl_type = chart_types.get(ctype_key)
    require(xl_type is not None, f"{item['id']}: unsupported chart_type '{ctype_key}'")
    require(bool(item.get("series")), f"{item['id']}: chart requires non-empty series")
    units = str(item.get("units", "") or "").strip()
    if not units and warnings is not None:
        warnings.append(f"{item['id']}: chart omitted 'units' for value axis; consider adding explicit units.")
    fmt_code = str(item.get("number_format", "General")).strip() or "General"

    if ctype_key == "scatter":
        data = XyChartData(number_format=fmt_code)
        for s in item["series"]:
            if s.get("evidence") or s.get("uncertainty") or not fallback_ev:
                resolve_refs(s, sources, f"{item['id']}/{s['label']}")
            xs = _coerce_num_list(s.get("x_values") if s.get("x_values") is not None else (s.get("x") if s.get("x") is not None else (item.get("x_values") or [])))
            ys = _coerce_num_list(s.get("values") if s.get("values") is not None else (s.get("y_values") if s.get("y_values") is not None else (s.get("y") or [])))
            require(len(xs) == len(ys) and len(xs) > 0 and finite_nums(xs) and finite_nums(ys), f"{item['id']}/{s['label']}: invalid scatter x_values/values")
            ser = data.add_series(str(s["label"]))
            for xv, yv in zip(xs, ys):
                ser.add_data_point(xv, yv)
    else:
        cats = item.get("categories") or []
        require(bool(cats) and len(set(map(str, cats))) == len(cats), f"{item['id']}: categories must be non-empty and unique")
        data = CategoryChartData(number_format=fmt_code)
        data.categories = [str(c) for c in cats]
        for s in item["series"]:
            if s.get("evidence") or s.get("uncertainty") or not fallback_ev:
                resolve_refs(s, sources, f"{item['id']}/{s['label']}")
            vals = _coerce_num_list(s.get("values") or [])
            s["values"] = vals
            require(len(vals) == len(cats) and finite_nums(vals), f"{item['id']}/{s['label']}: values must match categories length with finite numbers")
            data.add_series(str(s["label"]), vals)

    frame = slide.shapes.add_chart(xl_type, *bounds, data)
    ch = frame.chart
    ch.font.size = Pt(11)
    ch.has_legend = len(item["series"]) > 1
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(10.5)

    # Colorblind-safe Okabe-Ito series styling
    for idx_s, ser in enumerate(ch.series):
        hex_c = (item["series"][idx_s].get("color_hex") or item["series"][idx_s].get("color") or OKABE_ITO_HEX[idx_s % len(OKABE_ITO_HEX)]).lstrip("#")
        rgb = parse_rgb(hex_c)
        if ctype_key in ("line", "scatter"):
            ser.format.line.color.rgb = rgb
            ser.format.line.width = Pt(2.0)
        else:
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = rgb

    if units:
        ch.value_axis.has_title = True
        ch.value_axis.axis_title.text_frame.text = units
        ch.value_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(11)
        ch.value_axis.axis_title.text_frame.paragraphs[0].font.bold = True
    ch.value_axis.tick_labels.font.size = Pt(10)
    if ctype_key in ("column", "stacked_column", "bar", "stacked_bar"):
        all_v = [v for s in item["series"] for v in s["values"]]
        if all_v and all(v >= 0 for v in all_v):
            ch.value_axis.minimum_scale = 0
    if item.get("category_title"):
        ch.category_axis.has_title = True
        ch.category_axis.axis_title.text_frame.text = str(item["category_title"])
        ch.category_axis.axis_title.text_frame.paragraphs[0].font.size = Pt(11)
    ch.category_axis.tick_labels.font.size = Pt(10)

    if item.get("data_labels") and ctype_key != "scatter":
        plot = ch.plots[0]
        plot.has_data_labels = True
        plot.data_labels.show_value = True
        plot.data_labels.font.size = Pt(9.5)
        if "number_format" in item:
            plot.data_labels.number_format = fmt_code
            plot.data_labels.number_format_is_linked = False
        if ctype_key in ("column", "bar"):
            plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    return frame


def add_styled_table(slide: Any, bounds: Tuple[int, int, int, int], item: Dict[str, Any]):
    raw_rows = list(item.get("rows") or [])
    headers = item.get("headers")
    rows = ([list(headers)] + raw_rows) if (isinstance(headers, list) and headers) else raw_rows
    require(bool(rows) and bool(rows[0]) and all(len(r) == len(rows[0]) for r in rows), f"{item['id']}: table must be non-empty rectangular matrix")
    n_r, n_c = len(rows), len(rows[0])
    shape = slide.shapes.add_table(n_r, n_c, *bounds)
    tbl = shape.table
    header_rgb = parse_rgb(item.get("header_fill", "#1B365D"))
    zebra_rgb = parse_rgb("#F4F7FA")
    white_rgb = parse_rgb("#FFFFFF")
    text_rgb = parse_rgb("#0F172A")
    default_pt = float(item.get("font_pt", 12.5 if n_r <= 6 else 11.0))

    if item.get("col_widths_inches") and len(item["col_widths_inches"]) == n_c:
        for ci, cw in enumerate(item["col_widths_inches"]):
            tbl.columns[ci].width = Inches(float(cw))

    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.08)
            cell.margin_top = Inches(0.05)
            cell.margin_bottom = Inches(0.05)
            cell.fill.solid()
            cell.fill.fore_color.rgb = header_rgb if ri == 0 else (zebra_rgb if ri % 2 == 0 else white_rgb)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            sval = str(val)
            p.text = sval
            p.font.size = Pt(default_pt if ri > 0 else default_pt + 0.5)
            p.font.bold = (ri == 0)
            p.font.color.rgb = parse_rgb("#FFFFFF") if ri == 0 else text_rgb
            # Right-align numeric data cells
            if ri > 0 and re.fullmatch(r"[\s+\-±<>~]*\d[\d.,%\s±eE\-/]*", sval):
                p.alignment = PP_ALIGN.RIGHT
            else:
                p.alignment = PP_ALIGN.LEFT
    return shape


def add_element(
    slide: Any,
    item: Dict[str, Any],
    prs: Presentation,
    plan_path: Path,
    sources: Dict[str, Dict[str, Any]],
    warnings: List[str],
    slide_ev: Optional[List[str]] = None,
) -> Dict[str, Any]:
    key = item["id"]
    if item.get("evidence") or item.get("uncertainty") or not slide_ev:
        src_ids = resolve_refs(item, sources, key)
    else:
        src_ids = list(slide_ev)
    bounds = resolve_box(slide, item, prs)
    meta: Dict[str, Any] = {"id": key, "kind": item["kind"], "evidence": src_ids}

    if item["kind"] == "image":
        raw_p = Path(item["file"])
        img_path = raw_p if raw_p.is_absolute() else (plan_path.parent / raw_p).resolve()
        if not img_path.exists():
            warnings.append(f"{key}: image file not found, element skipped: {img_path}")
            return {"id": key, "kind": "image", "evidence": src_ids, "skipped": True, "reason": f"image file not found: {img_path}"}
        with Image.open(img_path) as pic:
            iw, ih = pic.size
        x, y, w, h = bounds
        cap = str(item.get("caption", "") or "").strip()
        show_cap = bool(cap) and bool(item.get("show_caption", True))
        cap_h = Inches(0.38) if show_cap and h > Inches(1.4) else 0
        img_h_avail = h - cap_h
        scale = min(w / max(1, iw), img_h_avail / max(1, ih))
        pw, ph = int(iw * scale), int(ih * scale)
        shape = slide.shapes.add_picture(str(img_path), x + (w - pw) // 2, y + (img_h_avail - ph) // 2, width=pw, height=ph)
        if show_cap and cap_h:
            cb = slide.shapes.add_textbox(x, y + img_h_avail + Inches(0.03), w, cap_h - Inches(0.03))
            cb.name = f"{key}_caption"
            ctf = cb.text_frame
            ctf.word_wrap = True
            cp = ctf.paragraphs[0]
            cp.text = cap
            cp.font.size = Pt(9.5)
            cp.font.italic = True
            cp.font.color.rgb = parse_rgb("#475569")
            cp.alignment = PP_ALIGN.CENTER
        if not str(item.get("selection_reason", "") or "").strip():
            warnings.append(f"{key}: image selection_reason missing; caption/page/body-mention review is not recorded.")
        meta.update(
            {
                "file": str(img_path),
                "sha256": digest(img_path),
                "image_px": [iw, ih],
                "figure": item.get("figure"),
                "caption": cap or None,
                "evidence_kind": item.get("evidence_kind"),
                "candidate_id": item.get("candidate_id"),
                "selection_reason": item.get("selection_reason"),
            }
        )
    elif item["kind"] == "chart":
        shape = add_native_chart(slide, bounds, item, sources, fallback_ev=src_ids, warnings=warnings)
        meta.update({k: item.get(k) for k in ("chart_type", "categories", "units", "number_format") if item.get(k) is not None})
        meta["series_count"] = len(item["series"])
    elif item["kind"] == "table":
        shape = add_styled_table(slide, bounds, item)
        meta["rows_count"] = len(item["rows"])
        meta["cols_count"] = len(item["rows"][0])
    elif item["kind"] == "text":
        shape = slide.shapes.add_textbox(*bounds)
        raw_lines = [ln for ln in str(item["text"]).split("\n") if ln.strip()] or [str(item["text"])]
        para_recs = [
            {"text": ln, "font_pt": item.get("font_pt", 15), "bold": item.get("bold"), "color_hex": item.get("color_hex")}
            for ln in raw_lines
        ]
        write_rich_paragraphs(shape, para_recs, warnings, key)
        meta["text"] = item["text"]
    elif item["kind"] == "callout":
        # Native editable publication callout card with crisp left accent bar
        x, y, w, h = bounds
        accent_hex = str(item.get("accent_hex", "#0072B2"))
        bg_hex = str(item.get("bg_hex", "#F1F5F9"))
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
        shape.adjustments[0] = 0.05
        shape.fill.solid()
        shape.fill.fore_color.rgb = parse_rgb(bg_hex)
        shape.line.color.rgb = parse_rgb("#CBD5E1")
        shape.line.width = Pt(0.75)
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, Inches(0.09), h)
        bar.name = f"{key}_accent"
        bar.fill.solid()
        bar.fill.fore_color.rgb = parse_rgb(accent_hex)
        bar.line.fill.background()
        tf = shape.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.20)
        tf.margin_right = Inches(0.14)
        tf.margin_top = Inches(0.10)
        tf.margin_bottom = Inches(0.10)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.clear()
        heading = str(item.get("title", "") or "").strip()
        body = str((item.get("text") if item.get("text") is not None else item.get("body")) or "").strip()
        p0 = tf.paragraphs[0]
        p0.alignment = PP_ALIGN.LEFT
        if heading:
            p0.text = heading
            p0.font.bold = True
            p0.font.size = Pt(float(item.get("title_font_pt", 14.5)))
            p0.font.color.rgb = parse_rgb(accent_hex)
            p0.space_after = Pt(4)
            if body:
                p1 = tf.add_paragraph()
                p1.alignment = PP_ALIGN.LEFT
                p1.text = body
                p1.font.size = Pt(float(item.get("font_pt", 13.5)))
                p1.font.color.rgb = parse_rgb("#1E293B")
        else:
            p0.text = body
            p0.font.size = Pt(float(item.get("font_pt", 14.0)))
            p0.font.color.rgb = parse_rgb("#1E293B")
        meta.update({"title": heading or None, "text": body})
    elif item["kind"] == "kpi":
        # Native editable key-metric highlight tile (value + label + optional subtitle)
        x, y, w, h = bounds
        accent_hex = str(item.get("accent_hex", "#0072B2"))
        bg_hex = str(item.get("bg_hex", "#F8FAFC"))
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
        shape.adjustments[0] = 0.08
        shape.fill.solid()
        shape.fill.fore_color.rgb = parse_rgb(bg_hex)
        shape.line.color.rgb = parse_rgb(accent_hex)
        shape.line.width = Pt(1.25)
        tf = shape.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.14)
        tf.margin_right = Inches(0.14)
        tf.margin_top = Inches(0.10)
        tf.margin_bottom = Inches(0.08)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.clear()
        val_txt = str(item.get("value", "")).strip()
        lbl_txt = str((item.get("label") if item.get("label") is not None else item.get("title")) or "").strip()
        sub_txt = str((item.get("subtitle") if item.get("subtitle") is not None else item.get("note")) or "").strip()
        p0 = tf.paragraphs[0]
        p0.alignment = PP_ALIGN.CENTER
        p0.text = val_txt
        p0.font.bold = True
        p0.font.size = Pt(float(item.get("value_font_pt", 24.0)))
        p0.font.color.rgb = parse_rgb(accent_hex)
        p0.space_after = Pt(2)
        if lbl_txt:
            p1 = tf.add_paragraph()
            p1.alignment = PP_ALIGN.CENTER
            p1.text = lbl_txt
            p1.font.bold = True
            p1.font.size = Pt(float(item.get("font_pt", 12.5)))
            p1.font.color.rgb = parse_rgb("#1E293B")
        if sub_txt:
            p2 = tf.add_paragraph()
            p2.alignment = PP_ALIGN.CENTER
            p2.text = sub_txt
            p2.font.size = Pt(10.5)
            p2.font.color.rgb = parse_rgb("#475569")
        meta.update({"value": val_txt, "label": lbl_txt, "subtitle": sub_txt or None})
    else:
        raise ValueError(f"{key}: unsupported element kind '{item['kind']}'")

    shape.name = key
    return {**meta, "shape_id": shape.shape_id, "box_inches": geometry(shape)}


def has_occupied_bottom_footer(slide: Any, prs: Presentation) -> bool:
    sh_in = prs.slide_height / 914400.0
    for sh in slide.shapes:
        if sh.has_text_frame and sh.text.strip() and sh.top is not None:
            if (sh.top / 914400.0) >= sh_in - 0.85:
                return True
    return False


def add_citation_footer(slide: Any, prs: Presentation, sources: Dict[str, Dict[str, Any]], used_ids: List[str]) -> Optional[str]:
    if not used_ids or has_occupied_bottom_footer(slide, prs):
        return None
    parts = []
    for sid in used_ids[:3]:
        s = sources[sid]
        ek = f" [{s['evidence_kind']}]" if s.get("evidence_kind") else ""
        parts.append(f"{Path(s['file']).name} ({s['locator']}){ek}")
    if len(used_ids) > 3:
        parts.append(f"+{len(used_ids) - 3} more")
    line = "Source: " + "; ".join(parts)
    sw = prs.slide_width
    sh = prs.slide_height
    tb = slide.shapes.add_textbox(Inches(0.45), sh - Inches(0.42), sw - Inches(0.9), Inches(0.30))
    tb.name = "evidence_citation_footer"
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = line
    p.font.size = Pt(9.0)
    p.font.color.rgb = parse_rgb("#64748B")
    return line


def count_speech_units(text: str) -> Tuple[int, str]:
    zh_chars = len(CJK_RE.findall(text))
    en_words = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", text))
    if zh_chars > en_words:
        return zh_chars + en_words, "zh"
    return en_words + zh_chars, "en"


def check_notes_redundancy(slide_text: str, notes_guide: str) -> float:
    tok_re = re.compile(r"[A-Za-z0-9]{3,}|[\u4e00-\u9fff]{2,}")
    s_toks = set(t.lower() for t in tok_re.findall(slide_text))
    n_toks = set(t.lower() for t in tok_re.findall(notes_guide))
    if not s_toks or not n_toks:
        return 0.0
    # Fraction of slide content tokens repeated verbatim inside notes when notes add very little new info
    overlap_on_notes = len(s_toks & n_toks) / max(1, len(n_toks))
    overlap_on_slide = len(s_toks & n_toks) / max(1, len(s_toks))
    return round(min(overlap_on_notes, overlap_on_slide), 3)


def write_speaker_notes(
    slide: Any,
    item: Dict[str, Any],
    sources: Dict[str, Dict[str, Any]],
    used_ids: List[str],
) -> Tuple[Dict[str, Any], str]:
    raw_notes = item["notes"]
    notes = {"guide": raw_notes} if isinstance(raw_notes, str) else dict(raw_notes)
    require(isinstance(notes.get("guide"), str) and bool(notes["guide"].strip()), f"{item['id']}: notes.guide must be non-empty")

    sections: List[str] = [notes["guide"].strip()]
    for label_k, heading in (
        ("figure_reading", "Figure Reading"),
        ("transition", "Transition"),
        ("caveats", "Conditions & Caveats"),
        ("questions", "Anticipated Q&A"),
    ):
        raw_v = notes.get(label_k)
        if isinstance(raw_v, list):
            val = "; ".join(str(x).strip() for x in raw_v if str(x).strip())
        else:
            val = str(raw_v or "").strip()
        if val:
            sections.append(f"{heading}: {val}")
    qa_pairs = notes.get("qa_pairs") or notes.get("qa") or []
    if qa_pairs:
        require(isinstance(qa_pairs, list), f"{item['id']}: notes.qa_pairs must be a list")
        qa_lines = []
        for q_idx, pair in enumerate(qa_pairs, 1):
            require(isinstance(pair, dict), f"{item['id']}: notes.qa_pairs[{q_idx}] must be an object")
            question = str(pair.get("question", "")).strip()
            answer = str(pair.get("answer", "")).strip()
            require(bool(question) and bool(answer), f"{item['id']}: each Q&A pair requires question and answer")
            refs = pair.get("evidence", [])
            require(isinstance(refs, list) and all(ref in sources for ref in refs), f"{item['id']}: Q&A has unknown evidence IDs")
            ref_label = f" [Evidence: {', '.join(refs)}]" if refs else " [Evidence: not specified]"
            qa_lines.append(f"Q{q_idx}: {question}\nA{q_idx}: {answer}{ref_label}")
        sections.append("Likely Q&A:\n" + "\n\n".join(qa_lines))
    if used_ids:
        ev_lines = [f"- [{sid}] {sources[sid]['file']} | {sources[sid]['locator']}" for sid in used_ids]
        sections.append("Evidence:\n" + "\n".join(ev_lines))
    full_notes = "\n\n".join(sections)

    ns = slide.notes_slide
    frame = ns.notes_text_frame
    require(frame is not None, "Slide template has no native notes text placeholder")
    frame.text = full_notes
    return notes, full_notes


def _normalize_plan_aliases(plan: Dict[str, Any]) -> Dict[str, Any]:
    if "starting_deck" not in plan:
        for alias in ("source_deck", "input_deck"):
            if plan.get(alias):
                plan["starting_deck"] = plan.pop(alias)
                break
    for sl in plan.get("slides") or []:
        # Common authoring aliases. Preserve canonical fields when both are supplied.
        if "notes" not in sl:
            if "speaker_notes" in sl:
                sl["notes"] = sl.pop("speaker_notes")
            elif "note" in sl:
                note = sl.pop("note")
                sl["notes"] = note if isinstance(note, dict) else {"guide": str(note)}
        if "bullets" not in sl and "body" in sl:
            body = sl.pop("body")
            if isinstance(body, dict):
                body = body.get("bullets", body.get("paragraphs", body.get("text", body.get("content", []))))
            if isinstance(body, str):
                body = [line for line in body.splitlines() if line.strip()]
            sl["bullets"] = body if isinstance(body, list) else [str(body)]
        if "bullets" not in sl and "content" in sl:
            content = sl.pop("content")
            if isinstance(content, str):
                content = [line for line in content.splitlines() if line.strip()]
            sl["bullets"] = content if isinstance(content, list) else [str(content)]
        if not sl.get("evidence") and not sl.get("uncertainty"):
            inferred = []
            for el in sl.get("elements") or []:
                for eid in (el.get("evidence") or []):
                    if eid not in inferred:
                        inferred.append(eid)
            if inferred:
                sl["evidence"] = inferred
        phs = sl.get("placeholders")
        if isinstance(phs, dict):
            role_idx = {"title": 0, "subtitle": 1, "body": 1, "content": 1}
            norm_phs = []
            for k, v in phs.items():
                idx_val = role_idx.get(str(k).lower())
                if idx_val is None:
                    try:
                        idx_val = int(k)
                    except ValueError:
                        continue
                if (idx_val == 0 and sl.get("title")) or (idx_val == 1 and sl.get("subtitle")):
                    continue
                norm_phs.append({"idx": idx_val, "text": "\n".join(str(x) for x in v) if isinstance(v, list) else str(v)})
            sl["placeholders"] = norm_phs
        for el_idx, el in enumerate(sl.get("elements") or [], 1):
            if not el.get("id"):
                el["id"] = f"{sl.get('id', 'slide')}_el{el_idx}"
            if "zone" not in el and el.get("region") is not None:
                el["zone"] = el.pop("region")
            if "box_inches" not in el:
                for k in ("box", "bbox", "rect"):
                    if el.get(k) is not None:
                        el["box_inches"] = el.pop(k)
                        break
            if "file" not in el:
                for k in ("path", "image"):
                    if el.get(k) is not None:
                        el["file"] = el.pop(k)
                        break
            if "text" not in el:
                for k in ("body", "content"):
                    if el.get(k) is not None:
                        el["text"] = el.pop(k)
                        break
            if "bullets" in el and "text" not in el:
                el["text"] = el.pop("bullets")
            elif "items" in el and "text" not in el:
                el["text"] = el.pop("items")
            elif "points" in el and "text" not in el:
                el["text"] = el.pop("points")
            if isinstance(el.get("text"), list):
                el["text"] = "\n".join(str(x) for x in el["text"])
            if "chart_type" not in el and "type" in el:
                el["chart_type"] = el.pop("type")
            chart_aliases = {
                "horizontal_bar": "bar", "bar_horizontal": "bar", "hbar": "bar",
                "vertical_bar": "column", "column_chart": "column",
                "stacked": "stacked_column", "stacked_bar_horizontal": "stacked_bar",
            }
            if str(el.get("chart_type", "")).lower() in chart_aliases:
                el["chart_type"] = chart_aliases[str(el["chart_type"]).lower()]
            for ser in el.get("series") or []:
                if isinstance(ser, dict) and "label" not in ser and "name" in ser:
                    ser["label"] = ser.pop("name")
            if "headers" in el and el["headers"]:
                hdr = el.pop("headers")
                rows = list(el.get("rows") or [])
                if not rows or rows[0] != hdr:
                    el["rows"] = [hdr] + rows
    return plan


def _check_audience_density(plan: Dict[str, Any], warnings: List[str]) -> None:
    prof_path = SCRIPT_DIR.parent / "references" / "audience_profiles.json"
    if not prof_path.is_file():
        return
    try:
        profs = json.loads(prof_path.read_text(encoding="utf-8")).get("duration_profiles", {})
    except Exception:
        return
    max_s = plan.get("max_seconds")
    if max_s is None:
        return
    ms = float(max_s)
    key = "lightning_5min" if ms <= 360 else ("conference_10min" if ms <= 720 else ("seminar_15min" if ms <= 1080 else "defense_25min"))
    dp = profs.get(key, {})
    max_b = dp.get("max_bullets_per_slide")
    if not max_b:
        return
    for idx, sl in enumerate(plan.get("slides") or [], 1):
        for el in sl.get("elements") or []:
            if el.get("kind") == "text":
                txt = el.get("text", "")
                lines = [ln for ln in (txt if isinstance(txt, list) else str(txt).splitlines()) if str(ln).strip()]
                if len(lines) > max_b:
                    warnings.append(f"Slide {idx}: {len(lines)} text lines/bullets exceeds {key} profile limit ({max_b}); consider tightening for {int(ms)}s talk.")


def compose(plan: Dict[str, Any], plan_path: Path, out_pptx: Path) -> Tuple[Dict[str, Any], str]:
    plan = _normalize_plan_aliases(plan)
    mode = str(plan.get("mode", "new")).lower()
    require(mode in ("new", "edit"), "plan.mode must be 'new' or 'edit'")

    template_path = (plan_path.parent / plan["template"]).resolve() if plan.get("template") else None
    if mode == "edit":
        require(bool(plan.get("starting_deck")), "edit mode requires 'starting_deck'")
        base_path = (plan_path.parent / plan["starting_deck"]).resolve()
        require(base_path.suffix.lower() == ".pptx", "starting_deck must be a .pptx file")
    else:
        base_path = template_path

    if base_path is not None:
        require(base_path.exists(), f"Input deck/template not found: {base_path}")
        require(base_path != out_pptx.resolve(), "Output PPTX path must not overwrite the template/starting deck")

    template_hashes = canonical_parts(base_path, TEMPLATE_PART_RE) if base_path else {}
    orig_slide_hashes = canonical_parts(base_path, SLIDE_PART_RE) if (mode == "edit" and base_path) else {}

    if base_path is not None:
        prs = load_pptx_or_potx(base_path)
    else:
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        scale_x = 13.333 / 10.0
        for li, ly in enumerate(prs.slide_masters[0].slide_layouts):
            for ph in ly.placeholders:
                old_l, old_t, old_w, old_h = ph.left, ph.top, ph.width, ph.height
                if old_l is not None and old_w is not None and old_t is not None and old_h is not None:
                    ph.left = int(round(old_l * scale_x))
                    ph.width = int(round(old_w * scale_x))
                    if li > 0 and ph.placeholder_format.idx == 1 and old_t < Inches(1.48):
                        delta = Inches(1.48) - old_t
                        ph.top = Inches(1.48)
                        ph.height = max(Inches(4.2), old_h - delta)
                    else:
                        ph.top = old_t
                        ph.height = old_h
                elif li == 0 and ph.placeholder_format.idx == 0:
                    ph.left, ph.top, ph.width, ph.height = Inches(0.8), Inches(1.8), Inches(11.73), Inches(1.8)
                elif li == 0 and ph.placeholder_format.idx == 1:
                    ph.left, ph.top, ph.width, ph.height = Inches(1.2), Inches(3.9), Inches(10.93), Inches(1.4)
                elif ph.placeholder_format.idx == 0:
                    ph.left, ph.top, ph.width, ph.height = Inches(0.6), Inches(0.35), Inches(12.13), Inches(1.05)
                elif ph.placeholder_format.idx == 1:
                    ph.left, ph.top, ph.width, ph.height = Inches(0.6), Inches(1.60), Inches(12.13), Inches(5.15)

    kept_orig_map: Dict[int, Any] = {}
    removed_slides: List[int] = []
    if mode == "new":
        discard_all_slides(prs)
    else:
        orig_count = len(prs.slides)
        if plan.get("keep_slides"):
            keep_list = list(plan["keep_slides"])
            removed_slides = [i for i in range(1, orig_count + 1) if i not in set(keep_list)]
            kept_orig_map = filter_and_reorder_slides(prs, keep_list)
        elif plan.get("delete_slides"):
            del_set = set(plan["delete_slides"])
            keep_list = [i for i in range(1, orig_count + 1) if i not in del_set]
            removed_slides = sorted(del_set)
            kept_orig_map = filter_and_reorder_slides(prs, keep_list)
        else:
            kept_orig_map = {i + 1: prs.slides[i] for i in range(orig_count)}

    sources = index_items(plan.get("sources") or [], "sources")
    require(bool(sources), "At least one source entry is required in plan.sources")
    for sid, src in sources.items():
        require(bool(str(src.get("file", "")).strip()) and bool(str(src.get("locator", "")).strip()), f"source[{sid}] requires non-empty file and locator")

    slide_specs = index_items(plan.get("slides") or [], "slides")
    require(bool(slide_specs), "plan.slides must be non-empty")

    show_cit_default = bool(plan.get("show_citation_footer", True))
    warnings: List[str] = []
    slide_records: List[Dict[str, Any]] = []
    modified_orig_nums: set = set()
    used_source_ids: set = set()
    total_seconds = 0.0
    timed_count = 0

    for item in slide_specs.values():
        key = item["id"]
        orig_num = item.get("slide")
        creating = orig_num is None
        if creating:
            layout = resolve_layout(prs, item.get("layout"))
            slide = prs.slides.add_slide(layout)
        else:
            require(mode == "edit" and isinstance(orig_num, int) and orig_num in kept_orig_map, f"{key}: original slide {orig_num} not available in kept starting slides")
            require(orig_num not in modified_orig_nums, f"{key}: duplicate directive targeting slide {orig_num}")
            slide = kept_orig_map[orig_num]
            modified_orig_nums.add(orig_num)

        used_ids = list(resolve_refs(item, sources, key))
        visible_text_parts: List[str] = []
        filled_phs: set = set()

        # Title
        title_txt = item.get("title")
        if title_txt:
            require(creating or bool(item.get("replace_title", False)), f"{key}: in edit mode use 'edits' or set replace_title=true to rewrite title")
            t_shape = find_placeholder(slide, item["title_placeholder"]) if "title_placeholder" in item else slide.shapes.title
            require(t_shape is not None, f"{key}: layout '{slide.slide_layout.name}' has no title placeholder")
            _eff_tlen = sum(1.85 if ord(c) > 0x2E80 else 1.0 for c in title_txt)
            if item.get("title_font_pt") is not None:
                _t_pt = item.get("title_font_pt")
            elif item.get("role") == "title":
                _t_pt = 36 if _eff_tlen <= 36 else (30 if _eff_tlen <= 56 else 26)
            else:
                _t_pt = 26 if _eff_tlen <= 36 else (23 if _eff_tlen <= 56 else 20)
            written_t = write_rich_paragraphs(
                t_shape,
                [{"text": title_txt, "font_pt": _t_pt}],
                warnings,
                f"{key}/title",
                fallback_pt=26.0,
                is_title=True,
            )
            visible_text_parts.append(written_t)
            filled_phs.add(t_shape.placeholder_format.idx)

        # Convenience aliases: top-level subtitle & bullets[] (when placeholder not explicitly authored)
        authored_phs = []
        ph_fields = list(item.get("placeholders") or [])
        explicit_idxs = {f["idx"] for f in ph_fields}

        sub_txt = str(item.get("subtitle") or "").strip()
        if sub_txt and 1 not in explicit_idxs and 1 not in filled_phs:
            try:
                sub_sh = find_placeholder(slide, 1)
                written_sub = write_rich_paragraphs(sub_sh, [{"text": sub_txt, "font_pt": item.get("subtitle_font_pt", 18.0)}], warnings, f"{key}/subtitle", fallback_pt=18.0)
                visible_text_parts.append(written_sub)
                filled_phs.add(1)
                authored_phs.append({"idx": 1, "shape_id": sub_sh.shape_id, "paragraphs_count": 1})
            except ValueError:
                pass

        raw_bullets = item.get("bullets") or []
        if raw_bullets:
            b_idx = int(item.get("body_placeholder", 1))
            if b_idx not in explicit_idxs and b_idx not in filled_phs:
                b_recs: List[Dict[str, Any]] = []
                for b in raw_bullets:
                    if isinstance(b, dict):
                        if b.get("evidence") or b.get("uncertainty"):
                            used_ids.extend(resolve_refs(b, sources, f"{key}/bullet"))
                        elif b.get("source_ref"):
                            sref = b["source_ref"]
                            srefs = [sref] if isinstance(sref, str) else list(sref)
                            for sr in srefs:
                                require_classified_source(sr, sources, f"{key}/bullet")
                                if sr not in used_ids:
                                    used_ids.append(sr)
                        lead = str(b.get("lead", "") or "").strip()
                        txt = str(b.get("text", "") or "").strip()
                        if lead and not lead.startswith("**"):
                            combined_b = f"**{lead}** {txt}".strip() if not lead.endswith(("：", ":")) else f"**{lead}**{txt}".strip()
                        else:
                            combined_b = f"{lead} {txt}".strip() if lead else txt
                        _def_bpt = 18.0 if len(raw_bullets) <= 4 else (16.0 if len(raw_bullets) == 5 else 14.5)
                        rec_b = {"text": combined_b, "level": int(b.get("level", 0)), "font_pt": float(b["font_pt"]) if b.get("font_pt") is not None else _def_bpt}
                        b_recs.append(rec_b)
                    else:
                        _def_bpt = 18.0 if len(raw_bullets) <= 4 else (16.0 if len(raw_bullets) == 5 else 14.5)
                        b_recs.append({"text": str(b), "font_pt": _def_bpt})
                try:
                    b_sh = find_placeholder(slide, b_idx)
                    written_b = write_rich_paragraphs(b_sh, b_recs, warnings, f"{key}/bullets", fallback_pt=17.0)
                    visible_text_parts.append(written_b)
                    filled_phs.add(b_idx)
                    authored_phs.append({"idx": b_idx, "shape_id": b_sh.shape_id, "paragraphs_count": len(b_recs)})
                except ValueError:
                    b_sh = slide.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(12.1), Inches(5.0))
                    written_b = write_rich_paragraphs(b_sh, b_recs, warnings, f"{key}/bullets", fallback_pt=17.0)
                    visible_text_parts.append(written_b)

        # Placeholders
        for field in item.get("placeholders") or []:
            pidx = field["idx"]
            require(pidx not in filled_phs, f"{key}: duplicate placeholder idx={pidx}")
            require(creating or bool(field.get("replace_existing", False)), f"{key}: set replace_existing=true to overwrite placeholder {pidx} in edit mode")
            sh = find_placeholder(slide, pidx)
            for para in field.get("paragraphs") or []:
                if para.get("evidence") or para.get("uncertainty") or not used_ids:
                    used_ids.extend(resolve_refs(para, sources, f"{key}/ph{pidx}"))
            written = write_rich_paragraphs(sh, field.get("paragraphs") or [], warnings, f"{key}/ph{pidx}", fallback_pt=17.0)
            visible_text_parts.append(written)
            filled_phs.add(pidx)
            authored_phs.append({"idx": pidx, "shape_id": sh.shape_id, "paragraphs_count": len(field.get("paragraphs") or [])})

        # Targeted edits (edit mode)
        edits_applied = []
        for ed in item.get("edits") or []:
            if ed.get("evidence") or ed.get("uncertainty") or not used_ids:
                used_ids.extend(resolve_refs(ed, sources, f"{key}/edit"))
            res_ed = apply_targeted_edit(slide, ed)
            res_ed["evidence"] = ed.get("evidence", [])
            edits_applied.append(res_ed)

        # Native elements (chart, table, image, text)
        elements_meta = []
        for elem in index_items(item.get("elements") or [], f"{key}/elements").values():
            if "placeholder" in elem:
                pidx = elem["placeholder"]
                require(pidx not in filled_phs, f"{key}: duplicate placeholder idx={pidx}")
                filled_phs.add(pidx)
            placed = add_element(slide, elem, prs, plan_path, sources, warnings, slide_ev=used_ids)
            if elem["kind"] == "chart":
                for ser in elem.get("series") or []:
                    if ser.get("evidence") or ser.get("uncertainty"):
                        used_ids.extend(resolve_refs(ser, sources, f"{key}/series"))
            used_ids.extend(placed["evidence"])
            if elem["kind"] == "text":
                visible_text_parts.append(str(elem.get("text", "")))
            elif elem["kind"] == "callout":
                c_body = elem.get("text") if elem.get("text") is not None else elem.get("body")
                visible_text_parts.append(f"{elem.get('title', '')} {c_body or ''}".strip())
            elif elem["kind"] == "kpi":
                k_lbl = elem.get("label") if elem.get("label") is not None else elem.get("title")
                k_note = elem.get("subtitle") if elem.get("subtitle") is not None else elem.get("note")
                visible_text_parts.append(f"{elem.get('value', '')} {k_lbl or ''} {k_note or ''}".strip())
            elif elem["kind"] == "table":
                t_hdrs = " ".join(str(x) for x in (elem.get("headers") or []))
                t_rows = " ".join(str(c) for r in (elem.get("rows") or []) for c in r)
                visible_text_parts.append(f"{t_hdrs} {t_rows}".strip())
            elements_meta.append(placed)

        used_ids = list(dict.fromkeys(used_ids))

        # Advisory cross-reference audit: verify Fig. N / Table N mentions against cited source locators
        cited_loc_blob = " ".join(str(sources[sid].get("locator", "")) for sid in used_ids).lower()
        slide_ref_blob = " ".join(visible_text_parts)
        unmatched_fig_refs: List[str] = []
        for kind_tok, num_tok in FIG_TAB_REF_RE.findall(slide_ref_blob):
            prefix = "table" if kind_tok.lower().startswith("table") else ("eq" if kind_tok.lower().startswith("eq") else "fig")
            base_num = re.match(r"\d+", num_tok).group(0)
            if not re.search(rf"\b{prefix}[a-z.]*\s*{base_num}\b", cited_loc_blob):
                ref_label = f"{kind_tok} {num_tok}"
                if ref_label not in unmatched_fig_refs:
                    unmatched_fig_refs.append(ref_label)
        if unmatched_fig_refs:
            warnings.append(
                f"{key}: visible slide cites {unmatched_fig_refs} not matched in slide's cited sources[].locator; verify figure/table numbering."
            )

        # Subtle source citation footer on new non-title slides when enabled
        cit_line = None
        if creating and show_cit_default and item.get("show_citation_footer", True) and item.get("role") != "title":
            cit_line = add_citation_footer(slide, prs, sources, used_ids)

        # Speaker notes + pacing + redundancy audit
        notes_meta = None
        pacing_info = None
        redundancy_ratio = None
        if "notes" in item and item["notes"] is not None:
            qa_pairs = item["notes"].get("qa_pairs", item["notes"].get("qa", [])) if isinstance(item["notes"], dict) else []
            for pair in qa_pairs or []:
                if isinstance(pair, dict):
                    for qref in pair.get("evidence", []) or []:
                        require_classified_source(qref, sources, f"{key}/Q&A")
                        if qref not in used_ids:
                            used_ids.append(qref)
            notes_meta, full_notes_txt = write_speaker_notes(slide, item, sources, used_ids)
            guide_only = notes_meta["guide"]
            units_cnt, lang = count_speech_units(guide_only + " " + str(notes_meta.get("figure_reading", "")) + " " + str(notes_meta.get("transition", "")))
            rate = 220.0 if lang == "zh" else 145.0
            est_sec = round(units_cnt / (rate / 60.0), 1)
            alloc_sec = item.get("seconds") if item.get("seconds") is not None else item.get("duration_seconds")
            pacing_info = {"speech_units": units_cnt, "lang": lang, "estimated_seconds": est_sec, "allocated_seconds": alloc_sec}
            if alloc_sec is not None and alloc_sec > 0:
                if est_sec > alloc_sec * 1.45:
                    warnings.append(f"{key}: speaker notes (~{est_sec}s) may run long for allocated {alloc_sec}s slot.")
            redundancy_ratio = check_notes_redundancy(" ".join(visible_text_parts), guide_only)
            if redundancy_ratio >= 0.78 and len(visible_text_parts) > 0:
                warnings.append(f"{key}: speaker notes strongly overlap visible slide text (ratio={redundancy_ratio}); enrich with explanation/transitions.")
        elif creating:
            warnings.append(f"{key}: new slide has no speaker notes; academic talks should include complementary presenter notes.")

        _item_sec = item.get("seconds") if item.get("seconds") is not None else item.get("duration_seconds")
        if _item_sec is not None:
            sec_v = float(_item_sec)
            require(finite_nums([sec_v]) and sec_v > 0, f"{key}: seconds must be positive")
            total_seconds += sec_v
            timed_count += 1

        # Determine final 1-based slide page number
        used_source_ids.update(used_ids)
        final_page = list(prs.slides).index(slide) + 1
        slide_records.append(
            {
                "page": final_page,
                "original_slide_number": orig_num,
                "id": key,
                "slide_id": slide.slide_id,
                "slide_part": str(slide.part.partname).lstrip("/"),
                "layout": slide.slide_layout.name,
                "role": item.get("role"),
                "claim": item.get("claim") or title_txt,
                "title": slide.shapes.title.text.strip() if (slide.shapes.title and slide.shapes.title.text) else title_txt,
                "seconds": _item_sec,
                "pacing": pacing_info,
                "notes_redundancy_ratio": redundancy_ratio,
                "evidence_ids": used_ids,
                "evidence_locators": [
                    {"id": sid, "file": sources[sid]["file"], "locator": sources[sid]["locator"], "evidence_kind": sources[sid].get("evidence_kind")}
                    for sid in used_ids
                ],
                "citation_footer": cit_line,
                "placeholders": authored_phs,
                "elements": elements_meta,
                "edits": edits_applied,
                "notes": notes_meta,
                "uncertainty": item.get("uncertainty"),
            }
        )

    for sid in sorted(used_source_ids):
        if not str(sources[sid].get("evidence_excerpt", "") or "").strip():
            warnings.append(f"Source {sid}: evidence_excerpt missing; claim-to-source semantic review is not recorded.")

    # Hard structural constraints from workorder
    final_count = len(prs.slides)
    if plan.get("slide_count") is not None:
        require(final_count == int(plan["slide_count"]), f"Final slide count {final_count} != required slide_count {plan['slide_count']}")
    if plan.get("max_slides") is not None:
        require(final_count <= int(plan["max_slides"]), f"Final slide count {final_count} exceeds max_slides {plan['max_slides']}")
    _max_sec = plan.get("max_seconds") if plan.get("max_seconds") is not None else plan.get("duration_seconds")
    if _max_sec is not None:
        require(total_seconds <= float(_max_sec) + 1e-6, f"Planned speaking time {total_seconds}s exceeds max_seconds {_max_sec}s")

    remove_orphan_slide_parts(prs)

    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))

    # Post-save integrity & master/theme/untouched-slide byte verification
    preserved_tpl = canonical_parts(out_pptx, TEMPLATE_PART_RE)
    tpl_preserved_ok = all(preserved_tpl.get(k) == v for k, v in template_hashes.items())
    if template_hashes and not tpl_preserved_ok:
        warnings.append("One or more master/layout/theme XML parts differed after save; inspect template fidelity.")

    untouched_verified: List[int] = []
    if mode == "edit" and orig_slide_hashes:
        after_slide_hashes = canonical_parts(out_pptx, SLIDE_PART_RE)
        for orig_i, sl_obj in kept_orig_map.items():
            pname = str(sl_obj.part.partname).lstrip("/")
            if orig_slide_hashes.get(pname) == after_slide_hashes.get(pname):
                # Byte equality is the evidence: a directive that only changed timing or
                # evidence metadata still leaves the original slide visually untouched.
                untouched_verified.append(orig_i)
            elif orig_i not in modified_orig_nums:
                warnings.append(f"Untargeted original slide {orig_i} ({pname}) XML differed after save.")

    # Round-trip reopen check
    reopened = Presentation(str(out_pptx))
    require(len(reopened.slides) == final_count, "PPTX round-trip reopen changed slide count")

    _check_audience_density(plan, warnings)
    slide_records.sort(key=lambda r: r["page"])
    report = {
        "generator": f"paper-to-ppt-forge/build_deck.py {VERSION}",
        "input_id": plan.get("input_id"),
        "mode": mode,
        "audience": plan.get("audience"),
        "template": str(template_path) if template_path else None,
        "starting_deck": str(base_path) if mode == "edit" else None,
        "input_sha256": digest(base_path) if base_path else None,
        "template_xml_parts_verified": len(template_hashes),
        "template_preserved_intact": tpl_preserved_ok,
        "removed_original_slides": removed_slides,
        "untouched_original_slides_verified": untouched_verified,
        "pptx": str(out_pptx),
        "pptx_sha256": digest(out_pptx),
        "slides_total": final_count,
        "slide_inches": [inches(prs.slide_width), inches(prs.slide_height)],
        "timing": {
            "timed_slides": timed_count,
            "planned_seconds": round(total_seconds, 1),
            "max_seconds": plan.get("max_seconds"),
            "within_budget": (total_seconds <= float(plan["max_seconds"])) if plan.get("max_seconds") is not None else True,
        },
        "sources": list(sources.values()),
        "slides": slide_records,
        "warnings": warnings,
    }

    # Build clean standalone speaker_notes.md
    md_notes = [
        f"# Speaker Notes & Pacing Script — `{plan.get('input_id', out_pptx.stem)}`",
        "",
        f"- **Audience**: {plan.get('audience') or 'General Academic'}",
        f"- **Slides**: {final_count} | **Planned Time**: {round(total_seconds)}s" + (f" / {plan['max_seconds']}s budget" if plan.get("max_seconds") else ""),
        "",
        "## Timing Schedule",
        "| Slide | Role | Title | Alloc (s) | Est. (s) | Evidence |",
        "| :---: | :--- | :--- | :---: | :---: | :--- |",
    ]
    for sr in slide_records:
        est = sr["pacing"]["estimated_seconds"] if sr.get("pacing") else "-"
        ev = ", ".join(sr["evidence_ids"]) or "-"
        md_notes.append(f"| {sr['page']} | {sr.get('role') or '-'} | {(sr.get('title') or '')[:48]} | {sr.get('seconds') or '-'} | {est} | {ev} |")
    md_notes.append("")
    for sr in slide_records:
        md_notes.append(f"## Slide {sr['page']}: {sr.get('title') or sr['id']}")
        if sr.get("claim"):
            md_notes.append(f"- **Core Claim**: {sr['claim']}")
        nm = sr.get("notes") or {}
        if nm.get("guide"):
            md_notes.append(f"- **Delivery Guide**: {nm['guide']}")
        if nm.get("figure_reading"):
            md_notes.append(f"- **Figure Reading**: {nm['figure_reading']}")
        if nm.get("transition"):
            md_notes.append(f"- **Transition**: {nm['transition']}")
        if nm.get("caveats"):
            md_notes.append(f"- **Conditions & Caveats**: {nm['caveats']}")
        if nm.get("questions"):
            md_notes.append(f"- **Anticipated Q&A**: {nm['questions']}")
        for q_idx, pair in enumerate(nm.get("qa_pairs", nm.get("qa", [])) or [], 1):
            if isinstance(pair, dict):
                md_notes.append(f"- **Q{q_idx}**: {pair.get('question', '')}")
                md_notes.append(f"  - **Answer**: {pair.get('answer', '')}")
                if pair.get("evidence"):
                    md_notes.append(f"  - **Evidence**: {', '.join(pair['evidence'])}")
        if sr["evidence_locators"]:
            locs = "; ".join(f"[{e['id']}] {e['file']} ({e['locator']})" for e in sr["evidence_locators"])
            md_notes.append(f"- **Evidence**: {locs}")
        md_notes.append("")

    return report, "\n".join(md_notes)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    sp_i = sub.add_parser("inspect", help="Inspect a PPTX/POTX template or starting deck.")
    sp_i.add_argument("input", type=Path)
    sp_i.add_argument("--report", type=Path, required=True)

    sp_b = sub.add_parser("build", help="Build or edit a native PPTX from slide_plan.json.")
    sp_b.add_argument("plan", type=Path)
    sp_b.add_argument("pptx", type=Path)
    sp_b.add_argument("--out-map", "--report", dest="out_map", type=Path, required=True, help="Output slide_evidence_map.json path.")
    sp_b.add_argument("--out-notes", type=Path, default=None, help="Optional standalone speaker_notes.md path.")

    args = ap.parse_args()
    try:
        if args.command == "inspect":
            res = inspect_presentation(args.input)
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({"status": "ok", "file": str(args.input), "layouts": res["layouts_count"], "slides": res["existing_slides_count"], "report": str(args.report)}, ensure_ascii=False))
            return 0

        require(args.pptx.suffix.lower() == ".pptx", "Output deck path must end with .pptx")
        plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
        report, notes_md = compose(plan, args.plan, args.pptx)
        _topic_labels = {"introduction", "background", "motivation", "methods", "methodology", "method", "results", "result", "discussion", "conclusion", "conclusions", "summary", "references", "appendix", "引言", "背景", "研究背景", "研究方法", "方法", "实验结果", "结果", "讨论", "结论", "参考文献"}
        ghost_deck = []
        for idx, s in enumerate(plan.get("slides") or [], start=1):
            role = str(s.get("role") or "").lower()
            title_str = str(s.get("title") or s.get("claim") or "").strip()
            ghost_deck.append({"slide": idx, "role": role, "title": title_str})
            if idx > 1 and role not in ("title", "cover", "closing", "references", "appendix") and title_str:
                low = re.sub(r"[:：\s]+$", "", title_str.lower())
                is_cjk = bool(re.search(r"[\u4e00-\u9fff]", low))
                if low in _topic_labels or (not is_cjk and len(low.split()) <= 2) or (is_cjk and len(low) <= 5):
                    report["warnings"].append(f"Slide {idx}: topic_label_title ({title_str!r}); prefer a complete-sentence action title stating the takeaway.")
        report["ghost_deck_titles"] = ghost_deck
        args.out_map.parent.mkdir(parents=True, exist_ok=True)
        args.out_map.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.out_notes:
            args.out_notes.parent.mkdir(parents=True, exist_ok=True)
            args.out_notes.write_text(notes_md, encoding="utf-8")
        for w in report["warnings"]:
            print(f"warning: {w}", file=sys.stderr)
        print(
            json.dumps(
                {
                    "status": "ok",
                    "pptx": str(args.pptx),
                    "slides_total": report["slides_total"],
                    "template_preserved_intact": report["template_preserved_intact"],
                    "warnings_count": len(report["warnings"]),
                    "out_map": str(args.out_map),
                    "out_notes": str(args.out_notes) if args.out_notes else None,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except Exception as exc:
        print(f"build_deck error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
