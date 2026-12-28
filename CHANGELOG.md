# Changelog

## 1.1.0

- Original Python scheduler stays default; optimized Python and local Rust
  schedulers are explicit opt-in choices.
- Preserves the validated input caps, deterministic scheduling and output
  schema; release metadata updated to 1.1.0.
- Rust mode uses a local, bounded synchronous library with invalid-result checks.
  No automatic library downloads, compilation or silent fallback.
- Refreshed synthetic bilingual PDF, HTML and screenshot previews.
- Cross-platform native, report, CLI/API and regression checks; default Docker
  remains Python-only. See [scheduler guide](docs/SCHEDULER.md).

## 1.0.0

Initial public offline lab.
