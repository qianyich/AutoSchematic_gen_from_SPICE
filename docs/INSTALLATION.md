# Installation and explicit pipeline commands

The base package (readers, schematic format, symbols, grid/layered placement,
grid routing, rendering and connectivity checks) uses the standard library on
Python3.10+. The validated **CP-SAT/GNN/test environment uses Python3.11 on
Windows**, OR-Tools9.15.6755, NumPy2.4.6, PyTorch2.6.0+cpu, networkx3.4.2 and
pytest8.4.2. The NumPy solver/analysis pin requires Python3.11+; Python3.10 is
supported for the base package only, not this frozen solver environment.

## Dependency groups

| Extra | Purpose | Direct constraints |
|---|---|---|
| none | Core/grid/layered/router/SVG/connectivity APIs | Standard library |
| solver | Existing CP-SAT solver | ortools==9.15.6755, numpy==2.4.6 |
| gnn | GNN inference and existing training tools | torch==2.6.0, networkx==3.4.2 |
| dev | Test runner | pytest==8.4.2 |
| analysis | Pure NumPy diagnostic helpers | numpy==2.4.6 |

PyTorch's `==2.6.0` spec accepts its matching `2.6.0+cpu` build. Training and
inference share the same existing dependency group; installing it does not
train a model. Historical plot/PNG tools can optionally need matplotlib3.10.6
or resvg-py0.5.0; neither is required by the SVG renderer or regression suite,
and neither is silently installed by these extras. OR-Tools brings its normal
absl/pandas/protobuf/typing/immutabledict dependencies. The exact tested CPU
transitive set is recorded in
[constraints/validated-cpu-py311.txt](../constraints/validated-cpu-py311.txt).
It is a Windows/Python3.11 constraint snapshot, not a claim of validation on
every platform or Python version.

## Isolated setup

Use a new virtual environment; do not install into an existing working Python
environment. Run from the repository root. Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install setuptools==75.8.0 wheel==0.45.1
python -m pip install -c constraints/validated-cpu-py311.txt --extra-index-url https://download.pytorch.org/whl/cpu torch==2.6.0+cpu
python -m pip install --no-build-isolation -c constraints/validated-cpu-py311.txt -e ".[solver,gnn,dev,analysis]"
python -m pip check
```

On another platform, use `python3.11 -m venv .venv` and
`source .venv/bin/activate`; select only an available matching CPU build and
verify the same numerical/solver versions. Do not substitute newer versions
to make resolution succeed. If the frozen versions are unavailable, report
the platform as unverified/blocked. For only core APIs, `pip install -e .`
does not install PyTorch or OR-Tools. For only the solver, install `.[solver]`.

A non-editable release wheel includes the same layout configuration under
`schemgen/_data/layout.json`. Source checkouts still default to the canonical
`configs/layout.json`; installed wheels fall back to the bundled copy. A
regression test requires those files to be byte-identical. Any future approved
configuration edit must update both copies together. No solver or routing
parameter is changed by resource lookup.

## Required checkpoint asset

The approved checkpoint is **supervised_balanced_s1**, available locally in
`data/review_gnn_20261120/best.pt`, SHA256:

```text
47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133
```

It is an external required asset, not included by package installation and
not replaced by any Phase3 research checkpoint. The documented upstream is
[the project's approved checkpoint](https://huggingface.co/GvineQQ/schemgen-placement-gnn/resolve/main/runs/supervised_balanced_s1/best.pt).
Obtain it separately and verify bytes before loading; a source-only checkout
without this asset is not a complete inference deployment. `data/` remains
ignored as before. New ignore rules only hide the rejected experiment's
checkpoint directory; they do not globally ignore `*.pt` or an arbitrary
production model asset directory.

```powershell
python -c "from pathlib import Path; import hashlib; p=Path('data/review_gnn_20261120/best.pt'); assert hashlib.sha256(p.read_bytes()).hexdigest()=='47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133'"
```

For a load-only check, use `torch.load(path, map_location='cpu',
weights_only=True)`, construct `PlacementGNN(**saved['config'])` and call
`model.load_state_dict(saved['state'], strict=True)`. This does not train or
perform inference. The original predict command and schema remain unchanged.

## Explicit placement/router combinations

These are usage templates, **not permission to run a sealed benchmark**.
`<input-tree>` has the existing `cases/<family>/<case>/netlist.scs` layout.
Use a new output directory. The original CLI defaults remain simple/simple;
the following flags are deliberate:

```text
python scripts/generate_core40.py --bench <input-tree> --mode grid --router grid --config configs/layout.json --out <new-output>/grid
python scripts/generate_core40.py --bench <input-tree> --mode layered --router grid --config configs/layout.json --out <new-output>/layered
python scripts/generate_core40.py --bench <input-tree> --mode gnn --predictions <approved-predictions.json> --placer solver --router grid --config configs/layout.json --out <new-output>/gnn
python scripts/render_svg.py <schematic.json> --out <drawing.svg>
```

Use the render command's `--help` for its supported file/directory options.
Layered explicitly requires `--router grid`; it has no legacy-router fallback
and does not need predictions. It rejects `--placer solver`/`--gate-rule`.
Absolute layered coordinates are not grid-cell indices. All three explicit
grid-router combinations use the same public downstream router and renderer.

The layered placement retains its original name-based port-direction and hidden-terminal net
naming annotations after routing. The latter can add labels compared with a
bare router result; account for these annotations when comparing label counts.
They do not change device positions or the router's search decisions.

Load the approved configuration explicitly in Python when desired:

```python
from schemgen.solver import SolverOptions
from schemgen.router import RouterOptions

solver_options = SolverOptions.from_config("configs/layout.json")
router_options = RouterOptions.from_config("configs/layout.json")
assert solver_options.use_rel is False
assert solver_options.gate_side == "wire"
```

In an installed wheel, `.from_config()` without a path uses its bundled
approved configuration. Bare `SolverOptions()` intentionally retains the old
class defaults and is not the recommended production configuration. Pair-order
augmentation and provenance tracing remain disabled by default.

## Permitted regression tests and source packaging

The full current suite needs `.[solver,gnn,dev,analysis]`, source `scripts/`,
and the retained fixtures. No downloaded dataset or runs/ artifact is needed.

```powershell
python -B -m pytest -q -p no:cacheprovider -k "not core40 and not test_fit_default_disabled_and_paired_dropout_shuffle_streams" tests
```

This explicitly deselects two Core40 tests and the test performing real
optimizer updates. Audit-named helper tests use synthetic fixtures and remain
included; the supervised CLI metadata test stubs training/evaluation. Do not
use a blanket `not audit` filter or discard the original coverage checks.

Retain `tests/fixtures/structural_coverage_helpers.py` with its test; its pure
functions are preserved from the historical audit without any runs/data/cache
imports. The original `runs/structural_constraint_coverage_audit/audit.py`
remains intact for historical reproducibility. The five-file layered-placement port includes
both self-contained legacy test fixtures and has no generated-run dependency.

`runs/` is not globally ignored. Narrow generated-output rules preserve source,
fixtures, protocols and reports. Archive raw results/checkpoints separately
with manifests; do not stage all runs/ or remove existing tracked evidence.
See the packaging-readiness report for the actual isolated install and test
results; documentation alone is not a clean-install claim.
