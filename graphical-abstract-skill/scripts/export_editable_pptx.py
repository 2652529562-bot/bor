#!/usr/bin/env python3
"""Export a static graphical-abstract SVG to one editable PowerPoint slide using pure lxml + zipfile (zero python-pptx)."""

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
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as ET
from PIL import Image, ImageColor, ImageFont


NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
}
DOC_REL = NS["r"] + "/"
PML_TYPES = "application/vnd.openxmlformats-officedocument.presentationml."
EMU_PER_INCH = 914400

NUMBER = r"[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?"
STYLE = set(
    "fill stroke color stroke-width fill-opacity stroke-opacity opacity "
    "stroke-linecap stroke-linejoin stroke-dasharray fill-rule text-anchor "
    "dominant-baseline font-family font-size font-weight font-style "
    "marker-start marker-end display visibility".split()
)
ATTRS = {
    "svg": {"viewBox", "width", "height", "version", "role", "preserveAspectRatio"},
    "g": set(),
    "rect": {"x", "y", "width", "height", "rx", "ry"},
    "circle": {"cx", "cy", "r"},
    "ellipse": {"cx", "cy", "rx", "ry"},
    "line": {"x1", "y1", "x2", "y2"},
    "path": {"d"},
    "polygon": {"points"},
    "polyline": {"points"},
    "text": {"x", "y", "dx", "dy"},
    "tspan": {"x", "y", "dx", "dy"},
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
DRAW = 1000  # local freeform units per viewBox unit


def qn(name: str) -> str:
    prefix, local_name = name.split(":")
    return "{" + NS[prefix] + "}" + local_name


def xml_el(tag_name: str, parent=None, **attrs):
    str_attrs = {k: str(v) for k, v in attrs.items()}
    if parent is not None:
        return ET.SubElement(parent, qn(tag_name), str_attrs)
    return ET.Element(qn(tag_name), str_attrs)


def xml_bytes(el) -> bytes:
    return ET.tostring(el, xml_declaration=True, encoding="UTF-8", standalone=True)


def local(name: str) -> str:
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
    if len(rgb) != 3:
        raise ValueError("Use fill-opacity or stroke-opacity for alpha.")
    return "".join(f"{n:02X}" for n in rgb)


def style(node) -> dict:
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


def transform(parent, value):
    scale, ox, oy = parent
    if not value:
        return parent
    for chunk in re.finditer(r"\s*(translate|scale)\s*\(([^)]*)\)\s*,?\s*|.", value):
        kind, args = chunk.groups()
        if not kind:
            raise ValueError(
                "Unsupported transform. Flatten rotation, skew, matrix, or nonuniform scaling."
            )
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


def path_commands(value: str):
    """Expand repeated and relative commands to absolute DrawingML points."""
    tokens = xy_tokens(value)
    result, command = [], None
    x = y = sx = sy = 0.0
    index = 0
    previous, ctrl = "", (0, 0)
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
    node = xml_el("a:srgbClr", parent, val=rgb)
    if opacity != 1:
        xml_el("a:alpha", node, val=round(max(0, min(1, opacity)) * 100000))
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

    fill = xml_el("a:gradFill", rotWithShape="1")
    gl = xml_el("a:gsLst", fill)
    samples = (
        [(low, *at(low))] + [s for s in stops if low <= s[0] <= high] + [(high, *at(high))]
    )
    for t, rgb, alpha in samples:
        rgb_node(xml_el("a:gs", gl, pos=round((t - low) / (high - low) * 100000)), rgb, alpha)
    degrees = math.degrees(math.atan2(dy / h, dx / w)) % 360
    xml_el("a:lin", fill, ang=round(degrees * 60000) % 21600000, scaled="0")
    return fill


def paint(value: str, alpha: float, props: dict, gradients: dict, w: float, h: float):
    if value == "none":
        return xml_el("a:noFill")
    match = re.fullmatch(r"url\(\s*#([^)\s]+)\s*\)", value)
    if match:
        if match[1] not in gradients:
            raise ValueError(f"Missing or unsupported gradient #{match[1]}.")
        return gradient_fill(gradients[match[1]], w, h, alpha)
    fill = xml_el("a:solidFill")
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


class PurePptxBuilder:
    """Minimal, self-contained OOXML single-slide PPTX writer using only lxml + zipfile."""

    def __init__(self, width_emu: int, height_emu: int, title: str = "Graphical Abstract"):
        self.width_emu = width_emu
        self.height_emu = height_emu
        self.title = title
        self.media_items: list[tuple[str, bytes]] = []
        self.slide_rels: list[tuple[str, str, str]] = [
            ("rId1", DOC_REL + "slideLayout", "../slideLayouts/slideLayout1.xml")
        ]
        self.ext_mimes: dict[str, str] = {}
        self.next_id = 2

        self.slide_doc = ET.Element(qn("p:sld"), nsmap={k: NS[k] for k in ("p", "r", "a")})
        csld = xml_el("p:cSld", self.slide_doc)
        self.sp_tree = xml_el("p:spTree", csld)
        nv_grp = xml_el("p:nvGrpSpPr", self.sp_tree)
        xml_el("p:cNvPr", nv_grp, id="1", name="")
        xml_el("p:cNvGrpSpPr", nv_grp)
        xml_el("p:nvPr", nv_grp)
        xfrm = xml_el("a:xfrm", xml_el("p:grpSpPr", self.sp_tree))
        xml_el("a:off", xfrm, x="0", y="0")
        xml_el("a:ext", xfrm, cx="0", cy="0")
        xml_el("a:chOff", xfrm, x="0", y="0")
        xml_el("a:chExt", xfrm, cx="0", cy="0")
        xml_el("a:masterClrMapping", xml_el("p:clrMapOvr", self.slide_doc))

    @property
    def shape_count(self) -> int:
        return self.next_id - 2

    def alloc_id(self) -> int:
        ident = self.next_id
        self.next_id += 1
        return ident

    def add_image(self, blob: bytes, ext: str, mime: str, x: int, y: int, w: int, h: int, name: str):
        idx = len(self.media_items) + 1
        part_name = f"ppt/media/image{idx}.{ext}"
        self.media_items.append((part_name, blob))
        self.ext_mimes[ext] = mime
        rid = f"rId{len(self.slide_rels) + 1}"
        self.slide_rels.append((rid, DOC_REL + "image", f"../media/image{idx}.{ext}"))

        pic = xml_el("p:pic", self.sp_tree)
        nv = xml_el("p:nvPicPr", pic)
        xml_el("p:cNvPr", nv, id=self.alloc_id(), name=name)
        xml_el("a:picLocks", xml_el("p:cNvPicPr", nv), noChangeAspect="1")
        xml_el("p:nvPr", nv)
        bf = xml_el("p:blipFill", pic)
        xml_el("a:blip", bf, **{qn("r:embed"): rid})
        xml_el("a:fillRect", xml_el("a:stretch", bf))
        sp = xml_el("p:spPr", pic)
        xfrm = xml_el("a:xfrm", sp)
        xml_el("a:off", xfrm, x=x, y=y)
        xml_el("a:ext", xfrm, cx=max(1, w), cy=max(1, h))
        xml_el("a:avLst", xml_el("a:prstGeom", sp, prst="rect"))
        return pic

    def save(self, stream) -> None:
        parts: dict[str, bytes] = {}

        # [Content_Types].xml
        ct = ET.Element(qn("ct:Types"), nsmap={None: NS["ct"]})
        xml_el("ct:Default", ct, Extension="rels", ContentType="application/vnd.openxmlformats-package.relationships+xml")
        xml_el("ct:Default", ct, Extension="xml", ContentType="application/xml")
        for ext, mime in sorted(self.ext_mimes.items()):
            xml_el("ct:Default", ct, Extension=ext, ContentType=mime)
        for p_name, mime in [
            ("/ppt/presentation.xml", PML_TYPES + "presentation.main+xml"),
            ("/ppt/slideMasters/slideMaster1.xml", PML_TYPES + "slideMaster+xml"),
            ("/ppt/slideLayouts/slideLayout1.xml", PML_TYPES + "slideLayout+xml"),
            ("/ppt/slides/slide1.xml", PML_TYPES + "slide+xml"),
            ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml"),
            ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
            ("/docProps/app.xml", "application/vnd.openxmlformats-officedocument.extended-properties+xml"),
        ]:
            xml_el("ct:Override", ct, PartName=p_name, ContentType=mime)
        parts["[Content_Types].xml"] = xml_bytes(ct)

        # _rels/.rels
        r_rels = ET.Element(qn("rel:Relationships"), nsmap={None: NS["rel"]})
        xml_el("rel:Relationship", r_rels, Id="rId1", Type=DOC_REL + "officeDocument", Target="ppt/presentation.xml")
        xml_el("rel:Relationship", r_rels, Id="rId2", Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", Target="docProps/core.xml")
        xml_el("rel:Relationship", r_rels, Id="rId3", Type=DOC_REL + "extended-properties", Target="docProps/app.xml")
        parts["_rels/.rels"] = xml_bytes(r_rels)

        # docProps/core.xml & app.xml
        core = ET.Element(qn("cp:coreProperties"), nsmap={"cp": NS["cp"], "dc": NS["dc"]})
        dc_title = xml_el("dc:title", core)
        dc_title.text = self.title
        parts["docProps/core.xml"] = xml_bytes(core)

        app = ET.Element(qn("ep:Properties"), nsmap={None: NS["ep"]})
        slides_el = ET.SubElement(app, qn("ep:Slides"))
        slides_el.text = "1"
        parts["docProps/app.xml"] = xml_bytes(app)

        # ppt/theme/theme1.xml
        theme = ET.Element(qn("a:theme"), nsmap={"a": NS["a"]}, name="Default")
        te = xml_el("a:themeElements", theme)
        cs = xml_el("a:clrScheme", te, name="Office")
        for k, v in [
            ("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "1E293B"), ("lt2", "F8FAFC"),
            ("accent1", "0072B2"), ("accent2", "009E73"), ("accent3", "E69F00"),
            ("accent4", "CC79A7"), ("accent5", "D55E00"), ("accent6", "56B4E9"),
            ("hlink", "0072B2"), ("folHlink", "7C3AED"),
        ]:
            xml_el("a:srgbClr", xml_el(f"a:{k}", cs), val=v)
        fs = xml_el("a:fontScheme", te, name="Office")
        for fn in ("majorFont", "minorFont"):
            fnode = xml_el(f"a:{fn}", fs)
            xml_el("a:latin", fnode, typeface="Arial")
            xml_el("a:ea", fnode, typeface="Noto Sans CJK SC")
            xml_el("a:cs", fnode, typeface="Arial")
        xml_el("a:fmtScheme", te, name="Office")
        parts["ppt/theme/theme1.xml"] = xml_bytes(theme)

        # ppt/slideMasters/slideMaster1.xml
        sm = ET.Element(qn("p:sldMaster"), nsmap={k: NS[k] for k in ("p", "r", "a")})
        sm_tree = xml_el("p:spTree", xml_el("p:cSld", sm))
        nv = xml_el("p:nvGrpSpPr", sm_tree)
        xml_el("p:cNvPr", nv, id="1", name="")
        xml_el("p:cNvGrpSpPr", nv)
        xml_el("p:nvPr", nv)
        gxf = xml_el("a:xfrm", xml_el("p:grpSpPr", sm_tree))
        for k_el, attrs in [("a:off", {"x": 0, "y": 0}), ("a:ext", {"cx": 0, "cy": 0}), ("a:chOff", {"x": 0, "y": 0}), ("a:chExt", {"cx": 0, "cy": 0})]:
            xml_el(k_el, gxf, **attrs)
        xml_el("p:clrMap", sm, bg1="lt1", tx1="dk1", bg2="lt2", tx2="dk2", **{f"accent{i}": f"accent{i}" for i in range(1, 7)}, hlink="hlink", folHlink="folHlink")
        xml_el("p:sldLayoutId", xml_el("p:sldLayoutIdLst", sm), id="2147483649", **{qn("r:id"): "rId1"})
        parts["ppt/slideMasters/slideMaster1.xml"] = xml_bytes(sm)

        sm_rels = ET.Element(qn("rel:Relationships"), nsmap={None: NS["rel"]})
        xml_el("rel:Relationship", sm_rels, Id="rId1", Type=DOC_REL + "slideLayout", Target="../slideLayouts/slideLayout1.xml")
        xml_el("rel:Relationship", sm_rels, Id="rId2", Type=DOC_REL + "theme", Target="../theme/theme1.xml")
        parts["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = xml_bytes(sm_rels)

        # ppt/slideLayouts/slideLayout1.xml (Blank)
        sl = ET.Element(qn("p:sldLayout"), nsmap={k: NS[k] for k in ("p", "r", "a")}, type="blank")
        sl_csld = xml_el("p:cSld", sl, name="Blank")
        sl_tree = xml_el("p:spTree", sl_csld)
        snv = xml_el("p:nvGrpSpPr", sl_tree)
        xml_el("p:cNvPr", snv, id="1", name="")
        xml_el("p:cNvGrpSpPr", snv)
        xml_el("p:nvPr", snv)
        sxf = xml_el("a:xfrm", xml_el("p:grpSpPr", sl_tree))
        for k_el, attrs in [("a:off", {"x": 0, "y": 0}), ("a:ext", {"cx": 0, "cy": 0}), ("a:chOff", {"x": 0, "y": 0}), ("a:chExt", {"cx": 0, "cy": 0})]:
            xml_el(k_el, sxf, **attrs)
        xml_el("a:masterClrMapping", xml_el("p:clrMapOvr", sl))
        parts["ppt/slideLayouts/slideLayout1.xml"] = xml_bytes(sl)

        sl_rels = ET.Element(qn("rel:Relationships"), nsmap={None: NS["rel"]})
        xml_el("rel:Relationship", sl_rels, Id="rId1", Type=DOC_REL + "slideMaster", Target="../slideMasters/slideMaster1.xml")
        parts["ppt/slideLayouts/_rels/slideLayout1.xml.rels"] = xml_bytes(sl_rels)

        # ppt/slides/slide1.xml + rels + media
        parts["ppt/slides/slide1.xml"] = xml_bytes(self.slide_doc)
        s1_rels = ET.Element(qn("rel:Relationships"), nsmap={None: NS["rel"]})
        for rid, rtype, rtarget in self.slide_rels:
            xml_el("rel:Relationship", s1_rels, Id=rid, Type=rtype, Target=rtarget)
        parts["ppt/slides/_rels/slide1.xml.rels"] = xml_bytes(s1_rels)
        for mpart, mblob in self.media_items:
            parts[mpart] = mblob

        # ppt/presentation.xml + rels
        prs = ET.Element(qn("p:presentation"), nsmap={k: NS[k] for k in ("p", "r", "a")})
        xml_el("p:sldMasterId", xml_el("p:sldMasterIdLst", prs), id="2147483648", **{qn("r:id"): "rId1"})
        xml_el("p:sldId", xml_el("p:sldIdLst", prs), id="256", **{qn("r:id"): "rId2"})
        xml_el("p:sldSz", prs, cx=self.width_emu, cy=self.height_emu)
        xml_el("p:notesSz", prs, cx=6858000, cy=9144000)
        parts["ppt/presentation.xml"] = xml_bytes(prs)

        prs_rels = ET.Element(qn("rel:Relationships"), nsmap={None: NS["rel"]})
        xml_el("rel:Relationship", prs_rels, Id="rId1", Type=DOC_REL + "slideMaster", Target="slideMasters/slideMaster1.xml")
        xml_el("rel:Relationship", prs_rels, Id="rId2", Type=DOC_REL + "slide", Target="slides/slide1.xml")
        xml_el("rel:Relationship", prs_rels, Id="rId3", Type=DOC_REL + "theme", Target="theme/theme1.xml")
        parts["ppt/_rels/presentation.xml.rels"] = xml_bytes(prs_rels)

        with ZipFile(stream, "w", ZIP_DEFLATED) as zf:
            for k, v in sorted(parts.items()):
                zf.writestr(k, v)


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
            self.x0 = self.y0 = 0
            w, h = length(root.get("width", "0")), length(root.get("height", "0"))
        if min(w, h) <= 0 or not 1 <= slide_width <= 56 or not 1 <= slide_width * h / w <= 56:
            raise ValueError(
                "The viewBox must be positive; both slide dimensions must be 1–56 inches."
            )
        w_emu = round(slide_width * EMU_PER_INCH)
        h_emu = round((slide_width * h / w) * EMU_PER_INCH)
        self.scale = w_emu / w
        self.builder = PurePptxBuilder(w_emu, h_emu, title=title)
        self.gradients = {}
        self.markers = {}
        for node in root.iter():
            key = node.get("id")
            if key:
                if local(node.tag) == "linearGradient":
                    if key in self.gradients:
                        raise ValueError(f"Duplicate linearGradient id: {key}")
                    self.gradients[key] = node
                elif local(node.tag) == "marker":
                    self.markers[key] = node
            if local(node.tag) in {"style", "script"}:
                raise ValueError(
                    "Use explicit inline paints; CSS style blocks and scripts are unsupported."
                )
        self.warnings = set()
        self.visit(root, DEFAULTS, (1.0, -self.x0, -self.y0), "")
        if self.builder.shape_count == 0:
            raise ValueError("No visible objects were found.")

    def u(self, value: float) -> int:
        return round(value * self.scale)

    def _set_name(self, shape_el, name: str):
        for path_expr in ("p:nvSpPr/p:cNvPr", "p:nvCxnSpPr/p:cNvPr", "p:nvPicPr/p:cNvPr"):
            cnv = shape_el.find(qn(path_expr.replace("/", "/")) if False else "/".join(qn(p) for p in path_expr.split("/")))
            if cnv is not None:
                cnv.set("name", name)
                return

    def _marker_end_type(self, marker_val: str | None) -> str | None:
        if not marker_val or marker_val == "none":
            return None
        m = re.fullmatch(r"url\(\s*#([^)\s]+)\s*\)", marker_val.strip())
        if not m:
            return "triangle"
        mid = m[1].lower()
        if "bar" in mid:
            return "stealth"
        if "diamond" in mid:
            return "diamond"
        if "dot" in mid or "circle" in mid:
            return "oval"
        return "triangle"

    def _dash_preset(self, dash_val: str | None) -> str | None:
        if not dash_val or dash_val.strip() in ("none", "0"):
            return None
        nums = [float(x) for x in re.findall(NUMBER, dash_val)]
        if not nums:
            return "dash"
        return "dot" if nums[0] <= 2.0 else "dash"

    def visit(self, node, parent, trans, group):
        tag = local(node.tag)
        if tag in {"title", "desc", "defs", "metadata"}:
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
            node_tf = node.get("transform")
            text_rot = None
            if tag == "text" and node_tf:
                m_rot = re.search(r"rotate\s*\(([^)]*)\)", node_tf)
                if m_rot:
                    r_nums = [float(v) for v in re.split(r"[\s,]+", m_rot.group(1).strip()) if v]
                    if len(r_nums) not in (1, 3):
                        raise ValueError("rotate() must have 1 or 3 arguments.")
                    text_rot = (r_nums[0], r_nums[1] if len(r_nums) == 3 else None, r_nums[2] if len(r_nums) == 3 else None)
                    node_tf = (node_tf[:m_rot.start()] + node_tf[m_rot.end():]).strip(" ,")
            transform_here = transform(trans, node_tf)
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
            shape = self.draw(node, tag, props, transform_here, label, text_rot=text_rot)
            if shape is not None and not isinstance(shape, list):
                caption = (node.text or "").strip()[:70] if tag == "text" else ""
                self._set_name(shape, f"{label} · {caption or tag}")
        except InvalidElement:
            raise
        except (ValueError, KeyError) as exc:
            raise InvalidElement(f"<{tag}> ({label}): {exc}") from exc

    def _add_prst_shape(self, prst: str, x: int, y: int, w: int, h: int, adj: float | None = None, flip_h: bool = False, flip_v: bool = False):
        sp = xml_el("p:sp", self.builder.sp_tree)
        nv = xml_el("p:nvSpPr", sp)
        xml_el("p:cNvPr", nv, id=self.builder.alloc_id(), name=prst)
        xml_el("p:cNvSpPr", nv)
        xml_el("p:nvPr", nv)
        sp_pr = xml_el("p:spPr", sp)
        xf_attrs = {}
        if flip_h:
            xf_attrs["flipH"] = "1"
        if flip_v:
            xf_attrs["flipV"] = "1"
        xfrm = xml_el("a:xfrm", sp_pr, **xf_attrs)
        xml_el("a:off", xfrm, x=x, y=y)
        xml_el("a:ext", xfrm, cx=max(0, w), cy=max(0, h))
        geom = xml_el("a:prstGeom", sp_pr, prst=prst)
        avl = xml_el("a:avLst", geom)
        if adj is not None:
            xml_el("a:gd", avl, name="adj", fmla=f"val {round(adj * 100000)}")
        return sp

    def draw(self, node, tag: str, p: dict, tr, label: str, text_rot=None):
        scale, ox, oy = tr
        val = lambda k: length(node.get(k, 0))
        x = lambda k: val(k) * scale + ox
        y = lambda k: val(k) * scale + oy

        if tag == "text":
            return self.text(node, p, tr, label, text_rot=text_rot)
        if tag == "image":
            return self.picture(node, p, tr, label)
        if tag == "line":
            x1, y1, x2, y2 = x("x1"), y("y1"), x("x2"), y("y2")
            left, top = min(x1, x2), min(y1, y2)
            w, h = abs(x2 - x1), abs(y2 - y1)
            shape = self._add_prst_shape(
                "line", self.u(left), self.u(top), self.u(w), self.u(h),
                flip_h=(x2 < x1), flip_v=(y2 < y1),
            )
            self.style_shape(shape, p, scale, w, h, line_only=True)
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
            shape = self._add_prst_shape("rect", self.u(left), self.u(top), max(1, self.u(w)), max(1, self.u(h)))
            geom = xml_el("a:custGeom")
            for sub in ("avLst", "gdLst", "ahLst", "cxnLst"):
                xml_el("a:" + sub, geom)
            xml_el("a:rect", geom, l="l", t="t", r="r", b="b")
            path_el = xml_el(
                "a:path",
                xml_el("a:pathLst", geom),
                w=max(1, round(w * DRAW)),
                h=max(1, round(h * DRAW)),
            )
            for op, pts in cmds:
                seg = xml_el("a:" + op, path_el)
                for px, py in pts:
                    xml_el("a:pt", seg, x=round((px - left) * DRAW), y=round((py - top) * DRAW))
            sp_pr = shape.find(qn("p:spPr"))
            sp_pr.replace(sp_pr.find(qn("a:prstGeom")), geom)
            self.style_shape(shape, p, scale, w, h)
            return shape
        else:
            if tag == "rect":
                left, top, w, h = x("x"), y("y"), val("width") * scale, val("height") * scale
                rx = length(node.get("rx", node.get("ry", "0"))) * scale
                ry = length(node.get("ry", node.get("rx", "0"))) * scale
                if rx != ry:
                    raise ValueError(
                        "Use equal rounded-corner radii or convert the rectangle to a path."
                    )
                prst = "roundRect" if rx else "rect"
                adj = min(0.5, rx / min(w, h)) if (rx and min(w, h) > 0) else None
            else:
                rx = val("r" if tag == "circle" else "rx") * scale
                ry = val("r" if tag == "circle" else "ry") * scale
                left, top, w, h = x("cx") - rx, y("cy") - ry, rx * 2, ry * 2
                prst = "ellipse"
                adj = None
            if min(w, h) < 0:
                raise ValueError("Negative shape dimensions.")
            if not w or not h:
                return None
            shape = self._add_prst_shape(prst, self.u(left), self.u(top), self.u(w), self.u(h), adj=adj)
            self.style_shape(shape, p, scale, w, h)
            return shape

    def style_shape(self, shape, p: dict, scale: float, w: float, h: float, line_only: bool = False):
        if p.get("fill-rule", "nonzero") != "nonzero":
            raise ValueError("Convert even-odd compound paths to nonzero paths.")
        sp = shape.find(qn("p:spPr"))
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
        ln = xml_el("a:ln", sp, w=max(0, self.u(width)), cap=cap)
        stroke = p["stroke"] if width else "none"
        ln.append(
            paint(
                stroke, opacity * fraction(p.get("stroke-opacity", 1)), p, self.gradients, w, h
            )
        )
        dash = self._dash_preset(p.get("stroke-dasharray"))
        if dash and stroke != "none":
            xml_el("a:prstDash", ln, val=dash)
        join = p.get("stroke-linejoin", "miter")
        if join not in ("round", "bevel", "miter"):
            raise ValueError(f"Unsupported line join {join}.")
        xml_el("a:" + join, ln)
        head_end = self._marker_end_type(p.get("marker-start"))
        tail_end = self._marker_end_type(p.get("marker-end"))
        if head_end and stroke != "none":
            xml_el("a:headEnd", ln, type=head_end, w="med", len="med")
        if tail_end and stroke != "none":
            xml_el("a:tailEnd", ln, type=tail_end, w="med", len="med")

    def _emit_text_box(self, s: str, x_svg: float, y_svg: float, p: dict, mult: float, name: str, text_rot=None, tr=None):
        if p["stroke"] != "none" or p["fill"].startswith("url("):
            raise ValueError("Editable text requires a solid fill and no outline.")
        if p["fill"] == "none":
            return None
        s = re.sub(r"[\t\r\n ]+", " ", s or "").strip(" ")
        if not s:
            return None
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
        align = {"start": "l", "middle": "ctr", "end": "r"}[anchor]
        left = x_svg - {"start": 0, "middle": width / 2, "end": width}[anchor]
        ascent = metric.getmetrics()[0] / 256 if metric else 1.04
        baseline_adjustment = 0.108 if family.casefold() == "segoe ui" else 0
        top = y_svg - (ascent - baseline_adjustment) * size

        sp = xml_el("p:sp", self.builder.sp_tree)
        nv = xml_el("p:nvSpPr", sp)
        xml_el("p:cNvPr", nv, id=self.builder.alloc_id(), name=name)
        xml_el("p:cNvSpPr", nv, txBox="1")
        xml_el("p:nvPr", nv)
        box_h = size * 1.55
        xf_attrs = {}
        if text_rot is not None:
            ang, rcx, rcy = text_rot
            if rcx is not None and rcy is not None and tr is not None:
                t_scale, t_ox, t_oy = tr
                rcx_t = rcx * t_scale + t_ox
                rcy_t = rcy * t_scale + t_oy
            else:
                rcx_t, rcy_t = x_svg, y_svg
            bx, by = left + width / 2.0, top + box_h / 2.0
            rad = math.radians(ang)
            dx, dy = bx - rcx_t, by - rcy_t
            rbx = rcx_t + dx * math.cos(rad) - dy * math.sin(rad)
            rby = rcy_t + dx * math.sin(rad) + dy * math.cos(rad)
            left, top = rbx - width / 2.0, rby - box_h / 2.0
            xf_attrs["rot"] = str(round(ang * 60000) % 21600000)
        sp_pr = xml_el("p:spPr", sp)
        xfrm = xml_el("a:xfrm", sp_pr, **xf_attrs)
        xml_el("a:off", xfrm, x=self.u(left), y=self.u(top))
        xml_el("a:ext", xfrm, cx=max(1, self.u(width)), cy=max(1, self.u(box_h)))
        xml_el("a:avLst", xml_el("a:prstGeom", sp_pr, prst="rect"))
        xml_el("a:noFill", sp_pr)

        tx = xml_el("p:txBody", sp)
        bpr = xml_el("a:bodyPr", tx, wrap="none", lIns="0", tIns="0", rIns="0", bIns="0", anchor="t")
        xml_el("a:noAutofit", bpr)
        xml_el("a:lstStyle", tx)
        para = xml_el("a:p", tx)
        ppr = xml_el("a:pPr", para, algn=align)
        xml_el("a:spcPts", xml_el("a:spcBef", ppr), val="0")
        xml_el("a:spcPts", xml_el("a:spcAft", ppr), val="0")

        run = xml_el("a:r", para)
        sz_pt = size * self.scale / 12700.0
        rpr_attrs = {"lang": "en-US", "sz": str(round(sz_pt * 100))}
        if bold:
            rpr_attrs["b"] = "1"
        if italic:
            rpr_attrs["i"] = "1"
        rp = xml_el("a:rPr", run, **rpr_attrs)
        alpha = fraction(p.get("opacity", 1)) * fraction(p.get("fill-opacity", 1))
        rgb_node(xml_el("a:solidFill", rp), color(p["color"] if p["fill"] == "currentColor" else p["fill"]), alpha)
        xml_el("a:latin", rp, typeface=family)
        ea_font = "Noto Sans CJK SC" if re.search(r"[\u3000-\u9fff]", s) else family
        xml_el("a:ea", rp, typeface=ea_font)
        xml_el("a:cs", rp, typeface=family)
        t_el = xml_el("a:t", run)
        t_el.text = s
        return sp

    def text(self, node, p: dict, tr, label: str, text_rot=None):
        mult, ox, oy = tr
        base_x = length(node.get("x", 0)) + length(node.get("dx", 0))
        base_y = length(node.get("y", 0)) + length(node.get("dy", 0))

        if not len(node):
            return self._emit_text_box(
                node.text or "",
                base_x * mult + ox,
                base_y * mult + oy,
                p,
                mult,
                f"{label} · {(node.text or '').strip()[:70] or 'text'}",
                text_rot=text_rot,
                tr=tr,
            )

        # Support <tspan> children inside <text> (e.g. multi-line node labels from build_abstract.py)
        emitted = []
        cur_x, cur_y = base_x, base_y
        if (node.text or "").strip():
            sp = self._emit_text_box(node.text, cur_x * mult + ox, cur_y * mult + oy, p, mult, f"{label} · text")
            if sp is not None:
                emitted.append(sp)

        for child in node:
            ctag = local(child.tag)
            if ctag in {"title", "desc", "metadata"}:
                continue
            if ctag != "tspan":
                raise ValueError(f"Unsupported child <{ctag}> inside <text>.")
            if child.get("x") is not None:
                cur_x = length(child.get("x"))
            if child.get("y") is not None:
                cur_y = length(child.get("y"))
            cur_x += length(child.get("dx", 0))
            cur_y += length(child.get("dy", 0))

            c_decls = style(child)
            c_props = {**p, **{k: v for k, v in child.attrib.items() if k in STYLE}, **c_decls}
            txt_val = "".join(child.itertext())
            sp = self._emit_text_box(
                txt_val,
                cur_x * mult + ox,
                cur_y * mult + oy,
                c_props,
                mult,
                f"{label} · {txt_val.strip()[:70] or 'tspan'}",
            )
            if sp is not None:
                emitted.append(sp)
        return emitted if emitted else None

    def picture(self, node, p: dict, tr, label: str):
        if fraction(p.get("opacity", 1)) != 1:
            raise ValueError("Bake image opacity into the image before export.")
        href = node.get("href", node.get("{http://www.w3.org/1999/xlink}href", ""))
        match = re.fullmatch(r"data:image/(png|jpeg);base64,(.*)", href, flags=re.S)
        if not match:
            raise ValueError(
                "Embed a PNG/JPEG as a base64 data URI; external images and SVG pictures are unsupported."
            )
        fmt = match[1]
        ext = "jpg" if fmt == "jpeg" else "png"
        mime = "image/jpeg" if fmt == "jpeg" else "image/png"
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
        return self.builder.add_image(
            blob, ext, mime, self.u(x), self.u(y), self.u(w), self.u(h), f"{label} · image"
        )


def save_png_slide_pptx(png_path: Path, pptx_path: Path, slide_width: float = 13.333) -> None:
    """Pure-lxml fallback: package a high-DPI PNG into a single-slide PPTX without python-pptx."""
    with Image.open(png_path) as im:
        w_px, h_px = im.size
        fmt = (im.format or "PNG").upper()
    blob = png_path.read_bytes()
    ext = "jpg" if fmt == "JPEG" else "png"
    mime = "image/jpeg" if fmt == "JPEG" else "image/png"
    w_emu = round(slide_width * EMU_PER_INCH)
    h_emu = round(slide_width * (h_px / max(1, w_px)) * EMU_PER_INCH)
    builder = PurePptxBuilder(w_emu, h_emu, title=png_path.stem)
    builder.add_image(blob, ext, mime, 0, 0, w_emu, h_emu, png_path.name)
    pptx_path.parent.mkdir(parents=True, exist_ok=True)
    with open(pptx_path, "wb") as f:
        builder.save(f)


def export_svg(source, destination, force=False, slide_width=12.0):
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
    figure = Figure(ET.fromstring(data, parser), slide_width, title=source.stem)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staged = destination.parent / (".ga-export-" + secrets.token_hex(16) + ".pptx")
    stream = staged.open("xb")
    try:
        with stream:
            figure.builder.save(stream)
        with ZipFile(staged, "r") as zf:
            prs = ET.fromstring(zf.read("ppt/presentation.xml"))
            sld_ids = prs.findall(qn("p:sldIdLst") + "/" + qn("p:sldId"))
            if len(sld_ids) != 1:
                raise ValueError("The saved deck did not validate as a single slide.")
        if force:
            os.replace(staged, destination)
        elif os.name == "nt":
            os.rename(staged, destination)
        else:
            os.link(staged, destination)
    finally:
        staged.unlink(missing_ok=True)
    return figure.builder.shape_count, sorted(figure.warnings)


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
    print(f"Saved one slide with {count} objects to {args.output}.")
    for warning in warnings:
        print(f"Note: {warning}")


if __name__ == "__main__":
    main()
