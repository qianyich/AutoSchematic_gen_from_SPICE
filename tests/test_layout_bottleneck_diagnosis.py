"""Tests for diagnostic interventions, not production placement heuristics."""
import copy
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "layout_diagnosis", Path(__file__).parents[1] / "scripts/diagnose_layout_bottlenecks.py")
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)


def fixture():
    prediction = dict(id="test", devices=["A", "B", "C"], pairs=[[0, 1], [0, 2], [1, 2]],
        classes={h: list(c) for h, c in diag.HEAD_CLASSES.items()},
        probs={h: [[.1] * len(c) for _ in range(3)] for h, c in diag.HEAD_CLASSES.items()})
    for head, rows in prediction["probs"].items():
        for k in range(len(rows)):
            rows[k] = [.2 / (len(rows[k]) - 1)] * len(rows[k])
            rows[k][0] = .8
    record = dict(graph=dict(devices=["A", "B", "C"]), labels=dict(
        pairs=[[0, 1], [0, 2], [1, 2]], orient=[1, -1, 0],
        h3=[2, -1, 1], v3=[1, -1, 2], sym=[1, -1, 0], rel=[1, -1, 2]))
    return prediction, record


@pytest.mark.parametrize("policy", ["onehot", "confidence"])
def test_known_unknown_and_no_contamination(policy):
    p, r = fixture(); before = copy.deepcopy(p)
    q, cov = diag.oracle_prediction(p, r, ["orient", "h3", "sym"], policy, diag.solver.SolverOptions())
    assert p == before
    for h in ("orient", "h3", "sym"):
        assert q["probs"][h][1] == p["probs"][h][1]
    assert q["probs"]["v3"] == p["probs"]["v3"]
    assert q["pairs"] == p["pairs"] and q["devices"] == p["devices"]
    assert max(range(3), key=q["probs"]["h3"][0].__getitem__) == 2
    assert next(c for c in cov if c["head"] == "h3")["unknown"] == 1


def test_control_probability_multisets_and_symmetry_activation():
    p, r = fixture()
    q, cov = diag.oracle_prediction(p, r, ["h3", "sym"], "confidence", diag.solver.SolverOptions())
    for h in ("h3", "sym"):
        for a, b in zip(p["probs"][h], q["probs"][h]):
            assert sorted(a) == sorted(b) and max(a) == max(b)
    assert next(c for c in cov if c["head"] == "h3")["strength_changed"] == 0
    assert next(c for c in cov if c["head"] == "sym")["strength_changed"] == 1


def test_pair_lookup_not_positional_zip():
    p, r = fixture()
    r["labels"]["pairs"] = list(reversed(r["labels"]["pairs"]))
    r["labels"]["h3"] = list(reversed(r["labels"]["h3"]))
    q, _ = diag.oracle_prediction(p, r, ["h3"], "onehot", diag.solver.SolverOptions())
    assert q["probs"]["h3"][0] == [0., 0., 1.]
    assert q["probs"]["h3"][2] == [0., 1., 0.]


def test_class_lookup_not_assumed_indices():
    p, r = fixture()
    p["classes"]["h3"] = ["right", "left", "same"]
    q, _ = diag.oracle_prediction(p, r, ["h3"], "onehot", diag.solver.SolverOptions())
    assert q["probs"]["h3"][0] == [1., 0., 0.]


@pytest.mark.parametrize("mutation", ["reverse", "duplicate", "devices", "classes"])
def test_reject_ambiguous_indices(mutation):
    p, r = fixture()
    if mutation == "reverse": p["pairs"][0] = [1, 0]
    if mutation == "duplicate": p["pairs"][1] = [0, 1]
    if mutation == "devices": p["devices"].reverse()
    if mutation == "classes": p["classes"]["h3"] = ["same"] * 3
    with pytest.raises(ValueError):
        diag.oracle_prediction(p, r, ["h3"], "onehot", diag.solver.SolverOptions())


def test_tied_control_abstains_without_fabricating_probabilities():
    p, r = fixture(); p["probs"]["h3"][0] = [.4, .4, .2]
    # Truth index 2 receives .4, but index 1 still wins argmax before it.
    q, cov = diag.oracle_prediction(p, r, ["h3"], "confidence", diag.solver.SolverOptions())
    assert q["probs"]["h3"][0] == p["probs"]["h3"][0]
    assert next(c for c in cov if c["head"] == "h3")["tied_control_unavailable"] == 1


def test_normalization_fixed_scale_and_undefined():
    assert diag.normalize(80, 1600, 40) == (2., 1.)
    assert diag.normalize(80, 1600, 20) == (4., 4.)
    assert diag.normalize(None, None, 40) == (None, None)
    with pytest.raises(ValueError): diag.normalize(1, 1, 0)


def test_detour_labels_do_not_create_paths():
    from schemgen.schematic import Drawing, Wire, Label
    d = Drawing("t", wires=[Wire("x", [(0, 0), (0, 10), (20, 10), (20, 0)])])
    assert diag.shortest_wire_path(d, "x", (0, 0), (20, 0)) == 40
    d.wires=[]; d.labels=[Label("x", (0, 0)), Label("x", (20, 0))]
    assert diag.shortest_wire_path(d, "x", (0, 0), (20, 0)) is None


def test_reference_placement_preserves_pins_and_rejects_off_grid():
    from schemgen.spice import read_spice
    from schemgen.schematic import Drawing
    n = read_spice(".subckt t a b\nR1 a b 1k\n.ends t")
    d = diag.place_symbol("R1", "resistor", n.top_cell.devices[0].pins, (100, 100), 90, False)
    # Stored converter fields are not trusted; exact pins determine current frame.
    d.rotation = 0
    positions, info = diag.reference_placement(n.top_cell, Drawing(n.top, devices=[d]), 10)
    assert info["available"] and positions[0][:2] == (100, 100)
    assert [(p.name,p.position) for p in diag.placed(n.top_cell, positions)[0].pins] == [(p.name,p.position) for p in d.pins]
    d.position=(101,100)
    positions, info = diag.reference_placement(n.top_cell, Drawing(n.top, devices=[d]), 10)
    assert positions is None and not info["available"]


def test_observer_does_not_change_solver_result():
    from schemgen.spice import read_spice
    from schemgen.gnn_data import circuit_graph
    n = read_spice(".subckt t a\nR1 a b 1k\nR2 b 0 1k\n.ends t")
    devices=[diag.place_symbol(d.name,d.kind,d.pins,(100+100*i,100),0,False) for i,d in enumerate(n.top_cell.devices)]
    g = circuit_graph(n.top_cell)
    labels=diag.drawing_labels(g,diag.Drawing(n.top,devices=devices))
    from schemgen.simple_layout import one_hot_prediction
    p=one_hot_prediction(dict(id="t",graph=g,labels=labels))
    options=diag.solver.SolverOptions(time_limit=1,workers=1)
    expected, _=diag.solver.solve(n.top_cell,p,options)
    actual, report=diag.SolverObservation().solve(n.top_cell,p,options)
    assert actual == expected
    assert report["solution_provenance"] == "optimized"
    assert sum(report["retained_by_head"].values()) == len(report["retained_hard"])
    assert report["attempts"][0]["objective"] is False


def test_adjacent_facing_pin_router_limitation_is_geometrically_feasible():
    """Diagnostic counterexample, not a router fix or desired-failure assertion."""
    from schemgen.spice import read_spice
    from schemgen.schematic import Wire
    from schemgen.agreement import check_validity
    n=read_spice(".subckt t VDD\nR1 VDD x 1k\nR2 x 0 1k\n.ends t")
    ds=[diag.place_symbol(d.name,d.kind,d.pins,(100,100+50*i),0,False)
        for i,d in enumerate(n.top_cell.devices)]
    s=diag.schematic_from_devices(n,"probe",ds,diag.RouterOptions.from_config())
    assert not check_validity(s,n)
    # A physical straight connection at the exact same placement is valid.
    fixed=copy.deepcopy(s)
    fixed.cells[n.top].labels=[l for l in fixed.cells[n.top].labels if l.net!="x"]
    fixed.cells[n.top].wires=[w for w in fixed.cells[n.top].wires if w.net!="x"]
    fixed.cells[n.top].wires.append(Wire("x",[(100,120),(100,130)]))
    assert not check_validity(fixed,n)
