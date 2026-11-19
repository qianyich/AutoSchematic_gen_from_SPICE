"""Dataset records as tensors, and batches of graphs (docs/GNN.md 3 and 4).

A record is one line of the files that scripts/build_gnn_dataset.py writes. Its graph holds
plain lists, so this module can compute the input features itself, also for a changed graph
(schemgen.gnn.contrastive rewires graphs to make negatives).
"""

from __future__ import annotations

import math

import torch

from schemgen.gnn.records import load_records  # noqa: F401 - kept here for the training script
from schemgen.gnn.vocab import HEADS, KINDS, ROLES

DIODE_ROLES = {("mos_G", "mos_D"), ("bjt_B", "bjt_C")}  # a MOS with G on D, a BJT with B on C
CONTROL_ROLES = ("mos_G", "bjt_B")
BULK_ROLES = ("mos_B", "bjt_S")
DEVICE_FEATURES = len(KINDS) + 5
NET_FEATURES = 6
PAIR_FEATURES = 4


def _pins_by_device(graph: dict) -> list[dict[str, list[int]]]:
    """For each device, role name -> the nets of its pins with that role."""
    result = [dict() for _ in graph["devices"]]
    for device, net, role in graph["pins"]:
        result[device].setdefault(ROLES[role], []).append(net)
    return result


def device_features(graph: dict) -> list[list[float]]:
    """One-hot kind, then: diode-connected, pin count / 8, on a supply, on ground, control pin on a port."""
    by_device = _pins_by_device(graph)
    rows = []
    for index, kind in enumerate(graph["kinds"]):
        roles = by_device[index]
        nets = [net for role, found in roles.items() if role not in BULK_ROLES for net in found]
        diode = any(set(roles.get(a, ())) & set(roles.get(b, ())) for a, b in DIODE_ROLES)
        control_on_port = any(graph["net_port"][net] for role in CONTROL_ROLES for net in roles.get(role, ()))
        row = [0.0] * len(KINDS)
        row[kind] = 1.0
        row += [
            float(diode),
            sum(len(found) for found in roles.values()) / 8,
            float(any(graph["net_supply"][net] for net in nets)),
            float(any(graph["net_ground"][net] for net in nets)),
            float(control_on_port),
        ]
        rows.append(row)
    return rows


def net_features(graph: dict) -> list[list[float]]:
    """Port, supply, ground, log pin count, share of control pins, distinct devices / 10."""
    pins = [[] for _ in graph["nets"]]
    for device, net, role in graph["pins"]:
        pins[net].append((device, ROLES[role]))
    rows = []
    for index, members in enumerate(pins):
        count = len(members)
        controls = sum(role in CONTROL_ROLES for _device, role in members)
        rows.append(
            [
                float(graph["net_port"][index]),
                float(graph["net_supply"][index]),
                float(graph["net_ground"][index]),
                math.log1p(count) / 3,
                controls / count if count else 0.0,
                len({device for device, _role in members}) / 10,
            ]
        )
    return rows


def pair_features(graph: dict, pairs: list[list[int]]) -> list[list[float]]:
    """For each pair: shares a signal net, shares a supply or ground net, same kind, shared signal nets / 3."""
    special = [graph["net_supply"][n] or graph["net_ground"][n] for n in range(len(graph["nets"]))]
    nets = [set() for _ in graph["devices"]]
    for device, net, role in graph["pins"]:
        if ROLES[role] not in BULK_ROLES:
            nets[device].add(net)
    rows = []
    for i, j in pairs:
        shared = nets[i] & nets[j]
        signal = [net for net in shared if not special[net]]
        rows.append(
            [float(bool(signal)), float(len(shared) > len(signal)), float(graph["kinds"][i] == graph["kinds"][j]), len(signal) / 3]
        )
    return rows


def all_pairs(count: int) -> list[list[int]]:
    return [[i, j] for i in range(count) for j in range(i + 1, count)]


def to_tensors(record: dict) -> dict:
    """The tensors of one record. Labels are -1 where a record has none (unlabelled graphs, unknown values)."""
    graph = record["graph"]
    labels = record.get("labels")
    pairs = labels["pairs"] if labels else all_pairs(len(graph["devices"]))
    pins = graph["pins"]
    item = {
        "dev_x": torch.tensor(device_features(graph), dtype=torch.float32),
        "net_x": torch.tensor(net_features(graph), dtype=torch.float32).reshape(-1, NET_FEATURES),
        "pin_dev": torch.tensor([p[0] for p in pins], dtype=torch.long),
        "pin_net": torch.tensor([p[1] for p in pins], dtype=torch.long),
        "pin_role": torch.tensor([p[2] for p in pins], dtype=torch.long),
        "pairs": torch.tensor(pairs, dtype=torch.long).reshape(-1, 2),
        "pair_x": torch.tensor(pair_features(graph, pairs), dtype=torch.float32).reshape(-1, PAIR_FEATURES),
    }
    devices, pair_count = len(graph["devices"]), len(pairs)
    for head in HEADS:
        size = devices if head == "orient" else pair_count
        values = labels[head] if labels else [-1] * size
        item[head] = torch.tensor(values, dtype=torch.long)
    return item


def collate(items: list[dict]) -> dict:
    """One batch: the graphs side by side, with device, net and pair indices shifted."""
    batch = {key: [] for key in ("dev_x", "net_x", "pin_dev", "pin_net", "pin_role", "pairs", "pair_x", *HEADS)}
    batch["dev_graph"], batch["pair_graph"] = [], []
    dev_offset = net_offset = 0
    for index, item in enumerate(items):
        devices, nets = item["dev_x"].shape[0], item["net_x"].shape[0]
        batch["dev_x"].append(item["dev_x"])
        batch["net_x"].append(item["net_x"])
        batch["pin_dev"].append(item["pin_dev"] + dev_offset)
        batch["pin_net"].append(item["pin_net"] + net_offset)
        batch["pin_role"].append(item["pin_role"])
        batch["pairs"].append(item["pairs"] + dev_offset)
        batch["pair_x"].append(item["pair_x"])
        for head in HEADS:
            batch[head].append(item[head])
        batch["dev_graph"].append(torch.full((devices,), index, dtype=torch.long))
        batch["pair_graph"].append(torch.full((item["pairs"].shape[0],), index, dtype=torch.long))
        dev_offset += devices
        net_offset += nets
    result = {key: torch.cat(values) for key, values in batch.items()}
    result["num_graphs"] = len(items)
    return result


def to_device(batch: dict, device: torch.device) -> dict:
    return {key: value.to(device) if torch.is_tensor(value) else value for key, value in batch.items()}
