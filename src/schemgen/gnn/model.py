"""The placement GNN: a message-passing encoder on the device-net graph and five heads (docs/GNN.md 4).

The encoder passes messages from devices to nets and back. Each message carries the role of
its pin, so the gate and the drain of a MOS send different messages to the same net.
Plain PyTorch only: the sums over neighbours are index_add_ calls, so PyG is not needed.
"""

from __future__ import annotations

import torch
from torch import nn

from schemgen.gnn.data import DEVICE_FEATURES, NET_FEATURES, PAIR_FEATURES
from schemgen.gnn.vocab import HEAD_CLASSES, ROLES


def scatter_mean(values: torch.Tensor, index: torch.Tensor, size: int) -> torch.Tensor:
    """Mean of the rows of `values` with the same `index`. Rows of an index with no value are 0."""
    total = values.new_zeros((size, values.shape[1])).index_add_(0, index, values)
    count = torch.bincount(index, minlength=size).clamp(min=1).unsqueeze(1).to(values.dtype)
    return total / count


def mlp(inputs: int, hidden: int, outputs: int, dropout: float = 0.0) -> nn.Sequential:
    return nn.Sequential(nn.Linear(inputs, hidden), nn.ReLU(), nn.Dropout(dropout), nn.Linear(hidden, outputs))


class BipartiteLayer(nn.Module):
    """Devices to nets, then nets to devices. Residual updates with layer norm."""

    def __init__(self, hidden: int, dropout: float):
        super().__init__()
        self.to_net = mlp(2 * hidden, hidden, hidden, dropout)
        self.net_update = mlp(2 * hidden, hidden, hidden, dropout)
        self.to_device = mlp(2 * hidden, hidden, hidden, dropout)
        self.device_update = mlp(2 * hidden, hidden, hidden, dropout)
        self.net_norm = nn.LayerNorm(hidden)
        self.device_norm = nn.LayerNorm(hidden)

    def forward(self, h_dev, h_net, pin_dev, pin_net, role):
        message = self.to_net(torch.cat([h_dev[pin_dev], role], dim=1))
        gathered = scatter_mean(message, pin_net, h_net.shape[0])
        h_net = self.net_norm(h_net + self.net_update(torch.cat([h_net, gathered], dim=1)))
        message = self.to_device(torch.cat([h_net[pin_net], role], dim=1))
        gathered = scatter_mean(message, pin_dev, h_dev.shape[0])
        h_dev = self.device_norm(h_dev + self.device_update(torch.cat([h_dev, gathered], dim=1)))
        return h_dev, h_net


class Encoder(nn.Module):
    """Device embeddings: what each device does in its circuit. Output: one row per device."""

    def __init__(self, hidden: int = 128, layers: int = 4, dropout: float = 0.1):
        super().__init__()
        self.device_in = mlp(DEVICE_FEATURES, hidden, hidden)
        self.net_in = mlp(NET_FEATURES, hidden, hidden)
        self.role = nn.Embedding(len(ROLES), hidden)
        self.layers = nn.ModuleList(BipartiteLayer(hidden, dropout) for _ in range(layers))
        self.context = mlp(2 * hidden, hidden, hidden)  # each device also sees the mean of its graph
        self.norm = nn.LayerNorm(hidden)

    def forward(self, batch: dict) -> torch.Tensor:
        h_dev, h_net = self.device_in(batch["dev_x"]), self.net_in(batch["net_x"])
        role = self.role(batch["pin_role"])
        for layer in self.layers:
            h_dev, h_net = layer(h_dev, h_net, batch["pin_dev"], batch["pin_net"], role)
        graph = scatter_mean(h_dev, batch["dev_graph"], batch["num_graphs"])
        return self.norm(h_dev + self.context(torch.cat([h_dev, graph[batch["dev_graph"]]], dim=1)))


def pair_input(h: torch.Tensor, pairs: torch.Tensor, pair_x: torch.Tensor) -> torch.Tensor:
    """The input of the pair heads. h_j - h_i keeps the order of the pair, for left and right."""
    a, b = h[pairs[:, 0]], h[pairs[:, 1]]
    return torch.cat([a + b, (a - b).abs(), a * b, b - a, pair_x], dim=1)


class Heads(nn.Module):
    """orient per device; rel, h3, v3 and sym per pair."""

    def __init__(self, hidden: int = 128, dropout: float = 0.1):
        super().__init__()
        self.orient = mlp(hidden, hidden, len(HEAD_CLASSES["orient"]), dropout)
        self.pair = mlp(4 * hidden + PAIR_FEATURES, hidden, hidden, dropout)
        self.pair_heads = nn.ModuleDict(
            {head: nn.Linear(hidden, len(HEAD_CLASSES[head])) for head in ("rel", "h3", "v3", "sym")}
        )

    def forward(self, h: torch.Tensor, batch: dict) -> dict:
        shared = torch.relu(self.pair(pair_input(h, batch["pairs"], batch["pair_x"])))
        logits = {head: layer(shared) for head, layer in self.pair_heads.items()}
        logits["orient"] = self.orient(h)
        return logits


class PlacementGNN(nn.Module):
    def __init__(self, hidden: int = 128, layers: int = 4, dropout: float = 0.1):
        super().__init__()
        self.config = {"hidden": hidden, "layers": layers, "dropout": dropout}
        self.encoder = Encoder(hidden, layers, dropout)
        self.heads = Heads(hidden, dropout)

    def forward(self, batch: dict) -> dict:
        return self.heads(self.encoder(batch), batch)
