# schemgen

schemgen draws the schematic of an analog circuit from its SPICE or Spectre netlist.
A placement GNN predicts the orientation of each device and the relative position of each device pair.
A CP-SAT solver turns these predictions into device positions, a grid router draws the wires, and a renderer writes an SVG picture.
A checker and a set of metrics score every drawing. They include the scores of AMSchem, so our drawings can be compared with AMSchem on its Core40 benchmark.

EECE7398 final project, team 5: Guangyu Chen, Yicheng Qian, Asad Ullah Waraich and Boyu Yang.

## Pipeline

```
netlist (SPICE or Spectre)
  --(reader)---------> circuit graph: devices, pins and nets
  --(placement GNN)--> prediction file: an orientation for each device, a relation for each device pair
  --(CP-SAT solver)--> device positions
  --(grid router)----> wires, supply and ground markers, port markers
  --> schematic file (JSON)
        --(checker and metrics)--> errors, layout metrics, AMSchem scores
        --(renderer)-------------> SVG picture
```

| Step | Module | Document |
|---|---|---|
| Netlist readers and circuit graph | `schemgen.spice`, `schemgen.spectre`, `schemgen.circuit` | [FORMAT](docs/FORMAT.md) 1 |
| Schematic file | `schemgen.schematic` | [FORMAT](docs/FORMAT.md) 2 |
| Placement GNN | `schemgen.gnn_data`, `schemgen.gnn` | [GNN](docs/GNN.md), [GNN_REPORT](docs/GNN_REPORT.md) |
| CP-SAT solver | `schemgen.solver` | [SOLVER](docs/SOLVER.md) |
| Grid router | `schemgen.router` | [ROUTER](docs/ROUTER.md) |
| Renderer | `schemgen.render` | |
| Checker and layout metrics | `schemgen.connectivity`, `schemgen.compare`, `schemgen.metrics`, `schemgen.evaluate` | [METRICS](docs/METRICS.md) 1 to 4 |
| AMSchem scores | `schemgen.agreement` | [METRICS](docs/METRICS.md) 7 |
| Converters of human drawings | `schemgen.analog_canvas`, `schemgen.geometry_ir`, `schemgen.core40` | [FORMAT](docs/FORMAT.md) 2.5 and 2.6 |

- The GNN never sees coordinates. For each device it predicts one of 16 orientations. For each device pair it predicts where one device sits relative to the other (left, right, above, below, same row, same column) and whether the pair is mirrored.
- The solver reads each probability as a constraint with a confidence. The settings of the solver and the router are in `configs/layout.json`.
- Every drawing is stored in one schematic file format: JSON with absolute integer points. The human drawings of the gallery and of Core40 and the AMSchem outputs are converted to the same format, so one checker and one scorer read all of them.

Two baselines without learning use the same router. `--mode grid` puts the devices on a square grid in netlist order. `--mode layered` uses the layered placement of `schemgen.layered_layout`.
`schemgen.simple_layout` holds the device symbols. It also holds the first placer and router of the project, a simple one that the GNN experiments of [GNN_REPORT](docs/GNN_REPORT.md) use.

## Results on Core40

AMSchem Core40 has 40 analog circuits, each with a human reference drawing.
The table compares our pipeline with the published AMSchem outputs on all 40 circuits. The same code scores both ([METRICS](docs/METRICS.md) 7).
Our drawings come from the checkpoint `supervised_balanced_s1` and the settings of `configs/layout.json`.

| Metric | Better | Ours | AMSchem |
|---|---|---|---|
| Valid drawings | higher | 40 / 40 | 40 / 40 |
| Drawings that show the same circuit as the netlist | higher | 40 / 40 | 40 / 40 |
| S_cross | higher | 0.500 | 0.483 |
| S_bend | higher | 0.504 | 0.644 |
| S_rel | higher | 0.576 | 0.752 |
| S_orient | higher | 0.672 | 0.795 |
| Crossings per drawing | lower | 5.53 | 6.83 |
| Bends per drawing | lower | 26.6 | 20.2 |
| Net pieces joined only by a label | lower | 0 | 0 |
| Symmetry offset, in device heights (31 cases) | lower | 1.13 | 1.41 |
| Share of the reference's mirrored pairs drawn mirrored (31 cases) | higher | 0.85 | 0.72 |
| Area per device, in squared device heights | lower | 7.5 | 13.0 |

- S_cross and S_bend compare the numbers of crossings and bends with those of the reference. S_rel compares the relation of each device pair, and S_orient the orientation of each device. An invalid drawing scores 0.
- The same-circuit row reads the netlist back from the wires, labels and markers of each drawing and compares it with the input netlist ([METRICS](docs/METRICS.md) 2). 33 of the 40 references pass this check. `final_evaluate.py` reports it as `exact_connectivity`. `core40_levels.py` does not report it.
- Our drawings agree less with the references than the AMSchem outputs: S_rel, S_orient and S_bend are lower.
- Compared with AMSchem, our drawings have fewer crossings, better symmetry and a smaller area.
- The symmetry rows use the 31 cases whose reference has a mirrored pair.
- 16 of the 40 solves stop at the CP-SAT time limit, so a new run can change these drawings a little.

`scripts/core40_levels.py` makes this table (section [Run on Core40](#run-on-core40)).

## Setup

The tested Python is 3.11. The readers, the schematic file, the router, the renderer and the checker use only the standard library and run on Python 3.10+. The solver needs OR-Tools, and the GNN needs PyTorch. Run all commands from the project folder.

```bash
python3.11 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -e ".[solver,gnn,dev]"
```

`pip install -e .` installs the core alone. [INSTALLATION](docs/INSTALLATION.md) gives the exact tested versions, the CPU build of PyTorch and the test command.

The pipeline needs the trained checkpoint `supervised_balanced_s1`. It is in the Hugging Face model repository [`GvineQQ/schemgen-placement-gnn`](https://huggingface.co/GvineQQ/schemgen-placement-gnn), with the other runs of [GNN_REPORT](docs/GNN_REPORT.md).

```bash
mkdir -p data/runs/supervised_balanced_s1
```

```bash
curl -L -o data/runs/supervised_balanced_s1/best.pt https://huggingface.co/GvineQQ/schemgen-placement-gnn/resolve/main/runs/supervised_balanced_s1/best.pt
```

Its SHA-256 is `47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133`.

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
python scripts/fetch_analog_canvas.py projects --all
```

```bash
python scripts/convert_analog_canvas.py
```

- `index` lists the 2,202 AnalogGenie entries of the gallery.
- `netlists` downloads the SPICE export of every entry (about 5 MB).
- `projects` downloads the drawn schematics. `--all` takes all 2,202 entries (about 240 MB). `--sample 120` takes 120 entries spread over the circuit size, and `--ids` takes the named entries.
- `convert_analog_canvas.py` turns the downloaded drawings into schematic files under `data/schematics/analoggenie/`.

The Hugging Face dataset [`GvineQQ/schemgen-gnn-data`](https://huggingface.co/datasets/GvineQQ/schemgen-gnn-data) holds the GNN training and validation sets, the converted gallery drawings and the gallery netlists.
No gallery cell in the training data is isomorphic to a Core40 circuit.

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
- `convert_core40.py` turns the 40 reference drawings into schematic files under `data/schematics/core40/`. It prints `40 drawings converted, 40 valid, 35 consistent`. [FORMAT](docs/FORMAT.md) 2.6 explains the 5 inconsistent ones.

AMSchem also publishes its own drawing of each case (about 0.9 MB in all). They are the AMSchem column of the results.

```bash
for case in data/amschem/core40/cases/*/*; do c=${case#data/amschem/core40/cases/}; mkdir -p data/amschem/core40-amschem/cases/$c; curl -sS --fail -o data/amschem/core40-amschem/cases/$c/prediction.geometry.ir.json https://www.amschem.com/benchmark/core40/predictions/accepted-20261113-v6/$c/prediction.geometry.ir.json; done
```

```bash
python scripts/convert_core40.py --bench data/amschem/core40 --drawings data/amschem/core40-amschem --file prediction.geometry.ir.json --out data/schematics/core40-amschem
```

The second command prints `40 drawings converted, 40 valid, 40 consistent`.

## Run on Core40

These commands need the data and the checkpoint.

```bash
python scripts/build_gnn_dataset.py
```

```bash
python scripts/train_gnn.py predict --ckpt data/runs/supervised_balanced_s1/best.pt --out data/runs/supervised_balanced_s1/pred_core40.json
```

```bash
python scripts/generate_core40.py --predictions data/runs/supervised_balanced_s1/pred_core40.json --placer solver --router grid --config configs/layout.json --out data/schematics/pipeline
```

```bash
python scripts/evaluate_gnn_core40.py --schematics data/schematics/pipeline --out data/results/pipeline.csv --summary data/results/pipeline.json
```

```bash
python scripts/render_svg.py data/schematics/pipeline --out data/figures/pipeline
```

```bash
python scripts/core40_levels.py --predictions data/runs/supervised_balanced_s1/pred_core40.json --out data/report/core40 --extra amschem=data/schematics/core40-amschem
```

- `build_gnn_dataset.py` writes the graphs and labels of the gallery cells and of the 40 Core40 cases to `data/gnn/`.
- `train_gnn.py predict` writes the predictions for the 40 cases.
- `generate_core40.py` draws the 40 cases with the pipeline. Without `--placer solver --router grid` it uses the simple placer and router. `--mode grid --router grid` and `--mode layered --router grid` draw the baselines. `--mode oracle` uses the labels of the references instead of predictions.
- `evaluate_gnn_core40.py` gives the AMSchem scores and the layout metrics of every case, and the means per tier.
- `render_svg.py` draws each schematic file as an SVG picture. `--compare NAME=FOLDER ...` draws several sources side by side.
- `core40_levels.py` draws the 40 cases with the pipeline (folder `level2`) and with the simple placer and router (folder `level1`). It scores both and every `--extra` source, and writes `summary.md` and a page with all drawings side by side.

`final_evaluate.py` compares the pipeline with the grid and layered layouts on the same 40 cases. It also gives paired differences with bootstrap intervals over circuit families.

```bash
python scripts/final_evaluate.py --manifest runs/final_evaluator_preparation/dataset_manifests/core40.json --out data/report/final_core40
```

- The manifest lists the cases and names the records and predictions that the steps above write. `--records` and `--predictions` replace these files.
- The output folder must not exist yet. It gets a folder of drawings for each case, CSV tables and `REPORT.md`.
- `execution_manifest.json` records the Git commit and the SHA-256 of the config and of every input.

## Train the GNN

```bash
python scripts/train_gnn.py supervised --out data/runs/supervised_balanced_s0 --loss balanced --seed 0
```

```bash
bash scripts/run_gnn_experiments.sh 0
```

```bash
python scripts/summarize_gnn_runs.py
```

- `train_gnn.py` has three commands: `supervised` (`--loss plain|balanced`, `--init` a pretrained encoder, `--freeze-encoder`), `pretrain` (contrastive, `--negatives generated|inbatch`) and `predict`.
- `run_gnn_experiments.sh SEED` trains every configuration of [GNN](docs/GNN.md) 9 for one seed, then draws and scores Core40 with the simple placer and router. `TORCH_PY` and `DATA_PY` select the Python for training and for the rest.
- `summarize_gnn_runs.py` writes the tables of `docs/gnn_results.md`.

Supervised training end to end gives the best GNN, with a mean macro-F1 of about 0.73 on held-out gallery cells and 0.60 on Core40. Contrastive pretraining does not help ([GNN_REPORT](docs/GNN_REPORT.md)).

## Check and score drawings

```bash
python scripts/evaluate.py --schematics data/schematics/analoggenie --netlists data/analog_canvas/analoggenie/netlists_spice.jsonl --out data/results/analoggenie_gallery.csv
```

```bash
python scripts/evaluate_core40.py --bench data/amschem/core40 --schematics data/schematics/core40-amschem --out data/results/core40_amschem.csv
```

- `evaluate.py` checks each drawing against its netlist and measures its layout ([METRICS](docs/METRICS.md) 4). It prints one summary line. For the 163 drawings of 122 sampled gallery entries it prints `163 drawings, 163 valid, 163 consistent, 163 same circuit`.
- `evaluate_core40.py` scores a folder of `<case>.json` against the Core40 references, with the scores of [METRICS](docs/METRICS.md) 7. It prints the means per tier in the layout of Table II of the AMSchem paper. For the AMSchem outputs:

```
                Easy  Medium    Hard     All
cases             13      20       7      40
valid (%)      100.0   100.0   100.0   100.0
s_cross       0.6282  0.3884  0.4828  0.4829
s_bend        0.8102  0.5636  0.5675  0.6444
s_rel         0.8216  0.6909  0.7993  0.7523
s_orient      0.8538  0.7655  0.7698  0.7950
```

## Python API

### Read a netlist

| Function | Input | Output |
|---|---|---|
| `schemgen.spice.read_spice(text)` | SPICE text of the Analog Canvas export (`netlists_spice.jsonl`) | `Netlist` |
| `schemgen.spectre.read_spectre(text)` | Spectre text of a Core40 `netlist.scs` | `Netlist` |
| `schemgen.spice.write_spice(netlist)` | `Netlist` read by `read_spice` | the same SPICE text |

A `Netlist` holds cells. `netlist.top_cell` is the cell to draw:

- `cell.ports`: the port nets, in order.
- `cell.devices`: each device with `name`, `kind`, `pins` (pin name to net) and `model`.
- `cell.nets()`: each net with its (device, pin) pairs. This is the pin-aware graph.

[FORMAT](docs/FORMAT.md) 1.2 lists the kinds and their pin names. A reader raises `SpiceSyntaxError` (or `SpectreSyntaxError`) with the line number for a line that it does not know.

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

### Write a schematic file

A generator builds a `Schematic` from the classes of `schemgen.schematic` and saves it with `save_schematic`. [FORMAT](docs/FORMAT.md) 2 defines every field. The rules that matter most:

- Keep the device names of the netlist. All checks join a drawing to its netlist by name.
- Give every pin its net and its point. Only the bulk of a MOS and a few other pins may have no point ([FORMAT](docs/FORMAT.md) 2.3).
- Use integer points on a grid of 10, and give the file a `source` that names the generator.
- Join the pins of a net with wires, or name each piece of the net with a marker or a label ([FORMAT](docs/FORMAT.md) 2.4).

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

### Check and measure a drawing

| Function | Input | Output |
|---|---|---|
| `schemgen.connectivity.check_schematic(schematic, netlist)` | `Schematic`, `Netlist` | `(errors, inconsistencies)`: two lists of messages. Both are empty for a correct drawing. |
| `schemgen.compare.same_circuit(extract_cell(drawing), cell)` | `Drawing`, netlist `Cell` | `True` when the drawing shows the circuit of the cell |
| `schemgen.metrics.layout_metrics(drawing)` | `Drawing` | dict: `overlaps`, `wire_device_hits`, `crossings`, `wire_overlaps`, `bends`, `wirelength`, `width`, `height`, `area`, counts, `signal_flow` |
| `schemgen.evaluate.evaluate_schematic(schematic, netlist)` | `Schematic`, `Netlist` | one row per drawn cell: the checks and the metrics |

### Score a drawing against a Core40 reference

| Function | Input | Output |
|---|---|---|
| `schemgen.core40.list_cases(bench)` | folder of the unpacked benchmark | the 40 cases. `case.netlist()` gives the `Netlist`, and `case.drawing(netlist)` the reference `Schematic`. |
| `schemgen.geometry_ir.convert_geometry_ir(ir, netlist, name)` | a GeometryIR drawing (dict), its `Netlist`, the case id | `Schematic` |
| `schemgen.agreement.check_validity(schematic, netlist)` | a `Schematic`, its `Netlist` | the reasons why it is not valid, `[]` for a valid drawing |
| `schemgen.agreement.score_case(output, reference, netlist, case)` | a `Schematic` (or `None`), the reference, `Netlist`, case id | `(row, problems)`. The row has `valid`, `s_cross`, `s_bend`, `s_rel`, `s_orient` and the counts behind them. |
| `schemgen.agreement.summarize(rows)` | rows of `score_case` | the means per tier (Easy, Medium, Hard, All) |

To score another generator on Core40, write one file `<case>.json` per case and run `evaluate_core40.py` on the folder:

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

## Scripts

| Script | What it does |
|---|---|
| `fetch_analog_canvas.py` | downloads the gallery index, netlists and drawings |
| `convert_analog_canvas.py` | converts the gallery drawings into schematic files |
| `convert_core40.py` | converts the Core40 references, or other GeometryIR drawings such as the AMSchem outputs |
| `build_gnn_dataset.py` | writes the graphs and labels of the GNN dataset |
| `train_gnn.py` | trains, pretrains and runs the GNN |
| `run_gnn_experiments.sh`, `summarize_gnn_runs.py` | run every GNN configuration of one seed, and write the tables of `docs/gnn_results.md` |
| `generate_core40.py` | draws the 40 Core40 cases with the pipeline, the simple placer and router, or a baseline |
| `core40_levels.py` | draws Core40 with the pipeline and with the simple placer and router, scores both and writes a comparison page |
| `tune_solver.py` | scores solver and router settings on the validation cells, never on Core40 |
| `render_svg.py` | draws schematic files as SVG pictures with circuit symbols |
| `render_schematic_svg.py` | draws a schematic file as boxes and lines, for the figures of `docs/GNN_REPORT.md` |
| `evaluate.py` | checks drawings against their netlists and measures their layout |
| `evaluate_core40.py` | scores drawings against the Core40 references |
| `evaluate_gnn_core40.py` | scores Core40 drawings and adds the layout metrics, symmetry and signal flow |
| `audit_h3v3_predictions.py`, `diagnose_layout_bottlenecks.py` | the diagnostics behind two reports in `runs/` |
| `final_evaluate.py` | compares the pipeline with the grid and layered layouts on the cases of a manifest in `runs/final_evaluator_preparation/dataset_manifests/` and adds paired statistics |

## Documents

- [FORMAT](docs/FORMAT.md): the circuit graph and the schematic file format.
- [METRICS](docs/METRICS.md): what the checker tests and how each metric is computed. Section 7 defines the AMSchem scores.
- [GNN](docs/GNN.md): the placement GNN: inputs, labels, model, training and the prediction file.
- [GNN_REPORT](docs/GNN_REPORT.md): the GNN experiments and their results. The tables are in `docs/gnn_results.md`.
- [SOLVER](docs/SOLVER.md) and [ROUTER](docs/ROUTER.md): the CP-SAT solver and the grid router, with their settings and Core40 results.
- [INSTALLATION](docs/INSTALLATION.md): the tested versions, the checkpoint and the test command.

## Repository layout

```
src/schemgen/   the package. schemgen.gnn is the PyTorch part.
scripts/        download, conversion, training, drawing and scoring
configs/        layout.json: the settings of the solver and the router
docs/           formats, metrics, GNN, solver and router, with results and figures
runs/           reports of the experiments on the pipeline, and the case lists of final_evaluate.py
tests/          pytest tests
constraints/    the package versions of the tested environment
data/           downloaded and generated data, not in the repository
```
