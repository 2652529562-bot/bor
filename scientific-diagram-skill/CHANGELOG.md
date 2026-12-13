# Changelog

## v10.0.0 — completion-first execution

- Reframed execution around the 900s / 64-request hard budget; plans for at most 36 requests and reserves capacity for retries.
- Added explicit time gates from input inventory through protected finalization.
- Added P0/P1/P2 priorities so optional export variants and cosmetic work cannot displace required artifacts.
- Requires an early contract-shaped result record and editable artifact checkpoint.
- Limits repeated tool retries and optional work; uses one verified fallback when a tool fails.
- Clarifies that `partial` is not automatically synonymous with timeout; official traces are needed to establish root cause.
- Retains v9 scientific graph, source-preservation, extraction, validation and export tooling.
