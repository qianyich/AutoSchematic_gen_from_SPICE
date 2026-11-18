#!/usr/bin/env python3
"""Score schematic files against the references of the AMSchem Core40 benchmark.

This is the command line of docs/METRICS.md, section 7. For each case of the unpacked
benchmark it reads the netlist, converts the reference drawing, and scores the file
`<case>.json` of DIR against it. A case without a file scores as an invalid drawing.
The `name` field of `<case>.json` must be `<case>`.

It writes one CSV row per case with the columns

    case, tier, devices, valid, problems, crossings, reference_crossings, bends,
    reference_bends, unrelated_hits, s_cross, s_bend, s_rel, s_orient

and prints the means per tier in the layout of Table II of the AMSchem paper. For the
references scored against themselves (convert_core40.py into DIR) it prints

                    Easy  Medium    Hard     All
    cases             13      20       7      40
    valid (%)      100.0    90.0    42.9    85.0
    s_cross       1.0000  0.9000  0.4286  0.8500
    ...

In the CSV file a boolean is True or False, None is an empty field, and each line ends in "\\n".
The problems of each case go to standard error. A file that cannot be read counts as no
drawing, and the exit status is then 1. A case of the benchmark whose netlist or reference
cannot be read stops the script before anything is written, because the means of a partial
benchmark are not those of the paper.

Example
-------
python scripts/evaluate_core40.py --bench data/amschem/core40 \\
    --schematics data/schematics/core40-amschem --out data/results/core40_amschem.csv

Only the standard library is used.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.agreement import ORIENTATION_METHODS, ROW_KEYS, SCORE_KEYS, TIERS, score_case, summarize  # noqa: E402
from schemgen.core40 import list_cases  # noqa: E402
from schemgen.schematic import Schematic, load_schematic  # noqa: E402


def read_output(path: Path, case: str) -> Schematic | None:
    """The schematic file of a case, or None when there is no file.

    Raises OSError or ValueError for a file that cannot be read, and ValueError when its
    `name` field is not the case id.
    """
    if not path.is_file():
        return None
    try:
        schematic = load_schematic(path)
    except RecursionError:
        raise ValueError("the JSON is nested too deeply") from None
    if schematic.name != case:
        raise ValueError(f"its name field is {schematic.name!r}, not {case!r}")
    return schematic


def table(summary: dict[str, dict[str, float | int]]) -> str:
    """The means per tier as a text table: one row per value, one column per tier."""
    names = [name for name in (*TIERS, "All") if name in summary]
    lines = ["".ljust(12) + "".join(name.rjust(8) for name in names)]
    lines.append("cases".ljust(12) + "".join(f"{summary[name]['cases']:8d}" for name in names))
    lines.append("valid (%)".ljust(12) + "".join(f"{summary[name]['valid']:8.1f}" for name in names))
    for key in SCORE_KEYS:
        lines.append(key.ljust(12) + "".join(f"{summary[name][key]:8.4f}" for name in names))
    return "\n".join(lines)


def main() -> int:
    """Score every case. Returns the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--bench", type=Path, required=True, metavar="DIR", help="the unpacked benchmark, which holds cases/")
    parser.add_argument("--schematics", type=Path, required=True, metavar="DIR", help="folder of <case>.json files")
    parser.add_argument("--out", type=Path, required=True, metavar="CSV", help="the CSV file to write")
    parser.add_argument(
        "--orientation", choices=ORIENTATION_METHODS, default="pins",
        help="compare orientations by pin points (default) or by the rotation and mirror fields",
    )
    arguments = parser.parse_args()

    if not arguments.schematics.is_dir():
        print(f"{arguments.schematics} is not a folder", file=sys.stderr)
        return 1
    try:
        cases = list_cases(arguments.bench)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    benchmark = []
    for case in cases:
        try:
            netlist = case.netlist()
            benchmark.append((case, netlist, case.drawing(netlist)))
        except (OSError, ValueError) as error:
            print(f"{case.name} not scored: {error}", file=sys.stderr)
            return 1
    rows, unread = [], 0
    for case, netlist, reference in benchmark:
        try:
            output = read_output(arguments.schematics / f"{case.name}.json", case.name)
        except (OSError, ValueError) as error:
            print(f"{case.name}.json not read: {error}", file=sys.stderr)
            output, unread = None, unread + 1
        row, problems = score_case(output, reference, netlist, case.name, arguments.orientation)
        for message in problems:
            print(f"{case.name}: {message}", file=sys.stderr)
        rows.append(row)
    arguments.out.parent.mkdir(parents=True, exist_ok=True)
    with arguments.out.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(ROW_KEYS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(table(summarize(rows)))
    return 1 if unread else 0


if __name__ == "__main__":
    sys.exit(main())
