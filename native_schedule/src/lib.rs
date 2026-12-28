//! Bounded in-process scheduler. No dependencies, I/O, allocation crossing FFI, or system calls.
use std::{cmp::Reverse, collections::BinaryHeap, panic::catch_unwind, slice};
const MIN: i64 = 60_000_000;
const MAX_HORIZON: i64 = 31 * 24 * 60 * MIN;
type Wait = BinaryHeap<Reverse<(i64, i64, usize)>>;
type Running = BinaryHeap<Reverse<(i64, usize)>>;

fn schedule(
    horizon: i64,
    jobs: &[i64],
    shifts: &[i64],
    extra: [i64; 2],
    details: bool,
    out: &mut [i64],
    meta: &mut [i64],
    snapshots: &mut [i64],
) -> Result<(), ()> {
    let n = jobs.len() / 4;
    if !(MIN..=MAX_HORIZON).contains(&horizon)
        || jobs.len() % 4 != 0
        || n > 20_000
        || shifts.is_empty()
        || shifts.len() % 3 != 0
        || shifts.len() / 3 > 96
        || extra.iter().any(|&v| !(0..=2).contains(&v))
        || extra[0] + extra[1] > 2
        || out.len() != 3 * n
        || meta.len() != 6
        || snapshots.len() != if details { 49 * 6 } else { 0 }
    {
        return Err(());
    }
    let mut prev = -1;
    for j in jobs.chunks_exact(4) {
        if j[0] < prev
            || j[0] < 0
            || j[0] >= horizon
            || !(MIN..=1440 * MIN).contains(&j[1])
            || !(0..=1440 * MIN).contains(&j[2])
            || j[1] % MIN != 0
            || j[2] % MIN != 0
            || !(0..4).contains(&j[3])
        {
            return Err(());
        }
        prev = j[0];
    }
    prev = 0;
    for s in shifts.chunks_exact(3) {
        if s[0] <= prev || s[0] > horizon || s[1..].iter().any(|&v| !(0..=100).contains(&v)) {
            return Err(());
        }
        prev = s[0];
    }
    if prev != horizon {
        return Err(());
    }
    out.fill(-1);
    let mut remaining: Vec<i64> = jobs.chunks_exact(4).map(|j| j[1]).collect();
    let mut ready: Vec<i64> = jobs.chunks_exact(4).map(|j| j[0]).collect();
    let (mut wait, mut running): ([Wait; 2], [Running; 2]) =
        ([Wait::new(), Wait::new()], [Running::new(), Running::new()]);
    let (mut staff, mut cap, mut busy) = ([0i64; 2], [0i64; 2], [0i64; 2]);
    let (mut incoming, mut completed, mut peak, mut tick, mut shift) =
        (0usize, 0usize, 0usize, 0usize, 0usize);
    let (mut boundary, mut now) = (0i64, 0i64);
    loop {
        // Completion precedes shift changes, arrivals and dispatch, including the horizon.
        for p in 0..2 {
            while let Some(&Reverse((finish, i))) = running[p].peek() {
                if finish != now {
                    break;
                }
                running[p].pop();
                if p == 0 && jobs[4 * i + 2] > 0 {
                    out[n + i] = now;
                    ready[i] = now;
                    remaining[i] = jobs[4 * i + 2];
                    wait[1].push(Reverse((jobs[4 * i + 3], ready[i], i)));
                } else {
                    out[2 * n + i] = now;
                    completed += 1;
                }
            }
        }
        if now == boundary && now < horizon {
            let s = &shifts[3 * shift..3 * shift + 3];
            shift += 1;
            boundary = s[0];
            for p in 0..2 {
                while let Some(Reverse((finish, i))) = running[p].pop() {
                    remaining[i] = finish - now;
                    wait[p].push(Reverse((jobs[4 * i + 3], ready[i], i)));
                }
                staff[p] = s[p + 1] + extra[p];
            }
        }
        while incoming < n && jobs[4 * incoming] == now {
            wait[0].push(Reverse((jobs[4 * incoming + 3], ready[incoming], incoming)));
            incoming += 1;
        }
        if now < horizon {
            for p in 0..2 {
                while running[p].len() < staff[p] as usize {
                    let Some(Reverse((_, _, i))) = wait[p].pop() else {
                        break;
                    };
                    if out[i] < 0 {
                        out[i] = now;
                    }
                    running[p].push(Reverse((now + remaining[i], i)));
                }
            }
        }
        peak = peak.max(incoming - completed);
        if details && horizon * tick as i64 / 48 == now {
            snapshots[6 * tick..6 * tick + 6].copy_from_slice(&[
                now,
                incoming as i64,
                completed as i64,
                wait[0].len() as i64,
                wait[1].len() as i64,
                (running[0].len() + running[1].len()) as i64,
            ]);
            tick += 1;
        }
        if now == horizon {
            break;
        }
        let mut nxt = boundary;
        if details {
            nxt = nxt.min(horizon * tick as i64 / 48);
        }
        if incoming < n {
            nxt = nxt.min(jobs[4 * incoming]);
        }
        for group in &running {
            if let Some(&Reverse((finish, _))) = group.peek() {
                nxt = nxt.min(finish);
            }
        }
        if nxt <= now {
            return Err(());
        }
        let dt = nxt - now;
        for p in 0..2 {
            cap[p] += staff[p] * dt;
            busy[p] += running[p].len() as i64 * dt;
        }
        now = nxt;
    }
    meta.copy_from_slice(&[
        completed as i64,
        peak as i64,
        cap[0],
        cap[1],
        busy[0],
        busy[1],
    ]);
    Ok(())
}

/// ABI v1. Counts are jobs and shifts; other counts are signed-i64 element counts.
/// # Safety
/// Caller must provide aligned, non-null, valid non-overlapping buffers for the stated lengths,
/// exclusively owning all output buffers for the call; inputs remain immutable. No pointers retained.
/// 0 success, 1 invalid input, 2 caught Rust panic. Output unusable on nonzero.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn qt_schedule_v1(
    horizon: i64,
    jobs: *const i64,
    n: usize,
    shifts: *const i64,
    s: usize,
    e0: i64,
    e1: i64,
    details: i32,
    out: *mut i64,
    out_len: usize,
    meta: *mut i64,
    meta_len: usize,
    snapshots: *mut i64,
    snapshot_len: usize,
) -> i32 {
    if n > 20_000
        || !(1..=96).contains(&s)
        || ![0, 1].contains(&details)
        || out_len != 3 * n
        || meta_len != 6
        || snapshot_len != if details == 1 { 49 * 6 } else { 0 }
        || jobs.is_null()
        || shifts.is_null()
        || out.is_null()
        || meta.is_null()
        || snapshots.is_null()
        || [jobs, shifts, out, meta, snapshots]
            .iter()
            .any(|p| (*p as usize) % std::mem::align_of::<i64>() != 0)
    {
        return 1;
    }
    match catch_unwind(|| {
        // SAFETY: bounded lengths verified above. Rust cannot validate provenance or aliasing;
        // those are explicit caller obligations, fulfilled by the Python wrapper's separate buffers.
        unsafe {
            schedule(
                horizon,
                slice::from_raw_parts(jobs, n * 4),
                slice::from_raw_parts(shifts, s * 3),
                [e0, e1],
                details == 1,
                slice::from_raw_parts_mut(out, out_len),
                slice::from_raw_parts_mut(meta, meta_len),
                slice::from_raw_parts_mut(snapshots, snapshot_len),
            )
        }
    }) {
        Ok(Ok(())) => 0,
        Ok(Err(())) => 1,
        Err(_) => 2,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_completion_and_empty_schedule() {
        let mut out = [-2; 3];
        let mut meta = [-2; 6];
        let mut ticks = [-2; 49 * 6];
        schedule(
            MIN,
            &[0, MIN, 0, 0],
            &[MIN, 1, 0],
            [0, 0],
            true,
            &mut out,
            &mut meta,
            &mut ticks,
        )
        .unwrap();
        assert_eq!(out, [0, -1, MIN]);
        assert_eq!(meta, [1, 1, MIN, 0, MIN, 0]);
        assert_eq!(&ticks[48 * 6..], &[MIN, 1, 1, 0, 0, 0]);
        schedule(
            MIN,
            &[],
            &[MIN, 0, 0],
            [0, 0],
            false,
            &mut [],
            &mut meta,
            &mut [],
        )
        .unwrap();
        assert_eq!(meta, [0; 6]);
    }

    #[test]
    fn invalid_limits_do_not_change_results() {
        let mut out = [-2; 3];
        let mut meta = [-2; 6];
        for jobs in [
            [MIN, MIN, 0, 0],
            [0, 0, 0, 0],
            [0, MIN, -1, 0],
            [0, MIN, 0, 4],
        ] {
            assert!(
                schedule(
                    MIN,
                    &jobs,
                    &[MIN, 1, 0],
                    [0, 0],
                    false,
                    &mut out,
                    &mut meta,
                    &mut []
                )
                .is_err()
            );
        }
        assert!(
            schedule(
                MIN,
                &[0, MIN, 0, 0],
                &[MIN, 1, 0],
                [2, 2],
                false,
                &mut out,
                &mut meta,
                &mut []
            )
            .is_err()
        );
        assert_eq!(out, [-2; 3]);
        assert_eq!(meta, [-2; 6]);
    }

    #[test]
    fn l2_and_shift_handover() {
        let mut out = [-2; 6];
        let mut meta = [-2; 6];
        schedule(
            5 * MIN,
            &[0, 2 * MIN, MIN, 0, 0, MIN, 0, 1],
            &[MIN, 1, 1, 2 * MIN, 0, 1, 5 * MIN, 1, 1],
            [0, 0],
            false,
            &mut out,
            &mut meta,
            &mut [],
        )
        .unwrap();
        assert_eq!(out, [0, 3 * MIN, 3 * MIN, -1, 4 * MIN, 4 * MIN]);
        assert_eq!(meta[0], 2);
    }
}
