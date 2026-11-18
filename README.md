# schemgen

Code for the EECE7398 final project (team 5): automatic schematic generation from SPICE netlists.

This repository holds the netlist readers (T1), the schematic file format, and the checker and metrics (T2).
The placement, routing and learning tasks (T3 to T8) build on them.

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

## Documents

- `docs/FORMAT.md`: the circuit graph and the schematic file format. Read it before you write a placer, a router or a renderer.
- `docs/METRICS.md`: what the checker tests and how each metric is computed. Section 7 defines the AMSchem scores.

## Setup

Python 3.10 or newer. The package has no dependencies.
Run every command from the project folder.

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

## Layout

```
src/schemgen/   the package
scripts/        download, conversion and evaluation
docs/           FORMAT.md and METRICS.md
data/           downloaded and generated data, not in the repository
```
