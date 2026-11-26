# Phase 5 — Controlled gate-side policy ablation

**Decision: retain `wire`. Both existing alternatives are NO-GO under the preregistered engineering contract. No production default was changed. This bounded experiment is complete; no next optimization experiment is started.**

This rejects these two replacements for this checkpoint/cohort/operating point. It does not establish population-wide statistical superiority of wire: both alternative orientation-difference intervals include zero.

## Inputs and execution

- Historical `supervised_balanced_s1`, original canonical cached predictions, exactly the frozen 20 Phase3 development families (one circuit/family, no train-connected families). No augmented production candidate, new inference, training, held-out audit or Core40 evaluation.
- Checkpoint SHA256 `47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133`; prediction SHA256 `e0f6e7a0e5f2a3a87d6da531479311f43f7f4fdf96c1dee8fa4c4c9467d7c4bb`. Full dataset/config/source fingerprints are in [manifest.json](manifest.json). Historical cache association relies on the prior checkpoint verification, not a newly run inference.
- User confirmed coordination with Asad before execution; see [coordination.json](coordination.json) and [COORDINATION.md](COORDINATION.md).
- Exactly 20 calls to native `solve`, each with the existing production `wire` options. Its internal hard-feasibility/full-objective attempts are recorded separately, not additional experimental placement repetitions. No case was rerun to obtain a favorable placement.
- Captured actual pre-gate XY/classes, retained/demoted/removed hard records, native container W/H and symmetry-axis values through read-only call/return observation. Each A/B/C policy was replayed at those identical inputs. All 20 wire replays match the native trace and final XY/rotation/mirror exactly; tracing-on/off classes also match for all 60 replays. No repeated full solver run was used, so unrelated CP-SAT run-to-run variability was not estimated.
- Fresh symbols/pins and independent unchanged grid-router calls for all 60 groups, including unchanged groups. All 60 Schematic JSONs and SVGs saved. No reuse of baseline wires across policies.
- Solver options: grid10, margin20, pitch80/80, hard/sym-hard .9, soft/sym-soft .5, weight scale10, lambda_wl1, lambda_area2, lambda_axis2, lambda_rail0, **use_rel=false**, time budget10 deterministic units, workers8, seed0. Router grid10, keepout0, bend3, cross20, rounds5, port markers true, stub30, border100, expansion cap60000, label budget0, per-device label limit .6, label cutoffs1 crossing/40 length. Full unchanged settings are in [protocol.json](protocol.json).
- Every normalization uses its frozen Phase3 H (40 for this cohort), length/H and area/H². Reference labels are read only for evaluation/asserting the existing metric definition, never by policy decisions.

## Correctness and behavior checks

All **60/60 valid**, **60/60 exact geometry-derived extraction**, **60/60 connectivity-consistent**, with original device names, kinds, terminal order/identifiers and net assignments preserved. All groups have zero symbol/marker overlaps, wire-device hits and wire overlaps. All retained hard row/column/difference predicates and native hard symmetry Y/axis equalities pass against regenerated final symbol box centers. All origin/grid, padded NoOverlap2D, margins and native W/H container bounds pass. Merely high-confidence but dropped/demoted predictions are not incorrectly enforced as retained constraints.

Independent JSON reload recomputed the saved layout metrics, checked common XY and native wire replay. See [verification.json](verification.json): 576 Phase3 artifacts and 604 previously frozen experimental artifacts retain their hashes; source/config/model/cache fingerprints remain unchanged. Existing user changes are preserved.

## Results

All means are family-weighted (one circuit per independent family). N/A reference-symmetry cases are omitted, never replaced with zero. Pin alignment is defined only for eligible two-terminal signal nets. See [summary.json](summary.json), [results_per_circuit.csv](results_per_circuit.csv), [paired_family_metrics.csv](paired_family_metrics.csv) and [results.json](results.json).

| Metric | wire mean / median | rule mean / median | none mean / median | n |
|---|---:|---:|---:|---:|
| pre_s_orient | 0.7396 / 0.7357 | 0.7396 / 0.7357 | 0.7396 / 0.7357 | 20 |
| s_orient | 0.7563 / 0.7625 | 0.7364 / 0.7143 | 0.7396 / 0.7357 | 20 |
| s_rel | 0.6660 / 0.6601 | 0.6660 / 0.6601 | 0.6660 / 0.6601 | 20 |
| symmetry_offset | 2.2244 / 1.5375 | 2.2244 / 1.5375 | 2.2244 / 1.5375 | 16 |
| mirrored_pairs | 0.8350 / 0.8496 | 0.8330 / 0.8286 | 0.6425 / 0.6705 | 16 |
| pin_alignment | 0.5350 / 0.6667 | 0.5383 / 0.6000 | 0.3917 / 0.4000 | 15 |
| hpwl_signal | 4505.0000 / 1690.0000 | 4521.0000 / 1690.0000 | 4588.0000 / 1700.0000 | 20 |
| wirelength | 4392.0000 / 1920.0000 | 4370.0000 / 1950.0000 | 4495.0000 / 1965.0000 | 20 |
| wirelength_norm | 109.8000 / 48.0000 | 109.2500 / 48.7500 | 112.3750 / 49.1250 | 20 |
| bends | 32.1500 / 23.5000 | 32.2500 / 23.5000 | 34.7000 / 23.5000 | 20 |
| crossings | 3.6000 / 1.5000 | 3.5000 / 1.0000 | 4.0500 / 1.0000 | 20 |
| labels | 7.3500 / 7.0000 | 7.3500 / 7.0000 | 7.6000 / 7.0000 | 20 |
| area_norm | 237.0744 / 108.5125 | 238.8755 / 108.5125 | 238.4389 / 108.5125 | 20 |
| s_cross | 0.3778 / 0.1526 | 0.3796 / 0.3500 | 0.3728 / 0.3056 | 20 |
| s_bend | 0.4310 / 0.3964 | 0.4425 / 0.4000 | 0.4273 / 0.3698 | 20 |

The unchanged S_rel and box-center symmetry offset follow the frozen coordinates and unchanged body centers in these data. They do not imply that h3/v3 uniquely determines S_rel in general. Orientation flips still change pins, routability, mirrored-pair rate, wires, markers and final drawing area. Total physical wirelength can be below signal HPWL because net labels supply logical connections without a continuous physical path.

## Paired uncertainty and frozen acceptance

10,000 paired 20-family bootstrap draws, seed20261125; exactly the same draws for all groups/metrics. Descriptive 95% intervals and median-difference intervals are in summary.json. Decisions use Bonferroni 97.5% two-sided intervals for the two alternative-vs-wire comparisons within each metric. No simultaneous confidence claim over every exploratory metric is made. W/T/L directions reflect higher/lower-is-better; selected-pair/change-count W/T/L has no quality interpretation.

| Metric | rule delta mean [97.5% CI]; W/T/L | none delta mean [97.5% CI]; W/T/L |
|---|---:|---:|
| s_orient | -0.0198 [-0.0565, 0.0098]; 2/14/4 | -0.0167 [-0.0881, 0.0603]; 6/6/8 |
| s_rel | 0.0000 [0.0000, 0.0000]; 0/20/0 | 0.0000 [0.0000, 0.0000]; 0/20/0 |
| symmetry_offset | 0.0000 [0.0000, 0.0000]; 0/16/0 | 0.0000 [0.0000, 0.0000]; 0/16/0 |
| mirrored_pairs | -0.0019 [-0.0190, 0.0133]; 2/12/2 | -0.1924 [-0.3799, -0.0379]; 3/4/9 |
| pin_alignment | 0.0033 [-0.0444, 0.0556]; 1/13/1 | -0.1433 [-0.2964, -0.0235]; 0/10/5 |
| hpwl_signal | 16.0000 [3.5000, 32.5000]; 0/14/6 | 83.0000 [27.0000, 144.0000]; 2/6/12 |
| wirelength | -22.0000 [-209.5062, 89.5000]; 2/11/7 | 103.0000 [-65.5062, 293.0000]; 5/7/8 |
| bends | 0.1000 [-1.1000, 1.1500]; 3/12/5 | 2.5500 [-0.1500, 5.4500]; 4/7/9 |
| crossings | -0.1000 [-0.9000, 0.6000]; 3/15/2 | 0.4500 [-0.1000, 1.1500]; 3/12/5 |
| labels | 0.0000 [0.0000, 0.0000]; 0/20/0 | 0.2500 [-0.2000, 0.7500]; 1/15/4 |
| area_norm | 1.8011 [0.1735, 4.7936]; 0/15/5 | 1.3645 [-0.0986, 2.9409]; 2/12/6 |

Frozen gates require orientation mean gain >=.02 with corrected lower CI>0, at least3 winning families, more wins than losses, and positive gain after removing the largest winner. Reference guards: mean S_rel loss<=.01, per-family loss<=.05, normalized symmetry-offset increase<=.10, mirrored-rate mean loss<=.02/per-family<=.25. Counts allow at most min(5% of baseline mean, absolute cap), caps1 bend/.25 crossing/.25 label. Wirelength and area ratios of means **and medians** must each<=1.05. Point guards and corrected uncertainty guards must both pass, alongside complete correctness.

**Rule: NO-GO.** Mean orientation change -0.01984; corrected interval [-0.05651,0.00978], whose upper bound is below the required +0.02 target. Only2 wins versus4 losses and14 ties; removing the largest winner leaves -0.02546. Routing noninferiority is also not established for several guards, even though their point means are mostly small. This is not a significant orientation-harm claim (interval spans zero).

**None: NO-GO.** Mean orientation change -0.01667; corrected interval [-0.08810,0.06029], so orientation alone is uncertain, with6 wins/8 losses/6 ties. The explicit rejection evidence is mirrored-pair regression: mean loss0.19245, corrected loss interval [0.03786,0.37988], above the .02 limit. Five families violate the .25 per-family mirrored-rate loss cap (ag-1127, ag-1198, ag-652, ag-407, ag-547). Observed bends increase2.55 and crossings .45 exceed allowed increases1 and .18, respectively, although their corrected intervals do not independently establish those excesses. The cohort does not show an average orientation win that could justify a routing trade-off.

| Guard | rule point / uncertainty | none point / uncertainty |
|---|---|---|
| s_rel | True / True | True / True |
| symmetry_offset | True / True | True / True |
| mirrored_pairs | True / True | False / False |
| bends | True / False | False / False |
| crossings | True / False | False / False |
| labels | True / True | True / False |
| wirelength_norm_mean_ratio | True / True | True / False |
| wirelength_norm_median_ratio | True / False | True / False |
| area_norm_mean_ratio | True / True | True / True |
| area_norm_median_ratio | True / False | True / True |

Full guard values, corrected intervals and decision reasons: [decision.json](decision.json). No alternative meets adoption requirements. Keep wire and stop this direction.

## Policy decisions and cost provenance

| Mode | Selected pairs | Selected unchanged | Changed devices | Correct gained / lost vs pre-gate | Actual HPWL evaluations |
|---|---:|---:|---:|---:|---:|
| wire | 100 | 35 | 87 | 47 / 40 | 200 |
| rule | 100 | 37 | 83 | 40 / 43 | 0 |
| none | 0 | 0 | 0 | 0 / 0 | 0 |

Gains/losses count correct devices against the reference relative to the **same pre-gate state**, not relative to wire; circuit S_orient is a family-weighted fraction, so total device gains do not equal the macro score difference. Rule and wire greedily select the same 100 disjoint pairs here, but choose different classes; selected-but-unchanged pairs remain explicit events.

Each [gate_side_traces/](gate_side_traces/) file retains exact processing order, probabilities, identities, checks, done sets, skipped reasons, trial feasibility, actual evaluated HPWL, tie reason and class changes using the accepted [Phase4B trace schema](../gate_side_provenance/SCHEMA.md). [example_decisions.json](example_decisions.json) includes native examples. Wire evaluates 200 trial costs; rule evaluates zero costs and none visits zero candidates. Their unavailable costs remain null; they are not filled by extra scoring. Chosen cost lists are in per-circuit rows. Those local control-net HPWL values can revisit nets and **must not be added as a whole-circuit wirelength**. Signal-net HPWL is separately recomputed from visible pins of non-supply/non-ground nets spanning distinct devices; actual routed length sums physical segments.

## Visual evidence

All20 [reference–wire–rule–none SVG comparisons](comparisons/index.html) use identical coordinate-to-pixel scales within each comparison (no per-panel autofit). The index includes every cohort case. Representative full-cohort extrema were rasterized with resvg and actually inspected; these post-evaluation selections do not affect thresholds, policies or decisions:

- [ag-1688](comparisons/ag-1688_dut.svg), largest orientation gain / better orientation with worse routing: none0.8696 versus wire0.4783, but bends36 versus28 and physical wirelength+450. The reference has compact, continuous transistor branches; all generated panels still have separated functional branches and large detours. Turning gate sides alone does not repair those fixed positions.
- [ag-2455](comparisons/ag-2455_dut.svg), largest bend regression: none gains0.0465 orientation, bends79 versus63, crossings14 versus11, labels20 versus19, despite length decreasing290. The lower signal path and long outer returns remain visually prominent; shorter total length is not sufficient evidence of readability.
- [ag-2572](comparisons/ag-2572_dut.svg), largest crossing regression: none orientation0.4643 versus wire0.6786, crossings9 versus5, bends37 versus28, length+890. The none panel adds long top/central connections, with poorly facing local terminals and extra crossing structure.
- [ag-1127](comparisons/ag-1127_dut.svg), largest length regression: none length+900, bends62 versus50, orientation0.7333 versus0.8667. The none panel has long high return connections around the upper devices; the reference's compact vertically organized branches remain unlike all fixed-coordinate generated panels.
- [ag-2453](comparisons/ag-2453_dut.svg), greedy selection:34 later symmetry candidates are explicitly blocked by done-set membership. Rule orientation0.575 versus wire0.775 while bends fall68 versus74; none retains a dense central wire bundle. The trace demonstrates the actual greedy history, not a counterfactual claim that a different selection would help.
- [ag-247](comparisons/ag-247_dut.svg), unchanged: all policies render the same geometry and S_orient1.0, bends9. The feedback resistor/source arrangement still differs from the reference despite perfect orientation, illustrating the limited scope of this intervention.

## Tests, changes and limitations

- `python -B runs/gate_side_policy_ablation/checks.py`: artifact harness checks passed; unchanged complete repository suite **112 passed**. Log and exit code: [test_results/full.log](test_results/full.log), [full.json](test_results/full.json), [harness.json](test_results/harness.json). The suite was run twice while preparing the harness; both passed; the final recorded run is112 passed in30.84s. This repeats tests, not circuit solves.
- `python -B runs/gate_side_policy_ablation/run.py`: completed20 single placement captures /60 independent routed-rendered groups. [execution.json](execution.json).
- `python -B runs/gate_side_policy_ablation/analyze.py`, `verify_results.py`, `visualize.py`: completed on saved outputs; no extra placement/router trials.
- Only new artifacts/scripts under `runs/gate_side_policy_ablation/` were added. Production `src/`, `scripts/`, `tests/`, configurations, models and previous artifacts were not edited. Optional tracing remains disabled by default. No commit, push or merge.
- Harness startup had two tuple/list/key serialization assertions after the first captured solve; that exact saved placement was resumed without solving it again. A coordination-record shell-quoting failure occurred before execution. Both are disclosed in [development_issues.json](development_issues.json); no unsuccessful scientific outcome was discarded.
- This is a small development cohort and one historical checkpoint/frozen XY state per family. It does not test placement re-optimization for each mode, augmented checkpoints, other settings or held-out generalization. CP-SAT nondeterminism was avoided by replay, not measured with full repetitions. Reference symbols and label conventions differ. Label count is available; reliable text-label overlap/readability scoring is not implemented by the existing metrics and was not fabricated. Symbol/marker overlap is measured separately.
- No held-out audit/Core40 results were produced, intentionally under the task restriction. No new policy, objective, threshold, training, inference adapter or movement optimizer was introduced. **Remaining action: retain the production wire setting; archive this NO-GO evidence. Any different optimization direction requires a separate task.**

## Per-circuit evidence

| Circuit | S_orient wire / rule / none | Bends wire / rule / none | Crossings wire / rule / none |
|---|---:|---:|---:|
| [ag-247:dut](comparisons/ag-247_dut.svg) | 1.0000 / 1.0000 / 1.0000 | 9 / 9 / 9 | 0 / 0 / 0 |
| [ag-514:dut](comparisons/ag-514_dut.svg) | 0.6250 / 0.6250 / 0.6250 | 27 / 27 / 27 | 2 / 2 / 2 |
| [ag-2572:dut](comparisons/ag-2572_dut.svg) | 0.6786 / 0.6071 / 0.4643 | 28 / 27 / 37 | 5 / 5 / 9 |
| [ag-1127:dut](comparisons/ag-1127_dut.svg) | 0.8667 / 0.8667 / 0.7333 | 50 / 50 / 62 | 7 / 7 / 7 |
| [ag-1688:dut](comparisons/ag-1688_dut.svg) | 0.4783 / 0.5652 / 0.8696 | 28 / 30 / 36 | 2 / 2 / 1 |
| [ag-909:dut](comparisons/ag-909_dut.svg) | 0.8182 / 0.8182 / 1.0000 | 13 / 13 / 12 | 0 / 0 / 0 |
| [ag-1198:dut](comparisons/ag-1198_dut.svg) | 0.5814 / 0.5814 / 0.6977 | 80 / 80 / 81 | 5 / 5 / 7 |
| [ag-652:dut](comparisons/ag-652_dut.svg) | 0.9375 / 0.9375 / 0.8750 | 15 / 15 / 14 | 0 / 0 / 0 |
| [ag-2455:dut](comparisons/ag-2455_dut.svg) | 0.6047 / 0.6512 / 0.6512 | 63 / 65 / 79 | 11 / 15 / 14 |
| [ag-166:dut](comparisons/ag-166_dut.svg) | 1.0000 / 1.0000 / 1.0000 | 4 / 4 / 4 | 0 / 0 / 0 |
| [ag-1188:dut](comparisons/ag-1188_dut.svg) | 0.2308 / 0.2308 / 0.2308 | 20 / 20 / 20 | 1 / 1 / 1 |
| [ag-2453:dut](comparisons/ag-2453_dut.svg) | 0.7750 / 0.5750 / 0.6750 | 74 / 68 / 65 | 19 / 14 / 21 |
| [ag-215:dut](comparisons/ag-215_dut.svg) | 0.7143 / 0.7143 / 0.5714 | 7 / 11 / 12 | 0 / 1 / 1 |
| [ag-407:dut](comparisons/ag-407_dut.svg) | 0.9000 / 0.9000 / 0.8000 | 16 / 16 / 18 | 0 / 0 / 0 |
| [ag-1331:dut](comparisons/ag-1331_dut.svg) | 0.6389 / 0.6389 / 0.7222 | 37 / 41 / 39 | 0 / 0 / 0 |
| [ag-1094:dut](comparisons/ag-1094_dut.svg) | 0.7143 / 0.7143 / 0.7381 | 110 / 105 / 107 | 16 / 15 / 15 |
| [ag-102:dut](comparisons/ag-102_dut.svg) | 1.0000 / 1.0000 / 1.0000 | 4 / 4 / 4 | 0 / 0 / 0 |
| [ag-547:dut](comparisons/ag-547_dut.svg) | 0.9000 / 0.7000 / 0.8000 | 18 / 18 / 18 | 2 / 1 / 1 |
| [ag-2303:dut](comparisons/ag-2303_dut.svg) | 0.9118 / 0.8529 / 0.5882 | 32 / 34 / 42 | 2 / 2 / 2 |
| [ag-487:dut](comparisons/ag-487_dut.svg) | 0.7500 / 0.7500 / 0.7500 | 8 / 8 / 8 | 0 / 0 / 0 |
