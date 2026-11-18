#!/usr/bin/env python3
"""Convert the GeometryIR drawings of the AMSchem Core40 benchmark into schematic files.

This is the conversion of docs/FORMAT.md, section 2.6. For each case of the unpacked
benchmark it reads the netlist `netlist.scs` and one GeometryIR drawing, and writes
`<case>.json` in the format of FORMAT section 2. By default the drawing is the reference
`ground_truth.geometry.ir.json` of the benchmark itself. `--drawings` and `--file` select
other drawings with the same layout, for example the published outputs of AMSchem.

Each converted file is checked as `check_schematic` checks it. The script prints one summary
line, for example

    40 drawings converted, 40 valid, 35 consistent

The problems of each drawing go to standard error. A case that cannot be converted is
reported and skipped, and the exit status is then 1.

Examples
--------
python scripts/convert_core40.py --bench data/amschem/core40 --out data/schematics/core40

python scripts/convert_core40.py --bench data/amschem/core40 \\
    --drawings data/amschem/core40-amschem --file prediction.geometry.ir.json \\
    --out data/schematics/core40-amschem

Only the standard library is used.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))  # run without installation

from schemgen.connectivity import check_schematic  # noqa: E402
from schemgen.core40 import REFERENCE_FILE, list_cases  # noqa: E402
from schemgen.schematic import save_schematic  # noqa: E402


def main() -> int:
    """Convert every case. Returns the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--bench", type=Path, required=True, metavar="DIR", help="the unpacked benchmark, which holds cases/")
    parser.add_argument("--drawings", type=Path, metavar="DIR", help="another folder with cases/ (default: the benchmark)")
    parser.add_argument("--file", default=REFERENCE_FILE, help=f"file name of the drawing in each case folder (default: {REFERENCE_FILE})")
    parser.add_argument("--out", type=Path, required=True, metavar="DIR", help="folder for the <case>.json files")
    arguments = parser.parse_args()

    try:
        cases = list_cases(arguments.bench)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    arguments.out.mkdir(parents=True, exist_ok=True)
    converted = valid = consistent = failed = 0
    for case in cases:
        try:
            netlist = case.netlist()
            schematic = case.drawing(netlist, arguments.drawings, arguments.file)
        except (OSError, ValueError) as error:
            print(f"{case.name} not converted: {error}", file=sys.stderr)
            failed += 1
            continue
        save_schematic(schematic, arguments.out / f"{case.name}.json")
        errors, inconsistencies = check_schematic(schematic, netlist)
        for message in errors + inconsistencies:
            print(f"{case.name}: {message}", file=sys.stderr)
        converted += 1
        valid += not errors
        consistent += not errors and not inconsistencies
    summary = f"{converted} drawings converted, {valid} valid, {consistent} consistent"
    if failed:
        summary += f", {failed} not converted"
    print(summary)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
