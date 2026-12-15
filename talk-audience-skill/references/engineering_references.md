# Engineering references reviewed for v8

Review date: 2026-12-15. The projects below were reviewed as design/engineering references. The v8 implementation adopts architectural ideas, not copied source files, unless a later change explicitly records the file-level attribution and applicable license.

| Project | Relevant design pattern | Adopted in this Skill | Boundary / caution |
|---|---|---|---|
| [Evidence Slides](https://github.com/MoSwwzc/evidence-slides) | Evidence ledger; source material separated from design references; narrative planning; slide-level citations; notes and visual verification | Explicit evidence kinds, page-level source ledger, assertion-evidence slide planning, speaker notes and final visual review | Its workflow is a host-Agent skill; scripts do not independently read/interpret a paper or call an LLM. No source code copied. |
| [AcademiSlide](https://github.com/nicolaslpf/academi_slide) | Stage artifacts, local-first pipeline, malformed-output repair, checkpoints/resume, benchmark corpus and multilingual handling | Intermediate artifacts, honest failure/warning states, repeatable synthetic regression and explicit paired-baseline protocol | The local 4B model strategy is not assumed to match this Skill's scientific reasoning needs. MIT license is visible in repository. |
| [Paper2Slides](https://github.com/baharayazi/Paper2Slides) | Figure-level extraction; caption + body-mention retrieval; TF-IDF candidate shortlist followed by schema-constrained judge; figure reuse control | Figure selection should combine caption, in-text mention and source page; selection is constrained to real source IDs/paths | The public repository currently shows 0 stars and no license file in its visible root; only workflow ideas are referenced, no code is copied. |
| [Academic-PPT-Skill](https://github.com/SHALINS428/Academic-PPT-Skill) | Structured plan/manifest, editable authoring source, local dependency bootstrap, render/overflow/font validation | Structured `slide_plan.json`, evidence map, editable native PPTX, rendered preview and validation report | MIT license shown in repository. The v8 OOXML implementation is independently maintained. |
| [Paper2Any](https://github.com/OpenDCAI/Paper2Any) | Modular paper-to-figure/diagram/slide workflow, editable Office outputs and artifact-oriented orchestration | Modular intake/build/render orchestration and explicit output contract | Apache-2.0 source snapshot is explicitly described by its maintainers as legacy; hosted Nexus Office capabilities are not attributed to the open-source snapshot. |

## Selection rationale

- The central quality gap is not slide rendering; it is **scientific provenance and narrative correctness**. Evidence Slides and Paper2Slides therefore influence the planning/evidence layer.
- Paper2Slides' caption/body-reference shortlist pattern is implemented here as dependency-free BM25 with a body-mention overlap signal and explicit figure-number boost; a vision-capable Agent remains the final judge.
- The central reliability gap is **stage failure hidden by a successful file save**. AcademiSlide and Academic-PPT-Skill influence intermediate artifacts, checkpoints, render validation and benchmark discipline.
- Paper2Any is useful for architecture breadth but is not treated as a current SOTA hosted implementation because the repository labels itself a legacy snapshot.
- The existing v8 OOXML engine is retained instead of replacing it with a new generator dependency. It already supports native objects and template-preserving edit mode; the higher-value work is stronger contracts and audits.

## Licensing discipline

A public repository is not automatically permission to copy code. This Skill uses the cited projects as engineering references. MIT/Apache licensing is recorded where visible; where a license was not confirmed in the reviewed repository view, no code is copied. Re-check upstream license files before any future code-level reuse.

## Existing repository synchronization

`GITHUB_URL.txt` identifies the intended public work directory. Before submission, verify that its public `VERSION.txt` matches this archive; the ZIP remains the authoritative artifact if repository synchronization is unavailable. No public repository state is assumed by the runtime scripts.
