# QueueTwin · v1.1.1

[繁體中文](README.zh-HK.md) · [Technical guide](docs/TECHNICAL.md) · [All eight tools](https://github.com/adrianckc/SOC-Investigation-Portfolio) · [License](LICENSE)

**QueueTwin estimates how team size affects the number of alerts waiting for review.**<br>
估算不同人手安排下，會有多少警報仍待處理。

**Offline simulation · 離線模擬**　IBM QRadar · Microsoft Sentinel · Splunk · Elastic<br>
Synthetic exports only. No live SIEM connection or model is required.

## How many alerts will still be waiting at shift change?

Run `docker compose up --build --wait --wait-timeout 120` in this checkout. Open [QueueTwin](http://127.0.0.1:8770) and select **01 Surge and absence**. For the eight-tool dashboard, launch [ClosureLens](https://github.com/adrianckc/ClosureLens-Public) and open `/workflow`. It can also run this analysis on its own.

In Surge and absence, one L1 analyst covers the Swing shift while the mail rule generates 250% of its normal volume. Move to the end of the shift and compare the backlog with late completions.

**Expected result**

Of 114 arrivals, 87 finish and 27 remain. Fifteen of the 27 are overdue. Another 46 finished late. These are simulated workload outcomes under the supplied assumptions.

[Run the tests and check both report languages](docs/TECHNICAL.md#verification) · [View the example](examples/01%20Surge%20and%20absence.json)

By [Adrian Choy (@adrianckc)](https://github.com/adrianckc) · [PolyForm Noncommercial 1.0.0](LICENSE) · [Required notice](NOTICE) · [Third-party terms](THIRD_PARTY_NOTICES.md)<br>
For commercial use, contact the author separately. 商業用途請先與作者另議。

---

Replay L1 triage and L2 escalation at individual alert times. See how much work remains when a shift ends, even when the breach rate looks low.

## Eight-tool SOC workflow

**Optional AI-agent integration:** [SOC MCP Hub v1.0.0 setup](https://github.com/adrianckc/ClosureLens-Public/blob/soc-mcp-v1.0.0/soc_mcp/README.md) provides eight read-only tools for pinned standalone ExposureLedger, BlockImpact, SightImpact and QueueTwin synthetic demonstrations via local stdio. This separate capability does not change the application, connect to live systems or authorize operational actions.

Compare a staffing scenario with recorded MissedSignal alert counts. In the dashboard, **Model recorded alerts** builds one shift using your time estimates. Unknown totals stop the simulation. Predicted matches never fill missing counts.

Open **SOC workflow · Export this stage**. Check the parent investigation ID, tenant and subject. Confirm and download the stage. In [ClosureLens](https://github.com/adrianckc/ClosureLens-Public/blob/main/EIGHT_TOOLS.md), open [Analyses → Link files](http://127.0.0.1:8766/workflow), preview and apply. **Reports → Analysis files → Case** returns a native input you can reopen here. English and Hong Kong Traditional Chinese reports work with AI off.

**香港繁體中文**　可把人手方案與 MissedSignal 的警報記錄數比較。按「試算已記錄警報」，輸入各級處理時間和人手。遇到缺失的警報數目會停止試算，避免用預測命中代替實際記錄。 在「SOC 調查流程 · 匯出此階段」核對主個案編號、租戶和調查對象，再到統一總覽的「專項分析 → 連結檔案」預覽。原始 JSON 含未遮蔽資料，請妥善保管。

`POST /workflow/stage` accepts the original case as the JSON string `document` with `tenant`, `subject`, `investigation_id` and `confirmed: true`. The `soc-study/v1` packet preserves the native case ID. Verify the scope and origin independently. This unmasked file contains a checksum without a signature.

[English PDF](samples/QueueTwin-en.pdf) · [繁體中文 PDF](samples/QueueTwin-zh-HK.pdf) · [English HTML](samples/QueueTwin-en.html) · [繁體中文 HTML](samples/QueueTwin-zh-HK.html) · [Mobile](samples/mobile.png)

![Interactive exercise](preview.png)

## Run the example

Use Python 3.12+ on a trusted workstation. The React build and synthetic cases are included. Local AI is optional and disabled by default. No vendor connection or account is needed.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python app.py
```

Open [the local workspace](http://127.0.0.1:8770). On Windows use **Start.cmd** after setup. On Linux and macOS use `.venv/bin/python`. Keep the service on loopback. Save edited cases before changing examples.

## Recreate a noisy shift

In **Surge and absence**, the Swing shift has one L1 analyst and the mail rule is set to 250% of normal volume. Move the cursor to the end. Of 114 arrivals, 87 finish. Of the remaining 27, fifteen are already overdue and twelve are still within their deadline. The known breach count is 46 late completions plus 15 overdue alerts. Its denominator is 102 known outcomes.

1. Use **Use baseline** to restore the original shifts and volumes. The baseline has 90 arrivals and one unfinished alert.
2. Set Swing L1 to one. Open **Add a volume change**, choose mail, Swing and 250%, add the change and press **Replay plan**.
3. Compare the six staffing options. Within this scenario, two extra L1 staff per shift give five breaches among 113 known outcomes, with one pending. The suggested addition is uniform across the shifts. Recheck individual rosters and cost before using a staffing proposal.
4. Select **No night L2** or **Tune two rules**. Inspect the alert timeline by status. A lower arrival count says nothing about which threats a tuning change could miss.

將時間軸拉到尾，對照「逾期待辦」及「限期內待辦」。只有已完成或已逾期的警報會進入逾時率分母。人手、時限及處理時間均屬模擬假設。

## What the model measures

- Use one row per alert. Map `id`, arrival `time`, `rule` and normalized `severity`. Add integer service estimates in `minutes` for L1 and `l2_minutes` for escalation. Zero L2 minutes ends work at L1. Validate handling effort independently of elapsed ticket time. The import replaces the entire table.
- Provide contiguous shifts with offsets and explicit zero staffing for unavailable periods. The run starts empty and spans one minute to 31 days. Arrivals use half-open windows. A completion exactly at the horizon counts. There is no automatic draining of unfinished jobs.
- This discrete-event scheduler handles completions first, then the shift boundary, arrivals and dispatch. Priority is critical, high, medium, low. Within each priority, the earlier stage-ready time wins. Ties use original arrival, ID and replica. Running tasks are uninterrupted within a shift. At handover they re-enter their priority queue with remaining effort intact. Work cannot occupy L1 and L2 at once.
- SLA is end-to-end completion time from arrival, inclusive of the deadline. A pending task becomes overdue strictly after its deadline. Known breach rate is undefined when there are no known outcomes. The target comparison uses exact counts. Mean and nearest-rank P95 wait measure arrival to first L1 start among started alerts only. Busy time divides by staffed time. No capacity gives no utilization estimate.
- Adjustments change volume per rule and interval. For the first `k` matching arrivals the replay creates `floor((k × percent + 50) / 100)` instances, using the original timestamps and effort. Conflicting overlaps are rejected. The engine caps original rows at 10,000 and projected rows at 20,000. The chart samples 49 instants. The peak in findings uses event times.
- The option search adds up to two people across both tiers on every shift. It requires both the known breach and backlog targets, breaking ties by headcount, breach count, backlog and extra L1 count. Absence of a qualifying option is reported explicitly. Service variation, context switching, break patterns and unplanned work are outside this model.

## A full-day exercise

Run `python capacity_demo.py` to compare 2,000 synthetic arrivals with 3,000 under the same roster. Use `python capacity_demo.py --case` for the importable JSON. The deterministic example uses a fixed seed. The test suite also compares the scheduler against an independent minute-by-minute implementation across 25 varied schedules.

## Reproduce and review

```sh
python app.py "examples/01 Surge and absence.json"
python -m unittest -v
```

The CLI examples use the environment with dependencies installed. See the [runbook](RUNBOOK.md) for all twelve SIEM presets, custom mappings, the API, masked reports, optional PDF setup, Ollama or another loopback model, and browser checks. Raw JSON and imported cases may contain sensitive values. Keep them outside Git. Reports use scoped aliases and omit user-entered text. Review times, counts and assumptions before sharing.

The tests exercise synthetic exports, including QRadar, Sentinel and Splunk, through import and re-analysis. Confirm field semantics, export completeness and scope independently. This is a single-user local lab.

## Optional scheduling backends (v1.1.0)

The original Python scheduler remains the default. The optimized Python backend is
available without Rust. An explicit Rust backend is available for repeated, large
synthetic scenario analysis. Neither mode changes the input schema, validated
bounds, SLA math, tie-break order or report structure. The optional native library
must be built locally; the app never downloads or builds it at runtime. The
standard Docker configuration continues to use the original Python backend.

See [scheduler guide and rollback](docs/SCHEDULER.md) and [changelog](CHANGELOG.md).
The English/zh-HK reports and screenshots use the synthetic v1.1.0 example.
