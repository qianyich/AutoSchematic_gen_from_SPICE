# Checker and metrics (T2)

This file defines what the connectivity checker tests and how each layout metric is computed.
All inputs are the objects of `docs/FORMAT.md`: a `Drawing` (one cell of a schematic file) and a `Cell` (the same cell of the netlist).

Status: draft v4. Section 6 lists the choices that the team still has to make. Section 7 scores a drawing against a reference drawing, as the AMSchem paper does.

## 1. Connectivity check

Module: `schemgen.connectivity`.

```python
errors, inconsistencies = check_schematic(schematic, netlist)
```

A schematic passes when both lists are empty.

- `errors`: the file is not valid (FORMAT 2.1 to 2.3), or a rule of FORMAT 2.4 names an error. With a netlist, a valid drawing has the devices and ports of its netlist cell, with the same kinds, pin names, pin order and pin nets.
- `inconsistencies`: the wires, markers and labels do not connect the drawn pins as the `net` fields say (FORMAT 2.4).

The check uses geometry. A wrong or missing wire is found even when every `net` field is right.

The rules of FORMAT 2.4 need names and `net` fields that are strings, points that are integers, and wires with two points or more.
They are applied to every drawing that has these, also to a drawing with another error, such as a box that misses a pin.
`check_drawing(drawing)` applies them to one drawing.

## 2. Netlist extraction and comparison

Module: `schemgen.compare`.

```python
extracted = extract_cell(drawing)          # a Cell built from the geometry
problems = compare_cells(extracted, cell)  # list[str], empty when both show the same circuit
same = same_circuit(extracted, cell)       # True when problems is empty
```

`extract_cell` builds a `Cell` from a drawing. It takes no name from the `net` fields of drawn pins and wires, and these fields never connect two drawn pins. It reads the fields of drawn pins so that each name `netN` is new, and to tie a hidden bulk to its source (below).

- Devices: the devices of the drawing, with their names, kinds and pin names. `model` and `params` are empty, because a schematic does not store them.
- Nets of drawn pins: the derived nets of FORMAT 2.4, rules 1 to 4.
- Net names: a derived net takes the name that its markers and labels give it. A derived net with several names takes the first of them in Python `sorted` order. Such a net is a short, and `check_schematic` reports it. A derived net without a name is called `netN`, with the smallest `N` such that `netN` is not a port and not the `net` field of any pin, marker, wire or label of the drawing.
- A pin with `position` `null` joins the net named by its `net` field: the derived net to which a marker or label gives that name. Else the hidden bulk of an `nmos` or `pmos` joins the net of the drawn source of its device, if the source has the same `net` field, as a three-pin MOS symbol shows it. Else the hidden pin starts a net with that name. Two hidden pins of one field share it only when both reach this last step.
- Ports: the names in `ports`, in order.

`compare_cells(a, b)` compares two cells as graphs. A drawing keeps the instance names of the netlist (FORMAT 2.3), so devices are matched by name.

- Both cells have the same device names. Each device has the same kind and the same pin names in the same order.
- The pins are grouped into nets in the same way: two pins share a net in `a` exactly when they share a net in `b`.
- Both cells have the same ports. The net of each port has the same pins in both cells. A port that the drawing does not name therefore fails, even if its wires are right.
- Names of nets that are not ports are not compared. `model`, `params` and `Coupling` lines are not compared.

The checks of nets and ports look only at the devices that both cells hold exactly once. So a missing, extra or repeated device gives one message.

Matching by name is stricter than matching by structure alone. It also finds two devices of one kind that are drawn in each other's place.

## 3. Layout metrics

Module: `schemgen.metrics`. Every metric is a function of one `Drawing`.

```python
values = layout_metrics(drawing, pairs=None)   # dict[str, float | int | None]
```

Terms:

- A **symbol** is a device or a marker. Its box is the `box` field.
- A **segment** is a straight piece of a wire between two points where the wire ends or changes direction. A point inside a straight piece does not split it. A wire that turns back on itself changes direction.
- Two boxes **overlap** when their intersection has positive area. Boxes that only touch do not overlap.
- A point is **strictly inside** a box when it is inside the box and not on its edge.

| Metric | Key | Definition |
|---|---|---|
| Symbol overlaps | `overlaps` | Number of pairs of symbols whose boxes overlap. |
| Wires through devices | `wire_device_hits` | Number of (segment, device) pairs where some point of the segment is strictly inside the device box. |
| Wire crossings | `crossings` | Number of pairs of segments that share exactly one point, where the point is an end of neither segment. |
| Wire overlaps | `wire_overlaps` | Number of pairs of segments that share more than one point. |
| Wire bends | `bends` | Number of points where exactly two segment ends meet, the two segments are not on one line, and no device pin and no marker is at the point. |
| Wirelength | `wirelength` | Sum of the Euclidean lengths of all segments. |
| Width, height | `width`, `height` | Size of the bounding box of all symbol boxes and all wire points. |
| Area | `area` | `width` × `height`. |
| Counts | `devices`, `markers`, `wires`, `segments` | For normalisation. |

Notes:

- The metrics do not change when a writer adds points on a straight piece of a wire, for example one point at each grid step.
- Bends are counted on the drawing, not per wire. A corner counts once, whether it lies inside one wire or where two wires meet. A wire that is cut on a straight line adds no bend.
- A crossing is counted for any two segments, also of the same net.
- A wire that ends on a pin inside the box of its own device is a hit. In the gallery all 14 hits are of this kind: wires to the body pin of a MOS, and wires to block pins that lie inside the block box.
- `wirelength`, `width`, `height` and `area` are rounded to 6 decimals. Box coordinates may be floats, and the rounding removes float noise.
- `width`, `height` and `area` are `None` for a drawing with no symbol and no wire.
- Labels are not part of the bounding box. Their text size is not stored.
- Boxes come from the symbols of the writer. Overlap counts and area are comparable only between drawings that use the same symbols.

### 3.1 Symmetry

```python
offsets = symmetry_offsets(drawing, pairs, reference="position")   # one value per pair
```

`pairs` is a list of `(device name, device name)`. The metric does not find the pairs. They come from the netlist (T3, T5).

The reference point of a device is its `position`, or the centre of its `box` when `reference` is `"box-center"`.
For a pair `(a, b)` with reference points `(xa, ya)` and `(xb, yb)`:

- The axis of the drawing is the median of `(xa + xb) / 2` over all pairs.
- The offset of the pair is `|ya - yb| + |(xa + xb) / 2 - axis|`.
- A pair is mirrored when the two devices have the same `rotation` and different `mirror`.

`layout_metrics(drawing, pairs=...)` adds `symmetry_offset` (the mean offset) and `mirrored_pairs` (the fraction of mirrored pairs).
With an empty list of pairs both are `None`. A name that is no device of the drawing raises `ValueError`.

### 3.2 Signal flow

```python
fraction = signal_flow(drawing, inputs=None, outputs=None)
```

`inputs` and `outputs` are lists of port names. When they are not given, they are the ports with `direction` `input` and `output`. A name that is no port raises `ValueError`.

- The x of a port is the mean x of its port markers. Without a port marker it is the mean x of the drawn pins on that net.
- A port with no port marker and no drawn pin on its net has no x. A path with such a port is not counted.
- A signal path is a pair (input, output) of two different ports such that the output can be reached from the input through devices, without passing through a supply or ground net. The nets of a device are the `net` fields of its pins. Supply and ground nets are the nets that carry a `supply` or `ground` marker. A path never starts or ends on such a net either.
- A path runs left to right when x(output) > x(input).
- The metric is the fraction of signal paths that run left to right. It is `None` when no signal path is counted.

`layout_metrics` adds `signal_flow`.

## 4. Evaluation

Module: `schemgen.evaluate`. Script: `scripts/evaluate.py`.

```python
rows = evaluate_schematic(schematic, netlist, pairs=None)   # one dict per drawn cell
```

Each row has `name`, `cell`, `valid`, `consistent`, `same_circuit`, `problems`, and the metrics of section 3.

- `valid`: the drawing has no error (section 1). An error of the whole file, such as a wrong `top`, is an error of each of its drawings.
- `consistent`: the drawing has no inconsistency (section 1). It is False when the rules of FORMAT 2.4 cannot be applied (section 1).
- `same_circuit`: `same_circuit(extract_cell(drawing), cell)` (section 2). It is False when the rules cannot be applied or the netlist has no cell of this name.
- `problems`: the number of messages of the three checks: the errors and inconsistencies of section 1 and the differences of section 2.
- The metrics are computed only for a valid drawing. For any other drawing every metric is `None`, the counts included.

`pairs` maps a cell name to the pairs of that cell (section 3.1). When it is given, every row has `symmetry_offset` and `mirrored_pairs`. Both are `None` for a cell without an entry. A cell name that the netlist does not have raises `ValueError`.

```
python scripts/evaluate.py --schematics DIR --netlists PATH --out results.csv
```

The script reads every `<name>.json` in `DIR`. `PATH` is a gallery `netlists_spice.jsonl` file or a folder of `<name>.sp` files.
The `name` field of `<name>.json` must be `<name>`. Any other file is reported and skipped.
The script does not take pairs yet.

- In the CSV file a boolean is `True` or `False`, `None` is an empty field, and each line ends in `\n`.
- The script prints one line such as `163 drawings, 163 valid, 163 consistent, 163 same circuit`. Each problem goes to standard error.
- A file that cannot be read is skipped, and the exit status is 1. A netlists file that cannot be read stops the script before any row is written.

## 5. Comparisons

All compared outputs are schematic files of FORMAT section 2.
Every method runs on the same circuits. Results are compared circuit by circuit.

1. Level 2 against Level 1, from the same predictions. Level 1 is the plain GNN result (the simple placer and router). Level 2 is the optimized result (the T6 solver and the T4 router). This is the main comparison.
2. Within Level 2, the T5 rules against the GNN as the constraint source, and both together.
3. Our output against the human drawings of the Analog Canvas gallery, converted by `schemgen.analog_canvas`. This uses held-out AnalogGenie circuits.
4. Our output against the 40 references of the AMSchem Core40 benchmark, with the scores of section 7.

The T3 layered layout is a baseline without learning. It is a row of the final comparison (TASKS 7). External tools such as netlist2image and netlistsvg are not compared for now.

## 6. Open choices

- Symmetry: which reference point is used. `position` is the default. `box-center` does not depend on where a writer puts the symbol origin.
- Symmetry: who provides the pairs, and in which form.
- Signal flow: how inputs and outputs are found in generated files, where `direction` may be `null`. In the gallery, bias ports such as `VB1` are stored as inputs.
- Signal flow: this draft only compares the two ends of a path. A stricter form would test every step of the path.
- Comparison: whether the two pins of R, C and L, or D and S of a MOS, may be swapped. The comparison is strict for now. A writer can always turn a symbol by 180 degrees instead.
- Wires through devices: whether a wire that ends on a pin inside the box of its own device counts as a hit.
- Results: the direction of each metric (lower or higher is better), the tolerance for ties, and how `None` counts in the comparisons of section 5.
- Symbols: a shared symbol library would make boxes, and therefore overlaps and area, comparable between all writers.

## 7. Agreement with a reference drawing (AMSchem Core40)

Module: `schemgen.agreement`. Script: `scripts/evaluate_core40.py`.

The AMSchem paper (arXiv 2611.12333, Sec. IV-B) scores a drawing S of a benchmark circuit against the expert reference S* of the same circuit. Its benchmark is AMSchem Core40: 40 circuits, each with a Spectre netlist and a reference drawing in GeometryIR. The netlists are read by `read_spectre` (FORMAT 1.4) and the references are converted by FORMAT 2.6.

```python
row, problems = score_case(output, reference, netlist, case="ldo_easy_03")   # output None: no drawing
summary = summarize(rows)                                                      # tier -> means
```

The five scores:

| Score | Key | Definition |
|---|---|---|
| Validity | `valid` | The drawing has no error and no inconsistency (section 1). Every pin is drawn, except the pins that FORMAT 2.3 lets every symbol hide, such as the bulk of a MOS. Wires of two different nets meet only where they cross. Every wire segment is horizontal or vertical. No wire segment passes through the box of a device that has no pin on its net. |
| Crossing agreement | `s_cross` | 1 - \|C(S) - C(S\*)\| / max(1, C(S), C(S\*)), where C is the number of wire crossings of section 3. |
| Bend agreement | `s_bend` | The same formula with B, the number of wire bends of section 3. |
| Relation agreement | `s_rel` | The share of comparable device pairs whose relation (left, right, above or below) is their relation in S\*. |
| Orientation agreement | `s_orient` | The share of devices whose orientation is their orientation in S\*. |

- Devices are matched by name. The drawing must keep the instance names of the netlist.
- An invalid drawing, and a case with no drawing, score 0 on the four agreement scores.
- The tier of a case comes from its number of devices: Easy up to 9, Medium 10 to 19, Hard 20 or more. Core40 has 13, 20 and 7 cases.
- `summarize` gives, for each tier and for all cases, the percentage of valid drawings and the mean of each agreement score. Invalid cases count with 0, as in Table II of the paper.
- Each row also has the counts behind the scores: `crossings`, `bends` and `unrelated_hits` of the drawing, and `reference_crossings` and `reference_bends`. The counts of a drawing with an error are `None`.

The paper releases no code and leaves some rules open. This module makes these choices:

- Validity: the paper also asks that the drawing renders. That is not checked. The paper asks that the connectivity is kept. Here that means four things: valid, consistent, every pin drawn except those of HIDDEN_PINS (so a block or subckt shows all its pins), and no two nets that overlap or touch. `same_circuit` is not required: it also fails some drawings whose wires are right. Two examples are a drawing that does not name a port, and a hidden pin on a net that the drawing does not name, unless it is a MOS bulk on the net of its source.
- Two wires of different nets touch when two of their segments share a point and do not cross, for example where a corner of one lies on the other. The problem counts pairs of segments, so one point where two corners meet counts four pairs.
- A device is related to a wire when one of its pins, drawn or hidden, is on the net of the wire.
- Crossings and bends are counted by the rules of section 3, on S and on S\* alike.
- Relations: the reference point of a device is the centre of its box. The larger of the two offsets decides between left/right and above/below. A tie counts as left/right. The offsets are rounded to 6 decimals first, so that float noise cannot break a tie. The comparable pairs are all pairs of devices that both drawings draw, except pairs whose two centres are equal in S\*.
- Orientations: by default the orientation of a device is read from its pin points: the direction from S to D of a MOS (E to C of a BJT, pin 1 to pin 2 of other devices) and the side of G (B, pin 3). Pins 1, 2 and 3 are taken in pin order, drawn or not. The orientation is unknown when an axis pin is hidden, and the side is unknown when pin 3 is hidden. When the side is unknown in one of the two drawings, only the directions are compared. So the orientation does not depend on the symbol set. `--orientation fields` compares the `rotation` and `mirror` fields instead, which is the literal rule of the paper. In GeometryIR these fields do not always match the pin points, even within one template (SISO-01 M5, Bandgap-14 Q1). So the two methods can differ on GeometryIR drawings.
- A valid drawing with no comparable pair or device scores 1 on `s_rel` or `s_orient`.

Notes:

- These scores measure agreement with S\*, not quality. A drawing with fewer crossings than S\* scores lower on `s_cross`. Report the metrics of section 3 next to them.
- Relations and orientations do not change when a drawing is moved, or scaled by the same factor in x and y. So a generated drawing compares directly with a converted reference. The relation of a diagonal pair depends on the ratio of its two offsets, so a drawing with another ratio of row to column spacing can change it.
- The references themselves are not all valid by these rules: 34 of the 40 are. Five are not consistent (FORMAT 2.6), and `diso_hard_01` and `diso_medium_02` have diagonal wires. The paper does not score the references.
- AMSchem publishes its own drawings of the 40 cases (`accepted-20261113-v6`). Section 7.1 scores them.
- MOS, the readability rating by 15 engineers, is not computed.

```
python scripts/evaluate_core40.py --bench data/amschem/core40 --schematics DIR --out results.csv
```

The script reads `<case>.json` from DIR for each case, writes one CSV row per case with the columns of `ROW_KEYS`, and prints the summary per tier. The problems of each case go to standard error.

### 7.1 Calibration on the published AMSchem outputs

AMSchem publishes one drawing per Core40 case (`accepted-20261113-v6`, 40 files, 887,479 bytes). All 40 convert to valid and consistent files (FORMAT 2.6). This module scores them as follows:

| | Easy | Medium | Hard | All |
|---|---|---|---|---|
| valid (%) | 100.0 | 100.0 | 100.0 | 100.0 |
| s_cross | 0.6282 | 0.3884 | 0.4828 | 0.4829 |
| s_bend | 0.8102 | 0.5636 | 0.5675 | 0.6444 |
| s_rel | 0.8216 | 0.6909 | 0.7993 | 0.7523 |
| s_orient | 0.8538 | 0.7655 | 0.7698 | 0.7950 |

With `--orientation fields`, `s_orient` is 0.8474, 0.7406, 0.7395 and 0.7751.

Table II of the paper gives gpt-5.5 AMSchem a validity of 92.3, 95.0 and 42.9 %. Its S values count the invalid cases as 0. Divided by the valid share, they are the means over the valid cases:

| | Easy | Medium | Hard |
|---|---|---|---|
| s_cross | 0.467 | 0.393 | 0.259 |
| s_bend | 0.403 | 0.366 | 0.446 |
| s_rel | 0.710 | 0.643 | 0.707 |
| s_orient | 0.812 | 0.690 | 0.716 |

What the comparison shows:

- The published outputs are not the run of Table II. All 40 of them are valid, while Table II has 6 invalid cases. So the two tables cannot agree exactly.
- The validity rules of section 7 accept all 40 published outputs, which AMSchem marks as accepted.
- `s_rel`, `s_orient` and the Medium `s_cross` are within about 0.1 of Table II. `s_bend` is about twice the value of Table II on Easy. Two causes were tested and do not explain it: the hop arcs of the references, and corners at pins. Without the code or the outputs of Table II, the cause stays open.
- A variant of `s_rel` that needs the same left/right order and the same above/below order gives 0.706, 0.570 and 0.672. On Easy it is close to Table II. The paper names four relations, so this module keeps the rule of the larger offset.
- When our own outputs are compared with AMSchem, use the scores above as the AMSchem row, not Table II. Then both rows come from the same code.

```
python scripts/convert_core40.py --bench data/amschem/core40 --drawings data/amschem/core40-amschem --file prediction.geometry.ir.json --out data/schematics/core40-amschem
python scripts/evaluate_core40.py --bench data/amschem/core40 --schematics data/schematics/core40-amschem --out data/results/core40_amschem.csv
```
