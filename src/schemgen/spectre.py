"""Reader for the Spectre netlists of the AMSchem Core40 benchmark.

`read_spectre` turns the text into a `Netlist`, the same objects that `schemgen.spice.read_spice`
builds (docs/FORMAT.md, section 1). There is no writer.

A Core40 netlist is one Spectre subcircuit:

    subckt base_LDO__ldo_easy_03 VSS Vin Vout Vref
        V_1 (Vout net3 Vin Vin) pmos
        V_2 (net3 Vin net4 Vref) opamp
        HJ (net4 VSS) resistor
        R1 (Vout net4) resistor
    ends base_LDO__ldo_easy_03

The reader knows exactly this part of Spectre:

- `subckt NAME PORT ...` opens a cell. `ends` or `ends NAME` closes it. There is no dot.
- An instance line is `NAME (NODE ...) MASTER`, optionally followed by `KEY=VALUE` tokens.
- Blank lines and lines that start with `//` are skipped. A `//` comment after other text is an
  error. A line may be indented.
- A master that is a cell of the same file is an error: the reader does not read calls of cells.

The master selects the kind (MASTER_KINDS), not the first letter of the name. In Core40 the
pmos above is named "V_1". A master of BLOCK_MASTERS gives a device of kind "block". Its pins
are "1" to "n" in the order of its nodes. Names keep their case: "Ma_1" and "MA_1" are two devices.

The reader is strict, as `read_spice` is. A line that it does not know raises
`SpectreSyntaxError` with the line number. It never guesses.
"""

from __future__ import annotations

import re

from schemgen.circuit import BLOCK_KIND, Cell, Device, Netlist, block_pin_names, pin_name_options
from schemgen.spice import NAME_CHARS, SpiceSyntaxError

# Spectre master -> device kind. The pins come from PIN_NAMES in the order of the nodes.
# nmos and pmos take the nodes d g s b, npn takes c b e or c b e s, pnp takes c b e,
# and the sources take p n, which become the pins + and -.
MASTER_KINDS = {
    "nmos": "nmos",
    "pmos": "pmos",
    "npn": "npn",
    "pnp": "pnp",
    "resistor": "resistor",
    "capacitor": "capacitor",
    "isource": "isource",
    "vsource": "vsource",
}

# Masters with no definition that are drawn as a box: an op-amp, a generic box, and a
# resistor with a third terminal. Each gives a device of kind "block".
BLOCK_MASTERS = ("opamp", "box", "resistor2_")

_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_OTHER_SPACE = re.compile(r"[^\S \t]")  # a space character that is neither a blank nor a tab
_INSTANCE = re.compile(r"(?P<name>[^\s()]+)[ \t]*\((?P<nodes>[^()]*)\)(?P<tail>.*)")


class SpectreSyntaxError(SpiceSyntaxError):
    """A line that the Spectre reader does not understand. It has the fields of SpiceSyntaxError."""


def read_spectre(text: str, top: str | None = None) -> Netlist:
    """Read Spectre text into a Netlist.

    `top` names the top cell. The default is the last cell of the file. A named top cell
    is moved to the end of `cells`, as `read_spice` does.
    Raises SpectreSyntaxError for a line that the reader does not know.
    """
    netlist = Netlist()
    cell: Cell | None = None
    cell_line = (0, "")
    instances: list[tuple[Device, int, str]] = []  # each instance with its line, to check the masters at the end
    physical_lines = _LINE_BREAK.split(text)
    if not physical_lines[-1]:
        physical_lines.pop()  # the text ends with a line break, or it is empty
    for number, line in enumerate(physical_lines, start=1):
        stripped = line.strip(" \t")
        if not stripped or stripped.startswith("//"):
            continue
        if "//" in stripped:
            # In Spectre "//" starts a comment anywhere. The reader keeps comments on lines of their own.
            raise SpectreSyntaxError("a // comment must stand on its own line", number, line)
        if _OTHER_SPACE.search(line):
            raise SpectreSyntaxError("only blanks and tabs may separate tokens", number, line)
        tokens = stripped.split()
        if tokens[0].startswith("."):
            raise SpectreSyntaxError(f"unknown statement {tokens[0]!r}. Spectre writes subckt and ends with no dot", number, line)
        if tokens[0] == "subckt":
            if cell is not None:
                raise SpectreSyntaxError(f"subckt inside cell {cell.name!r}", number, line)
            cell = _read_subckt(tokens, netlist, number, line)
            cell_line = (number, line)
        elif tokens[0] == "ends":
            if cell is None:
                raise SpectreSyntaxError("ends with no open subckt", number, line)
            if len(tokens) > 2 or (len(tokens) == 2 and tokens[1] != cell.name):
                raise SpectreSyntaxError(f"expected 'ends' or 'ends {cell.name}'", number, line)
            netlist.cells[cell.name] = cell
            cell = None
        else:
            if cell is None:
                raise SpectreSyntaxError("instance outside a subckt", number, line)
            device = _read_instance(stripped, number, line)
            if any(other.name == device.name for other in cell.devices):
                raise SpectreSyntaxError(f"instance {device.name!r} is defined twice", number, line)
            cell.elements.append(device)
            instances.append((device, number, line))
    if cell is not None:
        raise SpectreSyntaxError(f"cell {cell.name!r} has no ends line", *cell_line)
    if not netlist.cells:
        raise SpectreSyntaxError("the netlist has no subckt", len(physical_lines) or 1, physical_lines[-1] if physical_lines else "")
    for device, number, line in instances:
        if device.model in netlist.cells:
            # A call of a cell of the file. Core40 has none, and the reader does not guess its pins.
            raise SpectreSyntaxError(f"the master {device.model!r} is a cell of this file. The reader does not read calls of cells", number, line)
    if top is not None:
        if top not in netlist.cells:
            raise ValueError(f"the netlist has no cell named {top!r}")
        netlist.cells[top] = netlist.cells.pop(top)
    netlist.top = list(netlist.cells)[-1]
    return netlist


def _read_subckt(tokens: list[str], netlist: Netlist, number: int, line: str) -> Cell:
    """subckt NAME PORT ..."""
    if len(tokens) < 3:
        raise SpectreSyntaxError("subckt needs a cell name and at least one port", number, line)
    name, ports = tokens[1], tokens[2:]
    _check_names([name, *ports], number, line)
    if name in netlist.cells:
        raise SpectreSyntaxError(f"cell {name!r} is defined twice", number, line)
    if len(set(ports)) != len(ports):
        raise SpectreSyntaxError("a port is listed twice", number, line)
    return Cell(name, ports)


def _read_instance(stripped: str, number: int, line: str) -> Device:
    """NAME (NODE ...) MASTER [KEY=VALUE ...]"""
    match = _INSTANCE.fullmatch(stripped)
    if match is None:
        raise SpectreSyntaxError("expected NAME (NODE ...) MASTER", number, line)
    name, nodes, tail = match["name"], match["nodes"].split(), match["tail"].split()
    if not tail:
        raise SpectreSyntaxError("the instance has no master", number, line)
    master, param_tokens = tail[0], tail[1:]
    _check_names([name, *nodes, master], number, line)
    if not nodes:
        raise SpectreSyntaxError("the instance has no node", number, line)
    params = _read_params(param_tokens, number, line)
    if master in BLOCK_MASTERS:
        return Device(name, BLOCK_KIND, dict(zip(block_pin_names(len(nodes)), nodes)), master, params)
    kind = MASTER_KINDS.get(master)
    if kind is None:
        raise SpectreSyntaxError(f"unknown master {master!r}", number, line)
    for pin_names in pin_name_options(kind):
        if len(pin_names) == len(nodes):
            return Device(name, kind, dict(zip(pin_names, nodes)), master, params)
    counts = " or ".join(str(len(option)) for option in pin_name_options(kind))
    raise SpectreSyntaxError(f"a {master} needs {counts} nodes, not {len(nodes)}", number, line)


def _read_params(tokens: list[str], number: int, line: str) -> dict[str, str]:
    """KEY=VALUE tokens. The values are kept as text."""
    params: dict[str, str] = {}
    for token in tokens:
        key, equals, value = token.partition("=")
        if not equals or not value:
            raise SpectreSyntaxError(f"expected KEY=VALUE, found {token!r}", number, line)
        _check_names([key], number, line)
        if key in params:
            raise SpectreSyntaxError(f"parameter {key!r} is given twice", number, line)
        params[key] = value
    return params


def _check_names(names: list[str], number: int, line: str) -> None:
    """Raise if a token cannot be a name. The characters are those of `schemgen.spice`."""
    for name in names:
        if not name or not NAME_CHARS.issuperset(name):
            raise SpectreSyntaxError(f"{name!r} is not a name", number, line)
