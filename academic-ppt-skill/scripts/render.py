#!/usr/bin/env python3
"""Render the actual PPTX using LibreOffice; retain honest failure records."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from deck import Package, inspect, write_json, xp

def run(cmd,timeout=120):
    p=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
    return dict(command=cmd,returncode=p.returncode,stdout=p.stdout[-6000:],stderr=p.stderr[-3000:])


def audit_png_pixels(previews):
    try:
        import cv2
        import numpy as np
    except Exception:
        return [], []
    qa=[]; warns=[]
    for p in previews:
        img=cv2.imread(str(p),cv2.IMREAD_COLOR)
        if img is None: continue
        gray=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)
        non_white=(gray<248)
        ink_ratio=float(np.mean(non_white))
        h,w=gray.shape
        border=np.zeros_like(non_white,dtype=bool)
        b=max(1,min(2,min(h,w)//50))
        border[:b,:]=True; border[-b:,:]=True; border[:,:b]=True; border[:,-b:]=True
        edge_ink=float(np.mean(non_white[border])) if np.any(border) else 0.0
        blank=ink_ratio<0.004
        clipped=edge_ink>0.025
        qa.append(dict(file=str(p),ink_ratio=round(ink_ratio,5),edge_ink_ratio=round(edge_ink,5),blank_slide=blank,edge_clipped=clipped))
        if blank: warns.append(f'possible blank slide: {Path(p).name} (ink_ratio={ink_ratio:.4f})')
        if clipped: warns.append(f'possible edge clipping: {Path(p).name} (edge_ink={edge_ink:.4f})')
    return qa, warns

def render(source,out,dpi=110,timeout=120):
    source=Path(source).resolve(); out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=True)
    started=time.monotonic(); report=dict(source=str(source),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),status='failed',steps=[],warnings=[],previews=[],visual_inspection='not_performed_by_script')
    try:
        office=shutil.which('libreoffice') or shutil.which('soffice')
        if not office: raise RuntimeError('actual Office renderer unavailable; no mock preview produced')
        for tool in ('pdftoppm','pdftotext','pdfinfo'):
            if not shutil.which(tool): raise RuntimeError('required renderer helper unavailable: '+tool)
        report['office_version']=run([office,'--version'],15)['stdout'].strip()
        with tempfile.TemporaryDirectory(prefix='evidence-slides-') as temp:
            temp=Path(temp); export=temp/'export'; export.mkdir(); profile=temp/'profile'
            command=[office,'-env:UserInstallation='+profile.as_uri(),'--headless','--convert-to','pdf:impress_pdf_Export','--outdir',str(export),str(source)]
            step=run(command,timeout); report['steps'].append(step); fresh=export/(source.stem+'.pdf')
            if step['returncode'] or not fresh.is_file() or fresh.stat().st_size<100: raise RuntimeError('LibreOffice did not create a fresh PDF; see renderer log')
            pdf=out/(source.stem+'.pdf'); shutil.copyfile(fresh,pdf)
        pkg=Package(source); inv=inspect(pkg)
        info=run(['pdfinfo',str(pdf)],20); report['steps'].append(info)
        page_match=re.search(r'^Pages:\s+(\d+)',info['stdout'],re.M)
        if not page_match: raise RuntimeError('cannot establish real PDF page count')
        report['pdf_page_count']=int(page_match.group(1)); report['pptx_slide_count']=len(inv['slides'])
        if report['pdf_page_count']!=len(inv['slides']): raise RuntimeError('PDF/PPTX page count mismatch')
        prefix=out/'slide'; p=run(['pdftoppm','-png','-r',str(dpi),str(pdf),str(prefix)],timeout); report['steps'].append(p)
        previews=sorted(out.glob('slide-*.png'))
        if p['returncode'] or len(previews)!=report['pdf_page_count']: raise RuntimeError('not every actual PDF page produced a PNG; use a fresh preview directory')
        text=run(['pdftotext','-layout','-enc','UTF-8',str(pdf),'-'],30); report['steps'].append(dict(command=text['command'],returncode=text['returncode'],stderr=text['stderr']))
        (out/'exported-text.txt').write_text(text['stdout'],encoding='utf-8')
        # Use the full stdout for comparison; large deck extraction is repeated without log truncation.
        full=subprocess.run(['pdftotext','-layout','-enc','UTF-8',str(pdf),'-'],capture_output=True,check=True,timeout=30).stdout.decode('utf-8','replace')
        (out/'exported-text.txt').write_text(full,encoding='utf-8'); pages=full.split('\f')
        missing=[]
        for i,s in enumerate(inv['slides']):
            actual=re.sub(r'\s+','',pages[i]) if i<len(pages) else ''
            for obj in s['shapes']:
                # A text probe is diagnostic, not an exact font/layout oracle.
                expected=[re.sub(r'\s+','',line) for line in obj['text'].split('\n') if line.strip()]
                absent=[line for line in expected if line not in actual]
                if absent: missing.append(dict(slide=i+1,shape_id=obj['id'],expected=absent[:8]))
        report['text_probes_missing']=missing
        if missing: report['warnings'].append('some native text was not found verbatim on its PDF page; inspect for clipping, substitution or extraction order')
        fonts=set()
        for n in pkg.parts:
            if n.endswith('.xml'):
                try: fonts.update(xp(pkg.root(n),'.//a:latin/@typeface | .//a:ea/@typeface'))
                except Exception: pass
        matches=[]
        if shutil.which('fc-match'):
            for font in sorted(f for f in fonts if f and not f.startswith('+')):
                actual=run(['fc-match','--format','%{family}',font],10)['stdout'].strip()
                substituted=font.lower() not in [x.strip().lower() for x in actual.split(',')]
                matches.append(dict(requested=font,resolved=actual,possible_substitution=substituted))
            if any(f['possible_substitution'] for f in matches): report['warnings'].append('font substitutions detected; compare required fonts and inspect real export')
        else: report['warnings'].append('font discovery unavailable')
        pixel_qa, pixel_warns = audit_png_pixels(previews)
        report['warnings'].extend(pixel_warns)
        report.update(status='rendered_requires_visual_review',pdf=str(pdf),pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),previews=[str(p) for p in previews],fonts=matches,pixel_qa=pixel_qa)
    except Exception as ex: report['error']=str(ex)
    report['elapsed_seconds']=round(time.monotonic()-started,3); write_json(out/'render-report.json',report); return report

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('source'); ap.add_argument('--out-dir',required=True); ap.add_argument('--dpi',type=int,default=110); ap.add_argument('--timeout',type=int,default=120); args=ap.parse_args()
    result=render(args.source,args.out_dir,args.dpi,args.timeout)
    print(json.dumps({k:result[k] for k in ('status','error','pdf','warnings') if k in result},ensure_ascii=False))
    if result['status']=='failed': sys.exit(2)

if __name__=='__main__': main()
