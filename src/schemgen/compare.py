"""Netlist extraction and comparison: docs/METRICS.md, section 2.

`extract_cell` reads a drawing as a netlist. It builds a `Cell` from the geometry and the
names of the drawing alone, by the rules of docs/FORMAT.md 2.4:

- the drawn pins are grouped into the derived nets of rules 1 to 4 (`derive_nets`),
- a derived net takes the name of its markers and labels, or a free name `netN`,
- a pin without a position joins the net that its `net` field names (rule 5). When no marker
  or label gives that name, the hidden bulk of an nmos or pmos joins the net of its source if
  the source has the same `net` field, as a three-pin MOS symbol shows it.

It takes no name from the `net` field of a drawn pin or of a wire, and these fields never
connect two drawn pins. It reads the fields of drawn pins so that a free name `netN` is no
net name of the drawing, and to tie a hidden bulk to its source. A drawing whose fields are
right and whose wires are wrong therefore gives another cell.

`compare_cells` compares two cells as graphs. The devices are matched by name, because a
drawing keeps the instance names of its netlist. The names of nets that are not ports are
not compared.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from itertools import count

from schemgen.circuit import Cell, Device
from schemgen.connectivity import Member, derive_nets
from schemgen.schematic import Drawing, Pin, PlacedDevice

PinRef = tuple[str, str]  # (device name, pin name)


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


def extract_cell(drawing: Drawing) -> Cell:
    """The cell that a drawing shows: its devices, the nets of their pins, and its ports.

    The devices keep their names, kinds and pin names. `model` and `params` are empty:
    a schematic does not store them.
    The drawing needs what the rules need (`check_drawing` is not None): string names and
    net fields, integer points, and wires with two points or more. Other errors do not stop
    the extraction: a label that names nothing simply names no net.
    """
    nets = derive_nets(drawing).nets
    given = [_given_name(members) for members in nets]
    taken = {port.name for port in drawing.ports} | {pin.net for device in drawing.devices for pin in device.pins}
    taken |= {thing.net for thing in (*drawing.markers, *drawing.wires, *drawing.labels)}
    free = _free_names(taken)
    names = [name if name is not None else next(free) for name in given]
    # Every name that a marker or label gives -> the extracted name of its derived net. A net with
    # several names (a short) is called by the first of them, but a hidden pin may use any of them.
    alias = {member.net: name for members, name in zip(nets, names) for member in members if member.kind in ("marker", "label")}

    net_of_pin: dict[tuple[int, str], str] = {}  # (device index, pin name) -> net name, for drawn pins
    for members, name in zip(nets, names):
        for member in members:
            if member.kind == "pin":
                net_of_pin[(member.index, member.pin)] = name
    devices: list[Device] = []
    for index, placed in enumerate(drawing.devices):
        pins = {}
        for pin in placed.pins:
            if pin.position is None:
                pins[pin.name] = _hidden_pin_net(index, placed, pin, alias, net_of_pin)  # rule 5
            else:
                pins[pin.name] = net_of_pin[(index, pin.name)]
        devices.append(Device(placed.name, placed.kind, pins))
    return Cell(drawing.name, [port.name for port in drawing.ports], elements=devices)


def _hidden_pin_net(
    index: int, placed: PlacedDevice, pin: Pin, alias: dict[str, str], net_of_pin: dict[tuple[int, str], str]
) -> str:
    """The net of a pin without a position (rule 5).

    1. The derived net to which a marker or label gives the name in the pin's `net` field.
    2. Else, for the bulk B of an nmos or pmos: the derived net of the drawn source S of the same
       device, if S has the same `net` field. A three-pin MOS symbol shows a bulk tied to the source.
    3. Else a net of its own, named by the field. Another hidden pin of this field joins it only
       when it also reaches this step.
    """
    if pin.net in alias:
        return alias[pin.net]
    if placed.kind in ("nmos", "pmos") and pin.name == "B":
        source = next((other for other in placed.pins if other.name == "S"), None)
        if source is not None and source.position is not None and source.net == pin.net:
            return net_of_pin[(index, "S")]
    return pin.net


def _given_name(members: list[Member]) -> str | None:
    """The name that the markers and labels of a derived net give it: the first in sorted order.

    Several names mean a short, which `check_schematic` reports. Only the `net` fields of
    markers and labels are read here: they are names (FORMAT 2.4 rule 4).
    """
    names = sorted({member.net for member in members if member.kind in ("marker", "label")})
    return names[0] if names else None


def _free_names(taken: set[str]) -> Iterator[str]:
    """net0, net1, ... without the names that the drawing already uses.

    The used names are the ports and every `net` field (METRICS 2: netN is no net name anywhere
    in the drawing). So a message never calls a drawn net by the name of another net of the
    netlist, and a pin without a position never joins a net without a name by chance.
    """
    for number in count():
        name = f"net{number}"
        if name not in taken:
            yield name


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


def compare_cells(a: Cell, b: Cell) -> list[str]:
    """Compare two cells as graphs. Returns one message for each difference, [] when they show the same circuit.

    `a` is the cell extracted from a drawing and `b` the netlist cell: the messages call
    them "the drawing" and "the netlist". The checks, in order:

    1. Both cells have the same device names. Each device has the same kind and the same
       pin names in the same order.
    2. Two pins share a net in `a` exactly when they share a net in `b`.
    3. Both cells have the same ports, and the net of each port has the same pins.

    Checks 2 and 3 look at the pins that both cells have, so that a missing device is reported once.
    The names of nets that are not ports, `model`, `params` and `Coupling` lines are not compared.
    """
    common = _common_devices(a, b)
    drawn, listed = _pin_nets(a, common), _pin_nets(b, common)
    pins = [pin for pin in listed if pin in drawn]  # the pins of both cells, in netlist order
    return _compare_devices(a, b) + _compare_nets(pins, drawn, listed) + _compare_ports(a, b, pins, drawn, listed)


def same_circuit(a: Cell, b: Cell) -> bool:
    """True when `compare_cells` finds no difference."""
    return not compare_cells(a, b)


def _common_devices(a: Cell, b: Cell) -> set[str]:
    """The device names that each cell holds exactly once."""
    once_a = {name for name, number in Counter(device.name for device in a.devices).items() if number == 1}
    once_b = {name for name, number in Counter(device.name for device in b.devices).items() if number == 1}
    return once_a & once_b


def _compare_devices(a: Cell, b: Cell) -> list[str]:
    """Check 1: the same device names, kinds and pin names."""
    in_a, in_b = Counter(device.name for device in a.devices), Counter(device.name for device in b.devices)
    messages = []
    for name in dict.fromkeys([*in_b, *in_a]):  # netlist order, then the extra devices of the drawing
        if not in_a[name]:
            messages.append(f"device {name!r} of the netlist is not in the drawing")
        elif not in_b[name]:
            messages.append(f"device {name!r} of the drawing is not in the netlist")
        elif in_a[name] != in_b[name]:
            messages.append(f"the drawing has {in_a[name]} devices named {name!r}, the netlist {in_b[name]}")
    drawn = {device.name: device for device in a.devices}
    for device in b.devices:
        other = drawn.get(device.name)
        if other is None or in_a[device.name] != 1 or in_b[device.name] != 1:
            continue
        if other.kind != device.kind:
            messages.append(f"device {device.name!r} is a {other.kind} in the drawing and a {device.kind} in the netlist")
        if list(other.pins) != list(device.pins):
            messages.append(
                f"device {device.name!r} has the pins {list(other.pins)} in the drawing and {list(device.pins)} in the netlist"
            )
    return messages


def _pin_nets(cell: Cell, names: set[str]) -> dict[PinRef, str]:
    """(device, pin) -> net, for the devices with the given names."""
    return {(device.name, pin): net for device in cell.devices if device.name in names for pin, net in device.pins.items()}


def _compare_nets(pins: list[PinRef], drawn: dict[PinRef, str], listed: dict[PinRef, str]) -> list[str]:
    """Check 2: each netlist net is one drawn net, and each drawn net is one netlist net."""
    messages = []
    for net, net_pins in _by_net(pins, listed).items():
        pieces = _by_net(net_pins, drawn)
        if len(pieces) > 1:
            messages.append(f"the netlist net {net!r} is split into {len(pieces)} drawn nets: {_describe(pieces)}")
    for net, net_pins in _by_net(pins, drawn).items():
        parts = _by_net(net_pins, listed)
        if len(parts) > 1:
            messages.append(f"the drawn net {net!r} joins {len(parts)} netlist nets: {_describe(parts)}")
    return messages


def _compare_ports(
    a: Cell, b: Cell, pins: list[PinRef], drawn: dict[PinRef, str], listed: dict[PinRef, str]
) -> list[str]:
    """Check 3: the same ports, and the same pins on the net of each port.

    A port whose name the drawing gives to no pin fails even if its wires are right. That is
    the case when the drawing has no marker and no label of that name on the net, or when a
    short gives the net another name. For a port with pins in both cells the message names only
    the pins that differ: a port such as VSS may have dozens.
    """
    messages = []
    if a.ports != b.ports:
        messages.append(f"the ports are {a.ports} in the drawing and {b.ports} in the netlist")
    with_pins = {net for net, members in a.nets().items() if members}
    drawn_nets, listed_nets = _by_net(pins, drawn), _by_net(pins, listed)
    for port in b.ports:
        if port not in a.ports:
            continue
        mine, theirs = drawn_nets.get(port, []), listed_nets.get(port, [])
        if mine == theirs:
            continue
        if port in with_pins:
            missing = [pin for pin in theirs if pin not in mine]
            extra = [pin for pin in mine if pin not in theirs]
            parts = [f"lacks the pins {_pin_list(missing)}"] if missing else []
            parts += [f"has the extra pins {_pin_list(extra)}"] if extra else []
            messages.append(f"the port {port!r} {' and '.join(parts)} in the drawing")
        else:
            places = _by_net(theirs, drawn)
            where = "net" if len(places) == 1 else "nets"
            messages.append(f"the drawing gives the name of the port {port!r} to no pin: its pins are in the drawn {where} {_describe(places)}")
    return messages


def _by_net(pins: list[PinRef], nets: dict[PinRef, str]) -> dict[str, list[PinRef]]:
    """Net -> its pins, for the given pins, in their order."""
    groups: dict[str, list[PinRef]] = {}
    for pin in pins:
        groups.setdefault(nets[pin], []).append(pin)
    return groups


def _describe(nets: dict[str, list[PinRef]]) -> str:
    """For example "'net3' (XM1.D, R1.2), 'out' (R2.1)"."""
    return ", ".join(f"{net!r} ({_pin_list(pins)})" for net, pins in nets.items())


def _pin_list(pins: list[PinRef]) -> str:
    """For example "XM1.D, R1.2", or "none"."""
    return ", ".join(f"{device}.{pin}" for device, pin in pins) if pins else "none"
