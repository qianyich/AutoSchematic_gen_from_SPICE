# Phase 2: h3/v3 prediction error and training-target audit

## Decision

**Run one controlled Phase 3 experiment: training-time pair-order reversal augmentation**, with the existing model, loss weights, heads and inference schema unchanged. This is a falsifiable, low-cost training-data coverage experiment, not a proven cure or a deployable prediction adapter. No training or calibration fitting was performed in Phase 2.

This recommendation is narrower than claiming class imbalance, missing features or capacity is the main cause. h3 errors are mostly left↔right, pair-order consistency is measurably broken, and increasing connected-pair or minority-class weights has no uniform support in the selective routing results. Reversal is an out-of-canonical-order probe and the intervention has not been trained: benefit remains a hypothesis. Most high-confidence errors are reversal-consistent, so this experiment is not expected to explain or remove all damaging constraints.

## Preflight, data and family separation

Branch `boyu-gnn-optimization`, HEAD `8245ff5d41ca2abe4174fedf9dff25c75ba48666`. Existing uncommitted bottleneck scripts/tests/results were preserved. Production model, solver/router/renderer, original predictions and checkpoint fingerprints are unchanged: True. Training records were missing locally and downloaded from README's GvineQQ/schemgen-gnn-data source. SHA-256 `c969978360af1175539c1a6358259f3b158705c6b68a82b259bc725f0fefc467` matches the pre-existing dataset index. No references were fabricated.

Training: 2499 records / 395420 unordered pairs per head. The old split separates exact graph hashes, not approximate families. Exact train/validation hash overlap is zero. The preceding role-aware topology/source/hash family rule was extended jointly across train and validation metadata before outcomes were evaluated. From the previous 183 development records, **98 records / 95 families pass separation**, 85 are train-linked. Of the fixed historical ten, only **five** pass: ag-247, ag-514, ag-2572, ag-1127, ag-1688. ag-2187, ag-2223, ag-1626, ag-1667 and ag-1372 are train-linked under this rule; ag-1667 also shares a source project directly with a training cell. Family linkage is conservative/transitive and does not prove exact duplicate circuits or causal leakage.

All ten requested selective experiments are retained descriptively; only their five isolated cases support the clean routing summary. Classification development evidence uses all 98 isolated records. Audit graph metadata was used only for separation; no audit labels, probabilities, references or Core40 outcomes were evaluated. The original checkpoint was historically selected on the original validation set, so this is development, not an untouched test set. The previous ten-case oracle figures remain numerically valid historical diagnostics but are not ten independent out-of-training-family estimates.

Frozen checkpoint: supervised_balanced_s1, seed 1, hidden 128, four bipartite layers, dropout .1, 985116 parameters; balanced supervised training, AdamW lr .001, weight decay .0001, cosine schedule, 60 epochs, graph batch size 32, best epoch by mean five-head validation macro-F1. Checkpoint bytes match the previous study. Frozen CPU inference used one Torch thread; no weights were updated. Cached original validation predictions were reused; training predictions were generated once into the new isolated cache.

## Dataset and target distributions

| Population | Head | First class | Same | Last class |
|---|---|---:|---:|---:|
| train | h3 | 170450 (43.11%) | 17140 (4.33%) | 207830 (52.56%) |
| train | v3 | 166604 (42.13%) | 58430 (14.78%) | 170386 (43.09%) |
| verified_development | h3 | 10804 (46.68%) | 860 (3.72%) | 11481 (49.60%) |
| verified_development | v3 | 9791 (42.30%) | 2747 (11.87%) | 10607 (45.83%) |

dataset_statistics.csv contains class counts/proportions per circuit, joint family, connectivity, signal versus rail-only, shared-net count, device-type pair, ordered signal pin-role combination, signal-graph distance and size. Graph distance is measured in device hops on a nonbulk signal-net projection (all-net distance is retained separately), so a power rail does not make every device functionally adjacent. Construction matches the existing pair_features bulk exclusion.

Graphs are shuffled uniformly, all unordered pairs are used, and pair losses are pooled across graphs in a batch. The largest 10% of training circuits contribute **41.34%** of pairs; top ten topology families contribute **17.47%**. This establishes unequal pair mass, not a measured gradient or proof that family/size reweighting would help. Existing h3 weights are [0.592989,1.869991,0.537020], v3 [0.815787,1.377531,0.806682]. Same is already upweighted. Signal pairs are 22.87% of raw training pairs but 26.76% of h3 and 24.42% of v3 dataset-level weighted mass. Batch-dependent weighted means mean these mass shares are descriptive rather than exact epoch gradient shares.

## Frozen prediction quality and uncertainty

| Population | Head | Accuracy | Balanced accuracy | Macro-F1 | NLL | Brier | ECE |
|---|---|---:|---:|---:|---:|---:|---:|
| train | h3 | 0.79700 | 0.79195 | 0.75761 | 0.46663 | 0.28115 | 0.01094 |
| train | v3 | 0.87043 | 0.86676 | 0.85274 | 0.31153 | 0.18129 | 0.00927 |
| verified_development | h3 | 0.74781 | 0.72086 | 0.70239 | 0.56883 | 0.34573 | 0.03664 |
| verified_development | v3 | 0.79486 | 0.77376 | 0.76247 | 0.54904 | 0.29225 | 0.03863 |
| legacy10_clean | h3 | 0.65464 | 0.74557 | 0.66566 | 0.80535 | 0.50068 | 0.18369 |
| legacy10_clean | v3 | 0.86204 | 0.83026 | 0.82620 | 0.41105 | 0.21619 | 0.04008 |
| legacy10 | h3 | 0.67978 | 0.74439 | 0.67352 | 0.73172 | 0.45730 | 0.12744 |
| legacy10 | v3 | 0.86441 | 0.85130 | 0.84442 | 0.36175 | 0.20295 | 0.02759 |

Each development head has 23145 pairs from 98 circuits/95 families. Training metrics are resubstitution. Clean development family-bootstrap 95% accuracy intervals: h3 [0.7016,0.7779], v3 [0.7613,0.8274]. Conditional Wilson intervals ignore within-family correlation; family-cluster bootstrap intervals are primary for accuracy, balanced accuracy, macro-F1, NLL, Brier and ECE. Every subgroup includes N, circuit/family counts and these intervals where at least two families exist; otherwise unavailable, not zero. Per-class precision/recall have Wilson intervals; F1 is a point estimate. All confusion matrices and reliability diagrams are saved as SVG using Matplotlib.

NLL clips probabilities at 1e-12 only for logarithms. Multiclass Brier sums three squared errors (not divided by three). ECE uses ten fixed equal-width maximum-confidence bins. Confidence distributions for correct/incorrect predictions are in calibration_metrics.json and every subgroup row. No temperature, thresholds or calibration coefficients were fitted. Macro-F1 calls the existing repository implementation; classes without true support are excluded as in that implementation.

### Most common confusions

Clean h3 confusion (rows truth; columns left/same/right): [[8071,222,2511],[113,568,179],[2566,246,8669]]. **5077/5837 = 86.98% of h3 errors are opposite left/right**, not same-class misses. Clean v3 confusion (above/same/below): [[7948,518,1325],[393,1944,410],[1398,704,8505]]. Opposite above/below accounts for 2723/4748 = 57.35% of v3 errors. Same F1 is weakest: h3 precision .5483 / recall .6605 / F1 .5992; v3 .6140 / .7077 / .6575. Minority classes are a weakness, but not the majority of h3 error volume, and simply upweighting same can increase false-positive equalities.

### Connectivity and topology

Clean h3 accuracy: signal .7276 (N4493), unconnected .7553 (N15458), rail-only .7401 (N3194). Clean v3: signal .8382, unconnected .8024, rail-only .6972. h3 connectivity differences have overlapping family intervals; signal pairs are not uniformly the hardest group, and v3 signal pairs perform best. Uniformly boosting connected-pair loss is therefore not the strongest supported next change. The subgroup CSV also reports role patterns, graph distance, shared nets, kinds, circuit size, symmetry, reference distance, confidence and encoder equivalence; small groups carry wide/unavailable cluster intervals and are not ranked as firm discoveries.

Other measured strata: signal-distance 5+ h3 accuracy .7215 (N2424; family CI [.6285,.8128]) versus distance 3 .7657 (N5697; [.7225,.8099]), so a monotone h3 hop-distance failure is not established. v3 distance 1 is .8382 versus distance 5+ .7533. Large circuits (40+) have v3 accuracy .6873 (N3447; CI [.5958,.8163]) versus .9372 in 2–9-device circuits (N541; [.8958,.9728]); h3 size is nonmonotonic. Shared-two-net v3 pairs score .8587 (N821), shared-one .7697 (N6853). Reference-symmetry-positive pairs are easier (.8166 h3/.8878 v3; N1025). Reference distances 2–5H are harder for h3 (.6945, N3899) than 0–2H (.7697,N773), while v3 degrades at 5H+ (.7804,N18473). All are descriptive, correlated subgroup comparisons, not capacity tests.

Among kind pairs with >=100 observations and >=5 families, h3 npn/npn accuracy is .5096 (N157,10 families; CI [.4467,.7500]) and npn/resistor .5161 (N341,10 families; [.4147,.6539]); training rates are .7786 (N1694) and .8002 (N2297). v3 capacitor/capacitor is .5000 (N138,35 families; [.4135,.6387]) and capacitor/resistor .6421 (N447,37 families; [.5799,.7547]), versus training .8141 (N1700) and .8701 (N3817). These are underrepresented transfer weaknesses worth tracking, not proof that oversampling existing examples fixes missing family diversity. Role-pattern results and their sample sizes are in the subgroup CSV; multiple comparisons were not significance-tested.

The encoder is already pin-role aware and multi-hop; the pair decoder receives four symmetric topology features plus ordered embedding difference. Direct ordered role-pair composition and shortest-path distance are not explicit features, but their absence does not prove information is absent from embeddings. No feature or capacity ablation was run, so neither is established as the dominant cause.

## Label tolerance, ambiguity and potential noise

Labels use native reference box centres and median positive device height H; same means |offset|<=0.25H, outer classes use strict inequalities. Boundaries/coordinate conventions are unchanged. Cached labels regenerate exactly for all evaluated training/development/historical records. No target was rewritten. Near-boundary bands 0.025H,0.05H,0.1H were predefined, not selected from routing outcomes.

At ±0.05H from a boundary: train h3 1890/395420 (0.48%), v3 6454 (1.63%); isolated dev h3 129/23145 (0.56%), v3 401 (1.73%). Counts are essentially unchanged across the three bands because the references lie on discrete geometric grids. Potential boundary noise is too sparse to explain the aggregate 25.22%/20.51% error rates alone.

Same is nontransitive: counted triples where A same B, B same C, A not same C are train 427 h3 / 2160 v3, isolated dev 40 / 160. These are valid consequences of a tolerance relation, but can conflict with the solver's exact-equality interpretation. They are not automatically erroneous annotations. Encoder-equivalent non-same pairs occur in train 1787 h3 /151 v3, clean dev 142 /53: a conservative four-layer role-aware WL equality test implies equal embeddings under exact arithmetic, so swapping such a pair cannot reveal a unique human left/right choice. This exposes genuine representation/target ambiguity but is too small to explain all errors; more capacity alone cannot distinguish identical inputs.

## Pair-order consistency probe

The frozen model was evaluated on the 98 isolated records with pair endpoints reversed, remapping left↔right/above↔below and preserving same. Graph/device features and symmetric pair_x are unchanged; no outputs were averaged or applied to the pipeline. h3 class disagreement is **17.90%**, mean probability TV .1407; v3 **9.23%**, TV .0817. Inconsistency conditional on wrong versus correct predictions is h3 26.90% vs14.87%, v3 21.12% vs6.16%. Reverse-remapped accuracies are lower (.6972/.7789 versus .7478/.7949), so this is not a ready inference improvement.

Among high-confidence errors only 17.93% h3 and 0.67% v3 are reversal-inconsistent. Most damaging confident errors therefore have other causes; this probe does not establish pair-order inconsistency as the primary cause. It supports a cheap controlled training augmentation experiment, not a capacity increase or a deployable reversal adapter. Input reversal is outside the canonical i<j training order, and its observed association with errors is not causal proof.

## High-confidence errors and solver realization

The isolated development set has 463 h3 and 745 v3 incorrect predictions at confidence >=.9; conditional accuracy in this bin is .9383 and .9371. Overall ECE is only .0366/.0386, while the selected clean legacy five have h3 ECE .1837: calibrating from that small selected cohort would be misleading. Initial hard eligibility is measured for all records; actual retained/demoted status is available only for the fixed ten, using the prior exact observational IDs, not rounded descriptions.

Historical ten: 182 incorrect initial hard entries; **180 retained, two h3 same errors demoted**, none feasibility-removed. Wrong retained constraints: h3 132 (127 opposite left/right, five false same), v3 48 (23 predicted below but truth same; remaining order/equality errors). Isolated five contain 172 incorrect retained entries. Logical consistency filtering cannot detect most semantically wrong but mutually consistent orders. Training and other development rows are explicitly marked not_solved when retained status is unavailable.

Every retained h3/v3 constraint in the baseline and selective experiments realizes its actual CP model equation: observed violations **0**. Baseline pair-micro input-to-realized reference accuracy is historical h3 .6798→.6330, v3 .8644→.8459; on the isolated five h3 .6546→.6393, v3 .8620→.8611. Soft predictions can be violated by the existing objectives; this is distinct from a retained-hard realization bug. selective_oracle_results.csv includes realized label accuracy, agreement with original predictions, retained counts, remaining incorrect retained constraints, and realization checks. Post-solve mirrors are still handled by the unchanged existing pipeline.

## Selective oracle interventions

Only known incorrect head/pair entries are corrected. Categories: direct nonbulk signal sharing; head-specific reference same; incorrect max confidence >=.9; incorrect max <.9; near-boundary <=.05H. Maxima and probability multisets are preserved. Category overlaps are reported and effects are not additive. One correction means one head/pair entry, not one circuit or device. Zero-correction cases reuse the exact previous baseline and count as ties; per-correction efficiencies are unavailable with zero corrections.

### Family-isolated five (primary exploratory routing evidence)

| Category | Active/5 | Corrections | ΔS_rel | S_rel W/T/L | Δbends | Bends W/T/L | Δcrossings | Δlabels | Δlength/H |
|---|---:|---:|---:|---|---:|---|---:|---:|---:|
| signal_connected | 4/5 | 107 | +0.04945 | 4/1/0 | +3.00 | 1/2/2 | +0.80 | +0.00 | +6.15 |
| reference_same | 4/5 | 52 | +0.02709 | 2/2/1 | -1.80 | 3/2/0 | -0.60 | -0.40 | -2.35 |
| incorrect_high | 4/5 | 172 | +0.19387 | 4/1/0 | -1.60 | 3/1/1 | +0.00 | -0.80 | +3.75 |
| incorrect_lower | 5/5 | 364 | +0.05279 | 3/2/0 | -1.80 | 3/1/1 | +0.40 | +0.00 | -3.70 |
| near_boundary | 2/5 | 12 | -0.00106 | 0/4/1 | -0.40 | 1/4/0 | -0.20 | -0.20 | -1.45 |

Reference-same has the most consistent routed benefit on the isolated five: bends 3/2/0, and no crossing/label/length/area loss. It still has one S_rel loss, so is not an all-metric Pareto guarantee. High-confidence correction yields the largest structural gain but not uniformly better routing. On the clean five pooled ΔS_rel per correction is about .00564 for high-confidence versus .000725 for lower-confidence (about 7.8× descriptively). This is not a causal effect estimate: categories differ in counts/locations and overlap, and solver/gate/router responses are nonlinear.

Failure cases retained: ag-2572 high corrects 68 entries but bends rise 28→46; lower-confidence correction of 107 entries yields 23 bends. ag-1127 high corrects 99 and bends fall 50→34, whereas lower-confidence correction of 213 gives 51. ag-2187 (train-linked) high corrections were previously demoted; correcting two entries gives 56 versus 52 bends. Direct signal correction worsens mean clean bends by three despite improving S_rel. Near-boundary corrections cover few entries/circuits and cannot establish a general target-cleaning gain. Full ten-case and isolated-five mean/median/W/T/L/efficiency results are in selective_summary.json, not pooled together as independent evidence.

## Answers and Phase 3 proposal

1. Most confusion: h3 opposite left/right; v3 opposite above/below, with lower precision/recall on same. The problem is not simply minority-class frequency.
2. Concentration: h3 signal pairs are only modestly worse; v3 rail-only pairs are markedly worse. Size/family pair-mass imbalance and several role/topology strata are measured, but there is no universal connected-pair deficit. Small subgroup intervals limit conclusions.
3. High-confidence damage: wrong entries almost all survive consistency filtering and have higher descriptive structural gain per oracle correction. Their routing effects are inconsistent; calibration or demoting all hard predictions is not established as a safe fix.
4. Targets: measurable tolerance nontransitivity, sparse near-boundary cases, and sparse topologically indistinguishable order targets exist. None alone explains the aggregate errors; no relabeling is justified by this audit.
5. Most consistent routed selective category: reference-same on the isolated five, with a remaining structural regression. No category uniformly improves every schematic metric.
6. Primary opportunity to test: training pair-order coverage/consistency. Stronger class weights, connected-pair weighting, more capacity, feature additions and calibration are plausible alternatives but not better isolated by these measurements. The proposed augmentation is an experiment, not a finding that the root cause has been proved.
7. Best next controlled experiment: optional training-time pair-order reversal augmentation only, specified below.

### Exactly one primary change

In each training batch independently reverse each pair with probability 0.5, using a separate seeded RNG. Swap endpoints in batch.pairs; map h3/v3 labels [0,1,2]→[2,1,0], rel [left,right,above,below]→[right,left,below,above], leave sym and per-device orient unchanged; -1 stays masked. pair_x is symmetric and unchanged. Do not reorder devices, terminals or graph pins. No new heads/features/loss coefficients, no calibration, no class-weight changes, no additional pair count. Inference still emits canonical i<j pairs. This is batch-only augmentation, not rewritten source labels or a prediction adapter.

### Baseline and required future files

Paired control and augmented runs use the current supervised_balanced configuration: hidden128/layers4/dropout.1, AdamW .001/weight decay .0001, cosine60 epochs, graph batch32, inverse-sqrt class weights computed from unchanged original training labels, five-head cross-entropy and clipping5. Keep solver/router/provider settings identical. Future files: src/schemgen/gnn/train.py (optional batch transform, default off), scripts/train_gnn.py (explicit flag), and a new focused augmentation test file. Model architecture, dataset schema, production solver/router/renderer stay unchanged. No such changes are implemented now.

### Training/development protocol

Retrain both baseline and augmentation from the same per-seed initialization for seeds 0/1/2, using original 2499 training records and the frozen 98 family-isolated development records. Both arms select checkpoints with the same existing five-head macro-F1 rule on those 98; do not compare a newly selected augmented checkpoint only against the old 283-selected historical checkpoint. Keep graph-shuffle/dropout RNG streams aligned; use a separate RNG for augmentation. Record class counts/weights, flips, versions and input hashes. No hyperparameter search, early augmentation-probability tuning or audit/Core40 evaluation.

Freeze a topology/size-stratified routing cohort from the 98 before training, one circuit per family selected by family hash, including the five clean legacy cases (e.g. 20 families, chosen without outcome-based filtering). Generate baseline/augmented schematics under identical options; report all cases and compare confidence, hard-constraint precision, S_rel/S_orient/symmetry, bends/crossings/labels, wirelength/area and correctness. Keep the existing audit/Core40 sealed until a separately approved frozen test.

### Proposed acceptance/rejection criteria (not fitted here)

GO only if mean h3/v3 macro-F1 improves >=.01 absolute across seeds and at least two of three seeds improve; paired family-bootstrap difference supports a positive gain, otherwise inconclusive. Other heads and each same-class F1 must not regress >.01; >=.9 hard-prediction precision must not fall >1 percentage point. Track same precision/recall separately rather than rewarding false-positive equalities. Routing must retain 100% validity/exact extraction and zero overlaps; mean S_rel must improve >=.01, bends/crossings/labels must not worsen on average, and mean/median normalized wirelength and area must not increase >5%. Require wins across families, not one example. Reject classifier-only gains with material routed regressions, or no reproducible canonical-order benefit. Thresholds are proposed before Phase 3, not claims of current success.

Risks: reversed pairs are outside the original canonical training support; canonical netlist order may encode useful stylistic priors; original class weights plus augmentation alter effective left/right target frequency; indistinguishable nodes receive opposing targets and may become appropriately uncertain; most high-confidence errors are already reversal-consistent; five routed clean families are small; local geometry, disabled rel and post-solve gate behavior can limit classifier gains. More model capacity and input semantics remain unresolved alternatives. A negative result should stop this direction rather than trigger multiple simultaneous changes.

## Reproduction, tests and preserved work

```powershell
python -B scripts/audit_h3v3_predictions.py --deps data/review_gnn_20261120/deps
python -B runs/h3v3_prediction_audit/frozen_pair_reversal_probe.py
python -B runs/h3v3_prediction_audit/analyze_audit.py
python -B -c "import sys;sys.path[:0]=['data/review_gnn_20261120/deps','data/opamp_fix_20261124/deps'];import pytest;raise SystemExit(pytest.main(['-q','tests']))"
```

The primary script refuses an existing output unless --resume matches fingerprints. Downloaded train.jsonl and new frozen-inference cache are isolated; original checkpoint, cached validation predictions and all previous bottleneck artifacts were preserved. Focused tests: **15 passed in 2.64s**; full existing/new suite: **70 passed in 21.91s**. Initial diagnostic syntax/test-fixture issues were fixed before the complete run. No claim of a passing test substitutes for an actual run.

Primary new source candidates: scripts/audit_h3v3_predictions.py and tests/test_h3v3_prediction_audit.py. The runs directory contains all requested CSV/JSON outputs, target ambiguity/family guard/probe data, confusion/reliability SVGs, selective diagnostics and all ten comparison SVGs in selected_failure_cases. Subgroup intervals, undefined metrics and failed/zero-correction cases are retained. No model training, fitting, heads, production adapter/optimizer, solver/router/renderer edits, commits, pushes or merges.

## Source references

- src/schemgen/gnn/model.py:28/50/71/77: pin-role-aware bipartite mean aggregation, graph context and ordered pair decoder.
- src/schemgen/gnn/data.py:20/77/98/121: feature dimensions, pair features, tensorization and batching.
- src/schemgen/gnn/train.py:28/36/51/105: graph shuffle, inverse-sqrt weights, pooled head loss and model selection.
- src/schemgen/gnn_data.py:77/112: native box-centre labels and tolerance; scripts/build_gnn_dataset.py:117: graph-hash split, not near-family split.
- scripts/diagnose_layout_bottlenecks.py:91/168/455: reused oracle handling, exact observational constraint records and unchanged pipeline metrics.

## Circuit comparisons

- [ag-247:dut — family isolated](selected_failure_cases/ag-247_dut_comparison.svg)
- [ag-2187:opamp — train-linked historical diagnostic](selected_failure_cases/ag-2187_opamp_comparison.svg)
- [ag-514:dut — family isolated](selected_failure_cases/ag-514_dut_comparison.svg)
- [ag-2223:opamp — train-linked historical diagnostic](selected_failure_cases/ag-2223_opamp_comparison.svg)
- [ag-1626:A1 — train-linked historical diagnostic](selected_failure_cases/ag-1626_A1_comparison.svg)
- [ag-1667:opamp — train-linked historical diagnostic](selected_failure_cases/ag-1667_opamp_comparison.svg)
- [ag-2572:dut — family isolated](selected_failure_cases/ag-2572_dut_comparison.svg)
- [ag-1127:dut — family isolated](selected_failure_cases/ag-1127_dut_comparison.svg)
- [ag-1688:dut — family isolated](selected_failure_cases/ag-1688_dut_comparison.svg)
- [ag-1372:comparator — train-linked historical diagnostic](selected_failure_cases/ag-1372_comparator_comparison.svg)
