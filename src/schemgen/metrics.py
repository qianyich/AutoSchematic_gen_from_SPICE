"""Layout metrics of one drawing: docs/METRICS.md, section 3.

`layout_metrics` returns one dict with the counts of the table of section 3, then the
symmetry of 3.1 (only when pairs are given), then the signal flow of 3.2.

Terms:

- A symbol is a device or a marker. Its box is its `box` field.
- A segment is a straight piece of a wire between two points where the wire ends or changes
  direction. A point inside a straight piece does not split it (`wire_segments`).
- Two boxes overlap when their intersection has a positive area. Boxes that only touch do not.
- A point is strictly inside a box when it is inside the box and not on its edge.

Wire points are integers, so every test between segments uses integer arithmetic and is
exact for any direction. Boxes may be floats: the one test that mixes the two
(`segment_enters_box`) uses fractions, which are exact too.

The tests between segments and between boxes run on pairs whose bounding boxes meet.
`_meeting_pairs` finds them by sorting on x, so a drawing with thousands of segments takes
well under a second.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterator
from fractions import Fraction

from schemgen.schematic import Box, Drawing, PlacedDevice, Point

Segment = tuple[Point, Point]

# The keys of `layout_metrics`, in the order of the table of section 3.
LAYOUT_KEYS = (
    "overlaps",
    "wire_device_hits",
    "crossings",
    "wire_overlaps",
    "bends",
    "wirelength",
    "width",
    "height",
    "area",
    "devices",
    "markers",
    "wires",
    "segments",
)
SYMMETRY_KEYS = ("symmetry_offset", "mirrored_pairs")  # only when pairs are given
FLOW_KEY = "signal_flow"
REFERENCES = ("position", "box-center")
DECIMALS = 6  # wirelength, width, height and area are rounded to this many decimals


def metric_keys(with_pairs: bool = False) -> list[str]:
    """The keys of `layout_metrics`, in order. `with_pairs` adds the symmetry keys."""
    return [*LAYOUT_KEYS, *(SYMMETRY_KEYS if with_pairs else ()), FLOW_KEY]


def layout_metrics(drawing: Drawing, pairs: list[tuple[str, str]] | None = None) -> dict[str, float | int | None]:
    """All metrics of section 3 for one drawing, with the keys of `metric_keys`.

    `pairs` are the symmetric pairs of `symmetry_offsets`. When they are given, the dict
    has `symmetry_offset` (the mean offset) and `mirrored_pairs` (the fraction of mirrored
    pairs). Both are None for an empty list.
    `width`, `height` and `area` are None for a drawing with no symbol and no wire.
    `wirelength`, `width`, `height` and `area` are rounded to DECIMALS decimals. Box values may be
    any float, and a difference of two floats keeps noise in its last digits: without the rounding
    a drawing and the same drawing moved by (1000, -730) could differ in width.
    The drawing must be valid (`validate_drawing`): integer wire points, consecutive points different.
    """
    segments = wire_segments(drawing)
    crossings, wire_overlaps = count_crossings(segments)
    width, height = (None if size is None else round(size, DECIMALS) for size in drawing_size(drawing))
    values: dict[str, float | int | None] = {
        "overlaps": count_overlaps([symbol.box for symbol in (*drawing.devices, *drawing.markers)]),
        "wire_device_hits": count_wire_device_hits(segments, [device.box for device in drawing.devices]),
        "crossings": crossings,
        "wire_overlaps": wire_overlaps,
        "bends": count_bends(drawing),
        "wirelength": round(math.fsum(math.dist(start, end) for start, end in segments), DECIMALS),
        "width": width,
        "height": height,
        "area": None if width is None or height is None else round(width * height, DECIMALS),
        "devices": len(drawing.devices),
        "markers": len(drawing.markers),
        "wires": len(drawing.wires),
        "segments": len(segments),
    }
    if pairs is not None:
        pairs = list(pairs)  # both metrics read every pair, also when an iterator is given
        offsets = symmetry_offsets(drawing, pairs)
        mirrored = mirrored_pairs(drawing, pairs)
        values["symmetry_offset"] = statistics.fmean(offsets) if offsets else None
        values["mirrored_pairs"] = sum(mirrored) / len(mirrored) if mirrored else None
    values[FLOW_KEY] = signal_flow(drawing)
    return values


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------


def wire_segments(drawing: Drawing) -> list[Segment]:
    """Every segment of every wire, as a pair of (x, y) tuples.

    A segment runs between two points where its wire ends or changes direction. A point inside
    a straight piece of a wire does not split it. So the metrics do not change when a writer adds
    such points, for example one at each grid step. Without this rule a crossing at such a point
    would not count. A wire that turns back on itself changes direction: its two pieces are two
    segments, and they overlap.
    """
    segments: list[Segment] = []
    for wire in drawing.wires:
        points = [tuple(point) for point in wire.points]
        start = points[0]
        for previous, point, following in zip(points, points[1:], points[2:]):
            if not _goes_straight_on(previous, point, following):
                segments.append((start, point))
                start = point
        segments.append((start, points[-1]))
    return segments


def _goes_straight_on(previous: Point, point: Point, following: Point) -> bool:
    """True when a wire keeps its direction at `point`: the three points are on one line, and it does not turn back."""
    first = (point[0] - previous[0], point[1] - previous[1])
    second = (following[0] - point[0], following[1] - point[1])
    return first[0] * second[1] - first[1] * second[0] == 0 and first[0] * second[0] + first[1] * second[1] > 0


def orientation(p: Point, q: Point, r: Point) -> int:
    """The sign of the cross product (q - p) x (r - p): 0 when the three points are on one line,
    1 or -1 for the two sides of the line through p and q. Exact for integers.
    """
    cross = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return (cross > 0) - (cross < 0)


def segments_cross(first: Segment, second: Segment) -> bool:
    """True when two segments share exactly one point and the point is an end of neither.

    That is the case exactly when the ends of each segment lie strictly on the two sides of
    the line through the other one. A T (one end on the other segment) is not a crossing.
    """
    (a, b), (c, d) = first, second
    return orientation(a, b, c) * orientation(a, b, d) < 0 and orientation(c, d, a) * orientation(c, d, b) < 0


def segments_overlap(first: Segment, second: Segment) -> bool:
    """True when two segments share more than one point: they lie on one line and share a piece of it.

    On one line, the order of the points along the line is the order of their (x, y) tuples.
    Two segments that only meet at an end share one point and do not overlap.
    """
    (a, b), (c, d) = first, second
    if orientation(a, b, c) or orientation(a, b, d):
        return False
    return max(min(a, b), min(c, d)) < min(max(a, b), max(c, d))


def boxes_overlap(first: Box, second: Box) -> bool:
    """True when the intersection of two boxes has a positive area. Boxes that only touch do not overlap."""
    return min(first[2], second[2]) > max(first[0], second[0]) and min(first[3], second[3]) > max(first[1], second[1])


def segment_enters_box(segment: Segment, box: Box) -> bool:
    """True when some point of the segment is strictly inside the box.

    Method: clip the segment to the closed box, then test the midpoint of the part that is
    left. This is exact. The box is convex: if any point P of the part is strictly inside,
    then so is every point between P and an end of the part, that end excepted. The midpoint
    is such a point, or P itself when the part is a single point. The clip uses fractions,
    which represent the integer points and every float of the box without rounding.
    """
    (x0, y0), (x1, y1) = segment
    xmin, ymin, xmax, ymax = box
    if max(x0, x1) <= xmin or min(x0, x1) >= xmax or max(y0, y1) <= ymin or min(y0, y1) >= ymax:
        return False  # quick exit: the segment stays on or beyond one edge of the box
    low, high = Fraction(0), Fraction(1)  # the part of the segment in the box: start + t * (end - start), low <= t <= high
    for start, end, box_low, box_high in ((x0, x1, xmin, xmax), (y0, y1, ymin, ymax)):
        if start == end:
            continue  # constant on this axis, and inside the range of the box (the quick exit above)
        enter, leave = sorted(((Fraction(box_low) - start) / (end - start), (Fraction(box_high) - start) / (end - start)))
        low, high = max(low, enter), min(high, leave)
    if low > high:
        return False
    middle = (low + high) / 2
    x, y = x0 + middle * (x1 - x0), y0 + middle * (y1 - y0)
    return xmin < x < xmax and ymin < y < ymax


def _meeting_pairs(boxes: list[Box]) -> Iterator[tuple[int, int]]:
    """Each pair (i, j), i < j, of boxes that share a point, edges included.

    The boxes are sorted by xmin. The scan for one box stops at the first box that starts
    to the right of it, so the time grows with the number of pairs whose x ranges meet,
    not with the square of the number of boxes.
    """
    order = sorted(range(len(boxes)), key=lambda index: boxes[index][0])
    for position, i in enumerate(order):
        _, ymin, xmax, ymax = boxes[i]
        later = position + 1
        while later < len(order) and boxes[order[later]][0] <= xmax:
            j = order[later]
            if boxes[j][1] <= ymax and boxes[j][3] >= ymin:
                yield (i, j) if i < j else (j, i)
            later += 1


def _segment_box(segment: Segment) -> Box:
    (x0, y0), (x1, y1) = segment
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


# ---------------------------------------------------------------------------
# The metrics of the table
# ---------------------------------------------------------------------------


def count_overlaps(boxes: list[Box]) -> int:
    """Number of pairs of symbol boxes that overlap."""
    return sum(boxes_overlap(boxes[i], boxes[j]) for i, j in _meeting_pairs(boxes))


def count_wire_device_hits(segments: list[Segment], device_boxes: list[Box]) -> int:
    """Number of (segment, device) pairs where some point of the segment is strictly inside the device box."""
    boxes = [_segment_box(segment) for segment in segments] + device_boxes
    split = len(segments)  # boxes[:split] are segments, boxes[split:] are devices
    return sum(
        segment_enters_box(segments[i], boxes[j]) for i, j in _meeting_pairs(boxes) if i < split <= j
    )


def count_crossings(segments: list[Segment]) -> tuple[int, int]:
    """(crossings, wire overlaps): the pairs of segments that share exactly one point, which is an end of
    neither, and the pairs that share more than one point. Any two segments count, also of one wire or one net.
    """
    boxes = [_segment_box(segment) for segment in segments]
    crossings = overlaps = 0
    for i, j in _meeting_pairs(boxes):
        crossings += segments_cross(segments[i], segments[j])
        overlaps += segments_overlap(segments[i], segments[j])
    return crossings, overlaps


def count_bends(drawing: Drawing) -> int:
    """Number of points where exactly two segment ends meet, the two segments are not on one line,
    and no device pin and no marker is at the point.

    Bends are counted on the drawing, not per wire: a corner counts once, whether it lies inside
    one wire or where two wires meet. A wire that is cut on a straight line adds no bend.
    """
    far_ends: dict[Point, list[Point]] = {}  # point -> the other end of each segment that ends there
    for start, end in wire_segments(drawing):
        far_ends.setdefault(start, []).append(end)
        far_ends.setdefault(end, []).append(start)
    occupied = {tuple(pin.position) for device in drawing.devices for pin in device.pins if pin.position is not None}
    occupied |= {tuple(marker.position) for marker in drawing.markers}
    return sum(
        len(ends) == 2 and point not in occupied and orientation(point, ends[0], ends[1]) != 0
        for point, ends in far_ends.items()
    )


def drawing_size(drawing: Drawing) -> tuple[float | None, float | None]:
    """(width, height) of the bounding box of all symbol boxes and all wire points. Labels are not part of it.

    (None, None) for a drawing with no symbol and no wire.
    """
    xs: list[float] = []
    ys: list[float] = []
    for symbol in (*drawing.devices, *drawing.markers):
        xs += [symbol.box[0], symbol.box[2]]
        ys += [symbol.box[1], symbol.box[3]]
    for wire in drawing.wires:
        xs += [point[0] for point in wire.points]
        ys += [point[1] for point in wire.points]
    if not xs:
        return None, None
    return max(xs) - min(xs), max(ys) - min(ys)


# ---------------------------------------------------------------------------
# Symmetry (3.1)
# ---------------------------------------------------------------------------


def symmetry_offsets(drawing: Drawing, pairs: list[tuple[str, str]], reference: str = "position") -> list[float]:
    """The offset of each pair (a, b) of device names from a mirror image about one vertical axis.

    The reference point of a device is its `position`, or the centre of its box when
    `reference` is "box-center". With the reference points (xa, ya) and (xb, yb):

    - the axis is the median of (xa + xb) / 2 over all pairs,
    - the offset of a pair is |ya - yb| + |(xa + xb) / 2 - axis|.

    Raises ValueError for an unknown reference and for a name that is no device of the drawing.
    """
    if reference not in REFERENCES:
        raise ValueError(f"reference must be one of {REFERENCES}, not {reference!r}")
    pairs = list(pairs)  # read twice below, also when an iterator is given
    devices = _devices_of_pairs(drawing, pairs)
    points = [(_reference_point(devices[a], reference), _reference_point(devices[b], reference)) for a, b in pairs]
    centres = [(xa + xb) / 2 for (xa, _), (xb, _) in points]
    if not centres:
        return []
    axis = statistics.median(centres)
    return [float(abs(ya - yb) + abs(centre - axis)) for ((_, ya), (_, yb)), centre in zip(points, centres)]


def mirrored_pairs(drawing: Drawing, pairs: list[tuple[str, str]]) -> list[bool]:
    """For each pair: True when the two devices have the same rotation and a different mirror."""
    pairs = list(pairs)  # read twice below, also when an iterator is given
    devices = _devices_of_pairs(drawing, pairs)
    return [
        devices[a].rotation == devices[b].rotation and devices[a].mirror != devices[b].mirror for a, b in pairs
    ]


def _devices_of_pairs(drawing: Drawing, pairs: list[tuple[str, str]]) -> dict[str, PlacedDevice]:
    """Device name -> device. Raises ValueError for a name in the pairs that is no device of the drawing."""
    devices = {device.name: device for device in drawing.devices}
    unknown = [name for pair in pairs for name in pair if name not in devices]
    if unknown:
        raise ValueError(f"the drawing {drawing.name!r} has no device named {unknown[0]!r}")
    return devices


def _reference_point(device: PlacedDevice, reference: str) -> tuple[float, float]:
    if reference == "box-center":
        return ((device.box[0] + device.box[2]) / 2, (device.box[1] + device.box[3]) / 2)
    return device.position


# ---------------------------------------------------------------------------
# Signal flow (3.2)
# ---------------------------------------------------------------------------


def signal_flow(drawing: Drawing, inputs: list[str] | None = None, outputs: list[str] | None = None) -> float | None:
    """The fraction of signal paths that run left to right, or None when no signal path is counted.

    `inputs` and `outputs` are port names. By default they are the ports with direction
    "input" and "output".

    - A signal path is a pair (input, output) of two ports such that the output can be
      reached from the input through devices, without a supply or ground net. The nets of
      a device are the `net` fields of its pins. Supply and ground nets carry a supply or
      ground marker. A path never starts, passes or ends on such a net.
    - The x of a port is the mean x of its port markers, or without a port marker the mean
      x of the drawn pins on its net. A path with a port that has neither is not counted.
    - A path runs left to right when x(output) > x(input).

    Raises ValueError for a name that is no port of the drawing.
    """
    ports = {port.name: port.direction for port in drawing.ports}
    # Lists, because both are read several times, also when an iterator is given.
    inputs = [name for name, direction in ports.items() if direction == "input"] if inputs is None else list(inputs)
    outputs = [name for name, direction in ports.items() if direction == "output"] if outputs is None else list(outputs)
    unknown = [name for name in (*inputs, *outputs) if name not in ports]
    if unknown:
        raise ValueError(f"the drawing {drawing.name!r} has no port named {unknown[0]!r}")
    rails = {marker.net for marker in drawing.markers if marker.kind in ("supply", "ground")}
    neighbours = _net_neighbours(drawing)
    paths = []
    for source in dict.fromkeys(inputs):
        reached = _reachable(source, neighbours, rails)
        paths += [(source, target) for target in dict.fromkeys(outputs) if target != source and target in reached]
    xs = {port: _port_x(drawing, port) for port in (*inputs, *outputs)}
    judged = [(source, target) for source, target in paths if xs[source] is not None and xs[target] is not None]
    if not judged:
        return None
    return sum(xs[target] > xs[source] for source, target in judged) / len(judged)


def _net_neighbours(drawing: Drawing) -> dict[str, set[str]]:
    """Net -> the nets that one device joins it to."""
    neighbours: dict[str, set[str]] = {}
    for device in drawing.devices:
        nets = {pin.net for pin in device.pins}
        for net in nets:
            neighbours.setdefault(net, set()).update(nets - {net})
    return neighbours


def _reachable(start: str, neighbours: dict[str, set[str]], rails: set[str]) -> set[str]:
    """The nets that can be reached from `start` through devices without entering a supply or ground net."""
    if start in rails:
        return set()
    reached, todo = {start}, [start]
    while todo:
        for net in neighbours.get(todo.pop(), ()):
            if net not in reached and net not in rails:
                reached.add(net)
                todo.append(net)
    return reached


def _port_x(drawing: Drawing, port: str) -> float | None:
    """The mean x of the port markers of a port, else of the drawn pins on its net. None without either."""
    xs = [marker.position[0] for marker in drawing.markers if marker.kind == "port" and marker.net == port]
    if not xs:
        xs = [pin.position[0] for device in drawing.devices for pin in device.pins if pin.position is not None and pin.net == port]
    return statistics.fmean(xs) if xs else None
