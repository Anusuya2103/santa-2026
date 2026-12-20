#!/usr/bin/env python3
"""Merge the best valid program per puzzle from candidate submissions.

Reads work/puzzles.csv plus every candidate submission CSV (by default all
CSVs in the "sample submission" folder, plus any paths given on the command
line), simulates each candidate program for its puzzle using the competition
rules (see validate.py), keeps the shortest valid program per puzzle, and
writes submission.csv.

Usage: python build2.py [extra_candidate.csv ...]
"""

import csv
import glob
import json
import os
import sys

from validate import simulate

PUZZLES = os.path.join("work", "puzzles.csv")
CANDIDATE_DIR = "sample submission"
OUTPUT = "submission.csv"


def load_puzzles():
    puzzles = {}
    with open(PUZZLES, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            puzzles[row["id"]] = {
                "start": json.loads(row["starting_values"]),
                "targets": set(json.loads(row["targets"])),
                "limit": int(row["value_limit"]),
                "nregs": int(row["registers"]),
            }
    return puzzles


def program_is_valid(puzzle, program):
    seen_vals, err = simulate(puzzle["start"], program, puzzle["limit"], puzzle["nregs"])
    return err is None and not (puzzle["targets"] - seen_vals)


def scan_dir(d):
    rows = []
    if not os.path.isdir(d):
        return rows
    for name in sorted(os.listdir(d)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(d, name), encoding="utf-8") as f:
            r = json.load(f)
        rows.append((r["id"], r["program"]))
    return rows


def scan_res3():
    rows = scan_dir("res3")
    rows.extend(scan_dir("res_tools"))
    return rows


def main():
    puzzles = load_puzzles()
    paths = sorted(glob.glob(os.path.join(CANDIDATE_DIR, "*.csv"))) + sys.argv[1:]
    best = {}  # pid -> (len, program)
    sources = []
    # always include the current output so merges can never regress
    if os.path.exists(OUTPUT):
        with open(OUTPUT, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sources.append((row["id"], json.loads(row["program"])))
    for path in paths:
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sources.append((row["id"], json.loads(row["program"])))
    sources.extend(scan_res3())
    for pid, program in sources:
        puzzle = puzzles.get(pid)
        if puzzle is None:
            continue
        n = len(program)
        if pid in best and n >= best[pid][0]:
            continue
        if program_is_valid(puzzle, program):
            best[pid] = (n, program)
    print("scanned %d candidate programs from %d files" % (len(sources), len(paths)))

    missing = sorted(set(puzzles) - set(best))
    if missing:
        print("no valid program found for %d puzzles, e.g. %s" % (len(missing), missing[:5]))
        sys.exit(1)

    with open(OUTPUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "program"])
        for pid in sorted(best):
            w.writerow([pid, json.dumps(best[pid][1], separators=(",", ":"))])

    total = sum(n for n, _ in best.values())
    print("wrote %s: puzzles=%d total_instructions=%d" % (OUTPUT, len(best), total))


if __name__ == "__main__":
    main()
