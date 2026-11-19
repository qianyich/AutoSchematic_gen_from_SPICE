"""Supervised training and evaluation of the placement GNN (docs/GNN.md 5).

Loss: one cross-entropy per head, summed. Labels of -1 are left out.
"plain" averages over all labels as they come, with their class imbalance.
"balanced" weights each class by the inverse square root of its training frequency.
Model selection: the epoch with the best mean macro-F1 over the five heads on the validation set.
"""

from __future__ import annotations

import copy
import random
import time

import torch
import torch.nn.functional as F

from schemgen.gnn.data import collate, to_device, to_tensors
from schemgen.gnn.vocab import HEAD_CLASSES, HEADS


def set_seed(seed: int) -> None:
    random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def batches(items: list[dict], size: int, shuffle: bool, rng: random.Random | None = None):
    order = list(range(len(items)))
    if shuffle:
        (rng or random).shuffle(order)
    for start in range(0, len(order), size):
        yield collate([items[index] for index in order[start : start + size]])


def class_weights(items: list[dict], mode: str) -> dict:
    """Per head: None for "plain", else the inverse square root of the class frequency, mean 1."""
    if mode == "plain":
        return {head: None for head in HEADS}
    weights = {}
    for head in HEADS:
        values = torch.cat([item[head] for item in items])
        counts = torch.bincount(values[values >= 0], minlength=len(HEAD_CLASSES[head])).float()
        present = counts > 0
        weight = torch.zeros_like(counts)
        weight[present] = counts[present].rsqrt()
        weights[head] = weight / weight[present].mean()
    return weights


def loss_of(logits: dict, batch: dict, weights: dict) -> tuple[torch.Tensor, dict]:
    total, parts = 0.0, {}
    for head in HEADS:
        target = batch[head]
        if not bool((target >= 0).any()):
            continue
        weight = weights.get(head)
        loss = F.cross_entropy(logits[head], target, weight=None if weight is None else weight.to(target.device), ignore_index=-1)
        parts[head] = float(loss)
        total = total + loss
    return total, parts


def macro_f1(true: torch.Tensor, predicted: torch.Tensor, classes: int) -> tuple[float, float, list[float]]:
    """(macro-F1 over the classes that occur in `true`, accuracy, F1 of each class or nan)."""
    keep = true >= 0
    true, predicted = true[keep], predicted[keep]
    if true.numel() == 0:
        return float("nan"), float("nan"), []
    scores = []
    for value in range(classes):
        tp = int(((predicted == value) & (true == value)).sum())
        fp = int(((predicted == value) & (true != value)).sum())
        fn = int(((predicted != value) & (true == value)).sum())
        scores.append(float("nan") if tp + fn == 0 else 2 * tp / (2 * tp + fp + fn))
    present = [score for score in scores if score == score]
    return sum(present) / len(present), float((true == predicted).float().mean()), scores


@torch.no_grad()
def evaluate(model, items: list[dict], device: torch.device, size: int = 64) -> dict:
    """Macro-F1, accuracy and per-class F1 of each head, and their mean macro-F1."""
    model.eval()
    true = {head: [] for head in HEADS}
    predicted = {head: [] for head in HEADS}
    for batch in batches(items, size, shuffle=False):
        batch = to_device(batch, device)
        logits = model(batch)
        for head in HEADS:
            true[head].append(batch[head].cpu())
            predicted[head].append(logits[head].argmax(dim=1).cpu())
    result = {}
    for head in HEADS:
        f1, accuracy, per_class = macro_f1(torch.cat(true[head]), torch.cat(predicted[head]), len(HEAD_CLASSES[head]))
        result[head] = {
            "macro_f1": f1,
            "accuracy": accuracy,
            "per_class_f1": dict(zip(HEAD_CLASSES[head], per_class)),
        }
    scores = [result[head]["macro_f1"] for head in HEADS if result[head]["macro_f1"] == result[head]["macro_f1"]]
    result["mean_macro_f1"] = sum(scores) / len(scores)
    return result


def fit(
    model,
    train: list[dict],
    val: list[dict],
    device: torch.device,
    epochs: int = 60,
    lr: float = 1e-3,
    batch_size: int = 32,
    loss_mode: str = "plain",
    freeze_encoder: bool = False,
    seed: int = 0,
    log=print,
) -> tuple[object, list[dict]]:
    """Train and keep the epoch with the best validation mean macro-F1. Returns (best model, history)."""
    weights = class_weights(train, loss_mode)
    if freeze_encoder:
        for parameter in model.encoder.parameters():
            parameter.requires_grad_(False)
    parameters = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(parameters, lr=lr, weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, epochs)
    rng = random.Random(seed)
    best, best_score, history = None, -1.0, []
    for epoch in range(1, epochs + 1):
        model.train()
        if freeze_encoder:
            model.encoder.eval()  # no dropout in a frozen encoder
        start, running, steps = time.time(), 0.0, 0
        for batch in batches(train, batch_size, shuffle=True, rng=rng):
            batch = to_device(batch, device)
            loss, _parts = loss_of(model(batch), batch, weights)
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(parameters, 5.0)
            optimizer.step()
            running += float(loss)
            steps += 1
        schedule.step()
        scores = evaluate(model, val, device)
        row = {"epoch": epoch, "loss": running / max(1, steps), "val_mean_macro_f1": scores["mean_macro_f1"]}
        row.update({f"val_{head}": scores[head]["macro_f1"] for head in HEADS})
        history.append(row)
        if scores["mean_macro_f1"] > best_score:
            best_score, best = scores["mean_macro_f1"], copy.deepcopy(model.state_dict())
        log(
            f"epoch {epoch:3d}  loss {row['loss']:.4f}  val mean macro-F1 {row['val_mean_macro_f1']:.4f}  "
            + "  ".join(f"{head} {row['val_' + head]:.3f}" for head in HEADS)
            + f"  ({time.time() - start:.1f}s)"
        )
    model.load_state_dict(best)
    return model, history


def prepare(records: list[dict]) -> list[dict]:
    return [to_tensors(record) for record in records]


@torch.no_grad()
def predict(model, records: list[dict], device: torch.device) -> list[dict]:
    """Class probabilities of every head for each record, keyed by device names (docs/GNN.md 6)."""
    model.eval()
    results = []
    for record in records:
        batch = to_device(collate([to_tensors(record)]), device)
        logits = model(batch)
        probs = {head: torch.softmax(logits[head], dim=1).cpu().tolist() for head in HEADS}
        results.append(
            {
                "id": record["id"],
                "devices": record["graph"]["devices"],
                "pairs": batch["pairs"].cpu().tolist(),
                "classes": {head: list(HEAD_CLASSES[head]) for head in HEADS},
                "probs": probs,
            }
        )
    return results
