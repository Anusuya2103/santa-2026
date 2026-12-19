#!/usr/bin/env python3
"""Validate a submission CSV against puzzles.csv by direct simulation.

Usage: python validate.py <puzzles.csv> <submission.csv>

Checks, per puzzle:
  - every op is one of + - * / with in-range register indices
  - operands/results stay within [-value_limit, value_limit]
  - no division by zero
  - every target value is present in some register after the program runs
Prints total instruction count and any violations.
"""

import csv
import json
import sys


def simulate(start, program, limit, nregs):
    """Simulate one puzzle.

    Rules (per competition description):
      - registers hold positive integers within 1..value_limit at all times
      - instruction [op, i, j, d]: v = R[i] op R[j], then R[d] = v
      - division must be exact; subtraction must stay positive
      - a target counts as soon as its value appears in any register
    Returns (hit_target_values, error_or_None).
    """
    regs = [0] * nregs
    seen_vals = set()
    for i, v in enumerate(start):
        if not (1 <= v <= limit):
            return None, "starting value out of range"
        regs[i] = v
        seen_vals.add(v)
    for op, a, b, out in program:
        if not (0 <= a < nregs and 0 <= b < nregs and 0 <= out < nregs):
            return None, "bad register index"
        x, y = regs[a], regs[b]
        if x == 0 or y == 0:
            return None, "read of undefined/zero register"
        if op == "+":
            v = x + y
        elif op == "-":
            v = x - y
        elif op == "*":
            v = x * y
        elif op == "/":
            if x % y != 0:
                return None, "inexact division"
            v = x // y
        else:
            return None, "unknown op %r" % op
        if not (1 <= v <= limit):
            return None, "value out of range"
        regs[out] = v
        seen_vals.add(v)
    return seen_vals, None


def main():
    puzzles_path, sub_path = sys.argv[1], sys.argv[2]
    puzzles = {}
    with open(puzzles_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            puzzles[row["id"]] = row

    total = 0
    errors = 0
    seen = set()
    with open(sub_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pid = row["id"]
            seen.add(pid)
            puz = puzzles.get(pid)
            if puz is None:
                print("unknown puzzle id %s" % pid)
                errors += 1
                continue
            program = json.loads(row["program"])
            total += len(program)
            start = json.loads(puz["starting_values"])
            targets = set(json.loads(puz["targets"]))
            limit = int(puz["value_limit"])
            nregs = int(puz["registers"])
            seen_vals, err = simulate(start, program, limit, nregs)
            if err:
                print("%s: %s" % (pid, err))
                errors += 1
                continue
            missing = targets - seen_vals
            if missing:
                print("%s: missing %d targets, e.g. %s" % (pid, len(missing), sorted(missing)[:3]))
                errors += 1

    missing_pids = set(puzzles) - seen
    if missing_pids:
        print("submission missing %d puzzles" % len(missing_pids))
        errors += 1
    print("%s: rows=%d total_instructions=%d errors=%d -> %s"
          % (sub_path, len(seen), total, errors, "VALID" if errors == 0 else "INVALID"))


if __name__ == "__main__":
    main()
