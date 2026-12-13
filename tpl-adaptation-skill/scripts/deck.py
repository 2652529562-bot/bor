#!/usr/bin/env python3
"""Inspect and populate editable slide slots without rewriting shared PowerPoint parts."""

import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import posixpath as pp
import re
import struct
from tempfile import TemporaryDirectory
import unicodedata
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

from lxml import etree as E


NS = {'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
      'rel': 'http://schemas.openxmlformats.org/package/2006/relationships',
      'ct': 'http://schemas.openxmlformats.org/package/2006/content-types'}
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
    def __init__(self, path):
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
        self.slides = [(row.get('id'), row.get(tag('r:id')), target(PRESENTATION, relations[row.get(tag('r:id'))].get('Target')))
                       for row in self.slide_list]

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
                        raise ValueError(f'{layout}: placeholder references missing relationship {rid}')
                    destination = relationship.get('Target')
                    mode = relationship.get('TargetMode')
                    if mode != 'External':
                        resolved = target(layout, destination)
                        if resolved not in self.parts:
                            raise ValueError(f'{layout}: placeholder references missing part {resolved}')
                        destination = pp.relpath(resolved, pp.dirname(slide))
                    child.set(name, self.attach(slide, destination, relationship.get('Type'), mode))

    def related(self, part, kind):
        for item in self.relations(part).values():
            if item.get('Type') == DOC_REL + kind and item.get('TargetMode') != 'External':
                return target(part, item.get('Target'))
        return None

    def part_number(self, base, extension='.xml'):
        highest = max((int(m[1]) for name in self.parts
                       if (m := re.fullmatch(re.escape(base) + r'(\d+)' + re.escape(extension), name))), default=0)
        return f'{base}{highest + 1}{extension}'

    def override(self, path, kind):
        full = '/' + path
        if not any(doc.get('PartName') == full for doc in self.types):
            sub(self.types, 'ct:Override', PartName=full, ContentType=PML_TYPES + kind + '+xml')

    def png_type(self):
        if not any((item.get('Extension') or '').lower() == 'png' for item in self.types):
            node = E.Element(tag('ct:Default'), Extension='png', ContentType='image/png')
            self.types.insert(0, node)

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
            for name, content in self.parts.items():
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
    for key, attributes in [('off', {'x': 0, 'y': 0}), ('ext', {'cx': 0, 'cy': 0}),
                            ('chOff', {'x': 0, 'y': 0}), ('chExt', {'cx': 0, 'cy': 0})]:
        sub(bounds, 'a:' + key, **attributes)
    if kind == 'notesMaster':
        sub(doc, 'p:clrMap', bg1='lt1', tx1='dk1', bg2='lt2', tx2='dk2', **{f'accent{i}': f'accent{i}' for i in range(1, 7)},
            hlink='hlink', folHlink='folHlink')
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
    return {'shape_id': int(meta.get('id')), 'name': meta.get('name'),
            'placeholder': int(slot.get('idx', '0')) if slot is not None else None,
            'placeholder_type': slot.get('type', 'obj') if slot is not None else None,
            'text': '\n'.join(''.join(p.itertext()) for p in shape.findall('p:txBody/a:p/a:r/a:t', NS)),
            'editable_text': shape.find('p:txBody', NS) is not None, 'bounds_in': bounds}


def shape_table(doc):
    return [info for shape in slide_tree(doc).findall('p:sp', NS) if (info := shape_info(shape))]


def inventory(package):
    layouts = []
    for part in sorted(package.parts):
        if re.fullmatch(r'ppt/slideLayouts/slideLayout\d+\.xml', part):
            doc = package.read(part)
            layouts.append({'part': part, 'name': attr(doc.find('p:cSld', NS), 'name', doc.get('type')),
                            'master': package.related(part, 'slideMaster'), 'shapes': shape_table(doc)})
    slides = [{'position': i, 'part': item[2], 'layout': package.related(item[2], 'slideLayout'),
               'notes_part': package.related(item[2], 'notesSlide'), 'shapes': shape_table(package.read(item[2]))}
              for i, item in enumerate(package.slides, 1)]
    return {'size_in': [package.width / EMU, package.height / EMU], 'layouts': layouts, 'slides': slides}


def selected_shape(doc, selection):
    selector = [item for item in ('shape_id', 'placeholder') if item in selection]
    if len(selector) != 1 or type(selection[selector[0]]) is not int:
        raise ValueError('each text operation must select one shape_id or placeholder integer')
    field = selector[0]
    hits = [shape for shape in slide_tree(doc).findall('p:sp', NS)
            if (info := shape_info(shape)) and info[field] == selection[field]]
    if len(hits) != 1:
        raise ValueError(f'{field}={selection[field]} matched {len(hits)} editable shapes')
    if hits[0].find('p:txBody', NS) is None:
        raise ValueError(f'{field}={selection[field]} is not a text slot')
    return hits[0]


def set_text(shape, replacement):
    body = shape.find('p:txBody', NS)
    existing = body.findall('a:p', NS)
    replacements = replacement if isinstance(replacement, list) else replacement.split('\n')
    if not replacements or any(not isinstance(value, str) for value in replacements):
        raise ValueError('paragraphs needs at least one string')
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
        if value:
            run = sub(paragraph, 'a:r')
            if style is not None:
                run.append(deepcopy(style))
            sub(run, 'a:t').text = value
        if end is not None:
            paragraph.append(deepcopy(end))


def note_shape(doc):
    tree = slide_tree(doc)
    hits = [shape for shape in tree.findall('p:sp', NS)
            if attr(shape.find('p:nvSpPr/p:nvPr/p:ph', NS), 'type') == 'body']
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


def add_png(package, slide_part, doc, asset, directory):
    path = (directory / asset['source']).resolve()
    raw = path.read_bytes()
    if len(raw) < 33 or raw[:8] != b'\x89PNG\r\n\x1a\n' or raw[12:16] != b'IHDR':
        raise ValueError(f'{asset["id"]}: expected a source PNG')
    pw, ph = struct.unpack_from('>II', raw, 16)
    scaled = [float(value) for value in asset['box_in']]
    if len(scaled) != 4 or not all(math.isfinite(value) for value in scaled):
        raise ValueError(f'{asset["id"]}: figure placement needs four finite bounds')
    x, y, w, h = [round(value * EMU) for value in scaled]
    if min(x, y) < 0 or min(w, h, pw, ph) <= 0 or x + w > package.width or y + h > package.height:
        raise ValueError(f'{asset["id"]}: figure box is empty or outside the slide')
    ratio = min(w / pw, h / ph)
    aw, ah = round(pw * ratio), round(ph * ratio)
    x, y = x + (w - aw) // 2, y + (h - ah) // 2
    image = package.part_number('ppt/media/image', extension='.png')
    package.parts[image] = raw
    package.png_type()
    rid = package.relate(slide_part, image, 'image')
    tree = slide_tree(doc)
    ident = max(int(element.get('id')) for element in tree.iter(tag('p:cNvPr'))) + 1
    pic = sub(tree, 'p:pic')
    nv_pic = sub(pic, 'p:nvPicPr')
    sub(nv_pic, 'p:cNvPr', id=ident, name=asset['id'], descr=asset['alt'])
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
    return {'id': asset['id'], 'source': str(path), 'sha256': sha(raw), 'shape_id': ident,
            'evidence': asset['evidence'], 'bounds_in': [round(v / EMU, 5) for v in (x, y, aw, ah)]}


def normalized_text(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def check_pdf_page(key, source, path):
    page = source['pdf_page']
    if type(page) is not int or page < 1 or path.suffix.lower() != '.pdf' or not path.is_file():
        raise ValueError(f'{key}: pdf_page requires a local PDF and a one-based physical page number')
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as error:
        raise ValueError(f'{key}: PDF page verification requires pypdf') from error
    excerpt = source.get('pdf_excerpt')
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError(f'{key}: cannot verify a page in an encrypted source PDF')
        if page > len(reader.pages):
            raise ValueError(f'{key}: PDF physical page {page} is outside the source PDF')
        if excerpt is not None:
            content = normalized_text(reader.pages[page - 1].extract_text() or '')
            if not content:
                raise ValueError(f'{key}: PDF physical page {page} has no extractable text; inspect the rendered page')
            if normalized_text(excerpt) not in content:
                raise ValueError(f'{key}: excerpt not found on PDF physical page {page}')
    except PdfReadError as error:
        raise ValueError(f'{key}: cannot read the source PDF: {error}') from error
    source['pdf_page_check'] = {'physical_page': page, 'excerpt_verified': excerpt is not None}


def source_index(spec, directory):
    data = spec['sources']
    for key, source in data.items():
        if not all(isinstance(source.get(field), str) and source[field].strip() for field in ('source', 'locator', 'statement')):
            raise ValueError(f'{key}: provide source, locator and evidence statement')
        for field in ('pdf_excerpt', 'slide_qualifier'):
            if field in source and (not isinstance(source[field], str) or not source[field].strip()):
                raise ValueError(f'{key}: {field} must be nonempty text when specified')
        if 'pdf_excerpt' in source and 'pdf_page' not in source:
            raise ValueError(f'{key}: pdf_excerpt needs its physical pdf_page')
        path = directory / source['source']
        if path.is_file():
            verified = sha(path.read_bytes())
            if source.get('sha256', verified) != verified:
                raise ValueError(f'{key}: source SHA-256 has changed')
            source['sha256'] = verified
        if 'pdf_page' in source:
            check_pdf_page(key, source, path)
    return data


def references(item, index, default=None):
    refs = item.get('evidence', default)
    if not isinstance(refs, list) or not refs or any(key not in index for key in refs):
        raise ValueError('use a nonempty list of known evidence keys for every slide and figure')
    return refs


def verify_slide_qualifiers(slide_id, doc, note_ids, index):
    required = {key: index[key]['slide_qualifier'] for key in note_ids if 'slide_qualifier' in index[key]}
    if not required:
        return []
    shapes = []
    for shape in slide_tree(doc).iter(tag('p:sp')):
        metadata = shape.find('p:nvSpPr/p:cNvPr', NS)
        if metadata is None or metadata.get('hidden') in ('1', 'true'):
            continue
        paragraphs = shape.findall('p:txBody/a:p', NS)
        content = ' '.join(''.join(p.itertext(tag('a:t'))) for p in paragraphs)
        shapes.append((int(metadata.get('id')), normalized_text(content)))
    checks = []
    for key, phrase in required.items():
        match = next((ident for ident, content in shapes if normalized_text(phrase) in content), None)
        if match is None:
            raise ValueError(f'{slide_id}: {key} requires editable slide qualifier {phrase!r}')
        checks.append({'evidence': key, 'text': phrase, 'shape_id': match})
    return checks


def open_slide(package, plan, seen, newid):
    if ('source_slide' in plan) == ('layout' in plan):
        raise ValueError(f'{plan["id"]}: choose exactly one source_slide or existing layout')
    if 'source_slide' in plan:
        pos = plan['source_slide']
        if type(pos) is not int or pos in seen or not 1 <= pos <= len(package.slides):
            raise ValueError(f'{plan["id"]}: source slide must be a unique existing one-based position')
        seen.add(pos)
        oldid, rid, part = package.slides[pos - 1]
        return oldid, rid, part, package.read(part), package.related(part, 'slideLayout')
    layout = plan['layout']
    if not re.fullmatch(r'ppt/slideLayouts/slideLayout\d+\.xml', layout) or layout not in package.parts:
        raise ValueError(f'{plan["id"]}: requested slide layout is absent from the actual template')
    original = package.read(layout)
    doc = new_document('sld')
    tree = slide_tree(doc)
    part = package.part_number('ppt/slides/slide')
    for operation in plan.get('text', []):
        original_shape = selected_shape(original, operation)
        if shape_info(original_shape)['placeholder'] is None:
            raise ValueError(f'{plan["id"]}: a new slide can clone only actual template placeholders')
        candidate = deepcopy(original_shape)
        package.clone_shape_references(candidate, layout, part)
        own_info = candidate.find('p:nvSpPr/p:cNvPr', NS)
        own_info.set('id', str(max(int(element.get('id')) for element in tree.iter(tag('p:cNvPr'))) + 1))
        tree.append(candidate)
    package.override(part, 'slide')
    rid = package.relate(PRESENTATION, part, 'slide')
    package.relate(part, layout, 'slideLayout')
    return str(newid), rid, part, doc, layout


def build(spec_path, output, report):
    spec = json.loads(spec_path.read_text(encoding='utf-8-sig'))
    directory = spec_path.resolve().parent
    base = (directory / spec['template']).resolve()
    if len({spec_path.resolve(), base, output.resolve(), report.resolve()}) != 4:
        raise ValueError('spec, input template, output deck and evidence ledger require separate paths')
    package = Package(base)
    original_shared = {name: sha(data) for name, data in package.parts.items()
                       if re.match(r'ppt/(slideMasters|slideLayouts|theme)/', name)}
    index = source_index(spec, directory)
    plans = spec['slides']
    if not 1 <= len(plans) == spec['slide_count'] or len({slide['id'] for slide in plans}) != len(plans):
        raise ValueError('plan must meet the requested slide count and use distinct slide IDs')
    if not spec['audience'].strip() or not all(type(slide['seconds']) is int and slide['seconds'] > 0 for slide in plans):
        raise ValueError('define the audience and positive integer seconds for each slide')
    seconds = sum(slide['seconds'] for slide in plans)
    if seconds > spec['duration_seconds']:
        raise ValueError('planned times exceed the requested speaking duration')
    slide_data = []
    reused = set()
    highest_id = max((int(row[0]) for row in package.slides), default=255)
    for order, plan in enumerate(plans, 1):
        refs = references(plan, index)
        if not plan['claim'].strip() or not plan['notes'].strip():
            raise ValueError(f'{plan["id"]}: provide the central claim and actual speaker notes')
        oldid, rid, part, doc, layout = open_slide(package, deepcopy(plan), reused, highest_id + order)
        operations = []
        changed = set()
        for operation in plan.get('text', []):
            if 'layout' in plan and 'shape_id' in operation:
                operation = {**operation, 'placeholder': shape_info(selected_shape(package.read(layout), operation))['placeholder']}
                operation.pop('shape_id')
            shape = selected_shape(doc, operation)
            ident = shape_info(shape)['shape_id']
            if ident in changed:
                raise ValueError(f'{plan["id"]}: selected the same text slot twice')
            changed.add(ident)
            set_text(shape, operation['paragraphs'])
            operations.append({'shape_id': ident, 'evidence': references(operation, index, refs)})
        figures = []
        for asset in plan.get('figures', []):
            references(asset, index)
            figures.append(add_png(package, part, doc, asset, directory))
        note_ids = list(dict.fromkeys([*refs, *(ref for obj in [*operations, *figures] for ref in obj['evidence'])]))
        qualifiers = verify_slide_qualifiers(plan['id'], doc, note_ids, index)
        notes = [*plan['notes'].splitlines(), '', 'Evidence',
                 *(f'{k}  {index[k]["source"]}  {index[k]["locator"]}' for k in note_ids)]
        note = write_notes(package, part, notes)
        package.write(part, doc)
        slide_data.append({'position': order, 'id': plan['id'], 'claim': plan['claim'], 'seconds': plan['seconds'],
                           'layout': layout, 'source_slide': plan.get('source_slide'), 'slide_part': part,
                           'notes_part': note, 'evidence': note_ids, 'revised_shapes': operations, 'figures': figures,
                           'qualifiers_verified_in_slide_text': qualifiers,
                           'slide_id': oldid, 'relationship_id': rid})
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
        reopened = Package(draft)
        if len(reopened.slides) != len(slide_data) or any(reopened.related(slide[2], 'notesSlide') is None for slide in reopened.slides):
            raise ValueError('output package failed slide count or speaker notes verification')
        draft.replace(output)
    summary = {'version': '1.1.0', 'template': str(base), 'template_sha256': sha(base.read_bytes()),
               'source_evidence': index, 'audience': spec['audience'], 'planned_seconds': seconds, 'slides': slide_data,
               'expected_slide_count': spec['slide_count'], 'shared_template_parts_unchanged': len(original_shared),
               'pptx_sha256': sha(output.read_bytes()), 'render_status': 'not_checked_by_this_helper'}
    report.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return {'slides': len(slide_data), 'planned_seconds': seconds, 'audit': str(report)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    inspect = actions.add_parser('inspect')
    inspect.add_argument('template', type=Path)
    inspect.add_argument('--out', required=True, type=Path)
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
