import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


class DataChartToolchainTests(unittest.TestCase):
    def test_extract_validate_build_edit_and_export_bar(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            ext_dir = d / "extracted"
            csv_path = ROOT / "assets" / "example" / "example_data.csv"
            subprocess.run(
                [sys.executable, str(SCRIPTS / "extract_data.py"), "--input", str(csv_path), "-o", str(ext_dir)],
                check=True,
            )
            table_files = list(ext_dir.glob("*_table.json"))
            self.assertEqual(len(table_files), 1)
            tbl = json.loads(table_files[0].read_text(encoding="utf-8"))
            skel = tbl["chart_skeleton"]

            res_path = d / "result.json"
            res_obj = {
                "case_id": "test_bar_case",
                "status": "success",
                "result": {
                    "title": "Example\x00\x1f Chart",
                    "chart": skel,
                    "legend_mapping": [
                        {
                            "label": s["label"],
                            "color": "#3a6ea5" if i == 0 else "#d62728",
                            "shape": "square",
                            "data_key": s["series_id"],
                        }
                        for i, s in enumerate(skel["series"])
                    ],
                },
            }
            for i, s in enumerate(res_obj["result"]["chart"]["series"]):
                s["color"] = "#3a6ea5" if i == 0 else "#d62728"
            res_obj["result"]["chart"]["y_axis"] = {"label": "Response", "unit": "%"}
            res_path.write_text(json.dumps(res_obj, ensure_ascii=False, indent=2), encoding="utf-8")

            subprocess.run(
                [sys.executable, str(SCRIPTS / "validate_result.py"), str(res_path), "--data", str(table_files[0])],
                check=True,
            )

            svg_path = d / "chart.svg"
            subprocess.run(
                [sys.executable, str(SCRIPTS / "build_chart.py"), "--result", str(res_path), "-o", str(svg_path)],
                check=True,
            )
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            ds_els = [el for el in root.iter() if el.attrib.get("data-source")]
            self.assertGreater(len(ds_els), 0)

            edited_svg = d / "chart_edited.svg"
            edit_rep = d / "edit_report.json"
            subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "edit_chart.py"), str(svg_path), "-o", str(edited_svg),
                    "--title", "Updated Example Chart", "--recolor-hex", "#3a6ea5=#0f766e", "--report", str(edit_rep)
                ],
                check=True,
            )
            rep = json.loads(edit_rep.read_text(encoding="utf-8"))
            self.assertGreater(rep["retained_data_source_count"], 0)

            png_path = d / "chart.png"
            pdf_path = d / "chart.pdf"
            exp_rep = d / "export_report.json"
            subprocess.run(
                [
                    sys.executable, str(SCRIPTS / "export_diagram.py"), str(edited_svg),
                    "--png", str(png_path), "--pdf", str(pdf_path), "--dpi", "300", "-o", str(exp_rep)
                ],
                check=True,
            )
            self.assertTrue(png_path.exists())
            self.assertTrue(pdf_path.exists())

    def test_heatmap_colorbar_and_multipanel_titles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            hm_json = d / "hm.json"
            hm_svg = d / "hm.svg"
            hm_json.write_text(json.dumps({
                "case_id": "hm_case",
                "status": "success",
                "result": {
                    "title": "Gene Expression",
                    "chart": {
                        "chart_type": "heatmap",
                        "show_values": True,
                        "matrix": [[1.2, -0.8], [-2.1, 0.4]],
                        "row_labels": ["TP53", "MYC"],
                        "col_labels": ["S1", "S2"],
                        "y_axis": {"label": "Gene", "unit": "Log2FC"},
                        "source_ref": "expr.csv",
                    },
                },
            }), encoding="utf-8")
            subprocess.run(
                [sys.executable, str(SCRIPTS / "build_chart.py"), "--result", str(hm_json), "-o", str(hm_svg)],
                check=True,
            )
            hm_root = ET.fromstring(hm_svg.read_text(encoding="utf-8"))
            hm_texts = ["".join(el.itertext()).strip() for el in hm_root.iter() if el.tag.endswith("text")]
            self.assertIn("Log2FC", hm_texts)

            mp_json = d / "mp.json"
            mp_svg = d / "mp.svg"
            mp_json.write_text(json.dumps({
                "case_id": "mp_case",
                "status": "success",
                "result": {
                    "title": "Multi-Panel",
                    "chart": {
                        "chart_type": "multi_panel",
                        "panels": [
                            {
                                "title": "A. Timecourse",
                                "chart_type": "line",
                                "x_axis": {"label": "Time", "categories": ["0h", "24h"]},
                                "y_axis": {"label": "OD", "unit": "AU"},
                                "series": [{"series_id": "S1", "label": "Treat", "values": [0.2, 0.9], "color": "#2563eb", "source_ref": "t.csv.col2"}],
                            },
                            {
                                "title": "B. Distribution",
                                "chart_type": "box",
                                "x_axis": {"label": "Dose", "categories": ["Low", "High"]},
                                "y_axis": {"label": "Expr", "unit": "TPM"},
                                "series": [{"series_id": "B1", "label": "TPM", "raw_groups": [[10, 12, 15], [30, 35, 42]], "color": "#16a34a", "source_ref": "b.csv.col2"}],
                            },
                        ],
                    },
                },
            }), encoding="utf-8")
            subprocess.run(
                [sys.executable, str(SCRIPTS / "build_chart.py"), "--result", str(mp_json), "-o", str(mp_svg)],
                check=True,
            )
            mp_root = ET.fromstring(mp_svg.read_text(encoding="utf-8"))
            mp_texts = ["".join(el.itertext()).strip() for el in mp_root.iter() if el.tag.endswith("text")]
            self.assertIn("A. Timecourse", mp_texts)
            self.assertIn("B. Distribution", mp_texts)



    def test_paired_error_columns_and_tidy_pivoting_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 1. Wide CSV with Mean + SD paired column
            wide_csv = d / "wide_sd.csv"
            wide_csv.write_text(
                "Dose,Viability (%),Viability_SD\n"
                "0uM,100.0,3.2\n"
                "10uM,62.4,4.8\n"
                "50uM,28.1,2.1\n",
                encoding="utf-8",
            )
            ext1 = d / "ext1"
            subprocess.run([sys.executable, str(SCRIPTS / "extract_data.py"), "--input", str(wide_csv), "-o", str(ext1)], check=True)
            t1 = json.loads((ext1 / "wide_sd_table.json").read_text(encoding="utf-8"))
            skel1 = t1["chart_skeleton"]
            self.assertEqual(len(skel1["series"]), 1)
            self.assertEqual(skel1["series"][0]["errors"], [3.2, 4.8, 2.1])
            self.assertEqual(skel1["series"][0]["error_type"], "SD")

            # 2. Tidy / Long-format CSV
            tidy_csv = d / "tidy.csv"
            tidy_csv.write_text(
                "Time,Treatment,Viability (%)\n"
                "24h,Vehicle,98.0\n"
                "24h,Vehicle,102.0\n"
                "24h,DrugA,74.0\n"
                "24h,DrugA,78.0\n"
                "48h,Vehicle,99.0\n"
                "48h,Vehicle,101.0\n"
                "48h,DrugA,42.0\n"
                "48h,DrugA,46.0\n",
                encoding="utf-8",
            )
            ext2 = d / "ext2"
            subprocess.run([sys.executable, str(SCRIPTS / "extract_data.py"), "--input", str(tidy_csv), "-o", str(ext2)], check=True)
            t2 = json.loads((ext2 / "tidy_table.json").read_text(encoding="utf-8"))
            skel2 = t2["chart_skeleton"]
            self.assertEqual(skel2.get("table_layout"), "tidy_pivoted")
            self.assertEqual(len(skel2["series"]), 2)
            self.assertEqual(skel2["x_axis"]["categories"], ["24h", "48h"])
            self.assertEqual(skel2["series"][1]["values"], [76.0, 44.0])

            # 3. End-to-end 1-command run_pipeline.py
            res_p = d / "res.json"
            res_p.write_text(json.dumps({
                "case_id": "tidy_pipeline",
                "status": "success",
                "result": {
                    "title": "Tidy Viability Assay",
                    "chart": {
                        "chart_type": "bar",
                        "show_values": True,
                        "x_axis": skel2["x_axis"],
                        "y_axis": skel2["y_axis"],
                        "series": [
                            {
                                "series_id": s["series_id"],
                                "label": s["label"],
                                "values": s["values"],
                                "errors": s["errors"],
                                "color": "#3a6ea5" if idx == 0 else "#d62728",
                                "source_ref": s["source_ref"], "row_refs": s["row_refs"],
                            }
                            for idx, s in enumerate(skel2["series"])
                        ],
                    },
                },
            }), encoding="utf-8")
            out_dir = d / "out"
            subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(res_p),
                "--data", str(ext2 / "tidy_table.json"),
                "--out-dir", str(out_dir), "--name", "tidy_chart", "--dpi", "150"
            ], check=True)
            self.assertTrue((out_dir / "tidy_chart.png").stat().st_size > 1000)
            self.assertTrue((out_dir / "tidy_chart.pdf").stat().st_size > 1000)

if __name__ == "__main__":
    unittest.main()
