"""Frozen three-method evaluation infrastructure; no model inference or policy changes.

Only the CLI's explicit final-execution gate may load real benchmark cases. Public
functions also accept in-memory synthetic fixtures for regression verification.
"""
from __future__ import annotations

import csv
import hashlib
import html
import json
import math
import random
import statistics
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from schemgen.agreement import (check_validity, orientation_agreement,
                               relation_agreement, score_case, unrelated_hits)
from schemgen.compare import compare_cells, extract_cell
from schemgen.gnn_data import circuit_graph, drawing_labels, is_ground, is_supply
from schemgen.metrics import (boxes_overlap, count_overlaps, layout_metrics,
                             mirrored_pairs, symmetry_offsets)
from schemgen.render import RenderOptions, render_schematic
from schemgen.schematic import save_schematic
from schemgen.simple_layout import PITCH, place_grid, place_symbol, realize

METHODS = ("gnn", "grid", "layered")
CHECKPOINT_SHA256 = "47acd082514c09282a99d94a2d89c938f85590e9fa4b37c2bf0938add7ce6133"
# configs/layout.json with LF line endings (.gitattributes). Re-frozen on 2026-12-01 for label_per_device 0 and supply_bulks 3.
CONFIG_SHA256 = "adc543cf439447bb516ecc02a8e016a0a677c791c19ed1a65fb233d3b7846a02"
BOOTSTRAP_SEED = 20261126
METRICS = ("valid", "exact_connectivity", "identity_preserved", "s_rel", "s_orient",
           "s_rel_raw", "s_orient_raw", "h3_agreement", "v3_agreement",
           "symmetry_offset_h_ref", "mirrored_pair_rate", "overlaps",
           "device_overlaps", "marker_overlaps", "device_marker_overlaps",
           "margin20_device_overlaps", "wire_device_hits", "unrelated_hits",
           "wire_overlaps", "crossings", "bends", "labels", "signal_hpwl",
           "wirelength", "wirelength_h_ref", "signal_hpwl_h_ref", "area",
           "area_h_ref2", "placement_seconds", "routing_seconds", "render_seconds",
           "scoring_seconds", "total_seconds", "inference_seconds")
HIGHER_BETTER = {"valid", "exact_connectivity", "identity_preserved", "s_rel",
                 "s_orient", "s_rel_raw", "s_orient_raw", "h3_agreement",
                 "v3_agreement", "mirrored_pair_rate"}
TIMINGS = {k for k in METRICS if k.endswith("_seconds")}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def object_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def dump(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else v
                             for k, v in row.items()})


@dataclass
class EvaluationCase:
    id: str
    family: str
    stratum: str
    netlist: object
    reference: object
    prediction: dict | None = None
    input_error: str | None = None
    prediction_error: str | None = None
    input_fingerprints: dict | None = None


def reference_scale(reference, top):
    """Fixed across methods; missing positive reference height stays unavailable."""
    heights = [d.box[3] - d.box[1] for d in reference.cells[top].devices
               if d.box[3] > d.box[1]]
    return statistics.median(heights) if heights else None


def place(cell, method, prediction, solver_options):
    if method == "gnn":
        from schemgen.solver import solve
        if prediction is None or prediction["devices"] != [d.name for d in cell.devices]:
            raise ValueError("missing prediction or device-order mismatch")
        positions, report = solve(cell, prediction, solver_options, trace_gate_side=False)
        return positions, asdict(report)
    if method == "layered":
        from schemgen.layered_layout import layered_placement
        return layered_placement(cell), None
    if method != "grid":
        raise ValueError(f"unknown method {method}")
    cells = place_grid(len(cell.devices))
    return {i: (cells[i][0] * PITCH, cells[i][1] * PITCH,
                *realize(d.name, d.kind, d.pins, None, model=d.model))
            for i, d in enumerate(cell.devices)}, None


def route(netlist, name, method, positions, router_options):
    if method == "layered":
        from schemgen.layered_layout import generate_from_positions
        return generate_from_positions(netlist, name, positions, router_options=router_options)
    from schemgen.router import schematic_from_devices
    devices = [place_symbol(d.name, d.kind, d.pins, positions[i][:2],
                            *positions[i][2:], model=d.model)
               for i, d in enumerate(netlist.top_cell.devices)]
    return schematic_from_devices(netlist, name, devices, router_options)


def identity_checks(cell, drawing):
    original = cell.devices
    device_ok = [(d.name, d.kind) for d in drawing.devices] == [(d.name, d.kind) for d in original]
    matched = {d.name: d for d in drawing.devices}
    terminal_ok = all(d.name in matched and [p.name for p in matched[d.name].pins] == list(d.pins)
                      for d in original)
    net_ok = all(d.name in matched and [(p.name, p.net) for p in matched[d.name].pins] == list(d.pins.items())
                 for d in original)
    ports_ok = [p.name for p in drawing.ports] == cell.ports
    return dict(device_identity=device_ok, terminal_order=terminal_ok, net_assignments=net_ok,
                port_identity=ports_ok, identity_preserved=device_ok and terminal_ok and net_ok and ports_ok)


def measure(output, case, h_ref):
    """Independent official validity and exact electrical extraction, including invalid layouts."""
    row = dict.fromkeys(METRICS)
    official, problems = score_case(output, case.reference, case.netlist, case.id)
    row.update({k: official[k] for k in ("valid", "s_rel", "s_orient", "s_cross", "s_bend", "tier")})
    row["validity_problems"] = problems
    row["exact_connectivity"] = False if output is None else None
    row["identity_preserved"] = False if output is None else None
    if output is None:
        return row
    drawing = output.cells[case.netlist.top]
    ref = case.reference.cells[case.netlist.top]
    row.update(identity_checks(case.netlist.top_cell, drawing))
    try:
        differences = compare_cells(extract_cell(drawing), case.netlist.top_cell)
        row.update(exact_connectivity=not differences, extraction_differences=differences,
                   extraction_error=None)
    except Exception as error:
        row.update(exact_connectivity=False, extraction_error=f"{type(error).__name__}: {error}")
    row.update(layout_metrics(drawing))
    row.update(s_rel_raw=relation_agreement(drawing, ref),
               s_orient_raw=orientation_agreement(drawing, ref),
               labels=len(drawing.labels), unrelated_hits=unrelated_hits(drawing))
    from schemgen.agreement import relation, orientation_class
    matched = {d.name: d for d in drawing.devices}
    comparable = [d for d in ref.devices if d.name in matched]
    row["s_rel_denominator"] = sum(relation(a, b) is not None
        for i, a in enumerate(comparable) for b in comparable[i+1:])
    row["s_orient_denominator"] = sum(orientation_class(d) is not None for d in comparable)
    row["grid_aligned"] = all(p[0] % 10 == p[1] % 10 == 0 for d in drawing.devices
        for p in [d.position, *(pin.position for pin in d.pins if pin.position is not None)])
    row["device_overlaps"] = count_overlaps([d.box for d in drawing.devices])
    row["marker_overlaps"] = count_overlaps([m.box for m in drawing.markers])
    row["device_marker_overlaps"] = sum(boxes_overlap(d.box, m.box) for d in drawing.devices for m in drawing.markers)
    row["margin20_device_overlaps"] = count_overlaps([(d.box[0]-20, d.box[1]-20, d.box[2]+20, d.box[3]+20)
                                                      for d in drawing.devices])
    graph = circuit_graph(case.netlist.top_cell)
    try:
        expected, found = drawing_labels(graph, ref), drawing_labels(graph, drawing)
        for head in ("h3", "v3"):
            pairs = [(a, b) for a, b in zip(expected[head], found[head]) if a >= 0]
            row[f"{head}_denominator"] = len(pairs)
            row[f"{head}_agreement"] = statistics.fmean(a == b for a, b in pairs) if pairs else None
        names = graph["devices"]
        pairs = [(names[i], names[j]) for (i, j), label in zip(expected["pairs"], expected["sym"]) if label == 1]
        row["symmetry_pairs"] = len(pairs)
        offsets = symmetry_offsets(drawing, pairs, reference="box-center")
        mirrored = mirrored_pairs(drawing, pairs)
        row["symmetry_offset"] = statistics.fmean(offsets) if offsets else None
        row["mirrored_pair_rate"] = statistics.fmean(mirrored) if mirrored else None
    except (KeyError, ValueError) as error:
        row["structural_metric_error"] = str(error)
    # Signal HPWL uses visible electrical pin positions, excludes rails, not labels/markers.
    nets = defaultdict(list)
    for d in drawing.devices:
        for p in d.pins:
            if p.position is not None and not is_supply(p.net) and not is_ground(p.net):
                nets[p.net].append(p.position)
    row["signal_hpwl"] = sum(max(p[0] for p in points)-min(p[0] for p in points)
                              + max(p[1] for p in points)-min(p[1] for p in points)
                              for points in nets.values())
    row["signal_net_count"] = len(nets)
    for key in ("wirelength", "signal_hpwl", "symmetry_offset"):
        row[key + "_h_ref"] = row.get(key) / h_ref if h_ref and row.get(key) is not None else None
    row["area_h_ref2"] = row["area"] / h_ref**2 if h_ref and row["area"] is not None else None
    heights = [d.box[3]-d.box[1] for d in drawing.devices if d.box[3] > d.box[1]]
    legacy_h = statistics.median(heights) if heights else 1.0
    # Exact legacy extra-metric eligibility: only officially valid drawings.
    row["legacy_area_per_device_h_drawing2"] = (row["area"] / (legacy_h**2 * len(drawing.devices))
        if row["valid"] and row["area"] is not None and drawing.devices else None)
    row["legacy_symmetry_offset_h_drawing"] = (row.get("symmetry_offset") / legacy_h
        if row["valid"] and row.get("symmetry_offset") is not None else None)
    return row


def comparison_svg(panels):
    """Keep renderer geometry; every panel has exactly one SVG unit per pixel."""
    parsed = []
    for title, svg, error in panels:
        root = ET.fromstring(svg) if svg else None
        bounds = list(map(float, root.attrib["viewBox"].split())) if root is not None else [0, 0, 200, 100]
        parsed.append((title, root, bounds, error))
    width = max(b[2] for _, _, b, _ in parsed)
    height = max(b[3] for _, _, b, _ in parsed)
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width=str((width+20)*len(parsed)),
                      height=str(height+60), viewBox=f"0 0 {(width+20)*len(parsed)} {height+60}")
    for i, (title, child, bounds, error) in enumerate(parsed):
        group = ET.SubElement(root, "g", transform=f"translate({i*(width+20)},0)")
        ET.SubElement(group, "text", x="5", y="20", **{"font-size": "15"}).text = title
        if child is None:
            ET.SubElement(group, "text", x="5", y="55").text = f"UNAVAILABLE: {error}"
        else:
            # Equal viewport/viewBox dimensions prohibit per-panel auto-fit rescaling.
            child.attrib.update(x="0", y="35", width=str(bounds[2]), height=str(bounds[3]))
            group.append(child)
    return ET.tostring(root, encoding="unicode")


def family_summary(rows):
    grouped = defaultdict(list)
    for row in rows:
        for scope, name in (("all", "All"), ("stratum", row["stratum"]), ("tier", row.get("tier", "Unavailable"))):
            grouped[(row["method"], scope, name)].append(row)
    result, families = [], []
    for (method, scope, name), group in sorted(grouped.items()):
        for metric in METRICS:
            values = [float(r[metric]) for r in group if r.get(metric) is not None]
            by_family = defaultdict(list)
            for r in group:
                if r.get(metric) is not None:
                    by_family[r["family"]].append(float(r[metric]))
            family_values = [statistics.fmean(v) for v in by_family.values()]
            result.append(dict(method=method, scope=scope, group=name, metric=metric,
                               requested=len(group), available=len(values), families_available=len(by_family),
                               mean=statistics.fmean(values) if values else None,
                               median=statistics.median(values) if values else None,
                               family_equal_mean=statistics.fmean(family_values) if family_values else None))
            if scope == "all":
                for family in sorted({r["family"] for r in group}):
                    members = [r for r in group if r["family"] == family]
                    fv = by_family.get(family, [])
                    families.append(dict(method=method, family=family, metric=metric, requested=len(members),
                                         available=len(fv), mean=statistics.fmean(fv) if fv else None))
    return result, families


def paired_summary(rows, draws=10000):
    """Same seeded cluster resamples across comparable metrics; difference = GNN-baseline."""
    lookup = {(r["case"], r["method"]): r for r in rows}
    ids = sorted({r["case"] for r in rows})
    # Fixed common family universe, never resample only successful circuits.
    families = sorted({r["family"] for r in rows})
    rng = random.Random(BOOTSTRAP_SEED)
    samples = [[rng.randrange(len(families)) for _ in families] for _ in range(draws)] if families else []
    result, differences = [], []
    for baseline in ("grid", "layered"):
        for metric in METRICS:
            grouped = defaultdict(list)
            wins = ties = losses = 0
            for cid in ids:
                a, b = lookup[(cid, "gnn")], lookup[(cid, baseline)]
                delta = None if a.get(metric) is None or b.get(metric) is None else float(a[metric])-float(b[metric])
                differences.append(dict(case=cid, family=a["family"], baseline=baseline, metric=metric, delta=delta))
                if delta is not None:
                    grouped[a["family"]].append(delta)
                    signed = delta if metric in HIGHER_BETTER else -delta
                    ties += abs(signed) <= 1e-12
                    wins += signed > 1e-12
                    losses += signed < -1e-12
            fv = {f: statistics.fmean(v) for f, v in grouped.items()}
            boot = []
            # Timing differences are descriptive, not quality wins/uncertainty tests.
            if metric not in TIMINGS:
                for sample in samples:
                    values = [fv[families[i]] for i in sample if families[i] in fv]
                    if values:
                        boot.append(statistics.fmean(values))
            boot.sort()
            def quantile(q):
                if not boot or len(fv) < 2:
                    return None
                p = (len(boot)-1)*q
                lo, hi = math.floor(p), math.ceil(p)
                return boot[lo] + (boot[hi]-boot[lo])*(p-lo)
            result.append(dict(baseline=baseline, metric=metric, requested=len(ids), paired=wins+ties+losses,
                               missing=len(ids)-wins-ties-losses, families_available=len(fv),
                               family_equal_delta=statistics.fmean(fv.values()) if fv else None,
                               wins=wins if metric not in TIMINGS else None,
                               ties=ties if metric not in TIMINGS else None,
                               losses=losses if metric not in TIMINGS else None,
                               ci95_low=quantile(.025), ci95_high=quantile(.975),
                               ci975_low=quantile(.0125), ci975_high=quantile(.9875)))
    return result, differences


def evaluate_cases(cases, out, solver_options, router_options, manifest, *, clock=time.perf_counter):
    """One attempt per requested case/method, fresh output only. Never infer a model."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    cases = sorted(cases, key=lambda c: c.id)
    if len({c.id for c in cases}) != len(cases):
        raise ValueError("duplicate requested case IDs")
    dump(out / "execution_manifest.json", {**manifest, "methods": METHODS,
         "solver_options": asdict(solver_options), "router_options": asdict(router_options),
         "render_options": asdict(RenderOptions()), "inference_mode": "cached; not timed here",
         "runtime_total_excludes": ["inference", "input loading", "report aggregation", "artifact I/O"]})
    # Save all fixed H values before any placement, route or scoring.
    scales = {}
    for case in cases:
        try:
            scales[case.id] = reference_scale(case.reference, case.netlist.top)
        except Exception:
            scales[case.id] = None
    dump(out / "normalization.json", {"definition": "median positive reference device-box height", "H_ref": scales})
    rows, failures = [], []
    for ordinal, case in enumerate(cases):
        folder = out / f"case_{ordinal:04d}"
        folder.mkdir()
        panels = []
        try:
            reference_svg = render_schematic(case.reference)
            warnings = check_validity(case.reference, case.netlist)
        except Exception as error:
            reference_svg, warnings = None, [f"{type(error).__name__}: {error}"]
        panels.append(("Reference", reference_svg, str(warnings)))
        for method in METHODS:
            start = clock()
            row = dict.fromkeys(METRICS)
            row.update(case=case.id, family=case.family, stratum=case.stratum, method=method,
                       valid=False, exact_connectivity=False, identity_preserved=False,
                       s_rel=0.0, s_orient=0.0, H_ref=scales[case.id], reference_warnings=warnings,
                       inference_mode="cached" if method == "gnn" else "not applicable",
                       failure=None, solver_status=None, input_fingerprints=case.input_fingerprints)
            output, svg, report = None, None, None
            stage = "input"
            try:
                if case.input_error:
                    raise ValueError(case.input_error)
                if method == "gnn" and case.prediction_error:
                    raise ValueError(case.prediction_error)
                row["prediction_sha256"] = object_digest(case.prediction) if method == "gnn" and case.prediction else None
                stage = "placement"
                t = clock()
                try:
                    positions, report = place(case.netlist.top_cell, method, case.prediction, solver_options)
                finally:
                    row["placement_seconds"] = clock()-t
                row["solver_status"] = report["status"] if report else None
                dump(folder / f"{method}_positions.json", {"positions": positions, "solver_report": report})
                stage = "routing"
                t = clock()
                try:
                    output = route(case.netlist, case.id, method, positions, router_options)
                finally:
                    row["routing_seconds"] = clock()-t
                save_schematic(output, folder / f"{method}.json")
                stage = "rendering"
                t = clock()
                try:
                    svg = render_schematic(output)
                finally:
                    row["render_seconds"] = clock()-t
            except Exception as error:
                row["failure"] = f"{stage}: {type(error).__name__}: {error}"
            t = clock()
            try:
                measurements = measure(output, case, scales[case.id])
                # Measurement initializes timing fields to unavailable: never erase actual timings.
                row.update({k: v for k, v in measurements.items() if k not in TIMINGS})
            except Exception as error:
                row["failure"] = (row["failure"] or "") + f" scoring: {type(error).__name__}: {error}"
            row["scoring_seconds"] = clock()-t
            # Sum measured pipeline stages rather than include variable disk write costs.
            row["total_seconds"] = sum(row[k] or 0 for k in ("placement_seconds", "routing_seconds", "render_seconds", "scoring_seconds"))
            row["attempt_wall_seconds"] = clock()-start
            if svg:
                (folder / f"{method}.svg").write_text(svg, encoding="utf-8")
            if (row["failure"] or not row["valid"] or not row["exact_connectivity"]
                    or not row["identity_preserved"] or (row.get("overlaps") or 0) > 0
                    or row.get("grid_aligned") is False):
                failures.append(row.copy())
            rows.append(row)
            dump(folder / f"{method}_result.json", row)
            panels.append((method.upper(), svg, row["failure"] or str(row.get("validity_problems"))))
        if reference_svg:
            (folder / "reference.svg").write_text(reference_svg, encoding="utf-8")
        panel_order = {"Reference": 0, "GRID": 1, "LAYERED": 2, "GNN": 3}
        panels.sort(key=lambda p: panel_order[p[0]])
        (folder / "comparison.svg").write_text(comparison_svg(panels), encoding="utf-8")
    aggregate, families = family_summary(rows)
    paired, differences = [], []
    for scope, name in [("all", "All"), *(("stratum", s) for s in sorted({r["stratum"] for r in rows}))]:
        group = rows if scope == "all" else [r for r in rows if r["stratum"] == name]
        p, d = paired_summary(group)
        paired.extend(dict(scope=scope, group=name, **r) for r in p)
        differences.extend(dict(scope=scope, group=name, **r) for r in d)
    write_csv(out / "per_circuit.csv", rows)
    write_csv(out / "aggregate.csv", aggregate)
    write_csv(out / "family_stratified.csv", families)
    write_csv(out / "paired_differences.csv", differences)
    write_csv(out / "win_tie_loss_uncertainty.csv", paired)
    write_csv(out / "runtime.csv", [{k: r.get(k) for k in ("case", "method", "inference_mode", *sorted(TIMINGS), "attempt_wall_seconds")} for r in rows])
    dump(out / "failures.json", failures)
    dump(out / "results.json", rows)
    (out / "REPORT.md").write_text(
        f"# Evaluation outputs\n\nRun kind: {manifest.get('kind', 'unspecified')}. "
        f"Requested {len(cases)} cases, {len(rows)} method attempts; {len(failures)} failed correctness/processing checks.\n\n"
        "All requested attempts remain in per_circuit.csv. Official scores include invalid drawings as zero; "
        "raw unavailable metrics are empty/null. aggregate.csv reports case/family means and denominators; "
        "paired summaries use fixed-family resampling (10,000, seed20261126), descriptive 95% and 97.5% intervals. "
        "No interval is inferred with fewer than two available families. No global simultaneous claim.\n\n"
        "Inference is cached and its time unavailable; total_seconds excludes inference and I/O. "
        "T3 retains port-direction and hidden-terminal labels, affecting label comparisons. "
        "Text-label overlap/readability are not measured. Inspect failures.json and every common-scale comparison.svg. "
        "No tuning may use these outcomes.\n", encoding="utf-8")
    dump(out / "output_fingerprints.json", {p.relative_to(out).as_posix(): digest(p)
         for p in sorted(out.rglob("*")) if p.is_file()})
    return rows
