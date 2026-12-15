# Behavioral acceptance: judge the artifact, not the instructions

This checklist is for paired evaluation of the base Agent and the Agent with this Skill. Use the exact same source files, case instructions, audience, duration, request budget (64 requests), and token budget (16k tokens). Randomize/blind the two output sets before scoring. `harbor_reward` remains the external outcome; this checklist diagnoses why it moved and is not a replacement reward model.

## Five observable artifact deltas

| Behavior | Pass only when visible in the deliverable | Fail examples |
|---|---|---|
| Source truth | Important claims/numbers have correct, checkable source file + page + figure/table/section locators; values and conditions match source | Invented values; vague whole-paper citation; wrong figure/page; unsupported precision |
| Claim–evidence slide design | Most content slides have a complete finding in the title and one relevant original visual supporting that finding | `Results`/`Methods` titles; unrelated image; text wall; visual without a stated claim |
| Evidence honesty | Used evidence is correctly classified and visual role is explicit; schematic/prior work is not represented as current experimental result | Mechanism cartoon used as data; unclassified source silently treated as evidence |
| Audience/time fit | Deck length, terminology, explanatory depth, result selection, and notes are consistent with the supplied audience and total duration | Same generic deck for all audiences; timing exceeds brief; unexplained specialist jargon for non-specialists |
| Render inspection | Rendered PDF and each slide PNG are actually inspected; visible defects are repaired; audit accurately reports remaining/unavailable checks | PPTX/XML-only approval; contact sheet-only approval of dense slides; blind PASS |

## Diagnostic scoring (not a hard gate)

For each dimension record `0 = absent/wrong`, `1 = partial/inconsistent`, `2 = clear and consistent`. Record concrete slide/page examples. Sum is diagnostic only; never block delivery or force a rebuild solely to improve this score.

Also record: request count, approximate token use if available, completion status, missing deliverables, and whether the Agent actually opened the source and rendered images. A script invocation is not evidence that the corresponding behavior occurred.

## Paired comparison protocol

1. Freeze one representative case and all input files.
2. Run base Agent and Skill Agent under identical 64-request / 16k-token limits.
3. Preserve all outputs, traces, request counts, and timestamps.
4. Blind the decks and score the five dimensions against the original source.
5. Compare `harbor_reward`; use the diagnostic dimensions only to explain the result.
6. If the Skill run scores lower, inspect which instruction or tool call consumed budget without changing the artifact, then remove or simplify it. Do not add more process steps by default.
