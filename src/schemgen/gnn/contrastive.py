"""Self-supervised pretraining of the encoder with generated negatives (docs/GNN.md 5.2).

No placement label is used. The anchors are pairs of devices:

- equivalent pairs: two devices that the Weisfeiler-Lehman refinement cannot tell apart and
  that share a net, such as the two halves of a differential pair or of a current mirror;
- random pairs of the same graph.

The positive of an anchor is the same pair in a second forward pass (another dropout mask).
The negatives are the other anchors of the batch and, for an equivalent pair, generated
negatives: copies of the graph in which one pin of the second device is moved to another net,
so that the pair is no longer equivalent. The loss is InfoNCE (temperature `tau`).
"""

from __future__ import annotations

import copy
import random
import time

import torch
import torch.nn.functional as F
from torch import nn

from schemgen.gnn.data import BULK_ROLES, collate, to_device, to_tensors
from schemgen.gnn.model import mlp
from schemgen.gnn.vocab import ROLES


def wl_colours(graph: dict, iterations: int = 3) -> list[int]:
    """Colour of each device after `iterations` rounds of Weisfeiler-Lehman refinement."""
    device_adjacent = [[] for _ in graph["devices"]]
    net_adjacent = [[] for _ in graph["nets"]]
    for device, net, role in graph["pins"]:
        device_adjacent[device].append((role, net))
        net_adjacent[net].append((role, device))
    devices = [hash(("d", kind)) for kind in graph["kinds"]]
    nets = [
        hash(("n", graph["net_port"][n], graph["net_supply"][n], graph["net_ground"][n])) for n in range(len(graph["nets"]))
    ]
    for _ in range(iterations):
        nets = [hash((nets[n], tuple(sorted((r, devices[d]) for r, d in net_adjacent[n])))) for n in range(len(nets))]
        devices = [hash((devices[d], tuple(sorted((r, nets[n]) for r, n in device_adjacent[d])))) for d in range(len(devices))]
    return devices


def equivalent_pairs(graph: dict) -> list[tuple[int, int]]:
    colours = wl_colours(graph)
    nets = [set() for _ in graph["devices"]]
    for device, net, role in graph["pins"]:
        if ROLES[role] not in BULK_ROLES:
            nets[device].add(net)
    count = len(colours)
    return [(i, j) for i in range(count) for j in range(i + 1, count) if colours[i] == colours[j] and nets[i] & nets[j]]


def rewire(graph: dict, pair: tuple[int, int], rng: random.Random, tries: int = 6) -> dict | None:
    """A copy of the graph in which one pin of pair[1] is on another net, so that the pair differs.

    The new net is another signal net of the graph, or a new net when there is none.
    None when no move breaks the equivalence of the pair.
    """
    first, second = pair
    candidates = [k for k, (device, _net, role) in enumerate(graph["pins"]) if device == second and ROLES[role] not in BULK_ROLES]
    for _ in range(tries):
        if not candidates:
            return None
        changed = copy.deepcopy(graph)
        pin = rng.choice(candidates)
        current = changed["pins"][pin][1]
        options = [
            n for n in range(len(changed["nets"])) if n != current and not changed["net_supply"][n] and not changed["net_ground"][n]
        ]
        if options:
            changed["pins"][pin][1] = rng.choice(options)
        else:
            changed["nets"].append(f"__negative_{len(changed['nets'])}")
            for key in ("net_port", "net_supply", "net_ground"):
                changed[key].append(0)
            changed["pins"][pin][1] = len(changed["nets"]) - 1
        colours = wl_colours(changed)
        if colours[first] != colours[second]:
            return changed
    return None


class PairProjector(nn.Module):
    """The pair embedding of the contrastive loss. It does not depend on the order of the pair."""

    def __init__(self, hidden: int = 128, size: int = 64):
        super().__init__()
        self.net = mlp(3 * hidden, hidden, size)

    def forward(self, h: torch.Tensor, pairs: torch.Tensor) -> torch.Tensor:
        a, b = h[pairs[:, 0]], h[pairs[:, 1]]
        return F.normalize(self.net(torch.cat([a + b, (a - b).abs(), a * b], dim=1)), dim=1)


def pretrain(
    encoder,
    records: list[dict],
    device: torch.device,
    epochs: int = 40,
    batch_size: int = 32,
    negatives: str = "generated",
    generated_per_anchor: int = 2,
    anchors_per_graph: int = 8,
    tau: float = 0.2,
    lr: float = 1e-3,
    seed: int = 0,
    log=print,
) -> list[dict]:
    """Train the encoder in place. `negatives` is "generated" or "inbatch". Returns the loss history."""
    if negatives not in ("generated", "inbatch"):
        raise ValueError("negatives must be 'generated' or 'inbatch'")
    rng = random.Random(seed)
    graphs = [record["graph"] for record in records]
    items = [to_tensors({"graph": graph}) for graph in graphs]
    equivalent = [equivalent_pairs(graph) for graph in graphs]
    projector = PairProjector(encoder.norm.normalized_shape[0]).to(device)
    optimizer = torch.optim.AdamW(list(encoder.parameters()) + list(projector.parameters()), lr=lr, weight_decay=1e-4)
    history = []
    for epoch in range(1, epochs + 1):
        encoder.train()
        order = list(range(len(graphs)))
        rng.shuffle(order)
        start, total, steps, hard = time.time(), 0.0, 0, 0
        for begin in range(0, len(order), batch_size):
            chosen = order[begin : begin + batch_size]
            anchors, is_equivalent, offset = [], [], 0
            for index in chosen:
                count = len(graphs[index]["devices"])
                pool = equivalent[index]
                picked = rng.sample(pool, min(len(pool), anchors_per_graph // 2))
                taken = set(pool)
                others = [(i, j) for i in range(count) for j in range(i + 1, count) if (i, j) not in taken]
                picked_random = rng.sample(others, min(len(others), anchors_per_graph - len(picked)))
                for i, j in picked:
                    anchors.append((index, i, j, offset))
                    is_equivalent.append(True)
                for i, j in picked_random:
                    anchors.append((index, i, j, offset))
                    is_equivalent.append(False)
                offset += count
            if len(anchors) < 2:
                continue
            batch = to_device(collate([items[index] for index in chosen]), device)
            pairs = torch.tensor([[i + off, j + off] for _g, i, j, off in anchors], device=device)
            z1 = projector(encoder(batch), pairs)
            z2 = projector(encoder(batch), pairs)
            logits = z1 @ z2.T / tau
            if negatives == "generated":
                logits = torch.cat([logits, _generated_logits(encoder, projector, graphs, anchors, is_equivalent, z1, generated_per_anchor, tau, rng, device)], dim=1)
                hard += sum(is_equivalent)
            loss = F.cross_entropy(logits, torch.arange(len(anchors), device=device))
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(list(encoder.parameters()) + list(projector.parameters()), 5.0)
            optimizer.step()
            total += float(loss)
            steps += 1
        row = {"epoch": epoch, "loss": total / max(1, steps), "equivalent_anchors": hard}
        history.append(row)
        log(f"pretrain epoch {epoch:3d}  InfoNCE {row['loss']:.4f}  anchors with generated negatives {hard}  ({time.time() - start:.1f}s)")
    return history


def _generated_logits(encoder, projector, graphs, anchors, is_equivalent, z1, per_anchor, tau, rng, device):
    """Similarity of each anchor to its generated negatives; -inf where an anchor has none."""
    columns = torch.full((len(anchors), per_anchor), float("-inf"), device=device)
    made, where = [], []
    for row, ((index, i, j, _off), equivalent) in enumerate(zip(anchors, is_equivalent)):
        if not equivalent:
            continue
        for column in range(per_anchor):
            changed = rewire(graphs[index], (i, j), rng)
            if changed is not None:
                made.append((to_tensors({"graph": changed}), i, j))
                where.append((row, column))
    if not made:
        return columns
    batch = to_device(collate([item for item, _i, _j in made]), device)
    offsets, offset = [], 0
    for item, _i, _j in made:
        offsets.append(offset)
        offset += item["dev_x"].shape[0]
    pairs = torch.tensor([[i + off, j + off] for (_item, i, j), off in zip(made, offsets)], device=device)
    zn = projector(encoder(batch), pairs)
    rows = torch.tensor([row for row, _c in where], device=device)
    cols = torch.tensor([column for _r, column in where], device=device)
    values = (z1[rows] * zn).sum(dim=1) / tau
    return columns.index_put((rows, cols), values)
