import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


class GraphicalAbstractTests(unittest.TestCase):
    def test_four_panel_pipeline_and_pixel_qa(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            res_p = d / "result.json"
            res_p.write_text(json.dumps({
                "case_id": "ga_test_01",
                "status": "success",
                "result": {
                    "abstract": {
                        "title": "CRISPR-Cas12a 超灵敏检测图形摘要",
                        "panels": [
                            {
                                "role": "question",
                                "header": "研究问题",
                                "bullets": [{"text": "传统检测耗时 >2 小时且灵敏度受限", "source_ref": "S1.¶1"}],
                                "source_ref": "S1",
                            },
                            {
                                "role": "method",
                                "header": "方法",
                                "diagram": {
                                    "entities": [
                                        {"entity_id": "N1", "label": "RPA 扩增", "type": "step", "group": "扩增", "source_ref": "S1.¶2"},
                                        {"entity_id": "N2", "label": "Cas12a 切割", "type": "protein", "group": "检测", "source_ref": "S1.¶3"},
                                    ],
                                    "relationships": [
                                        {"rel_id": "R1", "from": "N1", "to": "N2", "rel_type": "activation", "direction": "A->B", "label": "靶标激活", "source_ref": "S1.¶3"},
                                    ],
                                },
                                "source_ref": "S1",
                            },
                            {
                                "role": "result",
                                "header": "核心结果",
                                "chart": {
                                    "chart_type": "bar",
                                    "x_axis": {"label": "方法", "categories": ["qPCR", "Cas12a"]},
                                    "y_axis": {"label": "信噪比", "unit": "a.u."},
                                    "series": [
                                        {"series_id": "S1", "label": "10 fM", "values": [2.4, 18.7], "errors_sd": [0.3, 1.1], "color": "#0072B2", "source_ref": "S2.col2", "row_refs": ["S2.r1", "S2.r2"]},
                                    ],
                                },
                                "source_ref": "S2",
                            },
                            {
                                "role": "conclusion",
                                "header": "结论",
                                "bullets": [{"text": "30 分钟实现 10 fM 级高信噪比检测", "source_ref": "S1.¶5"}],
                                "source_ref": "S1",
                            },
                        ],
                        "legend": [{"label": "10 fM", "color": "#0072B2", "shape": "square"}],
                        "layout": {"direction": "left_to_right", "columns": 4},
                    }
                },
            }, ensure_ascii=False), encoding="utf-8")

            out_dir = d / "out"
            subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(res_p),
                "--out-dir", str(out_dir), "--name", "abstract", "--dpi", "150",
            ], check=True)

            svg_p = out_dir / "abstract.svg"
            png_p = out_dir / "abstract.png"
            pdf_p = out_dir / "abstract.pdf"
            self.assertTrue(svg_p.exists() and png_p.exists() and pdf_p.exists())

            svg_text = svg_p.read_text(encoding="utf-8")
            self.assertIn("data-source=", svg_text)
            self.assertIn("靶标激活", svg_text)
            self.assertIn("url(#flow-arrow)", svg_text)

            rep_p = d / "export_rep.json"
            subprocess.run([
                sys.executable, str(SCRIPTS / "export_diagram.py"),
                str(svg_p), "--png", str(png_p), "--dpi", "150", "-o", str(rep_p),
            ], check=True)
            rep = json.loads(rep_p.read_text(encoding="utf-8"))
            px_qa = rep["png"].get("pixel_qa")
            if importlib.util.find_spec("cv2") is None:
                self.skipTest("OpenCV (cv2) not installed; pixel_qa degrades to None")
            self.assertIsNotNone(px_qa)
            self.assertFalse(px_qa["blank_canvas"])
            self.assertFalse(px_qa["edge_clipped"])

    def test_build_first_non_blocking_on_missing_source_ref(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            res_p = d / "partial.json"
            res_p.write_text(json.dumps({
                "case_id": "ga_nonblock",
                "status": "partial",
                "result": {
                    "abstract": {
                        "title": "Non-blocking Test",
                        "panels": [
                            {"role": "question", "header": "Q", "bullets": [{"text": "Missing source_ref bullet"}]}
                        ],
                    }
                },
            }), encoding="utf-8")
            out_dir = d / "out"
            proc = subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(res_p),
                "--out-dir", str(out_dir), "--name", "partial", "--dpi", "72",
            ], text=True, capture_output=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + "\n" + proc.stderr)
            self.assertTrue((out_dir / "partial.svg").exists())
            self.assertTrue((out_dir / "partial.png").exists())
            self.assertIn("post-build advisory QA", proc.stdout)



    def test_journal_palette_pptx_and_recolor(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            res_p = d / "ehj.json"
            res_p.write_text(json.dumps({
                "case_id": "ga_ehj",
                "status": "success",
                "result": {
                    "abstract": {
                        "title": "EHJ Palette & PPTX Test",
                        "panels": [
                            {"role": "question", "header": "Question", "source_ref": "S1", "bullets": [{"text": "Cohort gap", "source_ref": "S1"}]},
                            {"role": "method", "header": "Method", "source_ref": "S1", "bullets": [{"text": "Prospective arm", "source_ref": "S1"}]},
                            {"role": "result", "header": "Result", "source_ref": "S2", "bullets": [{"text": "HR 0.72 (95% CI 0.58-0.89)", "source_ref": "S2"}]},
                            {"role": "conclusion", "header": "Conclusion", "source_ref": "S1", "bullets": [{"text": "Lower MACE risk", "source_ref": "S1"}]},
                        ],
                    }
                },
            }), encoding="utf-8")
            out_dir = d / "out"
            subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(res_p),
                "--out-dir", str(out_dir), "--name", "ehj", "--dpi", "100",
                "--palette", "ehj-default", "--pptx",
            ], check=True)
            svg_text = (out_dir / "ehj.svg").read_text(encoding="utf-8")
            self.assertIn("#7247A6", svg_text)
            self.assertTrue((out_dir / "ehj.pptx").exists())
            self.assertGreater((out_dir / "ehj.pptx").stat().st_size, 0)

            mapping_p = d / "map.json"
            mapping_p.write_text(json.dumps({"#7247A6": "#155E75"}), encoding="utf-8")
            recolored_svg = out_dir / "ehj_recolored.svg"
            subprocess.run([
                sys.executable, str(SCRIPTS / "recolor_svg.py"),
                str(out_dir / "ehj.svg"), str(recolored_svg), "--mapping", str(mapping_p),
            ], check=True)
            rec_text = recolored_svg.read_text(encoding="utf-8")
            self.assertIn("#155E75", rec_text)
            self.assertNotIn("#7247A6", rec_text)


    def test_pptx_export_without_python_pptx(self) -> None:
        import os, zipfile
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            shim = d / "shim"
            shim.mkdir()
            (shim / "pptx.py").write_text("raise ImportError('blocked python-pptx')\n", encoding="utf-8")
            env = os.environ.copy()
            env["PYTHONPATH"] = str(shim) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            res_p = d / "res.json"
            res_p.write_text(json.dumps({
                "case_id": "ga_no_pptx",
                "status": "success",
                "result": {
                    "abstract": {
                        "title": "Zero python-pptx Native Export",
                        "panels": [
                            {"role": "question", "header": "Q", "source_ref": "S1", "bullets": [{"text": "Gap", "source_ref": "S1"}]},
                            {"role": "method", "header": "M", "source_ref": "S1", "diagram": {
                                "entities": [
                                    {"entity_id": "A", "label": "Gene A", "type": "gene", "source_ref": "S1"},
                                    {"entity_id": "B", "label": "Prot B", "type": "protein", "source_ref": "S1"},
                                ],
                                "relationships": [
                                    {"rel_id": "R1", "from": "A", "to": "B", "rel_type": "activation", "origin": "inferred", "source_ref": "S1"},
                                ],
                            }},
                            {"role": "result", "header": "R", "source_ref": "S2", "bullets": [{"text": "2.5x", "source_ref": "S2"}]},
                            {"role": "conclusion", "header": "C", "source_ref": "S1", "bullets": [{"text": "Works", "source_ref": "S1"}]},
                        ],
                    }
                },
            }), encoding="utf-8")
            out_dir = d / "out"
            proc = subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(res_p),
                "--out-dir", str(out_dir), "--name", "nopptx", "--dpi", "100", "--pptx",
            ], env=env, text=True, capture_output=True, check=True)
            self.assertIn("导出原生可编辑 PPTX", proc.stdout)
            with zipfile.ZipFile(out_dir / "nopptx.pptx", "r") as zf:
                sxml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
                self.assertGreater(sxml.count('txBox="1"'), 5)
                self.assertIn("<a:tailEnd", sxml)
                self.assertEqual(sxml.count("<p:pic>"), 0)

if __name__ == "__main__":
    unittest.main()
