"""Draw a schematic file as an SVG picture with circuit symbols (T4 renderer).

The renderer reads only the schematic file (docs/FORMAT.md 2). It never uses `rotation` and
`mirror`: a converted reference stores them in the convention of its own symbol library, and
FORMAT 2.6 says only the pin points tell the orientation. Each symbol is fitted to the stored pin
points of its device instead, so the same code draws generated drawings, the Core40 references,
the AMSchem outputs and the Analog Canvas gallery, whatever their coordinate scale.

Symbols
    nmos, pmos   channel, gate plate and gate lead, an arrow on the source (out for nmos, in for pmos),
                 the body lead when B is drawn. The channel runs from D to S; the gate side is the side of G.
    npn, pnp     base bar, slanted collector and emitter, an arrow on the emitter (out for npn, in for pnp).
    resistor, capacitor, inductor, diode, vsource (+ and -), isource (arrow from + to -), bsource,
    vcvs and vccs (diamond), switch: drawn along the line from their first to their second drawn pin.
    block, subckt  a triangle when three pins sit on two opposite edges of the box (op-amp, comparator),
                 else a rectangle with its pin names.
    Anything the fit cannot read (missing pins, a gate on the channel line) falls back to a labelled box.
Markers
    ground: three bars. supply: a bar and the net name. port: an open circle and the net name.
    The marker points away from its pin towards the centre of its box.
Wires and labels
    Wires are polylines. A dot marks every point where three or more wire ends, pins and markers of
    one net meet (FORMAT 2.4: crossing wires never connect, so crossings get no dot). Where a
    horizontal and a vertical segment of two wires cross inside both, the horizontal one jumps over
    the other with a small arc (a hop), unless `hops` is off. A hop shrinks to keep clear of the
    corner of the wire that it jumps over and of the dots, pins, port circles and other wires above
    it, and is left out where it would be too small. A crossing on which a wire ends gets no hop
    (FORMAT 2.4 rule 3), and a crossing with a diagonal segment stays plain. A hop changes the
    picture only.
    Net labels are drawn in their own colour: a reader can tell a wired net from a net joined by name.

Sizes: one unit is 1/40 of the median pin span of the devices, the height of a MOS in the simple
layout. Line widths, fonts and markers are multiples of it.
"""

from __future__ import annotations

import html
import math
from dataclasses import dataclass
from pathlib import Path

from schemgen.schematic import Drawing, Marker, PlacedDevice, Schematic, load_schematic

Point = tuple[float, float]

TRANSISTOR_PINS = {"nmos": ("D", "G", "S"), "pmos": ("D", "G", "S"), "npn": ("C", "B", "E"), "pnp": ("C", "B", "E")}
TWO_PIN_KINDS = ("resistor", "capacitor", "inductor", "diode", "vsource", "isource", "bsource", "vcvs", "vccs", "switch")


@dataclass
class RenderOptions:
    width: int = 900  # pixels; sets the title size, and the picture size when fixed_size is set
    # False: no width or height in the file, so the picture fills whatever shows it (a browser
    # window, an <img> of any width). True: a fixed width x height in pixels, e.g. for a report figure.
    fixed_size: bool = False
    title: str | None = None
    device_names: bool = True
    supply_names: bool = True
    ink: str = "#111111"  # symbols and wires
    label_colour: str = "#1f5fbf"  # net labels: nets joined by name
    port_colour: str = "#7b1fa2"
    name_colour: str = "#555555"  # device names
    background: str = "#ffffff"
    # "auto": keep the stored label text positions of converted drawings (human or AMSchem) and
    # place the labels of generated drawings beside their anchor where they cover the least;
    # "stored": always keep them; "free": always place them.
    label_placement: str = "auto"
    hops: bool = True  # a small arc where a horizontal wire crosses a vertical wire


CONVERTED_SOURCES = ("analog-canvas", "geometry-ir")
HOP_RADIUS = 3.0  # units: half the width of a hop, shrunk when crossings, wire ends or dots are closer
HOP_SMALLEST = 1.5  # units: a hop that would be smaller is left out, a plain crossing is clearer
HOP_GAP = 0.5  # units: the least white between the ink of a hop and the ink of a dot, pin or other wire above it
JUNCTION_DOT = 1.8  # units: radius of the dot where wires connect
LABEL_DOT = 1.0  # units: radius of the dot at the anchor of a net label
PORT_RADIUS = 2.4  # units: radius of the circle of a port marker


# ---------------------------------------------------------------------------
# Small vector helpers
# ---------------------------------------------------------------------------


def _add(a: Point, b: Point, k: float = 1.0) -> Point:
    return (a[0] + k * b[0], a[1] + k * b[1])


def _sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1])


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _sign(v: float) -> int:
    return 1 if v > 0 else -1 if v < 0 else 0


def _axis(v: Point) -> Point | None:
    """The horizontal or vertical unit vector closest to v."""
    if v == (0, 0):
        return None
    return (_sign(v[0]), 0) if abs(v[0]) >= abs(v[1]) else (0, _sign(v[1]))


class _Frame:
    """Local coordinates (n, t): a point is origin + n * n_axis + t * t_axis."""

    def __init__(self, origin: Point, n_axis: Point, t_axis: Point):
        self.origin, self.n_axis, self.t_axis = origin, n_axis, t_axis

    def __call__(self, n: float, t: float) -> Point:
        return _add(_add(self.origin, self.n_axis, n), self.t_axis, t)

    def local(self, p: Point) -> Point:
        d = _sub(p, self.origin)
        return (_dot(d, self.n_axis), _dot(d, self.t_axis))


# ---------------------------------------------------------------------------
# SVG output
# ---------------------------------------------------------------------------


class _Svg:
    def __init__(self, unit: float, options: RenderOptions):
        self.unit, self.options, self.parts = unit, options, []
        self.stroke = 1.1 * unit

    @staticmethod
    def _pts(points: list[Point]) -> str:
        return " ".join(f"{_n(x)},{_n(y)}" for x, y in points)

    def line(self, points: list[Point], colour: str | None = None, width: float | None = None) -> None:
        if len(points) >= 2:
            self.parts.append(
                f'<polyline points="{self._pts(points)}" fill="none" stroke="{colour or self.options.ink}" '
                f'stroke-width="{_n((width or self.stroke))}" stroke-linejoin="round" stroke-linecap="round"/>'
            )

    def polygon(self, points: list[Point], fill: str | None = None, colour: str | None = None) -> None:
        ink = colour or self.options.ink
        self.parts.append(
            f'<polygon points="{self._pts(points)}" fill="{fill or ink}" stroke="{ink}" '
            f'stroke-width="{_n(self.stroke)}" stroke-linejoin="round"/>'
        )

    def circle(self, centre: Point, radius: float, fill: str = "none", colour: str | None = None) -> None:
        self.parts.append(
            f'<circle cx="{_n(centre[0])}" cy="{_n(centre[1])}" r="{_n(radius)}" fill="{fill}" '
            f'stroke="{colour or self.options.ink}" stroke-width="{_n(self.stroke)}"/>'
        )

    def path(self, d: str) -> None:
        self.parts.append(
            f'<path d="{d}" fill="none" stroke="{self.options.ink}" stroke-width="{_n(self.stroke)}" '
            f'stroke-linejoin="round" stroke-linecap="round"/>'
        )

    def text(self, at: Point, text: str, size: float, colour: str, anchor: str = "start", baseline: str = "middle") -> None:
        self.parts.append(
            f'<text x="{_n(at[0])}" y="{_n(at[1])}" font-size="{_n(size)}" fill="{colour}" '
            f'text-anchor="{anchor}" dominant-baseline="{baseline}">{html.escape(text)}</text>'
        )

    def arrow(self, tip: Point, direction: Point, length: float, half_width: float, colour: str | None = None) -> None:
        """A filled arrow head with its tip at `tip`, pointing along the unit vector `direction`."""
        back = _add(tip, direction, -length)
        normal = (-direction[1], direction[0])
        self.polygon([tip, _add(back, normal, half_width), _add(back, normal, -half_width)], colour=colour)


def _n(value: float) -> str:
    """A coordinate or length for SVG: at most two decimals, no exponent."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _unit_vector(a: Point, b: Point) -> Point:
    d = _sub(b, a)
    length = math.hypot(*d)
    return (d[0] / length, d[1] / length) if length else (0.0, 0.0)


def _anchor_away(direction: Point) -> tuple[str, str]:
    """Text anchor and baseline for text placed beyond a point in `direction`."""
    if abs(direction[0]) >= abs(direction[1]):
        return ("start" if direction[0] > 0 else "end"), "middle"
    return "middle", ("hanging" if direction[1] > 0 else "auto")


# ---------------------------------------------------------------------------
# Devices
# ---------------------------------------------------------------------------


def _pins(device: PlacedDevice) -> dict[str, Point]:
    return {pin.name: tuple(pin.position) for pin in device.pins if pin.position is not None}


def _name_beside(svg: _Svg, frame: _Frame, n: float, t: float, name: str) -> None:
    if not svg.options.device_names:
        return
    anchor, baseline = _anchor_away(frame.n_axis)
    svg.text(frame(n, t), name, 8.5 * svg.unit, svg.options.name_colour, anchor, baseline)


def _transistor(svg: _Svg, device: PlacedDevice) -> bool:
    a_name, g_name, b_name = TRANSISTOR_PINS[device.kind]
    pins = _pins(device)
    if not all(name in pins for name in (a_name, g_name, b_name)):
        return False
    a, g, b = pins[a_name], pins[g_name], pins[b_name]
    t_axis = _axis(_sub(b, a))
    if t_axis is None:
        return False
    n_axis = (-t_axis[1], t_axis[0])
    if _dot(_sub(a, g), n_axis) + _dot(_sub(b, g), n_axis) < 0:
        n_axis = (-n_axis[0], -n_axis[1])
    frame = _Frame(g, n_axis, t_axis)
    (na, ta), (nb, tb) = frame.local(a), frame.local(b)
    w, length = (na + nb) / 2, tb - ta
    if w <= 0 or length <= 0 or min(na, nb) <= 0:
        return False  # the gate is on or beyond the channel line: not a shape we can read
    tm = (ta + tb) / 2
    s = min(w, length) / 30  # symbol scale; 1 for the 30 x 40 MOS of the gallery
    if device.kind in ("nmos", "pmos"):
        n_plate, n_chan = 0.45 * w, 0.62 * w
        t1, t2 = tm - 0.25 * length, tm + 0.25 * length
        svg.line([frame(n_chan, tm - 0.38 * length), frame(n_chan, tm + 0.38 * length)])  # channel
        svg.line([frame(n_plate, tm - 0.3 * length), frame(n_plate, tm + 0.3 * length)])  # gate plate
        svg.line([frame(n_chan, t1), frame(na, t1), frame(na, ta)])  # drain
        svg.line([frame(n_chan, t2), frame(nb, t2), frame(nb, tb)])  # source
        # the gate pin is the origin of the frame; it normally faces the middle of the plate
        if abs(tm) <= 0.3 * length:
            svg.line([frame(0, 0), frame(n_plate, 0)])
        else:
            t_end = tm - math.copysign(0.3 * length, tm)
            svg.line([frame(0, 0), frame(n_plate / 2, 0), frame(n_plate / 2, t_end), frame(n_plate, t_end)])
        mid = (n_chan + nb) / 2
        out = device.kind == "nmos"
        tip = frame(mid + (2.5 * s if out else -2.5 * s), t2)
        svg.arrow(tip, n_axis if out else (-n_axis[0], -n_axis[1]), 5 * s, 2.6 * s)
        body = pins.get("B")
        if body is not None:
            nbody, tbody = frame.local(body)
            if nbody > n_chan:
                svg.line([frame(n_chan, tm), frame(nbody, tm), frame(nbody, tbody)])
            else:
                svg.line([frame(n_chan, tm), body])
        _name_beside(svg, frame, max(na, nb) + 3 * s, tm, device.name)
        return True
    # bipolar
    n_bar = 0.5 * w
    svg.line([frame(n_bar, tm - 0.3 * length), frame(n_bar, tm + 0.3 * length)])
    svg.line([frame(0, 0), frame(n_bar, 0)] if abs(tm) <= 0.3 * length else [frame(0, 0), frame(n_bar, tm)])
    t_ca, t_ea = tm - 0.3 * length, tm + 0.3 * length
    c_elbow = frame(na, t_ca) if ta < t_ca else a
    e_elbow = frame(nb, t_ea) if tb > t_ea else b
    svg.line([frame(n_bar, tm - 0.1 * length), c_elbow, a])
    start = frame(n_bar, tm + 0.1 * length)
    svg.line([start, e_elbow, b])
    direction = _unit_vector(start, e_elbow)
    if device.kind == "npn":
        svg.arrow(_add(start, _sub(e_elbow, start), 0.85), direction, 5 * s, 2.6 * s)
    else:
        svg.arrow(_add(start, _sub(e_elbow, start), 0.3), (-direction[0], -direction[1]), 5 * s, 2.6 * s)
    _name_beside(svg, frame, max(na, nb) + 3 * s, tm, device.name)
    return True


def _two_terminal(svg: _Svg, device: PlacedDevice) -> bool:
    drawn = [tuple(p.position) for p in device.pins if p.position is not None]
    if len(drawn) < 2:
        return False
    p1, p2 = drawn[0], drawn[1]
    length = math.hypot(*_sub(p2, p1))
    if length == 0:
        return False
    u = _unit_vector(p1, p2)
    v = (-u[1], u[0])
    c = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)

    def at(along: float, across: float = 0.0) -> Point:
        return _add(_add(c, u, along), v, across)

    kind = device.kind
    side = 0.0  # half width of the body, for the name
    if kind == "resistor":
        hb, amp, teeth = 0.3 * length, 0.12 * length, 6
        points = [p1, at(-hb)]
        for k in range(teeth):
            points.append(at(-hb + (k + 0.5) * 2 * hb / teeth, amp if k % 2 == 0 else -amp))
        points += [at(hb), p2]
        svg.line(points)
        side = amp
    elif kind == "capacitor":
        gap, half = 0.07 * length, 0.22 * length
        x0, y0, x1, y1 = device.box
        plate = abs(_dot((x1 - x0, y1 - y0), (abs(v[0]), abs(v[1]))))  # box size across the axis
        if length < 0.8 * plate:
            gap, half = length / 2, plate / 2  # the pins are the plates (Core40 references)
            near, far = p1, p2
        else:
            near, far = at(-gap), at(gap)
            svg.line([p1, near])
            svg.line([far, p2])
        # each plate passes through its lead end, so a pin on a plate is a vertex of the plate
        svg.line([_add(near, v, -half), near, _add(near, v, half)], width=1.6 * svg.stroke)
        svg.line([_add(far, v, -half), far, _add(far, v, half)], width=1.6 * svg.stroke)
        side = half
    elif kind == "inductor":
        hb, bumps = 0.32 * length, 4
        r = hb / bumps
        d = f"M{_n(p1[0])},{_n(p1[1])} L{_n(at(-hb)[0])},{_n(at(-hb)[1])}"
        for k in range(bumps):
            end = at(-hb + (k + 1) * 2 * r)
            d += f" A{_n(r)},{_n(r)} 0 0 1 {_n(end[0])},{_n(end[1])}"
        d += f" L{_n(p2[0])},{_n(p2[1])}"
        svg.path(d)
        side = r
    elif kind == "diode":
        hb, half = 0.15 * length, 0.18 * length
        svg.line([p1, at(-hb)])
        svg.line([at(hb), p2])
        svg.polygon([at(-hb, -half), at(-hb, half), at(hb)], fill="none")
        svg.line([at(hb, -half), at(hb, half)])
        side = half
    elif kind in ("vsource", "isource"):
        r = 0.27 * length
        svg.line([p1, at(-r)])
        svg.line([at(r), p2])
        svg.circle(c, r)
        if kind == "vsource":
            k = 0.18 * r
            plus, minus = at(-0.5 * r), at(0.5 * r)
            svg.line([_add(plus, u, -k), _add(plus, u, k)])
            svg.line([_add(plus, v, -k), _add(plus, v, k)])
            svg.line([_add(minus, v, -k), _add(minus, v, k)])
        else:
            svg.line([at(-0.6 * r), at(0.35 * r)])
            svg.arrow(at(0.62 * r), u, 0.35 * r, 0.2 * r)
        side = r
    elif kind in ("bsource", "vcvs", "vccs"):
        r = 0.27 * length
        svg.line([p1, at(-r)])
        svg.line([at(r), p2])
        svg.polygon([at(-r), at(0, r), at(r), at(0, -r)], fill="none")
        if kind == "vccs":
            svg.line([at(-0.55 * r), at(0.3 * r)])
            svg.arrow(at(0.55 * r), u, 0.3 * r, 0.18 * r)
        else:
            k = 0.16 * r
            plus, minus = at(-0.45 * r), at(0.45 * r)
            svg.line([_add(plus, u, -k), _add(plus, u, k)])
            svg.line([_add(plus, v, -k), _add(plus, v, k)])
            svg.line([_add(minus, v, -k), _add(minus, v, k)])
        for pin in device.pins[2:]:
            if pin.position is not None:  # a drawn control pin: a thin lead to the diamond
                svg.line([tuple(pin.position), c], width=0.6 * svg.stroke)
        side = r
    elif kind == "switch":
        hb = 0.22 * length
        dot = 0.05 * length
        svg.line([p1, at(-hb + dot)])
        svg.line([at(hb + dot), p2])
        svg.circle(at(-hb), dot)
        svg.circle(at(hb), dot)
        svg.line([at(-hb + dot * 0.7, -dot * 0.7), at(hb, -0.3 * length)])
        side = 0.3 * length
    else:
        return False
    if svg.options.device_names:
        across = v if (v[0] > 0.5 or (abs(v[0]) <= 0.5 and v[1] < 0)) else (-v[0], -v[1])
        spot = _add(c, across, side + 3 * svg.unit)
        anchor, baseline = _anchor_away(across)
        svg.text(spot, device.name, 8.5 * svg.unit, svg.options.name_colour, anchor, baseline)
    return True


def _on_edge(p: Point, box, tolerance: float) -> str | None:
    x0, y0, x1, y1 = box
    if abs(p[0] - x0) <= tolerance:
        return "left"
    if abs(p[0] - x1) <= tolerance:
        return "right"
    if abs(p[1] - y0) <= tolerance:
        return "top"
    if abs(p[1] - y1) <= tolerance:
        return "bottom"
    return None


OPPOSITE = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}


def _block(svg: _Svg, device: PlacedDevice) -> None:
    x0, y0, x1, y1 = device.box
    drawn = [(pin.name, tuple(pin.position)) for pin in device.pins if pin.position is not None]
    tolerance = 0.02 * max(x1 - x0, y1 - y0, 1)
    edges = [_on_edge(p, device.box, tolerance) for _name, p in drawn]
    centre = ((x0 + x1) / 2, (y0 + y1) / 2)
    triangle = None
    if len(drawn) == 3 and None not in edges:
        for k, edge in enumerate(edges):
            others = [e for j, e in enumerate(edges) if j != k]
            if others[0] == others[1] == OPPOSITE[edge]:
                apex = drawn[k][1]
                base = {"left": [(x0, y0), (x0, y1)], "right": [(x1, y0), (x1, y1)],
                        "top": [(x0, y0), (x1, y0)], "bottom": [(x0, y1), (x1, y1)]}[OPPOSITE[edge]]
                apex = {"left": (x0, apex[1]), "right": (x1, apex[1]), "top": (apex[0], y0), "bottom": (apex[0], y1)}[edge]
                triangle = [base[0], apex, base[1]]
    if triangle:
        svg.polygon(triangle, fill="none")
        centre = ((triangle[0][0] + triangle[1][0] + triangle[2][0]) / 3, (triangle[0][1] + triangle[1][1] + triangle[2][1]) / 3)
    else:
        svg.polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill="none")
        inward = {"left": (1, 0), "right": (-1, 0), "top": (0, 1), "bottom": (0, -1)}
        for (name, p), edge in zip(drawn, edges):
            if edge is None:
                svg.circle(p, 1.2 * svg.unit, fill=svg.options.ink)
                continue
            direction = inward[edge]
            anchor, baseline = _anchor_away(direction)
            svg.text(_add(p, direction, 2 * svg.unit), name, 6 * svg.unit, svg.options.name_colour, anchor, baseline)
    if svg.options.device_names:
        size = min(8.5 * svg.unit, 0.25 * min(x1 - x0, y1 - y0) or 8.5 * svg.unit)
        svg.text(centre, device.name, max(size, 5 * svg.unit), svg.options.ink, "middle", "middle")


def _device(svg: _Svg, device: PlacedDevice) -> None:
    if device.kind in TRANSISTOR_PINS and _transistor(svg, device):
        return
    if device.kind in TWO_PIN_KINDS and _two_terminal(svg, device):
        return
    _block(svg, device)


# ---------------------------------------------------------------------------
# Markers, wires, labels
# ---------------------------------------------------------------------------


UP, DOWN, LEFT, RIGHT = (0, -1), (0, 1), (-1, 0), (1, 0)


def _occupied(drawing: Drawing) -> dict[Point, set[Point]]:
    """For each wire end and drawn pin: the directions in which a wire or the device body leaves it."""
    taken: dict[Point, set[Point]] = {}
    for wire in drawing.wires:
        points = [tuple(p) for p in wire.points]
        for end, neighbour in ((points[0], points[1]), (points[-1], points[-2])):
            direction = _axis(_sub(neighbour, end))
            if direction:
                taken.setdefault(end, set()).add(direction)
    for device in drawing.devices:
        centre = ((device.box[0] + device.box[2]) / 2, (device.box[1] + device.box[3]) / 2)
        for pin in device.pins:
            if pin.position is not None:
                direction = _axis(_sub(centre, tuple(pin.position)))
                if direction:
                    taken.setdefault(tuple(pin.position), set()).add(direction)
    return taken


def _marker_direction(marker: Marker, taken: set[Point]) -> Point:
    """Supply points up and ground down when that side is free; a port points away from its wire."""
    p = tuple(marker.position)
    x0, y0, x1, y1 = marker.box
    from_box = _axis(_sub(((x0 + x1) / 2, (y0 + y1) / 2), p))
    if marker.kind == "supply":
        order = [UP, from_box, LEFT, RIGHT, DOWN]
    elif marker.kind == "ground":
        order = [DOWN, from_box, LEFT, RIGHT, UP]
    else:
        away = [(-d[0], -d[1]) for d in sorted(taken)] if len(taken) == 1 else []
        order = [*away, from_box, LEFT, RIGHT, UP, DOWN]
    for direction in order:
        if direction is not None and direction not in taken:
            return direction
    return order[0] if order[0] is not None else DOWN


def _marker(svg: _Svg, marker: Marker, ground_names: bool, taken: set[Point]) -> None:
    p = tuple(marker.position)
    x0, y0, x1, y1 = marker.box
    d = _marker_direction(marker, taken)
    v = (-d[1], d[0])
    reach = max(abs(_dot(_sub(corner, p), d)) for corner in ((x0, y0), (x1, y1), (x0, y1), (x1, y0)))
    across = max(abs(_dot(_sub(corner, p), v)) for corner in ((x0, y0), (x1, y1), (x0, y1), (x1, y0)))
    unit = svg.unit
    reach = min(max(reach, 10 * unit), 16 * unit)
    half = min(max(across, 6 * unit), 10 * unit)
    if marker.kind == "ground":
        k = 0.45 * reach
        svg.line([p, _add(p, d, k)])
        for f, w in ((k, 1.0), (k + 0.28 * reach, 0.62), (k + 0.56 * reach, 0.25)):
            m = _add(p, d, f)
            svg.line([_add(m, v, -w * half), _add(m, v, w * half)])
        if ground_names:
            anchor, baseline = _anchor_away(d)
            svg.text(_add(p, d, reach + 3 * unit), marker.net, 6.5 * unit, svg.options.name_colour, anchor, baseline)
    elif marker.kind == "supply":
        k = 0.7 * reach
        svg.line([p, _add(p, d, k)])
        m = _add(p, d, k)
        svg.line([_add(m, v, -half), _add(m, v, half)], width=1.4 * svg.stroke)
        if svg.options.supply_names:
            anchor, baseline = _anchor_away(d)
            svg.text(_add(m, d, 2.5 * unit), marker.net, 7 * unit, svg.options.ink, anchor, baseline)
    else:
        r = PORT_RADIUS * unit
        svg.circle(p, r, fill=svg.options.background, colour=svg.options.port_colour)
        anchor, baseline = _anchor_away(d)
        svg.text(_add(p, d, r + 2.5 * unit), marker.net, 8.5 * unit, svg.options.port_colour, anchor, baseline)


def _junctions(drawing: Drawing) -> list[Point]:
    """Points where three or more wire ends, drawn pins and markers of one net meet."""
    arms: dict[tuple[str, Point], int] = {}

    def add(net: str, point) -> None:
        key = (net, tuple(point))
        arms[key] = arms.get(key, 0) + 1

    for wire in drawing.wires:
        add(wire.net, wire.points[0])
        add(wire.net, wire.points[-1])
    wire_ends = {key for key in arms}
    for device in drawing.devices:
        for pin in device.pins:
            if pin.position is not None:
                add(pin.net, pin.position)
    for marker in drawing.markers:
        add(marker.net, marker.position)
    return [point for (net, point), count in arms.items() if count >= 3 and (net, point) in wire_ends]


def _straight(a: Point, point: Point, b: Point) -> bool:
    """`point` lies strictly between `a` and `b` on one horizontal or vertical line."""
    if a[1] == point[1] == b[1]:
        return (a[0] - point[0]) * (b[0] - point[0]) < 0
    if a[0] == point[0] == b[0]:
        return (a[1] - point[1]) * (b[1] - point[1]) < 0
    return False


def _on_segment(c: Point, p: Point, q: Point) -> bool:
    """`c` lies on the segment from `p` to `q`, its ends included."""
    cross = (q[0] - p[0]) * (c[1] - p[1]) - (q[1] - p[1]) * (c[0] - p[0])
    return cross == 0 and min(p[0], q[0]) <= c[0] <= max(p[0], q[0]) and min(p[1], q[1]) <= c[1] <= max(p[1], q[1])


def _joined_wires(drawing: Drawing) -> list[list[Point]]:
    """The wires as polylines, with wires of one net joined where one goes on from the other in a straight line.

    Two wire ends join when they are the only wire ends at their point, have the same net, and their
    wires go on through the point in one horizontal or vertical line. No drawn pin, marker or label
    anchor may be there, and no wire may pass over it (FORMAT 2.4 rule 3 makes that an error, which
    stays in view). The joined line leaves the point out. A converted reference stores each hop of
    its author as a short wire of its own, so joining gives that crossing a hop of full size. Only
    the picture uses the joined lines.
    """
    wires = [w for w in drawing.wires if len(w.points) >= 2]
    lines = [[tuple(p) for p in w.points] for w in wires]
    blocked = {tuple(p.position) for d in drawing.devices for p in d.pins if p.position is not None}
    blocked |= {tuple(m.position) for m in drawing.markers} | {tuple(label.anchor) for label in drawing.labels}

    def neighbour(i: int, side: int) -> Point:
        return lines[i][1] if side == 0 else lines[i][-2]

    ends: dict[Point, list[tuple[int, int]]] = {}
    for i, points in enumerate(lines):
        ends.setdefault(points[0], []).append((i, 0))
        ends.setdefault(points[-1], []).append((i, -1))
    joins = {}
    for point, here in ends.items():
        if len(here) == 2 and point not in blocked:
            (i, si), (j, sj) = here
            if i != j and wires[i].net == wires[j].net and _straight(neighbour(i, si), point, neighbour(j, sj)):
                joins[point] = here
    for points in lines:
        for p, q in zip(points, points[1:]):
            for point in [c for c in joins if c not in (points[0], points[-1]) and _on_segment(c, p, q)]:
                del joins[point]
    link: dict[tuple[int, int], tuple[int, int]] = {}
    for (i, si), (j, sj) in joins.values():
        link[(i, si)], link[(j, sj)] = (j, sj), (i, si)

    used, out = [False] * len(lines), []
    for k in range(len(lines)):
        if used[k]:
            continue
        i, side, seen = k, 0, {k}  # walk to a free end of the chain of k
        while (i, side) in link and link[(i, side)][0] not in seen:
            j, sj = link[(i, side)]
            seen.add(j)
            i, side = j, -1 if sj == 0 else 0
        if (i, side) in link:  # a closed loop of straight joins: keep its wires apart
            used[k] = True
            out.append(lines[k])
            continue
        chain: list[Point] = []
        while True:
            used[i] = True
            points = lines[i] if side == 0 else lines[i][::-1]
            chain = list(points) if not chain else chain[:-1] + points[1:]  # the join point is a straight one
            nxt = link.get((i, -1 if side == 0 else 0))
            if nxt is None or used[nxt[0]]:
                break
            i, side = nxt
        out.append(chain)
    return out


def _distance_above(x: float, y: float, p: Point, q: Point) -> float:
    """Distance from (x, y) to the part of the segment p-q that is not below the line through (x, y)."""
    if p[1] > y and q[1] > y:
        return math.inf
    if p[1] > y or q[1] > y:  # cut the segment where it crosses the line
        t = (y - p[1]) / (q[1] - p[1])
        cut = (p[0] + t * (q[0] - p[0]), y)
        p, q = (cut, q) if p[1] > y else (p, cut)
    dx, dy = q[0] - p[0], q[1] - p[1]
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((x - p[0]) * dx + (y - p[1]) * dy) / length))
    return math.hypot(p[0] + t * dx - x, p[1] + t * dy - y)


def _hops(lines: list[list[Point]], obstacles: list[tuple[float, float, float]], ends: frozenset = frozenset(),
          half: float = 0.0, gap: float = 0.0) -> dict[tuple[int, int], dict[float, float]]:
    """(line index, segment index) of a horizontal segment -> {x of a hop: largest radius there}.

    A hop is where a horizontal and a vertical segment of two different lines cross at a point
    inside both. A wire end on a segment, or in `ends` at the crossing, makes no hop: that is a
    connection or an error (FORMAT 2.4 rule 3), and it stays in view. The arc rises above the
    crossing (y grows downward). Its radius stays below 0.4 of the distance up to the end of the
    crossed segment and below half the distance to each obstacle (x, y, ink radius). Its ink, `half`
    wide on each side, also keeps `gap` clear of the ink of each obstacle above the line and of the
    part above the line of every other segment.
    """
    segments = [(w, s, p, q) for w, points in enumerate(lines) for s, (p, q) in enumerate(zip(points, points[1:]))]
    horizontal = [(w, s, min(p[0], q[0]), max(p[0], q[0]), p[1]) for w, s, p, q in segments if p[1] == q[1] and p[0] != q[0]]
    vertical = [(w, min(p[1], q[1]), max(p[1], q[1]), p[0]) for w, s, p, q in segments if p[0] == q[0] and p[1] != q[1]]
    keep = half + gap
    hops: dict[tuple[int, int], dict[float, float]] = {}
    for w, s, x0, x1, y in horizontal:
        for v, y0, y1, x in vertical:
            if v == w or not (x0 < x < x1 and y0 < y < y1) or (x, y) in ends:
                continue
            cap = 0.4 * (y - y0)
            for ox, oy, ink in obstacles:
                d = math.hypot(ox - x, oy - y)
                cap = min(cap, 0.5 * d, d - ink - keep if oy <= y else cap)
            for u, t, p, q in segments:
                if (u, t) == (w, s) or (p[0] == q[0] == x and min(p[1], q[1]) < y < max(p[1], q[1])):
                    continue  # the hopping segment, and the segments that it jumps over
                cap = min(cap, _distance_above(x, y, p, q) - half - keep)
            found = hops.setdefault((w, s), {})
            found[x] = min(cap, found.get(x, cap))  # a vertical stored twice makes one hop
    return hops


def _wire_path(points: list[Point], hops: dict[int, dict[float, float]], radius: float, smallest: float) -> str | None:
    """SVG path data of a line whose horizontal segments jump over the given crossings, or None without hops.

    Each hop is a half circle above the line. Its radius is `radius`, its cap from `_hops`, and 0.4
    of the distance to the next crossing or segment end, whichever is least. A hop smaller than
    `smallest` is left out, so the crossing stays a plain crossing.
    """
    parts, drawn = [f"M{_n(points[0][0])},{_n(points[0][1])}"], False
    for s, (p, q) in enumerate(zip(points, points[1:])):
        step = 1 if q[0] > p[0] else -1
        caps = hops.get(s, {})
        xs = sorted(caps, key=lambda x: step * x)
        stops = [p[0], *xs, q[0]]
        for x in xs:
            r = min(radius, caps[x], 0.4 * min(abs(x - other) for other in stops if other != x))
            if r < smallest:
                continue
            drawn = True
            parts.append(f"L{_n(x - step * r)},{_n(p[1])}")
            parts.append(f"A{_n(r)},{_n(r)} 0 0,{1 if step > 0 else 0} {_n(x + step * r)},{_n(p[1])}")
        parts.append(f"L{_n(q[0])},{_n(q[1])}")
    return " ".join(parts) if drawn else None


def _bounds(drawing: Drawing) -> tuple[float, float, float, float]:
    xs, ys = [], []
    for item in list(drawing.devices) + list(drawing.markers):
        xs += [item.box[0], item.box[2]]
        ys += [item.box[1], item.box[3]]
    for wire in drawing.wires:
        xs += [p[0] for p in wire.points]
        ys += [p[1] for p in wire.points]
    for label in drawing.labels:
        x, y = label.position or label.anchor
        xs.append(x)
        ys.append(y)
    if not xs:
        return 0, 0, 1, 1
    return min(xs), min(ys), max(xs), max(ys)


def drawing_unit(drawing: Drawing) -> float:
    """1/40 of the median pin span of the devices (the 40-unit MOS of the simple layout gives 1)."""
    spans = []
    for device in drawing.devices:
        points = [p.position for p in device.pins if p.position is not None]
        if len(points) >= 2:
            span = max(max(abs(a[0] - b[0]), abs(a[1] - b[1])) for a in points for b in points)
            if span > 0:
                spans.append(span)
    if not spans:
        spans = [max(d.box[2] - d.box[0], d.box[3] - d.box[1]) for d in drawing.devices] or [40]
    spans.sort()
    return max(spans[len(spans) // 2], 1e-9) / 40


def _overlap(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _free_spot(drawing: Drawing, anchor: Point, text: str, font: float, unit: float, placed: list) -> tuple:
    """The box of a label text next to its anchor that covers the fewest devices, markers, wires and labels."""
    w, h, d = 0.6 * font * max(len(text), 1), font, 2.5 * unit
    ax, ay = anchor
    candidates = [
        (ax + d, ay - d - h), (ax - d - w, ay - d - h), (ax + d, ay + d), (ax - d - w, ay + d),
        (ax + d, ay - h / 2), (ax - d - w, ay - h / 2), (ax - w / 2, ay - d - h), (ax - w / 2, ay + d),
    ]
    obstacles = [item.box for item in list(drawing.devices) + list(drawing.markers)]
    segments = []
    for wire in drawing.wires:
        for p, q in zip(wire.points, wire.points[1:]):
            segments.append((min(p[0], q[0]) - unit / 2, min(p[1], q[1]) - unit / 2, max(p[0], q[0]) + unit / 2, max(p[1], q[1]) + unit / 2))
    best, best_cost = None, None
    for x, y in candidates:
        box = (x, y, x + w, y + h)
        cost = sum(_overlap(box, o) for o in obstacles)
        cost += sum(w * h * 0.3 for s in segments if _overlap(box, s) > 0)
        cost += sum(2 * _overlap(box, o) for o in placed)
        if best_cost is None or cost < best_cost - 1e-9:
            best, best_cost = box, cost
    return best


def render_drawing(drawing: Drawing, options: RenderOptions | None = None, converted: bool = False) -> str:
    """The SVG text of one drawn cell. `converted`: a human or AMSchem drawing whose label positions are kept."""
    options = options or RenderOptions()
    unit = drawing_unit(drawing)
    svg = _Svg(unit, options)
    if options.hops:
        lines = _joined_wires(drawing)
        half = svg.stroke / 2  # the ink radius of a pin, a wire end or a supply or ground marker point
        obstacles = [(*p.position, half) for d in drawing.devices for p in d.pins if p.position is not None]
        obstacles += [(*m.position, (PORT_RADIUS * unit if m.kind == "port" else 0) + half) for m in drawing.markers]
        obstacles += [(*label.anchor, LABEL_DOT * unit + half) for label in drawing.labels]
        obstacles += [(*point, JUNCTION_DOT * unit + half) for point in _junctions(drawing)]
        ends = frozenset(tuple(p) for wire in drawing.wires for p in (wire.points[0], wire.points[-1]))
        by_line: dict[int, dict[int, dict[float, float]]] = {}
        for (w, s), caps in _hops(lines, obstacles, ends, half, HOP_GAP * unit).items():
            by_line.setdefault(w, {})[s] = caps
        for w, points in enumerate(lines):
            d = _wire_path(points, by_line[w], HOP_RADIUS * unit, HOP_SMALLEST * unit) if w in by_line else None
            if d is None:
                svg.line(points)
            else:
                svg.path(d)
    else:
        for wire in drawing.wires:
            svg.line([tuple(p) for p in wire.points])
    for device in drawing.devices:
        _device(svg, device)
    ground_nets = {m.net for m in drawing.markers if m.kind == "ground"}
    taken = _occupied(drawing)
    for marker in drawing.markers:
        _marker(svg, marker, len(ground_nets) > 1, taken.get(tuple(marker.position), set()))
    for point in _junctions(drawing):
        svg.circle(point, JUNCTION_DOT * unit, fill=options.ink)
    free = options.label_placement == "free" or (options.label_placement == "auto" and not converted)
    placed: list[tuple[float, float, float, float]] = []
    font = 8 * unit
    for label in drawing.labels:
        anchor = tuple(label.anchor)
        svg.circle(anchor, LABEL_DOT * unit, fill=options.label_colour, colour=options.label_colour)
        if free or label.position is None:
            box = _free_spot(drawing, anchor, label.net, font, unit, placed)
            placed.append(box)
            svg.text((box[0], (box[1] + box[3]) / 2), label.net, font, options.label_colour, "start", "middle")
        else:
            svg.text(tuple(label.position), label.net, font, options.label_colour, "start", "auto")

    x0, y0, x1, y1 = _bounds(drawing)
    margin = 25 * unit
    vx, vy, vw, vh = x0 - margin, y0 - margin, (x1 - x0) + 2 * margin, (y1 - y0) + 2 * margin
    scale = options.width / vw
    title_band = 0.0
    head = []
    if options.title:
        title_band = 28 / scale
        vy -= title_band
        vh += title_band
        head.append(f'<text x="{_n(vx + 10 / scale)}" y="{_n(vy + 19 / scale)}" font-size="{_n(15 / scale)}" '
                    f'font-weight="bold" fill="{options.ink}">{html.escape(options.title)}</text>')
    height = max(1, round(vh * scale))
    size = f'width="{options.width}" height="{height}" ' if options.fixed_size else ""
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" {size}'
        f'viewBox="{_n(vx)} {_n(vy)} {_n(vw)} {_n(vh)}" font-family="Helvetica, Arial, sans-serif">',
        f'<rect x="{_n(vx)}" y="{_n(vy)}" width="{_n(vw)}" height="{_n(vh)}" fill="{options.background}"/>',
        *head,
        *svg.parts,
        "</svg>",
    ]
    return "\n".join(out) + "\n"


def render_schematic(schematic: Schematic, options: RenderOptions | None = None) -> str:
    """The SVG text of the top cell of a schematic."""
    converted = schematic.source in CONVERTED_SOURCES
    return render_drawing(schematic.cells[schematic.top], options, converted)


def render_file(path: str | Path, out: str | Path, options: RenderOptions | None = None) -> None:
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(render_schematic(load_schematic(path), options), encoding="utf-8")
