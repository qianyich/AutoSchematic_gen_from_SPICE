# Placement solver

Module `schemgen.solver`, settings in `configs/layout.json`.

The solver replaces the simple placer of `schemgen.simple_layout` (devices ranked by a Borda count on a grid of pitch 100, docs/GNN.md 7).
It reads the probabilities of a prediction file (docs/GNN.md 6) as constraints with confidences and returns exact positions.
The results of section 4 are routed by the simple router of `schemgen.simple_layout`. The pipeline routes with the grid router (`docs/ROUTER.md`).

## 1. Use

```bash
python scripts/generate_core40.py --predictions data/runs/supervised_balanced_s1/pred_core40.json --placer solver --out data/schematics/solver/supervised_balanced_s1
```

```bash
python scripts/evaluate_gnn_core40.py --schematics data/schematics/solver/supervised_balanced_s1 --out data/results/solver/supervised_balanced_s1.csv --summary data/results/solver/supervised_balanced_s1.json
```

- `--placer solver` reads `configs/layout.json` (or `--config FILE`); `--set KEY=VALUE` overrides single settings.
- `--mode oracle --placer solver` places the devices from the reference labels: the ceiling of the solver with this router. Use `--set gate_side=none` with it, as the oracle already has the right gate sides.
- The output folder gets `solver_log.json`: the settings, and per case the solver status, the numbers of hard and soft constraints, the dropped hard constraints and the time.
- `scripts/tune_solver.py` scores a setting on the validation cells (never on Core40); `--placer simple` scores the simple placer on the same cells.

From Python:

```python
from schemgen.solver import SolverOptions, solve_placement, generate_from_positions

options = SolverOptions.from_config()                      # configs/layout.json
positions = solve_placement(cell, prediction, options)     # index -> (x, y, rotation, mirror)
schematic = generate_from_positions(netlist, name, positions)
```

## 2. Model

CP-SAT (OR-Tools), one integer variable per coordinate in grid units (10).

| Part | Rule |
|---|---|
| Orientation | Fixed before placement: the argmax of the `orient` head gives the rotation and mirror of each symbol, so boxes and pin offsets are known. |
| No overlap | Hard. Device boxes enlarged by `margin` on every side (`AddNoOverlap2D`). |
| Column and row order (`h3`, `v3`) | The most likely class of a pair: hard when p ≥ `hard_p`, soft when `soft_p` ≤ p < `hard_p` with weight `round(weight_scale · log(p / (1 - p)))`, left out below. "left": x_j + `pitch_x` ≤ x_i on box centres; "same": x_j = x_i. Rows the same with `pitch_y`. |
| Relation (`rel`) | Optional (`use_rel`): soft constraints with the S_rel rule (the larger centre offset decides). |
| Mirrored pairs (`sym`) | Pairs of the same MOS or BJT kind: y_i = y_j and x_i + x_j = s_k, hard from `sym_hard_p`, soft from `sym_soft_p`. One axis s_k per pair; `lambda_axis` · \|s_k - S\| pulls all axes to one axis S. |
| Objective | soft penalties + `lambda_wl` · half-perimeter wirelength of the signal nets + `lambda_area` · (width + height) + `lambda_rail` · (supply devices up, ground devices down). |
| Contradictions | Hard constraints are added from the most confident down; one that contradicts those already kept (a cycle of order relations, or a pair forced onto one point) becomes soft. If CP-SAT still finds no solution, the least confident hard constraints are dropped in steps of 2 %. Every drop is logged. |
| Gate sides | After placement, each predicted mirrored pair in one row gets opposite gate sides (`gate_side`): "rule" inwards for a shared control net and outwards otherwise (as `simple_layout.apply_gate_rule`), "wire" the choice with the shorter control wires, "none" the predicted sides. The pair keeps one rotation and differs in mirror. |
| Budget | `time_limit` seconds per circuit, `workers` CP-SAT workers. |

Two changes from the first plan:

- **One axis per mirrored pair, not per group of pairs that share a device.** A device can be mirrored with two partners (a row A-B-C with A-B and B-C mirrored); one axis would put A on C, which made every hard symmetry infeasible. With an axis per pair and the pull to one axis, nothing is lost.
- **Contradicting hard constraints become soft instead of being dropped.** "same" holds within a tolerance (docs/GNN.md 2.2), so it is not transitive and exact equalities can contradict each other even on reference labels.

A third change: the least centre distance of an order relation is `pitch_x` (or `pitch_y`), or more when the two boxes need it (a tall op-amp box above a MOS). With a fixed pitch, such a relation forced an overlap, and CP-SAT dropped hundreds of good constraints to escape it.

**Time limit.** The budget is CP-SAT's deterministic time (`time_limit`, a count of work of about a second each), not wall time, and several workers run interleaved. Wall time is capped at 20 × `time_limit` only to stop a stuck run. A solve that stops at the time limit is FEASIBLE, not OPTIMAL, and it can give another placement in another run. In one run of the pipeline on Core40, 16 of the 40 solves stopped at the time limit.

## 3. Settings

`configs/layout.json`, tuned on 80 validation cells (seeded sample of `data/gnn/val.jsonl`, predictions of `supervised_balanced_s1`), never on Core40. Each row changes one setting from the base; budget 2 per cell.

| Setting | s_rel | s_orient | symmetry offset | mirrored | area | labels | crossings |
|---|---|---|---|---|---|---|---|
| simple placer (reference) | 0.625 | 0.700 | 6.43 | 0.62 | 32.8 | 11.0 | 5.8 |
| base (`margin` 20, pitch 80 × 80, λ_wl 1, λ_area 0.5, λ_axis 2, gate rule) | 0.657 | 0.684 | 2.50 | 0.78 | 15.9 | 14.4 | 1.3 |
| `gate_side` wire | 0.657 | **0.691** | 2.50 | 0.78 | 15.9 | 14.2 | 1.3 |
| `use_rel` true | 0.656 | 0.681 | 3.28 | 0.78 | 9.4 | 14.9 | 1.3 |
| `lambda_rail` 1 | 0.649 | 0.682 | 3.09 | 0.77 | 9.4 | 14.3 | 1.1 |
| `lambda_wl` 2 | 0.645 | 0.675 | 2.13 | 0.78 | 7.2 | 14.5 | 1.2 |
| `lambda_area` 2 | 0.656 | 0.682 | 2.59 | 0.78 | **8.7** | 14.6 | 1.4 |
| `lambda_axis` 0.5 | 0.643 | 0.689 | 2.53 | 0.79 | 8.3 | 14.2 | 1.3 |
| pitch 80 × 100 | 0.611 | 0.682 | 2.99 | 0.77 | 9.8 | 14.2 | 1.5 |

Chosen: the base with `gate_side` "wire" and `lambda_area` 2. The S_rel terms (`use_rel`) and the rail pull (`lambda_rail`) did not help on validation and stay off; `lambda_rail` is the switch to enforce "supply up, ground down" if it becomes a hard requirement. No solver setting lowered the labels: they come from the simple router (section 5).

## 4. Results on Core40

Mean of the `supervised_balanced` predictions of seeds 0, 1 and 2, the same simple router, scored by `scripts/evaluate_gnn_core40.py`. Labels are counted from the drawings. Budget 10 per circuit, 8 workers; a whole run of 40 cases takes about 3 minutes on an 8-core laptop, the slowest case 12 s.

| Placer | valid % | s_rel | s_orient | s_cross | crossings | bends | labels | symmetry offset | mirrored pairs | area |
|---|---|---|---|---|---|---|---|---|---|---|
| simple placer (reproduced) | 100 | 0.522 | 0.657 | **0.396** | 4.93 | 11.2 | **9.8** | 4.49 | 0.36 | 31.5 |
| **solver** | 100 | **0.575** | 0.659 | 0.320 | **1.05** | **7.6** | 11.7 | **1.19** | **0.80** | **5.8** |
| target | 100 | ≥ 0.60 | | | | | | ≤ 2.0 | ≥ 0.85 | ≤ 15 |

Standard deviation over the three seeds: s_rel 0.004, symmetry offset 0.08, mirrored pairs 0.04, area 0.24.
Seed 1 alone (the development checkpoint, the simple placer in brackets): s_rel 0.575 (0.536), symmetry offset 1.11 (4.19), mirrored pairs 0.85 (0.36), area 5.6 (29.7).

By tier, seed 1:

| Tier | s_rel | mirrored pairs | symmetry offset | area | crossings |
|---|---|---|---|---|---|
| Easy | 0.593 | 0.94 | 0.19 | 4.5 | 0.2 |
| Medium | 0.578 | 0.85 | 1.07 | 5.8 | 0.7 |
| Hard | 0.535 | 0.77 | 2.25 | 7.0 | 3.3 |

Oracle (reference labels, `gate_side` none), solver against simple placer: s_rel 0.862 (0.861), s_orient 0.998 (0.998), mirrored pairs 1.00 (1.00), area 14.8 (22.4), symmetry offset 1.67 (2.12), labels 7.5 (7.6), crossings 1.48 (1.43).

What the numbers say:

- **Met:** valid 100 %, symmetry offset 1.19 (≤ 2.0), area 5.8 (≤ 15). Crossings drop from 4.9 to 1.1 and bends from 11.2 to 7.6.
- **Not met: s_rel 0.575 (target 0.60).** The solver follows the predictions closely: with the reference labels it reaches 0.862. The gap is in the predictions: a pair relation with 0.5 ≤ p < 0.9 is right about two times in three. Better predictions move this number more than the solver can.
- **Not met: mirrored pairs 0.80 (target 0.85).** A pair can only be mirrored when it is predicted as one; at p(sym) ≥ 0.5 the GNN finds 76 % of the reference pairs. Seed 1 reaches 0.85, seeds 0 and 2 reach 0.75 and 0.80.
- **Worse: labels 11.7 against 9.8, s_cross 0.32 against 0.40.** The tighter placement leaves the simple router less room, so it labels more nets. s_cross measures closeness to the reference crossing count (1.8 on average); the solver drawings now often have fewer crossings than the reference, which this score also counts as a difference. Both belong to the router (`docs/ROUTER.md`).
- **The oracle symmetry offset (1.67) stays above the ≤ 1.0 that the plan hoped for.** The cases with the largest offsets have them in the human drawings too (Bandgap-01: 4.18 for the solver, 4.31 for the reference): they hold several symmetric structures at different x, which one axis cannot serve, and the hard reference relations keep that structure.

## 5. Known limits

- With the simple router, one overlap remains in LDO-07 for every placer: it draws the VDD marker of the op-amp U1 inside U1's own box. The grid router does not (`docs/ROUTER.md` 2).
- The results of section 4 predate a fix of the op-amp symbol. The old symbol put pin 1 on the input side, but in Core40 pin 1 is the output, so op-amps faced the wrong way. Pin 1 now sits alone on one side.
- Hard tier: s_rel 0.535 and symmetry offset 2.25. More soft terms per pair make the model slower to solve; a larger budget or a decomposition by blocks would help there.
- Rules can be written as a prediction file and run through this solver unchanged.
