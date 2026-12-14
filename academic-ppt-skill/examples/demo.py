#!/usr/bin/env python3
"""Runnable SYNTHETIC interface example. Not a formal case or research result."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from deck import Package,NS,E,el,sub,tag,xml,text_shape,notes,write_json,build

def tree(parent):
    t=sub(sub(parent,'p:cSld'),'p:spTree'); nv=sub(t,'p:nvGrpSpPr'); sub(nv,'p:cNvPr',id='1',name='')
    sub(nv,'p:cNvGrpSpPr'); sub(nv,'p:nvPr'); sub(t,'p:grpSpPr'); return t

def placeholder(root,tree_,idx,name,kind,box,size,text):
    shape=text_shape(root,dict(name=name,box=box,font='Noto Sans CJK SC',font_size=size,text=text,color='172B4D'))
    nv=shape.find('p:nvSpPr/p:nvPr',NS); sub(nv,'p:ph',type=kind,idx=idx); tree_.append(shape)

def template(out):
    """Create a tiny original template with real master/layout inheritance."""
    pkg=Package(); types=E.Element(tag('ct:Types'),nsmap={None:NS['ct']})
    sub(types,'ct:Default',Extension='rels',ContentType='application/vnd.openxmlformats-package.relationships+xml')
    sub(types,'ct:Default',Extension='xml',ContentType='application/xml'); pkg.put('[Content_Types].xml',types)
    rel=E.Element(tag('rel:Relationships'),nsmap={None:NS['rel']}); sub(rel,'rel:Relationship',Id='rId1',Type=NS['r']+'/officeDocument',Target='ppt/presentation.xml'); pkg.put('_rels/.rels',rel)
    theme=E.Element(tag('a:theme'),nsmap={'a':NS['a']},name='Synthetic evidence template'); elems=sub(theme,'a:themeElements')
    colors=sub(elems,'a:clrScheme',name='Evidence')
    palette=dict(dk1='172B4D',lt1='FFFFFF',dk2='245C89',lt2='F3F6FA',accent1='245C89',accent2='D07C34',accent3='559E83',accent4='8A6DB1',accent5='5F7F95',accent6='CC546A',hlink='0563C1',folHlink='954F72')
    for k,v in palette.items(): sub(sub(colors,'a:'+k),'a:srgbClr',val=v)
    fonts=sub(elems,'a:fontScheme',name='Noto')
    for k in ('majorFont','minorFont'):
        fs=sub(fonts,'a:'+k); sub(fs,'a:latin',typeface='Noto Sans CJK SC'); sub(fs,'a:ea',typeface='Noto Sans CJK SC'); sub(fs,'a:cs',typeface='Noto Sans CJK SC')
    fmt=sub(elems,'a:fmtScheme',name='Evidence')
    fills=sub(fmt,'a:fillStyleLst')
    for _ in range(3): sub(sub(fills,'a:solidFill'),'a:schemeClr',val='phClr')
    lines=sub(fmt,'a:lnStyleLst')
    for _ in range(3):
        ln=sub(lines,'a:ln',w='12700'); sub(sub(ln,'a:solidFill'),'a:schemeClr',val='phClr'); sub(ln,'a:prstDash',val='solid')
    effects=sub(fmt,'a:effectStyleLst')
    for _ in range(3): sub(sub(effects,'a:effectStyle'),'a:effectLst')
    backs=sub(fmt,'a:bgFillStyleLst')
    for _ in range(3): sub(sub(backs,'a:solidFill'),'a:schemeClr',val='phClr')
    pkg.put('ppt/theme/theme1.xml',theme); pkg.content_type('ppt/theme/theme1.xml','application/vnd.openxmlformats-officedocument.theme+xml')
    master=E.Element(tag('p:sldMaster'),nsmap={k:NS[k] for k in ('p','a','r')}); mt=tree(master)
    mt.append(text_shape(master,dict(name='Template brand',box=[.65,7.16,10,.18],text='EVIDENCE LAB  |  SYNTHETIC INTERFACE EXAMPLE',font='Noto Sans CJK SC',font_size=8,color='64748B')))
    sub(master,'p:clrMap',accent1='accent1',accent2='accent2',accent3='accent3',accent4='accent4',accent5='accent5',accent6='accent6',bg1='lt1',bg2='lt2',folHlink='folHlink',hlink='hlink',tx1='dk1',tx2='dk2')
    layouts=sub(master,'p:sldLayoutIdLst')
    for i in (1,2):
        layout=E.Element(tag('p:sldLayout'),nsmap={k:NS[k] for k in ('p','a','r')},type='title' if i==1 else 'obj',preserve='1'); lt=tree(layout)
        layout.find('p:cSld',NS).set('name','Cover' if i==1 else 'Evidence body')
        placeholder(layout,lt,0,'Title','title',[.65,.55,12,.8],28,'Template title')
        placeholder(layout,lt,1,'Body','body',[.65,1.65,12,4.9],24,'Template body')
        placeholder(layout,lt,11,'Source footer','ftr',[.65,6.83,11.4,.24],10,'Source')
        sub(sub(layout,'p:clrMapOvr'),'a:masterClrMapping')
        name=f'ppt/slideLayouts/slideLayout{i}.xml'; pkg.put(name,layout); pkg.relation(name,'ppt/slideMasters/slideMaster1.xml','slideMaster')
        pkg.content_type(name,'application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml')
        rid=pkg.relation('ppt/slideMasters/slideMaster1.xml',name,'slideLayout'); sub(layouts,'p:sldLayoutId',id=2147483648+i,**{tag('r:id'):rid})
    styles=sub(master,'p:txStyles')
    for k,size in [('titleStyle',2800),('bodyStyle',2400),('otherStyle',1800)]:
        st=sub(styles,'p:'+k); p=sub(st,'a:lvl1pPr'); r=sub(p,'a:defRPr',sz=size); sub(r,'a:latin',typeface='+mn-lt')
    pkg.put('ppt/slideMasters/slideMaster1.xml',master); pkg.content_type('ppt/slideMasters/slideMaster1.xml','application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml'); pkg.relation('ppt/slideMasters/slideMaster1.xml','ppt/theme/theme1.xml','theme')
    pres=E.Element(tag('p:presentation'),nsmap={k:NS[k] for k in ('p','a','r')}); masters=sub(pres,'p:sldMasterIdLst')
    rid=pkg.relation('ppt/presentation.xml','ppt/slideMasters/slideMaster1.xml','slideMaster'); sub(masters,'p:sldMasterId',id='2147483648',**{tag('r:id'):rid})
    sub(pres,'p:sldIdLst'); sub(pres,'p:sldSz',cx='12192000',cy='6858000',type='screen16x9'); sub(pres,'p:notesSz',cx='6858000',cy='9144000')
    pkg.put('ppt/presentation.xml',pres); pkg.content_type('ppt/presentation.xml','application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml')
    pkg.save(out)

def demo(out,do_render=False):
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=True); template(out/'target-template.pptx')
    source=('SYNTHETIC EXAMPLE ONLY. This is not a scientific study or formal challenge input.\n'
            'Question: Does variant B increase the illustrative score in both test groups?\n'
            'Method: Apply identical preprocessing, then compare two illustrative group means.\n'
            'Table 1. Illustrative score (unitless). Group A: baseline 0.71, variant B 0.76. Group B: baseline 0.68, variant B 0.73.\n'
            'Limitations: No raw observations, uncertainty estimates or inferential tests are supplied. These invented values demonstrate software only.\n')
    (out/'source.txt').write_text(source,encoding='utf-8')
    def ev(quote,locator): return [dict(source_id='S1',locator=locator,page=1,quote=quote)]
    def op_title(text): return dict(op='text',placeholder_idx=0,text=text)
    def op_body(text): return dict(op='text',placeholder_idx=1,text=text)
    def footer(text): return dict(op='text',placeholder_idx=11,text=text)
    slides=[
        dict(id='s1',layout=1,role='cover',claim='A synthetic example demonstrates the evidence-to-slide workflow',seconds=20,notes='Introduce the question. All values are illustrative software-test data, not research findings.',evidence=ev('SYNTHETIC EXAMPLE ONLY.','opening notice'),ops=[op_title('A traceable four-slide research talk'),op_body('Synthetic interface example\nQuestion → method → result → limits\nEditable content, linked evidence and native notes'),footer('Source: self-authored synthetic example; no scientific claim')]),
        dict(id='s2',layout=2,role='method',claim='The illustration holds preprocessing constant',seconds=45,notes='Describe the comparison design. The diagram is a conceptual explanation of the synthetic source, not a real experimental protocol.',evidence=ev('Method: Apply identical preprocessing, then compare two illustrative group means.','Method'),ops=[op_title('The illustration holds preprocessing constant'),op_body(''),dict(op='shape',name='Input',box=[.9,2.3,3.2,1.2],text='Identical\npreprocessing',font_size=25,fill='E3ECF7',font='Noto Sans CJK SC',align='ctr'),dict(op='shape',name='Comparison',box=[5.05,2.3,3.2,1.2],text='Two group\ncomparisons',font_size=25,fill='E3ECF7',font='Noto Sans CJK SC',align='ctr'),dict(op='connector',points=[4.25,2.9,4.9,2.9]),dict(op='textbox',name='Method caution',box=[.9,4.5,11.6,1.2],text='Synthetic design only. No raw observations or inferential test.',font_size=24,font='Noto Sans CJK SC'),footer('Source: Synthetic source, Method and Limitations')]),
        dict(id='s3',layout=2,role='result',claim='Variant B is 0.05 higher in both illustrative groups',seconds=65,notes='Point to both matched pairs. The difference is 0.05 score units. Do not infer statistical significance or causal improvement.',calculations=[dict(kind='difference',operands=['0.76','0.71'],result='0.05'),dict(kind='difference',operands=['0.73','0.68'],result='0.05')],evidence=ev('Table 1. Illustrative score (unitless). Group A: baseline 0.71, variant B 0.76. Group B: baseline 0.68, variant B 0.73.','Table 1'),ops=[op_title('Variant B is 0.05 higher in both illustrative groups'),op_body(''),dict(op='chart',name='Illustrative score',box=[.75,1.7,8.2,4.75],categories=['Group A','Group B'],series=[dict(name='Baseline',values=[.71,.68]),dict(name='Variant B',values=[.76,.73])],source_note='Synthetic source, Table 1; score is unitless; not research',number_format='0.00'),dict(op='textbox',name='Difference',box=[9.25,2.35,3.2,2.7],text='+0.05 score units\nin each group\n\nNo uncertainty\nestimate supplied',font_size=22,font='Noto Sans CJK SC'),footer('Source: Synthetic source, Table 1; illustrative unitless score')]),
        dict(id='s4',layout=2,role='limitation',claim='The illustration does not establish statistical reliability',seconds=50,notes='Separate what the supplied numbers support from what they cannot support. End by stating the required next evidence: observations, variability and a justified analysis.',evidence=ev('Limitations: No raw observations, uncertainty estimates or inferential tests are supplied.','Limitations'),ops=[op_title('The illustration does not establish statistical reliability'),op_body(''),dict(op='table',name='Evidence boundary',box=[.75,1.8,11.8,3.5],font_size=21,font='Noto Sans CJK SC',rows=[['Supported by this example','Not established'],['Two displayed group comparisons','Statistical significance'],['A difference of 0.05 score units','Causality or generalization'],['Native editable objects and notes','Formal challenge performance']],source_note='Synthetic source, Table 1 and Limitations'),footer('Source: Synthetic source, Limitations; all values are demonstration data')])]
    plan=dict(case_id='SYNTHETIC-DEMO',mode='create',base='target-template.pptx',total_slides=4,duration_seconds=180,sources=[dict(id='S1',path='source.txt')],slides=slides,change_reason='First demonstration build')
    write_json(out/'slide-plan.json',plan); write_json(out/'case.json',dict(case_id='SYNTHETIC-DEMO',output_contract=['case_id','status','editable_source','export_artifact','content_map','compliance_checks','exceptions']))
    build(out/'slide-plan.json',out/'presentation.pptx')
    result=dict(case_id='SYNTHETIC-DEMO',status='partial',editable_source='presentation.pptx',export_artifact=None,content_map='content-map.json',compliance_checks=['structure-checks.json'],exceptions=['Synthetic interface example, not an official result. Visual review pending.'])
    if do_render:
        from render import render
        rr=render(out/'presentation.pptx',out/'preview')
        result['compliance_checks'].append('preview/render-report.json')
        if rr['status']!='failed': result['export_artifact']='preview/presentation.pdf'
        else: result['exceptions'].append(rr.get('error'))
    write_json(out/'result.json',result); return dict(output=str(out),synthetic=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--out',required=True); p.add_argument('--render',action='store_true'); a=p.parse_args(); print(json.dumps(demo(a.out,a.render)))
