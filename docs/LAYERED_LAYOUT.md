# T3: deterministic layered baseline

Implemented on `boyu-t3-layout`, 2026-11-19. No model or prediction file is needed.
T4 routing, T6 solving, T5 rules and GNN training implementations are unchanged.

## Implementation

`src/schemgen/layered_layout.py` exports
`layered_placement(cell) -> dict[int, tuple[int, int, int, bool]]`.
Keys are indices in `Cell.devices`; values are absolute `(x, y, rotation, mirror)`.
Coordinates are integers on the 10-unit grid, with y increasing downward.

- `pin_incidence` retains every `(device index, terminal name)` incidence, including
  multiple terminals on one net, hidden bulk terminals, and unused ports. It does
  not mutate `Cell`, expand subcircuits, or treat inductive couplings as devices.
- The layer projection connects MOS D/S, BJT C/E, two-pin terminals, and the output
  terminals of controlled sources/switches. Gates, bases, bulk/substrate and control
  terminals do not create conduction paths. Unknown blocks have no inferred
  conduction path. Shared supply/ground nets do not join all devices into a clique.
- Multi-source BFS measures device distance from supply-connected and
  ground-connected devices. Devices touching only supply occupy the top row;
  those touching only ground occupy the bottom row. Interior rows use supply
  distance, or reverse ground distance when supply is unreachable. At equal
  distance PMOS/PNP precede neutral devices, then NMOS/NPN. Rail distance takes
  precedence over polarity. A device touching both rails goes in the interior.
  Unreachable components, cycles without rails and unknown blocks use a stable
  middle-layer fallback with the same polarity preference.
- Six down/up barycenter sweep pairs order rows using non-rail net centroids and
  pin incidences on the already visited side. Centred ranks align unequal row
  widths; exact fractions and index tie-breaks ensure reproducibility. This is a
  crossing-reduction heuristic, not an optimal crossing solver.
- Name conventions identify VIN/IN/INPUT/DIN/VI and VOUT/OUT/OUTPUT/DOUT/VO variants
  (plus IIN/IOUT). Input-only devices sort left and output-only devices right within
  each row. Ambiguous devices remain in the middle. Unknown port directions stay
  null; supply/ground ports never get an inferred signal direction.
- Existing symbols at rotation 0, mirror false give NMOS up, PMOS down, and
  vertical two-pin devices. Column pitch is 100. Row spacing uses actual symbol
  heights plus a 60-unit gap, supporting large blocks without component overlap.

`generate_from_positions` is an explicit T3 adapter: it calls `place_symbol` with
the absolute position, rotation and mirror, then the existing `simple_layout.route`.
It does **not** pass these tuples to `simple_layout.generate`, which expects grid
cells and orientation class strings. Output uses the existing Schematic format
and source `layered-layout`; device names and terminal order/nets are preserved.
The adapter also names any otherwise unnamed drawn net shared by a hidden pin.
This preserves exact connectivity during schematic-to-Cell extraction without
changing the shared router, placement coordinates or wire geometry.

## Usage and baseline evaluation

Generate layered schematics alone:

```powershell
python scripts/generate_core40.py --mode layered --out data/schematics/layered
```

Generate all 40 cases for both modes, run the existing evaluator twice, and
collect their means and layered-minus-grid deltas:

```powershell
python scripts/benchmark_t3_core40.py --out data/results/t3
```

The runner requires all 40 cases and reference drawings under
`data/amschem/core40`, and `data/gnn/test_core40.jsonl`. Alternate locations use
`--bench` and `--records`. It runs `generate_core40.py` and
`evaluate_gnn_core40.py` with the same benchmark/records for both modes. Outputs:

- `schematics/grid/*.json` and `schematics/layered/*.json`;
- `grid.csv`, `layered.csv`, `grid.json`, `layered.json` from the shared evaluator;
- `comparison.json`: all-case shared scores and layout metrics, plus mean label
  count and wirelength measured from the actual drawings, connectivity audit
  counts, and metric deltas;
- `audit.json`: per-case validity, terminal fields, consistency, extraction
  differences, component overlaps and all available layout metrics;
- `provenance.json`: SHA-256 hashes of input records, original netlists/reference
  drawings and the implementation/evaluation scripts.

Validity is a percentage; higher S_rel is better. Read crossings together with
labels: fewer crossings obtained by labelling most connections are not a routing
improvement. S_cross measures agreement with the reference, not crossing quality.
The shared evaluator excludes invalid cases from its extra layout metric means;
the added label/wirelength counts describe all generated drawings.

### Core40 results, 2026-11-19

The full benchmark has now run. All 40 original netlists and reference drawings
were present locally at validation time. Missing reference records were prepared
with the repository's `build_gnn_dataset.core40_records` and `write_jsonl`, using
only the original reference drawings. No reference data was fabricated and no
GNN training or model changes were needed. The local archive passed ZIP integrity
checking, and the 80 extracted netlist/reference files matched its entries.
An attempted download from the README URL failed to connect; no download was
needed because the complete archive and extracted dataset were already local.

Archive SHA-256:
`0e16518dbdf9ea88907c149290b5f534a7e6ed67a51cc473a14c00195c50cc17`.

Reproduce reference-record preparation (when the file is missing):

```powershell
python -c "import sys; from pathlib import Path; sys.path[:0]=['src','scripts']; from build_gnn_dataset import core40_records,write_jsonl; p=Path('data/gnn/test_core40.jsonl'); assert not p.exists(); p.parent.mkdir(parents=True,exist_ok=True); write_jsonl(p,core40_records(Path('data/amschem/core40')))"
python scripts/benchmark_t3_core40.py --out data/results/t3
```

Final means over all 40 cases:

| Method | Valid % | S_rel | Mean labels | Mean crossings |
|---|---:|---:|---:|---:|
| Grid, rerun | 100 | 0.271151 | 21.150 | 0.250 |
| Layered, final | 100 | 0.529926 | 12.800 | 2.400 |

| Other metric | Grid | Layered |
|---|---:|---:|
| S_orient | 0.675499 | 0.675499 |
| S_cross | 0.162738 | 0.477123 |
| S_bend | 0.434250 | 0.656395 |
| Bends | 4.300 | 8.400 |
| Wirelength | 650.500 | 1781.750 |
| Normalized area | 4.966053 | 7.203485 |
| Symmetry offset | 3.109574 | 1.398606 |
| Mirrored-pair fraction | 0 | 0 |
| Signal flow | 0.499339 | 0.855159 |
| Wire/device hits (including related devices) | 4.400 | 5.675 |
| Symbol overlaps (devices and markers) | 0.025 | 0.025 |
| Component/component overlap pairs, total | 0 | 0 |
| Consistent drawings with all terminal fields preserved | 40/40 | 40/40 |
| Exact extracted circuit matches | 38/40 | 40/40 |

All three numerical T3 targets in TASKS 3 pass: 40/40 valid, S_rel above the grid
baseline, and fewer labels (39.5% fewer than the rerun grid). Orientation is
unchanged because both methods use the same default symbol orientations.
More nets are wired, at the cost of more crossings, bends, wirelength and area.
The hard-tier means are 8.143 crossings and S_rel 0.4196; `diso_hard_01` has 18
crossings. These remain quality limitations rather than validity failures.

The initial audit found exact extraction matches in only 15/40 layered cases:
hidden MOS bulk pins kept their net fields while unnamed wired net components
were renamed by extraction. The T3 adapter now adds one label on each affected
net. This adds 47 labels overall (11.625 -> 12.800 per drawing); coordinates,
orientation, routing, S_rel and the other geometry scores are unchanged. No
placement parameters were tuned against Core40 labels. The regression fixture
now explicitly uses internal source/bulk ties rather than avoiding the issue.

The unchanged grid has the same pre-existing extraction limitation in
`Bandgap-14` (`net27`, M3.B) and `Comparator-07` (`net82`, M12.B). Standard
validity and consistency still pass. Both methods' sole symbol overlap is the
VDD marker with its own block U1 in `LDO-07`; device/component boxes do not
overlap. The metric includes markers, and the shared router was not modified.
Wire/device hit counts include related-device hits; no unrelated hits or
validity problems were reported in either mode.

Raw schematics and full evaluation files are in `data/results/t3/` (git-ignored).
Reviewable result copies are in [docs/results/t3](results/t3/comparison.json),
including per-case CSVs, tier summaries, audits and input/code provenance.
Pre-fix evaluation files are retained locally in
`data/results/t3-before-hidden-net-fix/`.

External netlistsvg/netlist2image baselines from TASKS 3 were not executed or
converted during this validation. Their installation, compatible input
conversion and example pictures remain follow-up work. No external-baseline
performance claim is made.

## Tests actually run

```powershell
python -m unittest discover -s tests -v
python -m compileall -q src/schemgen/layered_layout.py scripts/generate_core40.py scripts/benchmark_t3_core40.py tests/test_layered_layout.py
git diff --check
```

The final unittest run passed 14 tests. Coverage includes empty/single circuits,
stacked CMOS rail ordering and default directions, repeated D/G net incidences,
gate/bulk exclusion from rail anchoring, barycenter removal of a two-edge
inversion, input/output row ordering, cycles/disconnected/no-supply/no-ground
fallbacks, a dual-rail source, a 41-pin block, inductive couplings, explicit
absolute-coordinate/rotation/mirror adaptation, and rejected incomplete position
maps, hidden-bulk net naming and audit detection of corrupted terminal fields.
Integration tests run the actual generation CLI in layered and grid modes
without records or predictions, and reject a partial benchmark before writing.
Three subprocesses with different Python hash seeds give identical placements.

Layout fixtures check disjoint component boxes, grid coordinates, original
terminal names/order/nets, unchanged input objects, repeatable serialized output,
`agreement.check_validity == []`, and `same_circuit(extract_cell(...), cell)`.
The hidden-bulk extraction limitation discovered in the full benchmark is now
fixed in the T3 adapter and covered by the stack and internal-net regression tests.
Pytest is not installed here; the tests use standard-library unittest and are
also pytest-discoverable. No training or GPU checks were run.

## Limitations and follow-up

- Rail and I/O roles are name heuristics because `Cell` has no such metadata.
  Unknown names, switched supplies, bidirectional ports and internal signal flow
  need explicit annotations. Ports use the existing router's labels; no new port
  marker routing was added. Left/right preference is within rows, so end-to-end
  left-to-right flow is not guaranteed across different rows.
- Conduction projection is topological, not DC analysis. Capacitors/sources are
  treated as two-terminal connections; unknown blocks use fallback placement.
  Current direction, source/drain reversal, feedback and competing rail paths
  can produce layers unlike a human drawing.
- No symmetry matching, mirrored-pair optimization, dummy nodes for long edges,
  same-row crossing optimization or global crossing objective is implemented.
  Stable sweeps may reach a local minimum or increase routed crossings.
- The reused router only tries straight/L-shaped MST edges and labels failures.
  Label counts may remain high; component non-overlap does not imply label or
  marker text non-overlap. The adapter's added hidden-net labels address extraction
  without changing the checker; the grid baseline retains that existing issue.
- Future work can add annotated ports, directed conduction
  constraints, long-edge handling and a best-order crossing objective, then
  compare with the shared improved router when T4 is ready. Tune any layout
  parameters on validation circuits rather than Core40 references.
