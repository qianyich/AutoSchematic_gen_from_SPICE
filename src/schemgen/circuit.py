"""The circuit graph: what a netlist says, with no geometry.

The objects are defined in docs/FORMAT.md, section 1.
`schemgen.spice` builds them from SPICE text and writes them back.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Pin names of each device kind, in the order of the nodes on the SPICE line.
# The kind "subckt" is not in the table: its pins are the ports of the called cell.
# The kind BLOCK_KIND is not in the table either: its pins are numbered (block_pin_names).
PIN_NAMES: dict[str, tuple[str, ...]] = {
    "nmos": ("D", "G", "S", "B"),
    "pmos": ("D", "G", "S", "B"),
    "npn": ("C", "B", "E", "S"),
    "pnp": ("C", "B", "E"),
    "resistor": ("1", "2"),
    "capacitor": ("1", "2"),
    "inductor": ("1", "2"),
    "diode": ("A", "K"),
    "vsource": ("+", "-"),
    "isource": ("+", "-"),
    "vcvs": ("+", "-", "C+", "C-"),
    "vccs": ("+", "-", "C+", "C-"),
    "switch": ("1", "2", "C+", "C-"),
    "bsource": ("+", "-"),
}

# Pins at the end of the list of a kind that a device may leave out.
# The sky130 npn has the substrate pin S. The npn of a Spectre netlist has three pins: C B E.
OPTIONAL_PINS: dict[str, tuple[str, ...]] = {
    "npn": ("S",),
}

# A device that a netlist names by a master with no definition, such as the "opamp" of a
# Spectre netlist. Its symbol is a box. Its pins are numbered in the order of its nodes.
BLOCK_KIND = "block"


def pin_name_options(kind: str) -> list[tuple[str, ...]]:
    """The pin lists that a device of a kind of PIN_NAMES may have: the full list first.

    Raises KeyError for a kind that is not in PIN_NAMES.
    """
    full = PIN_NAMES[kind]
    optional = OPTIONAL_PINS.get(kind, ())
    return [full, full[: len(full) - len(optional)]] if optional else [full]


def block_pin_names(count: int) -> tuple[str, ...]:
    """The pin names of a block with `count` pins: "1", "2", and so on."""
    return tuple(str(number) for number in range(1, count + 1))


@dataclass
class Device:
    """One element of a cell that has pins.

    A call of a child cell is one device of kind "subckt". The child is not expanded.
    """

    name: str  # instance name as written, for example "XM1" or "R1"
    kind: str  # a key of PIN_NAMES, "subckt", or BLOCK_KIND
    pins: dict[str, str]  # pin name -> net name, in netlist order
    model: str | None = None  # master, model, or child cell name
    params: dict[str, str] = field(default_factory=dict)  # raw strings, in netlist order


@dataclass
class Coupling:
    """A K line: two coupled inductors of the same cell. It is not a device and has no pins."""

    name: str
    inductors: tuple[str, str]  # instance names, not nets
    value: str


@dataclass
class Model:
    """A .model line, for example the diode model "DIODE" of type "D"."""

    name: str
    type: str
    params: dict[str, str] = field(default_factory=dict)


@dataclass
class Cell:
    """One .subckt block. Each cell is drawn as its own schematic."""

    name: str
    ports: list[str] = field(default_factory=list)  # in .subckt order
    params: dict[str, str] = field(default_factory=dict)  # defaults after "params:"
    elements: list[Device | Coupling] = field(default_factory=list)  # in file order
    comment: str | None = None  # comment line directly above the .subckt line

    @property
    def devices(self) -> list[Device]:
        """The elements that have pins, in file order."""
        return [element for element in self.elements if isinstance(element, Device)]

    @property
    def couplings(self) -> list[Coupling]:
        """The K lines, in file order."""
        return [element for element in self.elements if isinstance(element, Coupling)]

    @property
    def is_parametric(self) -> bool:
        """True for a behavioural macro, a cell declared with "params:"."""
        return bool(self.params)

    def nets(self) -> dict[str, list[tuple[str, str]]]:
        """Map each net to its (device name, pin name) pairs.

        Ports come first, then the other nets in order of first use.
        A port that no pin touches is kept with an empty list.
        """
        nets: dict[str, list[tuple[str, str]]] = {port: [] for port in self.ports}
        for device in self.devices:
            for pin, net in device.pins.items():
                nets.setdefault(net, []).append((device.name, pin))
        return nets


@dataclass
class Netlist:
    """All cells of one netlist file."""

    cells: dict[str, Cell] = field(default_factory=dict)  # in file order
    top: str = ""  # name of the top cell
    globals: list[str] = field(default_factory=list)  # nets declared with .global
    models: dict[str, Model] = field(default_factory=dict)  # .model lines

    @property
    def top_cell(self) -> Cell:
        """The cell named by `top`."""
        return self.cells[self.top]
