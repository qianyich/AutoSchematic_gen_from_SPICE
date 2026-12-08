"""Deterministic, pin-aware layered placement, independent of predictions.

Coordinates are absolute screen coordinates (positive y is down), not grid cells.
Rail distances use only conduction terminals; ordering uses signal-net incidences.
"""

from __future__ import annotations

from collections import deque
from fractions import Fraction
import re

from schemgen.circuit import Cell, Netlist
from schemgen.gnn_data import is_ground, is_supply
from schemgen.schematic import Drawing, Label, Port, Schematic
from schemgen import router
from schemgen.simple_layout import TWO_PIN_KINDS, place_symbol, symbol

Placement = dict[int, tuple[int, int, int, bool]]
SWEEPS = 6
PITCH = 100

# Control and bulk pins must never make a transistor supply-connected.
CONDUCTION = {
    "nmos": ("D", "S"), "pmos": ("D", "S"),
    "npn": ("C", "E"), "pnp": ("C", "E"),
    **{kind: () for kind in TWO_PIN_KINDS},
    "vcvs": ("+", "-"), "vccs": ("+", "-"), "switch": ("1", "2"),
}


def pin_incidence(cell: Cell) -> dict[str, list[tuple[int, str]]]:
    """Net -> (device index, terminal name), including repeated nets and unused ports."""
    nets: dict[str, list[tuple[int, str]]] = {port: [] for port in cell.ports}
    for index, device in enumerate(cell.devices):
        for pin, net in device.pins.items():
            nets.setdefault(net, []).append((index, pin))
    return nets


def port_direction(net: str) -> str | None:
    """Conservative name convention: Cell has no port direction metadata."""
    if is_supply(net) or is_ground(net):
        return None
    if re.match(r"^(?:v?out|iout|output|dout|vo(?:$|[_+\-\d]))", net, re.I):
        return "output"
    if re.match(r"^(?:v?in|iin|input|din|vi(?:$|[_+\-\d]))", net, re.I):
        return "input"
    return None


def _distances(neighbours: list[set[int]], seeds: set[int]) -> dict[int, int]:
    distance = dict.fromkeys(sorted(seeds), 0)
    queue = deque(distance)
    while queue:
        current = queue.popleft()
        for other in sorted(neighbours[current]):
            if other not in distance:
                distance[other] = distance[current] + 1
                queue.append(other)
    return distance


def _layers(cell: Cell, nets: dict[str, list[tuple[int, str]]]) -> dict[int, int]:
    devices = cell.devices
    conducting = []
    for device in devices:
        pins = tuple(device.pins) if device.kind in TWO_PIN_KINDS else CONDUCTION.get(device.kind, ())
        conducting.append({device.pins[p] for p in pins if p in device.pins})
    top = {i for i, names in enumerate(conducting) if any(is_supply(n) for n in names)}
    bottom = {i for i, names in enumerate(conducting) if any(is_ground(n) for n in names)}
    neighbours: list[set[int]] = [set() for _ in devices]
    for net, members in nets.items():
        if is_supply(net) or is_ground(net):
            continue  # a shared rail is not a path through the circuit
        indices = {i for i, _pin in members if net in conducting[i]}
        for i in indices:
            neighbours[i].update(indices - {i})
    above, below = _distances(neighbours, top), _distances(neighbours, bottom)
    depth = max(2, max(above.values(), default=0) + 1, max(below.values(), default=0) + 1)
    keys = {}
    for i, device in enumerate(devices):
        if i in top and i not in bottom:
            key = (0, 0)
        elif i in bottom and i not in top:
            key = (depth + 1, 0)
        else:
            if i in top and i in bottom:
                level = max(1, depth // 2)  # e.g. a supply source, no unique rail side
            elif i in above:
                level = max(1, above[i])
            elif i in below:
                level = max(1, depth - below[i])
            else:
                level = max(1, depth // 2)  # isolated, cyclic or unknown block
            preference = -1 if device.kind in ("pmos", "pnp") else 1 if device.kind in ("nmos", "npn") else 0
            key = (level, preference)
        keys[i] = key
    ranks = {key: rank for rank, key in enumerate(sorted(set(keys.values())))}
    return {i: ranks[key] for i, key in keys.items()}


def _order_rows(cell: Cell, nets: dict[str, list[tuple[int, str]]], layers: dict[int, int]) -> list[list[int]]:
    rows = [[] for _ in range(max(layers.values(), default=-1) + 1)]
    for i in sorted(layers):
        rows[layers[i]].append(i)
    signal = {net: members for net, members in nets.items() if not is_supply(net) and not is_ground(net)}
    incident: dict[int, list[str]] = {i: [] for i in layers}
    for net, members in signal.items():
        for i, _pin in members:
            incident[i].append(net)
    sides = {}
    for i in layers:
        directions = {port_direction(net) for net in incident[i] if net in cell.ports}
        sides[i] = -1 if "input" in directions and "output" not in directions else 1 if "output" in directions and "input" not in directions else 0

    # Centred ranks allow rows of different widths to align. Rational arithmetic
    # and index tie-breaks make sweeps independent of hash order and float noise.
    def positions():
        return {i: Fraction(2 * column - len(row) + 1, 2) for row in rows for column, i in enumerate(row)}

    for _ in range(SWEEPS):
        for down in (True, False):
            for row_index in (range(len(rows)) if down else reversed(range(len(rows)))):
                x = positions()

                def key(i):
                    centres = []
                    for net in incident[i]:
                        peers = [j for j, _pin in signal[net] if j != i and (layers[j] < row_index if down else layers[j] > row_index)]
                        if peers:
                            centres.append(sum((x[j] for j in peers), Fraction()) / len(peers))
                    barycentre = sum(centres, Fraction()) / len(centres) if centres else x[i]
                    return sides[i], barycentre, x[i], i

                rows[row_index].sort(key=key)
    return rows


def layered_placement(cell: Cell) -> Placement:
    """Device index -> absolute (x, y, rotation, mirror), on the 10-unit grid.

    Default symbols already have NMOS up, PMOS down and two-pin devices vertical.
    Variable row heights accommodate arbitrary block/subcircuit pin counts.
    """
    nets = pin_incidence(cell)
    rows = _order_rows(cell, nets, _layers(cell, nets))
    result: Placement = {}
    previous_bottom = None
    devices = cell.devices
    for row in rows:
        half_height = max(-symbol(devices[i].kind, list(devices[i].pins), model=devices[i].model)[1][1] for i in row)
        y = 0 if previous_bottom is None else ((previous_bottom + 60 + half_height + 9) // 10) * 10
        for column, i in enumerate(row):
            x = (2 * column - len(row) + 1) * (PITCH // 2)
            result[i] = (x, y, 0, False)
        previous_bottom = y + half_height
    return {i: result[i] for i in sorted(result)}


def generate_from_positions(
    netlist: Netlist, name: str, positions: Placement,
    *, router_options: router.RouterOptions | None = None,
) -> Schematic:
    """Adapt absolute layered positions to the current model-aware symbols/grid router.

    Coordinates and frames are retained verbatim; they are not grid-cell indices.
    No legacy simple-router fallback is provided. Omitted options use the shared
    production router configuration. Existing layered port/hidden-net annotations stay
    in this adapter; they do not change any placement or wire-search decision.
    """
    cell = netlist.top_cell
    if set(positions) != set(range(len(cell.devices))):
        raise ValueError("positions must contain exactly the device indices of the top cell")
    devices = [
        place_symbol(device.name, device.kind, device.pins, positions[i][:2],
                     positions[i][2], positions[i][3], model=device.model)
        for i, device in enumerate(cell.devices)
    ]
    options = router_options if router_options is not None else router.RouterOptions.from_config()
    schematic = router.schematic_from_devices(netlist, name, devices, options, source="layered-layout")
    drawing = schematic.cells[cell.name]
    drawing.ports = [Port(port, port_direction(port)) for port in cell.ports]
    # Preserve the original layered-placement extraction safeguard for visible/hidden net parts.
    named = {item.net for item in (*drawing.markers, *drawing.labels)}
    hidden_nets = {pin.net for device in devices for pin in device.pins if pin.position is None}
    for net in sorted(hidden_nets - named):
        point = next((pin.position for device in devices for pin in device.pins
                      if pin.net == net and pin.position is not None), None)
        if point is not None:
            drawing.labels.append(Label(net, point, (point[0] + 6, point[1] - 6)))
    return schematic


