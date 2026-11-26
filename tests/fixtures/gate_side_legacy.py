"""Original gate loop regression oracle; helper behavior follows current T6.
Captured before Phase 4B. This is test-only code, never a runtime policy.
"""
from __future__ import annotations
from schemgen.circuit import Cell
from schemgen.solver import CONTROL_PIN, _class_with_control, _control_wire


def _gate_sides(cell: Cell, prediction: dict, xy: dict, classes: list[str], mode: str, symbols) -> list[str]:
    if mode == "none":
        return classes
    devices = cell.devices
    result = list(classes)
    done = set()
    scored = sorted(zip(prediction["probs"]["sym"], prediction["pairs"]), key=lambda item: -item[0][1])
    for probabilities, (i, j) in scored:
        if probabilities[1] <= 0.5:
            break
        a, b = devices[i], devices[j]
        control = CONTROL_PIN.get(a.kind)
        if control is None or a.kind != b.kind or i in done or j in done or xy[i][1] != xy[j][1] or xy[i][0] == xy[j][0]:
            continue
        left, right = (i, j) if xy[i][0] < xy[j][0] else (j, i)
        shared = a.pins.get(control) == b.pins.get(control)
        choices = []
        for inwards in ((shared,) if mode == "rule" else (shared, not shared)):
            trial = list(result)
            ok = True
            for k, side in ((left, "right" if inwards else "left"), (right, "left" if inwards else "right")):
                found = _class_with_control(devices[k], trial[k].split("|")[0], side)
                if found is None:
                    ok = False
                    break
                trial[k] = found
            if ok:
                choices.append(trial)
        if not choices:
            continue
        if len(choices) > 1:
            nets = {a.pins[control], b.pins[control]}
            choices.sort(key=lambda trial: _control_wire(cell, xy, trial, nets))  # stable: the rule wins ties
        result = choices[0]
        done.update((i, j))
    return result
