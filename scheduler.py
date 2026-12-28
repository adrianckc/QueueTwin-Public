"""Opt-in native/optimized scheduler; only validated, sorted integer inputs cross the boundary."""
from array import array
from ctypes import CDLL, POINTER, c_int64, c_int32, c_size_t
from functools import lru_cache
from heapq import heappop, heappush
from pathlib import Path
import sys

I64 = c_int64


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
    name = {"win32": "queuetwin_schedule.dll", "darwin": "libqueuetwin_schedule.dylib",
            "linux": "libqueuetwin_schedule.so"}.get(sys.platform)
    error = "Native QueueTwin scheduler unavailable; build the local library or set QUEUETWIN_ENGINE=original"
    if name is None:
        raise ValueError(error)
    directory = Path(__file__).resolve().parent / "native_schedule" / "target" / "release"
    path = directory / name
    try:
        # Refuse symlinked directories or files. This is for trusted local source builds only.
        if directory.resolve(strict=True) != directory or path.resolve(strict=True) != path or not path.is_file():
            raise ValueError("Redirected native library")
        # LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS.
        lib = CDLL(str(path), winmode=0x100 | 0x1000) if sys.platform == "win32" else CDLL(str(path))
        fun = lib.qt_schedule_v1
    except (OSError, ValueError, AttributeError):
        raise ValueError(error) from None
    fun.argtypes = [I64, POINTER(I64), c_size_t, POINTER(I64), c_size_t,
                    I64, I64, c_int32, POINTER(I64), c_size_t,
                    POINTER(I64), c_size_t, POINTER(I64), c_size_t]
    fun.restype = c_int32
    return lib, fun


def rust_schedule(prepared, extra, details):
    horizon, jobs, shifts = prepared
    n, s = len(jobs)//4, len(shifts)//3
    if jobs.itemsize != 8 or shifts.itemsize != 8:
        raise ValueError("Native scheduler requires 64-bit signed integer buffers")
    # A non-null empty-job backing buffer avoids constructing a Rust slice from NULL.
    jc = (I64 * max(1,len(jobs))).from_buffer(jobs) if jobs else (I64*1)()
    sc = (I64 * len(shifts)).from_buffer(shifts)
    # Flat output is owned by this Python invocation exclusively for the synchronous call.
    out = array("q", [-2]) * max(1,n*3)
    oc = (I64 * len(out)).from_buffer(out)
    meta = (I64*6)(*([-1]*6))
    snapshot = array("q", [-1])* (49*6 if details else 1)
    tc = (I64 * len(snapshot)).from_buffer(snapshot)
    _, fun = _native()
    status = fun(horizon,jc,n,sc,s,*extra,int(details),oc,n*3,meta,6,tc,49*6 if details else 0)
    if status:
        raise ValueError(f"QueueTwin native schedule failed (status {status}); use original backend")
    # Native success does not alone establish a usable result. Verify bounded
    # timestamps, counts, staffing capacity and snapshot conservation.
    completed, peak, cap0, cap1, busy0, busy1 = meta
    expected = [0, 0]
    previous = 0
    for k in range(0, len(shifts), 3):
        end, l1, l2 = shifts[k:k+3]
        expected[0] += (end-previous) * (l1+extra[0])
        expected[1] += (end-previous) * (l2+extra[1])
        previous = end
    valid = (0 <= completed <= n and 0 <= peak <= n and
             [cap0, cap1] == expected and 0 <= busy0 <= cap0 and 0 <= busy1 <= cap1)
    if valid:
        done_count = 0
        for i in range(n):
            arrival, l2 = jobs[i*4], jobs[i*4+2]
            first, esc, done = out[i], out[n+i], out[2*n+i]
            if not ((first == -1 or arrival <= first < horizon) and
                    (esc == -1 or (l2 > 0 and first >= 0 and first <= esc <= horizon)) and
                    (done == -1 or (first >= 0 and first <= done <= horizon and
                                    (l2 == 0 or 0 <= esc <= done)))):
                valid = False
                break
            done_count += done >= 0
        valid = valid and done_count == completed
    if valid and details:
        last_ins = last_outs = 0
        for i in range(49):
            time, ins, outs, l1, l2, service = snapshot[i*6:i*6+6]
            if not (time == horizon*i//48 and last_ins <= ins <= n and
                    last_outs <= outs <= ins and min(l1, l2, service) >= 0 and
                    l1+l2+service == ins-outs and ins-outs <= peak):
                valid = False
                break
            last_ins, last_outs = ins, outs
        valid = valid and last_ins == n and last_outs == completed
    if not valid:
        raise ValueError("Invalid native QueueTwin scheduler response; use original backend")
    return (out[0:n],out[n:2*n],out[2*n:3*n],meta[0],meta[1],
            [meta[2],meta[3]],[meta[4],meta[5]],
            [snapshot[i:i+6] for i in range(0,49*6,6)] if details else [])
