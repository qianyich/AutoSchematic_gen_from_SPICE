"""Focused tests of the offline proof and orientation audit, without model/solver execution."""
import importlib.util
from pathlib import Path
import pytest

SPEC=importlib.util.spec_from_file_location('coverage_audit',Path(__file__).parent/'fixtures/structural_coverage_helpers.py')
a=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(a)
from schemgen.schematic import Drawing,Pin,PlacedDevice


def device():
    return PlacedDevice('M1','nmos',(0,0),0,False,(-20,-20,20,20),
        [Pin('D','out',(10,-20)),Pin('G','in',(-20,0)),Pin('S','gnd',(10,20)),Pin('B','gnd',None)])


def test_longest_path_implies_order_but_not_equality():
    groups={'a':[('x',0,1,8)],'b':[('x',1,2,8)]}
    m={axis:a.closure(3,groups,axis) for axis in ['x','y']}
    assert a.implied(m,[('x',0,2,16)])
    assert not a.implied(m,[('x',0,2,17)])
    assert not a.implied(m,a.edges_for('v3',0,2,'same',8))


def test_remove_constraint_group_removes_both_equality_arcs():
    groups={'eq':[('y',0,1,0),('y',1,0,0)],'other':[('y',1,2,8)]}
    full=a.closure(3,groups,'y');removed=a.closure(3,groups,'y','eq')
    assert full[0,2]==8 and removed[0,2]==-float('inf')
    assert removed[1,0]==-float('inf')


def test_duplicate_row_constraints_retain_support_after_group_removal():
    row=[('y',0,1,0),('y',1,0,0)]
    groups={'v3:same':row,'sym:yes':row}
    matrix=a.closure(2,groups,'y','sym:yes')
    assert matrix[0,1]==matrix[1,0]==0
    assert a.closure(2,groups,'x')[0,1]==-float('inf')


def test_positive_cycle_is_rejected():
    with pytest.raises(AssertionError):a.closure(2,{'bad':[('x',0,1,8),('x',1,0,0)]},'x')


def test_exact_native_weight_and_semantic_direction():
    assert a.weight(.5,10)==0 and a.weight(.9,10)>0
    assert a.edges_for('h3',0,1,'left',8)==[('x',1,0,8)]
    assert a.edges_for('v3',0,1,'below',8)==[('y',0,1,8)]


def test_signal_projection_excludes_bulk_rails_without_dropping_terminal_roles():
    g=dict(devices=['a','b','c'],net_supply=[1,0],net_ground=[0,0],
        pins=[[0,0,a.ROLES.index('mos_D')],[1,0,a.ROLES.index('mos_D')],
              [0,1,a.ROLES.index('mos_G')],[1,1,a.ROLES.index('mos_B')],[2,1,a.ROLES.index('mos_G')]])
    d=a.topology(g)
    assert d[0].get(1) is None and d[0][2]==1


def test_orientation_orbit_and_pin_rule_ignore_unknown_side_only():
    orbit=a.orientation_orbit(device())
    assert len(orbit)==8 and ('up',None) not in orbit
    assert a.orient_match(('up',None),('up',1)) is True
    assert a.orient_match(('up',-1),('up',1)) is False


def test_unknown_pre_gate_geometry_is_reported_not_invented():
    dev=device();actual=a.orientation_class(dev);after=f'{actual[0]}|{actual[1]}'
    pred=dict(classes={'orient':list(a.HEAD_CLASSES['orient'])},probs={'orient':[[int(c=='up|x') for c in a.HEAD_CLASSES['orient']]],'sym':[]},pairs=[])
    record=dict(graph={'devices':['M1'],'kinds':[0]},labels={'orient':[a.HEAD_CLASSES['orient'].index(after)]})
    diag={'gate_side_changes':[dict(device='M1',before='up|x',after=after)]}
    r=a.gate_audit(pred,record,Drawing('t',devices=[dev]),diag,dict(s_orient=1.,positions={'0':[0,0,0,False]}))
    assert r['missing_pre']==1 and r['pre_realized_agreement'] is None
    assert r['pre_agreement_lower']==0 and r['pre_agreement_upper']==1


def test_complete_transition_matrices_include_zero_states():
    row=dict(head='h3',baseline_state='correct_retained_hard',augmented_state='consistency_demoted',
        baseline_disposition='retained_hard',augmented_disposition='consistency_demoted',support_transition='lost_correct_hard_to_correct_soft',
        prediction_transition='correct_to_correct',activation_transition='active_to_active')
    result=a.transition_tables([row])
    assert result['h3']['total']==1 and result['v3']['total']==0
    assert len(result['h3']['state_matrix'])==7
    assert result['h3']['state_matrix']['correct_retained_hard']['consistency_demoted']==1
    assert result['h3']['physical_matrix']['retained_hard']['soft']==0
    assert len(result['h3']['support_partition'])==6 and result['h3']['support_partition']['new_correct_hard']==0


def test_axis_orders_do_not_determine_dominant_axis_s_rel():
    def resistor(name,x,y):
        return PlacedDevice(name,'resistor',(x,y),0,False,(x-10,y-20,x+10,y+20),[Pin('1','a',(x,y-20)),Pin('2','b',(x,y+20))])
    graph={'devices':['A','B'],'pins':[[0,0,0],[1,0,0]]}
    reference=Drawing('t',devices=[resistor('A',0,0),resistor('B',160,80)])
    changed=Drawing('t',devices=[resistor('A',0,0),resistor('B',80,160)])
    before=a.drawing_labels(graph,reference);after=a.drawing_labels(graph,changed)
    assert before['h3']==after['h3'] and before['v3']==after['v3']
    assert before['rel']!=after['rel']
