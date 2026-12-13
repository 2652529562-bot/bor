#!/usr/bin/env python3
"""Bind source slides to real target layouts and attest the emitted PPTX."""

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
        raise ValueError(f'expected an existing physical slide position, got {position!r}')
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


def compile_plan(path):
    plan = read_json(path)
    directory = path.resolve().parent
    plan['template'] = str(Path(plan['template']) if Path(plan['template']).is_absolute() else (directory / plan['template']))
    template = Package(Path(plan['template']))
    # notesMaster is auto-created by deck.note_master() when absent; do not block.
    _sd = plan.pop('starting_deck', None)
    starter = (Path(_sd) if Path(_sd).is_absolute() else (directory / _sd)) if _sd else None
    starting = Package(starter) if starter else None
    for entry in plan['sources'].values():
        source = Path(entry['source']) if Path(entry['source']).is_absolute() else (directory / entry['source'])
        if not source.is_file():
            raise ValueError(f'cannot verify missing evidence {entry["source"]!r}')
        entry['source'] = str(source)
    trace = []
    for number, slide in enumerate(plan['slides'], 1):
        if slide.get('from_slide') is not None:
            if starting is None:
                raise ValueError('from_slide requires an actual starting_deck')
            starting_part = actual(starting, slide.pop('from_slide'))
            source_slide = starting.read(starting_part)
            if not slide.get('notes'):
                slide['notes'] = native_notes(starting, starting_part)
        else:
            starting_part = source_slide = None
        copies = []
        for operation in slide.get('text', []):
            source_selector = source_selection(operation)
            if source_selector:
                if source_slide is None or 'paragraphs' in operation:
                    raise ValueError('each transfer needs one starting slot or supplied paragraphs')
                source_shape = selected_shape(source_slide, source_selector)
                operation['paragraphs'] = paragraphs(source_shape)
                if not any(item.strip() for item in operation['paragraphs']):
                    raise ValueError('cannot transfer a blank source slot as content')
                copies.append({'starting_shape_id': shape_info(source_shape)['shape_id'],
                               'target_selector': {key: operation[key] for key in ('placeholder', 'shape_id')
                                                   if key in operation}})
                for key in source_selector:
                    operation.pop('from_' + key)
        for entry in slide.get('figures', []):
            entry['source'] = str(Path(entry['source']) if Path(entry['source']).is_absolute() else (directory / entry['source']))
        trace.append({'position': number, 'starting_slide_part': starting_part, 'transferred': copies})
    return plan, {'starting_pptx_sha256': sha(starter.read_bytes()) if starter else None, 'mapping': trace}


def chain(package, slide_part):
    result = []
    node = slide_part
    for kind in ('slideLayout', 'slideMaster', 'theme'):
        node = package.related(node, kind)
        if node is None or node not in package.parts:
            raise ValueError(f'{slide_part}: relationship chain has no real {kind}')
        result.append(node)
    return result


def role_is_valid(package, layout, master):
    masters = package.prs.find('p:sldMasterIdLst', NS)
    master_relations = package.relations(PRESENTATION)
    if masters is None or not any(target(PRESENTATION, master_relations[item.get(tag('r:id'))].get('Target')) == master
                                  for item in masters if item.get(tag('r:id')) in master_relations):
        return False
    document = package.read(master)
    relations = package.relations(master)
    layout_list = document.find('p:sldLayoutIdLst', NS)
    if layout_list is None:
        return False
    return any(target(master, relations[item.get(tag('r:id'))].get('Target')) == layout
               for item in layout_list if item.get(tag('r:id')) in relations)


def shared_hashes(package):
    return {part: sha(content) for part, content in package.parts.items()
            if re.match(r'ppt/(theme|slideMasters|slideLayouts)/', part)}


def verify(plan, output, traced):
    template, finished = Package(Path(plan['template'])), Package(output)
    template_hashes, output_hashes = shared_hashes(template), shared_hashes(finished)
    if any(output_hashes.get(name) != checksum for name, checksum in template_hashes.items()):
        raise ValueError('output has changed shared theme, master or layout bytes')
    if (template.width, template.height) != (finished.width, finished.height):
        raise ValueError('output canvas differs from the target template')
    if len(finished.slides) != plan['slide_count'] or len(finished.slides) != len(plan['slides']):
        raise ValueError('actual slide count does not match the requested slot plan')
    pages = []
    for position, item in enumerate(plan['slides'], 1):
        part = actual(finished, position)
        layout, master, theme = chain(finished, part)
        intended = item['layout'] if 'layout' in item else chain(template, actual(template, item['source_slide']))[0]
        if layout != intended or any(node not in template_hashes for node in (layout, master, theme)):
            raise ValueError(f'slide {position}: actual layout chain differs from the supplied target')
        if not role_is_valid(finished, layout, master):
            raise ValueError(f'slide {position}: its master does not register its layout')
        actual_notes = native_notes(finished, part)
        if not actual_notes.strip() or not actual_notes.startswith(item['notes'].strip()):
            raise ValueError(f'slide {position}: native notes do not start with the planned speaker text')
        doc = finished.read(part)
        for op in item.get('text', []):
            selector = {key: op[key] for key in ('placeholder', 'shape_id') if key in op}
            if 'layout' in item and 'shape_id' in selector:
                inspector = selected_shape(template.read(intended), selector)
                selector = {'placeholder': shape_info(inspector)['placeholder']}
            exact = op['paragraphs'] if isinstance(op['paragraphs'], list) else op['paragraphs'].split('\n')
            if paragraphs(selected_shape(doc, selector)) != exact:
                raise ValueError(f'slide {position}: an editable slot differs from original approved text')
        pages.append({'position': position, 'slide_part': part, 'layout': layout, 'master': master, 'theme': theme,
                      'actual_editable_slots': len(item.get('text', [])), 'native_notes_verified': True,
                      'source_transfer': traced['mapping'][position - 1]})
    return {'template_sha256': sha(Path(plan['template']).read_bytes()), 'output_sha256': sha(output.read_bytes()),
            'starting_pptx_sha256': traced['starting_pptx_sha256'], 'shared_template_parts_verified': len(template_hashes),
            'verified_canvas_emu': [finished.width, finished.height], 'slides': pages}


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
            protected = {Path(plan['template']).resolve()} | {Path(row['source']).resolve() for row in plan['sources'].values()}
            protected.update(Path(figure['source']).resolve() for slide in plan['slides']
                             for figure in slide.get('figures', []))
            original = read_json(args.input).get('starting_deck')
            if original:
                protected.add((args.input.resolve().parent / original).resolve())
            if args.audit.resolve() in protected or (args.command == 'adapt' and args.pptx.resolve() in protected):
                raise ValueError('outputs must not replace a source deck, template, or evidence file')
            if args.command == 'adapt':
                args.pptx.parent.mkdir(parents=True, exist_ok=True)
                with TemporaryDirectory(dir=args.pptx.parent) as folder:
                    step = Path(folder)
                    spec, deck, ledger = step / 'compiled.json', step / 'candidate.pptx', step / 'evidence.json'
                    dump(spec, plan)
                    build(spec, deck, ledger)
                    record = verify(plan, deck, trace) | {'page_evidence': read_json(ledger)}
                    deck.replace(args.pptx)
            else:
                record = verify(plan, args.pptx, trace)
        dump(args.audit, record)
        print(json.dumps({'status': 'ok', 'pages': len(record['slides'])}, ensure_ascii=False))
    except (OSError, BadZipFile, E.XMLSyntaxError, TypeError, ValueError, KeyError) as error:
        parser.exit(2, f'adapter: {error}\n')


if __name__ == '__main__':
    main()
