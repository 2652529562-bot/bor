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
import sys
from pathlib import Path

PY_MODS = ("pdfplumber", "pypdf", "fitz", "PIL", "openpyxl", "reportlab", "cairosvg", "lxml")
CLI_TOOLS = ("rsvg-convert", "inkscape", "soffice", "libreoffice", "pdftoppm", "chromium", "google-chrome", "gs")


def main() -> int:
    ap = argparse.ArgumentParser(description="探测科研绘图 Skill 运行环境与工具链")
    ap.add_argument("-o", "--output", help="输出 env_report.json 路径")
    args = ap.parse_args()

    mods = {}
    for m in PY_MODS:
        try:
            mod = __import__(m)
            mods[m] = {"available": True, "version": getattr(mod, "__version__", "unknown")}
        except ImportError:
            mods[m] = {"available": False}

    tools = {t: shutil.which(t) for t in CLI_TOOLS}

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
