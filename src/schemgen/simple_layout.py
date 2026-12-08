"""The simplest placer and router: from GNN predictions to a schematic (docs/GNN.md 7).

It was the first placer and router of the project. The pipeline places with schemgen.solver and
routes with schemgen.router, but it still uses the symbols of this module (place_symbol).

Placer
    Columns come from the horizontal head and rows from the vertical head. Each device gets
    a score: the sum over the other devices of P(it lies right of them) - P(left), and the
    devices are sorted by it. Neighbours in that order share a column while their mean
    P(same column) is above one half. Rows work the same way. Two devices in one cell move
    the later one to the next free column. Grid pitch: PITCH in both directions.
    The orientation head picks the rotation and mirror of each symbol.
Router
    Supply and ground nets get a marker at every drawn pin and no wire.
    Every other net is a spanning tree of its pins (Manhattan distance). Each edge becomes a
    straight or L-shaped wire. A wire that would break a rule of FORMAT 2.4 or of the AMSchem
    validity (touch another net, pass through a pin, enter a device with no pin on its net)
    is not drawn. The pieces of a net that stay apart, and every port net, get a label on each piece.
    So every output is consistent: what is not wired is joined by name.
"""

from __future__ import annotations

import math

from schemgen.agreement import orientation_class
from schemgen.circuit import Cell, Netlist
from schemgen.gnn.vocab import ORIENTATIONS
from schemgen.gnn_data import is_ground, is_supply
from schemgen.metrics import segment_enters_box
from schemgen.schematic import (
    ROTATIONS,
    Drawing,
    Label,
    Marker,
    Pin,
    PlacedDevice,
    Port,
    Schematic,
    Wire,
    transform_point,
)

PITCH = 100
SOURCE = "gnn-simple-layout"

TWO_PIN_KINDS = ("resistor", "capacitor", "inductor", "diode", "vsource", "isource", "bsource")


# ---------------------------------------------------------------------------
# Symbols: pin points and box around the origin, before rotation and mirror
# ---------------------------------------------------------------------------


def symbol(kind: str, pin_names: list[str], *, model: str | None = None) -> tuple[dict[str, tuple[int, int] | None], tuple[int, int, int, int]]:
    """Local pin points and box; master identity is needed for semantic blocks.

    The supported Spectre ``opamp`` signature is (output, input, input).
    It is a black-box master, not a universal convention for numbered terminals.
    Only the verified three-terminal signature is specialized. Input polarity is
    deliberately unspecified; other masters/arities retain the generic geometry.
    """
    if kind == "block" and model == "opamp" and pin_names == ["1", "2", "3"]:
        return {"1": (20, 0), "2": (-20, -10), "3": (-20, 10)}, (-20, -20, 20, 20)
    if kind in ("nmos", "pmos"):
        top, bottom = ("D", "S") if kind == "nmos" else ("S", "D")
        points = {top: (10, -20), "G": (-20, 0), bottom: (10, 20), "B": None}
        return {name: points[name] for name in pin_names}, (-20, -20, 20, 20)
    if kind in ("npn", "pnp"):
        top, bottom = ("C", "E") if kind == "npn" else ("E", "C")
        points = {top: (10, -20), "B": (-20, 0), bottom: (10, 20), "S": None}
        return {name: points[name] for name in pin_names}, (-20, -20, 20, 20)
    if kind in TWO_PIN_KINDS:
        return {pin_names[0]: (0, -20), pin_names[1]: (0, 20)}, (-10, -20, 10, 20)
    if kind in ("vcvs", "vccs", "switch"):
        local = [(0, -20), (0, 20), (-20, -10), (-20, 10)]
        return dict(zip(pin_names, local)), (-20, -20, 10, 20)
    # block or subckt: pins down the left side, then down the right side
    left = math.ceil(len(pin_names) / 2)
    half = 10 * max(left, len(pin_names) - left, 1)
    points = {}
    for index, name in enumerate(pin_names):
        side, row = (-20, index) if index < left else (20, index - left)
        points[name] = (side, -half + 10 + 20 * row)
    return points, (-20, -half, 20, half)


def place_symbol(name: str, kind: str, pins: dict[str, str], origin: tuple[int, int], rotation: int, mirror: bool, *, model: str | None = None) -> PlacedDevice:
    local, box = symbol(kind, list(pins), model=model)
    placed = []
    for pin, net in pins.items():
        point = local[pin]
        position = None if point is None else tuple(int(v) for v in transform_point(point, origin, rotation, mirror))
        placed.append(Pin(pin, net, position))
    corners = [transform_point(corner, origin, rotation, mirror) for corner in ((box[0], box[1]), (box[2], box[3]))]
    xs, ys = sorted(int(c[0]) for c in corners), sorted(int(c[1]) for c in corners)
    return PlacedDevice(name, kind, origin, rotation, mirror, (xs[0], ys[0], xs[1], ys[1]), placed)


def realize(name: str, kind: str, pins: dict[str, str], wanted: str | None, *, model: str | None = None) -> tuple[int, bool]:
    """The rotation and mirror whose orientation class (schemgen.agreement) is `wanted`, e.g. "up|-1"."""
    if wanted is None:
        return 0, False
    for rotation in ROTATIONS:
        for mirror in (False, True):
            found = orientation_class(place_symbol(name, kind, pins, (0, 0), rotation, mirror, model=model))
            if found is not None and f"{found[0]}|{'x' if found[1] is None else found[1]}" == wanted:
                return rotation, mirror
    return 0, False


# ---------------------------------------------------------------------------
# Placer
# ---------------------------------------------------------------------------


def _groups(order: list[int], same: dict[tuple[int, int], float]) -> dict[int, int]:
    """Index of the column (or row) of each device: neighbours in `order` join while P(same) > 0.5."""
    result, group, current = {}, [], -1
    for device in order:
        joined = group and sum(same[tuple(sorted((device, other)))] for other in group) / len(group) > 0.5
        if not joined:
            current += 1
            group = []
        group.append(device)
        result[device] = current
    return result


def place_from_predictions(prediction: dict) -> tuple[dict[int, tuple[int, int]], dict[int, str]]:
    """Grid cell (column, row) and orientation class of each device of one prediction record."""
    count = len(prediction["devices"])
    probs = prediction["probs"]
    x_score, y_score = [0.0] * count, [0.0] * count
    same_x, same_y = {}, {}
    for (i, j), h, v in zip(prediction["pairs"], probs["h3"], probs["v3"]):
        x_score[j] += h[2] - h[0]  # j right of i, minus j left of i
        x_score[i] += h[0] - h[2]
        y_score[j] += v[2] - v[0]  # j below i, minus j above i
        y_score[i] += v[0] - v[2]
        same_x[(i, j)], same_y[(i, j)] = h[1], v[1]
    columns = _groups(sorted(range(count), key=lambda d: (x_score[d], d)), same_x)
    rows = _groups(sorted(range(count), key=lambda d: (y_score[d], d)), same_y)
    cells = _free_cells({d: (columns[d], rows[d]) for d in range(count)})
    classes = prediction["classes"]["orient"]
    orient = {d: classes[max(range(len(p)), key=p.__getitem__)] for d, p in enumerate(probs["orient"])}
    return cells, orient


CONTROL_PIN = {"nmos": "G", "pmos": "G", "npn": "B", "pnp": "B"}


def apply_gate_rule(cell: Cell, prediction: dict, cells: dict[int, tuple[int, int]], orient: dict[int, str]) -> dict[int, str]:
    """Set the gate side of the predicted mirrored pairs (P(sym) > 0.5) that share a row.

    The netlist cannot tell which half of a symmetric pair is drawn on the left, so the
    orientation head cannot learn the side of the gate. This rule decides it from the placement:
    a pair whose control pins share a net (a current mirror) turns the gates inwards, any other
    pair (a differential pair) turns them outwards. The direction of each device stays as predicted.
    """
    devices = cell.devices
    result = dict(orient)
    done = set()
    scored = sorted(zip(prediction["probs"]["sym"], prediction["pairs"]), key=lambda item: -item[0][1])
    for probabilities, (i, j) in scored:
        if probabilities[1] <= 0.5:
            break
        a, b = devices[i], devices[j]
        control = CONTROL_PIN.get(a.kind)
        if control is None or a.kind != b.kind or i in done or j in done or cells[i][1] != cells[j][1]:
            continue
        left, right = (i, j) if cells[i][0] < cells[j][0] else (j, i)
        inwards = a.pins.get(control) == b.pins.get(control)
        for device, side in ((left, "right" if inwards else "left"), (right, "left" if inwards else "right")):
            found = _class_with_control(devices[device], result[device].split("|")[0], side)
            if found is not None:
                result[device] = found
        done.update((i, j))
    return result


def _class_with_control(device, direction: str, side: str) -> str | None:
    """The orientation class with this direction whose control pin lies on `side` of the symbol."""
    for rotation in ROTATIONS:
        for mirror in (False, True):
            placed = place_symbol(device.name, device.kind, device.pins, (0, 0), rotation, mirror, model=device.model)
            found = orientation_class(placed)
            pin = next(p for p in placed.pins if p.name == CONTROL_PIN[device.kind])
            centre = (placed.box[0] + placed.box[2]) / 2
            if found is not None and found[0] == direction and (pin.position[0] < centre) == (side == "left"):
                return f"{found[0]}|{'x' if found[1] is None else found[1]}"
    return None


def place_grid(count: int) -> dict[int, tuple[int, int]]:
    """Baseline without a model: netlist order on a square grid."""
    width = max(1, math.ceil(math.sqrt(count)))
    return {d: (d % width, d // width) for d in range(count)}


def _free_cells(wanted: dict[int, tuple[int, int]]) -> dict[int, tuple[int, int]]:
    taken, result = set(), {}
    for device in sorted(wanted):
        column, row = wanted[device]
        while (column, row) in taken:
            column += 1
        taken.add((column, row))
        result[device] = (column, row)
    return result


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------


class _Router:
    def __init__(self, devices: list[PlacedDevice]):
        self.devices = devices
        self.points = {}  # connection point -> net (pins and markers)
        for device in devices:
            for pin in device.pins:
                if pin.position is not None:
                    self.points[pin.position] = pin.net
        self.segments = []  # (start, end, net)
        self.nets_of = {device.name: {pin.net for pin in device.pins} for device in devices}

    def free(self, path: list[tuple[int, int]], net: str) -> bool:
        ends = {path[0], path[-1]}
        for start, end in zip(path, path[1:]):
            for point, owner in self.points.items():
                if point not in ends and _on_segment(point, start, end):
                    return False  # a connection point on the inside of the wire (FORMAT 2.4 rule 3)
            for device in self.devices:
                if net not in self.nets_of[device.name] and segment_enters_box((start, end), device.box):
                    return False  # through a device that has no pin on this net
            for a, b, owner in self.segments:
                if _share_point(start, end, a, b) and (owner != net or _collinear_overlap(start, end, a, b)):
                    if owner == net or not _proper_cross(start, end, a, b):
                        return False  # touch or overlap
        return True

    def add(self, path: list[tuple[int, int]], net: str) -> None:
        self.segments += [(a, b, net) for a, b in zip(path, path[1:])]


def _on_segment(point, start, end) -> bool:
    (x, y), (x0, y0), (x1, y1) = point, start, end
    if x0 == x1:
        return x == x0 and min(y0, y1) <= y <= max(y0, y1)
    return y == y0 and min(x0, x1) <= x <= max(x0, x1)


def _share_point(a0, a1, b0, b1) -> bool:
    ax0, ax1 = sorted((a0[0], a1[0]))
    ay0, ay1 = sorted((a0[1], a1[1]))
    bx0, bx1 = sorted((b0[0], b1[0]))
    by0, by1 = sorted((b0[1], b1[1]))
    return ax0 <= bx1 and bx0 <= ax1 and ay0 <= by1 and by0 <= ay1


def _collinear_overlap(a0, a1, b0, b1) -> bool:
    if a0[0] == a1[0] == b0[0] == b1[0]:
        return max(min(a0[1], a1[1]), min(b0[1], b1[1])) < min(max(a0[1], a1[1]), max(b0[1], b1[1]))
    if a0[1] == a1[1] == b0[1] == b1[1]:
        return max(min(a0[0], a1[0]), min(b0[0], b1[0])) < min(max(a0[0], a1[0]), max(b0[0], b1[0]))
    return False


def _proper_cross(a0, a1, b0, b1) -> bool:
    """One horizontal and one vertical segment that cross at a point inside both."""
    if a0[1] == a1[1] and b0[0] == b1[0]:
        h, v = (a0, a1), (b0, b1)
    elif a0[0] == a1[0] and b0[1] == b1[1]:
        h, v = (b0, b1), (a0, a1)
    else:
        return False
    x, y = v[0][0], h[0][1]
    return min(h[0][0], h[1][0]) < x < max(h[0][0], h[1][0]) and min(v[0][1], v[1][1]) < y < max(v[0][1], v[1][1])


def _spanning_tree(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Edges (index pairs) of a minimum spanning tree under the Manhattan distance (Prim)."""
    if len(points) < 2:
        return []
    inside, edges = {0}, []
    while len(inside) < len(points):
        best = min(
            ((abs(points[a][0] - points[b][0]) + abs(points[a][1] - points[b][1]), a, b) for a in inside for b in range(len(points)) if b not in inside)
        )
        edges.append((best[1], best[2]))
        inside.add(best[2])
    return edges


def _paths(a: tuple[int, int], b: tuple[int, int]) -> list[list[tuple[int, int]]]:
    if a[0] == b[0] or a[1] == b[1]:
        return [[a, b]]
    return [[a, (b[0], a[1]), b], [a, (a[0], b[1]), b]]


def _marker(kind: str, net: str, point: tuple[int, int], device: PlacedDevice) -> Marker:
    """A ground or supply marker at a pin, drawn on the outer side of the device."""
    cx, cy = (device.box[0] + device.box[2]) / 2, (device.box[1] + device.box[3]) / 2
    x, y = point
    dx, dy = x - cx, y - cy
    if abs(dy) >= abs(dx):
        box = (x - 10, y - 14, x + 10, y) if dy < 0 else (x - 10, y, x + 10, y + 14)
    else:
        box = (x - 14, y - 10, x, y + 10) if dx < 0 else (x, y - 10, x + 14, y + 10)
    return Marker(kind, net, point, 0, False, box)


def route(cell: Cell, devices: list[PlacedDevice]) -> tuple[list[Marker], list[Wire], list[Label]]:
    markers, wires, labels = [], [], []
    router = _Router(devices)
    by_net: dict[str, list[tuple[tuple[int, int], PlacedDevice]]] = {}
    for device in devices:
        for pin in device.pins:
            if pin.position is not None:
                by_net.setdefault(pin.net, []).append((pin.position, device))
    ports = set(cell.ports)
    for net, members in by_net.items():
        if is_supply(net) or is_ground(net):
            kind = "supply" if is_supply(net) else "ground"
            markers += [_marker(kind, net, point, device) for point, device in members]
            continue
        points = sorted({point for point, _device in members})
        parent = list(range(len(points)))

        def find(k):
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k

        for a, b in _spanning_tree(points):
            for path in _paths(points[a], points[b]):
                if router.free(path, net):
                    router.add(path, net)
                    wires.append(Wire(net, [tuple(p) for p in path]))
                    parent[find(a)] = find(b)
                    break
        pieces = {}
        for index, point in enumerate(points):
            pieces.setdefault(find(index), point)
        if len(pieces) > 1 or net in ports:
            labels += [Label(net, point, (point[0] + 6, point[1] - 6)) for point in pieces.values()]
    return markers, wires, labels


# ---------------------------------------------------------------------------
# Whole schematic
# ---------------------------------------------------------------------------


def generate(netlist: Netlist, name: str, cells: dict[int, tuple[int, int]], orient: dict[int, str] | None = None) -> Schematic:
    """The schematic of the top cell from grid cells (column, row) and orientation classes per device index."""
    cell = netlist.top_cell
    devices = []
    for index, device in enumerate(cell.devices):
        column, row = cells[index]
        rotation, mirror = realize(device.name, device.kind, device.pins, (orient or {}).get(index), model=device.model)
        devices.append(place_symbol(device.name, device.kind, device.pins, (column * PITCH, row * PITCH), rotation, mirror, model=device.model))
    markers, wires, labels = route(cell, devices)
    drawing = Drawing(cell.name, [Port(port, None) for port in cell.ports], devices, markers, wires, labels)
    return Schematic(name, SOURCE, netlist.top, {cell.name: drawing})


def one_hot_prediction(record: dict) -> dict:
    """A prediction record whose probabilities are the labels of a dataset record (the oracle)."""
    from schemgen.gnn.vocab import HEAD_CLASSES, HEADS

    labels = record["labels"]
    probs = {}
    for head in HEADS:
        size = len(HEAD_CLASSES[head])
        rows = []
        for value in labels[head]:
            row = [1.0 / size] * size if value < 0 else [0.0] * size
            if value >= 0:
                row[value] = 1.0
            rows.append(row)
        probs[head] = rows
    return {
        "id": record["id"],
        "devices": record["graph"]["devices"],
        "pairs": labels["pairs"],
        "classes": {head: list(HEAD_CLASSES[head]) for head in HEADS},
        "probs": probs,
    }


ORIENTATION_NAMES = ORIENTATIONS
