# GNN–Solver–Grid Router layout bottleneck diagnosis

## Decision

Prioritize **h3/v3 prediction-quality work**, evaluated with existing confidence semantics and actual routed drawings. This is a GO for a focused training-data/error-analysis experiment, not permission to train or a claim that an oracle is deployable. Do not implement the rejected generic prediction adapter or movement optimizer, and do not add a distance/alignment head before isolating the measured solver/router effects.

The strongest controlled structural intervention is C_confidence: S_rel 0.630459 → 0.890700 (8 wins / 1 tie / 1 loss), bends 30.6 → 26.3 (7/1/2), crossings 2.7 → 1.4, labels 8.3 → 6.7. Wirelength has 3 wins / 2 ties / 5 losses despite its slightly lower mean; the median increases. Benefits are substantial but not uniform.

Two verified pipeline issues need coordination with Asad: post-solve gate-side overrides change even oracle-correct frames, and the grid router cannot draw a valid direct connection between adjacent facing pins one grid apart. Neither was changed here.

## Scope and preflight

Branch `boyu-gnn-optimization`, HEAD `8245ff5d41ca2abe4174fedf9dff25c75ba48666`. Initial user working tree was clean. The primary diagnostic observes the current source, not the older simple-router numbers in GNN_REPORT.md. Production source/input fingerprint verification after the experiments: **True**.

The same ten development circuits and topology-only family split from the preceding in-memory study were reconstructed. No persisted prior group-movement script was found; this limitation is recorded in the manifest. The reproduced split is 183 development records / 144 families and 100 audit records / 69 families. Only the fixed ten development circuits were evaluated. Family identification is a topology heuristic, not proof that all semantic analog families are isolated.

Cached predictions are from `supervised_balanced_s1`, seed 1. The local checkpoint SHA-256 is `47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133`. Separate inference verification on the same ten development records matched all probabilities to within 2.98e-7; the cache, model and weights were not rewritten. Nine records matched exactly. The formal matrix uses the immutable original cache throughout.

Solver: grid 10, margin 20 per side, pitches 80/80, hard/soft 0.9/0.5, symmetry hard/soft 0.9/0.5, lambda_wl=1, lambda_area=2, lambda_axis=2, lambda_rail=0, use_rel=false, gate_side=wire, deterministic-time budget 10, seed 0, workers 8 with interleaved search. Router: grid 10, keepout 0, bend cost 3, crossing cost 20, rounds 5, stub 30, border 100, max expansions 60000, label budget 0, labels/device 0.6, label minimum crossings 1 and length 40. No overrides or tuning were applied.

All ten baseline solves were repeated without tracing and rerouted: positions and measured metrics matched. Baseline means reproduce the previous study: bends 30.6, crossings 2.7, labels 8.3, wirelength 3483, S_rel 0.630459, S_orient 0.634936; two-pin alignment 24/41. The cohort contains 196 devices.

## Experimental groups and probability policy

A = original GNN; B = known orientation labels; C = known h3/v3 labels; D = known symmetry labels including negatives; E = all enabled heads (orient/h3/v3/sym). **rel is not replaced in E because it is disabled.** F = exact reference origins/pins with current symbols; G = original reference. Every requested B–E experiment has one-hot and confidence-preserving variants.

One-hot assigns probability 1 only to the known class. Controls swap the original argmax probability with the truth-class probability, preserving the entire vector multiset and maximum. Unknown/masked labels remain the original vectors. Class names map labels to current prediction classes; pair lookup uses explicit identities. A deep copy is made per intervention. Current drawing_labels exactly reproduces all ten cached label records. There were no tied-control abstentions.

Coverage per enabled head: orient 196 known / 0 unknown; h3 2161 / 0; v3 2161 / 0; sym 798 / 1363 (147 known positives, 651 known negatives). rel has 2161 known labels but is inactive. oracle_coverage.csv includes all five heads separately for each oracle group and circuit, including nonrequested heads.

C_confidence changes zero initial hard/soft/inactive classifications, whereas C_onehot changes 2223. C therefore retains a large label-correction benefit without promoting probabilities. D_confidence still changes 116 classifications: a confident negative symmetry prediction has no positive symmetry constraint; correcting it to positive inherently changes activation. Soft penalties, consistency decisions and greedy gate-pair ordering can also differ. One-hot versus confidence differences cannot be attributed to just one of these mechanisms. B_onehot and B_confidence give identical drawings/metrics because orientation uses argmax, not its confidence.

## Aggregate results

Unweighted per-circuit means. Symmetry uses the same known reference pair set, box centres and fixed baseline height H. Every H happened to be 40. Length/H and area/H² do **not** divide by device count. Missing metrics are null, not zero. Macro pin alignment excludes the one circuit with no eligible nets; weighted counts are reported below.

| Group | Available | Valid | S_rel | S_orient | Symmetry ↓ | Bends | Crossings | Labels | Length/H | Area/H² |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 10 | 1.0000 | 0.6305 | 0.6349 | 2.8992 | 30.6000 | 2.7000 | 8.3000 | 87.0750 | 162.5000 |
| B_onehot | 10 | 1.0000 | 0.6583 | 0.7497 | 2.6122 | 29.4000 | 3.0000 | 8.1000 | 82.9000 | 151.4125 |
| C_onehot | 10 | 1.0000 | 0.8790 | 0.6314 | 4.2111 | 24.2000 | 1.3000 | 6.5000 | 118.5250 | 333.2847 |
| D_onehot | 10 | 1.0000 | 0.6419 | 0.6724 | 2.1345 | 31.4000 | 3.3000 | 7.7000 | 93.9750 | 164.3185 |
| E_onehot | 10 | 1.0000 | 0.8790 | 0.7188 | 4.2111 | 26.9000 | 1.4000 | 6.2000 | 125.1250 | 333.9823 |
| B_confidence | 10 | 1.0000 | 0.6583 | 0.7497 | 2.6122 | 29.4000 | 3.0000 | 8.1000 | 82.9000 | 151.4125 |
| C_confidence | 10 | 1.0000 | 0.8907 | 0.6487 | 2.6829 | 26.3000 | 1.4000 | 6.7000 | 86.5500 | 179.8385 |
| D_confidence | 10 | 1.0000 | 0.6594 | 0.6607 | 2.6989 | 26.8000 | 2.3000 | 7.6000 | 77.7250 | 144.3938 |
| E_confidence | 10 | 1.0000 | 0.8751 | 0.7172 | 2.3355 | 26.2000 | 1.8000 | 7.2000 | 79.6500 | 159.2335 |
| F | 8 | 1.0000 | 0.9977 | 1.0000 | 2.8432 | 22.7500 | 1.1250 | 5.3750 | 76.5938 | 118.8578 |
| F_pin_preserving | 10 | 1.0000 | 0.9963 | 1.0000 | 2.6179 | 24.5000 | 2.4000 | 7.3000 | 86.2250 | 129.9988 |
| G | 10 | 0.8000 | 0.8000 | 0.8000 | 2.6179 | 13.1000 | 1.6000 | 8.3000 | 69.4657 | 137.3720 |

G's official S_rel/S_orient means of 0.8 reflect two invalid original references being gated to zero. Their raw self-agreement is 1.0. G geometry counts include all ten descriptively; they are not a validity-matched performance claim. Reference annotation, body-box and port conventions differ from generated drawings. All generated A–E and F_pin_preserving drawings pass validity, exact geometry-derived extraction, identity-by-name/terminal-order/net-field checks and have zero symbol overlaps. G preserves electrical connectivity in all ten despite two non-Manhattan drawings. `identity_preserved` is the original strict device-array-order comparison; `identity_by_name` is the relevant name/type/terminal-order check.

## Paired evidence and failures

| Circuit | A S_rel | C control S_rel | A bends | C control bends | C control Δlength | C control Δlabels |
|---|---:|---:|---:|---:|---:|---:|
| ag-247:dut | 0.8667 | 0.8667 | 9 | 9 | +0 | +0 |
| ag-2187:opamp | 0.5767 | 0.9259 | 52 | 39 | -1050 | -4 |
| ag-514:dut | 0.5000 | 0.8214 | 27 | 16 | -570 | -1 |
| ag-2223:opamp | 0.2754 | 0.9565 | 44 | 38 | +590 | -2 |
| ag-1626:A1 | 0.4263 | 0.7263 | 28 | 21 | -1200 | -4 |
| ag-1667:opamp | 0.8545 | 0.9273 | 13 | 16 | +230 | -1 |
| ag-2572:dut | 0.6111 | 0.9656 | 28 | 33 | +300 | +1 |
| ag-1127:dut | 0.4000 | 0.9057 | 50 | 43 | +940 | -3 |
| ag-1688:dut | 0.8854 | 0.9684 | 28 | 26 | +0 | +0 |
| ag-1372:comparator | 0.9085 | 0.8431 | 27 | 22 | +550 | -2 |

Full mean/median/paired deltas and metric-specific win/tie/loss counts are in summary.json and results_per_circuit.csv. Numerical wins for count/scale fields are mechanical comparisons, not quality judgments; pin-alignment components should not independently be maximized at each other's expense.

Failure examples: ag-1372 C control lowers S_rel 0.9085→0.8431 even though bends fall 27→22; ag-2572 C control improves S_rel 0.6111→0.9656 but bends rise 28→33, length 5040→5340, labels 10→11; ag-1667 C control improves S_rel 0.8545→0.9273 but bends rise 13→16 and crossings 0→1. E control is worse on ag-1667: S_rel 0.8364, bends 18. ag-1127 C control has a large structural gain 0.4000→0.9057, but length increases 5830→6770. No failed circuit was omitted.

## Placement versus routing and missing-distance hypothesis

Before-routing measurements include nearest box clearance, two-pin Manhattan distance, visible signal-net HPWL, pin alignment, reference/predicted symmetry and raw structural agreement. Router input devices are not moved, so geometry-based symmetry/structure measurements are identical before and after routing. See placement_before_routing.json and per-net details. Gate-side audit is a separate pre/post orientation observation, not a new pipeline experiment.

There are 41 eligible nets: exactly two original electrical terminals on distinct devices, both visible, excluding supply/ground. Horizontal/vertical alignment, their union, and facing/unobstructed straight geometry are separate. Facing-clear checks outward box-edge directions and other device interiors only: it does not guarantee access-point feasibility or clearance from markers/other nets after routing. Native G body boxes can change edge-side/facing classification. Detours are shortest **physical wire** paths divided by pin Manhattan distance, not paths through labels. Disconnected or coincident nets have no detour value. Eligible/path denominators must accompany averages; original non-Manhattan G paths are descriptive only.

Weighted alignment: A 24/41, B control 26/41, C control 21/41, D control 28/41, E control 23/41, C one-hot 19/41, E one-hot 17/41, reference 41/41. C control reduces bends despite fewer aligned nets. Alignment alone therefore does not explain its improvement or justify an alignment-only optimizer/head. F_pin_preserving reaches 41/41 but has only 25/41 physical two-pin paths, versus 39/41 in A. Labels maintain correct connectivity; undefined detours are not evidence of short routes.

The current schema has no explicit distance/group output, but it **does** contain a rel head that is inactive here. In C control there are 172 device pairs where both realized h3/v3 labels match the reference yet the dominant-axis rel category differs; E control has 184; both one-hot C/E have 298. Example ag-1372 XM10–XM13: right/above orders agree, but the reference's dominant relation is right and generated relation above. This verifies order-only ambiguity; it does not prove the whole GNN schema lacks that information or that a new distance head is necessary. Enabling rel was not tested or tuned in this study.

One-hot C/E worsens both routed length and area in **all ten circuits**. C one-hot mean area is 333.2848 H² versus A 162.5; C control is 179.8385. Promoting ordering constraints imposes 80-unit separation chains plus the existing no-overlap margin; finite solver search and soft objectives also matter. Learning spacing remains a plausible later direction, not an isolated verified cause of this inflation. The remaining gap cannot all be assigned to the router.

## Solver and gate-side observations

The observer reads actual builder closure identities, consistency return values, built-model retained/removed lists, every feasibility and optimization status, model bounds, and gate-side changes. It neither parses rounded descriptions nor monkeypatches solver/model decisions. Across 90 instrumented solves: 48 OPTIMAL, 42 FEASIBLE, all returned optimized solutions, 48 consistency demotions in total, zero feasibility removals. Initial soft counts are the native report's pre-demotion counts. All ten uninstrumented baseline repetitions match. No result is claimed globally optimal when its status is FEASIBLE.

Pre/post-gate mean raw S_orient: A 0.753255→0.634936; B oracle 1.000000→0.749686; E one-hot 1.000000→0.718839; E control 1.000000→0.717173. Post-solve adjustment therefore overwrites oracle-correct mirrors. Its A mean signal HPWL change is −125 units, so suppressing it could trade orientation against routing. The solver's wirelength objective uses pre-gate pin offsets, while routing sees post-gate pins. No gate-side setting was changed here; a separate controlled policy ablation with Asad is needed before proposing a fix.

## Reference placement and verified router limitation

Strict F is available for eight circuits. ag-1127 and ag-1688 have a BJT origin-convention mismatch (16 and 4 devices respectively). F_pin_preserving explicitly converts origin/frame representation while keeping **every terminal coordinate, terminal visibility, identity and net assignment exact**. It changes no pin location, performs no snapping/scaling and does not optimize placement. It is available for all ten. Example XQ1 in ag-1127 uses reference origin (330,300), current origin (320,300), with C=(330,280), B=(300,300), E=(330,320) unchanged. Current body boxes replace native reference boxes. Full transformations are saved per device; the original strict-F unavailable records remain intact.

F_pin_preserving mean bends 24.5 versus G 13.1, crossings 2.4 versus 1.6 and length/H 86.225 versus 69.4657. These differences combine router, symbol-body keepout and labeling/port conventions. They are not a clean attribution to maze-search alone. ag-1688 F_pin_preserving has 40 bends / 11 crossings / length 5550 versus G 17 / 0 / 2590 despite identical pin coordinates. ag-1667 F has length 2790 and 21 bends versus G 1290 and 9; the generated drawing wires long control connections that G names with labels. Lower label count is not inherently more readable.

ag-2187 has seven aligned, facing, clear two-pin nets whose endpoints are ten units apart. Current access-point initialization rejects the outward access point when it coincides with the other pin. All seven lack physical paths and are label-connected. A synthetic two-resistor counterexample confirms current output has two signal labels and no signal wire, while a direct ten-unit wire at unchanged geometry passes the existing checker. See router_access_counterexample.json and the focused test. A has no eligible two-pin nets at this one-grid spacing, so this verified defect is a prerequisite for reference-like compact placement, not a demonstrated direct improvement to today's A results.

## Local symmetry and verified block-role coverage

Reference symmetry labels include 147 positive pairs; 75 share only rails and no signal net. This follows the current shared-any-net label definition and does not by itself make the labels wrong. Pair membership is not a verified functional-block assignment. The solver gives each pair a free hard axis but softly pulls axes together; the metric measures one global median axis. Human reference mean offset itself is 2.617907, so smaller global offset does not necessarily mean greater reference similarity. Local/multiple-axis semantics warrant a separate label/metric audit before a new symmetry head.

The selected cohort has no block/subckt devices, even where the cell is named opamp. It therefore cannot evaluate block-specific efficacy. Current provider's verified `model=opamp`, terminals [1,2,3] maps pin 1 to the apex/right edge and pins 2/3 left; generic signatures retain generic geometry. Existing opamp tests pass. Model input still has numbered block roles and drops master identity; input polarity is not supplied by the fix. Building independently sourced, verified non-Core block-role development examples is a data-coverage GO, not evidence of a measured gain here.

## Answers and next-step decisions

1. **Largest consistent structural head effect:** h3/v3 (C), including the confidence control; other heads have smaller or less consistent S_rel gains. Routing gains are partial, not universal.
2. **Correctness versus confidence:** C control retains its gain with zero initial strength changes. One-hot changes strength extensively and inflates area/length. Symmetry activation is inherently class-dependent even in the control.
3. **All-enabled-head structural gap:** E control closes about 66% of the mean raw S_rel gap to 1; C control about 70%. Neither produces human-equivalent drawings. E does not include disabled rel and oracle orientations are subsequently altered.
4. **Actual routing:** C control improves mean bends/crossings/labels but loses on individual circuits and median wirelength. Correct relative ordering does not guarantee better routes.
5. **Pin alignment:** the measured weighted rate decreases in C despite bend gains. It is neither a sufficient explanation nor a safe stand-alone target.
6. **Reference-placement router limits:** the adjacent-pin counterexample is verified. Other F/G gaps still mix symbol boxes, conventions, labeling and routing and are not fully isolated.
7. **Missing spacing:** consistent with some residual errors, but unproven as the primary missing learned variable; inactive rel, fixed separations, confidence, conflicts, finite budgets and post-solve frames remain alternatives.
8. **Independent semantic issues:** block-role coverage is a verified input/data gap without an efficacy sample here. Local symmetry has a broad-label/global-axis ambiguity; functional benefit of a replacement is unresolved.
9. **Single priority:** improve h3/v3 target/prediction quality with topology-stratified training/development analysis, preserving the existing inference schema. First implementation should be a connected-pair/same-row/same-column error-and-target audit for the GNN owner, with calibrated-probability and routed-quality evaluation. No generic adapter, movement stage, new distance head or retraining is authorized by this report.

| Direction | Decision | Evidence / required gate |
|---|---|---|
| Improve h3/v3 predictions | GO for focused data/model research | Strongest confidence-controlled S_rel effect; include the observed routing regressions. Training requires a separately approved follow-up. |
| Learn local spacing | NO-GO for immediate head/optimizer implementation | Diagnose fixed-pitch/strength/disabled-rel effects first; only a development target study is supported now. |
| Learn pin alignment | NO-GO as the next stand-alone objective | C routing gains occur with lower alignment; full reference alignment still fails physical routing. |
| Improve local symmetry representation | GO for label/metric audit; NO-GO for a replacement head yet | 75/147 rail-only pairs and global-axis mismatch; no functional-group ground truth. |
| Build verified block-role development data | GO | No block efficacy sample; master and semantic pin roles missing from model graph. No Core40-derived tuning. |
| Coordinate routing with Asad | GO | Reproducible adjacent-facing-pin defect and reference-placement wiring/convention gaps; propose a T4 regression/fix, do not change T4 here. Also coordinate the T6 gate-side override contract. |

These ten families are exploratory evidence, not statistical proof or test-set performance. No audit/Core40 outcomes were evaluated. No optimization, parameters, model, solver/router internals, commits, pushes or merges were changed.

## Visual inspection and deliverables

Every circuit has a twelve-panel `_all.svg` at common coordinate-to-pixel scaling, including unavailable strict F panels and supplementary F_pin_preserving. Individual group SVGs/schematic JSONs are retained. Selected PNGs/SVGs were visually inspected for ag-247, ag-2187, ag-1667 and ag-1688; all cases are available, not only favorable ones. ag-247 shows that fewer bends in one-hot C can accompany excessive stretching; ag-1667 shows oracle/control failures and long wired loops compared with named reference connections; ag-1688 shows remaining routing clutter at exact reference pin locations.

- [ag-247:dut: all groups](comparisons/ag-247_dut_all.svg)
- [ag-2187:opamp: all groups](comparisons/ag-2187_opamp_all.svg)
- [ag-514:dut: all groups](comparisons/ag-514_dut_all.svg)
- [ag-2223:opamp: all groups](comparisons/ag-2223_opamp_all.svg)
- [ag-1626:A1: all groups](comparisons/ag-1626_A1_all.svg)
- [ag-1667:opamp: all groups](comparisons/ag-1667_opamp_all.svg)
- [ag-2572:dut: all groups](comparisons/ag-2572_dut_all.svg)
- [ag-1127:dut: all groups](comparisons/ag-1127_dut_all.svg)
- [ag-1688:dut: all groups](comparisons/ag-1688_dut_all.svg)
- [ag-1372:comparator: all groups](comparisons/ag-1372_comparator_all.svg)

## Files, checks and reproduction

Production files are unchanged. New tracked-source candidates: `scripts/diagnose_layout_bottlenecks.py` and `tests/test_layout_bottleneck_diagnosis.py`. The isolated runs directory contains manifest, CSV results/coverage, summary, full constraint diagnostics, per-group detailed pre-routing/per-net measurements, all schematic/SVG comparisons, explicit reference-origin conversion probe, checkpoint verification and supplementary audits. Support scripts are diagnostic artifacts, not pipeline hooks.

Focused tests: **15 passed in 2.36s**. Full existing plus new suite: **55 passed in 19.32s**. Initial test-fixture/parser and observer-closure issues were corrected before the complete run; no failed test is represented as a pass. Runtime assertions validate cached label generation, original prediction immutability, repeated baseline equality and exact pin-preserving transformations. Primary fingerprint verification remains true.

Successful commands (repository-root PowerShell; local dependencies already existed):

```powershell
python -B scripts/diagnose_layout_bottlenecks.py --deps data/review_gnn_20261120/deps
python -B runs/layout_bottleneck_diagnosis/supplementary_reference_probe.py
python -B runs/layout_bottleneck_diagnosis/verify_checkpoint.py
python -B runs/layout_bottleneck_diagnosis/audit_gate_sides.py
python -B runs/layout_bottleneck_diagnosis/audit_order_distance.py
python -B runs/layout_bottleneck_diagnosis/audit_symmetry_labels.py
python -B runs/layout_bottleneck_diagnosis/audit_router_access.py
python -B runs/layout_bottleneck_diagnosis/analyze_results.py
python -B -c "import sys; sys.path[:0]=['data/review_gnn_20261120/deps','data/opamp_fix_20261124/deps']; import pytest; raise SystemExit(pytest.main(['-q','tests']))"
```

The primary script refuses an existing output directory unless --resume passes fingerprints. To reproduce from scratch, preserve this artifact directory, choose a new --out, and copy/use support scripts with their OUT paths adjusted; do not delete or overwrite prior experiments. Checkpoint verification only checks the same ten development records and never replaces the predictions used by the matrix.

Known limits: no expert visual ratings or text-overlap metric; native reference body boxes, mirrored-pair field conventions and label purposes limit cross-library comparisons; no block cases; one-grid access defect not exercised in A; finite FEASIBLE solves; reference-oracle interventions are not deployable estimates; no statistical generalization claim.

## Exact source references

- `src/schemgen/gnn/model.py:77` — orient and pair heads; `src/schemgen/gnn/vocab.py:75` and `src/schemgen/gnn_data.py:40` — numbered block roles and graph construction without master identity.
- `src/schemgen/gnn_data.py:77` — labels and row tolerance; `:120` — shared-any-net symmetry definition.
- `src/schemgen/simple_layout.py:54` and `:87` — master-aware opamp geometry and regenerated symbols; `src/schemgen/render.py:387` — geometry-fitted block rendering.
- `src/schemgen/solver.py:148` — pre-gate frames; `:180` — minimum pitch; `:296` — filtering; `:306` — CP-SAT model/objectives; `:379` — feasibility attempts; `:453` — post-solve gate-side changes. `generate_from_positions` at `:496` uses the simple router and is intentionally bypassed here.
- `src/schemgen/router.py:96` — access-point initialization (`a not in self.pins` at line 134); `:337` — routing and named-net selection; `:442` — unchanged placed-device entry point.
- `src/schemgen/agreement.py:273`, `src/schemgen/metrics.py:61`, `src/schemgen/compare.py:37` / `:94` — official validity/structural scores, geometry metrics and extraction comparison.
- `scripts/diagnose_layout_bottlenecks.py:91` — oracle controls; `:168` — observational solver tracing; `:267` — family split; `:322` — strict F; `:404` — pin/routing geometry diagnostics. Supplementary origin conversion is in `supplementary_reference_probe.py`.
