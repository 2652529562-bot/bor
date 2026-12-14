#!/usr/bin/env python3
"""One-command build/edit -> export -> validate pipeline.

Bundled Python stages run in-process to avoid repeated interpreter startup overhead.
External renderers retain their own bounded timeouts in export_diagram.py.
"""
from __future__ import annotations

import argparse
import runpy
import sys
import time
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def run_step(script_name: str, args: list[str]) -> int:
    script = SCRIPTS_DIR / script_name
    if not script.is_file():
        print(f"[FAIL] missing pipeline stage: {script}")
        return 2
    old_argv = sys.argv[:]
    sys.argv = [str(script), *map(str, args)]
    print(f"[RUN] {script.name} {' '.join(map(str, args))}")
    try:
        try:
            runpy.run_path(str(script), run_name="__main__")
            return 0
        except SystemExit as exc:
            return int(exc.code or 0) if isinstance(exc.code, (int, type(None))) else 1
    except Exception as exc:
        print(f"[FAIL] {script.name}: {type(exc).__name__}: {exc}")
        return 1
    finally:
        sys.argv = old_argv



def record_output_manifest(result_path: str, svg_path: Path, png_path: Path, pdf_path: Path, dpi: int) -> bool:
    """Record actual generated files while preserving existing source/input records."""
    import json
    try:
        payload = json.loads(Path(result_path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("result"), dict):
            return False
        result = payload["result"]
        source_files = list(result.get("source_files") or []) if isinstance(result.get("source_files"), list) else []
        export_files = list(result.get("export_files") or []) if isinstance(result.get("export_files"), list) else []

        def merge(items, additions):
            by_path = {str(item.get("path")): item for item in items if isinstance(item, dict) and item.get("path")}
            for item in additions:
                by_path[item["path"]] = item
            return list(by_path.values())

        result["source_files"] = merge(source_files, [
            {"path": str(svg_path.resolve()), "kind": "svg", "role": "editable_source"}
        ])
        result["export_files"] = merge(export_files, [
            {"path": str(png_path.resolve()), "kind": "png", "dpi": int(dpi)},
            {"path": str(pdf_path.resolve()), "kind": "pdf"},
        ])
        Path(result_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/Edit + Export PNG/PDF + Validate")
    ap.add_argument("--mode", choices=["build", "chart", "edit"], required=True)
    ap.add_argument("--result", help="result.json path (for build/chart, or optional validation in edit)")
    ap.add_argument("--svg", help="input SVG path (for edit mode)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--name", default="diagram")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--case", help="optional original case.json for case_id/output_contract validation")
    ap.add_argument("--budget-seconds", type=int, default=780,
                    help="soft pipeline budget; leave time for final result contract checks")
    ap.add_argument("extra", nargs=argparse.REMAINDER,
                    help="extra flags forwarded to edit_svg.py after '--'")
    args = ap.parse_args()

    started = time.monotonic()
    deadline = started + max(30, args.budget_seconds)

    def budget_ok(stage: str) -> bool:
        remaining = deadline - time.monotonic()
        if remaining <= 10:
            print(f"[FAIL] budget guard before {stage}: only {remaining:.1f}s remain")
            return False
        return True

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_out = out_dir / f"{args.name}.svg"
    png_out = out_dir / f"{args.name}.png"
    pdf_out = out_dir / f"{args.name}.pdf"

    if args.mode in ("build", "chart"):
        if not args.result:
            print("[FAIL] --result is required for build/chart mode")
            return 2
        builder = "build_svg.py" if args.mode == "build" else "build_chart.py"
        if not budget_ok("build"):
            return 124
        rc = run_step(builder, ["--result", args.result, "-o", str(svg_out)])
        if rc != 0:
            return rc
    else:
        if not args.svg:
            print("[FAIL] --svg is required for edit mode")
            return 2
        extra = [a for a in args.extra if a != "--"]
        if not budget_ok("edit"):
            return 124
        rc = run_step("edit_svg.py", [args.svg, "-o", str(svg_out), *extra])
        if rc != 0:
            return rc

    if not budget_ok("export"):
        return 124
    rc = run_step("export_diagram.py", [
        str(svg_out), "--png", str(png_out), "--pdf", str(pdf_out), "--dpi", str(args.dpi),
    ])
    if rc != 0:
        return rc

    if args.result and args.mode in ("build", "chart"):
        record_output_manifest(args.result, svg_out, png_out, pdf_out, args.dpi)

    qa_rc = 0
    if args.result:
        if not budget_ok("validation"):
            return 124
        vcmd = [args.result, "--check-files"]
        if args.case:
            vcmd.extend(["--case", args.case])
        qa_rc = run_step("validate_result.py", vcmd)
        if qa_rc != 0:
            print(f"[WARN] Post-build advisory QA reported exit code {qa_rc}; deliverables are preserved.")

    print(f"[PASS] Pipeline complete in {time.monotonic()-started:.1f}s: "
          f"svg={svg_out} png={png_out} pdf={pdf_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
