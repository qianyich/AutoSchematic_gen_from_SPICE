"""Synthetic T3 compatibility checks; no benchmark data, checkpoint or inference."""
import copy
from dataclasses import asdict
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import types
import xml.etree.ElementTree as ET

import pytest

from schemgen import layered_layout as layered, router, simple_layout
from schemgen.agreement import check_validity
from schemgen.circuit import Cell, Coupling, Device, Netlist
from schemgen.compare import extract_cell, same_circuit
from schemgen.gnn_data import circuit_graph, drawing_labels
from schemgen.metrics import layout_metrics
from schemgen.render import render_schematic
from schemgen.schematic import Drawing, load_schematic, schematic_to_json, transform_point
from schemgen.spectre import read_spectre

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / 'fixtures'


def load_module(path, name, source_path=None):
    module = types.ModuleType(name)
    module.__file__ = str(source_path or path)
    exec(compile(path.read_text(encoding='utf-8'), module.__file__, 'exec'), module.__dict__)
    return module


legacy = load_module(FIXTURES / 'layered_layout_legacy.py', 'layered_legacy')


def mos(name, kind, drain, gate, source, bulk=None):
    return Device(name, kind, dict(D=drain, G=gate, S=source, B=bulk or source))


def resistor(name, a, b):
    return Device(name, 'resistor', {'1': a, '2': b})


def circuit(devices, ports=()):
    cell = Cell('dut', list(ports), elements=devices)
    return Netlist({'dut': cell}, 'dut')


def examples():
    return [
        circuit([]),
        circuit([resistor('R', 'VIN', 'VOUT')], ['VIN', 'VOUT']),
        circuit([mos('P', 'pmos', 'a', 'VIN', 'VDD'), mos('P2', 'pmos', 'OUT', 'bias', 'a'),
                 mos('N2', 'nmos', 'OUT', 'bias', 'b'), mos('N', 'nmos', 'b', 'VIN', 'VSS')], ['VIN', 'OUT', 'VDD', 'VSS', 'bias']),
        circuit([resistor('A', 'a', 'b'), resistor('B', 'b', 'c'), resistor('C', 'c', 'a')]),
        circuit([resistor('A', 'a', 'b'), resistor('B', 'c', 'd')]),
        circuit([Device('V', 'vsource', {'+': 'VDD', '-': 'VSS'}), resistor('R', 'a', 'b')]),
        circuit([resistor('A', 'a', 'VSS'), resistor('B', 'a', 'b'), resistor('C', 'b', 'c')]),
        circuit([resistor('A', 'VDD', 'a'), resistor('B', 'a', 'b')]),
        circuit([Device('U', 'block', {str(i): f'n{i}' for i in range(1, 42)}),
                 resistor('R', 'VDD', 'a'), resistor('G', 'b', 'VSS'),
                 Device('L1', 'inductor', {'1': 'a', '2': 'b'}), Device('L2', 'inductor', {'1': 'a', '2': 'b'}),
                 Coupling('K', ('L1', 'L2'), '0.9')]),
        read_spectre('subckt dut OUT INP INN\nU (OUT INP INN) opamp\nends dut\n'),
    ]


@pytest.mark.parametrize('netlist', examples())
def test_original_algorithm_parity_and_component_nonoverlap(netlist):
    before = copy.deepcopy(netlist)
    cell = netlist.top_cell
    positions = layered.layered_placement(cell)
    assert positions == legacy.layered_placement(cell)
    assert positions == layered.layered_placement(cell)
    assert set(positions) == set(range(len(cell.devices)))
    devices = []
    for i, d in enumerate(cell.devices):
        x, y, rotation, mirror = positions[i]
        assert x % 10 == y % 10 == 0 and rotation == 0 and mirror is False
        devices.append(simple_layout.place_symbol(d.name, d.kind, d.pins, (x, y), rotation, mirror, model=d.model))
    assert layout_metrics(Drawing(cell.name, devices=devices))['overlaps'] == 0
    assert netlist == before


@pytest.mark.parametrize('netlist', examples()[:8])
def test_layered_grid_router_identity_exact_extraction_and_determinism(netlist):
    before = copy.deepcopy(netlist)
    positions = layered.layered_placement(netlist.top_cell)
    schematic = layered.generate_from_positions(netlist, 'synthetic', positions)
    drawing = schematic.cells[netlist.top]
    assert check_validity(schematic, netlist) == []
    assert same_circuit(extract_cell(drawing), netlist.top_cell)
    assert [(d.name, [(p.name, p.net) for p in d.pins]) for d in drawing.devices] == [
        (d.name, list(d.pins.items())) for d in netlist.top_cell.devices]
    assert [d.position for d in drawing.devices] == [positions[i][:2] for i in range(len(positions))]
    assert layout_metrics(drawing)['overlaps'] == 0
    assert schematic_to_json(schematic) == schematic_to_json(layered.generate_from_positions(netlist, 'synthetic', positions))
    assert '<svg' in render_schematic(schematic)
    assert netlist == before


def test_pin_semantics_rail_layers_barycenter_and_port_conventions():
    cell = circuit([mos('P', 'pmos', 'a', 'g', 'VDD'), mos('C', 'nmos', 'b', 'VDD', 'c', 'VDD'),
                    mos('N', 'nmos', 'd', 'g', 'VSS')], ['unused']).top_cell
    nets = layered.pin_incidence(cell)
    assert nets['VDD'] == [(0, 'S'), (0, 'B'), (1, 'G'), (1, 'B')]
    assert nets['unused'] == []
    layers = layered._layers(cell, nets)
    assert layers[0] < layers[1] < layers[2]
    cell = circuit([resistor('A', 'a', 'x'), resistor('B', 'b', 'y'),
                    resistor('C', 'b', 'z'), resistor('D', 'a', 'w')]).top_cell
    rows = layered._order_rows(cell, layered.pin_incidence(cell), {0: 0, 1: 0, 2: 1, 3: 1})
    assert [{0: 3, 1: 2}[i] for i in rows[0]] == rows[1]
    netlist = circuit([resistor('out', 'VOUT', 'a'), resistor('mid', 'a', 'b'), resistor('in', 'VIN', 'b')], ['VIN', 'VOUT'])
    p = layered.layered_placement(netlist.top_cell)
    assert p[2][0] < p[1][0] < p[0][0]
    drawing = layered.generate_from_positions(netlist, 'synthetic', p).cells['dut']
    assert [p.direction for p in drawing.ports] == ['input', 'output']


@pytest.mark.parametrize('rotation,mirror', [(r, m) for r in (0, 90, 180, 270) for m in (False, True)])
def test_absolute_frames_master_and_rendered_output_apex(rotation, mirror):
    netlist = read_spectre('subckt dut OUT INP INN\nX (OUT INP INN) opamp\nends dut\n')
    before = copy.deepcopy(netlist)
    origin = (-130, 270)
    schematic = layered.generate_from_positions(netlist, 'synthetic', {0: (*origin, rotation, mirror)})
    placed = schematic.cells['dut'].devices[0]
    expected = {name: tuple(transform_point(p, origin, rotation, mirror))
                for name, p in {'1': (20, 0), '2': (-20, -10), '3': (-20, 10)}.items()}
    assert placed.position == origin and placed.rotation == rotation and placed.mirror == mirror
    assert {p.name: p.position for p in placed.pins} == expected
    assert [(p.name, p.net) for p in placed.pins] == [('1', 'OUT'), ('2', 'INP'), ('3', 'INN')]
    root = ET.fromstring(render_schematic(schematic))
    triangle = next(x for x in root.iter() if x.tag.endswith('polygon') and len(x.attrib['points'].split()) == 3)
    apex = tuple(float(x) for x in triangle.attrib['points'].split()[1].split(','))
    assert apex == expected['1']
    assert check_validity(schematic, netlist) == []
    assert same_circuit(extract_cell(schematic.cells['dut']), netlist.top_cell)
    assert netlist == before


@pytest.mark.parametrize('kind,master', [('block', 'box'), ('block', 'bias'), ('block', 'OPAMP'), ('subckt', 'opamp')])
def test_unknown_signatures_stay_generic(kind, master):
    n = circuit([Device('U', kind, {'1': 'OUT', '2': 'INP', '3': 'INN'}, model=master)], ['OUT', 'INP', 'INN'])
    p = layered.layered_placement(n.top_cell)
    result = layered.generate_from_positions(n, 'synthetic', p).cells['dut'].devices[0]
    expected = simple_layout.place_symbol('U', kind, n.top_cell.devices[0].pins, p[0][:2], 0, False, model=master)
    assert result == expected
    assert result.pins[0].position != (p[0][0] + 20, p[0][1])


def test_provider_height_gets_model_and_grid_router_options_are_explicit(monkeypatch):
    n = examples()[-1]
    seen = []
    original = layered.symbol
    def symbol(kind, pins, **kwargs):
        seen.append(kwargs['model'])
        return original(kind, pins, **kwargs)
    monkeypatch.setattr(layered, 'symbol', symbol)
    p = layered.layered_placement(n.top_cell)
    assert seen == ['opamp']
    calls = []
    native = router.schematic_from_devices
    def routed(netlist, name, devices, options, **kwargs):
        calls.append(options)
        return native(netlist, name, devices, options, **kwargs)
    monkeypatch.setattr(router, 'schematic_from_devices', routed)
    options = router.RouterOptions.from_config()
    layered.generate_from_positions(n, 'explicit', p, router_options=options)
    layered.generate_from_positions(n, 'shared_default', p)
    assert calls[0] is options and asdict(calls[1]) == asdict(options)


def test_hidden_bulk_annotation_and_overlap_detection():
    n = circuit([mos('M', 'nmos', 'VOUT', 'VIN', 'tail'), resistor('R', 'tail', 'VSS')], ['VIN', 'VOUT', 'VSS'])
    schematic = layered.generate_from_positions(n, 'synthetic', layered.layered_placement(n.top_cell))
    drawing = schematic.cells['dut']
    assert sum(label.net == 'tail' for label in drawing.labels) == 1
    assert same_circuit(extract_cell(drawing), n.top_cell)
    assert check_validity(schematic, n) == []
    # An intentionally overlapping fixture verifies that the metric detects it.
    ds = [simple_layout.place_symbol(d.name, d.kind, d.pins, (0, 0), 0, False, model=d.model) for d in n.top_cell.devices]
    assert layout_metrics(Drawing('dut', devices=ds))['overlaps'] > 0
    for bad in ({}, {0: (0, 0, 0, False)}, {0: (0, 0, 0, False), 1: (100, 0, 0, False), 2: (200, 0, 0, False)}):
        with pytest.raises(ValueError, match='exactly the device indices'):
            layered.generate_from_positions(n, 'bad', bad)


def test_hash_seed_determinism():
    code = "from schemgen.circuit import Cell,Device;from schemgen.layered_layout import layered_placement;import json;c=Cell('dut',elements=[Device(str(i),'resistor',{'1':str(i%4),'2':str((i+1)%4)}) for i in range(12)]);print(json.dumps(layered_placement(c)))"
    outputs = [subprocess.check_output([sys.executable, '-B', '-c', code], env=dict(os.environ, PYTHONPATH=str(ROOT/'src'), PYTHONHASHSEED=seed), text=True) for seed in ('1', '42', '999')]
    assert outputs[0] == outputs[1] == outputs[2]


def cli_fixture(tmp_path, network='opamp'):
    text = ('subckt dut OUT INP INN\nU (OUT INP INN) opamp\nends dut\n' if network == 'opamp' else
            'subckt dut VIN VOUT VDD VSS\nP (VOUT VIN VDD VDD) pmos\nN (VOUT VIN VSS VSS) nmos\nR (VOUT VSS) resistor\nends dut\n')
    n = read_spectre(text)
    graph = circuit_graph(n.top_cell)
    placed = [simple_layout.place_symbol(d.name, d.kind, d.pins, (100*i, 100), 0, False, model=d.model)
              for i, d in enumerate(n.top_cell.devices)]
    record = dict(id='synthetic', graph=graph, labels=drawing_labels(graph, Drawing('dut', devices=placed)))
    pred = tmp_path/'pred.json';pred.write_text(json.dumps([simple_layout.one_hot_prediction(record)]))
    records = tmp_path/'records.jsonl';records.write_text(json.dumps(record)+'\n')
    return n, pred, records


def invoke(module, monkeypatch, tmp_path, arguments, netlist, label):
    # list_cases is replaced before main; no downloaded benchmark is ever opened.
    monkeypatch.setattr(module, 'list_cases', lambda _: [types.SimpleNamespace(name='synthetic', netlist=lambda: copy.deepcopy(netlist))])
    out = tmp_path/label
    monkeypatch.setattr(sys, 'argv', ['generate_core40.py', '--bench', str(tmp_path/'synthetic-only'), '--out', str(out), *arguments])
    assert module.main() == 0
    return load_schematic(out/'synthetic.json'), out


@pytest.mark.parametrize('network', ['opamp', 'cmos'])
@pytest.mark.parametrize('arguments', [
    ['--mode','grid'], ['--mode','grid','--router','grid'],
    ['--mode','gnn'], ['--mode','gnn','--router','grid'],
    ['--mode','gnn','--gate-rule'], ['--mode','gnn','--gate-rule','--router','grid'],
    ['--mode','gnn','--placer','solver'], ['--mode','gnn','--placer','solver','--router','grid'],
    ['--mode','oracle','--router','grid'], ['--mode','oracle','--placer','solver','--router','grid'],
])
def test_existing_cli_modes_match_frozen_pre_port_pipeline(tmp_path, monkeypatch, arguments, network):
    n, pred, records = cli_fixture(tmp_path, network)
    current = load_module(ROOT/'scripts/generate_core40.py', 'current_cli')
    original = load_module(FIXTURES/'generate_core40_before_t3.py', 'old_cli', ROOT/'scripts/generate_core40.py')
    args = [*arguments, '--predictions', str(pred), '--records', str(records)]
    if '--placer' in args:args += ['--set', 'workers=1', 'time_limit=0.1']
    before, _ = invoke(original, monkeypatch, tmp_path, args, n, 'before')
    after, _ = invoke(current, monkeypatch, tmp_path, args, n, 'after')
    assert schematic_to_json(before) == schematic_to_json(after)
    assert render_schematic(before) == render_schematic(after)
    assert check_validity(after, n) == []
    assert same_circuit(extract_cell(after.cells['dut']), n.top_cell)


def test_three_modes_use_identical_grid_api_and_options(tmp_path, monkeypatch):
    n, pred, records = cli_fixture(tmp_path)
    calls = []
    native = router.schematic_from_devices
    def spy(netlist, name, devices, options, **kwargs):
        calls.append(asdict(options))
        return native(netlist, name, devices, options, **kwargs)
    def forbidden(*args, **kwargs):raise AssertionError('legacy simple router invoked')
    monkeypatch.setattr(router, 'schematic_from_devices', spy)
    monkeypatch.setattr(simple_layout, 'route', forbidden)
    cli = load_module(ROOT/'scripts/generate_core40.py', 'shared_cli')
    for mode in ('grid', 'layered', 'gnn'):
        args = ['--mode', mode, '--router', 'grid', '--config', str(ROOT/'configs/layout.json'), '--router-set', 'bend_cost=3.0']
        if mode == 'gnn':args += ['--predictions', str(pred), '--placer', 'solver', '--set', 'workers=1', 'time_limit=0.1']
        schematic, _ = invoke(cli, monkeypatch, tmp_path, args, n, mode)
        assert '<svg' in render_schematic(schematic)
        assert check_validity(schematic, n) == []
        assert same_circuit(extract_cell(schematic.cells['dut']), n.top_cell)
        if mode == 'layered':
            assert schematic.source == 'layered-layout'
            assert schematic.cells['dut'].devices[0].position == layered.layered_placement(n.top_cell)[0][:2]
    assert len(calls) == 3 and all(c == asdict(router.RouterOptions.from_config()) for c in calls)


@pytest.mark.parametrize('arguments', [
    ['--mode','layered'], ['--mode','layered','--router','simple'],
    ['--mode','layered','--router','grid','--placer','solver'],
    ['--mode','layered','--router','grid','--gate-rule'],
])
def test_layered_cli_rejects_legacy_or_conflicting_arguments_before_data(tmp_path, monkeypatch, arguments):
    cli = load_module(ROOT/'scripts/generate_core40.py', 'invalid_cli')
    monkeypatch.setattr(cli, 'list_cases', lambda _: pytest.fail('must not open any dataset'))
    monkeypatch.setattr(sys, 'argv', ['generate_core40.py', '--out', str(tmp_path/'not-written'), *arguments])
    with pytest.raises(SystemExit) as exc:cli.main()
    assert exc.value.code == 2
    assert not (tmp_path/'not-written').exists()


@pytest.mark.parametrize('mode', ['grid', 'layered', 'gnn'])
def test_cli_subprocess_on_synthetic_spectre_only(tmp_path, mode):
    text = 'subckt dut OUT INP INN VSS\nU (OUT INP INN) opamp\nR (OUT INN) resistor\nG (INN VSS) resistor\nends dut\n'
    n = read_spectre(text)
    case = tmp_path/'bench/cases/synthetic/synthetic'
    case.mkdir(parents=True)
    (case/'netlist.scs').write_text(text, encoding='utf-8')
    out = tmp_path/'output'
    command = [sys.executable, '-B', str(ROOT/'scripts/generate_core40.py'), '--bench', str(tmp_path/'bench'),
               '--mode', mode, '--router', 'grid', '--out', str(out)]
    if mode == 'gnn':
        devices = [simple_layout.place_symbol(d.name, d.kind, d.pins, (100*i, 100), 0, False, model=d.model)
                   for i, d in enumerate(n.top_cell.devices)]
        record = dict(id='synthetic', graph=circuit_graph(n.top_cell), labels=drawing_labels(circuit_graph(n.top_cell), Drawing('dut', devices=devices)))
        pred = tmp_path/'pred.json'
        pred.write_text(json.dumps([simple_layout.one_hot_prediction(record)]))
        command += ['--predictions', str(pred), '--placer', 'solver', '--set', 'workers=1', 'time_limit=0.1']
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, sys.path)))
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    schematic = load_schematic(out/'synthetic.json')
    assert check_validity(schematic, n) == []
    assert same_circuit(extract_cell(schematic.cells['dut']), n.top_cell)
    assert '<svg' in render_schematic(schematic)
    if mode == 'layered':
        assert {i:d.position for i,d in enumerate(schematic.cells['dut'].devices)} == {
            i:p[:2] for i,p in layered.layered_placement(n.top_cell).items()}
