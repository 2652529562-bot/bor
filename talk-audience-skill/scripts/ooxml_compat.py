#!/usr/bin/env python3
"""Pure lxml + zipfile OOXML engine for PowerPoint (.pptx / .potx) reading, building, and surgical editing.

Zero python-pptx dependency. Implements the exact OOXML subset required by
paper_intake.py, build_deck.py, render_and_audit.py, and make_demo_template.py.
"""
from __future__ import annotations

import copy
from io import BytesIO
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree
from PIL import Image

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_EP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"

REL_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
REL_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
REL_LAYOUT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"
REL_MASTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster"
REL_THEME = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"
REL_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
REL_CHART = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"
REL_NOTES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"

CT_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
CT_POTX = "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
CT_SLIDE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
CT_LAYOUT = "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"
CT_MASTER = "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"
CT_THEME = "application/vnd.openxmlformats-officedocument.theme+xml"
CT_CHART = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
CT_NOTES = "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"

NSMAP_P = {"p": NS_P, "a": NS_A, "r": NS_R}
NSMAP_C = {"c": NS_C, "a": NS_A, "r": NS_R}

_PREFIX = {"a": NS_A, "c": NS_C, "p": NS_P, "r": NS_R}


def qn(tag: str) -> str:
    if ":" in tag:
        px, nm = tag.split(":", 1)
        if px in _PREFIX:
            return f"{{{_PREFIX[px]}}}{nm}"
    return tag


def _sub(parent, tag: str, **attrs):
    el = etree.SubElement(parent, qn(tag))
    for k, v in attrs.items():
        el.set(qn(k), str(v))
    return el


def _local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def Inches(val: float) -> int:
    return int(round(val * 914400))


def Pt(val: float) -> int:
    return int(round(val * 12700))


class RGBColor(tuple):
    def __new__(cls, r: int, g: int, b: int):
        return super().__new__(cls, (int(r) & 0xFF, int(g) & 0xFF, int(b) & 0xFF))

    def __str__(self) -> str:
        return f"{self[0]:02X}{self[1]:02X}{self[2]:02X}"


class _EnumVal(int):
    def __new__(cls, val: int, label: str):
        obj = super().__new__(cls, val)
        obj._label = label
        return obj

    def __str__(self) -> str:
        return self._label


class MSO_SHAPE:
    RECTANGLE = _EnumVal(1, "rect")
    ROUNDED_RECTANGLE = _EnumVal(5, "roundRect")


class MSO_SHAPE_TYPE:
    AUTO_SHAPE = _EnumVal(1, "AUTO_SHAPE")
    CHART = _EnumVal(3, "CHART")
    GROUP = _EnumVal(6, "GROUP")
    PICTURE = _EnumVal(13, "PICTURE")
    PLACEHOLDER = _EnumVal(14, "PLACEHOLDER")
    TABLE = _EnumVal(19, "TABLE")
    TEXT_BOX = _EnumVal(17, "TEXT_BOX")


class MSO_ANCHOR:
    TOP = _EnumVal(1, "t")
    MIDDLE = _EnumVal(3, "ctr")
    BOTTOM = _EnumVal(4, "b")


class MSO_AUTO_SIZE:
    NONE = _EnumVal(0, "none")
    SHAPE_TO_FIT_TEXT = _EnumVal(1, "spAutoFit")
    TEXT_TO_FIT_SHAPE = _EnumVal(2, "normAutoFit")


class PP_ALIGN:
    LEFT = _EnumVal(1, "l")
    CENTER = _EnumVal(2, "ctr")
    RIGHT = _EnumVal(3, "r")
    JUSTIFY = _EnumVal(4, "just")


class XL_CHART_TYPE:
    COLUMN_CLUSTERED = _EnumVal(51, "col_clustered")
    COLUMN_STACKED = _EnumVal(52, "col_stacked")
    BAR_CLUSTERED = _EnumVal(57, "bar_clustered")
    BAR_STACKED = _EnumVal(58, "bar_stacked")
    LINE_MARKERS = _EnumVal(65, "line_markers")
    XY_SCATTER = _EnumVal(-4169, "scatter")


class XL_LABEL_POSITION:
    OUTSIDE_END = _EnumVal(2, "outEnd")
    CENTER = _EnumVal(-4108, "ctr")


class XL_LEGEND_POSITION:
    BOTTOM = _EnumVal(-4107, "b")
    TOP = _EnumVal(-4160, "t")
    RIGHT = _EnumVal(-4152, "r")


# ---------------------------------------------------------------------------
# Zip Part & Relationship Helpers
# ---------------------------------------------------------------------------

def _rels_path(partname: str) -> str:
    p = partname.lstrip("/")
    if "/" not in p:
        return f"_rels/{p}.rels"
    d, f = p.rsplit("/", 1)
    return f"{d}/_rels/{f}.rels"


def _resolve_target(base_part: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    parts = base_part.lstrip("/").split("/")[:-1]
    for seg in target.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if parts:
                parts.pop()
        else:
            parts.append(seg)
    return "/".join(parts)


def _rel_target(from_part: str, to_part: str) -> str:
    f_segs = from_part.lstrip("/").split("/")[:-1]
    t_segs = to_part.lstrip("/").split("/")
    i = 0
    while i < len(f_segs) and i < len(t_segs) - 1 and f_segs[i] == t_segs[i]:
        i += 1
    ups = [".."] * (len(f_segs) - i)
    return "/".join(ups + t_segs[i:])


class _PartProxy:
    def __init__(self, pkg: "Package", partname: str):
        self._pkg = pkg
        self.partname = "/" + partname.lstrip("/")

    def drop_rel(self, rId: str) -> None:
        self._pkg.drop_rel(self.partname.lstrip("/"), rId)


class Package:
    def __init__(self):
        self.files: Dict[str, bytes] = {}
        self.xml_cache: Dict[str, etree._Element] = {}
        self.ct_el: etree._Element = etree.Element(f"{{{NS_CT}}}Types", nsmap={None: NS_CT})

    @classmethod
    def open(cls, source) -> "Package":
        pkg = cls()
        with ZipFile(source, "r") as zf:
            for name in zf.namelist():
                pkg.files[name] = zf.read(name)
        pkg.ct_el = etree.fromstring(pkg.files["[Content_Types].xml"])
        for ov in pkg.ct_el.findall(f"{{{NS_CT}}}Override"):
            if ov.get("ContentType") == CT_POTX:
                ov.set("ContentType", CT_PPTX)
        return pkg

    def get_xml(self, partname: str) -> etree._Element:
        key = partname.lstrip("/")
        if key not in self.xml_cache:
            self.xml_cache[key] = etree.fromstring(self.files[key])
        return self.xml_cache[key]

    def set_xml(self, partname: str, elem: etree._Element) -> None:
        key = partname.lstrip("/")
        self.xml_cache[key] = elem

    def get_rels(self, partname: str) -> etree._Element:
        rp = _rels_path(partname)
        if rp not in self.files and rp not in self.xml_cache:
            rel_el = etree.Element(f"{{{NS_REL}}}Relationships", nsmap={None: NS_REL})
            self.xml_cache[rp] = rel_el
        return self.get_xml(rp)

    def rel_targets(self, partname: str) -> Dict[str, Tuple[str, str]]:
        rels = self.get_rels(partname)
        out: Dict[str, Tuple[str, str]] = {}
        for r in rels.findall(f"{{{NS_REL}}}Relationship"):
            out[r.get("Id", "")] = (r.get("Type", ""), _resolve_target(partname, r.get("Target", "")))
        return out

    def add_rel(self, from_part: str, rel_type: str, target_part: str) -> str:
        rels = self.get_rels(from_part)
        used = {r.get("Id", "") for r in rels.findall(f"{{{NS_REL}}}Relationship")}
        idx = 1
        while f"rId{idx}" in used:
            idx += 1
        rid = f"rId{idx}"
        etree.SubElement(
            rels,
            f"{{{NS_REL}}}Relationship",
            Id=rid,
            Type=rel_type,
            Target=_rel_target(from_part, target_part),
        )
        return rid

    def drop_rel(self, from_part: str, rId: str) -> None:
        rels = self.get_rels(from_part)
        for r in list(rels):
            if r.get("Id") == rId:
                rels.remove(r)

    def ensure_override(self, partname: str, content_type: str) -> None:
        pname = "/" + partname.lstrip("/")
        for ov in self.ct_el.findall(f"{{{NS_CT}}}Override"):
            if ov.get("PartName") == pname:
                return
        etree.SubElement(self.ct_el, f"{{{NS_CT}}}Override", PartName=pname, ContentType=content_type)

    def ensure_default_ext(self, ext: str, content_type: str) -> None:
        ext = ext.lower().lstrip(".")
        for df in self.ct_el.findall(f"{{{NS_CT}}}Default"):
            if df.get("Extension", "").lower() == ext:
                return
        etree.SubElement(self.ct_el, f"{{{NS_CT}}}Default", Extension=ext, ContentType=content_type)

    def next_part_num(self, prefix: str, suffix: str) -> int:
        pat = re.compile(rf"^{re.escape(prefix)}(\d+){re.escape(suffix)}$")
        nums = []
        for k in set(self.files) | set(self.xml_cache):
            m = pat.match(k)
            if m:
                nums.append(int(m.group(1)))
        return (max(nums) + 1) if nums else 1

    def save(self, destination) -> None:
        self.files["[Content_Types].xml"] = etree.tostring(
            self.ct_el, xml_declaration=True, encoding="UTF-8", standalone=True
        )
        for k, elem in self.xml_cache.items():
            self.files[k] = etree.tostring(elem, xml_declaration=True, encoding="UTF-8", standalone=True)
        with ZipFile(destination, "w", compression=ZIP_DEFLATED) as zf:
            for k in sorted(self.files):
                zf.writestr(k, self.files[k])


# ---------------------------------------------------------------------------
# Text / Font / Color Proxies
# ---------------------------------------------------------------------------

class _ColorProxy:
    def __init__(self, parent_el: etree._Element):
        self._parent = parent_el  # rPr or solidFill owner (ln, spPr)

    @property
    def rgb(self) -> Optional[RGBColor]:
        sf = self._parent.find(qn("a:solidFill"))
        if sf is None:
            return None
        sc = sf.find(qn("a:srgbClr"))
        if sc is None or not sc.get("val"):
            return None
        hx = sc.get("val", "000000")
        return RGBColor(int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))

    @rgb.setter
    def rgb(self, val: RGBColor) -> None:
        for tag in ("a:noFill", "a:solidFill", "a:gradFill"):
            old = self._parent.find(qn(tag))
            if old is not None:
                self._parent.remove(old)
        sf = etree.Element(qn("a:solidFill"))
        _sub(sf, "a:srgbClr", val=str(val))
        # In rPr, solidFill should come before latin/ea/cs
        if _local(self._parent.tag) == "rPr":
            self._parent.insert(0, sf)
        else:
            self._parent.append(sf)


class _FillProxy:
    def __init__(self, spPr: etree._Element):
        self._spPr = spPr
        self.fore_color = _ColorProxy(spPr)

    def solid(self) -> None:
        for tag in ("a:noFill", "a:solidFill", "a:gradFill"):
            old = self._spPr.find(qn(tag))
            if old is not None:
                self._spPr.remove(old)
        _sub(self._spPr, "a:solidFill")

    def background(self) -> None:
        for tag in ("a:noFill", "a:solidFill", "a:gradFill"):
            old = self._spPr.find(qn(tag))
            if old is not None:
                self._spPr.remove(old)
        _sub(self._spPr, "a:noFill")


class _LineProxy:
    def __init__(self, spPr: etree._Element):
        self._spPr = spPr

    def _ln(self) -> etree._Element:
        ln = self._spPr.find(qn("a:ln"))
        if ln is None:
            ln = _sub(self._spPr, "a:ln")
        return ln

    @property
    def color(self) -> _ColorProxy:
        return _ColorProxy(self._ln())

    @property
    def fill(self) -> _FillProxy:
        return _FillProxy(self._ln())

    @property
    def width(self) -> Optional[int]:
        ln = self._spPr.find(qn("a:ln"))
        if ln is not None and ln.get("w"):
            return int(ln.get("w"))
        return None

    @width.setter
    def width(self, emu: int) -> None:
        self._ln().set("w", str(int(emu)))


class _FontProxy:
    def __init__(self, rPr_getter):
        self._get_rPr = rPr_getter

    @property
    def name(self) -> Optional[str]:
        rPr = self._get_rPr(create=False)
        if rPr is None:
            return None
        lat = rPr.find(qn("a:latin"))
        return lat.get("typeface") if lat is not None else None

    @name.setter
    def name(self, val: str) -> None:
        rPr = self._get_rPr(create=True)
        late = {qn(t) for t in ("a:sym", "a:hlinkClick", "a:hlinkMouseOver", "a:rtl", "a:extLst")}
        for tag in ("a:latin", "a:ea", "a:cs"):
            el = rPr.find(qn(tag))
            if el is None:
                el = etree.Element(qn(tag))
                ins = next((i for i, ch in enumerate(rPr) if ch.tag in late), len(rPr))
                rPr.insert(ins, el)
            el.set("typeface", val)

    @property
    def size(self) -> Optional[int]:
        rPr = self._get_rPr(create=False)
        if rPr is not None and rPr.get("sz"):
            return int(round(int(rPr.get("sz")) * 127))  # 1/100 pt -> EMU
        return None

    @size.setter
    def size(self, emu: int) -> None:
        rPr = self._get_rPr(create=True)
        rPr.set("sz", str(max(100, int(round(emu / 127.0)))))

    @property
    def bold(self) -> Optional[bool]:
        rPr = self._get_rPr(create=False)
        if rPr is not None and "b" in rPr.attrib:
            return rPr.get("b") == "1"
        return None

    @bold.setter
    def bold(self, val: bool) -> None:
        rPr = self._get_rPr(create=True)
        rPr.set("b", "1" if val else "0")

    @property
    def italic(self) -> Optional[bool]:
        rPr = self._get_rPr(create=False)
        if rPr is not None and "i" in rPr.attrib:
            return rPr.get("i") == "1"
        return None

    @italic.setter
    def italic(self, val: bool) -> None:
        rPr = self._get_rPr(create=True)
        rPr.set("i", "1" if val else "0")

    @property
    def color(self) -> _ColorProxy:
        return _ColorProxy(self._get_rPr(create=True))


class Run:
    def __init__(self, r_el: etree._Element):
        self._r = r_el

    def _get_rPr(self, create: bool = True) -> Optional[etree._Element]:
        rPr = self._r.find(qn("a:rPr"))
        if rPr is None and create:
            rPr = etree.Element(qn("a:rPr"), lang="en-US", dirty="0")
            self._r.insert(0, rPr)
        return rPr

    @property
    def text(self) -> str:
        t = self._r.find(qn("a:t"))
        return (t.text or "") if t is not None else ""

    @text.setter
    def text(self, val: str) -> None:
        t = self._r.find(qn("a:t"))
        if t is None:
            t = _sub(self._r, "a:t")
        t.text = val

    @property
    def font(self) -> _FontProxy:
        return _FontProxy(self._get_rPr)


class Paragraph:
    def __init__(self, p_el: etree._Element):
        self._p = p_el

    def _pPr(self, create: bool = True) -> Optional[etree._Element]:
        pPr = self._p.find(qn("a:pPr"))
        if pPr is None and create:
            pPr = etree.Element(qn("a:pPr"))
            self._p.insert(0, pPr)
        return pPr

    def _def_rPr(self, create: bool = True) -> Optional[etree._Element]:
        pPr = self._pPr(create=create)
        if pPr is None:
            return None
        rPr = pPr.find(qn("a:defRPr"))
        if rPr is None and create:
            rPr = _sub(pPr, "a:defRPr")
        return rPr

    @property
    def runs(self) -> List[Run]:
        return [Run(r) for r in self._p.findall(qn("a:r"))]

    def add_run(self) -> Run:
        end_para = self._p.find(qn("a:endParaRPr"))
        r_el = etree.Element(qn("a:r"))
        _sub(r_el, "a:rPr", lang="en-US", dirty="0")
        _sub(r_el, "a:t").text = ""
        if end_para is not None:
            self._p.insert(self._p.index(end_para), r_el)
        else:
            self._p.append(r_el)
        return Run(r_el)

    @property
    def text(self) -> str:
        parts = []
        for ch in self._p:
            lt = _local(ch.tag)
            if lt == "r":
                t = ch.find(qn("a:t"))
                if t is not None and t.text:
                    parts.append(t.text)
            elif lt == "br":
                parts.append("\n")
            elif lt == "fld":
                t = ch.find(qn("a:t"))
                if t is not None and t.text:
                    parts.append(t.text)
        return "".join(parts)

    @text.setter
    def text(self, val: str) -> None:
        for ch in list(self._p):
            if _local(ch.tag) in ("r", "br", "fld"):
                self._p.remove(ch)
        if val:
            r = self.add_run()
            r.text = val

    @property
    def alignment(self) -> Optional[Any]:
        pPr = self._pPr(create=False)
        return pPr.get("algn") if pPr is not None else None

    @alignment.setter
    def alignment(self, val: Any) -> None:
        self._pPr(create=True).set("algn", str(val))

    @property
    def level(self) -> int:
        pPr = self._pPr(create=False)
        return int(pPr.get("lvl", "0")) if pPr is not None else 0

    @level.setter
    def level(self, val: int) -> None:
        self._pPr(create=True).set("lvl", str(int(val)))

    @property
    def space_before(self) -> Optional[int]:
        return None

    @space_before.setter
    def space_before(self, emu: int) -> None:
        pPr = self._pPr(create=True)
        sb = pPr.find(qn("a:spcBef"))
        if sb is None:
            sb = _sub(pPr, "a:spcBef")
        for c in list(sb):
            sb.remove(c)
        _sub(sb, "a:spcPts", val=str(max(0, int(round(emu / 127.0)))))

    @property
    def space_after(self) -> Optional[int]:
        return None

    @space_after.setter
    def space_after(self, emu: int) -> None:
        pPr = self._pPr(create=True)
        sa = pPr.find(qn("a:spcAft"))
        if sa is None:
            sa = _sub(pPr, "a:spcAft")
        for c in list(sa):
            sa.remove(c)
        _sub(sa, "a:spcPts", val=str(max(0, int(round(emu / 127.0)))))

    @property
    def line_spacing(self) -> Optional[float]:
        return None

    @line_spacing.setter
    def line_spacing(self, val: float) -> None:
        pPr = self._pPr(create=True)
        ls = pPr.find(qn("a:lnSpc"))
        if ls is None:
            ls = _sub(pPr, "a:lnSpc")
        for c in list(ls):
            ls.remove(c)
        _sub(ls, "a:spcPct", val=str(int(round(val * 100000))))

    @property
    def font(self) -> _FontProxy:
        return _FontProxy(self._def_rPr)


class TextFrame:
    def __init__(self, txBody: etree._Element):
        self._txBody = txBody

    def _bodyPr(self) -> etree._Element:
        bp = self._txBody.find(qn("a:bodyPr"))
        if bp is None:
            bp = etree.Element(qn("a:bodyPr"))
            self._txBody.insert(0, bp)
        return bp

    @property
    def paragraphs(self) -> List[Paragraph]:
        ps = self._txBody.findall(qn("a:p"))
        if not ps:
            ps = [_sub(self._txBody, "a:p")]
        return [Paragraph(p) for p in ps]

    def add_paragraph(self) -> Paragraph:
        return Paragraph(_sub(self._txBody, "a:p"))

    def clear(self) -> None:
        for p in list(self._txBody.findall(qn("a:p"))):
            self._txBody.remove(p)
        _sub(self._txBody, "a:p")

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.paragraphs)

    @text.setter
    def text(self, val: str) -> None:
        self.clear()
        lines = str(val).split("\n")
        for idx, line in enumerate(lines):
            p = self.paragraphs[0] if idx == 0 else self.add_paragraph()
            p.text = line

    @property
    def word_wrap(self) -> bool:
        return self._bodyPr().get("wrap", "square") != "none"

    @word_wrap.setter
    def word_wrap(self, val: bool) -> None:
        self._bodyPr().set("wrap", "square" if val else "none")

    @property
    def vertical_anchor(self) -> Optional[str]:
        return self._bodyPr().get("anchor")

    @vertical_anchor.setter
    def vertical_anchor(self, val: Any) -> None:
        self._bodyPr().set("anchor", str(val))

    @property
    def auto_size(self) -> Any:
        return None

    @auto_size.setter
    def auto_size(self, val: Any) -> None:
        bp = self._bodyPr()
        for tag in ("a:noAutofit", "a:normAutofit", "a:spAutoFit"):
            el = bp.find(qn(tag))
            if el is not None:
                bp.remove(el)
        if val == MSO_AUTO_SIZE.NONE:
            _sub(bp, "a:noAutofit")
        elif val == MSO_AUTO_SIZE.SHAPE_TO_FIT_TEXT:
            _sub(bp, "a:spAutoFit")
        elif val == MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE:
            _sub(bp, "a:normAutofit")

    @property
    def margin_left(self) -> int:
        return int(self._bodyPr().get("lIns", 91440))

    @margin_left.setter
    def margin_left(self, emu: int) -> None:
        self._bodyPr().set("lIns", str(int(emu)))

    @property
    def margin_right(self) -> int:
        return int(self._bodyPr().get("rIns", 91440))

    @margin_right.setter
    def margin_right(self, emu: int) -> None:
        self._bodyPr().set("rIns", str(int(emu)))

    @property
    def margin_top(self) -> int:
        return int(self._bodyPr().get("tIns", 45720))

    @margin_top.setter
    def margin_top(self, emu: int) -> None:
        self._bodyPr().set("tIns", str(int(emu)))

    @property
    def margin_bottom(self) -> int:
        return int(self._bodyPr().get("bIns", 45720))

    @margin_bottom.setter
    def margin_bottom(self, emu: int) -> None:
        self._bodyPr().set("bIns", str(int(emu)))


# ---------------------------------------------------------------------------
# Table & Chart Proxies
# ---------------------------------------------------------------------------

class _Cell:
    def __init__(self, tc_el: etree._Element):
        self._tc = tc_el

    @property
    def text_frame(self) -> TextFrame:
        txBody = self._tc.find(qn("a:txBody"))
        if txBody is None:
            txBody = _sub(self._tc, "a:txBody")
            _sub(txBody, "a:bodyPr")
            _sub(txBody, "a:lstStyle")
            _sub(txBody, "a:p")
        return TextFrame(txBody)

    @property
    def text(self) -> str:
        return self.text_frame.text

    @text.setter
    def text(self, val: str) -> None:
        self.text_frame.text = val

    def _tcPr(self) -> etree._Element:
        pr = self._tc.find(qn("a:tcPr"))
        if pr is None:
            pr = _sub(self._tc, "a:tcPr")
        return pr

    @property
    def fill(self) -> _FillProxy:
        return _FillProxy(self._tcPr())

    @property
    def vertical_anchor(self) -> Optional[str]:
        return self._tcPr().get("anchor")

    @vertical_anchor.setter
    def vertical_anchor(self, val: Any) -> None:
        self._tcPr().set("anchor", str(val))

    @property
    def margin_left(self) -> int:
        return int(self._tcPr().get("marL", 91440))

    @margin_left.setter
    def margin_left(self, emu: int) -> None:
        self._tcPr().set("marL", str(int(emu)))

    @property
    def margin_right(self) -> int:
        return int(self._tcPr().get("marR", 91440))

    @margin_right.setter
    def margin_right(self, emu: int) -> None:
        self._tcPr().set("marR", str(int(emu)))

    @property
    def margin_top(self) -> int:
        return int(self._tcPr().get("marT", 45720))

    @margin_top.setter
    def margin_top(self, emu: int) -> None:
        self._tcPr().set("marT", str(int(emu)))

    @property
    def margin_bottom(self) -> int:
        return int(self._tcPr().get("marB", 45720))

    @margin_bottom.setter
    def margin_bottom(self, emu: int) -> None:
        self._tcPr().set("marB", str(int(emu)))


class _Row:
    def __init__(self, tr_el: etree._Element):
        self._tr = tr_el

    @property
    def cells(self) -> List[_Cell]:
        return [_Cell(tc) for tc in self._tr.findall(qn("a:tc"))]


class _Col:
    def __init__(self, grid_col_el: etree._Element):
        self._gc = grid_col_el

    @property
    def width(self) -> int:
        return int(self._gc.get("w", 914400))

    @width.setter
    def width(self, emu: int) -> None:
        self._gc.set("w", str(int(emu)))


class Table:
    def __init__(self, tbl_el: etree._Element):
        self._tbl = tbl_el

    @property
    def rows(self) -> List[_Row]:
        return [_Row(tr) for tr in self._tbl.findall(qn("a:tr"))]

    @property
    def columns(self) -> List[_Col]:
        grid = self._tbl.find(qn("a:tblGrid"))
        if grid is None:
            return []
        return [_Col(gc) for gc in grid.findall(qn("a:gridCol"))]

    def cell(self, row_idx: int, col_idx: int) -> _Cell:
        return self.rows[row_idx].cells[col_idx]


class CategoryChartData:
    def __init__(self, number_format: str = "General"):
        self.number_format = number_format
        self.categories: List[str] = []
        self.series_list: List[Tuple[str, List[float]]] = []

    def add_series(self, name: str, values: List[float]) -> None:
        self.series_list.append((str(name), [float(v) for v in values]))


class _XySeriesData:
    def __init__(self, name: str):
        self.name = str(name)
        self.points: List[Tuple[float, float]] = []

    def add_data_point(self, x: float, y: float) -> None:
        self.points.append((float(x), float(y)))


class XyChartData:
    def __init__(self, number_format: str = "General"):
        self.number_format = number_format
        self.series_list: List[_XySeriesData] = []

    def add_series(self, name: str) -> _XySeriesData:
        s = _XySeriesData(name)
        self.series_list.append(s)
        return s


class _ChartFormatProxy:
    def __init__(self, owner_el: etree._Element):
        self._owner = owner_el

    @property
    def fill(self) -> _FillProxy:
        spPr = self._owner.find(qn("c:spPr"))
        if spPr is None:
            spPr = _sub(self._owner, "c:spPr")
        return _FillProxy(spPr)

    @property
    def line(self) -> _LineProxy:
        spPr = self._owner.find(qn("c:spPr"))
        if spPr is None:
            spPr = _sub(self._owner, "c:spPr")
        return _LineProxy(spPr)


class _ChartSeriesProxy:
    def __init__(self, ser_el: etree._Element):
        self._ser = ser_el
        self.format = _ChartFormatProxy(ser_el)


class _DataLabelsProxy:
    def __init__(self, plot_el: etree._Element):
        self._plot = plot_el

    def _dLbls(self) -> etree._Element:
        dl = self._plot.find(qn("c:dLbls"))
        if dl is None:
            dl = _sub(self._plot, "c:dLbls")
            _sub(dl, "c:showLegendKey", val="0")
            _sub(dl, "c:showVal", val="1")
            _sub(dl, "c:showCatName", val="0")
            _sub(dl, "c:showSerName", val="0")
        return dl

    @property
    def position(self) -> Optional[str]:
        return None

    @position.setter
    def position(self, val: Any) -> None:
        dl = self._dLbls()
        pos = dl.find(qn("c:dLblPos"))
        if pos is None:
            pos = _sub(dl, "c:dLblPos")
        pos.set("val", str(val))

    @property
    def font(self) -> _FontProxy:
        dl = self._dLbls()
        txPr = dl.find(qn("c:txPr"))
        if txPr is None:
            txPr = _sub(dl, "c:txPr")
            _sub(txPr, "a:bodyPr")
            _sub(txPr, "a:lstStyle")
            p = _sub(txPr, "a:p")
            _sub(_sub(p, "a:pPr"), "a:defRPr")
        def _get(create=True):
            return txPr.find(".//" + qn("a:defRPr"))
        return _FontProxy(_get)


class _PlotProxy:
    def __init__(self, plot_el: etree._Element):
        self._plot = plot_el
        self.data_labels = _DataLabelsProxy(plot_el)

    @property
    def has_data_labels(self) -> bool:
        return self._plot.find(qn("c:dLbls")) is not None

    @has_data_labels.setter
    def has_data_labels(self, val: bool) -> None:
        if val:
            self._plot.find(qn("c:dLbls")) or self.data_labels._dLbls()


class _AxisTitleProxy:
    def __init__(self, ax_el: etree._Element):
        self._ax = ax_el

    @property
    def text_frame(self) -> TextFrame:
        title = self._ax.find(qn("c:title"))
        if title is None:
            title = _sub(self._ax, "c:title")
        tx = title.find(qn("c:tx"))
        if tx is None:
            tx = _sub(title, "c:tx")
        rich = tx.find(qn("c:rich"))
        if rich is None:
            rich = _sub(tx, "c:rich")
            _sub(rich, "a:bodyPr")
            _sub(rich, "a:lstStyle")
            _sub(rich, "a:p")
        return TextFrame(rich)


class _AxisProxy:
    def __init__(self, ax_el: etree._Element):
        self._ax = ax_el
        self.axis_title = _AxisTitleProxy(ax_el)

    @property
    def has_title(self) -> bool:
        return self._ax.find(qn("c:title")) is not None

    @has_title.setter
    def has_title(self, val: bool) -> None:
        if val and self._ax.find(qn("c:title")) is None:
            self.axis_title.text_frame

    @property
    def tick_labels(self):
        class _TickLabels:
            def __init__(self, ax_el):
                self._ax = ax_el
            @property
            def font(self):
                txPr = self._ax.find(qn("c:txPr"))
                if txPr is None:
                    txPr = _sub(self._ax, "c:txPr")
                    _sub(txPr, "a:bodyPr")
                    _sub(txPr, "a:lstStyle")
                    _sub(_sub(txPr, "a:p"), "a:pPr")
                def _get(create=True):
                    pPr = txPr.find(".//" + qn("a:pPr"))
                    dr = pPr.find(qn("a:defRPr"))
                    if dr is None and create:
                        dr = _sub(pPr, "a:defRPr")
                    return dr
                return _FontProxy(_get)
        return _TickLabels(self._ax)


class _LegendProxy:
    def __init__(self, chart_el: etree._Element):
        self._chart = chart_el

    def _leg(self) -> etree._Element:
        lg = self._chart.find(qn("c:legend"))
        if lg is None:
            lg = _sub(self._chart, "c:legend")
            _sub(lg, "c:legendPos", val="b")
            _sub(lg, "c:overlay", val="0")
        return lg

    @property
    def position(self) -> Optional[str]:
        return self._leg().find(qn("c:legendPos")).get("val")

    @position.setter
    def position(self, val: Any) -> None:
        lg = self._leg()
        lp = lg.find(qn("c:legendPos"))
        if lp is None:
            lp = _sub(lg, "c:legendPos")
        lp.set("val", str(val))

    @property
    def include_in_layout(self) -> bool:
        return False

    @include_in_layout.setter
    def include_in_layout(self, val: bool) -> None:
        lg = self._leg()
        ov = lg.find(qn("c:overlay"))
        if ov is None:
            ov = _sub(lg, "c:overlay")
        ov.set("val", "1" if val else "0")

    @property
    def font(self) -> _FontProxy:
        lg = self._leg()
        txPr = lg.find(qn("c:txPr"))
        if txPr is None:
            txPr = _sub(lg, "c:txPr")
            _sub(txPr, "a:bodyPr")
            _sub(txPr, "a:lstStyle")
            _sub(_sub(txPr, "a:p"), "a:pPr")
        def _get(create=True):
            pPr = txPr.find(".//" + qn("a:pPr"))
            dr = pPr.find(qn("a:defRPr"))
            if dr is None and create:
                dr = _sub(pPr, "a:defRPr")
            return dr
        return _FontProxy(_get)


class Chart:
    def __init__(self, space_el: etree._Element):
        self._space = space_el
        self._chart = space_el.find(qn("c:chart"))
        self.legend = _LegendProxy(self._chart)

    @property
    def font(self) -> _FontProxy:
        txPr = self._space.find(qn("c:txPr"))
        if txPr is None:
            txPr = _sub(self._space, "c:txPr")
            _sub(txPr, "a:bodyPr")
            _sub(txPr, "a:lstStyle")
            _sub(_sub(txPr, "a:p"), "a:pPr")
        def _get(create=True):
            pPr = txPr.find(".//" + qn("a:pPr"))
            dr = pPr.find(qn("a:defRPr"))
            if dr is None and create:
                dr = _sub(pPr, "a:defRPr")
            return dr
        return _FontProxy(_get)

    @property
    def has_legend(self) -> bool:
        return self._chart.find(qn("c:legend")) is not None

    @has_legend.setter
    def has_legend(self, val: bool) -> None:
        lg = self._chart.find(qn("c:legend"))
        if val and lg is None:
            self.legend._leg()
        elif not val and lg is not None:
            self._chart.remove(lg)

    @property
    def has_title(self) -> bool:
        return self._chart.find(qn("c:title")) is not None

    @has_title.setter
    def has_title(self, val: bool) -> None:
        if val and self._chart.find(qn("c:title")) is None:
            self.chart_title.text_frame

    @property
    def chart_title(self):
        return _AxisTitleProxy(self._chart)

    @property
    def plots(self) -> List[_PlotProxy]:
        pa = self._chart.find(qn("c:plotArea"))
        out = []
        for ch in pa:
            if _local(ch.tag).endswith("Chart"):
                out.append(_PlotProxy(ch))
        return out

    @property
    def series(self) -> List[_ChartSeriesProxy]:
        pa = self._chart.find(qn("c:plotArea"))
        return [_ChartSeriesProxy(s) for s in pa.findall(".//" + qn("c:ser"))]

    @property
    def value_axis(self) -> _AxisProxy:
        pa = self._chart.find(qn("c:plotArea"))
        axes = pa.findall(qn("c:valAx"))
        return _AxisProxy(axes[-1])

    @property
    def category_axis(self) -> _AxisProxy:
        pa = self._chart.find(qn("c:plotArea"))
        cax = pa.find(qn("c:catAx"))
        if cax is not None:
            return _AxisProxy(cax)
        return _AxisProxy(pa.findall(qn("c:valAx"))[0])


# ---------------------------------------------------------------------------
# Shape & Placeholder Proxies
# ---------------------------------------------------------------------------

class _PlaceholderFormat:
    def __init__(self, ph_el: etree._Element):
        self._ph = ph_el

    @property
    def idx(self) -> int:
        return int(self._ph.get("idx", "0"))

    @property
    def type(self) -> str:
        return self._ph.get("type", "obj")


class _AdjustmentsProxy:
    def __init__(self, spPr: etree._Element):
        self._spPr = spPr

    def __setitem__(self, index: int, value: float) -> None:
        pg = self._spPr.find(qn("a:prstGeom"))
        if pg is None:
            return
        av = pg.find(qn("a:avLst"))
        if av is None:
            av = _sub(pg, "a:avLst")
        for gd in list(av):
            av.remove(gd)
        _sub(av, "a:gd", name="adj", fmla=f"val {int(round(value * 100000))}")


class Shape:
    def __init__(self, el: etree._Element, slide_obj: Optional[Any] = None):
        self._el = el
        self._slide = slide_obj

    def _nv_pr(self) -> Optional[etree._Element]:
        for tag in ("p:nvSpPr", "p:nvPicPr", "p:nvGraphicFramePr", "p:nvGrpSpPr", "p:nvCxnSpPr"):
            node = self._el.find(qn(tag))
            if node is not None:
                return node
        return None

    def _cNvPr(self) -> Optional[etree._Element]:
        nv = self._nv_pr()
        return nv.find(qn("p:cNvPr")) if nv is not None else None

    def _spPr(self) -> Optional[etree._Element]:
        return self._el.find(qn("p:spPr"))

    def _xfrm(self) -> Optional[etree._Element]:
        spPr = self._spPr()
        if spPr is not None:
            xf = spPr.find(qn("a:xfrm"))
            if xf is not None:
                return xf
        xf = self._el.find(qn("p:xfrm"))
        if xf is not None:
            return xf
        grp = self._el.find(qn("p:grpSpPr"))
        if grp is not None:
            return grp.find(qn("a:xfrm"))
        return None

    def _inherited_box(self) -> Tuple[Optional[int], Optional[int], Optional[int], Optional[int]]:
        xf = self._xfrm()
        if xf is not None:
            off = xf.find(qn("a:off"))
            ext = xf.find(qn("a:ext"))
            if off is not None and ext is not None:
                return (int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0)))
        if self.is_placeholder and self._slide is not None:
            idx = self.placeholder_format.idx
            for source in (getattr(self._slide, "slide_layout", None), getattr(getattr(self._slide, "slide_layout", None), "slide_master", None)):
                if source is None:
                    continue
                for psh in source.placeholders:
                    if psh.placeholder_format.idx == idx:
                        pxf = psh._xfrm()
                        if pxf is not None:
                            off = pxf.find(qn("a:off"))
                            ext = pxf.find(qn("a:ext"))
                            if off is not None and ext is not None:
                                return (int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0)))
        return (None, None, None, None)

    @property
    def shape_id(self) -> int:
        c = self._cNvPr()
        return int(c.get("id", "0")) if c is not None else 0

    @property
    def name(self) -> str:
        c = self._cNvPr()
        return c.get("name", "") if c is not None else ""

    @name.setter
    def name(self, val: str) -> None:
        c = self._cNvPr()
        if c is not None:
            c.set("name", val)

    @property
    def is_placeholder(self) -> bool:
        nv = self._nv_pr()
        if nv is None:
            return False
        nvPr = nv.find(qn("p:nvPr"))
        return nvPr is not None and nvPr.find(qn("p:ph")) is not None

    @property
    def placeholder_format(self) -> _PlaceholderFormat:
        nv = self._nv_pr()
        nvPr = nv.find(qn("p:nvPr"))
        return _PlaceholderFormat(nvPr.find(qn("p:ph")))

    @property
    def left(self) -> Optional[int]:
        return self._inherited_box()[0]

    @left.setter
    def left(self, val: int) -> None:
        self._ensure_xfrm()[0].set("x", str(int(val)))

    @property
    def top(self) -> Optional[int]:
        return self._inherited_box()[1]

    @top.setter
    def top(self, val: int) -> None:
        self._ensure_xfrm()[0].set("y", str(int(val)))

    @property
    def width(self) -> Optional[int]:
        return self._inherited_box()[2]

    @width.setter
    def width(self, val: int) -> None:
        self._ensure_xfrm()[1].set("cx", str(int(val)))

    @property
    def height(self) -> Optional[int]:
        return self._inherited_box()[3]

    @height.setter
    def height(self, val: int) -> None:
        self._ensure_xfrm()[1].set("cy", str(int(val)))

    def _ensure_xfrm(self) -> Tuple[etree._Element, etree._Element]:
        spPr = self._spPr()
        if spPr is None:
            spPr = _sub(self._el, "p:spPr")
        xf = spPr.find(qn("a:xfrm"))
        if xf is None:
            xf = _sub(spPr, "a:xfrm")
        off = xf.find(qn("a:off"))
        if off is None:
            off = _sub(xf, "a:off", x="0", y="0")
        ext = xf.find(qn("a:ext"))
        if ext is None:
            ext = _sub(xf, "a:ext", cx="0", cy="0")
        return off, ext

    @property
    def has_text_frame(self) -> bool:
        return self._el.find(qn("p:txBody")) is not None

    @property
    def text_frame(self) -> TextFrame:
        tx = self._el.find(qn("p:txBody"))
        if tx is None:
            tx = _sub(self._el, "p:txBody")
            _sub(tx, "a:bodyPr")
            _sub(tx, "a:lstStyle")
            _sub(tx, "a:p")
        return TextFrame(tx)

    @property
    def text(self) -> str:
        return self.text_frame.text if self.has_text_frame else ""

    @text.setter
    def text(self, val: str) -> None:
        self.text_frame.text = val

    @property
    def has_table(self) -> bool:
        return self._el.find(".//" + qn("a:tbl")) is not None

    @property
    def table(self) -> Table:
        return Table(self._el.find(".//" + qn("a:tbl")))

    @property
    def has_chart(self) -> bool:
        return self._el.find(".//" + qn("c:chart")) is not None

    @property
    def chart(self) -> Chart:
        c_el = self._el.find(".//" + qn("c:chart"))
        rid = c_el.get(qn("r:id"))
        _, chart_part = self._slide._pkg.rel_targets(self._slide._partname)[rid]
        return Chart(self._slide._pkg.get_xml(chart_part))

    @property
    def shape_type(self) -> Any:
        lt = _local(self._el.tag)
        if lt == "pic":
            return MSO_SHAPE_TYPE.PICTURE
        if lt == "grpSp":
            return MSO_SHAPE_TYPE.GROUP
        if self.has_chart:
            return MSO_SHAPE_TYPE.CHART
        if self.has_table:
            return MSO_SHAPE_TYPE.TABLE
        if self.is_placeholder:
            return MSO_SHAPE_TYPE.PLACEHOLDER
        return MSO_SHAPE_TYPE.AUTO_SHAPE

    @property
    def shapes(self) -> List["Shape"]:
        if _local(self._el.tag) != "grpSp":
            return []
        return [
            Shape(ch, self._slide)
            for ch in self._el
            if _local(ch.tag) in ("sp", "pic", "graphicFrame", "grpSp", "cxnSp")
        ]

    @property
    def fill(self) -> _FillProxy:
        spPr = self._spPr()
        if spPr is None:
            spPr = _sub(self._el, "p:spPr")
        return _FillProxy(spPr)

    @property
    def line(self) -> _LineProxy:
        spPr = self._spPr()
        if spPr is None:
            spPr = _sub(self._el, "p:spPr")
        return _LineProxy(spPr)

    @property
    def adjustments(self) -> _AdjustmentsProxy:
        return _AdjustmentsProxy(self._spPr())


class _ShapeCollection(list):
    def __init__(self, spTree: etree._Element, slide_obj: Any):
        self._spTree = spTree
        self._slide = slide_obj
        super().__init__(
            Shape(ch, slide_obj)
            for ch in spTree
            if _local(ch.tag) in ("sp", "pic", "graphicFrame", "grpSp", "cxnSp")
        )

    def _next_id(self) -> int:
        ids = {sh.shape_id for sh in self}
        n = 2
        while n in ids:
            n += 1
        return n

    @property
    def title(self) -> Optional[Shape]:
        for sh in self:
            if sh.is_placeholder and sh.placeholder_format.type in ("title", "ctrTitle"):
                return sh
        for sh in self:
            if sh.is_placeholder and sh.placeholder_format.idx == 0:
                return sh
        return None

    def add_textbox(self, x: int, y: int, w: int, h: int) -> Shape:
        sid = self._next_id()
        sp = _sub(self._spTree, "p:sp")
        nv = _sub(sp, "p:nvSpPr")
        _sub(nv, "p:cNvPr", id=str(sid), name=f"TextBox {sid}")
        _sub(nv, "p:cNvSpPr", txBox="1")
        _sub(nv, "p:nvPr")
        spPr = _sub(sp, "p:spPr")
        xf = _sub(spPr, "a:xfrm")
        _sub(xf, "a:off", x=str(int(x)), y=str(int(y)))
        _sub(xf, "a:ext", cx=str(max(1, int(w))), cy=str(max(1, int(h))))
        _sub(_sub(spPr, "a:prstGeom", prst="rect"), "a:avLst")
        _sub(spPr, "a:noFill")
        tx = _sub(sp, "p:txBody")
        _sub(tx, "a:bodyPr", wrap="square")
        _sub(tx, "a:lstStyle")
        _sub(tx, "a:p")
        sh = Shape(sp, self._slide)
        self.append(sh)
        return sh

    def add_shape(self, shape_type: Any, x: int, y: int, w: int, h: int) -> Shape:
        sid = self._next_id()
        sp = _sub(self._spTree, "p:sp")
        nv = _sub(sp, "p:nvSpPr")
        _sub(nv, "p:cNvPr", id=str(sid), name=f"Shape {sid}")
        _sub(nv, "p:cNvSpPr")
        _sub(nv, "p:nvPr")
        spPr = _sub(sp, "p:spPr")
        xf = _sub(spPr, "a:xfrm")
        _sub(xf, "a:off", x=str(int(x)), y=str(int(y)))
        _sub(xf, "a:ext", cx=str(max(1, int(w))), cy=str(max(1, int(h))))
        _sub(_sub(spPr, "a:prstGeom", prst=str(shape_type)), "a:avLst")
        tx = _sub(sp, "p:txBody")
        _sub(tx, "a:bodyPr", wrap="square")
        _sub(tx, "a:lstStyle")
        _sub(tx, "a:p")
        sh = Shape(sp, self._slide)
        self.append(sh)
        return sh

    def add_picture(self, img_source, x: int, y: int, width: Optional[int] = None, height: Optional[int] = None) -> Shape:
        if isinstance(img_source, (str, Path)):
            blob = Path(img_source).read_bytes()
        else:
            blob = img_source.read()
        with Image.open(BytesIO(blob)) as im:
            iw, ih = im.size
            fmt = (im.format or "PNG").lower()
        ext = "jpg" if fmt in ("jpeg", "jpg") else "png"
        pkg: Package = self._slide._pkg
        pkg.ensure_default_ext(ext, "image/jpeg" if ext == "jpg" else "image/png")
        mnum = pkg.next_part_num("ppt/media/image", f".{ext}")
        mpart = f"ppt/media/image{mnum}.{ext}"
        pkg.files[mpart] = blob
        rid = pkg.add_rel(self._slide._partname, REL_IMAGE, mpart)

        if width is None and height is None:
            width, height = Inches(iw / 96.0), Inches(ih / 96.0)
        elif width is None:
            width = int(round(height * iw / max(1, ih)))
        elif height is None:
            height = int(round(width * ih / max(1, iw)))

        sid = self._next_id()
        pic = _sub(self._spTree, "p:pic")
        nv = _sub(pic, "p:nvPicPr")
        _sub(nv, "p:cNvPr", id=str(sid), name=f"Picture {sid}")
        _sub(_sub(nv, "p:cNvPicPr"), "a:picLocks", noChangeAspect="1")
        _sub(nv, "p:nvPr")
        bf = _sub(pic, "p:blipFill")
        bl = _sub(bf, "a:blip")
        bl.set(qn("r:embed"), rid)
        _sub(_sub(bf, "a:stretch"), "a:fillRect")
        spPr = _sub(pic, "p:spPr")
        xf = _sub(spPr, "a:xfrm")
        _sub(xf, "a:off", x=str(int(x)), y=str(int(y)))
        _sub(xf, "a:ext", cx=str(max(1, int(width))), cy=str(max(1, int(height))))
        _sub(_sub(spPr, "a:prstGeom", prst="rect"), "a:avLst")
        sh = Shape(pic, self._slide)
        self.append(sh)
        return sh

    def add_table(self, rows: int, cols: int, x: int, y: int, w: int, h: int) -> Shape:
        sid = self._next_id()
        gf = _sub(self._spTree, "p:graphicFrame")
        nv = _sub(gf, "p:nvGraphicFramePr")
        _sub(nv, "p:cNvPr", id=str(sid), name=f"Table {sid}")
        _sub(_sub(nv, "p:cNvGraphicFramePr"), "a:graphicFrameLocks", noGrp="1")
        _sub(nv, "p:nvPr")
        xf = _sub(gf, "p:xfrm")
        _sub(xf, "a:off", x=str(int(x)), y=str(int(y)))
        _sub(xf, "a:ext", cx=str(max(1, int(w))), cy=str(max(1, int(h))))
        gr = _sub(gf, "a:graphic")
        gd = _sub(gr, "a:graphicData", uri="http://schemas.openxmlformats.org/drawingml/2006/table")
        tbl = _sub(gd, "a:tbl")
        _sub(tbl, "a:tblPr", firstRow="1", bandRow="1")
        grid = _sub(tbl, "a:tblGrid")
        cw = max(1, int(w // max(1, cols)))
        rh = max(1, int(h // max(1, rows)))
        for _ in range(cols):
            _sub(grid, "a:gridCol", w=str(cw))
        for _ in range(rows):
            tr = _sub(tbl, "a:tr", h=str(rh))
            for _ in range(cols):
                tc = _sub(tr, "a:tc")
                tx = _sub(tc, "a:txBody")
                _sub(tx, "a:bodyPr")
                _sub(tx, "a:lstStyle")
                _sub(tx, "a:p")
                _sub(tc, "a:tcPr")
        sh = Shape(gf, self._slide)
        self.append(sh)
        return sh

    def add_chart(self, chart_type: Any, x: int, y: int, w: int, h: int, chart_data: Any) -> Shape:
        pkg: Package = self._slide._pkg
        cnum = pkg.next_part_num("ppt/charts/chart", ".xml")
        cpart = f"ppt/charts/chart{cnum}.xml"
        pkg.ensure_override(cpart, CT_CHART)

        cs = etree.Element(qn("c:chartSpace"), nsmap=NSMAP_C)
        _sub(cs, "c:date1904", val="0")
        _sub(cs, "c:lang", val="en-US")
        _sub(cs, "c:roundedCorners", val="0")
        ch = _sub(cs, "c:chart")
        _sub(ch, "c:autoTitleDeleted", val="0")
        pa = _sub(ch, "c:plotArea")
        _sub(pa, "c:layout")

        cat_ax_id = "100001"
        val_ax_id = "100002"
        if chart_type == XL_CHART_TYPE.XY_SCATTER:
            plot = _sub(pa, "c:scatterChart")
            _sub(plot, "c:scatterStyle", val="lineMarker")
            for idx, s in enumerate(chart_data.series_list):
                ser = _sub(plot, "c:ser")
                _sub(ser, "c:idx", val=str(idx))
                _sub(ser, "c:order", val=str(idx))
                _sub(_sub(ser, "c:tx"), "c:v").text = s.name
                xval = _sub(_sub(ser, "c:xVal"), "c:numRef")
                _sub(xval, "c:f").text = f"Sheet1!$A$2:$A${len(s.points)+1}"
                xc = _sub(xval, "c:numCache")
                _sub(xc, "c:formatCode").text = chart_data.number_format
                _sub(xc, "c:ptCount", val=str(len(s.points)))
                for pi, (xv, _) in enumerate(s.points):
                    _sub(_sub(xc, "c:pt", idx=str(pi)), "c:v").text = str(xv)
                yval = _sub(_sub(ser, "c:yVal"), "c:numRef")
                _sub(yval, "c:f").text = f"Sheet1!$B$2:$B${len(s.points)+1}"
                yc = _sub(yval, "c:numCache")
                _sub(yc, "c:formatCode").text = chart_data.number_format
                _sub(yc, "c:ptCount", val=str(len(s.points)))
                for pi, (_, yv) in enumerate(s.points):
                    _sub(_sub(yc, "c:pt", idx=str(pi)), "c:v").text = str(yv)
            _sub(plot, "c:axId", val=cat_ax_id)
            _sub(plot, "c:axId", val=val_ax_id)
            # X valAx and Y valAx
            for aid, cross_id, pos, cross in ((cat_ax_id, val_ax_id, "b", "min"), (val_ax_id, cat_ax_id, "l", "autoZero")):
                ax = _sub(pa, "c:valAx")
                _sub(ax, "c:axId", val=aid)
                _sub(_sub(ax, "c:scaling"), "c:orientation", val="minMax")
                _sub(ax, "c:delete", val="0")
                _sub(ax, "c:axPos", val=pos)
                _sub(ax, "c:majorGridlines")
                _sub(ax, "c:crossAx", val=cross_id)
                _sub(ax, "c:crosses", val=cross)
        else:
            if chart_type == XL_CHART_TYPE.LINE_MARKERS:
                plot = _sub(pa, "c:lineChart")
                _sub(plot, "c:grouping", val="standard")
            elif chart_type == XL_CHART_TYPE.BAR_CLUSTERED:
                plot = _sub(pa, "c:barChart")
                _sub(plot, "c:barDir", val="bar")
                _sub(plot, "c:grouping", val="clustered")
            elif chart_type == XL_CHART_TYPE.BAR_STACKED:
                plot = _sub(pa, "c:barChart")
                _sub(plot, "c:barDir", val="bar")
                _sub(plot, "c:grouping", val="stacked")
                _sub(plot, "c:overlap", val="100")
            elif chart_type == XL_CHART_TYPE.COLUMN_STACKED:
                plot = _sub(pa, "c:barChart")
                _sub(plot, "c:barDir", val="col")
                _sub(plot, "c:grouping", val="stacked")
                _sub(plot, "c:overlap", val="100")
            else:
                plot = _sub(pa, "c:barChart")
                _sub(plot, "c:barDir", val="col")
                _sub(plot, "c:grouping", val="clustered")

            cats = chart_data.categories
            for idx, (sname, vals) in enumerate(chart_data.series_list):
                ser = _sub(plot, "c:ser")
                _sub(ser, "c:idx", val=str(idx))
                _sub(ser, "c:order", val=str(idx))
                _sub(_sub(ser, "c:tx"), "c:v").text = sname
                cat = _sub(_sub(ser, "c:cat"), "c:strRef")
                _sub(cat, "c:f").text = f"Sheet1!$A$2:$A${len(cats)+1}"
                sc = _sub(cat, "c:strCache")
                _sub(sc, "c:ptCount", val=str(len(cats)))
                for ci, cname in enumerate(cats):
                    _sub(_sub(sc, "c:pt", idx=str(ci)), "c:v").text = str(cname)
                val = _sub(_sub(ser, "c:val"), "c:numRef")
                _sub(val, "c:f").text = f"Sheet1!$B$2:$B${len(vals)+1}"
                nc = _sub(val, "c:numCache")
                _sub(nc, "c:formatCode").text = chart_data.number_format
                _sub(nc, "c:ptCount", val=str(len(vals)))
                for vi, v in enumerate(vals):
                    _sub(_sub(nc, "c:pt", idx=str(vi)), "c:v").text = str(v)

            _sub(plot, "c:axId", val=cat_ax_id)
            _sub(plot, "c:axId", val=val_ax_id)
            cax = _sub(pa, "c:catAx")
            _sub(cax, "c:axId", val=cat_ax_id)
            _sub(_sub(cax, "c:scaling"), "c:orientation", val="minMax")
            _sub(cax, "c:delete", val="0")
            horizontal_bar = chart_type in (XL_CHART_TYPE.BAR_CLUSTERED, XL_CHART_TYPE.BAR_STACKED)
            _sub(cax, "c:axPos", val="l" if horizontal_bar else "b")
            _sub(cax, "c:crossAx", val=val_ax_id)
            _sub(cax, "c:crosses", val="autoZero")

            vax = _sub(pa, "c:valAx")
            _sub(vax, "c:axId", val=val_ax_id)
            _sub(_sub(vax, "c:scaling"), "c:orientation", val="minMax")
            _sub(vax, "c:delete", val="0")
            _sub(vax, "c:axPos", val="b" if horizontal_bar else "l")
            _sub(vax, "c:majorGridlines")
            _sub(vax, "c:crossAx", val=cat_ax_id)
            _sub(vax, "c:crosses", val="autoZero")

        _sub(ch, "c:plotVisOnly", val="1")
        pkg.set_xml(cpart, cs)
        rid = pkg.add_rel(self._slide._partname, REL_CHART, cpart)

        sid = self._next_id()
        gf = _sub(self._spTree, "p:graphicFrame")
        nv = _sub(gf, "p:nvGraphicFramePr")
        _sub(nv, "p:cNvPr", id=str(sid), name=f"Chart {sid}")
        _sub(nv, "p:cNvGraphicFramePr")
        _sub(nv, "p:nvPr")
        xf = _sub(gf, "p:xfrm")
        _sub(xf, "a:off", x=str(int(x)), y=str(int(y)))
        _sub(xf, "a:ext", cx=str(max(1, int(w))), cy=str(max(1, int(h))))
        gr = _sub(gf, "a:graphic")
        gd = _sub(gr, "a:graphicData", uri="http://schemas.openxmlformats.org/drawingml/2006/chart")
        cel = _sub(gd, "c:chart")
        cel.set(qn("r:id"), rid)

        sh = Shape(gf, self._slide)
        self.append(sh)
        return sh


# ---------------------------------------------------------------------------
# NotesSlide, SlideLayout, SlideMaster, Slide
# ---------------------------------------------------------------------------

class NotesSlide:
    def __init__(self, pkg: Package, partname: str):
        self._pkg = pkg
        self._partname = partname
        self._el = pkg.get_xml(partname)

    @property
    def notes_text_frame(self) -> Optional[TextFrame]:
        spTree = self._el.find(".//" + qn("p:spTree"))
        if spTree is None:
            return None
        for sp in spTree.findall(qn("p:sp")):
            ph = sp.find(".//" + qn("p:ph"))
            if ph is not None and ph.get("type") == "body":
                return Shape(sp).text_frame
        for sp in spTree.findall(qn("p:sp")):
            if sp.find(qn("p:txBody")) is not None:
                return Shape(sp).text_frame
        return None


class SlideLayout:
    def __init__(self, pkg: Package, partname: str, master: Optional["SlideMaster"] = None):
        self._pkg = pkg
        self._partname = partname
        self.part = _PartProxy(pkg, partname)
        self._el = pkg.get_xml(partname)
        self.slide_master = master

    @property
    def name(self) -> str:
        cSld = self._el.find(qn("p:cSld"))
        return cSld.get("name", Path(self._partname).stem) if cSld is not None else Path(self._partname).stem

    @property
    def placeholders(self) -> List[Shape]:
        spTree = self._el.find(".//" + qn("p:spTree"))
        if spTree is None:
            return []
        return [sh for sh in _ShapeCollection(spTree, None) if sh.is_placeholder]


class SlideMaster:
    def __init__(self, pkg: Package, partname: str):
        self._pkg = pkg
        self._partname = partname
        self.part = _PartProxy(pkg, partname)
        self._el = pkg.get_xml(partname)

    @property
    def slide_layouts(self) -> List[SlideLayout]:
        out = []
        rels = self._pkg.rel_targets(self._partname)
        sll = self._el.find(qn("p:sldLayoutIdLst"))
        if sll is not None:
            for item in sll.findall(qn("p:sldLayoutId")):
                rid = item.get(qn("r:id"))
                if rid in rels:
                    out.append(SlideLayout(self._pkg, rels[rid][1], self))
        return out

    @property
    def placeholders(self) -> List[Shape]:
        spTree = self._el.find(".//" + qn("p:spTree"))
        if spTree is None:
            return []
        return [sh for sh in _ShapeCollection(spTree, None) if sh.is_placeholder]


class Slide:
    def __init__(self, pkg: Package, partname: str, slide_id: int, prs: "Presentation"):
        self._pkg = pkg
        self._partname = partname
        self.part = _PartProxy(pkg, partname)
        self.slide_id = slide_id
        self._prs = prs
        self._el = pkg.get_xml(partname)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Slide) and self._partname == other._partname and self.slide_id == other.slide_id

    def __hash__(self) -> int:
        return hash((self._partname, self.slide_id))

    @property
    def slide_layout(self) -> SlideLayout:
        for _, (rtype, target) in self._pkg.rel_targets(self._partname).items():
            if rtype == REL_LAYOUT:
                for m in self._prs.slide_masters:
                    for ly in m.slide_layouts:
                        if ly._partname == target:
                            return ly
                return SlideLayout(self._pkg, target, self._prs.slide_masters[0] if self._prs.slide_masters else None)
        return self._prs.slide_masters[0].slide_layouts[0]

    @property
    def shapes(self) -> _ShapeCollection:
        spTree = self._el.find(".//" + qn("p:spTree"))
        return _ShapeCollection(spTree, self)

    @property
    def placeholders(self) -> List[Shape]:
        return [sh for sh in self.shapes if sh.is_placeholder]

    @property
    def has_notes_slide(self) -> bool:
        return any(rt == REL_NOTES for rt, _ in self._pkg.rel_targets(self._partname).values())

    @property
    def notes_slide(self) -> NotesSlide:
        for _, (rt, target) in self._pkg.rel_targets(self._partname).items():
            if rt == REL_NOTES:
                return NotesSlide(self._pkg, target)
        nnum = self._pkg.next_part_num("ppt/notesSlides/notesSlide", ".xml")
        npart = f"ppt/notesSlides/notesSlide{nnum}.xml"
        self._pkg.ensure_override(npart, CT_NOTES)
        ns = etree.Element(qn("p:notes"), nsmap=NSMAP_P)
        cSld = _sub(ns, "p:cSld")
        spTree = _sub(cSld, "p:spTree")
        nvg = _sub(spTree, "p:nvGrpSpPr")
        _sub(nvg, "p:cNvPr", id="1", name="")
        _sub(nvg, "p:cNvGrpSpPr")
        _sub(nvg, "p:nvPr")
        grp = _sub(spTree, "p:grpSpPr")
        xf = _sub(grp, "a:xfrm")
        _sub(xf, "a:off", x="0", y="0")
        _sub(xf, "a:ext", cx="0", cy="0")
        _sub(xf, "a:chOff", x="0", y="0")
        _sub(xf, "a:chExt", cx="0", cy="0")
        sp = _sub(spTree, "p:sp")
        nv = _sub(sp, "p:nvSpPr")
        _sub(nv, "p:cNvPr", id="2", name="Notes Placeholder 1")
        _sub(_sub(nv, "p:cNvSpPr"), "a:spLocks", noGrp="1")
        _sub(_sub(nv, "p:nvPr"), "p:ph", type="body", idx="1")
        tx = _sub(sp, "p:txBody")
        _sub(tx, "a:bodyPr")
        _sub(tx, "a:lstStyle")
        _sub(tx, "a:p")
        self._pkg.set_xml(npart, ns)
        self._pkg.add_rel(npart, REL_SLIDE, self._partname)
        self._pkg.add_rel(self._partname, REL_NOTES, npart)
        return NotesSlide(self._pkg, npart)


class _SldIdProxy:
    def __init__(self, el: etree._Element):
        self._el = el

    @property
    def rId(self) -> str:
        return self._el.get(qn("r:id"), "")


class _SldIdLstProxy:
    def __init__(self, pres_el: etree._Element):
        self._pres = pres_el

    def _lst(self) -> etree._Element:
        lst = self._pres.find(qn("p:sldIdLst"))
        if lst is None:
            lst = _sub(self._pres, "p:sldIdLst")
        return lst

    def __iter__(self):
        return iter(_SldIdProxy(el) for el in self._lst().findall(qn("p:sldId")))

    def __len__(self) -> int:
        return len(self._lst().findall(qn("p:sldId")))

    def __getitem__(self, idx: int) -> _SldIdProxy:
        return _SldIdProxy(self._lst().findall(qn("p:sldId"))[idx])

    def remove(self, item: _SldIdProxy) -> None:
        self._lst().remove(item._el)

    def clear(self) -> None:
        lst = self._lst()
        for c in list(lst):
            lst.remove(c)

    def append(self, item: _SldIdProxy) -> None:
        self._lst().append(item._el)


class _SlideList:
    def __init__(self, prs: "Presentation"):
        self._prs = prs
        self._sldIdLst = _SldIdLstProxy(prs._pres)

    def _items(self) -> List[Slide]:
        rels = self._prs._pkg.rel_targets("ppt/presentation.xml")
        out = []
        for sid in self._sldIdLst:
            rid = sid.rId
            if rid in rels:
                out.append(Slide(self._prs._pkg, rels[rid][1], int(sid._el.get("id", "256")), self._prs))
        return out

    def __len__(self) -> int:
        return len(self._items())

    def __iter__(self):
        return iter(self._items())

    def __getitem__(self, idx: int) -> Slide:
        return self._items()[idx]

    def add_slide(self, layout: SlideLayout) -> Slide:
        pkg = self._prs._pkg
        snum = pkg.next_part_num("ppt/slides/slide", ".xml")
        spart = f"ppt/slides/slide{snum}.xml"
        pkg.ensure_override(spart, CT_SLIDE)

        sld = etree.Element(qn("p:sld"), nsmap=NSMAP_P)
        cSld = _sub(sld, "p:cSld")
        spTree = _sub(cSld, "p:spTree")
        nvg = _sub(spTree, "p:nvGrpSpPr")
        _sub(nvg, "p:cNvPr", id="1", name="")
        _sub(nvg, "p:cNvGrpSpPr")
        _sub(nvg, "p:nvPr")
        grp = _sub(spTree, "p:grpSpPr")
        xf = _sub(grp, "a:xfrm")
        _sub(xf, "a:off", x="0", y="0")
        _sub(xf, "a:ext", cx="0", cy="0")
        _sub(xf, "a:chOff", x="0", y="0")
        _sub(xf, "a:chExt", cx="0", cy="0")

        # Copy placeholders from layout
        for ph_sh in layout.placeholders:
            sp_copy = copy.deepcopy(ph_sh._el)
            tx = sp_copy.find(qn("p:txBody"))
            if tx is not None:
                for p in list(tx.findall(qn("a:p"))):
                    tx.remove(p)
                _sub(tx, "a:p")
            spTree.append(sp_copy)

        pkg.set_xml(spart, sld)
        pkg.add_rel(spart, REL_LAYOUT, layout._partname)
        rid = pkg.add_rel("ppt/presentation.xml", REL_SLIDE, spart)

        lst = self._sldIdLst._lst()
        used_ids = {int(el.get("id", "256")) for el in lst.findall(qn("p:sldId"))}
        new_id = max(used_ids | {255}) + 1
        sid_el = _sub(lst, "p:sldId", id=str(new_id))
        sid_el.set(qn("r:id"), rid)
        return Slide(pkg, spart, new_id, self._prs)


# ---------------------------------------------------------------------------
# Default Blank 16:9 Package Builder & Presentation
# ---------------------------------------------------------------------------

def _build_default_package() -> Package:
    pkg = Package()
    pkg.ct_el = etree.Element(f"{{{NS_CT}}}Types", nsmap={None: NS_CT})
    etree.SubElement(pkg.ct_el, f"{{{NS_CT}}}Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
    etree.SubElement(pkg.ct_el, f"{{{NS_CT}}}Default", Extension="xml", ContentType="application/xml")
    pkg.ensure_override("ppt/presentation.xml", CT_PPTX)
    pkg.ensure_override("ppt/slideMasters/slideMaster1.xml", CT_MASTER)
    pkg.ensure_override("ppt/theme/theme1.xml", CT_THEME)

    root_rels = etree.Element(f"{{{NS_REL}}}Relationships", nsmap={None: NS_REL})
    etree.SubElement(root_rels, f"{{{NS_REL}}}Relationship", Id="rId1", Type=REL_OFFICE, Target="ppt/presentation.xml")
    pkg.set_xml("_rels/.rels", root_rels)

    # Theme
    theme = etree.Element(qn("a:theme"), nsmap={"a": NS_A}, name="Office Theme")
    te = _sub(theme, "a:themeElements")
    cs = _sub(te, "a:clrScheme", name="Office")
    for cname, hexv in (
        ("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "1F2937"), ("lt2", "F3F4F6"),
        ("accent1", "1D4ED8"), ("accent2", "0EA5E9"), ("accent3", "10B981"),
        ("accent4", "F59E0B"), ("accent5", "6366F1"), ("accent6", "EC4899"),
        ("hlink", "0563C1"), ("folHlink", "954F72"),
    ):
        _sub(_sub(cs, f"a:{cname}"), "a:srgbClr", val=hexv)
    fs = _sub(te, "a:fontScheme", name="Office")
    for mtag in ("a:majorFont", "a:minorFont"):
        fnode = _sub(fs, mtag)
        _sub(fnode, "a:latin", typeface="Calibri")
        _sub(fnode, "a:ea", typeface="")
        _sub(fnode, "a:cs", typeface="")
    fmt = _sub(te, "a:fmtScheme", name="Office")
    _sub(_sub(_sub(fmt, "a:fillStyleLst"), "a:solidFill"), "a:schemeClr", val="phClr")
    _sub(_sub(_sub(_sub(fmt, "a:lnStyleLst"), "a:ln", w="9525"), "a:solidFill"), "a:schemeClr", val="phClr")
    _sub(_sub(_sub(fmt, "a:effectStyleLst"), "a:effectStyle"), "a:effectLst")
    _sub(_sub(_sub(fmt, "a:bgFillStyleLst"), "a:solidFill"), "a:schemeClr", val="phClr")
    pkg.set_xml("ppt/theme/theme1.xml", theme)

    # Master
    master = etree.Element(qn("p:sldMaster"), nsmap=NSMAP_P)
    mcSld = _sub(master, "p:cSld")
    mspTree = _sub(mcSld, "p:spTree")
    mnv = _sub(mspTree, "p:nvGrpSpPr")
    _sub(mnv, "p:cNvPr", id="1", name="")
    _sub(mnv, "p:cNvGrpSpPr")
    _sub(mnv, "p:nvPr")
    mgrp = _sub(mspTree, "p:grpSpPr")
    mxf = _sub(mgrp, "a:xfrm")
    _sub(mxf, "a:off", x="0", y="0")
    _sub(mxf, "a:ext", cx="0", cy="0")
    _sub(mxf, "a:chOff", x="0", y="0")
    _sub(mxf, "a:chExt", cx="0", cy="0")
    _sub(master, "p:clrMap", bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2", accent1="accent1", accent2="accent2", accent3="accent3", accent4="accent4", accent5="accent5", accent6="accent6", hlink="hlink", folHlink="folHlink")
    msll = _sub(master, "p:sldLayoutIdLst")

    # Standard 7 layouts (Title Slide, Title and Content, Section Header, Two Content, Comparison, Title Only, Blank)
    layouts_spec = [
        ("Title Slide", "title", [("Title 1", "ctrTitle", 0, 0.75, 2.1, 8.5, 1.4), ("Subtitle 2", "subTitle", 1, 1.0, 3.7, 8.0, 1.8)]),
        ("Title and Content", "obj", [("Title 1", "title", 0, 0.5, 0.32, 9.0, 1.0), ("Content Placeholder 2", "body", 1, 0.5, 1.35, 9.0, 5.55)]),
        ("Section Header", "secHead", [("Title 1", "title", 0, 0.6, 2.5, 8.8, 1.2), ("Text Placeholder 2", "body", 1, 0.6, 3.8, 8.8, 1.2)]),
        ("Two Content", "twoObj", [("Title 1", "title", 0, 0.5, 0.32, 9.0, 1.0), ("Content Placeholder 2", "body", 1, 0.5, 1.35, 4.35, 5.55), ("Content Placeholder 3", "body", 2, 5.15, 1.35, 4.35, 5.55)]),
        ("Comparison", "twoTxTwoObj", [("Title 1", "title", 0, 0.5, 0.32, 9.0, 1.0), ("Text Placeholder 2", "body", 1, 0.5, 1.35, 4.35, 0.5), ("Content Placeholder 3", "body", 2, 0.5, 1.95, 4.35, 4.95), ("Text Placeholder 4", "body", 3, 5.15, 1.35, 4.35, 0.5), ("Content Placeholder 5", "body", 4, 5.15, 1.95, 4.35, 4.95)]),
        ("Title Only", "titleOnly", [("Title 1", "title", 0, 0.5, 0.32, 9.0, 1.0)]),
        ("Blank", "blank", []),
    ]
    for li, (lname, ltype, phs) in enumerate(layouts_spec, start=1):
        lpart = f"ppt/slideLayouts/slideLayout{li}.xml"
        pkg.ensure_override(lpart, CT_LAYOUT)
        ly = etree.Element(qn("p:sldLayout"), nsmap=NSMAP_P, type=ltype, preserve="1")
        lc = _sub(ly, "p:cSld", name=lname)
        lsp = _sub(lc, "p:spTree")
        lnv = _sub(lsp, "p:nvGrpSpPr")
        _sub(lnv, "p:cNvPr", id="1", name="")
        _sub(lnv, "p:cNvGrpSpPr")
        _sub(lnv, "p:nvPr")
        lgrp = _sub(lsp, "p:grpSpPr")
        lxf = _sub(lgrp, "a:xfrm")
        _sub(lxf, "a:off", x="0", y="0")
        _sub(lxf, "a:ext", cx="0", cy="0")
        _sub(lxf, "a:chOff", x="0", y="0")
        _sub(lxf, "a:chExt", cx="0", cy="0")
        for pid, (pname, ptype, pidx, px, py, pw, ph) in enumerate(phs, start=2):
            sp = _sub(lsp, "p:sp")
            nv = _sub(sp, "p:nvSpPr")
            _sub(nv, "p:cNvPr", id=str(pid), name=pname)
            _sub(_sub(nv, "p:cNvSpPr"), "a:spLocks", noGrp="1")
            _sub(_sub(nv, "p:nvPr"), "p:ph", type=ptype, idx=str(pidx))
            spPr = _sub(sp, "p:spPr")
            xf = _sub(spPr, "a:xfrm")
            _sub(xf, "a:off", x=str(Inches(px)), y=str(Inches(py)))
            _sub(xf, "a:ext", cx=str(Inches(pw)), cy=str(Inches(ph)))
            _sub(_sub(spPr, "a:prstGeom", prst="rect"), "a:avLst")
            tx = _sub(sp, "p:txBody")
            _sub(tx, "a:bodyPr")
            _sub(tx, "a:lstStyle")
            _sub(tx, "a:p")
        pkg.set_xml(lpart, ly)
        pkg.add_rel(lpart, REL_MASTER, "ppt/slideMasters/slideMaster1.xml")
        rid = pkg.add_rel("ppt/slideMasters/slideMaster1.xml", REL_LAYOUT, lpart)
        lid = _sub(msll, "p:sldLayoutId", id=str(2147483648 + li))
        lid.set(qn("r:id"), rid)

    pkg.set_xml("ppt/slideMasters/slideMaster1.xml", master)
    pkg.add_rel("ppt/slideMasters/slideMaster1.xml", REL_THEME, "ppt/theme/theme1.xml")

    pres = etree.Element(qn("p:presentation"), nsmap=NSMAP_P)
    sml = _sub(pres, "p:sldMasterIdLst")
    mrid = pkg.add_rel("ppt/presentation.xml", REL_MASTER, "ppt/slideMasters/slideMaster1.xml")
    smid = _sub(sml, "p:sldMasterId", id="2147483648")
    smid.set(qn("r:id"), mrid)
    _sub(pres, "p:sldIdLst")
    _sub(pres, "p:sldSz", cx=str(Inches(10.0)), cy=str(Inches(7.5)))
    _sub(pres, "p:notesSz", cx="6858000", cy="9144000")
    pkg.set_xml("ppt/presentation.xml", pres)
    pkg.add_rel("ppt/presentation.xml", REL_THEME, "ppt/theme/theme1.xml")
    return pkg


class Presentation:
    def __init__(self, path: Optional[Any] = None):
        if path is None:
            self._pkg = _build_default_package()
        else:
            self._pkg = Package.open(path)
        self._pres = self._pkg.get_xml("ppt/presentation.xml")
        self.part = _PartProxy(self._pkg, "ppt/presentation.xml")
        self.slides = _SlideList(self)

    @property
    def slide_width(self) -> int:
        sz = self._pres.find(qn("p:sldSz"))
        return int(sz.get("cx", Inches(13.333))) if sz is not None else Inches(13.333)

    @slide_width.setter
    def slide_width(self, val: int) -> None:
        sz = self._pres.find(qn("p:sldSz"))
        if sz is None:
            sz = _sub(self._pres, "p:sldSz")
        sz.set("cx", str(int(val)))

    @property
    def slide_height(self) -> int:
        sz = self._pres.find(qn("p:sldSz"))
        return int(sz.get("cy", Inches(7.5))) if sz is not None else Inches(7.5)

    @slide_height.setter
    def slide_height(self, val: int) -> None:
        sz = self._pres.find(qn("p:sldSz"))
        if sz is None:
            sz = _sub(self._pres, "p:sldSz")
        sz.set("cy", str(int(val)))

    @property
    def slide_masters(self) -> List[SlideMaster]:
        rels = self._pkg.rel_targets("ppt/presentation.xml")
        sml = self._pres.find(qn("p:sldMasterIdLst"))
        out = []
        if sml is not None:
            for item in sml.findall(qn("p:sldMasterId")):
                rid = item.get(qn("r:id"))
                if rid in rels:
                    out.append(SlideMaster(self._pkg, rels[rid][1]))
        return out

    @property
    def slide_layouts(self) -> List[SlideLayout]:
        return self.slide_masters[0].slide_layouts if self.slide_masters else []

    def save(self, path_or_file: Any) -> None:
        self._pkg.save(path_or_file)
