#!/usr/bin/env python3
"""Build the GNN dataset: the graph and the placement labels of each drawn cell (docs/GNN.md 3).

Input
    --gallery    folder of converted gallery drawings, <id>.json (scripts/convert_analog_canvas.py)
    --netlists   the gallery netlists_spice.jsonl of the same entries
    --bench      the unpacked AMSchem Core40 benchmark
Output (--out, default data/gnn)
    train.jsonl, val.jsonl   gallery cells, split 90/10 by graph, so that one circuit never sits in both
    test_core40.jsonl        the top cell of each Core40 case, labelled from its reference drawing
    meta.json                vocabularies, counts, the label balance and the removed duplicates

Each line is one record: {"id", "source", "graph", "labels", "hash"} and, for Core40, "family" and "tier".
A gallery cell whose graph is isomorphic to a Core40 circuit is left out, so the test set stays unseen.

Example
-------
python scripts/build_gnn_dataset.py --gallery data/schematics/analoggenie \
    --netlists data/analog_canvas/analoggenie/netlists_spice.jsonl --bench data/amschem/core40
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.connectivity import check_schematic  # noqa: E402
from schemgen.core40 import list_cases  # noqa: E402
from schemgen.evaluate import read_netlists  # noqa: E402
from schemgen.gnn.vocab import HEAD_CLASSES, HEADS, KINDS, ROLES  # noqa: E402
from schemgen.gnn_data import circuit_graph, drawing_labels, graph_hash, same_graph  # noqa: E402
from schemgen.schematic import load_schematic  # noqa: E402

TIERS = ((9, "Easy"), (19, "Medium"))  # Core40 tiers by device count; 20 or more is Hard


def tier(devices: int) -> str:
    return next((name for limit, name in TIERS if devices <= limit), "Hard")


def gallery_records(folder: Path, netlist_path: Path) -> tuple[list[dict], list[str]]:
    """The records of every drawn cell, and the files skipped because their drawing is not correct."""
    files = sorted(folder.glob("*.json"))
    netlists = read_netlists(netlist_path, [file.stem for file in files])
    records, skipped = [], []
    for file in files:
        schematic = load_schematic(file)
        netlist = netlists.get(schematic.name)
        if netlist is None:
            print(f"{file.name}: no netlist, skipped", file=sys.stderr)
            skipped.append(file.stem)
            continue
        errors, inconsistencies = check_schematic(schematic, netlist)
        if errors or inconsistencies:
            skipped.append(file.stem)  # labels must come from a correct drawing
            continue
        for cell_name, drawing in schematic.cells.items():
            cell = netlist.cells[cell_name]
            if len(cell.devices) < 2:
                continue
            graph = circuit_graph(cell)
            records.append(
                {
                    "id": f"{schematic.name}:{cell_name}",
                    "source": "analoggenie",
                    "graph": graph,
                    "labels": drawing_labels(graph, drawing),
                    "hash": graph_hash(graph),
                }
            )
    return records, skipped


def core40_records(bench: Path) -> list[dict]:
    records = []
    for case in list_cases(bench):
        netlist = case.netlist()
        reference = case.drawing(netlist)
        cell = netlist.top_cell
        graph = circuit_graph(cell)
        records.append(
            {
                "id": case.name,
                "source": "core40",
                "family": case.family,
                "tier": tier(len(cell.devices)),
                "graph": graph,
                "labels": drawing_labels(graph, reference.cells[cell.name]),
                "hash": graph_hash(graph),
            }
        )
    return records


def remove_test_circuits(gallery: list[dict], test: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split the gallery into the cells kept and the cells isomorphic to a test circuit."""
    by_hash = defaultdict(list)
    for record in test:
        by_hash[record["hash"]].append(record)
    kept, removed = [], []
    for record in gallery:
        twins = [t for t in by_hash.get(record["hash"], []) if same_graph(record["graph"], t["graph"])]
        if twins:
            removed.append({"gallery": record["id"], "core40": [t["id"] for t in twins]})
        else:
            kept.append(record)
    return kept, removed


def split_by_graph(records: list[dict], share: float, seed: int) -> tuple[list[dict], list[dict]]:
    """Put a share of the distinct graphs into the second list. Copies of one graph stay together."""
    hashes = sorted({record["hash"] for record in records})
    random.Random(seed).shuffle(hashes)
    held_out = set(hashes[: max(1, round(share * len(hashes)))])
    first = [r for r in records if r["hash"] not in held_out]
    second = [r for r in records if r["hash"] in held_out]
    return first, second


def balance(records: list[dict]) -> dict:
    """Label counts per head, so that the class balance is on record."""
    counts = {}
    for head in HEADS:
        key = "orient" if head == "orient" else head
        counter = Counter(value for record in records for value in record["labels"][key] if value >= 0)
        counts[head] = {HEAD_CLASSES[head][index]: count for index, count in sorted(counter.items())}
    return counts


def write_jsonl(path: Path, records: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gallery", type=Path, default=PROJECT_ROOT / "data" / "schematics" / "analoggenie")
    parser.add_argument(
        "--netlists", type=Path, default=PROJECT_ROOT / "data" / "analog_canvas" / "analoggenie" / "netlists_spice.jsonl"
    )
    parser.add_argument("--bench", type=Path, default=PROJECT_ROOT / "data" / "amschem" / "core40")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "data" / "gnn")
    parser.add_argument("--val-share", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    test = core40_records(args.bench)
    gallery, skipped = gallery_records(args.gallery, args.netlists)
    kept, removed = remove_test_circuits(gallery, test)
    train, val = split_by_graph(kept, args.val_share, args.seed)

    args.out.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.out / "train.jsonl", train)
    write_jsonl(args.out / "val.jsonl", val)
    write_jsonl(args.out / "test_core40.jsonl", test)
    meta = {
        "kinds": KINDS,
        "roles": ROLES,
        "heads": {head: HEAD_CLASSES[head] for head in HEADS},
        "counts": {
            "train": len(train),
            "val": len(val),
            "test_core40": len(test),
            "removed_as_core40": len(removed),
            "skipped_files": len(skipped),
        },
        "devices": {
            name: sum(len(r["graph"]["devices"]) for r in part) for name, part in (("train", train), ("val", val), ("test", test))
        },
        "balance": {"train": balance(train), "val": balance(val), "test_core40": balance(test)},
        "removed": removed,
        "skipped": skipped,
        "seed": args.seed,
    }
    (args.out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"train {len(train)} cells, val {len(val)} cells, test {len(test)} cases; "
        f"{len(skipped)} gallery files skipped (no netlist or not a correct drawing); "
        f"{len(removed)} gallery cells removed as copies of a Core40 circuit"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
