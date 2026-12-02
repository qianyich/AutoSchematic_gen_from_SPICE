"""T4 router: grid maze routing of the signal nets (docs/TASKS.md section 2, docs/ROUTER.md).

It replaces `simple_layout.route` (one L-shaped wire per spanning-tree edge, a label for every
edge that does not fit) with a router that goes around devices.

- The drawing is a grid of points `grid` apart. Device boxes, enlarged by `keepout`, are blocked.
  Each drawn pin gets one access point: the grid point just outside its box, in the direction of
  the box edge it sits on. A wire leaves a pin only through it, so it never runs along a symbol.
- Each signal net grows as a tree: from one pin, A* repeatedly joins the nearest unjoined pin to
  the tree. Cost per step 1, per bend `bend_cost`, per crossing `cross_cost`. Two nets never share
  a point, except a crossing: both run straight through it, neither ends, bends or branches there.
  So the drawing keeps FORMAT 2.4 (no connection point inside a wire, T connections are three
  wire ends) and the AMSchem validity (no touching nets, Manhattan wires, no wire through a device).
- Nets go in order of size (two-pin nets first). When pins stay unjoined, the router starts again
  with the failed nets first, up to `rounds` times, and keeps the best attempt.
- Supply and ground nets get a marker at every pin, pointing away from the box edge of the pin.
  With `supply_bulks`, a net that is the bulk of that many pmos counts as a supply too.
- A port net gets a port marker at the end of a short stub, where there is room; every piece of a
  net that stays apart gets a label, so every drawing stays consistent.

Settings come from the "router" section of configs/layout.json (RouterOptions.from_config).
"""

from __future__ import annotations

import heapq
import json
from dataclasses import dataclass, fields
from pathlib import Path

from schemgen.circuit import Cell, Netlist
from schemgen.gnn_data import is_ground, is_supply
from schemgen.schematic import Drawing, Label, Marker, PlacedDevice, Port, Schematic, Wire

from schemgen.config import default_layout_config

DEFAULT_CONFIG = default_layout_config()
SOURCE = "t4-router"
DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))  # right, down, left, up (y grows downward)


@dataclass
class RouterOptions:
    grid: int = 10
    keepout: int = 10  # blocked ring around every device box
    bend_cost: float = 3.0  # in grid steps
    cross_cost: float = 20.0
    rounds: int = 5
    port_markers: bool = True
    stub: int = 30  # length of the wire to a port marker
    border: int = 100  # routing room around the drawing
    max_expansions: int = 60000  # per A* search
    # Long or crossing nets drawn as labels instead (TASKS 2, step 5), while the drawing keeps at most
    # label_budget labels: a net qualifies with label_min_crossings crossings or label_min_length
    # grid steps of wire. 0 switches it off.
    label_budget: int = 0
    label_per_device: float = 0.0  # the budget grows with the circuit: max(label_budget, this x devices)
    label_min_crossings: int = 2
    label_min_length: int = 40
    # A net that is the bulk of this many pmos or more is drawn as a supply, with a marker at every
    # pin, even when its name is not a supply name (an internal supply such as Core40 Bandgap-01 net30).
    # 0 keeps the name rule alone. Only pmos count: an nmos bulk can sit on an output (Core40 SISO-03).
    supply_bulks: int = 0

    @classmethod
    def from_config(cls, path: str | Path | None = None, **overrides) -> "RouterOptions":
        data = json.loads(Path(path or DEFAULT_CONFIG).read_text(encoding="utf-8")).get("router", {})
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown router settings in the config: {sorted(unknown)}")
        data.update(overrides)
        return cls(**data)


Point = tuple[int, int]


def _edge_side(point, box) -> int:
    """Index in DIRS of the outward direction of the box edge a pin sits on."""
    x, y = point
    x0, y0, x1, y1 = box
    gaps = [(x1 - x, 0), (y1 - y, 1), (x - x0, 2), (y - y0, 3)]
    return min(gaps)[1]


def pin_marker(kind: str, net: str, point: Point, device: PlacedDevice) -> Marker:
    """A ground or supply marker at a pin, pointing away from the box edge of the pin (outside the box)."""
    x, y = point
    side = _edge_side(point, device.box)
    box = {
        0: (x, y - 10, x + 14, y + 10),
        1: (x - 10, y, x + 10, y + 14),
        2: (x - 14, y - 10, x, y + 10),
        3: (x - 10, y - 14, x + 10, y),
    }[side]
    return Marker(kind, net, point, 0, False, box)


class _Attempt:
    """One routing attempt over all signal nets, in a given order."""

    def __init__(self, devices: list[PlacedDevice], markers: list[Marker], options: RouterOptions):
        self.o = options
        g = options.grid
        self.g = g
        self.blocked: set[Point] = set()
        self.pins: dict[Point, str] = {}
        self.access: dict[Point, str] = {}  # access point -> net
        self.pin_access: dict[tuple[str, Point], tuple[Point, int] | None] = {}
        xs, ys = [], []
        k = options.keepout // g
        self.interior: set[Point] = set()  # points on or inside a device box
        for device in devices:
            x0, y0, x1, y1 = (round(v / g) for v in device.box)
            xs += [x0, x1]
            ys += [y0, y1]
            self.interior.update((x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
            for x in range(x0 - k, x1 + k + 1):
                for y in range(y0 - k, y1 + k + 1):
                    self.blocked.add((x, y))
        for marker in markers:  # the grid points that lie on or inside a marker box
            x0, y0, x1, y1 = marker.box
            for x in range(-int(-x0 // g), int(x1 // g) + 1):
                for y in range(-int(-y0 // g), int(y1 // g) + 1):
                    self.blocked.add((x, y))
        for device in devices:
            for pin in device.pins:
                if pin.position is None:
                    continue
                p = (pin.position[0] // g, pin.position[1] // g)
                self.pins[p] = pin.net
        for device in devices:
            for pin in device.pins:
                if pin.position is None:
                    continue
                p = (pin.position[0] // g, pin.position[1] // g)
                side = _edge_side(pin.position, device.box)
                d = DIRS[side]
                a = (p[0] + d[0] * max(k, 1), p[1] + d[1] * max(k, 1))
                ok = a not in self.pins and a not in self.interior and self.access.get(a, pin.net) == pin.net
                self.pin_access[(pin.net, p)] = (a, side) if ok else None
                if ok:
                    self.access[a] = pin.net
        b = options.border // g
        self.bounds = (min(xs, default=0) - b, min(ys, default=0) - b, max(xs, default=0) + b, max(ys, default=0) + b)
        self.owner: dict[Point, str] = {}
        self.adj: dict[str, dict[Point, set[Point]]] = {}
        self.crossed: set[Point] = set()
        self.crossings = 0
        self.length = 0
        self.bends = 0
        self.net_crossings: dict[str, int] = {}
        self.net_length: dict[str, int] = {}

    # -- state ------------------------------------------------------------
    def _link(self, net: str, a: Point, b: Point) -> None:
        adj = self.adj.setdefault(net, {})
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)

    def _straight_other(self, q: Point, axis: int, net: str) -> bool:
        """True when another net runs straight through q along `axis` and nothing else happens there."""
        other = self.owner.get(q)
        if other is None or other == net or q in self.crossed or q in self.pins:
            return False
        neighbours = self.adj[other].get(q, set())
        if len(neighbours) != 2:
            return False
        a, b = neighbours
        if axis == 0:
            return a[1] == b[1] == q[1]
        return a[0] == b[0] == q[0]

    def _inside(self, q: Point) -> bool:
        x0, y0, x1, y1 = self.bounds
        return x0 <= q[0] <= x1 and y0 <= q[1] <= y1

    # -- search -----------------------------------------------------------
    def _search(self, net: str, sources: dict[Point, int | None], target: Point, final_dir: int) -> list[Point] | None:
        """Cheapest path from a source to target; final_dir is the direction of the step target -> pin."""
        o = self.o
        tx, ty = target
        heap = []
        best: dict[tuple[Point, int | None], float] = {}
        parent: dict[tuple[Point, int | None], tuple[Point, int | None] | None] = {}
        counter = 0
        for s, d in sources.items():
            state = (s, d)
            best[state] = 0.0
            parent[state] = None
            heapq.heappush(heap, (abs(s[0] - tx) + abs(s[1] - ty), counter, 0.0, state))
            counter += 1
        expansions = 0
        while heap:
            _f, _c, cost, state = heapq.heappop(heap)
            if cost > best.get(state, float("inf")):
                continue
            p, d = state
            if p == target:
                path = []
                while state is not None:
                    path.append(state[0])
                    state = parent[state]
                return path[::-1]
            expansions += 1
            if expansions > o.max_expansions:
                return None
            crossing_here = self.owner.get(p) not in (None, net)
            for nd, (dx, dy) in enumerate(DIRS):
                if d is not None and nd == (d + 2) % 4:
                    continue
                if crossing_here and nd != d:
                    continue  # straight through a crossing
                q = (p[0] + dx, p[1] + dy)
                if not self._inside(q) or q in self.pins:
                    continue
                step = 1.0
                if q == target:
                    if final_dir != nd:
                        step += o.bend_cost
                elif q in self.access or q in self.blocked:
                    continue
                elif self.owner.get(q) == net:
                    continue
                elif q in self.owner:
                    if not self._straight_other(q, 1 - nd % 2, net):
                        continue
                    step += o.cross_cost
                if d is not None and nd != d:
                    step += o.bend_cost
                new = cost + step
                nstate = (q, nd)
                if new < best.get(nstate, float("inf")):
                    best[nstate] = new
                    parent[nstate] = state
                    heapq.heappush(heap, (new + abs(q[0] - tx) + abs(q[1] - ty), counter, new, nstate))
                    counter += 1
        return None

    # -- one net ----------------------------------------------------------
    def route_net(self, net: str, pins: list[Point]) -> list[list[Point]]:
        """Route one net; return its pieces as lists of pins (the first piece is the tree)."""
        routable = [p for p in pins if self.pin_access.get((net, p))]
        failed = [[p] for p in pins if not self.pin_access.get((net, p))]
        if not routable:
            return failed
        seed = routable[0]
        a, side = self.pin_access[(net, seed)]
        self._take(net, [seed, a])
        tree_pins = [seed]
        rest = routable[1:]
        while rest:
            tree = [q for q in self.adj[net] if q not in self.pins and q not in self.crossed]
            rest.sort(key=lambda p: min(abs(p[0] - q[0]) + abs(p[1] - q[1]) for q in tree))
            pin = rest.pop(0)
            target, side = self.pin_access[(net, pin)]
            sources = {}
            for q in tree:
                neighbours = self.adj[net][q]
                if len(neighbours) == 1:  # a leaf: keep going in its direction for free
                    (r,) = neighbours
                    step = (q[0] - r[0], q[1] - r[1])
                    sources[q] = DIRS.index(step) if step in DIRS else None
                else:
                    sources[q] = None
            path = self._search(net, sources, target, (side + 2) % 4)
            if path is None:
                failed.append([pin])
                continue
            self._take(net, path + [pin])
            tree_pins.append(pin)
        return [tree_pins] + failed

    def _take(self, net: str, path: list[Point]) -> None:
        for a, b in zip(path, path[1:]):
            other = self.owner.get(b)
            if other not in (None, net):
                self.crossed.add(b)
                self.crossings += 1
                self.net_crossings[net] = self.net_crossings.get(net, 0) + 1
                self.net_crossings[other] = self.net_crossings.get(other, 0) + 1
            else:
                self.owner[b] = net
            self.owner.setdefault(a, net)
            self._link(net, a, b)
            self.length += 1
            self.net_length[net] = self.net_length.get(net, 0) + 1
        for a, b, c in zip(path, path[1:], path[2:]):
            if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1]):
                self.bends += 1

    # -- port stubs -------------------------------------------------------
    def port_stub(self, net: str, centre_x: float) -> tuple[list[Point], Point, int] | None:
        """A short free stub from the tree of a net, for a port marker: (stub path, end, direction)."""
        length = max(1, self.o.stub // self.g)
        best = None
        for q, neighbours in self.adj.get(net, {}).items():
            if q in self.pins or q in self.crossed:
                continue
            for nd, (dx, dy) in enumerate(DIRS):
                stub = [q] + [(q[0] + dx * s, q[1] + dy * s) for s in range(1, length + 1)]
                zone = [(stub[-1][0] + dx * s + ex * (1 - abs(dx)), stub[-1][1] + dy * s + ex * (1 - abs(dy)))
                        for s in range(1, 3) for ex in (-1, 0, 1)]
                if any(not self._inside(s) or s in self.owner or s in self.blocked or s in self.access or s in self.pins for s in stub[1:] + zone):
                    continue
                away = (dx < 0 and q[0] <= centre_x) or (dx > 0 and q[0] >= centre_x)
                score = (0 if dx != 0 else 1, 0 if away else 1, -abs(q[0] - centre_x))
                if best is None or score < best[0]:
                    best = (score, stub, nd)
        if best is None:
            return None
        _score, stub, nd = best
        return stub, stub[-1], nd

    # -- output -----------------------------------------------------------
    def wires(self) -> list[Wire]:
        result = []
        g = self.g
        for net, adj in self.adj.items():
            ends = {p for p, n in adj.items() if len(n) != 2 or p in self.pins}
            seen = set()
            for start in ends:
                for nxt in adj[start]:
                    edge = frozenset((start, nxt))
                    if edge in seen:
                        continue
                    path = [start, nxt]
                    seen.add(edge)
                    while path[-1] not in ends:
                        a, b = path[-2], path[-1]
                        (c,) = [n for n in adj[b] if n != a]
                        seen.add(frozenset((b, c)))
                        path.append(c)
                    corners = [path[0]]
                    for a, b, c in zip(path, path[1:], path[2:]):
                        if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1]):
                            corners.append(b)
                    corners.append(path[-1])
                    result.append(Wire(net, [(x * g, y * g) for x, y in corners]))
        return result


def route(cell: Cell, devices: list[PlacedDevice], options: RouterOptions | None = None) -> tuple[list[Marker], list[Wire], list[Label]]:
    """Markers, wires and labels for placed devices (the interface of simple_layout.route)."""
    options = options or RouterOptions()
    g = options.grid
    markers: list[Marker] = []
    by_net: dict[str, list[Point]] = {}
    supplies = _bulk_supplies(cell, options.supply_bulks)

    def supply(net: str) -> bool:
        return is_supply(net) or net in supplies

    for device in devices:
        for pin in device.pins:
            if pin.position is None:
                continue
            if supply(pin.net) or is_ground(pin.net):
                markers.append(pin_marker("supply" if supply(pin.net) else "ground", pin.net, tuple(pin.position), device))
            else:
                by_net.setdefault(pin.net, [])
                p = (pin.position[0] // g, pin.position[1] // g)
                if p not in by_net[pin.net]:
                    by_net[pin.net].append(p)

    def size(net):
        pts = by_net[net]
        return (len(pts), max(p[0] for p in pts) - min(p[0] for p in pts) + max(p[1] for p in pts) - min(p[1] for p in pts), net)

    ports = set(cell.ports)
    order = sorted((net for net in by_net if len(by_net[net]) > 1 or net in ports), key=size)

    def attempt_all(order: list[str]):
        best = None
        for _round in range(max(1, options.rounds)):
            attempt = _Attempt(devices, markers, options)
            pieces = {net: attempt.route_net(net, by_net[net]) for net in order}
            failed = [net for net, parts in pieces.items() if len(parts) > 1]
            key = (sum(len(parts) - 1 for parts in pieces.values()), attempt.crossings, attempt.bends, attempt.length)
            if best is None or key < best[0]:
                best = (key, attempt, pieces)
            if not failed:
                break
            order = failed + [net for net in order if net not in failed]
        return best

    _key, attempt, pieces = attempt_all(order)
    named: list[str] = []  # nets drawn only with labels, one at each pin

    def label_count(pieces, named):
        return sum(len(parts) for net, parts in pieces.items() if len(parts) > 1 or net in ports) + sum(len(by_net[n]) for n in named)

    budget = max(options.label_budget, round(options.label_per_device * len(devices)))
    tried: set[str] = set()
    while budget:
        candidates = sorted(
            (net for net in pieces
             if net not in ports and net not in tried and len(pieces[net]) == 1
             and (attempt.net_crossings.get(net, 0) >= options.label_min_crossings or attempt.net_length.get(net, 0) >= options.label_min_length)
             and label_count(pieces, named) + len(by_net[net]) <= budget),
            key=lambda n: (-attempt.net_crossings.get(n, 0), -attempt.net_length.get(n, 0), n),
        )
        if not candidates:
            break
        worst = candidates[0]
        tried.add(worst)
        trial = attempt_all([n for n in order if n != worst and n not in named])
        before = (sum(len(p) - 1 for p in pieces.values()), attempt.crossings)
        after = (sum(len(p) - 1 for p in trial[2].values()), trial[1].crossings)
        if after[0] > before[0] or after[1] >= before[1]:
            continue  # labelling this net does not pay; try the next one
        named.append(worst)
        _key, attempt, pieces = trial

    xs = [p[0] for pts in by_net.values() for p in pts] or [0]
    centre_x = (min(xs) + max(xs)) / 2
    labels: list[Label] = []
    for net, parts in pieces.items():
        need_name = len(parts) > 1 or net in ports
        if not need_name:
            continue
        for index, part in enumerate(parts):
            if index == 0 and net in ports and options.port_markers and net in attempt.adj:
                stub = attempt.port_stub(net, centre_x)
                if stub is not None:
                    path, end, nd = stub
                    attempt._take(net, path)
                    dx, dy = DIRS[nd]
                    x, y = end[0] * g, end[1] * g
                    box = (min(x, x + dx * 20) - 6 * abs(dy), min(y, y + dy * 20) - 6 * abs(dx),
                           max(x, x + dx * 20) + 6 * abs(dy), max(y, y + dy * 20) + 6 * abs(dx))
                    markers.append(Marker("port", net, (x, y), 0, False, box))
                    for s in range(1, 3):
                        attempt.blocked.add((end[0] + dx * s, end[1] + dy * s))
                    continue
            anchor = _piece_anchor(attempt, net, part)
            labels.append(Label(net, (anchor[0] * g, anchor[1] * g), (anchor[0] * g + 6, anchor[1] * g - 6)))
    for net in named:
        for pin in by_net[net]:
            labels.append(Label(net, (pin[0] * g, pin[1] * g), (pin[0] * g + 6, pin[1] * g - 6)))
    # FORMAT 2.4 rule 5: a hidden pin joins the drawn part of its net only through a name, unless it
    # is the bulk of a MOS whose drawn source is on the same net. Name such a net once.
    names = {m.net for m in markers} | {label.net for label in labels}
    for device in devices:
        source = next((p for p in device.pins if p.name == "S" and p.position is not None), None)
        for pin in device.pins:
            if pin.position is not None or pin.net in names or pin.net not in by_net:
                continue
            if device.kind in ("nmos", "pmos") and pin.name == "B" and source is not None and source.net == pin.net:
                continue
            anchor = _piece_anchor(attempt, pin.net, pieces[pin.net][0]) if pin.net in pieces else by_net[pin.net][0]
            labels.append(Label(pin.net, (anchor[0] * g, anchor[1] * g), (anchor[0] * g + 6, anchor[1] * g - 6)))
            names.add(pin.net)
    return markers, attempt.wires(), labels


def _bulk_supplies(cell: Cell, count: int) -> set[str]:
    """The nets that are the bulk of `count` or more pmos and no ground by name (none when count is 0)."""
    if count <= 0:
        return set()
    bulks: dict[str, int] = {}
    for device in cell.devices:
        if device.kind == "pmos" and "B" in device.pins:
            bulks[device.pins["B"]] = bulks.get(device.pins["B"], 0) + 1
    return {net for net, n in bulks.items() if n >= count and not is_ground(net)}


def _piece_anchor(attempt: _Attempt, net: str, part: list[Point]) -> Point:
    """A point of a piece for its label: a wire point next to its first pin, else the pin itself."""
    pin = part[0]
    access = attempt.pin_access.get((net, pin))
    if access and access[0] in attempt.adj.get(net, {}) and pin in attempt.adj.get(net, {}) and access[0] in attempt.adj[net][pin]:
        return access[0]
    return pin


def schematic_from_devices(netlist: Netlist, name: str, devices: list[PlacedDevice], options: RouterOptions | None = None, source: str = SOURCE) -> Schematic:
    """Route placed devices of the top cell and return the schematic."""
    cell = netlist.top_cell
    markers, wires, labels = route(cell, devices, options)
    drawing = Drawing(cell.name, [Port(port, None) for port in cell.ports], devices, markers, wires, labels)
    return Schematic(name, source, netlist.top, {cell.name: drawing})
