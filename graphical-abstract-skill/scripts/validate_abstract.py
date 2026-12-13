#!/usr/bin/env python3
"""图形摘要 result.json 校验器（advisory：告警不阻断，仅供回填/修复参考）。

用法:
  python scripts/validate_abstract.py /app/output/result.json [--check-files]

退出码: 0=通过(可带警告) / 1=有 FAIL(结构/溯源/图例硬伤) / 2=文件错误
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_OKABE = {"#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2", "#D55E00", "#CC79A7"}
_VALID_ROLES = {"question", "method", "result", "conclusion"}
_VALID_REL = {"activation", "inhibition", "binding", "containment", "causal", "parallel",
              "phosphorylation", "ubiquitination", "recruitment", "catalysis", "transcription",
              "translocation", "degradation", "recruitment"}
_PLACEHOLDER = re.compile(r"□|\ufffd|\?{2,}|\{[a-z_]+\}|TODO|待定|占位", re.I)


def _clean(s) -> str:
    return _CTRL_RE.sub("", str(s)) if s is not None else ""


class Reporter:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warns: list[str] = []

    def err(self, m: str) -> None:
        self.errors.append(m)

    def warn(self, m: str) -> None:
        self.warns.append(m)


def _is_dict(x) -> bool:
    return isinstance(x, dict)


def _is_list(x) -> bool:
    return isinstance(x, list)


def validate(data, check_files: bool = False) -> Reporter:
    r = Reporter()
    if not _is_dict(data):
        r.err("result.json 顶层不是对象")
        return r

    case_id = data.get("case_id")
    if not case_id:
        r.warn("缺少 case_id")
    status = data.get("status")
    if status not in ("success", "partial", "failed", None):
        r.warn(f"status 非法: {status}")

    result = data.get("result")
    if not _is_dict(result):
        r.err("result 不是对象")
        return r
    abstract = result.get("abstract")
    if not _is_dict(abstract):
        r.err("result.abstract 缺失或不是对象")
        return r

    # 1) 标题
    if not _clean(abstract.get("title")):
        r.warn("abstract.title 缺失")

    # 2) 面板
    panels = abstract.get("panels")
    if not _is_list(panels) or not panels:
        r.err("abstract.panels 缺失或为空")
        return r
    roles = set()
    for i, p in enumerate(panels):
        if not _is_dict(p):
            r.err(f"panels[{i}] 不是对象")
            continue
        role = p.get("role")
        if role not in _VALID_ROLES:
            r.err(f"panels[{i}] role 非法: {role!r}")
            continue
        roles.add(role)
        if not _clean(p.get("header")):
            r.warn(f"panels[{i}]({role}) 缺 header")
        if not p.get("source_ref"):
            r.warn(f"panels[{i}]({role}) 缺面板级 source_ref")

        # bullets
        for j, b in enumerate(p.get("bullets") or []):
            if not _is_dict(b):
                r.err(f"panels[{i}].bullets[{j}] 不是对象")
                continue
            if not _clean(b.get("text")):
                r.err(f"panels[{i}].bullets[{j}] 缺 text")
            if not b.get("source_ref"):
                r.err(f"panels[{i}].bullets[{j}] 缺 source_ref（来源不可回溯）")
            if _PLACEHOLDER.search(_clean(b.get("text"))):
                r.err(f"panels[{i}].bullets[{j}] 含占位符/乱码: {_clean(b.get('text'))[:40]}")

        # diagram
        dg = p.get("diagram")
        if dg is not None:
            if not _is_dict(dg):
                r.err(f"panels[{i}].diagram 不是对象")
            else:
                for e in dg.get("entities") or []:
                    if not e.get("entity_id") or not _clean(e.get("label")):
                        r.err(f"panels[{i}].diagram 实体缺 id/label: {e}")
                for rel in dg.get("relationships") or []:
                    if not rel.get("from") or not rel.get("to"):
                        r.err(f"panels[{i}].diagram 关系缺 from/to: {rel}")
                    rt = rel.get("rel_type")
                    if rt not in _VALID_REL:
                        r.warn(f"panels[{i}].diagram 关系类型未知: {rt!r}")

        # chart
        ch = p.get("chart")
        if ch is not None and _is_dict(ch):
            for k, s in enumerate(ch.get("series") or []):
                if not s.get("source_ref"):
                    r.err(f"panels[{i}].chart.series[{k}] 缺 source_ref")
                if "row_refs" in s and s.get("row_refs") is not None and len(s.get("row_refs")) != len(s.get("values") or []):
                    r.err(f"panels[{i}].chart.series[{k}] row_refs 长度 != values 长度")

        # encoding
        enc = p.get("encoding")
        if enc is not None and _is_dict(enc):
            chn = enc.get("channel")
            if chn not in ("color", "length", "area", "size"):
                r.err(f"panels[{i}].encoding.channel 非法: {chn!r}")
            for k, it in enumerate(enc.get("items") or []):
                if not it.get("source_ref"):
                    r.err(f"panels[{i}].encoding.items[{k}] 缺 source_ref")

    # 3) 四要素
    missing = sorted(_VALID_ROLES - roles)
    if missing:
        r.warn(f"缺少面板角色: {missing}（四要素 question/method/result/conclusion 应齐备）")

    # 4) 图例 ↔ 编码/序列对应
    legend = abstract.get("legend") or []
    enc_items = sum(len((p.get("encoding") or {}).get("items") or []) for p in panels if _is_dict(p))
    chart_series = sum(len((p.get("chart") or {}).get("series") or []) for p in panels if _is_dict(p))
    if legend:
        if enc_items and len(legend) != enc_items:
            r.err(f"图例项数({len(legend)}) != encoding 项数({enc_items})")
        if chart_series and len(legend) != chart_series:
            r.err(f"图例项数({len(legend)}) != chart 序列数({chart_series})")

    # 5) 文件存在性
    if check_files:
        for f in (result.get("source_files") or []) + (result.get("export_files") or []):
            if not _is_dict(f) or not f.get("path"):
                continue
            p = Path(f["path"])
            if not p.exists():
                r.err(f"声明的交付文件不存在: {p}")
            elif p.stat().st_size == 0:
                r.err(f"声明的交付文件为空: {p}")

    return r


def main() -> int:
    ap = argparse.ArgumentParser(description="图形摘要 result.json 校验器")
    ap.add_argument("result_json")
    ap.add_argument("--check-files", action="store_true", help="校验 source_files/export_files 真实存在")
    args = ap.parse_args()

    p = Path(args.result_json)
    if not p.is_file():
        print(f"[FAIL] result.json 不存在: {p}")
        return 2
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"[FAIL] result.json 解析失败: {e}")
        return 2

    r = validate(data, args.check_files)
    for m in r.errors:
        print(f"[FAIL] {m}")
    for m in r.warns:
        print(f"[WARN] {m}")

    if r.errors:
        print(f"[FAIL] result.json 校验未通过：{len(r.errors)} 个错误，{len(r.warns)} 个警告")
        return 1
    print(f"[PASS] result.json 校验通过：{len(r.errors)} 个错误，{len(r.warns)} 个警告")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print(f"[FAIL] 校验器异常: {type(e).__name__}: {e}")
        sys.exit(2)
