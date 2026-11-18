#!/usr/bin/env python3
"""Convert the downloaded Analog Canvas projects into schematic files.

Each project file of a source is joined with the SPICE export of the same entry
and written as one schematic file (docs/FORMAT.md, section 2).

Input  (default --data data/analog_canvas, written by scripts/fetch_analog_canvas.py)
    <data>/<source>/netlists_spice.jsonl
    <data>/<source>/projects/<id>.json
Output (default --out data/schematics)
    <out>/<source>/<id>.json

The script prints one summary line:

    analoggenie: converted 122 of 122 projects, 163 cells, 163 valid, 163 consistent

A cell is valid when it obeys the rules of the format and matches its netlist cell.
It is consistent when its drawing shows exactly the nets of its `net` fields.
A project that cannot be converted, and each cell that is not valid or not
consistent, is reported on standard error. The exit status is 1 in that case.

Examples
--------
python scripts/convert_analog_canvas.py
python scripts/convert_analog_canvas.py --source analoggenie --out data/schematics

Only the standard library is used.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.analog_canvas import convert_project, load_gallery_project  # noqa: E402
from schemgen.circuit import Netlist  # noqa: E402
from schemgen.connectivity import check_consistency, derive_nets  # noqa: E402
from schemgen.schematic import Schematic, save_schematic, validate_drawing  # noqa: E402
from schemgen.spice import read_spice  # noqa: E402


def read_netlists(path: Path) -> dict[str, str]:
    """Gallery id -> SPICE text, from a file with one JSON record per line."""
    with path.open(encoding="utf-8") as file:
        records = [json.loads(line) for line in file if line.strip()]
    return {record["id"]: record["netlist"] for record in records}


def natural_key(path: Path) -> list:
    """Sort key that puts ag-4 before ag-100."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", path.stem)]


def convert_file(path: Path, netlists: dict[str, str]) -> tuple[Schematic, Netlist]:
    """Convert one project file. Raises ValueError with the reason if that is not possible."""
    if path.stem not in netlists:
        raise ValueError(f"{path.stem}: the entry has no SPICE export")
    netlist = read_spice(netlists[path.stem])
    return convert_project(load_gallery_project(path), netlist, path.stem), netlist


def check_cells(schematic: Schematic, netlist: Netlist) -> tuple[int, int]:
    """Count the valid and the consistent cells of a schematic. Problems go to standard error."""
    valid = consistent = 0
    for name, drawing in schematic.cells.items():
        invalid = validate_drawing(drawing, netlist.cells[name]) + derive_nets(drawing).errors
        problems = check_consistency(drawing)  # the same errors, and the nets that are open or shorted
        for message in dict.fromkeys(invalid + problems):
            print(f"{schematic.name} cell {name}: {message}", file=sys.stderr)
        valid += not invalid
        consistent += not problems
    return valid, consistent


def main() -> int:
    """Convert every project of one source. Returns the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=PROJECT_ROOT / "data" / "analog_canvas", help="downloaded gallery")
    parser.add_argument("--source", default="analoggenie", help="gallery source to convert")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "data" / "schematics", help="output folder")
    arguments = parser.parse_args()

    source_folder = arguments.data / arguments.source
    paths = sorted((source_folder / "projects").glob("*.json"), key=natural_key)
    if not paths:
        print(f"no project files in {source_folder / 'projects'}", file=sys.stderr)
        return 1
    netlists = read_netlists(source_folder / "netlists_spice.jsonl")
    out_folder = arguments.out / arguments.source
    out_folder.mkdir(parents=True, exist_ok=True)

    converted = cells = valid = consistent = 0
    for path in paths:
        try:
            schematic, netlist = convert_file(path, netlists)
        except ValueError as error:  # also SpiceSyntaxError, which does not name the entry
            print(f"{path.name} not converted: {error}", file=sys.stderr)
            continue
        save_schematic(schematic, out_folder / f"{path.stem}.json")
        file_valid, file_consistent = check_cells(schematic, netlist)
        converted += 1
        cells += len(schematic.cells)
        valid += file_valid
        consistent += file_consistent
    print(
        f"{arguments.source}: converted {converted} of {len(paths)} projects, "
        f"{cells} cells, {valid} valid, {consistent} consistent"
    )
    return 0 if converted == len(paths) and valid == cells and consistent == cells else 1


if __name__ == "__main__":
    sys.exit(main())
