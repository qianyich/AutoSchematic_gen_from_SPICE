# Gate-side provenance, schema version 1

The JSON-serializable field `SolveReport.gate_side_trace` is `null` by default. Opt in per solve:

```python
from dataclasses import asdict
import json
from schemgen.solver import solve

positions, report = solve(cell, prediction, options, trace_gate_side=True)
payload = asdict(report)
json.dumps(payload, allow_nan=False)
```

The flag is keyword-only. `SolverOptions`, the shared config, `solve_placement` and all previous positional arguments are unchanged. Existing six-positional-field `SolveReport` construction and `SolveReport(**old_dict)` still work. The added nullable report key is additive metadata; elapsed seconds and report JSON are not promised byte-identical to an untraced report.

For frozen-position replay, the existing private `_gate_sides` accepts an optional keyword `trace={}`. This caller-owned output dictionary is cleared and filled once per call. The `symbols` argument remains accepted and unused by the original policy. Replay traces in this directory are explicitly marked as replays, not falsely attached to the original historical CP solve.

## Root dictionary

| Field | Type / meaning |
| --- | --- |
| schema_version | Integer `1` |
| mode | Exact caller policy string; no new validation or policy mapping is introduced |
| case_id | Prediction ID or null; no reference labels are accessed |
| status | `in_progress` while executing, `complete` after normal return |
| device_order | Stable Cell device-name list; all index arrays refer to this order |
| before_classes / after_classes | Full class arrays; after is null until completion |
| events | Actual candidate-processing prefix, in order |
| sorting_performed | False for mode `none`; otherwise the original one stable probability sort |
| input_pair_count | Count of input pairs; normal prediction schema has matching probability cardinality |
| stop_reason | `policy_none`, `probability_boundary`, or `candidate_list_exhausted` after completion |
| unvisited_candidates | Count of the existing sorted zip not visited; null until completion |
| hpwl_units | Documents input-coordinate units, visible-pin control-net HPWL, not routed length |

`none` preserves the original early return: no candidate sort, checks, class lookups or costs occur. For other modes the first probability ≤0.5 candidate is recorded as the boundary event; the remaining tail is counted but **never evaluated or expanded into invented events**.

## Candidate event

| Field | Type / meaning |
| --- | --- |
| processing_order | Zero-based position in the original stable descending-positive-probability sort |
| pair_indices / pair_devices | Input-ordered two indices and exact instance names; no name/index reordering |
| device_kinds | The two actual Cell kinds |
| symmetry_probability | Exact input positive probability, with no display rounding |
| control_terminals | Per-device name, known control pin name, and assigned net; null where the kind has no control terminal |
| checks | The short-circuit predicates below; each is Boolean if executed, null otherwise |
| shared_control_net | Boolean only after eligibility passes; null if not evaluated |
| origins | Two coordinate arrays for a fully eligible pair; otherwise null |
| left_index / right_index | Actual left/right according to the existing policy; null for a skipped pair |
| done_before / done_after | Index arrays in chronological selection order, not a newly sorted policy set; names resolve through device_order |
| classes_before / classes_after | Full evolving class snapshots before/after this candidate |
| trials | Only configurations actually attempted by the original policy |
| selected | True if a feasible trial was selected and the original done-set updated |
| selected_but_unchanged | True if selected but no class changed; this pair still consumes the done-set slots |
| chosen_trial | Zero-based attempted-trial index, or null |
| tie_breaking_reason | Reason below, or null if not selected |
| skip_reason | Explicit failure/boundary reason, or null if selected |
| changes | Only actually changed `{device_index, device, before, after}` entries |

Checks preserve the original left-to-right short circuit:

1. `probability_above_half`;
2. `supported_control_kind`;
3. `same_device_kind`;
4. `device_i_unused`;
5. `device_j_unused`;
6. `same_origin_row`;
7. `different_origin_column`.

An unevaluated check is **not** a failed check. For example, a pair rejected for an already-used first device has null second-device/row/column checks, but the complete prior done membership is still in `done_before`. No additional class or cost evaluation is performed to explain a skip.

Skip reasons are `symmetry_probability_not_above_half`, `unsupported_control_kind`, `different_device_kinds`, `device_i_already_done`, `device_j_already_done`, `different_origin_rows`, `same_origin_column`, and `no_feasible_trial`.

## Attempted trial

| Field | Type / meaning |
| --- | --- |
| trial_index | Original attempt order, never post-cost-sort order |
| inwards | Existing requested inward/outward configuration |
| rule_preferred | Whether this is the shared-control rule preference (the original first configuration) |
| device_attempts | Actual ordered `_class_with_control` requests and returns only |
| feasible | Boolean after the original feasibility loop; may be null in a partial exception trace |
| rejection_reason | `no_class_for_requested_direction_and_side` if a lookup returned None |
| classes_after_attempts | Class snapshot after attempted lookups; explicitly partial when infeasible |
| control_nets | Cost-comparison net identities when evaluated; otherwise null |
| hpwl_evaluated | True only when the original cost comparison called `_control_wire` |
| control_wire_hpwl | Exact helper return; null when not evaluated, **never fabricated zero** |
| cost_unavailable_reason | `trial_not_feasible`, `policy_does_not_compare_single_feasible_trial`, or null after evaluation |

Each `device_attempts` item contains device index/name, requested axis direction/control side, found class or null, feasibility and rejection reason. If the first lookup fails, no second lookup is invented. Individual internal rotation/reflection probes of `_class_with_control` are not rerun or separately guessed.

The original policy compares costs only when more than one feasible configuration remains. Rule mode or one-feasible-trial wire mode has **no cost evaluation**, even though a cost could theoretically be computed. A real evaluated zero remains distinguishable from null by `hpwl_evaluated`.

Selection reasons are:

- `rule_only_feasible_trial`;
- `single_feasible_trial_no_cost_comparison`;
- `minimum_control_wire_hpwl`;
- `equal_hpwl_stable_rule_preference`.

The traced cost key records the return of the same native helper calls used by the same one stable `choices.sort`. It does not add scoring, alternative trials, sorts, orientation adjustment, reference lookup or decisions. The root chronology and trial IDs preserve both the original rule-first attempt order and the actual chosen trial.

## Examples and compatibility limits

Full examples are in [example_decisions.json](example_decisions.json) and eight [replay traces](traces/). An abbreviated synthetic selected-but-unchanged rule event is:

```json
{
  "selected": true,
  "selected_but_unchanged": true,
  "chosen_trial": 0,
  "tie_breaking_reason": "rule_only_feasible_trial",
  "changes": [],
  "trials": [{"hpwl_evaluated": false, "control_wire_hpwl": null}]
}
```

Tracing allocates snapshots and increases diagnostic volume/time; it does not promise identical elapsed seconds. An exception still propagates normally and can leave a caller-owned private trace with `status=in_progress`. No new input validity rules are introduced; production prediction files retain their existing valid-index/cardinality contract. Trace collection performs no I/O. Callers choose whether and where to serialize a report.
