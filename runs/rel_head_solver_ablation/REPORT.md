# Phase 6 — Existing REL head solver ablation

**Retain `use_rel=false`, `gate_side="wire"` and the historical checkpoint. Neither alternative passed.** This final bounded optimization experiment is complete and stopped. Phase5 NO-GO for rule/none remains accepted; gate-side policy is wire in every arm. No further optimization phase is proposed or started.

## Preflight, contract and preservation

Read the completed Phase4A/4B/5 reports. Work stayed on `boyu-gnn-optimization`, HEAD `8245ff5d41ca2abe4174fedf9dff25c75ba48666`. Existing user changes in training and solver files were preserved byte-for-byte; no production file was edited. The user explicitly confirmed Phase6 coordination with Asad before experiment execution; evidence is in manifest.json.

Historical `supervised_balanced_s1` checkpoint SHA256 `47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133`, original canonical cache SHA256 `e0f6e7a0e5f2a3a87d6da531479311f43f7f4fdf96c1dee8fa4c4c9467d7c4bb`. Cache association uses prior checkpoint-verification evidence; no new inference or training was performed. Exactly the same20 family-isolated Phase5 development circuits, original references and H=40 normalization scales were used. No audit/Core40 evaluation.

Class order is `left,right,above,below`, for device j as seen from i ([vocab.py](../../src/schemgen/gnn/vocab.py), RELATIONS). [agreement.py](../../src/schemgen/agreement.py) relation(), lines173–186, uses box centers, larger absolute offset and horizontal ties. Native [solver.py](../../src/schemgen/solver.py), lines228–250, uses right/left sign plus horizontal-dominance inequalities, vertical dominance stricter by1 integer grid unit. The native nested function AST was exercised with all289 integer offsets in [-8,8]² for each class (**1,156 checks**); every class/tie/coincident-center exclusion matches relation(). All20 current-symbol centers are exact integer solver-grid points, so no flooring discrepancy was hidden. [Native equation test](test_results/native_equations.json). No implementation discrepancy was found; no solver fix was needed.

Eligibility: first argmax on probability ties; p>=soft_p=.5; positive `round(rel_weight * _weight(p,10))`. `_weight` clamps p into[1e-6,.999], rounds10×log-odds and floors at0 (solver.py100–102). The native full-objective coefficient is10×that integer weight. REL has no hard threshold and creates no hard predicates. Weight.5 can round weak predicates to0, so it is not a uniform continuous rescaling; actual eligibility/rounded weights and native literals were captured.

[protocol.json](protocol.json) froze all configurations and numerical decision rules before any development solve. A=use_rel false, B=true/weight1.0, C=true/weight.5. Every other effective option is identical to Phase5: grid10, margin20, pitch80/80, confidence thresholds .9/.5, lambda_wl1/lambda_area2/lambda_axis2/lambda_rail0, gate_side wire, seed0,8 workers and10 deterministic-time units (native wall cap200s). Unchanged router/provider/renderer, original weights, same reference metric definitions and normalizations. No sweep, threshold fitting or outcome-dependent configuration was used.

## Actual native execution

Exactly **60 independent native development solve calls**, one per circuit/configuration, each followed by regenerated symbols/pins, unchanged grid routing and rendering. No Phase5 coordinates, hints or wires were reused. The internal native hard-feasibility/full-objective attempts are logged separately in [constraint_diagnostics.json](constraint_diagnostics.json) and [solves/](solves/); those are not favorable experimental reruns.

Read-only call/return observation recorded exact hard-only model-text fingerprints, native W/H/axis values, hard partitions, status, objective value, actual REL soft declarations/coefficient/literal values and accepted gate trace. No model/objective/search mutation or extra trial evaluation. Full-objective status counts: **{'A': {'OPTIMAL': 9, 'FEASIBLE': 11}, 'B': {'OPTIMAL': 8, 'FEASIBLE': 12}, 'C': {'OPTIMAL': 8, 'FEASIBLE': 12}}**.

All initial hard inputs equal across arms: **True**. Retained/demoted/removed partitions equal: **True**. Actual hard-only model fingerprints/statuses/hint values equal: **True**. This directly tests the implementation: objective=False never applies the REL soft list, so REL does not change native hard feasibility inputs in this experiment. Per-family comparisons are saved in solves/*_hard_stage_comparison.json.

Fresh baseline vs Phase5 position differences: **['ag-1094:dut']**. Baseline metric differences: **{'ag-1094:dut': {'s_rel': [0.5423925667828107, 0.5331010452961672], 'bends': [110, 96], 'crossings': [16, 11], 'labels': [17, 19], 'wirelength': [12140.0, 11940.0]}}**. This is the observed one-run comparison, not a universal determinism guarantee. No unfavorable attempt was rerun. The fixed multiworker deterministic-work budget is unchanged; FEASIBLE incumbents are not proofs of global optimality. Adding REL changes both preferences and CP-SAT search complexity under that same budget. Observed pipeline effects cannot be attributed solely to classifier accuracy or assumed optimal placements. Best-bound/search-gap instrumentation was not added; unavailable bounds were not fabricated.

## Correctness

Per-arm counts (20 cases each): `{'A': {'valid': 20, 'exact': 20, 'symbol_marker_overlaps': 0, 'wire_hits': 0, 'wire_overlaps': 0, 'hard_violations': 0, 'margin_violations': 0}, 'B': {'valid': 20, 'exact': 20, 'symbol_marker_overlaps': 0, 'wire_hits': 0, 'wire_overlaps': 0, 'hard_violations': 0, 'margin_violations': 0}, 'C': {'valid': 20, 'exact': 20, 'symbol_marker_overlaps': 0, 'wire_hits': 0, 'wire_overlaps': 0, 'hard_violations': 0, 'margin_violations': 0}}`.

Exact extraction uses geometry-derived connectivity against the original netlist, alongside native validity/consistency checks. Original names, terminal identifiers/order/nets and pin geometry are verified on reloaded JSON. Final regenerated boxes are checked against retained difference predicates, hard symmetry row/axis equalities, native container bounds and margin-inflated NoOverlap2D. Dropped/demoted predictions are not treated as retained hard constraints. [verification.json](verification.json) records every saved group and independent metric/geometry reload checks. Source/config/checkpoint/cache and all fingerprinted Phase3/4A/4B/5 artifacts are unchanged.

## Family-weighted results

One independent family per circuit; all20 remain in primary means. Undefined symmetry/pin-alignment queries are omitted with explicit counts, never zero-filled. Reference h3/v3 agreement uses the existing drawing_labels tolerance (0.25 times median symbol height); native hard equality/order uses exact model centers and pitches. Correct hard coverage counts reference-correct retained h3/v3 classes and positive sym predicates over all known h3/v3 queries plus positive reference symmetry queries; retained precision has a different denominator. Correct negative symmetry predictions are not positive retained predicates. Physical routed length, logical signal HPWL and policy control-net HPWL are distinct. Labels can supply logical connections without continuous physical wire; routed length can therefore be below HPWL. Normalized drawing area includes symbols/markers/wires, not text extents.

| Metric | Baseline mean / median | REL1.0 mean / median | REL0.5 mean / median | Defined families |
|---|---:|---:|---:|---:|
| s_rel | 0.6656 / 0.6601 | 0.6175 / 0.6108 | 0.6584 / 0.7138 | 20 |
| s_orient | 0.7563 / 0.7625 | 0.7348 / 0.7238 | 0.7430 / 0.7321 | 20 |
| h3_agreement | 0.6691 / 0.7071 | 0.6530 / 0.6877 | 0.6661 / 0.6897 | 20 |
| v3_agreement | 0.8424 / 0.8500 | 0.8144 / 0.8287 | 0.8394 / 0.8564 | 20 |
| symmetry_offset | 2.2244 / 1.5375 | 2.0741 / 1.6458 | 2.0203 / 1.5766 | 16 |
| mirrored_pairs | 0.8350 / 0.8496 | 0.8025 / 0.7750 | 0.8067 / 0.7750 | 16 |
| correct_hard_coverage | 0.4534 / 0.4474 | 0.4534 / 0.4474 | 0.4534 / 0.4474 | 20 |
| incorrect_hard_per_device | 0.7285 / 0.1607 | 0.7285 / 0.1607 | 0.7285 / 0.1607 | 20 |
| correct_retained_hard | 226.9000 / 108.5000 | 226.9000 / 108.5000 | 226.9000 / 108.5000 | 20 |
| incorrect_retained_hard | 24.0000 / 4.0000 | 24.0000 / 4.0000 | 24.0000 / 4.0000 | 20 |
| hpwl_signal | 4504.0000 / 1690.0000 | 3928.5000 / 1870.0000 | 4132.5000 / 1800.0000 | 20 |
| wirelength | 4382.0000 / 1920.0000 | 4279.0000 / 2240.0000 | 4335.0000 / 2170.0000 | 20 |
| wirelength_norm | 109.5500 / 48.0000 | 106.9750 / 56.0000 | 108.3750 / 54.2500 | 20 |
| bends | 31.4500 / 23.5000 | 39.5000 / 25.0000 | 35.1500 / 24.0000 | 20 |
| crossings | 3.3500 / 1.5000 | 7.0500 / 0.5000 | 6.5500 / 1.0000 | 20 |
| labels | 7.4500 / 7.0000 | 7.8000 / 5.5000 | 7.3500 / 5.5000 | 20 |
| pin_alignment | 0.5350 / 0.6667 | 0.4822 / 0.4000 | 0.6089 / 0.7500 | 15 |
| area_norm | 237.0744 / 108.5125 | 184.8374 / 116.5438 | 213.7537 / 104.5500 | 20 |
| s_cross | 0.3778 / 0.1526 | 0.3050 / 0.0500 | 0.3487 / 0.1536 | 20 |
| s_bend | 0.4322 / 0.3964 | 0.4011 / 0.3280 | 0.4303 / 0.3852 | 20 |

## Paired analysis and preregistered decision

10,000 paired family bootstrap draws, seed20261126, same20-family draws for all arms/metrics. Corrected97.5% two-sided intervals account for the two alternative-vs-baseline comparisons within each metric; the noninferiority guards form an intersection rule. No simultaneous confidence claim over all exploratory metrics. [summary.json](summary.json) also provides descriptive95% and paired-median intervals; [paired_family_metrics.csv](paired_family_metrics.csv) retains every defined paired delta. W/T/L follows metric quality direction; activation/count diagnostics have no inherent win/loss meaning.

| Metric | REL1.0 delta mean [97.5% CI]; W/T/L | REL0.5 delta mean [97.5% CI]; W/T/L |
|---|---:|---:|
| s_rel | -0.0480 [-0.1144, 0.0078]; 7/2/11 | -0.0072 [-0.0617, 0.0458]; 8/3/9 |
| s_orient | -0.0214 [-0.0436, -0.0035]; 0/15/5 | -0.0133 [-0.0334, 0.0023]; 1/16/3 |
| h3_agreement | -0.0161 [-0.0434, 0.0084]; 4/9/7 | -0.0030 [-0.0223, 0.0152]; 6/9/5 |
| v3_agreement | -0.0280 [-0.0800, 0.0026]; 2/11/7 | -0.0030 [-0.0129, 0.0071]; 4/11/5 |
| symmetry_offset | -0.1503 [-0.7549, 0.4073]; 5/6/5 | -0.2041 [-0.6255, 0.1640]; 5/7/4 |
| mirrored_pairs | -0.0325 [-0.0893, 0.0077]; 2/11/3 | -0.0282 [-0.0826, 0.0091]; 2/10/4 |
| correct_hard_coverage | 0.0000 [0.0000, 0.0000]; 0/20/0 | 0.0000 [0.0000, 0.0000]; 0/20/0 |
| incorrect_hard_per_device | 0.0000 [0.0000, 0.0000]; 0/20/0 | 0.0000 [0.0000, 0.0000]; 0/20/0 |
| bends | 8.0500 [1.4000, 16.6500]; 4/7/9 | 3.7000 [-1.3500, 10.5000]; 7/6/7 |
| crossings | 3.7000 [0.0000, 9.5506]; 3/11/6 | 3.2000 [-0.0500, 7.5500]; 4/10/6 |
| labels | 0.3500 [-0.8000, 1.9000]; 3/13/4 | -0.1000 [-0.7500, 0.5000]; 4/12/4 |
| wirelength_norm | -2.5750 [-13.6631, 5.1002]; 6/2/12 | -1.1750 [-6.5750, 3.4750]; 4/6/10 |
| area_norm | -52.2370 [-131.0039, 6.5992]; 7/2/11 | -23.3206 [-65.5907, 11.6295]; 5/4/11 |
| pin_alignment | -0.0528 [-0.1906, 0.0606]; 2/10/3 | 0.0739 [-0.0969, 0.2734]; 4/10/1 |

Adoption requires100% correctness, mean ΔS_rel>=.02 and corrected lower CI>0; at least3 winning families, wins>losses, positive leave-largest-winner-out mean. Structural point/uncertainty guards: mean S_orient/h3/v3/correct-hard-coverage losses<=.01; symmetry offset increase<=.10H; mirrored-rate loss<=.02; incorrect hard/device increase<=.05. Observed per-family caps: S_orient/h3/v3 loss<=.05 and mirrored-rate loss<=.25. Count increase limit=min(5% of baseline mean, cap1 bend/.25 crossing/.25 label). Both means and medians of normalized length/area must have candidate/baseline ratios<=1.05, including corrected uncertainty guards. These values were frozen, not selected from these outcomes.

NO-GO means a preregistered rejection condition is met (new correctness failure, primary adjusted upper CI<.02, per-family cap failure or corrected guard regression); failure to demonstrate GO without rejection evidence is INCONCLUSIVE. A positive primary proxy with a routing guard breach is explicitly a trade-off. Detailed guard point values, corrected intervals and pass/fail fields are in [decision.json](decision.json).

### REL1.0: NO-GO

Mean ΔS_rel=-0.0480, corrected CI [-0.1144, 0.0078]; wins/ties/losses=7/2/11. Leave-largest-winner-out mean=-0.0580. Primary pass=False; distributed pass=False; correctness pass=True.

Observed family-cap failures: s_orient, h3_agreement, v3_agreement, mirrored_pairs. Point-guard failures: s_orient, h3_agreement, v3_agreement, mirrored_pairs, bends, crossings, labels, wirelength_norm_median_ratio, area_norm_median_ratio. Noninferiority not established by corrected intervals: s_orient, h3_agreement, v3_agreement, symmetry_offset, mirrored_pairs, bends, crossings, labels, wirelength_norm_mean_ratio, wirelength_norm_median_ratio, area_norm_median_ratio. Corrected intervals establish regression beyond tolerance for: bends. Observed structural/routing trade-off flag=False.

### REL0.5: NO-GO

Mean ΔS_rel=-0.0072, corrected CI [-0.0617, 0.0458]; wins/ties/losses=8/3/9. Leave-largest-winner-out mean=-0.0210. Primary pass=False; distributed pass=False; correctness pass=True.

Observed family-cap failures: s_orient, h3_agreement, mirrored_pairs. Point-guard failures: s_orient, mirrored_pairs, bends, crossings, wirelength_norm_median_ratio. Noninferiority not established by corrected intervals: s_orient, h3_agreement, v3_agreement, symmetry_offset, mirrored_pairs, bends, crossings, labels, wirelength_norm_median_ratio, area_norm_mean_ratio, area_norm_median_ratio. Corrected intervals establish regression beyond tolerance for: none. Observed structural/routing trade-off flag=False.

## Observed mechanism

The full [rel_satisfaction_analysis.json](rel_satisfaction_analysis.json) contains every predicted pair's class/confidence/eligibility/rounded weights, reference class, pre/post gate geometric class and actual native literal value. [rel_satisfaction_summary.json](rel_satisfaction_summary.json) and [rel_mechanism_per_circuit.csv](rel_mechanism_per_circuit.csv) explain fit, conflicts and family concentration:

| Quantity | Baseline | REL1.0 | REL0.5 |
|---|---:|---:|---:|
| pairs | 6137.0000 | 6137.0000 | 6137.0000 |
| eligible_if_enabled | 4939.0000 | 4939.0000 | 4585.0000 |
| active | 0.0000 | 4939.0000 | 4585.0000 |
| active_reference_correct | 0.0000 | 3164.0000 | 3000.0000 |
| pooled_active_reference_accuracy | N/A | 0.6406 | 0.6543 |
| pooled_weighted_reference_accuracy | N/A | 0.7826 | 0.7839 |
| active_satisfied_pre | 0.0000 | 3666.0000 | 3762.0000 |
| active_satisfied_post | 0.0000 | 3666.0000 | 3762.0000 |
| same_active_subset_satisfied_baseline | 0.0000 | 3958.0000 | 3743.0000 |
| satisfaction_gain_same_subset | 0.0000 | -292.0000 | 19.0000 |
| pooled_weighted_pre_satisfaction | N/A | 0.8805 | 0.9041 |
| pooled_weighted_baseline_satisfaction | N/A | 0.8897 | 0.8910 |
| native_literal_true | 0.0000 | 3657.0000 | 3760.0000 |
| native_literal_unavailable | 0.0000 | 0.0000 | 0.0000 |
| satisfied_but_literal_false | 0.0000 | 9.0000 | 2.0000 |
| hard_axis_incompatible_proven | 0.0000 | 15.0000 | 9.0000 |
| hard_axis_incompatible_correct | 0.0000 | 11.0000 | 7.0000 |

Active means **actually declared nonzero native soft predicate**, not an enforced hard relation. Native literal1 implies geometric satisfaction; literal0 does not alone prove violation because constraints are one-way reified and finite-budget incumbents may not maximize every Boolean. Geometric satisfaction is measured independently before/after gate adjustment. Comparisons against baseline use the **same active pair subset for each candidate**, avoiding selection bias from weight.5 zeroing some predicates. The aggregate baseline row has0 active predicates because use_rel=false, not because its geometry satisfies none.

Reference-correct predicted REL classes and geometric fit are separate quantities; a wrong predicted class can gain satisfaction while lowering S_rel. The native weighted REL penalty is saved per circuit but different-arm objective totals are not comparable quality scores. Gate policy stays wire; changed placement can still change its pair eligibility and final orientations. Gate traces distinguish these downstream effects from pre-gate GNN orientation classes.

**Measured fit does not establish pipeline improvement.** Of6,137 total pairs, REL1.0 activates4,939 predicates with3,164 reference-correct classes (64.06%); REL0.5 activates4,585 with3,000 correct (65.43%). Same-subset geometric satisfaction changes3,958→3,666 for REL1.0 and3,743→3,762 for REL0.5. Pooled native-weighted satisfaction changes88.97%→88.05% and89.10%→90.41%, respectively. Thus weight.5 improves its own weighted proxy while mean S_rel still falls0.00717 and routing/structural guards fail. Weight1.0 does not even improve aggregate weighted REL fit under the fixed full-objective search budget; other terms and finite-budget incumbents preclude that guarantee. This is a pipeline outcome, not proof that the REL representation is inherently useless.

Concrete reference-correct→wrong transitions are saved in [prediction_fit_examples.json](prediction_fit_examples.json). For ag-102, IREF→XM2 is predicted below with p=0.845623/weight17, while the reference and baseline are right; REL1.0 satisfies below. For ag-247, RF→RS is predicted below with p=0.749234/weight11 while reference and baseline are right; it becomes below. These illustrate actual prediction/geometry disagreements without claiming a particular term alone caused the entire circuit result.

Hard-axis conflict counts are conservative proofs using max-plus closure of retained native axis difference edges. A predicted right/left/above/below requires strict displacement in that direction; a retained closure proving the reverse nonnegative displacement makes it impossible. These are sufficient sign-incompatibility proofs, not a complete classification involving all bounds, no-overlap, soft terms and cross-axis magnitudes. All proven conflicts are verified geometrically unsatisfied; no counterfactual solver runs were added. Retained hard constraints are preserved even when they conflict with desired REL fit. Only15/4,939 and9/4,585 active predicates have these sufficient conflict proofs, so this subset alone cannot account for the much larger observed quality losses. Absence of this proof does not prove full-model compatibility. Reference-toleranced axis classes and native exact equality remain distinct semantics; a reference-correct class is not interchangeable with exact geometric realization.

| Group | Device-count bin | Families | Mean ΔS_rel | Mean per-family wirelength ratio | Mean per-family area ratio |
|---|---|---:|---:|---:|---:|
| Baseline REL disabled | 10-19 | 5 | 0.0000 | 1.0000 | 1.0000 |
| Baseline REL disabled | 2-9 | 6 | 0.0000 | 1.0000 | 1.0000 |
| Baseline REL disabled | 20-39 | 5 | 0.0000 | 1.0000 | 1.0000 |
| Baseline REL disabled | 40+ | 4 | 0.0000 | 1.0000 | 1.0000 |
| REL1.0 | 10-19 | 5 | -0.0017 | 1.0915 | 1.0714 |
| REL1.0 | 2-9 | 6 | -0.0865 | 1.0263 | 1.0351 |
| REL1.0 | 20-39 | 5 | 0.0386 | 1.0674 | 1.0217 |
| REL1.0 | 40+ | 4 | -0.1566 | 0.9031 | 0.6331 |
| REL0.5 | 10-19 | 5 | 0.0527 | 1.1229 | 0.9700 |
| REL0.5 | 2-9 | 6 | -0.0452 | 1.0130 | 1.0167 |
| REL0.5 | 20-39 | 5 | 0.0345 | 1.0052 | 1.0158 |
| REL0.5 | 40+ | 4 | -0.0771 | 0.9662 | 0.7886 |

These size groups are descriptive, not extra tuning groups or independent evidence for selecting a new configuration. Correlations in the mechanism JSON are descriptive, not causal. All circuit results, including small-case losses and large-case failures, appear below; no family was removed from decisions.

## Visual evidence

All20 [Reference | Baseline | REL1.0 | REL0.5 comparisons](comparisons/index.html) use a single coordinate-to-pixel scale within each comparison, with no per-panel autofit. Full-cohort extrema were selected after evaluation for inspection only; they do not affect weights/thresholds/decisions. The following are notes from actual resvg PNG inspection:

- [ag-1188](comparisons/ag-1188_dut.svg), largest local structural gain: REL0.5 raises S_rel 0.5128→0.7692, with unchanged S_orient 0.2308. The generated lower network becomes a long vertical branch rather than the reference's compact two-sided resonator. Bends20→21 and physical length+18.1%, despite drawing area falling40.0%. This is a local proxy gain with a length trade-off, not an unconditional readability success.
- [ag-1198](comparisons/ag-1198_dut.svg), largest structural/crossing/bend regression: REL1.0 changes S_rel0.7863→0.3942, bends80→132, crossings5→46, labels12→22. The reference has visually distinct power and transistor networks; REL1.0 crowds many devices into a central mesh. Area falls to37.2% of baseline, illustrating that compaction can worsen structure and readability. REL0.5 avoids that severe mesh but still has long outer connections and11 crossings.
- [ag-2572](comparisons/ag-2572_dut.svg), largest area expansion: REL1.0 area+64.8%, length+11.1%, bends28→39 and crossings5→6 for only +0.00794 S_rel. The long lower detour and separated output/bias branches visibly stretch the drawing. REL0.5 is more compact but still has several cut nets and dense central connections.
- [ag-652](comparisons/ag-652_dut.svg), largest physical-length ratio: REL1.0 length+45.0%, bends15→23, S_rel0.8333→0.7917. The feedback network gains long vertical and bottom return routes. REL0.5 improves S_rel to0.8750 but retains additional detours (22 bends). Labels decrease, so the added physical connections also contribute to length; it is not solely free-space stretch.
- [ag-514](comparisons/ag-514_dut.svg), unchanged layout: all three device positions/orientations and saved layout metrics match. All generated panels retain a right-hand capacitor/wire bundle that differs from the reference organization; enabling REL is not sufficient to change this case.
- [ag-909](comparisons/ag-909_dut.svg), a favorable local example: both weights raise S_rel0.7091→0.7636 and reduce bends13→11, with unchanged S_orient0.8182. The horizontal compensation branch remains clear, but the differential-input transistor directions still differ from reference. This circuit's win is included alongside all losses.
- [ag-1127](comparisons/ag-1127_dut.svg), arm-dependent behavior: REL0.5 improves S_rel0.4000→0.5149 and reduces bends50→47/crossings7→4; REL1.0 yields S_rel0.4322 with62 bends and lower orientation0.7333. Both generated alternatives still rearrange the compact reference into spread upper/lower branches.
- [ag-1331](comparisons/ag-1331_dut.svg), strongest REL1.0 S_rel gain: 0.3254→0.4667, but bends37→46 and S_orient0.6389→0.5833. The alternative changes large-scale relative placement without reproducing the reference's compact staged organization. REL0.5 has a smaller S_rel gain to0.3873 with37 bends and one crossing. The local structural win therefore has important guard regressions.

All these notes were made after viewing actual resvg rasterizations of the common-scale SVGs. The full index includes every family, not only these selected examples. “Success” above describes a local metric gain, not adoption under the frozen family-level contract. No device positions, thresholds or configurations were adjusted after viewing.


## Tests, changed files and limitations

- Native equation audit:1,156 integer-offset/class checks; current provider integer-center compatibility checked on all20 frozen circuits.
- Artifact harness: transitive axis closure, opposed/compatible signs, same-row vertical exclusion and avoiding cross-axis overclaims passed.
- `python -B runs/rel_head_solver_ablation/checks.py`: **70 passed,2 Core40 tests deselected**, exit0; see [test_results/regressions.log](test_results/regressions.log). This is the focused solver/router/renderer/provider/provenance/coverage suite, **not** the complete training-containing suite. No training or inference tests were run.
- `experiment.py`:60 independent development solves /60 fresh routed-rendered groups. `analysis.py`, `mechanism.py`, `verify_results.py`, `visualize.py`: saved-output analysis/reload/visualization only, no extra development solves/router calls. The numerical equation and existing regression tests use small synthetic solver fixtures, separate from these60 benchmark calls.
- Only scripts and artifacts in `runs/rel_head_solver_ablation/` were added. Exact code: common.py, preflight.py, experiment.py, analysis.py, mechanism.py, checks.py, verify_results.py, visualize.py, finalize.py. Production source, GNN, defaults, provider, router, renderer and previous experiments remain unchanged. No commit/push/merge.
- This is one historical checkpoint and20 development families, not a held-out generalization result or training-seed study. Reuse of this development cohort across prior studies limits confirmatory interpretation. Confidence intervals describe family sampling under the declared procedure, not all sources of model/search uncertainty.
- Existing metrics measure label count and symbol/marker overlaps, not robust text-label overlap or human readability. Reference drawing conventions and symbol sizes can differ. No label-overlap score was invented. Gate pre/post relation invariance, where observed, is a body-center fact rather than pin-position identity.
- No audit/Core40, augmented checkpoint, training, inference, broader weight sweep, new objective/policy, movement or calibration was performed. Production remains unchanged even if a configuration were recommended for review. **This experiment is complete and stopped; no next optimization phase is proposed.**

## Every circuit

| Circuit | S_rel A / B / C | S_orient A / B / C | Bends A / B / C | Crossings A / B / C |
|---|---:|---:|---:|---:|
| [ag-247:dut](comparisons/ag-247_dut.svg) | 0.8667 / 0.8000 / 0.8000 | 1.0000 / 1.0000 / 1.0000 | 9 / 9 / 9 | 0 / 0 / 0 |
| [ag-514:dut](comparisons/ag-514_dut.svg) | 0.5000 / 0.5000 / 0.5000 | 0.6250 / 0.6250 / 0.6250 | 27 / 27 / 27 | 2 / 2 / 2 |
| [ag-2572:dut](comparisons/ag-2572_dut.svg) | 0.6111 / 0.6190 / 0.6138 | 0.6786 / 0.6786 / 0.6071 | 28 / 39 / 26 | 5 / 6 / 4 |
| [ag-1127:dut](comparisons/ag-1127_dut.svg) | 0.4000 / 0.4322 / 0.5149 | 0.8667 / 0.7333 / 0.8667 | 50 / 62 / 47 | 7 / 6 / 4 |
| [ag-1688:dut](comparisons/ag-1688_dut.svg) | 0.8854 / 0.8775 / 0.8696 | 0.4783 / 0.4783 / 0.4783 | 28 / 28 / 26 | 2 / 2 / 2 |
| [ag-909:dut](comparisons/ag-909_dut.svg) | 0.7091 / 0.7636 / 0.7636 | 0.8182 / 0.8182 / 0.8182 | 13 / 11 / 11 | 0 / 0 / 0 |
| [ag-1198:dut](comparisons/ag-1198_dut.svg) | 0.7863 / 0.3942 / 0.7276 | 0.5814 / 0.5116 / 0.5814 | 80 / 132 / 69 | 5 / 46 / 11 |
| [ag-652:dut](comparisons/ag-652_dut.svg) | 0.8333 / 0.7917 / 0.8750 | 0.9375 / 0.9375 / 0.9375 | 15 / 23 / 22 | 0 / 0 / 0 |
| [ag-2455:dut](comparisons/ag-2455_dut.svg) | 0.4850 / 0.4408 / 0.4186 | 0.6047 / 0.5349 / 0.6279 | 63 / 110 / 107 | 11 / 31 / 29 |
| [ag-166:dut](comparisons/ag-166_dut.svg) | 0.9000 / 0.7000 / 0.9000 | 1.0000 / 1.0000 / 1.0000 | 4 / 4 / 4 | 0 / 0 / 0 |
| [ag-1188:dut](comparisons/ag-1188_dut.svg) | 0.5128 / 0.6026 / 0.7692 | 0.2308 / 0.2308 / 0.2308 | 20 / 17 / 21 | 1 / 0 / 0 |
| [ag-2453:dut](comparisons/ag-2453_dut.svg) | 0.5000 / 0.4064 / 0.4782 | 0.7750 / 0.6750 / 0.6750 | 74 / 72 / 98 | 19 / 20 / 35 |
| [ag-215:dut](comparisons/ag-215_dut.svg) | 0.7619 / 0.8095 / 0.8571 | 0.7143 / 0.7143 / 0.7143 | 7 / 7 / 6 | 0 / 0 / 0 |
| [ag-407:dut](comparisons/ag-407_dut.svg) | 0.8889 / 0.8444 / 0.8444 | 0.9000 / 0.9000 / 0.9000 | 16 / 16 / 16 | 0 / 0 / 0 |
| [ag-1331:dut](comparisons/ag-1331_dut.svg) | 0.3254 / 0.4667 / 0.3873 | 0.6389 / 0.5833 / 0.6389 | 37 / 46 / 37 | 0 / 0 / 1 |
| [ag-1094:dut](comparisons/ag-1094_dut.svg) | 0.5331 / 0.4367 / 0.3717 | 0.7143 / 0.7143 / 0.7143 | 96 / 120 / 117 | 11 / 23 / 38 |
| [ag-102:dut](comparisons/ag-102_dut.svg) | 1.0000 / 0.7000 / 0.7000 | 1.0000 / 1.0000 / 1.0000 | 4 / 5 / 5 | 0 / 0 / 0 |
| [ag-547:dut](comparisons/ag-547_dut.svg) | 0.4444 / 0.3778 / 0.4000 | 0.9000 / 0.9000 / 0.9000 | 18 / 15 / 13 | 2 / 4 / 4 |
| [ag-2303:dut](comparisons/ag-2303_dut.svg) | 0.8681 / 0.8877 / 0.8770 | 0.9118 / 0.9118 / 0.7941 | 32 / 39 / 34 | 2 / 1 / 1 |
| [ag-487:dut](comparisons/ag-487_dut.svg) | 0.5000 / 0.5000 / 0.5000 | 0.7500 / 0.7500 / 0.7500 | 8 / 8 / 8 | 0 / 0 / 0 |
