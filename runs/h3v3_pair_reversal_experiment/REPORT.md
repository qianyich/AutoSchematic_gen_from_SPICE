# Phase 3 — controlled training pair-order reversal


**Decision: NO-GO.** Canonical mean h3/v3 macro-F1: 0.7301 → 0.7247, Δ=-0.0054; paired family-bootstrap 95% CI [-0.0108, -0.0004]. Positive paired seeds: 0/3. These are development results: the same 98 records (95 train-isolated graph families) selected checkpoints. They are not untouched test-set estimates. Audit and Core40 were not evaluated.


## Interrupted seed 2 and disclosed recovery

The user paused the experiment after both original seed-2 arms completed 30 epochs. Processes were suspended successfully, but were absent when the user requested continuation the following day. No optimizer-state checkpoint existed, so in-memory epoch-31 state could not be recovered. Both incomplete attempts are preserved byte-for-byte under `interrupted_seed2_attempt/`, including the original status snapshot. The four completed seed-0/1 checkpoints were not rerun or replaced.

After disclosing this loss, both seed-2 arms were rerun from the original initialization/seed for a complete 60 epochs under identical frozen settings. These are replacement runs after infrastructure interruption, not uninterrupted resumes and not a selection among completed trials. Actual extra physical work is at least 4,740 optimizer updates and 23,725,200 training pairs, plus an unknown partial epoch 31; it must be counted in addition to the six completed-run budgets. This is a compute/provenance deviation from the planned six uninterrupted runs. Scientific settings, accepted per-run budgets, cohort and decision criteria were not changed. See [recovery record](recovery_record.json).


## What changed

`src/schemgen/gnn/train.py`: `reverse_pair_order` independently swaps each training pair with probability 0.5 using a private CPU generator seeded by the run seed. h3/v3 inverse is `[2,1,0]`, rel inverse `[1,0,3,2]`. sym, orient, masked labels, symmetric pair features, graph topology and pair count are preserved. `fit(..., pair_order_augmentation=False)` defaults off; inference is unchanged. Added observational class-count/update/RNG telemetry.

`scripts/train_gnn.py`: opt-in `--pair-order-augmentation`; common `--skip-test` prevents the CLI from reading/evaluating Core40 in either arm. Actual device, threads and torch version are recorded. No model, solver, router, renderer, loss-weight, scheduler or inference averaging changes.

`tests/test_pair_order_augmentation.py`: focused deterministic regression tests. Experiment orchestration, evaluation, plotting and reporting scripts live only in this output directory.


## Frozen experiment and provenance

The original 2,499 training records (395,420 pairs per epoch) are copied byte-for-byte. The frozen 98 development records are the family-isolated subset from Phase 2; 85 train-linked records from the previous 183-record development group remain excluded. The untouched validation-audit group is not read for evaluation. See [protocol](protocol.json), [dataset manifest](dataset_manifest.json), [routing cohort](routing_cohort.json), and [configs](configs/).

Six runs: seeds 0/1/2, baseline and augmented, hidden=128, layers=4, dropout=0.1, original inverse-square-root balanced loss weights, AdamW lr=0.001 / weight_decay=0.0001, cosine T_max=60, batch=32, clip=5, 60 epochs. Selection is earliest strict maximum five-head development macro-F1. Each run has 4,740 optimizer updates and 23,725,200 training pairs. Original historical checkpoint is unchanged.

CPU only (torch 2.6.0+cpu, CUDA unavailable), two threads per training process and two concurrent processes. The 20 distinct-family routing cohort was frozen before training: five clean legacy cases plus deterministic, size-stratified family representatives. No experimental outcomes entered cohort selection.

Matched initialization, graph-shuffle and dropout RNG checks across every epoch: **True**. Class weights remain computed from original training labels in both arms, including when reversed training frequencies change. Exact weights/counts and all checks: [training checks](evaluation/training_checks.json).

A reporting-only source amendment during seed 0 converted `torch.__version__` (a TorchVersion subclass) to ordinary `str` for PyTorch weights-only metadata loading. No training computation or budget changed and seed 0 was not restarted. Raw `best.pt` files are preserved. All six `best_portable.pt` copies normalize that metadata; per-checkpoint provenance proves every state tensor bit-identical and records raw/portable/state hashes. See [amendment](source_amendments.json).


## Tests actually run

- Focused final suite: **10 passed in 8.62 s**.

- Full final suite: **80 passed in 36.87 s**. Earlier implementation checks were 9 focused / 79 full, before the portable-metadata regression test was added.

- Evaluation self-checks are recorded under [test_results](test_results/); final frozen-input and artifact verification is in [final_verification.json](final_verification.json).


## Training and canonical prediction results

| Seed | Arm | Selected epoch | Five-head selection score | Flips | Flip rate |
| --- | --- | --- | --- | --- | --- |
| 0 | baseline | 50 | 0.6880 | 0 | 0.000000 |
| 0 | augmented | 27 | 0.6828 | 11861619 | 0.499959 |
| 1 | baseline | 36 | 0.6930 | 0 | 0.000000 |
| 1 | augmented | 37 | 0.6929 | 11864759 | 0.500091 |
| 2 | baseline | 54 | 0.6882 | 0 | 0.000000 |
| 2 | augmented | 37 | 0.6893 | 11861240 | 0.499943 |


![Training curves](evaluation/figures/training_curves.svg)


Seed-matched primary metric = mean(h3 macro-F1, v3 macro-F1):

| Seed | Baseline | Augmented | Delta |
| --- | --- | --- | --- |
| 0 | 0.7277 | 0.7151 | -0.0126 |
| 1 | 0.7351 | 0.7319 | -0.0031 |
| 2 | 0.7276 | 0.7271 | -0.0005 |


Across seeds: 0.7301 → 0.7247, Δ=-0.0054; paired family-bootstrap 95% CI [-0.0108, -0.0004]. Positive seeds: 0/3. Primary gate: **False**.


All-head seed means (each checkpoint evaluated on canonical pairs):

| Head | Accuracy B/A | Balanced acc B/A | Macro-F1 B/A | NLL B/A | Brier B/A | ECE B/A |
| --- | --- | --- | --- | --- | --- | --- |
| orient | 0.7106 / 0.7048 | 0.5421 / 0.5559 | 0.5544 / 0.5601 | 0.6429 / 0.6196 | 0.3587 / 0.3594 | 0.0586 / 0.0520 |
| rel | 0.6505 / 0.6396 | 0.6534 / 0.6415 | 0.6434 / 0.6340 | 0.8965 / 0.8827 | 0.4713 / 0.4740 | 0.0524 / 0.0318 |
| h3 | 0.7405 / 0.7261 | 0.7083 / 0.6988 | 0.6939 / 0.6838 | 0.5817 / 0.5880 | 0.3523 / 0.3599 | 0.0398 / 0.0315 |
| v3 | 0.7971 / 0.7992 | 0.7722 / 0.7720 | 0.7664 / 0.7656 | 0.5609 / 0.5257 | 0.2957 / 0.2885 | 0.0421 / 0.0242 |
| sym | 0.8824 / 0.8892 | 0.8171 / 0.8178 | 0.7905 / 0.7982 | 0.2761 / 0.2711 | 0.1698 / 0.1673 | 0.0151 / 0.0203 |


Guard deltas are augmented minus baseline. Each seed and the seed mean must lose no more than 0.01. Conditional high-confidence precision means correct argmax predictions divided by all known argmax predictions with max probability ≥0.9; positive-sym hard eligibility is reported separately.

| Head | Guard | s0 Δ | s1 Δ | s2 Δ | Mean Δ | Pass | Replicated breach |
| --- | --- | --- | --- | --- | --- | --- | --- |
| orient | macro_f1 | 0.0083 | -0.0033 | 0.0122 | 0.0057 | True | False |
| orient | high_precision | 0.0216 | -0.0053 | 0.0106 | 0.0090 | True | False |
| rel | macro_f1 | -0.0107 | 0.0013 | -0.0187 | -0.0094 | False | False |
| rel | high_precision | 0.0373 | 0.0102 | 0.0118 | 0.0198 | True | False |
| sym | macro_f1 | 0.0015 | 0.0079 | 0.0135 | 0.0077 | True | False |
| sym | high_precision | 0.0055 | 0.0090 | 0.0022 | 0.0056 | True | False |
| h3 | same_f1 | -0.0120 | 0.0051 | 0.0050 | -0.0006 | False | False |
| h3 | high_precision | 0.0438 | 0.0098 | 0.0004 | 0.0180 | True | False |
| v3 | same_f1 | -0.0226 | -0.0073 | 0.0003 | -0.0099 | False | False |
| v3 | high_precision | 0.0099 | 0.0039 | 0.0219 | 0.0119 | True | False |


Detailed per-class precision/recall/F1, confusion matrices, high-confidence counts/errors/coverage, positive-sym precision, opposite-direction errors and calibration are in [classifier metrics](evaluation/classifier_metrics.csv) and each `sN/ARM/classifier.json`. Per-record and family sufficient statistics are retained. Undefined quantities are null, not fabricated zeros. Macro-F1 follows the repository convention of averaging classes with true support. Brier is the per-example sum over classes; ECE uses ten fixed equal-width max-confidence bins. h3/v3 opposite errors are left↔right or above↔below; rel also reports its opposite directions. Orientation has no asserted opposite-direction metric.


Solver-type-eligible positive symmetry candidates (same kind in CONTROL_PIN and positive probability ≥0.9, before conflict handling):

| Seed | Arm | Known candidates | Correct | Unknown labels | Precision |
| --- | --- | --- | --- | --- | --- |
| 0 | baseline | 419 | 380 | 0 | 0.9069 |
| 0 | augmented | 317 | 282 | 0 | 0.8896 |
| 1 | baseline | 440 | 370 | 0 | 0.8409 |
| 1 | augmented | 366 | 329 | 0 | 0.8989 |
| 2 | baseline | 496 | 412 | 0 | 0.8306 |
| 2 | augmented | 445 | 368 | 0 | 0.8270 |

Exact eligibility details are in each `sN/ARM/hard_symmetry_eligibility.json`. The `sym_positive_hard` field in classifier.json reports threshold-positive predictions across all pair types, before this type filter; it must not be equated with solver-retained constraints. Retained constraints are measured separately by the native observer.


Reversal consistency (diagnostic only, no inference averaging):

| Head | Seed | Baseline agreement | Augmented agreement | Baseline L1/pair | Augmented L1/pair |
| --- | --- | --- | --- | --- | --- |
| h3 | 0 | 0.8375 | 0.9276 | 0.2797 | 0.0925 |
| h3 | 1 | 0.8446 | 0.9408 | 0.2509 | 0.0822 |
| h3 | 2 | 0.8269 | 0.9219 | 0.2681 | 0.0967 |
| v3 | 0 | 0.9024 | 0.9577 | 0.1743 | 0.0694 |
| v3 | 1 | 0.9069 | 0.9618 | 0.1620 | 0.0683 |
| v3 | 2 | 0.9049 | 0.9552 | 0.1706 | 0.0691 |
| rel | 0 | 0.7774 | 0.9007 | 0.3394 | 0.1146 |
| rel | 1 | 0.7854 | 0.9155 | 0.3172 | 0.1087 |
| rel | 2 | 0.7758 | 0.9067 | 0.3392 | 0.1138 |
| sym | 0 | 0.9666 | 0.9819 | 0.0897 | 0.0381 |
| sym | 1 | 0.9706 | 0.9858 | 0.0763 | 0.0366 |
| sym | 2 | 0.9555 | 0.9819 | 0.0884 | 0.0394 |


The Phase 2 reversal probe was reused as prior evidence; the audit itself was not rerun. These diagnostic values use only the six new checkpoints and the same development records. [Family-aware classification uncertainty](evaluation/classifier_uncertainty.json) uses 2,000 paired resamples of 95 families, the same resample for both arms and all three seeds; confusion matrices are pooled before computing F1. This estimates family sampling uncertainty conditional on three fixed seeds, not broad training-seed uncertainty.


## End-to-end placement/routing results

Available: 120/120 requested drawings, on the same frozen 20 families × 3 seeds × 2 arms. For layout means, average the three seeds within each family first, then weight the 20 families equally. Solver and router options are exactly [protocol.json](protocol.json); no experimental training seed changes the solver seed (0). Renderer uses default RenderOptions in both arms.

The normalization denominator is the per-circuit median current-symbol height fixed before training from historical prediction geometry, and shared across every seed/arm. Length/H and area/H² are translation-invariant. Symmetry offset is reference-positive pair axis offset divided by H (lower is better), mirrored-pair fraction is reported separately. No coordinates or reference labels were used to tune training or solver parameters.

| Metric | Families | Baseline | Augmented | Δ | Family-bootstrap 95% Δ CI |
| --- | --- | --- | --- | --- | --- |
| s_rel | 20 | 0.6840 | 0.6067 | -0.0773 | [-0.1174, -0.0440] |
| s_orient | 20 | 0.7730 | 0.7312 | -0.0418 | [-0.0741, -0.0126] |
| s_rel_raw | 20 | 0.6840 | 0.6067 | -0.0773 | [-0.1174, -0.0440] |
| s_orient_raw | 20 | 0.7730 | 0.7312 | -0.0418 | [-0.0741, -0.0126] |
| symmetry_offset | 16 | 2.1772 | 2.2282 | 0.0511 | [-0.1517, 0.3089] |
| mirrored_pairs | 16 | 0.8262 | 0.8286 | 0.0025 | [-0.0340, 0.0475] |
| bends | 20 | 33.3500 | 32.2500 | -1.1000 | [-2.9504, 0.5000] |
| crossings | 20 | 5.6000 | 4.9000 | -0.7000 | [-2.2338, 0.2833] |
| labels | 20 | 7.3167 | 7.7000 | 0.3833 | [0.1167, 0.6667] |
| wirelength_norm | 20 | 106.4208 | 107.3667 | 0.9458 | [-3.5139, 5.9962] |
| area_norm | 20 | 213.0087 | 211.2447 | -1.7640 | [-18.4613, 18.8143] |
| pin_alignment | 15 | 0.5354 | 0.5033 | -0.0320 | [-0.1125, 0.0336] |
| detour_ratio | 13 | 1.1052 | 1.0943 | -0.0109 | [-0.0247, 0.0023] |
| wrong_retained_hard | 20 | 28.4667 | 19.3500 | -9.1167 | [-17.5188, -2.0154] |
| known_retained_hard | 20 | 259.2667 | 223.2500 | -36.0167 | [-55.1833, -17.9158] |
| retained_hard | 20 | 259.2667 | 223.2500 | -36.0167 | [-55.1833, -17.9158] |
| valid | 20 | 1.0000 | 1.0000 | 0.0000 | [0.0000, 0.0000] |
| exact_connectivity | 20 | 1.0000 | 1.0000 | 0.0000 | [0.0000, 0.0000] |
| overlaps | 20 | 0.0000 | 0.0000 | 0.0000 | [0.0000, 0.0000] |
| wire_device_hits | 20 | 0.0000 | 0.0000 | 0.0000 | [0.0000, 0.0000] |
| wire_overlaps | 20 | 0.0000 | 0.0000 | 0.0000 | [0.0000, 0.0000] |
| connectivity_consistent | 20 | 1.0000 | 1.0000 | 0.0000 | [0.0000, 0.0000] |
| identity_preserved | 20 | 1.0000 | 1.0000 | 0.0000 | [0.0000, 0.0000] |


Correctness counts over all requested cases:

| Arm | Available / 60 | Valid / 60 | Exact extraction / 60 | Zero overlap / 60 | Identity preserved / 60 |
| --- | --- | --- | --- | --- | --- |
| baseline | 60 | 60 | 60 | 60 | 60 |
| augmented | 60 | 60 | 60 | 60 | 60 |


The existing overlap metric includes symbol and marker boxes. Text-label glyph overlap is not implemented by this metric and was not numerically evaluated; representative visual checks cannot establish that every text label is clear. Exact extraction compares geometry-derived terminal/net connectivity against the input Cell; it is not a check of stored net names alone. `valid` is the repository official score, which can be gated to zero on invalid drawings; both gated and raw S_rel/S_orient are reported. Failures are retained, never replaced by successful reruns or silently excluded from correctness.

| Normalized metric | Mean A/B ratio | Median A/B ratio |
| --- | --- | --- |
| wirelength_norm | 1.0089 | 0.9872 |
| area_norm | 0.9917 | 0.9462 |


S_rel-positive families: 2/20; leave-largest-gain-family-out mean Δ=-0.0830.


Per-seed drawings and constraint traces are in `sN/ARM/details`, `schematics`, and `svgs`. [All layout rows](evaluation/layout_rows.json), [paired families](evaluation/layout_paired_families.csv), [retained hard constraints](evaluation/retained_hard_constraints.csv) include wrong/known denominators and native solver closure identities. Hard constraints are counted only after consistency demotion and feasibility removal, not merely because a prediction exceeds 0.9.


## Representative wins, losses and failures


- **ag-514:dut**: family seed-mean ΔS_rel=-0.3333, Δbends=1.0000, Δcrossings=1.3333, Δlabels=1.0000. [seed 0 reference–baseline–augmented](comparisons/ag-514_dut_s0.svg) / [seed 1 reference–baseline–augmented](comparisons/ag-514_dut_s1.svg) / [seed 2 reference–baseline–augmented](comparisons/ag-514_dut_s2.svg).


- **ag-215:dut**: family seed-mean ΔS_rel=-0.2381, Δbends=2.6667, Δcrossings=0.6667, Δlabels=0.0000. [seed 0 reference–baseline–augmented](comparisons/ag-215_dut_s0.svg) / [seed 1 reference–baseline–augmented](comparisons/ag-215_dut_s1.svg) / [seed 2 reference–baseline–augmented](comparisons/ag-215_dut_s2.svg).


- **ag-2303:dut**: family seed-mean ΔS_rel=0.0042, Δbends=-6.6667, Δcrossings=0.3333, Δlabels=-0.3333. [seed 0 reference–baseline–augmented](comparisons/ag-2303_dut_s0.svg) / [seed 1 reference–baseline–augmented](comparisons/ag-2303_dut_s1.svg) / [seed 2 reference–baseline–augmented](comparisons/ag-2303_dut_s2.svg).


- **ag-1331:dut**: family seed-mean ΔS_rel=0.0317, Δbends=-4.3333, Δcrossings=0.0000, Δlabels=1.0000. [seed 0 reference–baseline–augmented](comparisons/ag-1331_dut_s0.svg) / [seed 1 reference–baseline–augmented](comparisons/ag-1331_dut_s1.svg) / [seed 2 reference–baseline–augmented](comparisons/ag-1331_dut_s2.svg).


All 60 common-scale paired comparison SVGs are retained in [comparisons](comparisons/), including failures. Display panels share coordinate-to-pixel scale; no per-panel auto-fit hides size differences. The selected examples above are explicitly ranked extremes and failures for diagnosis, not representative random success samples. Aggregate decisions use the full frozen cohort.


Manually inspected reference/baseline/augmented SVG previews and coordinate-checked observations are recorded in [visual review notes](evaluation/visual_review/NOTES.md), with PNG/SVG evidence beside that file. In ag-247 seed 0, both layouts already keep RD/XM1 in the same column; augmentation moves XM1 up to XM2's row. Length and area shrink, but a correct reference ordering is lost (S_rel .9333→.8000) and bends rise 6→9. Compactness alone is therefore not a structural improvement.


## Frozen decision and limitations

| Gate | Pass |
| --- | --- |
| Training budget/randomness integrity | True |
| Canonical h3/v3 primary | False |
| All F1/high-confidence guards | False |
| All validity/exactness/overlap guards | True |
| S_rel + bends/crossings/labels | False |
| Mean/median normalized length and area | True |
| Distributed benefit | False |


**NO-GO** under the preregistered rules in [protocol.json](protocol.json); detailed machine-readable decision is [decision.json](evaluation/decision.json). Reversal consistency alone cannot establish success. Missing or failed baseline drawings prevent correctness attribution; a new augmented failure against a correct matched baseline is separately identified in decision.json. A replicated >0.01 guard breach or nonpositive primary upper CI triggers NO-GO; mixed/subthreshold/uncertain outcomes remain INCONCLUSIVE.


No threshold fitting, calibration fitting, parameter search, architecture/head changes, inference averaging, prediction adapter or post-placement movement was performed. Original checkpoint and protected source/data hashes are verified. Eight-worker CP-SAT remains the existing implementation and may have parallel search variability despite fixed seed and identical options; no extra reruns were selected for better outcomes. Development checkpoint selection limits generalization claims, and 20 routed families limit layout power.


Do not deploy or replace the historical checkpoint from this experiment automatically. Any further experiment should be separately preregistered; if baseline infrastructure failures exist, coordinate them with the solver/router owner before attributing routed-quality changes to the GNN. The validation-audit group and Core40 remain reserved. No commit, push or merge was performed.


## Interpretation and remaining work

The augmentation improves reversal consistency, but canonical h3/v3 performance declines in all three paired seeds. The routed reference agreement also declines: mean S_rel .6840→.6067 and S_orient .7730→.7312; only 2/20 families improve S_rel. Mean bends and crossings decrease slightly, with family intervals spanning zero, while labels increase. This does not support enabling the augmentation for readable reference-like figures.

High-confidence precision improves, and wrong retained hard-constraint counts fall 28.47→19.35 per drawing, but total retained hard constraints also fall 259.27→223.25. Counts and conditional precision alone cannot establish preservation of the correct structural coverage. These are descriptive associations, not proof of the cause of the S_rel regression. A wrong hard constraint here means disagreement with a known reference placement label, not electrical invalidity.

Keep the original baseline and augmentation disabled. The smallest useful follow-up is a separate read-only coverage audit: identify which correct reference relations lose retained support and compare post-solve gate-side orientation changes against final S_orient, using these frozen development artifacts. This should precede any new training variable, threshold tuning or solver change; no such additional implementation or training was performed here. Audit/Core40 remain unevaluated, text-label glyph overlap remains unmeasured, and the interrupted seed-2 trajectory cannot be reconstructed exactly.

Two reporting-only preparation/export errors were corrected without changing any raw case result: a quote in recovery-report text and NumPy integer counters in JSON export. The successful cached rerun reused the same 120 drawings; see [evaluation issues](evaluation_issues.json) and the final integrity manifest.


## Reproduction and artifacts

From the repository root, with the documented local dependency directories available:

```powershell
python -B runs/h3v3_pair_reversal_experiment/run_experiment.py train
python -B runs/h3v3_pair_reversal_experiment/evaluate_experiment.py classify
python -B runs/h3v3_pair_reversal_experiment/evaluate_experiment.py route
python -B runs/h3v3_pair_reversal_experiment/evaluate_experiment.py analyze
python -B runs/h3v3_pair_reversal_experiment/report_experiment.py
```

The frozen protocol must not be regenerated. The trainer skips recorded completed runs and refuses to overwrite incomplete run logs. Classification and routing cache completed checkpoints/cases with hash checks; raw checkpoints remain untouched. `metrics.json` retains the original training evaluator convention, including JSON NaN for unsupported classes; independent final evaluation artifacts use null for unavailable values.


Production diff is limited to the two authorized training files. Earlier uncommitted diagnostic scripts/tests and all preceding experiment outputs are preserved. Checkpoints, predictions, class frequencies, class weights, logs, uncertainty, all drawings and full constraint diagnostics remain under this directory.


The replacement seed-2 epoch values do not exactly replay the interrupted logs, despite unchanged seeds and recorded settings. There is no historical optimizer/parameter checkpoint with which to establish bitwise trajectory equality. The rounded-log comparison in training_checks.json reports this explicitly; no exact replay claim is made. Matched initialization/shuffle/dropout checks refer to the two newly completed arms, not to the lost historical state. The experiment therefore has an interruption/reproducibility limitation in addition to development-set selection bias.
