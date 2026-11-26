# Dependency and packaging readiness

**Packaging checks completed. Team integration remains BLOCKED pending review/clean release integration; no optimization stage was reopened.** T3 compatibility and every prior NO-GO remain accepted.

## Decisions

| Area | Decision | Evidence / limit |
|---|---|---|
| Dependency installation | **READY** | Actual non-editable wheel build/install in a fresh Windows/Python3.11 venv; exact solver/numerical/CPU Torch versions, pip check exit0 |
| Clean-checkout test execution | **READY** | Source-only candidate copy with no data/ or runs/: **174 passed,3 deselected**; installed dependencies only |
| Required model asset availability | **READY locally** | Approved asset available, SHA verified, strictly loaded in isolated venv; external asset provisioning remains necessary for a new checkout |
| Repository packaging | **READY as reviewed candidate scope** | Wheel resources and helper/test dependencies work; proposed required files and archive boundaries explicit; not yet a committed main release |
| Team integration preparation | **BLOCKED** | Main integration/ownership review, clean source revision and final evaluator bookkeeping/qualified exposure protocol still pending; no automatic Git operation |

Source branch `boyu-gnn-optimization`, HEAD `8245ff5d41ca2abe4174fedf9dff25c75ba48666` unchanged. Existing uncommitted T3/provenance/training work and prior artifacts were preserved. Only packaging/docs/test import/ignore changes were made. No production parameters, GNN schema/checkpoint, algorithms, use_rel=false, gate_side=wire, disabled augmentation or tracing defaults changed.

## Dependency contract resolved

pyproject now exposes exact tested solver(OR-Tools9.15.6755, NumPy2.4.6), gnn(torch2.6.0, networkx3.4.2), dev(pytest8.4.2), and analysis(NumPy2.4.6) extras; base remains dependency-free. The frozen solver/analysis NumPy requires Python>=3.11; no cross-version/platform validation is claimed. CPU wheel2.6.0+cpu matches the validated runtime and satisfies torch==2.6.0. constraints/validated-cpu-py311.txt records the full observed transitive/build set. No existing solver/numerical version was changed or substituted; no user-environment install occurred.

An installed-wheel default-config bug was also found: source-relative DEFAULT_CONFIG pointed outside site-packages. The fix is a packaging-only locator plus an exact bundled config copy. Source checkout still reads configs/layout.json; installed wheel reads _data/layout.json. Solver/router changes are only imports/constants; undoing those lines exactly recovers pre-task file bytes, including all user changes. New tests enforce asset equality and both location paths. See [algorithm boundary](algorithm_boundary_checks.json).

## Tests and clean installation actually performed

1. Fresh venv, include-system-site-packages=false; official same-version CPU Torch download and matching frozen dependency wheels. Initial sandbox network denial was resolved by approved network execution without changing versions.
2. Allowlisted source copy without data/, runs/ or .git. Built schemgen0.1.0 wheel and installed all declared extras non-editably from a local wheelhouse under constraints. All three installation steps exited0; pip check: no broken requirements. [Install steps](installation_steps.json), [resolved packages](installed_packages.txt), [pip report](pip_install_report.json).
3. `python -I` outside the source copy imported schemgen/NumPy/Torch/OR-Tools from the isolated site-packages, verified exact versions/config, strictly loaded the approved985,116-parameter checkpoint, and checked synthetic grid/layered/GNN-solver placement, public grid routing, SVG apex geometry, identities and geometry-derived exact extraction. **No model forward or training.** [Smoke checks](smoke_checks.json).
4. Full copied-checkout discovery: **174 passed,3 deselected in10.73s**, exit0. The two Core40 tests and one real optimizer-update test are listed in [test_results.txt](test_results.txt). Synthetic audit helper tests remain included. No hidden original data/dependency/run path entered the test sys.path; full origins and collection are in [tests_clean.json](tests_clean.json).
5. Second base-only installed environment with no Torch/NumPy/OR-Tools passed synthetic grid/layered/provider/grid-router/SVG/extraction checks. [Base checks](core_checks.json).
6. The documented grid/layered/GNN-solver/render CLI combinations were executed with explicit approved --config and only temporary synthetic input trees. [CLI argv/results](cli_checks.json). No actual audit/Core40 case was opened or evaluated.

The clean source-copy result is evidence for the complete current candidate including retained untracked source/tests; it does not claim a clone of present Git HEAD already contains those files. CPU3.11/Windows is the validated target; Linux/GPU/other Python versions and optional plotting/raster libraries remain unverified. The checkpoint was provided explicitly, not magically supplied by pip.

## Helper packaging and hygiene

The retained structural-coverage test now imports tests/fixtures/structural_coverage_helpers.py:12 pure functions preserve the historical audit AST and all10 test cases/assertions, without data/deps/sys.path/runs imports. The historical audit script/results were not edited. All62 T3 tests pass in the run-free copy; both legacy fixtures remain self-contained. [Test dependency inventory](test_dependency_inventory.md).

Ignore rules target known generated-output directories/files, copied data, rejected experiment checkpoints and this task's isolated verification tree. They preserve required sources/fixtures/reproduction scripts and reports; no blanket runs/ or *.pt rule. Existing data/ ignore is retained and the mandatory external checkpoint is documented with fingerprint/source.148 required source/report paths remained unignored. Existing files and tracked-index entries were not deleted or removed. [Commit/archive inventory](proposed_commit_scope.md).

## Deliverables and remaining work

[dependency_contract.md](dependency_contract.md), [clean_environment_checks.json](clean_environment_checks.json), [test_dependency_inventory.md](test_dependency_inventory.md), [proposed_commit_scope.md](proposed_commit_scope.md), [changed_files.md](changed_files.md), [test_results.txt](test_results.txt). User-facing setup, approved configuration/model and explicit commands: docs/INSTALLATION.md and README.md. T3's retained port/hidden-terminal annotations and their effect on label counts are explicitly documented.

Remaining: team review of the bounded packaging hunks and previously prepared T3/provenance/source scope; approved clean integration commit on main; required asset distribution decision; final evaluation bookkeeping/source freeze and the already documented audit/Core40 exposure qualifications. No dependencies were upgraded in the existing user environment, no algorithms/parameters were tuned, and no benchmark was run. No staging, commit, push, branch switch, rebase or merge. Bounded packaging task complete; stop here.
