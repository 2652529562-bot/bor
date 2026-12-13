# Minimal synthetic example

The runnable end-to-end example is `scripts/self_test.py` (creates a synthetic paper, a 16:9 starting deck, a 4:3 target template, and runs the full adapt → render → verify pipeline). Run:

```bash
python3 scripts/self_test.py
```

## Minimal `plan.json` shape

```json
{
  "case_id": "example_case",
  "source_deck": "/app/work/starting.pptx",
  "template": "/app/work/template.pptx",
  "pages": [
    {
      "page_id": "P1",
      "claim": "效率从 71.2% 提升到 92.6%（n=5）",
      "layout": "Title and Content",
      "title_text": "结果",
      "body_text": "效率 92.6% vs 基线 71.2%（n=5）",
      "figure": {"source": "/app/work/cropped_fig1.png", "width_in": 5.5, "height_in": 3.2},
      "evidence": [{"source_id": "S1", "locator": "paper.pdf p1 Fig.1", "quote": "92.6% vs 71.2% baseline (n=5)"}],
      "speaking_seconds": 40,
      "notes": "讲解图 1 的对照与 n=5 的 caveat"
    }
  ],
  "evidence_map": {"S1": "paper.pdf p1 Figure 1"}
}
```

Then adapt and render in one command:

```bash
python3 scripts/run_pipeline.py --plan /app/work/plan.json --out-dir /app/output --case /input/case.json --dpi 120
```

The delivered `adapted.pptx`, `preview/adapted.pdf`, `preview/contact_sheet.png`, `template-fidelity.json`, `render-audit.json`, and `result.json` are all verified by `adapter.py verify` and `render_and_audit.py`.
