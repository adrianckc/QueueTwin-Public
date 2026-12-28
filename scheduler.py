"""Opt-in native/optimized scheduler; only validated, sorted integer inputs cross the boundary."""
from array import array
from ctypes import CDLL, POINTER, c_int64, c_int32, c_size_t
from functools import lru_cache
from heapq import heappop, heappush
from pathlib import Path
import sys

I64 = c_int64
MAX_HORIZON = 31 * 24 * 60 * 60000000
MAX_SERVICE = 1440 * 60000000


def prepare(c, rows, scenario, backend):
    from engine import us, LEVELS, MINUTE
    start = c.shifts[0].start
    jobs = [(us(a.time - start), a.minutes * MINUTE, a.l2_minutes * MINUTE,
             LEVELS.index(a.severity)) for a, _ in rows]
    shifts = []
    for s in c.shifts:
        assignment = c.scenario.staffing.get(s.id, s) if scenario else s
        shifts.append((us(s.end - start), assignment.l1, assignment.l2))
    horizon = shifts[-1][0]
    # Reuse the prepared scenario across all five additional staffing offers.
    if backend == "rust":
        return horizon, array("q", (v for row in jobs for v in row)), array("q", (v for row in shifts for v in row))
    return horizon, jobs, shifts


def python_schedule(prepared, extra, details):
    horizon, jobs, shifts = prepared
    n = len(jobs)
    arrival = [j[0] for j in jobs]
    remaining = [j[1] for j in jobs]
    ready = arrival.copy()
    escalated_service = [j[2] for j in jobs]
    priority = [j[3] for j in jobs]
    first, escalated, done = [-1]*n, [-1]*n, [-1]*n
    wait, running = [[], []], [[], []]
    busy, capacity, staff = [0, 0], [0, 0], [0, 0]
    incoming = completed = peak = 0
    snapshots = []
    ticks = [horizon*i//48 for i in range(49)] if details else []
    tick, shift, boundary, now = 0, -1, 0, 0
    while True:
        for p in range(2):
            while running[p] and running[p][0][0] == now:
                _, i = heappop(running[p])
                if p == 0 and escalated_service[i]:
                    escalated[i] = ready[i] = now
                    remaining[i] = escalated_service[i]
                    heappush(wait[1], (priority[i], ready[i], i))
                else:
                    done[i] = now
                    completed += 1
        if now == boundary and now < horizon:
            shift += 1
            boundary, a, b = shifts[shift]
            for p in range(2):
                while running[p]:
                    finish, i = heappop(running[p])
                    remaining[i] = finish - now
                    heappush(wait[p], (priority[i], ready[i], i))
            staff[0], staff[1] = a + extra[0], b + extra[1]
        while incoming < n and arrival[incoming] == now:
            heappush(wait[0], (priority[incoming], ready[incoming], incoming))
            incoming += 1
        if now < horizon:
            for p in range(2):
                while wait[p] and len(running[p]) < staff[p]:
                    _, _, i = heappop(wait[p])
                    if first[i] < 0:
                        first[i] = now
                    heappush(running[p], (now + remaining[i], i))
        peak = max(peak, incoming - completed)
        if details and ticks[tick] == now:
            snapshots.append((now, incoming, completed, len(wait[0]), len(wait[1]), len(running[0])+len(running[1])))
            tick += 1
        if now == horizon:
            break
        nxt = boundary
        if details:
            nxt = min(nxt, ticks[tick])
        if incoming < n:
            nxt = min(nxt, arrival[incoming])
        for group in running:
            if group:
                nxt = min(nxt, group[0][0])
        dt = nxt-now
        for p in range(2):
            capacity[p] += staff[p]*dt
            busy[p] += len(running[p])*dt
        now = nxt
    return first, escalated, done, completed, peak, capacity, busy, snapshots


@lru_cache(maxsize=1)
def _native():
    name = "queuetwin_schedule.dll" if sys.platform == "win32" else ("libqueuetwin_schedule.dylib" if sys.platform == "darwin" else "libqueuetwin_schedule.so")
    # Only this explicit local build is loaded; no environment-based DLL search.
    path = Path(__file__).resolve().parent / "native_schedule" / "target" / "release" / name
    lib = CDLL(str(path))
    fun = lib.qt_schedule_v1
    fun.argtypes = [I64, POINTER(I64), c_size_t, POINTER(I64), c_size_t,
                    I64, I64, c_int32, POINTER(I64), c_size_t,
                    POINTER(I64), c_size_t, POINTER(I64), c_size_t]
    fun.restype = c_int32
    return lib, fun


def rust_schedule(prepared, extra, details):
    horizon, jobs, shifts = prepared
    n, s = len(jobs)//4, len(shifts)//3
    # A non-null empty-job backing buffer avoids constructing a Rust slice from NULL.
    jc = (I64 * max(1,len(jobs))).from_buffer(jobs) if jobs else (I64*1)()
    sc = (I64 * len(shifts)).from_buffer(shifts)
    # Flat output is owned by this Python invocation exclusively for the synchronous call.
    out = array("q", [0]) * max(1,n*3)
    oc = (I64 * len(out)).from_buffer(out)
    meta = (I64*6)()
    snapshot = array("q", [0])* (49*6 if details else 1)
    tc = (I64 * len(snapshot)).from_buffer(snapshot)
    _, fun = _native()
    status = fun(horizon,jc,n,sc,s,*extra,int(details),oc,n*3,meta,6,tc,49*6 if details else 0)
    if status:
        raise RuntimeError(f"QueueTwin native schedule failed (status {status}); use original backend")
    return (out[0:n],out[n:2*n],out[2*n:3*n],meta[0],meta[1],
            [meta[2],meta[3]],[meta[4],meta[5]],
            [snapshot[i:i+6] for i in range(0,49*6,6)] if details else [])
