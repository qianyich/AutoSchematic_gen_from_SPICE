"""Pure synthetic-test helpers preserved from the Phase4A audit.

No run directory, dependency cache, data loading, audit entry point or file writes.
The original research artifact remains unchanged; these functions retain its AST.
"""

from __future__ import annotations

import collections as C
from dataclasses import replace
import math
import numpy as np
from schemgen.gnn.vocab import HEAD_CLASSES,KINDS,ROLES
from schemgen.gnn_data import drawing_labels
from schemgen.agreement import orientation_class

HEADS=('h3','v3','sym')

CONTROL={'nmos':'mos_G','pmos':'mos_G','npn':'bjt_B','pnp':'bjt_B'}

BULK={'mos_B','bjt_S'}

STATES=('correct_retained_hard','incorrect_retained_hard','soft','consistency_demoted','feasibility_removed','inactive','unknown_reference')

PHYSICAL=('retained_hard','soft','consistency_demoted','feasibility_removed','inactive')

SUPPORT=('correct_hard_both','lost_correct_hard_to_correct_soft','lost_correct_hard_without_correct_soft','new_correct_hard','other_known','unknown_reference')

def ratio(a,b):return float(a/b) if b else None

def weight(p,scale):
    p=min(max(p,1e-6),.999)
    return max(0,round(scale*math.log(p/(1-p))))

def best(probs):return max(range(len(probs)),key=probs.__getitem__)

def cls_tuple(name):
    direction,side=name.split('|');return direction,None if side=='x' else int(side)

def orient_match(found,expected):
    if expected is None:return None
    if found is None:return False
    return found[0]==expected[0] and (found[1] is None or expected[1] is None or found[1]==expected[1])

def orientation_orbit(device):
    """D4 transforms of existing pin geometry, not new provider symbols or inferred pin roles."""
    found=set()
    for mirror in [False,True]:
        for turns in range(4):
            pins=[]
            for pin in device.pins:
                point=pin.position
                if point is not None:
                    x,y=point
                    if mirror:x=-x
                    for _ in range(turns):x,y=-y,x
                    point=(x,y)
                pins.append(replace(pin,position=point))
            item=orientation_class(replace(device,pins=pins))
            if item is not None:found.add(item)
    return found

def closure(n,groups,axis,exclude=None):
    """Exact max-plus closure of the retained axis-difference subsystem only."""
    matrix=np.full((n,n),-np.inf);np.fill_diagonal(matrix,0)
    for uid,edges in groups.items():
        if uid==exclude:continue
        for a,u,v,w in edges:
            if a==axis:matrix[u,v]=max(matrix[u,v],w)
    for k in range(n):np.maximum(matrix,matrix[:,k:k+1]+matrix[k:k+1,:],out=matrix)
    assert not (np.diag(matrix)>0).any(),'inconsistent recorded retained difference constraints'
    return matrix

def implied(matrices,edges):return all(matrices[a][u,v]>=w for a,u,v,w in edges)

def edges_for(head,i,j,label,pitch):
    axis='x' if head=='h3' else 'y'
    if head=='sym' or label=='same':return [(axis,i,j,0),(axis,j,i,0)]
    return [(axis,j,i,pitch)] if label in ['left','above'] else [(axis,i,j,pitch)]

def topology(graph):
    n=len(graph['devices']);nets=C.defaultdict(set)
    for device,net,role in graph['pins']:
        if ROLES[role] not in BULK and not graph['net_supply'][net] and not graph['net_ground'][net]:nets[net].add(device)
    adj=[set() for _ in range(n)]
    for members in nets.values():
        for i in members:adj[i].update(members-{i})
    distances=[]
    for i in range(n):
        ds={i:0};todo=C.deque([i])
        while todo:
            u=todo.popleft()
            for v in sorted(adj[u]):
                if v not in ds:ds[v]=ds[u]+1;todo.append(v)
        distances.append(ds)
    return distances

def gate_audit(pred,record,drawing,diag,row):
    changes={c['device']:c for c in diag['gate_side_changes']};rows=[]
    for i,device in enumerate(drawing.devices):
        reference_label=record['labels']['orient'][i]
        reference=cls_tuple(HEAD_CLASSES['orient'][reference_label]) if reference_label>=0 else None
        raw_name=pred['classes']['orient'][best(pred['probs']['orient'][i])];raw=cls_tuple(raw_name)
        final=orientation_class(device);change=changes.get(device.name)
        if change:
            assert change['before']==raw_name and final==cls_tuple(change['after'])
            before=cls_tuple(change['before']);pre=before if before in orientation_orbit(device) else None
            pre_known=pre is not None
        else:pre=final;pre_known=True
        rows.append(dict(device=device.name,kind=device.kind,reference=reference,raw=raw,pre=pre,final=final,pre_known=pre_known,
            prediction_confidence=max(pred['probs']['orient'][i]),
            changed=change is not None,raw_strict_correct=(raw_name==HEAD_CLASSES['orient'][reference_label]) if reference is not None else None,
            raw_pinrule_correct=orient_match(raw,reference),pre_correct=orient_match(pre,reference) if pre_known else None,
            final_correct=orient_match(final,reference)))
    known=[r for r in rows if r['reference'] is not None];den=len(known)
    final_score=ratio(sum(r['final_correct'] for r in known),den)
    assert abs(final_score-row['s_orient'])<1e-12
    missing=sum(not r['pre_known'] for r in known);pre_correct=sum(r['pre_correct'] is True for r in known)
    positions=row['positions'];candidates=[]
    for k,(i,j) in enumerate(pred['pairs']):
        ki,kj=[KINDS[record['graph']['kinds'][u]] for u in [i,j]]
        if ki==kj and ki in CONTROL and pred['probs']['sym'][k][1]>.5:
            same_y=positions[str(i)][1]==positions[str(j)][1];different_x=positions[str(i)][0]!=positions[str(j)][0]
            candidates.append(dict(i=i,j=j,device_i=record['graph']['devices'][i],device_j=record['graph']['devices'][j],
                confidence=pred['probs']['sym'][k][1],same_origin_row=same_y,different_origin_column=different_x,
                passes_saved_geometry_prefilter=same_y and different_x))
    candidates.sort(key=lambda r:-r['confidence'])
    return dict(denominator=den,raw_strict_agreement=ratio(sum(r['raw_strict_correct'] for r in known),den),
        raw_pinrule_agreement=ratio(sum(r['raw_pinrule_correct'] for r in known),den),
        pre_realized_agreement=ratio(pre_correct,den) if not missing else None,
        pre_agreement_lower=ratio(pre_correct,den),pre_agreement_upper=ratio(pre_correct+missing,den),
        final_agreement=final_score,missing_pre=missing,changed_devices=sum(r['changed'] for r in rows),
        gate_helped=sum(r['changed'] and r['pre_correct'] is False and r['final_correct'] is True for r in known),
        gate_hurt=sum(r['changed'] and r['pre_correct'] is True and r['final_correct'] is False for r in known),
        devices=rows,geometry_prefilter_candidates=candidates,
        unavailable='Actual selected pair identities, done-set, trial control-wire costs and per-pair choices were not saved; geometry-prefilter candidates are NOT asserted to be selected pairs')

def transition_tables(rows):
    result={}
    for head in HEADS:
        ss=[r for r in rows if r['head']==head];table=C.Counter((r['baseline_state'],r['augmented_state']) for r in ss)
        physical=C.Counter((r['baseline_disposition'],r['augmented_disposition']) for r in ss)
        assert sum(table.values())==sum(physical.values())==len(ss)
        result[head]=dict(total=len(ss),state_matrix={a:{b:table[a,b] for b in STATES} for a in STATES},
            physical_matrix={a:{b:physical[a,b] for b in PHYSICAL} for a in PHYSICAL},
            support_partition={key:sum(r['support_transition']==key for r in ss) for key in SUPPORT},
            prediction_partition={key:sum(r['prediction_transition']==key for r in ss) for key in ['correct_to_correct','correct_to_incorrect','incorrect_to_correct','incorrect_to_incorrect','unknown_reference']},
            activation_partition={key:sum(r['activation_transition']==key for r in ss) for key in ['active_to_active','active_to_inactive','inactive_to_active','inactive_to_inactive']},
            baseline_incorrect_hard_partition=dict(C.Counter(r.get('incorrect_hard_transition') for r in ss if r.get('incorrect_hard_transition') not in [None,'not_baseline_incorrect_hard'])))
    return result
