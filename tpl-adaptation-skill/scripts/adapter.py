#!/usr/bin/env python3
"""Bind source slides to real target layouts (Build-First), normalize schema aliases, and verify template fidelity."""

import argparse
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from deck import E, NS, PRESENTATION, Package, build, inventory, selected_shape, shape_info, sha, slide_tree, tag, target


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def actual(package, position):
    if type(position) is not int or not 1 <= position <= len(package.slides):
        raise ValueError(f'expected 1..{len(package.slides)} slide position, got {position!r}')
    return package.slides[position - 1][2]


def paragraphs(shape):
    result = []
    for paragraph in shape.findall('p:txBody/a:p', NS):
        parts = []
        for node in paragraph.iter():
            if node.tag == tag('a:t'):
                parts.append(node.text or '')
            elif node.tag == tag('a:br'):
                parts.append('\n')
        result.extend(''.join(parts).split('\n'))
    return result


def native_notes(package, part):
    note = package.related(part, 'notesSlide')
    if not note:
        return ''
    for shape in slide_tree(package.read(note)).findall('p:sp', NS):
        placeholder = shape.find('p:nvSpPr/p:nvPr/p:ph', NS)
        if placeholder is not None and placeholder.get('type') == 'body':
            return '\n'.join(paragraphs(shape))
    return ''


def source_selection(operation):
    return {key: operation['from_' + key] for key in ('shape_id', 'placeholder') if 'from_' + key in operation}


def _normalize_box(obj):
    for key in ('box_in', 'box', 'bbox', 'rect'):
        if key in obj and obj[key] is not None:
            obj['box_in'] = obj[key]
            break


def _normalize_plan(plan):
    if 'starting_deck' not in plan:
        for alias in ('source_deck', 'input_deck'):
            if alias in plan and plan[alias]:
                plan['starting_deck'] = plan.pop(alias)
                break
    chart_aliases = {
        'col': 'column',
        'vertical_bar': 'column',
        'horizontal_bar': 'bar',
        'stacked_col': 'stacked_column',
        'stacked': 'stacked_column',
    }
    for slide in plan.get('slides', []):
        if 'notes' not in slide and 'speaker_notes' in slide:
            slide['notes'] = slide.pop('speaker_notes')
        if 'replacements' not in slide and 'find' in slide and 'replace' in slide:
            slide['replacements'] = [{'find': slide.pop('find'), 'replace': slide.pop('replace')}]
        for op in slide.get('text', []):
            if 'paragraphs' not in op:
                for alias in ('text', 'content', 'body'):
                    if alias in op:
                        op['paragraphs'] = op.pop(alias)
                        break
        for fig in slide.get('figures', []):
            _normalize_box(fig)
            if 'source' not in fig:
                for alias in ('path', 'image', 'file'):
                    if alias in fig:
                        fig['source'] = fig.pop(alias)
                        break
        for tb in slide.get('textboxes', []):
            _normalize_box(tb)
            if 'font_size' not in tb and 'size' in tb:
                tb['font_size'] = tb.pop('size')
            if 'bullets' not in tb:
                for alias in ('items', 'points', 'lines'):
                    if alias in tb and tb[alias] is not None:
                        tb['bullets'] = tb.pop(alias)
                        break
            if 'text' not in tb and 'content' in tb:
                tb['text'] = tb.pop('content')
        for tbl in slide.get('tables', []):
            _normalize_box(tbl)
            if 'font_size' not in tbl and 'size' in tbl:
                tbl['font_size'] = tbl.pop('size')
            if 'headers' in tbl and tbl['headers']:
                hdr = tbl.pop('headers')
                rows = list(tbl.get('rows') or [])
                if not rows or rows[0] != hdr:
                    tbl['rows'] = [hdr] + rows
        for ch in slide.get('charts', []):
            _normalize_box(ch)
            if 'chart_type' not in ch and 'type' in ch:
                ch['chart_type'] = ch.pop('type')
            if 'chart_type' in ch:
                ct = str(ch['chart_type']).lower()
                ch['chart_type'] = chart_aliases.get(ct, ct)
    return plan


def compile_plan(path):
    plan = _normalize_plan(read_json(path))
    directory = path.resolve().parent
    plan['template'] = str(Path(plan['template']) if Path(plan['template']).is_absolute() else (directory / plan['template']))
    _sd = plan.pop('starting_deck', None)
    starter = (Path(_sd) if Path(_sd).is_absolute() else (directory / _sd)) if _sd else None
    starting = Package(starter) if starter else None
    trace = []
    warnings = []

    for number, slide in enumerate(plan.get('slides', []), 1):
        from_slide_num = slide.get('from_slide')
        if from_slide_num is not None:
            if starting is None:
                raise ValueError('from_slide requires an actual starting_deck')
            starting_part = actual(starting, slide.pop('from_slide'))
            source_slide = starting.read(starting_part)
            if not slide.get('notes'):
                slide['notes'] = native_notes(starting, starting_part)
        else:
            starting_part = source_slide = None
        copies = []
        filtered_text = []
        for operation in slide.get('text', []):
            source_selector = source_selection(operation)
            if source_selector:
                if source_slide is None:
                    raise ValueError('from_placeholder / from_shape_id requires from_slide')
                if 'paragraphs' not in operation:
                    source_shape = selected_shape(source_slide, source_selector)
                    extracted = paragraphs(source_shape)
                    if not any(item.strip() for item in extracted):
                        warnings.append(f'slide {number}: cleared target slot from blank source {source_selector}')
                        extracted = ['']
                    operation['paragraphs'] = extracted
                    copies.append({
                        'starting_shape_id': shape_info(source_shape)['shape_id'],
                        'target_selector': {key: operation[key] for key in ('placeholder', 'shape_id') if key in operation},
                    })
                for key in source_selector:
                    operation.pop('from_' + key, None)
            filtered_text.append(operation)
        slide['text'] = filtered_text
        for entry in slide.get('figures', []):
            entry['source'] = str(Path(entry['source']) if Path(entry['source']).is_absolute() else (directory / entry['source']))
        trace.append({'position': number, 'from_slide': from_slide_num, 'starting_slide_part': starting_part, 'transferred': copies})
    return plan, {'starting_pptx_sha256': sha(starter.read_bytes()) if starter else None, 'mapping': trace, 'warnings': warnings}


def chain(package, slide_part):
    result = []
    node = slide_part
    for kind in ('slideLayout', 'slideMaster', 'theme'):
        node = package.related(node, kind)
        if node is None or node not in package.parts:
            return None
        result.append(node)
    return result


def role_is_valid(package, layout, master):
    masters = package.prs.find('p:sldMasterIdLst', NS)
    master_relations = package.relations(PRESENTATION)
    if masters is None or not any(
        target(PRESENTATION, master_relations[item.get(tag('r:id'))].get('Target')) == master
        for item in masters
        if item.get(tag('r:id')) in master_relations
    ):
        return False
    document = package.read(master)
    relations = package.relations(master)
    layout_list = document.find('p:sldLayoutIdLst', NS)
    if layout_list is None:
        return False
    return any(
        target(master, relations[item.get(tag('r:id'))].get('Target')) == layout
        for item in layout_list
        if item.get(tag('r:id')) in relations
    )


def shared_hashes(package):
    return {
        part: sha(content)
        for part, content in package.parts.items()
        if re.match(r'ppt/(theme|slideMasters|slideLayouts)/', part)
    }


def verify(plan, output, traced, build_summary=None):
    """Advisory template-fidelity audit: checks shared master/layout/theme bytes, canvas, and layout chains."""
    template, finished = Package(Path(plan['template'])), Package(output)
    template_hashes, output_hashes = shared_hashes(template), shared_hashes(finished)
    errors = []
    warnings = list(traced.get('warnings') or [])
    warnings.extend((build_summary or {}).get('warnings') or [])

    if any(output_hashes.get(name) != checksum for name, checksum in template_hashes.items()):
        errors.append('output changed shared theme, master or layout bytes')
    if (template.width, template.height) != (finished.width, finished.height):
        errors.append('output canvas differs from the target template')
    if len(finished.slides) != len(plan.get('slides', [])):
        warnings.append(f'actual slide count ({len(finished.slides)}) != plan slides ({len(plan.get("slides", []))})')

    b_slides = {s.get('position'): s for s in (build_summary or {}).get('slides', [])}
    pages = []
    for position, item in enumerate(plan.get('slides', []), 1):
        if position > len(finished.slides):
            break
        part = actual(finished, position)
        ch = chain(finished, part)
        if not ch:
            errors.append(f'slide {position}: broken layout->master->theme chain')
            continue
        layout, master, theme = ch
        if not role_is_valid(finished, layout, master):
            errors.append(f'slide {position}: master does not register its layout')
        actual_notes = native_notes(finished, part)
        bs = b_slides.get(position, {})
        slide_refs = list(bs.get('source_refs') or [])
        if not slide_refs:
            for k in ('source_refs', 'evidence'):
                v = item.get(k)
                if isinstance(v, list):
                    slide_refs.extend(str(x) for x in v if x)
                elif isinstance(v, str) and v.strip():
                    slide_refs.append(v.strip())
            if isinstance(item.get('source_ref'), str) and item['source_ref'].strip():
                slide_refs.append(item['source_ref'].strip())
        fig_details = bs.get('figure_details') or [
            {
                'source': Path(f['source']).name,
                **({'source_ref': f['source_ref']} if f.get('source_ref') else {}),
            }
            for f in item.get('figures', [])
        ]
        pages.append({
            'position': position,
            'id': item.get('id', f's{position}'),
            'action': bs.get('action') or ('cloned_and_edited' if item.get('source_slide') is not None else 'instantiated_from_layout'),
            'reordered': bs.get('reordered', False),
            'source_slide': item.get('source_slide'),
            'slide_part': part,
            'layout': layout,
            'master': master,
            'theme': theme,
            'editable_slots': len(item.get('text', [])),
            'cleared_placeholders': bs.get('cleared_placeholders', []),
            'replacements': bs.get('replacements_applied', item.get('replacements', [])),
            'added_elements': {
                'figures': len(item.get('figures', [])),
                'textboxes': len(item.get('textboxes', [])),
                'tables': len(item.get('tables', [])),
                'charts': len(item.get('charts', [])),
            },
            'figures': fig_details,
            'plan_source_refs': slide_refs,
            'notes_updated': bs.get('notes_updated', bool(str(item.get('notes') or '').strip())),
            'has_notes': bool(actual_notes.strip()),
            'source_transfer': traced['mapping'][position - 1],
        })

    shared_masters_sha256 = {
        name: {'before': checksum, 'after': output_hashes.get(name)}
        for name, checksum in sorted(template_hashes.items())
        if name.startswith('ppt/slideMasters/')
    }
    return {
        'status': 'failed' if errors else 'passed',
        'errors': errors,
        'warnings': warnings,
        'template_sha256': sha(Path(plan['template']).read_bytes()),
        'output_sha256': sha(output.read_bytes()),
        'starting_pptx_sha256': traced['starting_pptx_sha256'],
        'template_slide_count': len(template.slides),
        'deleted_template_slides': (build_summary or {}).get('deleted_template_slides', []),
        'appended_slides': (build_summary or {}).get('appended_slides', []),
        'shared_masters_sha256': shared_masters_sha256,
        'shared_template_parts_verified': len(template_hashes),
        'verified_canvas_emu': [finished.width, finished.height],
        'slides': pages,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('inspect', 'adapt', 'verify'))
    parser.add_argument('input', type=Path)
    parser.add_argument('--pptx', type=Path)
    parser.add_argument('--audit', type=Path, required=True)
    args = parser.parse_args()
    try:
        destinations = [args.input, args.audit, *([args.pptx] if args.pptx else [])]
        if len(set(item.resolve() for item in destinations)) != len(destinations):
            raise ValueError('input, audit and editable output must be distinct paths')
        args.audit.parent.mkdir(parents=True, exist_ok=True)
        if args.command == 'inspect':
            record = inventory(Package(args.input))
        else:
            if args.pptx is None:
                raise ValueError('adapt and verify need --pptx')
            plan, trace = compile_plan(args.input)
            if args.command == 'adapt':
                args.pptx.parent.mkdir(parents=True, exist_ok=True)
                with TemporaryDirectory(dir=args.pptx.parent) as folder:
                    step = Path(folder)
                    spec, deck, build_rep = step / 'compiled.json', step / 'candidate.pptx', step / 'build.json'
                    dump(spec, plan)
                    build(spec, deck, build_rep)
                    build_summary = read_json(build_rep) if build_rep.is_file() else None
                    deck.replace(args.pptx)
                record = verify(plan, args.pptx, trace, build_summary=build_summary)
            else:
                record = verify(plan, args.pptx, trace)
        dump(args.audit, record)
        print(json.dumps({'status': record.get('status', 'ok'), 'pages': len(record['slides']), 'errors': record.get('errors', [])}, ensure_ascii=False))
        if record.get('errors'):
            return 2
    except (OSError, BadZipFile, E.XMLSyntaxError, TypeError, ValueError, KeyError) as error:
        parser.exit(2, f'adapter: {error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
