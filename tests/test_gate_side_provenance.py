"""Gate provenance must observe the frozen policy without extra evaluations."""
import copy
from dataclasses import asdict
import importlib.util
import inspect
import json
from pathlib import Path
import sys

import pytest
from schemgen import solver
from schemgen.gnn.vocab import HEAD_CLASSES,HEADS
from schemgen.spice import read_spice

ROOT=Path(__file__).parents[1]
FROZEN=ROOT/'tests/fixtures/gate_side_legacy.py'


@pytest.fixture(scope='module')
def legacy():
    spec=importlib.util.spec_from_file_location('gate_side_frozen_test',FROZEN)
    module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
    return module


def cell():
    return read_spice('''.subckt t VDD VSS ctl other a b c tail
XM1 a ctl tail VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
XM2 b ctl tail VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
XM3 c other tail VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
XP1 c ctl VDD VDD sky130_fd_pr__pfet_01v8 l=0.15 w=1 nf=1 m=1
R1 a b 1k
.ends t''').top_cell


def fixture(pairs=None,probabilities=None):
    c=cell();by={d.name:i for i,d in enumerate(c.devices)}
    pairs=pairs or [[by['XM1'],by['XM2']]]
    pred={'id':'synthetic','pairs':pairs,'probs':{'sym':[[1-p,p] for p in (probabilities or [.99]*len(pairs))]}}
    xy={i:(100*i,0) for i in range(len(c.devices))}
    classes=['down|1' if d.kind=='pmos' else 'down|x' if d.kind=='resistor' else 'up|-1' for d in c.devices]
    return c,by,pred,xy,classes


def run_case(args,mode='wire'):
    c,_,pred,xy,classes=args;trace={}
    before=copy.deepcopy((pred,xy,classes,c))
    off=solver._gate_sides(c,pred,xy,classes,mode,None)
    on=solver._gate_sides(c,pred,xy,classes,mode,None,trace=trace)
    assert on==off and (pred,xy,classes,c)==before
    json.dumps(trace,allow_nan=False)
    return on,trace


def test_default_off_does_not_read_optional_trace_metadata(legacy):
    class NoMetadataReads(dict):
        def get(self,*args):pytest.fail('Disabled tracing must not read optional metadata')
    c,_,p,xy,classes=fixture();p=NoMetadataReads(p)
    assert solver._gate_sides(c,p,xy,classes,'wire',None)==legacy._gate_sides(c,p,xy,classes,'wire',None)


@pytest.mark.parametrize('mode',['none','rule','wire','unrecognized_mode_preserves_old_wire_fallback'])
def test_original_function_equivalence_and_old_positional_api(legacy,mode):
    args=fixture();actual,trace=run_case(args,mode)
    c,_,p,xy,classes=args
    assert actual==legacy._gate_sides(c,p,xy,classes,mode,None)
    if mode=='none':assert trace['events']==[] and not trace['sorting_performed']


def test_none_does_not_evaluate_absent_prediction_or_positions():
    c,_,_,_,classes=fixture();trace={}
    assert solver._gate_sides(c,{}, {},classes,'none',None,trace=trace) is classes
    assert trace['stop_reason']=='policy_none' and trace['events']==[]


def test_stable_candidate_order_done_set_and_probability_boundary(legacy):
    _,by,_,_,_=fixture();i,j,k=[by[n] for n in ['XM1','XM2','XM3']]
    args=fixture([[i,k],[i,j],[j,k],[i,by['XP1']],[j,by['XP1']]],[.8,.8,.7,.5,.2])
    actual,t=run_case(args,'rule');events=t['events']
    assert [e['pair_indices'] for e in events]==args[2]['pairs'][:4]
    assert [e['processing_order'] for e in events]==list(range(4))
    assert events[0]['done_before']==[] and events[0]['done_after']==[i,k]
    assert events[0]['shared_control_net'] is False and events[0]['trials'][0]['inwards'] is False
    assert events[1]['skip_reason']=='device_i_already_done' and events[1]['checks']['device_j_unused'] is None
    assert events[2]['skip_reason']=='device_j_already_done'
    assert events[3]['skip_reason']=='symmetry_probability_not_above_half'
    assert events[3]['checks']['supported_control_kind'] is None and t['unvisited_candidates']==1
    assert actual==legacy._gate_sides(args[0],args[2],args[3],args[4],'rule',None)


@pytest.mark.parametrize('scenario,reason,unevaluated',[
    ('unsupported','unsupported_control_kind','same_device_kind'),
    ('kind','different_device_kinds','device_i_unused'),
    ('row','different_origin_rows','different_origin_column'),
    ('column','same_origin_column',None),
])
def test_eligibility_short_circuit_reasons(scenario,reason,unevaluated):
    c,by,p,xy,classes=fixture();i,j=by['XM1'],by['XM2']
    if scenario=='unsupported':i=by['R1']
    if scenario=='kind':j=by['XP1']
    if scenario=='row':xy[j]=(100,80)
    if scenario=='column':xy[j]=xy[i]
    p['pairs']=[[i,j]]
    _,trace=run_case((c,by,p,xy,classes));event=trace['events'][0]
    assert event['skip_reason']==reason and not event['selected'] and event['trials']==[]
    if unevaluated:assert event['checks'][unevaluated] is None
    assert event['shared_control_net'] is None


@pytest.mark.parametrize('reverse_columns',[False,True])
def test_trial_order_and_control_terminal_identities(reverse_columns):
    args=fixture()
    if reverse_columns:
        i,j=args[2]['pairs'][0];args[3][i],args[3][j]=args[3][j],args[3][i]
    _,trace=run_case(args);e=trace['events'][0]
    assert e['shared_control_net'] is True
    assert [t['inwards'] for t in e['trials']]==[True,False]
    assert [t['rule_preferred'] for t in e['trials']]==[True,False]
    assert all(t['feasible'] for t in e['trials'])
    assert [c['pin'] for c in e['control_terminals']]==['G','G']
    assert [c['net'] for c in e['control_terminals']]==['ctl','ctl']
    assert [a['requested_control_side'] for a in e['trials'][0]['device_attempts']]==['right','left']
    assert [a['device_index'] for a in e['trials'][0]['device_attempts']]==[e['left_index'],e['right_index']]


@pytest.mark.parametrize('costs,chosen,reason',[([9,3],1,'minimum_control_wire_hpwl'),([3,9],0,'minimum_control_wire_hpwl'),([7,7],0,'equal_hpwl_stable_rule_preference')])
def test_cost_calls_comparisons_and_ties_are_identical(legacy,monkeypatch,costs,chosen,reason):
    c,_,p,xy,classes=fixture();outputs=[];calls=[];trace={}
    for module,enabled in [(legacy,False),(solver,False),(solver,True)]:
        seen=[];values=iter(costs)
        def cost(cell,positions,trial,nets):
            seen.append((list(trial),set(nets)));return next(values)
        monkeypatch.setattr(module,'_control_wire',cost)
        kw={'trace':trace} if enabled else {}
        outputs.append(module._gate_sides(c,p,xy,classes,'wire',None,**kw));calls.append(seen)
    assert outputs[0]==outputs[1]==outputs[2] and calls[0]==calls[1]==calls[2] and len(calls[2])==2
    event=trace['events'][0]
    assert event['chosen_trial']==chosen and event['tie_breaking_reason']==reason
    assert [t['control_wire_hpwl'] for t in event['trials']]==costs
    assert all(t['hpwl_evaluated'] and t['cost_unavailable_reason'] is None for t in event['trials'])


def test_infeasible_trials_preserve_short_circuit_attempts_and_no_costs(legacy,monkeypatch):
    c,by,p,xy,classes=fixture()
    for k in [by['XM1'],by['XM2']]:classes[k]='right|-1'
    def forbidden(*args):raise AssertionError('policy must not evaluate a rejected trial cost')
    monkeypatch.setattr(solver,'_control_wire',forbidden)
    actual,trace=run_case((c,by,p,xy,classes))
    assert actual==legacy._gate_sides(c,p,xy,classes,'wire',None)
    e=trace['events'][0];assert e['skip_reason']=='no_feasible_trial' and e['done_after']==[]
    assert all(not t['feasible'] and not t['hpwl_evaluated'] and t['control_wire_hpwl'] is None for t in e['trials'])
    assert sorted(len(t['device_attempts']) for t in e['trials'])==[1,2]


def test_one_feasible_trial_never_evaluates_hpwl(legacy,monkeypatch):
    c,by,p,xy,classes=fixture();native=solver._class_with_control
    def limited(device,direction,side):
        return None if device.name=='XM2' and side=='left' else native(device,direction,side)
    def forbidden(*args):raise AssertionError('one feasible trial has no HPWL evaluation')
    for module in [legacy,solver]:monkeypatch.setattr(module,'_class_with_control',limited);monkeypatch.setattr(module,'_control_wire',forbidden)
    actual,trace=run_case((c,by,p,xy,classes))
    assert actual==legacy._gate_sides(c,p,xy,classes,'wire',None)
    e=trace['events'][0];assert e['chosen_trial']==1 and e['tie_breaking_reason']=='single_feasible_trial_no_cost_comparison'
    assert all(t['control_wire_hpwl'] is None and not t['hpwl_evaluated'] for t in e['trials'])


def test_selected_unchanged_pair_is_not_omitted_and_rule_cost_is_unavailable(monkeypatch):
    c,by,p,xy,classes=fixture()
    before=solver._gate_sides(c,p,xy,classes,'rule',None)
    monkeypatch.setattr(solver,'_control_wire',lambda *args:pytest.fail('rule mode must not evaluate costs'))
    _,trace=run_case((c,by,p,xy,before),'rule');e=trace['events'][0]
    assert e['selected'] and e['selected_but_unchanged'] and e['changes']==[]
    assert e['done_after']==e['pair_indices'] and e['trials'][0]['control_wire_hpwl'] is None


def test_class_lookup_evaluation_order_matches_original(legacy,monkeypatch):
    args=fixture();c,_,p,xy,classes=args;native=solver._class_with_control;calls=[]
    for module,enabled in [(legacy,False),(solver,False),(solver,True)]:
        seen=[]
        def observe(device,direction,side):
            seen.append((device.name,direction,side));return native(device,direction,side)
        monkeypatch.setattr(module,'_class_with_control',observe)
        module._gate_sides(c,p,xy,classes,'wire',None,**({'trace':{}} if enabled else {}));calls.append(seen)
    assert calls[0]==calls[1]==calls[2]


def test_solve_report_serialization_and_old_constructor():
    report=solver.SolveReport('OPTIMAL',1,2,[],3.0,1.2)
    assert report.gate_side_trace is None
    _,trace=run_case(fixture());report.gate_side_trace=trace
    assert json.loads(json.dumps(asdict(report),allow_nan=False))['gate_side_trace']==trace
    param=inspect.signature(solver.solve).parameters['trace_gate_side']
    assert param.default is False and param.kind is inspect.Parameter.KEYWORD_ONLY


def test_public_solve_tracing_on_off_and_placement_api():
    c=read_spice('''.subckt t VDD VSS ctl out
XM1 out ctl VSS VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
XM2 out ctl VSS VSS sky130_fd_pr__nfet_01v8 l=0.15 w=1 nf=1 m=1
.ends t''').top_cell
    pairs=[[0,1]];classes={h:list(HEAD_CLASSES[h]) for h in HEADS}
    orient=[float(x=='up|-1') for x in classes['orient']]
    p=dict(id='api_fixture',devices=[d.name for d in c.devices],pairs=pairs,classes=classes,
        probs=dict(orient=[orient,orient],rel=[[.25]*4],h3=[[1/3]*3],v3=[[1/3]*3],sym=[[.01,.99]]))
    options=solver.SolverOptions(time_limit=1,workers=1)
    before=copy.deepcopy((c,p,options))
    off,r0=solver.solve(c,p,options);on,r1=solver.solve(c,p,options,trace_gate_side=True)
    assert on==off==solver.solve_placement(c,p,options)
    assert r0.gate_side_trace is None and r1.gate_side_trace['status']=='complete'
    assert (r0.status,r0.hard,r0.soft,r0.dropped,r0.objective)==(r1.status,r1.hard,r1.soft,r1.dropped,r1.objective)
    assert (c,p,options)==before
    json.dumps(asdict(r1),allow_nan=False)
