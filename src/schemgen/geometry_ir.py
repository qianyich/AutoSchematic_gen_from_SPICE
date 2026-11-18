"""Conversion of a GeometryIR drawing of the AMSchem Core40 benchmark: docs/FORMAT.md, section 2.6.

GeometryIR is the JSON drawing format of AMSchem. Each Core40 case has its reference drawing
in `ground_truth.geometry.ir.json`, and AMSchem publishes its own drawings in the same format.
`convert_geometry_ir` turns one such drawing into a `Schematic` with the source GEOMETRY_IR,
so that the checker and the metrics can read it.

Geometry comes from the GeometryIR file. Device kinds, pin names and nets come from the netlist
of the same case (`schemgen.spectre.read_spectre`):

- Every coordinate is multiplied by SCALE. The result must be an integer. Core40 coordinates
  have at most three decimals, so the conversion is exact and equal points stay equal.
- An instance whose kind is `gnd` or `vdd`, or starts with `signal_port_`, is a symbol. Every
  other instance is a device. Its `instance_id` is the netlist name. Its `name` is the label of
  the drawing and is not used.
- A reference gives each device `electrical.order`: the n-th node of the netlist device is the
  n-th terminal of `order`. A node after the end of `order` is not drawn, for example the
  implicit bulk of a MOS. An AMSchem output has no `electrical` field. The terminal names give
  the pins instead (TERMINAL_PINS). The pin takes the point of its terminal, and the `net` of
  the terminal must be the net of the pin.
- `position` is the top left corner of `bbox`. `box` is `bbox` together with the drawn pins.
  `rotation` and `mirror` are copied. They follow the symbols of GeometryIR, which this format
  does not define, so only the pin points tell the orientation of a converted device.
- A `gnd` instance becomes a ground marker, or a supply marker when its template is `vdd`.
  A `vdd` instance becomes a supply marker. An instance whose kind starts with `signal_port_`
  becomes a port marker when its net is a port of the cell, else a label. The point of its one
  terminal is the marker point or the label anchor.
- Each segment becomes a wire with two points. A segment of length zero is left out.
- A hop is a crossing that GeometryIR draws as a small arc (_hop). The arc becomes one straight
  segment, the chord between its two ends.
- A wire is cut at every pin, marker point and wire end of its own net that lies on its inside,
  so that a T connection of GeometryIR is a T connection of FORMAT 2.4.
- Each net label becomes a label of its net. Its text, at x and y or at the centre of its bbox,
  is the label position. The anchor is the point of the net nearest to the text: in the AMSchem
  outputs the text stands beside the wire. Text annotations are not converted.
- `ports` are the ports of the cell. `subckt_ports` give their directions: in, out, inout. An
  entry may also be only the name of a port. Its direction is then None.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from schemgen.circuit import BLOCK_KIND, Device, Netlist
from schemgen.connectivity import point_on_segment
from schemgen.metrics import segments_cross
from schemgen.schematic import (
    GEOMETRY_IR,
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
)

SCALE = 1000  # GeometryIR units -> integer units of the schematic
MAX_COORDINATE = 1e9  # a GeometryIR coordinate is at most this far from 0
HOP_SIZE = 30 * SCALE  # a hop is at most 30 GeometryIR units wide and high. The Core40 hops are at most 20 wide.
HOP_PIECES = 3  # a hop has at least this many segments. The Core40 hops have 6 to 10.
PARALLEL = 1e-3  # two directions are parallel when the sine of their angle is at most this
_TOLERANCE = 1e-6  # a scaled coordinate this close to an integer is that integer

PORT_PREFIX = "signal_port_"
DIRECTIONS = {"in": "input", "out": "output", "inout": "inout"}

# Netlist kind -> terminal id -> pin name, for a device that has no `electrical.order`,
# as in the AMSchem outputs. A block uses `connK` for pin K + 1 instead.
_MOS = {"drain": "D", "gate": "G", "source": "S", "body": "B"}
_BJT = {"collector": "C", "base": "B", "emitter": "E", "substrate": "S"}
_TWO_PINS = {"conn0": "1", "conn1": "2", "p": "1", "n": "2"}
_SOURCE = {"positive": "+", "negative": "-"}
TERMINAL_PINS = {
    "nmos": _MOS, "pmos": _MOS, "npn": _BJT, "pnp": _BJT,
    "resistor": _TWO_PINS, "capacitor": _TWO_PINS, "inductor": _TWO_PINS,
    "isource": _SOURCE, "vsource": _SOURCE,
}

_Segment = tuple[str, Point, Point]  # net, start, end


class GeometryIRError(ValueError):
    """A GeometryIR drawing that cannot be converted, or that does not fit its netlist."""


def load_geometry_ir(path: str | Path) -> dict:
    """Read a GeometryIR JSON file. Raises OSError, and ValueError for text that is no JSON."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except RecursionError:
        raise GeometryIRError(f"{path}: the JSON is nested too deeply") from None


def convert_geometry_ir(ir: dict, netlist: Netlist, name: str) -> Schematic:
    """The schematic of a GeometryIR drawing of the top cell of `netlist`.

    `name` becomes the name of the schematic, for example the case id "ldo_easy_03".
    Raises GeometryIRError for a drawing that does not fit the netlist: a device that is
    missing or drawn twice, an unknown instance kind, a terminal whose net differs from the
    netlist, a coordinate that is not a multiple of 1 / SCALE, or a missing or wrong field.
    """
    try:
        return _convert(ir, netlist, name)
    except (KeyError, TypeError, AttributeError, OverflowError) as error:
        # A safety net for a shape that the checks below do not foresee.
        raise GeometryIRError(f"the drawing is not GeometryIR as Core40 writes it: {error!r}") from None


def _convert(ir: dict, netlist: Netlist, name: str) -> Schematic:
    _object(ir, "the drawing")
    cell = netlist.top_cell
    devices = {device.name: device for device in cell.devices}
    drawing = Drawing(cell.name, _ports(ir, cell.ports))
    for number, instance in enumerate(_list(ir, "instances", "the drawing")):
        where = f"instance {_object(instance, f'instances[{number}]').get('instance_id')!r}"
        if _is_symbol(instance.get("kind")):
            _marker_or_label(instance, cell.ports, drawing, where)
            continue
        device = devices.get(instance.get("instance_id"))
        if device is None:
            raise GeometryIRError(f"{where}: the netlist has no such device, and the kind {instance.get('kind')!r} is no symbol")
        drawing.devices.append(_device(instance, device, where))
    drawn = [device.name for device in drawing.devices]
    for device_name in devices:
        if drawn.count(device_name) != 1:
            raise GeometryIRError(f"device {device_name!r} is drawn {drawn.count(device_name)} times")
    segments = []
    for number, segment in enumerate(_list(ir, "segments", "the drawing")):
        where = f"segments[{number}]"
        net = _text(_object(segment, where), "net", where)
        start, end = _point(_object(segment.get("p0"), f"{where}.p0"), where), _point(_object(segment.get("p1"), f"{where}.p1"), where)
        if start != end:
            segments.append((net, start, end))
    for number, label in enumerate(_list(ir, "net_labels", "the drawing")):
        where = f"net_labels[{number}]"
        net, text = _text(_object(label, where), "net", where), _text_position(label, where)
        drawing.labels.append(Label(net, _nearest_point(net, text, drawing, segments), text))
    stops = set(_connection_points(drawing, [])) | {label.anchor for label in drawing.labels}
    segments = _without_hops(segments, stops)
    drawing.wires = _wires(segments, _connection_points(drawing, segments))
    return Schematic(name, GEOMETRY_IR, netlist.top, {cell.name: drawing})


# ---------------------------------------------------------------------------
# Fields
# ---------------------------------------------------------------------------


def _object(value: object, where: str) -> dict:
    if not isinstance(value, dict):
        raise GeometryIRError(f"{where} must be a JSON object, not {type(value).__name__}")
    return value


def _list(data: dict, key: str, where: str) -> list:
    value = data.get(key)
    if not isinstance(value, list):
        raise GeometryIRError(f"{where} has no list {key!r}")
    return value


def _text(data: dict, key: str, where: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise GeometryIRError(f"{where}: {key!r} must be a string, not {value!r}")
    return value


def _ports(ir: dict, port_names: list[str]) -> list[Port]:
    """The ports of the cell, with the directions of `subckt_ports`.

    An entry of `subckt_ports` is an object with a name and a direction, as in the references,
    or only the name of a port, as in the AMSchem outputs. A port without a direction gets None.
    """
    directions = {}
    for number, port in enumerate(_list(ir, "subckt_ports", "the drawing")):
        where = f"subckt_ports[{number}]"
        if isinstance(port, str):
            directions[port] = None
        else:
            directions[_text(_object(port, where), "name", where)] = DIRECTIONS.get(port.get("direction"))
    return [Port(port, directions.get(port)) for port in port_names]


def _is_symbol(kind: object) -> bool:
    """True for the kind of an instance that is a ground, supply or port symbol, not a device."""
    return kind in ("gnd", "vdd") or (isinstance(kind, str) and kind.startswith(PORT_PREFIX))


def _text_position(label: dict, where: str) -> tuple[int, int]:
    """Where the text of a net label is: its x and y, or the centre of its bbox."""
    if "x" in label or "y" in label:
        return _point(label, where)
    bbox = _object(label.get("bbox"), f"{where}: bbox")
    x, y = _scaled(bbox.get("x"), where), _scaled(bbox.get("y"), where)
    width, height = _scaled(bbox.get("width"), where), _scaled(bbox.get("height"), where)
    return (x + width // 2, y + height // 2)


def _nearest_point(net: str, text: Point, drawing: Drawing, segments: list[_Segment]) -> Point:
    """The point of the net nearest to the text of its label: a drawn pin, a wire end, or the foot of
    the perpendicular from the text on a horizontal or vertical wire of the net.

    The text itself when the net has no drawn pin and no wire. Such a label names nothing (FORMAT 2.4).
    """
    candidates = [pin.position for device in drawing.devices for pin in device.pins if pin.net == net and pin.position is not None]
    candidates += [marker.position for marker in drawing.markers if marker.net == net]
    for other_net, start, end in segments:
        if other_net != net:
            continue
        candidates += [start, end]
        if start[0] == end[0] and min(start[1], end[1]) <= text[1] <= max(start[1], end[1]):
            candidates.append((start[0], text[1]))
        elif start[1] == end[1] and min(start[0], end[0]) <= text[0] <= max(start[0], end[0]):
            candidates.append((text[0], start[1]))
    if not candidates:
        return text
    return min(candidates, key=lambda point: ((point[0] - text[0]) ** 2 + (point[1] - text[1]) ** 2, point))


def _terminals(instance: dict, where: str) -> list[dict]:
    terminals = _list(instance, "ports", where)
    for terminal in terminals:
        _object(terminal, f"{where}: a terminal")
    return terminals


def _placement(instance: dict, where: str) -> tuple[int, bool]:
    """(rotation, mirror): `orientation` must be 0, 90, 180 or 270, and `mirror` true or false."""
    rotation, mirror = instance.get("orientation", 0), instance.get("mirror", False)
    if type(rotation) is not int or rotation not in ROTATIONS:
        raise GeometryIRError(f"{where}: orientation must be 0, 90, 180 or 270, not {rotation!r}")
    if not isinstance(mirror, bool):
        raise GeometryIRError(f"{where}: mirror must be true or false, not {mirror!r}")
    return rotation, mirror


# ---------------------------------------------------------------------------
# Devices, markers and labels
# ---------------------------------------------------------------------------


def _device(instance: dict, device: Device, where: str) -> PlacedDevice:
    terminals = {terminal.get("terminal_id"): terminal for terminal in _terminals(instance, where)}
    if "electrical" in instance:
        names = _terminals_by_order(instance, device, where)
    else:
        names = _terminals_by_name(terminals, device, where)
    pins = []
    for pin_name, net in device.pins.items():
        position = None
        if pin_name in names:
            terminal = terminals.get(names[pin_name])
            if terminal is None:
                raise GeometryIRError(f"{where}: the terminal {names[pin_name]!r} has no point")
            if terminal.get("net") != net:
                raise GeometryIRError(f"{where}: pin {pin_name} is on the net {terminal.get('net')!r}, the netlist says {net!r}")
            position = _point(terminal, where)
        pins.append(Pin(pin_name, net, position))
    corner, box = _box(instance, [pin.position for pin in pins if pin.position is not None], where)
    rotation, mirror = _placement(instance, where)
    return PlacedDevice(device.name, device.kind, corner, rotation, mirror, box, pins)


def _terminals_by_order(instance: dict, device: Device, where: str) -> dict[str, str]:
    """Pin name -> terminal id, from `electrical.order`: the n-th node is the n-th terminal."""
    order = _list(_object(instance["electrical"], f"{where}: electrical"), "order", f"{where}: electrical")
    if len(order) > len(device.pins):
        raise GeometryIRError(f"{where}: {len(order)} terminals for the {len(device.pins)} pins of the netlist device")
    return dict(zip(device.pins, order))


def _terminals_by_name(terminals: dict, device: Device, where: str) -> dict[str, str]:
    """Pin name -> terminal id, from the names of the terminals (TERMINAL_PINS). A block's `connK` is pin K + 1."""
    names: dict[str, str] = {}
    for terminal_id in terminals:
        if device.kind == BLOCK_KIND:
            number = terminal_id[4:] if isinstance(terminal_id, str) and terminal_id.startswith("conn") else ""
            pin = str(int(number) + 1) if number.isdigit() else None
        else:
            pin = TERMINAL_PINS.get(device.kind, {}).get(terminal_id)
        if pin is None or pin not in device.pins:
            raise GeometryIRError(f"{where}: a {device.kind} has no terminal {terminal_id!r}")
        if pin in names:
            raise GeometryIRError(f"{where}: two terminals for the pin {pin}")
        names[pin] = terminal_id
    return names


def _marker_or_label(instance: dict, port_names: list[str], drawing: Drawing, where: str) -> None:
    """Add the marker or the label of an instance that is not a device."""
    kind, template = instance.get("kind"), instance.get("template_symbol")
    terminals = _terminals(instance, where)
    if len(terminals) != 1:
        raise GeometryIRError(f"{where}: a {kind} instance needs one terminal, not {len(terminals)}")
    net, point = _text(terminals[0], "net", where), _point(terminals[0], where)
    _, box = _box(instance, [point], where)
    rotation, mirror = _placement(instance, where)
    if kind == "gnd":
        marker_kind = "supply" if template == "vdd" else "ground"
    elif kind == "vdd":
        marker_kind = "supply"
    elif isinstance(kind, str) and kind.startswith(PORT_PREFIX):
        if net not in port_names:
            centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            drawing.labels.append(Label(net, point, centre))
            return
        marker_kind = "port"
    else:
        raise GeometryIRError(f"{where}: unknown instance kind {kind!r}")
    drawing.markers.append(Marker(marker_kind, net, point, rotation, mirror, box))


def _box(instance: dict, points: list[Point], where: str) -> tuple[Point, Box]:
    """(top left corner of `bbox`, `bbox` made large enough to hold the given points)."""
    bbox = _object(instance.get("bbox"), f"{where}: bbox")
    x, y = _scaled(bbox.get("x"), where), _scaled(bbox.get("y"), where)
    width, height = _scaled(bbox.get("width"), where), _scaled(bbox.get("height"), where)
    xs = [x, x + width, *(point[0] for point in points)]
    ys = [y, y + height, *(point[1] for point in points)]
    return (x, y), (min(xs), min(ys), max(xs), max(ys))


def _point(data: dict, where: str) -> Point:
    return (_scaled(data.get("x"), where), _scaled(data.get("y"), where))


def _scaled(value: object, where: str) -> int:
    """A coordinate in the integer units of the schematic."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GeometryIRError(f"{where}: a coordinate must be a finite number, not {value!r}")
    if isinstance(value, float) and not math.isfinite(value) or abs(value) > MAX_COORDINATE:
        raise GeometryIRError(f"{where}: a coordinate must be a finite number of at most {MAX_COORDINATE:g}, not {value!r}")
    scaled = value * SCALE
    if abs(scaled - round(scaled)) > _TOLERANCE:
        raise GeometryIRError(f"{where}: the coordinate {value!r} has more than three decimals")
    return int(round(scaled))


# ---------------------------------------------------------------------------
# Wires
# ---------------------------------------------------------------------------


def _connection_points(drawing: Drawing, segments: list[_Segment]) -> dict[Point, set[str]]:
    """Point -> the nets of the pins, markers and wire ends at that point."""
    points: dict[Point, set[str]] = {}
    for device in drawing.devices:
        for pin in device.pins:
            if pin.position is not None:
                points.setdefault(pin.position, set()).add(pin.net)
    for marker in drawing.markers:
        points.setdefault(marker.position, set()).add(marker.net)
    for net, start, end in segments:
        points.setdefault(start, set()).add(net)
        points.setdefault(end, set()).add(net)
    return points


def _without_hops(segments: list[_Segment], stops: set[Point]) -> list[_Segment]:
    """The segments with each hop replaced by one straight segment.

    `stops` are the pin points, marker points and label anchors. A hop never touches one.
    """
    ends: dict[Point, list[int]] = {}  # point -> the segments that end there
    for index, (_, start, end) in enumerate(segments):
        ends.setdefault(start, []).append(index)
        ends.setdefault(end, []).append(index)
    replaced: dict[int, _Segment | None] = {}
    seen: set[int] = set()
    for first, (_, start, end) in enumerate(segments):
        if first in seen or not _is_piece(start, end):
            continue
        chain, outer = _chain(first, segments, ends, stops)
        seen.update(chain)
        hop = _hop(chain, outer, segments, ends, stops)
        if hop is not None:
            removed, straight = hop
            replaced.update(dict.fromkeys(removed))
            replaced[chain[0]] = straight
    kept = [replaced.get(index, segment) for index, segment in enumerate(segments)]
    return [segment for segment in kept if segment is not None]


def _is_piece(start: Point, end: Point) -> bool:
    """True for a segment that can be part of a hop: diagonal, and at most HOP_SIZE long on each axis."""
    dx, dy = abs(end[0] - start[0]), abs(end[1] - start[1])
    return dx != 0 and dy != 0 and dx <= HOP_SIZE and dy <= HOP_SIZE


def _chain(
    first: int, segments: list[_Segment], ends: dict[Point, list[int]], stops: set[Point]
) -> tuple[list[int], tuple[Point, Point]]:
    """The pieces of one net that are joined to segment `first` end to end, and the two ends of the chain.

    The chain passes only through points where exactly two segment ends meet and no pin,
    marker or label anchor lies.
    """
    net = segments[first][0]
    chain = [first]
    outer = []
    for point in segments[first][1:]:
        current = first
        while True:
            at = ends[point]
            following = [index for index in at if index != current]
            if len(at) != 2 or point in stops or len(following) != 1:
                break
            index = following[0]
            other_net, start, end = segments[index]
            if index in chain or other_net != net or not _is_piece(start, end):
                break
            chain.append(index)
            current, point = index, (end if start == point else start)
        outer.append(point)
    return chain, (outer[0], outer[1])


def _hop(
    chain: list[int], outer: tuple[Point, Point], segments: list[_Segment], ends: dict[Point, list[int]], stops: set[Point]
) -> tuple[list[int], _Segment] | None:
    """(the segments to remove, the straight segment that replaces them) when the chain is a hop, else None.

    A chain is a hop when all of these hold:
    1. It has at least HOP_PIECES segments, all of one net, and it fits in HOP_SIZE on both axes.
    2. Its points other than its two ends lie strictly on one side of the chord between the ends.
    3. The chord is horizontal or vertical. Or the chord is diagonal and parallel to the one
       other segment at each end, which then continue the same straight wire. That wire, with
       the hop, becomes one straight segment.
    4. The chord crosses a segment of another net in its middle half, and the chain touches or
       crosses that segment.
    5. No pin, marker, label anchor or end of another segment lies on the chain or on the chord,
       except at the two ends of the chain.
    """
    net = segments[chain[0]][0]
    first, second = outer
    points = [point for index in chain for point in segments[index][1:]]
    inner = [point for point in dict.fromkeys(points) if point not in outer]
    if len(chain) < HOP_PIECES or first == second:
        return None
    xs, ys = [point[0] for point in points], [point[1] for point in points]
    if max(xs) - min(xs) > HOP_SIZE or max(ys) - min(ys) > HOP_SIZE:
        return None
    sides = {_side(first, second, point) for point in inner}
    if sides not in ({1}, {-1}):
        return None
    removed, straight = list(chain), (net, first, second)
    if first[0] != second[0] and first[1] != second[1]:
        neighbours = [_other_segment(point, chain, ends) for point in outer]
        if None in neighbours or any(point in stops for point in outer):
            return None  # the two ends become inner points of the straight segment, so nothing may connect there
        if not all(_continues(segments[index], net, first, second) for index in neighbours):
            return None
        far = [_far_end(segments[index], point) for index, point in zip(neighbours, outer)]
        removed, straight = removed + neighbours, (net, far[0], far[1])
    chord = (first, second)
    crossed = [
        (start, end)
        for other_net, start, end in segments
        if other_net != net and segments_cross(chord, (start, end)) and 0.25 <= _crossing(chord, (start, end)) <= 0.75
    ]
    if not any(
        any(point_on_segment(point, start, end) for point in points) or any(segments_cross(segments[index][1:], (start, end)) for index in chain)
        for start, end in crossed
    ):
        return None
    others = stops | {point for index, segment in enumerate(segments) if index not in chain for point in segment[1:]}
    for point in others - set(outer):
        if point_on_segment(point, first, second) or any(point_on_segment(point, *segments[index][1:]) for index in chain):
            return None
    return removed, straight


def _side(start: Point, end: Point, point: Point) -> int:
    """1 or -1 for the two sides of the line from start to end, 0 on the line. Exact for integers."""
    cross = (end[0] - start[0]) * (point[1] - start[1]) - (end[1] - start[1]) * (point[0] - start[0])
    return (cross > 0) - (cross < 0)


def _crossing(first: tuple[Point, Point], second: tuple[Point, Point]) -> float:
    """Where the line of `second` crosses `first`, as a fraction of `first` from its start."""
    (a, b), (c, d) = first, second
    along = (b[0] - a[0], b[1] - a[1])
    other = (d[0] - c[0], d[1] - c[1])
    return ((c[0] - a[0]) * other[1] - (c[1] - a[1]) * other[0]) / (along[0] * other[1] - along[1] * other[0])


def _other_segment(point: Point, chain: list[int], ends: dict[Point, list[int]]) -> int | None:
    """The one segment that is not in the chain and ends at `point`, or None."""
    others = [index for index in ends[point] if index not in chain]
    return others[0] if len(ends[point]) == 2 and len(others) == 1 else None


def _continues(segment: _Segment, net: str, first: Point, second: Point) -> bool:
    """True for a segment of the net whose direction is parallel to the chord from first to second."""
    other_net, start, end = segment
    chord = (second[0] - first[0], second[1] - first[1])
    direction = (end[0] - start[0], end[1] - start[1])
    cross = chord[0] * direction[1] - chord[1] * direction[0]
    return other_net == net and abs(cross) <= PARALLEL * math.hypot(*chord) * math.hypot(*direction)


def _far_end(segment: _Segment, point: Point) -> Point:
    """The end of the segment that is not `point`."""
    return segment[2] if segment[1] == point else segment[1]


def _wires(segments: list[_Segment], points: dict[Point, set[str]]) -> list[Wire]:
    """One wire per segment, cut at each connection point of its own net on its inside."""
    wires = []
    for net, start, end in segments:
        inside = [
            point
            for point, nets in points.items()
            if net in nets and point != start and point != end and point_on_segment(point, start, end)
        ]
        inside.sort(key=lambda point: (point[0] - start[0]) * (end[0] - start[0]) + (point[1] - start[1]) * (end[1] - start[1]))
        corners = [start, *inside, end]
        wires += [Wire(net, [first, second]) for first, second in zip(corners, corners[1:])]
    return wires
