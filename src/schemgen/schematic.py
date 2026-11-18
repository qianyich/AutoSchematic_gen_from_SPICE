"""The schematic: where the devices, wires and net names of a netlist are drawn.

The objects and the JSON file are defined in docs/FORMAT.md, sections 2.1 to 2.3.
One `Schematic` belongs to one netlist. It holds one `Drawing` for each drawn cell.
All coordinates are absolute, so a reader needs no symbol library.

`validate_schematic` checks every rule of 2.1 to 2.3. The connectivity rules of
2.4 are in `schemgen.connectivity`. Its `check_schematic` checks a file against all four sections.

In memory a point is a tuple `(x, y)` and a box is a tuple `(xmin, ymin, xmax, ymax)`.
In the JSON file they are lists. An integer coordinate is a Python `int`: convert
the integers of another library, for example numpy, with `int()`.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from schemgen.circuit import BLOCK_KIND, PIN_NAMES, Cell, Netlist, block_pin_names, pin_name_options

FORMAT = "schemgen-schematic"
VERSION = 1
ANALOG_CANVAS = "analog-canvas"  # the `source` of a drawing converted from the Analog Canvas gallery (2.5)
GEOMETRY_IR = "geometry-ir"  # the `source` of a drawing converted from a GeometryIR file (2.6)
CONVERTED = (ANALOG_CANVAS, GEOMETRY_IR)  # these sources are converted drawings. Any other source is a generator.
GRID = 10  # the integer coordinates of a generated schematic are multiples of this (2.2)

Point = tuple[int, int]
Box = tuple[float, float, float, float]  # xmin, ymin, xmax, ymax

DEVICE_KINDS = (*PIN_NAMES, "subckt", BLOCK_KIND)
MARKER_KINDS = ("ground", "supply", "port")
DIRECTIONS = ("input", "output", "inout", None)  # None means unknown
ROTATIONS = (0, 90, 180, 270)  # clockwise on the screen

# Pins that may have no position (2.3). Every pin of a "subckt" or a block device may be hidden too.
HIDDEN_PINS: dict[str, tuple[str, ...]] = {
    "nmos": ("B",),
    "pmos": ("B",),
    "npn": ("S",),
    "vcvs": ("C+", "C-"),
    "vccs": ("C+", "C-"),
    "switch": ("C+", "C-"),
}


@dataclass
class Port:
    """One port of the netlist cell, drawn or not. The drawn port symbol is a `Marker` of kind "port".

    name       the port net, as in `Cell.ports`
    direction  one of DIRECTIONS. None means unknown.
    """

    name: str
    direction: str | None = None


@dataclass
class Pin:
    """One pin of a placed device.

    name      pin name of the netlist device
    net       net name. It is always given, also for a pin that is not drawn.
    position  the point where the pin connects. None for a pin that is not drawn.
    """

    name: str
    net: str
    position: Point | None


@dataclass
class PlacedDevice:
    """One device of the netlist cell with its place in the drawing.

    name      instance name of the netlist. It joins the drawing to the circuit graph.
    kind      one of DEVICE_KINDS
    position  origin of the symbol. It connects nothing: a device connects at its pins.
    rotation  one of ROTATIONS, clockwise on the screen
    mirror    True flips the symbol left to right, after the rotation
    box       bounding box of the drawn symbol body and its drawn pins
    pins      every pin of the netlist device, in netlist order
    """

    name: str
    kind: str
    position: Point
    rotation: int
    mirror: bool
    box: Box
    pins: list[Pin]


@dataclass
class Marker:
    """A drawn symbol that is not a device: a ground, a supply, or a port symbol.

    kind      one of MARKER_KINDS
    net       net name. The marker gives this name to its point (2.4).
    position  the point of its one pin, where it connects. This is also the origin of the marker.
    rotation, mirror, box   as for a device
    """

    kind: str
    net: str
    position: Point
    rotation: int
    mirror: bool
    box: Box


@dataclass
class Wire:
    """A polyline. It connects its two end points and nothing else.

    net     net name
    points  at least two points. Consecutive points differ.
    """

    net: str
    points: list[Point]


@dataclass
class Label:
    """A net name written on the drawing.

    net       net name. The label gives it to every wire and drawn pin under `anchor` (2.4).
    anchor    a point on a wire or a pin of that net. This is the field that connects.
    position  where the text is drawn, or None. It connects nothing.
    """

    net: str
    anchor: Point
    position: tuple[float, float] | None = None


@dataclass
class Drawing:
    """The drawing of one cell.

    name     name of the cell
    ports    all ports of the cell, in netlist order
    devices, markers, wires, labels   the drawn objects
    """

    name: str
    ports: list[Port] = field(default_factory=list)
    devices: list[PlacedDevice] = field(default_factory=list)
    markers: list[Marker] = field(default_factory=list)
    wires: list[Wire] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)


@dataclass
class Schematic:
    """All drawings of one netlist.

    name    identifier of the netlist, for example the gallery id "ag-439". It is not a cell name.
    source  one of CONVERTED for a converted drawing, else the name of the generator
    top     name of the top cell
    cells   cell name -> the drawing of that cell
    """

    name: str
    source: str
    top: str
    cells: dict[str, Drawing] = field(default_factory=dict)


def transform_point(
    point: tuple[float, float], position: tuple[float, float], rotation: int = 0, mirror: bool = False
) -> tuple[float, float]:
    """Map a point of a symbol to the drawing: rotate, then mirror, then translate (2.3).

    A writer applies this to the pins and to the corners of the symbol that it uses.
    """
    if rotation not in ROTATIONS:
        raise ValueError(f"rotation must be one of {ROTATIONS}, not {rotation!r}")
    x, y = point
    for _ in range(rotation // 90):
        x, y = -y, x
    if mirror:
        x = -x
    return (x + position[0], y + position[1])


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------


def schematic_to_json(schematic: Schematic) -> dict:
    """The JSON form of a schematic, with the keys in the order of docs/FORMAT.md."""
    return {
        "format": FORMAT,
        "version": VERSION,
        "name": schematic.name,
        "source": schematic.source,
        "top": schematic.top,
        "cells": [_drawing_to_json(drawing) for drawing in schematic.cells.values()],
    }


def _drawing_to_json(drawing: Drawing) -> dict:
    return {
        "name": drawing.name,
        "ports": [{"name": port.name, "direction": port.direction} for port in drawing.ports],
        "devices": [_device_to_json(device) for device in drawing.devices],
        "markers": [
            {
                "kind": marker.kind,
                "net": marker.net,
                "position": _list(marker.position),
                "rotation": marker.rotation,
                "mirror": marker.mirror,
                "box": _list(marker.box),
            }
            for marker in drawing.markers
        ],
        "wires": [{"net": wire.net, "points": [_list(point) for point in wire.points]} for wire in drawing.wires],
        "labels": [
            {"net": label.net, "anchor": _list(label.anchor), "position": _list(label.position)}
            for label in drawing.labels
        ],
    }


def _device_to_json(device: PlacedDevice) -> dict:
    return {
        "name": device.name,
        "kind": device.kind,
        "position": _list(device.position),
        "rotation": device.rotation,
        "mirror": device.mirror,
        "box": _list(device.box),
        "pins": [{"name": pin.name, "net": pin.net, "position": _list(pin.position)} for pin in device.pins],
    }


def _list(value: object) -> object:
    """A point or a box as a JSON list. Any other value, for example None, is kept."""
    return list(value) if isinstance(value, tuple) else value


def schematic_from_json(data: dict) -> Schematic:
    """Build a Schematic from its JSON form.

    Raises ValueError for another format or version, for a missing or an unknown key,
    for a cell name that is not a string, and for two entries of the same cell.
    The message starts with the path of the object, for example "cells[0].devices[2]".
    It does not check the other values: that is the task of `validate_schematic`.
    """
    file_format, version, name, source, top, cells = _take(
        data, ("format", "version", "name", "source", "top", "cells"), "schematic file"
    )
    # 1.0 and True are equal to 1 in Python. They are not the version 1.
    if file_format != FORMAT or type(version) is not int or version != VERSION:
        got = f"{_short(file_format)} version {_short(version)}"
        raise ValueError(f"expected format {FORMAT!r} version {VERSION}, got {got}")
    schematic = Schematic(name, source, top)
    for entry, where in _items(cells, "cells"):
        drawing = _drawing_from_json(entry, where)
        if not isinstance(drawing.name, str):
            raise ValueError(f"{where}: name must be a string, not {_short(drawing.name)}")
        if drawing.name in schematic.cells:
            raise ValueError(f"{where}: cell {drawing.name!r} has two entries")
        schematic.cells[drawing.name] = drawing
    return schematic


def _drawing_from_json(data: dict, where: str) -> Drawing:
    keys = ("name", "ports", "devices", "markers", "wires", "labels")
    name, ports, devices, markers, wires, labels = _take(data, keys, where)
    return Drawing(
        name,
        [Port(*_take(port, ("name", "direction"), path)) for port, path in _items(ports, f"{where}.ports")],
        [_device_from_json(device, path) for device, path in _items(devices, f"{where}.devices")],
        [_marker_from_json(marker, path) for marker, path in _items(markers, f"{where}.markers")],
        [_wire_from_json(wire, path) for wire, path in _items(wires, f"{where}.wires")],
        [_label_from_json(label, path) for label, path in _items(labels, f"{where}.labels")],
    )


def _device_from_json(data: dict, where: str) -> PlacedDevice:
    keys = ("name", "kind", "position", "rotation", "mirror", "box", "pins")
    name, kind, position, rotation, mirror, box, pins = _take(data, keys, where)
    pins = [_pin_from_json(pin, path) for pin, path in _items(pins, f"{where}.pins")]
    return PlacedDevice(name, kind, _tuple(position), rotation, mirror, _tuple(box), pins)


def _pin_from_json(data: dict, where: str) -> Pin:
    name, net, position = _take(data, ("name", "net", "position"), where)
    return Pin(name, net, _tuple(position))


def _marker_from_json(data: dict, where: str) -> Marker:
    keys = ("kind", "net", "position", "rotation", "mirror", "box")
    kind, net, position, rotation, mirror, box = _take(data, keys, where)
    return Marker(kind, net, _tuple(position), rotation, mirror, _tuple(box))


def _wire_from_json(data: dict, where: str) -> Wire:
    net, points = _take(data, ("net", "points"), where)
    return Wire(net, [_tuple(point) for point, _ in _items(points, f"{where}.points")])


def _label_from_json(data: dict, where: str) -> Label:
    net, anchor, position = _take(data, ("net", "anchor", "position"), where)
    return Label(net, _tuple(anchor), _tuple(position))


def _take(data: object, keys: tuple[str, ...], where: str) -> list:
    """The values of exactly these keys of the JSON object at the path `where`."""
    if not isinstance(data, dict):
        raise ValueError(f"{where}: expected a JSON object, got {_short(data)}")
    problems = [f"missing key {key!r}" for key in keys if key not in data]
    problems += [f"unknown key {key!r}" for key in data if key not in keys]
    if problems:
        raise ValueError(f"{where}: " + ", ".join(problems))
    return [data[key] for key in keys]


def _items(value: object, where: str) -> list[tuple[object, str]]:
    """The items of the JSON list at the path `where`, each with its own path, for example "cells[0].wires[3]"."""
    if not isinstance(value, list):
        raise ValueError(f"{where}: expected a JSON list, got {_short(value)}")
    return [(item, f"{where}[{number}]") for number, item in enumerate(value)]


def _short(value: object) -> str:
    """A value for an error message. A long value is cut."""
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _tuple(value: object) -> object:
    """A JSON list as a tuple. Any other value, for example None, is kept."""
    return tuple(value) if isinstance(value, list) else value


def save_schematic(schematic: Schematic, path: str | Path) -> None:
    """Write a schematic file. Each port, device, marker, wire and label is on one line.

    The schematic is written as it is: check it first with `validate_schematic`.
    Raises ValueError for NaN and infinity, which JSON does not have.
    """
    Path(path).write_text(_format_json(schematic_to_json(schematic)), encoding="utf-8")


def load_schematic(path: str | Path) -> Schematic:
    """Read a schematic file.

    Raises ValueError as `schematic_from_json` does, and for a JSON object that has a key twice.
    """
    text = Path(path).read_text(encoding="utf-8")
    return schematic_from_json(json.loads(text, object_pairs_hook=_json_object))


def _json_object(pairs: list[tuple[str, object]]) -> dict:
    """A JSON object as a dict. Without this check the last value of a repeated key would win silently."""
    data = dict(pairs)
    if len(data) != len(pairs):
        repeated = sorted(key for key, count in Counter(key for key, _ in pairs).items() if count > 1)
        raise ValueError(f"a JSON object has the keys {repeated} more than once")
    return data


def _format_json(data: dict) -> str:
    """JSON text that a person can read and compare: one port, device, marker, wire or label on each line."""
    head = [f"  {_compact(key)}: {_compact(value)}," for key, value in data.items() if key != "cells"]
    cells = ",\n".join(_format_cell(cell) for cell in data["cells"])
    return "\n".join(["{", *head, '  "cells": [', cells, "  ]", "}"]) + "\n"


def _format_cell(cell: dict) -> str:
    """One cell: its name, then each list with one item per line."""
    fields = [f'      "name": {_compact(cell["name"])}']
    for key, items in cell.items():
        if key != "name":
            rows = ",\n".join(f"        {_compact(item)}" for item in items)
            fields.append(f"      {_compact(key)}: [\n{rows}\n      ]" if items else f"      {_compact(key)}: []")
    return "    {\n" + ",\n".join(fields) + "\n    }"


def _compact(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_schematic(schematic: Schematic, netlist: Netlist | None = None) -> list[str]:
    """Check the rules of docs/FORMAT.md 2.1 to 2.3. Returns one message for each problem.

    With a netlist it also checks that the file draws that netlist: the top cell,
    the ports of each cell, each device with its kind, pins and nets, and the net
    of each marker, wire and label.
    A file of a generator (any `source` that is not in CONVERTED) must also keep the grid of 2.2.
    An empty list means that the file obeys every rule of 2.1 to 2.3. The errors that
    2.4 names are found by `schemgen.connectivity.check_schematic`.
    """
    messages = []
    for key in ("name", "source", "top"):
        if not isinstance(getattr(schematic, key), str):
            messages.append(f"{key} must be a string, not {getattr(schematic, key)!r}")
    if netlist is not None and schematic.top != netlist.top:
        messages.append(f"top is {schematic.top!r}, the top cell of the netlist is {netlist.top!r}")
    for key, drawing in schematic.cells.items():
        if key != drawing.name:
            messages.append(f"cell {key!r}: the drawing is named {drawing.name!r}")
        cell = None
        if netlist is not None:
            cell = netlist.cells.get(key)
            if cell is None:
                messages.append(f"cell {key!r}: the netlist has no such cell")
            elif cell.is_parametric:
                messages.append(f"cell {key!r}: a parametric macro is never drawn")
        problems = validate_drawing(drawing, cell)
        if isinstance(schematic.source, str) and schematic.source not in CONVERTED:
            problems += _check_grid(drawing)
        messages += [f"cell {key!r}: {message}" for message in problems]
    return messages


def validate_drawing(drawing: Drawing, cell: Cell | None = None) -> list[str]:
    """Check one drawing against 2.2 and 2.3, and against its netlist cell if one is given.

    The grid of a generated schematic is not checked here: a drawing does not know its source.
    """
    messages = []
    if not isinstance(drawing.name, str):
        messages.append(f"name must be a string, not {drawing.name!r}")
    for port in drawing.ports:
        messages += _check_port(port)
    port_names = [port.name for port in drawing.ports]
    messages += [f"port {name!r} is listed {count} times" for name, count in _repeated(port_names)]
    device_names = [device.name for device in drawing.devices]
    messages += [f"device {name!r} is drawn {count} times" for name, count in _repeated(device_names)]
    for device in drawing.devices:
        messages += [f"device {device.name!r}: {message}" for message in _check_device(device)]
    for number, marker in enumerate(drawing.markers):
        messages += [f"marker {number}: {message}" for message in _check_marker(marker, port_names)]
    for number, wire in enumerate(drawing.wires):
        messages += [f"wire {number}: {message}" for message in _check_wire(wire)]
    for number, label in enumerate(drawing.labels):
        messages += [f"label {number}: {message}" for message in _check_label(label)]
    if cell is not None:
        messages += _check_against_cell(drawing, cell)
    return messages


def _repeated(names: list) -> list[tuple[str, int]]:
    """Each name that is in the list more than once, with its count."""
    counts = Counter(name for name in names if isinstance(name, str))
    return [(name, count) for name, count in sorted(counts.items()) if count > 1]


def _check_port(port: Port) -> list[str]:
    messages = []
    if not isinstance(port.name, str):
        messages.append(f"port name must be a string, not {port.name!r}")
    if port.direction not in DIRECTIONS:
        messages.append(f"port {port.name!r}: direction must be input, output, inout or null, not {port.direction!r}")
    return messages


def _pin_names(kind: object) -> tuple[str, ...] | None:
    """The full pin list of a kind. None for "subckt", whose pins are the ports of a cell,
    for a block, whose pins are numbered, and for an unknown kind.
    """
    return PIN_NAMES.get(kind) if isinstance(kind, str) else None


def _check_device(device: PlacedDevice) -> list[str]:
    messages = []
    if not isinstance(device.name, str):
        messages.append("name must be a string")
    if device.kind not in DEVICE_KINDS:
        messages.append(f"unknown kind {device.kind!r}")
    messages += _check_placement(device)
    names, expected = [pin.name for pin in device.pins], _pin_names(device.kind)
    if device.kind == BLOCK_KIND:
        if not names or names != list(block_pin_names(len(names))):
            messages.append(f"a block has the pins '1', '2', ... in order, not {names}")
    elif expected is None:
        messages += [f"pin {name!r} is listed {count} times" for name, count in _repeated(names)]
    elif tuple(names) not in pin_name_options(device.kind):
        options = " or ".join(str(list(option)) for option in pin_name_options(device.kind))
        messages.append(f"a {device.kind} has the pins {options}, not {names}")
    for pin in device.pins:
        messages += [f"pin {pin.name!r}: {message}" for message in _check_pin(pin, device.kind)]
    outside = [pin.name for pin in device.pins if _is_outside(pin.position, device.box)]
    if outside:
        messages.append(f"the box {list(device.box)} does not hold the pins {outside}")
    return messages


def _check_pin(pin: Pin, kind: str) -> list[str]:
    messages = []
    if not isinstance(pin.name, str):
        messages.append("name must be a string")
    if not isinstance(pin.net, str):
        messages.append(f"net must be a string, not {pin.net!r}")
    if pin.position is None:
        # Any pin of a "subckt" or a block may be hidden. An unknown kind is reported once, at the device.
        if _pin_names(kind) is not None and pin.name not in HIDDEN_PINS.get(kind, ()):
            messages.append("this pin must have a position")
    elif not _is_point(pin.position):
        messages.append(f"position must be [x, y] with integers, not {pin.position!r}")
    return messages


def _check_marker(marker: Marker, port_names: list[str]) -> list[str]:
    messages = []
    if marker.kind not in MARKER_KINDS:
        messages.append(f"unknown kind {marker.kind!r}")
    if not isinstance(marker.net, str):
        messages.append(f"net must be a string, not {marker.net!r}")
    elif marker.kind == "port" and marker.net not in port_names:
        messages.append(f"the net {marker.net!r} of a port marker must be a port of the cell")
    messages += _check_placement(marker)
    if _is_outside(marker.position, marker.box):
        messages.append(f"the box {list(marker.box)} does not hold the position {list(marker.position)}")
    return messages


def _check_placement(placed: PlacedDevice | Marker) -> list[str]:
    """Check the fields that a device and a marker share: position, rotation, mirror and box."""
    messages = []
    if not _is_point(placed.position):
        messages.append(f"position must be [x, y] with integers, not {placed.position!r}")
    if not _is_integer(placed.rotation) or placed.rotation not in ROTATIONS:
        messages.append(f"rotation must be 0, 90, 180 or 270, not {placed.rotation!r}")
    if not isinstance(placed.mirror, bool):
        messages.append(f"mirror must be true or false, not {placed.mirror!r}")
    return messages + _check_box(placed.box)


def _check_box(box: object) -> list[str]:
    if not (isinstance(box, (tuple, list)) and len(box) == 4 and all(_is_number(value) for value in box)):
        return [f"box must be [xmin, ymin, xmax, ymax] with numbers, not {box!r}"]
    if box[0] > box[2] or box[1] > box[3]:
        return [f"box must be [xmin, ymin, xmax, ymax], but {list(box)} has a minimum above its maximum"]
    return []


def _is_outside(point: object, box: Box) -> bool:
    """True for a point that lies outside the box. The edge belongs to the box.

    False for a pin that is not drawn, and for a point or a box with a problem of its own.
    """
    if not _is_point(point) or _check_box(box):
        return False
    return not (box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3])


def _check_wire(wire: Wire) -> list[str]:
    messages = []
    if not isinstance(wire.net, str):
        messages.append(f"net must be a string, not {wire.net!r}")
    if len(wire.points) < 2:
        messages.append("a wire needs at least two points")
    for point in wire.points:
        if not _is_point(point):
            messages.append(f"a point must be [x, y] with integers, not {point!r}")
    for first, second in zip(wire.points, wire.points[1:]):
        if _tuple(first) == _tuple(second):
            messages.append(f"two consecutive points are equal: {first!r}")
    return messages


def _check_label(label: Label) -> list[str]:
    messages = []
    if not isinstance(label.net, str):
        messages.append(f"net must be a string, not {label.net!r}")
    if not _is_point(label.anchor):
        messages.append(f"anchor must be [x, y] with integers, not {label.anchor!r}")
    position = label.position
    if position is not None and not (
        isinstance(position, (tuple, list)) and len(position) == 2 and all(_is_number(value) for value in position)
    ):
        messages.append(f"position must be [x, y] with numbers or null, not {position!r}")
    return messages


def _check_grid(drawing: Drawing) -> list[str]:
    """2.2 for a generated schematic: one message for each integer point that is not on the grid.

    These are the device positions, pin positions, marker positions, wire points and label anchors.
    """
    points: list[tuple[str, object]] = []
    for device in drawing.devices:
        points.append((f"device {device.name!r}: position", device.position))
        points += [(f"device {device.name!r}: pin {pin.name!r}: position", pin.position) for pin in device.pins]
    points += [(f"marker {number}: position", marker.position) for number, marker in enumerate(drawing.markers)]
    for number, wire in enumerate(drawing.wires):
        points += [(f"wire {number}: point", point) for point in wire.points]
    points += [(f"label {number}: anchor", label.anchor) for number, label in enumerate(drawing.labels)]
    return [
        f"{what} {list(point)} is not on the grid of {GRID}"
        for what, point in points
        if _is_point(point) and (point[0] % GRID or point[1] % GRID)  # another form is reported by validate_drawing
    ]


def _check_against_cell(drawing: Drawing, cell: Cell) -> list[str]:
    """Check that the drawing shows this cell.

    The ports are equal. Each device is drawn exactly once, with equal pins.
    Each marker, wire and label has a net of the cell.
    """
    messages = []
    port_names = [port.name for port in drawing.ports]
    if port_names != cell.ports:
        messages.append(f"ports are {port_names}, the ports of the netlist cell are {cell.ports}")
    placed = {device.name: device for device in drawing.devices if isinstance(device.name, str)}
    for device in cell.devices:
        if device.name not in placed:
            messages.append(f"device {device.name!r} of the netlist is not drawn")
            continue
        drawn = placed[device.name]
        if drawn.kind != device.kind:
            messages.append(f"device {device.name!r}: kind is {drawn.kind!r}, the netlist says {device.kind!r}")
        pins = [(pin.name, pin.net) for pin in drawn.pins]
        if pins != list(device.pins.items()):
            messages.append(f"device {device.name!r}: pins are {pins}, the netlist says {list(device.pins.items())}")
    netlist_names = {device.name for device in cell.devices}
    for name in placed:
        if name not in netlist_names:
            messages.append(f"device {name!r} is not in the netlist cell")
    nets = cell.nets()
    for what, things in (("marker", drawing.markers), ("wire", drawing.wires), ("label", drawing.labels)):
        for number, thing in enumerate(things):
            if isinstance(thing.net, str) and thing.net not in nets:
                messages.append(f"{what} {number}: the netlist cell has no net {thing.net!r}")
    return messages


def _is_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    """True for an integer or a finite float. JSON has no NaN and no infinity."""
    return _is_integer(value) or (isinstance(value, float) and math.isfinite(value))


def _is_point(value: object) -> bool:
    """True for a pair of integers."""
    return isinstance(value, (tuple, list)) and len(value) == 2 and all(_is_integer(item) for item in value)
