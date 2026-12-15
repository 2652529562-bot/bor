#!/usr/bin/env python3
"""Independent zero-trust release tests for talk-audience v10.

This suite never imports or executes scripts/self_test.py and never reuses its assertions.
Usage: python3 redteam_v10.py /path/to/extracted/skill [artifact_dir]
"""
from __future__ import annotations
import copy, hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
from lxml import etree

SKILL = Path(sys.argv[1]).resolve()
SCRIPTS = SKILL / "scripts"
ART = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else Path("/tmp/talk10_redteam_artifacts")
if ART.exists():
    shutil.rmtree(ART)
ART.mkdir(parents=True)
RESULTS: list[tuple[str,bool,str]] = []

def rec(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail[:220]}" if detail else ""), flush=True)

def run(cmd, *, env=None, timeout=240):
    e = os.environ.copy()
    if env: e.update(env)
    p = subprocess.run([str(x) for x in cmd], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=e, timeout=timeout)
    return p.returncode, p.stdout, p.stderr

def write_json(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return path

def sha(b: bytes) -> str: return hashlib.sha256(b).hexdigest()

def shared_hashes(path: Path) -> dict[str,str]:
    with ZipFile(path) as z:
        return {n:sha(z.read(n)) for n in z.namelist() if n.startswith(("ppt/theme/","ppt/slideMasters/","ppt/slideLayouts/"))}

def ooxml_issues(path: Path) -> tuple[list[str],set[str]]:
    issues=[]
    with ZipFile(path) as z:
        names=set(z.namelist())
        for rn in (n for n in names if n.endswith(".rels")):
            d=PurePosixPath(rn).parent
            parent=PurePosixPath("") if rn=="_rels/.rels" else (PurePosixPath(str(d)[:-5]) if str(d).endswith("_rels") else d)
            try: root=etree.fromstring(z.read(rn))
            except Exception as e: issues.append(f"bad rels {rn}: {e}"); continue
            for rel in root:
                target=rel.get("Target")
                if not target or rel.get("TargetMode")=="External": continue
                if target.startswith("/"): resolved=target.lstrip("/")
                else: resolved=str(parent / target)
                # normalize . and ..
                parts=[]
                for p in PurePosixPath(resolved).parts:
                    if p=="..":
                        if parts: parts.pop()
                    elif p not in (".",""): parts.append(p)
                resolved="/".join(parts)
                if resolved not in names: issues.append(f"{rn} -> missing {resolved}")
        ct=etree.fromstring(z.read("[Content_Types].xml"))
        for ov in ct.findall("{http://schemas.openxmlformats.org/package/2006/content-types}Override"):
            pn=ov.get("PartName","").lstrip("/")
            if pn and pn not in names: issues.append(f"content-type override missing {pn}")
    return issues,names

def make_pdf(path: Path, pages: list[str], size=(10.0,7.5)) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    with PdfPages(path) as pdf:
        for i,text in enumerate(pages,1):
            fig=plt.figure(figsize=size)
            fig.text(0.08,0.90,f"SYNTHETIC TEST DOCUMENT — PAGE {i}",fontsize=16,weight="bold")
            fig.text(0.08,0.78,text,fontsize=12,wrap=True)
            ax=fig.add_axes([0.12,0.15,0.72,0.43])
            ax.bar(["Control","Bi-Layer"],[1.21,2.48],color=["#8899aa","#0072b2"])
            ax.set_ylabel("Flux (kg m-2 h-1)")
            ax.set_title("Figure 1. Synthetic flux comparison")
            fig.text(0.08,0.06,"Figure 1. Bi-Layer flux is 2.48; control is 1.21. Synthetic fixture only.",fontsize=10)
            pdf.savefig(fig); plt.close(fig)

def make_plan(tpl: Path, pdf: Path) -> dict:
    return {
      "schema_version":"1.0.0","mode":"new","input_id":"rt-contract","audience":"interdisciplinary",
      "max_seconds":300,"max_slides":4,"template":str(tpl),
      "sources":[{"id":"S1","file":str(pdf),"locator":"p.1, Fig. 1","evidence_kind":"experimental_data","evidence_excerpt":"Bi-Layer flux is 2.48; control is 1.21."}],
      "slides":[
        {"id":"cover","role":"title","layout":"Title Slide","title":"Bi-Layer Hydrogel Doubles Synthetic Flux","subtitle":"5-minute evidence talk","seconds":30,"evidence":["S1"],
         "notes":{"guide":"Open with the decision: whether the bilayer design merits follow-up.","qa_pairs":[{"question":"Is this measured?","answer":"No; this fixture is explicitly synthetic.","evidence":["S1"]}]}},
        {"id":"result","role":"main_result","layout":"Title Only","title":"Bi-Layer Reaches 2.48 vs 1.21 Control Flux","seconds":150,"evidence":["S1"],
         "elements":[{"kind":"chart","chart_type":"column","zone":"wide_left","categories":["Control","Bi-Layer"],"series":[{"label":"Flux","values":[1.21,2.48]}],"units":"kg m-2 h-1","data_labels":True},
                     {"kind":"kpi","zone":"narrow_right_top","value":"2.05x","title":"Flux ratio","note":"Synthetic fixture"},
                     {"kind":"callout","zone":"narrow_right_bottom","title":"Boundary","body":"Software fixture; not a scientific claim."}],
         "notes":{"guide":"Read the y-axis, compare bars, then state the synthetic-data boundary.","transition":"Close with limitations."}}
      ]}

def main() -> int:
    print(f"SKILL={SKILL}\nART={ART}",flush=True)
    inp=ART/"input"; work=ART/"work"; inp.mkdir(); work.mkdir()
    tpl=inp/"template.pptx"; potx=inp/"template.potx"
    rc,so,se=run([sys.executable,SKILL/"examples/make_demo_template.py",tpl,"--potx",potx])
    if rc: rec("fixture_template",False,se); return finish()
    pdf=inp/"synthetic.pdf"; make_pdf(pdf,["Bi-Layer Hydrogel. Methods: synthetic fixture. Results: flux 2.48 versus 1.21 control. Limitations: no scientific validity is claimed."])
    fig=inp/"figure.png"
    from PIL import Image,ImageDraw
    im=Image.new("RGB",(640,360),"white"); dr=ImageDraw.Draw(im); dr.rectangle((60,70,220,300),fill="#0072b2"); dr.rectangle((340,160,500,300),fill="#d55e00"); dr.text((60,25),"SYNTHETIC FIGURE",fill="black"); im.save(fig)
    (inp/"data.csv").write_text("System,Flux\nControl,1.21\nBi-Layer,2.48\n",encoding="utf-8")
    case=write_json(inp/"case.json",{"case_id":"rt-contract","audience":"interdisciplinary","max_seconds":300,"max_slides":4,
        "output_contract":{"required":["case_id","status","pptx","pdf","evidence_map","notes_md","sources","uncertainty","change_records"]}})

    # Package constraints, independent of runtime tests.
    files=[p for p in SKILL.rglob("*") if p.is_file()]
    forbidden=[str(p.relative_to(SKILL)) for p in files if p.name==".gitignore" or p.suffix==".pyc" or "__pycache__" in p.parts]
    symlinks=[str(p.relative_to(SKILL)) for p in SKILL.rglob("*") if p.is_symlink()]
    rec("0a_package_no_forbidden_entries",not forbidden and not symlinks,f"forbidden={forbidden[:5]} symlinks={symlinks[:3]}")
    rec("0b_package_size_file_limits",len(files)<=50 and all(p.stat().st_size<=500_000 for p in files) and sum(p.stat().st_size for p in files)<=2_000_000,f"files={len(files)} bytes={sum(p.stat().st_size for p in files)}")
    utf_bad=[]
    for p in files:
        try: p.read_text(encoding="utf-8")
        except Exception: utf_bad.append(str(p.relative_to(SKILL)))
    rec("0c_all_resources_utf8_text",not utf_bad,f"non_utf8={utf_bad[:5]}")

    base=make_plan(potx,pdf); base_p=write_json(work/"base_plan.json",base)

    # Anti-mock: modules raise on import, while real renderer remains available.
    stubs=ART/"stubs"; stubs.mkdir()
    for m in ("pptx","fitz","pandas","cv2","numpy"):
        (stubs/f"{m}.py").write_text("raise ImportError('blocked by independent anti-mock test')\n",encoding="utf-8")
    anti_env={"PYTHONPATH":str(stubs)}
    anti_out=ART/"anti_mock"
    rc,so,se=run([sys.executable,SCRIPTS/"run_pipeline.py","--plan",base_p,"--out-dir",anti_out,"--work-dir",work,"--case",inp/"case.json","--dpi","90"],env=anti_env,timeout=360)
    ares=json.loads((anti_out/"result.json").read_text()) if (anti_out/"result.json").exists() else {}
    rec("1a_anti_mock_full_pipeline",rc==0 and (anti_out/"presentation.pptx").is_file() and ares.get("status") in ("completed","completed_with_warnings"),f"rc={rc} status={ares.get('status')} stderr={se[-120:]}")
    top_bad=[]
    for p in SCRIPTS.glob("*.py"):
        for i,line in enumerate(p.read_text(encoding="utf-8").splitlines(),1):
            if re.match(r"^(import|from) (pptx|fitz|pandas|cv2|numpy)\b",line): top_bad.append(f"{p.name}:{i}")
    rec("1b_no_top_level_optional_hard_imports",not top_bad,str(top_bad))

    strip_env={"PATH":str(Path(sys.executable).parent),"PYTHONPATH":str(stubs)}
    strip_out=ART/"renderer_stripped"
    rc1,so1,se1=run([sys.executable,SCRIPTS/"run_pipeline.py","--plan",base_p,"--out-dir",strip_out,"--work-dir",work,"--case",inp/"case.json","--dpi","90"],env=strip_env,timeout=240)
    sres=json.loads((strip_out/"result.json").read_text()) if (strip_out/"result.json").exists() else {}
    rec("1c_renderer_stripped_truthful_partial",rc1==2 and (strip_out/"presentation.pptx").is_file() and sres.get("status")=="partial" and not sres.get("visual_audit_complete"),f"rc={rc1} status={sres.get('status')} pptx={(strip_out/'presentation.pptx').exists()}")
    rec("1d_renderer_stripped_no_traceback","Traceback" not in so1+se1,(so1+se1)[-160:])

    # Intake/scaffold/figure grounding are exercised independently, not via self_test.
    rc_i,so_i,se_i=run([sys.executable,SCRIPTS/"paper_intake.py","inspect","--input-dir",inp,"--work-dir",work],timeout=240)
    rec("2a_intake_real_pdf_table_template",rc_i==0 and (work/"intake_report.json").is_file(),f"rc={rc_i} {se_i[-100:]}")
    scaffold_p=work/"scaffold.json"
    rc_s,so_s,se_s=run([sys.executable,SCRIPTS/"paper_intake.py","scaffold","--work-dir",work,"--out",scaffold_p])
    sp=json.loads(scaffold_p.read_text()) if scaffold_p.is_file() else {}
    mock=[s.get("title") for s in sp.get("slides",[]) if "ACTION TITLE" in str(s.get("title"))]
    rec("2b_scaffold_valid_without_mock_titles",rc_s==0 and bool(sp.get("slides")) and not mock and sp.get("draft") is True,f"rc={rc_s} mock={mock[:2]} draft={sp.get('draft')}")
    candidates=work/"figure_candidates.json"
    rc_g,so_g,se_g=run([sys.executable,SCRIPTS/"figure_grounding.py","rank","--intake",work/"intake_report.json","--plan",base_p,"--out",candidates,"--top-k","5"])
    rec("2c_figure_grounding_candidates",rc_g==0 and candidates.is_file(),f"rc={rc_g} {se_g[-100:]}")

    # Language/schema fuzz with aliases, dense CJK, image and all chart families.
    long_title="基于双层水凝胶界面传输与抗污染协同机制的高通量海水淡化性能及其长期稳定性边界研究" * 4
    dense=["常温条件下维持通量","双层结构降低浸润阻力","实验组数值为 2.48","对照组数值为 1.21","**关键结论：**提高约 2.05 倍","误差与样本量必须核对","长期污染仍未验证","本页数据仅用于合成软件测试"]
    fuzz=copy.deepcopy(base); fuzz.update(input_id="rt-fuzz",max_seconds=600,max_slides=6)
    fuzz["slides"]=[
      {"id":"f0","role":"title","layout":"Title Slide","title":long_title,"subtitle":"中文极限压测 · 合成数据","seconds":30,"evidence":["S1"],"speaker_notes":"先说明测试边界。"},
      {"id":"f1","role":"main_result","layout":"Title Only","title":long_title,"seconds":170,"evidence":["S1"],"speaker_notes":"逐条解释但不照读。",
       "elements":[{"kind":"text","region":"wide_left","items":dense},
                   {"kind":"image","path":str(fig),"zone":"narrow_right_top","caption":"合成图","candidate_id":"fixture-fig-1","selection_reason":"Visual bars and caption match the synthetic comparison on p.1 Fig. 1."},
                   {"kind":"kpi","zone":"narrow_right_bottom","value":"2.48","label":"合成通量","note":"单位略"}]},
      {"id":"f2","role":"result","layout":"Title Only","title":"六种图表编码保持数据符号与百分比语义","seconds":180,"evidence":["S1"],
       "elements":[
         {"kind":"chart","type":"horizontal_bar","zone":"left_top","categories":["A","B"],"series":[{"name":"x","values":[-0.12,0.12]}],"number_format":"0%"},
         {"kind":"chart","chart_type":"stacked_bar","zone":"right_top","categories":["A","B"],"series":[{"label":"x","values":[1,2]},{"label":"y","values":[2,1]}]},
         {"kind":"chart","chart_type":"line","zone":"left_bottom","categories":["A","B"],"series":[{"label":"x","values":[1,2]}]},
         {"kind":"chart","chart_type":"scatter","zone":"right_bottom","series":[{"label":"x","x_values":[1,2],"values":[2,3]}]}]},
      {"id":"f3","role":"result","layout":"Title Only","title":"表格、堆叠柱图与备注问答均可独立复核","seconds":150,"evidence":["S1"],
       "elements":[
         {"kind":"chart","chart_type":"stacked_column","zone":"left","categories":["A","B"],"series":[{"label":"x","values":[1,2]},{"label":"y","values":[2,1]}]},
         {"kind":"table","zone":"right_top","headers":["体系","通量"],"rows":[["对照","1.21"],["双层","2.48"]]},
         {"kind":"callout","zone":"right_bottom","title":"限制","body":"合成数据不能支持科学结论"}],
       "notes":{"guide":"核对表值与图值。","qa_pairs":[{"question":"能否外推？","answer":"不能，数据为合成测试。","evidence":["S1"]}]}}
    ]
    fuzz_p=write_json(work/"fuzz_plan.json",fuzz); fuzz_out=ART/"fuzz"
    rc_f,so_f,se_f=run([sys.executable,SCRIPTS/"run_pipeline.py","--plan",fuzz_p,"--out-dir",fuzz_out,"--work-dir",work,"--dpi","100"],timeout=360)
    rec("2d_fuzz_alias_cjk_all_charts_build",rc_f==0 and (fuzz_out/"presentation.pptx").is_file(),f"rc={rc_f} {se_f[-180:]}")
    if (fuzz_out/"presentation.pptx").is_file():
        issues,names=ooxml_issues(fuzz_out/"presentation.pptx")
        blob="".join(ZipFile(fuzz_out/"presentation.pptx").read(n).decode("utf-8","replace") for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml",n))
        rec("2e_fuzz_ooxml_cjk_bold_no_orphans",not issues and "双层" in blob and re.search(r'\bb="(?:1|true|on)"',blob) is not None and len([n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml",n)])==4,f"issues={issues[:2]} slides={len([n for n in names if re.fullmatch(r'ppt/slides/slide\d+\.xml',n)])}")
        audit=json.loads((fuzz_out/"render_audit.json").read_text()) if (fuzz_out/"render_audit.json").exists() else {}
        rec("2f_fuzz_render_not_fail",audit.get("verdict") in ("PASS","WARN") and len(audit.get("checks",[]))==4,f"verdict={audit.get('verdict')} errors={audit.get('errors',[])[:2]}")

    # Negative paths.
    negative=[
      ("missing_plan",[SCRIPTS/"build_deck.py","build",ART/"absent.json",ART/"x.pptx","--out-map",ART/"x.json"]),
      ("malformed_plan",[SCRIPTS/"build_deck.py","build",write_json(work/"bad.json",{}) if False else work/"malformed.json",ART/"x.pptx","--out-map",ART/"x.json"]),
    ]
    (work/"malformed.json").write_text("{ definitely not json",encoding="utf-8")
    for name,cmd in negative:
        rc,so,se=run([sys.executable,*cmd]); rec(f"3a_{name}_clean",rc!=0 and "Traceback" not in so+se,f"rc={rc}")
    bad_deck=ART/"bad.pptx"; bad_deck.write_bytes(b"not a zip")
    for name,deck in (("missing_deck",ART/"absent.pptx"),("corrupt_deck",bad_deck)):
        p=write_json(work/f"{name}.json",{"mode":"edit","starting_deck":str(deck),"keep_slides":[1],"sources":base["sources"],"slides":[{"id":"x","slide":1}]})
        rc,so,se=run([sys.executable,SCRIPTS/"build_deck.py","build",p,ART/f"{name}.pptx","--out-map",ART/f"{name}.json"])
        rec(f"3b_{name}_clean",rc!=0 and "Traceback" not in so+se,f"rc={rc}")
    gates=[]
    for name,mut in [
      ("unknown_evidence",lambda p:p["slides"][0].update(evidence=["NOPE"])),
      ("unclassified_evidence",lambda p:p["sources"][0].update(evidence_kind="unclassified")),
      ("over_time",lambda p:p.update(max_seconds=10)),
      ("over_slides",lambda p:p.update(max_slides=1)),
      ("unknown_zone",lambda p:p["slides"][1]["elements"][0].update(zone="not_a_zone")),
      ("out_of_bounds",lambda p:(p["slides"][1]["elements"][0].pop("zone",None),p["slides"][1]["elements"][0].update(box_inches=[12,7,4,2]))),
    ]:
        p=copy.deepcopy(base); mut(p); pp=write_json(work/f"gate_{name}.json",p)
        rc,so,se=run([sys.executable,SCRIPTS/"build_deck.py","build",pp,ART/f"gate_{name}.pptx","--out-map",ART/f"gate_{name}.json"])
        rec(f"3c_gate_{name}",rc!=0 and "Traceback" not in so+se,f"rc={rc}")
    missing_img=copy.deepcopy(base); missing_img["slides"][1]["elements"]=[{"id":"missing","kind":"image","file":str(ART/"absent.png"),"zone":"full"}]
    mi=write_json(work/"missing_image.json",missing_img)
    rc,so,se=run([sys.executable,SCRIPTS/"build_deck.py","build",mi,ART/"missing_image.pptx","--out-map",ART/"missing_image.json"])
    rec("3d_missing_image_degrades_not_aborts",rc==0 and (ART/"missing_image.pptx").is_file(),f"rc={rc} {se[-120:]}")
    no_excerpt=copy.deepcopy(base); no_excerpt["sources"][0].pop("evidence_excerpt",None)
    nep=write_json(work/"no_excerpt.json",no_excerpt)
    rc,so,se=run([sys.executable,SCRIPTS/"build_deck.py","build",nep,ART/"no_excerpt.pptx","--out-map",ART/"no_excerpt_map.json"])
    nem=json.loads((ART/"no_excerpt_map.json").read_text()) if (ART/"no_excerpt_map.json").is_file() else {}
    rec("3e_missing_evidence_excerpt_is_visible_warning",rc==0 and any("evidence_excerpt missing" in w for w in nem.get("warnings",[])),f"rc={rc} warnings={nem.get('warnings',[])[:2]}")
    # Overlap must be caught by actual audit, not assumed.
    overlap=copy.deepcopy(base); overlap["slides"][1]["elements"]=[{"kind":"text","zone":"full","text":"VISIBLE OVERLAP A"},{"kind":"text","zone":"full","text":"VISIBLE OVERLAP B"}]
    op=write_json(work/"overlap.json",overlap); oo=ART/"overlap"
    rc,so,se=run([sys.executable,SCRIPTS/"run_pipeline.py","--plan",op,"--out-dir",oo,"--work-dir",work,"--dpi","80"],timeout=300)
    oa=json.loads((oo/"render_audit.json").read_text()) if (oo/"render_audit.json").exists() else {}
    rec("3f_visible_overlap_audit_fail",rc!=0 and oa.get("verdict")=="FAIL",f"rc={rc} verdict={oa.get('verdict')}")

    # Pixel + content + output contract on the normal full pipeline.
    full=ART/"full"
    rc,so,se=run([sys.executable,SCRIPTS/"run_pipeline.py","--plan",base_p,"--out-dir",full,"--work-dir",work,"--case",inp/"case.json","--dpi","110"],timeout=360)
    result=json.loads((full/"result.json").read_text()) if (full/"result.json").exists() else {}
    rec("4a_full_pipeline_contract",rc==0 and result.get("contract_check",{}).get("all_verified") and isinstance(result.get("sources"),list) and "uncertainty" in result,f"rc={rc} missing={result.get('contract_check',{}).get('missing_contract_keys')}")
    pngs=sorted((full/"preview").glob("slide-*.png")); import numpy as np
    inks=[float(np.mean(np.asarray(Image.open(p).convert("L"))<248)) for p in pngs]
    rec("4b_pixel_every_slide_nonblank",len(pngs)==2 and all(x>0.002 for x in inks),f"inks={inks}")
    text=subprocess.run(["pdftotext","-enc","UTF-8",str(full/"preview/presentation.pdf"),"-"],capture_output=True,text=True).stdout if (full/"preview/presentation.pdf").exists() else ""
    rec("4c_pdf_text_and_key_values_survive","2.48" in text and "Bi-Layer" in text,f"chars={len(text)}")
    shared=all(shared_hashes(full/"presentation.pptx").get(k)==v for k,v in shared_hashes(potx).items())
    issues,names=ooxml_issues(full/"presentation.pptx")
    slide_parts=[n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml",n)]
    rec("4d_template_sha_ooxml_no_orphans",shared and not issues and len(slide_parts)==2,f"shared={shared} issues={issues[:2]} slides={slide_parts}")
    em=json.loads((full/"slide_evidence_map.json").read_text()) if (full/"slide_evidence_map.json").is_file() else {}
    notes=(full/"speaker_notes.md").read_text() if (full/"speaker_notes.md").is_file() else ""
    rec("4e_evidence_map_notes_qa_hash",len(em.get("slides",[]))==2 and all(s.get("evidence_locators") for s in em.get("slides",[])) and em.get("pptx_sha256")==sha((full/"presentation.pptx").read_bytes()) and "Is this measured?" in notes,f"slides={len(em.get('slides',[]))}")
    fm=json.loads((fuzz_out/"slide_evidence_map.json").read_text()) if (fuzz_out/"slide_evidence_map.json").is_file() else {}
    excerpt_ok=all(s.get("evidence_excerpt") for s in fm.get("sources",[]) if s.get("id")=="S1")
    image_elements=[e for s in fm.get("slides",[]) for e in s.get("elements",[]) if e.get("kind")=="image" and not e.get("skipped")]
    rec("4f_source_excerpt_and_image_grounding_receipts",excerpt_ok and bool(image_elements) and all(e.get("selection_reason") for e in image_elements),f"excerpt={excerpt_ok} images={len(image_elements)}")
    # Pending visual review cannot be recorded as complete.
    review_script=SCRIPTS/"record_visual_review.py"
    rc_pending,so_pending,se_pending=run([sys.executable,review_script,"--out-dir",full])
    rec("4g_pending_visual_review_rejected",rc_pending!=0 and not json.loads((full/"result.json").read_text()).get("agent_visual_review",{}).get("completed"),f"rc={rc_pending}")
    checklist=full/"preview"/"visual_review.md"
    reviewed_text=checklist.read_text(encoding="utf-8").replace("- [ ]","- [x]")
    reviewed_text=reviewed_text.replace("## Defects found and repairs made\nPENDING","## Defects found and repairs made\nNo visible clipping, overlap, missing glyphs or broken figures; no repair required.",1)
    reviewed_text=reviewed_text.replace("## Remaining limitations or unavailable checks\nPENDING","## Remaining limitations or unavailable checks\nPDF text-color contrast was unavailable without PyMuPDF; this limitation remains.",1)
    checklist.write_text(reviewed_text,encoding="utf-8")
    rc_review,so_review,se_review=run([sys.executable,review_script,"--out-dir",full])
    reviewed_result=json.loads((full/"result.json").read_text())
    receipt_path=full/"preview"/"visual_review.json"
    receipt=json.loads(receipt_path.read_text()) if receipt_path.is_file() else {}
    rec("4h_hash_bound_visual_review_recorded",rc_review==0 and reviewed_result.get("agent_visual_review",{}).get("completed") and len(receipt.get("slides",[]))==2 and not receipt.get("scientific_correctness_certified"),f"rc={rc_review} slides={len(receipt.get('slides',[]))}")
    # Existing PDF with unrelated same-count pages must fail text survival.
    unrelated=ART/"unrelated.pdf"; make_pdf(unrelated,["UNRELATED ALPHA","UNRELATED BETA"],size=(13.333,7.5))
    ur=ART/"unrelated_audit"
    rc,so,se=run([sys.executable,SCRIPTS/"render_and_audit.py",full/"presentation.pptx",ur,"--existing-pdf",unrelated,"--map",full/"slide_evidence_map.json","--out-report",ur/"audit.json","--dpi","80"],timeout=240)
    ua=json.loads((ur/"audit.json").read_text()) if (ur/"audit.json").exists() else {}
    rec("4i_unrelated_pdf_text_survival_fail",ua.get("verdict")=="FAIL",f"verdict={ua.get('verdict')} errors={ua.get('errors',[])[:1]}")

    # Edit mode: reorder, delete, preserve untouched XML and notes, remove orphan parts.
    original=ART/"original.pptx"; orig_map=ART/"original_map.json"
    three=copy.deepcopy(base); three["max_seconds"]=450; three["max_slides"]=5
    three["slides"]=[base["slides"][0],base["slides"][1],{"id":"limits","role":"limitations","layout":"Title Only","title":"Long-Term Fouling Remains Unvalidated","seconds":100,"evidence":["S1"],"notes":{"guide":"Preserve this original limitation note."}}]
    tp=write_json(work/"three.json",three)
    rc,so,se=run([sys.executable,SCRIPTS/"build_deck.py","build",tp,original,"--out-map",orig_map])
    orig_sha=sha(original.read_bytes()) if original.exists() else ""
    orig_hashes={}
    if original.exists():
        with ZipFile(original) as z: orig_hashes={n:sha(z.read(n)) for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml",n)}
    edit={"mode":"edit","input_id":"rt-edit","starting_deck":str(original),"keep_slides":[3,1],"audience":"committee_defense","max_seconds":180,"max_slides":2,"sources":base["sources"],
      "slides":[{"id":"keep3","slide":3,"seconds":80,"evidence":["S1"]},{"id":"edit1","slide":1,"replace_title":True,"title":"Synthetic Flux Doubles; Evidence Boundary Stays Explicit","seconds":100,"evidence":["S1"],"edits":[{"find":"5-minute evidence talk","replace":"Edited subtitle survives split runs"}]}]}
    ep=write_json(work/"edit.json",edit); edited=ART/"edited.pptx"; edited_map=ART/"edited_map.json"
    rc,so,se=run([sys.executable,SCRIPTS/"build_deck.py","build",ep,edited,"--out-map",edited_map,"--out-notes",ART/"edited_notes.md"])
    emap=json.loads(edited_map.read_text()) if edited_map.exists() else {}
    rec("5a_edit_mode_build_preserves_input",rc==0 and edited.is_file() and sha(original.read_bytes())==orig_sha,f"rc={rc} {se[-100:]}")
    if edited.exists():
        issues,names=ooxml_issues(edited); slides=[n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml",n)]
        blob="".join(ZipFile(edited).read(n).decode("utf-8","replace") for n in slides)
        notesblob="".join(ZipFile(edited).read(n).decode("utf-8","replace") for n in names if n.startswith("ppt/notesSlides/notesSlide") and n.endswith(".xml"))
        rec("5b_edit_delete_reorder_no_orphans",not issues and len(slides)==2 and emap.get("removed_original_slides")==[2] and "Evidence Boundary Stays Explicit" in blob,f"slides={slides} removed={emap.get('removed_original_slides')} issues={issues[:2]}")
        rec("5c_untouched_slide_and_original_notes",3 in emap.get("untouched_original_slides_verified",[]) and "Preserve this original limitation note" in notesblob,f"verified={emap.get('untouched_original_slides_verified')}")
        rc2,so2,se2=run(["soffice","--headless","--convert-to","pdf","--outdir",ART,edited],timeout=180)
        rec("5d_edited_pptx_libreoffice_opens",rc2==0 and (ART/"edited.pdf").is_file(),f"rc={rc2}")
    return finish()

def finish() -> int:
    fails=[x for x in RESULTS if not x[1]]
    summary={"total":len(RESULTS),"passed":len(RESULTS)-len(fails),"failed":len(fails),"results":[{"test":n,"pass":ok,"detail":d} for n,ok,d in RESULTS]}
    ART.mkdir(parents=True,exist_ok=True); (ART/"independent_results.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"\n==== SUMMARY {summary['passed']}/{summary['total']} PASS; {len(fails)} FAIL ====")
    for n,_,d in fails: print(f"FAIL {n}: {d[:200]}")
    return 1 if fails else 0
if __name__=="__main__": raise SystemExit(main())
