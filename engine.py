"""Finite, deterministic two-stage priority queues with shift-boundary resumption."""

from collections import Counter
from datetime import timedelta
from dataclasses import dataclass
from heapq import heappop, heappush
from typing import Literal
from pydantic import Field, StrictInt, model_validator
from formats import Strict, replace_rows
from scope import Scope, Key, Time, distinct

NAME, PORT, RELEASE = "QueueTwin", 8770, "1.0.0"
IMPORTS = {
    "alerts": {
        "fields": {
            "id": "str",
            "time": "clock",
            "rule": "str",
            "severity": "str",
            "minutes": "int",
            "l2_minutes": "int",
        },
        "limit": 10000,
    }
}
LEVELS = ("critical", "high", "medium", "low")
POOLS = ("l1", "l2")
MINUTE = 60000000


class Alert(Strict):
    id: Key
    time: Time
    severity: Literal["critical", "high", "medium", "low"]
    rule: Key
    minutes: StrictInt = Field(ge=1, le=1440)
    l2_minutes: StrictInt = Field(ge=0, le=1440)


class Staffing(Strict):
    l1: StrictInt = Field(ge=0, le=100)
    l2: StrictInt = Field(ge=0, le=100)


class Shift(Staffing):
    id: Key
    start: Time
    end: Time


class Surge(Strict):
    start: Time
    end: Time
    rule: Key | None = None
    percent: StrictInt = Field(ge=0, le=300)


class Scenario(Strict):
    staffing: dict[Key, Staffing]
    changes: list[Surge] = Field(max_length=50)


class Case(Scope):
    shifts: list[Shift] = Field(min_length=1, max_length=96)
    alerts: list[Alert] = Field(min_length=1, max_length=10000)
    sla_minutes: dict[str, StrictInt]
    scenario: Scenario
    target_breach_percent: StrictInt = Field(ge=0, le=100, default=5)
    target_backlog: StrictInt = Field(ge=0, le=30000, default=5)

    @model_validator(mode="after")
    def coherent(self):
        distinct(s.id for s in self.shifts)
        distinct(a.id for a in self.alerts)
        if set(self.sla_minutes) != set(LEVELS) or any(
            not 1 <= n <= 43200 for n in self.sla_minutes.values()
        ):
            raise ValueError("Provide a positive completion SLA for each severity")
        if set(self.scenario.staffing) - {s.id for s in self.shifts}:
            raise ValueError("Unknown shift")
        first, last = self.shifts[0].start, self.shifts[-1].end
        if not timedelta(minutes=1) <= last - first <= timedelta(days=31):
            raise ValueError("Review a horizon of one minute to 31 days")
        at = first
        for s in self.shifts:
            if s.start != at or s.end <= s.start:
                raise ValueError("Use contiguous shifts and explicit zero staffing for gaps")
            at = s.end
        if any(not first <= a.time < last for a in self.alerts):
            raise ValueError("All alerts must arrive inside the shift horizon")
        rules = {a.rule for a in self.alerts}
        for i, w in enumerate(self.scenario.changes):
            if not first <= w.start < w.end <= last or (w.rule is not None and w.rule not in rules):
                raise ValueError("Check surge window and rule")
            for prev in self.scenario.changes[:i]:
                if (
                    (w.rule is None or prev.rule is None or w.rule == prev.rule)
                    and w.start < prev.end
                    and prev.start < w.end
                ):
                    raise ValueError("Overlapping volume changes on the same population")
        return self


def apply_import(case, upload):
    return replace_rows(case, upload, IMPORTS)


def us(delta):
    return delta // timedelta(microseconds=1)


def arrivals(c, scenario):
    changes = c.scenario.changes if scenario else []
    counts = Counter()
    rows = []
    for a in sorted(c.alerts, key=lambda x: (x.time, x.id)):
        copies = 1
        for i, w in enumerate(changes):
            if (w.rule is None or w.rule == a.rule) and w.start <= a.time < w.end:
                k = counts[i]
                copies = ((k + 1) * w.percent + 50) // 100 - (k * w.percent + 50) // 100
                counts[i] += 1
                break
        rows.extend((a, j) for j in range(copies))
    if len(rows) > 20000:
        raise ValueError("At most 20,000 alert instances per replay")
    return rows


@dataclass
class Job:
    row: Alert
    replica: int
    arrival: int
    remaining: int
    ready: int
    first: int | None = None
    escalated: int | None = None
    done: int | None = None


def minutes(value):
    return None if value is None else round(value / MINUTE, 3)


def simulate(c, rows, scenario=True, extra=(0, 0), details=True):
    start = c.shifts[0].start
    horizon = us(c.shifts[-1].end - start)

    def stamp(t):
        return None if t is None else (start + timedelta(microseconds=t)).isoformat()

    jobs = []
    for a, n in rows:
        arrived = us(a.time - start)
        jobs.append(Job(a, n, arrived, a.minutes * MINUTE, arrived))
    wait = [[], []]
    running = [[], []]

    def enqueue(i, p):
        job = jobs[i]
        heappush(wait[p], (LEVELS.index(job.row.severity), job.ready, i))

    busy = [0, 0]
    capacity = [0, 0]
    staff = [0, 0]
    incoming = completed = 0
    peak = 0
    series = []
    ticks = [horizon * i // 48 for i in range(49)]
    tick = 0
    shift = -1
    boundary = 0
    now = 0
    while True:
        for p in range(2):
            while running[p] and running[p][0][0] == now:
                _, i = heappop(running[p])
                job = jobs[i]
                if p == 0 and job.row.l2_minutes:
                    job.escalated = job.ready = now
                    job.remaining = job.row.l2_minutes * MINUTE
                    enqueue(i, 1)
                else:
                    job.done = now
                    completed += 1
        if now == boundary and now < horizon:
            shift += 1
            s = c.shifts[shift]
            assignment = c.scenario.staffing.get(s.id, s) if scenario else s
            boundary = us(s.end - start)
            for p in range(2):
                while running[p]:
                    finish, i = heappop(running[p])
                    jobs[i].remaining = finish - now
                    enqueue(i, p)
                staff[p] = getattr(assignment, POOLS[p]) + extra[p]
        while incoming < len(jobs) and jobs[incoming].arrival == now:
            enqueue(incoming, 0)
            incoming += 1
        if now < horizon:
            for p in range(2):
                while wait[p] and len(running[p]) < staff[p]:
                    _, _, i = heappop(wait[p])
                    job = jobs[i]
                    if job.first is None:
                        job.first = now
                    heappush(running[p], (now + job.remaining, i))
        outstanding = incoming - completed
        peak = max(peak, outstanding)
        if ticks[tick] == now:
            if details:
                series.append(
                    dict(
                        time=stamp(now),
                        arrivals=incoming,
                        completed=completed,
                        open=outstanding,
                        l1_wait=len(wait[0]),
                        l2_wait=len(wait[1]),
                        in_service=len(running[0]) + len(running[1]),
                    )
                )
            tick += 1
        if now == horizon:
            break
        future = [boundary, ticks[tick]]
        if incoming < len(jobs):
            future.append(jobs[incoming].arrival)
        future.extend(group[0][0] for group in running if group)
        nxt = min(future)
        for p in range(2):
            capacity[p] += staff[p] * (nxt - now)
            busy[p] += len(running[p]) * (nxt - now)
        now = nxt
    waits = sorted(j.first - j.arrival for j in jobs if j.first is not None)
    states = ("on_time", "late", "overdue", "pending")
    by_severity = {name: dict.fromkeys(states, 0) for name in LEVELS}
    totals = Counter()
    ledger = []
    max_age = None
    for j in jobs:
        deadline = j.arrival + c.sla_minutes[j.row.severity] * MINUTE
        if j.done is None:
            state = "overdue" if horizon > deadline else "pending"
            max_age = max(max_age or 0, horizon - j.arrival)
        else:
            state = "late" if j.done > deadline else "on_time"
        totals[state] += 1
        by_severity[j.row.severity][state] += 1
        if details:
            ledger.append(
                dict(
                    id=j.row.id,
                    replica=j.replica,
                    severity=j.row.severity,
                    rule=j.row.rule,
                    arrived=stamp(j.arrival),
                    started=stamp(j.first),
                    escalated=stamp(j.escalated),
                    completed=stamp(j.done),
                    deadline=stamp(deadline),
                    status=state,
                    wait_minutes=minutes(j.first - j.arrival) if j.first is not None else None,
                )
            )
    breaches = totals["overdue"] + totals["late"]
    decided = completed + totals["overdue"]
    backlog = len(jobs) - completed
    passes = bool(
        decided and breaches * 100 <= c.target_breach_percent * decided and backlog <= c.target_backlog
    )
    result = dict(
        arrivals=len(jobs),
        completed=completed,
        backlog=backlog,
        peak_open=peak,
        started=len(waits),
        breached=breaches,
        decided=decided,
        breach_percent=round(100 * breaches / decided, 2) if decided else None,
        p95_minutes=minutes(waits[(95 * len(waits) + 99) // 100 - 1]) if waits else None,
        mean_minutes=minutes(sum(waits) / len(waits)) if waits else None,
        oldest_minutes=minutes(max_age),
        stages={
            k: dict(
                capacity_minutes=minutes(capacity[i]),
                busy_minutes=minutes(busy[i]),
                utilization=round(100 * busy[i] / capacity[i], 2) if capacity[i] else None,
            )
            for i, k in enumerate(POOLS)
        },
        by_severity=by_severity,
        states={k: totals[k] for k in states},
        meets_target=passes,
        series=series,
    )
    return result, ledger


def _simulate_fast(c, rows, prepared, backend, extra=(0, 0), details=True):
    """Keep SLA rounding and all output formatting in Python; only scheduling changes."""
    from scheduler import python_schedule, rust_schedule
    horizon, raw_jobs, _ = prepared
    start = c.shifts[0].start
    def stamp(t):
        return None if t < 0 else (start + timedelta(microseconds=t)).isoformat()
    first, escalated, done, completed, peak, capacity, busy, points = (
        rust_schedule(prepared, extra, details) if backend == "rust"
        else python_schedule(prepared, extra, details)
    )
    arrival = raw_jobs[::4] if backend == "rust" else [j[0] for j in raw_jobs]
    series = [
        dict(time=stamp(t), arrivals=ins, completed=outs, open=ins-outs,
             l1_wait=l1w, l2_wait=l2w, in_service=service)
        for t, ins, outs, l1w, l2w, service in points
    ]
    waits = sorted(first[i] - arrival[i] for i in range(len(rows)) if first[i] >= 0)
    states = ("on_time", "late", "overdue", "pending")
    by_severity = {name: dict.fromkeys(states, 0) for name in LEVELS}
    totals = Counter()
    ledger = []
    max_age = None
    for i, (row, replica) in enumerate(rows):
        deadline = arrival[i] + c.sla_minutes[row.severity] * MINUTE
        if done[i] < 0:
            state = "overdue" if horizon > deadline else "pending"
            max_age = max(max_age or 0, horizon - arrival[i])
        else:
            state = "late" if done[i] > deadline else "on_time"
        totals[state] += 1
        by_severity[row.severity][state] += 1
        if details:
            ledger.append(
                dict(
                    id=row.id,
                    replica=replica,
                    severity=row.severity,
                    rule=row.rule,
                    arrived=stamp(arrival[i]),
                    started=stamp(first[i]),
                    escalated=stamp(escalated[i]),
                    completed=stamp(done[i]),
                    deadline=stamp(deadline),
                    status=state,
                    wait_minutes=minutes(first[i] - arrival[i]) if first[i] >= 0 else None,
                )
            )
    breaches = totals["overdue"] + totals["late"]
    decided = completed + totals["overdue"]
    backlog = len(rows) - completed
    passes = bool(
        decided and breaches * 100 <= c.target_breach_percent * decided and backlog <= c.target_backlog
    )
    result = dict(
        arrivals=len(rows),
        completed=completed,
        backlog=backlog,
        peak_open=peak,
        started=len(waits),
        breached=breaches,
        decided=decided,
        breach_percent=round(100 * breaches / decided, 2) if decided else None,
        p95_minutes=minutes(waits[(95 * len(waits) + 99) // 100 - 1]) if waits else None,
        mean_minutes=minutes(sum(waits) / len(waits)) if waits else None,
        oldest_minutes=minutes(max_age),
        stages={
            k: dict(
                capacity_minutes=minutes(capacity[i]),
                busy_minutes=minutes(busy[i]),
                utilization=round(100 * busy[i] / capacity[i], 2) if capacity[i] else None,
            )
            for i, k in enumerate(POOLS)
        },
        by_severity=by_severity,
        states={k: totals[k] for k in states},
        meets_target=passes,
        series=series,
    )
    return result, ledger


def analyze(payload):
    # Prototype opt-in only. Original remains the default and portable fallback.
    import os
    return analyze_with_backend(payload, os.environ.get("QUEUETWIN_ENGINE", "original"))


def analyze_with_backend(payload, backend):
    if backend not in ("original", "python", "rust"):
        raise ValueError("Unknown QueueTwin scheduling backend")
    c = Case.model_validate(payload)
    baseline_rows = arrivals(c, False)
    if backend == "original":
        a, _ = simulate(c, baseline_rows, False)
        incoming = arrivals(c, True)
        b, ledger = simulate(c, incoming)
        def offer(extra):
            return simulate(c, incoming, extra=extra, details=False)[0]
    else:
        from scheduler import prepare
        base = prepare(c, baseline_rows, False, backend)
        a, _ = _simulate_fast(c, baseline_rows, base, backend)
        incoming = arrivals(c, True)
        prepared = prepare(c, incoming, True, backend)
        b, ledger = _simulate_fast(c, incoming, prepared, backend)
        def offer(extra):
            return _simulate_fast(c, incoming, prepared, backend, extra=extra, details=False)[0]
    offers = []
    for extra in ((0, 0), (1, 0), (0, 1), (1, 1), (2, 0), (0, 2)):
        stats = b if not any(extra) else offer(extra)
        offers.append(
            dict(
                l1=extra[0],
                l2=extra[1],
                **{
                    k: stats[k]
                    for k in [
                        "breached",
                        "decided",
                        "breach_percent",
                        "backlog",
                        "p95_minutes",
                        "meets_target",
                    ]
                },
            )
        )
    suggestion = min(
        (k for k in offers if k["meets_target"]),
        key=lambda k: (k["l1"] + k["l2"], k["breached"], k["backlog"], k["l1"]),
        default=None,
    )
    return dict(
        tool=NAME,
        version=1,
        release=RELEASE,
        case_id=c.case_id,
        metrics={
            "Scenario arrivals": b["arrivals"],
            "Completed": b["completed"],
            "Known breaches": b["breached"],
            "Backlog": b["backlog"],
        },
        baseline=a,
        scenario=b,
        ledger=ledger,
        offers=offers,
        suggestion=suggestion,
    )
