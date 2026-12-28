# Changelog

## 1.1.0

- Original Python scheduler stays default; optimized Python and local Rust
  schedulers are explicit opt-in choices.
- Preserves the validated input caps, deterministic scheduling and output
  schema; release metadata updated to 1.1.0.
- Rust mode uses a local, bounded synchronous library with invalid-result checks.
  No automatic library downloads, compilation or silent fallback.
- Cross-platform native, report, CLI/API and regression checks; default Docker
  remains Python-only. See [scheduler guide](docs/SCHEDULER.md).

## 1.0.0

Initial public offline lab. PDF previews and screenshots are historical v1.0.0;
HTML samples are updated to v1.1.0 and checked byte-for-byte.
