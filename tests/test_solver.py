"""Tests of the T6 placement solver (schemgen.solver). They need no downloaded data."""

from __future__ import annotations

import json

import pytest

from schemgen.agreement import check_validity, orientation_class
from schemgen.gnn.vocab import HEAD_CLASSES, HEADS
from schemgen.solver import SolverOptions, generate_from_positions, solve
from schemgen.spice import read_spice

NETLIST = """
.subckt dut VDD VSS INP INN OUT
XM1 n1 INP tail VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
XM2 OUT INN tail VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
XM3 n1 n1 VDD VDD sky130_fd_pr__pfet_01v8 l=0.15 w=1 nf=1 m=1
XM4 OUT n1 VDD VDD sky130_fd_pr__pfet_01v8 l=0.15 w=1 nf=1 m=1
I1 tail VSS DC 1
.ends dut
"""
M1, M2, M3, M4, I1 = range(5)


def _netlist():
    return read_spice(NETLIST)


def _prediction(cell, hard=(), sym=()):
    """Uninformative probabilities, except `hard` = [(head, i, j, class)] and mirrored `sym` = [(i, j)]."""
    names = [d.name for d in cell.devices]
    pairs = [[i, j] for i in range(len(names)) for j in range(i + 1, len(names))]
    probs = {head: [] for head in HEADS}
    orient = list(HEAD_CLASSES["orient"])
    for device in cell.devices:
        row = [0.0] * len(orient)
        wanted = "up|x" if device.kind == "isource" else ("up|-1" if device.kind == "nmos" else "down|1")
        row[orient.index(wanted) if wanted in orient else 0] = 1.0
        probs["orient"].append(row)
    for i, j in pairs:
        for head in ("rel", "h3", "v3"):
            size = len(HEAD_CLASSES[head])
            probs[head].append([1.0 / size] * size)
        probs["sym"].append([1.0, 0.0])
    index = {tuple(p): k for k, p in enumerate(pairs)}
    for head, i, j, cls in hard:
        row = [0.0] * len(HEAD_CLASSES[head])
        row[HEAD_CLASSES[head].index(cls)] = 1.0
        probs[head][index[(i, j)]] = row
    for i, j in sym:
        probs["sym"][index[(i, j)]] = [0.0, 1.0]
    return {"id": "test", "devices": names, "pairs": pairs, "classes": {h: list(HEAD_CLASSES[h]) for h in HEADS}, "probs": probs}


def _options(**kw):
    return SolverOptions(time_limit=2, workers=1, **kw)


def _boxes(netlist, positions):
    schematic = generate_from_positions(netlist, "test", positions)
    return {d.name: d for d in schematic.cells[netlist.top].devices}, schematic


def test_no_overlap_and_grid():
    netlist = _netlist()
    positions, report = solve(netlist.top_cell, _prediction(netlist.top_cell), _options())
    devices, _ = _boxes(netlist, positions)
    assert all(x % 10 == 0 and y % 10 == 0 for x, y, _r, _m in positions.values())
    boxes = [d.box for d in devices.values()]
    margin = 20
    for a in range(len(boxes)):
        for b in range(a + 1, len(boxes)):
            p, q = boxes[a], boxes[b]
            apart = p[2] + margin <= q[0] - margin or q[2] + margin <= p[0] - margin or p[3] + margin <= q[1] - margin or q[3] + margin <= p[1] - margin
            assert apart, (a, b, p, q)


def test_hard_relations_hold():
    netlist = _netlist()
    hard = [("h3", M1, M2, "right"), ("v3", M1, M3, "above"), ("h3", M1, M3, "same")]
    positions, report = solve(netlist.top_cell, _prediction(netlist.top_cell, hard), _options())
    assert report.dropped == []
    assert positions[M2][0] >= positions[M1][0] + 80  # M2 right of M1 by at least pitch_x
    assert positions[M3][1] + 80 <= positions[M1][1]  # M3 above M1
    assert positions[M3][0] == positions[M1][0]  # same column


def test_mirrored_pair_shares_row_and_flips():
    netlist = _netlist()
    hard = [("h3", M1, M2, "right")]
    positions, _ = solve(netlist.top_cell, _prediction(netlist.top_cell, hard, sym=[(M1, M2), (M3, M4)]), _options())
    devices, _ = _boxes(netlist, positions)
    assert positions[M1][1] == positions[M2][1]
    assert positions[M1][2] == positions[M2][2] and positions[M1][3] != positions[M2][3]  # same rotation, other mirror
    side = {name: orientation_class(devices[name])[1] for name in ("XM1", "XM2")}
    assert side["XM1"] == -side["XM2"]
    # both pairs are pulled to one axis
    axis_a = positions[M1][0] + positions[M2][0]
    axis_b = positions[M3][0] + positions[M4][0]
    assert axis_a == axis_b


def test_contradiction_is_dropped_and_logged():
    netlist = _netlist()
    cycle = [("h3", M1, M2, "right"), ("h3", M2, M3, "right"), ("h3", M1, M3, "left")]  # M1 < M2 < M3 < M1
    positions, report = solve(netlist.top_cell, _prediction(netlist.top_cell, cycle), _options())
    assert len(report.dropped) == 1
    assert len(positions) == 5


def test_drawing_is_valid():
    netlist = _netlist()
    positions, _ = solve(netlist.top_cell, _prediction(netlist.top_cell, sym=[(M1, M2)]), _options())
    _, schematic = _boxes(netlist, positions)
    assert check_validity(schematic, netlist) == []


def test_config_rejects_unknown_settings(tmp_path):
    path = tmp_path / "layout.json"
    path.write_text(json.dumps({"solver": {"pitch_x": 90, "not_a_setting": 1}}))
    with pytest.raises(ValueError):
        SolverOptions.from_config(path)
    path.write_text(json.dumps({"solver": {"pitch_x": 90}}))
    assert SolverOptions.from_config(path, margin=30).pitch_x == 90
    assert SolverOptions.from_config(path, margin=30).margin == 30


def test_shared_config_loads():
    options = SolverOptions.from_config()
    assert options.grid == 10 and options.time_limit > 0
