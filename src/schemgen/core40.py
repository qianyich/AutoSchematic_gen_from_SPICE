"""The cases of the AMSchem Core40 benchmark on disk.

The benchmark zip unpacks to `cases/<family>/<case>/`. Each case folder holds

    netlist.scs                     the Spectre netlist (`schemgen.spectre`)
    ground_truth.geometry.ir.json   the reference drawing (`schemgen.geometry_ir`)
    reference.png                   the human-authored image of the reference

AMSchem publishes its own drawings in the same layout under another root, with the file name
`prediction.geometry.ir.json`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from schemgen.circuit import Netlist
from schemgen.geometry_ir import convert_geometry_ir, load_geometry_ir
from schemgen.schematic import Schematic
from schemgen.spectre import read_spectre

NETLIST_FILE = "netlist.scs"
REFERENCE_FILE = "ground_truth.geometry.ir.json"
PREDICTION_FILE = "prediction.geometry.ir.json"


@dataclass(frozen=True)
class Case:
    """One benchmark case: its family, its id such as "ldo_easy_03", and its folder."""

    family: str
    name: str
    folder: Path

    def netlist(self) -> Netlist:
        """The netlist of the case. Raises SpectreSyntaxError for a line that the reader does not know."""
        return read_spectre((self.folder / NETLIST_FILE).read_text(encoding="utf-8"))

    def drawing(self, netlist: Netlist, root: Path | None = None, file: str = REFERENCE_FILE) -> Schematic:
        """The GeometryIR drawing `file` of this case as a schematic.

        `root` is the folder that holds `cases/`. The default is the benchmark itself, so the
        default drawing is the reference. Raises OSError for a file that cannot be read and
        GeometryIRError for a drawing that does not fit the netlist.
        """
        folder = self.folder if root is None else Path(root) / "cases" / self.family / self.name
        return convert_geometry_ir(load_geometry_ir(folder / file), netlist, self.name)


def list_cases(bench: str | Path) -> list[Case]:
    """The cases of an unpacked benchmark, sorted by family and then by id ("LDO-5" before "LDO-10").

    A case is a folder `cases/<family>/<case>` that holds a netlist. Raises ValueError when there is none.
    """
    folders = [path.parent for path in Path(bench).glob(f"cases/*/*/{NETLIST_FILE}")]
    if not folders:
        raise ValueError(f"{bench} has no case folders cases/<family>/<case>/{NETLIST_FILE}")
    cases = [Case(folder.parent.name, folder.name, folder) for folder in folders]
    return sorted(cases, key=lambda case: (_natural(case.family), _natural(case.name)))


def _natural(text: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]
