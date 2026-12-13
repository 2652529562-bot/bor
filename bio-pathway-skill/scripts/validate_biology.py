#!/usr/bin/env python3
"""Advisory biological-semantic audit for pathway diagrams (never a delivery gate)."""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path

# Relations whose semantics require a directed causal/process arc.
DIRECTED = {
    "activation", "phosphorylation", "ubiquitination", "acetylation",
    "methylation", "sumoylation", "catalysis", "catalytic_activity",
    "recruitment", "transcription", "translation", "expression",
    "repression", "translocation", "transport", "import", "export",
    "secretion", "endocytosis", "exocytosis", "degradation", "cleavage",
    "maturation", "conversion", "production", "consumption",
    "positive_regulation", "negative_regulation", "causal",
    "upstream_downstream", "temporal", "dependency"
}
INHIBITORY = {"inhibition", "negative_regulation"}
NEUTRAL = {"binding", "association", "co_localization", "parallel", "containment"}
PROCESS = {"phosphorylation", "ubiquitination", "acetylation", "methylation",
           "sumoylation", "catalysis", "catalytic_activity", "degradation",
           "cleavage", "maturation", "conversion", "production", "consumption"}

def audit(data: dict) -> dict:
    findings=[]
    def add(level, code, msg, refs=None):
        findings.append({"level":level,"code":code,"message":msg,"refs":refs or []})
    result=data.get("result") if isinstance(data.get("result"),dict) else {}
    entities=result.get("entities") if isinstance(result.get("entities"),list) else []
    edges=result.get("relationships") if isinstance(result.get("relationships"),list) else []
    sources=data.get("sources") if isinstance(data.get("sources"),list) else []
    evidence=data.get("evidence") if isinstance(data.get("evidence"),list) else []
    source_ids={str(x.get("source_id")) for x in sources if isinstance(x,dict) and x.get("source_id")}
    evidence_map={str(x.get("evidence_id")):x for x in evidence if isinstance(x,dict) and x.get("evidence_id")}
    ids={str(x.get("entity_id")) for x in entities if isinstance(x,dict) and x.get("entity_id")}
    if not evidence:
        add("review","NO_EVIDENCE_RECORDS","未提供独立 evidence 记录；仅有 source_ref 不能证明具体机制关系。")
    for item in entities+edges:
        if not isinstance(item,dict): continue
        key=item.get("entity_id") or item.get("rel_id") or "?"
        refs=item.get("evidence_refs",[])
        if isinstance(refs,str): refs=[refs]
        if refs:
            missing=[str(x) for x in refs if str(x) not in evidence_map]
            if missing: add("warning","UNKNOWN_EVIDENCE_REF",f"{key}: evidence_refs 未解析 {missing}",[key])
        elif item.get("source_ref"):
            add("review","SOURCE_ONLY_ANCHOR",f"{key}: 有 source_ref，但未绑定到具体 evidence_id；需人工确认该来源确实支持此项。",[key])
        else:
            add("warning","NO_TRACEABLE_EVIDENCE",f"{key}: 缺少 source_ref/evidence_refs。",[key])
        if item.get("origin")=="inferred":
            u=(data.get("uncertainty") or {}).get("inferred",[])
            if key not in u:
                add("warning","INFERENCE_NOT_REGISTERED",f"{key}: origin=inferred 但未登记 uncertainty.inferred。",[key])
    for e in entities:
        if not isinstance(e,dict): continue
        eid=str(e.get("entity_id") or "?")
        typ=str(e.get("type") or "").lower()
        badge=str(e.get("badge") or e.get("ptm") or "").lower()
        if typ in {"gene","promoter","mrna","mirna","lncrna","rna"} and badge in {"p","ub","ac","me","sumo"}:
            add("warning","PTM_ON_NUCLEIC_ACID",f"{eid}: 核酸/基因节点带蛋白 PTM 徽标 {badge}，请确认修饰对象是否应为蛋白。",[eid])
        if typ in {"gene","promoter"} and not e.get("species"):
            add("review","GENE_SPECIES_UNSPECIFIED",f"{eid}: 基因节点未注明物种；基因符号大小写/同名异物需按物种核对。",[eid])
        if e.get("compartment") and e.get("group") and str(e["compartment"])!=str(e["group"]):
            add("review","COMPARTMENT_GROUP_MISMATCH",f"{eid}: compartment 与 group 不一致。",[eid])
    seen={}
    for r in edges:
        if not isinstance(r,dict): continue
        rid=str(r.get("rel_id") or "?")
        typ=str(r.get("rel_type") or "").lower()
        direction=str(r.get("direction") or "")
        u,v=str(r.get("from") or ""),str(r.get("to") or "")
        if typ in INHIBITORY and direction!="A-|B":
            add("warning","INHIBITION_GLYPH_MISMATCH",f"{rid}: {typ} 应使用 A-|B，实际为 {direction or '未设置'}。",[rid])
        elif typ in DIRECTED and typ not in INHIBITORY and direction not in {"A->B","A<->B"}:
            add("warning","DIRECTED_RELATION_WITHOUT_ARROW",f"{rid}: {typ} 需要明确方向，实际为 {direction or '未设置'}。",[rid])
        elif typ in NEUTRAL and direction not in {"A--B","A<->B"}:
            add("review","NEUTRAL_RELATION_DIRECTION",f"{rid}: {typ} 不应被误画成单向调控；请核对方向 {direction!r}。",[rid])
        process_detail = bool(r.get("requires_process_node") or r.get("stoichiometry") or r.get("participants"))
        if typ in PROCESS and process_detail and not any(
            isinstance(x,dict) and x.get("entity_id")==u
            and str(x.get("type","")).lower() in {"process","step","reaction"}
            for x in entities
        ):
            add("review","PROCESS_NODE_REPRESENTATION",f"{rid}: 来源/结构包含反应参与者或化学计量细节，但未使用显式 process/reaction 节点。",[rid])
        if u==v:
            add("warning","SELF_LOOP",f"{rid}: 自环关系需要确认是否为真实自调控。",[rid])
        k=(u,v,typ)
        if k in seen:
            add("review","DUPLICATE_RELATION",f"{rid} 与 {seen[k]} 是相同端点和类型的重复关系，确认是否为不同条件/证据。",[rid,seen[k]])
        else: seen[k]=rid
        if r.get("context") is None and (r.get("condition") is None):
            add("review","CONTEXT_NOT_EXPLICIT",f"{rid}: 未记录细胞/组织、物种、刺激或实验条件；若来源有条件限定，应补入 context。",[rid])
    # Cycles are not errors: feedback is biologically meaningful and must be retained.
    # Connectivity includes neutral binding/containment edges; cycle detection does not.
    try:
        import networkx as nx
        g=nx.DiGraph()
        cg=nx.Graph()
        g.add_nodes_from(ids); cg.add_nodes_from(ids)
        for r in edges:
            if not isinstance(r,dict): continue
            u,v=str(r.get("from") or ""),str(r.get("to") or "")
            if u not in ids or v not in ids or u==v: continue
            cg.add_edge(u,v)
            typ=str(r.get("rel_type") or "").lower()
            direction=str(r.get("direction") or "")
            if typ in (DIRECTED | INHIBITORY) and direction in {"A->B","A-|B","A<->B"}:
                g.add_edge(u,v)
                if direction=="A<->B": g.add_edge(v,u)
        scc=[sorted(c) for c in nx.strongly_connected_components(g) if len(c)>1]
        if scc: add("info","FEEDBACK_CYCLES_PRESERVED",f"检测到 {len(scc)} 个有向强连通分量；反馈环是生物学常见结构，不应为布局方便而删除。",[])
        isolates=list(nx.isolates(cg))
        if isolates: add("review","ISOLATED_ENTITIES",f"存在未连接实体 {isolates}；核对其是否应保留为独立标注或遗漏关系。",isolates)
        components=list(nx.connected_components(cg))
        if len(components)>1: add("info","MULTIPLE_COMPONENTS",f"图包含 {len(components)} 个弱连通分量；确认是否为并行模块/独立机制。",[])
    except Exception as exc:
        add("info","GRAPH_DIAGNOSTICS_SKIPPED",f"NetworkX 图诊断未执行：{type(exc).__name__}")
    counts={k:sum(1 for f in findings if f["level"]==k) for k in ("warning","review","info")}
    return {"audit_type":"advisory_biological_semantics","counts":counts,"findings":findings,
            "note":"该报告是复核提示，不是科学真伪裁决，不计算分数，也不阻断交付。"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("result")
    ap.add_argument("-o","--output")
    args=ap.parse_args()
    try: data=json.loads(Path(args.result).read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[AUDIT-UNAVAILABLE] {type(exc).__name__}: {exc}")
        return 0
    report=audit(data)
    if args.output:
        p=Path(args.output); p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"[ADVISORY] warnings={report['counts']['warning']} review={report['counts']['review']} info={report['counts']['info']}")
    for f in report["findings"]:
        print(f"[{f['level'].upper()}][{f['code']}] {f['message']}")
    print(report["note"])
    return 0

if __name__=="__main__": raise SystemExit(main())
