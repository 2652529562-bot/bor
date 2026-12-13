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

if __name__ == "__main__":
    unittest.main()
