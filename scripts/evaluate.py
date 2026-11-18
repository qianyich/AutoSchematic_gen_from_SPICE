#!/usr/bin/env python3
"""Evaluate schematic files: check each drawing against its netlist and measure its layout.

This is the command line of docs/METRICS.md, section 4. For each `<name>.json` in DIR it
reads the netlist `<name>` from PATH, a gallery `netlists_spice.jsonl` file or a folder of
`<name>.sp` files, and writes one CSV row per drawn cell with the columns

    name, cell, valid, consistent, same_circuit, problems, then the metrics of section 3

The `name` field of `<name>.json` must be `<name>`: it names the rows. In the CSV file a
boolean is True or False, None is an empty field, and each line ends in "\\n".

It prints one summary line, for example

    163 drawings, 163 valid, 163 consistent, 163 same circuit

The problems of each drawing go to standard error. A file that cannot be read is skipped,
and the summary line counts it ("..., 2 files not read"). The exit status is 1 when a file
cannot be read: the netlists, a schematic file, or the netlist of a schematic file. A
netlists file that cannot be read stops the script before any row is written.

Example
-------
python scripts/evaluate.py --schematics data/schematics/analoggenie \\
    --netlists data/analog_canvas/analoggenie/netlists_spice.jsonl \\
    --out data/results/analoggenie_gallery.csv

Only the standard library is used.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.evaluate import CellResult, columns, evaluate_cells, read_netlist_texts  # noqa: E402
from schemgen.schematic import load_schematic  # noqa: E402
from schemgen.spice import SpiceSyntaxError, read_spice  # noqa: E402


def natural_key(path: Path) -> list:
    """Sort key that puts ag-4 before ag-100."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", path.stem)]


def path_problems(schematics: Path, netlists: Path, out: Path) -> list[str]:
    """Plain messages for the paths that cannot work, found before the evaluation starts."""
    problems = []
    if not schematics.is_dir():
        problems.append(f"{schematics} is not a folder")
    if netlists.is_file() and netlists.suffix != ".jsonl":
        problems.append(f"{netlists} is neither a gallery .jsonl file nor a folder of .sp files")
    if out.is_dir():
        problems.append(f"{out} is a folder, not a CSV file")
    return problems


def evaluate_file(path: Path, netlists: dict[str, str], source: Path) -> list[CellResult]:
    """Evaluate one schematic file `<name>.json` against the netlist `<name>` read from `source`.

    Raises OSError or ValueError if it or its netlist cannot be read, and ValueError if its
    `name` field is not `<name>`.
    """
    schematic = load_schematic(path)
    if schematic.name != path.stem:
        raise ValueError(f"its name field is {schematic.name!r}, not {path.stem!r}")
    if path.stem not in netlists:
        raise ValueError(f"there is no netlist named {path.stem!r}")
    try:
        netlist = read_spice(netlists[path.stem])
    except SpiceSyntaxError as error:
        where = source / f"{path.stem}.sp" if source.is_dir() else f"{path.stem!r} of {source}"
        raise ValueError(f"netlist {where}: {error}") from None
    return evaluate_cells(schematic, netlist)


def write_rows(path: Path, rows: list[dict]) -> None:
    """Write the rows as CSV with the columns of `columns`. None becomes an empty field. Lines end in "\\n"."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    """Evaluate every schematic file of a folder. Returns the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--schematics", type=Path, required=True, metavar="DIR", help="folder of <name>.json files")
    parser.add_argument("--netlists", type=Path, required=True, metavar="PATH", help="netlists_spice.jsonl or a folder of <name>.sp")
    parser.add_argument("--out", type=Path, required=True, metavar="CSV", help="the CSV file to write")
    arguments = parser.parse_args()

    problems = path_problems(arguments.schematics, arguments.netlists, arguments.out)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    paths = sorted(arguments.schematics.glob("*.json"), key=natural_key)
    if not paths:
        print(f"no schematic files in {arguments.schematics}", file=sys.stderr)
        return 1
    try:
        netlists = read_netlist_texts(arguments.netlists)
    except (OSError, ValueError) as error:
        print(f"{arguments.netlists} not read: {error}", file=sys.stderr)
        return 1

    rows, unread = [], 0
    for path in paths:
        try:
            results = evaluate_file(path, netlists, arguments.netlists)
        except (OSError, ValueError) as error:
            print(f"{path.name} not read: {error}", file=sys.stderr)
            unread += 1
            continue
        for message in dict.fromkeys(message for result in results for message in result.messages):
            print(f"{path.stem}: {message}", file=sys.stderr)  # an error of the whole file is in every row: print it once
        rows += [result.row for result in results]
    write_rows(arguments.out, rows)

    counts = [sum(bool(row[key]) for row in rows) for key in ("valid", "consistent", "same_circuit")]
    summary = f"{len(rows)} drawings, {counts[0]} valid, {counts[1]} consistent, {counts[2]} same circuit"
    if unread:
        summary += f", {unread} {'file' if unread == 1 else 'files'} not read"
    print(summary)
    return 1 if unread else 0


if __name__ == "__main__":
    sys.exit(main())
