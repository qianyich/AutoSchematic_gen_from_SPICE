#!/usr/bin/env python3
"""Development-only oracle diagnosis; never changes production placement or routing.

Run with the repository's existing OR-Tools dependency directory on PYTHONPATH,
or pass --deps. Cached predictions are used throughout; no model inference/training.
The ten IDs below are the fixed cohort of the preceding in-memory group study.
"""
from __future__ import annotations

import argparse
import collections
import copy
import csv
import hashlib
import heapq
import html
import inspect
import json
import math
import platform
import statistics
import subprocess
import sys
import tarfile
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if "--deps" in sys.argv:
    sys.path.insert(0, sys.argv[sys.argv.index("--deps") + 1])

from schemgen import solver
from schemgen.agreement import (hidden_pins, orientation_agreement, orientation_class,
                               relation_agreement, score_case)
from schemgen.compare import compare_cells, extract_cell
from schemgen.connectivity import check_schematic
from schemgen.gnn.vocab import HEAD_CLASSES, HEADS
from schemgen.gnn_data import drawing_labels, is_ground, is_supply
from schemgen.metrics import (boxes_overlap, layout_metrics, mirrored_pairs,
                             segment_enters_box, symmetry_offsets)
from schemgen.render import RenderOptions, render_schematic
from schemgen.router import DIRS, RouterOptions, _edge_side, schematic_from_devices
from schemgen.schematic import (ROTATIONS, Drawing, Schematic, save_schematic,
                               schematic_from_json)
from schemgen.simple_layout import place_symbol, symbol
from schemgen.spice import read_spice

DEVELOPMENT_IDS = (
    "ag-247:dut", "ag-2187:opamp", "ag-514:dut", "ag-2223:opamp", "ag-1626:A1",
    "ag-1667:opamp", "ag-2572:dut", "ag-1127:dut", "ag-1688:dut", "ag-1372:comparator",
)
GROUP_HEADS = {"A": (), "B": ("orient",), "C": ("h3", "v3"), "D": ("sym",)}
PRIMARY_METRICS = ("s_rel", "s_orient", "symmetry_offset", "mirrored_pairs", "crossings",
                   "bends", "wirelength", "labels", "area_norm", "pin_alignment",
                   "facing_clear_alignment", "pin_distance_norm", "detour_ratio")
HIGHER_BETTER = {"s_rel", "s_orient", "mirrored_pairs", "pin_alignment", "facing_clear_alignment"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, rows):
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with Path(path).open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, keys)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in row.items()})


def mean(values):
    values = [x for x in values if x is not None]
    return statistics.fmean(values) if values else None


def normalize(length, area, scale):
    if scale <= 0:
        raise ValueError("normalization scale must be positive")
    return (None if length is None else length / scale,
            None if area is None else area / scale ** 2)


def oracle_prediction(original, record, heads, policy, options):
    """Swap argmax mass with truth (control) or one-hot truth (primary).

    Class names, not assumed class indices, map current labels into predictions.
    Pair order may differ, but reversed/missing/duplicate pairs are rejected.
    Tied maxima cannot necessarily express a new unique winner by permutation:
    those controls abstain, preserving the complete original vector.
    """
    if original["devices"] != record["graph"]["devices"]:
        raise ValueError("device order mismatch")
    pairs = [tuple(p) for p in original["pairs"]]
    label_pairs = [tuple(p) for p in record["labels"]["pairs"]]
    if len(set(pairs)) != len(pairs) or len(set(label_pairs)) != len(label_pairs):
        raise ValueError("duplicate pairs")
    if set(pairs) != set(label_pairs) or any(i >= j for i, j in pairs):
        raise ValueError("pair identity/order mismatch")
    label_index = {pair: k for k, pair in enumerate(label_pairs)}
    result = copy.deepcopy(original)
    coverage = []
    for head in HEADS:
        classes = original["classes"][head]
        if len(set(classes)) != len(classes) or set(classes) != set(HEAD_CLASSES[head]):
            raise ValueError(f"class mapping mismatch: {head}")
        labels = record["labels"][head]
        rows = original["probs"][head]
        if len(rows) != (len(original["devices"]) if head == "orient" else len(pairs)):
            raise ValueError(f"probability row count mismatch: {head}")
        info = dict(head=head, requested=head in heads, total=len(rows), known=0, unknown=0,
                    replaced=0, winning_class_corrected=0, tied_control_unavailable=0,
                    max_confidence_changed=0, multiset_changed=0, strength_changed=0)
        for k, p in enumerate(rows):
            if len(p) != len(classes) or any(not math.isfinite(v) or v < 0 for v in p) or not math.isclose(sum(p), 1, abs_tol=1e-5):
                raise ValueError(f"invalid probabilities: {head}:{k}")
            label = labels[k if head == "orient" else label_index[pairs[k]]]
            if label < 0:
                info["unknown"] += 1
                continue
            if label >= len(HEAD_CLASSES[head]):
                raise ValueError(f"invalid label: {head}:{k}")
            info["known"] += 1
            if head not in heads:
                continue
            truth = classes.index(HEAD_CLASSES[head][label])
            winner = max(range(len(p)), key=p.__getitem__)
            q = list(p)
            if policy == "onehot":
                q = [float(i == truth) for i in range(len(p))]
            elif policy == "confidence":
                q[winner], q[truth] = q[truth], q[winner]
                if max(range(len(q)), key=q.__getitem__) != truth:
                    info["tied_control_unavailable"] += 1
                    continue
                assert sorted(q) == sorted(p) and max(q) == max(p)
            else:
                raise ValueError(policy)
            result["probs"][head][k] = q
            info["replaced"] += 1
            info["winning_class_corrected"] += winner != truth
            info["max_confidence_changed"] += max(q) != max(p)
            info["multiset_changed"] += sorted(q) != sorted(p)
            info["strength_changed"] += strength(head, p, options) != strength(head, q, options)
        coverage.append(info)
    return result, coverage


def strength(head, p, options):
    if head == "orient":
        return "fixed"
    if head == "rel":
        return "soft" if options.use_rel and max(p) >= options.soft_p else "inactive"
    # Symmetry has only a positive constraint; confident negative is not hard.
    confidence = p[1] if head == "sym" else max(p)
    hard = options.sym_hard_p if head == "sym" else options.hard_p
    soft = options.sym_soft_p if head == "sym" else options.soft_p
    return "hard" if confidence >= hard else "soft" if confidence >= soft else "inactive"


class SolverObservation:
    """Observe actual solver locals/returns; do not replace functions or models.

    Limited to the inspected implementation, with source fingerprint and shape
    assertions. Stable identities come from builder closures, never log strings.
    The trace is restricted to call/return events in five solver functions.
    """
    def __init__(self):
        self.initial = []
        self.demoted = []
        self.models = {}
        self.attempts = []
        self.metadata = {}
        self.before_orient = None
        self.after_orient = None
        self.final_locals = {}

    def identify(self, item):
        builder = item[2]
        sym = isinstance(builder, tuple)
        f = builder[1] if sym else builder
        closure = dict(zip(f.__code__.co_freevars, (v.cell_contents for v in f.__closure__ or ())))
        i, j = closure["i"], closure["j"]
        head = "sym" if sym else "h3" if closure["kind"] == "x" else "v3"
        cls = "yes" if sym else closure["cls"]
        uid = f"{head}:{i}:{j}:{cls}"
        if id(f) not in self.metadata:
            self.metadata[id(f)] = dict(id=uid, head=head, i=i, j=j, cls=cls,
                                        confidence=item[0], description=item[1],
                                        pitch_grid_units=None if sym else closure["pitch"](closure["kind"], i, j),
                                        difference_edges=item[3] if len(item) > 3 else None)
        return self.metadata[id(f)]

    def trace(self, frame, event, arg):
        if frame.f_globals.get("__name__") != solver.__name__:
            return None
        name = frame.f_code.co_name
        if name not in {"solve", "_consistent", "build", "run", "_gate_sides"}:
            return None
        frame.f_trace_lines = False
        loc = frame.f_locals
        if event == "call":
            if name == "_consistent":
                self.initial = [self.identify(x) for x in loc["hard"]]
                assert len({x["id"] for x in self.initial}) == len(self.initial)
            elif name == "_gate_sides":
                self.before_orient = list(loc["classes"])
        elif event == "return":
            if name == "_consistent" and arg is not None:
                self.demoted = [self.identify(x) for x in arg[1]]
            elif name == "build" and arg is not None:
                self.models[id(arg[0])] = dict(objective=loc["objective"], dropped=loc["dropped"],
                    retained=[self.identify(x) for x in loc["hard"][loc["dropped"]:]],
                    removed=[self.identify(x) for x in loc["hard"][:loc["dropped"]]])
            elif name == "run" and arg is not None:
                cp, status = arg
                self.attempts.append(dict(self.models[id(loc["model"])], status=cp.StatusName(status),
                    deterministic_budget=loc["seconds"], wall_seconds=cp.WallTime(),
                    deterministic_time=cp.ResponseProto().deterministic_time))
            elif name == "_gate_sides" and arg is not None:
                self.after_orient = list(arg)
            elif name == "solve" and arg is not None:
                self.final_locals = dict(bound=loc["bound"], span=loc["span"], margin=loc["m"],
                    boxes=loc["boxes"], centers=loc["centre"], grid=loc["g"])
        return self.trace

    def solve(self, cell, prediction, options):
        if sys.gettrace() is not None:
            raise RuntimeError("refuse to replace an existing debugger/trace")
        started = time.monotonic()
        sys.settrace(self.trace)
        try:
            positions, report = solver.solve(cell, prediction, options)
        finally:
            sys.settrace(None)
        assert self.attempts and self.attempts[-1]["objective"]
        final = self.attempts[-1]
        assert report.hard == len(self.initial)
        assert report.dropped == [x["description"] for x in self.demoted + final["removed"]]
        assert len(final["retained"]) + len(final["removed"]) + len(self.demoted) == len(self.initial)
        changes = [dict(device=cell.devices[i].name, before=a, after=b)
                   for i, (a, b) in enumerate(zip(self.before_orient, self.after_orient)) if a != b]
        diag = dict(options=asdict(options), report=asdict(report),
                    initial_hard=self.initial, initial_soft_count=report.soft,
                    consistency_demoted=self.demoted, feasibility_removed=final["removed"],
                    retained_hard=final["retained"],
                    retained_by_head=dict(collections.Counter(x["head"] for x in final["retained"])),
                    attempts=self.attempts,
                    solution_provenance="optimized" if final["status"] in ("OPTIMAL", "FEASIBLE") else "feasibility_hint",
                    gate_side_changes=changes, model_geometry=self.final_locals,
                    observer_wall_seconds=time.monotonic() - started)
        return positions, diag


def placed(cell, positions):
    return [place_symbol(d.name, d.kind, d.pins, positions[i][:2], *positions[i][2:], model=d.model)
            for i, d in enumerate(cell.devices)]


def family_membership(records):
    """Reproduce preceding topology-only split, without scoring audit records."""
    parent = list(range(len(records)))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    def union(a, b):
        a, b = root(a), root(b)
        if a != b:
            parent[max(a, b)] = min(a, b)
    entries, hashes = {}, {}
    features = []
    for i, record in enumerate(records):
        entry = record["id"].split(":", 1)[0]
        if entry in entries:
            union(i, entries[entry])
        if record["hash"] in hashes:
            union(i, hashes[record["hash"]])
        entries[entry], hashes[record["hash"]] = i, i
        graph = record["graph"]
        nd = len(graph["devices"])
        labels = ["D" + str(k) for k in graph["kinds"]] + ["N" + str((p, s, b)) for p, s, b in zip(graph["net_port"], graph["net_supply"], graph["net_ground"])]
        adj = [[] for _ in labels]
        for d, n, role in graph["pins"]:
            adj[d].append((nd + n, role)); adj[nd + n].append((d, role))
        tokens = collections.Counter()
        for depth in range(3):
            tokens.update((depth, label) for label in labels)
            labels = [hashlib.sha256(repr((labels[k], sorted((role, labels[j]) for j, role in adj[k]))).encode()).hexdigest()[:16] for k in range(len(labels))]
        features.append(tokens)
    for i, a in enumerate(features):
        ni = len(records[i]["graph"]["devices"])
        for j in range(i):
            nj = len(records[j]["graph"]["devices"])
            if abs(ni - nj) > .15 * max(ni, nj):
                continue
            b = features[j]
            inter = sum((a & b).values())
            if inter / (sum(a.values()) + sum(b.values()) - inter) >= .85:
                union(i, j)
    families = collections.defaultdict(list)
    for i, r in enumerate(records):
        families[root(i)].append(r)
    membership = {}
    for members in families.values():
        key = hashlib.sha256("|".join(sorted({r["hash"] for r in members})).encode()).hexdigest()
        for r in members:
            membership[r["id"]] = dict(family=key, split="audit" if int(key, 16) % 3 == 0 else "development")
    assert all(membership[r]["split"] == "development" for r in DEVELOPMENT_IDS)
    assert len({membership[r]["family"] for r in DEVELOPMENT_IDS}) == 10
    return membership


def reference_placement(cell, reference, grid):
    """Keep every reference origin/pin exactly; derive frames from pin geometry.

    Converted rotation/mirror fields use a different convention. Enumerating the
    current symbol frames is a representation conversion, not a geometric move.
    Body boxes may change; report this and measure overlaps after regeneration.
    No snapping, scaling, translation, hidden-pin repair, or terminal reordering.
    """
    byname = {d.name: d for d in reference.devices}
    positions, changes, failures = {}, [], []
    for i, d in enumerate(cell.devices):
        ref = byname.get(d.name)
        if ref is None or ref.kind != d.kind or [p.name for p in ref.pins] != list(d.pins):
            failures.append(f"{d.name}: device/type/terminal-order mismatch")
            continue
        if any(v % grid for v in ref.position):
            failures.append(f"{d.name}: reference origin off grid")
            continue
        wanted = [(p.name, p.position) for p in ref.pins]
        matches = []
        for rot in ROTATIONS:
            for mirror in (False, True):
                candidate = place_symbol(d.name, d.kind, d.pins, ref.position, rot, mirror, model=d.model)
                if [(p.name, p.position) for p in candidate.pins] == wanted:
                    matches.append(candidate)
        if not matches:
            failures.append(f"{d.name}: no current frame reproduces all visible/hidden reference pins at original origin")
            continue
        chosen = matches[0]
        if any(p.position and any(v % grid for v in p.position) for p in chosen.pins):
            failures.append(f"{d.name}: pin off grid")
        positions[i] = (*ref.position, chosen.rotation, chosen.mirror)
        changes.append(dict(device=d.name, reference_frame=[ref.rotation, ref.mirror],
                            current_frame=[chosen.rotation, chosen.mirror],
                            reference_box=ref.box, current_box=chosen.box,
                            box_changed=tuple(ref.box) != tuple(chosen.box)))
    return (positions if not failures else None), dict(available=not failures, reasons=failures,
                transformation="frames derived from exact pin matching; coordinates unchanged; current body boxes substituted",
                devices=changes)


def signal_points(cell, drawing):
    byname = {d.name: d for d in drawing.devices}
    pins = {(d.name, p.name): p for d in drawing.devices for p in d.pins}
    result = {}
    for net, members in cell.nets().items():
        if is_supply(net) or is_ground(net):
            continue
        result[net] = [(byname[d], pins[d, p]) for d, p in members
                       if (d, p) in pins and pins[d, p].position is not None]
    return result


def shortest_wire_path(drawing, net, start, end):
    """Physical wire path only. Labels never supply zero-cost teleport edges.

    Router wires are split at junctions. Interior polyline vertices connect the
    same wire; crossings of two interior segments create no graph junction.
    """
    adj = collections.defaultdict(list)
    for wire in drawing.wires:
        if wire.net != net:
            continue
        for a, b in zip(wire.points, wire.points[1:]):
            a, b = tuple(a), tuple(b)
            length = math.dist(a, b)
            adj[a].append((b, length)); adj[b].append((a, length))
    start, end = tuple(start), tuple(end)
    heap, seen = [(0.0, start)], {}
    while heap:
        dist, point = heapq.heappop(heap)
        if point in seen:
            continue
        seen[point] = dist
        if point == end:
            return dist
        for nxt, weight in adj[point]:
            if nxt not in seen:
                heapq.heappush(heap, (dist + weight, nxt))
    return None


def placement_metrics(cell, drawing, scale):
    points = signal_points(cell, drawing)
    eligible, hpwl, distances, detours, per_net = [], 0, [], [], []
    for net, pts in points.items():
        if len({d.name for d, _ in pts}) >= 2:
            xs = [p.position[0] for _, p in pts]; ys = [p.position[1] for _, p in pts]
            hpwl += max(xs) - min(xs) + max(ys) - min(ys)
        # Exactly two electrical terminals, both visible, on distinct devices.
        if len(cell.nets()[net]) != 2 or len(pts) != 2 or pts[0][0].name == pts[1][0].name:
            continue
        (a, p), (b, q) = pts
        x, y = p.position; xx, yy = q.position
        distance = abs(xx - x) + abs(yy - y)
        horizontal, vertical = y == yy and x != xx, x == xx and y != yy
        facing = False
        if horizontal or vertical:
            side_a, side_b = DIRS[_edge_side(p.position, a.box)], DIRS[_edge_side(q.position, b.box)]
            facing = side_a == (-side_b[0], -side_b[1]) and (xx-x)*side_a[0] + (yy-y)*side_a[1] > 0
        clear = facing and not any(segment_enters_box((p.position, q.position), d.box) for d in drawing.devices if d.name not in (a.name, b.name))
        path = shortest_wire_path(drawing, p.net, p.position, q.position) if p.net == q.net else None
        ratio = path / distance if path is not None and distance > 0 else None
        distances.append(distance / scale)
        detours.append(ratio)
        item = dict(net=net, pins=[f"{a.name}.{p.name}", f"{b.name}.{q.name}"],
                    horizontal=horizontal, vertical=vertical, aligned=horizontal or vertical,
                    facing_clear=clear, manhattan=distance, manhattan_norm=distance/scale,
                    physical_path_length=path, detour_ratio=ratio)
        eligible.append(item); per_net.append(item)
    def rate(key):
        return mean([int(p[key]) for p in eligible])
    nearest = []
    for i, a in enumerate(drawing.devices):
        gaps = [max(0, a.box[0]-b.box[2], b.box[0]-a.box[2]) + max(0, a.box[1]-b.box[3], b.box[1]-a.box[3])
                for j, b in enumerate(drawing.devices) if i != j]
        if gaps:
            nearest.append(min(gaps) / scale)
    return dict(eligible_two_pin_nets=len(eligible), horizontal_alignment=rate("horizontal"),
                vertical_alignment=rate("vertical"), pin_alignment=rate("aligned"),
                facing_clear_alignment=rate("facing_clear"), pin_distance_norm=mean(distances),
                pin_manhattan_total=sum(p["manhattan"] for p in eligible),
                hpwl_signal=hpwl, hpwl_signal_norm=hpwl/scale,
                nearest_box_gap_norm=statistics.median(nearest) if nearest else None,
                detour_ratio=mean(detours), physical_two_pin_paths=sum(v is not None for v in detours),
                per_net=per_net)


def symmetry(drawing, pairs, scale):
    offsets = symmetry_offsets(drawing, pairs, reference="box-center") if pairs else []
    return mean(offsets) / scale if offsets else None


def evaluate(schematic, reference, netlist, record, scale, prediction):
    drawing = schematic.cells[netlist.top]
    ref = reference.cells[netlist.top]
    official, problems = score_case(schematic, reference, netlist, record["id"])
    errors, inconsistencies = check_schematic(schematic, netlist)
    extraction = compare_cells(extract_cell(drawing), netlist.top_cell)
    names = record["graph"]["devices"]
    refpairs = [(names[i], names[j]) for (i,j), label in zip(record["labels"]["pairs"], record["labels"]["sym"]) if label == 1]
    predpairs = [(names[i], names[j]) for (i,j), p in zip(prediction["pairs"], prediction["probs"]["sym"])
                 if p[1] >= .5 and netlist.top_cell.devices[i].kind == netlist.top_cell.devices[j].kind and netlist.top_cell.devices[i].kind in solver.CONTROL_PIN]
    values = layout_metrics(drawing)
    values.update({k: official[k] for k in ("valid", "s_rel", "s_orient", "s_cross", "s_bend")})
    values.update(s_rel_raw=relation_agreement(drawing, ref), s_orient_raw=orientation_agreement(drawing, ref),
                  exact_connectivity=not extraction, connectivity_consistent=not errors and not inconsistencies,
                  identity_preserved=[(d.name,d.kind,[p.name for p in d.pins]) for d in drawing.devices] == [(d.name,d.kind,list(d.pins)) for d in netlist.top_cell.devices],
                  labels=len(drawing.labels), hidden_pins_required=hidden_pins(drawing),
                  normalization_scale=scale, symmetry_offset=symmetry(drawing, refpairs, scale),
                  predicted_symmetry_offset=symmetry(drawing, predpairs, scale),
                  mirrored_pairs=mean([int(v) for v in mirrored_pairs(drawing, refpairs)]) if refpairs else None,
                  reference_pair_count=len(refpairs), predicted_pair_count=len(predpairs),
                  problems=problems, extraction_differences=extraction,
                  check_errors=errors, check_inconsistencies=inconsistencies,
                  block_devices=sum(d.kind in ("block", "subckt") for d in drawing.devices))
    values["wirelength_norm"], values["area_norm"] = normalize(values["wirelength"], values["area"], scale)
    # Only geometry/topology and physical wires are consulted by placement_metrics.
    values.update(placement_metrics(netlist.top_cell, drawing, scale))
    return values


def summary_rows(rows):
    baseline = {r["circuit"]: r for r in rows if r["group"] == "A" and r["available"]}
    out = {}
    for group in dict.fromkeys(r["group"] for r in rows):
        subset = [r for r in rows if r["group"] == group and r["available"]]
        metrics = {}
        for key in PRIMARY_METRICS + ("valid", "exact_connectivity", "wirelength_norm", "hpwl_signal_norm", "nearest_box_gap_norm", "overlaps"):
            vals = [r[key] for r in subset if r.get(key) is not None]
            diffs = [r[key]-baseline[r["circuit"]][key] for r in subset
                     if r.get(key) is not None and baseline[r["circuit"]].get(key) is not None]
            sign = -1 if key in HIGHER_BETTER or key in ("valid", "exact_connectivity") else 1
            metrics[key] = dict(n=len(vals), mean=mean(vals), median=statistics.median(vals) if vals else None,
                delta_mean=mean(diffs), delta_median=statistics.median(diffs) if diffs else None,
                wins=sum(d*sign < -1e-9 for d in diffs), ties=sum(abs(d) <= 1e-9 for d in diffs),
                losses=sum(d*sign > 1e-9 for d in diffs))
        out[group] = dict(available=len(subset), requested=sum(r["group"]==group for r in rows), metrics=metrics)
    return out


def comparison_svg(path, circuit, panels):
    """Nested SVGs share one coordinate-to-pixel scale; no per-panel autofit."""
    parsed = []
    for label, svg in panels:
        if svg is None:
            parsed.append((label, None, (0,0,800,500)))
        else:
            root = ET.fromstring(svg)
            parsed.append((label, root, tuple(map(float, root.attrib["viewBox"].split()))))
    w = max(b[2] for _,_,b in parsed); h = max(b[3] for _,_,b in parsed)
    cols = 3; cellw, cellh = w+30, h+60
    height = math.ceil(len(parsed)/cols)*cellh+35
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cols*cellw} {height}" font-family="Arial">', '<rect width="100%" height="100%" fill="white"/>',f'<text x="10" y="22" font-size="18">{html.escape(circuit)} — common display scale</text>']
    for k,(label,root,box) in enumerate(parsed):
        x,y = (k%cols)*cellw,35+(k//cols)*cellh
        parts.append(f'<text x="{x+8}" y="{y+20}" font-size="16">{html.escape(label)}</text>')
        if root is None:
            parts.append(f'<text x="{x+8}" y="{y+48}" font-size="14">Unavailable — see diagnostics/report</text>')
        else:
            root.set("x",str(x+10)); root.set("y",str(y+30))
            root.set("width",str(box[2])); root.set("height",str(box[3]))
            parts.append(ET.tostring(root,encoding="unicode"))
    Path(path).write_text("\n".join(parts)+"\n</svg>\n",encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    default = ROOT / "data/diagnosis_20261123"
    ap.add_argument("--records",type=Path,default=default/"val.jsonl")
    ap.add_argument("--predictions",type=Path,default=default/"pred_val.json")
    ap.add_argument("--netlists",type=Path,default=default/"analoggenie_netlists_spice.jsonl")
    ap.add_argument("--references",type=Path,default=default/"analoggenie_schematics.tar.gz")
    ap.add_argument("--checkpoint",type=Path,default=ROOT/"data/review_gnn_20261120/best.pt")
    ap.add_argument("--config",type=Path,default=solver.DEFAULT_CONFIG)
    ap.add_argument("--out",type=Path,default=ROOT/"runs/layout_bottleneck_diagnosis")
    ap.add_argument("--deps",type=Path)
    ap.add_argument("--resume",action="store_true",help="reuse completed groups only if input/config/source fingerprints match")
    args = ap.parse_args()
    if args.out.exists() and not args.resume:
        ap.error("output exists; choose a new directory or explicitly --resume")
    options = solver.SolverOptions.from_config(args.config)
    router_options = RouterOptions.from_config(args.config)
    records = [json.loads(line) for line in args.records.read_text(encoding="utf-8").splitlines()]
    membership = family_membership(records)
    chosen = {r["id"]:r for r in records if r["id"] in DEVELOPMENT_IDS}
    assert set(chosen) == set(DEVELOPMENT_IDS)
    predictions = {p["id"]:p for p in json.loads(args.predictions.read_text(encoding="utf-8")) if p["id"] in chosen}
    texts = {r["id"]:r["netlist"] for r in map(json.loads,args.netlists.read_text(encoding="utf-8").splitlines()) if r.get("netlist") and r["id"] in {k.split(":")[0] for k in chosen}}
    inputs = [args.records,args.predictions,args.netlists,args.references,args.checkpoint,args.config]
    sources = [ROOT/"src/schemgen"/name for name in ("solver.py","router.py","render.py","simple_layout.py","gnn_data.py","agreement.py","metrics.py","compare.py","connectivity.py","schematic.py","circuit.py","gnn/model.py","gnn/vocab.py","gnn/data.py")]
    fingerprint = {str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p):sha(p) for p in inputs+sources+[Path(__file__)]}
    git = lambda *argv:subprocess.check_output(["git",*argv],cwd=ROOT,text=True).strip()
    manifest = dict(branch=git("branch","--show-current"),head=git("rev-parse","HEAD"),
        git_status_before=git("status","--porcelain=v1"),python=sys.version,platform=platform.platform(),
        solver_options=asdict(options),router_options=asdict(router_options),fingerprints=fingerprint,
        checkpoint=dict(path=str(args.checkpoint),declared_model="supervised_balanced_s1",seed=1,
                        provenance="data/review_gnn_20261120/provenance.json; cached validation predictions reused, association not reverified by inference"),
        selection=[dict(circuit=k,**membership[k]) for k in DEVELOPMENT_IDS],
        split=dict(records=dict(collections.Counter(x["split"] for x in membership.values())),
                   families={s:len({v["family"] for v in membership.values() if v["split"]==s}) for s in ("development","audit")},
                   policy="same source entry/hash union; 0/1/2-hop role-aware token Jaccard >=0.85, device-count difference <=15%; family hash modulo 3 selects audit"),
        prior_study="Fixed ten-circuit cohort recovered from preceding conversation; no persisted group-study script/results were found. Family split reproduced and verified, no audit outcomes evaluated.",
        oracle_policies=dict(primary="known labels one-hot; unknown vectors untouched",control="swap original argmax mass with truth; preserve full multiset; abstain on incompatible ties; symmetry negative can still change positive-constraint activation"),
        normalization="per-circuit median positive baseline current-symbol box height; all groups use same H; length/H, area/H^2, no division by device count",
        restrictions="development only; no training, optimizer, production changes, audit/Core40 evaluation",
        observer="sys.settrace call/return observation only; no monkeypatch/model/parameter changes; extra Python overhead recorded",
        metric_limits="label count does not measure text overlap; G body boxes/fonts/conventions differ; detours use physical paths, omit disconnected/zero-distance nets, labels never count as a route; original reference interior segment junctions not split by this diagnostic may lack a measurable path",
        wall_started=time.time())
    import ortools
    manifest["ortools"] = ortools.__version__
    if args.resume:
        old = json.loads((args.out/"manifest.json").read_text(encoding="utf-8"))
        if old["fingerprints"] != fingerprint or old["head"] != manifest["head"]:
            raise ValueError("resume fingerprint/revision mismatch")
        manifest=old
    else:
        args.out.mkdir(parents=True)
        for folder in ("comparisons","schematics","details"):
            (args.out/folder).mkdir()
        dump(args.out/"manifest.json",manifest)
    enabled = ["orient","h3","v3","sym"] + (["rel"] if options.use_rel else [])
    groups = [("A",(),"original")] + [(g, GROUP_HEADS.get(g,enabled), policy)
              for policy in ("onehot","confidence") for g in ("B","C","D","E")]
    rows, coverage, diagnostics = [], [], {}
    with tarfile.open(args.references) as archive:
        for rid in DEVELOPMENT_IDS:
            record=chosen[rid]; original=predictions[rid]; original_digest=hashlib.sha256(json.dumps(original,sort_keys=True).encode()).hexdigest()
            entry,cellname=rid.split(":",1)
            n=read_spice(texts[entry],top=cellname)
            full=schematic_from_json(json.loads(archive.extractfile(f"analoggenie/{entry}.json").read()))
            ref=full.cells[cellname]
            reference=Schematic(rid,full.source,cellname,{cellname:ref})
            if record["graph"]["devices"] != [d.name for d in n.top_cell.devices]:
                raise ValueError(f"{rid}: netlist device order differs")
            regenerated=drawing_labels(record["graph"],ref)
            assert regenerated == record["labels"],f"{rid}: cached labels differ from current label generator"
            base_path=args.out/"details"/(rid.replace(":","_")+"_A.json")
            scale=None; panels=[]
            for group,heads,policy in groups:
                label=group if group=="A" else group+"_"+policy
                stem=rid.replace(":","_")+"_"+label
                detail_path=args.out/"details"/(stem+".json")
                if args.resume and detail_path.exists():
                    detail=json.loads(detail_path.read_text(encoding="utf-8"))
                    row=detail["row"]; cov=detail["coverage"]; diag=detail["diagnostics"]
                    svg=(args.out/"comparisons"/(stem+".svg")).read_text(encoding="utf-8") if row["available"] else None
                    if label=="A":scale=row["normalization_scale"]
                else:
                    cov=[]; diag={}; svg=None
                    try:
                        p=copy.deepcopy(original) if group=="A" else oracle_prediction(original,record,heads,policy,options)[0]
                        if group!="A":_,cov=oracle_prediction(original,record,heads,policy,options)
                        observer=SolverObservation()
                        positions,diag=observer.solve(n.top_cell,p,options)
                        devices=placed(n.top_cell,positions)
                        if group=="A":
                            scale=statistics.median(d.box[3]-d.box[1] for d in devices if d.box[3]>d.box[1])
                            # Direct original baseline verifies observational instrumentation.
                            repeat,report=solver.solve(n.top_cell,copy.deepcopy(original),options)
                            diag["uninstrumented_repeat_positions_equal"]=repeat==positions
                            diag["uninstrumented_repeat_report"]=asdict(report)
                            if repeat!=positions:raise ValueError("observed/unobserved baseline differs")
                        before=placement_metrics(n.top_cell,Drawing(cellname,devices=devices),scale)
                        s=schematic_from_devices(n,rid,devices,router_options)
                        values=evaluate(s,reference,n,record,scale,p)
                        assert {k:v for k,v in before.items() if k not in ("detour_ratio","physical_two_pin_paths","per_net")} == {k:values[k] for k in before if k not in ("detour_ratio","physical_two_pin_paths","per_net")}
                        values["pre_route"]=before
                        values["positions"]={str(k):v for k,v in positions.items()}
                        diag["gate_side_changes_count"]=len(diag["gate_side_changes"])
                        row=dict(circuit=rid,group=label,available=True,**values)
                        save_schematic(s,args.out/"schematics"/(stem+".json"))
                        svg=render_schematic(s,RenderOptions())
                        (args.out/"comparisons"/(stem+".svg")).write_text(svg,encoding="utf-8")
                        if group=="A":
                            repeat_s=schematic_from_devices(n,rid,placed(n.top_cell,repeat),router_options)
                            repeated=evaluate(repeat_s,reference,n,record,scale,original)
                            diag["repeat_measured_metrics_equal"]=all(repeated[k]==values[k] for k in repeated)
                            assert diag["repeat_measured_metrics_equal"]
                    except Exception as exc:
                        row=dict(circuit=rid,group=label,available=False,error=f"{type(exc).__name__}: {exc}")
                        import traceback
                        diag["exception_traceback"]=traceback.format_exc()
                        if group=="A":
                            # Scale remains geometric; failed baseline never silently supplies zero.
                            _,symbols=solver._symbols(n.top_cell,original)
                            scale=statistics.median(d.box[3]-d.box[1] for d in symbols)
                    dump(detail_path,dict(row=row,coverage=cov,diagnostics=diag))
                rows.append(row); coverage.extend(dict(circuit=rid,group=label,**c) for c in cov)
                diagnostics[rid+"/"+label]=diag; panels.append((label,svg))
                print(f"{rid} {label}: "+("valid="+str(row['valid'])+" bends="+str(row['bends']) if row["available"] else row["error"]),flush=True)
                write_csv(args.out/"results_per_circuit.csv",[{k:v for k,v in r.items() if k not in ("per_net","pre_route","positions")} for r in rows])
                dump(args.out/"constraint_diagnostics.json",diagnostics)
                write_csv(args.out/"oracle_coverage.csv",coverage)
            # F: exact reference origins/pin geometry, current symbol body boxes.
            for label in ("F","G"):
                stem=rid.replace(":","_")+"_"+label
                diag={};svg=None
                try:
                    if label=="F":
                        positions,diag=reference_placement(n.top_cell,ref,options.grid)
                        if positions is None:raise ValueError("; ".join(diag["reasons"]))
                        devices=placed(n.top_cell,positions)
                        diag["body_overlaps_before_routing"]=sum(boxes_overlap(a.box,b.box) for i,a in enumerate(devices) for b in devices[:i])
                        s=schematic_from_devices(n,rid,devices,router_options)
                    else:s=reference
                    row=dict(circuit=rid,group=label,available=True,**evaluate(s,reference,n,record,scale,original))
                    save_schematic(s,args.out/"schematics"/(stem+".json"))
                    svg=render_schematic(s,RenderOptions())
                    (args.out/"comparisons"/(stem+".svg")).write_text(svg,encoding="utf-8")
                except Exception as exc:
                    row=dict(circuit=rid,group=label,available=False,error=f"{type(exc).__name__}: {exc}")
                rows.append(row); diagnostics[rid+"/"+label]=diag;panels.append((label,svg))
                dump(args.out/"details"/(stem+".json"),dict(row=row,diagnostics=diag))
                print(f"{rid} {label}: "+("valid="+str(row['valid']) if row["available"] else row["error"]),flush=True)
            assert hashlib.sha256(json.dumps(original,sort_keys=True).encode()).hexdigest()==original_digest
            comparison_svg(args.out/"comparisons"/(rid.replace(":","_")+"_all.svg"),rid,panels)
    base={r["circuit"]:r for r in rows if r["group"]=="A" and r["available"]}
    for row in rows:
        if row["available"] and row["circuit"] in base:
            for key in PRIMARY_METRICS:
                a,b=row.get(key),base[row["circuit"]].get(key)
                row["delta_"+key]=a-b if a is not None and b is not None else None
    write_csv(args.out/"results_per_circuit.csv",[{k:v for k,v in r.items() if k not in ("per_net","pre_route","positions")} for r in rows])
    write_csv(args.out/"oracle_coverage.csv",coverage)
    dump(args.out/"constraint_diagnostics.json",diagnostics)
    aggregate=summary_rows(rows)
    dump(args.out/"summary.json",aggregate)
    manifest["completed_rows"]=len(rows);manifest["wall_finished"]=time.time()
    manifest["unchanged_fingerprints_verified"]=all(sha(ROOT/p if not Path(p).is_absolute() else p)==value for p,value in fingerprint.items())
    manifest["cohort_block_devices"]=sum(r.get("block_devices",0) for r in rows if r["group"]=="A")
    manifest["opamp_geometry_verified"]=symbol("block",["1","2","3"],model="opamp")[0]=={"1":(20,0),"2":(-20,-10),"3":(-20,10)}
    dump(args.out/"manifest.json",manifest)
    write_report(args.out,rows,aggregate,coverage,diagnostics,manifest)
    print("DONE "+str(args.out),flush=True)


def write_report(out,rows,aggregate,coverage,diagnostics,manifest):
    lines=["# GNN–Solver–Grid Router bottleneck diagnosis", "", "Exploratory development study: ten fixed graph families; no audit/Core40 evaluation. Oracle groups are diagnostic interventions, not deployable improvements.","", "## Aggregate results", "", "Means; symmetry excludes circuits without known pairs. Length/area normalization uses fixed baseline H, not device count.", "", "| Group | Available | Valid | S_rel | S_orient | Symmetry ↓ | Bends | Crossings | Labels | Pin alignment | Length/H |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    def fmt(v):return "N/A" if v is None else f"{v:.4f}"
    for group,summary in aggregate.items():
        m=summary["metrics"]
        lines.append("| "+" | ".join([group,str(summary["available"])]+[fmt(m[k]["mean"]) for k in ("valid","s_rel","s_orient","symmetry_offset","bends","crossings","labels","pin_alignment","wirelength_norm")])+" |")
    lines += ["", "## Paired results", "", "Full per-circuit deltas, mean/median deltas and win/tie/loss counts are in results_per_circuit.csv and summary.json; null means unavailable. Both successful and unsuccessful circuits are retained.","", "## Controls and interpretation limits", "", "Primary one-hot oracles alter confidence and can promote soft constraints to hard. Confidence controls permute each vector; they preserve maxima/multisets but symmetry uses P(yes), not max(P), so correcting binary classes can change constraint activation. Conditional consistency demotions and feasibility removals can also change even when initial h3/v3 confidence thresholds do not.","", "rel is enabled: "+str(manifest["solver_options"]["use_rel"])+". E replaces enabled heads only; unknown labels remain cached GNN probabilities. Current label generation was checked for exact equality with every selected cached record.", "", "F requires exact original origins and all pin positions, including hidden pins. Frames are recovered by enumerating current symbols; no snap/scale/translation occurs. Current symbol body boxes replace converted reference boxes, which limits F/G overlap, spacing and area comparisons. G uses original converted symbols and label conventions. No claim of reference optimality is made.", "", "The solver observer records actual closure identities, consistency returns, every model/attempt, solution provenance and gate-side changes. It never parses rounded descriptions to recover identity. Each A is also solved/routed without tracing to test that instrumentation leaves results unchanged.", "", "Pin nets: exactly two original electrical terminals, both visible, different devices, non-supply/ground. Alignment distinguishes horizontal/vertical/facing-clear. Detours use physical wire paths only and exclude disconnected or coincident endpoints. Eligibility is fixed by topology but visibility can differ in G; per-net records and denominator counts are retained. Labels are not physical path edges. Text overlaps are not measured by existing symbol-overlap metrics.", "", "Prediction schema lacks explicit distance/group outputs; that is a representation fact, not proof of the dominant failure cause. All-head oracle gaps may still reflect objectives, conflicts, finite budgets, symbol boxes or post-solve gates. No spacing or routing parameter was tuned.", "", "## Availability and failures", ""]
    for r in rows:
        if not r["available"]:lines.append(f"- {r['circuit']} {r['group']}: {r['error']}")
        elif not r["valid"]:lines.append(f"- {r['circuit']} {r['group']}: invalid: {r['problems']}")
    lines += ["", "## Block-role coverage", "", f"Selected cohort contains {manifest['cohort_block_devices']} block/subckt devices. The verified opamp symbol geometry check is {manifest['opamp_geometry_verified']}. GNN graph construction still uses numbered block roles and omits master identity; no block-specific efficacy can be measured in this primitive-only cohort.", "", "## Reproduction", "", "```powershell", "python -B scripts/diagnose_layout_bottlenecks.py --deps data/review_gnn_20261120/deps", "```", "", "Existing output is never overwritten by default. --resume verifies input/source fingerprints before reusing completed groups. See manifest.json for revision, immutable inputs, declared checkpoint provenance, options and split. Checkpoint-to-cache association is historical provenance, not independently reverified inference.", "", "## Findings and decisions", "", "Detailed evidence-based interpretation is added after inspecting the completed experiment and SVGs. No production optimization is implemented by this diagnostic."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
