#!/usr/bin/env python3
"""Export a static graphical-abstract SVG to one editable PowerPoint slide.

Pure lxml + zipfile OOXML implementation — zero python-pptx dependency.
Supports native editable shapes, connectors with arrow/inhibition markers,
dashed strokes, linear gradients, custom Bézier paths, text/tspan runs,
and embedded base64 PNG/JPEG images.
"""
from __future__ import annotations

import argparse
import base64
from functools import lru_cache
from io import BytesIO
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import zipfile

from lxml import etree as ET
from PIL import Image, ImageColor, ImageFont


EMU_PER_INCH = 914400
EMU_PER_PT = 12700
DRAW = 1000  # local freeform units per viewBox unit

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_DCTERMS = "http://purl.org/dc/terms/"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"
NS_EP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"

NSMAP_P = {"p": NS_P, "a": NS_A, "r": NS_R}

NUMBER = r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
STYLE = set(
    "fill stroke color stroke-width fill-opacity stroke-opacity opacity "
    "stroke-linecap stroke-linejoin stroke-dasharray fill-rule text-anchor "
    "dominant-baseline alignment-baseline font-family font-size "
    "font-weight font-style display visibility marker-start marker-end".split()
)
ATTRS = {
    "svg": {"viewBox", "width", "height", "version", "role", "preserveAspectRatio", "xmlns", "style"},
    "g": set(),
    "rect": {"x", "y", "width", "height", "rx", "ry"},
    "circle": {"cx", "cy", "r"},
    "ellipse": {"cx", "cy", "rx", "ry"},
    "line": {"x1", "y1", "x2", "y2"},
    "path": {"d"},
    "polygon": {"points"},
    "polyline": {"points"},
    "text": {"x", "y", "dx", "dy"},
    "image": {"x", "y", "width", "height", "href", "preserveAspectRatio"},
}
DEFAULTS = {
    "fill": "#000000",
    "stroke": "none",
    "stroke-width": "1",
    "color": "#000000",
    "font-family": "Arial",
    "font-size": "16",
    "text-anchor": "start",
}

_PREFIX_NS = {
    "a": NS_A,
    "p": NS_P,
    "r": NS_R,
    "cp": NS_CP,
    "dc": NS_DC,
    "dcterms": NS_DCTERMS,
    "xsi": NS_XSI,
}


def qn(tag: str) -> str:
    if ":" in tag:
        prefix, name = tag.split(":", 1)
        if prefix in _PREFIX_NS:
            return f"{{{_PREFIX_NS[prefix]}}}{name}"
    return tag


def xml(tag: str, parent=None, **attrs):
    qtag = qn(tag)
    node = ET.Element(qtag) if parent is None else ET.SubElement(parent, qtag)
    for key, value in attrs.items():
        node.set(qn(key), str(value))
    return node


def local(name: str) -> str:
    if not isinstance(name, str):
        return ""
    return name.rsplit("}", 1)[-1]


def length(value) -> float:
    value = str(value).strip()
    match = re.fullmatch(f"({NUMBER})(px|pt|mm|cm|in)?", value)
    if not match:
        raise ValueError(f"Unsupported SVG length {value!r}; use a number or absolute length.")
    return (
        float(match[1])
        * {None: 1, "px": 1, "pt": 96 / 72, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96}[
            match[2]
        ]
    )


def fraction(value) -> float:
    v = str(value).strip()
    return float(v[:-1]) / 100 if v.endswith("%") else float(v)


def color(value: str) -> str:
    try:
        rgb = ImageColor.getrgb(value.strip())
    except ValueError as exc:
        raise ValueError(f"Unsupported SVG color {value!r}. Use RGB or hex.") from exc
    if len(rgb) == 4:
        rgb = rgb[:3]
    if len(rgb) != 3:
        raise ValueError("Use fill-opacity or stroke-opacity for alpha.")
    return "".join(f"{n:02X}" for n in rgb)


def style(node) -> dict[str, str]:
    decls = {}
    for part in node.get("style", "").split(";"):
        if not part.strip():
            continue
        key, sep, value = part.partition(":")
        if not sep:
            raise ValueError("Malformed inline style.")
        decls[key.strip()] = value.strip()
    return decls


def xy_tokens(value: str) -> list[str]:
    tokens = re.findall(f"[A-Za-z]|{NUMBER}", value)
    if re.sub(rf"[A-Za-z]|{NUMBER}|[\s,]", "", value):
        raise ValueError(f"Unrecognized path or points characters in {value[:60]!r}.")
    return tokens


def transform(parent: tuple[float, float, float], value: str | None, allow_rotate: bool = False) -> tuple[float, float, float]:
    scale, ox, oy = parent
    if not value:
        return parent
    for chunk in re.finditer(r"\s*(translate|scale|rotate)\s*\(([^)]*)\)\s*,?\s*|.", value):
        kind, args = chunk.groups()
        if not kind:
            raise ValueError(
                "Unsupported transform. Flatten rotation, skew, matrix, or nonuniform scaling."
            )
        if kind == "rotate":
            if not allow_rotate:
                raise ValueError(
                    "Unsupported transform. Flatten rotation, skew, matrix, or nonuniform scaling."
                )
            continue
        nums = [length(x) for x in re.split(r"[\s,]+", args.strip()) if x]
        if not 1 <= len(nums) <= 2:
            raise ValueError(f"Invalid {kind} transform.")
        if kind == "translate":
            ox += nums[0] * scale
            oy += (nums[1] if len(nums) == 2 else 0) * scale
        else:
            if nums[0] <= 0 or (len(nums) == 2 and nums[0] != nums[1]):
                raise ValueError("Only positive uniform scales are supported.")
            scale *= nums[0]
    return scale, ox, oy


def extract_rotate(value: str | None) -> tuple[float, float, float] | None:
    if not value:
        return None
    m = re.search(r"rotate\s*\(([^)]*)\)", value)
    if not m:
        return None
    nums = [float(x) for x in re.split(r"[\s,]+", m.group(1).strip()) if x]
    if len(nums) == 1:
        return nums[0], 0.0, 0.0
    if len(nums) == 3:
        return nums[0], nums[1], nums[2]
    raise ValueError("Invalid rotate transform.")


def path_commands(value: str):
    """Expand repeated and relative commands to absolute DrawingML points."""
    tokens = xy_tokens(value)
    result, command = [], None
    x = y = sx = sy = 0.0
    index = 0
    previous, ctrl = "", (0.0, 0.0)
    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index]
            index += 1
        if not command:
            raise ValueError("Invalid SVG path command.")
        op = command.upper()
        if not result and op != "M":
            raise ValueError("SVG path must begin with M.")
        if op == "Z":
            result.append(("close", []))
            x, y = sx, sy
            command, previous = None, op
            continue
        counts = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "T": 2, "C": 6, "S": 4}
        if op not in counts:
            raise ValueError(
                f"Path command {op!r} is unsupported; convert elliptical arcs to cubic Béziers."
            )
        end = index + counts[op]
        if end > len(tokens) or any(t.isalpha() for t in tokens[index:end]):
            raise ValueError(f"Incomplete {op} path command.")
        values = [float(t) for t in tokens[index:end]]
        index = end
        relative = command.islower()
        if op == "H":
            pts = [(values[0] + (x if relative else 0), y)]
        elif op == "V":
            pts = [(x, values[0] + (y if relative else 0))]
        else:
            pts = [
                (values[i] + (x if relative else 0), values[i + 1] + (y if relative else 0))
                for i in range(0, len(values), 2)
            ]
        if op in ("T", "S"):
            related = ("T", "Q") if op == "T" else ("S", "C")
            pts.insert(0, (2 * x - ctrl[0], 2 * y - ctrl[1]) if previous in related else (x, y))
        draw = {
            "M": "moveTo",
            "L": "lnTo",
            "H": "lnTo",
            "V": "lnTo",
            "Q": "quadBezTo",
            "T": "quadBezTo",
            "C": "cubicBezTo",
            "S": "cubicBezTo",
        }[op]
        result.append((draw, pts))
        x, y = pts[-1]
        if len(pts) > 1:
            ctrl = pts[-2]
        if op == "M":
            sx, sy = x, y
            command = "l" if relative else "L"
        previous = op
    return result


def rgb_node(parent, rgb: str, opacity: float):
    node = xml("a:srgbClr", parent, val=rgb)
    if opacity != 1:
        xml("a:alpha", node, val=round(max(0, min(1, opacity)) * 100000))
    return node


def gradient_fill(grad, w: float, h: float, opacity: float):
    """Map the SVG bounding-box projection to DrawingML's physical angle and full extents."""
    if grad.get("gradientUnits", "objectBoundingBox") != "objectBoundingBox":
        raise ValueError("Use objectBoundingBox for linear gradients.")
    if (
        set(grad.attrib) - {"id", "x1", "x2", "y1", "y2", "gradientUnits", "spreadMethod"}
        or grad.get("spreadMethod", "pad") != "pad"
    ):
        raise ValueError("Expand gradient inheritance/transforms and use pad spread.")
    x1, y1, x2, y2 = (
        fraction(grad.get(k, v))
        for k, v in (("x1", "0"), ("y1", "0"), ("x2", "1"), ("y2", "0"))
    )
    dx, dy = x2 - x1, y2 - y1
    norm = dx * dx + dy * dy
    if not norm or w <= 0 or h <= 0:
        raise ValueError("A linear gradient needs a measurable bounding box and direction.")
    stops = []
    for node in grad:
        if local(node.tag) != "stop":
            raise ValueError("Use explicit linear-gradient stops.")
        props = {**node.attrib, **style(node)}
        if set(props) - {"id", "offset", "stop-color", "stop-opacity", "style"}:
            raise ValueError("Unsupported gradient-stop style.")
        position = max(0, min(1, fraction(props.get("offset", "0"))))
        if stops:
            position = max(position, stops[-1][0])
        stops.append(
            (
                position,
                color(props.get("stop-color", "black")),
                fraction(props.get("stop-opacity", 1)) * opacity,
            )
        )
    if not stops:
        raise ValueError("Gradient has no stops.")
    corners = [
        ((x - x1) * dx + (y - y1) * dy) / norm for x, y in ((0, 0), (1, 0), (0, 1), (1, 1))
    ]
    low, high = min(corners), max(corners)

    def at(t):
        if t <= stops[0][0]:
            return stops[0][1:]
        for a, b in zip(stops, stops[1:]):
            if t < b[0]:
                f = (t - a[0]) / (b[0] - a[0])
                channels = [
                    round(int(a[1][i : i + 2], 16) * (1 - f) + int(b[1][i : i + 2], 16) * f)
                    for i in (0, 2, 4)
                ]
                return "".join(f"{v:02X}" for v in channels), a[2] * (1 - f) + b[2] * f
        return stops[-1][1:]

    fill = xml("a:gradFill", rotWithShape="1")
    gl = xml("a:gsLst", fill)
    samples = (
        [(low, *at(low))] + [s for s in stops if low <= s[0] <= high] + [(high, *at(high))]
    )
    for t, rgb, alpha in samples:
        rgb_node(xml("a:gs", gl, pos=round((t - low) / (high - low) * 100000)), rgb, alpha)
    degrees = math.degrees(math.atan2(dy / h, dx / w)) % 360
    xml("a:lin", fill, ang=round(degrees * 60000) % 21600000, scaled="0")
    return fill


def paint(value: str, alpha: float, props: dict[str, str], gradients: dict, w: float, h: float):
    if value == "none":
        return xml("a:noFill")
    match = re.fullmatch(r"url\(\s*#([^)\s]+)\s*\)", value)
    if match:
        if match[1] not in gradients:
            raise ValueError(f"Missing or unsupported gradient #{match[1]}.")
        return gradient_fill(gradients[match[1]], w, h, alpha)
    fill = xml("a:solidFill")
    rgb_node(fill, color(props["color"] if value == "currentColor" else value), alpha)
    return fill


@lru_cache(maxsize=128)
def font_metrics(family: str, bold: bool, italic: bool):
    """Return high-resolution text metrics without embedding a font file."""
    names = {
        "segoe ui": ["segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"],
        "arial": ["arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"],
        "calibri": ["calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"],
    }
    candidates = [family]
    if family.lower() in names:
        candidates.insert(0, names[family.lower()][int(bold) + 2 * int(italic)])
    if shutil.which("fc-match"):
        pattern = family + (":style=Bold" if bold else "")
        if italic:
            pattern += ":slant=italic"
        proc = subprocess.run(
            ["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True
        )
        if proc.returncode == 0 and proc.stdout:
            candidates.append(proc.stdout)
    for name in candidates:
        try:
            return ImageFont.truetype(name, 256)
        except OSError:
            continue
    return None


def path_bounds(commands):
    points = []
    start = last = (0.0, 0.0)
    for op, pts in commands:
        if op == "moveTo":
            start = pts[0]
        if op == "close":
            last = start
            continue
        points.append(pts[-1])
        if op in ("quadBezTo", "cubicBezTo"):
            curve = [last] + pts
            for axis in (0, 1):
                v = [p[axis] for p in curve]
                if len(v) == 3:
                    a, b, c = 0, v[0] - 2 * v[1] + v[2], v[1] - v[0]
                else:
                    a, b, c = (
                        -v[0] + 3 * v[1] - 3 * v[2] + v[3],
                        2 * (v[0] - 2 * v[1] + v[2]),
                        v[1] - v[0],
                    )
                if abs(a) < 1e-12:
                    roots = [] if abs(b) < 1e-12 else [-c / b]
                else:
                    d = b * b - 4 * a * c
                    roots = (
                        []
                        if d < 0
                        else [(-b - math.sqrt(d)) / (2 * a), (-b + math.sqrt(d)) / (2 * a)]
                    )
                for t in roots:
                    if 0 < t < 1:
                        levels = curve
                        while len(levels) > 1:
                            levels = [
                                tuple((1 - t) * x + t * y for x, y in zip(p, q))
                                for p, q in zip(levels, levels[1:])
                            ]
                        points.append(levels[0])
        last = pts[-1]
    if not points:
        raise ValueError("Empty SVG path.")
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


class InvalidElement(ValueError):
    """Identify the first SVG element that could not be represented."""


class PPTXPackageBuilder:
    """Pure lxml + zipfile OOXML single-slide PPTX builder (zero python-pptx)."""

    def __init__(self, slide_width_emu: int, slide_height_emu: int, title: str = "Graphical Abstract"):
        self.slide_width = int(slide_width_emu)
        self.slide_height = int(slide_height_emu)
        self.title = title
        self._next_shape_id = 2
        self._media: list[tuple[str, str, bytes]] = []  # (rId, filename, blob)
        self._next_rel_id = 2  # rId1 is slideLayout1.xml

        self.sld = ET.Element(qn("p:sld"), nsmap=NSMAP_P)
        cSld = xml("p:cSld", self.sld)
        self.spTree = xml("p:spTree", cSld)
        nvGrp = xml("p:nvGrpSpPr", self.spTree)
        xml("p:cNvPr", nvGrp, id="1", name="")
        xml("p:cNvGrpSpPr", nvGrp)
        xml("p:nvPr", nvGrp)
        grpSpPr = xml("p:grpSpPr", self.spTree)
        xfrm = xml("a:xfrm", grpSpPr)
        xml("a:off", xfrm, x="0", y="0")
        xml("a:ext", xfrm, cx="0", cy="0")
        xml("a:chOff", xfrm, x="0", y="0")
        xml("a:chExt", xfrm, cx="0", cy="0")

    def alloc_id(self) -> int:
        sid = self._next_shape_id
        self._next_shape_id += 1
        return sid

    @property
    def shape_count(self) -> int:
        return sum(
            1 for child in self.spTree
            if local(child.tag) in ("sp", "cxnSp", "pic", "grpSp")
        )

    def add_shape(self, prst: str, x: int, y: int, cx: int, cy: int, name: str = "") -> ET._Element:
        sid = self.alloc_id()
        sp = xml("p:sp", self.spTree)
        nv = xml("p:nvSpPr", sp)
        xml("p:cNvPr", nv, id=str(sid), name=name or f"Shape {sid}")
        xml("p:cNvSpPr", nv)
        xml("p:nvPr", nv)
        spPr = xml("p:spPr", sp)
        xfrm = xml("a:xfrm", spPr)
        xml("a:off", xfrm, x=str(int(x)), y=str(int(y)))
        xml("a:ext", xfrm, cx=str(max(1, int(cx))), cy=str(max(1, int(cy))))
        geom = xml("a:prstGeom", spPr, prst=prst)
        xml("a:avLst", geom)
        return sp

    def add_connector(self, x1: int, y1: int, x2: int, y2: int, name: str = "") -> ET._Element:
        sid = self.alloc_id()
        cxn = xml("p:cxnSp", self.spTree)
        nv = xml("p:nvCxnSpPr", cxn)
        xml("p:cNvPr", nv, id=str(sid), name=name or f"Connector {sid}")
        xml("p:cNvCxnSpPr", nv)
        xml("p:nvPr", nv)
        spPr = xml("p:spPr", cxn)
        x = min(x1, x2)
        y = min(y1, y2)
        cx = abs(x2 - x1)
        cy = abs(y2 - y1)
        xfrm_attrs = {}
        if x2 < x1:
            xfrm_attrs["flipH"] = "1"
        if y2 < y1:
            xfrm_attrs["flipV"] = "1"
        xfrm = xml("a:xfrm", spPr, **xfrm_attrs)
        xml("a:off", xfrm, x=str(int(x)), y=str(int(y)))
        xml("a:ext", xfrm, cx=str(int(cx)), cy=str(int(cy)))
        geom = xml("a:prstGeom", spPr, prst="line")
        xml("a:avLst", geom)
        return cxn

    def add_textbox(self, x: int, y: int, cx: int, cy: int, name: str = "") -> ET._Element:
        sid = self.alloc_id()
        sp = xml("p:sp", self.spTree)
        nv = xml("p:nvSpPr", sp)
        xml("p:cNvPr", nv, id=str(sid), name=name or f"TextBox {sid}")
        xml("p:cNvSpPr", nv, txBox="1")
        xml("p:nvPr", nv)
        spPr = xml("p:spPr", sp)
        xfrm = xml("a:xfrm", spPr)
        xml("a:off", xfrm, x=str(int(x)), y=str(int(y)))
        xml("a:ext", xfrm, cx=str(max(1, int(cx))), cy=str(max(1, int(cy))))
        geom = xml("a:prstGeom", spPr, prst="rect")
        xml("a:avLst", geom)
        xml("a:noFill", spPr)
        return sp

    def add_picture(self, blob: bytes, ext: str, x: int, y: int, cx: int, cy: int, name: str = "") -> ET._Element:
        rid = f"rId{self._next_rel_id}"
        self._next_rel_id += 1
        fname = f"image{len(self._media) + 1}.{ext}"
        self._media.append((rid, fname, blob))

        sid = self.alloc_id()
        pic = xml("p:pic", self.spTree)
        nv = xml("p:nvPicPr", pic)
        xml("p:cNvPr", nv, id=str(sid), name=name or f"Picture {sid}")
        cNvPic = xml("p:cNvPicPr", nv)
        xml("a:picLocks", cNvPic, noChangeAspect="1")
        xml("p:nvPr", nv)
        blipFill = xml("p:blipFill", pic)
        blip = xml("a:blip", blipFill)
        blip.set(qn("r:embed"), rid)
        stretch = xml("a:stretch", blipFill)
        xml("a:fillRect", stretch)
        spPr = xml("p:spPr", pic)
        xfrm = xml("a:xfrm", spPr)
        xml("a:off", xfrm, x=str(int(x)), y=str(int(y)))
        xml("a:ext", xfrm, cx=str(max(1, int(cx))), cy=str(max(1, int(cy))))
        geom = xml("a:prstGeom", spPr, prst="rect")
        xml("a:avLst", geom)
        return pic

    def _xml_bytes(self, elem: ET._Element) -> bytes:
        return ET.tostring(elem, xml_declaration=True, encoding="UTF-8", standalone=True)

    def write(self, path_or_file) -> None:
        has_png = any(fn.endswith(".png") for _, fn, _ in self._media)
        has_jpg = any(fn.endswith((".jpg", ".jpeg")) for _, fn, _ in self._media)

        # [Content_Types].xml
        ct = ET.Element("Types", xmlns=NS_CT)
        ET.SubElement(ct, "Default", Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
        ET.SubElement(ct, "Default", Extension="xml", ContentType="application/xml")
        if has_png:
            ET.SubElement(ct, "Default", Extension="png", ContentType="image/png")
        if has_jpg:
            ET.SubElement(ct, "Default", Extension="jpeg", ContentType="image/jpeg")
            ET.SubElement(ct, "Default", Extension="jpg", ContentType="image/jpeg")
        for part, ctype in (
            ("/ppt/presentation.xml", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"),
            ("/ppt/slides/slide1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"),
            ("/ppt/slideLayouts/slideLayout1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"),
            ("/ppt/slideMasters/slideMaster1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"),
            ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml"),
            ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
            ("/docProps/app.xml", "application/vnd.openxmlformats-officedocument.extended-properties+xml"),
        ):
            ET.SubElement(ct, "Override", PartName=part, ContentType=ctype)

        # _rels/.rels
        root_rels = ET.Element("Relationships", xmlns=NS_REL)
        ET.SubElement(root_rels, "Relationship", Id="rId1", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument", Target="ppt/presentation.xml")
        ET.SubElement(root_rels, "Relationship", Id="rId2", Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", Target="docProps/core.xml")
        ET.SubElement(root_rels, "Relationship", Id="rId3", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties", Target="docProps/app.xml")

        # docProps/core.xml
        core = ET.Element(qn("cp:coreProperties"), nsmap={"cp": NS_CP, "dc": NS_DC, "dcterms": NS_DCTERMS, "xsi": NS_XSI})
        ET.SubElement(core, qn("dc:title")).text = self.title
        ET.SubElement(core, qn("dc:creator")).text = "graphical-abstract-skill"

        # docProps/app.xml
        app = ET.Element("Properties", xmlns=NS_EP)
        ET.SubElement(app, "Application").text = "graphical-abstract-skill"
        ET.SubElement(app, "Slides").text = "1"

        # ppt/presentation.xml
        pres = ET.Element(qn("p:presentation"), nsmap=NSMAP_P)
        sml = xml("p:sldMasterIdLst", pres)
        smid = xml("p:sldMasterId", sml, id="2147483648")
        smid.set(qn("r:id"), "rId1")
        sil = xml("p:sldIdLst", pres)
        sid_el = xml("p:sldId", sil, id="256")
        sid_el.set(qn("r:id"), "rId2")
        xml("p:sldSz", pres, cx=str(self.slide_width), cy=str(self.slide_height))
        xml("p:notesSz", pres, cx="6858000", cy="9144000")

        # ppt/_rels/presentation.xml.rels
        pres_rels = ET.Element("Relationships", xmlns=NS_REL)
        ET.SubElement(pres_rels, "Relationship", Id="rId1", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster", Target="slideMasters/slideMaster1.xml")
        ET.SubElement(pres_rels, "Relationship", Id="rId2", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide", Target="slides/slide1.xml")
        ET.SubElement(pres_rels, "Relationship", Id="rId3", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme", Target="theme/theme1.xml")

        # ppt/slides/_rels/slide1.xml.rels
        sld_rels = ET.Element("Relationships", xmlns=NS_REL)
        ET.SubElement(sld_rels, "Relationship", Id="rId1", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout", Target="../slideLayouts/slideLayout1.xml")
        for rid, fname, _ in self._media:
            ET.SubElement(sld_rels, "Relationship", Id=rid, Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image", Target=f"../media/{fname}")

        # ppt/slideLayouts/slideLayout1.xml & rels
        layout = ET.Element(qn("p:sldLayout"), nsmap=NSMAP_P, type="blank", preserve="1")
        lcSld = xml("p:cSld", layout, name="Blank")
        lspTree = xml("p:spTree", lcSld)
        lnvGrp = xml("p:nvGrpSpPr", lspTree)
        xml("p:cNvPr", lnvGrp, id="1", name="")
        xml("p:cNvGrpSpPr", lnvGrp)
        xml("p:nvPr", lnvGrp)
        lgrpSpPr = xml("p:grpSpPr", lspTree)
        lxfrm = xml("a:xfrm", lgrpSpPr)
        xml("a:off", lxfrm, x="0", y="0")
        xml("a:ext", lxfrm, cx="0", cy="0")
        xml("a:chOff", lxfrm, x="0", y="0")
        xml("a:chExt", lxfrm, cx="0", cy="0")

        layout_rels = ET.Element("Relationships", xmlns=NS_REL)
        ET.SubElement(layout_rels, "Relationship", Id="rId1", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster", Target="../slideMasters/slideMaster1.xml")

        # ppt/slideMasters/slideMaster1.xml & rels
        master = ET.Element(qn("p:sldMaster"), nsmap=NSMAP_P)
        mcSld = xml("p:cSld", master)
        mspTree = xml("p:spTree", mcSld)
        mnvGrp = xml("p:nvGrpSpPr", mspTree)
        xml("p:cNvPr", mnvGrp, id="1", name="")
        xml("p:cNvGrpSpPr", mnvGrp)
        xml("p:nvPr", mnvGrp)
        mgrpSpPr = xml("p:grpSpPr", mspTree)
        mxfrm = xml("a:xfrm", mgrpSpPr)
        xml("a:off", mxfrm, x="0", y="0")
        xml("a:ext", mxfrm, cx="0", cy="0")
        xml("a:chOff", mxfrm, x="0", y="0")
        xml("a:chExt", mxfrm, cx="0", cy="0")
        xml("p:clrMap", master, bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2", accent1="accent1", accent2="accent2", accent3="accent3", accent4="accent4", accent5="accent5", accent6="accent6", hlink="hlink", folHlink="folHlink")
        msll = xml("p:sldLayoutIdLst", master)
        mslid = xml("p:sldLayoutId", msll, id="2147483649")
        mslid.set(qn("r:id"), "rId1")

        master_rels = ET.Element("Relationships", xmlns=NS_REL)
        ET.SubElement(master_rels, "Relationship", Id="rId1", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout", Target="../slideLayouts/slideLayout1.xml")
        ET.SubElement(master_rels, "Relationship", Id="rId2", Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme", Target="../theme/theme1.xml")

        # ppt/theme/theme1.xml
        theme = ET.Element(qn("a:theme"), nsmap={"a": NS_A}, name="Office Theme")
        te = xml("a:themeElements", theme)
        cs = xml("a:clrScheme", te, name="Office")
        for cname, hexv in (
            ("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "44546A"), ("lt2", "E7E6E6"),
            ("accent1", "4472C4"), ("accent2", "ED7D31"), ("accent3", "A5A5A5"),
            ("accent4", "FFC000"), ("accent5", "5B9BD5"), ("accent6", "70AD47"),
            ("hlink", "0563C1"), ("folHlink", "954F72"),
        ):
            xml("a:srgbClr", xml(f"a:{cname}", cs), val=hexv)
        fs = xml("a:fontScheme", te, name="Office")
        maj = xml("a:majorFont", fs)
        xml("a:latin", maj, typeface="Arial")
        xml("a:ea", maj, typeface="")
        xml("a:cs", maj, typeface="")
        minf = xml("a:minorFont", fs)
        xml("a:latin", minf, typeface="Arial")
        xml("a:ea", minf, typeface="")
        xml("a:cs", minf, typeface="")
        fmt = xml("a:fmtScheme", te, name="Office")
        for tag_name in ("a:fillStyleLst", "a:lnStyleLst", "a:effectStyleLst", "a:bgFillStyleLst"):
            lst = xml(tag_name, fmt)
            if tag_name == "a:fillStyleLst":
                xml("a:solidFill", lst)
                xml("a:schemeClr", lst[-1], val="phClr")
            elif tag_name == "a:lnStyleLst":
                ln = xml("a:ln", lst, w="9525")
                xml("a:schemeClr", xml("a:solidFill", ln), val="phClr")
            elif tag_name == "a:effectStyleLst":
                es = xml("a:effectStyle", lst)
                xml("a:effectLst", es)
            else:
                xml("a:schemeClr", xml("a:solidFill", lst), val="phClr")

        with zipfile.ZipFile(path_or_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", self._xml_bytes(ct))
            zf.writestr("_rels/.rels", self._xml_bytes(root_rels))
            zf.writestr("docProps/core.xml", self._xml_bytes(core))
            zf.writestr("docProps/app.xml", self._xml_bytes(app))
            zf.writestr("ppt/presentation.xml", self._xml_bytes(pres))
            zf.writestr("ppt/_rels/presentation.xml.rels", self._xml_bytes(pres_rels))
            zf.writestr("ppt/slides/slide1.xml", self._xml_bytes(self.sld))
            zf.writestr("ppt/slides/_rels/slide1.xml.rels", self._xml_bytes(sld_rels))
            zf.writestr("ppt/slideLayouts/slideLayout1.xml", self._xml_bytes(layout))
            zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", self._xml_bytes(layout_rels))
            zf.writestr("ppt/slideMasters/slideMaster1.xml", self._xml_bytes(master))
            zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", self._xml_bytes(master_rels))
            zf.writestr("ppt/theme/theme1.xml", self._xml_bytes(theme))
            for _, fname, blob in self._media:
                zf.writestr(f"ppt/media/{fname}", blob)


def _marker_id(val: str | None) -> str | None:
    if not val or val == "none":
        return None
    m = re.fullmatch(r"url\(\s*#([^)\s]+)\s*\)", val.strip())
    return m[1] if m else None


def _dash_preset(val: str | None) -> str | None:
    if not val or val.strip() in ("none", "0", ""):
        return None
    nums = [float(x) for x in re.split(r"[\s,]+", val.strip()) if x]
    if not nums:
        return None
    if len(nums) >= 2 and nums[0] <= 2.5:
        return "dot"
    if len(nums) >= 4:
        return "dashDot"
    return "dash"


class Figure:
    def __init__(self, root, slide_width: float, title: str = "Graphical Abstract"):
        if local(root.tag) != "svg":
            raise ValueError("The input root must be svg.")
        viewbox = root.get("viewBox")
        if viewbox:
            parts = [float(s) for s in re.split(r"[\s,]+", viewbox.strip())]
            if len(parts) != 4:
                raise ValueError("viewBox must contain x, y, width and height.")
            self.x0, self.y0, w, h = parts
            if min(w, h) <= 0:
                raise ValueError("viewBox dimensions must be positive.")
            if "width" in root.attrib and "height" in root.attrib:
                vw, vh = root.get("width"), root.get("height")
                if not (vw.endswith("%") or vh.endswith("%")) and not math.isclose(
                    length(vw) / length(vh), w / h, rel_tol=0.002
                ):
                    raise ValueError(
                        "Set viewport and viewBox to the same aspect ratio before export."
                    )
        else:
            self.x0 = self.y0 = 0.0
            w, h = length(root.get("width", "0")), length(root.get("height", "0"))
        if min(w, h) <= 0 or not 1 <= slide_width <= 56 or not 1 <= slide_width * h / w <= 56:
            raise ValueError(
                "The viewBox must be positive; both slide dimensions must be 1–56 inches."
            )
        slide_w_emu = round(slide_width * EMU_PER_INCH)
        slide_h_emu = round(slide_width * h / w * EMU_PER_INCH)
        self.scale = slide_w_emu / w
        self.pkg = PPTXPackageBuilder(slide_w_emu, slide_h_emu, title=title)
        self.gradients = {}
        self.warnings = set()
        seen = set()
        for node in root.iter():
            if node.get("id"):
                key = node.get("id")
                if key in seen:
                    self.warnings.add(f"Duplicate SVG id: {key}")
                seen.add(key)
                if local(node.tag) == "linearGradient":
                    self.gradients[key] = node
            if local(node.tag) in {"style", "script"}:
                raise ValueError(
                    "Use explicit inline paints; CSS style blocks and scripts are unsupported."
                )
        self.visit(root, DEFAULTS, (1.0, -self.x0, -self.y0), "")
        if self.pkg.shape_count == 0:
            raise ValueError("No visible objects were found.")

    def u(self, value: float) -> int:
        return round(value * self.scale)

    def visit(self, node, parent, trans, group: str):
        tag = local(node.tag)
        if not tag or tag in {"title", "desc", "defs", "metadata"}:
            return
        label = node.get("id", group or tag)
        try:
            if tag not in ATTRS:
                raise ValueError(
                    f"Unsupported <{tag}>; simplify it to native shapes or an explicit PNG/JPEG asset."
                )
            decls = style(node)
            permitted = STYLE | ATTRS[tag] | {"id", "style", "transform"}
            attrs = {
                local(k) for k in node.attrib if not local(k).startswith(("data-", "aria-"))
            }
            invalid = (attrs - permitted) | (decls.keys() - STYLE)
            if invalid:
                raise ValueError(
                    "Unsupported attribute/style: "
                    + ", ".join(sorted(invalid))
                    + ". Expand it first."
                )
            props = {**parent, **{k: v for k, v in node.attrib.items() if k in STYLE}, **decls}
            for prop in STYLE:
                if props.get(prop) == "inherit":
                    props[prop] = parent.get(prop, DEFAULTS.get(prop, ""))
            if props.get("display") == "none":
                return
            transform_here = transform(trans, node.get("transform"), allow_rotate=(tag == "text"))
            if tag in ("svg", "g"):
                if tag == "svg" and group:
                    raise ValueError("Nested SVG viewports must be flattened.")
                if fraction(props.get("opacity", 1)) != 1:
                    raise ValueError(
                        "Group opacity on overlapping objects must be flattened before export."
                    )
                for child in node:
                    self.visit(child, props, transform_here, node.get("id", group or "Figure"))
                return
            if props.get("visibility") in ("hidden", "collapse"):
                return
            if tag != "text":
                for child in node:
                    if local(child.tag) not in {"title", "desc", "metadata"}:
                        raise ValueError(f"Unsupported child <{local(child.tag)}> inside a shape.")
            shape = self.draw(node, tag, props, transform_here, label)
            if shape is not None:
                caption = ("".join(node.itertext())).strip()[:70] if tag == "text" else ""
                c_nv = next((x for x in (shape.find(qn("p:nvSpPr")), shape.find(qn("p:nvCxnSpPr")), shape.find(qn("p:nvPicPr"))) if x is not None), None)
                if c_nv is not None:
                    cnvpr = c_nv.find(qn("p:cNvPr"))
                    if cnvpr is not None:
                        cnvpr.set("name", f"{label} · {caption or tag}")
        except InvalidElement:
            raise
        except (ValueError, KeyError) as exc:
            raise InvalidElement(f"<{tag}> ({label}): {exc}") from exc

    def _add_inhibition_bar(self, x1: float, y1: float, x2: float, y2: float, p: dict[str, str], scale: float, label: str):
        """Draw a clean perpendicular T-bar cap at (x2, y2) for inhibition markers (#bar)."""
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return
        nx, ny = -dy / dist, dx / dist
        sw = max(1.0, length(p["stroke-width"]) * scale)
        half_len = max(5.0, sw * 3.2)
        bx1, by1 = x2 - nx * half_len, y2 - ny * half_len
        bx2, by2 = x2 + nx * half_len, y2 + ny * half_len
        bar_shape = self.pkg.add_connector(
            self.u(bx1), self.u(by1), self.u(bx2), self.u(by2), name=f"{label} · tbar"
        )
        p_bar = {**p, "stroke-dasharray": "none", "marker-start": "none", "marker-end": "none"}
        self.style_shape(bar_shape, p_bar, scale, abs(bx2 - bx1), abs(by2 - by1), line_only=True)

    def draw(self, node, tag: str, p: dict[str, str], tr, label: str):
        scale, ox, oy = tr
        val = lambda k: length(node.get(k, 0))
        x = lambda k: val(k) * scale + ox
        y = lambda k: val(k) * scale + oy
        if tag == "text":
            return self.text(node, p, tr, label)
        if tag == "image":
            return self.picture(node, p, tr, label)
        if tag == "line":
            x1, y1, x2, y2 = x("x1"), y("y1"), x("x2"), y("y2")
            shape = self.pkg.add_connector(
                self.u(x1), self.u(y1), self.u(x2), self.u(y2), name=label
            )
            self.style_shape(shape, p, scale, abs(x2 - x1), abs(y2 - y1), line_only=True)
            if _marker_id(p.get("marker-end")) == "bar":
                self._add_inhibition_bar(x1, y1, x2, y2, p, scale, label)
            return shape
        if tag in ("path", "polyline", "polygon"):
            if tag == "path":
                cmds = path_commands(node.get("d", ""))
            else:
                coords = [float(t) for t in xy_tokens(node.get("points", ""))]
                if len(coords) < 4 or len(coords) % 2:
                    raise ValueError("Provide x,y pairs for polyline/polygon.")
                cmds = [
                    ("moveTo" if i == 0 else "lnTo", [(coords[i], coords[i + 1])])
                    for i in range(0, len(coords), 2)
                ]
                if tag == "polygon":
                    cmds.append(("close", []))
            if not cmds:
                return None
            cmds = [
                (op, [(xi * scale + ox, yi * scale + oy) for xi, yi in pts]) for op, pts in cmds
            ]
            left, top, w, h = path_bounds(cmds)
            shape = self.pkg.add_shape(
                "rect", self.u(left), self.u(top), max(1, self.u(w)), max(1, self.u(h)), name=label
            )
            geom = xml("a:custGeom")
            for sub in ("avLst", "gdLst", "ahLst", "cxnLst"):
                xml("a:" + sub, geom)
            xml("a:rect", geom, l="l", t="t", r="r", b="b")
            path_el = xml(
                "a:path",
                xml("a:pathLst", geom),
                w=max(1, round(w * DRAW)),
                h=max(1, round(h * DRAW)),
            )
            for op, pts in cmds:
                seg = xml("a:" + op, path_el)
                for px, py in pts:
                    xml("a:pt", seg, x=round((px - left) * DRAW), y=round((py - top) * DRAW))
            spPr = shape.find(qn("p:spPr"))
            prst = spPr.find(qn("a:prstGeom"))
            spPr.replace(prst, geom)
            self.style_shape(shape, p, scale, w, h)
            if _marker_id(p.get("marker-end")) == "bar":
                # Find last two distinct points for tangent
                pts_seq = [pts[-1] for _, pts in cmds if pts]
                if len(pts_seq) >= 2:
                    self._add_inhibition_bar(pts_seq[-2][0], pts_seq[-2][1], pts_seq[-1][0], pts_seq[-1][1], p, scale, label)
            return shape
        else:
            if tag == "rect":
                left, top, w, h = x("x"), y("y"), val("width") * scale, val("height") * scale
                rx = length(node.get("rx", node.get("ry", "0"))) * scale
                ry = length(node.get("ry", node.get("rx", "0"))) * scale
                if min(rx, ry) > 0:
                    r_eff = min(rx, ry)
                    prst = "roundRect"
                else:
                    r_eff = 0.0
                    prst = "rect"
            else:
                rx = val("r" if tag == "circle" else "rx") * scale
                ry = val("r" if tag == "circle" else "ry") * scale
                left, top, w, h = x("cx") - rx, y("cy") - ry, rx * 2, ry * 2
                r_eff = 0.0
                prst = "ellipse"
            if min(w, h) < 0:
                raise ValueError("Negative shape dimensions.")
            if not w or not h:
                return None
            shape = self.pkg.add_shape(prst, self.u(left), self.u(top), self.u(w), self.u(h), name=label)
            if prst == "roundRect":
                adj = round(min(0.5, r_eff / min(w, h)) * 100000)
                avLst = shape.find(".//" + qn("a:avLst"))
                if avLst is not None:
                    xml("a:gd", avLst, name="adj", fmla=f"val {adj}")
            self.style_shape(shape, p, scale, w, h)
            return shape

    def style_shape(self, shape, p: dict[str, str], scale: float, w: float, h: float, line_only: bool = False):
        if p.get("fill-rule", "nonzero") != "nonzero":
            raise ValueError("Convert even-odd compound paths to nonzero paths.")
        sp = shape.find(qn("p:spPr"))
        for child in list(sp):
            if local(child.tag) in {"noFill", "solidFill", "gradFill", "ln"}:
                sp.remove(child)
        opacity = fraction(p.get("opacity", 1))
        if not line_only:
            sp.append(
                paint(
                    p["fill"],
                    opacity * fraction(p.get("fill-opacity", 1)),
                    p,
                    self.gradients,
                    w,
                    h,
                )
            )
        width = length(p["stroke-width"]) * scale
        cap = {"butt": "flat", "round": "rnd", "square": "sq"}[p.get("stroke-linecap", "butt")]
        ln = xml("a:ln", sp, w=max(0, self.u(width)), cap=cap)
        stroke = p["stroke"] if width else "none"
        ln.append(
            paint(
                stroke, opacity * fraction(p.get("stroke-opacity", 1)), p, self.gradients, w, h
            )
        )
        dash = _dash_preset(p.get("stroke-dasharray"))
        if dash:
            xml("a:prstDash", ln, val=dash)
        join = p.get("stroke-linejoin", "miter")
        if join not in ("round", "bevel", "miter"):
            raise ValueError(f"Unsupported line join {join}.")
        xml("a:" + join, ln)

        # Native arrow markers (headEnd / tailEnd)
        m_start = _marker_id(p.get("marker-start"))
        m_end = _marker_id(p.get("marker-end"))
        asz = "sm" if width <= 1.8 else "med"
        if m_start in ("arrow", "arrow-start", "flow-arrow"):
            xml("a:headEnd", ln, type="triangle", w=asz, len=asz)
        elif m_start == "open":
            xml("a:headEnd", ln, type="arrow", w=asz, len=asz)
        if m_end in ("arrow", "flow-arrow", "arrow-end"):
            xml("a:tailEnd", ln, type="triangle", w=asz, len=asz)
        elif m_end == "open":
            xml("a:tailEnd", ln, type="arrow", w=asz, len=asz)

    def _collect_runs(self, node, base_props: dict[str, str]):
        """Collect (text, props) runs from <text> and optional <tspan> children."""
        runs: list[tuple[str, dict[str, str]]] = []
        if node.text:
            s = re.sub(r"[\t\r\n ]+", " ", node.text)
            if s:
                runs.append((s, base_props))
        for child in node:
            ctag = local(child.tag)
            if ctag in {"title", "desc", "metadata"}:
                continue
            if ctag != "tspan":
                raise ValueError(f"Unsupported child <{ctag}> inside <text>.")
            c_decls = style(child)
            c_props = {**base_props, **{k: v for k, v in child.attrib.items() if k in STYLE}, **c_decls}
            if child.text:
                s = re.sub(r"[\t\r\n ]+", " ", child.text)
                if s:
                    runs.append((s, c_props))
            if child.tail:
                s = re.sub(r"[\t\r\n ]+", " ", child.tail)
                if s:
                    runs.append((s, base_props))
        full = "".join(t for t, _ in runs).strip(" ")
        if not full:
            return []
        # Trim leading/trailing spaces on first/last run
        if runs:
            runs[0] = (runs[0][0].lstrip(" "), runs[0][1])
            runs[-1] = (runs[-1][0].rstrip(" "), runs[-1][1])
        return [(t, pr) for t, pr in runs if t]

    def text(self, node, p: dict[str, str], tr, label: str):
        if p["stroke"] != "none" or p["fill"].startswith("url("):
            raise ValueError("Editable text requires a solid fill and no outline.")
        if p["fill"] == "none":
            return None
        runs = self._collect_runs(node, p)
        if not runs:
            return None
        s = "".join(t for t, _ in runs)
        mult, ox, oy = tr
        x = (length(node.get("x", 0)) + length(node.get("dx", 0))) * mult + ox
        y = (length(node.get("y", 0)) + length(node.get("dy", 0))) * mult + oy
        size = length(p["font-size"]) * mult
        if size <= 0:
            raise ValueError("Text size must be positive.")
        family = p["font-family"].split(",")[0].strip(" '\"")
        family = {
            "sans-serif": "Arial",
            "serif": "Times New Roman",
            "monospace": "Courier New",
        }.get(family, family)
        weight = p.get("font-weight", "400")
        bold = weight in ("bold", "bolder") or (weight.isdigit() and int(weight) >= 600)
        italic = p.get("font-style", "normal") in ("italic", "oblique")
        metric = font_metrics(family, bold, italic)
        if metric is None:
            self.warnings.add(
                f"Font metrics unavailable for {family}; verify rendering on the target machine."
            )
        width = (
            metric.getlength(s) / 256
            if metric
            else sum(0.98 if ord(c) > 255 else 0.60 for c in s)
        ) * size + size * 0.22
        anchor = p.get("text-anchor", "start")
        align_val = {"start": "l", "middle": "ctr", "end": "r"}[anchor]
        left = x - {"start": 0, "middle": width / 2, "end": width}[anchor]

        ascent = metric.getmetrics()[0] / 256 if metric else 1.04
        baseline_adjustment = 0.108 if family.casefold() == "segoe ui" else 0
        db = p.get("dominant-baseline") or p.get("alignment-baseline") or ""
        if db in ("central", "middle"):
            top = y - 0.55 * size
        elif db in ("hanging", "text-before-edge"):
            top = y - 0.15 * size
        else:
            top = y - (ascent - baseline_adjustment) * size

        box_h = size * 1.55
        rot_info = extract_rotate(node.get("transform"))
        if rot_info is not None:
            deg, rcx, rcy = rot_info
            rcx_t, rcy_t = rcx * mult + ox, rcy * mult + oy
            bx, by = left + width / 2.0, top + box_h / 2.0
            rad = math.radians(deg)
            dx, dy = bx - rcx_t, by - rcy_t
            bx_r = rcx_t + dx * math.cos(rad) - dy * math.sin(rad)
            by_r = rcy_t + dx * math.sin(rad) + dy * math.cos(rad)
            left = bx_r - width / 2.0
            top = by_r - box_h / 2.0
        tb = self.pkg.add_textbox(
            self.u(left), self.u(top), self.u(width), self.u(box_h), name=label
        )
        if rot_info is not None:
            xfrm = tb.find(".//" + qn("a:xfrm"))
            if xfrm is not None:
                xfrm.set("rot", str(round(rot_info[0] * 60000) % 21600000))
        txBody = xml("p:txBody", tb)
        xml("a:bodyPr", txBody, wrap="none", lIns="0", tIns="0", rIns="0", bIns="0", anchor="t")
        xml("a:lstStyle", txBody)
        para = xml("a:p", txBody)
        pPr = xml("a:pPr", para, algn=align_val)
        xml("a:spcPts", xml("a:spcBef", pPr), val="0")
        xml("a:spcPts", xml("a:spcAft", pPr), val="0")

        for r_text, rp_props in runs:
            r_family = rp_props["font-family"].split(",")[0].strip(" '\"")
            r_family = {
                "sans-serif": "Arial",
                "serif": "Times New Roman",
                "monospace": "Courier New",
            }.get(r_family, r_family)
            r_size = length(rp_props["font-size"]) * mult
            r_weight = rp_props.get("font-weight", "400")
            r_bold = r_weight in ("bold", "bolder") or (r_weight.isdigit() and int(r_weight) >= 600)
            r_italic = rp_props.get("font-style", "normal") in ("italic", "oblique")

            run = xml("a:r", para)
            rPr = xml(
                "a:rPr",
                run,
                lang="en-US",
                sz=str(max(100, round(r_size * self.scale / EMU_PER_PT * 100))),
                b="1" if r_bold else "0",
                i="1" if r_italic else "0",
                dirty="0",
            )
            alpha = fraction(rp_props.get("opacity", 1)) * fraction(rp_props.get("fill-opacity", 1))
            fill_el = xml("a:solidFill", rPr)
            rgb_node(fill_el, color(rp_props["color"] if rp_props["fill"] == "currentColor" else rp_props["fill"]), alpha)
            xml("a:latin", rPr, typeface=r_family)
            xml("a:ea", rPr, typeface=r_family)
            xml("a:cs", rPr, typeface=r_family)
            t_el = xml("a:t", run)
            t_el.text = r_text
        return tb

    def picture(self, node, p: dict[str, str], tr, label: str):
        if fraction(p.get("opacity", 1)) != 1:
            raise ValueError("Bake image opacity into the image before export.")
        href = node.get("href", node.get("{http://www.w3.org/1999/xlink}href", ""))
        match = re.fullmatch(r"data:image/(png|jpeg|jpg);base64,(.*)", href, flags=re.S | re.I)
        if not match:
            raise ValueError(
                "Embed a PNG/JPEG as a base64 data URI; external images and SVG pictures are unsupported."
            )
        ext = "jpg" if match[1].lower() in ("jpg", "jpeg") else "png"
        blob = base64.b64decode(re.sub(r"\s+", "", match[2]), validate=True)
        mult, ox, oy = tr
        x, y = length(node.get("x", 0)) * mult + ox, length(node.get("y", 0)) * mult + oy
        w, h = length(node.get("width", 0)) * mult, length(node.get("height", 0)) * mult
        if min(w, h) <= 0:
            raise ValueError("An image needs a positive width and height.")
        mode = node.get("preserveAspectRatio", "xMidYMid meet")
        if mode in ("xMidYMid", "xMidYMid meet"):
            with Image.open(BytesIO(blob)) as image:
                iw, ih = image.size
            factor = min(w / iw, h / ih)
            x, y = x + (w - iw * factor) / 2, y + (h - ih * factor) / 2
            w, h = iw * factor, ih * factor
        elif mode != "none":
            raise ValueError("Use preserveAspectRatio='xMidYMid meet' or 'none' for images.")
        return self.pkg.add_picture(blob, ext, self.u(x), self.u(y), self.u(w), self.u(h), name=label)


def validate_pptx_package(pptx_path: Path) -> None:
    """Verify the saved .pptx is a valid single-slide OOXML package without python-pptx."""
    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        for req in ("ppt/presentation.xml", "ppt/slides/slide1.xml", "[Content_Types].xml"):
            if req not in names:
                raise ValueError(f"Invalid PPTX package: missing {req}")
        pres = ET.fromstring(zf.read("ppt/presentation.xml"))
        slides = pres.findall(".//" + qn("p:sldId"))
        if len(slides) != 1:
            raise ValueError("The saved deck did not validate as a single slide.")


def build_png_slide_pptx(png_path: Path, destination: Path, slide_width: float = 13.333) -> None:
    """Pure lxml + zipfile fallback: wrap a high-DPI PNG in a single-slide PPTX."""
    png_path, destination = Path(png_path), Path(destination)
    blob = png_path.read_bytes()
    with Image.open(BytesIO(blob)) as im:
        w_px, h_px = im.size
    slide_w_emu = round(slide_width * EMU_PER_INCH)
    slide_h_emu = round(slide_width * (h_px / max(1, w_px)) * EMU_PER_INCH)
    pkg = PPTXPackageBuilder(slide_w_emu, slide_h_emu, title=png_path.stem)
    pkg.add_picture(blob, "png", 0, 0, slide_w_emu, slide_h_emu, name=png_path.name)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = destination.parent / (".ga-png-" + secrets.token_hex(12) + ".pptx")
    try:
        pkg.write(staged)
        validate_pptx_package(staged)
        os.replace(staged, destination)
    finally:
        staged.unlink(missing_ok=True)


def export_svg(source, destination, force: bool = False, slide_width: float = 12.0):
    source, destination = Path(source), Path(destination)
    if (
        source.suffix.lower() != ".svg"
        or destination.suffix.lower() != ".pptx"
        or source.resolve() == destination.resolve()
    ):
        raise ValueError("Use separate input .svg and output .pptx paths.")
    if destination.exists() and not force:
        raise FileExistsError(f"Output exists: {destination}; use --force to replace it.")
    data = source.read_bytes()
    if b"<!doctype" in data.lower() or b"<!entity" in data.lower():
        raise ValueError("SVG entity and DOCTYPE declarations are unsupported.")
    parser = ET.XMLParser(resolve_entities=False, no_network=True)
    figure = Figure(ET.fromstring(data, parser=parser), slide_width, title=source.stem)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = destination.parent / (".ga-export-" + secrets.token_hex(16) + ".pptx")
    try:
        figure.pkg.write(staged)
        validate_pptx_package(staged)
        if force:
            os.replace(staged, destination)
        elif os.name == "nt":
            os.rename(staged, destination)
        else:
            os.link(staged, destination)
    finally:
        staged.unlink(missing_ok=True)
    return figure.pkg.shape_count, sorted(figure.warnings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--force", action="store_true", help="Replace the output after successful validation."
    )
    parser.add_argument(
        "--width-inches", type=float, default=12.0, help="Slide width in inches (default 12)."
    )
    args = parser.parse_args()
    try:
        count, warnings = export_svg(args.input, args.output, args.force, args.width_inches)
    except (ValueError, OSError, ET.ParseError) as exc:
        parser.exit(2, f"Export failed: {exc}\n")
    print(f"Saved one slide with {count} editable objects to {args.output}.")
    for warning in warnings:
        print(f"Note: {warning}")


if __name__ == "__main__":
    main()
