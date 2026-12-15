#!/usr/bin/env python3
"""Rank real source figures for slide claims using deterministic BM25 + body-mention signals.

This is a candidate retriever, not an automatic figure approver. The Agent must inspect
candidate images and verify the claim/figure relationship before placing an image.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[./%+\-][a-z0-9]+)*|[\u4e00-\u9fff]+", re.I)
FIG_REF_RE = re.compile(r"\b(?:fig(?:ure)?s?\.?|tables?)\s*(\d+[A-Za-z]?)\b", re.I)


def tokenize(text: str) -> List[str]:
    out: List[str] = []
    for token in TOKEN_RE.findall(str(text or "").casefold()):
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            if len(token) == 1:
                out.append(token)
            else:
                out.extend(token[i:i + 2] for i in range(len(token) - 1))
        elif len(token) >= 2:
            out.append(token)
    return out


def slide_query(slide: Dict[str, Any]) -> str:
    parts = [str(slide.get("title", "")), str(slide.get("figure_query", "")), str(slide.get("visual_need", ""))]
    bullets = slide.get("bullets") or slide.get("body") or []
    if isinstance(bullets, str):
        parts.append(bullets)
    elif isinstance(bullets, list):
        for item in bullets:
            if isinstance(item, dict):
                parts.extend([str(item.get("lead", "")), str(item.get("text", ""))])
            else:
                parts.append(str(item))
    for element in slide.get("elements", []) or []:
        if isinstance(element, dict):
            parts.extend([str(element.get("caption", "")), str(element.get("text", element.get("body", "")))])
    return " ".join(x for x in parts if x.strip())


def bm25(query_tokens: List[str], docs: List[List[str]], k1: float = 1.5, b: float = 0.75) -> List[float]:
    if not docs:
        return []
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / max(1, n)
    doc_tf = [Counter(d) for d in docs]
    df = Counter(token for doc in docs for token in set(doc))
    scores = []
    for tf in doc_tf:
        dl = sum(tf.values())
        score = 0.0
        for term in query_tokens:
            freq = tf.get(term, 0)
            if not freq:
                continue
            idf = math.log(1.0 + (n - df[term] + 0.5) / (df[term] + 0.5))
            denom = freq + k1 * (1.0 - b + b * dl / max(1.0, avgdl))
            score += idf * (freq * (k1 + 1.0) / denom)
        scores.append(score)
    return scores


def build_candidates(intake: Dict[str, Any]) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    for pdf in intake.get("pdfs", []) or []:
        anchors = pdf.get("figure_anchors", []) or []
        for figure in pdf.get("extracted_figures", []) or []:
            caption = str(figure.get("nearest_caption") or "")
            matching = [a for a in anchors if a.get("pdf_page") == figure.get("pdf_page") and (not caption or a.get("caption_preview") == caption)]
            if not matching:
                matching = [a for a in anchors if a.get("pdf_page") == figure.get("pdf_page")]
            anchor = matching[0] if matching else {}
            body_mentions = anchor.get("body_mentions", []) or []
            mentions_text = " ".join(str(m.get("snippet", "")) for m in body_mentions)
            candidates.append({
                "source_pdf": pdf.get("filename"),
                "source_pdf_sha256": pdf.get("sha256"),
                "page": figure.get("pdf_page"),
                "figure_file": figure.get("file"),
                "figure_sha256": figure.get("sha256"),
                "pixel_size": figure.get("pixel_size"),
                "bbox_points": figure.get("bbox_points"),
                "caption": caption or str(anchor.get("caption_preview", "")),
                "caption_match_distance": figure.get("caption_match_distance"),
                "body_mentions": body_mentions,
                "_doc_text": " ".join([caption, mentions_text]),
            })
    return candidates


def candidate_source_ids(candidate: Dict[str, Any], plan: Dict[str, Any]) -> List[str]:
    file_name = Path(str(candidate.get("source_pdf", ""))).name.casefold()
    page = candidate.get("page")
    caption = str(candidate.get("caption", "")).casefold()
    scored: List[Tuple[int, str]] = []
    for source in plan.get("sources", []) or []:
        if Path(str(source.get("file", ""))).name.casefold() != file_name:
            continue
        locator = str(source.get("locator", "")).casefold()
        score = 0
        if caption and caption[:48] in locator:
            score += 3
        if page is not None and re.search(rf"(?:pdf\s*)?p\.?\s*{int(page)}\b", locator):
            score += 1
        if score:
            scored.append((score, str(source.get("id", ""))))
    if not scored:
        return []
    best = max(score for score, _ in scored)
    return [sid for score, sid in scored if score == best and sid]


def rank_plan(intake: Dict[str, Any], plan: Dict[str, Any], top_k: int = 5) -> Dict[str, Any]:
    candidates = build_candidates(intake)
    docs = [tokenize(c["_doc_text"]) for c in candidates]
    ranked_slides = []
    for slide in plan.get("slides", []) or []:
        query = slide_query(slide)
        q_tokens = tokenize(query)
        if not q_tokens or not candidates:
            ranked_slides.append({"slide_id": slide.get("id"), "query": query, "candidates": []})
            continue
        scores = bm25(q_tokens, docs)
        explicit_refs = {m.group(1).casefold() for m in FIG_REF_RE.finditer(query)}
        scored = []
        for idx, (candidate, score) in enumerate(zip(candidates, scores)):
            body_tokens = tokenize(" ".join(str(m.get("snippet", "")) for m in candidate.get("body_mentions", [])))
            body_overlap = len(set(q_tokens) & set(body_tokens))
            mention_boost = min(1.5, body_overlap * 0.15)
            cap_match = re.search(r"\b(?:fig(?:ure)?s?\.?|tables?)\s*(\d+[A-Za-z]?)\b", candidate.get("caption", ""), re.I)
            explicit_boost = 4.0 if cap_match and cap_match.group(1).casefold() in explicit_refs else 0.0
            total = float(score) + mention_boost + explicit_boost
            record = {k: v for k, v in candidate.items() if not k.startswith("_")}
            record["source_ids"] = candidate_source_ids(candidate, plan)
            record.update({"bm25_score": round(float(score), 4), "body_mention_boost": round(mention_boost, 3), "explicit_reference_boost": explicit_boost, "rank_score": round(total, 4)})
            scored.append(record)
        scored.sort(key=lambda x: (x["rank_score"], len(x.get("body_mentions", []))), reverse=True)
        ranked_slides.append({"slide_id": slide.get("id"), "query": query, "candidates": scored[:max(1, top_k)]})
    return {
        "algorithm": "BM25(k1=1.5,b=0.75)+body-mention-overlap+explicit-figure-reference-boost",
        "candidate_count": len(candidates),
        "slides": ranked_slides,
        "warnings": [] if candidates else ["No embedded source figures were found; inspect vector figures or crop them from the source PDF before use."],
        "approval_policy": "Candidates are retrieval suggestions only. Verify the actual image, caption, body mention, source page and scientific role before insertion.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rank", choices=["rank"])
    parser.add_argument("--intake", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    if not args.intake.is_file() or not args.plan.is_file():
        parser.error("--intake and --plan must point to existing JSON files")
    if not 1 <= args.top_k <= 20:
        parser.error("--top-k must be between 1 and 20")
    intake = json.loads(args.intake.read_text(encoding="utf-8-sig"))
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    result = rank_plan(intake, plan, args.top_k)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] figure candidates={result['candidate_count']} slides={len(result['slides'])} out={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
