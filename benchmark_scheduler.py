"""Fair alternating benchmark of input decode + validation + seven replays + JSON output."""
import ctypes as C
from ctypes import wintypes
import hashlib
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
import engine
from verify_scheduler_prototype import original, near_cap, encoded
from capacity_demo import build

MODES=("original","python","rust")
def cases():
    return {
        "public-example":json.loads(next(iter(sorted(Path("examples").glob("*.json")))).read_text(encoding="utf8")),
        "day-scale":build(),
        "near-cap":near_cap(),
    }

def calculate(raw, mode):
    obj=json.loads(raw)
    report=engine.analyze_with_backend(obj,mode)
    return encoded(report)

def peak_working_set():
    if sys.platform!="win32":
        return None
    class Counters(C.Structure):
        _fields_=[("cb",wintypes.DWORD),("PageFaultCount",wintypes.DWORD)]+[
            (name,C.c_size_t) for name in ("PeakWorkingSetSize","WorkingSetSize","QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage","QuotaPeakNonPagedPoolUsage","QuotaNonPagedPoolUsage","PagefileUsage","PeakPagefileUsage")]
    k=C.WinDLL("kernel32",use_last_error=True)
    k.GetCurrentProcess.argtypes=[]
    k.GetCurrentProcess.restype=wintypes.HANDLE
    f=C.WinDLL("psapi",use_last_error=True).GetProcessMemoryInfo
    f.argtypes=[wintypes.HANDLE,C.POINTER(Counters),wintypes.DWORD]
    f.restype=wintypes.BOOL
    c=Counters();c.cb=C.sizeof(c)
    if not f(k.GetCurrentProcess(),C.byref(c),c.cb):
        raise C.WinError(C.get_last_error())
    return c.PeakWorkingSetSize

def worker(name,mode):
    raw=encoded(cases()[name])
    t=time.perf_counter_ns(); out=calculate(raw,mode); dt=(time.perf_counter_ns()-t)/1e6
    print(json.dumps({"ms":dt,"peak_working_set_bytes":peak_working_set(),"sha256":hashlib.sha256(out).hexdigest()}))

def run():
    result={"python":platform.python_version(),"os":platform.system()+" "+platform.release(),
            "machine":platform.machine(),"rust":"local release build (LTO); record cargo/rustc version separately",
            "method":"Warmed in-process full analysis incl JSON input parse, Pydantic validation, volume expansion, scheduler, aggregation/ledger and JSON output. Alternating rotations with 9 reps; 3 fresh-process peak working set runs per backend incl interpreter/harness. No HTTP/PDF/UI time.",
            "cases":{}}
    for name,obj in cases().items():
        raw=encoded(obj)
        baseline=original.analyze(obj)
        baseline["release"]=engine.RELEASE
        gold=encoded(baseline)
        fingerprint=hashlib.sha256(gold).hexdigest()
        expected=json.loads(gold)
        for mode in MODES:
            assert calculate(raw,mode)==gold
        times={mode:[] for mode in MODES}
        for rep in range(9):
            order=MODES[rep%3:]+MODES[:rep%3]
            if rep%2: order=order[::-1]
            for mode in order:
                start=time.perf_counter_ns()
                got=calculate(raw,mode)
                elapsed=(time.perf_counter_ns()-start)/1e6
                assert got==gold
                times[mode].append(elapsed)
        modes={}
        for mode in MODES:
            mem=[]
            for rep in range(3):
                proc=subprocess.run([sys.executable,__file__,"--worker",name,mode],check=True,capture_output=True,text=True)
                observation=json.loads(proc.stdout)
                assert observation["sha256"]==fingerprint
                mem.append(observation["peak_working_set_bytes"])
            modes[mode]={"samples_ms":times[mode],"median_ms":statistics.median(times[mode]),
                         "min_ms":min(times[mode]),"max_ms":max(times[mode]),
                         "peak_working_set_bytes":mem,
                         "median_peak_working_set_bytes":statistics.median(mem) if all(v is not None for v in mem) else None}
            modes[mode]["speedup_vs_original"]=statistics.median(times["original"])/modes[mode]["median_ms"]
        result["cases"][name]={"baseline_arrivals":expected["baseline"]["arrivals"],
                              "scenario_arrivals":expected["scenario"]["arrivals"],"shifts":len(obj["shifts"]),
                              "output_bytes":len(gold),"sha256":fingerprint,"modes":modes}
        print(name, {mode:round(modes[mode]["median_ms"],3) for mode in MODES},flush=True)
    Path("output").mkdir(exist_ok=True)
    Path("output/benchmark-results.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")

if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--worker":
        worker(*sys.argv[2:])
    else:
        run()
