# T3 layered placement compatibility port

**T3 compatibility blocker addressed on the current working tree. Overall team integration remains BLOCKED pending the other recorded integration items.** All optimization NO-GO decisions remain accepted. No optimization, model training/inference benchmark or audit/Core40 evaluation was performed.

## Preflight and ownership

Branch `boyu-gnn-optimization`, HEAD `8245ff5d41ca2abe4174fedf9dff25c75ba48666` unchanged. Inspected preserved T3 `d0f9a1784d98effbb5f8fdd0824c68913348e309` and current CLI/provider/solver/grid-router/renderer APIs before editing. Preflight hashed2074 existing files and archived the exact pre-port CLI/original T3 source. Existing user changes and previous artifacts are preserved; only the authorized existing generate_core40.py changed. No branch switch/merge/staging/commit/push/rebase.

Ownership boundary was documented before implementation: the port adds a T3 module and synthetic tests, with a CLI integration branch. T6 solver, T4 grid-router/renderer, provider, prediction schema, GNN weights/training defaults and shared routing configuration were not changed. It invokes the existing public router API; no teammate algorithm/internal fix was required.

## Answers to the integration questions

1. **T3 available: yes.** src/schemgen/layered_layout.py is restored and CLI --mode layered is supported. Pin-aware circuit projection, supply/ground handling, PMOS/NMOS preference, deterministic fallbacks, six original sweeps, ordering and pitch100 are preserved. Exact AST checks show every original placement function unchanged after excluding the single required model keyword in the geometry-height call; the original constants also match. Ten synthetic circuit fixtures match the frozen original placement oracle exactly, including empty/single, stacked CMOS, cycles/disconnected/rail fallbacks, large blocks/couplings and verified op-amp.
2. **Shared downstream pipeline: yes, with explicit --router grid.** Grid, layered and GNN+solver call unchanged schemgen.router.schematic_from_devices with identical RouterOptions. Runtime spying verifies three calls with the same full configuration while the legacy simple router is replaced with a failing sentinel. The existing renderer consumes all three outputs unchanged. CLI still writes JSON as before; rendering remains the existing separate API/tool. Grid/GNN retain their original simple-router option/default for compatibility; layered explicitly rejects that path rather than silently falling back.
3. **Op-amp semantics preserved: yes.** Both symbol-height lookup and placed-symbol construction pass device.model. Only the provider's already-verified block/opamp/ordered1,2,3 signature is specialized: output1 on neutral right edge, inputs2/3 on left, then the requested rigid transform. Eight rotation/mirror tests verify exact pin coordinates and rendered output apex; generic masters/subckt signatures keep generic geometry. Terminal order/nets and original Cell are unchanged. Input polarity remains unspecified. No renderer change or new unknown-role inference.
4. **Existing grid/GNN behavior preserved in regression scope: yes.** Twenty synthetic pre-port/current CLI comparisons cover one op-amp and a connected CMOS/resistor network across grid, GNN simple/solver, oracle, simple/grid routers and legacy gate-rule flags. Complete serialized Schematic and rendered SVG match exactly. Existing production defaults remain unchanged. Synthetic solver tests use workers1/time_limit.1 only for fast deterministic fixtures; production worker/time/options remain the frozen values. These tests do not claim equality over every possible netlist or parallel CP-SAT repeat.
5. **Clean-checkout source scope: five files.** The new module, modified CLI, new test and two frozen test fixtures listed in [proposed_commit_scope.md](proposed_commit_scope.md). No new tests depend on this runs/ directory or downloaded benchmark data. Existing dependency packaging issues remain separate.
6. **Remaining blockers:** reviewed integration into main and a clean frozen revision; existing OR-Tools environment/dependency declaration; existing diagnostic coverage test's runs/helper packaging; final evaluator bookkeeping and previously documented audit/Core40 exposure qualifications. Earlier preparation reports are immutable historical snapshots; their T3-absence/source hashes describe the pre-port state and are superseded for this blocker by this report, not overwritten.

## Absolute placements and retained annotations

layered_placement(cell) returns index→(x,y,rotation,mirror) in absolute schematic units. The adapter retains these values verbatim (including negative origins), validates exactly the device-index set, constructs current symbols with model identity and calls the grid router. It never multiplies positions by PITCH or passes them to simple_layout.generate as cell indices. The solver's and T3's generate_from_positions functions have distinct CLI aliases, avoiding import/local-name shadowing.

Original T3 post-routing annotations remain local to its adapter: conservative name-based port directions, and a label on a visible portion of an otherwise unnamed net with hidden terminals so extraction can associate the hidden part correctly. They do not move devices or change route search. They may add labels relative to a bare router result, as the original T3 safeguard did. No analogous change was applied to existing grid/GNN drawings. The adapter uses RouterOptions.from_config() if options are omitted; CLI passes the shared/overridden object explicitly. Arbitrary externally supplied overlapping coordinates are not repaired by the adapter; the existing overlap metric detects them, and generated synthetic placements are nonoverlapping.

## CLI contract

```text
# TEMPLATE only — no benchmark executed in this task
python scripts/generate_core40.py --mode layered --router grid --config configs/layout.json --bench <input-tree> --out <new-output>
```

Layered mode needs no prediction or reference-record file. Omitting --router grid, explicitly selecting --router simple, or combining layered with --placer solver/--gate-rule fails before reading cases or writing output. Existing --router-set and shared --config handling are reused; no routing parameters or defaults were tuned. Grid/GNN defaults are intentionally unchanged; the recommended GNN pipeline still uses explicit --placer solver --router grid.

## Tests actually run

- `python -B runs/t3_compatibility_port/run_tests.py focused`: **62 passed**, exit0. The earlier first focused run had59 passing checks before the three subprocess tests were added; final focused log is retained.
- `python -B runs/t3_compatibility_port/run_tests.py full`: **171 passed,3 deselected**, exit0. [test_results.txt](test_results.txt) and JSON collection records retain exact tests/reasons.
- Deselected: tests/test_router.py::test_core40_oracle_drawings_are_valid; tests/test_render.py::test_core40_references_render_with_symbols; tests/test_pair_order_augmentation.py::test_fit_default_disabled_and_paired_dropout_shuffle_streams (real optimizer updates). Audit-named helper tests use synthetic data and were included; the supervised CLI test stubs fitting/evaluation, so does not train.
- Three actual CLI subprocesses use only temporary synthetic Spectre trees for grid/layered/GNN+solver; no downloaded benchmark is opened. Geometry-derived exact extraction/validity and current renderer pass. Different Python hash seeds produce equal T3 placements. Overlap-detection test deliberately overlaps synthetic devices and checks a positive metric; normal synthetic generated layouts have zero overlaps.
- `git diff --check`: passed. Independent AST/source/config/checkpoint preservation checks passed, recorded in [compatibility_checks.json](compatibility_checks.json).

## Frozen behavior and limits

Historical supervised_balanced_s1 SHA256 `47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133` unchanged; augmentation false, use_rel=false, gate_side=wire, default provenance false, original solver thresholds/objective weights and RouterOptions unchanged. All existing dirty solver/training changes and previous experimental artifacts retain preflight bytes. No dependency changes.

This is compatibility evidence on synthetic fixtures, not a new quality benchmark or proof that T3 resembles human references. Historical T3 simple-router Core40 numbers do not describe this grid-router port. Unknown block/port semantics, generic renderer heuristics, label readability, existing router/extraction limits and CP-SAT nondeterminism are not fixed by this task. No final evaluation was executed, and no follow-up optimization is started. Bounded port complete; stop for team review/integration planning.
