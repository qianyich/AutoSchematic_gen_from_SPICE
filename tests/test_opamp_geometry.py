"""Master-aware symbol regression tests; no benchmark labels define the fix."""

from copy import deepcopy
import xml.etree.ElementTree as ET

import pytest

from schemgen.agreement import check_validity, orientation_class
from schemgen.compare import extract_cell, same_circuit
from schemgen.render import render_schematic
from schemgen.router import RouterOptions, schematic_from_devices
from schemgen.schematic import ROTATIONS, transform_point
from schemgen.simple_layout import generate, place_symbol, realize, symbol
from schemgen.solver import SolverOptions, _symbols, generate_from_positions, solve
from schemgen.spectre import read_spectre


TEXT = """subckt example OUT IN_A IN_B
arbitrary_name (OUT IN_A IN_B) opamp
ends example
"""
FRAMES = [(r, m) for r in ROTATIONS for m in (False, True)]


def _apex(schematic):
    root = ET.fromstring(render_schematic(schematic))
    polygons = root.findall("{http://www.w3.org/2000/svg}polygon")
    triangle = next(p for p in polygons if len(p.attrib["points"].split()) == 3)
    return tuple(float(v) for v in triangle.attrib["points"].split()[1].split(","))


def test_exact_master_and_signature_only():
    points, box = symbol("block", ["1", "2", "3"], model="opamp")
    assert points == {"1": (20, 0), "2": (-20, -10), "3": (-20, 10)}
    assert box == (-20, -20, 20, 20)
    for master in (None, "box", "resistor2_", "bias", "my_opamp", "OPAMP"):
        assert symbol("block", ["1", "2", "3"], model=master) == symbol("block", ["1", "2", "3"])
    for pins in (["1", "2"], ["1", "2", "3", "4"], ["2", "1", "3"], ["OUT", "INP", "INN"]):
        assert symbol("block", pins, model="opamp") == symbol("block", pins)
    assert symbol("subckt", ["1", "2", "3"], model="opamp") == symbol("subckt", ["1", "2", "3"])


def test_generic_three_pin_geometry_is_unchanged():
    assert symbol("block", ["1", "2", "3"], model="box") == (
        {"1": (-20, -10), "2": (-20, 10), "3": (20, -10)}, (-20, -20, 20, 20)
    )
    assert symbol("subckt", ["VDD", "VSS", "VBN"], model="bias") == (
        {"VDD": (-20, -10), "VSS": (-20, 10), "VBN": (20, -10)}, (-20, -20, 20, 20)
    )


def test_tied_inputs_preserve_terminal_identity_and_connectivity():
    netlist = read_spectre("subckt tied OUT IN\nX (OUT IN IN) opamp\nends tied\n")
    drawing = generate(netlist, "test", {0: (0, 0)})
    device = drawing.cells[netlist.top].devices[0]
    assert [(p.name, p.net) for p in device.pins] == [("1", "OUT"), ("2", "IN"), ("3", "IN")]
    assert _apex(drawing) == device.pins[0].position
    assert check_validity(drawing, netlist) == []
    assert same_circuit(extract_cell(drawing.cells[netlist.top]), netlist.top_cell)


@pytest.mark.parametrize("rotation,mirror", FRAMES)
def test_output_is_rendered_apex_in_every_frame_and_connectivity_round_trips(rotation, mirror):
    netlist = read_spectre(TEXT)
    before = deepcopy(netlist)
    d = netlist.top_cell.devices[0]
    origin = (130, 270)
    placed = place_symbol(d.name, d.kind, d.pins, origin, rotation, mirror, model=d.model)
    expected = {name: tuple(transform_point(point, origin, rotation, mirror))
                for name, point in {"1": (20, 0), "2": (-20, -10), "3": (-20, 10)}.items()}
    assert [(p.name, p.net) for p in placed.pins] == list(d.pins.items())
    assert {p.name: p.position for p in placed.pins} == expected
    drawing = schematic_from_devices(netlist, "test", [placed], RouterOptions())
    assert _apex(drawing) == expected["1"]
    assert check_validity(drawing, netlist) == []
    assert same_circuit(extract_cell(drawing.cells[netlist.top]), netlist.top_cell)
    assert netlist == before


@pytest.mark.parametrize("rotation,mirror", FRAMES)
def test_orientation_realization_uses_the_same_master_geometry(rotation, mirror):
    d = read_spectre(TEXT).top_cell.devices[0]
    original = place_symbol(d.name, d.kind, d.pins, (0, 0), rotation, mirror, model=d.model)
    direction, side = orientation_class(original)
    wanted = f"{direction}|{side}"
    frame = realize(d.name, d.kind, d.pins, wanted, model=d.model)
    reproduced = place_symbol(d.name, d.kind, d.pins, (0, 0), *frame, model=d.model)
    assert orientation_class(reproduced) == orientation_class(original)
    assert realize(d.name, d.kind, d.pins, wanted, model=d.model) == frame


def test_all_generation_entry_points_propagate_master():
    netlist = read_spectre(TEXT)
    assert _apex(generate(netlist, "test", {0: (0, 0)})) == (20, 0)
    assert _apex(generate_from_positions(netlist, "test", {0: (100, 200, 0, False)})) == (120, 200)
    from scripts.generate_core40 import _placed

    assert _placed(netlist, {0: (100, 200)}, {0: (0, False)})[0].pins[0].position == (120, 200)


def test_solver_symbols_and_final_frame_agree():
    from schemgen.gnn.vocab import HEAD_CLASSES

    netlist = read_spectre(TEXT)
    orient = [0.0] * len(HEAD_CLASSES["orient"])
    orient[list(HEAD_CLASSES["orient"]).index("left|-1")] = 1.0
    prediction = {"id": "synthetic", "devices": ["arbitrary_name"], "pairs": [],
                  "classes": {h: list(c) for h, c in HEAD_CLASSES.items()},
                  "probs": {h: [orient] if h == "orient" else [] for h in HEAD_CLASSES}}
    _, symbols = _symbols(netlist.top_cell, prediction)
    assert symbols[0].pins[0].position == (20, 0)
    options = SolverOptions(time_limit=0.1, workers=1)
    positions, _ = solve(netlist.top_cell, prediction, options)
    drawing = generate_from_positions(netlist, "test", positions)
    d = drawing.cells[netlist.top].devices[0]
    assert orientation_class(d) == ("left", -1)
    assert _apex(drawing) == d.pins[0].position
    assert check_validity(drawing, netlist) == []
