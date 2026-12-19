#!/usr/bin/env python3
import sys
from solver3 import (Assembler, build_universe, emit_program, topo_order,
                     simulate_ref, load_puzzles, load_reference)

pid = sys.argv[1] if len(sys.argv) > 1 else "scored_0001"
puzzles = load_puzzles("puzzles.csv")
ref = load_reference("submission.csv")
pz, rp = puzzles[pid], ref[pid]
uni, targets, trace, cheap = build_universe(pz, rp)
print("uni size", len(uni), "targets", len(targets))
asm = Assembler(uni, trace)
asm.choose_initial("trace")
asm.improve(targets, rounds=4)
S = asm.closure(targets)
print("closure size", len(S), "ref len", len(rp))
missing_recipe = [v for v in S if v not in uni]
print("closure values lacking recipe entries:", len(missing_recipe))
# check ancestry resolvable: every recipe operand must be start or have recipe
startset = set(pz["start"])
bad = []
for v in S:
    r = asm.recipes.get(v)
    if r is None:
        continue
    _, x, y = r
    for p in (x, y):
        if p not in startset and p not in uni:
            bad.append((v, p))
print("operands outside universe:", len(bad), bad[:5])
order = topo_order(targets, asm.recipes, pz["start"])
print("order len", len(order))
prog = emit_program(order, asm.recipes, pz["start"], pz["nregs"])
print("emit:", "FAILED" if prog is None else "ok len=%d" % len(prog))
if prog is not None:
    seen, err = simulate_ref(pz["start"], prog, pz["limit"], pz["nregs"])
    print("simulate err:", err)
    print("missing targets:",
          len(set(pz["targets"]) - seen) if seen else "n/a")
    print(sorted(set(pz["targets"]) - seen)[:5])
