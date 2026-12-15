# Academic Presentation Template Adaptation (`v8`)

Deterministic, Build-First skill for adapting academic presentations and research material into a supplied editable `.pptx`/`.potx` template. Shared slide-master, slide-layout, and theme part bytes are preserved and audited.

## Quick Verification

The bundled self-test is an auxiliary regression check only; it does not replace independent red-team validation or rendered-slide inspection.

```bash
python3 scripts/self_test.py
```

Independent release validation (does not import or execute the self-test):

```bash
python3 tests/release_redteam.py /path/to/extracted/skill /path/to/artifacts
```

See `tests/REDTEAM_REPORT.md` for scope and evidence boundaries.
