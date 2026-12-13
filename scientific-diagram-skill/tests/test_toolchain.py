import xml.etree.ElementTree as ET
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"

class ToolchainRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.result = {
            "case_id": "synthetic-regression-only", "status": "success",
            "result": {
                "task_type": "scientific_diagram", "diagram_type": "relationship_schematic",
                "title": "Synthetic regression only",
                "entities": [
                    {"entity_id":"N1","label":"Ligand","type":"molecule","group":"A","source_ref":"S1.¶1","origin":"reported"},
                    {"entity_id":"N2","label":"Receptor","type":"protein","group":"B","role":"receptor","source_ref":"S1.¶1","origin":"reported"},
                    {"entity_id":"N3","label":"Kinase","type":"protein","group":"C","badge":"P","source_ref":"S1.¶2","origin":"reported"},
                    {"entity_id":"N4","label":"Inhibitor","type":"molecule","group":"C","source_ref":"S1.¶3","origin":"reported"}
                ],
                "relationships": [
                    {"rel_id":"R1","from":"N1","to":"N2","rel_type":"binding","direction":"A--B","label":"binds","source_ref":"S1.¶1","origin":"reported"},
                    {"rel_id":"R2","from":"N2","to":"N3","rel_type":"activation","direction":"A->B","label":"activates","source_ref":"S1.¶2","origin":"reported"},
                    {"rel_id":"R3","from":"N4","to":"N3","rel_type":"inhibition","direction":"A-|B","label":"inhibits","source_ref":"S1.¶3","origin":"reported"}
                ],
                "legend_mapping": [],
                "layout":{"hierarchy":["A","B","C"],"direction_flow":"left_to_right"},
                "source_files":[{"path":str(self.d/"diagram.svg"),"format":"svg","editable":True}],
                "export_files":[]
            },
            "evidence":[
                {"evidence_id":"E1","source_id":"S1","claim":"Ligand binds receptor","kind":"reported","anchor":"S1.¶1","quote":"Ligand binds receptor"},
                {"evidence_id":"E2","source_id":"S1","claim":"Receptor activates kinase","kind":"reported","anchor":"S1.¶2","quote":"Receptor activates kinase"},
                {"evidence_id":"E3","source_id":"S1","claim":"Inhibitor inhibits kinase","kind":"reported","anchor":"S1.¶3","quote":"Inhibitor inhibits kinase"}
            ],
            "uncertainty":{"reported":["E1","E2","E3"],"inferred":[],"missing":[],"conflicts":[]},
            "sources":[{"source_id":"S1","path":"synthetic.txt","kind":"text"}],
            "change_record":[]
        }
        self.rp = self.d/"result.json"
        self.rp.write_text(json.dumps(self.result),encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, name, *args, expected=0):
        p = subprocess.run([sys.executable, str(SCRIPTS/name), *map(str,args)],
                           capture_output=True, text=True, timeout=45)
        self.assertEqual(p.returncode, expected, p.stdout + "\n" + p.stderr)
        return p

    def test_build_svg_and_source_preserving_label_edit(self):
        svg = self.d/"diagram.svg"
        self.run_script("build_svg.py","--result",self.rp,"-o",svg)
        text = svg.read_text()
        self.assertIn('id="label-N3"', text)
        self.assertIn('id="badge-N3"', text)
        self.assertIn('id="canvas-background"', text)
        edited = self.d/"edited.svg"
        self.run_script("edit_svg.py",svg,"-o",edited,"--rename-node","N3=Kinase renamed")
        et = edited.read_text()
        self.assertIn("Kinase renamed",et)
        self.assertIn('id="badge-N3"',et)
        self.assertIn(">P</text>",et)
        report = self.d/"preservation.json"
        self.run_script("svg_inventory.py",edited,"--compare",svg,"-o",report)
        self.assertEqual(json.loads(report.read_text())["preservation"]["preservation_status"],"PASS")

    def test_contract_and_direction_validation(self):
        case = self.d/"case.json"
        case.write_text(json.dumps({
            "case_id":"synthetic-regression-only",
            "output_contract":{"type":"object","required":["case_id","status","result","sources"],
                "properties":{"result":{"type":"object","required":["entities","relationships"]}}}
        }))
        self.run_script("validate_result.py",self.rp,"--case",case)
        bad = json.loads(self.rp.read_text())
        bad["result"]["relationships"][1]["direction"] = "A-|B"
        badp = self.d/"bad.json"; badp.write_text(json.dumps(bad))
        self.run_script("validate_result.py",badp,expected=1)


    def test_nested_containment_shapely_routing_and_legend_clearance(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            res_path = d / "result.json"
            svg_path = d / "diagram.svg"
            res_path.write_text(json.dumps({
                "case_id": "nested_case",
                "status": "success",
                "result": {
                    "task_type": "scientific_diagram",
                    "diagram_type": "editable_relationship_schematic",
                    "title": "Nested\x00\x1f mTORC1 Complex",
                    "entities": [
                        {"entity_id": "N01", "label": "IRS1", "type": "protein", "group": "Cytoplasm", "source_ref": "S1.p1"},
                        {"entity_id": "N02", "label": "AKT", "type": "protein", "group": "Cytoplasm", "badge": "P", "source_ref": "S1.p1"},
                        {"entity_id": "N_COMP", "label": "mTORC1 Complex", "type": "protein", "group": "Cytoplasm", "source_ref": "S1.p2"},
                        {"entity_id": "N03", "label": "mTOR", "type": "protein", "source_ref": "S1.p2"},
                        {"entity_id": "N04", "label": "Raptor", "type": "protein", "source_ref": "S1.p2"},
                        {"entity_id": "N05", "label": "S6K1", "type": "protein", "group": "Cytoplasm", "badge": "P", "source_ref": "S1.p3"},
                    ],
                    "relationships": [
                        {"rel_id": "C01", "from": "N_COMP", "to": "N03", "rel_type": "containment", "direction": "A--B", "source_ref": "S1.p2"},
                        {"rel_id": "C02", "from": "N_COMP", "to": "N04", "rel_type": "containment", "direction": "A--B", "source_ref": "S1.p2"},
                        {"rel_id": "R01", "from": "N01", "to": "N02", "rel_type": "activation", "direction": "A->B", "label": "activates", "source_ref": "S1.p1"},
                        {"rel_id": "R02", "from": "N02", "to": "N_COMP", "rel_type": "activation", "direction": "A->B", "label": "activates", "source_ref": "S1.p2"},
                        {"rel_id": "R03", "from": "N_COMP", "to": "N02", "rel_type": "inhibition", "direction": "A-|B", "label": "feedback", "source_ref": "S1.p2"},
                        {"rel_id": "R04", "from": "N_COMP", "to": "N05", "rel_type": "activation", "direction": "A->B", "label": "phosphorylates", "source_ref": "S1.p3"},
                        {"rel_id": "R05", "from": "N05", "to": "N01", "rel_type": "inhibition", "direction": "A-|B", "label": "S6K1 feedback", "source_ref": "S1.p3"},
                    ],
                    "legend_mapping": [
                        {"legend_id": "L1", "label": "Activation", "color": "#2563eb", "shape": "arrow", "data_key": "activation"},
                        {"legend_id": "L2", "label": "Inhibition", "color": "#dc2626", "shape": "blunt", "data_key": "inhibition"},
                    ],
                },
            }), encoding="utf-8")
            subprocess.run([sys.executable, str(SCRIPTS / "build_svg.py"), "--result", str(res_path), "-o", str(svg_path)], check=True)
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            ids = {el.attrib.get("id") for el in root.iter() if el.attrib.get("id")}
            self.assertIn("node-N_COMP", ids)
            self.assertIn("node-N03", ids)
            self.assertIn("legend", ids)

    def test_matplotlib_editable_chart_and_edge_style_edit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            res_path = d / "chart_result.json"
            svg_path = d / "chart.svg"
            res_path.write_text(json.dumps({
                "case_id": "chart_case",
                "status": "success",
                "result": {
                    "task_type": "scientific_diagram",
                    "diagram_type": "chart",
                    "title": "Viability\x00\x1f Assay",
                    "chart": {
                        "chart_type": "bar",
                        "show_values": True,
                        "x_axis": {"label": "Group", "categories": ["Ctrl", "Drug"]},
                        "y_axis": {"label": "Viability", "unit": "%"},
                        "series": [
                            {"series_id": "S1", "label": "24h", "values": [100.0, 48.2], "errors": [3.0, 2.5], "color": "#3a6ea5", "source_ref": "T1.col2"}
                        ],
                        "annotations": [{"from_idx": 0, "to_idx": 1, "label": "***"}]
                    },
                },
            }), encoding="utf-8")
            subprocess.run([sys.executable, str(SCRIPTS / "build_chart.py"), "--result", str(res_path), "-o", str(svg_path)], check=True)
            root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
            texts = ["".join(el.itertext()).strip() for el in root.iter() if el.tag.endswith("text") and "".join(el.itertext()).strip()]
            self.assertGreaterEqual(len(texts), 8)

            # Test edit_svg --set-edge-style on an external SVG without #bar marker
            ext_svg = d / "ext.svg"
            edited_svg = d / "edited.svg"
            ext_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="120">'
                '<g id="node-A"><rect x="10" y="30" width="60" height="40" stroke="#000" fill="#fff"/><text id="label-A" x="40" y="55">A</text></g>'
                '<path id="edge-R1" d="M 70,50 L 180,50" stroke="#000"/>'
                '<text id="label-edge-R1" x="125" y="42">activates</text>'
                '</svg>',
                encoding="utf-8",
            )
            subprocess.run([
                sys.executable, str(SCRIPTS / "edit_svg.py"), str(ext_svg), "-o", str(edited_svg),
                "--set-edge-style", "R1=inhibition", "--relabel-edge", "R1=inhibits"
            ], check=True)
            ed_root = ET.fromstring(edited_svg.read_text(encoding="utf-8"))
            r1 = next(el for el in ed_root.iter() if el.attrib.get("id") == "edge-R1")
            self.assertEqual(r1.attrib.get("marker-end"), "url(#bar)")
            self.assertEqual(r1.attrib.get("stroke"), "#b91c1c")


    def test_biological_primitives_and_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            res_path = d / "bio.json"
            res_path.write_text(json.dumps({
                "case_id": "bio_primitives",
                "status": "success",
                "result": {
                    "task_type": "scientific_diagram",
                    "diagram_type": "editable_relationship_schematic",
                    "title": "JAK-STAT Pathway",
                    "entities": [
                        {"entity_id": "N1", "label": "IL-6", "type": "ligand", "group": "Extracellular", "source_ref": "S1.p1"},
                        {"entity_id": "N2", "label": "gp130", "type": "receptor", "role": "receptor", "group": "Plasma Membrane", "source_ref": "S1.p1"},
                        {"entity_id": "N3", "label": "STAT3", "type": "protein", "group": "Cytoplasm", "badge": "P", "source_ref": "S1.p2"},
                        {"entity_id": "N4", "label": "SOCS3 Gene", "type": "gene", "group": "Nucleus", "source_ref": "S1.p3"}
                    ],
                    "relationships": [
                        {"rel_id": "R1", "from": "N1", "to": "N2", "rel_type": "binding", "direction": "A--B", "label": "binds", "source_ref": "S1.p1"},
                        {"rel_id": "R2", "from": "N2", "to": "N3", "rel_type": "activation", "direction": "A->B", "label": "phosphorylates", "source_ref": "S1.p2"},
                        {"rel_id": "R3", "from": "N3", "to": "N4", "rel_type": "activation", "direction": "A->B", "label": "translocates", "source_ref": "S1.p3"}
                    ],
                    "legend_mapping": []
                },
                "sources": [{"source_id": "S1", "path": "paper.txt", "kind": "text"}],
                "evidence": [],
                "uncertainty": {"reported": [], "inferred": [], "missing": [], "conflicts": []}
            }), encoding="utf-8")
            out_dir = d / "out"
            subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(res_path),
                "--out-dir", str(out_dir), "--name", "jak_stat", "--dpi", "150"
            ], check=True)
            svg_txt = (out_dir / "jak_stat.svg").read_text(encoding="utf-8")
            # Phospholipid bilayer beads + TSS bent arrow + nuclear double envelope
            self.assertGreater(svg_txt.count('<circle '), 10)
            self.assertIn('marker-end="url(#arrow)"', svg_txt)
            self.assertTrue((out_dir / "jak_stat.png").stat().st_size > 1000)
            self.assertTrue((out_dir / "jak_stat.pdf").stat().st_size > 1000)

    def test_external_svg_spatial_semantic_edit_without_ids(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            ext_svg = d / "illustrator_like.svg"
            edited = d / "illustrator_edited.svg"
            ext_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200">'
                '<g transform="translate(20,20)">'
                '<rect x="10" y="10" width="120" height="50" style="fill:#ffffff;stroke:#333333;stroke-width:2"/>'
                '<text x="70" y="40" text-anchor="middle">AKT1</text>'
                '</g>'
                '<rect x="200" y="30" width="120" height="50" fill="#eef" stroke="#222"/>'
                '<text x="260" y="60" text-anchor="middle">mTOR</text>'
                '</svg>',
                encoding="utf-8",
            )
            subprocess.run([
                sys.executable, str(SCRIPTS / "edit_svg.py"), str(ext_svg), "-o", str(edited),
                "--rename-node", "AKT1=p-AKT1 (S473)",
                "--fill-node", "AKT1=#fde68a",
                "--recolor-node", "mTOR=#b91c1c"
            ], check=True)
            txt = edited.read_text(encoding="utf-8")
            self.assertIn("p-AKT1 (S473)", txt)
            self.assertIn("fill:#fde68a", txt)
            self.assertIn('stroke="#b91c1c"', txt)

    def test_pdf_vector_topology_extraction(self) -> None:
        try:
            from reportlab.pdfgen import canvas
        except ImportError:
            self.skipTest("reportlab not installed")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            pdf_p = d / "paper.pdf"
            c = canvas.Canvas(str(pdf_p), pagesize=(595, 842))
            c.rect(80, 620, 120, 50)
            c.drawString(110, 640, "RAS")
            c.line(200, 645, 280, 645)
            c.rect(280, 620, 120, 50)
            c.drawString(310, 640, "RAF")
            c.drawString(80, 580, "Figure 1: RAS-RAF signaling cascade.")
            c.save()
            ext_out = d / "ext"
            subprocess.run([
                sys.executable, str(SCRIPTS / "extract_sources.py"),
                "--input", str(pdf_p), "-o", str(ext_out), "--dpi", "120"
            ], check=True)
            topo_p = ext_out / "figures" / "fig_1_p1_topology.json"
            self.assertTrue(topo_p.exists())
            topo = json.loads(topo_p.read_text(encoding="utf-8"))
            words = [w["text"] for w in topo["labels"]]
            self.assertIn("RAS", words)
            self.assertIn("RAF", words)
            self.assertGreaterEqual(topo["vector_counts"]["rects"], 2)

if __name__ == "__main__":
    unittest.main()
