"""Graphs and placement labels for the GNN (T7, T8). docs/GNN.md defines them.

`circuit_graph(cell)` turns a netlist cell into a device-net graph made of plain lists.
`drawing_labels(graph, drawing)` reads the labels of the same cell from a drawing of it.
Both return JSON-ready dicts, so the PyTorch code in `schemgen.gnn` needs no other module.

The labels use the rules of the AMSchem scores (`schemgen.agreement`, METRICS 7):
`relation` for the relation of a pair and `orientation_class` for the orientation of a device.
A model that predicts them well therefore scores well on S_rel and S_orient.
"""

from __future__ import annotations

import re
from statistics import median

from schemgen.agreement import orientation_class, relation
from schemgen.circuit import Cell
from schemgen.gnn.vocab import HORIZONTAL, KINDS, ORIENTATIONS, RELATIONS, ROLES, VERTICAL, role_of
from schemgen.schematic import Drawing, PlacedDevice

# Supply and ground nets are found by name, because a netlist does not mark them.
SUPPLY_NAME = re.compile(r"^[ad]?v(dd|cc|pwr|pp)", re.IGNORECASE)
GROUND_NAME = re.compile(r"^(0|[ad]?gnd.*|[ad]?vss.*|vgnd.*)$", re.IGNORECASE)

THREE_PIN_KINDS = ("nmos", "pmos", "npn", "pnp")  # kinds whose mirror image is a different orientation
ROW_TOLERANCE = 0.25  # two centres within this share of the median device height are in one row or column


def is_supply(net: str) -> bool:
    """True for a net whose name says that it is a positive supply, such as VDD or AVDD."""
    return bool(SUPPLY_NAME.match(net))


def is_ground(net: str) -> bool:
    """True for a net whose name says that it is ground, such as 0, GND or VSS."""
    return bool(GROUND_NAME.match(net))


def circuit_graph(cell: Cell) -> dict:
    """The device-net graph of a cell.

    devices  instance names, in netlist order
    kinds    index of each device kind in KINDS
    nets     net names, in the order of Cell.nets()
    net_port, net_supply, net_ground   0 or 1 for each net
    pins     [device index, net index, role index] for every pin
    """
    nets = list(cell.nets())
    net_index = {net: index for index, net in enumerate(nets)}
    devices = cell.devices
    pins = []
    for device_index, device in enumerate(devices):
        for pin, net in device.pins.items():
            pins.append([device_index, net_index[net], ROLES.index(role_of(device.kind, pin))])
    ports = set(cell.ports)
    return {
        "devices": [device.name for device in devices],
        "kinds": [KINDS.index(device.kind) for device in devices],
        "nets": nets,
        "net_port": [int(net in ports) for net in nets],
        "net_supply": [int(is_supply(net)) for net in nets],
        "net_ground": [int(is_ground(net)) for net in nets],
        "pins": pins,
    }


def orientation_label(device: PlacedDevice) -> int:
    """Index of the orientation of a drawn device in ORIENTATIONS, -1 when it is unknown."""
    found = orientation_class(device)
    if found is None:
        return -1
    direction, side = found
    return ORIENTATIONS.index(f"{direction}|{'x' if side is None else side}")


def drawing_labels(graph: dict, drawing: Drawing) -> dict:
    """The placement labels of a graph, read from a drawing of the same cell.

    orient   one index of ORIENTATIONS per device, -1 when unknown
    pairs    [i, j] for every pair of devices with i < j
    rel      index of RELATIONS: where device j lies as seen from device i (the rule of S_rel)
    h3, v3   index of HORIZONTAL and VERTICAL. "same" means within ROW_TOLERANCE of the
             median device height, so that small offsets do not count as an order.
    sym      1 for a mirrored pair, 0 for another pair of the same three-pin kind, -1 otherwise.
             A mirrored pair shares a net, lies in one row, has one direction and opposite sides.
    """
    placed = {device.name: device for device in drawing.devices}
    devices = [placed[name] for name in graph["devices"]]
    centres = [((d.box[0] + d.box[2]) / 2, (d.box[1] + d.box[3]) / 2) for d in devices]
    heights = [d.box[3] - d.box[1] for d in devices if d.box[3] > d.box[1]]
    tolerance = ROW_TOLERANCE * median(heights) if heights else 0.0
    orient = [orientation_label(device) for device in devices]
    nets_of = [set() for _ in devices]
    for device_index, net_index, _role in graph["pins"]:
        nets_of[device_index].add(net_index)

    pairs, rel, h3, v3, sym = [], [], [], [], []
    for i in range(len(devices)):
        for j in range(i + 1, len(devices)):
            dx = centres[j][0] - centres[i][0]
            dy = centres[j][1] - centres[i][1]
            found = relation(devices[i], devices[j])
            pairs.append([i, j])
            rel.append(RELATIONS.index(found) if found else -1)
            h3.append(HORIZONTAL.index(_order(dx, tolerance, "left", "right")))
            v3.append(VERTICAL.index(_order(dy, tolerance, "above", "below")))
            sym.append(_mirrored(devices[i], devices[j], orient[i], orient[j], dy, tolerance, nets_of[i] & nets_of[j]))
    return {"orient": orient, "pairs": pairs, "rel": rel, "h3": h3, "v3": v3, "sym": sym}


def _order(offset: float, tolerance: float, low: str, high: str) -> str:
    if offset < -tolerance:
        return low
    if offset > tolerance:
        return high
    return "same"


def _mirrored(first: PlacedDevice, second: PlacedDevice, a: int, b: int, dy: float, tolerance: float, shared: set) -> int:
    if first.kind != second.kind or first.kind not in THREE_PIN_KINDS or a < 0 or b < 0:
        return -1
    (dir_a, side_a), (dir_b, side_b) = ORIENTATIONS[a].split("|"), ORIENTATIONS[b].split("|")
    if side_a not in ("1", "-1") or side_b not in ("1", "-1"):
        return -1
    return int(bool(shared) and abs(dy) <= tolerance and dir_a == dir_b and side_a != side_b)


def graph_hash(graph: dict, iterations: int = 3) -> str:
    """A Weisfeiler-Lehman hash of the graph: equal for isomorphic graphs. Needs networkx."""
    return _networkx_hash(to_networkx(graph), iterations)


def to_networkx(graph: dict):
    """The graph as an undirected networkx graph with node and edge labels. Needs networkx."""
    import networkx as nx

    result = nx.MultiGraph()
    for index, kind in enumerate(graph["kinds"]):
        result.add_node(("d", index), label=f"d{kind}")
    for index in range(len(graph["nets"])):
        flags = (graph["net_port"][index], graph["net_supply"][index], graph["net_ground"][index])
        result.add_node(("n", index), label="n%d%d%d" % flags)
    for device_index, net_index, role in graph["pins"]:
        result.add_edge(("d", device_index), ("n", net_index), role=str(role))
    return result


def same_graph(first: dict, second: dict) -> bool:
    """True when the two graphs are isomorphic with the same kinds, net flags and pin roles."""
    import networkx as nx
    from networkx.algorithms.isomorphism import categorical_multiedge_match, categorical_node_match

    return nx.is_isomorphic(
        to_networkx(first),
        to_networkx(second),
        node_match=categorical_node_match("label", None),
        edge_match=categorical_multiedge_match("role", None),
    )


def _networkx_hash(graph, iterations: int) -> str:
    import networkx as nx

    simple = nx.Graph()
    for node, data in graph.nodes(data=True):
        simple.add_node(node, label=data["label"])
    for a, b, data in graph.edges(data=True):
        old = simple.get_edge_data(a, b, {}).get("role", "")
        simple.add_edge(a, b, role=",".join(sorted(filter(None, [old, data["role"]]))))
    return nx.weisfeiler_lehman_graph_hash(simple, node_attr="label", edge_attr="role", iterations=iterations)
