import xml.etree.ElementTree as ET
import importlib.util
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


    def test_semantic_direction_red_team(self):
        good = json.loads(self.rp.read_text(encoding="utf-8"))
        good["result"]["relationships"][0]["rel_type"] = "binding"
        good["result"]["relationships"][0]["direction"] = "A--B"
        good_path = self.d / "good_semantics.json"
        good_path.write_text(json.dumps(good), encoding="utf-8")
        self.run_script("validate_result.py", good_path)

        bad_binding = json.loads(self.rp.read_text(encoding="utf-8"))
        bad_binding["result"]["relationships"][0]["direction"] = "A->B"
        bad_binding_path = self.d / "bad_binding.json"
        bad_binding_path.write_text(json.dumps(bad_binding), encoding="utf-8")
        self.run_script("validate_result.py", bad_binding_path, expected=1)

        bad_stream = json.loads(self.rp.read_text(encoding="utf-8"))
        bad_stream["result"]["relationships"][0]["rel_type"] = "recycle"
        bad_stream["result"]["relationships"][0]["direction"] = "A--B"
        bad_stream_path = self.d / "bad_stream.json"
        bad_stream_path.write_text(json.dumps(bad_stream), encoding="utf-8")
        self.run_script("validate_result.py", bad_stream_path, expected=1)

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
            self.skipTest("reportlab not installed; PDF topology test requires it")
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


    def test_top_to_bottom_biological_cascade_and_typed_primitives(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            svg_p = d / "out" / "cascade.svg"
            res_p = d / "cascade.json"
            res_p.write_text(json.dumps({
                "case_id": "t2b_bio_cascade",
                "status": "success",
                "result": {
                    "task_type": "scientific_diagram",
                    "diagram_type": "editable_relationship_schematic",
                    "title": "RTK-PI3K-mTORC1 Signaling & Transcriptional Feedback",
                    "entities": [
                        {"entity_id": "L1", "label": "EGF", "type": "ligand", "group": "Extracellular", "source_ref": "S1.p1"},
                        {"entity_id": "D1", "label": "Gefitinib", "type": "drug", "group": "Extracellular", "source_ref": "S1.p1"},
                        {"entity_id": "R1", "label": "EGFR", "type": "receptor", "role": "receptor", "group": "Plasma Membrane", "badge": "P", "source_ref": "S1.p1"},
                        {"entity_id": "K1", "label": "PI3K", "type": "kinase", "group": "Cytoplasm", "source_ref": "S1.p2"},
                        {"entity_id": "M1", "label": "PIP3", "type": "metabolite", "group": "Cytoplasm", "source_ref": "S1.p2"},
                        {"entity_id": "K2", "label": "AKT", "type": "kinase", "group": "Cytoplasm", "badge": "P", "source_ref": "S1.p2"},
                        {"entity_id": "C1", "label": "mTORC1", "type": "complex", "group": "Cytoplasm", "source_ref": "S1.p2"},
                        {"entity_id": "C1a", "label": "mTOR", "type": "protein", "source_ref": "S1.p2"},
                        {"entity_id": "C1b", "label": "Raptor", "type": "protein", "source_ref": "S1.p2"},
                        {"entity_id": "G1", "label": "FOXO3 Promoter", "type": "promoter", "group": "Nucleus", "source_ref": "S1.p3"},
                        {"entity_id": "T1", "label": "DUSP6 mRNA", "type": "mrna", "group": "Nucleus", "source_ref": "S1.p3"},
                        {"entity_id": "P1", "label": "Cell Proliferation", "type": "phenotype", "group": "Nucleus", "source_ref": "S1.p3"}
                    ],
                    "relationships": [
                        {"rel_id": "E1", "from": "L1", "to": "R1", "rel_type": "binding", "direction": "A--B", "label": "binds", "source_ref": "S1.p1"},
                        {"rel_id": "E2", "from": "D1", "to": "R1", "rel_type": "inhibition", "direction": "A-|B", "label": "blocks", "source_ref": "S1.p1"},
                        {"rel_id": "E3", "from": "R1", "to": "K1", "rel_type": "activation", "direction": "A->B", "label": "recruits", "source_ref": "S1.p2"},
                        {"rel_id": "E4", "from": "K1", "to": "M1", "rel_type": "catalysis", "direction": "A->B", "label": "generates", "source_ref": "S1.p2"},
                        {"rel_id": "E5", "from": "M1", "to": "K2", "rel_type": "phosphorylation", "direction": "A->B", "label": "+P", "source_ref": "S1.p2"},
                        {"rel_id": "E6", "from": "K2", "to": "C1", "rel_type": "activation", "direction": "A->B", "label": "activates", "source_ref": "S1.p2"},
                        {"rel_id": "C_a", "from": "C1", "to": "C1a", "rel_type": "containment", "direction": "A--B", "source_ref": "S1.p2"},
                        {"rel_id": "C_b", "from": "C1", "to": "C1b", "rel_type": "containment", "direction": "A--B", "source_ref": "S1.p2"},
                        {"rel_id": "E7", "from": "C1", "to": "G1", "rel_type": "translocation", "direction": "A->B", "label": "nuclear signal", "source_ref": "S1.p3"},
                        {"rel_id": "E8", "from": "G1", "to": "T1", "rel_type": "transcription", "direction": "A->B", "label": "transcribes", "source_ref": "S1.p3"},
                        {"rel_id": "E9", "from": "T1", "to": "P1", "rel_type": "activation", "direction": "A->B", "label": "promotes", "source_ref": "S1.p3"},
                        {"rel_id": "E10", "from": "T1", "to": "K2", "rel_type": "degradation", "direction": "A-|B", "label": "feedback", "source_ref": "S1.p3"}
                    ],
                    "layout": {"hierarchy": ["Extracellular", "Plasma Membrane", "Cytoplasm", "Nucleus"], "direction_flow": "top_to_bottom"},
                    "legend_mapping": [
                        {"legend_id": "LG1", "label": "Activation / Catalysis", "color": "#1e293b", "shape": "arrow", "data_key": "activation"},
                        {"legend_id": "LG2", "label": "Inhibition / Degradation", "color": "#b91c1c", "shape": "blunt", "data_key": "inhibition"}
                    ],
                    "source_files": [{"path": str(svg_p), "format": "svg", "editable": True}]
                },
                "sources": [{"source_id": "S1", "path": "paper.txt", "kind": "text"}],
                "evidence": [],
                "uncertainty": {"reported": [], "inferred": [], "missing": [], "conflicts": []}
            }), encoding="utf-8")
            subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(res_p),
                "--out-dir", str(d / "out"), "--name", "cascade", "--dpi", "150"
            ], check=True)
            txt = svg_p.read_text(encoding="utf-8")
            self.assertIn("node-C1", txt)
            self.assertIn('id="edge-E7"', txt)
            self.assertTrue((d / "out" / "cascade.png").stat().st_size > 2000)


    def test_nomenclature_data_encoding_and_inferred_edges(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            res_p = d / "enc.json"
            svg_p = d / "enc.svg"
            res_p.write_text(json.dumps({
                "case_id": "v14_encoding",
                "status": "success",
                "result": {
                    "task_type": "scientific_diagram",
                    "diagram_type": "editable_relationship_schematic",
                    "title": "Nomenclature & Data Encoding",
                    "entities": [
                        {"entity_id": "E1", "label": "TP53", "type": "protein", "group": "Cytoplasm", "badge": "Ub", "size_scale": 1.25, "fill": "#fee2e2", "species": "Homo sapiens", "synonyms": ["p53"], "source_ref": "S1.p1"},
                        {"entity_id": "E2", "label": "CDKN1A", "type": "gene", "group": "Nucleus", "species": "Homo sapiens", "source_ref": "S1.p2"},
                        {"entity_id": "E3", "label": "p21 mRNA", "type": "mrna", "group": "Nucleus", "source_ref": "S1.p2"}
                    ],
                    "relationships": [
                        {"rel_id": "R1", "from": "E1", "to": "E2", "rel_type": "transcription", "direction": "A->B", "stroke_width": 3.0, "label": "activates", "source_ref": "S1.p2", "origin": "reported"},
                        {"rel_id": "R2", "from": "E2", "to": "E3", "rel_type": "expression", "direction": "A->B", "label": "proposed", "source_ref": "S1.p2", "origin": "inferred", "evidence_strength": "proposed"}
                    ],
                    "legend_mapping": [
                        {"legend_id": "L1", "label": "Demonstrated (high conf.)", "color": "#1e293b", "shape": "arrow", "stroke_width": 3.0},
                        {"legend_id": "L2", "label": "Proposed / inferred", "color": "#1e293b", "shape": "dashed_arrow", "stroke_width": 1.7}
                    ]
                },
                "sources": [{"source_id": "S1", "path": "paper.txt", "kind": "text"}],
                "evidence": [],
                "uncertainty": {"reported": [], "inferred": ["R2"], "missing": [], "conflicts": []}
            }), encoding="utf-8")
            subprocess.run([sys.executable, str(SCRIPTS / "build_svg.py"), "--result", str(res_p), "-o", str(svg_p)], check=True)
            txt = svg_p.read_text(encoding="utf-8")
            self.assertIn('data-species="Homo sapiens"', txt)
            self.assertIn('data-synonyms="p53"', txt)
            self.assertIn('stroke-width="3.00"', txt)
            self.assertIn('stroke-opacity="0.78"', txt)
            self.assertIn('id="label-E2" x="', txt)
            # Gene E2 is italic, protein E1 is not
            e2_line = next(ln for ln in txt.splitlines() if 'id="label-E2"' in ln)
            e1_line = next(ln for ln in txt.splitlines() if 'id="label-E1"' in ln)
            self.assertIn('font-style="italic"', e2_line)
            self.assertNotIn('font-style="italic"', e1_line)

            # Validate nomenclature warning on gene with protein PTM badge
            bad_p = d / "bad_nomen.json"
            bad_obj = json.loads(res_p.read_text(encoding="utf-8"))
            bad_obj["result"]["entities"][1]["badge"] = "P"
            bad_p.write_text(json.dumps(bad_obj), encoding="utf-8")
            vp = subprocess.run([sys.executable, str(SCRIPTS / "validate_result.py"), str(bad_p)], capture_output=True, text=True)
            self.assertEqual(vp.returncode, 0)
            self.assertIn("混淆了基因与蛋白", vp.stdout)


    def test_apparatus_pid_and_phased_technical_roadmap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # 1. Experimental Apparatus + Material/Gas/Energy/Recycle/Waste Flowsheet (CJK + English)
            app_json = d / "apparatus.json"
            app_svg = d / "out1" / "apparatus.svg"
            app_json.write_text(json.dumps({
                "case_id": "apparatus_pid_case",
                "status": "success",
                "result": {
                    "task_type": "scientific_diagram",
                    "diagram_type": "editable_relationship_schematic",
                    "title": "连续流催化加氢实验装置与物料流向图",
                    "entities": [
                        {"entity_id": "T1", "label": "原料液储罐", "type": "tank", "group": "进料单元 Feed", "source_ref": "S1.p1"},
                        {"entity_id": "P1", "label": "高压计量泵", "type": "pump", "group": "进料单元 Feed", "badge": "P-101", "source_ref": "S1.p1"},
                        {"entity_id": "V1", "label": "质量流量计", "type": "mfc", "group": "进料单元 Feed", "badge": "50 mL/min", "source_ref": "S1.p1"},
                        {"entity_id": "MOD", "label": "反应控温模块", "type": "module", "group": "反应单元 Reaction", "source_ref": "S1.p2"},
                        {"entity_id": "R1", "label": "固定床反应器", "type": "reactor", "badge": "350°C", "source_ref": "S1.p2"},
                        {"entity_id": "S1", "label": "热电偶传感器", "type": "sensor", "badge": "TI-01", "source_ref": "S1.p2"},
                        {"entity_id": "C1", "label": "列管冷凝器", "type": "condenser", "group": "分离回收 Separation", "source_ref": "S1.p3"},
                        {"entity_id": "OUT1", "label": "目标产物罐", "type": "deliverable", "group": "分离回收 Separation", "source_ref": "S1.p3"},
                        {"entity_id": "W1", "label": "尾气吸收塔", "type": "waste", "group": "分离回收 Separation", "source_ref": "S1.p3"}
                    ],
                    "relationships": [
                        {"rel_id": "F1", "from": "T1", "to": "P1", "rel_type": "feed", "direction": "A->B", "label": "液相进料", "source_ref": "S1.p1"},
                        {"rel_id": "F2", "from": "P1", "to": "R1", "rel_type": "material", "direction": "A->B", "label": "2.5 MPa", "source_ref": "S1.p1"},
                        {"rel_id": "F3", "from": "V1", "to": "R1", "rel_type": "gas", "direction": "A->B", "label": "H2 气体", "source_ref": "S1.p1"},
                        {"rel_id": "C_1", "from": "MOD", "to": "R1", "rel_type": "containment", "direction": "A--B", "source_ref": "S1.p2"},
                        {"rel_id": "C_2", "from": "MOD", "to": "S1", "rel_type": "containment", "direction": "A--B", "source_ref": "S1.p2"},
                        {"rel_id": "SIG1", "from": "S1", "to": "V1", "rel_type": "signal", "direction": "A->B", "label": "PID 温控", "source_ref": "S1.p2"},
                        {"rel_id": "F4", "from": "R1", "to": "C1", "rel_type": "material", "direction": "A->B", "label": "反应流出物", "source_ref": "S1.p3"},
                        {"rel_id": "F5", "from": "C1", "to": "OUT1", "rel_type": "product", "direction": "A->B", "label": "冷凝产物", "source_ref": "S1.p3"},
                        {"rel_id": "F6", "from": "C1", "to": "W1", "rel_type": "waste", "direction": "A->B", "label": "未凝尾气", "source_ref": "S1.p3"},
                        {"rel_id": "REC1", "from": "C1", "to": "P1", "rel_type": "recycle", "direction": "A->B", "label": "未反应回流", "source_ref": "S1.p3"}
                    ],
                    "layout": {"hierarchy": ["进料单元 Feed", "反应单元 Reaction", "分离回收 Separation"], "direction_flow": "left_to_right"},
                    "legend_mapping": [
                        {"legend_id": "L1", "label": "液相物料", "color": "#1d4ed8", "shape": "arrow", "data_key": "material"},
                        {"legend_id": "L2", "label": "H2 气路", "color": "#0284c7", "shape": "dashed_arrow", "data_key": "gas"},
                        {"legend_id": "L3", "label": "回流循环", "color": "#0f766e", "shape": "dashed_arrow", "data_key": "recycle"},
                        {"legend_id": "L4", "label": "尾气排放", "color": "#b45309", "shape": "dashed_arrow", "data_key": "waste"}
                    ],
                    "source_files": [{"path": str(app_svg), "format": "svg", "editable": True}]
                },
                "sources": [{"source_id": "S1", "path": "methods.txt", "kind": "text"}],
                "evidence": [],
                "uncertainty": {"reported": [], "inferred": [], "missing": [], "conflicts": []}
            }, ensure_ascii=False), encoding="utf-8")
            subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(app_json),
                "--out-dir", str(d / "out1"), "--name", "apparatus", "--dpi", "150"
            ], check=True)
            txt = app_svg.read_text(encoding="utf-8")
            self.assertIn("Noto Sans CJK SC", txt)
            self.assertIn("连续流催化加氢实验装置与物料流向图", txt)
            self.assertTrue((d / "out1" / "apparatus.png").stat().st_size > 2000)

            # 2. Phased Technical Roadmap with step_num continuity & orphan detection
            rm_json = d / "roadmap.json"
            rm_svg = d / "out2" / "roadmap.svg"
            rm_json.write_text(json.dumps({
                "case_id": "roadmap_case",
                "status": "success",
                "result": {
                    "task_type": "scientific_diagram",
                    "diagram_type": "editable_relationship_schematic",
                    "title": "分阶段技术路线图",
                    "entities": [
                        {"entity_id": "S1", "label": "文献调研与方案定型", "type": "step", "step_num": "1", "group": "Phase 1: 设计", "source_ref": "S1.p1"},
                        {"entity_id": "S2", "label": "反应单元加工装配", "type": "step", "step_num": "2", "group": "Phase 2: 搭建", "source_ref": "S1.p2"},
                        {"entity_id": "D1", "label": "气密性与耐压测试", "type": "decision", "step_num": "3", "group": "Phase 2: 搭建", "source_ref": "S1.p2"},
                        {"entity_id": "M1", "label": "连续稳定运行 100h", "type": "milestone", "step_num": "4", "group": "Phase 3: 验证", "source_ref": "S1.p3"}
                    ],
                    "relationships": [
                        {"rel_id": "R1", "from": "S1", "to": "S2", "rel_type": "sequence", "direction": "A->B", "label": "图纸冻结", "source_ref": "S1.p1"},
                        {"rel_id": "R2", "from": "S2", "to": "D1", "rel_type": "sequence", "direction": "A->B", "label": "检漏", "source_ref": "S1.p2"},
                        {"rel_id": "R3", "from": "D1", "to": "S2", "rel_type": "feedback", "direction": "A->B", "label": "未通过返修", "source_ref": "S1.p2"},
                        {"rel_id": "R4", "from": "D1", "to": "M1", "rel_type": "sequence", "direction": "A->B", "label": "通过", "source_ref": "S1.p3"}
                    ],
                    "layout": {"hierarchy": ["Phase 1: 设计", "Phase 2: 搭建", "Phase 3: 验证"], "direction_flow": "left_to_right"},
                    "legend_mapping": [],
                    "source_files": [{"path": str(rm_svg), "format": "svg", "editable": True}]
                },
                "sources": [{"source_id": "S1", "path": "route.txt", "kind": "text"}],
                "evidence": [],
                "uncertainty": {"reported": [], "inferred": [], "missing": [], "conflicts": []}
            }, ensure_ascii=False), encoding="utf-8")
            subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(rm_json),
                "--out-dir", str(d / "out2"), "--name", "roadmap", "--dpi", "150"
            ], check=True)
            self.assertIn('id="step-S1"', rm_svg.read_text(encoding="utf-8"))

            # Verify step_num gap warning
            gap_obj = json.loads(rm_json.read_text(encoding="utf-8"))
            gap_obj["result"]["entities"][3]["step_num"] = "5"
            gap_p = d / "gap.json"
            gap_p.write_text(json.dumps(gap_obj), encoding="utf-8")
            vp = subprocess.run([sys.executable, str(SCRIPTS / "validate_result.py"), str(gap_p)], capture_output=True, text=True)
            self.assertIn("缺少 step_num: [4]", vp.stdout)


    def test_v3_apparatus_no_nucleus_misclassification_and_pixel_qa(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            res_p = d / "app.json"
            res_p.write_text(json.dumps({
                "case_id": "v3_app_reg",
                "status": "success",
                "result": {
                    "task_type": "scientific_diagram",
                    "diagram_type": "relationship_schematic",
                    "title": "反应核心单元测试",
                    "entities": [
                        {"entity_id": "N1", "label": "质量流量控制器 MFC-01", "type": "mfc", "group": "反应核心单元", "badge": "50 sccm", "step_num": "1", "source_ref": "S1.¶1", "origin": "reported"},
                        {"entity_id": "N2", "label": "固定床反应器 R-01", "type": "reactor", "group": "反应核心单元", "badge": "350°C / 2.5 MPa", "step_num": "2", "source_ref": "S1.¶2", "origin": "reported"},
                    ],
                    "relationships": [
                        {"rel_id": "R1", "from": "N1", "to": "N2", "rel_type": "gas", "direction": "A->B", "label": "H2", "source_ref": "S1.¶1", "origin": "reported"},
                    ],
                    "legend_mapping": [
                        {"legend_id": "L1", "label": "气体流", "color": "#0284c7", "shape": "dashed_arrow"},
                        {"legend_id": "L2", "label": "物料流", "color": "#1d4ed8", "shape": "arrow"},
                    ],
                },
            }, ensure_ascii=False), encoding="utf-8")
            out_dir = d / "out"
            subprocess.run([
                sys.executable, str(SCRIPTS / "run_pipeline.py"),
                "--mode", "build", "--result", str(res_p),
                "--out-dir", str(out_dir), "--name", "app", "--dpi", "150"
            ], check=True)
            svg_text = (out_dir / "app.svg").read_text(encoding="utf-8")
            # Ensure "反应核心单元" did NOT trigger double-membrane nucleus dashed 10,4 envelope
            self.assertNotIn('stroke-dasharray="10,4"', svg_text)
            # Ensure manifest was auto-recorded
            final = json.loads(res_p.read_text(encoding="utf-8"))
            self.assertTrue(final["result"].get("source_files"))
            self.assertTrue(final["result"].get("export_files"))

            # Verify OpenCV pixel_qa in export_diagram.py
            rep_p = d / "exp_rep.json"
            subprocess.run([
                sys.executable, str(SCRIPTS / "export_diagram.py"),
                str(out_dir / "app.svg"), "--png", str(out_dir / "app.png"),
                "--dpi", "150", "-o", str(rep_p)
            ], check=True)
            rep = json.loads(rep_p.read_text(encoding="utf-8"))
            px_qa = rep["png"].get("pixel_qa")
            if importlib.util.find_spec("cv2") is None:
                self.skipTest("OpenCV (cv2) not installed; pixel_qa degrades to None")
            self.assertIsNotNone(px_qa)
            self.assertFalse(px_qa["blank_canvas"])
            self.assertFalse(px_qa["edge_clipped"])


if __name__ == "__main__":
    unittest.main()
