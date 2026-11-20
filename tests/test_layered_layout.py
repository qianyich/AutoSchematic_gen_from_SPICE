"""Dependency-free T3 regression tests: python -m unittest discover -s tests -v."""

import copy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from benchmark_t3_core40 import audit_schematic
from schemgen.agreement import check_validity, orientation_class
from schemgen.circuit import Cell, Coupling, Device, Netlist
from schemgen.compare import extract_cell, same_circuit
from schemgen.layered_layout import (
    _layers, _order_rows, generate_from_positions, layered_placement, pin_incidence,
)
from schemgen.schematic import load_schematic, schematic_to_json
from schemgen.simple_layout import place_symbol
from schemgen.spectre import read_spectre


def mos(name, kind, drain, gate, source, bulk=None):
    return Device(name, kind, dict(D=drain, G=gate, S=source, B=bulk or source))


def resistor(name, a, b):
    return Device(name, "resistor", {"1": a, "2": b})


def circuit(devices, ports=()):
    cell = Cell("dut", list(ports), elements=devices)
    return Netlist({"dut": cell}, "dut")


class LayeredTests(unittest.TestCase):
    def assert_layout(self, netlist):
        before = copy.deepcopy(netlist)
        cell = netlist.top_cell
        positions = layered_placement(cell)
        self.assertEqual(set(positions), set(range(len(cell.devices))))
        for x, y, rotation, mirror in positions.values():
            self.assertEqual((x % 10, y % 10), (0, 0))
            self.assertIn(rotation, (0, 90, 180, 270))
            self.assertIsInstance(mirror, bool)
        drawing = generate_from_positions(netlist, "test", positions)
        self.assertEqual(check_validity(drawing, netlist), [])
        devices = drawing.cells[cell.name].devices
        for i, a in enumerate(devices):
            self.assertEqual(a.position, positions[i][:2])  # no accidental * PITCH
            self.assertEqual([(p.name, p.net) for p in a.pins], list(cell.devices[i].pins.items()))
            for b in devices[i + 1:]:
                self.assertTrue(a.box[2] < b.box[0] or b.box[2] < a.box[0] or a.box[3] < b.box[1] or b.box[3] < a.box[1])
        self.assertTrue(same_circuit(extract_cell(drawing.cells[cell.name]), cell))
        self.assertEqual(netlist, before)
        self.assertEqual(schematic_to_json(drawing), schematic_to_json(generate_from_positions(netlist, "test", layered_placement(cell))))
        return positions, drawing.cells[cell.name]

    def test_empty_and_single(self):
        self.assertEqual(layered_placement(Cell("empty")), {})
        self.assert_layout(circuit([]))
        self.assert_layout(circuit([resistor("R", "VIN", "VOUT")], ["VIN", "VOUT"]))

    def test_supply_chain_and_default_orientations(self):
        netlist = circuit([
            mos("P", "pmos", "a", "VIN", "VDD"),
            mos("Pstack", "pmos", "VOUT", "bias", "a"),
            mos("Nstack", "nmos", "VOUT", "bias", "b"),
            mos("N", "nmos", "b", "VIN", "VSS"),
        ], ["VIN", "VOUT", "VDD", "VSS", "bias"])
        p, drawing = self.assert_layout(netlist)
        self.assertLess(p[0][1], p[1][1])
        self.assertLess(p[1][1], p[2][1])
        self.assertLess(p[2][1], p[3][1])
        self.assertEqual(orientation_class(drawing.devices[0])[0], "down")
        self.assertEqual(orientation_class(drawing.devices[3])[0], "up")

    def test_pin_incidence_preserves_diode_connection_and_unused_port(self):
        cell = circuit([mos("M", "nmos", "bias", "bias", "VSS")], ["unused"]).top_cell
        self.assertEqual(pin_incidence(cell)["bias"], [(0, "D"), (0, "G")])
        self.assertEqual(pin_incidence(cell)["VSS"], [(0, "S"), (0, "B")])
        self.assertEqual(pin_incidence(cell)["unused"], [])

    def test_gate_and_bulk_do_not_anchor_layers(self):
        cell = circuit([
            mos("top", "pmos", "a", "x", "VDD"),
            mos("control", "nmos", "b", "VDD", "c", "VDD"),
            mos("bottom", "nmos", "d", "x", "VSS"),
        ]).top_cell
        layers = _layers(cell, pin_incidence(cell))
        self.assertLess(layers[0], layers[1])
        self.assertLess(layers[1], layers[2])

    def test_barycenter_removes_two_edge_inversion(self):
        cell = circuit([resistor("A", "a", "x"), resistor("B", "b", "y"),
                        resistor("C", "b", "z"), resistor("D", "a", "w")]).top_cell
        rows = _order_rows(cell, pin_incidence(cell), {0: 0, 1: 0, 2: 1, 3: 1})
        linked = {0: 3, 1: 2}
        self.assertEqual([linked[i] for i in rows[0]], rows[1])

    def test_port_convention(self):
        p, drawing = self.assert_layout(circuit([
            resistor("out", "VOUT", "a"), resistor("middle", "a", "b"),
            resistor("in", "VIN", "b"),
        ], ["VIN", "VOUT"]))
        self.assertLess(p[2][0], p[1][0])
        self.assertLess(p[1][0], p[0][0])
        self.assertEqual([p.direction for p in drawing.ports], ["input", "output"])

    def test_fallbacks_cycles_both_rails_and_ground_only(self):
        examples = [
            [resistor("A", "a", "b"), resistor("B", "b", "c"), resistor("C", "c", "a")],
            [resistor("A", "a", "b"), resistor("B", "c", "d")],
            [Device("V", "vsource", {"+": "VDD", "-": "VSS"}), resistor("R", "a", "b")],
            [resistor("A", "a", "VSS"), resistor("B", "a", "b"), resistor("C", "b", "c")],
            [resistor("A", "VDD", "a"), resistor("B", "a", "b")],
        ]
        for devices in examples:
            with self.subTest(devices=devices):
                self.assert_layout(circuit(devices))

    def test_large_blocks_and_coupling_are_not_devices(self):
        block = Device("U", "block", {str(i): f"n{i}" for i in range(1, 42)})
        netlist = circuit([block, resistor("R", "VDD", "a"), resistor("G", "b", "VSS"),
                           Device("L1", "inductor", {"1": "a", "2": "b"}),
                           Device("L2", "inductor", {"1": "a", "2": "b"}),
                           Coupling("K", ("L1", "L2"), "0.9")])
        self.assert_layout(netlist)

    def test_absolute_adapter_retains_rotation_and_mirror(self):
        netlist = circuit([mos("M", "nmos", "out", "in", "VSS")], ["out", "in", "VSS"])
        drawing = generate_from_positions(netlist, "test", {0: (130, 270, 90, True)})
        self.assertEqual(drawing.cells["dut"].devices[0], place_symbol("M", "nmos", netlist.top_cell.devices[0].pins, (130, 270), 90, True))
        self.assertEqual(check_validity(drawing, netlist), [])
        with self.assertRaises(ValueError):
            generate_from_positions(netlist, "test", {})

    def test_hidden_bulk_on_wired_internal_net_keeps_its_name(self):
        netlist = circuit([
            mos("M", "nmos", "VOUT", "VIN", "tail"),
            resistor("R", "tail", "VSS"),
        ], ["VIN", "VOUT", "VSS"])
        _, drawing = self.assert_layout(netlist)
        self.assertEqual(sum(label.net == "tail" for label in drawing.labels), 1)
        # Existing routed/port names must not receive duplicate annotations.
        self.assertEqual(sum(label.net == "VIN" for label in drawing.labels), 1)

    def test_benchmark_audit_detects_terminal_corruption(self):
        netlist = circuit([resistor("R", "VIN", "VOUT")], ["VIN", "VOUT"])
        schematic = generate_from_positions(netlist, "test", layered_placement(netlist.top_cell))
        audit = audit_schematic(schematic, netlist)
        self.assertTrue(audit["terminals_preserved"])
        self.assertEqual(audit["extraction_differences"], [])
        schematic.cells["dut"].devices[0].pins[0].net = "wrong"
        audit = audit_schematic(schematic, netlist)
        self.assertFalse(audit["terminals_preserved"])
        self.assertTrue(audit["validity_problems"])

    def test_cli_layered_and_grid_without_records_or_predictions(self):
        text = "subckt dut VIN VOUT VDD VSS\nP (VOUT VIN VDD VDD) pmos\nN (VOUT VIN VSS VSS) nmos\nends dut\n"
        with tempfile.TemporaryDirectory() as tmp:
            bench = Path(tmp) / "bench"
            case = bench / "cases" / "synthetic" / "inverter"
            case.mkdir(parents=True)
            (case / "netlist.scs").write_text(text, encoding="utf-8")
            for mode in ("layered", "grid"):
                output = Path(tmp) / mode
                run = subprocess.run([sys.executable, str(ROOT / "scripts/generate_core40.py"), "--bench", str(bench), "--mode", mode, "--out", str(output)], capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                drawing = load_schematic(output / "inverter.json")
                self.assertEqual(check_validity(drawing, read_spectre(text)), [])
                self.assertEqual(drawing.source, "layered-layout" if mode == "layered" else "gnn-simple-layout")

    def test_determinism_across_python_hash_seeds(self):
        code = "from schemgen.circuit import Cell, Device; from schemgen.layered_layout import layered_placement; import json; c=Cell('dut', elements=[Device(str(i), 'resistor', {'1':str(i%4), '2':str((i+1)%4)}) for i in range(12)]); print(json.dumps(layered_placement(c)))"
        outputs = []
        for seed in ("1", "42", "999"):
            env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONHASHSEED=seed)
            outputs.append(subprocess.check_output([sys.executable, "-c", code], env=env, text=True))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[1], outputs[2])

    def test_benchmark_rejects_partial_dataset_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = Path(tmp) / "bench"
            case = bench / "cases" / "synthetic" / "single"
            case.mkdir(parents=True)
            (case / "netlist.scs").write_text("subckt dut a b\nR (a b) resistor\nends dut\n", encoding="utf-8")
            output = Path(tmp) / "results"
            run = subprocess.run([sys.executable, str(ROOT / "scripts/benchmark_t3_core40.py"), "--bench", str(bench), "--out", str(output)], capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("expected all 40 Core40 cases, found 1", run.stderr)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
