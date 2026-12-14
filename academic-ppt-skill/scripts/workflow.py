#!/usr/bin/env python3
"""Source extraction, PDF figure cropping, input inventory, and advisory/contract checks."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def extract(path):
    path = Path(path)
    if path.suffix.lower() == '.pdf':
        exe = shutil.which('pdftotext')
        if exe:
            p = subprocess.run([exe, '-layout', '-enc', 'UTF-8', str(path), '-'], capture_output=True, timeout=90)
            if p.returncode == 0:
                pages = p.stdout.decode('utf-8', 'replace').split('\f')
                if pages and not pages[-1].strip():
                    pages.pop()
                if any(t.strip() for t in pages):
                    return [dict(page=i + 1, text=text, empty=not text.strip(), backend='pdftotext') for i, text in enumerate(pages)]
        try:
            import pdfplumber
            with pdfplumber.open(str(path)) as pdf:
                pages = [pg.extract_text() or '' for pg in pdf.pages]
            if any(t.strip() for t in pages):
                return [dict(page=i + 1, text=t, empty=not t.strip(), backend='pdfplumber') for i, t in enumerate(pages)]
        except Exception:
            pass
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            pages = [pg.extract_text() or '' for pg in reader.pages]
            return [dict(page=i + 1, text=t, empty=not t.strip(), backend='pypdf') for i, t in enumerate(pages)]
        except Exception as ex:
            if not exe:
                raise RuntimeError(f'No PDF text extractor succeeded: {ex}')
            return []
    if path.suffix.lower() == '.pptx':
        from deck import Package, inspect
        return [
            dict(page=s['index'], text='\n'.join(x['text'] for x in s['shapes']) + '\n' + '\n'.join(s['notes']))
            for s in inspect(Package(path))['slides']
        ]
    return [dict(page=1, text=path.read_text(encoding='utf-8-sig'))]


def check_plan(plan, base):
    """Lightweight advisory plan linter: flags structural errors only for missing base/slides, warnings for craft."""
    errors = []
    warnings = []
    base = Path(base)
    if 'base' not in plan:
        errors.append('missing plan key: base')
    elif not (base / plan['base']).is_file():
        errors.append('base PPTX missing: ' + str(plan['base']))
    slides = plan.get('slides')
    if not isinstance(slides, list) or not slides:
        errors.append('slides must be a non-empty list')
        return dict(status='failed', errors=errors, warnings=warnings, ghost_deck_titles=[])

    if plan.get('total_slides') and plan.get('mode', 'build') != 'edit' and len(slides) != plan['total_slides']:
        warnings.append(f'planned slide count ({len(slides)}) differs from total_slides ({plan["total_slides"]})')

    if 'duration_seconds' in plan:
        secs = [s.get('seconds') for s in slides if isinstance(s.get('seconds'), (int, float))]
        if len(secs) == len(slides) and abs(sum(secs) - plan['duration_seconds']) > 1.0:
            warnings.append(f'speaking times sum to {sum(secs)}s vs duration_seconds={plan["duration_seconds"]}s')

    _topic_labels = {
        'introduction', 'background', 'motivation', 'methods', 'methodology', 'method',
        'results', 'result', 'discussion', 'conclusion', 'conclusions', 'summary',
        'references', 'appendix', '引言', '背景', '研究背景', '研究方法', '方法', '实验结果', '结果', '讨论', '结论', '参考文献',
    }
    ghost_deck_titles = []
    for idx, slide in enumerate(slides, 1):
        sid = slide.get('id', f's{idx}')
        role = str(slide.get('role', '')).lower()
        title_txt = ''
        body_texts = []
        for op in slide.get('ops', []):
            if op.get('op') == 'text' and op.get('placeholder_idx') == 0 and op.get('text'):
                title_txt = str(op['text']).strip()
            elif op.get('op') in ('text', 'textbox', 'shape'):
                if op.get('bullets'):
                    body_texts.extend(str(b) for b in op['bullets'])
                elif op.get('text'):
                    body_texts.append(str(op['text']))
            elif op.get('op') == 'image' and not (base / op.get('path', '')).is_file():
                errors.append(f'{sid}: image path missing: {op.get("path")}')
        eff_title = title_txt or str(slide.get('claim') or '').strip()
        ghost_deck_titles.append(dict(id=sid, role=role, title=eff_title))
        if role not in ('cover', 'navigation', 'closing', 'references', 'appendix', '') and eff_title:
            low = re.sub(r'[:：\s]+$', '', eff_title.lower())
            is_cjk = bool(re.search(r'[\u4e00-\u9fff]', low))
            if low in _topic_labels or (not is_cjk and len(low.split()) <= 2) or (is_cjk and len(low) <= 5):
                warnings.append(f'{sid}: topic_label_title ({eff_title!r}); prefer an action title stating the takeaway')
        joined_body = ' '.join(body_texts)
        est_words = len(re.findall(r'[A-Za-z0-9_.-]+', joined_body)) + len(re.findall(r'[\u4e00-\u9fff]', joined_body))
        if est_words > 85:
            warnings.append(f'{sid}: high_text_density (~{est_words} words/chars); consider moving detail to speaker notes')
    return dict(
        status='failed' if errors else 'passed',
        errors=errors,
        warnings=warnings,
        ghost_deck_titles=ghost_deck_titles,
    )


def required_fields(contract):
    if isinstance(contract, list):
        return [x if isinstance(x, str) else x.get('name') for x in contract]
    if isinstance(contract, dict):
        if isinstance(contract.get('required'), list):
            return contract['required']
        if isinstance(contract.get('fields'), list):
            return required_fields(contract['fields'])
        if isinstance(contract.get('properties'), dict):
            return list(contract['properties'])
        return list(contract)
    return []


def check_result(casepath, resultpath):
    case = json.loads(Path(casepath).read_text(encoding='utf-8'))
    resultpath = Path(resultpath)
    result = json.loads(resultpath.read_text(encoding='utf-8'))
    errors = []
    warnings = []
    contract = case.get('output_contract', [])
    required = required_fields(contract)
    if not required:
        warnings.append('unrecognized or missing contract')
    for k in dict.fromkeys(required + ['case_id', 'status']):
        if k not in result:
            errors.append('missing original output key: ' + str(k))
    if result.get('case_id') != case.get('case_id'):
        errors.append('case_id mismatch')
    if isinstance(contract, dict) and 'properties' in contract:
        try:
            import jsonschema
            jsonschema.validate(result, contract)
        except ImportError:
            warnings.append('jsonschema unavailable')
        except Exception as ex:
            errors.append('original JSON schema: ' + str(ex))

    def visit(v, key=''):
        if isinstance(v, dict):
            for k, x in v.items():
                visit(x, k)
        elif isinstance(v, list):
            for x in v:
                visit(x, key)
        elif isinstance(v, str) and not re.match(r'^https?://', v):
            if re.search(r'\.(pptx|pdf|png|json|csv|txt|xlsx)$', v, re.I) and '\n' not in v and len(v) < 400:
                p = Path(v) if Path(v).is_absolute() else resultpath.parent / v
                if not p.is_file():
                    errors.append('referenced artifact missing: ' + v)

    visit({k: v for k, v in result.items() if k not in ('sources', 'exceptions', 'uncertainty', 'input')})
    if result.get('status') in ('success', 'completed', 'complete'):
        for key in ('editable_source', 'export_artifact'):
            if key in required and not result.get(key):
                errors.append('success without ' + key)
    return dict(errors=errors, warnings=warnings, required_fields=required)


def crop_pdf(pdf_path, page, bbox_str, out_path, dpi=200):
    import tempfile
    from PIL import Image
    pdf_path = Path(pdf_path).resolve()
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    parts = [float(x.strip()) for x in bbox_str.split(',')]
    if len(parts) != 4:
        raise ValueError('bbox must be x0,y0,x1,y1 in normalized [0,1] coordinates')
    x0, y0, x1, y1 = parts
    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
        raise ValueError('bbox coordinates must satisfy 0<=x0<x1<=1 and 0<=y0<y1<=1')
    pdftoppm = shutil.which('pdftoppm')
    if not pdftoppm:
        raise RuntimeError('pdftoppm unavailable for PDF figure cropping')
    with tempfile.TemporaryDirectory() as td:
        prefix = Path(td) / 'pg'
        subprocess.run([pdftoppm, '-png', '-r', str(dpi), '-f', str(page), '-l', str(page), str(pdf_path), str(prefix)], check=True, timeout=60)
        imgs = sorted(Path(td).glob('pg-*.png'))
        if not imgs:
            raise RuntimeError(f'pdftoppm produced no image for page {page}')
        with Image.open(imgs[0]) as im:
            w, h = im.size
            crop_box = (int(round(x0 * w)), int(round(y0 * h)), int(round(x1 * w)), int(round(y1 * h)))
            im.crop(crop_box).save(str(out_path))
    return dict(source=str(pdf_path), page=page, bbox=parts, output=str(out_path), dpi=dpi)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    commands = ap.add_subparsers(dest='cmd', required=True)
    p = commands.add_parser('inventory')
    p.add_argument('--input', required=True)
    p.add_argument('--out', required=True)
    p = commands.add_parser('extract')
    p.add_argument('source')
    p.add_argument('--out', required=True)
    p = commands.add_parser('check-plan')
    p.add_argument('plan')
    p.add_argument('--out', required=True)
    p = commands.add_parser('check-result')
    p.add_argument('--case', required=True)
    p.add_argument('--result', required=True)
    p.add_argument('--out')
    p = commands.add_parser('crop-pdf')
    p.add_argument('source')
    p.add_argument('--page', type=int, required=True)
    p.add_argument('--bbox', required=True, help='x0,y0,x1,y1 normalized 0..1')
    p.add_argument('--out', required=True)
    p.add_argument('--dpi', type=int, default=200)
    args = ap.parse_args()
    if args.cmd == 'inventory':
        root = Path(args.input)
        result = dict(
            files=[dict(path=str(p), bytes=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(root.rglob('*')) if p.is_file()],
            tools={x: shutil.which(x) for x in ('python3', 'libreoffice', 'soffice', 'pdftotext', 'pdftoppm', 'pdfinfo', 'fc-match')},
        )
    elif args.cmd == 'extract':
        result = dict(source=str(Path(args.source).resolve()), pages=extract(args.source))
    elif args.cmd == 'check-plan':
        path = Path(args.plan).resolve()
        result = check_plan(json.loads(path.read_text(encoding='utf-8')), path.parent)
    elif args.cmd == 'crop-pdf':
        result = crop_pdf(args.source, args.page, args.bbox, args.out, args.dpi)
    else:
        result = check_result(args.case, args.result)
    if args.out and args.cmd != 'crop-pdf':
        dump(args.out, result)
    print(json.dumps(result if args.cmd in ('check-plan', 'check-result', 'crop-pdf') else dict(output=args.out), ensure_ascii=False))
    if result.get('errors'):
        sys.exit(2)


if __name__ == '__main__':
    main()
