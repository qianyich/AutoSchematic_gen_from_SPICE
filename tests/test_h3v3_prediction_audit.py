import copy
import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

spec=importlib.util.spec_from_file_location("h3v3_audit",Path(__file__).parents[1]/"scripts/audit_h3v3_predictions.py")
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)


def example():
    from schemgen.spice import read_spice
    from schemgen.gnn_data import circuit_graph,drawing_labels
    from schemgen.simple_layout import place_symbol,one_hot_prediction
    from schemgen.schematic import Drawing
    n=read_spice(".subckt t VDD\nR1 VDD x 1k\nR2 x 0 1k\nR3 x z 1k\n.ends t")
    ds=[place_symbol(d.name,d.kind,d.pins,(100,100+100*i),0,False) for i,d in enumerate(n.top_cell.devices)]
    graph=circuit_graph(n.top_cell);drawing=Drawing(n.top,devices=ds)
    r=dict(id="test:t",hash="abc",graph=graph,labels=drawing_labels(graph,drawing))
    p=one_hot_prediction(r)
    p["probs"]["h3"][0]=[.95,.03,.02]
    return r,p,drawing


def test_signal_connection_and_distances():
    r,p,ref=example();attrs=a.pair_attributes(r,ref)
    assert attrs[0]["connection"]=="signal"
    assert attrs[0]["graph_distance"]=="1"
    assert attrs[0]["reference_distance"]==2.5
    assert attrs[0]["h3_margin"]==.25


def test_bulk_does_not_create_signal_pair():
    from schemgen.gnn.vocab import ROLES
    graph=dict(devices=["A","B"],kinds=[4,0],nets=["x","VDD","z"],net_port=[0]*3,net_supply=[0,1,0],net_ground=[0]*3,
        pins=[[0,0,ROLES.index("two_1")],[0,1,ROLES.index("two_2")],[1,0,ROLES.index("mos_B")],[1,1,ROLES.index("mos_D")],[1,2,ROLES.index("mos_G")]])
    by,all_dist,signal=a.projection(graph)
    assert set(by[0])&set(by[1])=={1}
    assert all_dist[0][1]==1 and 1 not in signal[0]


def test_selective_only_wrong_and_preserves_probabilities():
    r,p,ref=example();before=copy.deepcopy(p);attrs=a.pair_attributes(r,ref)
    q,changes,n,cov=a.selective_prediction(r,p,attrs,"signal_connected",a.b.solver.SolverOptions())
    assert p==before and changes==[("h3",0)] and n==1
    assert q["probs"]["h3"][0]==[.03,.95,.02]
    assert q["probs"]["v3"]==p["probs"]["v3"]
    assert q["pairs"]==p["pairs"] and q["devices"]==p["devices"]


def test_selective_pair_identity_with_shuffled_prediction_rows():
    r,p,ref=example();p=copy.deepcopy(p);p["pairs"].reverse()
    for h in ("h3","v3","rel","sym"):p["probs"][h].reverse()
    q,changes,n,cov=a.selective_prediction(r,p,a.pair_attributes(r,ref),"incorrect_high",a.b.solver.SolverOptions())
    assert changes==[("h3",0)] and n==1 and q["probs"]["h3"][-1]==[.03,.95,.02]


@pytest.mark.parametrize("category",a.CATEGORIES)
def test_unknown_and_correct_labels_never_selected(category):
    attrs=dict(connection="signal",h3_margin=0)
    assert not a.category_mask(attrs,"h3",-1,[.99,.005,.005],category)
    assert not a.category_mask(attrs,"h3",0,[.99,.005,.005],category)


def test_boundary_and_confidence_partition():
    attrs=dict(connection="signal",h3_margin=.05)
    assert a.category_mask(attrs,"h3",1,[.9,.08,.02],"incorrect_high")
    assert not a.category_mask(attrs,"h3",1,[.9,.08,.02],"incorrect_lower")
    assert a.category_mask(attrs,"h3",1,[.89,.08,.03],"incorrect_lower")
    assert a.category_mask(attrs,"h3",1,[.89,.08,.03],"near_boundary")


def test_metric_definitions_and_masking():
    y=[-1,0,1,2];p=[[.1,.2,.7],[1,0,0],[0,.5,.5],[.1,.1,.8]]
    m=a.classification_metrics(y,p,["a","a","b","b"],20)
    assert m["n"]==3 and m["accuracy"]==m["balanced_accuracy"]==m["macro_f1"]==1
    assert m["nll"]==pytest.approx(-(math.log(.5)+math.log(.8))/3)
    assert m["brier"]==pytest.approx(.56/3)
    assert m["ece"]==pytest.approx(.7/3)
    assert m["confusion"]==[[1,0,0],[0,1,0],[0,0,1]]
    assert m["metric_family_bootstrap95"] is not None


def test_missing_and_single_family_uncertainty():
    m=a.classification_metrics([-1],[[.2,.3,.5]])
    assert m["n"]==0 and m["accuracy"] is None
    m=a.classification_metrics([1],[[.2,.7,.1]],["one"])
    assert m["accuracy_family_bootstrap95"] is None
    assert m["classes"][0]["precision"] is None


def test_invalid_metric_inputs_and_pair_ids():
    with pytest.raises(ValueError):a.classification_metrics([0],[[.1,.2,.3]])
    r,p,ref=example();p["pairs"][0]=[1,0]
    with pytest.raises(ValueError):a.pair_index(r,p)


def test_family_guard_detects_exact_and_source_overlap():
    r,p,ref=example();v=copy.deepcopy(r);v["id"]="another:t"
    membership,report=a.family_guard([r],[v])
    assert report["exact_hash_overlap"]==1
    assert membership[v["id"]]["train_connected"]
    assert membership[r["id"]]["family"]==membership[v["id"]]["family"]


def test_cluster_uncertainty_deterministic():
    y=[0,1,2,0];p=[[.8,.1,.1],[.2,.7,.1],[.1,.8,.1],[.2,.2,.6]];f=["a","a","b","b"]
    x=a.classification_metrics(y,p,f,30);z=a.classification_metrics(y,p,f,30)
    assert x["metric_family_bootstrap95"]==z["metric_family_bootstrap95"]
