#!/usr/bin/env python3
"""Diagnose how the reference submission builds one puzzle's targets."""
import csv, json, sys
from solver3 import load_puzzles

pid = sys.argv[1] if len(sys.argv) > 1 else "scored_0001"
puz = load_puzzles("puzzles.csv")[pid]
print("starts", puz["start"], "limit", puz["limit"], "nregs", puz["nregs"])
print("targets", sorted(puz["targets"]))

path = "sample submission/submission_v3.csv"
prog = None
with open(path, newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        if row["id"] == pid:
            prog = json.loads(row["program"])
            break
print("program length", len(prog))

regs = [0] * puz["nregs"]
for i, v in enumerate(puz["start"]):
    regs[i] = v
tset = set(puz["targets"])
hits = []
for op, a, b, d in prog:
    x, y = regs[a], regs[b]
    if op == "+":
        v = x + y
    elif op == "-":
        v = x - y
    elif op == "*":
        v = x * y
    else:
        v = x // y
    regs[d] = v
    tag = " <== target" if v in tset else ""
    print("%s r%d = r%d(%d) %s r%d(%d) = %d%s" % (op, d, a, x, op, b, y, v, tag))
print("final regs", regs)
