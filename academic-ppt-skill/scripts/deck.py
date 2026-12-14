#!/usr/bin/env python3
"""Deterministic native PPTX inspection, building, and scoped editing; Python 3.10+, lxml."""
import argparse
import copy
import hashlib
import io
import json
import math
import posixpath
import re
import sys
import zipfile
from pathlib import Path
from lxml import etree as E

NS = dict(
    p='http://schemas.openxmlformats.org/presentationml/2006/main',
    a='http://schemas.openxmlformats.org/drawingml/2006/main',
    r='http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    c='http://schemas.openxmlformats.org/drawingml/2006/chart',
    rel='http://schemas.openxmlformats.org/package/2006/relationships',
    ct='http://schemas.openxmlformats.org/package/2006/content-types',
    s='http://schemas.openxmlformats.org/spreadsheetml/2006/main',
)
EMU = 914400
RELBASE = NS['r'] + '/'
PARSER = E.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)


def tag(name):
    pre, local = name.split(':')
    return '{%s}%s' % (NS[pre], local)


def el(qname, **attrs):
    return E.Element(tag(qname), {k: str(v) for k, v in attrs.items()})


def sub(parent, qname, **attrs):
    node = el(qname, **attrs)
    parent.append(node)
    return node


def parse(data):
    return E.fromstring(data, PARSER)


def xml(node):
    return E.tostring(node, xml_declaration=True, encoding='UTF-8', standalone=True)


def xp(node, path):
    return node.xpath(path, namespaces=NS)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def texts(node):
    return '\n'.join(''.join(p.itertext()) for p in xp(node, './/a:t'))


def relpath(part):
    return posixpath.join(posixpath.dirname(part), '_rels', posixpath.basename(part) + '.rels')


def resolve(part, target):
    if target.startswith('/'):
        return target[1:]
    return posixpath.normpath(posixpath.join(posixpath.dirname(part), target))


class Package:
    def __init__(self, path=None):
        self.parts = {}
        if path:
            with zipfile.ZipFile(path) as z:
                if len(z.namelist()) != len(set(z.namelist())):
                    raise ValueError('duplicate ZIP entries')
                self.parts = {n: z.read(n) for n in z.namelist() if not n.endswith('/')}
        self.original = dict(self.parts)

    def root(self, name):
        return parse(self.parts[name])

    def put(self, name, node):
        self.parts[name] = xml(node)

    def rels(self, part):
        name = relpath(part)
        return self.root(name) if name in self.parts else E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})

    def related(self, part, kind):
        return [
            resolve(part, r.get('Target'))
            for r in self.rels(part)
            if r.get('Type', '').endswith('/' + kind) and r.get('TargetMode') != 'External'
        ]

    def relation(self, part, target, kind):
        rs = self.rels(part)
        existing = {r.get('Id') for r in rs}
        i = 1
        while 'rId' + str(i) in existing:
            i += 1
        rid = 'rId' + str(i)
        sub(rs, 'rel:Relationship', Id=rid, Type=RELBASE + kind, Target=posixpath.relpath(target, posixpath.dirname(part)))
        self.put(relpath(part), rs)
        return rid

    def content_type(self, part, mime):
        root = self.root('[Content_Types].xml')
        found = [n for n in root if n.get('PartName') == '/' + part]
        if found:
            found[0].set('ContentType', mime)
        else:
            sub(root, 'ct:Override', PartName='/' + part, ContentType=mime)
        self.put('[Content_Types].xml', root)

    def unique(self, folder, stem, suffix):
        i = 1
        while f'{folder}/{stem}{i}{suffix}' in self.parts:
            i += 1
        return f'{folder}/{stem}{i}{suffix}'

    def slides(self):
        rs = {r.get('Id'): resolve('ppt/presentation.xml', r.get('Target')) for r in self.rels('ppt/presentation.xml')}
        return [rs[n.get(tag('r:id'))] for n in xp(self.root('ppt/presentation.xml'), './p:sldIdLst/p:sldId')]

    def layouts(self):
        result = []
        for master in self.related('ppt/presentation.xml', 'slideMaster'):
            result.extend(self.related(master, 'slideLayout'))
        return list(dict.fromkeys(result))

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + '.tmp')
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in sorted(self.parts.items()):
                info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, data)
        tmp.replace(path)

    def clone(self, part, memo=None):
        memo = {} if memo is None else memo
        if part in memo:
            return memo[part]
        folder = posixpath.dirname(part)
        suffix = Path(part).suffix
        new = self.unique(folder, 'ebs_', suffix)
        memo[part] = new
        self.parts[new] = self.parts[part]
        ct = self.root('[Content_Types].xml')
        for n in ct:
            if n.get('PartName') == '/' + part:
                self.content_type(new, n.get('ContentType'))
                break
        rs = self.rels(part)
        for r in rs:
            if r.get('TargetMode') == 'External':
                continue
            target = resolve(part, r.get('Target'))
            kind = r.get('Type', '').rsplit('/', 1)[-1]
            if target in memo:
                dest = memo[target]
            elif kind in ('slideLayout', 'slideMaster', 'notesMaster', 'theme', 'image', 'audio', 'video', 'slide'):
                dest = target
            else:
                dest = self.clone(target, memo)
            r.set('Target', posixpath.relpath(dest, folder))
        if len(rs):
            self.put(relpath(new), rs)
        return new


def shape_id(shape):
    n = xp(shape, './/p:cNvPr')
    return n[0].get('id') if n else None


def shape_name(shape):
    n = xp(shape, './/p:cNvPr')
    return n[0].get('name') if n else None


def shapes(root):
    return xp(root, './p:cSld/p:spTree/*[self::p:sp or self::p:pic or self::p:graphicFrame or self::p:cxnSp or self::p:grpSp]')


def shape_record(s):
    ph = xp(s, './/p:ph')
    off = xp(s, './/a:xfrm/a:off | ./p:xfrm/a:off')
    ext = xp(s, './/a:xfrm/a:ext | ./p:xfrm/a:ext')
    box = None
    if off and ext:
        box = [round(int(off[0].get(k)) / EMU, 4) for k in ('x', 'y')] + [round(int(ext[0].get(k)) / EMU, 4) for k in ('cx', 'cy')]
    return dict(
        id=shape_id(s),
        name=shape_name(s),
        kind=E.QName(s).localname,
        placeholder=dict(ph[0].attrib) if ph else None,
        box_inches=box,
        text=texts(s),
        fonts=sorted(set(xp(s, './/a:latin/@typeface | .//a:ea/@typeface'))),
        sizes_pt=[int(v) / 100 for v in xp(s, './/a:rPr/@sz | .//a:defRPr/@sz')],
    )


def inspect(pkg):
    p = pkg.root('ppt/presentation.xml')
    size = xp(p, './p:sldSz')[0]

    def entry(part):
        return dict(
            part=part,
            sha256=sha(pkg.parts[part]),
            name=pkg.root(part).get('name'),
            layouts=pkg.related(part, 'slideLayout'),
            shapes=[shape_record(s) for s in shapes(pkg.root(part))],
        )

    return dict(
        size_inches=[int(size.get(k)) / EMU for k in ('cx', 'cy')],
        slides=[dict(index=i + 1, **entry(n), notes=[texts(pkg.root(k)) for k in pkg.related(n, 'notesSlide')]) for i, n in enumerate(pkg.slides())],
        layouts=[dict(index=i + 1, **entry(n)) for i, n in enumerate(pkg.layouts())],
        template_parts={n: sha(d) for n, d in pkg.parts.items() if n.startswith(('ppt/slideMasters/', 'ppt/slideLayouts/', 'ppt/theme/'))},
    )


def select(root, op):
    matches = []
    for s in xp(root, './/p:spTree//p:sp | .//p:spTree//p:pic | .//p:spTree//p:graphicFrame | .//p:spTree//p:cxnSp'):
        if 'shape_id' in op and shape_id(s) == str(op['shape_id']):
            matches.append(s)
        elif 'name' in op and shape_name(s) == op['name']:
            matches.append(s)
        elif 'placeholder_idx' in op:
            ph = xp(s, './/p:ph')
            if ph and ph[0].get('idx', '0') == str(op['placeholder_idx']):
                matches.append(s)
    if len(matches) != 1:
        raise ValueError(f'selector must match exactly one object: {op}; matched {len(matches)}')
    return matches[0]


def _append_rich_runs(p_el, line, base_rpr=None, font=None, font_size=None, color=None, bold=False, lang='en-US'):
    """Split **bold** markdown segments into native DrawingML runs."""
    parts = re.split(r'(\*\*.*?\*\*)', str(line))
    if len(parts) == 1 and parts[0] == '':
        parts = ['']
    for seg in parts:
        if not seg and len(parts) > 1:
            continue
        is_bold = bold
        txt = seg
        if seg.startswith('**') and seg.endswith('**') and len(seg) >= 4:
            is_bold = True
            txt = seg[2:-2]
        r = sub(p_el, 'a:r')
        if base_rpr is not None:
            rp = copy.deepcopy(base_rpr)
            rp.tag = tag('a:rPr')
            if is_bold:
                rp.set('b', '1')
            r.append(rp)
        else:
            attrs = dict(lang=lang)
            if font_size is not None:
                attrs['sz'] = str(round(font_size * 100))
            if is_bold:
                attrs['b'] = '1'
            rp = sub(r, 'a:rPr', **attrs)
            if color:
                sub(sub(rp, 'a:solidFill'), 'a:srgbClr', val=color)
            if font:
                sub(rp, 'a:latin', typeface=font)
                sub(rp, 'a:ea', typeface=font)
            elif re.search(r'[\u4e00-\u9fff]', txt):
                sub(rp, 'a:ea', typeface='Noto Sans CJK SC')
        sub(r, 'a:t').text = txt


def set_text(shape, text):
    bodies = xp(shape, './p:txBody | ./a:txBody')
    if not bodies:
        raise ValueError('target has no text body')
    body = bodies[0]
    old = xp(body, './a:p')
    sample = old[0] if old else el('a:p')
    pp = xp(sample, './a:pPr')
    rp = xp(sample, './/a:rPr | ./a:endParaRPr')
    base_rpr = rp[0] if rp else None
    for p in old:
        body.remove(p)
    lines = text if isinstance(text, list) else str(text).split('\n')
    for line in lines:
        p = sub(body, 'a:p')
        if pp:
            p.append(copy.deepcopy(pp[0]))
        _append_rich_runs(p, line, base_rpr=base_rpr)


def replace_text(shape, before, after, expected=None, strict=False):
    if not before:
        raise ValueError('empty before string')
    found = 0
    for p in xp(shape, './/a:p'):
        ts = xp(p, './a:r/a:t | ./a:fld/a:t')
        joined = ''.join(t.text or '' for t in ts)
        starts = []
        cursor = 0
        for t in ts:
            starts.append(cursor)
            cursor += len(t.text or '')
        spans = [m.span() for m in re.finditer(re.escape(before), joined)]
        if not spans and (' ' in before.strip() or '\n' in before):
            ws_pat = r'\s+'.join(re.escape(tok) for tok in before.split())
            if ws_pat:
                spans = [m.span() for m in re.finditer(ws_pat, joined)]
        found += len(spans)
        for a, b in reversed(spans):
            left = max(i for i, s in enumerate(starts) if s <= a)
            right = max(i for i, s in enumerate(starts) if s < b)
            if left == right:
                t = ts[left]
                t.text = (t.text or '')[:a - starts[left]] + after + (t.text or '')[b - starts[left]:]
            else:
                ts[left].text = (ts[left].text or '')[:a - starts[left]] + after
                ts[right].text = (ts[right].text or '')[b - starts[right]:]
                for i in range(left + 1, right):
                    ts[i].text = ''
    if strict and expected is not None and found != expected:
        raise ValueError(f'expected {expected} replacements, found {found}; no output saved')
    return found


def next_id(root):
    return max([int(i) for i in xp(root, './/p:cNvPr/@id')] + [0]) + 1


def xfrm(parent, box, prefix='a'):
    x, y, w, h = box
    if w <= 0 or h <= 0:
        raise ValueError('object width and height must be positive')
    tr = sub(parent, prefix + ':xfrm')
    sub(tr, 'a:off', x=round(x * EMU), y=round(y * EMU))
    sub(tr, 'a:ext', cx=round(w * EMU), cy=round(h * EMU))
    return tr


def text_shape(root, op):
    s = el('p:sp')
    nv = sub(s, 'p:nvSpPr')
    sub(nv, 'p:cNvPr', id=next_id(root), name=op.get('name', 'Text'))
    sub(nv, 'p:cNvSpPr', txBox='1')
    sub(nv, 'p:nvPr')
    pr = sub(s, 'p:spPr')
    xfrm(pr, op['box'])
    geom = sub(pr, 'a:prstGeom', prst=op.get('geometry', 'rect'))
    sub(geom, 'a:avLst')
    has_box_style = bool(op.get('fill') or op.get('line'))
    if op.get('fill'):
        sub(sub(pr, 'a:solidFill'), 'a:srgbClr', val=op['fill'])
    else:
        sub(pr, 'a:noFill')
    ln = sub(pr, 'a:ln')
    if op.get('line'):
        sub(sub(ln, 'a:solidFill'), 'a:srgbClr', val=op['line'])
    else:
        sub(ln, 'a:noFill')

    pad_h = op.get('pad_x', 91440 if has_box_style else 36000)
    pad_v = op.get('pad_y', 54000 if has_box_style else 18000)
    body = sub(s, 'p:txBody')
    bpr = sub(body, 'a:bodyPr', wrap='square', lIns=str(pad_h), rIns=str(pad_h), tIns=str(pad_v), bIns=str(pad_v))
    if op.get('valign') in ('t', 'ctr', 'b'):
        bpr.set('anchor', op['valign'])
    if op.get('auto_fit', True):
        sub(bpr, 'a:normAutofit')
    sub(body, 'a:lstStyle')

    raw_items = op.get('bullets') if op.get('bullets') is not None else op.get('text', '').split('\n')
    is_bullet = bool(op.get('bullets') is not None or op.get('bullet'))
    font_size = op.get('font_size', 18)
    for idx, line in enumerate(raw_items):
        p = sub(body, 'a:p')
        pp = sub(p, 'a:pPr', algn=op.get('align', 'l'))
        if is_bullet and str(line).strip():
            sub(sub(pp, 'a:spcAft'), 'a:spcPts', val=str(op.get('space_after_pt', 6) * 100))
            pp.set('marL', '228600')
            pp.set('indent', '-228600')
            sub(pp, 'a:buChar', char='•')
        else:
            if idx < len(raw_items) - 1 and op.get('space_after_pt'):
                sub(sub(pp, 'a:spcAft'), 'a:spcPts', val=str(op['space_after_pt'] * 100))
            sub(pp, 'a:buNone')
        _append_rich_runs(
            p,
            line,
            font=op.get('font'),
            font_size=font_size,
            color=op.get('color'),
            bold=bool(op.get('bold')),
            lang=op.get('lang', 'en-US'),
        )
    return s


def new_from_layout(pkg, layout):
    part = pkg.unique('ppt/slides', 'ebs_slide', '.xml')
    root = E.Element(tag('p:sld'), nsmap={k: NS[k] for k in ('p', 'a', 'r')})
    cs = sub(root, 'p:cSld')
    tree = sub(cs, 'p:spTree')
    layoutroot = pkg.root(layout)
    for child in xp(layoutroot, './p:cSld/p:spTree/*'):
        if child.tag in (tag('p:nvGrpSpPr'), tag('p:grpSpPr')) or (child.tag == tag('p:sp') and xp(child, './/p:ph')):
            item = copy.deepcopy(child)
            if child.tag == tag('p:sp') and xp(child, './/p:ph')[0].get('type') not in ('dt', 'ftr', 'sldNum'):
                if xp(item, './p:txBody'):
                    set_text(item, '')
            tree.append(item)
    cmap = sub(root, 'p:clrMapOvr')
    sub(cmap, 'a:masterClrMapping')
    pkg.put(part, root)
    pkg.relation(part, layout, 'slideLayout')
    pkg.content_type(part, 'application/vnd.openxmlformats-officedocument.presentationml.slide+xml')
    return part


def notes(pkg, part, text):
    existing = pkg.related(part, 'notesSlide')
    if existing:
        n = existing[0]
        root = pkg.root(n)
        body = [s for s in shapes(root) if xp(s, './/p:ph[@type="body"]')]
        if body:
            set_text(body[0], text)
            pkg.put(n, root)
            return
    n = pkg.unique('ppt/notesSlides', 'ebs_notes', '.xml')
    root = E.Element(tag('p:notes'), nsmap={k: NS[k] for k in ('p', 'a', 'r')})
    tree = sub(sub(root, 'p:cSld'), 'p:spTree')
    nv = sub(tree, 'p:nvGrpSpPr')
    sub(nv, 'p:cNvPr', id='1', name='')
    sub(nv, 'p:cNvGrpSpPr')
    sub(nv, 'p:nvPr')
    sub(tree, 'p:grpSpPr')
    s = text_shape(root, {'box': [0.5, 1, 6, 7], 'name': 'Notes body', 'text': text, 'font_size': 12, 'auto_fit': False})
    nvp = xp(s, './p:nvSpPr/p:nvPr')[0]
    sub(nvp, 'p:ph', type='body', idx='1')
    tree.append(s)
    sub(sub(root, 'p:clrMapOvr'), 'a:masterClrMapping')
    pkg.put(n, root)
    pkg.relation(part, n, 'notesSlide')
    pkg.relation(n, part, 'slide')
    masters = pkg.related('ppt/presentation.xml', 'notesMaster')
    if not masters:
        masterpart = pkg.unique('ppt/notesMasters', 'ebs_notesMaster', '.xml')
        master = E.Element(tag('p:notesMaster'), nsmap={k: NS[k] for k in ('p', 'a', 'r')})
        mt = sub(sub(master, 'p:cSld'), 'p:spTree')
        nv = sub(mt, 'p:nvGrpSpPr')
        sub(nv, 'p:cNvPr', id='1', name='')
        sub(nv, 'p:cNvGrpSpPr')
        sub(nv, 'p:nvPr')
        sub(mt, 'p:grpSpPr')
        sub(master, 'p:clrMap', accent1='accent1', accent2='accent2', accent3='accent3', accent4='accent4', accent5='accent5', accent6='accent6', bg1='lt1', bg2='lt2', folHlink='folHlink', hlink='hlink', tx1='dk1', tx2='dk2')
        style = sub(master, 'p:notesStyle')
        pp = sub(style, 'a:lvl1pPr')
        rp = sub(pp, 'a:defRPr', sz='1200')
        sub(rp, 'a:latin', typeface='+mn-lt')
        pkg.put(masterpart, master)
        pkg.content_type(masterpart, 'application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml')
        for sm in pkg.related('ppt/presentation.xml', 'slideMaster'):
            themes = pkg.related(sm, 'theme')
            if themes:
                pkg.relation(masterpart, themes[0], 'theme')
                break
        rid = pkg.relation('ppt/presentation.xml', masterpart, 'notesMaster')
        pres = pkg.root('ppt/presentation.xml')
        lists = xp(pres, './p:notesMasterIdLst')
        listing = lists[0] if lists else el('p:notesMasterIdLst')
        if not lists:
            preceding = xp(pres, './p:sldMasterIdLst')
            pres.insert(pres.index(preceding[0]) + 1 if preceding else 0, listing)
        sub(listing, 'p:notesMasterId', **{tag('r:id'): rid})
        pkg.put('ppt/presentation.xml', pres)
        masters = [masterpart]
    pkg.relation(n, masters[0], 'notesMaster')
    pkg.content_type(n, 'application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml')


def picture(pkg, part, root, op, base):
    from PIL import Image
    path = (base / op['path']).resolve()
    data = path.read_bytes()
    with Image.open(path) as im:
        width, height = im.size
        fmt = im.format
    extension = {'PNG': '.png', 'JPEG': '.jpg', 'GIF': '.gif', 'TIFF': '.tiff'}.get(fmt)
    if not extension:
        raise ValueError('image requires PNG/JPEG/GIF/TIFF')
    media = pkg.unique('ppt/media', 'ebs_image', extension)
    pkg.parts[media] = data
    pkg.content_type(media, {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'GIF': 'image/gif', 'TIFF': 'image/tiff'}[fmt])
    rid = pkg.relation(part, media, 'image')
    x, y, w, h = op['box']
    scale = min(w / width, h / height)
    box = [x + (w - width * scale) / 2, y + (h - height * scale) / 2, width * scale, height * scale]
    s = el('p:pic')
    nv = sub(s, 'p:nvPicPr')
    sub(nv, 'p:cNvPr', id=next_id(root), name=op.get('name', path.name), descr=op.get('alt', 'Source figure'))
    sub(sub(nv, 'p:cNvPicPr'), 'a:picLocks', noChangeAspect='1')
    sub(nv, 'p:nvPr')
    fill = sub(s, 'p:blipFill')
    sub(fill, 'a:blip', **{tag('r:embed'): rid})
    sub(sub(fill, 'a:stretch'), 'a:fillRect')
    pr = sub(s, 'p:spPr')
    xfrm(pr, box)
    sub(sub(pr, 'a:prstGeom', prst='rect'), 'a:avLst')
    return s


def frame(root, op, uri):
    s = el('p:graphicFrame')
    nv = sub(s, 'p:nvGraphicFramePr')
    sub(nv, 'p:cNvPr', id=next_id(root), name=op.get('name', 'Exhibit'))
    sub(nv, 'p:cNvGraphicFramePr')
    sub(nv, 'p:nvPr')
    xfrm(s, op['box'], 'p')
    data = sub(sub(s, 'a:graphic'), 'a:graphicData', uri=uri)
    return s, data


def table(root, op):
    rows = op['rows']
    if not rows or not rows[0] or len({len(r) for r in rows}) != 1:
        raise ValueError('table must be rectangular')
    s, data = frame(root, op, 'http://schemas.openxmlformats.org/drawingml/2006/table')
    t = sub(data, 'a:tbl')
    sub(t, 'a:tblPr', firstRow='1', bandRow='1')
    grid = sub(t, 'a:tblGrid')
    for _ in rows[0]:
        sub(grid, 'a:gridCol', w=round(op['box'][2] * EMU / len(rows[0])))
    header_fill = op.get('header_fill', 'E3ECF7')
    stripe_fill = op.get('stripe_fill', 'F8FAFC')
    font_size = op.get('font_size', 16)
    text_color = op.get('color', '172B4D')
    for ri, row in enumerate(rows):
        tr = sub(t, 'a:tr', h=round(op['box'][3] * EMU / len(rows)))
        for value in row:
            tc = sub(tr, 'a:tc')
            body = sub(tc, 'a:txBody')
            sub(body, 'a:bodyPr', wrap='square')
            sub(body, 'a:lstStyle')
            p = sub(body, 'a:p')
            _append_rich_runs(
                p,
                str(value),
                font=op.get('font'),
                font_size=font_size,
                color=text_color,
                bold=(ri == 0),
                lang=op.get('lang', 'en-US'),
            )
            pr = sub(tc, 'a:tcPr', marL='91440', marR='91440', marT='45720', marB='45720', anchor='ctr')
            for bname in ('lnL', 'lnR', 'lnT', 'lnB'):
                ln = sub(pr, f'a:{bname}', w='6350')
                if bname in ('lnT', 'lnB'):
                    sub(sub(ln, 'a:solidFill'), 'a:srgbClr', val='CBD5E1')
                else:
                    sub(ln, 'a:noFill')
            row_bg = header_fill if ri == 0 else (stripe_fill if ri % 2 == 0 else 'FFFFFF')
            sub(sub(pr, 'a:solidFill'), 'a:srgbClr', val=row_bg)
    return s


def colname(n):
    out = ''
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def workbook(categories, series, source):
    p = Package()
    ct = E.Element(tag('ct:Types'), nsmap={None: NS['ct']})
    sub(ct, 'ct:Default', Extension='rels', ContentType='application/vnd.openxmlformats-package.relationships+xml')
    sub(ct, 'ct:Default', Extension='xml', ContentType='application/xml')
    p.put('[Content_Types].xml', ct)
    rs = E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})
    sub(rs, 'rel:Relationship', Id='rId1', Type=RELBASE + 'officeDocument', Target='xl/workbook.xml')
    p.put('_rels/.rels', rs)
    wb = E.Element(tag('s:workbook'), nsmap={None: NS['s'], 'r': NS['r']})
    sheets = sub(wb, 's:sheets')
    sub(sheets, 's:sheet', name='Data', sheetId='1', **{tag('r:id'): 'rId1'})
    p.put('xl/workbook.xml', wb)
    p.relation('xl/workbook.xml', 'xl/worksheets/sheet1.xml', 'worksheet')
    p.content_type('xl/workbook.xml', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml')
    ws = E.Element(tag('s:worksheet'), nsmap={None: NS['s']})
    sd = sub(ws, 's:sheetData')
    rows = [['Category'] + [s['name'] for s in series]] + [[c] + [s['values'][i] for s in series] for i, c in enumerate(categories)]
    if source:
        rows.extend([[], ['Source', source]])
    for ri, row in enumerate(rows, 1):
        rr = sub(sd, 's:row', r=ri)
        for ci, v in enumerate(row, 1):
            cell = sub(rr, 's:c', r=f'{colname(ci)}{ri}')
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if not math.isfinite(v):
                    raise ValueError('nonfinite chart value')
                sub(cell, 's:v').text = str(v)
            else:
                cell.set('t', 'inlineStr')
                sub(sub(cell, 's:is'), 's:t').text = str(v)
    p.put('xl/worksheets/sheet1.xml', ws)
    p.content_type('xl/worksheets/sheet1.xml', 'application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, d in sorted(p.parts.items()):
            zi = zipfile.ZipInfo(n, (2020, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, d)
    return bio.getvalue()


def chart(pkg, part, root, op):
    cats = op['categories']
    series = op['series']
    kind = op.get('chart_type', 'column')
    if kind not in ('column', 'bar', 'line'):
        raise ValueError('chart supports column, bar, or line')
    if not cats or not series or any(len(s['values']) != len(cats) for s in series):
        raise ValueError('chart dimensions mismatch')
    if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) for s in series for v in s['values']):
        raise ValueError('chart values must be finite numbers')
    name = pkg.unique('ppt/charts', 'ebs_chart', '.xml')
    book = pkg.unique('ppt/embeddings', 'ebs_data', '.xlsx')
    pkg.parts[book] = workbook(cats, series, op.get('source_note', ''))
    pkg.content_type(book, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    cs = E.Element(tag('c:chartSpace'), nsmap={k: NS[k] for k in ('c', 'a', 'r')})
    sub(cs, 'c:lang', val=op.get('lang', 'en-US'))
    ch = sub(cs, 'c:chart')
    sub(ch, 'c:autoTitleDeleted', val='1')
    plot = sub(ch, 'c:plotArea')
    sub(plot, 'c:layout')
    typ = sub(plot, 'c:lineChart' if kind == 'line' else 'c:barChart')
    if kind in ('column', 'bar'):
        sub(typ, 'c:barDir', val='col' if kind == 'column' else 'bar')
    sub(typ, 'c:grouping', val='standard' if kind == 'line' else 'clustered')
    colors = op.get('colors', ['245C89', 'D07C34', '559E83', '8A6DB1'])
    for i, spec in enumerate(series):
        s = sub(typ, 'c:ser')
        sub(s, 'c:idx', val=i)
        sub(s, 'c:order', val=i)
        sr = sub(sub(s, 'c:tx'), 'c:strRef')
        sub(sr, 'c:f').text = f'Data!${colname(i + 2)}$1'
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
        sub(vr, 'c:f').text = f'Data!${colname(i + 2)}$2:${colname(i + 2)}${len(cats) + 1}'
        vc = sub(vr, 'c:numCache')
        sub(vc, 'c:formatCode').text = op.get('number_format', '0.00')
        sub(vc, 'c:ptCount', val=len(cats))
        for j, v in enumerate(spec['values']):
            sub(sub(vc, 'c:pt', idx=j), 'c:v').text = str(v)
    if op.get('show_values'):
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
        if axis == 'valAx' and kind in ('column', 'bar') and 'min' in op:
            sub(sc, 'c:min', val=op['min'])
        sub(ax, 'c:delete', val='0')
        sub(ax, 'c:axPos', val=pos)
        if axis == 'valAx':
            sub(ax, 'c:majorGridlines')
            sub(ax, 'c:numFmt', formatCode=op.get('number_format', '0.00'), sourceLinked='0')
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
    rid = pkg.relation(name, book, 'package')
    ext = sub(cs, 'c:externalData', **{tag('r:id'): rid})
    sub(ext, 'c:autoUpdate', val='0')
    pkg.put(name, cs)
    pkg.content_type(name, 'application/vnd.openxmlformats-officedocument.drawingml.chart+xml')
    s, data = frame(root, op, NS['c'])
    crid = pkg.relation(part, name, 'chart')
    sub(data, 'c:chart', **{tag('r:id'): crid})
    return s


def connector(root, op):
    x1, y1, x2, y2 = op['points']
    s = el('p:cxnSp')
    nv = sub(s, 'p:nvCxnSpPr')
    sub(nv, 'p:cNvPr', id=next_id(root), name=op.get('name', 'Connector'))
    sub(nv, 'p:cNvCxnSpPr')
    sub(nv, 'p:nvPr')
    pr = sub(s, 'p:spPr')
    tr = xfrm(pr, [min(x1, x2), min(y1, y2), max(abs(x2 - x1), 0.001), max(abs(y2 - y1), 0.001)])
    if x2 < x1:
        tr.set('flipH', '1')
    if y2 < y1:
        tr.set('flipV', '1')
    sub(sub(pr, 'a:prstGeom', prst='line'), 'a:avLst')
    ln = sub(pr, 'a:ln', w=round(op.get('width', 1.5) * 12700))
    sub(sub(ln, 'a:solidFill'), 'a:srgbClr', val=op.get('color', '245C89'))
    sub(ln, 'a:headEnd', type='none')
    sub(ln, 'a:tailEnd', type=op.get('arrow', 'triangle'))
    return s


def apply_ops(pkg, part, spec, base):
    root = pkg.root(part)
    tree = xp(root, './p:cSld/p:spTree')[0]
    for op in spec.get('ops', []):
        kind = op['op']
        if kind in ('text', 'replace', 'remove'):
            target = select(root, op)
            if kind == 'text':
                set_text(target, op['text'])
            elif kind == 'replace':
                replace_text(target, op['before'], op['after'], op.get('expected'), strict=bool(op.get('strict', False)))
            else:
                target.getparent().remove(target)
        elif kind in ('textbox', 'shape'):
            tree.append(text_shape(root, op))
        elif kind == 'image':
            tree.append(picture(pkg, part, root, op, base))
        elif kind == 'table':
            tree.append(table(root, op))
        elif kind == 'chart':
            tree.append(chart(pkg, part, root, op))
        elif kind == 'connector':
            tree.append(connector(root, op))
        else:
            raise ValueError('unsupported operation: ' + kind)
    pkg.put(part, root)
    if 'notes' in spec:
        source_lines = [f"{e['source_id']}: {e['locator']}" for e in spec.get('evidence', []) if e.get('source_id') and e.get('locator')]
        note = str(spec['notes'])
        if source_lines:
            note += '\n\nSources\n' + '\n'.join(source_lines)
        notes(pkg, part, note)


def build(planfile, out):
    pf = Path(planfile).resolve()
    plan = json.loads(pf.read_text(encoding='utf-8'))
    base = pf.parent
    base_pptx = (base / plan['base']).resolve()
    if not base_pptx.is_file():
        raise ValueError(f'base PPTX missing: {base_pptx}')
    if Path(out).resolve() == base_pptx:
        raise ValueError('output must not overwrite input')

    pkg = Package(base_pptx)
    originals = pkg.slides()
    layouts = pkg.layouts()
    mode = plan.get('mode', 'build')
    generated = []

    if mode == 'edit':
        for spec in plan.get('slides', []):
            idx = int(spec['slide'])
            if idx < 1 or idx > len(originals):
                raise ValueError(f'edit slide index {idx} out of range 1..{len(originals)}')
            part = originals[idx - 1]
            apply_ops(pkg, part, spec, base)
            generated.append((part, spec))
    else:
        for spec in plan.get('slides', []):
            if 'clone_slide' in spec:
                cidx = int(spec['clone_slide'])
                if cidx < 1 or cidx > len(originals):
                    raise ValueError(f'clone_slide index {cidx} out of range 1..{len(originals)}')
                part = pkg.clone(originals[cidx - 1])
            elif 'layout' in spec:
                lidx = int(spec['layout'])
                if lidx < 1 or lidx > len(layouts):
                    raise ValueError(f'layout index {lidx} out of range 1..{len(layouts)}')
                part = new_from_layout(pkg, layouts[lidx - 1])
            else:
                part = new_from_layout(pkg, layouts[0])
            apply_ops(pkg, part, spec, base)
            generated.append((part, spec))
        pres = pkg.root('ppt/presentation.xml')
        lists = xp(pres, './p:sldIdLst')
        if lists:
            listing = lists[0]
            listing.clear()
        else:
            listing = el('p:sldIdLst')
            pres.insert(1, listing)
        rels = pkg.rels('ppt/presentation.xml')
        for r in list(rels):
            if r.get('Type', '').endswith('/slide'):
                rels.remove(r)
        pkg.put(relpath('ppt/presentation.xml'), rels)
        for i, (part, _) in enumerate(generated):
            rid = pkg.relation('ppt/presentation.xml', part, 'slide')
            sub(listing, 'p:sldId', id=256 + i, **{tag('r:id'): rid})
        pkg.put('ppt/presentation.xml', pres)

    pkg.save(out)
    actual = audit(pkg, plan)
    return dict(
        output=str(Path(out).resolve()),
        slides=len(pkg.slides()),
        sha256=sha(Path(out).read_bytes()),
        errors=actual.get('errors', []),
        warnings=actual.get('warnings', []),
    )


def part_diff(old, new):
    return [
        dict(
            part=n,
            kind='added' if n not in old else 'removed' if n not in new else 'modified',
            before=sha(old[n]) if n in old else None,
            after=sha(new[n]) if n in new else None,
        )
        for n in sorted(set(old) | set(new))
        if old.get(n) != new.get(n)
    ]


def slide_diff(old, new):
    rows = []
    for i in range(max(len(old['slides']), len(new['slides']))):
        a = old['slides'][i] if i < len(old['slides']) else None
        b = new['slides'][i] if i < len(new['slides']) else None
        rows.append(dict(slide=i + 1, changed=a != b, before=a, after=b))
    return rows


def audit(pkg, plan=None):
    errors = []
    warnings = []
    for n, data in pkg.parts.items():
        if n.endswith(('.xml', '.rels')):
            try:
                root = parse(data)
            except E.XMLSyntaxError as ex:
                errors.append(f'{n}: {ex}')
                continue
            if n.endswith('.rels'):
                owner = '' if n == '_rels/.rels' else posixpath.join(posixpath.dirname(posixpath.dirname(n)), posixpath.basename(n)[:-5])
                ids = []
                for r in root:
                    ids.append(r.get('Id'))
                    if r.get('TargetMode') == 'External':
                        continue
                    target = resolve(owner, r.get('Target'))
                    if target not in pkg.parts:
                        errors.append(f'broken relationship {n} -> {target}')
                if len(ids) != len(set(ids)):
                    errors.append('duplicate relationship id in ' + n)
    inv = inspect(pkg)
    width, height = inv['size_inches']
    notes_count = 0
    for slide in inv['slides']:
        ids = [s['id'] for s in slide['shapes']]
        if len(ids) != len(set(ids)):
            errors.append(f'duplicate shape id slide {slide["index"]}')
        if not slide['layouts']:
            errors.append(f'no real layout slide {slide["index"]}')
        if any(slide['notes']):
            notes_count += 1
        else:
            warnings.append(f'no notes slide {slide["index"]}')
        for s in slide['shapes']:
            box = s['box_inches']
            if box:
                x, y, w, h = box
                if x < -0.02 or y < -0.02 or x + w > width + 0.02 or y + h > height + 0.02:
                    warnings.append(f'out of bounds slide {slide["index"]} shape {s["id"]}')
                if s['text'] and s['sizes_pt']:
                    sz = max(s['sizes_pt'])
                    cap = max(1, int(w * 72 / (sz * 0.56)))
                    lines = sum(max(1, math.ceil(len(l) / cap)) for l in s['text'].split('\n'))
                    if lines * sz * 1.12 > h * 72 + 4:
                        warnings.append(f'possible text overflow slide {slide["index"]} shape {s["id"]}')
        slide_area = max(0.1, width * height)
        fg_boxes = [
            (s['id'], s['box_inches'])
            for s in slide['shapes']
            if s.get('box_inches') and (s['box_inches'][2] * s['box_inches'][3]) < 0.70 * slide_area and (s['text'] or s['kind'] != 'sp')
        ]
        for i in range(len(fg_boxes)):
            id1, (x1, y1, w1, h1) = fg_boxes[i]
            for j in range(i + 1, len(fg_boxes)):
                id2, (x2, y2, w2, h2) = fg_boxes[j]
                ix = max(0.0, min(x1 + w1, x2 + w2) - max(x1, x2))
                iy = max(0.0, min(y1 + h1, y2 + h2) - max(y1, y2))
                inter = ix * iy
                if inter > 0 and inter / max(1e-6, min(w1 * h1, w2 * h2)) > 0.12:
                    warnings.append(f'possible shape overlap slide {slide["index"]} shapes {id1}&{id2}')
    if plan and plan.get('total_slides') and len(inv['slides']) != plan['total_slides']:
        warnings.append(f'total slide count {len(inv["slides"])} != requested {plan["total_slides"]}')
    chart_checks = []
    for n in pkg.parts:
        if n.startswith('ppt/charts/') and n.endswith('.xml') and '/_rels/' not in n:
            books = pkg.related(n, 'package')
            result = dict(part=n, embedded_workbooks=books)
            if not books:
                warnings.append('chart without embedded workbook: ' + n)
            else:
                try:
                    with zipfile.ZipFile(io.BytesIO(pkg.parts[books[0]])) as z:
                        ws = parse(z.read('xl/worksheets/sheet1.xml'))
                        cells = {c.get('r'): ''.join(c.itertext()) for c in xp(ws, './/s:c')}
                    mismatches = []
                    for ref in xp(pkg.root(n), './/c:numRef | .//c:strRef'):
                        formula = xp(ref, './c:f/text()')[0]
                        match = re.search(r'!\$?([A-Z]+)\$?(\d+)(?::\$?([A-Z]+)\$?(\d+))?$', formula)
                        if not match:
                            continue
                        column, start, endcol, end = match.groups()
                        if endcol and endcol != column:
                            continue
                        values = xp(ref, './/c:pt/c:v/text()')
                        for j, val in enumerate(values):
                            key = f'{column}{int(start) + j}'
                            cell = cells.get(key)
                            try:
                                same = float(val) == float(cell)
                            except (TypeError, ValueError):
                                same = val == cell
                            if not same:
                                mismatches.append(dict(cell=key, cache=val, workbook=cell))
                    result['cache_workbook_mismatches'] = mismatches
                    if mismatches:
                        errors.append('chart cache/workbook mismatch: ' + n)
                except Exception as ex:
                    warnings.append(f'cannot inspect chart workbook {n}: {ex}')
            chart_checks.append(result)
    return dict(
        status='failed' if errors else 'passed_structural_checks',
        errors=errors,
        warnings=warnings,
        slide_count=len(inv['slides']),
        slides_with_notes=notes_count,
        charts=chart_checks,
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    cmds = ap.add_subparsers(dest='cmd', required=True)
    for c in ('inspect', 'build', 'audit'):
        p = cmds.add_parser(c)
        p.add_argument('file')
        p.add_argument('--out', required=True)
        if c == 'audit':
            p.add_argument('--plan')
    p = cmds.add_parser('diff')
    p.add_argument('before')
    p.add_argument('after')
    p.add_argument('--out', required=True)
    args = ap.parse_args()
    if args.cmd == 'inspect':
        result = inspect(Package(args.file))
        write_json(args.out, result)
    elif args.cmd == 'build':
        result = build(args.file, args.out)
    elif args.cmd == 'audit':
        plan = json.loads(Path(args.plan).read_text(encoding='utf-8')) if args.plan else None
        result = audit(Package(args.file), plan)
        write_json(args.out, result)
    else:
        a, b = Package(args.before), Package(args.after)
        result = dict(parts=part_diff(a.parts, b.parts), slides=slide_diff(inspect(a), inspect(b)))
        write_json(args.out, result)
    print(json.dumps(dict(command=args.cmd, output=args.out, errors=result.get('errors', [])), ensure_ascii=False))
    if result.get('errors'):
        sys.exit(2)


if __name__ == '__main__':
    main()
