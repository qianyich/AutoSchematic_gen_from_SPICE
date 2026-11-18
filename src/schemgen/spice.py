"""Reader and writer for the SPICE text that Analog Canvas exports.

`read_spice` turns the text into a `Netlist` (docs/FORMAT.md, section 1).
`write_spice` turns a `Netlist` back into text. For an export the result is the
same text, byte for byte. This shows that the reader keeps everything.

The reader is strict. A line that it does not know raises `SpiceSyntaxError`
with the line number. It never guesses. Directives and keywords are written
as in the export: `.subckt`, `params:`, `DC`, `AC`, `SIN(...)`.
Every line starts in column 0. A line ends at LF, CR, or CR LF only.

The reader accepts a little more than the writer produces: blank lines and
comment lines in any place except between a line and its "+" line, several
blanks or tabs between tokens, a `.model` line in any place, and a cell that is
called above its definition. Only the comment directly above a `.subckt` line is kept.

The writer is strict too. It reads its own text back and raises `ValueError`
if the result is not the netlist that it was given.

The file layout that the writer produces:

    (blank line)                    the title line of the file, always empty
    .global VDD                     only if there are global nets
    (blank line)
    * comment                       only if the cell has one
    .subckt child A B params: k=1
    ...
    .ends child
    (blank line)
    .subckt dut VDD VSS             the top cell, always last
    .model DIODE D(IS=1e-14 N=1)    all .model lines, directly below the top .subckt line
    ...
    .ends dut
"""

from __future__ import annotations

import re
import string
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from schemgen.circuit import PIN_NAMES, Cell, Coupling, Device, Model, Netlist
from schemgen.values import is_expression, parse_value

# X masters that are devices of the sky130 PDK. Every other master is a cell.
PRIMITIVE_KINDS = {
    "sky130_fd_pr__nfet_01v8": "nmos",
    "sky130_fd_pr__pfet_01v8": "pmos",
    "sky130_fd_pr__npn_05v5_W1p00L1p00": "npn",
    "sky130_fd_pr__pnp_05v5_W0p68L0p68": "pnp",
}

# Parameter keys of these devices (docs/FORMAT.md 1.2). A line gives exactly these keys, in any order.
PRIMITIVE_PARAMS = {
    "nmos": ("l", "w", "nf", "m"),
    "pmos": ("l", "w", "nf", "m"),
    "npn": ("m",),
    "pnp": ("m",),
}

# Type of the .model line that a D or S line must name.
MODEL_TYPES = {"diode": "D", "switch": "SW"}

# Time functions that may end a V or I line, as in "SIN(0 1 1k 0 0 0)".
WAVEFORMS = ("SIN", "PULSE")

# Characters of a net, instance, cell, model, or parameter name.
# These are the characters that the exporter writes. A net may be "+3.3V", "vin-", "25", or "+".
NAME_CHARS = frozenset(string.ascii_letters + string.digits + "_+-.!/:$")

# On a .subckt line this word separates the ports from the parameter defaults. It is never a name.
PARAMS_KEYWORD = "params:"

# A .subckt line longer than this is wrapped. No other line is wrapped.
LINE_WIDTH = 100


class SpiceSyntaxError(ValueError):
    """A line that the reader does not understand.

    `line_number` is the 1-based number of the physical line. If the line has
    continuation lines, it is the number of the first one. `line` is the text.
    """

    def __init__(self, message: str, line_number: int, line: str) -> None:
        super().__init__(f"line {line_number}: {message}: {line!r}")
        self.message = message
        self.line_number = line_number
        self.line = line

    def __reduce__(self) -> tuple[type, tuple[str, int, str]]:
        # pickle and copy build the error again from this. The default passes only the joined text.
        return type(self), (self.message, self.line_number, self.line)


@dataclass(frozen=True)
class _Line:
    """One logical line: a physical line joined with its continuation lines."""

    number: int  # 1-based number of the first physical line
    text: str

    def error(self, message: str) -> SpiceSyntaxError:
        return SpiceSyntaxError(message, self.number, self.text)


@dataclass
class _State:
    """What the reader has seen so far."""

    netlist: Netlist = field(default_factory=Netlist)
    cell: Cell | None = None  # the open .subckt, if any
    cell_line: _Line = _Line(0, "")  # the .subckt line of the open cell
    comment: str | None = None  # the comment on the line directly above
    names: set[str] = field(default_factory=set)  # instance names of the open cell
    # K lines of the open cell. They are checked at .ends, when all inductors are known.
    couplings: list[tuple[Coupling, _Line]] = field(default_factory=list)
    # X lines of the file, each with its cell. They are classified at the end, when all cells are known.
    calls: list[tuple[Cell, Device, _Line]] = field(default_factory=list)
    # D and S lines of the file. Their models are checked at the end, when all .model lines are known.
    model_uses: list[tuple[Device, _Line]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------


def read_spice(text: str, top: str | None = None) -> Netlist:
    """Read SPICE text into a Netlist.

    `top` names the top cell. The default is the last cell of the file.
    A named top cell is moved to the end of `cells`, so the top cell is always the last one.
    Raises SpiceSyntaxError for a line that the reader does not know.
    """
    state = _State()
    lines = _logical_lines(text)
    for line in lines:
        _read_line(state, line)
    if state.cell is not None:
        raise state.cell_line.error(f"cell {state.cell.name!r} has no .ends line")
    netlist = state.netlist
    if not netlist.cells:
        last = lines[-1] if lines else _Line(1, "")
        raise last.error("the netlist has no .subckt")
    if top is not None:
        if top not in netlist.cells:
            raise ValueError(f"the netlist has no cell named {top!r}")
        netlist.cells[top] = netlist.cells.pop(top)
    netlist.top = list(netlist.cells)[-1]
    _classify_calls(netlist, state.calls)
    _check_call_cycles(netlist, state.calls)
    _check_models(netlist, state.model_uses)
    return netlist


# str.splitlines is not used: it also breaks a line at a form feed, at U+2028, and at other characters.
_LINE_BREAK = re.compile(r"\r\n|\r|\n")

# A space character that is neither a blank nor a tab, for example a form feed or a no-break space.
_OTHER_SPACE = re.compile(r"[^\S \t]")


def _logical_lines(text: str) -> list[_Line]:
    """Split the text into lines and join each "+" line to the line that it continues."""
    physical_lines = _LINE_BREAK.split(text)
    if not physical_lines[-1]:
        physical_lines.pop()  # the text ends with a line break, or it is empty
    lines: list[_Line] = []
    for number, physical in enumerate(physical_lines, start=1):
        if physical[:1].isspace() and physical.strip():
            raise SpiceSyntaxError("a line must start in column 0", number, physical)
        if _OTHER_SPACE.search(physical) and not physical.startswith("*"):
            # Only the text of a comment is free. Elsewhere such a character would count as a blank.
            raise SpiceSyntaxError("only blanks and tabs may separate tokens", number, physical)
        if not physical.startswith("+"):
            lines.append(_Line(number, physical))
            continue
        previous = lines[-1].text if lines else ""
        if not previous.strip() or previous.startswith("*"):
            raise SpiceSyntaxError("continuation line with no line to continue", number, physical)
        lines[-1] = _Line(lines[-1].number, previous + " " + physical[1:].strip())
    return lines


_CLOSING = {"(": ")", "{": "}"}


def _split(line: _Line) -> list[str]:
    """Split a line at blanks, but keep "(...)" and "{...}" in one token.

    "SIN(0 1 1k 0 0 0)" and "D(IS=1e-14 N=1)" have blanks inside the parentheses.
    """
    tokens: list[str] = []
    token = ""
    expected: list[str] = []  # closing characters that are still open, innermost last
    for char in line.text:
        if char.isspace() and not expected:
            if token:
                tokens.append(token)
            token = ""
            continue
        token += char
        if char in _CLOSING:
            expected.append(_CLOSING[char])
        elif char in ")}":
            if not expected or expected.pop() != char:
                raise line.error(f"unbalanced {char!r}")
    if expected:
        raise line.error(f"missing {expected[-1]!r}")
    if token:
        tokens.append(token)
    return tokens


def _read_line(state: _State, line: _Line) -> None:
    """Read one logical line into the state."""
    if line.text.startswith("*"):
        # Only column 0 starts a comment. A "*" inside a line is a multiplication.
        state.comment = line.text[1:].strip()
        return
    tokens = _split(line)
    if tokens:
        head = tokens[0]
        if head in _DIRECTIVES:
            _DIRECTIVES[head](state, line, tokens)
        elif head.startswith("."):
            raise line.error(f"unknown directive {head!r}")
        else:
            _read_element(state, line, tokens)
    state.comment = None  # a comment belongs only to the line directly below it


# --- directives -------------------------------------------------------------


def _read_subckt(state: _State, line: _Line, tokens: list[str]) -> None:
    """.subckt NAME PORT ... [params: KEY=VALUE ...]"""
    if state.cell is not None:
        raise line.error(f".subckt inside cell {state.cell.name!r}")
    if len(tokens) < 2:
        raise line.error(".subckt needs a cell name")
    name, ports = tokens[1], tokens[2:]
    params: dict[str, str] = {}
    if PARAMS_KEYWORD in ports:
        # The tokens after "params:" are defaults of a parametric macro, not ports.
        at = ports.index(PARAMS_KEYWORD)
        ports, params = ports[:at], _read_params(ports[at + 1 :], line)
        if not params:
            raise line.error("'params:' needs at least one KEY=VALUE")
    if not ports:
        raise line.error(".subckt needs at least one port")  # an X line cannot call a cell with no port
    _check_names([name, *ports], line)
    if name in state.netlist.cells:
        raise line.error(f"cell {name!r} is defined twice")
    if len(set(ports)) != len(ports):
        raise line.error("a port is listed twice")
    state.cell = Cell(name, ports, params, comment=state.comment)
    state.cell_line = line
    state.names = set()
    state.netlist.cells[name] = state.cell


def _read_ends(state: _State, line: _Line, tokens: list[str]) -> None:
    """.ends NAME"""
    if state.cell is None:
        raise line.error(".ends with no open .subckt")
    if tokens[1:] != [state.cell.name]:
        raise line.error(f"expected '.ends {state.cell.name}'")
    _check_couplings(state.cell, state.couplings)
    state.couplings = []
    state.cell = None


def _read_global(state: _State, line: _Line, tokens: list[str]) -> None:
    """.global NET ..."""
    if state.cell is not None:
        raise line.error(f".global inside cell {state.cell.name!r}")
    nets = tokens[1:]
    if not nets:
        raise line.error(".global needs a net name")
    _check_names(nets, line)
    for net in nets:
        if net in state.netlist.globals:
            raise line.error(f"net {net!r} is declared global twice")
        state.netlist.globals.append(net)


def _read_model(state: _State, line: _Line, tokens: list[str]) -> None:
    """.model NAME TYPE(KEY=VALUE ...)

    The line stands inside the top cell in an export, but it is not a device.
    A model belongs to the file, so the line is accepted in any cell and outside the cells.
    """
    if len(tokens) != 3 or "(" not in tokens[2] or not tokens[2].endswith(")"):
        raise line.error("expected '.model NAME TYPE(KEY=VALUE ...)'")
    name = tokens[1]
    model_type, _, inside = tokens[2][:-1].partition("(")
    _check_names([name, model_type], line)
    if name in state.netlist.models:
        raise line.error(f"model {name!r} is defined twice")
    state.netlist.models[name] = Model(name, model_type, _read_params(inside.split(), line))


_DIRECTIVES: dict[str, Callable[[_State, _Line, list[str]], None]] = {
    ".subckt": _read_subckt,
    ".ends": _read_ends,
    ".global": _read_global,
    ".model": _read_model,
}


# --- element lines ----------------------------------------------------------


def _read_element(state: _State, line: _Line, tokens: list[str]) -> None:
    """Read one element line into the open cell. The first letter selects the element."""
    cell = state.cell
    if cell is None:
        raise line.error("element outside .subckt")
    name = tokens[0]
    letter = name[0].upper()  # "k1" and "vin" are valid instance names
    element: Device | Coupling
    if letter == "K":
        element = _read_coupling(tokens, line)
        state.couplings.append((element, line))
    elif letter == "X":
        element = _read_call(tokens, line)
        state.calls.append((cell, element, line))
    elif letter in _ELEMENTS:
        kind, read_tail = _ELEMENTS[letter]
        element = _read_device(kind, read_tail, tokens, line)
        if kind in MODEL_TYPES:
            state.model_uses.append((element, line))
    else:
        raise line.error(f"unknown element letter {name[0]!r}")
    _check_names([name], line)
    if name in state.names:
        raise line.error(f"instance {name!r} is defined twice in cell {cell.name!r}")
    state.names.add(name)
    cell.elements.append(element)


_Tail = tuple[str | None, dict[str, str]]  # (model, params) of a device
_TailReader = Callable[[list[str], _Line], _Tail]


def _read_device(kind: str, read_tail: _TailReader, tokens: list[str], line: _Line) -> Device:
    """Read a line of the form NAME NODE ... TAIL. The kind fixes the number of nodes.

    The position decides what is a node, never the look of the token.
    Nets named "25", "-5V", and "AC" exist.
    """
    pin_names = PIN_NAMES[kind]
    nets, tail = tokens[1 : 1 + len(pin_names)], tokens[1 + len(pin_names) :]
    if len(nets) < len(pin_names):
        raise line.error(f"a {kind} needs {len(pin_names)} nodes")
    _check_names(nets, line)
    model, params = read_tail(tail, line)
    return Device(tokens[0], kind, dict(zip(pin_names, nets)), model, params)


def _read_value_tail(tail: list[str], line: _Line) -> _Tail:
    """VALUE"""
    if len(tail) != 1:
        raise line.error("expected one value after the nodes")
    _check_value(tail[0], line)
    return None, {"value": tail[0]}


def _read_model_tail(tail: list[str], line: _Line) -> _Tail:
    """MODEL. The last token of a D or S line is a model name, not a net."""
    if len(tail) != 1:
        raise line.error("expected one model name after the nodes")
    _check_names(tail, line)
    return tail[0], {}


def _read_source_tail(tail: list[str], line: _Line) -> _Tail:
    """DC VALUE [AC MAGNITUDE [PHASE]] [SIN(...) or PULSE(...)]"""
    if len(tail) < 2 or tail[0] != "DC":
        raise line.error("expected 'DC VALUE' after the nodes")
    _check_value(tail[1], line)
    params = {"dc": tail[1]}
    rest = tail[2:]
    waveform = rest.pop() if rest and _is_waveform(rest[-1]) else None
    if rest:
        if rest[0] != "AC" or len(rest) not in (2, 3):
            raise line.error("expected 'AC MAGNITUDE [PHASE]' or a waveform after the DC value")
        for value in rest[1:]:
            _check_value(value, line)
        params["ac"] = " ".join(rest[1:])
    if waveform is not None:
        values = waveform[waveform.index("(") + 1 : -1].split()
        if not values:
            raise line.error("a waveform needs at least one value")
        for value in values:
            _check_value(value, line)
        params["waveform"] = waveform
    return None, params


def _is_waveform(token: str) -> bool:
    """True for a token such as "PULSE(0 1m 0 1ps 1ps 1 2)"."""
    name, parenthesis, _ = token.partition("(")
    return name in WAVEFORMS and bool(parenthesis) and token.endswith(")")


def _read_bsource_tail(tail: list[str], line: _Line) -> _Tail:
    """V={EXPRESSION}. The token contains "=" but it is not a KEY=VALUE parameter."""
    if len(tail) != 1 or not tail[0].startswith("V=") or not is_expression(tail[0][2:]):
        raise line.error("expected 'V={EXPRESSION}' after the nodes")
    return None, {"V": tail[0][2:]}


# Element letter -> (kind, reader of the tokens after the nodes). X and K lines have their own readers.
_ELEMENTS: dict[str, tuple[str, _TailReader]] = {
    "R": ("resistor", _read_value_tail),
    "C": ("capacitor", _read_value_tail),
    "L": ("inductor", _read_value_tail),
    "E": ("vcvs", _read_value_tail),
    "G": ("vccs", _read_value_tail),
    "D": ("diode", _read_model_tail),
    "S": ("switch", _read_model_tail),
    "V": ("vsource", _read_source_tail),
    "I": ("isource", _read_source_tail),
    "B": ("bsource", _read_bsource_tail),
}


def _read_coupling(tokens: list[str], line: _Line) -> Coupling:
    """K... INDUCTOR INDUCTOR VALUE. The two names are instances, not nets."""
    if len(tokens) != 4:
        raise line.error("expected 'K... INDUCTOR INDUCTOR VALUE'")
    name, first, second, value = tokens
    _check_names([first, second], line)
    if first == second:
        raise line.error("a K line needs two different inductors")
    _check_value(value, line)
    return Coupling(name, (first, second), value)


def _check_couplings(cell: Cell, couplings: list[tuple[Coupling, _Line]]) -> None:
    """Check that each K line names two inductors of its own cell."""
    inductors = {device.name for device in cell.devices if device.kind == "inductor"}
    for coupling, line in couplings:
        for name in coupling.inductors:
            if name not in inductors:
                raise line.error(f"{name!r} is not an inductor of cell {cell.name!r}")


def _read_call(tokens: list[str], line: _Line) -> Device:
    """X... NET ... MASTER [KEY=VALUE ...]

    The master is the last token without "=". It is not at a fixed position.
    The pins get numbers here. `_classify_calls` gives them their names.
    """
    plain = [index for index, token in enumerate(tokens) if "=" not in token]
    at = plain[-1] if plain else 0
    if at < 2:  # tokens[0] is the instance name, so a master needs at least one net before it
        raise line.error("expected 'X... NET ... MASTER [KEY=VALUE ...]'")
    nets, master = tokens[1:at], tokens[at]
    _check_names([*nets, master], line)
    pins = {str(number): net for number, net in enumerate(nets, start=1)}
    return Device(tokens[0], "subckt", pins, master, _read_params(tokens[at + 1 :], line))


def _classify_calls(netlist: Netlist, calls: list[tuple[Cell, Device, _Line]]) -> None:
    """Give each X line its kind and pin names. The master decides, not the instance name.

    This runs when the whole file is read. Only then is it known which masters are cells.
    """
    for _, device, line in calls:
        # A cell of the file wins over a primitive of the same name.
        if device.model not in netlist.cells:
            if device.model not in PRIMITIVE_KINDS:
                # A damaged line such as "XM1 d g s VSS l=1" would otherwise read as a call of "VSS".
                raise line.error(f"unknown master {device.model!r}: not a cell of this file and not a known primitive")
            device.kind = PRIMITIVE_KINDS[device.model]
        pin_names = _pin_names(netlist, device)
        nets = list(device.pins.values())
        if len(nets) != len(pin_names):
            raise line.error(f"{device.model} has {len(pin_names)} pins, but the line has {len(nets)} nets")
        device.pins = dict(zip(pin_names, nets))
        keys = PRIMITIVE_PARAMS.get(device.kind)
        if keys is not None and set(device.params) != set(keys):
            raise line.error(f"{device.model} needs exactly the parameters {' '.join(keys)}")


def _pin_names(netlist: Netlist, device: Device) -> Sequence[str]:
    """The pin names of a device, in the order of the nodes on its line (docs/FORMAT.md 1.2)."""
    if device.kind in PIN_NAMES:
        return PIN_NAMES[device.kind]
    if device.model in netlist.cells:
        return netlist.cells[device.model].ports
    # A master that is not in the file and is not a known primitive. The reader rejects it.
    # The writer still needs an order to build the line that its read-back check then rejects.
    return [str(number) for number in range(1, len(device.pins) + 1)]


def _check_call_cycles(netlist: Netlist, calls: list[tuple[Cell, Device, _Line]]) -> None:
    """Raise if a cell calls itself, directly or through other cells."""
    called: dict[str, list[tuple[str, _Line]]] = {name: [] for name in netlist.cells}
    for cell, device, line in calls:
        if device.model in called:
            called[cell.name].append((device.model, line))
    checked: set[str] = set()  # cells whose calls lead to no cycle
    for start in called:
        # Follow the calls depth first. `chain` holds the cells from `start` down to the current cell.
        # Each one has an iterator over its calls that are still to follow.
        chain = {start: iter(called[start])}
        while chain:
            name = next(reversed(chain))
            for master, line in chain[name]:
                if master in chain:
                    raise line.error(f"cell {master!r} calls itself")
                if master not in checked:
                    chain[master] = iter(called[master])
                    break
            else:
                checked.add(name)
                del chain[name]


def _check_models(netlist: Netlist, uses: list[tuple[Device, _Line]]) -> None:
    """Check that each D or S line names a .model line of its type. The .model line may stand below it."""
    for device, line in uses:
        if device.model not in netlist.models:
            raise line.error(f"model {device.model!r} has no .model line")
        expected, found = MODEL_TYPES[device.kind], netlist.models[device.model].type
        if found != expected:
            raise line.error(f"a {device.kind} needs a model of type {expected}, not {found}")


# --- small checks -----------------------------------------------------------


def _read_params(tokens: Iterable[str], line: _Line) -> dict[str, str]:
    """Read KEY=VALUE tokens into a dictionary. The order of the keys is free."""
    params: dict[str, str] = {}
    for token in tokens:
        key, equals, value = token.partition("=")
        if not equals:
            raise line.error(f"expected KEY=VALUE, found {token!r}")
        _check_names([key], line)
        _check_value(value, line)
        if key in params:
            raise line.error(f"parameter {key!r} is given twice")
        params[key] = value
    return params


def _check_names(names: Iterable[str], line: _Line) -> None:
    """Raise if a token cannot be a name, for example "w=1" where a net must stand."""
    for name in names:
        if not name or name == PARAMS_KEYWORD or not NAME_CHARS.issuperset(name):
            raise line.error(f"{name!r} is not a name")


def _check_value(text: str, line: _Line) -> None:
    """Raise if a token is not a number such as "1kΩ" and not a brace expression."""
    try:
        parse_value(text)
    except ValueError:
        raise line.error(f"{text!r} is not a value") from None


# ---------------------------------------------------------------------------
# Writer
# ---------------------------------------------------------------------------


def write_spice(netlist: Netlist) -> str:
    """Write a Netlist as SPICE text, in the layout of the Analog Canvas export.

    Every line is built from the fields of the netlist. See the top of this file for the layout.
    Raises ValueError for a netlist that the text cannot carry, for example a resistor named "C1",
    a net named "a b", or a parameter that the line of its device has no place for.
    """
    if netlist.top not in netlist.cells:
        raise ValueError(f"the netlist has no top cell named {netlist.top!r}")
    blocks: list[list[str]] = []
    if netlist.globals:
        blocks.append([".global " + " ".join(netlist.globals)])
    for name, cell in netlist.cells.items():
        if name != netlist.top:
            blocks.append(_cell_lines(netlist, cell, []))
    # The top cell is written last, whatever its place in `cells`.
    # The reader takes the last cell as the top cell.
    blocks.append(_cell_lines(netlist, netlist.top_cell, list(netlist.models.values())))
    # The first line of a SPICE file is its title. The export leaves it empty.
    text = "\n" + "\n\n".join("\n".join(block) for block in blocks) + "\n"
    _check_read_back(netlist, text)
    return text


def _check_read_back(netlist: Netlist, text: str) -> None:
    """Raise ValueError if the reader does not get the same netlist back from the text.

    One check for every field that the text cannot carry. Without it the writer would drop
    or change such a field and give no error.
    """
    problem = "the netlist cannot be written as SPICE text: "
    try:
        read_back = read_spice(text, top=netlist.top)
    except ValueError as error:
        # A SpiceSyntaxError, or the text has no cell with the name of the top cell.
        raise ValueError(f"{problem}{error}") from None
    if read_back == netlist:
        return
    for name, cell in netlist.cells.items():
        other = read_back.cells.get(name, Cell(name))
        for element, other_element in zip(cell.elements, other.elements):
            if element != other_element:
                raise ValueError(f"{problem}{element!r} is read back as {other_element!r}")
        if cell != other:
            raise ValueError(f"{problem}cell {name!r} is read back as another cell")
    raise ValueError(f"{problem}its globals or its models are read back as others")


def _cell_lines(netlist: Netlist, cell: Cell, models: list[Model]) -> list[str]:
    """The lines of one .subckt block. `models` are the .model lines to put inside it."""
    lines: list[str] = []
    if cell.comment is not None:
        lines.append("* " + cell.comment)
    lines.extend(_wrap(_subckt_tokens(cell)))
    lines.extend(_model_line(model) for model in models)
    lines.extend(_element_line(netlist, element) for element in cell.elements)
    lines.append(".ends " + cell.name)
    return lines


def _subckt_tokens(cell: Cell) -> list[str]:
    """.subckt NAME PORT ... [params: KEY=VALUE ...]"""
    tokens = [".subckt", cell.name, *cell.ports]
    if cell.params:
        tokens += [PARAMS_KEYWORD, *_param_tokens(cell.params)]
    return tokens


def _wrap(tokens: list[str]) -> list[str]:
    """Join tokens with blanks. Start a "+ " continuation line where a line would pass LINE_WIDTH."""
    lines = [tokens[0]]
    for token in tokens[1:]:
        if len(lines[-1]) + 1 + len(token) > LINE_WIDTH:
            lines.append("+ " + token)
        else:
            lines[-1] += " " + token
    return lines


def _model_line(model: Model) -> str:
    """.model NAME TYPE(KEY=VALUE ...)"""
    return f".model {model.name} {model.type}({' '.join(_param_tokens(model.params))})"


def _param_tokens(params: dict[str, str]) -> list[str]:
    """KEY=VALUE tokens in the order of the dictionary."""
    return [f"{key}={value}" for key, value in params.items()]


def _element_line(netlist: Netlist, element: Device | Coupling) -> str:
    """One element line: name, nets, then the tail that belongs to the kind.

    The nets are written in the order of the pin names of the kind, not in the order of `pins`.
    """
    if isinstance(element, Coupling):
        return " ".join([element.name, *element.inductors, element.value])
    if element.kind not in _TAIL_WRITERS:
        raise ValueError(f"device {element.name!r} has the unknown kind {element.kind!r}")
    pin_names = _pin_names(netlist, element)
    if set(element.pins) != set(pin_names):
        names = " ".join(pin_names)
        raise ValueError(f"device {element.name!r} of kind {element.kind!r} needs exactly the pins {names}")
    nets = [element.pins[pin] for pin in pin_names]
    tail = _TAIL_WRITERS[element.kind](element)
    return " ".join([element.name, *nets, *tail])


def _call_tail(device: Device) -> list[str]:
    """MASTER [KEY=VALUE ...] of an X line."""
    return [_model_of(device), *_param_tokens(device.params)]


def _value_tail(device: Device) -> list[str]:
    """VALUE of an R, C, L, E, or G line."""
    return [_param_of(device, "value")]


def _model_tail(device: Device) -> list[str]:
    """MODEL of a D or S line."""
    return [_model_of(device)]


def _source_tail(device: Device) -> list[str]:
    """DC VALUE [AC MAGNITUDE [PHASE]] [WAVEFORM] of a V or I line."""
    tail = ["DC", _param_of(device, "dc")]
    if "ac" in device.params:
        tail += ["AC", device.params["ac"]]
    if "waveform" in device.params:
        tail.append(device.params["waveform"])
    return tail


def _bsource_tail(device: Device) -> list[str]:
    """V={EXPRESSION} of a B line."""
    return ["V=" + _param_of(device, "V")]


def _model_of(device: Device) -> str:
    """The master or model name of a device whose line cannot be written without one."""
    if device.model is None:
        raise ValueError(f"device {device.name!r} of kind {device.kind!r} needs a model")
    return device.model


def _param_of(device: Device, key: str) -> str:
    """A parameter of a device whose line cannot be written without it."""
    if key not in device.params:
        raise ValueError(f"device {device.name!r} of kind {device.kind!r} needs the parameter {key!r}")
    return device.params[key]


# Device kind -> writer of the tokens after the nets.
_TAIL_WRITERS: dict[str, Callable[[Device], list[str]]] = {
    "nmos": _call_tail,
    "pmos": _call_tail,
    "npn": _call_tail,
    "pnp": _call_tail,
    "subckt": _call_tail,
    "resistor": _value_tail,
    "capacitor": _value_tail,
    "inductor": _value_tail,
    "vcvs": _value_tail,
    "vccs": _value_tail,
    "diode": _model_tail,
    "switch": _model_tail,
    "vsource": _source_tail,
    "isource": _source_tail,
    "bsource": _bsource_tail,
}
