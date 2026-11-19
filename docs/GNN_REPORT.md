# Placement GNN: experiment report (T7, T8)

Date: 2026-11-19. Author: Guangyu Chen, with Claude Code. Method and definitions: `docs/GNN.md`.

## Summary

- The supervised GNN, trained end to end, is the best model: mean macro-F1 0.727 on held-out gallery cells and 0.599 on Core40. With the simple placer and router, all 40 Core40 drawings are valid and S_rel is 0.51 to 0.52, against 0.27 without a model. AMSchem scores 0.75, and the same placer with the reference's own labels reaches 0.86.
- Contrastive pretraining with generated negatives does not help. Heads on the frozen pretrained encoder reach 0.599 (validation), against 0.582 on a frozen random encoder and 0.727 end to end. Generated negatives give no gain over in-batch negatives (0.599 against 0.603), and fine-tuning the pretrained encoder ends below training from scratch (0.718 against 0.727).
- Class weighting leaves the mean macro-F1 unchanged (0.729 against 0.727) but raises the F1 of mirrored pairs (0.642 to 0.672 end to end, 0.520 to 0.587 on the frozen encoder). On Core40 it gives the best drawings: S_rel 0.522, 4.9 crossings, symmetry offset 4.5.
- Orientation does not transfer: S_orient stays at 0.66 to 0.70 for every model, the level of the default orientations (0.675). Which side of a mirrored pair a gate faces cannot be read from the netlist, so it should be decided by the placer.
- The gaps to close are in placement and routing (T4, T6) more than in the classifier: even with perfect labels the simple placer leaves a symmetry offset of 2.1 device heights, against 0.9 for the human drawings.

## 1. Setup

### 1.1 Data

| Split | Source | Cells | Devices | Use |
|---|---|---|---|---|
| train | AnalogGenie drawings of the Analog Canvas gallery | 2,499 | 38,321 | training and pretraining |
| val | same, 10 % of the distinct graphs | 283 | 4,726 | model selection (best epoch) |
| test | AMSchem Core40 references | 40 | 501 | all reported test scores |

- The gallery has 2,202 AnalogGenie entries. 2,101 projects convert to schematic files (`scripts/convert_analog_canvas.py`), with 2,852 drawn cells. 31 files with a connectivity error are left out, so every label comes from a correct drawing.
- No gallery cell is isomorphic to a Core40 circuit (Weisfeiler-Lehman hash, then an exact test), so the test set is unseen.
- Core40 has 12 `block` devices (op-amp boxes). The training data has none: the block kind is unseen at test time.

### 1.2 Class balance

| Head | Training labels | Core40 labels |
|---|---|---|
| `h3` | left 43.1 % · **same 4.3 %** · right 52.6 % (395,420) | left 43.1 % · **same 5.0 %** · right 51.9 % |
| `v3` | above 42.1 % · **same 14.8 %** · below 43.1 % | above 39.4 % · **same 12.6 %** · below 48.0 % |
| `rel` | left 30.5 % · right 38.2 % · above 14.8 % · below 16.4 % | left 30.7 % · right 37.9 % · above 13.9 % · below 17.6 % |
| `sym` | no 81.2 % · **yes 18.8 %** (136,222) | no 84.3 % · **yes 15.7 %** (1,029) |
| `orient` | 12 classes; up\|-1 8,982, down\|1 7,752, up\|1 6,626, down\|x 5,931, down\|-1 5,494, right\|x 1,181, ...; **up\|x 31** | 11 classes; up\|-1 127, down\|1 121, down\|x 87, down\|-1 64, up\|1 60, ... |

The rare classes are "same column", "same row", mirrored pairs, and the rotated orientations. Counts from `data/gnn/meta.json`.

### 1.3 Model and training

- `PlacementGNN`: 4 bipartite message-passing layers, hidden 128, dropout 0.1, 985,116 parameters (`docs/GNN.md` 4).
- Supervised: AdamW, lr 1e-3, weight decay 1e-4, cosine schedule, 60 epochs, 32 graphs per batch; best epoch by validation mean macro-F1.
- Pretraining: InfoNCE, 40 epochs, 8 anchor pairs per graph (up to 4 equivalent pairs), 2 generated negatives per equivalent pair, temperature 0.2.
- Seeds 0, 1 and 2 for every configuration; tables give the mean ± standard deviation over the 3 seeds.
- Hardware: one RTX 4090; the three seeds ran in parallel, about 15 minutes in all. A supervised epoch takes about 1.4 s; a pretraining epoch with generated negatives about 3 s.

### 1.4 Placer and router

Every drawing comes from the simple placer and router of `docs/GNN.md` 7, for all methods except the AMSchem row (its own drawings) and the human references. Two baselines use the same placer and router:

- `grid`: no model. Netlist order on a square grid, default orientations.
- `oracle`: the labels of the reference drawing instead of predictions. It is the ceiling of this placer and router, not of the GNN.

## 2. Metrics

All metrics are deterministic code. There is no human rating (no MOS).

- Classifier: macro-F1 per head (mean of the per-class F1 over the classes present) and their mean over the five heads. Accuracy alone would hide the rare classes (`same`, `yes`).
- Drawings (`scripts/evaluate_gnn_core40.py`): the AMSchem scores `valid`, `s_rel`, `s_orient`, `s_cross`, `s_bend` (METRICS 7; invalid cases score 0), and the layout metrics `crossings_abs`, `bends_abs`, `symmetry_offset` (in median device heights, 0 = perfect mirror image), `mirrored_pairs` and `signal_flow` (`docs/GNN.md` 8.2).

## 3. Results

Mean ± standard deviation over seeds 0, 1 and 2. All tables are generated by `scripts/summarize_gnn_runs.py` (`docs/gnn_results.md`).

### 3.1 Classifier, macro-F1

Validation (283 held-out gallery cells):

| Config | orient | rel | h3 | v3 | sym | mean |
|---|---|---|---|---|---|---|
| supervised_plain | 0.637 ± 0.005 | 0.672 ± 0.003 | 0.734 ± 0.002 | 0.809 ± 0.001 | 0.786 ± 0.002 | 0.727 ± 0.000 |
| supervised_balanced | 0.644 ± 0.001 | 0.674 ± 0.005 | 0.727 ± 0.005 | 0.805 ± 0.002 | 0.793 ± 0.002 | **0.729 ± 0.002** |
| frozen_generated_plain | 0.478 ± 0.009 | 0.504 ± 0.005 | 0.565 ± 0.006 | 0.730 ± 0.003 | 0.718 ± 0.002 | 0.599 ± 0.005 |
| frozen_generated_balanced | 0.491 ± 0.010 | 0.512 ± 0.006 | 0.570 ± 0.008 | 0.730 ± 0.003 | 0.742 ± 0.000 | 0.609 ± 0.002 |
| frozen_inbatch_plain | 0.497 ± 0.012 | 0.505 ± 0.002 | 0.564 ± 0.003 | 0.731 ± 0.002 | 0.717 ± 0.001 | 0.603 ± 0.003 |
| frozen_random_plain | 0.416 ± 0.007 | 0.499 ± 0.009 | 0.554 ± 0.006 | 0.723 ± 0.002 | 0.718 ± 0.001 | 0.582 ± 0.003 |
| finetune_generated_plain | 0.627 ± 0.013 | 0.659 ± 0.004 | 0.715 ± 0.003 | 0.805 ± 0.002 | 0.782 ± 0.002 | 0.718 ± 0.002 |

Test (40 Core40 references):

| Config | orient | rel | h3 | v3 | sym | mean |
|---|---|---|---|---|---|---|
| supervised_plain | 0.343 ± 0.037 | 0.565 ± 0.012 | 0.553 ± 0.009 | 0.762 ± 0.009 | 0.771 ± 0.010 | **0.599 ± 0.011** |
| supervised_balanced | 0.330 ± 0.007 | 0.556 ± 0.004 | 0.563 ± 0.001 | 0.757 ± 0.013 | 0.753 ± 0.006 | 0.592 ± 0.004 |
| frozen_generated_plain | 0.334 ± 0.028 | 0.476 ± 0.016 | 0.426 ± 0.018 | 0.726 ± 0.006 | 0.741 ± 0.013 | 0.541 ± 0.008 |
| frozen_generated_balanced | 0.351 ± 0.025 | 0.465 ± 0.006 | 0.436 ± 0.010 | 0.721 ± 0.009 | 0.700 ± 0.013 | 0.535 ± 0.009 |
| frozen_inbatch_plain | 0.341 ± 0.030 | 0.471 ± 0.007 | 0.439 ± 0.010 | 0.726 ± 0.009 | 0.749 ± 0.006 | 0.545 ± 0.007 |
| frozen_random_plain | 0.315 ± 0.042 | 0.489 ± 0.005 | 0.456 ± 0.007 | 0.731 ± 0.002 | 0.718 ± 0.001 | 0.542 ± 0.010 |
| finetune_generated_plain | 0.326 ± 0.014 | 0.534 ± 0.011 | 0.522 ± 0.041 | 0.750 ± 0.018 | 0.740 ± 0.020 | 0.575 ± 0.015 |

### 3.2 Rare classes, per-class F1 (mean of 3 seeds)

| Config | val h3 same | val v3 same | val sym yes | test h3 same | test v3 same | test sym yes |
|---|---|---|---|---|---|---|
| supervised_plain | 0.670 | 0.736 | 0.642 | 0.365 | 0.605 | 0.623 |
| supervised_balanced | 0.650 | 0.731 | 0.672 | 0.393 | 0.599 | 0.605 |
| frozen_generated_plain | 0.434 | 0.641 | 0.520 | 0.235 | 0.582 | 0.568 |
| frozen_generated_balanced | 0.459 | 0.647 | 0.587 | 0.292 | 0.572 | 0.529 |
| frozen_inbatch_plain | 0.433 | 0.643 | 0.518 | 0.249 | 0.577 | 0.574 |
| frozen_random_plain | 0.414 | 0.632 | 0.521 | 0.259 | 0.586 | 0.540 |
| finetune_generated_plain | 0.633 | 0.729 | 0.636 | 0.340 | 0.594 | 0.568 |

### 3.3 Core40 drawings, all 40 cases

| Method | valid % | s_rel | s_orient | s_cross | s_bend | crossings | bends | symmetry offset | mirrored pairs | signal flow |
|---|---|---|---|---|---|---|---|---|---|---|
| grid (no model) | 100.0 | 0.271 | 0.675 | 0.163 | 0.434 | 0.25 | 4.30 | 3.11 | 0.000 | 0.499 |
| oracle labels (ceiling of the simple layout) | 100.0 | 0.861 | 0.998 | 0.312 | 0.715 | 1.43 | 9.75 | 2.12 | 1.000 | 0.772 |
| AMSchem (published outputs) | 100.0 | 0.752 | 0.795 | 0.483 | 0.644 | 6.83 | 20.23 | 1.41 | 0.719 | 0.821 |
| human reference (34 valid cases) | 85.0 | - | - | - | - | 1.79 | 9.65 | 0.93 | 0.979 | 0.822 |
| supervised_plain | 100.0 | 0.508 ± 0.012 | 0.665 ± 0.008 | 0.389 ± 0.089 | 0.743 ± 0.015 | 5.85 ± 0.05 | 12.15 ± 0.39 | 5.19 ± 0.34 | 0.423 ± 0.050 | 0.774 ± 0.081 |
| **supervised_balanced** | 100.0 | **0.522 ± 0.012** | 0.657 ± 0.022 | 0.396 ± 0.039 | 0.735 ± 0.024 | **4.93 ± 0.73** | 11.24 ± 0.35 | **4.49 ± 0.26** | 0.362 ± 0.016 | 0.806 ± 0.016 |
| frozen_generated_plain | 100.0 | 0.423 ± 0.016 | 0.695 ± 0.012 | 0.352 ± 0.046 | 0.737 ± 0.017 | 8.41 ± 0.21 | 11.86 ± 0.39 | 5.86 ± 0.51 | 0.298 ± 0.032 | 0.761 ± 0.023 |
| frozen_generated_balanced | 100.0 | 0.412 ± 0.002 | 0.676 ± 0.028 | 0.415 ± 0.017 | 0.718 ± 0.022 | 7.08 ± 0.30 | 10.74 ± 0.29 | 4.92 ± 0.38 | 0.322 ± 0.023 | 0.746 ± 0.061 |
| frozen_inbatch_plain | 100.0 | 0.430 ± 0.016 | 0.689 ± 0.007 | 0.353 ± 0.018 | 0.743 ± 0.009 | 8.98 ± 1.27 | 12.00 ± 0.24 | 5.79 ± 0.27 | 0.275 ± 0.039 | 0.711 ± 0.042 |
| frozen_random_plain | 100.0 | 0.460 ± 0.016 | 0.689 ± 0.003 | 0.368 ± 0.037 | 0.741 ± 0.013 | 8.71 ± 1.03 | 11.66 ± 0.33 | 6.26 ± 0.26 | 0.351 ± 0.015 | 0.865 ± 0.029 |
| finetune_generated_plain | 100.0 | 0.483 ± 0.021 | 0.661 ± 0.008 | 0.413 ± 0.036 | 0.755 ± 0.017 | 5.92 ± 0.79 | 11.91 ± 0.56 | 5.24 ± 0.44 | 0.350 ± 0.025 | 0.730 ± 0.104 |

The human reference row scores the converted Core40 references themselves: 6 of the 40 break a validity rule (METRICS 7: nets drawn in pieces that only free text joins, diagonal wires), so only their layout metrics, over the 34 valid ones, are given.

By tier (`docs/gnn_results.md` has every configuration):

| Method | Easy s_rel | Medium s_rel | Hard s_rel | Easy s_orient | Medium s_orient | Hard s_orient |
|---|---|---|---|---|---|---|
| grid | 0.246 | 0.264 | 0.337 | 0.705 | 0.666 | 0.649 |
| oracle | 0.827 | 0.876 | 0.883 | 1.000 | 0.996 | 1.000 |
| AMSchem | 0.822 | 0.691 | 0.799 | 0.854 | 0.766 | 0.770 |
| supervised_plain | 0.476 ± 0.048 | 0.521 ± 0.025 | 0.532 ± 0.035 | 0.727 ± 0.016 | 0.640 ± 0.027 | 0.625 ± 0.017 |
| supervised_balanced | 0.516 ± 0.034 | 0.528 ± 0.013 | 0.518 ± 0.001 | 0.728 ± 0.023 | 0.618 ± 0.035 | 0.637 ± 0.001 |

### 3.4 Placer variant: the gate-side rule

`generate_core40.py --gate-rule` sets the gate side of each predicted mirrored pair after placement: gates inwards when the pair shares its control net (a current mirror), outwards otherwise (a differential pair). Full table: `docs/gnn_results_gate_rule.md`.

| Method | s_orient without | s_orient with | mirrored pairs without | mirrored pairs with |
|---|---|---|---|---|
| oracle | 0.998 | 0.905 | 1.000 | 0.920 |
| supervised_plain | 0.665 | 0.666 | 0.423 | 0.800 |
| supervised_balanced | 0.657 | 0.639 | 0.362 | 0.772 |
| frozen_generated_plain | 0.695 | 0.632 | 0.298 | 0.671 |

The rule makes about twice as many reference pairs mirror images, but S_orient does not rise: the references do not follow one inward/outward convention (the oracle loses 0.09 with the rule).

### 3.5 Examples

Two cases: the Easy case DISO-01 and the Medium case with the median S_rel of `supervised_balanced` (seed 0), `comparator_medium_01`. Boxes are devices (red stroke: gate or base side), green and red patches are ground and supply markers, purple text is net labels. Drawn with `scripts/render_schematic_svg.py`.

| | DISO-01 | comparator_medium_01 |
|---|---|---|
| human reference | ![](figures/DISO-01_reference.svg) | ![](figures/comparator_medium_01_reference.svg) |
| AMSchem | ![](figures/DISO-01_amschem.svg) | ![](figures/comparator_medium_01_amschem.svg) |
| GNN + simple layout | ![](figures/DISO-01_gnn.svg) | ![](figures/comparator_medium_01_gnn.svg) |
| oracle labels + simple layout | ![](figures/DISO-01_oracle.svg) | ![](figures/comparator_medium_01_oracle.svg) |
| grid, no model | ![](figures/DISO-01_grid.svg) | ![](figures/comparator_medium_01_grid.svg) |

## 4. Analysis

**Does contrastive pretraining with generated negatives help?** No, on this data.

- Frozen pretrained encoder against frozen random encoder: +0.017 mean macro-F1 on validation (0.599 against 0.582), -0.001 on Core40 (0.541 against 0.542), and a lower S_rel of the drawings (0.42 against 0.46).
- Generated negatives against in-batch negatives: -0.004 on validation, -0.004 on Core40.
- Pretrain then fine-tune against train from scratch: -0.009 on validation, -0.024 on Core40.
- The InfoNCE loss ends at 1.25 with generated negatives and 1.24 without them. The generated negatives are easy: moving one pin to another net changes the input features of the device at once. The positive pair (the same pair under two dropout masks) teaches the encoder to tell pairs apart, which is not what placement needs. A pretext task closer to placement, such as predicting masked pin roles or contrasting the two halves of equivalent pairs against near-equivalent ones, is a candidate for later work.

**Does class weighting help?** Slightly, where the classes are rare.

- Mean macro-F1 does not change (0.729 against 0.727), but the F1 of mirrored pairs rises (validation: 0.642 to 0.672 end to end; 0.520 to 0.587 on the frozen encoder).
- On Core40 the balanced model draws best: S_rel 0.522 against 0.508, 4.9 against 5.9 crossings, symmetry offset 4.5 against 5.2.
- "Same column" stays the hardest class (4.3 % of the pair labels): F1 0.65 on validation and 0.39 on Core40.

**Why does S_orient not improve?** The orientation head reaches 0.64 macro-F1 on validation and 0.33 on Core40, and every model draws at the level of the default orientations (0.675).

- A MOS almost always points one way (an nmos up, a pmos down, in about 95 % of the training devices); the class is decided by the side of the gate. For the two halves of a symmetric pair the netlist is the same, so no model can know which half is on the left and which way its gate faces. The gate-side rule (3.4) shows that the side is a placement decision.
- Core40 has 12 block devices (op-amps); the training data has none.

**Where does the gap to the oracle come from?** The relation heads reach 0.57 (rel) on Core40 against 0.67 on validation. Core40 is drawn by other people, in another tool, and its families (bandgaps, LDOs, comparators, ...) were not chosen to match the gallery. The oracle itself reaches only 0.86: the simple placer uses one pitch for rows and columns, which changes the relation of diagonal pairs (METRICS 7 notes), and it does not enforce the symmetry axis (offset 2.1 with perfect labels).

## 5. Limitations

- One placer and router, the simplest. Every drawing score measures the GNN together with it; T6 and T4 will change the numbers.
- Supply and ground nets are found by name. A supply net with an unusual name is routed as a signal net.
- `sym` labels use a geometric rule (same row, mirrored orientation, shared net); they include some pairs that a designer would not call matched.
- Only the AnalogGenie source of the gallery is used, for its license. The other sources (about 6,000 drawings) need a license check first.
- 3 seeds; differences below about 0.01 are within the seed spread.

## 6. Reproduce

On ie4090 (`/media/cgy/disk1/EECE7398_DL/Final_Project`; `data/` links to `/media/cgy/disk1/data/schemgen`). `DATA_PY` is a Python 3.10+ for schemgen (base conda, 3.11), `TORCH_PY` a Python with PyTorch (`torchtutorial`, 3.9):

```bash
export DATA_PY=~/anaconda3/bin/python TORCH_PY=~/anaconda3/envs/torchtutorial/bin/python
$DATA_PY scripts/fetch_analog_canvas.py index && $DATA_PY scripts/fetch_analog_canvas.py netlists && $DATA_PY scripts/fetch_analog_canvas.py projects --all
$DATA_PY scripts/convert_analog_canvas.py
$DATA_PY scripts/build_gnn_dataset.py
for seed in 0 1 2; do bash scripts/run_gnn_experiments.sh $seed & done; wait
for mode in grid oracle; do $DATA_PY scripts/generate_core40.py --mode $mode --out data/schematics/gnn/$mode; $DATA_PY scripts/evaluate_gnn_core40.py --schematics data/schematics/gnn/$mode --out data/results/gnn/$mode.csv --summary data/results/gnn/$mode.json; done
$DATA_PY scripts/evaluate_gnn_core40.py --schematics data/schematics/core40-amschem --out data/results/gnn/amschem.csv --summary data/results/gnn/amschem.json
$DATA_PY scripts/summarize_gnn_runs.py --out docs/gnn_results.md
```

The Core40 benchmark and the AMSchem outputs are downloaded as in the README, section Data. Wall time on one RTX 4090: about 15 minutes for the three seeds in parallel.

## 7. Next steps

`docs/TASKS.md` gives each task in detail (interface, steps, numbers to beat, commands). In short:

| Member | Task | What to do next |
|---|---|---|
| Asad Ullah Waraich | T6 placement solver | Replace `place_from_predictions` with a constraint solver (for example CP-SAT) that reads the probabilities of `docs/GNN.md` 6: confident `h3`/`v3` relations as hard constraints, the rest as weighted soft ones; a common vertical axis for every predicted mirrored pair (`sym`); the gate side decided after placement (3.4); separate row and column pitches. Target: close the S_rel gap to the oracle (0.52 against 0.86) and the symmetry offset (4.5 against 0.9 for the human drawings). |
| Asad Ullah Waraich | T4 routing and rendering | Replace the L-shaped spanning-tree router: maze or A* routing with bend and crossing costs, mirrored routing for mirrored pairs, labels for long bias nets. Target: fewer than the 4.9 crossings per case of now (references: 1.8). |
| Boyu Yang | T3, T5 | Level 1 layered layout and the rule-based constraints, written in the same prediction format (`docs/GNN.md` 6), so that rules and GNN run through the same solver and router. Rule-based mirrored pairs can also feed the symmetry metric. |
| Yicheng Qian | T1, T2 | Let `scripts/evaluate.py` take mirrored pairs (METRICS 6: who provides the pairs); decide the open choices of METRICS 6 (reference point of the symmetry metric, orientation by pins or fields); add the block kind to the training data path, since Core40 has op-amp blocks and the gallery has none. |
| Guangyu Chen | T7, T8 | Predict the gate side relative to the partner of a pair instead of per device; add training circuits with blocks and bandgaps; check the licenses of the other gallery sources; try a pretext task closer to placement (section 4). |
