# Santa 2026 - The Elf Calculator

Kaggle competition solver workspace.

## What this is

Each puzzle gives a few starting values in registers 0..k-1 of 48 registers
and a list of target values. A program is a sequence of instructions
`["+",|"-",|"*",|"/", i, j, d]` computing `R[d] = R[i] op R[j]`:

- all register values must stay positive integers within `1..value_limit`,
- subtraction must stay positive, division must be exact,
- a target counts as soon as its value appears in any register at any time.

Every target of a puzzle must be produced. The competition score is the total
number of instructions across all puzzles; lower is better.

## Files

- `solver2.py` / `solver3.py` - residual-greedy planner with one- and two-op
  lookup pools (to be restored into this repo; not currently present).
- `tiny.py` - exact IDDFS solver for puzzles with `value_limit <= 100`
  (to be restored into this repo; not currently present).
- `runall.py` / `runall3.py` - chunked runs over all puzzles
  (to be restored into this repo; not currently present).
- `build2.py` - merges the best valid program per puzzle from all candidate
  submission CSVs, validates each program by simulation, and writes
  `submission.csv`.
- `validate.py` - exact referee: simulates a submission against
  `puzzles.csv` and reports instruction count plus any rule violations.
- `probe_semantics.py` - scratch script used to pin down the program
  semantics against the official sample submission.
- `puzzles.csv`, `practice_puzzles.csv` - competition data (copies;
  the extracted originals live in the ignored `work/` folder).
- `submission.csv` - current best merged submission.
- `sample submission/` - candidate submission CSVs from Kaggle downloads;
  inputs to `build2.py`'s per-puzzle best-of merge.

## How to reproduce

From a fresh checkout with `santa-2026.zip` present:

1. Extract the archive into `work/` (`puzzles.csv`, `practice_puzzles.csv`,
   `sample_submission.csv`).
2. Run `python build2.py` to merge the best valid program per puzzle from
   the candidate submissions into `submission.csv`.
3. Verify with `python validate.py work/puzzles.csv submission.csv`.

Search pipeline (the current source of improvements):

- `runall3.py` / `solver3.py` - reference-guided re-planner: replays the
  current best submission into value-level recipes, merges in a BFS value
  pool, enriches closure values with one-op completions, then iteratively
  re-picks recipes to shrink the shared closure; emits with a liveness-aware
  register allocator and replay-validates. Results land in `res3/` and are
  folded into `submission.csv` by `build2.py`. Never worse than the
  reference program per puzzle.
- `ElfCalculator/` (vendored clone of the public cakgwu/ElfCalculator
  toolkit; ignored by Git, reproducible via clone) - portfolio search with
  per-puzzle time budgets:

  ```
  cd ElfCalculator
  copy ..\work\puzzles.csv data\  (+ sample_submission.csv)
  python main.py merge ..\submission.csv
  python main.py solve --seconds 60
  python main.py polish
  python main.py reopt --seconds 30
  python main.py validate
  python main.py export
  copy submissions\submission.csv ..\candidates_elfcalc.csv
  ```

  then from the repo root fold it in with `python build2.py
  candidates_elfcalc.csv` and validate again.


## Score history

| Submission | Total instructions |
|---|---|
| Official sample | 1,490,379 |
| First greedy residual solver | 229,806 |
| Improved greedy residual solver | 219,204 |
| Best downloaded candidate (`submission_v3.csv`) | 216,069 |
| Merged best-of-per-puzzle (`submission.csv`) | 216,068 |
| Portfolio search passes + post-processing | 188,659 |
| Public frontier bank merge (`pub_frontier.csv`) | 130,890 |
| Best-of merge across public program datasets | 124,331 |

Scores above are verified locally by `validate.py` simulation; the sample
score of 1,490,379 matches the official sample submission exactly.
