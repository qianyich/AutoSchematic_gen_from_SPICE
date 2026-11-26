# Phase 4A — correct structural constraint coverage audit

**Decision:** accept Phase 3 NO-GO; keep augmentation disabled and preserve the historical checkpoint. The scalar loss of correct hard constraints is not a sufficient explanation of the layout regressions. Most lost hard predicates retain correct soft support; normalized coverage/layout associations are uncertain; exact axis predicates do not determine the dominant-axis S_rel metric.

**Exactly one next implementation direction:** coordinate with Asad on a structured **gate-side decision-provenance interface**, with no placement/orientation policy change yet. The recorded orientation-stage contrast is substantial, but actual chosen pairs and candidate costs are missing. This audit does not recommend another training run, restoring hard status by threshold, a prediction adapter, movement, or a new solver objective.


## Scope, preservation and evidence contract

The offline audit reused six cached prediction files, 120 native constraint traces, 120 existing drawings, frozen reference labels and the same 20 independent development families × three paired seeds. No checkpoint was loaded for model execution; the audit invoked no training, inference, solving, routing or rendering. Separate legacy regression tests use their existing small synthetic fixtures (including miniature training/generation tests), not the six checkpoints or 120 development cases, and no new training experiment was run. 576 Phase 3 artifact fingerprints and 48 pre-existing source/test files were checked before/after. Original checkpoint hash remains in manifest.json. The production defaults/source and all existing outputs are unchanged; the two already-dirty Phase 3 training files remain untouched by Phase 4A.

This is a descriptive development audit, not untouched test evidence. Audit/Core40 were not evaluated. No threshold, calibration, weights or gate_side policy was changed. Phase 3’s seed-2 interruption/replacement caveat is inherited; no attempts were selected or rerun here.


## Identity and constraint contract

The complete universe is 55,233 pair-head slots (18,411 each for h3/v3/sym), matched by circuit, seed, exact device names and canonical pair order; predicted class is a separate field. Every saved Cell device kind and terminal-name/net list was matched to its cached drawing. Initial hard eligibility/confidence, native hard UID, difference edges, pitches, initial soft counts and retained/demoted/removed partitions reconcile for all 120 arms. All recorded retained predicates hold in saved model coordinates. Final box centres match saved model centres in every arm: True.

- h3/v3: argmax class; hard at p≥.9, soft at .5≤p<.9 only when rounded log-odds weight is positive. Same means exact model-centre equality; order uses the saved device-dependent pitch. Reference labels instead use the existing 0.25×median-height tolerance. These are different semantics.

- sym: only same-kind MOS/BJT candidates; positive probability (not argmax confidence) determines eligibility. Only a positive sym reference label is an assertable relation; a correct negative prediction is not a positive structural constraint.

- Consistency-demoted hard predicates remain weighted soft. Feasibility-removed hard predicates are omitted and are not converted to soft. Zero-weight threshold cases are inactive. Initial axis-group existence is not itself a hard relation.

- Sym hard enforces row equality plus x_i+x_j=S_ij with its own variable; it does not force opposite pin sides. The axis penalty and later gate-side procedure are distinct. A row proof is never presented as a proof of full mirrored geometry.


## Complete transitions and count reconciliation

The primary seven-state matrix is mutually exclusive: correct retained hard, incorrect retained hard, soft, consistency-demoted, feasibility-removed, inactive, unknown reference. Unknown reference overrides the primary label while its physical disposition remains in separate columns and the five-state physical matrix. Complete zero-inclusive matrices are in [transition_tables.json](transition_tables.json) and [constraint_transition_counts.csv](constraint_transition_counts.csv); all detailed pair rows are in [constraint_transitions.csv](constraint_transitions.csv).

Support, prediction-correctness and activation partitions each reconcile independently. They are different projections, so their columns must not be added together. Class-switch replacement of an old incorrect hard predicate is explicitly counted even when its pair remains hard under a different class.

Active means final retained hard or nonzero-weight soft, including consistency-demoted soft. Newly activated means final inactive→active at the pair/head slot; initial hard/soft eligibility is a separate field. An active pair changing class can replace a predicate without changing activation status.

| Head | Slots | Correct hard both | Lost→correct soft | Lost without correct soft | New correct hard | Old incorrect hard lost / total | Wrong→correct predictions | Correct→wrong predictions | New active | Unknown ref |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| h3 | 18411 | 3954 | 1267 | 78 | 550 | 466/727 | 1040 | 1125 | 973 | 0 |
| v3 | 18411 | 6975 | 1242 | 88 | 559 | 443/943 | 848 | 722 | 599 | 0 |
| sym | 18411 | 182 | 62 | 0 | 14 | 15/38 | 124 | 102 | 89 | 13428 |

Correct hard counts reconcile exactly: baseline 13,848 = 11,111 retained by both + 2,737 lost; augmented 12,234 = 11,111 retained by both + 1,123 new. Per drawing: **230.80→203.90**, net −26.90. Of the 2,737 lost correct hard predicates, **2,571 (93.93%) remain correct soft**, while 166 have no correct direct soft replacement. The word 'lost' therefore means loss of hard status, not automatically loss of all support.

Incorrect hard predicates also reconcile by class identity: baseline 1,708 = 784 unchanged wrong predicates + 924 old wrong predicates losing hard support; augmented 1,161 = 784 unchanged + 377 new wrong hard predicates. Replacement by another incorrect class is an old-predicate loss plus a new-predicate entry, not a claim that the pair became correct. No feasibility removals occurred; six consistency-demotion events over all arms remain soft.


## Explicit denominators and structural coverage

h3/v3 reference denominator = every known canonical reference pair. Sym reference denominator = known positive mirror labels only; eligible-pair denominator includes all known same-kind controlled-device pairs, including negative sym labels. Retained precision = correct retained / known retained; unknown retained is tracked separately. Rates below are means of defined per-drawing rates across the fixed paired cohort (three seeds per family); pooled retained precision is a ratio of total counts. Sym-only rates omit families with no positive reference pairs, not replace them by zero.

| Head | Reference queries (all seeds) | Eligible known pair slots | Pooled hard precision B→A | Hard coverage B→A | Hard+soft coverage B→A | Correct hard/device B→A | Correct hard/eligible pair B→A |
| --- | --- | --- | --- | --- | --- | --- | --- |
| h3 | 18411 | 18411 | 0.8794→0.9168 | 0.3192→0.2647 | 0.6627→0.6529 | 3.0244→2.5747 | 0.3192→0.2647 |
| v3 | 18411 | 18411 | 0.8980→0.9127 | 0.6270→0.5608 | 0.8314→0.8084 | 5.0557→4.5588 | 0.6270→0.5608 |
| sym | 708 | 4983 | 0.8652→0.8634 | 0.5887→0.5063 | 0.8205→0.8218 | 0.1917→0.1567 | 0.1891→0.1705 |

Case-mean retained precision differs from pooled precision: h3 0.8995→0.8841. Thus improved all-head high-confidence precision on the 98-record classifier population must not be equated with uniformly improved retained precision on this 20-family routed cohort. [structural_coverage.csv](structural_coverage.csv) retains every numerator, denominator and case rate.

| Head | Subset | Baseline: reference N; hard / hard+soft coverage | Augmented: reference N; hard / hard+soft coverage |
| --- | --- | --- | --- |
| h3 | same_column | 591; 0.3452 / 0.6058 | 591; 0.3198 / 0.5888 |
| v3 | same_row | 2220; 0.3014 / 0.5410 | 2220; 0.2973 / 0.5396 |
| h3 | direct_signal | 3618; 0.2844 / 0.6324 | 3618; 0.2247 / 0.6078 |
| v3 | direct_signal | 3618; 0.5815 / 0.7548 | 3618; 0.5442 / 0.7435 |
| sym | local_symmetry | 525; 0.4571 / 0.7276 | 525; 0.3695 / 0.7295 |

Direct signal = shared nonbulk, nonsupply, nonground net. Distances count device hops through that projection. Local symmetry = positive reference symmetry with signal distance 1 or 2, fixed as an audit definition rather than selected for outcomes. Unknown block pin roles are not inferred. Positive sym labels can share only rail/bulk nets; these do not automatically qualify as local signal symmetry.


Soft support is a declared weighted predicate. Saved Boolean literal assignments are absent, so neither declaration nor geometric satisfaction is claimed to prove that a soft literal was active or which objective term determined placement:

| Head | Arm | Correct declared soft | Native predicate satisfied | Reference label realized |
| --- | --- | --- | --- | --- |
| h3 | baseline | 6926 | 5595 | 5716 |
| h3 | augmented | 7564 | 6152 | 6297 |
| v3 | baseline | 4930 | 4289 | 4322 |
| v3 | augmented | 5563 | 4960 | 4998 |
| sym | baseline | 193 | 188 | 125 |
| sym | augmented | 233 | 224 | 162 |


## Lost predicates: realized geometry and conservative implication

| Realization category | Count |
| --- | --- |
| still_correct_without_axis_implication_proof | 1800 |
| violated_after_placement | 286 |
| still_correct_implied_by_other_retained_axis_constraints | 604 |
| still_correct_row_component_implied_only | 47 |

Only 286/2737 (10.45%) lost correct hard predicates have a wrong final reference label; the others remain correct. The symmetry row-only proof category is intentionally separate from a proof of mirror orientation. Missing difference-subsystem proof is not proof that no other constraint/objective preserved a relation.

Exact max-plus closure uses only native saved centre_v≥centre_u+w records. Reference queries use each arm’s exact native pitch/equality; separate closure over reference-correct retained predicates is also exported. Leave-one-constraint-group-out removes both equality arcs together and preserves duplicate groups. Bounds, NoOverlap2D, soft penalties, global axis cost and post-gate pin changes are excluded. These are conservative axis-subsystem proofs, not full CP-SAT redundancy certificates. Simultaneous losses of multiple individually redundant constraints need not be harmless.

| Head | Mean correct retained B / redundant axis component | Mean correct retained A / redundant axis component |
| --- | --- | --- |
| h3 | 88.32 / 70.72 | 75.07 / 59.55 |
| v3 | 138.42 / 125.70 | 125.57 / 111.33 |
| sym | 4.07 / 4.07 | 3.27 / 3.27 |

All sym row components are redundant against other retained row predicates in these data; this does NOT mean the full symmetry/axis objective can be removed without effect. Detailed realized labels, exact-predicate satisfaction, other-hard proofs and redundancy flags are in [realized_relation_changes.csv](realized_relation_changes.csv).


## Concentration and family-aware associations

| Head | Class | Baseline correct hard | Lost | Loss fraction | Still correct soft |
| --- | --- | --- | --- | --- | --- |
| h3 | left | 2475 | 549 | 0.2218 | 545 |
| h3 | right | 2620 | 762 | 0.2908 | 690 |
| h3 | same | 204 | 34 | 0.1667 | 32 |
| v3 | above | 3627 | 591 | 0.1629 | 541 |
| v3 | below | 4009 | 661 | 0.1649 | 625 |
| v3 | same | 669 | 78 | 0.1166 | 76 |
| sym | yes | 244 | 62 | 0.2541 | 62 |

| Head | Signal distance | Baseline correct hard | Lost | Loss fraction |
| --- | --- | --- | --- | --- |
| h3 | 1 | 1029 | 318 | 0.3090 |
| h3 | 2 | 1984 | 525 | 0.2646 |
| h3 | 3plus | 2286 | 502 | 0.2196 |
| v3 | 1 | 2104 | 233 | 0.1107 |
| v3 | 2 | 3229 | 480 | 0.1487 |
| v3 | 3plus | 2972 | 617 | 0.2076 |
| sym | 1 | 233 | 53 | 0.2275 |
| sym | 2 | 7 | 7 | 1.0000 |
| sym | 3plus | 4 | 2 | 0.5000 |

Example rate contrast: h3 direct-signal losses are 318/1,029 (30.9%), versus 502/2,286 (22.0%) at distance≥3; v3 direct losses are 233/2,104 (11.1%), versus 617/2,972 (20.8%) at distance≥3. Locality is not uniformly harder across heads. Sym distance-2 has only seven baseline hard predicates, so its 100% loss is not a robust representation finding. All device-kind pairs and families, with exposure denominators, are in [loss_concentration.csv](loss_concentration.csv). These subgroup comparisons are descriptive and not used to select weights or thresholds.

For 20 independent families, average three paired seeds within family first. Correct hard coverage Δ versus S_rel Δ has Pearson **0.0492**, Spearman 0.1384, paired family-bootstrap 95% Pearson CI **[-0.3117, 0.5065]**. This does not establish an association, let alone causation. Raw count changes have a negative correlation, but counts scale strongly with circuit size; this is not evidence that removing correct constraints helps. Normalized rates and raw counts must not be interchanged.

| Paired change versus ΔS_rel | Families | Pearson | Spearman | 95% Pearson family CI |
| --- | --- | --- | --- | --- |
| delta_hard_coverage | 20 | 0.0492 | 0.1384 | [-0.3117, 0.5065] |
| delta_hard_soft_coverage | 20 | 0.2629 | -0.0677 | [-0.4259, 0.7066] |
| delta_correct_hard | 20 | -0.5132 | -0.6418 | [-0.7131, -0.3260] |
| delta_h3_hard_coverage | 20 | -0.4475 | -0.2857 | [-0.7648, 0.1178] |
| delta_v3_hard_coverage | 20 | 0.4973 | 0.2677 | [-0.2692, 0.8544] |
| delta_sym_hard_coverage | 16 | 0.3541 | 0.1719 | [-0.3904, 0.7605] |

All eight layout metrics, seed-specific means, per-family paired values, 2,000 family-resampled intervals and exploratory correlations are saved in [association_analysis.json](association_analysis.json), [seed_paired_analysis.csv](seed_paired_analysis.csv), and [family_paired_analysis.csv](family_paired_analysis.csv). Resampling seed is 20261125, same family draws for each paired statistic; this does not estimate broad training-seed uncertainty. Many exploratory correlations and only 20 families limit inference.


## Why axis coverage cannot by itself explain S_rel

There are 2,290 correct→incorrect four-class relation changes and 1,689 incorrect→correct changes. Of the losses, **939 (41.00%) still have both h3/v3 labels correct in the augmented drawing**. Also 1,895 losses have no lost correct explicit h3/v3 hard on that same pair. The latter does not exclude indirect effects from constraints on other pairs.

S_rel chooses the larger absolute dx/dy, with horizontal tie-breaking; h3/v3 express separate order/tolerance categories and do not constrain the relative magnitudes. For example (dx,dy)=(160,80) and (80,160) have identical right/below axis classes but opposite dominant-axis labels. The existing use_rel=False policy was unchanged. This proves a representation/metric distinction; it does not prove that enabling the rel head or changing solver weights would improve layouts. No such counterfactual was run.


## Gate-side orientation audit

Pre-gate realized orientation is recovered only where supported by saved evidence: unchanged classes share the final orientation; changed devices have native exact before/after class records. A before class is accepted only when reachable by the existing pin geometry’s eight rigid rotation/reflection transforms. Unsupported cases are marked missing with bounds rather than guessed. All changed before classes are reachable here, so missing pre-gate orientations=0. Actual final pin classes reproduce saved S_orient in all 120 drawings. This is geometric decoding, not model inference or re-execution of gate policy.

| Arm | Raw strict agreement (20-family cohort) | Realized pre-gate | Actual final | Net gate contribution | Mean changed devices |
| --- | --- | --- | --- | --- | --- |
| baseline | 0.7565 | 0.7577 | 0.7730 | 0.0153 | 4.35 |
| augmented | 0.7427 | 0.7439 | 0.7312 | -0.0128 | 4.23 |

Exact arithmetic decomposition: final ΔS_orient **-0.0418** = pre-gate Δ **-0.0138** + difference in gate contributions **-0.0280**. About 67.0% of this observed gap is in the post-gate stage contrast. It is not a randomized causal attribution to training, changed placement or a particular selected symmetry pair. The global 98-record orientation macro-F1 and this device-agreement metric on 20 families are different populations/aggregations.

| Family-mean stage contrast | Mean | 95% family-bootstrap CI |
| --- | --- | --- |
| delta_pre_orient | -0.0138 | [-0.0291, 0.0017] |
| delta_gate_effect | -0.0280 | [-0.0576, -0.0003] |
| delta_s_orient | -0.0418 | [-0.0756, -0.0131] |

Candidate geometry-prefilter counts average 12.80→12.10 per drawing. The union of same-kind positive-sym candidates has 633 passing the saved geometry filter in both arms, 135 only baseline and 93 only augmented, with 22 passing neither. These are candidate eligibility changes, NOT actual selected pairs. Selection is greedy, considers a done-set and candidate class feasibility, and can choose between control-wire costs.

**Unavailable intermediate evidence:** actual selected pairs (including selections causing no class change), done-set evolution, candidate trial orientations and per-choice control-wire HPWL were not saved. Native changed-device records prove which orientations changed but cannot identify all pair decisions or isolate whether geometry versus sym probabilities caused the worse choices. We do not recreate these values or change gate_side. No adjacent-pin failure is demonstrated by these 120 valid drawings (wire hits/overlaps were zero); no new adjacent-pin claim is made.


## Named regressions and both improving families

| Family | Δ correct hard | Δ hard coverage | Δ S_rel | Δ S_orient | Δ bends | Δ crossings | Δ labels |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ag-1331:dut | -36.3333 | -0.0285 | 0.0317 | 0.0185 | -4.3333 | 0.0000 | 1.0000 |
| ag-2303:dut | -93.3333 | -0.0805 | 0.0042 | -0.0490 | -6.6667 | 0.3333 | -0.3333 |
| ag-215:dut | -3.3333 | -0.0709 | -0.2381 | -0.0952 | 2.6667 | 0.6667 | 0.0000 |
| ag-514:dut | -5.0000 | -0.0893 | -0.3333 | 0.0417 | 1.0000 | 1.3333 | 1.0000 |

See [selected_case_analysis.md](selected_case_analysis.md) for every seed, named device-pair transitions, dominant-axis offsets, recorded gate changes and links to existing SVGs. ag-514 seed 0 increases correct hard count 12→23 while S_rel falls .3929. ag-215 seeds 1/2 have no pre-gate orientation loss but lose 2/7 after gate processing. Both improving families lose correct hard support as well. These cases rule out a monotonic count explanation; they do not rule out indirect structural effects.


## One next implementation direction

**Chosen category: coordinate verified gate-side behavior with Asad. Implement only a structured gate-side decision-provenance interface next, without changing policy behavior.** The bounded interface should record ordered candidate pair IDs/probabilities, same-row/different-column checks, skip/done-set reasons, before classes, each feasible trial class pair, control-wire HPWL of each trial, chosen pair/trial, and actual changed device classes. Keep exact terminal/device identities and associate each event with the existing solve report.

This is selected because the before/after stage contrast is verified and large, while the evidence needed to design a safe policy change is precisely missing. Acceptance for that future metadata-only implementation is identical placement/orientation/drawing outputs with tracing enabled/disabled under the same settings, plus complete decision records that explain every changed or unchanged selected pair. No reference labels may enter the runtime decision. No such instrumentation or policy change is implemented in this read-only phase.

Other directions are not selected: another GNN training run is unsupported; forcing lost predicates back to hard would ignore the 93.94% retaining soft support; generic objective tuning has no causal support here; a new local topology representation is not established by the head-dependent locality rates. Existing axis/metric mismatch is documented, but no rel-policy experiment was executed. A gate-confidence threshold or soft-objective coefficient is not chosen from these labels. The baseline remains the production recommendation until a separately controlled intervention is justified.


## Tests, reproducibility and limitations

Focused diagnostic tests cover exact transitive implication, removal of whole equality groups, duplicate row support, positive-cycle rejection, source weight/direction semantics, pin-aware signal projection, orientation transform reachability, explicitly missing intermediate evidence, complete zero-state tables, and equal axis orders with different dominant-axis relations. Actual outcomes are in tests.json. The first full-suite attempt was 89 passed / 1 failed because this new launcher omitted the repository root from sys.path; the old op-amp test could not import scripts.generate_core40. Only the new launcher was fixed; the failed attempt is preserved separately. Full-suite synthetic fixtures do not rerun the cached checkpoint/development pipeline. No new training experiment or benchmark run was performed.

| Test execution | Passed | Failed | Exit code |
| --- | --- | --- | --- |
| Focused diagnostic | 10 | 0 | 0 |
| Initial full suite (launcher import failure) | 89 | 1 | 1 |
| Full suite after launcher fix | 90 | 0 | 0 |

Reproduce from repository root with the existing local dependency directories: `python -B runs/structural_constraint_coverage_audit/audit.py`, then `python -B runs/structural_constraint_coverage_audit/report.py`. Repeating these is deterministic offline analysis only; it does not call inference, solve or route. All output is in this new directory; the only added repository test is tests/test_structural_constraint_coverage_audit.py. No commits, pushes, merges or checkpoint replacement.

Remaining limits: no controlled intervention identifies a causal layout benefit; full CP-SAT logical redundancy is not certified; soft Boolean assignments and complete gate decision costs are unavailable; no new routed-quality measurement is made beyond cached Phase 3 outputs; the development records selected the checkpoints; only 20 independent routed families are available. Validation-audit and Core40 remain sealed.
