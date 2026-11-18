"""Evaluation of schematic files: docs/METRICS.md, section 4.

`evaluate_schematic` checks each drawn cell of a schematic file against its netlist and
measures its layout. It returns one row per drawn cell, with the keys of `columns`:

    name, cell, valid, consistent, same_circuit, problems, then the metrics of section 3

- valid: the drawing has no error (section 1).
- consistent: the rules of FORMAT 2.4 can be applied to the drawing, and they find no
  inconsistency (section 1). They need string names and net fields, integer points, and wires
  with two points or more (`check_drawing`). As in `check_schematic`, they are also applied to
  a drawing with another error, such as a box that misses a pin.
- same_circuit: the cell extracted from the drawing shows the circuit of the netlist cell
  (`compare_cells`, section 2). The extraction needs what the rules need.
- problems: the number of messages of these three checks.
- The metrics are computed only for a valid drawing. They are None otherwise.

`scripts/evaluate.py` runs this over a folder of schematic files. The netlists come from a
gallery `netlists_spice.jsonl` file or from a folder of `<name>.sp` files (`read_netlist_texts`).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from schemgen.circuit import Netlist
from schemgen.compare import compare_cells, extract_cell
from schemgen.connectivity import check_drawing
from schemgen.metrics import layout_metrics, metric_keys
from schemgen.schematic import Schematic, validate_schematic
from schemgen.spice import read_spice

ROW_KEYS = ("name", "cell", "valid", "consistent", "same_circuit", "problems")

Pairs = dict[str, list[tuple[str, str]]]  # cell name -> the symmetric pairs of its devices


@dataclass
class CellResult:
    """The evaluation of one drawn cell: its row, and the messages that `row["problems"]` counts."""

    row: dict[str, object]
    messages: list[str]


def columns(with_pairs: bool = False) -> list[str]:
    """The keys of a row, in order. `with_pairs` adds the symmetry metrics."""
    return [*ROW_KEYS, *metric_keys(with_pairs)]


def evaluate_schematic(schematic: Schematic, netlist: Netlist, pairs: Pairs | None = None) -> list[dict[str, object]]:
    """One row per drawn cell, in the order of the file. See `evaluate_cells`."""
    return [result.row for result in evaluate_cells(schematic, netlist, pairs)]


def evaluate_cells(schematic: Schematic, netlist: Netlist, pairs: Pairs | None = None) -> list[CellResult]:
    """Check and measure each drawn cell. Returns its row and its messages.

    `pairs` gives the symmetric pairs of each cell by cell name. When it is given, every row
    has `symmetry_offset` and `mirrored_pairs`. A cell without an entry has no pairs, so both are None.
    Raises ValueError for pairs of a cell that the netlist does not have, and for a pair that
    names no device of its drawing.
    An error of the whole file, such as a wrong `top`, is an error of each of its drawings.
    The other messages start with their cell, for example "cell 'dut': ", as in `check_schematic`.
    """
    unknown = [name for name in pairs or {} if name not in netlist.cells]
    if unknown:
        raise ValueError(f"pairs are given for the cell {unknown[0]!r}, which the netlist does not have")
    results = []
    for name, drawing in schematic.cells.items():
        alone = Schematic(schematic.name, schematic.source, schematic.top, {name: drawing})
        errors = validate_schematic(alone, netlist)  # FORMAT 2.1 to 2.3: the errors of this cell in the whole file
        rules = check_drawing(drawing)  # FORMAT 2.4, None when the rules cannot be applied
        found, problems = rules if rules is not None else ([], [])
        errors += [f"cell {name!r}: {message}" for message in found]
        inconsistencies = [f"cell {name!r}: {message}" for message in problems]
        cell = netlist.cells.get(name)
        compared = rules is not None and cell is not None  # the extraction needs what the rules need
        differences = compare_cells(extract_cell(drawing), cell) if compared else []
        messages = errors + inconsistencies + [f"cell {name!r}: {message}" for message in differences]
        row: dict[str, object] = {
            "name": schematic.name,
            "cell": name,
            "valid": not errors,
            "consistent": rules is not None and not inconsistencies,
            "same_circuit": compared and not differences,
            "problems": len(messages),
        }
        cell_pairs = None if pairs is None else pairs.get(name, [])
        if errors:
            row.update(dict.fromkeys(metric_keys(cell_pairs is not None)))
        else:
            row.update(layout_metrics(drawing, cell_pairs))
        results.append(CellResult(row, messages))
    return results


# ---------------------------------------------------------------------------
# Netlists
# ---------------------------------------------------------------------------


def read_netlist_texts(path: str | Path) -> dict[str, str]:
    """Name -> SPICE text, from a gallery `netlists_spice.jsonl` file or from a folder of `<name>.sp` files.

    A gallery file has one JSON record per line. Its `id` is the name and its `netlist` the text.
    Raises OSError for a path that cannot be read and ValueError for a line that is no such record.
    """
    path = Path(path)
    if path.is_dir():
        return {file.stem: file.read_text(encoding="utf-8") for file in sorted(path.glob("*.sp"))}
    texts = {}
    with path.open(encoding="utf-8") as file:
        for number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{path}, line {number}: {error}") from None
            if not (isinstance(record, dict) and isinstance(record.get("id"), str) and isinstance(record.get("netlist"), str)):
                raise ValueError(f"{path}, line {number}: expected a record with the strings id and netlist")
            texts[record["id"]] = record["netlist"]
    return texts


def read_netlists(path: str | Path, names: Iterable[str] | None = None) -> dict[str, Netlist]:
    """Name -> netlist, read as `read_netlist_texts` does and parsed by `read_spice`.

    `names` selects the netlists to parse; a gallery file holds many more than are drawn.
    A name without a netlist is left out. Raises SpiceSyntaxError for a netlist that cannot be read.
    """
    texts = read_netlist_texts(path)
    wanted = texts if names is None else [name for name in names if name in texts]
    return {name: read_spice(texts[name]) for name in wanted}
