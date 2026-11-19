"""The vocabularies that the dataset files and the model share.

Kinds and pin roles are the inputs. Orientations and relations are the labels.
docs/GNN.md section 2 explains each of them.
"""

from __future__ import annotations

# Device kinds of FORMAT 1.2, in a fixed order for the one-hot input.
KINDS = (
    "nmos",
    "pmos",
    "npn",
    "pnp",
    "resistor",
    "capacitor",
    "inductor",
    "diode",
    "vsource",
    "isource",
    "vcvs",
    "vccs",
    "switch",
    "bsource",
    "subckt",
    "block",
)

# Pin roles: the pin name together with the family of its device, so that the gate of a MOS
# and pin 1 of a resistor are different edge types. A block keeps its first 8 pin numbers.
BLOCK_ROLES = 8
ROLES = (
    "mos_D",
    "mos_G",
    "mos_S",
    "mos_B",
    "bjt_C",
    "bjt_B",
    "bjt_E",
    "bjt_S",
    "two_1",
    "two_2",
    "diode_A",
    "diode_K",
    "source_+",
    "source_-",
    "control_+",
    "control_-",
    *(f"block_{number}" for number in range(1, BLOCK_ROLES + 1)),
    "block_more",
    "subckt_pin",
)

# Orientation classes: (direction, side) of schemgen.agreement.orientation_class, written as
# "up|-1". Side "x" means that the device has no third pin, so only the direction is known.
DIRECTIONS = ("right", "left", "down", "up")
SIDES = ("1", "-1", "0", "x")
ORIENTATIONS = tuple(f"{direction}|{side}" for direction in DIRECTIONS for side in SIDES)

# Pair labels, for the second device as seen from the first.
RELATIONS = ("left", "right", "above", "below")  # schemgen.agreement.relation, the rule of S_rel
HORIZONTAL = ("left", "same", "right")  # column order
VERTICAL = ("above", "same", "below")  # row order

HEADS = ("orient", "rel", "h3", "v3", "sym")
HEAD_CLASSES = {
    "orient": ORIENTATIONS,
    "rel": RELATIONS,
    "h3": HORIZONTAL,
    "v3": VERTICAL,
    "sym": ("no", "yes"),
}


def role_of(kind: str, pin: str) -> str:
    """The role of pin `pin` of a device of kind `kind`. Every role is in ROLES."""
    if kind in ("nmos", "pmos"):
        return f"mos_{pin}"
    if kind in ("npn", "pnp"):
        return f"bjt_{pin}"
    if kind == "diode":
        return f"diode_{pin}"
    if kind == "subckt":
        return "subckt_pin"
    if kind == "block":
        return f"block_{pin}" if pin.isdigit() and int(pin) <= BLOCK_ROLES else "block_more"
    if pin in ("C+", "C-"):
        return "control_" + pin[1]
    if pin in ("+", "-"):
        return "source_" + pin
    return "two_" + pin  # pins 1 and 2 of R, C, L and of a switch
