#!/usr/bin/env python3
"""Build/Edit -> Export -> QA pipeline.

QA is deliberately post-build and advisory: validation findings are reported,
but they do not discard already generated deliverables.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def run_step(cmd: list[str]) -> int:
    print(f"[RUN] {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, text=True).returncode


def record_output_manifest(result_path: str, svg_path: Path, png_path: Path, pdf_path: Path, dpi: int) -> bool:
    """Record actual generated files while preserving existing source/input records."""
    try:
        payload = json.loads(Path(result_path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("result"), dict):
            print("[WARN] 无法写入交付清单：result.json 结构不符合预期。")
            return False
        result = payload["result"]
        source_files = result.get("source_files")
        export_files = result.get("export_files")
        source_files = list(source_files) if isinstance(source_files, list) else []
        export_files = list(export_files) if isinstance(export_files, list) else []

        def merge(items, additions):
            by_path = {
                str(item.get("path")): item for item in items
                if isinstance(item, dict) and item.get("path")
            }
            for item in additions:
                by_path[item["path"]] = item
            return list(by_path.values())

        result["source_files"] = merge(source_files, [
            {"path": str(svg_path.resolve()), "kind": "svg", "role": "editable_source"}
        ])
        result["export_files"] = merge(export_files, [
            {"path": str(png_path.resolve()), "kind": "png", "dpi": int(dpi)},
            {"path": str(pdf_path.resolve()), "kind": "pdf"}
        ])
        Path(result_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        print(f"[WARN] 交付清单写入失败：{exc}")
        return False


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Build/Edit + Export + post-build advisory validation pipeline"
    )
    ap.add_argument("--mode", choices=["build", "edit"], required=True)
    ap.add_argument("--result", help="result.json path (for build mode)")
    ap.add_argument("--data", action="append", default=[],
                    help="extracted *_table.json path for post-build traceability QA; may be repeated")
    ap.add_argument("--svg", help="input SVG path (for edit mode)")
    ap.add_argument("--out-dir", required=True, help="output directory")
    ap.add_argument("--name", default="chart", help="output filename stem")
    ap.add_argument("--dpi", type=int, default=300, help="PNG export DPI")
    ap.add_argument("extra", nargs=argparse.REMAINDER,
                    help="extra flags forwarded to edit_chart.py after '--'")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_out = out_dir / f"{args.name}.svg"
    png_out = out_dir / f"{args.name}.png"
    pdf_out = out_dir / f"{args.name}.pdf"

    # Phase 1: create the editable source first. Provenance anchors are never
    # synthesized; post-build QA must not prevent the initial deliverable.
    if args.mode == "build":
        if not args.result:
            print("[FAIL] --result is required for build mode")
            return 2
        rc = run_step([
            sys.executable, str(SCRIPTS_DIR / "build_chart.py"),
            "--result", args.result, "-o", str(svg_out),
            "--png", str(png_out), "--pdf", str(pdf_out), "--dpi", str(args.dpi),
        ])
        if rc != 0:
            print("[FAIL] Build failed; no export or post-build QA attempted.")
            return rc
    else:
        if not args.svg:
            print("[FAIL] --svg is required for edit mode")
            return 2
        extra = [a for a in args.extra if a != "--"]
        rc = run_step([
            sys.executable, str(SCRIPTS_DIR / "edit_chart.py"),
            args.svg, "-o", str(svg_out), *extra
        ])
        if rc != 0:
            print("[FAIL] SVG edit failed; no export or post-build QA attempted.")
            return rc

    # Phase 2: export deliverables (or audit direct matplotlib exports) before any advisory QA.
    direct_ready = (
        args.mode == "build"
        and png_out.exists() and png_out.stat().st_size > 0
        and pdf_out.exists() and pdf_out.stat().st_size > 0
    )
    export_cmd = [
        sys.executable, str(SCRIPTS_DIR / "export_diagram.py"),
        str(svg_out), "--png", str(png_out), "--pdf", str(pdf_out),
        "--dpi", str(args.dpi),
    ]
    if direct_ready:
        export_cmd.append("--audit-only")
    rc = run_step(export_cmd)
    if rc != 0:
        print("[FAIL] Export failed. Preserve any files already generated and inspect the export report.")
        return rc

    if args.mode == "build":
        record_output_manifest(args.result, svg_out, png_out, pdf_out, args.dpi)

    # Phase 3: QA is informational, not a delivery gate. In particular, a
    # failed validator must never erase or prevent delivery of generated files.
    qa_rc = 0
    if args.mode == "build":
        vcmd = [sys.executable, str(SCRIPTS_DIR / "validate_result.py"), args.result, "--check-files"]
        for data_path in args.data:
            vcmd.extend(["--data", data_path])
        qa_rc = run_step(vcmd)

    outputs_exist = all(p.exists() and p.stat().st_size > 0 for p in (svg_out, png_out, pdf_out))
    if not outputs_exist:
        print("[WARN] One or more expected deliverables are missing or empty.")
        return 1

    if qa_rc == 0:
        print(f"[PASS] Pipeline complete: svg={svg_out} png={png_out} pdf={pdf_out}")
    else:
        print(f"[WARN] Deliverables generated; post-build QA reported exit code {qa_rc}. "
              "Review findings, but the generated files are preserved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
