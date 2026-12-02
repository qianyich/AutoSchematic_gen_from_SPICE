"""Only generated circuits; never load audit, Core40 or model weights."""
import copy
import importlib.util
import json
from dataclasses import replace
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from schemgen import final_evaluation as ev
from schemgen.agreement import score_case
from schemgen.router import RouterOptions
from schemgen.solver import SolverOptions

SPEC = importlib.util.spec_from_file_location("final_cli", Path(__file__).parents[1]/"scripts/final_evaluate.py")
cli = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cli)


@pytest.fixture
def cases():
    return cli.synthetic_cases()


@pytest.fixture
def options():
    # Synthetic-test speed only; production configuration is never overridden by CLI.
    return replace(SolverOptions.from_config(), workers=1, time_limit=.1), RouterOptions.from_config()


@pytest.mark.parametrize("method", ev.METHODS)
def test_shared_router_model_identity_and_exact(cases, options, method, monkeypatch):
    from schemgen import router
    observed = []
    original = router.schematic_from_devices
    def spy(*args, **kw):
        observed.append(args[3])
        return original(*args, **kw)
    monkeypatch.setattr(router, "schematic_from_devices", spy)
    case = cases[1]
    positions, report = ev.place(case.netlist.top_cell, method, case.prediction, options[0])
    result = ev.route(case.netlist, case.id, method, positions, options[1])
    assert observed == [options[1]]
    d = result.cells["dut"].devices[0]
    assert d.pins[0].name == "1" and d.pins[0].net == "OUT"
    # Pin 1 is isolated; inputs are together on the opposing edge for every solver frame.
    p, a, b = [pin.position for pin in d.pins]
    assert (a[0] == b[0] != p[0]) or (a[1] == b[1] != p[1])
    m = ev.measure(result, case, ev.reference_scale(case.reference, "dut"))
    assert m["identity_preserved"] and m["exact_connectivity"] and m["valid"]
    assert m["s_rel_raw"] is None and m["s_rel"] == 1
    assert m["h3_denominator"] == 0 and m["h3_agreement"] is None
    assert m["overlaps"] == 0


def test_official_metrics_and_identity(cases):
    case = cases[2]
    result = ev.measure(case.reference, case, 40)
    official, _ = score_case(case.reference, case.reference, case.netlist)
    assert result["s_rel"] == official["s_rel"] == 1
    assert result["s_orient"] == official["s_orient"] == 1
    assert result["h3_agreement"] == result["v3_agreement"] == 1
    drawing = copy.deepcopy(case.reference.cells["dut"])
    drawing.devices[0].pins.reverse()
    identity = ev.identity_checks(case.netlist.top_cell, drawing)
    assert identity["device_identity"] and not identity["terminal_order"] and not identity["net_assignments"]
    drawing = copy.deepcopy(case.reference.cells["dut"])
    drawing.devices[0].pins[0].net = "WRONG"
    assert not ev.identity_checks(case.netlist.top_cell, drawing)["net_assignments"]


def scaled(schematic, factor, dx=0, dy=0):
    result = copy.deepcopy(schematic)
    point = lambda p: (p[0]*factor+dx, p[1]*factor+dy)
    for d in result.cells.values():
        for device in (*d.devices, *d.markers):
            device.position = point(device.position)
            device.box = (*point(device.box[:2]), *point(device.box[2:]))
            for pin in getattr(device, "pins", []):
                if pin.position is not None:
                    pin.position = point(pin.position)
        for wire in d.wires:
            wire.points = [point(p) for p in wire.points]
        for label in d.labels:
            label.anchor = point(label.anchor)
            if label.position is not None:
                label.position = point(label.position)
    return result


@pytest.mark.parametrize("factor,dx,dy", [(1,1000,-700), (2,0,0), (3,-90,180)])
def test_normalization_scale_translation_invariance(cases, factor, dx, dy):
    case = cases[2]
    h = ev.reference_scale(case.reference, "dut")
    before = ev.measure(case.reference, case, h)
    after_ref = scaled(case.reference, factor, dx, dy)
    after_case = replace(case, reference=after_ref)
    after = ev.measure(after_ref, after_case, ev.reference_scale(after_ref, "dut"))
    for key in ("wirelength_h_ref", "signal_hpwl_h_ref", "area_h_ref2", "s_rel_raw", "s_orient_raw"):
        assert after[key] == pytest.approx(before[key])


def test_missing_reference_scale_is_not_one(cases):
    empty = copy.deepcopy(cases[0].reference)
    empty.cells["dut"].devices.clear()
    assert ev.reference_scale(empty, "dut") is None


def test_invalid_and_extraction_failure_are_separate(cases, monkeypatch):
    case = cases[2]
    output = copy.deepcopy(case.reference)
    output.cells["dut"].wires.clear()
    m = ev.measure(output, case, 40)
    assert m["s_rel"] == m["s_orient"] == 0
    assert m["s_rel_raw"] == 1
    def broken(*args):
        raise RuntimeError("extraction failure")
    monkeypatch.setattr(ev, "extract_cell", broken)
    m = ev.measure(case.reference, case, 40)
    assert m["valid"] and not m["exact_connectivity"]
    assert "extraction failure" in m["extraction_error"]


def test_aggregation_nulls_and_family_weighting():
    rows = [dict(case=str(i), family=f, stratum="s", method=m, valid=v,
                 exact_connectivity=v, s_rel=float(v), bends=b)
            for m in ev.METHODS for i, f, v, b in ((0,"a",True,0),(1,"a",True,10),(2,"b",False,None))]
    aggregate, families = ev.family_summary(rows)
    metric = next(r for r in aggregate if r["scope"] == "all" and r["method"] == "gnn" and r["metric"] == "bends")
    assert metric["requested"] == 3 and metric["available"] == 2
    assert metric["mean"] == 5 and metric["family_equal_mean"] == 5
    valid = next(r for r in aggregate if r["scope"] == "all" and r["method"] == "gnn" and r["metric"] == "valid")
    assert valid["family_equal_mean"] == .5
    a, diffs = ev.paired_summary(rows, draws=100)
    assert a == ev.paired_summary(rows, draws=100)[0]
    bend = next(r for r in a if r["baseline"] == "grid" and r["metric"] == "bends")
    assert bend["ties"] == 2 and bend["missing"] == 1 and bend["ci95_low"] is None
    assert len(families) and len(diffs)


def test_common_scale_comparison_failure_placeholder(cases):
    svg = ev.render_schematic(cases[0].reference)
    big = ev.render_schematic(scaled(cases[0].reference, 3))
    out = ET.fromstring(ev.comparison_svg([("Reference", svg, None), ("Grid", big, None), ("GNN", None, "failed")]))
    nested = [node for node in out.iter() if node is not out and node.tag.endswith("svg")]
    assert len(nested) == 2
    for node in nested:
        bounds = list(map(float, node.attrib["viewBox"].split()))
        assert float(node.attrib["width"]) == bounds[2]
        assert float(node.attrib["height"]) == bounds[3]
    assert "UNAVAILABLE: failed" in ET.tostring(out, encoding="unicode")


def test_attempts_failures_timing_and_fingerprints(cases, options, tmp_path, monkeypatch):
    call_order = []
    original = ev.route
    def broken(netlist, name, method, positions, opts):
        call_order.append((name, method))
        if method == "grid":
            raise RuntimeError("synthetic route failure")
        return original(netlist, name, method, positions, opts)
    monkeypatch.setattr(ev, "route", broken)
    original_measure = ev.measure
    def observed_overlap(output, case, h):
        result = original_measure(output, case, h)
        if output is not None:
            # Deliberate independent release-geometry failure despite valid connectivity.
            result["overlaps"] = 1
        return result
    monkeypatch.setattr(ev, "measure", observed_overlap)
    ticks = iter(range(1000))
    out = tmp_path/"run"
    rows = ev.evaluate_cases(cases[:1], out, *options, {"kind": "unit-test"}, clock=lambda: next(ticks))
    assert call_order == [(cases[0].id, m) for m in ev.METHODS]
    failed = next(r for r in rows if r["method"] == "grid")
    assert not failed["valid"] and failed["s_rel"] == 0 and failed["bends"] is None
    assert failed["inference_seconds"] is None and failed["routing_seconds"] == 1
    assert all(r["scoring_seconds"] == 1 for r in rows)
    assert rows[0]["placement_seconds"] == rows[0]["routing_seconds"] == rows[0]["render_seconds"] == 1
    assert rows[0]["total_seconds"] == 4
    fingerprints = json.loads((out/"output_fingerprints.json").read_text())
    assert all(ev.digest(out/p) == h for p,h in fingerprints.items())
    assert len(json.loads((out/"failures.json").read_text())) == 3
    with pytest.raises(FileExistsError):
        ev.evaluate_cases(cases[:1], out, *options, {})


def test_missing_inputs_retained(cases, options, tmp_path):
    case = replace(cases[0], input_error="synthetic parser failure", netlist=None, reference=None)
    rows = ev.evaluate_cases([case], tmp_path/"failed", *options, {"kind":"unit-test"})
    assert len(rows) == 3
    assert all(not r["valid"] and r["s_rel"] == 0 and r["H_ref"] is None for r in rows)


def test_final_cli_guard_before_data_access(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "load_cases", lambda *a: pytest.fail("must not load held-out cases"))
    with pytest.raises(SystemExit):
        cli.main(["--execute-final", "--out", str(tmp_path/"forbidden")])
    release = tmp_path/"release.json"
    release.write_text("{}")
    with pytest.raises(ValueError, match="incomplete"):
        cli.main(["--execute-final", "--release", str(release), "--manifest", "unused", "--checkpoint", "unused", "--out", str(tmp_path/"forbidden")])
    assert not (tmp_path/"forbidden").exists()


def test_release_rejects_dirty_source_before_files(monkeypatch, tmp_path):
    release = dict(approved_clean_head="HEAD", source_sha256={}, dataset_manifest_sha256="x",
                   config_sha256=ev.CONFIG_SHA256, checkpoint_sha256=ev.CHECKPOINT_SHA256,
                   approved_by="synthetic", cache_provenance_approved=True,
                   evaluation_protocol="protocol.md", evaluation_protocol_sha256="x")
    monkeypatch.setattr(cli.subprocess, "check_output", lambda argv, **kw: "HEAD" if "rev-parse" in argv else " M source")
    with pytest.raises(ValueError, match="clean Git"):
        cli.verify_release(tmp_path, release, tmp_path/"missing", tmp_path/"missing", tmp_path/"missing")


def test_original_production_options_unchanged():
    opts = SolverOptions.from_config()
    assert not opts.use_rel and opts.gate_side == "wire" and opts.lambda_area == 2
    assert ev.digest(Path(__file__).parents[1]/"configs/layout.json") == ev.CONFIG_SHA256


def test_synthetic_archive_loader_and_prediction_failure_isolation(cases, options, tmp_path):
    import io
    import tarfile
    from schemgen.gnn_data import circuit_graph
    from schemgen.schematic import schematic_to_json
    case = cases[0]
    cid = "synthetic:dut"
    prediction = {**case.prediction, "id": cid}
    (tmp_path/"records.jsonl").write_text(json.dumps({"id":cid, "graph":circuit_graph(case.netlist.top_cell)})+"\n")
    (tmp_path/"netlists.jsonl").write_text(json.dumps({"id":"synthetic", "netlist":".subckt dut VIN OUT\nR VIN OUT 1k\n.ends dut\n"})+"\n")
    ev.dump(tmp_path/"predictions.json", [prediction])
    with tarfile.open(tmp_path/"references.tar.gz", "w:gz") as archive:
        payload = json.dumps(schematic_to_json(case.reference)).encode()
        member = tarfile.TarInfo("analoggenie/synthetic.json")
        member.size = len(payload)
        archive.addfile(member, io.BytesIO(payload))
    manifest = dict(format="analoggenie", inputs=dict(records="records.jsonl", netlists="netlists.jsonl",
                    predictions="predictions.json", references="references.tar.gz"),
                    file_sha256={}, prediction_classes=prediction["classes"],
                    cases=[dict(id=cid, family="synthetic-f", stratum="synthetic")])
    loaded = cli.load_cases(manifest, tmp_path)
    assert loaded[0].input_error is None and loaded[0].prediction_error is None
    assert loaded[0].input_fingerprints["graph_sha256"] == ev.object_digest(circuit_graph(case.netlist.top_cell))
    ev.dump(tmp_path/"predictions.json", [])
    missing = cli.load_cases(manifest, tmp_path)
    assert missing[0].input_error is None and missing[0].prediction_error
    rows = ev.evaluate_cases(missing, tmp_path/"missing-prediction", *options, {"kind":"synthetic loader"})
    assert not rows[0]["valid"] and all(r["valid"] for r in rows[1:])


def test_release_fingerprint_verification(tmp_path, monkeypatch):
    (tmp_path/"src").mkdir()
    (tmp_path/"src"/"test.py").write_text("pass\n")
    (tmp_path/"pyproject.toml").write_text("")
    for name in ("config", "checkpoint", "dataset", "protocol"):
        (tmp_path/name).write_text(name)
    monkeypatch.setattr(cli, "CONFIG_SHA256", ev.digest(tmp_path/"config"))
    monkeypatch.setattr(cli, "CHECKPOINT_SHA256", ev.digest(tmp_path/"checkpoint"))
    monkeypatch.setattr(cli.subprocess, "check_output", lambda argv, **kw: "frozen-head" if "rev-parse" in argv else "")
    release = dict(approved_by="synthetic reviewer", cache_provenance_approved=True,
                   approved_clean_head="frozen-head", source_sha256={p.relative_to(tmp_path).as_posix(): ev.digest(p) for p in cli.source_files(tmp_path)},
                   config_sha256=cli.CONFIG_SHA256, checkpoint_sha256=cli.CHECKPOINT_SHA256,
                   dataset_manifest_sha256=ev.digest(tmp_path/"dataset"), evaluation_protocol="protocol",
                   evaluation_protocol_sha256=ev.digest(tmp_path/"protocol"))
    cli.verify_release(tmp_path, release, tmp_path/"dataset", tmp_path/"config", tmp_path/"checkpoint")
    (tmp_path/"src"/"test.py").write_text("changed\n")
    with pytest.raises(ValueError, match="source fingerprint"):
        cli.verify_release(tmp_path, release, tmp_path/"dataset", tmp_path/"config", tmp_path/"checkpoint")


@pytest.mark.parametrize("bulk, extra", [("s", 1), ("x", 0)])
def test_t3_extra_label_is_visible_in_count(cases, options, bulk, extra):
    from schemgen.circuit import Cell, Device, Netlist
    # B="s": the hidden bulk is on the net of its drawn source, so it follows the source (FORMAT 2.4 rule 5).
    # The grid router adds no name for it. The T3 safeguard still adds one.
    # B="x": the hidden bulk needs the name of its net. The grid router adds it, and T3 adds no second one.
    cell = Cell("dut", elements=[Device("M", "nmos", dict(D="x", G="g", S="s", B=bulk))])
    n = Netlist({"dut":cell}, "dut")
    positions = {0:(0,0,0,False)}
    grid = ev.route(n, "synthetic", "grid", positions, options[1])
    layered = ev.route(n, "synthetic", "layered", positions, options[1])
    assert len(layered.cells["dut"].labels) == len(grid.cells["dut"].labels)+extra
    assert len(layered.cells["dut"].labels) == 1
