"""T6 placement solver: from the probabilities of a prediction file to exact device positions.

It replaces `simple_layout.place_from_predictions` (a Borda count on a grid of pitch 100) with a
CP-SAT model (OR-Tools) that reads every probability as a constraint with a confidence
(docs/TASKS.md section 1, docs/SOLVER.md).

Model, in grid units (one unit = `grid`, 10 by default):

- Orientation first: the `orient` head (argmax) fixes the rotation and mirror of each symbol, so
  every box and pin offset is known before placement.
- Hard: no two device boxes overlap, each enlarged by `margin` on every side (NoOverlap2D).
- Column and row order (`h3`, `v3`): the most likely class of a pair with p >= hard_p is hard;
  with soft_p <= p < hard_p it is a Boolean that pays round(weight_scale * log(p / (1 - p))) when
  broken. "left" means x_j + pitch_x <= x_i (box centres), "same" means x_j = x_i.
- Relation (`rel`, optional with use_rel): the rule that S_rel scores (the larger centre offset
  decides) as soft constraints, so the objective rewards the quantity that is measured.
- Mirrored pairs (`sym`, same three-pin kind): y_i = y_j and x_i + x_j = s_k, where s_k is twice
  the axis of pair k. Hard from sym_hard_p, soft from sym_soft_p. Each pair has its own axis: a
  device mirrored with two partners (a row A-B-C) cannot share one. A soft term
  lambda_axis * |s_k - S| pulls every axis to one axis S of the circuit, as the symmetry metric
  measures all pairs against one axis.
- Objective: soft penalties + lambda_wl * half-perimeter wirelength of the signal nets
  + lambda_area * (width + height) + lambda_rail * (supply devices low y, ground devices high y).
- Infeasible hard constraints: dropped in increasing order of confidence until a solution exists;
  the report lists what was dropped.
- After placement, each predicted mirrored pair in one row gets opposite gate sides
  (`gate_side`: "rule" = inwards for a shared control net, outwards otherwise; "wire" = the choice
  with the shorter control wires; "none" = keep the predicted sides). The two devices keep one
  rotation and differ in mirror, which is what the mirrored-pairs metric counts.

All settings come from one shared file, configs/layout.json (SolverOptions.from_config).
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field, fields
from pathlib import Path

from ortools.sat.python import cp_model

from schemgen.agreement import orientation_class
from schemgen.circuit import Cell, Netlist
from schemgen.config import default_layout_config
from schemgen.gnn_data import is_ground, is_supply
from schemgen.schematic import ROTATIONS, Drawing, PlacedDevice, Port, Schematic
from schemgen.simple_layout import place_symbol, realize, route

SOURCE = "t6-solver"
DEFAULT_CONFIG = default_layout_config()
CONTROL_PIN = {"nmos": "G", "pmos": "G", "npn": "B", "pnp": "B"}


@dataclass
class SolverOptions:
    grid: int = 10
    margin: int = 20  # each box is enlarged by this on every side before the no-overlap test
    pitch_x: int = 80  # least centre distance of a "left" or "right" column relation
    pitch_y: int = 80  # least centre distance of an "above" or "below" row relation
    hard_p: float = 0.9
    soft_p: float = 0.5
    sym_hard_p: float = 0.9
    sym_soft_p: float = 0.5
    weight_scale: float = 10.0
    use_rel: bool = False
    rel_weight: float = 1.0
    lambda_wl: float = 1.0
    lambda_area: float = 0.5
    lambda_axis: float = 2.0
    lambda_rail: float = 0.0
    gate_side: str = "rule"  # "rule", "wire" or "none"
    time_limit: float = 10.0  # seconds per circuit
    workers: int = 8
    seed: int = 0

    @classmethod
    def from_config(cls, path: str | Path | None = None, **overrides) -> "SolverOptions":
        """The "solver" section of the shared config file, then the overrides."""
        data = json.loads(Path(path or DEFAULT_CONFIG).read_text(encoding="utf-8")).get("solver", {})
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown solver settings in the config: {sorted(unknown)}")
        data.update(overrides)
        return cls(**data)


@dataclass
class SolveReport:
    status: str = ""
    hard: int = 0
    soft: int = 0
    dropped: list[str] = field(default_factory=list)
    objective: float | None = None
    seconds: float = 0.0
    gate_side_trace: dict | None = None  # optional JSON provenance; never used for decisions


def _weight(p: float, scale: float) -> int:
    p = min(max(p, 1e-6), 0.999)
    return max(0, round(scale * math.log(p / (1 - p))))


def _argmax(values: list[float]) -> int:
    return max(range(len(values)), key=values.__getitem__)


def _consistent(hard: list, n: int) -> tuple[list, list]:
    """Split hard constraints into those kept and those that contradict more confident ones.

    Each constraint carries difference constraints (axis, u, v, w): centre_v >= centre_u + w.
    They are added from the most confident down; per axis, D[a, b] is the longest forced
    distance from a to b (-inf: none). Adding u -> v with w contradicts the kept ones exactly
    when D[v, u] + w > 0 (a positive cycle). A pair forced onto one point on both axes would
    overlap, so that is refused as well. What this cannot see (no-overlap of a whole group,
    shared axes) is left to the CP-SAT fallback.
    """
    import numpy as np

    D = {axis: np.full((n, n), -np.inf) for axis in ("x", "y")}
    for matrix in D.values():
        np.fill_diagonal(matrix, 0.0)
    kept, demoted = [], []
    for item in sorted(hard, key=lambda item: -item[0]):
        trial = {axis: matrix.copy() for axis, matrix in D.items()}
        ok = True
        for axis, u, v, w in item[3]:
            M = trial[axis]
            if M[v, u] + w > 0:
                ok = False
                break
            np.maximum(M, M[:, u : u + 1] + w + M[v : v + 1, :], out=M)
        if ok:
            # refuse it when any two devices would now be forced onto one point (also through a
            # third device: A same column as B, B same row as C, C same row as A)
            Mx, My = trial["x"], trial["y"]
            stacked = (Mx >= 0) & (Mx.T >= 0) & (My >= 0) & (My.T >= 0)
            np.fill_diagonal(stacked, False)
            ok = not stacked.any()
        if ok:
            D = trial
            kept.append(item)
        else:
            demoted.append(item)
    return kept, demoted


def _symbols(cell: Cell, prediction: dict) -> tuple[list[str], list[PlacedDevice]]:
    """The orientation class of each device (orient argmax) and its symbol placed at the origin."""
    classes = prediction["classes"]["orient"]
    names, symbols = [], []
    for device, probs in zip(cell.devices, prediction["probs"]["orient"]):
        name = classes[_argmax(probs)]
        rotation, mirror = realize(device.name, device.kind, device.pins, name, model=device.model)
        names.append(name)
        symbols.append(place_symbol(device.name, device.kind, device.pins, (0, 0), rotation, mirror, model=device.model))
    return names, symbols


def solve(cell: Cell, prediction: dict, options: SolverOptions | None = None, *, trace_gate_side: bool = False) -> tuple[dict[int, tuple[int, int, int, bool]], SolveReport]:
    """Device index -> (x, y, rotation, mirror), x and y multiples of the grid; and a report."""
    options = options or SolverOptions()
    start = time.monotonic()
    devices = cell.devices
    if prediction["devices"] != [d.name for d in devices]:
        raise ValueError(f"{prediction.get('id')}: the prediction lists other devices than the cell")
    n = len(devices)
    g = options.grid
    classes, symbols = _symbols(cell, prediction)
    boxes = [tuple(v // g for v in s.box) for s in symbols]  # symbol boxes are multiples of 10
    centre = [((b[0] + b[2]) // 2, (b[1] + b[3]) // 2) for b in boxes]
    m, px, py = options.margin // g, options.pitch_x // g, options.pitch_y // g
    span = max(max(b[2] - b[0], b[3] - b[1]) for b in boxes) if boxes else 4
    bound = n * (span + 2 * m + max(px, py)) + 10

    probs, pairs = prediction["probs"], [tuple(p) for p in prediction["pairs"]]
    hard: list[tuple[float, str, object]] = []  # (confidence, description, builder)
    soft: list[tuple[int, object]] = []  # (weight, builder)

    def pitch(kind: str, i: int, j: int) -> int:
        """Least centre distance of an order relation: the pitch, or more for boxes that need it."""
        k = 0 if kind == "x" else 1
        half = lambda b: (b[2 + k] - b[k]) / 2  # noqa: E731
        return max(px if kind == "x" else py, math.ceil(half(boxes[i]) + half(boxes[j])) + 2 * m)

    def order(kind: str, i: int, j: int, cls: str):
        """A builder for "j is <cls> of i" on axis kind ("x" or "y")."""

        def build(model, X, Y, lit=None):
            P = pitch(kind, i, j)
            A = X if kind == "x" else Y
            k = 0 if kind == "x" else 1
            a = A[i] + centre[i][k]
            b = A[j] + centre[j][k]
            if cls in ("left", "above"):
                c = model.Add(b + P <= a)
            elif cls in ("right", "below"):
                c = model.Add(b >= a + P)
            else:
                c = model.Add(b == a)
            if lit is not None:
                c.OnlyEnforceIf(lit)

        return build

    def edges(kind: str, i: int, j: int, cls: str) -> list[tuple[str, int, int, int]]:
        """The same relation as difference constraints (axis, u, v, w): centre_v >= centre_u + w."""
        P = pitch(kind, i, j)
        if cls in ("left", "above"):
            return [(kind, j, i, P)]
        if cls in ("right", "below"):
            return [(kind, i, j, P)]
        return [(kind, i, j, 0), (kind, j, i, 0)]

    for head, kind in (("h3", "x"), ("v3", "y")):
        names = prediction["classes"][head]
        for (i, j), p in zip(pairs, probs[head]):
            best = _argmax(p)
            if p[best] >= options.hard_p:
                hard.append((p[best], f"{head} {devices[i].name}-{devices[j].name} {names[best]} p={p[best]:.2f}",
                             order(kind, i, j, names[best]), edges(kind, i, j, names[best])))
            elif p[best] >= options.soft_p:
                w = _weight(p[best], options.weight_scale)
                if w:
                    soft.append((w, order(kind, i, j, names[best])))

    if options.use_rel:
        names = prediction["classes"]["rel"]
        for (i, j), p in zip(pairs, probs["rel"]):
            best = _argmax(p)
            w = round(options.rel_weight * _weight(p[best], options.weight_scale))
            if p[best] < options.soft_p or not w:
                continue
            cls = names[best]

            def rel(model, X, Y, lit, i=i, j=j, cls=cls):
                dx = (X[j] + centre[j][0]) - (X[i] + centre[i][0])
                dy = (Y[j] + centre[j][1]) - (Y[i] + centre[i][1])
                if cls == "right":
                    rows = [dx >= 1, dx >= dy, dx >= -dy]
                elif cls == "left":
                    rows = [-dx >= 1, -dx >= dy, -dx >= -dy]
                elif cls == "below":
                    rows = [dy >= dx + 1, dy >= -dx + 1]
                else:
                    rows = [-dy >= dx + 1, -dy >= -dx + 1]
                for row in rows:
                    model.Add(row).OnlyEnforceIf(lit)

            soft.append((w, rel))

    # mirrored pairs, each with its own axis; the objective pulls all axes to one. (Pairs that share
    # a device cannot share an axis: in a row A-B-C with A-B and B-C mirrored, one axis would put A on C.)
    sym_pairs = []
    for (i, j), p in zip(pairs, probs["sym"]):
        a, b = devices[i], devices[j]
        if a.kind == b.kind and a.kind in CONTROL_PIN and p[1] >= options.sym_soft_p:
            sym_pairs.append((i, j, p[1]))
    groups = [(i, j) for i, j, _p in sym_pairs]

    def mirror(i: int, j: int):
        def build(model, X, Y, lit=None, S=None):
            rows = [model.Add(Y[i] + centre[i][1] == Y[j] + centre[j][1]),
                    model.Add(X[i] + centre[i][0] + X[j] + centre[j][0] == S[(i, j)])]
            if lit is not None:
                for row in rows:
                    row.OnlyEnforceIf(lit)

        return build

    for i, j, p in sym_pairs:
        if p >= options.sym_hard_p:
            hard.append((p, f"sym {devices[i].name}-{devices[j].name} p={p:.2f}", ("sym", mirror(i, j)),
                         [("y", i, j, 0), ("y", j, i, 0)]))
        else:
            w = _weight(p, options.weight_scale)
            if w:
                soft.append((w, ("sym", mirror(i, j))))

    signal_nets = []
    for net, members in cell.nets().items():
        if is_supply(net) or is_ground(net):
            continue
        index = {d.name: k for k, d in enumerate(devices)}
        points = []
        for device_name, pin_name in members:
            k = index[device_name]
            pin = next(p for p in symbols[k].pins if p.name == pin_name)
            if pin.position is not None:
                points.append((k, pin.position[0] // g, pin.position[1] // g))
        if len({k for k, _x, _y in points}) >= 2:
            signal_nets.append(points)
    on_supply = [any(is_supply(net) for net in d.pins.values()) for d in devices]
    on_ground = [any(is_ground(net) for net in d.pins.values()) for d in devices]

    report = SolveReport(hard=len(hard), soft=len(soft))
    hard, demoted = _consistent(hard, n)
    for confidence, text, builder, _edges in demoted:  # a contradicted hard constraint stays as a soft one
        report.dropped.append(text)
        w = _weight(confidence, options.weight_scale)
        if w:
            soft.append((w, builder))
    hard = [(c, t, b) for c, t, b, _e in hard]
    hard.sort(key=lambda item: item[0])  # least confident first: the first to drop

    def build(dropped: int, objective: bool):
        model = cp_model.CpModel()
        X = [model.NewIntVar(0, bound, f"x{k}") for k in range(n)]
        Y = [model.NewIntVar(0, bound, f"y{k}") for k in range(n)]
        W = model.NewIntVar(0, bound + span + 2 * m, "W")
        H = model.NewIntVar(0, bound + span + 2 * m, "H")
        xs, ys = [], []
        for k, (x0, y0, x1, y1) in enumerate(boxes):
            model.Add(X[k] + x0 - m >= 0)
            model.Add(Y[k] + y0 - m >= 0)
            model.Add(W >= X[k] + x1 + m)
            model.Add(H >= Y[k] + y1 + m)
            xs.append(model.NewFixedSizeIntervalVar(X[k] + x0 - m, x1 - x0 + 2 * m, f"ix{k}"))
            ys.append(model.NewFixedSizeIntervalVar(Y[k] + y0 - m, y1 - y0 + 2 * m, f"iy{k}"))
        model.AddNoOverlap2D(xs, ys)
        S = {group: model.NewIntVar(0, 2 * bound + 4 * span, f"s{group[0]}_{group[1]}") for group in groups}

        def apply(builder, lit=None):
            if isinstance(builder, tuple):  # a mirrored pair needs the axis variables
                builder[1](model, X, Y, lit, S)
            else:
                builder(model, X, Y, lit)

        for _confidence, _text, builder in hard[dropped:]:
            apply(builder)
        terms = []
        if objective:
            F = 10  # objective scale: weights are integers in tenths
            for w, builder in soft:
                lit = model.NewBoolVar("")
                apply(builder, lit)
                terms.append(F * w * (1 - lit))
            if groups and options.lambda_axis:
                axis = model.NewIntVar(0, 2 * bound + 4 * span, "axis")
                for group in groups:
                    dev = model.NewIntVar(0, 2 * bound + 4 * span, "")
                    model.AddAbsEquality(dev, S[group] - axis)
                    terms.append(round(F * options.lambda_axis) * dev)
            if options.lambda_wl:
                lw = round(F * options.lambda_wl)
                for points in signal_nets:
                    for A, k_off in ((X, 1), (Y, 2)):
                        lo = model.NewIntVar(-span, bound + span, "")
                        hi = model.NewIntVar(-span, bound + span, "")
                        for point in points:
                            model.Add(lo <= A[point[0]] + point[k_off])
                            model.Add(hi >= A[point[0]] + point[k_off])
                        terms.append(lw * (hi - lo))
            if options.lambda_area:
                terms.append(round(F * options.lambda_area) * (W + H))
            if options.lambda_rail:
                lr = round(F * options.lambda_rail)
                for k in range(n):
                    if on_supply[k] and not on_ground[k]:
                        terms.append(lr * Y[k])
                    elif on_ground[k] and not on_supply[k]:
                        terms.append(lr * (H - Y[k]))
            model.Minimize(sum(terms))
        return model, X, Y

    def run(model, seconds):
        solver = cp_model.CpSolver()
        # The budget is CP-SAT's deterministic time (a count of work, about one second each), so a run
        # gives the same placement on any machine and at any load. Wall time only caps a slow machine.
        solver.parameters.max_deterministic_time = seconds
        solver.parameters.max_time_in_seconds = 20 * seconds
        solver.parameters.num_workers = options.workers
        solver.parameters.interleave_search = options.workers > 1  # several workers, still deterministic
        solver.parameters.random_seed = options.seed
        status = solver.Solve(model)
        return solver, status

    # 1. the hard constraints alone: drop the least confident until they are feasible
    dropped = 0
    step = max(1, len(hard) // 50)
    while True:
        model, X, Y = build(dropped, objective=False)
        solver, status = run(model, max(1.0, options.time_limit / 5))
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            hint = [solver.Value(v) for v in X + Y]
            break
        if dropped >= len(hard):
            raise RuntimeError(f"{prediction.get('id')}: no placement even without hard constraints")
        dropped = min(len(hard), dropped + step)
    report.dropped += [text for _c, text, _b in hard[:dropped]]

    # 2. the full model, started from that placement
    model, X, Y = build(dropped, objective=True)
    for v, value in zip(X + Y, hint):
        model.AddHint(v, value)
    solver, status = run(model, options.time_limit)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        values = [solver.Value(v) for v in X + Y]
        report.objective = solver.ObjectiveValue()
    else:
        values = hint
    report.status = solver.StatusName(status)
    xy = {k: (values[k] * g, values[n + k] * g) for k in range(n)}

    if trace_gate_side:
        report.gate_side_trace = {}
        classes = _gate_sides(cell, prediction, xy, classes, options.gate_side, symbols, trace=report.gate_side_trace)
    else:
        classes = _gate_sides(cell, prediction, xy, classes, options.gate_side, symbols)
    result = {}
    for k, device in enumerate(devices):
        rotation, mirror_flag = realize(device.name, device.kind, device.pins, classes[k], model=device.model)
        result[k] = (xy[k][0], xy[k][1], rotation, mirror_flag)
    report.seconds = time.monotonic() - start
    return result, report


def solve_placement(cell: Cell, prediction: dict, options: SolverOptions | None = None) -> dict[int, tuple[int, int, int, bool]]:
    """Device index -> (x, y, rotation, mirror). x and y are multiples of 10."""
    return solve(cell, prediction, options)[0]


# ---------------------------------------------------------------------------
# Gate sides of mirrored pairs
# ---------------------------------------------------------------------------


def _class_with_control(device, direction: str, side: str) -> str | None:
    """The orientation class with this direction whose control pin lies on `side` ("left"/"right")."""
    for rotation in ROTATIONS:
        for mirror in (False, True):
            placed = place_symbol(device.name, device.kind, device.pins, (0, 0), rotation, mirror, model=device.model)
            found = orientation_class(placed)
            pin = next(p for p in placed.pins if p.name == CONTROL_PIN[device.kind])
            middle = (placed.box[0] + placed.box[2]) / 2
            if found is not None and found[0] == direction and pin.position is not None and (pin.position[0] < middle) == (side == "left"):
                return f"{found[0]}|{'x' if found[1] is None else found[1]}"
    return None


def _control_wire(cell: Cell, xy: dict, classes: list[str], nets: set[str]) -> int:
    """Half-perimeter length of the given nets with these orientations."""
    points: dict[str, list[tuple[int, int]]] = {}
    for k, device in enumerate(cell.devices):
        rotation, mirror = realize(device.name, device.kind, device.pins, classes[k], model=device.model)
        placed = place_symbol(device.name, device.kind, device.pins, xy[k], rotation, mirror, model=device.model)
        for pin in placed.pins:
            if pin.net in nets and pin.position is not None:
                points.setdefault(pin.net, []).append(pin.position)
    total = 0
    for pts in points.values():
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        total += (max(xs) - min(xs)) + (max(ys) - min(ys))
    return total


def _gate_side_check(event, name: str, value: bool, rejection: str) -> bool:
    """Record an already evaluated short-circuit predicate; do not evaluate another."""
    if event is not None:
        event["checks"][name] = value
        if not value:
            event["skip_reason"] = rejection
    return value


def _gate_sides(cell: Cell, prediction: dict, xy: dict, classes: list[str], mode: str, symbols, *, trace: dict | None = None) -> list[str]:
    """Keep the existing policy; optionally observe its actually evaluated decisions.

    Unevaluated checks/costs are null. The boundary candidate causing the probability
    break is recorded, but the unvisited tail is not evaluated. No reference labels
    or additional trial/cost evaluations are used by tracing.
    """
    done_order = [] if trace is not None else None  # chronological snapshot only, not policy state
    if trace is not None:
        trace.clear()
        trace.update(schema_version=1, mode=mode, case_id=prediction.get("id"), status="in_progress",
                     device_order=[d.name for d in cell.devices], before_classes=list(classes),
                     after_classes=None, events=[], sorting_performed=False,
                     input_pair_count=len(prediction.get("pairs", [])),
                     stop_reason=None, unvisited_candidates=None,
                     hpwl_units="input coordinate units; visible-pin control-net HPWL, not routed length")
    if mode == "none":
        if trace is not None:
            trace.update(status="complete", after_classes=list(classes), stop_reason="policy_none",
                         unvisited_candidates=trace["input_pair_count"])
        return classes
    devices = cell.devices
    result = list(classes)
    done = set()
    scored = sorted(zip(prediction["probs"]["sym"], prediction["pairs"]), key=lambda item: -item[0][1])
    if trace is not None:
        trace["sorting_performed"] = True
    for processing_order, (probabilities, (i, j)) in enumerate(scored):
        event = None
        if trace is not None:
            pair_devices = [devices[k] for k in (i, j)]
            event = dict(processing_order=processing_order, pair_indices=[i, j],
                         pair_devices=[d.name for d in pair_devices], device_kinds=[d.kind for d in pair_devices],
                         symmetry_probability=probabilities[1],
                         control_terminals=[dict(device=d.name, pin=CONTROL_PIN.get(d.kind),
                                                 net=d.pins.get(CONTROL_PIN.get(d.kind))) for d in pair_devices],
                         checks=dict(probability_above_half=None, supported_control_kind=None,
                                     same_device_kind=None, device_i_unused=None, device_j_unused=None,
                                     same_origin_row=None, different_origin_column=None),
                         shared_control_net=None, origins=None, left_index=None, right_index=None,
                         done_before=list(done_order), done_after=list(done_order),
                         classes_before=list(result), classes_after=list(result),
                         trials=[], selected=False, selected_but_unchanged=False, chosen_trial=None,
                         tie_breaking_reason=None, skip_reason=None, changes=[])
            trace["events"].append(event)
        if probabilities[1] <= 0.5:
            if event is not None:
                event["checks"]["probability_above_half"] = False
                event["skip_reason"] = "symmetry_probability_not_above_half"
                trace["stop_reason"] = "probability_boundary"
            break
        if event is not None:
            event["checks"]["probability_above_half"] = True
        a, b = devices[i], devices[j]
        control = CONTROL_PIN.get(a.kind)
        if (not _gate_side_check(event, "supported_control_kind", control is not None, "unsupported_control_kind")
                or not _gate_side_check(event, "same_device_kind", a.kind == b.kind, "different_device_kinds")
                or not _gate_side_check(event, "device_i_unused", i not in done, "device_i_already_done")
                or not _gate_side_check(event, "device_j_unused", j not in done, "device_j_already_done")
                or not _gate_side_check(event, "same_origin_row", xy[i][1] == xy[j][1], "different_origin_rows")
                or not _gate_side_check(event, "different_origin_column", xy[i][0] != xy[j][0], "same_origin_column")):
            continue
        left, right = (i, j) if xy[i][0] < xy[j][0] else (j, i)
        shared = a.pins.get(control) == b.pins.get(control)
        if event is not None:
            event.update(origins=[list(xy[i]), list(xy[j])], left_index=left, right_index=right,
                         shared_control_net=shared)
        choices = []
        trial_records = {} if event is not None else None
        for inwards in ((shared,) if mode == "rule" else (shared, not shared)):
            trial = list(result)
            ok = True
            trial_record = None
            if event is not None:
                trial_record = dict(trial_index=len(event["trials"]), inwards=inwards,
                                    rule_preferred=inwards == shared, device_attempts=[],
                                    feasible=None, rejection_reason=None, classes_after_attempts=None,
                                    control_nets=None, hpwl_evaluated=False, control_wire_hpwl=None,
                                    cost_unavailable_reason="trial_not_feasible")
                event["trials"].append(trial_record)
            for k, side in ((left, "right" if inwards else "left"), (right, "left" if inwards else "right")):
                found = _class_with_control(devices[k], trial[k].split("|")[0], side)
                if trial_record is not None:
                    trial_record["device_attempts"].append(dict(device_index=k, device=devices[k].name,
                        direction=trial[k].split("|")[0], requested_control_side=side,
                        found_class=found, feasible=found is not None,
                        rejection_reason="no_class_for_requested_direction_and_side" if found is None else None))
                if found is None:
                    ok = False
                    if trial_record is not None:
                        trial_record["rejection_reason"] = "no_class_for_requested_direction_and_side"
                    break
                trial[k] = found
            if trial_record is not None:
                trial_record.update(feasible=ok, classes_after_attempts=list(trial))
            if ok:
                choices.append(trial)
                if trial_record is not None:
                    trial_records[id(trial)] = trial_record
                    trial_record["cost_unavailable_reason"] = "policy_does_not_compare_single_feasible_trial"
        if not choices:
            if event is not None:
                event["skip_reason"] = "no_feasible_trial"
            continue
        if len(choices) > 1:
            nets = {a.pins[control], b.pins[control]}
            if event is None:
                choices.sort(key=lambda trial: _control_wire(cell, xy, trial, nets))  # stable: the rule wins ties
            else:
                def observed_cost(trial):
                    cost = _control_wire(cell, xy, trial, nets)
                    trial_records[id(trial)].update(hpwl_evaluated=True, control_wire_hpwl=cost,
                        control_nets=list(dict.fromkeys((a.pins[control], b.pins[control]))), cost_unavailable_reason=None)
                    return cost

                choices.sort(key=observed_cost)  # the same key calls, input order and stable tie-breaking
        result = choices[0]
        done.update((i, j))
        if event is not None:
            chosen = trial_records[id(result)]
            if len(choices) == 1:
                reason = "rule_only_feasible_trial" if mode == "rule" else "single_feasible_trial_no_cost_comparison"
            else:
                tied = trial_records[id(choices[1])]["control_wire_hpwl"] == chosen["control_wire_hpwl"]
                reason = "equal_hpwl_stable_rule_preference" if tied else "minimum_control_wire_hpwl"
            done_order.extend((i, j))
            changes = [dict(device_index=k, device=devices[k].name,
                            before=event["classes_before"][k], after=result[k])
                       for k in (i, j) if event["classes_before"][k] != result[k]]
            event.update(selected=True, selected_but_unchanged=not changes,
                         chosen_trial=chosen["trial_index"], tie_breaking_reason=reason,
                         done_after=list(done_order), classes_after=list(result), changes=changes)
    if trace is not None:
        trace.update(status="complete", after_classes=list(result),
                     stop_reason=trace["stop_reason"] or "candidate_list_exhausted",
                     unvisited_candidates=len(scored) - len(trace["events"]))
    return result


# ---------------------------------------------------------------------------
# Whole schematic
# ---------------------------------------------------------------------------


def generate_from_positions(netlist: Netlist, name: str, positions: dict[int, tuple[int, int, int, bool]], source: str = SOURCE) -> Schematic:
    """The schematic of the top cell from solved positions, routed by the simple router (until T4)."""
    cell = netlist.top_cell
    devices = []
    for index, device in enumerate(cell.devices):
        x, y, rotation, mirror = positions[index]
        devices.append(place_symbol(device.name, device.kind, device.pins, (x, y), rotation, mirror, model=device.model))
    markers, wires, labels = route(cell, devices)
    drawing = Drawing(cell.name, [Port(port, None) for port in cell.ports], devices, markers, wires, labels)
    return Schematic(name, source, netlist.top, {cell.name: drawing})
