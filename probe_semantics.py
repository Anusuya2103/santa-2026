#!/usr/bin/env python3
"""Probe candidate program semantics against the official sample submission."""
import csv, json, itertools

puz = {}
with open("work/puzzles.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        puz[row["id"]] = row

subs = []
with open("work/sample_submission.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        subs.append(row)
subs = subs[:5]

def div_trunc(x, y):
    q = abs(x) // abs(y)
    return q if (x >= 0) == (y >= 0) else -q

def div_floor(x, y):
    return x // y

def sim(prog, puz_row, layout, oporder, div):
    start = json.loads(puz_row["starting_values"])
    targets = set(json.loads(puz_row["targets"]))
    limit = int(puz_row["value_limit"])
    n = int(puz_row["registers"])
    regs = [0]*n
    if layout == "front":
        for i, v in enumerate(start): regs[i] = v
    else:
        for i, v in enumerate(start): regs[n-len(start)+i] = v
    for ins in prog:
        if oporder == "abc_out":
            op, a, b, out = ins
        elif oporder == "out_ab":
            op, out, a, b = ins
        x, y = regs[a], regs[b]
        if op == "+": v = x + y
        elif op == "-": v = x - y
        elif op == "*": v = x * y
        elif op == "/":
            if y == 0: return None
            v = div(x, y)
        else: return None
        if v < -limit or v > limit: return None
        regs[out] = v
    return len(targets & set(regs)), len(targets)

results = {}
for layout in ("front", "back"):
    for oporder in ("abc_out", "out_ab"):
        for divname, div in (("trunc", div_trunc), ("floor", div_floor)):
            hits = tot = ok = 0
            for s in subs:
                r = sim(json.loads(s["program"]), puz[s["id"]], layout, oporder, div)
                if r is None:
                    ok = -999; break
                hits += r[0]; tot += r[1]
            results[(layout, oporder, divname)] = (hits, tot, ok)
            print(layout, oporder, divname, "->", hits, "/", tot, "aborted" if ok == -999 else "")
