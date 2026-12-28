# Optional scheduler selection and verification

QueueTwin v1.1.0 retains its original Python scheduler by default. The
`QUEUETWIN_ENGINE` environment variable is an operator-only local configuration.
Use exactly one of:

- `original` (default, no Rust build or library dependency)
- `python` (optional prepared integer data and optimized Python)
- `rust` (optional locally built Rust scheduler)

Run the existing Python environment from this directory. Example PowerShell:

```powershell
$env:QUEUETWIN_ENGINE = 'python'
python app.py "examples/01 Surge and absence.json"
python app.py
```

On Linux/macOS use `export QUEUETWIN_ENGINE=python`. Stop the server before
changing the selection. The default Docker image contains the Python source only;
the supplied Compose configuration does not select or package Rust.

## Optional trusted local Rust build

Use an installed Rust toolchain supporting edition 2024 (CI uses Rust 1.101.0),
with a local C/linker toolchain. Windows users should use an x64 Visual Studio
developer shell with MSVC installed. No Rust crates are fetched; install the
compiler yourself if needed. Build from this trusted checkout:

```sh
cargo test --locked --offline --manifest-path native_schedule/Cargo.toml
cargo build --release --locked --offline --manifest-path native_schedule/Cargo.toml
```

The library must remain at `native_schedule/target/release` under the checkout
(`queuetwin_schedule.dll` on Windows, `libqueuetwin_schedule.so` on Linux,
`libqueuetwin_schedule.dylib` on macOS). The loader refuses redirected paths and
will not accept a configurable library path, network downloads or on-demand compilation.
Never use an untrusted binary; a native library executes in the local process.
A missing or invalid library, unknown mode or invalid native output fails closed.
The library cannot be safely replaced while the server is running. MacOS has a
loader path but has not been validated by the Windows/Linux CI.

PowerShell opt in and roll back:

```powershell
$env:QUEUETWIN_ENGINE = 'rust'
python app.py "examples/01 Surge and absence.json"
python app.py
# Stop with Ctrl+C before restoring default.
Remove-Item Env:QUEUETWIN_ENGINE
python app.py
```

On Linux use `export QUEUETWIN_ENGINE=rust` and `unset QUEUETWIN_ENGINE` for
rollback. Restart and check `/health/ready` and the bundled synthetic scenario.
There is no silent fallback in explicit native mode.

## Contract and safety boundary

Existing Pydantic validation, 10,000 source/20,000 expanded rows, 96 shifts,
31-day horizon, integer microseconds, exact priority/ordinal ordering, completion
before shift handover, SLA thresholds and six staffing offers are preserved.
Python owns inputs, report formatting and calculations; the bounded in-process
Rust function receives only validated numeric arrays and uses caller-owned outputs.
Rust revalidates dimensions/ranges and catches unwinding panics; the Python bridge
checks response timestamps, counts, exact staffing capacity, utilization and series
conservation. No raw case text/identifiers cross the Rust boundary. Native code
does not operate a SIEM, open remote connections, touch case files or execute
a shell. This is a synthetic local single-user lab, not an operational service.

## Tests and evidence

```sh
python -m unittest -v
python -m unittest verify_scheduler_prototype -v
```

Run the first suite with each backend selected. The second explicitly exercises
all modes after the native build: full byte-for-byte result parity against the
pinned original engine after changing only its release field, 40 independent
quarter-minute scan oracle cases, 40 volume/staffing variants, exact caps,
invalid requests, empty expansion, ties and cutoff boundaries, actual native ABI
failures and malformed library handling, plus API/CLI parity. The prior 25
minute-step oracle cases remain in the original suite. Browser, PDF, and
container tests are in GitHub Actions (actual Linux and Windows scheduler CI).

## Historical prototype benchmark (not a stable-release performance claim)

[Experimental pre-release](https://github.com/adrianckc/QueueTwin-Public/releases/tag/experiment-20261229-rust-scheduler)
measured the prior source on one Windows 11 x64 workstation (Python 3.14,
Rust 1.101.0), including JSON decoding, validation, seven replays and full
serialized result. Warm alternating 9-run median:

| Workload | Original Python | Optimized Python | Rust |
|---|---:|---:|---:|
| 90 to 114 alerts | 4.133 ms | 3.052 ms | 2.045 ms |
| 2,000 to 3,000 alerts | 91.131 ms | 68.938 ms | 45.217 ms |
| 10,000 to 20,000 alerts, 96 shifts | 402.481 ms | 311.276 ms | 234.586 ms |

Peak working set at cap was 113.1/114.3/111.7 MiB (original/optimized/Rust),
not evidence of a meaningful memory advantage. This was not HTTP, browser, or
PDF time and not a cross-platform performance result. The tested stable wrapper
adds additional result checks; do not assume identical timings.

A separate Windows 11 x64, Python 3.14.0 / Rust 1.101.0 candidate measurement
with the extra wrapper checks and the same method gave:

| Workload | Original Python | Optimized Python | Rust | Rust speedup |
|---|---:|---:|---:|---:|
| 90 to 114 alerts | 4.218 ms | 3.122 ms | 2.349 ms | 1.80x |
| 2,000 to 3,000 alerts | 95.097 ms | 71.839 ms | 51.605 ms | 1.84x |
| 10,000 to 20,000 alerts, 96 shifts | 458.750 ms | 336.258 ms | 278.776 ms | 1.65x |

[Raw candidate benchmark](benchmarks/windows-v1.1.0.json) includes samples, exact result
hashes, and memory observations. Candidate source commit is recorded there; subsequent
changes refresh docs and synthetic previews only. Single-machine observation, not fully
isolated from other host activity (initial workload overlapped synthetic browser smoke).
No meaningful memory advantage is established; no performance guarantee. Re-measure
locally with `python benchmark_scheduler.py` after building Rust; record the toolchain
version and environment with the generated ignored `output/benchmark-results.json`.
