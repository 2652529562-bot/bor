# Design Rationale & Open-Source Synthesis (`v3`)

`tpl-adaptation-skill-v3` integrates four architectural patterns from leading open-source PowerPoint template projects while removing blocking evidence-ledger overhead:

1. **Contract-Driven Template Parsing & Slot Filling** ([`CxyZyr/PPTX-Template-Skills`](https://github.com/CxyZyr/PPTX-Template-Skills)): Inspects template layouts and shape slots first (`adapter.py inspect`), then populates slots while preserving template geometry, theme colors, and run styles.
2. **Slide-Master Layout Instantiation** ([`tristan-mcinnis/pptx-from-layouts-skill`](https://github.com/tristan-mcinnis/pptx-from-layouts-skill)): Instantiates slides directly from the template's real `slideLayout` / `slideMaster` / `theme` parts instead of overlaying boxes on blank slides.
3. **Rich Native OOXML Adaptation** ([`hugohe3/ppt-master`](https://github.com/hugohe3/ppt-master)): Supports `**bold**` inline runs, `<a:normAutofit/>` textboxes, styled tables, data-bound `column`/`bar`/`line` charts with embedded `.xlsx`, and speaker notes.
4. **Agent-Safe Structure Preservation** ([`paper-instruments/paper-pptx`](https://github.com/paper-instruments/paper-pptx)): Guarantees 100% byte-identical `slideMasters/`, `slideLayouts/`, and `theme/` parts, with graceful handling of empty transferred slots and missing `notesMaster`.
