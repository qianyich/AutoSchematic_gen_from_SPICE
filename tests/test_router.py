"""Tests of the T4 grid router (schemgen.router). The synthetic tests need no downloaded data."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from schemgen.agreement import check_validity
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


def _diff_pair():
    netlist = read_spice(NETLIST)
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
