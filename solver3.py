#!/usr/bin/env python3
"""Residual-greedy program planner for Santa 2026 - The Elf Calculator.

Per puzzle:
  1. Build a pool of cheap reachable values (positive ints within
     value_limit) from the starting registers by cost-bounded BFS over
     +, -, *, / (exact division), with per-level caps biased toward
     small constants, divisors of targets and values close below targets.
  2. Relax a cost/recipe table over targets, where operands may come from
     the pool, the starts, or other targets (this exploits target
     clusters: t2 = t1 + small_delta costs one instruction once t1 and
     the delta exist).
  3. Re-pick per-target recipes to minimise the shared closure size
     (instruction count) rather than their isolated cost.
  4. Emit the straight-line program with a liveness-aware register
     allocator and verify it with the referee in validate.py.

solve(pid, puzzle_dict) returns {"id", "n", "program"} or None.
"""

import json
import os
import sys

sys.setrecursionlimit(100000)

INF = float("inf")

# depth -> cap on values kept per BFS level
CAPS4 = {1: 512, 2: 2048, 3: 1536, 4: 1024}
CAPS5 = {1: 768, 2: 3072, 3: 2560, 4: 1536, 5: 768}
SMALL = 8192  # "small constant" band used for pool pruning and delta recipes


def build_pool(starts, limit, targets, caps):
    """Cost-bounded BFS value pool. Returns {value: (cost, op, a, b)}.

    op is None for starting values. Parents a, b are pool values (or starts)
    of strictly smaller cost.
    """
    tset = list(targets)
    pool = {}
    for v in starts:
        pool[v] = (0, None, None, None)
    levels = {0: list(starts)}
    maxdepth = max(caps)
    for c in range(1, maxdepth + 1):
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
                    if a == b:
                        pass  # a op a is still useful (doubling); allow
                    v = a + b
                    if v <= limit and v not in pool:
                        cand.setdefault(v, ("+", a, b))
                    v = a * b
                    if v <= limit and v not in pool:
                        cand.setdefault(v, ("*", a, b))
                    if a > b:
                        v = a - b
                        if v <= limit and v not in pool:
                            cand.setdefault(v, ("-", a, b))
                    elif b > a:
                        v = b - a
                        if v <= limit and v not in pool:
                            cand.setdefault(v, ("-", b, a))
                    if b != 0 and a % b == 0:
                        v = a // b
                        if v not in pool:
                            cand.setdefault(v, ("/", a, b))
                    elif a != 0 and b % a == 0:
                        v = b // a
                        if v not in pool:
                            cand.setdefault(v, ("/", b, a))
        if not cand:
            continue
        # prune: keep small constants, divisors of targets, and values just
        # below a target (delta recipes) first.
        def prio(v):
            if v <= SMALL:
                return 0
            for t in tset:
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
        levels[c] = kept
        for v in kept:
            op, a, b = cand[v]
            pool[v] = (c, op, a, b)
    return pool


def enumerate_recipes(t, a, cost_of):
    """Yield (cost, op, x, y) with x op y == t, given operand candidate a."""
    out = []
    if a == t:
        return out
    ca = cost_of(a)
    # t = a + b
    b = t - a
    cb = cost_of(b)
    if b >= 1 and cb is not None:
        out.append((ca + cb + 1, "+", a, b))
    # t = a - b
    b = a - t
    cb = cost_of(b)
    if b >= 1 and cb is not None:
        out.append((ca + cb + 1, "-", a, b))
    # t = b - a
    b = t + a
    cb = cost_of(b)
    if cb is not None:
        out.append((ca + cb + 1, "-", b, a))
    # t = a * b
    if a > 0 and t % a == 0:
        b = t // a
        cb = cost_of(b)
        if b >= 1 and cb is not None:
            out.append((ca + cb + 1, "*", a, b))
    # t = a / b
    if t >= 1 and a % t == 0:
        b = a // t
        cb = cost_of(b)
        if b >= 1 and cb is not None:
            out.append((ca + cb + 1, "/", a, b))
    # t = b / a
    b = t * a
    cb = cost_of(b)
    if cb is not None:
        out.append((ca + cb + 1, "/", b, a))
    fixed = []
    for c, op, x, y in out:
        if x == y == t:
            continue
        fixed.append((c, op, x, y))
    return fixed


def relax_targets(targets, pool):
    """Cost/recipe relaxation over targets; operands may be pool values,
    starts or other targets. Returns {t: [(cost, op, x, y), ...]} with the
    best recipes first (bounded list), and the best cost per target."""
    pool_cost = {v: rec[0] for v, rec in pool.items()}
    tc = {}
    for t in targets:
        tc[t] = pool_cost.get(t, INF)
    store = {t: [] for t in targets}
    operands = list(pool.keys()) + list(targets)
    for _sweep in range(6):
        changed = False

        def cost_of2(v):
            if v in pool_cost:
                return pool_cost[v]
            return tc.get(v, INF)

        for t in targets:
            best = None
            for a in operands:
                ca = cost_of2(a)
                if ca is INF or a == t:
                    continue
                for cand in enumerate_recipes(t, a, cost_of2):
                    if best is None or cand[0] < best[0]:
                        best = cand
            if best is not None and best[0] < tc[t]:
                tc[t] = best[0]
                changed = True
            if best is not None:
                lst = store[t]
                if best not in lst:
                    lst.append(best)
        if not changed:
            break
    for t in targets:
        store[t].sort(key=lambda r: r[0])
        store[t] = store[t][:24]
    return tc, store


class Assembler:
    def __init__(self, pool, targets):
        self.pool = pool
        self.recipes = {}  # value -> (op, x, y)
        for v, (_c, op, a, b) in pool.items():
            if op is not None:
                self.recipes[v] = (op, a, b)
        self.need_memo = {}

    def set_target_recipes(self, target_recipe):
        for t, r in target_recipe.items():
            if r is not None:
                self.recipes[t] = (r[1], r[2], r[3])
            else:
                self.recipes.pop(t, None)

    def need(self, v, seen=None):
        """Set of non-start values required to produce v (inclusive)."""
        if v in self.need_memo:
            return self.need_memo[v]
        if seen is None:
            seen = set()
        r = self.recipes.get(v)
        if r is None:
            res = frozenset()
        else:
            _, x, y = r
            res = set([v])
            for p in (x, y):
                if p in self.recipes or p in self.need_memo:
                    res |= self.need(p)
            res = frozenset(res)
        self.need_memo[v] = res
        return res


def emit_program(order, recipes, starts, nregs):
    """Register-allocate and emit instructions for values in `order`.

    Returns list of [op, i, j, d] or None if allocation fails.
    """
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
    free = list(range(k, nregs))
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
            victim = None
            for w, rg in reg_of.items():
                if w in uses and uses[w] == 0 and w not in starts:
                    victim = w
                    d = rg
                    break
            if victim is None:
                return None
            del reg_of[victim]
        ra = reg_of[x]
        rb = reg_of[y]
        prog.append([op, ra, rb, d])
        reg_of[v] = d
        for p in (x, y):
            uses[p] -= 1
            if uses[p] == 0 and p not in starts:
                rg = reg_of.get(p)
                if rg is not None and rg >= k:
                    free.append(rg)
                    # value stays counted; register reused later
    return prog


def topo_order(targets, recipes, starts):
    """DFS emission order: parents before children, lazily scheduled."""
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

    for t in targets:
        visit(t)
    return order


def solve(pz):
    starts = pz["start"]
    tset_all = set(starts)
    targets = [t for t in dict.fromkeys(pz["targets"]) if t not in tset_all]
    limit = pz["limit"]
    nregs = pz["nregs"]
    for caps, extra_sweeps in ((CAPS4, 2), (CAPS5, 4)):
        pool = build_pool(starts, limit, targets, caps)
        tc, store = relax_targets(targets, pool)
        if any(tc[t] is INF for t in targets):
            continue
        asm = Assembler(pool, targets)
        # greedy marginal selection of per-target recipes
        choice = {}
        for t in targets:
            choice[t] = store[t][0] if store[t] else None
        for _pass in range(extra_sweeps + 1):
            asm.set_target_recipes(choice)
            asm.need_memo = {}
            S = set()
            for t in targets:
                S |= asm.need(t)
            improved = False
            for t in sorted(targets, key=lambda t: -len(asm.need(t))):
                cur = choice[t]
                cur_marg = None
                if cur is not None:
                    cur_marg = len(asm.need(cur[2]) | asm.need(cur[3]))
                best = cur
                best_marg = cur_marg if cur_marg is not None else INF
                for cand in store[t]:
                    m = len(asm.need(cand[2]) | asm.need(cand[3]))
                    if m < best_marg or (m == best_marg and cand[0] < (cur[0] if cur else INF)):
                        best = cand
                        best_marg = m
                if best is not cur:
                    improved = True
                choice[t] = best
            if not improved:
                break
        asm.set_target_recipes(choice)
        asm.need_memo = {}
        S = set()
        for t in targets:
            S |= asm.need(t)
        order = topo_order(targets, asm.recipes, starts)
        prog = emit_program(order, asm.recipes, starts, nregs)
        if prog is None:
            continue
        seen_vals, err = simulate_ref(starts, prog, limit, nregs)
        if err is None and not (set(pz["targets"]) - seen_vals):
            return {"id": pz["id"], "n": len(prog), "program": prog}
    return None


def simulate_ref(starts, program, limit, nregs):
    """Local copy of the referee loop (kept in sync with validate.py)."""
    regs = [0] * nregs
    seen = set()
    for i, v in enumerate(starts):
        regs[i] = v
        seen.add(v)
    for op, a, b, d in program:
        x, y = regs[a], regs[b]
        if x == 0 or y == 0:
            return None, "undefined register"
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
            return None, "bad op"
        if not (1 <= v <= limit):
            return None, "out of range"
        regs[d] = v
        seen.add(v)
    return seen, None


def load_puzzles(path):
    import csv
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


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "puzzles.csv"
    ids = sys.argv[2:] or None
    puzzles = load_puzzles(path)
    sel = [puzzles[i] for i in ids] if ids else list(puzzles.values())
    # default smoke test: first 25 puzzles
    sel = sel[:25] if not ids else sel
    tot = 0
    for pz in sel:
        r = solve(pz)
        if r is None:
            print("%s: FAILED" % pz["id"])
        else:
            tot += r["n"]
            print("%s: n=%d targets=%d" % (pz["id"], r["n"], len(pz["targets"])))
    print("puzzles=%d total=%d avg=%.2f" % (len(sel), tot, tot / max(1, len(sel))))
