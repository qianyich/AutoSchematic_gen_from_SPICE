# Tasks after the first GNN version

Status: 2026-11-19. This file gives each member the next task in detail: what to build, the interface, the steps, and the numbers that say it is done.
It builds on `docs/FORMAT.md`, `docs/METRICS.md`, `docs/GNN.md` and the results of `docs/GNN_REPORT.md`.

## 0. Shared ground

### 0.1 One pipeline for every method

```
netlist --(T1)--> Cell --(constraint source: GNN, rules or oracle)--> prediction file --(T6 solver)--> positions, orientations
        --(T4 router)--> Schematic --(T2 checks and scores)--> CSV and summary
```

- **The prediction file is the interface between the constraint sources and the solver** (`docs/GNN.md` 6): for each device the probabilities of the 16 orientation classes, for each pair (i, j), i < j, the probabilities of `rel` (left, right, above, below), `h3` (left, same, right), `v3` (above, same, below) and `sym` (no, yes). The GNN writes it (`scripts/train_gnn.py predict`), the oracle builds it from the reference labels (`schemgen.simple_layout.one_hot_prediction`), and the rule method (T5) writes it too. Then the comparison of rules and GNN differs only in the constraint source (reviewer comment 6).
- **The schematic file is the output** (FORMAT 2). Keep the device names of the netlist, integer points on the grid of 10, and `source` naming your generator.
- **Every method is scored with the same script**: `scripts/evaluate_gnn_core40.py` (the AMSchem scores of METRICS 7 and the layout metrics of `docs/GNN.md` 8.2). `scripts/evaluate_core40.py` gives the AMSchem table alone.

### 0.2 Where things are

On ie4090 the project is `/media/cgy/disk1/EECE7398_DL/Final_Project` (branch `gnn-placement`), and `data/` links to `/media/cgy/disk1/data/schemgen`:

| What | Path |
|---|---|
| Core40 benchmark and its converted references | `data/amschem/core40/`, `data/schematics/core40/` |
| GNN dataset (train, val, Core40 test) | `data/gnn/*.jsonl`, also public on Hugging Face: [`GvineQQ/schemgen-gnn-data`](https://huggingface.co/datasets/GvineQQ/schemgen-gnn-data) |
| GNN weights, and Core40 predictions of every run | `data/runs/<config>_s<seed>/best.pt` and `pred_core40.json`; weights public: [`GvineQQ/schemgen-placement-gnn`](https://huggingface.co/GvineQQ/schemgen-placement-gnn) |
| Drawings and scores of every run | `data/schematics/gnn/<run>/`, `data/results/gnn/<run>.{csv,json}` |

Python: the schemgen modules need 3.10+ (`~/anaconda3/bin/python` on ie4090); PyTorch code runs in `torchtutorial` (3.9). No task below needs a GPU except T8.

### 0.3 Numbers to beat

Core40, all 40 cases. The GNN row is `supervised_balanced`, mean of seeds 0 to 2, drawn by the simple placer and router of `schemgen.simple_layout`.
"Labels" is the mean number of net labels per drawing: a net joined only by name is harder to read than a wired one.

| Method | valid % | s_rel | s_orient | s_cross | crossings | bends | labels | symmetry offset | mirrored pairs | area |
|---|---|---|---|---|---|---|---|---|---|---|
| grid, no model | 100 | 0.271 | 0.675 | 0.163 | 0.25 | 4.3 | 21.2 | 3.11 | 0.00 | 5.0 |
| GNN + simple layout | 100 | 0.522 | 0.657 | 0.396 | 4.93 | 11.2 | 9.8 | 4.49 | 0.36 | 31.5 |
| oracle labels + simple layout | 100 | 0.861 | 0.998 | 0.312 | 1.43 | 9.8 | 7.6 | 2.12 | 1.00 | 22.4 |
| AMSchem | 100 | 0.752 | 0.795 | 0.483 | 6.83 | 20.2 | 9.5 | 1.41 | 0.72 | 13.0 |
| human reference (34 valid) | 85 | - | - | - | 1.79 | 9.6 | 0 | 0.93 | 0.98 | 10.7 |

Area is normalised: bounding-box area / (median device height² × devices). The grid has few crossings only because it labels most nets. The converted human references have no labels: their net names are free text.

### 0.4 Order of work

T5 (rules) and T6 (solver) can start now and in parallel: T6 can be developed on the oracle and GNN prediction files that already exist. T4 (router) can start now on the oracle placements and plugs in after T6. T3 (Level 1) and the T2 follow-ups are independent. The final comparison (section 7) needs T4, T5 and T6.

## 1. Asad Ullah Waraich: T6 placement solver

**Goal.** Replace `place_from_predictions` of `schemgen.simple_layout` (devices ranked by a Borda count on a grid of pitch 100) with a constraint solver that reads the probabilities and returns exact coordinates.

**Interface.** A new module `src/schemgen/solver.py`:

```python
def solve_placement(cell: Cell, prediction: dict, options: SolverOptions) -> dict[int, tuple[int, int, int, bool]]:
    """Device index -> (x, y, rotation, mirror). x and y are multiples of 10."""
```

Place each device with `simple_layout.place_symbol(name, kind, pins, (x, y), rotation, mirror)`, then route with `simple_layout.route` (later the T4 router). Add a function `generate_from_positions(netlist, name, positions)` next to `generate`, and an option `--placer solver` to `scripts/generate_core40.py`.

**Steps.**

1. Tool: OR-Tools CP-SAT (`pip install ortools`). One integer variable per coordinate, in units of 10.
2. Hard constraints:
   - no overlap of the device boxes, each enlarged by a margin of 20 (`AddNoOverlap2D` on interval variables);
   - for every pair whose most likely `h3` class has p ≥ 0.9: left gives `x_j + pitch_x ≤ x_i`, right gives `x_j ≥ x_i + pitch_x`, same gives `x_j = x_i`. The same for `v3` with `pitch_y`.
3. Soft constraints: pairs with 0.5 ≤ p < 0.9 become a Boolean that pays `round(10 × log(p / (1 - p)))` when broken. Pairs with p < 0.5 are left out.
4. Symmetry: for every pair with `sym` p(yes) ≥ 0.5 and the same kind, `y_i = y_j` (hard) and `x_i + x_j = 2 a_k`, where `a_k` is the axis of the group: pairs that share a device share an axis. A soft term pulls every axis toward one axis of the circuit.
5. Objective: the soft penalties + `λ_wl` × the half-perimeter wirelength of each signal net (min and max variables of its pin points) + `λ_area` × (width + height). Start with `λ_wl = 1`, `λ_area = 0.5`. Tune them on the validation cells (`data/gnn/val.jsonl`, with `train_gnn.py predict --records`), not on Core40.
6. Pitches: use separate `pitch_x` and `pitch_y`. The relation of a diagonal pair depends on the ratio of its two offsets (METRICS 7, notes), which is one reason why the oracle reaches only 0.861 with the single pitch of the simple placer. Try 3 ratios on validation.
7. Orientation: take the direction from the `orient` head (argmax), then choose the side of each predicted mirrored pair after placement. `simple_layout.apply_gate_rule` is a first rule (inwards for a shared gate net, outwards otherwise); `docs/GNN_REPORT.md` 3.4 shows that it doubles the mirrored pairs (0.36 to 0.77) without raising S_orient, so try also the side that shortens the gate wires.
8. Infeasible model: drop the hard constraints in increasing order of confidence until a solution exists; time limit 10 s per circuit; log what was dropped.

**Done when** (Core40, the predictions of `supervised_balanced` seeds 0 to 2, scored with `evaluate_gnn_core40.py`):

| Metric | simple placer | target |
|---|---|---|
| valid | 100 % | 100 % |
| s_rel | 0.522 | ≥ 0.60 |
| symmetry offset | 4.49 | ≤ 2.0 |
| mirrored pairs | 0.36 | ≥ 0.85 |
| area | 31.5 | ≤ 15 |

With the oracle prediction file (`--mode oracle`), the solver alone should keep s_rel ≥ 0.86 and bring the symmetry offset from 2.12 to ≤ 1.0.

**Check.**

```bash
python scripts/generate_core40.py --predictions data/runs/supervised_balanced_s0/pred_core40.json --placer solver --out data/schematics/solver/supervised_balanced_s0
```

```bash
python scripts/evaluate_gnn_core40.py --schematics data/schematics/solver/supervised_balanced_s0 --out data/results/solver/supervised_balanced_s0.csv --summary data/results/solver/supervised_balanced_s0.json
```

Write the settings and the results in a short `docs/SOLVER.md`.

## 2. Asad Ullah Waraich: T4 router and renderer

**Goal.** Replace `simple_layout.route` (an L-shaped wire per spanning-tree edge, a label for every edge that does not fit) with a router that wires more nets with fewer crossings and bends.

**Interface.** The same signature, in a new module `src/schemgen/router.py`:

```python
def route(cell: Cell, devices: list[PlacedDevice], options: RouterOptions) -> tuple[list[Marker], list[Wire], list[Label]]:
```

The output must keep FORMAT 2.4 (no connection point inside a wire; a T connection is three wire ends at one point) and the AMSchem validity: no two nets touch or overlap, Manhattan segments only, no segment through a device that has no pin on its net. `schemgen.agreement.check_validity(schematic, netlist)` must return `[]` for every case.

**Steps.**

1. Routing grid at 10 units. Blocked cells: device boxes plus a margin of 10, except the access points of the device's own pins; marker boxes.
2. One net at a time, as a rectilinear Steiner tree: start at one pin, then repeatedly run A* from the tree to the nearest unconnected pin. Cost: length + 30 per bend + 200 per crossing of another net; touching or overlapping another net is forbidden.
3. Net order: two-pin nets first, then by bounding-box size. The nets of a mirrored pair are routed as mirror images about the pair's axis when the mirror image is free.
4. Rip-up and reroute, up to 5 rounds, for the nets that failed, with history costs on congested cells (the idea of PathFinder).
5. Fallbacks: a piece that still cannot be wired gets a label, as now, so every drawing stays consistent. A long bias net (wired length above 4 device pitches, or more than one crossing) is drawn with labels instead (the Analog Canvas drawing guide does this).
6. Supply and ground: keep the markers. Optionally draw a VDD wire above the top row and a ground wire below the bottom row when 3 or more pins share them.
7. Renderer: proper symbols (MOS with gate and arrow, BJT, resistor, capacitor, sources, ground and supply) in `scripts/render_schematic_svg.py` or a new `schemgen.render`. The report needs before-and-after figures for Level 2.

**Done when** (measure the router alone: the same placements, from `--mode oracle` and from the `supervised_balanced` predictions):

| Metric | simple router, GNN placements | target | simple router, oracle placements | target |
|---|---|---|---|---|
| valid | 100 % | 100 % | 100 % | 100 % |
| crossings | 4.93 | ≤ 2.5 | 1.43 | ≤ 1.0 |
| bends | 11.2 | ≤ 10 | 9.8 | ≤ 9 |
| labels | 9.8 | ≤ 5 | 7.6 | ≤ 4 |
| s_cross | 0.396 | ≥ 0.45 | 0.312 | ≥ 0.40 |

Report the labels per drawing next to the crossings: fewer crossings bought with more labels is no gain.

## 3. Boyu Yang: T3 Level 1 layout and baselines

**Goal.** The deterministic Level 1 pipeline of the proposal: a layered graph layout with orthogonal routing, no learning.

**Interface.** A placement function that needs no prediction file:

```python
def layered_placement(cell: Cell) -> dict[int, tuple[int, int, int, bool]]:   # device index -> (x, y, rotation, mirror)
```

Route it with the same router as every other method, and add `--mode layered` to `scripts/generate_core40.py`.

**Steps.**

1. Rows: layer the devices along the current path from the supply to ground. A device whose S or D pin is on a supply net goes to the top layer, one on ground to the bottom layer, the others in between by their distance in devices from the supply. PMOS above NMOS.
2. Columns: order the devices of each row to reduce crossings, with the barycentre heuristic (4 to 8 sweeps down and up). Input ports on the left, outputs on the right.
3. Orientation: the default per kind (nmos up, pmos down, two-pin devices vertical).
4. External baselines named in the proposal: run netlistsvg and netlist2image on the 40 Core40 netlists. If their output cannot be converted to the schematic format, show 5 cases as pictures and say so in the report.

**Done when** all 40 drawings are valid and their scores are a row of the table of section 0.3. It should beat the grid on s_rel (0.271) with fewer labels (21.2).

## 4. Boyu Yang: T5 rule-based constraints

**Goal.** The rule method of Level 2. Its output is a prediction file, so that rules and GNN go through the same solver and router.

**Steps.**

1. Block library: the 18 blocks of AMSchem Table I (current mirrors, cascode mirrors, common-source devices, differential pairs with a tail, cascode pairs sharing a gate bias, ...), plus BJT pairs (bandgaps), cross-coupled pairs (comparators and latches) and resistor dividers.
2. Matching: `networkx.algorithms.isomorphism.GraphMatcher` with node match on the device kind and edge match on the pin role, on the graph of `schemgen.gnn_data.circuit_graph` (`to_networkx` builds it). Drop a match that is a subset of another match (as AMSchem does).
3. Constraints per block:
   - differential pair: one row, mirrored, left and right; its tail below, on the axis;
   - current mirror: one row, mirrored, gates facing each other, the row above the pair it loads;
   - cascode: one column, stacked;
   - cross-coupled pair: one row, mirrored.
4. Prediction file: probability 1 for each constrained class, the uniform distribution for every pair or device that no rule constrains. Orientation: the default of the kind, with the gate side from the role in the block.
5. Rule coverage (reviewer comment 1): the share of devices that belong to at least one block. Precision and recall of the rule mirrored pairs against the reference pairs (`sym` = 1 in `data/gnn/test_core40.jsonl`).
6. Run rules alone, GNN alone, and GNN with rules on top (a rule replaces the GNN probabilities where it fires), through the same solver and router.

**Done when**: coverage ≥ 80 % of the MOS devices of Core40; mirrored-pair precision ≥ 0.8; the three rows (rules, GNN, both) in the table of section 7.

## 5. Yicheng Qian: T1 and T2 follow-ups

1. **Symmetry pairs as input of the evaluation.** `scripts/evaluate.py --pairs FILE`, a JSON file that maps a schematic name to its list of pairs (METRICS 6, "who provides the pairs"). For Core40 the pairs are the reference's mirrored pairs (`sym` = 1 in `data/gnn/test_core40.jsonl`); elsewhere the rule pairs of T5. Use the box centre as the reference point, as `evaluate_gnn_core40.py` does.
2. **One implementation of the extra metrics.** Move what `scripts/evaluate_gnn_core40.py` adds (symmetry offset in device heights, signal flow with the reference's port directions, normalised area) into `schemgen.evaluate`, and add the number of labels per drawing. Then every method uses one code path.
3. **Tests** (`tests/`, pytest):
   - the labels of `gnn_data.drawing_labels` agree with `agreement.relation` and `orientation_class` on the Core40 references;
   - all 40 oracle drawings (`generate_core40.py --mode oracle`) are valid;
   - a prediction file has the fields and shapes of `docs/GNN.md` 6;
   - `schemgen.gnn` imports under Python 3.9.
4. **Block devices.** Core40 has 12 block devices in 8 cases: op-amps with 2 to 6 pins, one `box` and one `resistor2_`. The training data has none, because the gallery draws op-amps as subckt calls. Either map `block` to the `subckt` kind in `circuit_graph`, or find gallery entries with op-amp symbols whose license allows use. Measure the orientation F1 on those 12 devices before and after.
5. **Supply and ground names.** On Core40 the name rule of `gnn_data` (`SUPPLY_NAME`, `GROUND_NAME`) finds VDD, VCC, Vdd, vdd and VSS, GND, Vss, and correctly leaves the bias nets VNB1, VPB2 and VN. Keep these names in a test, and add a fallback for other datasets: a net with many source and bulk pins.
6. **Close the open choices of METRICS 6**: orientation by pins or by fields, D/S swap, the direction of each metric, how `None` counts. Write them into METRICS.md (draft v5).

**Done when** pytest passes, METRICS.md v5 records the decisions, and `evaluate.py` prints the symmetry metrics.

## 6. Guangyu Chen: T7 and T8 follow-ups

1. **Gate side relative to the partner.** Replace the per-device side of the `orient` head by a pair head: for a mirrored pair, are the gates facing each other, facing away, or the same way? The solver turns it into sides after placement.
2. **Calibration.** The solver reads the probabilities as confidences: measure the calibration on validation (reliability diagram) and apply temperature scaling.
3. **More data.** The other gallery sources (about 6,000 drawings) after a license check; synthetic circuits composed from building blocks for pretraining (T7 of the proposal); circuits with blocks and bandgaps.
4. **Pretraining closer to placement.** Masked pin-role prediction, or contrasting equivalent pairs against near-equivalent ones with a harder positive (`docs/GNN_REPORT.md` 4).
5. **Joint runs.** Once T6 and T4 land, rerun every configuration through them (section 7).

## 7. Final comparison (for the report)

Every row with the same solver (T6) and router (T4), 3 seeds for the learned rows, scored by `evaluate_gnn_core40.py`:

| Row | Constraint source | Owner |
|---|---|---|
| Level 1 | layered layout, no constraints (T3) | Boyu |
| Rules | T5 prediction file | Boyu |
| GNN | `supervised_balanced` predictions | Guangyu |
| GNN + rules | rules override the GNN where they fire | Boyu, Guangyu |
| Oracle | reference labels: the ceiling of the solver and router | Asad |
| AMSchem | its published drawings | (done) |
| Human reference | the Core40 references | (done) |

Columns: the metrics of section 0.3, by tier and in all. Add before-and-after figures of 3 cases (Easy, Medium, Hard) drawn with the T4 renderer.
