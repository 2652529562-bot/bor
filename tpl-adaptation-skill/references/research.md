# Design Rationale & Open-Source Synthesis (`v8`)

`tpl-adaptation-skill-v8` synthesizes five architectural patterns from leading open-source PowerPoint template projects into a zero-dependency (`lxml` + `zipfile`) engine:

1. **Contract-Driven Template Parsing & Slot Filling** ([`CxyZyr/PPTX-Template-Skills`](https://github.com/CxyZyr/PPTX-Template-Skills)): Inspects template layouts, inherited placeholder bounds, and theme tokens first (`adapter.py inspect`), then populates slots while preserving template geometry, theme colors, and run styles.
2. **Slide-Master Layout Instantiation** ([`tristan-mcinnis/pptx-from-layouts-skill`](https://github.com/tristan-mcinnis/pptx-from-layouts-skill)): Instantiates slides directly from the template's real `slideLayout` / `slideMaster` / `theme` parts instead of overlaying boxes on blank slides.
3. **Rich Native OOXML Adaptation** ([`hugohe3/ppt-master`](https://github.com/hugohe3/ppt-master)): Supports `**bold**` inline runs, CJK-aware `<a:normAutofit/>` textboxes, styled tables, data-bound `column`/`bar`/`line`/`stacked_column`/`stacked_bar`/`scatter` charts with embedded `.xlsx`, and speaker notes.
4. **Agent-Safe Structure & OPC Preservation** ([`paper-instruments/paper-pptx`](https://github.com/paper-instruments/paper-pptx) & [`jiadizhunine/deepPPT`](https://github.com/jiadizhunine/deepPPT)): Guarantees 100% byte-identical `slideMasters/`, `slideLayouts/`, and `theme/` parts, follows `p:sldIdLst` deck order, resolves OPC relationships cleanly, and auto-injects `notesMaster` when missing.
5. **Non-Visual + Visual Dual Audit** ([`celestial-micha/paper2ppt`](https://github.com/celestial-micha/paper2ppt)): Combines pure-OOXML geometry checks (`p:sp`, `p:pic`, `p:graphicFrame` with inherited bounds), OpenCV pixel/clipping QA, and `pdftotext` text-presence verification without requiring `python-pptx`.


These references motivate implementation choices; they are not evidence that the Skill has been validated against the referenced projects or against real research papers. Release validation is reported separately.
