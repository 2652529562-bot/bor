#!/usr/bin/env python3
"""运行环境依赖与外部工具可用性探针（仅标准库，Python 3.9+）。

探测 python-pptx、pymupdf(fitz)、pdfplumber、pypdf、Pillow、LibreOffice(soffice)、pdftoppm 的安装状态与版本。

用法:
  python scripts/inspect_env.py [-o /app/work/env_report.json]
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

PY_PACKAGES = [
    ("python-pptx", "pptx"),
    ("pymupdf", "fitz"),
    ("pdfplumber", "pdfplumber"),
    ("pypdf", "pypdf"),
    ("Pillow", "PIL"),
]

CLI_TOOLS = ["soffice", "libreoffice", "pdftoppm", "pdftotext"]


def check_python_pkg(dist_name: str, import_name: str) -> dict:
    try:
        __import__(import_name)
    except ImportError:
        return {"available": False, "version": None}
    except Exception as exc:
        return {"available": False, "version": f"import error: {type(exc).__name__}: {exc}"}
    try:
        ver = importlib.metadata.version(dist_name)
    except Exception:
        ver = "installed (unknown version)"
    return {"available": True, "version": ver}


def check_cli_tool(cmd: str) -> dict:
    path = shutil.which(cmd)
    if not path:
        return {"available": False, "path": None, "version": None}
    ver = None
    try:
        res = subprocess.run([cmd, "--version"], capture_output=True, text=True, timeout=5)
        out = (res.stdout or res.stderr).strip().splitlines()
        if out:
            ver = out[0][:120]
    except Exception:
        ver = "available"
    return {"available": True, "path": path, "version": ver}


def main() -> int:
    ap = argparse.ArgumentParser(description="探测当前环境的 PPT/PDF 处理工具链可用性")
    ap.add_argument("-o", "--output", help="保存 JSON 报告路径（可选）")
    args = ap.parse_args()

    report = {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "python_packages": {dist: check_python_pkg(dist, imp) for dist, imp in PY_PACKAGES},
        "cli_tools": {tool: check_cli_tool(tool) for tool in CLI_TOOLS},
    }

    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(rendered + "\n", encoding="utf-8")
        print(f"[PASS] 环境探针报告已写入: {out_p}")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main())
