"""Tests of the SVG renderer (schemgen.render).

The synthetic tests need no data. The Core40 tests run when data/schematics/core40 exists (README, Data).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import schemgen.render as render
from schemgen.schematic import Drawing, Marker, Pin, PlacedDevice, Port, Schematic, Wire, load_schematic
from schemgen.simple_layout import place_symbol

ROOT = Path(__file__).resolve().parent.parent
CORE40 = ROOT / "data" / "schematics" / "core40"
PAIR = re.compile(r"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)")


def _vertices(svg: str) -> set[tuple[float, float]]:
    """Every x,y pair written in a polyline, polygon or path."""
    found = set()
    for attribute in re.findall(r'(?:points|d)="([^"]*)"', svg):
        found |= {(float(x), float(y)) for x, y in PAIR.findall(attribute)}
    return found


def _sample_drawing() -> Drawing:
    kinds = [
        ("M1", "nmos", {"D": "a", "G": "b", "S": "0", "B": "0"}),
        ("M2", "pmos", {"D": "a", "G": "b", "S": "vdd", "B": "vdd"}),
        ("Q1", "npn", {"C": "a", "B": "b", "E": "0"}),
        ("Q2", "pnp", {"C": "0", "B": "b", "E": "a"}),
        ("R1", "resistor", {"1": "a", "2": "b"}),
        ("C1", "capacitor", {"1": "a", "2": "0"}),
        ("L1", "inductor", {"1": "a", "2": "b"}),
        ("D1", "diode", {"A": "a", "K": "b"}),
        ("V1", "vsource", {"+": "a", "-": "0"}),
        ("I1", "isource", {"+": "a", "-": "0"}),
        ("U1", "block", {"1": "a", "2": "b", "3": "0"}),
    ]
    devices = []
    for k, (name, kind, pins) in enumerate(kinds):
        devices.append(place_symbol(name, kind, pins, (100 * (k % 4), 100 * (k // 4)), 90 * (k % 4), k % 2 == 1))
    markers = [Marker("ground", "0", (300, 400), 0, False, (290, 400, 310, 414))]
    wires = [
        Wire("t", [(500, 0), (520, 0)]),
        Wire("t", [(520, 0), (540, 0)]),
        Wire("t", [(520, 0), (520, 20)]),  # a T connection: three wire ends at one point
        Wire("x", [(600, -20), (600, 20)]),
        Wire("y", [(580, 0), (620, 0)]),  # crosses x: no connection, no dot
    ]
    return Drawing("top", [Port("a")], devices, markers, wires, [])


def test_every_symbol_reaches_its_pins():
    drawing = _sample_drawing()
    svg = render.render_drawing(drawing)
    vertices = _vertices(svg)
    for device in drawing.devices:
        if device.kind == "block":
            continue  # block pins sit on the edges of its outline, not at vertices
        for pin in device.pins:
            if pin.position is not None:
                assert tuple(map(float, pin.position)) in vertices, (device.name, pin.name, pin.position)


def test_dots_only_at_connections():
    dots = render._junctions(_sample_drawing())
    assert (520, 0) in dots
    assert (600, 0) not in dots


def test_a_crossing_gets_a_hop_and_a_connection_does_not():
    # Wire y (580,0)-(620,0) crosses wire x (600,-20)-(600,20). The T connection at (520,0) is no crossing.
    lines = render._joined_wires(_sample_drawing())
    assert list(render._hops(lines, [])) == [(lines.index([(580, 0), (620, 0)]), 0)]
    svg = render.render_drawing(_sample_drawing())
    assert '<path d="M580,0 L597,0 A3,3 0 0,1 603,0 L620,0"' in svg  # a half circle above the crossing
    assert '<polyline points="600,-20 600,20"' in svg  # the vertical wire stays straight


def test_a_hop_bulges_upwards_in_both_directions_and_fits_between_crossings():
    wires = [Wire("x", [(0, -20), (0, 20)]), Wire("z", [(4, -20), (4, 20)]), Wire("y", [(20, 0), (-20, 0)])]
    svg = render.render_drawing(Drawing("top", wires=wires), render.RenderOptions())
    # Right to left: sweep flag 0 keeps the arc above. The crossings are 4 apart, so each radius is 1.6.
    assert "L5.6,0 A1.6,1.6 0 0,0 2.4,0 L1.6,0 A1.6,1.6 0 0,0 -1.6,0 L-20,0" in svg


def test_a_hop_drawn_by_a_reference_author_keeps_its_full_size():
    # A converted reference stores the hop as a short wire of its own: three wires of h in a straight line.
    wires = [Wire("h", [(-20, 0), (-1, 0)]), Wire("h", [(-1, 0), (1, 0)]), Wire("h", [(1, 0), (20, 0)]), Wire("v", [(0, -20), (0, 20)])]
    drawing = Drawing("top", wires=wires)
    assert [(-20, 0), (20, 0)] in render._joined_wires(drawing)
    assert "A3,3 0 0,1 3,0" in render.render_drawing(drawing)


def test_wires_join_only_where_one_goes_on_straight_and_nothing_else_is_there():
    from schemgen.schematic import Label

    def joined(wires, **parts):
        return render._joined_wires(Drawing("top", wires=wires, **parts))

    straight = [Wire("h", [(0, 0), (10, 0)]), Wire("h", [(10, 0), (20, 0)])]
    assert joined(straight) == [[(0, 0), (20, 0)]]
    assert len(joined([Wire("h", [(0, 0), (10, 0)]), Wire("h", [(10, 0), (10, 10)])])) == 2  # a corner
    assert len(joined([Wire("h", [(0, 0), (10, 0)]), Wire("h", [(10, 0), (5, 0)])])) == 2  # a fold back
    assert len(joined([Wire("h", [(0, 0), (10, 0)]), Wire("g", [(10, 0), (20, 0)])])) == 2  # two nets
    assert len(joined(straight + [Wire("h", [(10, 0), (10, 10)])])) == 3  # a T connection
    assert len(joined(straight, labels=[Label("h", (10, 0))])) == 2  # a label anchor
    assert len(joined(straight + [Wire("v", [(10, -10), (10, 10)])])) == 3  # rule 3: an end on the inside of a wire


def test_a_vertical_wire_stored_twice_makes_one_hop():
    wires = [Wire("v", [(0, -20), (0, 20)]), Wire("v", [(0, 20), (0, -20)]), Wire("h", [(-20, 0), (20, 0)])]
    svg = render.render_drawing(Drawing("top", wires=wires))
    assert svg.count(" A3,3 ") == 1


def test_a_hop_keeps_clear_of_a_corner_above_and_of_a_label_at_the_crossing():
    # The crossed wire turns 4 above the crossing: the radius drops to 0.4 x 4 = 1.6.
    corner = [Wire("v", [(0, 20), (0, -4), (20, -4)]), Wire("h", [(-20, 0), (20, 0)])]
    assert "A1.6,1.6 0 0,1 1.6,0" in render.render_drawing(Drawing("top", wires=corner))
    # A label anchor at the crossing names both wires: no hop, so the picture shows the short plainly.
    from schemgen.schematic import Label

    named = Drawing("top", wires=[Wire("v", [(0, -20), (0, 20)]), Wire("h", [(-20, 0), (20, 0)])], labels=[Label("v", (0, 0))])
    svg = render.render_drawing(named)
    assert '<polyline points="-20,0 20,0"' in svg and "<path" not in svg


def test_a_wire_end_on_a_crossing_gets_no_hop():
    # u ends on the crossing of w and v: an error of FORMAT 2.4 rule 3, which must stay in view
    wires = [Wire("w", [(-20, 0), (20, 0)]), Wire("v", [(0, -20), (0, 20)]), Wire("u", [(0, 0), (10, 10)])]
    assert "<path" not in render.render_drawing(Drawing("top", wires=wires))


def test_a_hop_keeps_clear_of_a_dot_and_of_a_wire_above_it():
    cross = [Wire("v", [(0, -20), (0, 20)]), Wire("h", [(-20, 0), (20, 0)])]
    # A T of net j at (4,-4): the dot is drawn with radius 1.8 and a stroke of 1.1, so the radius
    # drops from 3 to hypot(4, 4) - 1.8 - 0.55 - 0.55 - 0.5 = 2.26 (half the distance would touch it).
    tee = [Wire("j", [(4, -4), (4, -20)]), Wire("j", [(4, -4), (20, -4)]), Wire("j", [(4, -4), (20, -20)])]
    assert "A2.26,2.26 0 0,1 2.26,0" in render.render_drawing(Drawing("top", wires=cross + tee))
    # A wire 4 above: the radius drops to 4 - 0.55 - 0.55 - 0.5 = 2.4, and that wire keeps its own hop.
    svg = render.render_drawing(Drawing("top", wires=cross + [Wire("g", [(-20, -4), (20, -4)])]))
    assert "M-20,0 L-2.4,0 A2.4,2.4 0 0,1 2.4,0 L20,0" in svg and "A3,3 0 0,1 3,-4" in svg
    # A dot or wire below the line cannot meet the arc: only the cap of half the distance to a dot applies.
    below = [Wire("j", [(4, 4), (4, 20)]), Wire("j", [(4, 4), (20, 4)]), Wire("j", [(4, 4), (20, 20)])]
    assert "A2.83,2.83 0 0,1 2.83,0" in render.render_drawing(Drawing("top", wires=cross + below))


def test_hops_can_be_turned_off():
    svg = render.render_drawing(_sample_drawing(), render.RenderOptions(hops=False))
    assert '<polyline points="580,0 620,0"' in svg


def test_unit_follows_the_drawing_scale():
    small = _sample_drawing()
    assert render.drawing_unit(small) == pytest.approx(1.0)
    big = Drawing("top", devices=[
        PlacedDevice(d.name, d.kind, d.position, d.rotation, d.mirror, tuple(1000 * v for v in d.box),
                     [Pin(p.name, p.net, None if p.position is None else (1000 * p.position[0], 1000 * p.position[1])) for p in d.pins])
        for d in small.devices
    ])
    assert render.drawing_unit(big) == pytest.approx(1000.0)


def test_numbers_have_no_exponent():
    assert render._n(1234567.891) == "1234567.89"
    assert render._n(-0.001) == "0"
    assert render._n(20.0) == "20"


def test_generated_labels_avoid_devices():
    device = place_symbol("M1", "nmos", {"D": "a", "G": "b", "S": "0", "B": "0"}, (0, 0), 0, False)
    from schemgen.schematic import Label

    label = Label("a", device.pins[0].position, (device.pins[0].position[0] - 10, device.pins[0].position[1] + 5))
    drawing = Drawing("top", devices=[device], labels=[label])
    box = render._free_spot(drawing, label.anchor, label.net, 8, 1, [])
    assert render._overlap(box, device.box) == 0


@pytest.mark.skipif(not CORE40.exists(), reason="Core40 references not downloaded")
def test_core40_references_render_with_symbols(monkeypatch):
    fallbacks = []
    original = render._block

    def spy(svg, device):
        if device.kind not in ("block", "subckt"):
            fallbacks.append(device.name)
        return original(svg, device)

    monkeypatch.setattr(render, "_block", spy)
    files = sorted(CORE40.glob("*.json"))
    assert len(files) == 40
    for path in files:
        schematic: Schematic = load_schematic(path)
        svg = render.render_schematic(schematic)
        vertices = _vertices(svg)
        drawing = schematic.cells[schematic.top]
        for device in drawing.devices:
            if device.kind in ("block", "subckt"):
                continue
            for pin in device.pins:
                if pin.position is not None:
                    assert tuple(map(float, pin.position)) in vertices, (path.name, device.name, pin.name)
    assert fallbacks == []
