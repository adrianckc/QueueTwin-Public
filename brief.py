def describe(c, r, tr, stamp):
    a, b = r["baseline"], r["scenario"]
    pick = r["suggestion"]
    first, last = c["shifts"][0]["start"], c["shifts"][-1]["end"]

    def shown(n):
        return "—" if n is None else n

    def percentage(x):
        return "—" if x is None else f"{x}%"

    def ratio(p):
        return f"{p['breached']} / {p['decided']}" if p["decided"] else "—"

    return dict(
        title=tr("SOC queue simulation", "SOC 警報隊列模擬"),
        status=tr("Replay meets both targets", "模擬已達兩項目標")
        if b["meets_target"]
        else tr("Review capacity and unresolved work", "覆核人手及未完成工作"),
        summary=tr(
            f"From {stamp(first)} to {stamp(last)}, the original roster recorded {a['breached']} "
            f"known breach{'es' if a['breached'] != 1 else ''} and the scenario recorded {b['breached']}. "
            f"The scenario ended with {b['states']['overdue']} overdue and {b['states']['pending']} pending. "
            "Pending alerts still had time left.",
            f"由 {stamp(first)} 至 {stamp(last)}，已確定逾時由 {a['breached']} 宗變成 {b['breached']} 宗。未完成警報中有 {b['states']['overdue']} 宗已逾期，{b['states']['pending']} 宗仍在限期內。",
        ),
        metrics=list(
            zip(
                tr(
                    ["Arrivals", "Completed", "Breaches", "Open at end"],
                    ["抵達", "完成", "逾時", "期末待辦"],
                ),
                r["metrics"].values(),
            )
        ),
        checks={
            "STAFF": tr(
                f"Check a change of +{pick['l1']} L1 and +{pick['l2']} L2 per shift against the roster.",
                f"按更表核實每更增加 {pick['l1']} 名 L1 及 {pick['l2']} 名 L2 的可行性。",
            )
            if pick
            else tr(
                "No tested addition meets both targets. Recheck shift and surge assumptions.",
                "測試的增員方案均未達兩項目標，請重檢更表及警報增幅假設。",
            ),
            "OPEN": tr(
                "Review overdue work first and confirm the handover of pending cases.",
                "先檢視逾期待辦，再確認其他未完成案件已交接。",
            ),
            "TUNING": tr(
                "Validate the evidence cost of alert tuning before reducing volume.",
                "減少警報前，先核實調整規則對偵測證據的影響。",
            ),
        },
        limit=tr(
            "Wait statistics include started alerts only. The breach denominator excludes pending work. Synthetic service times and arrival changes cannot forecast a live queue.",
            "等候時間只計已開始處理的警報。逾時率分母不包括仍在限期內的待辦。合成處理時間及流量變化無法預測實際隊列。",
        ),
        tables=[
            (
                tr("Wait and workload", "等候及工作量"),
                tr(
                    ["Run", "Mean min", "P95 min", "Peak open", "Breaches / known", "L1 busy", "L2 busy"],
                    ["模擬", "平均分鐘", "P95 分鐘", "高峰待辦", "逾時／已知", "L1 使用率", "L2 使用率"],
                ),
                [
                    (
                        name,
                        shown(p["mean_minutes"]),
                        shown(p["p95_minutes"]),
                        p["peak_open"],
                        ratio(p),
                        percentage(p["stages"]["l1"]["utilization"]),
                        percentage(p["stages"]["l2"]["utilization"]),
                    )
                    for p, name in [(a, tr("Baseline", "基準")), (b, tr("Scenario", "情境"))]
                ],
            ),
            (
                tr("Completion SLA by severity", "按嚴重性檢視完成時限"),
                tr(
                    ["Level", "SLA min", "On time", "Late", "Overdue open", "Pending"],
                    ["級別", "時限分鐘", "依時", "逾時完成", "逾期待辦", "限期內待辦"],
                ),
                [
                    (name, c["sla_minutes"][key], v["on_time"], v["late"], v["overdue"], v["pending"])
                    for name, (key, v) in zip(
                        tr(["Critical", "High", "Medium", "Low"], ["極高", "高", "中", "低"]),
                        b["by_severity"].items(),
                    )
                ],
            ),
            (
                tr("Extra staff per shift", "每更額外人手"),
                tr(
                    ["L1", "L2", "Breaches / known", "Backlog", "P95 min", "Meets targets"],
                    ["L1", "L2", "逾時／已知", "待辦", "P95 分鐘", "符合目標"],
                ),
                [
                    (
                        p["l1"],
                        p["l2"],
                        ratio(p),
                        p["backlog"],
                        shown(p["p95_minutes"]),
                        tr("Yes", "是") if p["meets_target"] else tr("No", "否"),
                    )
                    for p in r["offers"]
                ],
            ),
        ],
    )
