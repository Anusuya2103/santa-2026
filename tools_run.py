#!/usr/bin/env python3
"""Run the public elf_tools rewrite passes over our best programs (parallel,
budgeted, resumable).

Per puzzle: apply move/resynth/suffix/dag/jointcut passes to fixpoint under a
soft per-puzzle time budget; expensive inner searches degrade gracefully when
the budget runs out. Results land in res_tools/<pid>.json for build2.py.

Usage: python tools_run.py [pid ...]        (no args = all puzzles)
Env:   TOOLS_BUDGET (seconds per puzzle, default 240)
"""
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "work", "pub2", "elf_tools"))
sys.path.insert(0, ROOT)

from verify import load_puzzles, check  # noqa: E402
import resynth  # noqa: E402
import suffix as suffixpass  # noqa: E402
import dagpass  # noqa: E402
import jointcut  # noqa: E402
import dag4  # noqa: E402
import deep4  # noqa: E402

OUTDIR = os.path.join(ROOT, "res_tools")
BUDGET = float(os.environ.get("TOOLS_BUDGET", "240"))

_state = {"deadline": None}


def _over():
    d = _state["deadline"]
    return d is not None and time.time() > d


# graceful degradation wrappers around the expensive inner searches
_joint_try = jointcut.try_joint


def _try_joint_guard(p, prog, A, h, maxcost=5):
    if _over():
        return None
    return _joint_try(p, prog, A, h, maxcost)


jointcut.try_joint = _try_joint_guard

_dag_search = dag4.dag_search


def _dag_guard(t, pool, L, cost):
    if _over():
        return None
    return _dag_search(t, pool, L, cost)


dagpass.dag_search = _dag_guard
jointcut.dag_search = _dag_guard

_search4 = deep4.search4


def _search4_guard(t, pool, L):
    if _over():
        return None
    return _search4(t, pool, L)


suffixpass.search4 = _search4_guard


def load_reference(path):
    import csv
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["id"]] = json.loads(row["program"])
    return out


def improve_move(p, prog):
    while True:
        if _over():
            return prog
        new = resynth.improve_move_once(p, prog)
        if new is None or len(new) >= len(prog):
            return prog
        prog = new


def run_passes(p, prog):
    passes = [
        ("move", lambda pr: improve_move(p, pr)),
        ("resynth", lambda pr: resynth.improve(p, pr)),
        ("suffix", lambda pr: suffixpass.improve_suffix(p, pr)),
        ("dag", lambda pr: dagpass.improve_dag(p, pr)),
        ("joint", lambda pr: jointcut.improve_joint(p, pr)),
    ]
    changed = True
    while changed:
        changed = False
        for name, fn in passes:
            try:
                new = fn(prog)
            except Exception:
                new = prog
            if new is not None and len(new) < len(prog):
                ok, _ = check(p, new)
                if ok:
                    prog = new
                    changed = True
            if _over():
                return prog
    return prog


_cache = {}


def _load():
    if not _cache:
        _cache["pz"] = load_puzzles(os.path.join(ROOT, "puzzles.csv"))
        _cache["ref"] = load_reference(os.path.join(ROOT, "submission.csv"))
    return _cache["pz"], _cache["ref"]


def work(pid):
    pz, ref = _load()
    p = pz[pid]
    prog = [list(i) for i in ref[pid]]
    _state["deadline"] = time.time() + BUDGET
    out = run_passes(p, prog)
    return pid, len(ref[pid]), out


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    pz, ref = _load()
    ids = sys.argv[1:] or sorted(pz)
    todo = [pid for pid in ids if not os.path.exists(os.path.join(OUTDIR, pid + ".json"))]
    todo.sort(key=lambda pid: -len(ref.get(pid) or []))
    print("todo=%d budget=%.0fs" % (len(todo), BUDGET), flush=True)
    workers = min(10, os.cpu_count() or 4)
    t0 = time.time()
    n = 0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(work, pid) for pid in todo]
        for fut in as_completed(futs):
            pid, oldn, out = fut.result()
            with open(os.path.join(OUTDIR, pid + ".json"), "w", encoding="utf-8") as f:
                json.dump({"id": pid, "n": len(out), "program": out}, f)
            n += 1
            if n % 10 == 0:
                print("[%d/%d] %s %d -> %d (%.1fs avg)" % (
                    n, len(todo), pid, oldn, len(out), (time.time() - t0) / n), flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
