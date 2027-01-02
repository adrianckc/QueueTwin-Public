"""Pinned baseline + independent scheduler oracle and exact candidate report parity."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random
from unittest import TestCase, main
import hashlib
import importlib.util
import json
import sys
import os
import subprocess
from unittest.mock import patch
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from app import app, examples
import scheduler

import engine
from test_simulation import sample, alert, at
from capacity_demo import build

# Load the untouched pinned engine, not the candidate's reference branch.
def load_original():
    path = Path(__file__).resolve().parent / "prototype" / "baseline_engine.py"
    raw = path.read_bytes()
    git_blob = hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if git_blob != "931a577e227a5223476fe94727baed491425fefb":
        raise AssertionError("Pinned baseline engine changed")
    spec = importlib.util.spec_from_file_location("pinned_engine", path)
    original = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = original
    spec.loader.exec_module(original)
    return original
original = load_original()


def encoded(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def parity(obj):
    report = original.analyze(obj)
    assert report["release"] == "1.0.0" and engine.RELEASE == "1.1.1"
    report["release"] = engine.RELEASE
    gold = encoded(report)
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

class RuntimeParity(TestCase):
    def test_cli_api_all_backends(self):
        for case_path in sorted(Path("examples").glob("*.json")):
            case = json.loads(case_path.read_text(encoding="utf-8"))
            reference = engine.analyze_with_backend(case, "original")
            for mode in ("original", "python", "rust"):
                with self.subTest(case=case_path.name, mode=mode):
                    environment = dict(os.environ, QUEUETWIN_ENGINE=mode, SOC_LOCAL_MODEL="")
                    stdout = subprocess.run(
                        [sys.executable, "app.py", str(case_path)], env=environment,
                        check=True, capture_output=True,
                    ).stdout
                    cli_report = json.loads(stdout)
                    with patch.dict(os.environ, environment), TestClient(app) as client:
                        self.assertEqual(client.get("/health/ready").status_code, 200)
                        response = client.post("/analyze", json=case, headers={"X-Local-Review": "1"})
                        self.assertEqual(response.status_code, 200)
                        api_report = response.json()
                    self.assertEqual(encoded(api_report), encoded(cli_report))
                    self.assertEqual(encoded({k:v for k,v in api_report.items() if k != "input_sha256"}),
                                     encoded(reference))

    def test_no_native_dependency_and_explicit_fail_closed(self):
        case = next(iter(examples()["cases"].values()))
        expected = engine.analyze_with_backend(case, "original")
        with patch("scheduler._native", side_effect=AssertionError("unexpected native load")):
            with patch.dict(os.environ):
                os.environ.pop("QUEUETWIN_ENGINE", None)
                self.assertEqual(encoded(engine.analyze(case)), encoded(expected))
            self.assertEqual(encoded(engine.analyze_with_backend(case, "python")), encoded(expected))
        with patch.dict(os.environ, QUEUETWIN_ENGINE="unknown"), TestClient(app) as client:
            self.assertEqual(client.get("/health/ready").status_code, 503)
            result = client.post("/analyze", json=case, headers={"X-Local-Review":"1"})
            self.assertEqual(result.status_code, 422)
            self.assertIn("Unknown QueueTwin scheduling backend", result.json()["detail"])
            cli = subprocess.run([sys.executable,"app.py",str(sorted(Path("examples").glob("*.json"))[0])],capture_output=True)
            self.assertNotEqual(cli.returncode, 0)
            self.assertIn(b"Unknown QueueTwin scheduling backend", cli.stderr)
        # Actual loader behavior on missing and malformed local build, in a fresh temporary directory.
        with TemporaryDirectory() as tmp:
            fake = Path(tmp) / "scheduler.py"
            release = fake.parent / "native_schedule" / "target" / "release"
            release.mkdir(parents=True)
            name = {"win32": "queuetwin_schedule.dll", "darwin": "libqueuetwin_schedule.dylib",
                    "linux": "libqueuetwin_schedule.so"}[sys.platform]
            scheduler._native.cache_clear()
            try:
                with patch.object(scheduler, "__file__", str(fake)), patch.dict(os.environ, QUEUETWIN_ENGINE="rust"), TestClient(app) as client:
                    for bad in (False, True):
                        if bad:
                            (release / name).write_bytes(b"invalid native file")
                        self.assertEqual(client.get("/health/ready").status_code, 503)
                        response = client.post("/analyze", json=case, headers={"X-Local-Review":"1"})
                        self.assertEqual(response.status_code, 422)
                        self.assertIn("Native QueueTwin scheduler unavailable", response.json()["detail"])
                        self.assertNotIn(tmp, response.text)
                        with self.assertRaisesRegex(ValueError, "Native QueueTwin scheduler unavailable"):
                            engine.analyze(case)
            finally:
                scheduler._native.cache_clear()
        # Confirm the actual local native library still works, not a mocked fallback.
        self.assertEqual(encoded(engine.analyze_with_backend(case, "rust")), encoded(expected))

    def test_native_status_invalid_response_and_wrong_abi_lengths(self):
        case = engine.Case.model_validate(next(iter(examples()["cases"].values())))
        prepared = scheduler.prepare(case, engine.arrivals(case, True), True, "rust")
        with patch("scheduler._native", return_value=(None, lambda *args: 1)):
            with self.assertRaisesRegex(ValueError, "native schedule failed"):
                scheduler.rust_schedule(prepared, (0,0), True)
        with patch("scheduler._native", return_value=(None, lambda *args: 0)):
            with self.assertRaisesRegex(ValueError, "Invalid native QueueTwin"):
                scheduler.rust_schedule(prepared, (0,0), True)
        # Real exported ABI must reject malformed dimensions without touching buffers.
        _, fun = scheduler._native()
        I = scheduler.I64
        jobs = (I*4)(0, engine.MINUTE, 0, 0)
        shifts = (I*3)(engine.MINUTE,1,0)
        out = (I*3)(-999,-999,-999)
        meta = (I*6)(*([-999]*6))
        ticks = (I*(49*6))(*([-999]*(49*6)))
        for n, s, e0, e1, details, olen, mlen, tlen in (
            (20001,1,0,0,1,3,6,294), (1,97,0,0,1,3,6,294),
            (1,1,0,0,1,2,6,294), (1,1,0,0,1,3,5,294),
            (1,1,0,0,1,3,6,293), (1,1,2,2,1,3,6,294),
            (1,1,0,0,2,3,6,294),
        ):
            self.assertEqual(fun(engine.MINUTE,jobs,n,shifts,s,e0,e1,details,out,olen,meta,mlen,ticks,tlen),1)
            self.assertEqual(list(out), [-999]*3)
            self.assertEqual(list(meta), [-999]*6)
        # Valid dimensions with bad input values must also return a failure code.
        for index, value in ((0,engine.MINUTE), (1,0), (2,-1), (3,4)):
            bad = (I*4)(*jobs)
            bad[index] = value
            self.assertEqual(fun(engine.MINUTE,bad,1,shifts,1,0,0,1,out,3,meta,6,ticks,294),1)
        self.assertEqual(fun(engine.MINUTE,jobs,1,shifts,1,0,0,1,out,3,meta,6,ticks,294),0)
        self.assertEqual(list(out), [0,-1,engine.MINUTE])
        self.assertEqual(list(meta), [1,1,engine.MINUTE,0,engine.MINUTE,0])

if __name__=="__main__":
    main()
