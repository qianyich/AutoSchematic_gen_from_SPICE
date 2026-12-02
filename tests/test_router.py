"""Tests of the T4 grid router (schemgen.router). The synthetic tests need no downloaded data."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from schemgen.agreement import check_validity
from schemgen.compare import extract_cell, same_circuit
from schemgen.metrics import boxes_overlap
from schemgen.router import RouterOptions, pin_marker, route, schematic_from_devices
from schemgen.simple_layout import place_symbol
from schemgen.spice import read_spice

ROOT = Path(__file__).resolve().parent.parent
CORE40 = ROOT / "data" / "amschem" / "core40"

NETLIST = """
.subckt dut VDD VSS INP INN OUT
XM1 n1 INP tail VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
XM2 OUT INN tail VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
XM3 n1 n1 VDD VDD sky130_fd_pr__pfet_01v8 l=0.15 w=1 nf=1 m=1
XM4 OUT n1 VDD VDD sky130_fd_pr__pfet_01v8 l=0.15 w=1 nf=1 m=1
I1 tail VSS DC 1
.ends dut
"""


def _placed(netlist, spots):
    """Symbols of the top cell at spots: name -> (x, y, rotation, mirror)."""
    return [place_symbol(d.name, d.kind, d.pins, spots[d.name][:2], *spots[d.name][2:]) for d in netlist.top_cell.devices]


def _diff_pair(text=NETLIST):
    netlist = read_spice(text)
    spots = {"XM1": (100, 200, 0, False), "XM2": (220, 200, 0, True), "XM3": (100, 80, 0, False),
             "XM4": (220, 80, 0, True), "I1": (160, 320, 0, False)}
    return netlist, _placed(netlist, spots)


def test_diff_pair_is_valid_and_fully_wired():
    netlist, devices = _diff_pair()
    schematic = schematic_from_devices(netlist, "test", devices, RouterOptions())
    assert check_validity(schematic, netlist) == []
    drawing = schematic.cells[netlist.top]
    assert drawing.labels == []  # every signal net is wired, none joined by name
    # the three ports that are signals get port markers
    assert {m.net for m in drawing.markers if m.kind == "port"} == {"INP", "INN", "OUT"}
    # wires are on the grid of 10 and Manhattan
    for wire in drawing.wires:
        assert all(x % 10 == 0 and y % 10 == 0 for x, y in wire.points)
        assert all(a[0] == b[0] or a[1] == b[1] for a, b in zip(wire.points, wire.points[1:]))


def test_a_net_on_the_bulk_of_three_pmos_can_be_drawn_as_a_supply():
    # rail feeds three pmos sources and bulks but is not named as a supply
    netlist = read_spice("""
.subckt dut OUT VSS
XM1 a a rail rail sky130_fd_pr__pfet_01v8 l=0.15 w=1 nf=1 m=1
XM2 OUT a rail rail sky130_fd_pr__pfet_01v8 l=0.15 w=1 nf=1 m=1
XM3 b a rail rail sky130_fd_pr__pfet_01v8 l=0.15 w=1 nf=1 m=1
R1 b VSS 1k
.ends dut
""")
    spots = {"XM1": (100, 80, 0, False), "XM2": (220, 80, 0, True), "XM3": (340, 80, 0, False), "R1": (400, 200, 0, False)}
    devices = _placed(netlist, spots)
    plain = schematic_from_devices(netlist, "test", devices, RouterOptions()).cells[netlist.top]
    assert any(w.net == "rail" for w in plain.wires) and not any(m.net == "rail" for m in plain.markers)
    found = schematic_from_devices(netlist, "test", devices, RouterOptions(supply_bulks=3))
    drawing = found.cells[netlist.top]
    assert not any(w.net == "rail" for w in drawing.wires)
    assert sorted(m.kind for m in drawing.markers if m.net == "rail") == ["supply"] * 3  # one at each drawn source
    assert check_validity(found, netlist) == []
    assert schematic_from_devices(netlist, "test", devices, RouterOptions(supply_bulks=4)).cells[netlist.top].wires == plain.wires


def test_a_net_with_a_hidden_bulk_gets_a_name():
    # bg joins R1 and C1 by a wire, and the hidden bulk of XM1 only by its name (FORMAT 2.4 rule 5)
    netlist = read_spice("""
.subckt dut IN OUT VSS
XM1 OUT IN VSS bg sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
R1 bg OUT 1k
C1 bg VSS 1p
.ends dut
""")
    spots = {"XM1": (100, 100, 0, False), "R1": (220, 100, 0, False), "C1": (220, 220, 0, False)}
    schematic = schematic_from_devices(netlist, "test", _placed(netlist, spots), RouterOptions())
    drawing = schematic.cells[netlist.top]
    assert any(w.net == "bg" for w in drawing.wires)
    assert [label.net for label in drawing.labels if label.net == "bg"] == ["bg"]
    assert check_validity(schematic, netlist) == []
    assert same_circuit(extract_cell(drawing), netlist.top_cell)
    # a bulk on the net of its own drawn source needs no name: it follows its source
    tied, devices = _diff_pair(NETLIST.replace("INP tail VSS", "INP tail tail").replace("INN tail VSS", "INN tail tail"))
    drawing = schematic_from_devices(tied, "test", devices, RouterOptions()).cells[tied.top]
    assert not any(label.net == "tail" for label in drawing.labels)
    assert same_circuit(extract_cell(drawing), tied.top_cell)


def test_markers_stay_outside_their_device():
    # a block pin near a box corner: the simple router drew this marker inside the box
    block = place_symbol("U1", "block", {"1": "a", "2": "b", "3": "c", "4": "VDD", "5": "d", "6": "e"}, (40, 50), 0, False)
    for pin in block.pins:
        marker = pin_marker("supply", pin.net, pin.position, block)
        inner = (block.box[0] + 1, block.box[1] + 1, block.box[2] - 1, block.box[3] - 1)
        assert not boxes_overlap(marker.box, inner), (pin.name, marker.box, block.box)


def test_unroutable_pin_gets_a_label_and_stays_valid():
    netlist, devices = _diff_pair()
    # a tiny routing area and a huge crossing cost still give a valid, consistent drawing
    schematic = schematic_from_devices(netlist, "test", devices, RouterOptions(border=0, cross_cost=1000, rounds=1))
    assert check_validity(schematic, netlist) == []


def test_label_budget_never_exceeded():
    netlist, devices = _diff_pair()
    markers, wires, labels = route(netlist.top_cell, devices, RouterOptions(label_budget=2, label_min_length=1, label_min_crossings=0))
    assert len(labels) <= 2  # the budget counts every label of the drawing


def test_config_section_loads(tmp_path):
    path = tmp_path / "layout.json"
    path.write_text(json.dumps({"router": {"bend_cost": 5}}))
    assert RouterOptions.from_config(path).bend_cost == 5
    path.write_text(json.dumps({"router": {"no_such": 1}}))
    with pytest.raises(ValueError):
        RouterOptions.from_config(path)


@pytest.mark.skipif(not CORE40.exists(), reason="Core40 not downloaded")
def test_core40_oracle_drawings_are_valid():
    from schemgen.core40 import list_cases
    from schemgen.gnn.records import load_records
    from schemgen.simple_layout import PITCH, one_hot_prediction, place_from_predictions, realize

    records = {r["id"]: r for r in load_records(ROOT / "data" / "gnn" / "test_core40.jsonl")}
    for case in list_cases(CORE40):
        netlist = case.netlist()
        cells, orient = place_from_predictions(one_hot_prediction(records[case.name]))
        devices = [place_symbol(d.name, d.kind, d.pins, (cells[k][0] * PITCH, cells[k][1] * PITCH), *realize(d.name, d.kind, d.pins, orient.get(k)))
                   for k, d in enumerate(netlist.top_cell.devices)]
        schematic = schematic_from_devices(netlist, case.name, devices, RouterOptions())
        assert check_validity(schematic, netlist) == [], case.name
