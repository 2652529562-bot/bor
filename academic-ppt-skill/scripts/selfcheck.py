#!/usr/bin/env python3
"""End-to-end synthetic & boundary behavior checks for academic-ppt-skill-v4."""
import argparse
import copy
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path
from deck import Package, inspect, audit, build, write_json, xp, sha, replace_text, parse
from workflow import check_plan, check_result


def checks(out):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    results = []

    def test(name, ok, detail=None):
        results.append(dict(test=name, passed=bool(ok), detail=detail))

    # 1. Run demo + render
    spec = importlib.util.spec_from_file_location('demo', Path(__file__).resolve().parents[1] / 'examples/demo.py')
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    demo.demo(out / 'create', True)
    root = out / 'create'
    plan = json.loads((root / 'slide-plan.json').read_text())
    pkg = Package(root / 'presentation.pptx')
    inv = inspect(pkg)

    test('create_exact_total_count', len(inv['slides']) == 4)
    test('native_notes_on_every_slide', all(s['notes'] and s['notes'][0].strip() for s in inv['slides']))
    test('native_chart_cache_matches_embedded_workbook', audit(pkg)['charts'][0].get('cache_workbook_mismatches') == [])
    native_tables = [xp(pkg.root(s), './/a:tbl') for s in pkg.slides()]
    test('native_editable_table', sum(map(len, native_tables)) == 1)
    original = inspect(Package(root / 'target-template.pptx'))
    test('original_master_layout_theme_bytes_preserved', original['template_parts'] == inv['template_parts'])

    rr = json.loads((root / 'preview/render-report.json').read_text())
    test('actual_pdf_and_all_png_pages', rr['status'] != 'failed' and rr.get('pdf_page_count') == 4 and len(rr.get('previews', [])) == 4)
    test('all_native_visible_text_found_in_pdf', rr.get('text_probes_missing') == [], rr.get('text_probes_missing'))

    # 2. Deterministic repeat build
    build(root / 'slide-plan.json', out / 'repeat/presentation.pptx')
    test('deterministic_pptx_repeat', sha((root / 'presentation.pptx').read_bytes()) == sha((out / 'repeat/presentation.pptx').read_bytes()))

    # 3. Non-blocking build without evidence ledger / quotes / source_note / duration_seconds
    minimal_plan = dict(
        case_id='MINIMAL-V4',
        mode='build',
        base=str(root / 'target-template.pptx'),
        total_slides=2,
        slides=[
            dict(
                id='s1',
                layout=1,
                notes='Opening speaker notes.',
                ops=[
                    dict(op='text', placeholder_idx=0, text='**Fast Build:** Zero-Ledger Academic Talk'),
                    dict(op='text', placeholder_idx=1, text='Clean **build** mode without blocking quote checks'),
                ],
            ),
            dict(
                id='s2',
                layout=2,
                notes='Results slide with bar chart and bold bullets.',
                ops=[
                    dict(op='text', placeholder_idx=0, text='Variant B outperforms baseline by +5.0%'),
                    dict(op='text', placeholder_idx=1, text=''),
                    dict(
                        op='chart',
                        name='Bar Comparison',
                        chart_type='bar',
                        show_values=True,
                        box=[0.7, 1.8, 7.2, 4.5],
                        categories=['Cohort A', 'Cohort B'],
                        series=[dict(name='Baseline', values=[0.71, 0.68]), dict(name='Variant B', values=[0.76, 0.73])],
                    ),
                    dict(
                        op='textbox',
                        name='Key Takeaways',
                        box=[8.2, 1.9, 4.4, 4.2],
                        fill='F8FAFC',
                        line='CBD5E1',
                        font_size=18,
                        bullets=[
                            '**Cohort A:** +0.05 gain over baseline',
                            '**Cohort B:** +0.05 gain with consistent trend',
                            '**中文兼容:** 支持中英文混排与自动缩放',
                        ],
                    ),
                ],
            ),
        ],
    )
    write_json(out / 'minimal-plan.json', minimal_plan)
    write_json(out / 'minimal-case.json', dict(case_id='MINIMAL-V4', output_contract=['case_id', 'status', 'editable_source', 'export_artifact']))
    rp = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parent / 'run_pipeline.py'),
            '--plan', str(out / 'minimal-plan.json'),
            '--out-dir', str(out / 'minimal_out'),
            '--case', str(out / 'minimal-case.json'),
            '--dpi', '110',
        ],
        capture_output=True,
        text=True,
    )
    min_res = json.loads((out / 'minimal_out/result.json').read_text()) if (out / 'minimal_out/result.json').is_file() else {}
    min_pkg = Package(out / 'minimal_out/presentation.pptx') if (out / 'minimal_out/presentation.pptx').is_file() else None
    bold_runs = xp(min_pkg.root(min_pkg.slides()[1]), './/a:rPr[@b="1"]') if min_pkg else []
    test('nonblocking_run_pipeline_success', rp.returncode == 0 and min_res.get('status') == 'success')
    test('markdown_bold_parsed_to_ooxml_runs', len(bold_runs) >= 3, f'bold_runs={len(bold_runs)}')
    test('contract_check_passes_minimal', not check_result(out / 'minimal-case.json', out / 'minimal_out/result.json')['errors'])

    # 4. Scoped local edit preserves untouched slides & shared parts
    edit = dict(
        case_id='SYNTHETIC-EDIT',
        mode='edit',
        base=str(root / 'presentation.pptx'),
        total_slides=4,
        slides=[dict(id='s3', slide=3, ops=[dict(op='replace', placeholder_idx=0, before='illustrative', after='synthetic', expected=1, strict=True)])],
    )
    write_json(out / 'edit-plan.json', edit)
    build(out / 'edit-plan.json', out / 'edit/presentation.pptx')
    edited = Package(out / 'edit/presentation.pptx')
    changed = [n for n in pkg.parts if pkg.parts[n] != edited.parts.get(n)]
    test('local_edit_only_one_slide_part_changed', changed == [pkg.slides()[2]], changed)
    test('local_edit_preserves_all_other_parts', all(pkg.parts[n] == edited.parts[n] for n in pkg.parts if n != pkg.slides()[2]))

    # 5. Cross-run replacement retains surrounding styles
    rrshape = parse(b'<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr b="1"/><a:t>alpha 0.</a:t></a:r><a:r><a:rPr i="1"/><a:t>71 units</a:t></a:r></a:p></p:txBody></p:sp>')
    count = replace_text(rrshape, '0.71', '0.710')
    test('cross_run_replacement_retains_surrounding_styles', count == 1 and ''.join(xp(rrshape, './/a:t/text()')) == 'alpha 0.710 units' and xp(rrshape, './/a:rPr/@b') == ['1'] and xp(rrshape, './/a:rPr/@i') == ['1'])

    # 6. Advisory check_plan never blocks on missing evidence/quotes
    adv = check_plan(minimal_plan, out)
    test('advisory_check_plan_zero_errors', adv['errors'] == [], adv['errors'])

    # 7. Chart cache drift detection still works in audit
    corrupt = Package(root / 'presentation.pptx')
    chart_part = corrupt.related(corrupt.slides()[2], 'chart')[0]
    cr = corrupt.root(chart_part)
    xp(cr, './/c:numCache/c:pt/c:v')[0].text = '0.99'
    corrupt.put(chart_part, cr)
    test('detect_chart_cache_workbook_drift', bool(audit(corrupt)['errors']))

    report = dict(
        label='SYNTHETIC + BOUNDARY SELF-CHECK FOR ACADEMIC-PPT-SKILL-V4',
        passed=sum(t['passed'] for t in results),
        total=len(results),
        elapsed_seconds=round(time.monotonic() - started, 3),
        checks=results,
    )
    write_json(out / 'selfcheck-report.json', report)
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', required=True)
    args = p.parse_args()
    result = checks(args.out)
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result['passed'] == result['total'] else 2)
