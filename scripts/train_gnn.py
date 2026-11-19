#!/usr/bin/env python3
"""Train, pretrain and run the placement GNN (docs/GNN.md 5 and 6). Needs PyTorch.

Subcommands
-----------
supervised   train the encoder and the five heads on the labelled gallery cells
             --loss plain|balanced   --init CKPT (start from a pretrained encoder)   --freeze-encoder
pretrain     self-supervised InfoNCE pretraining of the encoder   --negatives generated|inbatch
predict      class probabilities for every record of a file (default: the Core40 test set)

Each run writes into --out: best.pt (weights and settings), metrics.json (validation and test
scores, history) and train.log. The data folder is the output of scripts/build_gnn_dataset.py.

Examples
--------
python scripts/train_gnn.py supervised --out runs/supervised_plain_s0 --loss plain --seed 0
python scripts/train_gnn.py pretrain --out runs/pretrain_generated_s0 --negatives generated --seed 0
python scripts/train_gnn.py supervised --out runs/frozen_plain_s0 --init runs/pretrain_generated_s0/best.pt --freeze-encoder
python scripts/train_gnn.py predict --ckpt runs/frozen_plain_s0/best.pt --out runs/frozen_plain_s0/pred_core40.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

import torch  # noqa: E402

from schemgen.gnn.contrastive import pretrain  # noqa: E402
from schemgen.gnn.data import load_records  # noqa: E402
from schemgen.gnn.model import PlacementGNN  # noqa: E402
from schemgen.gnn.train import evaluate, fit, predict, prepare, set_seed  # noqa: E402


def make_log(out: Path):
    file = (out / "train.log").open("a", encoding="utf-8")

    def log(message: str) -> None:
        print(message, flush=True)
        file.write(message + "\n")
        file.flush()

    return log


def load_model(path: Path, device: torch.device) -> PlacementGNN:
    saved = torch.load(path, map_location=device)
    model = PlacementGNN(**saved["config"]).to(device)
    model.load_state_dict(saved["state"], strict=False)
    return model


def save_model(model: PlacementGNN, path: Path, settings: dict) -> None:
    torch.save({"config": model.config, "state": model.state_dict(), "settings": settings}, path)


def run_supervised(args, device: torch.device) -> None:
    set_seed(args.seed)
    log = make_log(args.out)
    train = prepare(load_records(args.data / "train.jsonl"))
    val = prepare(load_records(args.data / "val.jsonl"))
    test = prepare(load_records(args.data / "test_core40.jsonl"))
    model = load_model(args.init, device) if args.init else PlacementGNN(args.hidden, args.layers, args.dropout).to(device)
    if args.init:
        model.heads = type(model.heads)(model.config["hidden"], model.config["dropout"]).to(device)  # new heads
    log(f"supervised: loss={args.loss} init={args.init} freeze_encoder={args.freeze_encoder} seed={args.seed}")
    model, history = fit(
        model, train, val, device, epochs=args.epochs, lr=args.lr, batch_size=args.batch_size,
        loss_mode=args.loss, freeze_encoder=args.freeze_encoder, seed=args.seed, log=log,
    )
    settings = {key: str(value) for key, value in vars(args).items()}
    save_model(model, args.out / "best.pt", settings)
    metrics = {"settings": settings, "val": evaluate(model, val, device), "test_core40": evaluate(model, test, device), "history": history}
    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n", encoding="utf-8")
    log(f"best val mean macro-F1 {metrics['val']['mean_macro_f1']:.4f}, Core40 mean macro-F1 {metrics['test_core40']['mean_macro_f1']:.4f}")


def run_pretrain(args, device: torch.device) -> None:
    set_seed(args.seed)
    log = make_log(args.out)
    records = load_records(args.data / "train.jsonl")
    model = PlacementGNN(args.hidden, args.layers, args.dropout).to(device)
    log(f"pretrain: negatives={args.negatives} seed={args.seed} graphs={len(records)}")
    history = pretrain(
        model.encoder, records, device, epochs=args.epochs, batch_size=args.batch_size,
        negatives=args.negatives, lr=args.lr, seed=args.seed, log=log,
    )
    settings = {key: str(value) for key, value in vars(args).items()}
    save_model(model, args.out / "best.pt", settings)
    (args.out / "metrics.json").write_text(json.dumps({"settings": settings, "history": history}, indent=1) + "\n", encoding="utf-8")


def run_predict(args, device: torch.device) -> None:
    model = load_model(args.ckpt, device)
    results = predict(model, load_records(args.records), device)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results) + "\n", encoding="utf-8")
    print(f"wrote {len(results)} predictions to {args.out}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["supervised", "pretrain", "predict"])
    parser.add_argument("--data", type=Path, default=PROJECT_ROOT / "data" / "gnn")
    parser.add_argument("--out", type=Path, required=True, help="run folder, or the output file of predict")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--epochs", type=int, default=None)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--hidden", type=int, default=128)
    parser.add_argument("--layers", type=int, default=4)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--loss", choices=["plain", "balanced"], default="plain")
    parser.add_argument("--init", type=Path, help="supervised: start from this checkpoint's encoder")
    parser.add_argument("--freeze-encoder", action="store_true", help="supervised: train only the heads")
    parser.add_argument("--negatives", choices=["generated", "inbatch"], default="generated")
    parser.add_argument("--ckpt", type=Path, help="predict: the model")
    parser.add_argument("--records", type=Path, help="predict: the records (default: <data>/test_core40.jsonl)")
    args = parser.parse_args()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if args.command == "predict":
        args.records = args.records or args.data / "test_core40.jsonl"
        run_predict(args, device)
        return 0
    args.epochs = args.epochs or (40 if args.command == "pretrain" else 60)
    args.out.mkdir(parents=True, exist_ok=True)
    run_supervised(args, device) if args.command == "supervised" else run_pretrain(args, device)
    return 0


if __name__ == "__main__":
    sys.exit(main())
