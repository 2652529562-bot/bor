#!/usr/bin/env python3
"""Inspect and populate editable template slide slots without altering shared master/layout/theme bytes."""

import argparse
from copy import deepcopy
import hashlib
import io
import json
import math
from pathlib import Path
import posixpath as pp
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

from lxml import etree as E

NS = {
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart',
    'rel': 'http://schemas.openxmlformats.org/package/2006/relationships',
    'ct': 'http://schemas.openxmlformats.org/package/2006/content-types',
    's': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
}
DOC_REL = NS['r'] + '/'
PRESENTATION = 'ppt/presentation.xml'
TYPES = '[Content_Types].xml'
EMU = 914400
PML_TYPES = 'application/vnd.openxmlformats-officedocument.presentationml.'


def tag(name):
    prefix, local = name.split(':')
    return '{' + NS[prefix] + '}' + local


def sub(parent, node_name, **attrs):
    return E.SubElement(parent, tag(node_name), {k: str(v) for k, v in attrs.items()})


def xml(data):
    return E.fromstring(data, E.XMLParser(resolve_entities=False, no_network=True))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def part_rels(name):
    return pp.join(pp.dirname(name), '_rels', pp.basename(name) + '.rels')


def target(part, relative):
    return relative.lstrip('/') if relative.startswith('/') else pp.normpath(pp.join(pp.dirname(part), relative))


def attr(element, key, default=None):
    return element.get(key, default) if element is not None else default


class Package:
    def __init__(self, path=None):
        self.parts = {}
        if path:
            with ZipFile(path) as zipped:
                names = [n for n in zipped.namelist() if not n.endswith('/')]
                if len(set(names)) != len(names):
                    raise ValueError('PPTX package contains duplicate parts')
                self.parts = {name: zipped.read(name) for name in names}
            self.prs = self.read(PRESENTATION)
            self.types = self.read(TYPES)
            size = self.prs.find('p:sldSz', NS)
            self.width, self.height = int(size.get('cx')), int(size.get('cy'))
            self.slide_list = self.prs.find('p:sldIdLst', NS)
            if self.slide_list is None:
                self.slide_list = E.Element(tag('p:sldIdLst'))
                masters = self.prs.find('p:sldMasterIdLst', NS)
                self.prs.insert(self.prs.index(masters) + 1 if masters is not None else 0, self.slide_list)
            relations = self.relations(PRESENTATION)
            self.slides = [
                (row.get('id'), row.get(tag('r:id')), target(PRESENTATION, relations[row.get(tag('r:id'))].get('Target')))
                for row in self.slide_list
            ]
        else:
            self.prs = None
            self.types = None
            self.width = self.height = 0
            self.slide_list = None
            self.slides = []

    def read(self, name):
        return xml(self.parts[name])

    def write(self, name, item):
        self.parts[name] = E.tostring(item, xml_declaration=True, encoding='UTF-8', standalone=True)

    def rel_tree(self, part):
        path = part_rels(part)
        return self.read(path) if path in self.parts else E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})

    def relations(self, part):
        return {item.get('Id'): item for item in self.rel_tree(part)}

    def attach(self, part, relative, relation_type, mode=None):
        doc = self.rel_tree(part)
        for rel in doc:
            if rel.get('Type') == relation_type and rel.get('Target') == relative and rel.get('TargetMode') == mode:
                return rel.get('Id')
        used = {item.get('Id') for item in doc}
        number = 1
        while f'rId{number}' in used:
            number += 1
        rid = f'rId{number}'
        child = sub(doc, 'rel:Relationship', Id=rid, Type=relation_type, Target=relative)
        if mode:
            child.set('TargetMode', mode)
        self.write(part_rels(part), doc)
        return rid

    def relate(self, part, destination, kind):
        return self.attach(part, pp.relpath(destination, pp.dirname(part) or '.'), DOC_REL + kind)

    def clone_shape_references(self, element, layout, slide):
        source_rels = self.relations(layout)
        prefix = '{' + NS['r'] + '}'
        for child in element.iter():
            for name, rid in list(child.attrib.items()):
                if name.startswith(prefix):
                    relationship = source_rels.get(rid)
                    if relationship is None:
                        continue
                    destination = relationship.get('Target')
                    mode = relationship.get('TargetMode')
                    if mode != 'External':
                        resolved = target(layout, destination)
                        if resolved not in self.parts:
                            continue
                        destination = pp.relpath(resolved, pp.dirname(slide))
                    child.set(name, self.attach(slide, destination, relationship.get('Type'), mode))

    def related(self, part, kind):
        for item in self.relations(part).values():
            if item.get('Type') == DOC_REL + kind and item.get('TargetMode') != 'External':
                return target(part, item.get('Target'))
        return None

    def part_number(self, base, extension='.xml'):
        highest = max(
            (int(m[1]) for name in self.parts if (m := re.fullmatch(re.escape(base) + r'(\d+)' + re.escape(extension), name))),
            default=0,
        )
        return f'{base}{highest + 1}{extension}'

    def override(self, path, kind_mime_or_short):
        full = '/' + path
        mime = kind_mime_or_short if '/' in kind_mime_or_short else (PML_TYPES + kind_mime_or_short + '+xml')
        if not any(doc.get('PartName') == full for doc in self.types):
            sub(self.types, 'ct:Override', PartName=full, ContentType=mime)

    def default_type(self, ext, mime):
        if not any((item.get('Extension') or '').lower() == ext.lower() for item in self.types):
            node = E.Element(tag('ct:Default'), Extension=ext, ContentType=mime)
            self.types.insert(0, node)

    def layouts(self):
        found = []
        masters = self.prs.find('p:sldMasterIdLst', NS)
        rels = self.relations(PRESENTATION)
        if masters is not None:
            for m in masters:
                rid = m.get(tag('r:id'))
                if rid in rels:
                    mpart = target(PRESENTATION, rels[rid].get('Target'))
                    mrels = self.relations(mpart)
                    ldir = self.read(mpart).find('p:sldLayoutIdLst', NS)
                    if ldir is not None:
                        for l in ldir:
                            lrid = l.get(tag('r:id'))
                            if lrid in mrels:
                                lp = target(mpart, mrels[lrid].get('Target'))
                                if lp in self.parts and lp not in found:
                                    found.append(lp)
        for n in sorted(self.parts):
            if re.fullmatch(r'ppt/slideLayouts/.*\.xml', n) and n not in found:
                found.append(n)
        return found

    def save(self, destination):
        main_part = next((item for item in self.types if item.get('PartName') == '/' + PRESENTATION), None)
        if main_part is None:
            raise ValueError('template does not declare a PowerPoint presentation part')
        content_type = main_part.get('ContentType')
        if content_type == PML_TYPES + 'template.main+xml':
            main_part.set('ContentType', PML_TYPES + 'presentation.main+xml')
        elif content_type != PML_TYPES + 'presentation.main+xml':
            raise ValueError('use a macro-free, editable PPTX or POTX source')
        self.write(PRESENTATION, self.prs)
        self.write(TYPES, self.types)
        with ZipFile(destination, 'w', ZIP_DEFLATED) as joined:
            for name, content in sorted(self.parts.items()):
                joined.writestr(name, content)


def slide_tree(doc):
    return doc.find('p:cSld/p:spTree', NS)


def new_document(kind):
    doc = E.Element(tag('p:' + kind), nsmap={key: NS[key] for key in ('p', 'r', 'a')})
    content = sub(doc, 'p:cSld')
    graph = sub(content, 'p:spTree')
    metadata = sub(graph, 'p:nvGrpSpPr')
    sub(metadata, 'p:cNvPr', id=1, name='')
    sub(metadata, 'p:cNvGrpSpPr')
    sub(metadata, 'p:nvPr')
    bounds = sub(sub(graph, 'p:grpSpPr'), 'a:xfrm')
    for key, attributes in [
        ('off', {'x': 0, 'y': 0}),
        ('ext', {'cx': 0, 'cy': 0}),
        ('chOff', {'x': 0, 'y': 0}),
        ('chExt', {'cx': 0, 'cy': 0}),
    ]:
        sub(bounds, 'a:' + key, **attributes)
    if kind == 'notesMaster':
        sub(
            doc,
            'p:clrMap',
            bg1='lt1',
            tx1='dk1',
            bg2='lt2',
            tx2='dk2',
            **{f'accent{i}': f'accent{i}' for i in range(1, 7)},
            hlink='hlink',
            folHlink='folHlink',
        )
    else:
        sub(sub(doc, 'p:clrMapOvr'), 'a:masterClrMapping')
    return doc


def shape_info(shape):
    meta = shape.find('p:nvSpPr/p:cNvPr', NS)
    slot = shape.find('p:nvSpPr/p:nvPr/p:ph', NS)
    if meta is None:
        return None
    box = shape.find('p:spPr/a:xfrm', NS)
    bounds = None
    if box is not None:
        start, end = box.find('a:off', NS), box.find('a:ext', NS)
        values = [attr(start, 'x'), attr(start, 'y'), attr(end, 'cx'), attr(end, 'cy')]
        if all(value is not None for value in values):
            bounds = [round(int(value) / EMU, 5) for value in values]
    return {
        'shape_id': int(meta.get('id')),
        'name': meta.get('name'),
        'placeholder': int(slot.get('idx', '0')) if slot is not None else None,
        'placeholder_type': slot.get('type', 'obj') if slot is not None else None,
        'text': '\n'.join(''.join(p.itertext()) for p in shape.findall('p:txBody/a:p', NS)),
        'editable_text': shape.find('p:txBody', NS) is not None,
        'bounds_in': bounds,
    }


def shape_table(doc):
    return [info for shape in slide_tree(doc).findall('p:sp', NS) if (info := shape_info(shape))]


def _safe_box(shapes_list, slide_w, slide_h):
    title_bottom = 1.35
    footer_top = slide_h - 0.55
    for s in shapes_list:
        b = s.get('bounds_in')
        if not b:
            continue
        pt = s.get('placeholder_type')
        if pt in ('title', 'ctrTitle'):
            title_bottom = max(title_bottom, b[1] + b[3] + 0.15)
        elif pt in ('ftr', 'dt', 'sldNum') and b[1] > slide_h * 0.65:
            footer_top = min(footer_top, b[1] - 0.1)
    return [0.6, round(title_bottom, 2), round(max(2.0, slide_w - 1.2), 2), round(max(1.5, footer_top - title_bottom), 2)]


def inventory(package):
    w_in = round(package.width / EMU, 4)
    h_in = round(package.height / EMU, 4)
    layouts = []
    catalog = []
    for idx, part in enumerate(package.layouts(), 1):
        doc = package.read(part)
        shs = shape_table(doc)
        name = attr(doc.find('p:cSld', NS), 'name', doc.get('type'))
        safe_box = _safe_box(shs, w_in, h_in)
        layouts.append({
            'index': idx,
            'part': part,
            'name': name,
            'master': package.related(part, 'slideMaster'),
            'safe_content_box_in': safe_box,
            'shapes': shs,
        })
        ph_desc = ', '.join(f"idx={s['placeholder']}({s['placeholder_type']})" for s in shs if s['placeholder'] is not None)
        catalog.append(f"[{idx}] {name} | safe_box={safe_box} | placeholders: [{ph_desc}]")
    slides = [
        {
            'position': i,
            'part': item[2],
            'layout': package.related(item[2], 'slideLayout'),
            'notes_part': package.related(item[2], 'notesSlide'),
            'shapes': shape_table(package.read(item[2])),
        }
        for i, item in enumerate(package.slides, 1)
    ]
    return {'size_in': [w_in, h_in], 'layout_catalog': catalog, 'layouts': layouts, 'slides': slides}


def selected_shape(doc, selection):
    selector = [item for item in ('shape_id', 'placeholder') if item in selection]
    if len(selector) != 1 or type(selection[selector[0]]) is not int:
        raise ValueError('each text operation must select one shape_id or placeholder integer')
    field = selector[0]
    hits = [
        shape
        for shape in slide_tree(doc).findall('p:sp', NS)
        if (info := shape_info(shape)) and info[field] == selection[field]
    ]
    if len(hits) != 1:
        raise ValueError(f'{field}={selection[field]} matched {len(hits)} editable shapes')
    if hits[0].find('p:txBody', NS) is None:
        raise ValueError(f'{field}={selection[field]} is not a text slot')
    return hits[0]


def _append_rich_runs(paragraph, line, base_style=None, font=None, font_size=None, color=None, bold=False, lang='en-US'):
    """Parse **bold** inline markdown into native OOXML runs while preserving template run styles."""
    segments = re.split(r'(\*\*.*?\*\*)', str(line))
    if len(segments) == 1 and segments[0] == '':
        segments = ['']
    for seg in segments:
        if not seg and len(segments) > 1:
            continue
        is_bold = bold
        txt = seg
        if seg.startswith('**') and seg.endswith('**') and len(seg) >= 4:
            is_bold = True
            txt = seg[2:-2]
        run = sub(paragraph, 'a:r')
        if base_style is not None:
            rp = deepcopy(base_style)
            rp.tag = tag('a:rPr')
            if is_bold:
                rp.set('b', '1')
            run.append(rp)
        else:
            attrs = dict(lang=lang)
            if font_size is not None:
                attrs['sz'] = str(round(font_size * 100))
            if is_bold:
                attrs['b'] = '1'
            rp = sub(run, 'a:rPr', **attrs)
            if color:
                sub(sub(rp, 'a:solidFill'), 'a:srgbClr', val=color)
            if font:
                sub(rp, 'a:latin', typeface=font)
                sub(rp, 'a:ea', typeface=font)
            elif re.search(r'[\u4e00-\u9fff]', txt):
                sub(rp, 'a:ea', typeface='Noto Sans CJK SC')
        sub(run, 'a:t').text = txt


def set_text(shape, replacement):
    body = shape.find('p:txBody', NS)
    existing = body.findall('a:p', NS)
    replacements = replacement if isinstance(replacement, list) else str(replacement).split('\n')
    if not replacements:
        replacements = ['']
    for part in existing:
        body.remove(part)
    for index, value in enumerate(replacements):
        previous = existing[min(index, len(existing) - 1)] if existing else None
        paragraph = sub(body, 'a:p')
        settings = previous.find('a:pPr', NS) if previous is not None else None
        style = previous.find('a:r/a:rPr', NS) if previous is not None else None
        end = previous.find('a:endParaRPr', NS) if previous is not None else None
        if settings is not None:
            paragraph.append(deepcopy(settings))
        _append_rich_runs(paragraph, str(value), base_style=style)
        if end is not None:
            paragraph.append(deepcopy(end))


def note_shape(doc):
    tree = slide_tree(doc)
    hits = [
        shape
        for shape in tree.findall('p:sp', NS)
        if attr(shape.find('p:nvSpPr/p:nvPr/p:ph', NS), 'type') == 'body'
    ]
    if hits:
        return hits[0]
    existing_ids = [int(c.get('id')) for c in tree.iter(tag('p:cNvPr'))]
    shape = sub(tree, 'p:sp')
    meta = sub(shape, 'p:nvSpPr')
    sub(meta, 'p:cNvPr', id=max(existing_ids, default=1) + 1, name='Speaker notes')
    sub(meta, 'p:cNvSpPr')
    sub(sub(meta, 'p:nvPr'), 'p:ph', type='body', idx=1)
    sub(shape, 'p:spPr')
    body = sub(shape, 'p:txBody')
    sub(body, 'a:bodyPr')
    sub(body, 'a:lstStyle')
    sub(body, 'a:p')
    return shape


def note_master(package):
    master = package.related(PRESENTATION, 'notesMaster')
    if master:
        return master
    master = package.part_number('ppt/notesMasters/notesMaster')
    doc = new_document('notesMaster')
    shape = note_shape(doc)
    transform = sub(shape.find('p:spPr', NS), 'a:xfrm')
    sub(transform, 'a:off', x=EMU // 2, y=4 * EMU)
    sub(transform, 'a:ext', cx=6 * EMU, cy=4 * EMU)
    sub(doc, 'p:notesStyle')
    package.write(master, doc)
    package.override(master, 'notesMaster')
    theme = next((name for name in sorted(package.parts) if re.fullmatch(r'ppt/theme/theme\d+\.xml', name)), None)
    if theme is None:
        raise ValueError('template needs a PowerPoint theme for a new notes master')
    package.relate(master, theme, 'theme')
    rid = package.relate(PRESENTATION, master, 'notesMaster')
    listing = package.prs.find('p:notesMasterIdLst', NS)
    if listing is None:
        listing = E.Element(tag('p:notesMasterIdLst'))
        handout = package.prs.find('p:handoutMasterIdLst', NS)
        package.prs.insert(package.prs.index(handout if handout is not None else package.slide_list), listing)
    sub(listing, 'p:notesMasterId').set(tag('r:id'), rid)
    return master


def write_notes(package, slide_part, paragraphs):
    note_part = package.related(slide_part, 'notesSlide')
    if note_part:
        note = package.read(note_part)
    else:
        note_part = package.part_number('ppt/notesSlides/notesSlide')
        note = new_document('notes')
        master = note_master(package)
        package.relate(slide_part, note_part, 'notesSlide')
        package.relate(note_part, slide_part, 'slide')
        package.relate(note_part, master, 'notesMaster')
        package.override(note_part, 'notesSlide')
    set_text(note_shape(note), paragraphs)
    package.write(note_part, note)
    return note_part


def _next_shape_id(tree):
    return max([int(element.get('id')) for element in tree.iter(tag('p:cNvPr'))] + [1]) + 1


def add_image(package, slide_part, doc, asset, directory):
    from PIL import Image
    path = (directory / asset['source']).resolve()
    raw = path.read_bytes()
    with Image.open(path) as im:
        pw, ph = im.size
        fmt = im.format
    ext_map = {'PNG': ('.png', 'image/png'), 'JPEG': ('.jpg', 'image/jpeg'), 'GIF': ('.gif', 'image/gif'), 'TIFF': ('.tiff', 'image/tiff')}
    if fmt not in ext_map:
        raise ValueError(f'{asset.get("id", path.name)}: unsupported image format {fmt}')
    ext, mime = ext_map[fmt]
    scaled = [float(value) for value in asset['box_in']]
    if len(scaled) != 4 or not all(math.isfinite(value) for value in scaled):
        raise ValueError(f'{asset.get("id", path.name)}: figure placement needs four finite bounds')
    x, y, w, h = [round(value * EMU) for value in scaled]
    if min(w, h, pw, ph) <= 0:
        raise ValueError(f'{asset.get("id", path.name)}: figure dimensions must be positive')
    ratio = min(w / pw, h / ph)
    aw, ah = round(pw * ratio), round(ph * ratio)
    x, y = x + (w - aw) // 2, y + (h - ah) // 2
    image = package.part_number('ppt/media/image', extension=ext)
    package.parts[image] = raw
    package.default_type(ext.lstrip('.'), mime)
    rid = package.relate(slide_part, image, 'image')
    tree = slide_tree(doc)
    ident = _next_shape_id(tree)
    pic = sub(tree, 'p:pic')
    nv_pic = sub(pic, 'p:nvPicPr')
    sub(nv_pic, 'p:cNvPr', id=ident, name=asset.get('id', path.name), descr=asset.get('alt', 'Source figure'))
    sub(sub(nv_pic, 'p:cNvPicPr'), 'a:picLocks', noChangeAspect=1)
    sub(nv_pic, 'p:nvPr')
    fill = sub(pic, 'p:blipFill')
    sub(fill, 'a:blip').set(tag('r:embed'), rid)
    sub(sub(fill, 'a:stretch'), 'a:fillRect')
    part = sub(pic, 'p:spPr')
    transform = sub(part, 'a:xfrm')
    sub(transform, 'a:off', x=x, y=y)
    sub(transform, 'a:ext', cx=aw, cy=ah)
    sub(sub(part, 'a:prstGeom', prst='rect'), 'a:avLst')
    return {
        'id': asset.get('id', path.name),
        'source': str(path),
        'sha256': sha(raw),
        'shape_id': ident,
        'bounds_in': [round(v / EMU, 5) for v in (x, y, aw, ah)],
    }


def add_textbox(doc, box_spec):
    tree = slide_tree(doc)
    ident = _next_shape_id(tree)
    sp = sub(tree, 'p:sp')
    nv = sub(sp, 'p:nvSpPr')
    sub(nv, 'p:cNvPr', id=ident, name=box_spec.get('name', f'Textbox {ident}'))
    sub(nv, 'p:cNvSpPr', txBox='1')
    sub(nv, 'p:nvPr')
    pr = sub(sp, 'p:spPr')
    x, y, w, h = [round(float(v) * EMU) for v in box_spec['box_in']]
    xfrm = sub(pr, 'a:xfrm')
    sub(xfrm, 'a:off', x=x, y=y)
    sub(xfrm, 'a:ext', cx=w, cy=h)
    sub(sub(pr, 'a:prstGeom', prst=box_spec.get('geometry', 'rect')), 'a:avLst')
    has_style = bool(box_spec.get('fill') or box_spec.get('line'))
    if box_spec.get('fill'):
        sub(sub(pr, 'a:solidFill'), 'a:srgbClr', val=box_spec['fill'])
    else:
        sub(pr, 'a:noFill')
    ln = sub(pr, 'a:ln')
    if box_spec.get('line'):
        sub(sub(ln, 'a:solidFill'), 'a:srgbClr', val=box_spec['line'])
    else:
        sub(ln, 'a:noFill')
    pad_h = 91440 if has_style else 36000
    pad_v = 54000 if has_style else 18000
    body = sub(sp, 'p:txBody')
    bpr = sub(body, 'a:bodyPr', wrap='square', lIns=str(pad_h), rIns=str(pad_h), tIns=str(pad_v), bIns=str(pad_v))
    if box_spec.get('auto_fit', True):
        sub(bpr, 'a:normAutofit')
    sub(body, 'a:lstStyle')
    items = box_spec.get('bullets') if box_spec.get('bullets') is not None else str(box_spec.get('text', '')).split('\n')
    is_bullet = box_spec.get('bullets') is not None or bool(box_spec.get('bullet'))
    for line in items:
        p = sub(body, 'a:p')
        pp_el = sub(p, 'a:pPr', algn=box_spec.get('align', 'l'))
        if is_bullet and str(line).strip():
            sub(sub(pp_el, 'a:spcAft'), 'a:spcPts', val=str(box_spec.get('space_after_pt', 6) * 100))
            pp_el.set('marL', '228600')
            pp_el.set('indent', '-228600')
            sub(pp_el, 'a:buChar', char='•')
        else:
            sub(pp_el, 'a:buNone')
        _append_rich_runs(
            p,
            line,
            font=box_spec.get('font'),
            font_size=box_spec.get('font_size', 16),
            color=box_spec.get('color', '1E293B'),
            bold=bool(box_spec.get('bold')),
        )
    return ident


def add_table(doc, tbl_spec):
    rows = tbl_spec['rows']
    if not rows or not rows[0] or len({len(r) for r in rows}) != 1:
        raise ValueError('table rows must be rectangular')
    tree = slide_tree(doc)
    ident = _next_shape_id(tree)
    gf = sub(tree, 'p:graphicFrame')
    nv = sub(gf, 'p:nvGraphicFramePr')
    sub(nv, 'p:cNvPr', id=ident, name=tbl_spec.get('name', f'Table {ident}'))
    sub(nv, 'p:cNvGraphicFramePr')
    sub(nv, 'p:nvPr')
    x, y, w, h = [round(float(v) * EMU) for v in tbl_spec['box_in']]
    xfrm = sub(gf, 'p:xfrm')
    sub(xfrm, 'a:off', x=x, y=y)
    sub(xfrm, 'a:ext', cx=w, cy=h)
    gd = sub(sub(gf, 'a:graphic'), 'a:graphicData', uri='http://schemas.openxmlformats.org/drawingml/2006/table')
    tbl = sub(gd, 'a:tbl')
    sub(tbl, 'a:tblPr', firstRow='1', bandRow='1')
    grid = sub(tbl, 'a:tblGrid')
    for _ in rows[0]:
        sub(grid, 'a:gridCol', w=round(w / len(rows[0])))
    header_fill = tbl_spec.get('header_fill', 'E2E8F0')
    stripe_fill = tbl_spec.get('stripe_fill', 'F8FAFC')
    font_size = tbl_spec.get('font_size', 14)
    color = tbl_spec.get('color', '1E293B')
    for ri, row in enumerate(rows):
        tr = sub(tbl, 'a:tr', h=round(h / len(rows)))
        for val in row:
            tc = sub(tr, 'a:tc')
            body = sub(tc, 'a:txBody')
            sub(body, 'a:bodyPr', wrap='square')
            sub(body, 'a:lstStyle')
            p = sub(body, 'a:p')
            _append_rich_runs(p, str(val), font=tbl_spec.get('font'), font_size=font_size, color=color, bold=(ri == 0))
            pr = sub(tc, 'a:tcPr', marL='72000', marR='72000', marT='36000', marB='36000', anchor='ctr')
            for bn in ('lnL', 'lnR', 'lnT', 'lnB'):
                ln = sub(pr, f'a:{bn}', w='6350')
                if bn in ('lnT', 'lnB'):
                    sub(sub(ln, 'a:solidFill'), 'a:srgbClr', val='CBD5E1')
                else:
                    sub(ln, 'a:noFill')
            bg = header_fill if ri == 0 else (stripe_fill if ri % 2 == 0 else 'FFFFFF')
            sub(sub(pr, 'a:solidFill'), 'a:srgbClr', val=bg)
    return ident


def _colname(n):
    out = ''
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _workbook_bytes(categories, series):
    p = Package()
    ct = E.Element(tag('ct:Types'), nsmap={None: NS['ct']})
    sub(ct, 'ct:Default', Extension='rels', ContentType='application/vnd.openxmlformats-package.relationships+xml')
    sub(ct, 'ct:Default', Extension='xml', ContentType='application/xml')
    p.parts['[Content_Types].xml'] = E.tostring(ct, xml_declaration=True, encoding='UTF-8', standalone=True)
    rs = E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})
    sub(rs, 'rel:Relationship', Id='rId1', Type=DOC_REL + 'officeDocument', Target='xl/workbook.xml')
    p.parts['_rels/.rels'] = E.tostring(rs, xml_declaration=True, encoding='UTF-8', standalone=True)
    wb = E.Element(tag('s:workbook'), nsmap={None: NS['s'], 'r': NS['r']})
    sub(sub(wb, 's:sheets'), 's:sheet', name='Data', sheetId='1', **{tag('r:id'): 'rId1'})
    p.write('xl/workbook.xml', wb)
    p.relate('xl/workbook.xml', 'xl/worksheets/sheet1.xml', 'worksheet')
    p.types = ct
    p.override('xl/workbook.xml', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
    ws = E.Element(tag('s:worksheet'), nsmap={None: NS['s']})
    sd = sub(ws, 's:sheetData')
    rows = [['Category'] + [s['name'] for s in series]] + [[c] + [s['values'][i] for s in series] for i, c in enumerate(categories)]
    for ri, row in enumerate(rows, 1):
        rr = sub(sd, 's:row', r=ri)
        for ci, v in enumerate(row, 1):
            cell = sub(rr, 's:c', r=f'{_colname(ci)}{ri}')
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                sub(cell, 's:v').text = str(v)
            else:
                cell.set('t', 'inlineStr')
                sub(sub(cell, 's:is'), 's:t').text = str(v)
    p.write('xl/worksheets/sheet1.xml', ws)
    p.override('xl/worksheets/sheet1.xml', 'application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
    p.parts['[Content_Types].xml'] = E.tostring(p.types, xml_declaration=True, encoding='UTF-8', standalone=True)
    bio = io.BytesIO()
    with ZipFile(bio, 'w', ZIP_DEFLATED) as z:
        for n, d in sorted(p.parts.items()):
            z.writestr(n, d)
    return bio.getvalue()


def add_chart(package, slide_part, doc, ch_spec):
    cats = ch_spec['categories']
    series = ch_spec['series']
    kind = ch_spec.get('chart_type', 'column')
    if kind not in ('column', 'bar', 'line'):
        raise ValueError('chart_type must be column, bar, or line')
    name = package.part_number('ppt/charts/chart', extension='.xml')
    book = package.part_number('ppt/embeddings/data', extension='.xlsx')
    package.parts[book] = _workbook_bytes(cats, series)
    package.override(book, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    cs = E.Element(tag('c:chartSpace'), nsmap={k: NS[k] for k in ('c', 'a', 'r')})
    sub(cs, 'c:lang', val='en-US')
    ch = sub(cs, 'c:chart')
    sub(ch, 'c:autoTitleDeleted', val='1')
    plot = sub(ch, 'c:plotArea')
    sub(plot, 'c:layout')
    typ = sub(plot, 'c:lineChart' if kind == 'line' else 'c:barChart')
    if kind in ('column', 'bar'):
        sub(typ, 'c:barDir', val='col' if kind == 'column' else 'bar')
    sub(typ, 'c:grouping', val='standard' if kind == 'line' else 'clustered')
    colors = ch_spec.get('colors', ['245C89', 'D07C34', '559E83', '8A6DB1'])
    for i, spec in enumerate(series):
        s = sub(typ, 'c:ser')
        sub(s, 'c:idx', val=i)
        sub(s, 'c:order', val=i)
        sr = sub(sub(s, 'c:tx'), 'c:strRef')
        sub(sr, 'c:f').text = f'Data!${_colname(i + 2)}$1'
        cache = sub(sr, 'c:strCache')
        sub(cache, 'c:ptCount', val='1')
        sub(sub(cache, 'c:pt', idx='0'), 'c:v').text = spec['name']
        sp = sub(s, 'c:spPr')
        fill = sub(sub(sp, 'a:ln', w='25400'), 'a:solidFill') if kind == 'line' else sub(sp, 'a:solidFill')
        sub(fill, 'a:srgbClr', val=colors[i % len(colors)])
        cr = sub(sub(s, 'c:cat'), 'c:strRef')
        sub(cr, 'c:f').text = f'Data!$A$2:$A${len(cats) + 1}'
        cc = sub(cr, 'c:strCache')
        sub(cc, 'c:ptCount', val=len(cats))
        for j, v in enumerate(cats):
            sub(sub(cc, 'c:pt', idx=j), 'c:v').text = str(v)
        vr = sub(sub(s, 'c:val'), 'c:numRef')
        sub(vr, 'c:f').text = f'Data!${_colname(i + 2)}$2:${_colname(i + 2)}${len(cats) + 1}'
        vc = sub(vr, 'c:numCache')
        sub(vc, 'c:formatCode').text = ch_spec.get('number_format', '0.00')
        sub(vc, 'c:ptCount', val=len(cats))
        for j, v in enumerate(spec['values']):
            sub(sub(vc, 'c:pt', idx=j), 'c:v').text = str(v)
    if ch_spec.get('show_values'):
        dl = sub(typ, 'c:dLbls')
        sub(dl, 'c:showVal', val='1')
        sub(dl, 'c:showCatName', val='0')
        sub(dl, 'c:showSerName', val='0')
    for ident in (100, 200):
        sub(typ, 'c:axId', val=ident)
    cat_pos, val_pos = ('l', 'b') if kind == 'bar' else ('b', 'l')
    for axis, ident, cross, pos in [('catAx', 100, 200, cat_pos), ('valAx', 200, 100, val_pos)]:
        ax = sub(plot, 'c:' + axis)
        sub(ax, 'c:axId', val=ident)
        sc = sub(ax, 'c:scaling')
        sub(sc, 'c:orientation', val='minMax')
        sub(ax, 'c:delete', val='0')
        sub(ax, 'c:axPos', val=pos)
        if axis == 'valAx':
            sub(ax, 'c:majorGridlines')
            sub(ax, 'c:numFmt', formatCode=ch_spec.get('number_format', '0.00'), sourceLinked='0')
        sub(ax, 'c:tickLblPos', val='nextTo')
        sub(ax, 'c:crossAx', val=cross)
        sub(ax, 'c:crosses', val='autoZero')
        if axis == 'catAx':
            sub(ax, 'c:auto', val='1')
            sub(ax, 'c:lblAlgn', val='ctr')
            sub(ax, 'c:lblOffset', val='100')
        else:
            sub(ax, 'c:crossBetween', val='between')
    legend = sub(ch, 'c:legend')
    sub(legend, 'c:legendPos', val='b')
    sub(legend, 'c:overlay', val='0')
    sub(ch, 'c:plotVisOnly', val='1')
    sub(ch, 'c:dispBlanksAs', val='gap')
    rid = package.relate(name, book, 'package')
    ext = sub(cs, 'c:externalData', **{tag('r:id'): rid})
    sub(ext, 'c:autoUpdate', val='0')
    package.write(name, cs)
    package.override(name, 'application/vnd.openxmlformats-officedocument.drawingml.chart+xml')
    tree = slide_tree(doc)
    ident = _next_shape_id(tree)
    gf = sub(tree, 'p:graphicFrame')
    nv = sub(gf, 'p:nvGraphicFramePr')
    sub(nv, 'p:cNvPr', id=ident, name=ch_spec.get('name', f'Chart {ident}'))
    sub(nv, 'p:cNvGraphicFramePr')
    sub(nv, 'p:nvPr')
    x, y, w, h = [round(float(v) * EMU) for v in ch_spec['box_in']]
    xfrm = sub(gf, 'p:xfrm')
    sub(xfrm, 'a:off', x=x, y=y)
    sub(xfrm, 'a:ext', cx=w, cy=h)
    gd = sub(sub(gf, 'a:graphic'), 'a:graphicData', uri=NS['c'])
    crid = package.relate(slide_part, name, 'chart')
    sub(gd, 'c:chart', **{tag('r:id'): crid})
    return ident


def open_slide(package, plan, seen, newid, orig_docs=None):
    layouts = package.layouts()
    if 'source_slide' in plan and plan['source_slide'] is not None:
        pos = plan['source_slide']
        if type(pos) is not int or not 1 <= pos <= len(package.slides):
            raise ValueError(f'{plan.get("id", pos)}: source_slide must be 1..{len(package.slides)}')
        if pos not in seen:
            seen.add(pos)
            oldid, rid, part = package.slides[pos - 1]
            return oldid, rid, part, package.read(part), package.related(part, 'slideLayout')
        # If the same template slide is reused multiple times, clone the UNMUTATED original slide AND its relationships!
        _, _, src_part = package.slides[pos - 1]
        layout = package.related(src_part, 'slideLayout')
        part = package.part_number('ppt/slides/slide')
        doc = deepcopy(orig_docs[src_part]) if (orig_docs and src_part in orig_docs) else deepcopy(package.read(src_part))
        package.clone_shape_references(doc, src_part, part)
        package.override(part, 'slide')
        rid = package.relate(PRESENTATION, part, 'slide')
        package.relate(part, layout, 'slideLayout')
        return str(newid), rid, part, doc, layout

    if 'layout_index' in plan and plan['layout_index'] is not None:
        lidx = int(plan['layout_index'])
        if not 1 <= lidx <= len(layouts):
            raise ValueError(f'{plan.get("id", lidx)}: layout_index out of range 1..{len(layouts)}')
        layout = layouts[lidx - 1]
    elif 'layout' in plan and plan['layout']:
        layout = plan['layout']
        if layout not in package.parts:
            raise ValueError(f'{plan.get("id", layout)}: layout not found in template')
    else:
        layout = layouts[0]

    original = package.read(layout)
    doc = new_document('sld')
    tree = slide_tree(doc)
    part = package.part_number('ppt/slides/slide')
    for shape in slide_tree(original).findall('p:sp', NS):
        ph = shape.find('p:nvSpPr/p:nvPr/p:ph', NS)
        if ph is not None:
            candidate = deepcopy(shape)
            package.clone_shape_references(candidate, layout, part)
            own_info = candidate.find('p:nvSpPr/p:cNvPr', NS)
            own_info.set('id', str(_next_shape_id(tree)))
            if ph.get('type') not in ('dt', 'ftr', 'sldNum') and candidate.find('p:txBody', NS) is not None:
                set_text(candidate, [''])
            tree.append(candidate)
    package.override(part, 'slide')
    rid = package.relate(PRESENTATION, part, 'slide')
    package.relate(part, layout, 'slideLayout')
    return str(newid), rid, part, doc, layout


def build(spec_path, output, report):
    spec = json.loads(spec_path.read_text(encoding='utf-8-sig'))
    directory = spec_path.resolve().parent
    base = (directory / spec['template']).resolve()
    if output.resolve() == base:
        raise ValueError('output deck must not overwrite input template')
    package = Package(base)
    original_shared = {
        name: sha(data)
        for name, data in package.parts.items()
        if re.match(r'ppt/(slideMasters|slideLayouts|theme)/', name)
    }
    plans = spec.get('slides', [])
    if not plans:
        raise ValueError('plan must contain at least one slide')
    slide_data = []
    orig_docs = {item[2]: deepcopy(package.read(item[2])) for item in package.slides}
    reused = set()
    highest_id = max((int(row[0]) for row in package.slides), default=255)
    for order, plan in enumerate(plans, 1):
        sid = plan.get('id', f's{order}')
        oldid, rid, part, doc, layout = open_slide(package, deepcopy(plan), reused, highest_id + order, orig_docs=orig_docs)
        clear_phs = plan.get('clear_placeholders')
        if clear_phs:
            for sh in slide_tree(doc).findall('p:sp', NS):
                info = shape_info(sh)
                if info and info['placeholder'] is not None and info['editable_text']:
                    if clear_phs is True or (isinstance(clear_phs, list) and info['placeholder'] in clear_phs):
                        set_text(sh, [''])
        operations = []
        for operation in plan.get('text', []):
            if 'paragraphs' not in operation:
                continue
            if ('layout' in plan or 'layout_index' in plan) and 'shape_id' in operation:
                operation = {**operation, 'placeholder': shape_info(selected_shape(package.read(layout), operation))['placeholder']}
                operation.pop('shape_id')
            shape = selected_shape(doc, operation)
            ident = shape_info(shape)['shape_id']
            set_text(shape, operation['paragraphs'])
            operations.append({'shape_id': ident})
        figures = [add_image(package, part, doc, asset, directory) for asset in plan.get('figures', [])]
        textboxes = [add_textbox(doc, tb) for tb in plan.get('textboxes', [])]
        tables = [add_table(doc, tb) for tb in plan.get('tables', [])]
        charts = [add_chart(package, part, doc, ch) for ch in plan.get('charts', [])]
        note_text = str(plan.get('notes') or '').strip()
        note = write_notes(package, part, note_text.splitlines()) if note_text else package.related(part, 'notesSlide')
        package.write(part, doc)
        slide_data.append({
            'position': order,
            'id': sid,
            'layout': layout,
            'source_slide': plan.get('source_slide'),
            'slide_part': part,
            'notes_part': note,
            'revised_shapes': operations,
            'figures': figures,
            'textboxes': textboxes,
            'tables': tables,
            'charts': charts,
            'slide_id': oldid,
            'relationship_id': rid,
        })
    for child in list(package.slide_list):
        if child.tag == tag('p:sldId'):
            package.slide_list.remove(child)
    for slide in slide_data:
        sub(package.slide_list, 'p:sldId', id=slide['slide_id']).set(tag('r:id'), slide['relationship_id'])
    if any(sha(package.parts[name]) != checksum for name, checksum in original_shared.items()):
        raise ValueError('working package unexpectedly modified a shared master, layout or theme')
    output.parent.mkdir(parents=True, exist_ok=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        draft = Path(tmp) / output.name
        package.save(draft)
        draft.replace(output)
    summary = {
        'version': '3.0.0',
        'template': str(base),
        'template_sha256': sha(base.read_bytes()),
        'slides': slide_data,
        'slide_count': len(slide_data),
        'shared_template_parts_unchanged': len(original_shared),
        'pptx_sha256': sha(output.read_bytes()),
    }
    report.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return {'slides': len(slide_data), 'audit': str(report)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    inspect_p = actions.add_parser('inspect')
    inspect_p.add_argument('template', type=Path)
    inspect_p.add_argument('--out', required=True, type=Path)
    compile_deck = actions.add_parser('build')
    compile_deck.add_argument('plan', type=Path)
    compile_deck.add_argument('--pptx', required=True, type=Path)
    compile_deck.add_argument('--audit', required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == 'inspect':
            if args.template.resolve() == args.out.resolve():
                raise ValueError('inventory must not overwrite its input template')
            data = inventory(Package(args.template))
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
            print(json.dumps({'slides': len(data['slides']), 'layouts': len(data['layouts'])}))
        else:
            print(json.dumps(build(args.plan, args.pptx, args.audit), ensure_ascii=True))
    except (OSError, BadZipFile, E.XMLSyntaxError, TypeError, ValueError, KeyError) as error:
        parser.exit(2, f'deck: {error}\n')


if __name__ == '__main__':
    main()
