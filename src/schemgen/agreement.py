"""Agreement with a reference drawing, as AMSchem scores it: docs/METRICS.md, section 7.

AMSchem (arXiv 2611.12333, Sec. IV-B) scores a drawing S of a benchmark circuit against the
expert reference S* of the same circuit with five numbers:

- valid: the drawing passes all checks (Eq. 14).
- S_cross and S_bend: how close the numbers of wire crossings and bends are to those of S* (Eq. 15).
- S_rel: the share of device pairs whose left/right/above/below relation is that of S* (Eq. 16).
- S_orient: the share of devices whose orientation is that of S* (Eq. 16).

An invalid drawing scores 0 on the four S values. The paper releases no code and leaves some
rules open. The choices of this module are listed in METRICS.md 7. `score_case` gives one row
per case and `summarize` the means per tier, as in Table II of the paper.

Devices are matched by name, so the drawing must keep the instance names of the netlist.
Relations and orientations do not change when a drawing is moved, or scaled by the same factor
in x and y. So a generated drawing and a converted reference compare directly.
"""

from __future__ import annotations

import statistics

from schemgen.circuit import Netlist
from schemgen.connectivity import check_schematic, point_on_segment
from schemgen.metrics import DECIMALS, Segment, count_bends, count_crossings, orientation, segment_enters_box, segments_cross, wire_segments
from schemgen.schematic import HIDDEN_PINS, Drawing, PlacedDevice, Point, Schematic

TIERS = ("Easy", "Medium", "Hard")
SCORE_KEYS = ("s_cross", "s_bend", "s_rel", "s_orient")
ROW_KEYS = (
    "case",
    "tier",
    "devices",
    "valid",
    "problems",
    "crossings",
    "reference_crossings",
    "bends",
    "reference_bends",
    "unrelated_hits",
    *SCORE_KEYS,
)
ORIENTATION_METHODS = ("pins", "fields")

# Kind -> (pin at the start of the axis, pin at its end, pin beside it) for `orientation_class`.
# Every other kind uses its first three pins in pin order, drawn or not.
ORIENTATION_PINS = {
    "nmos": ("S", "D", "G"),
    "pmos": ("S", "D", "G"),
    "npn": ("E", "C", "B"),
    "pnp": ("E", "C", "B"),
}


def tier(devices: int) -> str:
    """The difficulty tier of a circuit with this many devices: Easy up to 9, Medium 10 to 19, Hard 20 or more."""
    if devices <= 9:
        return "Easy"
    return "Medium" if devices <= 19 else "Hard"


# ---------------------------------------------------------------------------
# Validity (Eq. 14)
# ---------------------------------------------------------------------------


def check_validity(schematic: Schematic, netlist: Netlist) -> list[str]:
    """The reasons why a drawing of the top cell of the netlist is not valid. [] for a valid drawing.

    1. `check_schematic` finds no error: the file obeys FORMAT 2.1 to 2.4 and draws each device
       of the netlist with its kind, pins and nets.
    2. It finds no inconsistency: no short and no open.
    3. Every pin is drawn, except the pins that FORMAT 2.3 lets every symbol hide (HIDDEN_PINS),
       such as the bulk of a MOS. A block or subckt shows all its pins.
    4. Wires of two different nets meet only where they cross. They do not overlap and do not
       touch, for example at a corner of one of them.
    5. Every wire segment is horizontal or vertical (Manhattan routing).
    6. No wire segment passes through the box of a device that has no pin on its net.
    Rules 1 to 4 keep the connectivity of the netlist. The paper also asks that the drawing
    renders. This module does not check that.
    """
    return _validity(schematic, netlist)[1]


def _validity(schematic: Schematic, netlist: Netlist) -> tuple[bool, list[str]]:
    """(measurable, problems). The drawing is measurable when the top cell is drawn and has no error."""
    errors, inconsistencies = check_schematic(schematic, netlist)
    problems = errors + inconsistencies
    drawing = schematic.cells.get(netlist.top)
    if drawing is None:
        return False, problems + [f"the top cell {netlist.top!r} is not drawn"]
    if not errors:
        hidden = hidden_pins(drawing)
        if hidden:
            problems.append(f"the pins {', '.join(hidden)} are not drawn")
        touches = touching_segments(drawing)
        if touches:
            problems.append(f"{touches} pairs of wire segments of different nets overlap or touch")
        diagonal = diagonal_segments(drawing)
        if diagonal:
            problems.append(f"{diagonal} wire segments are neither horizontal nor vertical")
        hits = unrelated_hits(drawing)
        if hits:
            problems.append(f"{hits} wire segments pass through a device that has no pin on their net")
    return not errors, problems


def hidden_pins(drawing: Drawing) -> list[str]:
    """The pins, as "device.pin", that have no position although their kind must show them."""
    return [
        f"{device.name}.{pin.name}"
        for device in drawing.devices
        for pin in device.pins
        if pin.position is None and pin.name not in HIDDEN_PINS.get(device.kind, ())
    ]


def touching_segments(drawing: Drawing) -> int:
    """Number of pairs of wire segments of different nets that share a point and do not cross.

    Such a pair overlaps, or touches at an end or a corner. A crossing shares one point that is
    an end of neither segment, as in METRICS 3, and is no problem.
    """
    segments = [(wire.net, segment) for wire in drawing.wires for segment in wire_segments(Drawing(drawing.name, wires=[wire]))]
    count = 0
    for index, (net, first) in enumerate(segments):
        for other_net, second in segments[index + 1 :]:
            if net != other_net and _meet(first, second) and not segments_cross(first, second):
                count += 1
    return count


def diagonal_segments(drawing: Drawing) -> int:
    """Number of wire segments that are neither horizontal nor vertical."""
    return sum(start[0] != end[0] and start[1] != end[1] for start, end in wire_segments(drawing))


def unrelated_hits(drawing: Drawing) -> int:
    """Number of (segment, device) pairs where some point of the segment is strictly inside the box of
    a device that has no pin on the net of the segment. Hidden pins count: their nets are known.
    """
    hits = 0
    for wire in drawing.wires:
        segments = wire_segments(Drawing(drawing.name, wires=[wire]))
        for device in drawing.devices:
            if any(pin.net == wire.net for pin in device.pins):
                continue
            hits += sum(segment_enters_box(segment, device.box) for segment in segments)
    return hits


# ---------------------------------------------------------------------------
# Routing agreement (Eq. 15)
# ---------------------------------------------------------------------------


def count_agreement(count: int, reference: int) -> float:
    """1 - |count - reference| / max(1, count, reference). It is 1 for equal counts and 0 for a count of 0 against a positive reference."""
    return 1 - abs(count - reference) / max(1, count, reference)


def crossings(drawing: Drawing) -> int:
    """Number of wire crossings: pairs of segments that share one point that is an end of neither (METRICS 3)."""
    return count_crossings(wire_segments(drawing))[0]


# ---------------------------------------------------------------------------
# Component organisation (Eq. 16)
# ---------------------------------------------------------------------------


def relation(first: PlacedDevice, second: PlacedDevice) -> str | None:
    """Where the second device lies as seen from the first: "left", "right", "above" or "below".

    The reference point of a device is the centre of its box. The larger of the two offsets
    decides, and a tie counts as horizontal. None when the two centres are equal.
    The offsets are rounded to DECIMALS decimals, so that the noise of float boxes cannot break a tie.
    """
    (x1, y1), (x2, y2) = _centre(first), _centre(second)
    dx, dy = round(x2 - x1, DECIMALS), round(y2 - y1, DECIMALS)
    if dx == 0 and dy == 0:
        return None
    if abs(dx) >= abs(dy):
        return "right" if dx > 0 else "left"
    return "below" if dy > 0 else "above"


def relation_agreement(drawing: Drawing, reference: Drawing) -> float | None:
    """S_rel: the share of comparable pairs whose relation in the drawing is their relation in the reference.

    The pairs are all pairs of devices that both drawings draw, except the pairs whose
    two centres are equal in the reference. None when there is no such pair.
    """
    drawn = {device.name: device for device in drawing.devices}
    pairs = [device for device in reference.devices if device.name in drawn]
    agree = total = 0
    for index, first in enumerate(pairs):
        for second in pairs[index + 1 :]:
            expected = relation(first, second)
            if expected is None:
                continue
            total += 1
            agree += relation(drawn[first.name], drawn[second.name]) == expected
    return agree / total if total else None


def orientation_class(device: PlacedDevice) -> tuple[str, int | None] | None:
    """The orientation of a device, read from its pin points: (direction, side).

    `direction` is the direction from the first to the second axis pin: "right", "left", "down"
    or "up", decided by the larger offset. `side` is 1 or -1 for the side of the axis on which
    the third pin lies, 0 on the axis, and None when the third pin does not exist or is not drawn.
    The axis pins of a MOS are S to D with G beside them, of a BJT E to C with B beside them
    (ORIENTATION_PINS). Other devices use their first three pins in pin order, drawn or not,
    so a hidden pin never shifts the triple.
    None when an axis pin is not drawn or the two axis pins lie on one point.
    """
    points = {pin.name: tuple(pin.position) for pin in device.pins if pin.position is not None}
    names = ORIENTATION_PINS.get(device.kind)
    if names is None:
        names = tuple(pin.name for pin in device.pins)[:3]
    if len(names) < 2 or names[0] not in points or names[1] not in points:
        return None
    start, end = points[names[0]], points[names[1]]
    dx, dy = end[0] - start[0], end[1] - start[1]
    if dx == 0 and dy == 0:
        return None
    if abs(dx) >= abs(dy):
        direction = "right" if dx > 0 else "left"
    else:
        direction = "down" if dy > 0 else "up"
    side = None
    if len(names) > 2 and names[2] in points:
        side = _side(start, end, points[names[2]])
    return (direction, side)


def orientation_agreement(drawing: Drawing, reference: Drawing, method: str = "pins") -> float | None:
    """S_orient: the share of matched devices whose orientation is that of the reference.

    method "pins" compares `orientation_class`. It works for any two symbol sets. When the side
    is unknown in one of the two drawings, only the directions are compared.
    method "fields" compares the `rotation` and `mirror` fields: the literal rule of the paper.
    Devices whose reference orientation is unknown are left out. None when no device is left.
    """
    if method not in ORIENTATION_METHODS:
        raise ValueError(f"method must be one of {ORIENTATION_METHODS}, not {method!r}")
    drawn = {device.name: device for device in drawing.devices}
    agree = total = 0
    for device in reference.devices:
        other = drawn.get(device.name)
        if other is None:
            continue
        if method == "fields":
            expected, found = (device.rotation, device.mirror), (other.rotation, other.mirror)
        else:
            expected, found = orientation_class(device), orientation_class(other)
            if expected is None:
                continue
            if found is not None and None in (expected[1], found[1]):
                expected, found = expected[0], found[0]  # a side is unknown: compare the directions
        total += 1
        agree += found == expected
    return agree / total if total else None


# ---------------------------------------------------------------------------
# One case and the summary
# ---------------------------------------------------------------------------


def score_case(
    output: Schematic | None, reference: Schematic, netlist: Netlist, case: str = "", orientation: str = "pins"
) -> tuple[dict[str, object], list[str]]:
    """Score the drawing `output` of the top cell of `netlist` against `reference`.

    Returns the row with the keys of ROW_KEYS and the problems that make the output invalid.
    `output` None means that the method gave no drawing: the case is invalid.
    An invalid output scores 0 on the four S values. A valid output with no comparable pair or
    device scores 1 on S_rel or S_orient: there is nothing to disagree on.
    The counts of the output are None when they cannot be computed.
    """
    reference_drawing = reference.cells[netlist.top]
    devices = len(netlist.top_cell.devices)
    row: dict[str, object] = dict.fromkeys(ROW_KEYS)
    row.update(case=case, tier=tier(devices), devices=devices)
    row.update(reference_crossings=crossings(reference_drawing), reference_bends=count_bends(reference_drawing))
    measurable, problems = (False, ["no drawing"]) if output is None else _validity(output, netlist)
    drawing = output.cells[netlist.top] if measurable else None
    if drawing is not None:
        row.update(crossings=crossings(drawing), bends=count_bends(drawing), unrelated_hits=unrelated_hits(drawing))
    row.update(valid=not problems, problems=len(problems))
    if problems:
        row.update(dict.fromkeys(SCORE_KEYS, 0.0))
        return row, problems
    s_rel = relation_agreement(drawing, reference_drawing)
    s_orient = orientation_agreement(drawing, reference_drawing, orientation)
    row.update(
        s_cross=count_agreement(row["crossings"], row["reference_crossings"]),
        s_bend=count_agreement(row["bends"], row["reference_bends"]),
        s_rel=1.0 if s_rel is None else s_rel,
        s_orient=1.0 if s_orient is None else s_orient,
    )
    return row, problems


def summarize(rows: list[dict[str, object]]) -> dict[str, dict[str, float | int]]:
    """Tier -> {cases, valid, s_cross, s_bend, s_rel, s_orient}, with "All" for every row.

    `valid` is a percentage. The S values are means over all cases of the tier, invalid ones
    included with 0, as in the paper. A tier without a case is left out.
    The rows must come from `score_case`: `valid` is a bool, and an invalid row already has 0 on every S value.
    """
    summary = {}
    for name in (*TIERS, "All"):
        group = [row for row in rows if name == "All" or row["tier"] == name]
        if not group:
            continue
        values: dict[str, float | int] = {"cases": len(group), "valid": 100 * sum(bool(row["valid"]) for row in group) / len(group)}
        for key in SCORE_KEYS:
            values[key] = statistics.fmean(float(row[key]) for row in group)
        summary[name] = values
    return summary


def _centre(device: PlacedDevice) -> tuple[float, float]:
    box = device.box
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _side(start: Point, end: Point, point: Point) -> int:
    """1 or -1 for the two sides of the line from start to end, 0 on the line. Exact for integers."""
    cross = (end[0] - start[0]) * (point[1] - start[1]) - (end[1] - start[1]) * (point[0] - start[0])
    return (cross > 0) - (cross < 0)


def _meet(first: Segment, second: Segment) -> bool:
    """True when two segments share at least one point. Exact for integers."""
    (a, b), (c, d) = first, second
    if orientation(a, b, c) * orientation(a, b, d) < 0 and orientation(c, d, a) * orientation(c, d, b) < 0:
        return True  # they cross
    return any(point_on_segment(*args) for args in ((c, a, b), (d, a, b), (a, c, d), (b, c, d)))
