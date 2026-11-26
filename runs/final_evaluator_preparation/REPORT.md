# Unified final evaluator preparation

**Infrastructure READY on the candidate working tree; final evaluation BLOCKED pending approved clean main integration and release/cache/protocol approval. No actual final benchmark was executed.** All previous optimization NO-GO decisions remain accepted.

Branch `boyu-gnn-optimization`, HEAD `8245ff5d41ca2abe4174fedf9dff25c75ba48666` unchanged. This step added only three implementation/test files: src/schemgen/final_evaluation.py, scripts/final_evaluate.py, tests/test_final_evaluation.py. No existing source/config/dependency file was edited. Preservation checks confirm all 2135 pre-existing protected files, prior reports and experimental artifacts unchanged. No solver/router/renderer/provider algorithm or production parameter change; no Git staging/history operation.

## Prepared pipeline and outputs

Unified evaluator runs original Grid, restored T3 Layered, and historical cached GNN+CP-SAT with the same approved public grid-router settings and renderer. All construction is model-aware and absolute-coordinate safe. Historical checkpoint SHA256 `47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133` and approved config SHA256 `ae3a6d98cdf36e1c9ed1ca9cee5e1fc99690ce09c8b0e7710ce3497e14f3d415` verified. Original schema, disabled augmentation/REL/tracing, gate_side=wire and objective/thresholds remain unchanged. T3's retained port directions/hidden-terminal labels are explicitly reported; label counts are not directly interchangeable with bare router output.

Per-circuit CSV/JSON, aggregate/stratum/tier means and availability counts, family summaries, paired differences/W-T-L, shared family bootstrap intervals, runtime CSV, complete failures, positions/SolveReport, schematics/SVGs, common-scale Reference/Grid/Layered/GNN figures, normalization/output fingerprints and automated REPORT.md are implemented. Official validity/gated and raw structural scores, exact geometry extraction, identity/order/nets, h3/v3, symmetry, overlaps/hits/crossings/bends/labels/HPWL/wirelength/area are kept distinct. Missing metrics remain null. Legacy normalization columns are named separately. Text-label overlap/readability are not fabricated. Retained hard-predicate partitions unavailable from SolveReport are not invented.

The latest request requires reference-derived denominators: protocol v2 explicitly replaces the old neutral-provider H with fixed reference-box H_ref BEFORE outcomes. All methods use the same saved map. No reference data enters placement/routing. Team approval of this documented methodology update is still required before final execution.

## Verification actually run

- New focused synthetic tests: **19 passed**.
- Full allowed working-tree suite: **193 passed,3 deselected**, exit0.
- New offline wheel/new isolated venv/source-only copy without data/runs: install/pip check/imports passed; final revision **193 passed,3 deselected**, exit0. Windows/Python3.11 CPU only; unchanged OR-Tools9.15.6755/NumPy2.4.6/Torch2.6.0+cpu. Final copy/wheel revalidated after adding overlaps to failure inventory; one intermediate build-driver failure (runtime venv lacked bdist_wheel) was resolved using the existing validated Step2 build-tool venv, without dependency upgrades. All logs retained; no benchmark/favorable rerun.
- Two independent synthetic demonstrations: each3 cases/9 attempts, all official validity/exact extraction/identity checks pass, symbol overlaps0. All9 Schematic JSONs byte-identical between working tree and clean environment; this is synthetic evidence, not a general CP-SAT determinism guarantee.
- Deliberate missing-prediction example: all3 attempts retained; GNN fails visibly with gated score0/null unavailable geometry, Grid/Layered remain valid/exact. Unit tests also inject routing/extraction exceptions and verify no retries, timing and null-aware aggregation.
- Explicitly excluded: test_router.py::test_core40_oracle_drawings_are_valid; test_render.py::test_core40_references_render_with_symbols; test_pair_order_augmentation.py::test_fit_default_disabled_and_paired_dropout_shuffle_streams. Reasons/full commands in test_results.txt. Synthetic audit helper tests remain included.

## Frozen cohort/exposure contract

Metadata-only manifests: isolated audit42; original audit100 stratified42 isolated/58 train-linked; Core40 all40, with original topology-family membership/categories and byte fingerprints. No real drawings were parsed/scored for this preparation. Checkpoint selection used original283 validation records; Core40 was repeatedly evaluated/inspected historically. Neither is an untouched independent test set. Five historical reference inconsistencies remain disclosed, uncorrected.

Final execution plan is **audit100 once**, using isolated-stratum42 results as primary, linked58/All100 as descriptive appendices, plus Core40 once in a separate directory. Do not rerun the42 for the appendix. No tuning may follow final outcomes. Canonical cached inference runtime is unavailable and explicitly excluded from pipeline totals; no fresh-inference speed comparison is claimed.

## Readiness and remaining decisions

| Area | Decision |
|---|---|
| Unified adapters/metrics/reporting and synthetic failure handling | READY |
| Clean candidate installation/test imports | READY, Windows/Python3.11 CPU verified |
| Dataset membership/fingerprint/exposure manifests | READY as prepared metadata; no final scoring |
| Real audit/Core40 end-to-end execution outcomes | NOT EXECUTED; loader signatures are synthetically checked, not a claim all real cases succeed |
| Approved immutable main integration/source freeze | BLOCKED: dirty candidate has no approved clean release |
| Release/checkpoint-cache linkage/protocol approval and authorization | BLOCKED: reviewer must approve real release contract and external assets; no self-approval generated |
| Final evaluation execution | BLOCKED until above conditions and explicit user authorization |

The final CLI rejects missing approval, dirty/mismatched source, changed dataset/config/checkpoint/protocol or existing output directories before generating final drawings. Cache provenance approval must be substantive, not a flag to bypass review. Missing assets require separate provisioning/canonical inference authorization. Existing parallel CP-SAT variability, parser/reference/extraction/router limitations, cross-library scale/orientation conventions, and conditional-on-available metric intervals remain disclosed. No optimization reopened.

See evaluation_protocol.md, evaluator_contract.json, dataset_manifests/, final_execution_commands.md, changed_files.md, proposed_commit_scope.md, test_results.txt, clean_install_steps_final2.json, synthetic_checks_final.json and synthetic_verification/ (final demos: demo_final, clean_demo_final2, failure_demo_final). Bounded evaluator preparation complete; stop before final evaluation.
