"""Conversion of an Analog Canvas project file into a schematic (docs/FORMAT.md, section 2.5).

A gallery entry has two views of the same circuit:

- the project file: what is drawn (instances, symbols, routes, junctions, labels),
- the SPICE export: the netlist (`schemgen.spice.read_spice`).

The geometry comes from the project file. The device names, kinds, pins and pin
nets come from the netlist. The two are joined by the instance name.

How a project file names things (measured on 122 files, versions 72 to 80):

- A document is one cell. `document.netlist.name` is the name of the `.subckt`.
- An instance has a type. The file carries the symbol of each type in
  `componentDefinitions`. `defaults.instancesByType` holds fields that all
  instances of a type share.
- A route is a wire. Its ends are terminals `[instance id, pin name]` or junctions.
- A piece of a net is what routes, `connections.contacts` (pins that touch) and
  `connections.unrouted` (links with no wire, such as MOS bodies) join. A net of
  the file is all pieces of one name (cell terminals and name claims).

The converter never guesses. It raises ValueError for anything that it does not know.
It leaves out what the format has no place for: instance labels and free text.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from schemgen.circuit import Cell, Device, Netlist
from schemgen.connectivity import find, point_on_segment, union
from schemgen.schematic import (
    ANALOG_CANVAS,
    HIDDEN_PINS,
    ROTATIONS,
    Box,
    Drawing,
    Label,
    Marker,
    Pin,
    PlacedDevice,
    Point,
    Port,
    Schematic,
    Wire,
    transform_point,
)

SOURCE = ANALOG_CANVAS
FILE_VERSIONS = range(72, 84)  # the versions of the project file that the converter knows

# Instance type of a marker -> marker kind.
MARKER_KINDS = {"ground": "ground", "vdd-port": "supply", "port": "port", "port-filled": "port"}

# Instance type of a built-in device symbol -> device kind (docs/FORMAT.md 1.2).
DEVICE_KINDS = {
    "nmos": "nmos",
    "pmos": "pmos",
    "npn": "npn",
    "pnp": "pnp",
    "resistor": "resistor",
    "capacitor": "capacitor",
    "inductor": "inductor",
    "inductor-compact": "inductor",
    "diode": "diode",
    "voltage-source": "vsource",
    "battery": "vsource",
    "current-source": "isource",
    "ideal-switch": "switch",
}

# Device kind -> first letter of its name in the SPICE export.
# The export puts this letter in front of a name that does not start with it: M1 -> XM1, B1 -> VB1.
SPICE_LETTERS = {
    "nmos": "X",
    "pmos": "X",
    "npn": "X",
    "pnp": "X",
    "subckt": "X",
    "resistor": "R",
    "capacitor": "C",
    "inductor": "L",
    "diode": "D",
    "vsource": "V",
    "isource": "I",
    "switch": "S",
}

# Direction of a project terminal -> direction of a port. "passive" says nothing.
PORT_DIRECTIONS = {"input": "input", "output": "output", "inout": "inout", "passive": None}

# How a route is drawn: absent for a plain wire. This has no meaning for the net.
ROUTE_STYLES = (None, "power-rail", "bulk-dashed")

_Node = tuple  # ("terminal", instance id, pin name) or ("junction", junction id)


@dataclass
class _Symbol:
    """One symbol in its own coordinates, as one instance shows it."""

    pins: dict[str, tuple[float, float]]  # every pin, hidden or not
    hidden: set[str]  # names of the pins that are not drawn
    outline: list[tuple[float, float]]  # points whose bounding box holds the drawn lines


@dataclass
class _Page:
    """One document of a project file, with the lookups that the conversion needs."""

    where: str  # start of every error message: entry name and cell name
    document: dict
    cell: Cell
    instances: dict[str, dict] = field(default_factory=dict)  # instance id -> instance, defaults merged
    symbols: dict[str, _Symbol] = field(default_factory=dict)  # instance id -> its symbol
    junctions: dict[str, Point] = field(default_factory=dict)  # junction id -> point
    touched: set[_Node] = field(default_factory=set)  # terminals that a route ends on or that touch another pin
    devices: dict[str, Device] = field(default_factory=dict)  # instance id -> netlist device
    terminals: dict[str, dict[str, str | None]] = field(default_factory=dict)  # see _terminal_names
    parents: dict[_Node, _Node] = field(default_factory=dict)  # union-find over the nets of the file
    pieces: dict[_Node, _Node] = field(default_factory=dict)  # node -> its piece: a net before equal names are joined
    names: list[tuple[str, _Node]] = field(default_factory=list)  # (drawn net name, a node of that net)
    net_ids: dict[str, _Node] = field(default_factory=dict)  # net id -> a node of that net
    spice_nets: dict[_Node, str] = field(default_factory=dict)  # root node of a net -> SPICE net


def load_gallery_project(path: str | Path) -> dict:
    """Read a downloaded project file and return its project.

    The file is `{entry, status, ownerUserId, projectText}`. `projectText` is JSON text inside JSON.
    """
    wrapper = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(wrapper, dict) or not isinstance(wrapper.get("projectText"), str):
        raise ValueError(f"{path}: not a gallery project file, it has no projectText")
    return json.loads(wrapper["projectText"])


def convert_project(project: dict, netlist: Netlist, name: str) -> Schematic:
    """Convert a project into a schematic.

    `project` is the parsed projectText, `netlist` the SPICE export of the same entry,
    `name` the id of the entry. Each document becomes the drawing of the cell with its name.
    Raises ValueError, with the entry and the cell, for anything that the converter does not know.
    """
    where = name  # start of every error message
    drawings: dict[str, Drawing] = {}
    try:
        if project["schemaVersion"] not in FILE_VERSIONS:
            raise ValueError(f"{where}: the converter does not know file version {project['schemaVersion']!r}")
        definitions = {definition["symbol"]["id"]: definition for definition in project["componentDefinitions"]}
        for document in project["documents"]:
            cell_name = document["netlist"]["name"]
            where = f"{name} cell {cell_name}"
            is_top = document["id"] == project["topDocumentId"]
            if cell_name not in netlist.cells or cell_name in drawings or is_top != (cell_name == netlist.top):
                raise ValueError(f"{where}: the document does not match one cell of the netlist {list(netlist.cells)}")
            page = _read_page(project, document, definitions, netlist.cells[cell_name], where)
            drawings[cell_name] = _draw(page)
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise ValueError(f"{where}: unexpected structure of the project file: {error!r}") from error
    if netlist.top not in drawings:
        raise ValueError(f"{name}: no document draws the top cell {netlist.top!r}")
    # The cells keep the order of the netlist: children first, the top cell last.
    cells = {cell_name: drawings[cell_name] for cell_name in netlist.cells if cell_name in drawings}
    return Schematic(name, SOURCE, netlist.top, cells)


# ---------------------------------------------------------------------------
# Reading one document
# ---------------------------------------------------------------------------


def _read_page(project: dict, document: dict, definitions: dict[str, dict], cell: Cell, where: str) -> _Page:
    """Collect what the conversion of one document needs, and join the document to its netlist cell."""
    page = _Page(where, document, cell)
    if cell.is_parametric:
        raise ValueError(f"{where}: a parametric macro has no drawing")
    if document.get("noConnects"):
        raise _unknown(page, "a no-connect mark", document["noConnects"][0])
    for junction in document["junctions"]:
        page.junctions[junction["id"]] = _integer_point(page, junction["coordinate"], junction)
    defaults = project["defaults"]
    for instance in document["instances"]:
        # Fields that all instances of a type share are stored once, in the defaults.
        shared = defaults.get("instancesByType", {}).get(instance["type"], {})
        instance = {**defaults.get("instance", {}), **shared, **instance}
        if instance["id"] in page.instances:
            raise _unknown(page, "a second instance with the same id", instance)
        if instance["type"] not in definitions:
            raise _unknown(page, "an instance type with no symbol in the file", instance)
        page.instances[instance["id"]] = instance
        page.symbols[instance["id"]] = _read_symbol(page, definitions[instance["type"]], instance.get("variant"))
    _connect(page)
    for instance_id, instance in page.instances.items():
        if instance["type"] not in MARKER_KINDS:
            definition = definitions[instance["type"]]
            page.devices[instance_id] = device = _join_device(page, instance, definition)
            page.terminals[instance_id] = _terminal_names(page, instance, definition, device)
    drawn = [device.name for device in page.devices.values()]
    if sorted(drawn) != sorted(device.name for device in cell.devices):
        raise ValueError(f"{where}: the drawn devices {sorted(drawn)} are not the devices of the netlist cell")
    _assign_spice_nets(page)
    return page


def _read_symbol(page: _Page, definition: dict, variant_id: str | None) -> _Symbol:
    """Read a symbol as one variant shows it. A variant hides pins and lines and may add lines."""
    symbol = definition["symbol"]
    variant_id = variant_id or symbol.get("defaultVariantId")
    pins = {}
    for pin in symbol["pins"]:
        if pin.get("presentation", {}).get("visibility", "visible") != "visible":
            raise _unknown(page, "a pin visibility", pin)
        pins[pin["name"]] = _xy(pin["at"])
    hidden: set[str] = set()
    hidden_parts: set[str] = set()
    primitives = list(symbol["primitives"])
    if variant_id is not None:
        variants = [variant for variant in symbol.get("variants", []) if variant["id"] == variant_id]
        if len(variants) != 1:
            raise _unknown(page, f"the variant {variant_id!r} of symbol", symbol["id"])
        hidden = set(variants[0].get("hiddenPinNames", []))
        hidden_parts = set(variants[0].get("hiddenPrimitiveParts", []))
        primitives += variants[0].get("additionalPrimitives", [])
        for pin in variants[0].get("auxiliaryPins", []):
            pins[pin["name"]] = _xy(pin["at"])  # the point where a wire meets a pin that the variant hides
    outline = []
    for primitive in primitives:
        if primitive.get("part") not in hidden_parts:
            outline += _primitive_points(page, primitive)
    return _Symbol(pins, hidden, outline)


def _primitive_points(page: _Page, primitive: dict) -> list[tuple[float, float]]:
    """Points whose bounding box holds one drawn line of a symbol."""
    kind = primitive.get("kind")
    if kind == "line":
        return [_xy(primitive["from"]), _xy(primitive["to"])]
    if kind in ("polyline", "polygon"):
        return [_xy(point) for point in primitive["points"]]
    if kind == "circle":
        (x, y), radius = _xy(primitive["center"]), primitive["radius"]
        return [(x - radius, y - radius), (x + radius, y + radius)]
    if kind == "path" and "bounds" in primitive:
        bounds = primitive["bounds"]
        return [(bounds["x"], bounds["y"]), (bounds["x"] + bounds["width"], bounds["y"] + bounds["height"])]
    if kind == "path":
        return _path_points(page, primitive)
    raise _unknown(page, "a symbol primitive", primitive)


_PATH_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _path_points(page: _Page, primitive: dict) -> list[tuple[float, float]]:
    """The points of an SVG path that uses only the absolute commands M, L, C and Z.

    For a curve (C) these are its control points. The curve lies inside their box,
    so the box of an inductor symbol may be a little too large.
    """
    commands = set(_PATH_NUMBER.sub("", primitive["data"])) - set(" ,")
    numbers = [float(text) for text in _PATH_NUMBER.findall(primitive["data"])]
    if commands - set("MLCZ") or len(numbers) % 2:
        raise _unknown(page, "a symbol path", primitive)
    return list(zip(numbers[0::2], numbers[1::2]))


def _xy(value: dict | list) -> tuple[float, float]:
    """A point of a symbol. It is {"x": 1, "y": 2} up to file version 82 and [1, 2] in version 83."""
    if isinstance(value, dict):
        return (value["x"], value["y"])
    if isinstance(value, list) and len(value) == 2:
        return (value[0], value[1])
    raise TypeError(f"a point must be [x, y], not {value!r}")  # convert_project adds the entry and the cell


def _join_device(page: _Page, instance: dict, definition: dict) -> Device:
    """Find the netlist device of a named instance. The SPICE export may add one letter to the name."""
    if "subcircuit" in definition or "generatedFrom" in definition:
        kind = "subckt"  # a library macro, or the block symbol of a child document
    else:
        kind = DEVICE_KINDS.get(instance["type"])
    name = instance.get("name")
    if kind is None or not isinstance(name, str) or not name:
        raise _unknown(page, "an instance that is no marker and no named device of a known type", instance)
    letter = SPICE_LETTERS[kind]
    spice_name = name if name[0].upper() == letter else letter + name
    matches = [device for device in page.cell.devices if device.name == spice_name and device.kind == kind]
    if len(matches) != 1:
        raise _unknown(page, f"an instance with no {kind} named {spice_name!r} in the netlist cell", instance)
    return matches[0]


def _terminal_names(page: _Page, instance: dict, definition: dict, device: Device) -> dict[str, str | None]:
    """Map each pin of a netlist device to the name of the same pin in the project file.

    The value is None for a pin that the project file does not have, for example a supply
    that a child cell takes by name. A built-in symbol uses the pin names of the netlist.
    Routes may name a pin that the symbol does not have, such as the substrate S of an npn.
    """
    symbol = page.symbols[instance["id"]]
    if "subcircuit" in definition:  # a library macro lists its ports and the symbol pin of each
        symbol_pins = {port["name"]: port.get("pinName") for port in definition["subcircuit"]["ports"]}
        if set(symbol_pins) != set(device.pins):
            raise _unknown(page, f"a library macro whose ports are not {list(device.pins)}", instance)
        names = {pin: symbol_pins[pin] for pin in device.pins}
    elif "generatedFrom" in definition:  # a block symbol names its pins like the ports of the child cell
        folded = {_fold(pin): pin for pin in symbol.pins}
        if len(folded) != len(symbol.pins):
            raise _unknown(page, "a block symbol with two pins of one name", instance)
        names = {pin: folded.get(_fold(pin)) for pin in device.pins}
    else:
        names = {pin: pin for pin in device.pins}
    for pin in symbol.pins:
        if pin not in names.values() and _is_drawn(page, instance["id"], pin):
            raise _unknown(page, f"the drawn pin {pin!r} that the netlist device {device.name} does not have", instance)
    return names


def _is_drawn(page: _Page, instance_id: str, pin: str) -> bool:
    """True for a pin that the symbol shows. A hidden pin counts as drawn when a wire ends on it."""
    symbol = page.symbols[instance_id]
    return pin in symbol.pins and (pin not in symbol.hidden or ("terminal", instance_id, pin) in page.touched)


# ---------------------------------------------------------------------------
# The nets of the project file
# ---------------------------------------------------------------------------


def _connect(page: _Page) -> None:
    """Join the pieces of each net of the file: by routes, by contacts, by unrouted links, by equal names."""
    document = page.document
    for route in document["routes"]:
        stops = _route_stops(page, route)
        ends = (_node(page, stops[0]), _node(page, stops[-1]))
        page.touched.update(ends)
        union(page.parents, *ends)
    for group in document["connections"]["contacts"]:  # pins that touch with no wire between them
        nodes = [_node(page, endpoint) for endpoint in group]
        page.touched.update(nodes)
        if len({_node_point(page, node, group) for node in nodes}) != 1:
            raise _unknown(page, "a contact whose end points are not at one place", group)
        _union_all(page, group)
    for group in document["connections"]["unrouted"]:  # links that are not drawn, for example MOS bodies
        _union_all(page, group)
    page.pieces = {node: find(page.parents, node) for node in list(page.parents)}

    for net in document["nets"]:
        page.net_ids[net["id"]] = _node(page, net["at"])
    owners = list(document["netlist"]["terminals"])
    for evidence in document.get("connectivityEvidence", []):
        if evidence.get("kind") != "name-claim":
            raise _unknown(page, "a kind of connectivity evidence", evidence)
        owners.append(evidence)
    first_node: dict[str, _Node] = {}  # folded name -> the first node that carries it
    for owner in owners:  # a cell terminal or a name claim: both give a name to a net
        node = page.net_ids[owner["netId"]]
        page.names.append((owner["name"], node))
        union(page.parents, node, first_node.setdefault(_fold(owner["name"]), node))


def _union_all(page: _Page, endpoints: list[dict]) -> None:
    """Join all end points of one contact or of one unrouted link."""
    nodes = [_node(page, endpoint) for endpoint in endpoints]
    for node in nodes[1:]:
        union(page.parents, nodes[0], node)


def _node(page: _Page, endpoint: dict) -> _Node:
    """The union-find node of a route end: a terminal [instance id, pin name] or a junction."""
    if isinstance(endpoint, dict) and "terminal" in endpoint:
        terminal = endpoint["terminal"]
        if isinstance(terminal, list) and len(terminal) == 2 and terminal[0] in page.instances:
            return ("terminal", terminal[0], terminal[1])
    elif isinstance(endpoint, dict) and endpoint.get("junction") in page.junctions:
        return ("junction", endpoint["junction"])
    raise _unknown(page, "an end point", endpoint)


def _assign_spice_nets(page: _Page) -> None:
    """Give each net of the file that holds a device pin the SPICE net of that pin."""
    for instance_id, device in page.devices.items():
        for pin, terminal in page.terminals[instance_id].items():
            node = ("terminal", instance_id, terminal)
            if terminal is None or node not in page.parents:
                continue  # the pin is in no net of the file, for example a MOS body tied by convention
            root = find(page.parents, node)
            if page.spice_nets.setdefault(root, device.pins[pin]) != device.pins[pin]:
                nets = sorted((page.spice_nets[root], device.pins[pin]))
                raise ValueError(f"{page.where}: one net of the project file holds pins of the SPICE nets {nets}")


def _spice_net(page: _Page, node: _Node, thing: dict) -> str:
    """The SPICE net of a wire, marker or label. A net without a device pin takes its port name."""
    root = find(page.parents, node)
    if root not in page.spice_nets:
        names = {_fold(name) for name, named in page.names if find(page.parents, named) == root}
        ports = [port for port in page.cell.ports if _fold(port) in names]
        if len(ports) != 1:
            raise _unknown(page, "a net without a device pin and without the name of one port", thing)
        page.spice_nets[root] = ports[0]
    return page.spice_nets[root]


def _fold(name: str) -> str:
    """The form in which two net names are compared: as a SPICE token, without regard to case.

    The export spells a Greek letter with its name (phi) and writes "_" for each of < > [ ].
    """
    token = ""
    for char in name.strip():
        words = unicodedata.name(char, "").split()  # for example GREEK SMALL LETTER PHI
        if len(words) == 4 and words[0] == "GREEK" and words[2] == "LETTER":
            token += words[3]
        else:
            token += "_" if char in "<>[]" else char
    return token.lower()


# ---------------------------------------------------------------------------
# Writing the drawing
# ---------------------------------------------------------------------------


def _draw(page: _Page) -> Drawing:
    """Build the drawing of one document."""
    devices = [_place_device(page, instance_id) for instance_id in page.devices]
    markers = [
        _place_marker(page, instance_id)
        for instance_id, instance in page.instances.items()
        if instance["type"] in MARKER_KINDS
    ]
    routes = page.document["routes"]
    wires = [_draw_route(page, route) for route in routes]
    legs = _legs(routes, wires)
    labels = [_draw_label(page, annotation, legs) for annotation in page.document["annotations"]]
    return Drawing(page.cell.name, _ports(page), devices, markers, wires, labels)


def _ports(page: _Page) -> list[Port]:
    """The ports of the netlist cell. A port takes the direction of the project terminal of the same name."""
    directions: dict[str, str] = {}
    for terminal in page.document["netlist"]["terminals"]:
        if terminal["direction"] not in PORT_DIRECTIONS:
            raise _unknown(page, "a terminal direction", terminal)
        if directions.setdefault(_fold(terminal["name"]), terminal["direction"]) != terminal["direction"]:
            raise _unknown(page, "a second terminal of one name with another direction", terminal)
    return [Port(port, PORT_DIRECTIONS.get(directions.get(_fold(port)))) for port in page.cell.ports]


def _orientation(page: _Page, instance: dict) -> tuple[int, bool]:
    """Rotation and mirror of an instance in the two fields of the format.

    The project file has four mirror values. "vertical" is a half turn plus a flip
    left to right, and "both" is a half turn.
    """
    rotation, mirror = instance.get("rotation", 0), instance.get("mirror", "none")
    if rotation not in ROTATIONS or mirror not in ("none", "horizontal", "vertical", "both"):
        raise _unknown(page, "a rotation or mirror", instance)
    if mirror in ("vertical", "both"):
        rotation = (rotation + 180) % 360
    return int(rotation), mirror in ("horizontal", "vertical")


def _pin_point(page: _Page, instance_id: str, pin: str) -> Point:
    """The place of a symbol pin in the drawing."""
    instance = page.instances[instance_id]
    origin = _integer_point(page, instance["coordinate"], instance)
    point = transform_point(page.symbols[instance_id].pins[pin], origin, *_orientation(page, instance))
    return _integer_point(page, point, instance)


def _box(page: _Page, instance_id: str) -> Box:
    """The tight box of the drawn lines and the drawn pins of an instance.

    The viewBox of the symbol is not used: it has a margin, so that the boxes of
    neighbours overlap in good drawings.
    """
    instance, symbol = page.instances[instance_id], page.symbols[instance_id]
    local = symbol.outline + [point for pin, point in symbol.pins.items() if _is_drawn(page, instance_id, pin)]
    if not local:
        raise _unknown(page, "a symbol with nothing drawn", instance)
    points = [transform_point(point, instance["coordinate"], *_orientation(page, instance)) for point in local]
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return (_number(min(xs)), _number(min(ys)), _number(max(xs)), _number(max(ys)))


def _place_device(page: _Page, instance_id: str) -> PlacedDevice:
    """A device with the pins of the netlist. A pin that the symbol does not draw has no position."""
    instance, device = page.instances[instance_id], page.devices[instance_id]
    pins = []
    for pin, terminal in page.terminals[instance_id].items():
        position = None
        if terminal is not None and _is_drawn(page, instance_id, terminal):
            position = _pin_point(page, instance_id, terminal)
        elif device.kind != "subckt" and pin not in HIDDEN_PINS.get(device.kind, ()):
            raise _unknown(page, f"a {device.kind} whose pin {pin!r} is not drawn", instance)
        pins.append(Pin(pin, device.pins[pin], position))
    origin = _integer_point(page, instance["coordinate"], instance)
    return PlacedDevice(device.name, device.kind, origin, *_orientation(page, instance), _box(page, instance_id), pins)


def _place_marker(page: _Page, instance_id: str) -> Marker:
    """A ground, supply or port symbol. The position of a marker is the point of its one pin."""
    instance, symbol = page.instances[instance_id], page.symbols[instance_id]
    if len(symbol.pins) != 1 or symbol.hidden:
        raise _unknown(page, "a marker that does not have one drawn pin", instance)
    (pin,) = symbol.pins
    net = _spice_net(page, ("terminal", instance_id, pin), instance)
    position = _pin_point(page, instance_id, pin)
    return Marker(MARKER_KINDS[instance["type"]], net, position, *_orientation(page, instance), _box(page, instance_id))


def _route_stops(page: _Page, route: dict) -> list[dict]:
    """The stops of a route in order: its start, its bends, its end.

    The file spells a straight route {start, end, legId} and a route with bends
    {start, legs}. Each leg but the last ends at a bend {id, bend, coordinate}.
    """
    if "end" in route and "legs" not in route:
        stops = [route["start"], route["end"]]
    elif "legs" in route and "end" not in route and route["legs"]:
        stops = [route["start"], *route["legs"]]
    else:
        raise _unknown(page, "a route", route)
    if any("coordinate" not in stop for stop in stops[1:-1]) or "coordinate" in stops[-1]:
        raise _unknown(page, "a route", route)
    if route.get("presentation") not in ROUTE_STYLES:
        raise _unknown(page, "a route presentation", route)
    return stops


def _draw_route(page: _Page, route: dict) -> Wire:
    """One route as a wire: the point of its start, its bends, the point of its end."""
    stops = _route_stops(page, route)
    start, end = _node(page, stops[0]), _node(page, stops[-1])
    bends = [_integer_point(page, stop["coordinate"], route) for stop in stops[1:-1]]
    points = [_node_point(page, start, route), *bends, _node_point(page, end, route)]
    if any(first == second for first, second in zip(points, points[1:])):
        raise _unknown(page, "a route with a leg of length zero", route)
    return Wire(_spice_net(page, start, route), points)


_Legs = dict[tuple[str, str], tuple[Point, Point]]  # (route id, leg id) -> the two ends of the leg


def _legs(routes: list[dict], wires: list[Wire]) -> _Legs:
    """Find the two ends of each leg. A label on a route names the leg that it sits on."""
    legs: _Legs = {}
    for route, wire in zip(routes, wires):
        leg_ids = [leg["id"] for leg in route["legs"]] if "legs" in route else [route["legId"]]
        for leg_id, ends in zip(leg_ids, zip(wire.points, wire.points[1:])):
            legs[(route["id"], leg_id)] = ends
    return legs


def _node_point(page: _Page, node: _Node, thing: dict) -> Point:
    """The place of a route end: a junction, or the point of a drawn pin."""
    if node[0] == "junction":
        return page.junctions[node[1]]
    if not _is_drawn(page, node[1], node[2]):
        raise _unknown(page, f"an end point on the pin {node[2]!r}, which is not drawn", thing)
    return _pin_point(page, node[1], node[2])


def _draw_label(page: _Page, annotation: dict, legs: _Legs) -> Label:
    """A net label or the label of a power rail. Its net is the one that its net id names."""
    anchor = annotation["anchor"]
    node = page.net_ids.get(annotation.get("netId"))
    kind = (annotation.get("kind"), anchor.get("kind"))
    if node is None or kind not in (("net-label", "route"), ("net-label", "free"), ("power-label", "object")):
        raise _unknown(page, "a label", annotation)
    if kind[1] == "route":  # the label sits on one leg of a route
        point = _point_on_leg(page, legs[(anchor["routeId"], anchor["legId"])], anchor["t"], annotation)
        position = anchor.get("fallbackPosition")
    elif kind[1] == "object":  # the label of a power rail hangs on the junction at one end of the rail
        point = _node_point(page, _node(page, {"junction": anchor["objectId"]}), annotation)
        position = anchor.get("fallbackPosition")
    else:  # a free-floating label has no place on its net: anchor it at a drawn point of its piece
        point = _node_point(page, _drawn_node(page, node, annotation), annotation)
        position = anchor["position"]
    if position is not None:
        position = tuple(_number(value) for value in _xy(position))
    return Label(_spice_net(page, node, annotation), point, position)


def _drawn_node(page: _Page, node: _Node, thing: dict) -> _Node:
    """A node of the same piece that has a place on a pin or a wire end: the node itself if it has one.

    The node that identifies a piece may be a pin that is not drawn, for example a MOS body
    that an unrouted link ties to a ground symbol. Then the first drawn node of the piece is taken.
    """
    piece = page.pieces.get(node, node)
    for other in [node, *(other for other, root in page.pieces.items() if root == piece)]:
        # A junction has a place when a wire ends on it, a terminal when its pin is drawn.
        on_drawing = other in page.touched if other[0] == "junction" else _is_drawn(page, other[1], other[2])
        if on_drawing:
            return other
    raise _unknown(page, "a free label on a piece of a net with nothing drawn", thing)


def _point_on_leg(page: _Page, leg: tuple[Point, Point], t: float, thing: dict) -> Point:
    """The point at the fraction t of a leg, rounded to integers.

    The format needs an integer anchor. The file stores t as a float, so the point may be 40.00000000000001.
    A rounded point that has left the leg is an error. This can only happen on a diagonal leg.
    """
    (x0, y0), (x1, y1) = leg
    point = (round(x0 + t * (x1 - x0)), round(y0 + t * (y1 - y0)))
    if not 0 <= t <= 1 or not point_on_segment(point, *leg):
        raise _unknown(page, f"a label that is not on its leg {list(leg)}", thing)
    return point


def _integer_point(page: _Page, value: object, thing: object) -> Point:
    """A point with integer coordinates. The format needs them for pins, wires and anchors."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        if all(isinstance(number, (int, float)) and float(number).is_integer() for number in value):
            return (int(value[0]), int(value[1]))
    raise _unknown(page, f"a point {value!r} that is not a pair of integers", thing)


def _number(value: float) -> float:
    """A box value without rounding noise. A whole number is written as an integer."""
    value = round(value, 6)
    return int(value) if float(value).is_integer() else value


def _unknown(page: _Page, what: str, thing: object) -> ValueError:
    """The error for an object that the converter does not know. The message shows the object."""
    text = json.dumps(thing, ensure_ascii=False, default=str)
    return ValueError(f"{page.where}: the converter does not know {what}: {text[:300]}")
