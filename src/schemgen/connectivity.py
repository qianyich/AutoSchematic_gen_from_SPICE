"""Which nets a drawing shows: the connectivity rules of docs/FORMAT.md, section 2.4.

`derive_nets` reads only the geometry and the names of a drawing:

1. Connection points are the drawn pins, the marker pins and the two ends of each wire.
   A wire connects its two ends.
2. Connection points with equal coordinates are connected.
3. Nothing else connects. A connection point on the inside of a wire is an error.
4. A marker names its point. A label names every wire and drawn pin under its anchor.
   Points with the same name are connected.
5. A pin without a position takes no part.

`check_consistency` then compares the derived nets with the `net` fields.
`check_schematic` checks a whole file: is it valid, and is it consistent.
`check_drawing` applies the rules to one drawing. Both apply them also to a drawing with
other errors, wherever the rules can be applied.

The algorithm is a union-find. A node is a point `(x, y)` or a net name.
All tests use integer arithmetic, so they are exact for wires of any direction.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field

from schemgen.circuit import Netlist
from schemgen.schematic import Drawing, Point, Schematic, Wire, _is_point, validate_schematic

_Node = object  # a point (x, y) or a net name


@dataclass(frozen=True)
class Member:
    """One drawn object of a derived net.

    kind   "pin", "marker", "wire" or "label"
    index  index in drawing.devices (for a pin), markers, wires or labels
    pin    pin name, only for kind "pin"
    net    the net field of the object
    """

    kind: str
    index: int
    pin: str | None
    net: str


@dataclass
class DerivedNets:
    """The result of rules 1 to 4 on one drawing.

    nets    one list of members for each derived net
    errors  the errors that rules 3 and 4 name
    joins   each point where the rules join objects, with these objects: a connection point
            that several objects share (rule 2), and the anchor of a label with the label
            and all that it names (rule 4)
    """

    nets: list[list[Member]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    joins: list[tuple[Point, list[Member]]] = field(default_factory=list)


def derive_nets(drawing: Drawing) -> DerivedNets:
    """Group the drawn pins, markers, wires and labels of a drawing into the nets that it shows.

    A drawing with errors still gets its nets. A label that names nothing is in no net.
    Validate the drawing first (`schemgen.schematic.validate_drawing`): the rules need
    integer points and wires with two points or more.
    """
    parents: dict[_Node, _Node] = {}
    placed: list[tuple[Member, _Node]] = []  # each member with one node of its net
    at: dict[Point, list[Member]] = {}  # connection point -> the pins, markers and wire ends there (rule 1)

    for index, device in enumerate(drawing.devices):
        for pin in device.pins:
            if pin.position is not None:  # rule 5
                member = Member("pin", index, pin.name, pin.net)
                placed.append((member, tuple(pin.position)))
                at.setdefault(tuple(pin.position), []).append(member)
    for index, marker in enumerate(drawing.markers):
        member = Member("marker", index, None, marker.net)
        placed.append((member, tuple(marker.position)))
        at.setdefault(tuple(marker.position), []).append(member)
        union(parents, tuple(marker.position), marker.net)  # rule 4: a marker names its point
    for index, wire in enumerate(drawing.wires):
        member = Member("wire", index, None, wire.net)
        first, last = tuple(wire.points[0]), tuple(wire.points[-1])
        placed.append((member, first))
        for end in dict.fromkeys((first, last)):  # a closed wire has one end point
            at.setdefault(end, []).append(member)
        union(parents, first, last)  # rule 1: a wire connects its two ends
    node_of = dict(placed)  # pin, marker or wire -> one node of its net

    anchors = {tuple(label.anchor) for label in drawing.labels}
    errors = []
    wires_at: dict[Point, list[Member]] = {}  # anchor of a label -> the wires that it lies on
    for index, points in enumerate(_points_on_wires(drawing.wires, set(at) | anchors)):
        wire = drawing.wires[index]
        ends = (tuple(wire.points[0]), tuple(wire.points[-1]))
        for point in points:
            if point in anchors:
                wires_at.setdefault(point, []).append(Member("wire", index, None, wire.net))
            if point in at and point not in ends:  # rule 3
                owners = ", ".join(describe(drawing, member) for member in at[point])
                place = f"the connection point {list(point)} of {owners}"
                errors.append(f"wire {index} ({wire.net!r}): {place} lies on its inside")

    joins = [(point, members) for point, members in at.items() if len(members) > 1]  # rule 2
    for index, label in enumerate(drawing.labels):
        member, anchor = Member("label", index, None, label.net), tuple(label.anchor)
        named = list(dict.fromkeys(at.get(anchor, []) + wires_at.get(anchor, [])))  # a wire end is in both lists
        if not named:
            place = list(anchor)
            errors.append(f"label {index} ({label.net!r}): its anchor {place} lies on no wire and no drawn pin")
            continue
        placed.append((member, label.net))
        for other in named:
            union(parents, node_of[other], label.net)  # rule 4: a label names what its anchor lies on
        joins.append((anchor, [member, *named]))

    nets: dict[_Node, list[Member]] = {}
    for member, node in placed:
        nets.setdefault(find(parents, node), []).append(member)
    return DerivedNets(list(nets.values()), errors, joins)


def check_consistency(drawing: Drawing) -> list[str]:
    """Compare the nets that the drawing shows with its `net` fields.

    Returns the errors of `derive_nets`, one message for each point where objects with
    different `net` fields are joined (a short), and one message for each net name that
    is drawn in several pieces (an open).
    An empty list means that a valid drawing is consistent. This function does not
    validate: call `validate_drawing` first, or use `check_schematic`.
    """
    derived = derive_nets(drawing)
    return derived.errors + _shorts(drawing, derived) + _opens(drawing, derived)


def check_schematic(schematic: Schematic, netlist: Netlist | None = None) -> tuple[list[str], list[str]]:
    """Check a whole file against docs/FORMAT.md 2.1 to 2.4. Returns (errors, inconsistencies).

    errors: the messages of `validate_schematic`, and the errors that rules 3 and 4 of 2.4 name.
    The file is valid when this list is empty.
    inconsistencies: the shorts and the opens of each drawing. A valid file is consistent
    when this list is empty.
    The rules of 2.4 are applied to every drawing where they can be applied (`check_drawing`),
    also to a drawing with another error, such as a box that misses a pin.
    """
    errors = validate_schematic(schematic, netlist)
    inconsistencies = []
    for name, drawing in schematic.cells.items():
        rules = check_drawing(drawing)
        if rules is None:
            continue  # validate_schematic reports why
        found, problems = rules
        errors += [f"cell {name!r}: {message}" for message in found]
        inconsistencies += [f"cell {name!r}: {message}" for message in problems]
    return errors, inconsistencies


def check_drawing(drawing: Drawing) -> tuple[list[str], list[str]] | None:
    """(errors, inconsistencies) that the rules of 2.4 find in one drawing, without the "cell" prefix.

    It also applies the rules to a drawing that breaks another rule of 2.2 or 2.3, such as a
    box that misses a pin. It returns None when the rules cannot be applied: they need names
    and net fields that are strings, drawn points that are pairs of integers, and wires with
    two points or more.
    """
    pins = [pin for device in drawing.devices for pin in device.pins]
    names = [port.name for port in drawing.ports] + [device.name for device in drawing.devices]
    names += [pin.name for pin in pins] + [pin.net for pin in pins]
    names += [thing.net for thing in (*drawing.markers, *drawing.wires, *drawing.labels)]
    points = [pin.position for pin in pins if pin.position is not None]
    points += [marker.position for marker in drawing.markers] + [label.anchor for label in drawing.labels]
    points += [point for wire in drawing.wires for point in wire.points]
    if not (
        all(isinstance(name, str) for name in names)
        and all(_is_point(point) for point in points)
        and all(len(wire.points) >= 2 for wire in drawing.wires)
    ):
        return None
    derived = derive_nets(drawing)
    return derived.errors, _shorts(drawing, derived) + _opens(drawing, derived)


def _shorts(drawing: Drawing, derived: DerivedNets) -> list[str]:
    """One message for each point where the rules join objects with different `net` fields.

    A derived net holds two net names exactly when it has such a point.
    """
    messages = []
    for point, members in derived.joins:
        nets = sorted({member.net for member in members})
        if len(nets) > 1:
            parts = ", ".join(f"{describe(drawing, member)} ({member.net!r})" for member in members)
            names = ", ".join(repr(net) for net in nets)
            messages.append(f"the nets {names} are joined at {list(point)}: {parts}")
    return messages


def _opens(drawing: Drawing, derived: DerivedNets) -> list[str]:
    """One message for each net name whose objects are in several derived nets."""
    pieces: dict[str, list[Member]] = {}  # net name -> the first member of each derived net that holds it
    for members in derived.nets:
        first: dict[str, Member] = {}
        for member in members:
            first.setdefault(member.net, member)
        for net, member in first.items():
            pieces.setdefault(net, []).append(member)
    messages = []
    for net, members in pieces.items():
        if len(members) > 1:
            parts = ", ".join(f"{describe(drawing, member)} {_place(drawing, member)}" for member in members)
            messages.append(f"the net {net!r} is drawn in {len(members)} pieces with no connection: {parts}")
    return messages


def describe(drawing: Drawing, member: Member) -> str:
    """A short text that names a member, for example "pin XM1.D" or "wire 3"."""
    if member.kind == "pin":
        return f"pin {drawing.devices[member.index].name}.{member.pin}"
    return f"{member.kind} {member.index}"


def _place(drawing: Drawing, member: Member) -> str:
    """Where a member is drawn, for example "at [210, 280]" or, for a wire, "from [0, 0] to [40, 0]"."""
    if member.kind == "wire":
        points = drawing.wires[member.index].points
        return f"from {list(points[0])} to {list(points[-1])}"
    if member.kind == "marker":
        point = drawing.markers[member.index].position
    elif member.kind == "label":
        point = drawing.labels[member.index].anchor
    else:
        pins = drawing.devices[member.index].pins
        point = next(pin.position for pin in pins if pin.name == member.pin and pin.position is not None)
    return f"at {list(point)}"


def point_on_segment(point: Point, start: Point, end: Point) -> bool:
    """True if the point lies on the segment, its two ends included. Exact for integers."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    px, py = point[0] - start[0], point[1] - start[1]
    if dx == 0 and dy == 0:
        return px == 0 and py == 0  # a segment of length zero is one point
    if dx * py - dy * px != 0:
        return False  # not on the line through the segment
    along = px * dx + py * dy
    return 0 <= along <= dx * dx + dy * dy


def _points_on_wires(wires: list[Wire], points: set[Point]) -> list[list[Point]]:
    """For each wire, those of the given points that lie on it, its ends and bends included. Each list is sorted.

    A test of every point against every wire takes too long for a large drawing.
    The points are sorted once by (x, y) and once by (y, x). In the first order every
    point of a segment lies between its two ends, so a binary search finds the few
    candidates. A horizontal segment uses the second order, where the same holds and
    the points of other rows are not between its ends.
    """
    by_x = sorted(points)
    by_y = sorted((y, x) for x, y in points)
    found_on_wires = []
    for wire in wires:
        found: set[Point] = set()
        for start, end in zip(wire.points, wire.points[1:]):
            if start[1] == end[1]:  # horizontal
                low, high = sorted(((start[1], start[0]), (end[1], end[0])))
                candidates = [(x, y) for y, x in by_y[bisect_left(by_y, low) : bisect_right(by_y, high)]]
            else:
                low, high = sorted((tuple(start), tuple(end)))
                candidates = by_x[bisect_left(by_x, low) : bisect_right(by_x, high)]
            found.update(point for point in candidates if point_on_segment(point, start, end))
        found_on_wires.append(sorted(found))
    return found_on_wires


def find(parents: dict[_Node, _Node], node: _Node) -> _Node:
    """The representative of the set that holds the node."""
    parents.setdefault(node, node)
    while parents[node] != node:
        parents[node] = parents[parents[node]]  # halve the path
        node = parents[node]
    return node


def union(parents: dict[_Node, _Node], first: _Node, second: _Node) -> None:
    """Join the sets of two nodes."""
    parents[find(parents, first)] = find(parents, second)
