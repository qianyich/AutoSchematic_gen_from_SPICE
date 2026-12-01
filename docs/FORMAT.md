# Data formats

This file defines the two data structures that all tasks share.

1. The **circuit graph** is the output of the netlist reader (T1).
2. The **schematic** is the output of placement and routing (T3 to T6). The checker and the metrics (T2) read it.

Status: draft v1.

## 1. Circuit graph

Module: `schemgen.circuit`. Reader and writer: `schemgen.spice`. Reader of Spectre netlists: `schemgen.spectre`.

### 1.1 Objects

```
Netlist
  cells    dict[str, Cell]    cells in file order, the top cell is last
  top      str                name of the top cell
  globals  list[str]          nets declared with .global
  models   dict[str, Model]   .model lines

Cell
  name      str
  ports     list[str]         port nets in .subckt order
  params    dict[str, str]    defaults after "params:" (parametric macro), else empty
  elements  list[Device | Coupling]   body lines in file order
  comment   str | None        comment line directly above the .subckt line, without "* "

Device
  name    str               instance name as written, for example "XM1", "R1", "k1"
  kind    str               see 1.2
  pins    dict[str, str]    pin name -> net name, in netlist order
  model   str | None        master, model, or child cell name
  params  dict[str, str]    raw strings, in netlist order

Coupling                    a K line. It is not a device and has no pins.
  name       str
  inductors  tuple[str, str]   two inductors of the same cell
  value      str

Model
  name    str
  type    str               for example "D", "SW"
  params  dict[str, str]
```

`Cell.devices` returns the `Device` objects of `elements`.
`Cell.couplings` returns the `Coupling` objects.
`Cell.is_parametric` is true for a cell with `params`.
`Cell.nets()` returns `dict[net, list[(device name, pin name)]]`. Ports come first, then nets in order of first use. A port with no pin is kept with an empty list.

The pair (device, pin) is the node that makes the graph pin-aware. One device may put several pins on the same net.

### 1.2 Device kinds and pin names

| kind | SPICE line | pins |
|---|---|---|
| `nmos` | `X… d g s b sky130_fd_pr__nfet_01v8 l= w= nf= m=` | `D G S B` |
| `pmos` | `X… d g s b sky130_fd_pr__pfet_01v8 l= w= nf= m=` | `D G S B` |
| `npn` | `X… c b e s sky130_fd_pr__npn_05v5_W1p00L1p00 m=` | `C B E S`, or `C B E` from a Spectre netlist |
| `pnp` | `X… c b e sky130_fd_pr__pnp_05v5_W0p68L0p68 m=` | `C B E` |
| `resistor` | `R… n1 n2 value` | `1 2` |
| `capacitor` | `C… n1 n2 value` | `1 2` |
| `inductor` | `L… n1 n2 value` | `1 2` |
| `diode` | `D… a k model` | `A K` |
| `vsource` | `V… n+ n- DC v [AC mag phase] [SIN(...)]` | `+ -` |
| `isource` | `I… n+ n- DC v [PULSE(...)]` | `+ -` |
| `vcvs` | `E… n+ n- c+ c- value` | `+ - C+ C-` |
| `vccs` | `G… n+ n- c+ c- value` | `+ - C+ C-` |
| `switch` | `S… n1 n2 c+ c- model` | `1 2 C+ C-` |
| `bsource` | `B… n+ n- V={expr}` | `+ -` |
| `subckt` | `X… nets… cell [k=v …]` | port names of the cell |
| `block` | Spectre only: `U1 (n1 … nk) opamp` | `1 … k` |

A `block` is a device whose master has no definition, such as an op-amp. Its symbol is a box. `model` is its master.

Rules of the SPICE reader (`read_spice`). The Spectre reader has its own rules (1.4).

- The first letter of a line selects the element. It is read without regard to case.
- An `X` line is classified by its master, not by its name. The master is the last token without `=`.
- A master that is defined by a `.subckt` in the same file gives kind `subckt`. `model` is the cell name. The pin names are the port names of that cell.
- A master that is not defined in the file must be one of the four sky130 masters above. Any other master is an error.
- Parameter keys of `params`: MOS `l w nf m`; BJT `m`; R, C, L, E, G `value`; V and I `dc`, optional `ac`, optional `waveform`; `bsource` `V`; a `subckt` call keeps its own `k=v` pairs.
- `ac` holds the magnitude and the phase as one string, for example `50mV 0`. `waveform` holds the whole token, for example `SIN(0 1 1k 0 0 0)`. `V` of a `bsource` holds the expression with its braces.
- Nets that a `bsource` expression reads through `V(...)` are not pins.
- Values are kept as text. `schemgen.values.parse_value` converts a literal such as `1kΩ` or `23fF` to a float. It returns `None` for a brace expression and raises `ValueError` for any other text. Scales are case-sensitive: `f p n u m k Meg`. A unit letter after the scale is ignored.

### 1.3 Names and scope

- Names keep their case. Comparison is case-sensitive.
- Net names and instance names are separate. A net and a device may share a name.
- Net names are local to a cell. Exceptions: `0` and every net in `Netlist.globals`.
- `0`, `GND`, and `VSS` are three different nets.
- A child cell is not expanded. A call is one device of kind `subckt`. Each cell that is not a parametric macro is drawn as its own schematic.

### 1.4 Reader and writer

```python
from schemgen.spice import read_spice, write_spice

netlist = read_spice(text)        # raises SpiceSyntaxError with line_number and line
cell = netlist.top_cell
text2 = write_spice(netlist)      # same text as the Analog Canvas export
```

- The top cell is the last cell of the file. `read_spice(text, top=name)` selects another cell and moves it to the end.
- The reader is strict. A line that it does not know raises `SpiceSyntaxError`. It never guesses. It also rejects a `D` or `S` line whose model has no `.model` line, a `.subckt` with no port, a cell that calls itself directly or through other cells, and a line that does not start in column 0.
- The writer raises `ValueError` for a netlist that cannot be written as SPICE text.

The first target is the SPICE export of the AnalogGenie circuits in the Analog Canvas gallery.
Other formats get their own reader that returns the same `Netlist`.

The second reader reads the Spectre netlists of the AMSchem Core40 benchmark (`netlist.scs`):

```python
from schemgen.spectre import read_spectre

netlist = read_spectre(text)      # raises SpectreSyntaxError, which is a SpiceSyntaxError
```

- A cell is `subckt NAME PORT ...` up to `ends` or `ends NAME`. There is no dot.
- An instance is `NAME (NODE ...) MASTER`, optionally followed by `KEY=VALUE` tokens. `params` keeps them as written, with their own keys. The rules for parameter keys in 1.2 are for SPICE only.
- Blank lines and lines that start with `//` are skipped. A `//` comment after other text is an error. Lines may be indented.
- A master that is a cell of the same file is an error. The reader does not read calls of cells.
- The master selects the kind, not the first letter of the name: `nmos`, `pmos`, `npn`, `pnp`, `resistor`, `capacitor`, `isource` and `vsource` give the kind of the same name. In Core40 an nmos may be named `Vin`.
- The nodes give the pins in the order of 1.2. The nodes `p n` of a source give the pins `+ -`. An `npn` has 3 or 4 nodes.
- The masters `opamp`, `box` and `resistor2_` give a `block`. Any other master is an error.
- Names keep their case. `Ma_1` and `MA_1` are two devices.
- The top cell is the last cell, as for `read_spice`. There is no writer.

## 2. Schematic

Module: `schemgen.schematic`. A schematic file is JSON.

### 2.1 File

```json
{
  "format": "schemgen-schematic",
  "version": 1,
  "name": "ag-439",
  "source": "analog-canvas",
  "top": "dut",
  "cells": [ { "name": "dut", "ports": [], "devices": [], "markers": [], "wires": [], "labels": [] } ]
}
```

One file belongs to one netlist.

- `name`: the identifier of the netlist. For a gallery entry it is the `id` of its record, for example `ag-439`.
- `source`: `analog-canvas` for a drawing converted by 2.5, `geometry-ir` for a drawing converted by 2.6. Any other string names the generator.
- `top`: the name of the top cell, equal to `Netlist.top`.
- `cells`: one entry for each drawn cell, at most one per cell, in netlist order. An entry draws the cell of the same name. A cell that is not drawn has no entry. A parametric macro (non-empty `Cell.params`) is never drawn.

### 2.2 Coordinates

- `x` grows to the right. `y` grows downward.
- A point is `[x, y]`. Device positions, pin positions, marker positions, wire points and label anchors are integers. An integer is written without a fraction: `300`, not `300.0`. `box` values and `labels[].position` may be any number.
- A schematic is generated when its `source` is neither `analog-canvas` nor `geometry-ir`. In a generated schematic the integers above are multiples of 10.
- The origin is arbitrary. Coordinates may be negative.
- All stored coordinates are absolute. A reader needs no symbol library.

### 2.3 Cell

```json
{
  "name": "dut",
  "ports": [ { "name": "VSS", "direction": null }, { "name": "VIN", "direction": "input" } ],
  "devices": [
    {
      "name": "XM1",
      "kind": "nmos",
      "position": [300, 170],
      "rotation": 0,
      "mirror": false,
      "box": [280, 150, 310.6, 190],
      "pins": [
        { "name": "D", "net": "VOUT", "position": [310, 150] },
        { "name": "G", "net": "VIN",  "position": [280, 170] },
        { "name": "S", "net": "VSS",  "position": [310, 190] },
        { "name": "B", "net": "VSS",  "position": null }
      ]
    }
  ],
  "markers": [
    { "kind": "ground", "net": "VSS", "position": [310, 190], "rotation": 0, "mirror": false, "box": [300, 190, 320, 204] },
    { "kind": "port", "net": "VIN", "position": [240, 170], "rotation": 0, "mirror": false, "box": [220, 164, 240, 176] }
  ],
  "wires": [
    { "net": "VIN", "points": [[240, 170], [280, 170]] }
  ],
  "labels": [
    { "net": "VOUT", "anchor": [310, 150], "position": [316, 144] }
  ]
}
```

Fields:

- `ports`: all ports of the netlist cell, in netlist order, drawn or not. A port needs no marker and no drawn pin. `direction` is `input`, `output`, `inout`, or `null`. `null` means unknown.
- `devices[].name`: the instance name of the netlist. It joins the schematic to the circuit graph. Each `Device` of the cell appears exactly once in `devices`. Its `kind`, pin names, pin order and `net` values equal those of the `Device` with the same `name`.
- `devices[].kind`: a kind of section 1.2.
- `devices[].position`: the origin of the symbol.
- `devices[].rotation`: 0, 90, 180, or 270. Clockwise on the screen.
- `devices[].mirror`: `true` flips the symbol left to right. The flip is applied after the rotation.
- `devices[].box`: `[xmin, ymin, xmax, ymax]`. The bounding box of the drawn symbol body and its drawn pins.
- `devices[].pins`: every pin of the netlist device, in the order of the circuit graph. `net` is always given. `position` is `null` for a pin that is not drawn. Only these pins may be `null`: `B` of `nmos` and `pmos`, `S` of `npn`, `C+` and `C-` of `vcvs`, `vccs` and `switch`, and a pin of a `subckt` or `block` device that its symbol does not show. A pin that a wire ends on has a position, also when the symbol hides it.
- `markers`: drawn symbols that are not devices. `kind` is `ground`, `supply`, or `port`. A marker has one pin. `position` is the point of that pin. The origin of a marker is its pin. `rotation`, `mirror` and `box` are as for a device. The `net` of a `port` marker is a port of the cell. Its direction is `ports[].direction` of that port.
- `wires[].points`: a polyline with at least two points. Consecutive points differ. Segments may have any direction. A net may be cut into wires at any point. The cut has no meaning.
- `labels`: net names written on the drawing. `anchor` is a point on a wire or a pin of that net. `position` is where the text is drawn. It may be `null`.
- The `net` of a marker, wire or label is a net of the netlist cell: a key of `Cell.nets()`.
- The order of `devices`, `markers`, `wires` and `labels` has no meaning.

The file stores no local coordinates and defines no symbols. The mapping below only defines `position`, `rotation` and `mirror`. A writer applies it to the points of the symbol it uses and stores the results in `pins[].position` and `box`.

```
rotate by 90 degrees:   (x, y) -> (-y, x)        repeat rotation / 90 times
mirror:                 (x, y) -> (-x, y)        only if mirror is true
translate:              (x, y) -> (x + position.x, y + position.y)
```

### 2.4 Connectivity rules

These rules define which nets a drawing shows. The checker (T2) applies them.

1. Connection points are the positions of drawn pins (device pins and marker pins) and the two end points of each wire. A wire connects its two end points. Every other point of a wire, bends included, is its inside and is not a connection point. The two end points are never inside, even where the wire passes over them again.
2. Connection points with equal coordinates are connected.
3. Nothing else connects. Two wires that cross are not connected. A T connection is three wire ends at one point. A connection point on the inside of a wire is an error.
4. A marker gives its net name to its point. A label gives its net name to every wire and every drawn pin that its anchor lies on. The anchor may lie anywhere on a wire, also on its inside. A label whose anchor lies on no wire and no drawn pin is an error. Points that carry the same net name are connected.
5. A pin with `position` `null` is connected only through its `net` field. It joins the net to which a marker or label gives that name. Else the hidden bulk of an `nmos` or `pmos` joins the source of its device when the source has the same `net` field, as a three-pin MOS symbol shows it. Else the pin is on a net of its own with that name.

Rules 1 to 4 put every drawn device pin, marker, wire and label into one derived net. A label with an error belongs to no derived net.
A cell is consistent when any two of these objects are in the same derived net exactly when their `net` fields are equal.
Apart from rule 5, the `net` fields never connect anything. A net drawn in one piece needs no marker and no label. A net drawn in several pieces needs a marker or a label on each piece.
A file is consistent when every cell is.

A file without errors is valid. A valid file need not be consistent: a placement without wires is valid and not consistent.

### 2.5 Conversion from Analog Canvas

`schemgen.analog_canvas` converts a gallery project file into this format. `scripts/convert_analog_canvas.py` converts every downloaded project.
Geometry comes from the project file. Device identity and pin nets come from the SPICE export of the same entry.

- An instance joins the `Device` with its name. The export puts the SPICE letter of the kind in front of a name that does not start with it: `M1` becomes `XM1`, `Q1` becomes `XQ1`, battery `B1` becomes `VB1`.
- Names of the project file are compared with SPICE names as the export writes them: without regard to case, a Greek letter spelled out (`φ1` is `phi1`), and each of `< > [ ]` replaced by `_`.
- A wire, marker or label takes the SPICE net of a device pin in the same net of the project file (pieces joined by routes, contacts, unrouted links and equal names). A net without a device pin takes the name of the one port of the cell that equals one of its drawn names. Any other case is an error.
- `ground` becomes a `ground` marker, `vdd-port` a `supply` marker, `port` and `port-filled` a `port` marker. A power rail becomes wires and one label at its end. Instance labels and free text are not converted.
- A label on a wire is anchored at the stored fraction `t` of its segment, rounded to integers. The rounded point must lie on the segment. A free-floating net label is anchored at a pin or wire point of the piece that its net id names.
- `labels[].position` is the text position that the project file stores.
- Mirror `horizontal` becomes `mirror` `true`. `vertical` becomes `rotation` + 180 with `mirror` `true`. `both` becomes `rotation` + 180 with `mirror` `false`.
- `ports[].direction` is the direction of the project terminal of the same name. `passive` and a port without a terminal become `null`. Terminals of one name must have one direction.
- The `box` of an inductor is the box of the control points of its curves. It is at most 1 unit larger than the drawn curve.

### 2.6 Conversion from GeometryIR

`schemgen.geometry_ir` converts a GeometryIR drawing into this format. GeometryIR is the JSON drawing format of AMSchem. Each case of the AMSchem Core40 benchmark has its reference drawing in this format, and AMSchem publishes its own drawings in it. The two kinds of files differ in a few fields, which the rules below name. `scripts/convert_core40.py` converts every case.
Geometry comes from the GeometryIR file. Device kinds, pin names and nets come from the netlist of the same case (1.4).

- Every coordinate is multiplied by 1000. The result must be an integer. Core40 coordinates have at most three decimals, so equal points stay equal.
- An instance whose kind is `gnd` or `vdd`, or starts with `signal_port_`, is a symbol. Every other instance is a device. Its `instance_id` is the netlist name. Its `name` is only the text on the drawing.
- A reference gives each device `electrical.order`. The n-th node of the netlist device is the n-th terminal of `order`. A node after the end of `order` is not drawn, for example the implicit bulk of a MOS.
- An AMSchem output has no `electrical` field. The names of the terminals give the pins: `drain`, `gate`, `source` and `body` are D, G, S and B. `collector`, `base`, `emitter` and `substrate` are C, B, E and S. `conn0` or `p` is pin 1 and `conn1` or `n` is pin 2. `positive` and `negative` are + and -. `connK` of a block is pin K + 1. A pin without a terminal is not drawn.
- The pin takes the point of its terminal. The `net` of a terminal must be the net of the pin.
- `position` is the top left corner of `bbox`. `box` is `bbox` together with the drawn pins. `rotation` and `mirror` are copied. They follow the symbols of GeometryIR, which this format does not define. Only the pin points tell the orientation of a converted device.
- A `gnd` instance becomes a `ground` marker, or a `supply` marker when its template is `vdd`. A `vdd` instance becomes a `supply` marker. An instance whose kind starts with `signal_port_` becomes a `port` marker when its net is a port of the cell, else a label. The point of its one terminal is the marker point or the label anchor.
- Each segment becomes a wire with two points. A segment of length zero is left out.
- A hop is a crossing that GeometryIR draws as a small arc. The arc is a chain of at least three diagonal segments of one net, each at most 30 units long on each axis. The chain passes only through points where exactly two segment ends meet and no pin, marker or label anchor lies. The chord is the straight segment between the two ends of the chain. A chain is a hop when all of these hold:
  - It is at most 30 units wide and high, and its other points lie strictly on one side of the chord.
  - The chord is horizontal or vertical. Or the chord is diagonal and parallel to the one other segment at each end, so that the arc interrupts a straight diagonal wire.
  - The chord crosses a wire of another net in the middle half of the chord, and the arc touches or crosses that wire.
  - No pin, marker, label anchor or end of another segment lies on the arc or on the chord, except at the two ends of the chain.

  A hop becomes its chord. A hop in a diagonal wire makes that whole wire one straight segment. The Core40 references have 15 hops, arcs of 6 to 10 segments. One of them is in a diagonal wire.
- A wire is cut at every pin, marker point and wire end of its own net that lies on its inside. So a T connection of GeometryIR is a T connection of 2.4.
- Each net label becomes a label of its net. Its text is at `x` and `y`, or at the centre of its `bbox` when it has no `x` and `y`. That point becomes `labels[].position`. In the AMSchem outputs the text stands beside the wire, so the anchor is the point of the net nearest to the text: a drawn pin, a marker point, a wire end, or the foot of the perpendicular on a horizontal or vertical wire. A label of a net that is not drawn keeps its text as anchor, which 2.4 reports as an error. Text annotations are not converted.
- `ports` are the ports of the cell. The directions come from `subckt_ports`: `in`, `out` and `inout`. An entry of `subckt_ports` may also be only the name of a port, as in the AMSchem outputs. Its direction is then null.

All 40 Core40 references convert to valid files. Five of them are not consistent. Four name a net that is drawn in several pieces only by free text, such as `Vb1` for the net `VB1`. `diso_hard_01` draws two `VDD` stubs that end in supply bars, which GeometryIR does not store as `vdd` instances.
All 40 published AMSchem outputs convert to valid and consistent files. Their 379 labels stand 10 to 125 units from their nets, 20 in the median.
