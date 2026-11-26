# Phase 4B — gate-side decision provenance

**Completed: optional tracing only; no orientation or placement policy change.** The Phase 4A conclusions and augmentation NO-GO remain accepted. Tracing defaults off and the historical checkpoint is unchanged.


## Interface and ownership boundary

`SolveReport.gate_side_trace` is an additive JSON-serializable dictionary or None. `solve(cell, prediction, options, *, trace_gate_side=False)` enables it per call. The private gate function accepts `trace=None` for frozen-position replay. Existing positional calls, the old report constructor, SolverOptions/config defaults and solve_placement remain compatible.

Asad’s T6 CP model/objective/search and both _class_with_control/_control_wire helpers are unchanged. Only the report, solve’s post-search optional tracing call and gate-side observation are touched. The native short-circuit checks, rule-first trial order, greedy done-set, cost-call order and stable cost tie-breaking are preserved. No extra trial, class lookup, cost evaluation, scoring sort, reference-label access or orientation adjustment is performed by tracing. [Changed files](changed_files.md) and [one-time source boundary proof](boundary_verification.json) identify the exact integration scope.


## Schema and recorded evidence

See [SCHEMA.md](SCHEMA.md) for every field and availability rule, [example_decisions.json](example_decisions.json) for real records, and [traces](traces/) for all eight replay traces. Each considered candidate records stable identities, exact positive probability and processing order, kinds/control terminals, short-circuit checks, shared-control status, chronological done snapshots, evolving before/after classes, attempted inward/outward configurations, actual class-search requests/returns, feasibility/rejection reasons, costs only where natively evaluated, chosen trial, tie reason and actual changes. Selected-but-unchanged pairs are retained.

Unexecuted predicates/costs are null. Rule or a single feasible trial does not trigger a cost evaluation. Rejected trials retain only their actually attempted class lookups. The first p≤0.5 boundary candidate is logged; the unvisited tail is not evaluated. A real evaluated HPWL of zero is different from an unavailable cost; both appear in the examples.


## Predeclared behavior-preservation verification

Before editing, preflight.json fixed ag-514, ag-215, ag-1331 and ag-2303, seed 1, both baseline/augmented predictions (8 replays). They are the four Phase 4A requested regression/improvement examples, not selected from new trace outcomes. Original solver source and prior/source/checkpoint fingerprints were captured first.

At the same frozen positions, each case was run once through the original archived gate function, once through new tracing off, and once through new tracing on. No development inference, CP-SAT solve, router or renderer was invoked. Read-only profiling checked the exact sequence of class-search and control-HPWL helper arguments/returns, not just the number of calls. There was no favorable rerun selection.

| Case | Seed | Arm | Considered | Selected | Selected unchanged | Changed devices | HPWL calls | Preservation |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ag-514:dut | 1 | baseline | 1 | 0 | 0 | 0 | 0 | PASS |
| ag-514:dut | 1 | augmented | 1 | 0 | 0 | 0 | 0 | PASS |
| ag-215:dut | 1 | baseline | 8 | 3 | 0 | 3 | 6 | PASS |
| ag-215:dut | 1 | augmented | 8 | 3 | 0 | 3 | 6 | PASS |
| ag-1331:dut | 1 | baseline | 30 | 9 | 6 | 3 | 18 | PASS |
| ag-1331:dut | 1 | augmented | 23 | 9 | 5 | 5 | 18 | PASS |
| ag-2303:dut | 1 | baseline | 28 | 9 | 4 | 8 | 18 | PASS |
| ag-2303:dut | 1 | augmented | 30 | 9 | 3 | 11 | 18 | PASS |

Totals: **129 considered candidates, 42 selected pairs, 18 selected-but-unchanged pairs, 33 changed device classes and 84 native HPWL evaluations.** Original/new-off/new-on helper sequences and outputs were equal in every case.

Verified equality includes device positions, rotations/mirrors, every terminal name/net/pin coordinate, complete Schematic geometry, exact extraction, connectivity consistency, validity, labels and all native layout metrics. New symbols were matched to cached symbols before reusing frozen wires/markers/labels. Complete drawings equal the original cached drawings, so cached S_rel/S_orient/symmetry agreement is preserved by identity; reference labels were not loaded or recomputed. The replay records explicitly distinguish their trace from the historical original SolveReport. [Full behavior results](behavior_preservation.json).

Full CP-SAT repetitions on development cases were intentionally not performed; therefore this report makes no new claim about eight-worker CP nondeterminism. Public API compatibility and whole-solve tracing equivalence were tested on a small synthetic workers=1 fixture; outputs/status/counts/objective matched. Elapsed time and trace metadata are excluded from identical-output claims.


## Tests actually run

| Suite | Passed | Failed | Exit |
| --- | --- | --- | --- |
| Focused provenance | 22 | 0 | 0 |
| Complete existing suite + provenance tests | 112 | 0 | 0 |

Coverage includes stable candidate ordering/ties, threshold boundary, control/kind/row/column rejection and short-circuit nulls, done-set behavior, normal/reversed columns, shared/nonshared control nets, inward/outward records, natural infeasible classes, early lookup rejection, single feasible trial without cost calls, unequal/equal HPWL, selected-but-unchanged events, JSON serialization, old constructors/positional APIs, default-off metadata isolation and unchanged public solve outputs. Tests use a self-contained test-only original loop oracle, so committing tests does not require committing experimental runs.

The initial test fixture omitted the strict SPICE primitive’s required l/w/nf/m parameters (20 fixture failures before gate execution, 1 source-boundary check passed). Only the new fixtures were corrected; parser/production behavior was not relaxed. Final focused/full logs and results are retained, and the preparation issue is recorded in development_issues.json. Existing full-suite miniature synthetic training/generation fixtures still run as required by the complete-suite request; no new model training experiment or cached-model inference was performed. [Test records](test_results.json).


## Preservation and limitations

All **604** prior Phase 3/4A artifact hashes and all pre-existing source/test files except the one authorized solver edit remain unchanged. The original checkpoint matches its preflight digest. Pre-existing user training-file changes are preserved. No shared config, rel policy, training flag, model weights, provider, router or renderer changes; no audit/Core40 evaluation; no commit/push/merge.

The interface records the already executed policy, not every theoretical trial. Trace volume/time grows with considered pairs and class snapshots. For invalid inputs or an exception, existing exceptions still propagate and a caller-owned trace may be incomplete. Eight fixed development replays plus synthetic branch tests support the preservation claim; they are not a proof over every possible malformed input or a new quality benchmark.


## Future controlled ablation — described, not performed

A future authorized T6 study can join stable pair/device IDs to frozen cached orientation probabilities and offline reference scores, explain selected/unchanged/skipped pairs and actual wire-cost ties, and predeclare exactly one policy change with the same model, placement coordinates and router settings. Logs now provide the greedy history and actually evaluated trial costs that Phase 4A lacked. They do not themselves establish that changing a decision improves quality or justify fitting a threshold here.

If a future policy changes orientation/pin positions, symbols must be regenerated and the unchanged router rerun before comparing connectivity/layout quality; reusing old wires would be invalid. The frozen-wire shortcut in this task is justified only because orientation/pin/complete-geometry identity was proved. No development policy ablation, new scoring, orientation safeguard, threshold search or further experiment was executed or started in Phase 4B.


## Reproduction

Use the existing local dependency directories. `python -B runs/gate_side_provenance/validate_replays.py` replays only the frozen predeclared cases; `python -B runs/gate_side_provenance/run_tests.py focused` and `... full` run tests; `python -B runs/gate_side_provenance/finalize.py` regenerates documentation/fingerprint verification. Do not regenerate preflight.json. The optional production API is shown in SCHEMA.md.
