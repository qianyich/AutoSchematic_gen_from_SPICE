# schemgen

Code for the EECE7398 final project (team 5): automatic schematic generation from SPICE netlists.

This repository holds the netlist readers (T1), the schematic file format, the checker and metrics (T2),
the placement GNN (T7, T8) with the simplest placer and router, the placement solver (T6),
the router and renderer (T4), and the layered baseline (T3).

## Levels

- Level 1 is the plain GNN result: the predictions of the placement GNN, placed by the simple placer and wired by the simple router (`schemgen.simple_layout`).
- Level 2 is the optimized result: the same predictions, placed by the T6 CP-SAT solver and wired by the T4 grid router. The T5 rules can be added as a second constraint source.
- The T3 layered layout is a baseline without learning. The proposal called it Level 1.

`scripts/core40_levels.py` draws Core40 at both levels from one prediction file.

## Status

| Part | Module | Status |
|---|---|---|
| Circuit graph and SPICE reader (T1) | `schemgen.circuit`, `schemgen.spice`, `schemgen.values` | Done. Reads all 2,202 AnalogGenie netlists of the Analog Canvas gallery. |
| Spectre reader (T1) | `schemgen.spectre` | Done. Reads all 40 netlists of the AMSchem Core40 benchmark. |
| Schematic file format | `schemgen.schematic` | Done. |
| Connectivity rules (T2) | `schemgen.connectivity` | Done. |
| Netlist extraction and comparison (T2) | `schemgen.compare` | Done. |
| Layout metrics and evaluation (T2) | `schemgen.metrics`, `schemgen.evaluate` | Done. All 163 converted gallery drawings pass every check. |
| Agreement with a reference, as in AMSchem (T2) | `schemgen.agreement` | Done. Scores the 40 published AMSchem outputs (METRICS 7.1). |
| Analog Canvas converter | `schemgen.analog_canvas` | Done. Converts all downloaded gallery drawings. |
| GeometryIR converter | `schemgen.geometry_ir`, `schemgen.core40` | Done. Converts all 40 Core40 references and all 40 AMSchem outputs. |
| Placement GNN: graphs and labels (T7) | `schemgen.gnn_data` | First version. 2,499 training and 283 validation cells from the gallery, 40 Core40 test cases. |
| Placement GNN: model and training (T8) | `schemgen.gnn` | First version. Best mean macro-F1: 0.73 on validation, 0.60 on Core40 (docs/GNN_REPORT.md). |
| Simplest placer and router | `schemgen.simple_layout` | Draws Level 1. All 40 Core40 drawings are valid. S_rel 0.52. |
| Placement solver (T6) | `schemgen.solver` | First version. Draws Level 2 with the T4 router (docs/SOLVER.md). |
| Router and renderer (T4) | `schemgen.router`, `schemgen.render` | First version (docs/ROUTER.md). Level 2 on Core40: all 40 drawings are valid, and no net is joined only by a label. Five nets on the bulks of three or more pmos are drawn with supply markers instead of wires (docs/ROUTER.md 3). The renderer draws a hop where two wires cross. |
| Layered baseline (T3) | `schemgen.layered_layout` | First version. Wired by the T4 router. |

## Documents

- `docs/FORMAT.md`: the circuit graph and the schematic file format. Read it before you write a placer, a router or a renderer.
- `docs/METRICS.md`: what the checker tests and how each metric is computed. Section 7 defines the AMSchem scores.
- `docs/GNN.md`: the placement GNN: inputs, labels, model, training, the prediction file, the simple placer and router, and the metrics of the experiments.
- `docs/GNN_REPORT.md`: the experiments of the GNN, their results and the next steps of each task.
- `docs/TASKS.md`: the next task of each member in detail: interface, steps, and the numbers that say it is done.
- `docs/SOLVER.md` and `docs/ROUTER.md`: the T6 solver and the T4 router, with their Core40 results.
- `docs/INSTALLATION.md`: the tested versions and the commands of the GNN and solver pipeline.

## Setup

The core readers, symbols, grid/layered placement, grid router and SVG renderer
use Python 3.10+ and the standard library. The validated GNN + CP-SAT pipeline
uses Python 3.11, optional `solver` and `gnn` extras, and the approved external
checkpoint. Run commands from the project folder.

See [docs/INSTALLATION.md](docs/INSTALLATION.md) for the exact tested versions,
CPU PyTorch installation, checkpoint fingerprint, explicit grid/layered/GNN
commands and permitted tests. `pip install -e ".[solver,gnn,dev]"` installs the
full pipeline/test dependencies; use the documented CPU-wheel command first
when reproducing the validated CPU environment. Installation does not download
the checkpoint or any benchmark data. CLI defaults select the simple placer and
router (Level 1). Level 2 needs explicit `--placer solver --router grid
--config configs/layout.json`.

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -e .
```

## Data

The `data/` folder is not part of the repository. Its files come from two places.

The training data comes from the [Analog Canvas](https://analog-canvas.tokenzhang.com) gallery.
The gallery allows bulk download. The AnalogGenie circuits keep their MIT license.

```bash
python scripts/fetch_analog_canvas.py index
```

```bash
python scripts/fetch_analog_canvas.py netlists
```

```bash
python scripts/fetch_analog_canvas.py projects --sample 120
```

```bash
python scripts/fetch_analog_canvas.py projects --ids ag-100 ag-439
```

```bash
python scripts/convert_analog_canvas.py
```

- `index` lists the 2,202 AnalogGenie entries of the gallery.
- `netlists` downloads the SPICE export of every entry (about 5 MB).
- `projects` downloads the drawn schematics. `--sample 120` takes 120 entries spread over the circuit size (about 13 MB). `--ids` takes the named entries. `--all` takes all 2,202 entries.
- `convert_analog_canvas.py` turns the downloaded drawings into schematic files under `data/schematics/analoggenie/`.

The test set is the [AMSchem Core40 benchmark](https://www.amschem.com/benchmark): 40 circuits, each with a Spectre netlist, a reference image and a reference drawing in GeometryIR.
The page states no license, so the files stay in `data/`.

```bash
mkdir -p data/amschem/core40
```

```bash
curl -L -o data/amschem/AMSchem-core40-dataset.zip https://www.amschem.com/benchmark/core40/AMSchem-core40-dataset.zip
```

```bash
unzip -q data/amschem/AMSchem-core40-dataset.zip -d data/amschem/core40
```

```bash
python scripts/convert_core40.py --bench data/amschem/core40 --out data/schematics/core40
```

- The zip is about 2.7 MB. It unpacks to `cases/<family>/<case>/`.
- `convert_core40.py` turns the 40 reference drawings into schematic files under `data/schematics/core40/`. It prints `40 drawings converted, 40 valid, 35 consistent`. FORMAT 2.6 explains the 5 inconsistent ones.

AMSchem also publishes its own drawing of each case (about 0.9 MB in all). They are the AMSchem row of our comparison (METRICS 7.1).

```bash
for case in data/amschem/core40/cases/*/*; do c=${case#data/amschem/core40/cases/}; mkdir -p data/amschem/core40-amschem/cases/$c; curl -sS --fail -o data/amschem/core40-amschem/cases/$c/prediction.geometry.ir.json https://www.amschem.com/benchmark/core40/predictions/accepted-20261113-v6/$c/prediction.geometry.ir.json; done
```

```bash
python scripts/convert_core40.py --bench data/amschem/core40 --drawings data/amschem/core40-amschem --file prediction.geometry.ir.json --out data/schematics/core40-amschem
```

The second command prints `40 drawings converted, 40 valid, 40 consistent`.

## Usage

The work of T3 to T8 sits in the middle of this chain. T1 gives the input and T2 checks the output.

```
netlist text --(T1: read_spice or read_spectre)--> Netlist --(T3 to T8: your generator)--> Schematic --(save_schematic)--> <name>.json
<name>.json --(T2: check_schematic, layout_metrics, evaluate scripts)--> errors, metrics, scores
```

### T1: read a netlist

| Function | Input | Output |
|---|---|---|
| `schemgen.spice.read_spice(text)` | SPICE text of the Analog Canvas export (`netlists_spice.jsonl`) | `Netlist` |
| `schemgen.spectre.read_spectre(text)` | Spectre text of a Core40 `netlist.scs` | `Netlist` |
| `schemgen.spice.write_spice(netlist)` | `Netlist` read by `read_spice` | the same SPICE text |

A `Netlist` holds cells. `netlist.top_cell` is the cell to draw:

- `cell.ports`: the port nets, in order.
- `cell.devices`: each device with `name`, `kind`, `pins` (pin name to net) and `model`.
- `cell.nets()`: each net with its (device, pin) pairs. This is the pin-aware graph.

FORMAT 1.2 lists the kinds and their pin names. A reader raises `SpiceSyntaxError` (or `SpectreSyntaxError`) with the line number for a line that it does not know.

```python
from schemgen.spectre import read_spectre
from schemgen.spice import read_spice

netlist = read_spice("""
.subckt dut VDD VSS IOUT1
XM1 IOUT1 net0 VSS VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
R1 VDD net0 1k
R2 net0 VSS 1k
.ends dut
""")
print([(device.name, device.kind, device.pins) for device in netlist.top_cell.devices])
# [('XM1', 'nmos', {'D': 'IOUT1', 'G': 'net0', 'S': 'VSS', 'B': 'VSS'}), ('R1', 'resistor', {'1': 'VDD', '2': 'net0'}), ('R2', 'resistor', {'1': 'net0', '2': 'VSS'})]

netlist = read_spectre("""subckt base_LDO__ldo_easy_03 VSS Vin Vout Vref
    V_1 (Vout net3 Vin Vin) pmos
    V_2 (net3 Vin net4 Vref) opamp
    HJ (net4 VSS) resistor
    R1 (Vout net4) resistor
ends base_LDO__ldo_easy_03
""")
print(netlist.top_cell.nets()["net4"])
# [('V_2', '3'), ('HJ', '1'), ('R1', '2')]
```

### T3 to T8: write a schematic

Your generator builds a `Schematic` from the classes of `schemgen.schematic` and saves it with `save_schematic`. FORMAT section 2 defines every field. The rules that matter most:

- Keep the device names of the netlist. All checks join a drawing to its netlist by name.
- Give every pin its net and its point. Only the bulk of a MOS and a few other pins may have no point (FORMAT 2.3).
- Use integer points on a grid of 10, and give the file a `source` that names your generator.
- Join the pins of a net with wires, or name each piece of the net with a marker or a label (FORMAT 2.4).

| Function | Input | Output |
|---|---|---|
| `schemgen.schematic.save_schematic(schematic, path)` | `Schematic` | JSON file |
| `schemgen.schematic.load_schematic(path)` | JSON file | `Schematic` |

```python
from schemgen.agreement import check_validity
from schemgen.connectivity import check_schematic
from schemgen.schematic import Drawing, Marker, Pin, PlacedDevice, Port, Schematic, Wire, save_schematic
from schemgen.spectre import read_spectre

netlist = read_spectre("subckt dut A C\n    R1 (A B) resistor\n    R2 (B C) resistor\nends dut\n")
drawing = Drawing(
    "dut",
    ports=[Port("A", "input"), Port("C", "output")],
    devices=[
        PlacedDevice("R1", "resistor", (0, 0), 90, False, (0, -10, 40, 10), [Pin("1", "A", (0, 0)), Pin("2", "B", (40, 0))]),
        PlacedDevice("R2", "resistor", (100, 0), 90, False, (100, -10, 140, 10), [Pin("1", "B", (100, 0)), Pin("2", "C", (140, 0))]),
    ],
    markers=[
        Marker("port", "A", (0, 0), 0, False, (-20, -10, 0, 10)),
        Marker("port", "C", (140, 0), 0, False, (140, -10, 160, 10)),
    ],
    wires=[Wire("B", [(40, 0), (100, 0)])],
)
schematic = Schematic("example", "my-generator", "dut", {"dut": drawing})
print(check_schematic(schematic, netlist), check_validity(schematic, netlist))
# ([], []) []
save_schematic(schematic, "example.json")
```

### T2: check and measure a drawing

| Function | Input | Output |
|---|---|---|
| `schemgen.connectivity.check_schematic(schematic, netlist)` | `Schematic`, `Netlist` | `(errors, inconsistencies)`: two lists of messages. Both are empty for a correct drawing. |
| `schemgen.compare.same_circuit(extract_cell(drawing), cell)` | `Drawing`, netlist `Cell` | `True` when the drawing shows the circuit of the cell |
| `schemgen.metrics.layout_metrics(drawing)` | `Drawing` | dict: `overlaps`, `wire_device_hits`, `crossings`, `wire_overlaps`, `bends`, `wirelength`, `width`, `height`, `area`, counts, `signal_flow` |
| `schemgen.evaluate.evaluate_schematic(schematic, netlist)` | `Schematic`, `Netlist` | one row per drawn cell: the checks and the metrics |

### T2: score a drawing against a Core40 reference

| Function | Input | Output |
|---|---|---|
| `schemgen.core40.list_cases(bench)` | folder of the unpacked benchmark | the 40 cases. `case.netlist()` gives the `Netlist`, and `case.drawing(netlist)` the reference `Schematic`. |
| `schemgen.geometry_ir.convert_geometry_ir(ir, netlist, name)` | a GeometryIR drawing (dict), its `Netlist`, the case id | `Schematic` |
| `schemgen.agreement.check_validity(schematic, netlist)` | your `Schematic`, `Netlist` | the reasons why it is not valid, `[]` for a valid drawing |
| `schemgen.agreement.score_case(output, reference, netlist, case)` | your `Schematic` (or `None`), the reference, `Netlist`, case id | `(row, problems)`. The row has `valid`, `s_cross`, `s_bend`, `s_rel`, `s_orient` and the counts behind them. |
| `schemgen.agreement.summarize(rows)` | rows of `score_case` | the means per tier (Easy, Medium, Hard, All) |

To score your generator on Core40, write one file `<case>.json` per case and run `evaluate_core40.py` on the folder:

```python
from pathlib import Path

from schemgen.core40 import list_cases
from schemgen.schematic import save_schematic

out = Path("data/schematics/core40-mine")
out.mkdir(parents=True, exist_ok=True)
for case in list_cases("data/amschem/core40"):
    netlist = case.netlist()
    schematic = my_generator(netlist, case.name)  # your code. The name of the Schematic must be case.name.
    save_schematic(schematic, out / f"{case.name}.json")
```

### Scripts

| Script | Input | Output |
|---|---|---|
| `fetch_analog_canvas.py` | `index`, `netlists` or `projects` | gallery files under `data/analog_canvas/analoggenie/` |
| `convert_analog_canvas.py` | the downloaded gallery | `data/schematics/analoggenie/<id>.json` |
| `evaluate.py --schematics DIR --netlists PATH --out CSV` | a folder of `<name>.json`, and the gallery `netlists_spice.jsonl` or a folder of `<name>.sp` | one CSV row per drawn cell with the checks and the metrics of METRICS 3 |
| `convert_core40.py --bench DIR --out DIR` | the unpacked Core40 benchmark. `--drawings DIR --file NAME` select other GeometryIR drawings with the same layout. | `<case>.json` per case, and a summary line |
| `evaluate_core40.py --bench DIR --schematics DIR --out CSV` | the benchmark and a folder of `<case>.json` | one CSV row per case with the scores of METRICS 7, and the means per tier in the layout of Table II of the AMSchem paper |

```bash
python scripts/evaluate.py --schematics data/schematics/analoggenie --netlists data/analog_canvas/analoggenie/netlists_spice.jsonl --out data/results/analoggenie_gallery.csv
```

```bash
python scripts/evaluate_core40.py --bench data/amschem/core40 --schematics data/schematics/core40-amschem --out data/results/core40_amschem.csv
```

The first command prints `163 drawings, 163 valid, 163 consistent, 163 same circuit`. The second prints the scores of the AMSchem outputs:

```
                Easy  Medium    Hard     All
cases             13      20       7      40
valid (%)      100.0   100.0   100.0   100.0
s_cross       0.6282  0.3884  0.4828  0.4829
s_bend        0.8102  0.5636  0.5675  0.6444
s_rel         0.8216  0.6909  0.7993  0.7523
s_orient      0.8538  0.7655  0.7698  0.7950
```

## Placement GNN (T7, T8)

`docs/GNN.md` defines everything below. `docs/GNN_REPORT.md` has the full results.

### Input and output

```
netlist --(read_spice / read_spectre)--> Cell --(gnn_data.circuit_graph)--> device-net graph
        --(schemgen.gnn, PlacementGNN)--> probabilities --(simple_layout)--> Schematic --(agreement, metrics)--> scores
```

- Input of the GNN: the graph of one cell. Devices with their kind; nets with three flags (port, supply, ground); one edge per pin, typed by its role (gate of a MOS, pin 1 of a resistor, ...). No names and no coordinates.
- Output: class probabilities of five heads, written by `train_gnn.py predict` as one JSON file (`docs/GNN.md` 6):

| Head | Per | Classes |
|---|---|---|
| `orient` | device | 16 orientation classes: direction × side of the gate, the classes of S_orient |
| `rel` | device pair | left, right, above, below: the relation of S_rel |
| `h3` | device pair | left, same column, right |
| `v3` | device pair | above, same row, below |
| `sym` | device pair | mirrored pair or not |

- Labels: read from a correct drawing of the cell with the rules of `schemgen.agreement`, so the targets are what S_rel and S_orient measure.
- The simple placer turns the probabilities into grid positions and orientations; the simple router draws L-shaped wires and labels whatever it cannot wire, so every drawing is consistent.

### Data and weights

| What | Where on ie4090 | Hugging Face (public) |
|---|---|---|
| training set (2,499 cells, 38,321 devices) and validation set (283 cells) | `data/gnn/train.jsonl`, `data/gnn/val.jsonl` | dataset [`GvineQQ/schemgen-gnn-data`](https://huggingface.co/datasets/GvineQQ/schemgen-gnn-data) |
| converted gallery drawings and netlists | `data/schematics/analoggenie/`, `data/analog_canvas/analoggenie/` | same dataset: `analoggenie_schematics.tar.gz`, `analoggenie_netlists_spice.jsonl` |
| test set: the 40 Core40 cases | `data/gnn/test_core40.jsonl`, `data/amschem/core40/` | not uploaded: the benchmark states no license. Download it as in [Data](#data) and run `scripts/build_gnn_dataset.py`. |
| model weights, metrics and per-case scores of every run (7 configurations × 3 seeds, 6 pretrained encoders) | `data/runs/`, `data/results/gnn/` | model [`GvineQQ/schemgen-placement-gnn`](https://huggingface.co/GvineQQ/schemgen-placement-gnn) |

For the solver and the router (T4, T6), use `runs/supervised_balanced_s1/best.pt`. `docs/TASKS.md` 0.5 says why, how far its probabilities can be trusted, and how to set it up.

On ie4090 the project is `/media/cgy/disk1/EECE7398_DL/Final_Project`, and its `data/` links to `/media/cgy/disk1/data/schemgen`.
The training data is the AnalogGenie source of the gallery only (MIT). No gallery cell is isomorphic to a Core40 circuit.

### Run

The schemgen modules need Python 3.10+. The training needs PyTorch on any Python 3.9+, because `schemgen.gnn` imports no other schemgen module.
On ie4090: `DATA_PY=~/anaconda3/bin/python` (3.11) and `TORCH_PY=~/anaconda3/envs/torchtutorial/bin/python` (3.9).

```bash
python scripts/build_gnn_dataset.py
```

```bash
python scripts/train_gnn.py supervised --out data/runs/supervised_balanced_s0 --loss balanced --seed 0
```

```bash
python scripts/train_gnn.py predict --ckpt data/runs/supervised_balanced_s0/best.pt --out data/runs/supervised_balanced_s0/pred_core40.json
```

```bash
python scripts/generate_core40.py --predictions data/runs/supervised_balanced_s0/pred_core40.json --out data/schematics/gnn/supervised_balanced_s0
```

```bash
python scripts/evaluate_gnn_core40.py --schematics data/schematics/gnn/supervised_balanced_s0 --out data/results/gnn/supervised_balanced_s0.csv --summary data/results/gnn/supervised_balanced_s0.json
```

```bash
python scripts/core40_levels.py --predictions data/runs/supervised_balanced_s1/pred_core40.json --out data/report/core40 --extra amschem=data/schematics/core40-amschem
```

```bash
TORCH_PY=... DATA_PY=... bash scripts/run_gnn_experiments.sh 0
```

```bash
python scripts/summarize_gnn_runs.py
```

- `build_gnn_dataset.py` writes `data/gnn/`: graphs and labels of the gallery drawings and of the Core40 references.
- `train_gnn.py` has three commands: `supervised` (`--loss plain|balanced`, `--init` a pretrained encoder, `--freeze-encoder`), `pretrain` (contrastive, `--negatives generated|inbatch`) and `predict`.
- `generate_core40.py` draws the 40 cases from predictions, or with `--mode grid` (no model) or `--mode oracle` (the reference labels). `--gate-rule` sets the gate side of mirrored pairs after placement. Level 1 is the default. Level 2 adds `--placer solver --router grid`. `--mode layered` draws the T3 baseline and needs `--router grid`.
- `evaluate_gnn_core40.py` gives the AMSchem scores and the layout metrics of every case.
- `core40_levels.py` draws the 40 cases from one prediction file twice. Level 1 is the plain GNN result (simple placer and simple router). Level 2 is the optimized result (T6 solver and T4 grid router). It scores both, writes `summary.md` and draws the reference, both levels and any `--extra` source side by side.
- `run_gnn_experiments.sh SEED` runs every configuration of one seed; `summarize_gnn_runs.py` writes the tables of `docs/gnn_results.md`.
- `render_schematic_svg.py` draws a schematic file as a simple SVG picture.

### Metrics

All metrics are deterministic code; there is no human rating.

| Metric | What it measures | Better |
|---|---|---|
| macro-F1 per head | mean F1 over the classes, so rare classes ("same", mirrored) count as much as common ones | higher |
| `valid` | share of drawings with no error and no inconsistency, every pin drawn, no touching nets, Manhattan wires, no wire through an unrelated device (METRICS 7) | higher |
| `s_rel`, `s_orient` | agreement with the Core40 reference on the relation of each device pair and the orientation of each device (METRICS 7) | higher |
| `s_cross`, `s_bend` | closeness of the crossing and bend counts to those of the reference (METRICS 7) | higher |
| crossings, bends | counts of the drawing (METRICS 3) | lower |
| symmetry offset | distance of the reference's mirrored pairs from a mirror image about one axis, in device heights (METRICS 3.1) | lower |
| signal flow | share of input-to-output paths that run left to right (METRICS 3.2) | higher |

### Results (Core40, mean of 3 seeds)

| Method | valid % | s_rel | s_orient | crossings | symmetry offset |
|---|---|---|---|---|---|
| grid, no model | 100 | 0.271 | 0.675 | 0.25 | 3.11 |
| **GNN, supervised, class-weighted** | 100 | **0.522** | 0.657 | 4.93 | 4.49 |
| GNN, supervised, plain | 100 | 0.508 | 0.665 | 5.85 | 5.19 |
| GNN, contrastive pretraining with generated negatives, frozen encoder | 100 | 0.423 | 0.695 | 8.41 | 5.86 |
| reference labels with the same placer (oracle) | 100 | 0.861 | 0.998 | 1.43 | 2.12 |
| AMSchem published outputs | 100 | 0.752 | 0.795 | 6.83 | 1.41 |

- The supervised GNN doubles S_rel over the grid. Contrastive pretraining with generated negatives does not help: a frozen pretrained encoder is no better than a frozen random one.
- S_orient stays at the level of default orientations: the gate side of a symmetric pair cannot be read from the netlist and must be chosen by the placer.
- The largest gaps are in placement and routing: the oracle row shows what a better use of the same predictions can reach.

### Next steps

`docs/TASKS.md` gives each task in detail: the interface, the steps, the numbers to beat and the commands to check them.

| Member | Task | Next | Done when (Core40) |
|---|---|---|---|
| Asad Ullah Waraich | T6 solver | `schemgen.solver.solve_placement`: CP-SAT on the probabilities of the prediction file (confident relations hard, the rest soft), one axis per group of mirrored pairs, separate row and column pitch, gate side after placement, wirelength and area in the objective | s_rel ≥ 0.60 (now 0.522), symmetry offset ≤ 2.0 (4.49), mirrored pairs ≥ 0.85 (0.36), area ≤ 15 (31.5), valid 100 % |
| Asad Ullah Waraich | T4 router | `schemgen.router.route`: A* Steiner trees on a grid of 10 with bend and crossing costs, mirrored routing of mirrored pairs, rip-up and reroute, labels only as a fallback and for long bias nets; a renderer with real symbols | crossings ≤ 2.5 (4.93), labels ≤ 5 per drawing (9.8), bends ≤ 10 (11.2), valid 100 % |
| Boyu Yang | T3 layered baseline | `layered_placement`: rows along the supply-to-ground path, barycentre ordering in each row, default orientations; netlistsvg and netlist2image as external baselines | valid 100 %, s_rel above the grid (0.271) with fewer labels (21.2) |
| Boyu Yang | T5 rules | the 18 blocks of AMSchem Table I plus BJT pairs, cross-coupled pairs and dividers, matched with networkx `GraphMatcher`; constraints written as a prediction file, so rules and GNN share the solver and router | coverage ≥ 80 % of MOS devices, mirrored-pair precision ≥ 0.8; rows rules, GNN, GNN + rules |
| Yicheng Qian | T1, T2 | `evaluate.py --pairs`; the extra metrics of `evaluate_gnn_core40.py` and a label count moved into `schemgen.evaluate`; pytest for the labels, the oracle drawings and the prediction file; block devices in the training path; METRICS 6 decisions | pytest passes, METRICS v5, symmetry metrics in `evaluate.py` |
| Guangyu Chen | T7, T8 | gate side relative to the partner of a pair, calibration of the probabilities, more data (other gallery sources after a license check, synthetic circuits), a pretext task closer to placement, reruns through T4 and T6 | the final comparison of `docs/TASKS.md` 7 |

## Layout

```
src/schemgen/   the package; schemgen.gnn is the PyTorch part
scripts/        download, conversion, training, drawing and evaluation
docs/           FORMAT.md, METRICS.md, GNN.md, GNN_REPORT.md and the result tables and figures
data/           downloaded and generated data, not in the repository
```
