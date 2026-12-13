#!/usr/bin/env python3
"""运行环境探针：探测 Python 依赖与 SVG/PDF 渲染工具可用性（纯标准库）。

用法:
  python scripts/inspect_env.py -o /app/work/env_report.json
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import importlib.util
import importlib.metadata
from pathlib import Path

PY_MODS = ("matplotlib", "numpy", "scipy", "pandas", "networkx", "shapely", "pdfplumber", "pypdf", "fitz", "PIL", "openpyxl", "reportlab", "cairosvg", "lxml", "rdkit", "Bio", "jsonschema", "pydantic", "torch", "graphviz", "pygraphviz", "sbgn", "libsbml", "scanpy", "anndata", "cobra", "transformers", "torch_geometric")
CLI_TOOLS = ("dot", "neato", "sfdp", "inkscape", "soffice", "libreoffice", "pdftoppm", "pdffonts", "pdfinfo", "fc-list", "fc-match", "mutool", "chromium", "google-chrome", "gs")


def main() -> int:
    ap = argparse.ArgumentParser(description="探测科研绘图 Skill 运行环境与工具链")
    ap.add_argument("-o", "--output", help="输出 env_report.json 路径")
    args = ap.parse_args()

    # Probe import specs and distribution metadata; do not import heavyweight
    # scientific/ML packages merely to inspect availability.
    dist_names = {"fitz":"PyMuPDF", "PIL":"Pillow", "Bio":"biopython"}
    mods = {}
    for m in PY_MODS:
        try:
            available = importlib.util.find_spec(m) is not None
        except (ImportError, ValueError):
            available = False
        entry = {"available": available}
        if available:
            try:
                entry["version"] = importlib.metadata.version(dist_names.get(m, m))
            except importlib.metadata.PackageNotFoundError:
                entry["version"] = "available; distribution version unknown"
        mods[m] = entry

    tools = {t: shutil.which(t) for t in CLI_TOOLS}

    # Font inventory and renderer versions are evidence, not assumptions.
    font_families = []
    if tools.get("fc-list"):
        try:
            proc = subprocess.run([tools["fc-list"], ":", "family"], capture_output=True, text=True, timeout=10)
            font_families = sorted({x.strip() for line in proc.stdout.splitlines()
                                    for x in line.split(",") if x.strip()})[:120]
        except Exception as exc:
            font_families = [f"font inventory failed: {type(exc).__name__}: {exc}"]
    tool_versions = {}
    version_args = {"pdftoppm": ["-v"], "pdffonts": ["-v"], "pdfinfo": ["-v"]}
    for name in ("inkscape", "rsvg-convert", "pdftoppm", "pdffonts", "pdfinfo"):
        exe = tools.get(name)
        if exe:
            try:
                proc = subprocess.run([exe, *version_args.get(name, ["--version"])], capture_output=True, text=True, timeout=5)
                tool_versions[name] = (proc.stdout or proc.stderr).strip().splitlines()[0][:200]
            except Exception as exc:
                tool_versions[name] = f"version probe failed: {type(exc).__name__}: {exc}"

    # Graphviz is an optional independent graph-layout cross-check, not silently
    # substituted for the native biological renderer.
    if tools.get("dot"):
        try:
            proc = subprocess.run([tools["dot"], "-V"], capture_output=True, text=True, timeout=5)
            tool_versions["graphviz"] = (proc.stderr or proc.stdout).strip()[:200]
        except Exception as exc:
            tool_versions["graphviz"] = f"version probe failed: {type(exc).__name__}: {exc}"

    # 推荐导出链路
    if tools.get("rsvg-convert"):
        rec_export = "rsvg-convert"
    elif tools.get("inkscape"):
        rec_export = "inkscape"
    elif mods.get("cairosvg", {}).get("available"):
        rec_export = "cairosvg"
    elif (tools.get("soffice") or tools.get("libreoffice")) and tools.get("pdftoppm"):
        rec_export = "libreoffice+pdftoppm"
    elif tools.get("chromium") or tools.get("google-chrome"):
        rec_export = "chromium (注意加超时与 --disable-dev-shm-usage)"
    else:
        rec_export = "none (仅保留 SVG 源文件并按 exception-handling.md 降级)"

    report = {
        "python_version": platform.python_version(),
        "python_modules": mods,
        "cli_tools": tools,
        "tool_versions": tool_versions,
        "font_families": font_families,
        "recommended_export_engine": rec_export,
    }

    if args.output:
        op = Path(args.output)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    avail_mods = [k for k, v in mods.items() if v["available"]]
    avail_cli = [k for k, v in tools.items() if v]
    print(f"[PASS] Python {report['python_version']} | 可用库={avail_mods} | 可用CLI={avail_cli} | 推荐导出={rec_export}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
