# QueueTwin scheduling prototype — 2026-12-29 HKT

Upstream: adrianckc/QueueTwin-Public, pinned commit
`19b443ad2182fc893e8d5db1fa103760c13678d2` (engine Git blob
`931a577e227a5223476fe94727baed491425fefb`). All 60 baseline files were independently
fetched and their Git object SHA-1 verified before testing. This is a source-only experimental branch, not a main-branch merge, release,
installation, or production deployment. Existing upstream license and notices are included, unchanged.

## Recommendation

**Do not replace the existing default.** The optional Rust scheduler is materially
faster (1.72–2.02x full analysis) but saves only ~2 ms for the example and ~168 ms
at the maximum validated workload. Use the optimized Python backend when a
portable no-compiler improvement is desirable, and evaluate Rust for repeated
large scenario analysis. Build and verify Linux/macOS separately before enabling
in those environments. No performance numbers are estimates or hot-loop-only
measurements.

| Workload (baseline → scenario instances) | Shifts | Original Python | Optimized Python | Rust | Rust speedup |
|---|---:|---:|---:|---:|---:|
| Public example (90 → 114) | 3 | 4.133 ms | 3.052 ms | 2.045 ms | 2.02x |
| Day workload (2,000 → 3,000) | 3 | 91.131 ms | 68.938 ms | 45.217 ms | 2.02x |
| Exact cap (10,000 → 20,000) | 96 | 402.481 ms | 311.276 ms | 234.586 ms | 1.72x |

Windows 11 x86-64, Python 3.14.0, Rust/Cargo 1.101.0, Windows MSVC
release build with LTO. Each backend warmed before 9 alternating/rotated
runs per case. Stopwatch covers JSON decode, Pydantic validation, volume
expansion, both full simulations, five additional staffing offers, all result
aggregation/ledger generation, and canonical JSON serialization. Output bytes
were identical and verified for every sample. This is not HTTP/UI/PDF timing or
an isolated hot loop; no measured hot-loop speedup is claimed. Raw samples,
min/max, median and exact SHA-256 are in prototype/results/benchmark-results.json.
Peak working set measured in 3 separate fresh processes for each backend/case
via Windows GetProcessMemoryInfo, includes interpreter and harness, reports
median; not allocator-exclusive RSS or statistically independent system load
control. At cap original/optimized/Rust 113.1/114.3/111.7 MiB, too small a
difference to conclude meaningful savings. Single machine only.

## Scope

- Original reference scheduler retained; new backends are explicit opt-in.
- Optimized Python prepares integer arrival/service/priority/shift facts once
  and reuses them across staffing offers; array-based job state and no
  sampling-only ticks for detail-free offers.
- Rust dependency-free stdlib cdylib uses integer microseconds and binary
  heaps with stable original ordinal and ready-time tie breaks. Completion,
  shift preemption/resume, arrivals, dispatch and snapshots preserve order.
  Bounded synchronous ctypes bridge passes validated numeric facts, with
  non-null aligned distinct caller-owned buffers and length/range checks.
  Rust scheduling is safe code; unsafe is confined to the documented ABI
  slice construction. No pointers retained across calls.
- Python remains responsible for Pydantic validation, expansion, SLA and
  deadline state, exact original rounding, ISO timestamps, severity
  summaries, 49 snapshots, full ledger and suggestion order. Rust has
  additional dimensional and numeric bounds. The application, UI, API,
  dependencies and default config are unchanged. Native build is local
  prototype only; Docker packaging of optional backends is not included.
- Native library load/build failure is explicit: unset QUEUETWIN_ENGINE or
  choose original; no silent fallback falsely reporting Rust execution.

## Verification

Original pinned baseline: 32/32 existing tests passed.
Candidate optimized Python and Rust-selected app: each 38/38 passed with the
original suite plus prototype validation. Existing default CI discovery was
preserved by moving the six prototype tests into the explicit
verify_scheduler_prototype module; after formatting and rebuilding, Rust
32/32 existing + 6/6 explicit tests passed again. The prototype tests compare
full serialized JSON against untouched pinned engine, including the 4 public
examples, day workload, exact 10,000/20,000 cap with 96 shifts, malformed and
over-cap inputs, no capacity, exact SLA deadline/horizon, empty expansion,
microsecond arrivals, priority/ordinal ties, L2 preemption and shift boundary.
40 randomized fractional-minute cases compared independently with a
quarter-minute fixed-step scan oracle (including per-stage busy/capacity and
start/escalation/completion), plus another 40 randomized scenario volume and
staffing cases. Existing suite includes 25 independent minute-step cases and
masked English/zh-HK HTML report integrations across four adapters. Original
suite indicates PDF not checked. Linux/macOS, PDF renderer, external
deployments and live load not tested.

## Reproduce locally

The original engine is preserved in `prototype/baseline_engine.py` for parity.
Use this branch's repository root and existing Python
requirements and an available MSVC/Rust toolchain (no automatic installation).
The Windows prototype was built from an x64 Visual Studio Developer shell:

```powershell
cargo build --release --offline --manifest-path native_schedule/Cargo.toml
$env:QUEUETWIN_ENGINE = "rust"
python -m unittest discover -v
python -m unittest verify_scheduler_prototype -v
$env:QUEUETWIN_ENGINE = "python"
python -m unittest discover -v
Remove-Item Env:QUEUETWIN_ENGINE
python benchmark_scheduler.py
```

Original clean fallback: unset QUEUETWIN_ENGINE, or set it to original.
To use Python-only optimized backend: set it to python.
Run actual app normally from the repository root with the chosen shell env. Library DLL
(or analogous non-Windows local build) must be available in
native_schedule/target/release, at the path selected by scheduler.py. No
prebuilt binary, machine-specific build script, cache or toolchain included.

The branch includes the tested candidate source, pinned original engine, baseline Git object
manifest, raw benchmark results and test logs. Review and run platform CI before merging.
