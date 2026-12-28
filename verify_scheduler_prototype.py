"""Independent scheduler oracle and exact full report parity (Windows prototype)."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random
from unittest import TestCase, main
import hashlib
import importlib.util
import json
import sys

import engine
from test_simulation import sample, alert, at
from capacity_demo import build

# Load the untouched pinned engine, not the candidate's reference branch.
def load_original():
    path = Path(__file__).resolve().parent / "prototype" / "baseline_engine.py"
    spec = importlib.util.spec_from_file_location("pinned_engine", path)
    original = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = original
    spec.loader.exec_module(original)
    return original
original = load_original()


def encoded(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def parity(obj):
    gold = encoded(original.analyze(obj))
    for backend in ("original", "python", "rust"):
        got = encoded(engine.analyze_with_backend(obj, backend))
        if got != gold:
            raise AssertionError(f"Full JSON mismatch in {backend}: {obj['case_id']}")
    return json.loads(gold)


def quarter_oracle(obj):
    """Independent fixed 15-second stepping oracle; no heaps/event jumps.
    At each step, preserve active servers except explicit shift boundaries.
    Minute durations are converted to four ticks; start/completion inclusive.
    """
    start = datetime.fromisoformat(obj["shifts"][0]["start"])
    def q(t):
        return int((datetime.fromisoformat(t)-start).total_seconds()/15)
    shifts = {q(s["start"]): (s["l1"],s["l2"]) for s in obj["shifts"]}
    horizon = q(obj["shifts"][-1]["end"])
    rows = sorted(obj["alerts"], key=lambda a: (q(a["time"]),a["id"]))
    jobs = [dict(a=a, remaining=4*a["minutes"], ready=q(a["time"]),
                 stage=0, running=False, first=None, esc=None, done=None) for a in rows]
    ranks = {k:i for i,k in enumerate(["critical","high","medium","low"])}
    capacities = [0,0]; busy = [0,0]
    for now in range(horizon+1):
        # Finish work from the preceding quantum before shift and arrivals.
        for j in jobs:
            if j["running"] and not j["remaining"]:
                j["running"]=False
                if j["stage"]==0 and j["a"]["l2_minutes"]:
                    j.update(stage=1, ready=now, remaining=4*j["a"]["l2_minutes"], esc=now)
                else:
                    j.update(stage=2, done=now)
        if now==horizon:
            break
        if now in shifts:
            staff=shifts[now]
            for j in jobs:
                j["running"]=False
        for p in (0,1):
            active = [j for j in jobs if j["stage"]==p and j["running"]]
            eligible = [j for j in jobs if j["stage"]==p and not j["running"] and j["ready"]<=now]
            eligible.sort(key=lambda j:(ranks[j["a"]["severity"]],j["ready"],q(j["a"]["time"]),j["a"]["id"]))
            for j in eligible[:staff[p]-len(active)]:
                j["running"]=True
                if j["first"] is None:
                    j["first"]=now
                active.append(j)
            capacities[p]+=staff[p]; busy[p]+=len(active)
            for j in active:
                j["remaining"]-=1
    def stamp(t):
        return None if t is None else (start+timedelta(seconds=15*t)).isoformat()
    return [(j["a"]["id"],stamp(j["first"]),stamp(j["esc"]),stamp(j["done"])) for j in jobs], capacities,busy


def random_case(seed):
    rng=Random(seed)
    shifts=[(8.25,rng.randrange(3),rng.randrange(3)),(14.5,rng.randrange(3),rng.randrange(3)),(23,rng.randrange(3),rng.randrange(3))]
    rows=[alert(f"J{i:03}", rng.randrange(92)/4, rng.randrange(1,7),rng.randrange(5),rng.choice(engine.LEVELS)) for i in range(36)]
    rng.shuffle(rows)
    return sample(rows,shifts,rng.randrange(1,15))


def near_cap():
    # Exactly 10,000 source rows, 20,000 expanded; 96 contiguous shifts.
    rows=[alert(f"A{i:05}", (i*17%5759)/4, 1+i%12, i%6, engine.LEVELS[i%4]) for i in range(10000)]
    shifts=[((i+1)*15, 0 if i%13==0 else 10+i%5, i%7) for i in range(96)]
    obj=sample(rows,shifts,20)
    obj["case_id"]="Q-CAP"
    obj["scenario"]["changes"]=[dict(start=at(0),end=at(1440),percent=200)]
    obj["scenario"]["staffing"]={"S4":{"l1":0,"l2":0},"S7":{"l1":100,"l2":100}}
    return obj


class Parity(TestCase):
    def test_public_examples_and_day(self):
        for path in sorted(Path("examples").glob("*.json")):
            parity(json.loads(path.read_text(encoding="utf-8")))
        parity(build())

    def test_quarter_oracles(self):
        for seed in range(40):
            obj=random_case(seed)
            gold,cap,busy=quarter_oracle(obj)
            r=parity(obj)
            self.assertEqual([(e["id"],e["started"],e["escalated"],e["completed"]) for e in r["ledger"]],gold,seed)
            for i,p in enumerate(("l1","l2")):
                self.assertEqual(r["scenario"]["stages"][p]["capacity_minutes"],cap[i]/4)
                self.assertEqual(r["scenario"]["stages"][p]["busy_minutes"],busy[i]/4)

    def test_random_volume_staffing(self):
        for seed in range(40,80):
            obj=random_case(seed)
            obj["scenario"]["changes"]=[dict(start=at(0),end=at(7.25),percent=[0,50,150,300][seed%4]),
                                       dict(start=at(7.25),end=at(23),percent=[300,150,50,0][seed%4])]
            obj["scenario"]["staffing"]={"S1":{"l1":seed%3,"l2":(seed+1)%3}}
            parity(obj)

    def test_l2_preemption_ties_and_microseconds(self):
        obj=sample([alert("B",0,1,8,"low"),alert("A",0,1,8,"low"),
                    alert("Critical",2,1,2,"critical")], [(3,2,1),(4,0,0),(15,1,1)], 15)
        r=parity(obj)
        by={v["id"]:v for v in r["ledger"]}
        self.assertEqual(by["A"]["escalated"],at(1))
        self.assertEqual(by["B"]["escalated"],at(1))
        self.assertEqual(by["Critical"]["completed"],at(6))
        self.assertEqual(by["A"]["completed"],at(12))
        self.assertIsNone(by["B"]["completed"])
        obj=sample([alert("B",0,1),alert("A",0,1)], [(2,1,0)],1)
        obj["alerts"][0]["time"]=(datetime.fromisoformat(at(0))+timedelta(microseconds=1)).isoformat()
        r=parity(obj)
        self.assertEqual(r["ledger"][0]["status"],"on_time")
        self.assertEqual(r["ledger"][1]["status"],"late")
        self.assertEqual(r["ledger"][1]["completed"],at(2))

    def test_zero_capacity_exact_cutoff_and_empty_expansion(self):
        obj=sample([alert("early",0,1),alert("deadline",1,1)],[(2,0,0)],1)
        r=parity(obj)
        self.assertEqual(r["scenario"]["states"],{"on_time":0,"late":0,"overdue":1,"pending":1})
        obj["scenario"]["changes"]=[dict(start=at(0),end=at(2),percent=0)]
        self.assertEqual(parity(obj)["scenario"]["arrivals"],0)

    def test_exact_caps_and_invalid_input(self):
        obj=near_cap()
        r=parity(obj)
        self.assertEqual(r["baseline"]["arrivals"],10000)
        self.assertEqual(r["scenario"]["arrivals"],20000)
        for mutate in (lambda o:o["scenario"]["changes"][0].update(percent=201),
                       lambda o:o["alerts"].append(alert("overflow",1,1)),
                       lambda o:o["shifts"][0].update(l1=101),
                       lambda o:o["alerts"][0].update(minutes=True)):
            bad=deepcopy(obj);mutate(bad)
            for backend in ("original","python","rust"):
                with self.assertRaises(ValueError):
                    engine.analyze_with_backend(bad,backend)

if __name__=="__main__":
    main()
