#!/usr/bin/env python3
"""Chunked, resumable full run of solver3 over all puzzles.

Writes one JSON file per puzzle under res3/ with {"n", "program"} so the run
can be interrupted and resumed; run until it prints solved=1000.
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed

import solver3

PUZZLES = "puzzles.csv"
REFERENCE = "submission.csv"
OUTDIR = "res3"

_cache = {}


def _load():
    if not _cache:
        _cache["pz"] = solver3.load_puzzles(PUZZLES)
        _cache["ref"] = solver3.load_reference(REFERENCE)
    return _cache["pz"], _cache["ref"]


def work(pid):
    pz, ref = _load()
    res, _reason = solver3.solve(pz[pid], ref.get(pid) or [])
    return res


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    pz_all = solver3.load_puzzles(PUZZLES)
    ids = sorted(pz_all)
    todo = [pid for pid in ids if not os.path.exists(os.path.join(OUTDIR, pid + ".json"))]
    done = len(ids) - len(todo)
    total = 0
    count = 0
    # count already-solved results
    for pid in ids:
        p = os.path.join(OUTDIR, pid + ".json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                total += json.load(f)["n"]
            count += 1
    print("resume: solved=%d total_instructions=%d todo=%d" % (count, total, len(todo)), flush=True)
    workers = min(12, os.cpu_count() or 4)
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, pid): pid for pid in todo}
        for fut in as_completed(futs):
            pid = futs[fut]
            res = fut.result()
            if res is None:
                print("%s: FAILED" % pid, flush=True)
                continue
            with open(os.path.join(OUTDIR, pid + ".json"), "w", encoding="utf-8") as f:
                json.dump({"id": pid, "n": res["n"], "program": res["program"]}, f)
            count += 1
            total += res["n"]
            if count % 25 == 0:
                print("progress: solved=%d/1000 total_instructions=%d" % (count, total), flush=True)
    print("DONE solved=%d total_instructions=%d" % (count, total), flush=True)


if __name__ == "__main__":
    main()
