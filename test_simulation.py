"""Conservation, censoring and event ordering including a separate minute-step oracle."""

from datetime import datetime, timedelta, timezone
from random import Random
from unittest import TestCase
from copy import deepcopy

from app import examples
from engine import analyze

START = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)


def at(m):
    return (START + timedelta(minutes=m)).isoformat()


def alert(name, arrival, minutes, l2=0, priority="medium"):
    return dict(id=name, rule="rule-A", time=at(arrival), severity=priority, minutes=minutes, l2_minutes=l2)


def sample(rows, shifts=((60, 1, 1),), due=15):
    spans = []
    start = 0
    for i, (end, l1, l2) in enumerate(shifts):
        spans.append(dict(id=f"S{i}", start=at(start), end=at(end), l1=l1, l2=l2))
        start = end
    return dict(
        case_id="Q-SMALL",
        alerts=rows,
        shifts=spans,
        sla_minutes=dict.fromkeys(["critical", "high", "medium", "low"], due),
        scenario=dict(staffing={}, changes=[]),
    )


def minute_oracle(rows, shifts):
    """Whole-minute cases only. Re-select each idle server by scanning all remaining tasks."""
    tasks = [
        dict(
            start=None,
            end=None,
            level=0,
            ready=(datetime.fromisoformat(a["time"]) - START).seconds // 60,
            remaining=a["minutes"],
            active=False,
            source=a,
        )
        for a in rows
    ]
    t = 0
    for boundary, n1, n2 in shifts:
        for j in tasks:
            j["active"] = False
        while t < boundary:
            for index, count in enumerate([n1, n2]):
                queue = [j for j in tasks if j["level"] == index and j["ready"] <= t]
                queue.sort(
                    key=lambda j: (
                        not j["active"],
                        ["critical", "high", "medium", "low"].index(j["source"]["severity"]),
                        j["ready"],
                        j["source"]["time"],
                        j["source"]["id"],
                    )
                )
                for j in queue[:count]:
                    j["active"] = True
                    if j["start"] is None:
                        j["start"] = t
                    j["remaining"] -= 1
                    if not j["remaining"]:
                        j["active"] = False
                        if not index and j["source"]["l2_minutes"]:
                            j.update(level=1, ready=t + 1, remaining=j["source"]["l2_minutes"])
                        else:
                            j.update(level=2, end=t + 1)
            t += 1
    return {
        j["source"]["id"]: (
            at(j["start"]) if j["start"] is not None else None,
            at(j["end"]) if j["end"] is not None else None,
        )
        for j in tasks
    }


class Engine(TestCase):
    def test_day_scale_replay(self):
        from capacity_demo import build

        result = analyze(build())
        for name, expected in (("baseline", 2000), ("scenario", 3000)):
            stats = result[name]
            self.assertEqual(stats["arrivals"], expected)
            self.assertEqual(stats["completed"] + stats["backlog"], expected)
            self.assertEqual(stats["decided"] + stats["states"]["pending"], expected)
            self.assertEqual(stats["series"][-1]["open"], stats["backlog"])
        self.assertGreater(result["scenario"]["backlog"], result["baseline"]["backlog"])

    def test_reference_workload(self):
        r = analyze(next(iter(examples()["cases"].values())))
        b = r["scenario"]
        self.assertEqual(b["states"], {"on_time": 41, "late": 46, "pending": 12, "overdue": 15})
        self.assertEqual((b["decided"], b["breached"], b["backlog"]), (102, 61, 27))
        self.assertEqual((r["suggestion"]["l1"], r["suggestion"]["l2"]), (2, 0))
        self.assertEqual(b["p95_minutes"], 206)

    def test_independent_minute_simulator(self):
        random = Random(7312)
        for i in range(25):
            shifts = [(t, random.randrange(4), random.randrange(3)) for t in [9, 21, 39, 60]]
            rows = [
                alert(
                    str(i),
                    random.randrange(60),
                    random.randrange(1, 15),
                    random.randrange(7),
                    random.choice(["critical", "high", "medium", "low"]),
                )
                for i in range(40)
            ]
            r = analyze(sample(rows, shifts))
            actual = {j["id"]: (j["started"], j["completed"]) for j in r["ledger"]}
            self.assertEqual(actual, minute_oracle(rows, shifts), i)

    def test_series_conserves_work(self):
        for obj in examples()["cases"].values():
            r = analyze(obj)
            for s in (r["baseline"], r["scenario"]):
                self.assertEqual(len(s["series"]), 49)
                self.assertEqual(sum(s["states"].values()), s["arrivals"])
                self.assertEqual(s["decided"] + s["states"]["pending"], s["arrivals"])
                for point in s["series"]:
                    self.assertEqual(point["open"], point["arrivals"] - point["completed"])
                    self.assertEqual(
                        point["open"], point["l1_wait"] + point["l2_wait"] + point["in_service"]
                    )
                for stage in s["stages"].values():
                    self.assertLessEqual(stage["busy_minutes"], stage["capacity_minutes"])

    def test_non_preemptive_within_shift(self):
        rows = [
            alert("Low", 0, 10, 0, "low"),
            alert("High", 1, 4, 0, "high"),
            alert("Waiting", 1, 2, 0, "low"),
        ]
        r = analyze(sample(rows))
        self.assertEqual([x["started"] for x in r["ledger"]], [at(0), at(10), at(14)])
        self.assertEqual(r["scenario"]["p95_minutes"], 13)

    def test_shift_boundary_preemption_keeps_work(self):
        rows = [alert("Low", 0, 10, 0, "low"), alert("Critical", 3, 3, 0, "critical")]
        r = analyze(sample(rows, [(5, 1, 0), (7, 0, 0), (30, 1, 0)]))
        self.assertEqual(r["ledger"][0]["completed"], at(15))
        self.assertEqual(r["ledger"][1]["completed"], at(10))
        self.assertEqual(r["scenario"]["stages"]["l1"]["busy_minutes"], 13)

    def test_completion_at_boundary_and_horizon(self):
        rows = [alert("A", 0, 10, 5), alert("B", 10, 5)]
        r = analyze(sample(rows, [(10, 1, 0), (15, 1, 1)], 15))
        self.assertEqual([j["completed"] for j in r["ledger"]], [at(15), at(15)])
        self.assertEqual(r["scenario"]["states"]["on_time"], 2)
        self.assertEqual(r["scenario"]["stages"]["l2"]["utilization"], 100)

    def test_end_is_exclusive_for_arrivals(self):
        with self.assertRaises(ValueError):
            analyze(sample([alert("A", 60, 5)]))

    def test_zero_capacity_and_deadline_equal_cutoff(self):
        r = analyze(sample([alert("A", 0, 10), alert("B", 45, 3)], [(60, 0, 0)]))["scenario"]
        self.assertEqual(r["states"]["pending"], 1)
        self.assertEqual(r["states"]["overdue"], 1)
        self.assertEqual(r["breach_percent"], 100)
        self.assertIsNone(r["p95_minutes"])
        self.assertIsNone(r["stages"]["l1"]["utilization"])
        self.assertEqual(r["oldest_minutes"], 60)

    def test_l2_backlog_is_not_completed(self):
        r = analyze(sample([alert("A", 0, 3, 2)], [(60, 1, 0)], 90))["scenario"]
        self.assertEqual(r["completed"], 0)
        self.assertEqual(r["series"][-1]["l2_wait"], 1)
        self.assertFalse(r["meets_target"])
        self.assertIsNone(r["breach_percent"])

    def test_fractional_arrival_and_same_time_ordering(self):
        rows = [alert("B", 0.5, 1), alert("A", 0.5, 1)]
        out = analyze(sample(rows))["ledger"]
        self.assertEqual(out[0]["id"], "A")
        self.assertEqual(out[1]["started"], at(1.5))
        self.assertEqual(out[1]["wait_minutes"], 1)

    def test_volume_scaling_is_reproducible(self):
        obj = sample([alert(str(i), i, 5) for i in range(10)])
        obj["scenario"]["changes"] = [
            dict(start=at(0), end=at(5), percent=150),
            dict(start=at(5), end=at(10), percent=50),
        ]
        r = analyze(obj)
        self.assertEqual(r["scenario"]["arrivals"], 11)
        obj["alerts"].reverse()
        self.assertEqual(analyze(obj), r)
        self.assertEqual(len({(e["id"], e["replica"]) for e in r["ledger"]}), 11)

    def test_remove_all_is_not_a_successful_sla(self):
        obj = sample([alert("a", 1, 1)])
        obj["scenario"]["changes"] = [dict(start=at(0), end=at(10), percent=0)]
        r = analyze(obj)
        self.assertIsNone(r["suggestion"])
        self.assertIsNone(r["scenario"]["mean_minutes"])
        self.assertEqual(r["scenario"]["arrivals"], 0)

    def test_malformed_inputs(self):
        original = sample([alert("a", 2, 5)], [(20, 1, 1), (60, 2, 0)])
        for mutate in [
            lambda o: o["shifts"][1].update(start=at(21)),
            lambda o: o["shifts"][0].update(l1=-1),
            lambda o: o["alerts"].append(o["alerts"][0]),
            lambda o: o["alerts"][0].update(minutes=True),
            lambda o: o["scenario"].update(
                changes=[
                    dict(start=at(0), end=at(20), percent=50),
                    dict(start=at(1), end=at(30), percent=10, rule="rule-A"),
                ]
            ),
            lambda o: o["sla_minutes"].pop("medium"),
            lambda o: o["scenario"].update(staffing={"UNKNOWN": {"l1": 1, "l2": 1}}),
        ]:
            obj = deepcopy(original)
            mutate(obj)
            with self.assertRaises(ValueError):
                analyze(obj)
