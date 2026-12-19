#!/usr/bin/env python3
"""Residual-greedy program planner for Santa 2026 - The Elf Calculator.

Pipeline per puzzle:
  1. Replay the reference program (best known submission) and lift it to
     value-level recipes: every produced value gets candidate recipes
     (op, x, y) whose operands are identified by VALUE, which lets the
     planner deduplicate repeated computations across the trace.
  2. Grow a cheap BFS pool of extra values (target-anchored pruning) and
     add its recipes to the universe as cheaper alternatives.
  3. Run iterative recipe selection: every needed value repeatedly swaps
     to the recipe whose operand subtrees minimise the shared closure
     until a fixpoint, then emit only that closure.
  4. Emit instructions with a liveness-aware register allocator and verify
     with the referee.

This guarantees every puzzle is solvable (the reference recipes alone
cover all targets) while folding in strictly cheaper alternatives.
"""

import csv
import json
import os
import sys

sys.setrecursionlimit(100000)

INF = float("inf")

CAPS4 = {1: 512, 2: 2048, 3: 1536, 4: 1024}
CAPS6 = {1: 384, 2: 640, 3: 640, 4: 640, 5: 512, 6: 384}
SMALL = 8192


# ---------------------------------------------------------------- pool BFS

def build_pool(starts, limit, targets, caps):
    """Cost-bounded BFS pool with target-anchored pruning.

    Returns {value: (cost, op, a, b)}; op None for starts; parents a, b are
    pool values of strictly smaller cost.
    """
    tlist = list(targets)
    pool = {}
    for v in starts:
        pool[v] = (0, None, None, None)
    levels = {0: list(starts)}
    allvals = list(starts)
    maxdepth = max(caps)
    for c in range(1, maxdepth + 1):
        K = set()
        for t in tlist:
            for a in allvals:
                u = t - a
                if 1 <= u <= limit:
                    K.add(u)
                u = t + a
                if u <= limit:
                    K.add(u)
                u = t * a
                if u <= limit:
                    K.add(u)
                if a > 0 and t % a == 0:
                    K.add(t // a)
        cand = {}
        for l1 in range(0, c):
            l2 = c - 1 - l1
            if l2 < l1:
                break
            if l1 not in levels or l2 not in levels:
                continue
            A = levels[l1]
            B = levels[l2] if l1 != l2 else None
            for ia, a in enumerate(A):
                loopb = A[ia:] if B is None else B
                for b in loopb:
                    v = a + b
                    if v <= limit and v not in pool and v != a and v != b:
                        cand.setdefault(v, ("+", a, b))
                    v = a * b
                    if v <= limit and v not in pool and v != a and v != b:
                        cand.setdefault(v, ("*", a, b))
                    if a > b:
                        v = a - b
                        if v not in pool and v != a and v != b:
                            cand.setdefault(v, ("-", a, b))
                    elif b > a:
                        v = b - a
                        if v not in pool and v != a and v != b:
                            cand.setdefault(v, ("-", b, a))
                    if b != 0 and a % b == 0:
                        v = a // b
                        if v not in pool and v != a and v != b:
                            cand.setdefault(v, ("/", a, b))
                    elif a != 0 and b % a == 0:
                        v = b // a
                        if v not in pool and v != a and v != b:
                            cand.setdefault(v, ("/", b, a))
        if not cand:
            continue

        def prio(v):
            if v <= SMALL or v in K:
                return 0
            for t in tlist:
                if t % v == 0:
                    return 0
                d = t - v
                if 0 < d <= SMALL:
                    return 0
            return 1

        keep0 = [v for v in cand if prio(v) == 0]
        keep1 = [v for v in cand if prio(v) == 1]
        keep0.sort()
        keep1.sort()
        cap = caps.get(c, 512)
        kept = (keep0 + keep1)[:cap]
        if kept:
            levels[c] = kept
            for v in kept:
                op, a, b = cand[v]
                pool[v] = (c, op, a, b)
            allvals.extend(kept)
    return pool


# ------------------------------------------------------- recipe universe

def ref_recipes(starts, prog, limit):
    """Lift a reference program to value-level recipes.

    Returns dict value -> list of (op, x, y) in trace order. Operands are
    identified by the VALUES held in the source registers at that point, so
    duplicate computations collapse onto the same value key.
    """
    val2reg = {}
    reg2val = {}
    for i, v in enumerate(starts):
        val2reg.setdefault(v, i)
        reg2val[i] = v
    out = {}
    for op, a, b, d in prog:
        x = reg2val.get(a)
        y = reg2val.get(b)
        if x is None or y is None:
            continue
        if op == "+":
            v = x + y
        elif op == "-":
            v = x - y
        elif op == "*":
            v = x * y
        else:
            if y == 0 or x % y != 0:
                continue
            v = x // y
        if not (1 <= v <= limit):
            continue
        lst = out.setdefault(v, [])
        rec = (op, x, y)
        if rec not in lst:
            lst.append(rec)
        reg2val[d] = v
        val2reg.setdefault(v, d)
    return out


def build_universe(pz, ref_prog):
    """recipes_by_value: value -> ordered list of (op, x, y)."""
    starts = pz["start"]
    limit = pz["limit"]
    targets = [t for t in dict.fromkeys(pz["targets"]) if t not in set(starts)]
    uni = {}
    for caps in (CAPS4, CAPS6):
        pool = build_pool(starts, limit, targets, caps)
        for v, (_c, op, a, b) in pool.items():
            if op is None:
                continue
            uni.setdefault(v, [])
            rec = (op, a, b)
            if rec not in uni[v]:
                uni[v].append(rec)
    rr = ref_recipes(starts, ref_prog, limit)
    for v, lst in rr.items():
        u = uni.setdefault(v, [])
        for rec in lst:
            if rec not in u:
                u.append(rec)
    cheap = set(starts) | set(targets)
    pool6 = build_pool(starts, limit, targets, CAPS6)
    for v, (c, op, a, b) in pool6.items():
        if c <= 3:
            cheap.add(v)
    return uni, targets, rr, sorted(cheap)


def enrich(uni, values, cheap, limit):
    """Add one-op completion recipes for `values` using cheap operands.

    For each v and each operand p, any partner q with v = p op q that
    already exists in the universe yields a recipe of a single
    instruction, provided both operands' subtrees are already available.
    This is what turns cluster targets into t2 = t1 + small_delta and
    collapses long chains into single finishing ops.
    """
    for v in values:
        lst = uni.setdefault(v, [])
        known = set(lst)
        for p in cheap:
            if p == v:
                continue
            q = v - p
            if q >= 1 and q in uni and q != v:
                rec = ("+", p, q)
                if rec not in known:
                    lst.append(rec)
                    known.add(rec)
            q = p - v
            if q >= 1 and q in uni and q != v:
                rec = ("-", p, q)
                if rec not in known:
                    lst.append(rec)
                    known.add(rec)
            if p > 0 and v % p == 0:
                q = v // p
                if q >= 1 and q in uni and q != v:
                    rec = ("*", p, q)
                    if rec not in known:
                        lst.append(rec)
                        known.add(rec)
            q = v * p
            if q <= limit and q in uni and q != v and q != p:
                rec = ("/", q, p)
                if rec not in known:
                    lst.append(rec)
                    known.add(rec)


# ------------------------------------------------------------ assembling

class Assembler:
    def __init__(self, uni, trace_values):
        self.uni = uni
        self.trace_values = trace_values
        self.recipes = {}
        self.need_memo = {}

    def choose_initial(self, mode):
        # 'bfs': prefer short BFS chains; 'trace': reproduce the reference.
        for v, lst in self.uni.items():
            pick = lst[0]
            if mode == "trace" and v in self.trace_values:
                for rec in lst:
                    if rec in self.trace_values[v]:
                        pick = rec
                        break
            self.recipes[v] = pick

    def need(self, v):
        m = self.need_memo
        if v in m:
            return m[v]
        r = self.recipes.get(v)
        if r is None:
            res = frozenset()
        else:
            _, x, y = r
            res = self.need(x) | self.need(y) | frozenset([v])
        m[v] = res
        return res

    def closure(self, targets):
        s = set()
        for t in targets:
            s |= self.need(t)
        return s

    def improve(self, values, rounds=4):
        """Iteratively swap recipes to shrink the shared closure.

        Keeps a snapshot of the best closure seen so swaps that would
        locally help but globally hurt are rolled back at the end.
        """
        best_recipes = None
        best_size = None
        for _ in range(rounds):
            self.need_memo = {}
            S = self.closure(values)
            size = len(S)
            if best_size is None or size < best_size:
                best_size = size
                best_recipes = dict(self.recipes)
            improved = False
            order = sorted(S, key=lambda v: -len(self.need(v)))
            for v in order:
                alts = self.uni.get(v)
                if not alts or len(alts) == 1:
                    continue
                cur = self.recipes[v]
                cur_size = len(self.need(cur[1]) | self.need(cur[2]))
                best = cur
                best_size_local = cur_size
                for rec in alts:
                    sz = len(self.need(rec[1]) | self.need(rec[2]))
                    if sz < best_size_local:
                        best = rec
                        best_size_local = sz
                if best is not cur:
                    self.recipes[v] = best
                    self.need_memo = {}
                    improved = True
            if not improved:
                break
        self.need_memo = {}
        final = len(self.closure(values))
        if best_size is not None and final > best_size:
            self.recipes = best_recipes
            self.need_memo = {}


def topo_order(roots, recipes, starts):
    startset = set(starts)
    order = []
    done = set()

    def visit(v):
        if v in done or v in startset:
            return
        done.add(v)
        r = recipes.get(v)
        if r is None:
            return
        _, x, y = r
        visit(x)
        visit(y)
        order.append(v)

    for t in roots:
        visit(t)
    return order


def emit_program(order, recipes, starts, nregs):
    uses = {}
    for v in order:
        r = recipes.get(v)
        if r is None:
            continue
        _, x, y = r
        uses[x] = uses.get(x, 0) + 1
        uses[y] = uses.get(y, 0) + 1
    k = len(starts)
    reg_of = {}
    for i, v in enumerate(starts):
        reg_of[v] = i
    free = [r for r in range(k, nregs)]
    free.reverse()
    prog = []
    for v in order:
        r = recipes.get(v)
        if r is None:
            continue
        op, x, y = r
        if free:
            d = free.pop()
        else:
            d = None
            for w in list(reg_of):
                if w in starts:
                    continue
                if uses.get(w, 0) == 0:
                    d = reg_of.pop(w)
                    break
            if d is None:
                return None
        prog.append([op, reg_of[x], reg_of[y], d])
        reg_of[v] = d
        for p in (x, y):
            if p in uses:
                uses[p] -= 1
                if uses[p] == 0 and p not in starts:
                    rg = reg_of.pop(p, None)
                    if rg is not None and rg >= k:
                        free.append(rg)
    return prog


def simulate_ref(starts, program, limit, nregs):
    regs = [0] * nregs
    seen = set()
    for i, v in enumerate(starts):
        regs[i] = v
        seen.add(v)
    for idx, (op, a, b, d) in enumerate(program):
        x, y = regs[a], regs[b]
        if x == 0 or y == 0:
            return None, "undefined register idx=%d op=%s a=%d b=%d ra=%d rb=%d" % (
                idx, op, a, b, regs[a], regs[b])
        if op == "+":
            v = x + y
        elif op == "-":
            v = x - y
        elif op == "*":
            v = x * y
        elif op == "/":
            if x % y != 0:
                return None, "inexact division idx=%d x=%d y=%d" % (idx, x, y)
            v = x // y
        else:
            return None, "bad op"
        if not (1 <= v <= limit):
            return None, "out of range idx=%d op=%s x=%d y=%d v=%d limit=%d d=%d regs=%s" % (
                idx, op, x, y, v, limit, d, regs[:16])
        regs[d] = v
        seen.add(v)
    return seen, None


def solve(pz, ref_prog):
    starts = pz["start"]
    limit = pz["limit"]
    nregs = pz["nregs"]
    uni, targets, trace, cheap = build_universe(pz, ref_prog)
    missing = [t for t in targets if t not in uni]
    if missing:
        return None, "targets missing from universe: %d" % len(missing)
    best = None
    for mode in ("trace", "bfs"):
        asm = Assembler(uni, trace)
        asm.choose_initial(mode)
        asm.improve(targets, rounds=4)
        # enrich closure values with one-op completions, then re-improve
        S = asm.closure(targets)
        enrich(uni, list(S) + targets, cheap, limit)
        asm.improve(targets, rounds=4)
        orderings = [
            list(targets),
            sorted(targets, key=lambda t: -len(asm.need(t))),
            sorted(targets),
        ]
        for roots in orderings:
            order = topo_order(roots, asm.recipes, starts)
            prog = emit_program(order, asm.recipes, starts, nregs)
            if prog is None:
                continue
            seen, err = simulate_ref(starts, prog, limit, nregs)
            if err is not None or (set(pz["targets"]) - seen):
                continue
            if best is None or len(prog) < best["n"]:
                best = {"id": pz["id"], "n": len(prog), "program": prog}
            break
    if best is None or (ref_prog and len(ref_prog) < best["n"]):
        if ref_prog:
            return {"id": pz["id"], "n": len(ref_prog),
                    "program": [list(i) for i in ref_prog]}, "fallback: reference"
        return None, "no valid emission"
    return best, None


# ----------------------------------------------------------------- I/O

def load_puzzles(path):
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["id"]] = {
                "id": row["id"],
                "start": json.loads(row["starting_values"]),
                "targets": json.loads(row["targets"]),
                "limit": int(row["value_limit"]),
                "nregs": int(row["registers"]),
            }
    return out


def load_reference(path):
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["id"]] = json.loads(row["program"])
    return out


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "puzzles.csv"
    puzzles = load_puzzles(path)
    ref = load_reference("submission.csv")
    ids = sys.argv[2:] or sorted(puzzles)[:25]
    tot = 0
    ref_tot = 0
    for pid in ids:
        pz = puzzles[pid]
        r, reason = solve(pz, ref.get(pid) or [])
        rn = len(ref.get(pid) or [])
        ref_tot += rn
        if r is None:
            print("%s: FAILED (%s)" % (pid, reason))
        else:
            tot += r["n"]
            tag = " (fallback ref)" if reason else ""
            print("%s: n=%d (ref %d) targets=%d%s" % (pid, r["n"], rn, len(pz["targets"]), tag))
    print("puzzles=%d new_total=%d ref_total=%d avg=%.2f ref_avg=%.2f"
          % (len(ids), tot, ref_tot, tot / max(1, len(ids)), ref_tot / max(1, len(ids))))
