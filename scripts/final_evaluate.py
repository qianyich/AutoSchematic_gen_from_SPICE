#!/usr/bin/env python3
"""Compare the GNN pipeline with the grid and layered layouts on the cases of a dataset manifest.

The GNN predictions come from a file, so no model runs here. --synthetic-demo evaluates three
small generated circuits instead.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from schemgen.final_evaluation import EvaluationCase, digest, evaluate_cases, object_digest


def synthetic_cases():
    """Generated fixtures, not benchmark records; no model forward."""
    from schemgen.circuit import Cell, Device, Netlist
    from schemgen.final_evaluation import place, route
    from schemgen.gnn_data import circuit_graph, drawing_labels
    from schemgen.router import RouterOptions
    from schemgen.simple_layout import one_hot_prediction
    from schemgen.solver import SolverOptions
    circuits = [
        [Device("R", "resistor", {"1": "VIN", "2": "OUT"})],
        [Device("U", "block", {"1": "OUT", "2": "VIN", "3": "VSS"}, model="opamp")],
        [Device("P", "pmos", dict(D="OUT", G="VIN", S="VDD", B="VDD")),
         Device("N", "nmos", dict(D="OUT", G="VIN", S="VSS", B="VSS"))],
    ]
    result = []
    for i, devices in enumerate(circuits):
        ports = list(dict.fromkeys(net for d in devices for net in d.pins.values()))
        cell = Cell("dut", ports, elements=devices)
        netlist = Netlist({"dut": cell}, "dut")
        positions, _ = place(cell, "grid", None, SolverOptions.from_config())
        reference = route(netlist, f"synthetic-{i}", "grid", positions, RouterOptions.from_config())
        record = dict(id=f"synthetic-{i}", graph=circuit_graph(cell),
                      labels=drawing_labels(circuit_graph(cell), reference.cells[cell.name]))
        result.append(EvaluationCase(record["id"], f"synthetic-family-{i}", "synthetic", netlist,
                                     reference, one_hot_prediction(record)))
    return result


def source_files(root):
    return sorted({p for base in ("src", "scripts", "configs", "constraints", "tests")
                   for p in (root/base).rglob("*") if p.is_file() and "__pycache__" not in p.parts
                   and p.suffix in (".py", ".json", ".txt", ".sh")}
                  | {root/"pyproject.toml"})


def git_state(root):
    """The current commit and whether tracked files differ from it. Both are None outside Git."""
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True,
                                       stderr=subprocess.DEVNULL).strip()
        changed = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"],
                                          cwd=root, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None, None
    return head, bool(changed)


def package_version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def load_cases(manifest, root):
    """Load the cases of a dataset manifest. Parse, conversion and per-record errors stay as case failures."""
    from schemgen.core40 import Case
    from schemgen.schematic import Schematic, schematic_from_json
    from schemgen.spice import read_spice
    from schemgen.gnn_data import circuit_graph
    def path(key):
        return root/manifest["inputs"][key]
    records_list = [json.loads(line) for line in path("records").read_text(encoding="utf-8").splitlines() if line.strip()]
    predictions_list = json.loads(path("predictions").read_text(encoding="utf-8"))
    records, predictions = {r["id"]: r for r in records_list}, {p["id"]: p for p in predictions_list}
    if len(records) != len(records_list) or len(predictions) != len(predictions_list):
        raise ValueError("duplicate record or prediction IDs")
    texts = {}
    if manifest["format"] == "analoggenie":
        texts = {r["id"]: r["netlist"] for r in map(json.loads, path("netlists").read_text(encoding="utf-8").splitlines())}
    result = []
    for item in manifest["cases"]:
        cid, netlist, reference, prediction, error = item["id"], None, None, None, None
        prediction_error = None
        try:
            if manifest["format"] == "analoggenie":
                entry, top = cid.split(":", 1)
                netlist = read_spice(texts[entry], top=top)
                with tarfile.open(path("references")) as archive:
                    full = schematic_from_json(json.loads(archive.extractfile(f"analoggenie/{entry}.json").read()))
                reference = Schematic(cid, full.source, top, {top: full.cells[top]})
            else:
                case = Case(item["benchmark_category"], cid, root/item["folder"])
                netlist = case.netlist()
                reference = case.drawing(netlist)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        try:
            if error:
                raise ValueError("input unavailable")
            graph = circuit_graph(netlist.top_cell)
            if graph != records[cid]["graph"]:
                raise ValueError("parsed graph differs from the record graph")
            prediction = predictions[cid]
            if prediction["devices"] != graph["devices"]:
                raise ValueError("cached prediction device-order mismatch")
            if prediction["classes"] != manifest["prediction_classes"]:
                raise ValueError("cached prediction class schema mismatch")
            n = len(graph["devices"])
            if prediction["pairs"] != [[i, j] for i in range(n) for j in range(i+1, n)]:
                raise ValueError("noncanonical prediction pair order")
            import math
            for head, classes in manifest["prediction_classes"].items():
                probabilities = prediction["probs"][head]
                if len(probabilities) != (n if head == "orient" else len(prediction["pairs"])):
                    raise ValueError(f"invalid {head} prediction length")
                if any(len(row) != len(classes) or any(not math.isfinite(v) or v < 0 or v > 1 for v in row)
                       or abs(sum(row)-1) > 1e-4 for row in probabilities):
                    raise ValueError(f"invalid {head} probabilities")
            # No target labels are passed to place() or route().
        except Exception as exc:
            prediction_error = f"{type(exc).__name__}: {exc}"
        fingerprints = {"record_sha256": object_digest(records[cid]) if cid in records else None,
                        "graph_sha256": object_digest(records[cid]["graph"]) if cid in records else None,
                        "prediction_sha256": object_digest(prediction) if prediction else None,
                        "netlist_sha256": object_digest(__import__('dataclasses').asdict(netlist)) if netlist else None}
        result.append(EvaluationCase(cid, item["family"], item["stratum"], netlist, reference,
                                     prediction, error, prediction_error, fingerprints))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path, help="dataset manifest with the cases and the input files")
    source.add_argument("--synthetic-demo", action="store_true", help="three generated circuits instead of a manifest")
    parser.add_argument("--records", type=Path, help="graph records (default: inputs.records of the manifest)")
    parser.add_argument("--predictions", type=Path, help="GNN predictions (default: inputs.predictions of the manifest)")
    parser.add_argument("--checkpoint", type=Path, help="checkpoint that made the predictions. Only its SHA-256 is recorded.")
    parser.add_argument("--config", type=Path, default=ROOT/"configs/layout.json")
    parser.add_argument("--out", type=Path, required=True, help="output folder. It must not exist yet.")
    args = parser.parse_args(argv)
    if args.synthetic_demo and (args.records or args.predictions or args.checkpoint):
        parser.error("--records, --predictions and --checkpoint need --manifest")
    if args.manifest:
        dataset = json.loads(args.manifest.read_text(encoding="utf-8"))
        for key in ("records", "predictions"):
            if getattr(args, key):
                dataset["inputs"][key] = str(getattr(args, key).resolve())
        cases = load_cases(dataset, ROOT)
        inputs = {key: ROOT/value for key, value in dataset["inputs"].items()}
        manifest = {"kind": "dataset", "dataset": dataset, "manifest_sha256": digest(args.manifest),
                    "input_sha256": {key: digest(p) if p.is_file() else None for key, p in inputs.items()},
                    "checkpoint_sha256": digest(args.checkpoint) if args.checkpoint else None}
    else:
        cases = synthetic_cases()
        manifest = {"kind": "synthetic demonstration only", "fixture": "synthetic_cases()",
                    "fixture_sha256": digest(Path(__file__)), "checkpoint": "not loaded; synthetic predictions"}
    from schemgen.router import RouterOptions
    from schemgen.solver import SolverOptions
    commit, changed = git_state(ROOT)
    manifest.update(git_commit=commit, git_tracked_changes=changed,
                    config_sha256=digest(args.config), source_sha256={p.relative_to(ROOT).as_posix(): digest(p) for p in source_files(ROOT)},
                    python=platform.python_version(), platform=platform.platform(),
                    versions={k: package_version(k) for k in ("ortools", "numpy", "torch", "networkx")})
    evaluate_cases(cases, args.out, SolverOptions.from_config(args.config), RouterOptions.from_config(args.config), manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
