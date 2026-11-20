#!/usr/bin/env python3
"""Generate and evaluate grid versus layered T3 baselines with the shared scorer.

Writes drawings, the existing evaluation CSV/JSON, and comparison.json including
labels (which evaluate_gnn_core40.py does not currently report). Requires Core40
and its GNN reference records; does not download data or run training.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from schemgen.core40 import REFERENCE_FILE, list_cases  # noqa: E402
from schemgen.agreement import check_validity  # noqa: E402
from schemgen.compare import compare_cells, extract_cell  # noqa: E402
from schemgen.connectivity import check_schematic  # noqa: E402
from schemgen.metrics import count_overlaps, layout_metrics  # noqa: E402
from schemgen.schematic import load_schematic  # noqa: E402


def audit_schematic(schematic, netlist) -> dict:
    """Independently verify terminal fields and geometry-derived connectivity."""
    drawing = schematic.cells[netlist.top]
    errors, inconsistencies = check_schematic(schematic, netlist)
    expected = [(d.name, d.kind, list(d.pins.items())) for d in netlist.top_cell.devices]
    actual = [(d.name, d.kind, [(p.name, p.net) for p in d.pins]) for d in drawing.devices]
    differences = compare_cells(extract_cell(drawing), netlist.top_cell)
    return {
        "validity_problems": check_validity(schematic, netlist),
        "format_errors": errors,
        "connectivity_inconsistencies": inconsistencies,
        "terminals_preserved": actual == expected,
        "extraction_differences": differences,
        "component_overlaps": count_overlaps([d.box for d in drawing.devices]),
        "labels": len(drawing.labels),
        "layout_metrics": layout_metrics(drawing),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bench", type=Path, default=PROJECT_ROOT / "data/amschem/core40")
    parser.add_argument("--records", type=Path, default=PROJECT_ROOT / "data/gnn/test_core40.jsonl")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "data/results/t3")
    args = parser.parse_args()
    try:
        cases = list_cases(args.bench)
    except ValueError as error:
        parser.error(str(error))
    if len(cases) != 40:
        parser.error(f"expected all 40 Core40 cases, found {len(cases)}")
    if not args.records.is_file():
        parser.error(f"missing reference records: {args.records}")
    for case in cases:
        if not (case.folder / REFERENCE_FILE).is_file():
            parser.error(f"missing reference drawing for {case.name}")

    comparison, audits = {}, {}
    for mode in ("grid", "layered"):
        drawings = args.out / "schematics" / mode
        subprocess.run([
            sys.executable, str(PROJECT_ROOT / "scripts/generate_core40.py"),
            "--bench", str(args.bench), "--mode", mode, "--out", str(drawings),
        ], check=True)
        summary = args.out / f"{mode}.json"
        subprocess.run([
            sys.executable, str(PROJECT_ROOT / "scripts/evaluate_gnn_core40.py"),
            "--bench", str(args.bench), "--records", str(args.records),
            "--schematics", str(drawings), "--out", str(args.out / f"{mode}.csv"),
            "--summary", str(summary),
        ], check=True)
        values = dict(json.loads(summary.read_text(encoding="utf-8"))["All"])
        labels, lengths = [], []
        audits[mode] = {}
        for case in cases:
            schematic = load_schematic(drawings / f"{case.name}.json")
            drawing = schematic.cells[schematic.top]
            labels.append(len(drawing.labels))
            lengths.append(layout_metrics(drawing)["wirelength"])
            audits[mode][case.name] = audit_schematic(schematic, case.netlist())
        values.update(cases=len(cases), labels=statistics.fmean(labels), wirelength=statistics.fmean(lengths))
        checked = list(audits[mode].values())
        values.update(
            connectivity_consistent=sum(not a["format_errors"] and not a["connectivity_inconsistencies"] for a in checked),
            terminals_preserved=sum(a["terminals_preserved"] for a in checked),
            same_circuit=sum(not a["extraction_differences"] for a in checked),
            component_overlap_pairs=sum(a["component_overlaps"] for a in checked),
        )
        comparison[mode] = values
    comparison["layered_minus_grid"] = {
        key: comparison["layered"][key] - value
        for key, value in comparison["grid"].items()
        if isinstance(value, (int, float)) and isinstance(comparison["layered"].get(key), (int, float))
    }
    destination = args.out / "comparison.json"
    destination.write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    (args.out / "audit.json").write_text(json.dumps(audits, indent=2) + "\n", encoding="utf-8")
    inputs = [args.records, *[case.folder / name for case in cases for name in ("netlist.scs", REFERENCE_FILE)]]
    provenance = {
        "dataset_source": "https://www.amschem.com/benchmark/core40/AMSchem-core40-dataset.zip",
        "reference_records": "scripts/build_gnn_dataset.py:core40_records and write_jsonl",
        "inputs_sha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs},
        "implementation_sha256": {
            str(path.relative_to(PROJECT_ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in [PROJECT_ROOT / name for name in (
                "src/schemgen/layered_layout.py", "src/schemgen/simple_layout.py",
                "scripts/generate_core40.py", "scripts/evaluate_gnn_core40.py",
                "scripts/benchmark_t3_core40.py",
            )]
        },
    }
    (args.out / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    print(f"comparison including mean labels: {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
