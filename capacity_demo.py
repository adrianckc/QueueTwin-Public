"""Reproducible 24-hour example. Use --case to print the importable synthetic input."""

import argparse
from datetime import datetime, timedelta, timezone
from random import Random
import json

from engine import analyze


def build():
    rng = Random(734)
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def stamp(seconds):
        return (start + timedelta(seconds=seconds)).isoformat()

    alerts = []
    for i in range(2000):
        alerts.append(
            dict(
                id=f"SIM-{i:04}",
                time=stamp(rng.randrange(86400)),
                rule=f"group-{i % 10}",
                severity=rng.choices(["critical", "high", "medium", "low"], weights=[2, 8, 40, 50])[0],
                minutes=rng.randint(1, 4),
                l2_minutes=rng.randint(3, 12) if rng.randrange(10) == 0 else 0,
            )
        )
    return dict(
        case_id="LAB-24H",
        alerts=alerts,
        shifts=[
            dict(id=f"S{i}", start=stamp(i * 28800), end=stamp((i + 1) * 28800), l1=n, l2=m)
            for i, (n, m) in enumerate([(5, 2), (5, 2), (3, 1)])
        ],
        sla_minutes={"critical": 30, "high": 60, "medium": 120, "low": 240},
        scenario=dict(staffing={}, changes=[dict(start=stamp(0), end=stamp(86400), percent=150)]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="store_true")
    case = build()
    if parser.parse_args().case:
        print(json.dumps(case))
    else:
        result = analyze(case)
        for key, n in [("baseline", 2000), ("scenario", 3000)]:
            r = result[key]
            assert r["arrivals"] == n == r["completed"] + r["backlog"] == sum(r["states"].values())
            print(
                key,
                {
                    k: r[k]
                    for k in ["arrivals", "completed", "backlog", "breached", "decided", "p95_minutes"]
                },
            )
