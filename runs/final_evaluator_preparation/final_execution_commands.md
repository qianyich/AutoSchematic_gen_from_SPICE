# Commands — preparation now, final execution only after separate approval

Installed dependencies: the unchanged constraints/validated-cpu-py311.txt and docs/INSTALLATION.md contract. Windows/Python3.11 CPU is the tested platform. No new dependencies are required by the evaluator.

Synthetic demonstration (fresh output directory):

```powershell
python -B scripts/final_evaluate.py --synthetic-demo --config configs/layout.json --out <NEW_SYNTHETIC_OUTPUT>
python -B -m pytest -q -p no:cacheprovider -k "not core40 and not test_fit_default_disabled_and_paired_dropout_shuffle_streams" tests
```

The following are **future templates, NOT run in preparation**. First obtain team approval for the clean integrated main revision, external checkpoint/cache provisioning/linkage, protocol v2 and manifests. No git action is automated. The preparation tree is dirty and intentionally fails the execution guard.

For EACH dataset create a release JSON outside the clean checkout (or a reviewed tracked file), with these keys:

```json
{
  "approved_clean_head": "<actual reviewed clean main commit>",
  "approved_by": "<actual reviewer; do not auto-fill>",
  "cache_provenance_approved": true,
  "source_sha256": {"<every source_files(ROOT) path>": "<actual SHA256>"},
  "dataset_manifest_sha256": "<SHA256 of this dataset manifest>",
  "config_sha256": "ae3a6d98cdf36e1c9ed1ca9cee5e1fc99690ce09c8b0e7710ce3497e14f3d415",
  "checkpoint_sha256": "47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133",
  "evaluation_protocol": "runs/final_evaluator_preparation/evaluation_protocol.md",
  "evaluation_protocol_sha256": "<actual approved protocol SHA256>"
}
```

source_files in scripts/final_evaluate.py defines the exact source set: src/scripts/configs/constraints/tests files plus pyproject.toml. Use the function and digest to generate hashes; retain a copy of the approved release contract with results. Do not copy an obsolete dirty-tree hash list into a clean-release approval. Verify source list completeness with teammates. Match byte-identical frozen input files, predictions, graph/device order/canonical pair schema. No real forward pass is part of this evaluator. An unapproved cache must be resolved before running, not bypassed by setting approval optimistically.

```powershell
# Future authorized execution order, separate new output directories, one attempt/method.
python -B scripts/final_evaluate.py --execute-final --manifest runs/final_evaluator_preparation/dataset_manifests/audit100.json --release <APPROVED_AUDIT100_RELEASE.json> --checkpoint data/review_gnn_20261120/best.pt --config configs/layout.json --out <NEW_FINAL_ROOT>/audit100_descriptive
python -B scripts/final_evaluate.py --execute-final --manifest runs/final_evaluator_preparation/dataset_manifests/core40.json --release <APPROVED_CORE40_RELEASE.json> --checkpoint data/review_gnn_20261120/best.pt --config configs/layout.json --out <NEW_FINAL_ROOT>/core40_exposed
```

audit42 is a subset of audit100. **Run audit100 once.** Its aggregate.csv and win_tie_loss_uncertainty.csv already contain scope=stratum/group=isolated: these are the primary42 results. scope=all is descriptive100 only; group=train_linked is the58-case appendix. per_circuit.csv has the stratum field; retain only stratum=isolated for the primary per-case display. family_stratified.csv families can be joined using that same frozen membership. All100 figures include the42 primary cases. Never solve those42 a second time. A standalone audit42 execution is an alternative only if the team decides before outcomes to omit the100-case appendix; it is not part of the two-command final plan above.

No benchmark, canonical inference, training, legacy evaluator or final command above was executed during preparation.
