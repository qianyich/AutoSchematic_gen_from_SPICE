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
