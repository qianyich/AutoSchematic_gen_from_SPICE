# schemgen

Code for the EECE7398 final project (team 5): automatic schematic generation from SPICE netlists.

This repository holds the shared data structures, the netlist reader (T1), and the connectivity checker (T2).
The placement, routing and learning tasks (T3 to T8) build on them.

## Status

| Part | Module | Status |
|---|---|---|
| Circuit graph and SPICE reader (T1) | `schemgen.circuit`, `schemgen.spice`, `schemgen.values` | Done. Reads all 2,202 AnalogGenie netlists of the Analog Canvas gallery. |
| Schematic file format | `schemgen.schematic` | Done. |
| Connectivity rules (T2) | `schemgen.connectivity` | Done. |
| Analog Canvas converter | `schemgen.analog_canvas` | Done. Converts all downloaded gallery drawings. |
| Netlist extraction and comparison (T2) | `schemgen.compare` | Not in the repository yet. |
| Layout metrics and evaluation (T2) | `schemgen.metrics`, `schemgen.evaluate` | Not in the repository yet. |

## Documents

- `docs/FORMAT.md`: the circuit graph and the schematic file format. Read it before you write a placer, a router or a renderer.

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

The data comes from the [Analog Canvas](https://analog-canvas.tokenzhang.com) gallery.
The gallery allows bulk download. The AnalogGenie circuits keep their MIT license.
The `data/` folder is not part of the repository.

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
- `projects` downloads the drawn schematics. `--sample 120` takes 120 entries spread over the circuit size (about 13 MB). `--ids` takes the named entries. The example below uses ag-100. `--all` takes all 2,202 entries.
- `convert_analog_canvas.py` turns the downloaded drawings into schematic files under `data/schematics/analoggenie/`.

These steps give the data that we use: 122 projects with 163 drawn cells.

## Example

The example reads the netlist of the gallery entry ag-100 and checks its drawing.
The second part needs the converted drawings of the Data section.

```python
from schemgen.connectivity import check_schematic
from schemgen.schematic import load_schematic
from schemgen.spice import read_spice

text = """
.subckt dut VDD VSS IOUT1
XM1 IOUT1 net0 VSS VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
R1 VDD net0 1k
R2 net0 VSS 1k
.ends dut
"""
netlist = read_spice(text)
for device in netlist.top_cell.devices:
    print(device.name, device.kind, device.pins)
# XM1 nmos {'D': 'IOUT1', 'G': 'net0', 'S': 'VSS', 'B': 'VSS'}
# R1 resistor {'1': 'VDD', '2': 'net0'}
# R2 resistor {'1': 'net0', '2': 'VSS'}

schematic = load_schematic("data/schematics/analoggenie/ag-100.json")
errors, inconsistencies = check_schematic(schematic, netlist)
print(errors, inconsistencies)
# [] []
```

## Layout

```
src/schemgen/   the package
scripts/        download and conversion
docs/           FORMAT.md
data/           downloaded and generated data, not in the repository
```
