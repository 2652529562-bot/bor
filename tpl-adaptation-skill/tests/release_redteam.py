#!/usr/bin/env python3
"""Independent zero-trust red-team for tpl-adaptation v8.

This suite does NOT import or execute scripts/self_test.py and does not reuse its
assertions. It builds its own synthetic OOXML template, text and scanned PDFs, and
exercises the real command-line entry points, then verifies package/output artifacts.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from lxml import etree as E

NS = {
    'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
    'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart',
    'rel': 'http://schemas.openxmlformats.org/package/2006/relationships',
    'ct': 'http://schemas.openxmlformats.org/package/2006/content-types',
}
DOC_REL = NS['r'] + '/'
PML = 'application/vnd.openxmlformats-officedocument.presentationml.'
EMU = 914400


def tag(name: str) -> str:
    prefix, local = name.split(':')
    return '{' + NS[prefix] + '}' + local


def sub(parent, node_name, **attrs):
    el = E.SubElement(parent, tag(node_name))
    for k, v in attrs.items():
        el.set(k, str(v))
    return el


def xb(el) -> bytes:
    return E.tostring(el, xml_declaration=True, encoding='UTF-8', standalone=True)


def new_doc(kind: str):
    doc = E.Element(tag('p:' + kind), nsmap={'p': NS['p'], 'r': NS['r'], 'a': NS['a']})
    content = sub(doc, 'p:cSld')
    graph = sub(content, 'p:spTree')
    meta = sub(graph, 'p:nvGrpSpPr')
    sub(meta, 'p:cNvPr', id=1, name='')
    sub(meta, 'p:cNvGrpSpPr')
    sub(meta, 'p:nvPr')
    bounds = sub(sub(graph, 'p:grpSpPr'), 'a:xfrm')
    for k, a in [('off', {'x': 0, 'y': 0}), ('ext', {'cx': 0, 'cy': 0}),
                 ('chOff', {'x': 0, 'y': 0}), ('chExt', {'cx': 0, 'cy': 0})]:
        sub(bounds, 'a:' + k, **a)
    sub(sub(doc, 'p:clrMapOvr'), 'a:masterClrMapping')
    return doc


def add_ph_shape(tree, sid, name, ph_type, ph_idx, box, text='', sz=18):
    sp = sub(tree, 'p:sp')
    nv = sub(sp, 'p:nvSpPr')
    sub(nv, 'p:cNvPr', id=sid, name=name)
    sub(sub(nv, 'p:cNvSpPr'), 'a:spLocks', noGrp='1')
    nvpr = sub(nv, 'p:nvPr')
    attrs = {'type': ph_type}
    if ph_idx != 0:
        attrs['idx'] = str(ph_idx)
    sub(nvpr, 'p:ph', **attrs)
    pr = sub(sp, 'p:spPr')
    xfrm = sub(pr, 'a:xfrm')
    sub(xfrm, 'a:off', x=round(box[0] * EMU), y=round(box[1] * EMU))
    sub(xfrm, 'a:ext', cx=round(box[2] * EMU), cy=round(box[3] * EMU))
    sub(sub(pr, 'a:prstGeom', prst='rect'), 'a:avLst')
    body = sub(sp, 'p:txBody')
    sub(body, 'a:bodyPr')
    sub(body, 'a:lstStyle')
    p = sub(body, 'a:p')
    r = sub(p, 'a:r')
    rpr = sub(r, 'a:rPr', lang='en-US', sz=str(sz * 100))
    sub(sub(rpr, 'a:solidFill'), 'a:srgbClr', val='0F172A')
    sub(r, 'a:t').text = text
    return sp


def make_template(path: Path, width=13.3333, height=7.5, is_potx=False, n_slides=2):
    parts: dict[str, bytes] = {}
    w_emu, h_emu = round(width * EMU), round(height * EMU)

    ct = E.Element(tag('ct:Types'), nsmap={None: NS['ct']})
    sub(ct, 'ct:Default', Extension='rels', ContentType='application/vnd.openxmlformats-package.relationships+xml')
    sub(ct, 'ct:Default', Extension='xml', ContentType='application/xml')
    main_mime = PML + ('template.main+xml' if is_potx else 'presentation.main+xml')
    sub(ct, 'ct:Override', PartName='/ppt/presentation.xml', ContentType=main_mime)
    sub(ct, 'ct:Override', PartName='/ppt/slideMasters/slideMaster1.xml', ContentType=PML + 'slideMaster+xml')
    for i in (1, 2):
        sub(ct, 'ct:Override', PartName=f'/ppt/slideLayouts/slideLayout{i}.xml', ContentType=PML + 'slideLayout+xml')
    for i in range(1, n_slides + 1):
        sub(ct, 'ct:Override', PartName=f'/ppt/slides/slide{i}.xml', ContentType=PML + 'slide+xml')
    sub(ct, 'ct:Override', PartName='/ppt/theme/theme1.xml', ContentType='application/vnd.openxmlformats-officedocument.theme+xml')
    parts['[Content_Types].xml'] = xb(ct)

    root_rels = E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})
    sub(root_rels, 'rel:Relationship', Id='rId1', Type=DOC_REL + 'officeDocument', Target='ppt/presentation.xml')
    parts['_rels/.rels'] = xb(root_rels)

    theme = E.Element(tag('a:theme'), nsmap={'a': NS['a']}, name='RedTheme')
    te = sub(theme, 'a:themeElements')
    cs = sub(te, 'a:clrScheme', name='Red')
    for k, v in [('dk1', '0F172A'), ('lt1', 'FFFFFF'), ('dk2', '334155'), ('lt2', 'F1F5F9'),
                 ('accent1', '1D4ED8'), ('accent2', '0F766E'), ('accent3', 'D97706'),
                 ('accent4', '7C3AED'), ('accent5', 'BE123C'), ('accent6', '0284C7'),
                 ('hlink', '2563EB'), ('folHlink', '7C3AED')]:
        sub(sub(cs, f'a:{k}'), 'a:srgbClr', val=v)
    fs = sub(te, 'a:fontScheme', name='RedFonts')
    for tag_name in ('majorFont', 'minorFont'):
        f = sub(fs, f'a:{tag_name}')
        sub(f, 'a:latin', typeface='DejaVu Sans')
        sub(f, 'a:ea', typeface='Noto Sans CJK SC')
        sub(f, 'a:cs', typeface='DejaVu Sans')
    sub(te, 'a:fmtScheme', name='Office')
    parts['ppt/theme/theme1.xml'] = xb(theme)

    sm = new_doc('sldMaster')
    sm.remove(sm.find('p:clrMapOvr', NS))
    sub(sm, 'p:clrMap', bg1='lt1', tx1='dk1', bg2='lt2', tx2='dk2',
        **{f'accent{i}': f'accent{i}' for i in range(1, 7)}, hlink='hlink', folHlink='folHlink')
    llst = sub(sm, 'p:sldLayoutIdLst')
    sub(llst, 'p:sldLayoutId', id='2147483649', **{tag('r:id'): 'rId1'})
    sub(llst, 'p:sldLayoutId', id='2147483650', **{tag('r:id'): 'rId2'})
    parts['ppt/slideMasters/slideMaster1.xml'] = xb(sm)
    sm_rels = E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})
    sub(sm_rels, 'rel:Relationship', Id='rId1', Type=DOC_REL + 'slideLayout', Target='../slideLayouts/slideLayout1.xml')
    sub(sm_rels, 'rel:Relationship', Id='rId2', Type=DOC_REL + 'slideLayout', Target='../slideLayouts/slideLayout2.xml')
    sub(sm_rels, 'rel:Relationship', Id='rId3', Type=DOC_REL + 'theme', Target='../theme/theme1.xml')
    parts['ppt/slideMasters/_rels/slideMaster1.xml.rels'] = xb(sm_rels)

    layouts = [
        ('Title Slide', 'title', [('Title 1', 'ctrTitle', 0, (0.8, 1.8, width - 1.6, 1.4), 'Template Title', 34),
                                   ('Subtitle 2', 'subTitle', 1, (0.8, 3.5, width - 1.6, 1.2), 'Template Subtitle', 20)]),
        ('Title and Content', 'obj', [('Title 1', 'title', 0, (0.6, 0.4, width - 1.2, 0.9), 'Content Title', 24),
                                      ('Content Placeholder 2', 'body', 1, (0.6, 1.5, width - 1.2, height - 2.1), 'Body', 16)]),
    ]
    for idx, (lname, ltype, phs) in enumerate(layouts, 1):
        sl = new_doc('sldLayout')
        sl.set('type', ltype)
        sl.find('p:cSld', NS).set('name', lname)
        tree = sl.find('p:cSld/p:spTree', NS)
        for sid, (nm, pt, pidx, bx, txt, fsz) in enumerate(phs, 2):
            add_ph_shape(tree, sid, nm, pt, pidx, bx, txt, fsz)
        parts[f'ppt/slideLayouts/slideLayout{idx}.xml'] = xb(sl)
        sl_rels = E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})
        sub(sl_rels, 'rel:Relationship', Id='rId1', Type=DOC_REL + 'slideMaster', Target='../slideMasters/slideMaster1.xml')
        parts[f'ppt/slideLayouts/_rels/slideLayout{idx}.xml.rels'] = xb(sl_rels)

    for si in range(1, n_slides + 1):
        layout_idx = 1 if si == 1 else 2
        if si == 1:
            phs = [('Title 1', 'ctrTitle', 0, (0.8, 1.8, width - 1.6, 1.4), 'Target Cover', 34),
                   ('Subtitle 2', 'subTitle', 1, (0.8, 3.5, width - 1.6, 1.2), 'Target Subtitle', 20)]
        else:
            phs = [('Title 1', 'title', 0, (0.6, 0.4, width - 1.2, 0.9), f'Content Slide {si}', 24),
                   ('Content Placeholder 2', 'body', 1, (0.6, 1.5, width - 1.2, height - 2.1), f'Sample body {si}', 16)]
        sd = new_doc('sld')
        tree = sd.find('p:cSld/p:spTree', NS)
        for sid, (nm, pt, pidx, bx, txt, fsz) in enumerate(phs, 2):
            add_ph_shape(tree, sid, nm, pt, pidx, bx, txt, fsz)
        parts[f'ppt/slides/slide{si}.xml'] = xb(sd)
        sd_rels = E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})
        sub(sd_rels, 'rel:Relationship', Id='rId1', Type=DOC_REL + 'slideLayout', Target=f'../slideLayouts/slideLayout{layout_idx}.xml')
        parts[f'ppt/slides/_rels/slide{si}.xml.rels'] = xb(sd_rels)

    prs = E.Element(tag('p:presentation'), nsmap={'p': NS['p'], 'r': NS['r'], 'a': NS['a']})
    ml = sub(prs, 'p:sldMasterIdLst')
    sub(ml, 'p:sldMasterId', id='2147483648', **{tag('r:id'): 'rId1'})
    slst = sub(prs, 'p:sldIdLst')
    for si in range(1, n_slides + 1):
        sub(slst, 'p:sldId', id=str(255 + si), **{tag('r:id'): f'rId{si + 1}'})
    sub(prs, 'p:sldSz', cx=w_emu, cy=h_emu)
    sub(prs, 'p:notesSz', cx=6858000, cy=9144000)
    parts['ppt/presentation.xml'] = xb(prs)

    prs_rels = E.Element(tag('rel:Relationships'), nsmap={None: NS['rel']})
    sub(prs_rels, 'rel:Relationship', Id='rId1', Type=DOC_REL + 'slideMaster', Target='slideMasters/slideMaster1.xml')
    for si in range(1, n_slides + 1):
        sub(prs_rels, 'rel:Relationship', Id=f'rId{si + 1}', Type=DOC_REL + 'slide', Target=f'slides/slide{si}.xml')
    sub(prs_rels, 'rel:Relationship', Id=f'rId{n_slides + 2}', Type=DOC_REL + 'theme', Target='theme/theme1.xml')
    parts['ppt/_rels/presentation.xml.rels'] = xb(prs_rels)

    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for k in sorted(parts):
            zf.writestr(k, parts[k])


def make_text_pdf(path: Path, fig_png: Path):
    from PIL import Image, ImageDraw

    # figure PNG (bar-like synthetic image)
    im = Image.new('RGB', (640, 360), (248, 250, 252))
    dr = ImageDraw.Draw(im)
    dr.rectangle([40, 40, 260, 300], fill=(100, 116, 139))
    dr.rectangle([320, 20, 540, 300], fill=(29, 78, 216))
    dr.text((40, 320), 'Figure 1. Efficiency Comparison', fill=(15, 23, 42))
    im.save(fig_png)

    # dependency-free single-page PDF with a real text layer
    lines = [
        'Paper Title: Bi-Layer Hydrogel Doubles Synthetic Flux',
        'Abstract',
        'We report a bi-layer hydrogel that reaches 92.6% efficiency, up from 71.2% for the control (n=5).',
        '1 Results',
        'Figure 1. Efficiency reaches 92.6% under 10 suns.',
        'Variant B: 92.6 +/- 1.1 %. Control: 71.2 +/- 0.9 %.',
    ]
    content = b'BT /F1 12 Tf 60 720 Td 14 TL\n'
    for ln in lines:
        safe = ln.encode('latin-1', 'replace').decode('latin-1')
        content += f'({safe}) Tj T*\n'.encode('latin-1')
    content += b'ET'
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
        b'<< /Length ' + str(len(content)).encode() + b' >>\nstream\n' + content + b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f'{i} 0 obj\n'.encode() + obj + b'\nendobj\n'
    xref_pos = len(out)
    out += f'xref\n0 {len(objects) + 1}\n'.encode()
    out += b'0000000000 65535 f \n'
    for off in offsets:
        out += f'{off:010d} 00000 n \n'.encode()
    out += f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n'.encode()
    path.write_bytes(bytes(out))


def make_scanned_pdf(path: Path):
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (612, 792), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.text((60, 60), 'Scanned page: no text layer', fill=(15, 23, 42))
    im.save(path, 'PDF', resolution=72.0)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=kw.pop('timeout', 300), **kw)


RESULTS: list[dict] = []


def rec(name, ok, detail=''):
    RESULTS.append({'name': name, 'ok': bool(ok), 'detail': detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}")


def main():
    root = Path(sys.argv[1]).resolve()
    art = Path(sys.argv[2]).resolve()
    shutil.rmtree(art, ignore_errors=True)
    art.mkdir(parents=True)
    SCRIPTS = root / 'scripts'

    # ---- 1. package constraints ----
    files = [p for p in root.rglob('*') if p.is_file()]
    forbidden = [str(p.relative_to(root)) for p in root.rglob('*') if p.name == '.gitignore' or p.suffix == '.pyc' or '__pycache__' in str(p)]
    no_symlinks = not any(p.is_symlink() for p in root.rglob('*'))
    skill_root = (root / 'SKILL.md').is_file()
    rec('1a_package_constraints',
        skill_root and no_symlinks and not forbidden and 1 <= len(files) <= 50,
        f"files={len(files)} forbidden={forbidden[:2]} skill_root={skill_root}")

    hard = ('pptx', 'fitz', 'cv2', 'numpy', 'pandas')
    bad_imports = []
    for sc in SCRIPTS.glob('*.py'):
        txt = sc.read_text(encoding='utf-8')
        for line in txt.splitlines():
            s = line.strip()
            # only module-level (non-indented) imports count as hard dependencies
            if line[:1] not in (' ', '\t') and (s.startswith('import ') or s.startswith('from ')):
                for m in hard:
                    if m in s.split():
                        bad_imports.append(f'{sc.name}: {s}')
    rec('1b_anti_mock_no_hard_imports', not bad_imports, str(bad_imports[:3]))

    # ---- fixtures ----
    work = art / 'work'
    work.mkdir()
    tpl = art / 'template.potx'
    starter = art / 'starting.pptx'
    paper = art / 'paper.pdf'
    fig = art / 'fig1.png'
    scanned = art / 'scanned.pdf'
    make_template(tpl, is_potx=True, n_slides=3)
    make_template(starter, is_potx=False, n_slides=2)
    make_text_pdf(paper, fig)
    make_scanned_pdf(scanned)

    # ---- 2. real pipeline ----
    rc = run([sys.executable, str(SCRIPTS / 'adapter.py'), 'inspect', str(tpl), '--audit', str(work / 'tpl.json')]).returncode
    rec('2a_template_inspect', rc == 0 and json.loads((work / 'tpl.json').read_text()).get('layouts'), f'rc={rc}')

    rc = run([sys.executable, str(SCRIPTS / 'intake.py'), 'extract', str(paper), '--work-dir', str(work)]).returncode
    manifest = json.loads((work / 'intake-manifest.json').read_text(encoding='utf-8'))
    pdf0 = manifest['pdfs'][0]
    rec('2b_intake_text_pdf', rc == 0 and pdf0.get('page_count', 0) >= 1 and not pdf0.get('needs_ocr_pages'),
        f"rc={rc} pages={pdf0.get('page_count')} needs_ocr={pdf0.get('needs_ocr_pages')}")

    plan = {
        'template': str(tpl), 'starting_deck': str(starter),
        'slides': [
            {'id': 'cover', 'source_slide': 1, 'from_slide': 1,
             'notes': 'Opening cover.',
             'text': [{'placeholder': 0, 'paragraphs': 'Bi-Layer Hydrogel Achieves **92.6%** Efficiency'},
                      {'placeholder': 1, 'paragraphs': '**Zero-Dependency OOXML** · POTX Preserved'}]},
            {'id': 'results', 'layout_index': 2,
             'notes': 'Native figure and summary.',
             'title': 'Variant B Raises Efficiency to **92.6%** (n=5)',
             'source_ref': 'paper.pdf#p1 (§1 Results)',
             'figures': [{'id': 'fig1', 'source': str(fig), 'source_ref': 'paper.pdf#p1 (Figure 1)', 'box': [0.6, 1.6, 5.8, 4.2]}],
             'textboxes': [{'box_in': [6.8, 1.6, 5.8, 4.2], 'bullets': ['**核心提升:** +21.4 个百分点', '**保真:** 母版字节不变']}]},
        ],
    }
    plan_p = art / 'plan.json'
    plan_p.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    out = art / 'full'
    rc = run([sys.executable, str(SCRIPTS / 'run_pipeline.py'), '--plan', str(plan_p),
              '--out-dir', str(out), '--dpi', '100', '--intake', str(work / 'intake-manifest.json')]).returncode
    fid = json.loads((out / 'template-fidelity.json').read_text(encoding='utf-8')) if (out / 'template-fidelity.json').is_file() else {}
    rr = json.loads((out / 'render-audit.json').read_text(encoding='utf-8')) if (out / 'render-audit.json').is_file() else {}
    res = json.loads((out / 'result.json').read_text(encoding='utf-8')) if (out / 'result.json').is_file() else {}
    contract_ok = all(k in res for k in ('case_id', 'status', 'sources', 'evidence_map', 'change_records', 'uncertainty'))
    shared_ok = (fid.get('shared_template_parts_verified', 0) or 0) > 0
    verdict_ok = rr.get('verdict') in ('PASS', 'WARN') and not rr.get('errors')
    rec('2c_full_pipeline', rc in (0, 3) and (out / 'adapted.pptx').is_file() and contract_ok and shared_ok and verdict_ok,
        f"rc={rc} verdict={rr.get('verdict')} shared={shared_ok} contract={contract_ok}")

    # ---- 2d CJK dense + native chart/table + aliases ----
    plan_cjk = {
        'template': str(tpl),
        'slides': [
            {'id': 'dense', 'layout_index': 2,
             'title': '超长中文标题：双层水凝胶在十倍太阳下将合成通量提升至 92.6% 且母版版式主题字节完全保持不变',
             'textboxes': [{'box': [0.6, 1.3, 6.2, 5.6], 'items': [
                 '**效率:** 92.6% (n=5, ±1.1)',
                 '**对照:** 71.2% (±0.9)',
                 '**提升:** +21.4 个百分点',
                 '**保真:** 母版/版式/主题字节 100% 不变',
                 '**证据:** paper.pdf#p1 Figure 1',
                 '**局限:** 未重算统计检验',
                 '**结论:** 双层结构主导增益',
                 '**备注:** 详见讲者备注与 Q&A',
             ]}],
             'charts': [{'box': [7.1, 1.3, 5.6, 3.9], 'type': 'column',
                         'categories': ['对照', '变体B'], 'series': [{'name': '效率%', 'values': [71.2, 92.6]}]}],
             'tables': [{'box': [7.1, 5.4, 5.6, 1.5], 'headers': ['组', '效率%'],
                         'rows': [['对照', '71.2'], ['变体B', '92.6']]}]},
        ],
    }
    plan_cjk_p = art / 'plan_cjk.json'
    plan_cjk_p.write_text(json.dumps(plan_cjk, ensure_ascii=False, indent=2), encoding='utf-8')
    out_cjk = art / 'cjk'
    rc = run([sys.executable, str(SCRIPTS / 'run_pipeline.py'), '--plan', str(plan_cjk_p),
              '--out-dir', str(out_cjk), '--dpi', '100']).returncode
    fid_cjk = json.loads((out_cjk / 'template-fidelity.json').read_text(encoding='utf-8'))
    rr_cjk = json.loads((out_cjk / 'render-audit.json').read_text(encoding='utf-8'))
    has_chart = False
    has_table = False
    if (out_cjk / 'adapted.pptx').is_file():
        with zipfile.ZipFile(out_cjk / 'adapted.pptx') as z:
            names = z.namelist()
            has_chart = any(n.startswith('ppt/charts/chart') and n.endswith('.xml') for n in names)
            slide_xml = [n for n in names if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
            has_table = any('a:tbl' in z.read(n).decode('utf-8') for n in slide_xml)
    rec('2d_cjk_dense_chart_table_aliases', rc in (0, 3) and (out_cjk / 'adapted.pptx').is_file()
        and has_chart and has_table and rr_cjk.get('verdict') in ('PASS', 'WARN') and not rr_cjk.get('errors'),
        f"rc={rc} verdict={rr_cjk.get('verdict')} chart={has_chart} table={has_table}")

    # ---- 3. missing figure skip ----
    plan2 = json.loads(plan_p.read_text(encoding='utf-8'))
    plan2['slides'][1]['figures'] = [{'id': 'missing', 'source': str(art / 'absent.png'), 'box': [0.6, 1.6, 5.8, 4.2]}]
    plan2_p = art / 'plan_missing_fig.json'
    plan2_p.write_text(json.dumps(plan2, ensure_ascii=False, indent=2), encoding='utf-8')
    out2 = art / 'missing_fig'
    rc = run([sys.executable, str(SCRIPTS / 'run_pipeline.py'), '--plan', str(plan2_p),
              '--out-dir', str(out2), '--dpi', '100']).returncode
    fid2 = json.loads((out2 / 'template-fidelity.json').read_text(encoding='utf-8'))
    res2 = json.loads((out2 / 'result.json').read_text(encoding='utf-8'))
    skip_warn = any('skipped' in w for w in fid2.get('warnings', []))
    in_uncertainty = any('template-fidelity' in u for u in res2.get('uncertainty', []))
    rec('3a_missing_figure_skips_with_warning', rc in (0, 3) and (out2 / 'adapted.pptx').is_file() and skip_warn and in_uncertainty,
        f"rc={rc} warnings={fid2.get('warnings', [])[:1]}")

    # ---- 4. orphan slide cleanup ----
    plan3 = {'template': str(tpl), 'slides': [
        {'id': 'keep', 'source_slide': 1, 'text': [{'placeholder': 0, 'paragraphs': 'Kept Cover'}]},
        {'id': 'new', 'layout_index': 2, 'title': 'New Content Slide'},
    ]}
    plan3_p = art / 'plan_orphan.json'
    plan3_p.write_text(json.dumps(plan3, ensure_ascii=False, indent=2), encoding='utf-8')
    out3 = art / 'orphan'
    rc = run([sys.executable, str(SCRIPTS / 'run_pipeline.py'), '--plan', str(plan3_p), '--out-dir', str(out3), '--dpi', '100']).returncode
    orphan = []
    if (out3 / 'adapted.pptx').is_file():
        with zipfile.ZipFile(out3 / 'adapted.pptx') as z:
            names = z.namelist()
            slide_parts = [n for n in names if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
            rels = z.read('ppt/_rels/presentation.xml.rels').decode('utf-8')
            import re as _re
            referenced = set()
            for m in _re.findall(r'Target="([^"]+)"', rels):
                t = m if m.startswith('/') else 'ppt/' + m
                t = t.lstrip('/')
                if _re.fullmatch(r'ppt/slides/slide\d+\.xml', t):
                    referenced.add(t)
            orphan = sorted(set(slide_parts) - referenced)
            leftovers = [n for n in ('ppt/slides/slide2.xml', 'ppt/slides/slide3.xml') if n in names]
    rec('4a_orphan_slide_cleanup', rc in (0, 3) and (out3 / 'adapted.pptx').is_file() and not orphan and not leftovers,
        f"rc={rc} orphan={orphan} leftovers={leftovers}")

    # ---- 5. out-of-canvas rejection ----
    plan4 = {'template': str(tpl), 'slides': [
        {'id': 'oob', 'layout_index': 2, 'title': 'Out of Canvas',
         'textboxes': [{'box_in': [15.0, 1.0, 2.0, 2.0], 'bullets': ['off-canvas']}]}]}
    plan4_p = art / 'plan_oob.json'
    plan4_p.write_text(json.dumps(plan4, ensure_ascii=False, indent=2), encoding='utf-8')
    p4 = run([sys.executable, str(SCRIPTS / 'adapter.py'), 'adapt', str(plan4_p),
              '--pptx', str(art / 'oob.pptx'), '--audit', str(art / 'oob_fid.json')])
    rec('5a_out_of_canvas_rejected', p4.returncode != 0 and 'canvas' in (p4.stderr + p4.stdout),
        f"rc={p4.returncode} err={p4.stderr.strip()[:80]}")

    # ---- 6. negative paths ----
    p = run([sys.executable, str(SCRIPTS / 'run_pipeline.py'), '--plan', str(art / 'nope.json'), '--out-dir', str(art / 'neg')])
    rec('6a_missing_plan_clean', p.returncode != 0 and 'Traceback' not in p.stderr, f"rc={p.returncode}")

    (art / 'bad_plan.json').write_text('{not json', encoding='utf-8')
    p = run([sys.executable, str(SCRIPTS / 'adapter.py'), 'adapt', str(art / 'bad_plan.json'),
             '--pptx', str(art / 'bad.pptx'), '--audit', str(art / 'bad_fid.json')])
    rec('6b_malformed_plan_clean', p.returncode != 0 and 'Traceback' not in p.stderr, f"rc={p.returncode}")

    bad_tpl = art / 'corrupt.pptx'
    bad_tpl.write_bytes(b'not a zip')
    p = run([sys.executable, str(SCRIPTS / 'adapter.py'), 'inspect', str(bad_tpl), '--audit', str(art / 'corrupt.json')])
    rec('6c_corrupt_template_clean', p.returncode != 0 and 'Traceback' not in p.stderr, f"rc={p.returncode}")

    # ---- 7. renderer stripped → partial ----
    stripped_env = dict(os.environ)
    path = stripped_env.get('PATH', '')
    stripped_env['PATH'] = ':'.join(p for p in path.split(':') if not any(b in p for b in ('/usr/bin', '/usr/local/bin')))
    out5 = art / 'stripped'
    p = run([sys.executable, str(SCRIPTS / 'run_pipeline.py'), '--plan', str(plan_p), '--out-dir', str(out5), '--dpi', '100'],
            env=stripped_env)
    res5 = json.loads((out5 / 'result.json').read_text(encoding='utf-8')) if (out5 / 'result.json').is_file() else {}
    rec('7a_renderer_stripped_partial', p.returncode in (2, 3) and res5.get('status') in ('partial', 'failed') and 'Traceback' not in p.stderr,
        f"rc={p.returncode} status={res5.get('status')}")

    # ---- 8. OCR / scanned ----
    rc = run([sys.executable, str(SCRIPTS / 'intake.py'), 'extract', str(scanned), '--work-dir', str(work)]).returncode
    manifest = json.loads((work / 'intake-manifest.json').read_text(encoding='utf-8'))
    sc = [pdf for pdf in manifest['pdfs'] if str(pdf.get('file')) == str(scanned)][0]
    rec('8a_scanned_needs_ocr_flagged', rc == 0 and bool(sc.get('needs_ocr_pages')),
        f"rc={rc} needs_ocr={sc.get('needs_ocr_pages')} ocr_applied={sc.get('ocr_applied_pages')}")

    # ---- 9. PDF text + PNG nonblank (PIL independent of cv2) ----
    if (out / 'preview' / 'adapted.pdf').is_file():
        pdftotext = shutil.which('pdftotext')
        txt = run([pdftotext, str(out / 'preview' / 'adapted.pdf'), '-']).stdout
        chars = len(txt.strip())
    else:
        chars = 0
    pngs = sorted((out / 'preview').glob('slide-*.png'))
    nonblank = 0
    from PIL import Image
    for png in pngs:
        im = Image.open(png).convert('L')
        hist = im.histogram()
        if sum(hist) - hist[255] > 200:  # non-white pixels present
            nonblank += 1
    rec('9a_pdf_text_and_png_nonblank', chars > 50 and nonblank == len(pngs) and len(pngs) >= 2,
        f"pdf_chars={chars} pngs={len(pngs)} nonblank={nonblank}")

    # ---- summary ----
    passed = sum(1 for r in RESULTS if r['ok'])
    total = len(RESULTS)
    summary = {'total': total, 'passed': passed, 'failed': total - passed, 'results': RESULTS}
    (art / 'independent_results.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'\n==== SUMMARY {passed}/{total} PASS; {total - passed} FAIL ====')
    return 0 if passed == total else 1


if __name__ == '__main__':
    raise SystemExit(main())
