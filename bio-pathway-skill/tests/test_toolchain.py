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
                        {"rel_id": "E10", "from": "T1", "to": "K2", "rel_type": "degradation", "direction": "A->B", "label": "feedback", "source_ref": "S1.p3"}
                    ],
                    "layout": {"hierarchy": ["Extracellular", "Plasma Membrane", "Cytoplasm", "Nucleus"], "direction_flow": "top_to_bottom"},
                    "legend_mapping": [
                        {"legend_id": "LG1", "label": "Activation / Catalysis", "color": "#1e293b", "shape": "arrow", "data_key": "activation"},
                        {"legend_id": "LG2", "label": "Inhibition", "color": "#b91c1c", "shape": "blunt", "data_key": "inhibition"},
                        {"legend_id": "LG3", "label": "Degradation", "color": "#c2410c", "shape": "open_arrow", "data_key": "degradation"}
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
            self.assertIn('stroke-dasharray="6,3"', txt)
            self.assertIn('stroke-dasharray="4,2"', txt)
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


    def test_biological_audit_semantic_distinctions(self):
        audit_path = SCRIPTS / "validate_biology.py"
        payload = {
            "case_id": "biology-red-team",
            "sources": [{"source_id": "S1", "path": "paper.pdf", "kind": "pdf"}],
            "evidence": [
                {"evidence_id": "E1", "source_id": "S1", "claim": "A binds B", "anchor": "Fig. 1"},
                {"evidence_id": "E2", "source_id": "S1", "claim": "B is phosphorylated", "anchor": "Fig. 2"},
            ],
            "uncertainty": {"inferred": []},
            "result": {
                "entities": [
                    {"entity_id": "A", "label": "AKT1", "type": "protein", "source_ref": "S1.fig1", "evidence_refs": ["E1"]},
                    {"entity_id": "B", "label": "FOXO3", "type": "protein", "source_ref": "S1.fig1", "evidence_refs": ["E1"]},
                    {"entity_id": "C", "label": "FOXO3 gene", "type": "gene", "source_ref": "S1.fig2", "badge": "P"},
                ],
                "relationships": [
                    {"rel_id": "R1", "from": "A", "to": "B", "rel_type": "binding", "direction": "A->B", "source_ref": "S1.fig1", "evidence_refs": ["E1"]},
                    {"rel_id": "R2", "from": "A", "to": "B", "rel_type": "degradation", "direction": "A-|B", "source_ref": "S1.fig2", "requires_process_node": True},
                    {"rel_id": "R3", "from": "B", "to": "A", "rel_type": "activation", "direction": "A->B", "source_ref": "S1.fig2"},
                ],
            },
        }
        inp = self.d / "bio_audit.json"
        out = self.d / "bio_audit_report.json"
        inp.write_text(json.dumps(payload), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(audit_path), str(inp), "-o", str(out)],
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(out.read_text(encoding="utf-8"))
        codes = {x["code"] for x in report["findings"]}
        self.assertIn("NEUTRAL_RELATION_DIRECTION", codes)
        self.assertIn("PROCESS_NODE_REPRESENTATION", codes)
        self.assertIn("PTM_ON_NUCLEIC_ACID", codes)
        self.assertIn("SOURCE_ONLY_ANCHOR", codes)

    def test_svg_contains_sbgn_and_evidence_metadata(self):
        payload = json.loads(self.rp.read_text(encoding="utf-8"))
        payload["result"]["entities"][0]["evidence_refs"] = ["E1"]
        payload["result"]["relationships"][0]["evidence_refs"] = ["E1"]
        self.rp.write_text(json.dumps(payload), encoding="utf-8")
        svg = self.d / "semantic.svg"
        self.run_script("build_svg.py", "--result", self.rp, "-o", svg)
        txt = svg.read_text(encoding="utf-8")
        self.assertIn('data-sbgn-class="simple chemical"', txt)
        self.assertIn('data-evidence-refs="E1"', txt)

    def test_self_audit_findings_are_non_blocking(self):
        svg = self.d / "bad.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>', encoding="utf-8")
        proc = subprocess.run([sys.executable, str(SCRIPTS / "self_audit.py"),
                               "--result", self.rp, "--svg", svg],
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        missing = subprocess.run([sys.executable, str(SCRIPTS / "self_audit.py"),
                                  "--result", self.rp, "--svg", self.d / "missing.svg"],
                                 capture_output=True, text=True, timeout=20)
        self.assertEqual(missing.returncode, 0, missing.stdout + missing.stderr)

    def test_pipeline_keeps_artifacts_when_postbuild_validation_fails(self):
        payload = json.loads(self.rp.read_text(encoding="utf-8"))
        payload["result"]["relationships"] = [
            {"rel_id": "BAD1", "from": "N1", "to": "N2", "rel_type": "activation",
             "direction": "A-|B", "source_ref": "S1.¶1", "origin": "reported"}
        ]
        self.rp.write_text(json.dumps(payload), encoding="utf-8")
        out = self.d / "pipeline_out"
        proc = subprocess.run([
            sys.executable, str(SCRIPTS / "run_pipeline.py"),
            "--mode", "build", "--result", str(self.rp),
            "--out-dir", str(out), "--name", "kept", "--dpi", "100"
        ], capture_output=True, text=True, timeout=50)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue((out / "kept.svg").is_file())
        self.assertTrue((out / "kept.png").is_file())
        self.assertIn("Structural validation returned", proc.stdout + proc.stderr)

    def test_feedback_cycle_is_reported_not_deleted(self):
        payload = {
            "sources": [{"source_id":"S1","path":"x","kind":"text"}],
            "evidence": [{"evidence_id":"E1","source_id":"S1","claim":"A activates B","anchor":"p1"}],
            "uncertainty": {"inferred":[]},
            "result": {
                "entities": [
                    {"entity_id":"A","label":"A","type":"protein","source_ref":"S1.p1","evidence_refs":["E1"]},
                    {"entity_id":"B","label":"B","type":"protein","source_ref":"S1.p1","evidence_refs":["E1"]}
                ],
                "relationships": [
                    {"rel_id":"R1","from":"A","to":"B","rel_type":"activation","direction":"A->B","source_ref":"S1.p1"},
                    {"rel_id":"R2","from":"B","to":"A","rel_type":"activation","direction":"A->B","source_ref":"S1.p1"}
                ]
            }
        }
        inp=self.d/"cycle.json"; out=self.d/"cycle_audit.json"
        inp.write_text(json.dumps(payload),encoding="utf-8")
        proc=subprocess.run([sys.executable,str(SCRIPTS/"validate_biology.py"),str(inp),"-o",str(out)],
                            capture_output=True,text=True,timeout=20)
        self.assertEqual(proc.returncode,0,proc.stdout+proc.stderr)
        report=json.loads(out.read_text(encoding="utf-8"))
        codes={x["code"] for x in report["findings"]}
        if "GRAPH_DIAGNOSTICS_SKIPPED" in codes:
            self.skipTest("NetworkX not installed; graph diagnostics skipped")
        self.assertIn("FEEDBACK_CYCLES_PRESERVED", codes)


if __name__ == "__main__":
    unittest.main()
