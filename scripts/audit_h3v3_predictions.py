#!/usr/bin/env python3
"""Frozen-checkpoint target/error audit and development-only selective oracles.

No training, calibration fitting, production changes, or audit/Core40 scoring.
Family verification precedes reference or prediction evaluation. The legacy ten
are reported separately if any fail the stronger train/family separation check.
"""
from __future__ import annotations
import argparse
import collections
import copy
import hashlib
import importlib.util
import itertools
import json
import math
import os
import statistics
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
if "--deps" in sys.argv:sys.path.insert(0,sys.argv[sys.argv.index("--deps")+1])
if (ROOT/"data/opamp_fix_20261124/deps").is_dir():sys.path.append(str(ROOT/"data/opamp_fix_20261124/deps"))
import numpy as np
spec=importlib.util.spec_from_file_location("bottleneck_diagnosis",ROOT/"scripts/diagnose_layout_bottlenecks.py")
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
from schemgen.gnn.vocab import HEAD_CLASSES,KINDS,ROLES
from schemgen.gnn_data import drawing_labels,ROW_TOLERANCE

HEADS=("h3","v3")
CATEGORIES=("signal_connected","reference_same","incorrect_high","incorrect_lower","near_boundary")


def pair_index(record,prediction):
    if record["graph"]["devices"]!=prediction["devices"]:raise ValueError("device order mismatch")
    pairs=[tuple(p) for p in record["labels"]["pairs"]]
    pp=[tuple(p) for p in prediction["pairs"]]
    if len(set(pairs))!=len(pairs) or len(set(pp))!=len(pp) or set(pairs)!=set(pp):raise ValueError("pair identity mismatch")
    n=len(record["graph"]["devices"])
    if any(not 0<=i<j<n for i,j in pairs):raise ValueError("invalid pair")
    return {pair:k for k,pair in enumerate(pp)}


def topology_tokens(graph):
    nd=len(graph["devices"])
    labels=["D"+str(k) for k in graph["kinds"]]+["N"+str((p,s,g)) for p,s,g in zip(graph["net_port"],graph["net_supply"],graph["net_ground"])]
    adj=[[] for _ in labels]
    for d,n,role in graph["pins"]:adj[d].append((nd+n,role));adj[nd+n].append((d,role))
    count=collections.Counter()
    for depth in range(3):
        count.update((depth,label) for label in labels)
        labels=[hashlib.sha256(repr((labels[i],sorted((role,labels[j]) for j,role in adj[i]))).encode()).hexdigest()[:16] for i in range(len(labels))]
    return count


def family_guard(train,val):
    """Same preceding family rule, now joined across train and validation metadata.

    Validation labels/predictions/positions are not used here. Same-source/hash
    and near-topology edges all participate in transitive components.
    """
    records=train+val;n=len(records);parent=list(range(n));tokens=[topology_tokens(r["graph"]) for r in records]
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    def union(i,j):
        i,j=root(i),root(j)
        if i!=j:parent[max(i,j)]=min(i,j)
    entry,hashes={},{}
    for i,r in enumerate(records):
        e=r["id"].split(":")[0]
        if e in entry:union(i,entry[e])
        if r["hash"] in hashes:union(i,hashes[r["hash"]])
        entry[e],hashes[r["hash"]]=i,i
    sizes=[len(r["graph"]["devices"]) for r in records];mass=[sum(c.values()) for c in tokens]
    bysize=collections.defaultdict(list)
    for i,size in enumerate(sizes):bysize[size].append(i)
    cross=[]
    for i,a in enumerate(tokens):
        ni=sizes[i]
        for nj in range(max(1,math.ceil(.85*ni)),math.floor(ni/.85)+1):
            for j in bysize[nj]:
                if j>=i or min(mass[i],mass[j])/max(mass[i],mass[j])<.85:continue
                if root(i)==root(j):continue
                inter=sum((a&tokens[j]).values());sim=inter/(mass[i]+mass[j]-inter)
                if sim>=.85:
                    union(i,j)
                    if (i<len(train))!=(j<len(train)):cross.append(dict(a=records[i]["id"],c=records[j]["id"],similarity=sim))
        if i%400==0:print(f"family metadata {i}/{n}",flush=True)
    groups=collections.defaultdict(list)
    for i,r in enumerate(records):groups[root(i)].append(i)
    membership={}
    for indices in groups.values():
        key=hashlib.sha256("|".join(sorted({records[i]["hash"] for i in indices})).encode()).hexdigest()
        training=[records[i]["id"] for i in indices if i<len(train)]
        for i in indices:membership[records[i]["id"]]=dict(family=key,train_connected=bool(training),train_members=len(training),train_examples=training[:5])
    exact=set(r["hash"] for r in train)&set(r["hash"] for r in val)
    return membership,dict(exact_hash_overlap=len(exact),cross_topology_edges=cross,components=len(groups),
        rule="same source entry/hash or device-count difference <=15% and role-aware 0/1/2-hop token Jaccard >=0.85; transitive across train plus validation topology metadata")


def projection(graph):
    """Same nonbulk pin exclusion as existing pair_features; retain pin roles."""
    from schemgen.gnn.data import BULK_ROLES
    by=[collections.defaultdict(set) for _ in graph["devices"]]
    members=collections.defaultdict(set)
    for device,net,role in graph["pins"]:
        if ROLES[role] in BULK_ROLES:continue
        by[device][net].add(ROLES[role]);members[net].add(device)
    adjs=[]
    for signal_only in (False,True):
        adj=[set() for _ in by]
        for net,ds in members.items():
            if signal_only and (graph["net_supply"][net] or graph["net_ground"][net]):continue
            for i in ds:adj[i].update(ds-{i})
        adjs.append(adj)
    def distances(adj):
        all_dist=[]
        for source in range(len(adj)):
            dist={source:0};todo=collections.deque([source])
            while todo:
                u=todo.popleft()
                for v in sorted(adj[u]):
                    if v not in dist:dist[v]=dist[u]+1;todo.append(v)
            all_dist.append(dist)
        return all_dist
    return by,distances(adjs[0]),distances(adjs[1])


def indistinguishable_colors(graph):
    """Conservative four-layer role-aware WL upper bound for this encoder.

    Multisets distinguish at least as much as mean aggregation; equality implies
    equal encoder embeddings, not vice versa. Names/positions never enter.
    """
    from schemgen.gnn.data import device_features,net_features
    digest=lambda x:hashlib.sha256(repr(x).encode()).hexdigest()
    dev=[digest(tuple(x)) for x in device_features(graph)];nets=[digest(tuple(x)) for x in net_features(graph)]
    for _ in range(4):
        incoming=[[] for _ in nets]
        for d,n,r in graph["pins"]:incoming[n].append((r,dev[d]))
        nets=[digest((nets[i],sorted(x))) for i,x in enumerate(incoming)]
        incoming=[[] for _ in dev]
        for d,n,r in graph["pins"]:incoming[d].append((r,nets[n]))
        dev=[digest((dev[i],sorted(x))) for i,x in enumerate(incoming)]
    return dev


def pair_attributes(record,reference):
    graph=record["graph"];by,all_dist,signal_dist=projection(graph);colors=indistinguishable_colors(graph)
    ds={d.name:d for d in reference.devices};names=graph["devices"]
    height=statistics.median(d.box[3]-d.box[1] for d in reference.devices if d.box[3]>d.box[1])
    centers=[((ds[name].box[0]+ds[name].box[2])/2,(ds[name].box[1]+ds[name].box[3])/2) for name in names]
    n=len(names);rows=[]
    for index,(i,j) in enumerate(record["labels"]["pairs"]):
        shared=set(by[i])&set(by[j]);signal=[net for net in shared if not graph["net_supply"][net] and not graph["net_ground"][net]]
        conn="signal" if signal else "rail_only" if shared else "unconnected"
        delta=[centers[j][a]-centers[i][a] for a in (0,1)]
        count=len(shared);dist=signal_dist[i].get(j)
        rows.append(dict(i=i,j=j,pair=index,connection=conn,directly_connected=bool(shared),shared_nets=str(min(count,3))+("+" if count>=3 else ""),
            graph_distance=str(dist) if dist is not None and dist<=4 else "5+" if dist is not None else "disconnected",
            all_net_graph_distance=all_dist[i].get(j),kind_pair="/".join(sorted((KINDS[graph["kinds"][i]],KINDS[graph["kinds"][j]]))),
            role_pair=";".join(sorted({a+":"+c for net in signal for a in by[i][net] for c in by[j][net]})) or "none",
            size="2-9" if n<=9 else "10-19" if n<=19 else "20-39" if n<=39 else "40+",
            symmetry="yes" if record["labels"]["sym"][index]==1 else "no" if record["labels"]["sym"][index]==0 else "unknown",
            encoder_equivalent=colors[i]==colors[j],reference_distance=(abs(delta[0])+abs(delta[1]))/height,
            reference_distance_group="0-2H" if sum(map(abs,delta))/height<=2 else "2-5H" if sum(map(abs,delta))/height<=5 else "5H+",
            h3_margin=abs(abs(delta[0])/height-ROW_TOLERANCE),v3_margin=abs(abs(delta[1])/height-ROW_TOLERANCE),
            h3_offset=delta[0]/height,v3_offset=delta[1]/height,reference_height=height))
    return rows


def wilson(correct,n):
    if not n:return None,None
    z=1.95996398454;p=correct/n;den=1+z*z/n
    center=(p+z*z/(2*n))/den;half=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return max(0,center-half),min(1,center+half)


def classification_metrics(truth,probs,families=None,bootstrap=200):
    from schemgen.gnn.train import macro_f1
    import torch
    y=np.asarray(truth,dtype=int);p=np.asarray(probs,dtype=float).reshape(-1,3)
    if len(p)!=len(y):raise ValueError("probability/label row count")
    keep=y>=0;y=y[keep];p=p[keep]
    if np.any(y>=3) or not np.isfinite(p).all() or (p<0).any() or not np.allclose(p.sum(1),1,atol=1e-5):raise ValueError("invalid labels/probabilities")
    if not len(y):return dict(n=0,accuracy=None,balanced_accuracy=None,macro_f1=None,classes=[],bins=[])
    pred=p.argmax(1);conf=p.max(1);correct=pred==y
    cm=np.bincount(y*3+pred,minlength=9).reshape(3,3)
    supports=cm.sum(1);totals=cm.sum(0);tp=cm.diagonal()
    recall=np.divide(tp,supports,out=np.full(3,np.nan),where=supports>0)
    precision=np.divide(tp,totals,out=np.full(3,np.nan),where=totals>0)
    classes=[]
    for k in range(3):
        den=supports[k]+totals[k]
        classes.append(dict(class_index=k,support=int(supports[k]),predicted=int(totals[k]),precision=float(precision[k]) if totals[k] else None,
            recall=float(recall[k]) if supports[k] else None,f1=float(2*tp[k]/den) if den else None,
            precision_ci=list(wilson(int(tp[k]),int(totals[k]))),recall_ci=list(wilson(int(tp[k]),int(supports[k])))))
    bins=[];ece=0
    for k in range(10):
        mask=(conf>=k/10)&((conf<(k+1)/10) if k<9 else (conf<=1))
        count=int(mask.sum());acc=float(correct[mask].mean()) if count else None;avg=float(conf[mask].mean()) if count else None
        bins.append(dict(lower=k/10,upper=(k+1)/10,n=count,accuracy=acc,confidence=avg,accuracy_ci=list(wilson(int(correct[mask].sum()),count))))
        if count:ece+=count/len(y)*abs(acc-avg)
    nll=-np.log(np.maximum(p[np.arange(len(y)),y],1e-12));brier=((p-np.eye(3)[y])**2).sum(1)
    ci=list(wilson(int(correct.sum()),len(y)))
    family_ci=None;nfamily=None;metric_ci=None
    if families is not None:
        f=np.asarray(families)[keep];unique,inverse=np.unique(f,return_inverse=True);nfamily=len(unique)
        if nfamily>=2 and bootstrap:
            values=np.zeros((nfamily,43))
            np.add.at(values[:,0],inverse,1);np.add.at(values[:,1],inverse,correct)
            np.add.at(values[:,2],inverse,nll);np.add.at(values[:,3],inverse,brier)
            np.add.at(values[:,4:13],(inverse,y*3+pred),1)
            bins_id=np.minimum((conf*10).astype(int),9)
            np.add.at(values[:,13:23],(inverse,bins_id),1)
            np.add.at(values[:,23:33],(inverse,bins_id),correct)
            np.add.at(values[:,33:43],(inverse,bins_id),conf)
            rng=np.random.default_rng(0);samples=[]
            for _ in range(bootstrap):
                draw=rng.integers(0,nfamily,nfamily);v=values[draw].sum(0);matrix=v[4:13].reshape(3,3)
                support=matrix.sum(1);predicted=matrix.sum(0);hit=matrix.diagonal();present=support>0
                rec=np.divide(hit,support,out=np.zeros(3),where=present)
                f1=np.divide(2*hit,support+predicted,out=np.zeros(3),where=(support+predicted)>0)
                cal=np.abs(v[23:33]-v[33:43]).sum()/v[0]
                samples.append([v[1]/v[0],rec[present].mean(),f1[present].mean(),v[2]/v[0],v[3]/v[0],cal])
            interval=np.quantile(samples,[.025,.975],axis=0)
            metric_ci={key:interval[:,k].tolist() for k,key in enumerate(("accuracy","balanced_accuracy","macro_f1","nll","brier","ece"))}
            family_ci=metric_ci["accuracy"]
    distribution=lambda mask:dict(n=int(mask.sum()),mean=float(conf[mask].mean()) if mask.any() else None,
        quantiles=np.quantile(conf[mask],[.1,.25,.5,.75,.9]).tolist() if mask.any() else None)
    return dict(n=len(y),accuracy=float(correct.mean()),balanced_accuracy=float(np.nanmean(recall)),
        macro_f1=macro_f1(torch.tensor(y),torch.tensor(pred),3)[0],classes=classes,confusion=cm.tolist(),
        nll=float(nll.mean()),brier=float(brier.mean()),ece=float(ece),bins=bins,accuracy_wilson95=ci,
        nfamilies=nfamily,accuracy_family_bootstrap95=family_ci,metric_family_bootstrap95=metric_ci,correct_confidence=distribution(correct),incorrect_confidence=distribution(~correct))


def category_mask(attributes,head,y,p,category):
    if y<0:return False
    wrong=int(np.argmax(p))!=y
    if not wrong:return False
    if category=="signal_connected":return attributes["connection"]=="signal"
    if category=="reference_same":return y==1
    if category=="incorrect_high":return max(p)>=.9
    if category=="incorrect_lower":return max(p)<.9
    if category=="near_boundary":return attributes[head+"_margin"]<=.05+1e-12
    raise ValueError(category)


def selective_prediction(record,prediction,attributes,category,options):
    index=pair_index(record,prediction);masked=copy.deepcopy(record);changed=[]
    for head in HEADS:
        masked["labels"][head]=[-1]*len(record["labels"][head])
        for k,pair in enumerate(record["labels"]["pairs"]):
            p=prediction["probs"][head][index[tuple(pair)]];y=record["labels"][head][k]
            if category_mask(attributes[k],head,y,p,category):masked["labels"][head][k]=y;changed.append((head,k))
    result,coverage=b.oracle_prediction(prediction,masked,HEADS,"confidence",options)
    for head in HEADS:
        assert all(sorted(p)==sorted(q) for p,q in zip(result["probs"][head],prediction["probs"][head]))
    actual=sum(sum(p!=q for p,q in zip(result["probs"][h],prediction["probs"][h])) for h in HEADS)
    return result,changed,actual,coverage


def load_references(path,allowed):
    """Only return allowed training/development cell geometries, never audit cells."""
    ids=set(allowed);out={}
    entries={rid.split(":")[0] for rid in ids}
    with tarfile.open(path) as archive:
        for member in archive:
            entry=Path(member.name).stem
            if entry not in entries or not member.name.endswith(".json"):continue
            raw=json.loads(archive.extractfile(member).read())
            for cell in raw["cells"]:
                rid=entry+":"+cell["name"]
                if rid not in ids:continue
                selected=dict(raw,top=cell["name"],cells=[cell])
                out[rid]=b.schematic_from_json(selected).cells[cell["name"]]
    return out


def plot_metrics(out,name,m):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(4.5,4))
    cm=np.array(m["confusion"]);im=ax.imshow(cm,cmap="Blues")
    for (i,j),v in np.ndenumerate(cm):ax.text(j,i,str(v),ha="center",va="center",color="white" if v>cm.max()/2 else "black")
    labels=HEAD_CLASSES[name.rsplit("_",1)[-1]]
    ax.set(xticks=range(3),yticks=range(3),xticklabels=labels,yticklabels=labels,xlabel="Predicted",ylabel="Reference",title=name)
    fig.colorbar(im,ax=ax);fig.tight_layout();fig.savefig(out/"confusion_matrices"/(name+".svg"));plt.close(fig)
    fig,ax=plt.subplots(figsize=(4.5,4));bins=[x for x in m["bins"] if x["n"]]
    ax.plot([0,1],[0,1],"--",color="gray");ax.plot([x["confidence"] for x in bins],[x["accuracy"] for x in bins],"o-")
    ax.set(xlim=(0,1),ylim=(0,1),xlabel="Mean maximum confidence",ylabel="Accuracy",title=name+"; 10 fixed bins")
    fig.tight_layout();fig.savefig(out/"reliability_diagrams"/(name+".svg"));plt.close(fig)


def audit_targets(records,references,membership,split):
    attrs={};stats=[];noise=[];weights={};family_counts=collections.Counter()
    for record in records:
        rid=record["id"];ref=references[rid]
        if drawing_labels(record["graph"],ref)!=record["labels"]:raise ValueError(rid+": target regeneration mismatch")
        attributes=pair_attributes(record,ref);attrs[rid]=attributes;family=membership[rid]["family"]
        family_counts[family]+=1
        for head in HEADS:
            y=np.asarray(record["labels"][head]);n=len(record["graph"]["devices"])
            same=np.zeros((n,n),dtype=np.int32)
            for (i,j),label in zip(record["labels"]["pairs"],y):
                if label==1:same[i,j]=same[j,i]=1
            bridges=same@same
            nontransitive=int(np.triu(bridges*(1-same),1).sum())
            noise.append(dict(split=split,circuit=rid,family=family,head=head,pairs=len(y),
                near_0025=sum(a[head+"_margin"]<=.025+1e-12 for a in attributes),near_005=sum(a[head+"_margin"]<=.05+1e-12 for a in attributes),
                near_010=sum(a[head+"_margin"]<=.1+1e-12 for a in attributes),
                nontransitive_same_triples=nontransitive,encoder_equivalent_non_same=sum(a["encoder_equivalent"] and t>=0 and t!=1 for a,t in zip(attributes,y))))
            groups=collections.defaultdict(collections.Counter)
            for attr,label in zip(attributes,y):
                if label<0:continue
                for dimension,value in [("all","all"),("circuit",rid),("family",family),("class_target",HEAD_CLASSES[head][label]),
                    *[(k,str(attr[k])) for k in ("connection","directly_connected","shared_nets","graph_distance","kind_pair","size","role_pair")]]:
                    groups[dimension,value][int(label)]+=1
            for (dimension,value),counts in groups.items():
                for cls in range(3):stats.append(dict(split=split,circuit=rid,family=family,head=head,dimension=dimension,subgroup=value,cls=HEAD_CLASSES[head][cls],count=counts[cls],denominator=sum(counts.values()),proportion=counts[cls]/sum(counts.values())))
    return attrs,stats,noise


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--deps",type=Path)
    ap.add_argument("--train",type=Path,default=ROOT/"data/h3v3_audit_inputs/train.jsonl")
    ap.add_argument("--prior",type=Path,default=ROOT/"runs/layout_bottleneck_diagnosis")
    ap.add_argument("--out",type=Path,default=ROOT/"runs/h3v3_prediction_audit")
    ap.add_argument("--resume",action="store_true")
    ap.add_argument("--bootstrap",type=int,default=200)
    args=ap.parse_args();out=args.out
    if out.exists() and not args.resume:ap.error("output exists; choose a new directory or --resume")
    out.mkdir(parents=True,exist_ok=args.resume)
    for folder in ("confusion_matrices","reliability_diagrams","selected_failure_cases","details"):(out/folder).mkdir(exist_ok=True)
    os.environ["MPLCONFIGDIR"]=str(out/"matplotlib_cache")
    data=ROOT/"data/diagnosis_20261123";prior=json.loads((args.prior/"manifest.json").read_text(encoding="utf-8"))
    # Verify production and original experiment fingerprints before any evaluation.
    for path,value in prior["fingerprints"].items():
        if b.sha(ROOT/path)!=value:raise ValueError("previous experiment input/source changed: "+path)
    train=[json.loads(x) for x in args.train.read_text(encoding="utf-8").splitlines()]
    val=[json.loads(x) for x in (data/"val.jsonl").read_text(encoding="utf-8").splitlines()]
    val_structure=[{k:r[k] for k in ("id","hash","graph")} for r in val]
    previous_membership=b.family_membership(val_structure)
    fingerprints={str(p.relative_to(ROOT)):b.sha(p) for p in [args.train,data/"val.jsonl",data/"pred_val.json",data/"analoggenie_schematics.tar.gz",ROOT/"data/review_gnn_20261120/best.pt",Path(__file__),args.prior/"constraint_diagnostics.json"]}
    if args.resume:
        manifest=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        if manifest["fingerprints"]!=fingerprints:raise ValueError("resume fingerprints differ")
        membership=json.loads((out/"family_membership.json").read_text(encoding="utf-8"));family_report=manifest["family_guard"]
    else:
        membership,family_report=family_guard(train,val_structure)
        dev=[r for r in val if previous_membership[r["id"]]["split"]=="development" and not membership[r["id"]]["train_connected"]]
        legacy=list(b.DEVELOPMENT_IDS);clean_legacy=[rid for rid in legacy if not membership[rid]["train_connected"]]
        manifest=dict(branch=subprocess.check_output(["git","branch","--show-current"],text=True).strip(),head=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            initial_git_status=subprocess.check_output(["git","status","--short"],text=True),fingerprints=fingerprints,
            train_source="README.md:301; https://huggingface.co/datasets/GvineQQ/schemgen-gnn-data/resolve/main/train.jsonl",
            family_guard=family_report,train_count=len(train),verified_development_ids=[r["id"] for r in dev],legacy10=legacy,legacy10_clean=clean_legacy,
            excluded_development_ids=[r["id"] for r in val if previous_membership[r["id"]]["split"]=="development" and membership[r["id"]]["train_connected"]],
            prior_options=dict(solver=prior["solver_options"],router=prior["router_options"]),
            bootstrap=dict(seed=0,resamples=args.bootstrap,unit="joint topology family",subgroup_uncertainty="Wilson accuracy and precision/recall intervals are conditional and ignore correlation; family bootstrap accuracy interval unavailable with <2 families"),
            categories=list(CATEGORIES),boundary_bands=[.025,.05,.1],ece="10 equal-width maximum-confidence bins, fixed before results; Brier is sum over three classes",
            restrictions="no training, fitting, production changes, adapter, optimizer, audit/Core40 evaluation; audit topology metadata only used for separation",
            started=time.time())
        b.dump(out/"manifest.json",manifest);b.dump(out/"family_membership.json",membership)
    clean_ids=set(manifest["verified_development_ids"]);legacy_ids=set(manifest["legacy10"])
    allowed={r["id"] for r in train}|clean_ids|legacy_ids
    refs=load_references(data/"analoggenie_schematics.tar.gz",allowed)
    if set(refs)!=allowed:raise ValueError("missing allowed references: "+str(allowed-set(refs)))
    clean=[r for r in val if r["id"] in clean_ids];legacy=[r for r in val if r["id"] in legacy_ids]
    # Audit records are not passed to target metrics, model evaluation or references.
    del val
    all_attrs={};dataset_stats=[];target_noise=[]
    for split,records in [("train",train),("verified_development",clean),("legacy10",legacy)]:
        attributes,stats,noise=audit_targets(records,refs,membership,split)
        all_attrs.update(attributes);dataset_stats.extend(stats);target_noise.extend(noise)
        print("targets",split,len(records),flush=True)
    aggregated=collections.defaultdict(collections.Counter);circuits=collections.defaultdict(set);family_sets=collections.defaultdict(set)
    for row in dataset_stats:
        key=tuple(row[k] for k in ("split","head","dimension","subgroup"));aggregated[key][row["cls"]]+=row["count"]
        circuits[key].add(row["circuit"]);family_sets[key].add(row["family"])
    dataset_stats=[dict(split=key[0],head=key[1],dimension=key[2],subgroup=key[3],cls=cls,count=n,denominator=sum(counts.values()),proportion=n/sum(counts.values()),ncircuits=len(circuits[key]),nfamilies=len(family_sets[key])) for key,counts in aggregated.items() for cls,n in counts.items()]
    b.write_csv(out/"dataset_statistics.csv",dataset_stats);b.write_csv(out/"target_ambiguity.csv",target_noise)
    import torch
    from schemgen.gnn.model import PlacementGNN
    from schemgen.gnn.train import predict,class_weights
    torch.set_num_threads(1)
    checkpoint=torch.load(ROOT/"data/review_gnn_20261120/best.pt",map_location="cpu",weights_only=True)
    model=PlacementGNN(**checkpoint["config"]);model.load_state_dict(checkpoint["state"]);model.eval()
    manifest["checkpoint_settings"]=checkpoint["settings"]
    weights=class_weights([{h:torch.tensor(r["labels"][h]) for h in b.HEADS} for r in train],"balanced")
    manifest["existing_class_weights"]={h:w.tolist() for h,w in weights.items()}
    predictions={p["id"]:p for p in json.loads((data/"pred_val.json").read_text(encoding="utf-8")) if p["id"] in clean_ids|legacy_ids}
    train_cache=out/"train_h3v3_predictions.jsonl"
    if args.resume and train_cache.exists():
        cached=[json.loads(x) for x in train_cache.read_text(encoding="utf-8").splitlines()]
        train_preds={p["id"]:p for p in cached}
    else:train_preds={}
    with train_cache.open("a" if args.resume else "w",encoding="utf-8") as cache:
        for i,record in enumerate(train):
            if record["id"] not in train_preds:
                p=predict(model,[record],torch.device("cpu"))[0]
                p["probs"]={h:p["probs"][h] for h in HEADS}
                train_preds[p["id"]]=p;cache.write(json.dumps(p,separators=(",",":"))+"\n")
            if i%250==0:cache.flush();print("frozen train inference",i,"/",len(train),flush=True)
    predictions.update(train_preds)
    populations=[("train",train),("verified_development",clean),("legacy10",legacy),("legacy10_clean",[r for r in legacy if r["id"] in manifest["legacy10_clean"]])]
    class_rows=[];subgroup_rows=[];calibration={};high_errors=[];all_rows={}
    prior_diags=json.loads((args.prior/"constraint_diagnostics.json").read_text(encoding="utf-8"))
    for split,records in populations:
        for head in HEADS:
            ys=[];ps=[];metadata=[];families=[]
            for record in records:
                rid=record["id"];p=predictions[rid];index=pair_index(record,p)
                if p["classes"][head]!=list(HEAD_CLASSES[head]):raise ValueError("noncanonical class mapping")
                for k,pair in enumerate(record["labels"]["pairs"]):
                    y=record["labels"][head][k]
                    if y<0:continue
                    prob=p["probs"][head][index[tuple(pair)]];attr=dict(all_attrs[rid][k]);confidence=max(prob);winner=int(np.argmax(prob))
                    attr.update(circuit=rid,family=membership[rid]["family"],target=HEAD_CLASSES[head][y],
                        confidence_group="0.9-1" if confidence>=.9 else "0.7-0.9" if confidence>=.7 else "0.5-0.7" if confidence>=.5 else "<0.5",
                        boundary="near_005" if attr[head+"_margin"]<=.05+1e-12 else "far_005")
                    ys.append(y);ps.append(prob);metadata.append(attr);families.append(attr["family"])
                    if confidence>=.9 and winner!=y and split in ("train","verified_development","legacy10"):
                        i,j=pair;uid=f"{head}:{i}:{j}:{HEAD_CLASSES[head][winner]}";diag=prior_diags.get(rid+"/A")
                        status="not_solved"
                        if diag:
                            if uid in {c["id"] for c in diag["retained_hard"]}:status="retained"
                            elif uid in {c["id"] for c in diag["consistency_demoted"]}:status="demoted"
                            elif uid in {c["id"] for c in diag["feasibility_removed"]}:status="feasibility_removed"
                            else:raise ValueError("unmatched exact hard identity "+uid)
                        high_errors.append(dict(split=split,circuit=rid,family=attr["family"],head=head,constraint_id=uid,i=i,j=j,
                            devices=[record["graph"]["devices"][i],record["graph"]["devices"][j]],truth=HEAD_CLASSES[head][y],predicted=HEAD_CLASSES[head][winner],
                            confidence=confidence,initial_hard=True,disposition=status,connection=attr["connection"],kind_pair=attr["kind_pair"],boundary=attr["boundary"]))
            y=np.array(ys);p=np.array(ps).reshape(-1,3);f=np.array(families)
            m=classification_metrics(y,p,f,args.bootstrap)
            calibration[split+"/"+head]=m
            for c in m["classes"]:class_rows.append(dict(split=split,head=head,cls=HEAD_CLASSES[head][c["class_index"]],**c))
            if len(y):plot_metrics(out,split+"_"+head,m)
            groups=collections.defaultdict(list)
            for i,attr in enumerate(metadata):
                for dimension in ("circuit","family","connection","directly_connected","shared_nets","graph_distance","kind_pair","role_pair","target","symmetry","size","reference_distance_group","confidence_group","boundary","encoder_equivalent"):
                    groups[dimension,str(attr[dimension])].append(i)
            for (dimension,value),indices in groups.items():
                ix=np.array(indices);score=classification_metrics(y[ix],p[ix],f[ix],args.bootstrap)
                subgroup_rows.append(dict(split=split,head=head,dimension=dimension,subgroup=value,ncircuits=len({metadata[i]["circuit"] for i in indices}),
                    **{k:v for k,v in score.items() if k not in ("classes","bins","confusion")},classes=score["classes"]))
            all_rows[split,head]=(y,p,metadata)
            print("prediction audit",split,head,m["n"],"accuracy",m["accuracy"],flush=True)
    b.write_csv(out/"class_metrics.csv",class_rows);b.write_csv(out/"subgroup_metrics.csv",subgroup_rows)
    b.dump(out/"calibration_metrics.json",calibration);b.write_csv(out/"high_confidence_errors.csv",high_errors)
    # Reuse exact baseline positions, normalization and observational hard records.
    opt=b.solver.SolverOptions(**prior["solver_options"]);ropt=b.RouterOptions(**prior["router_options"])
    texts={r["id"]:r["netlist"] for r in map(json.loads,(data/"analoggenie_netlists_spice.jsonl").read_text(encoding="utf-8").splitlines()) if r.get("netlist")}
    layout_rows=[];diagnostics={};overlap=collections.Counter()
    for rid in b.DEVELOPMENT_IDS:
        record=next(r for r in legacy if r["id"]==rid);original=predictions[rid];attrs=all_attrs[rid]
        baseline=json.loads((args.prior/"details"/(rid.replace(":","_")+"_A.json")).read_text(encoding="utf-8"))["row"]
        n=b.read_spice(texts[rid.split(":")[0]],top=rid.split(":")[1]);ref=refs[rid]
        reference=b.Schematic(rid,"analog-canvas",n.top,{n.top:ref})
        layout_rows.append(dict(baseline,group="baseline",corrected=0,family_clean=rid in manifest["legacy10_clean"]))
        for head in HEADS:
            for k,y in enumerate(record["labels"][head]):
                prob=original["probs"][head][k]
                cats=[c for c in CATEGORIES if category_mask(attrs[k],head,y,prob,c)]
                for a,c in itertools.combinations(cats,2):overlap[a,c]+=1
        for category in CATEGORIES:
            stem=rid.replace(":","_")+"_"+category;path=out/"details"/(stem+".json")
            if args.resume and path.exists():detail=json.loads(path.read_text(encoding="utf-8"));row=detail["row"];diag=detail["diagnostics"]
            else:
                p,changes,actual,cov=selective_prediction(record,original,attrs,category,opt)
                if not actual:
                    row=dict(baseline,group=category,corrected=0);diag=dict(reused_baseline=True,baseline_key=rid+"/A")
                else:
                    try:
                        positions,diag=b.SolverObservation().solve(n.top_cell,p,opt)
                        symbols=b.placed(n.top_cell,positions)
                        schematic=b.schematic_from_devices(n,rid,symbols,ropt)
                        row=dict(circuit=rid,group=category,available=True,**b.evaluate(schematic,reference,n,record,baseline["normalization_scale"],p))
                        b.save_schematic(schematic,out/"selected_failure_cases"/(stem+".json"))
                        (out/"selected_failure_cases"/(stem+".svg")).write_text(b.render_schematic(schematic,b.RenderOptions()),encoding="utf-8")
                    except Exception as exc:
                        import traceback
                        row=dict(circuit=rid,group=category,available=False,error=str(exc));diag=dict(exception=traceback.format_exc())
                row.update(corrected=actual,requested_corrections=len(changes),family_clean=rid in manifest["legacy10_clean"])
                row["corrected_h3"]=sum(h=="h3" for h,k in changes);row["corrected_v3"]=sum(h=="v3" for h,k in changes)
                diag["coverage"]=cov;diag["corrected_prediction_ids"]=[dict(head=h,pair=record["labels"]["pairs"][k]) for h,k in changes]
                b.dump(path,dict(row=row,diagnostics=diag))
            if row["available"]:
                for key in b.PRIMARY_METRICS+("wirelength_norm","hpwl_signal_norm"):
                    a,c=row.get(key),baseline.get(key);delta=a-c if a is not None and c is not None else None
                    row["delta_"+key]=delta;row["delta_"+key+"_per_correction"]=delta/row["corrected"] if delta is not None and row["corrected"] else None
            layout_rows.append(row);diagnostics[rid+"/"+category]=diag
            b.write_csv(out/"selective_oracle_results.csv",[{k:v for k,v in x.items() if k not in ("pre_route","per_net","positions")} for x in layout_rows])
            b.dump(out/"selective_constraint_diagnostics.json",diagnostics)
            print("selective",rid,category,"corrected",row["corrected"],"bends",row.get("bends"),flush=True)
    b.dump(out/"category_overlap.json",[{"a":a,"b":c,"intersection":v} for (a,c),v in overlap.items()])
    # Descriptive circuit-size/family concentration and existing weighting mass.
    concentration={}
    for head in HEADS:
        lengths=sorted([len(r["labels"][head]) for r in train],reverse=True);families=collections.Counter()
        for r in train:families[membership[r["id"]]["family"]]+=len(r["labels"][head])
        y,p,meta=all_rows["train",head];w=np.array(weights[head].tolist());mass=w[y]
        concentration[head]=dict(top10pct_circuit_pair_share=sum(lengths[:math.ceil(.1*len(lengths))])/sum(lengths),
            top10_family_pair_share=sum(v for _,v in families.most_common(10))/sum(lengths),families=len(families),
            signal_pair_share=sum(a["connection"]=="signal" for a in meta)/len(meta),
            signal_existing_class_weight_mass_share=float(sum(v for a,v in zip(meta,mass) if a["connection"]=="signal")/mass.sum()))
    b.dump(out/"training_concentration.json",concentration)
    manifest.update(completed=time.time(),torch=torch.__version__,train_predictions=len(train_preds),verified_development_count=len(clean),
        fingerprints_unchanged=all(b.sha(ROOT/path)==value for path,value in fingerprints.items()),prior_artifacts_unchanged=all(b.sha(ROOT/path)==value for path,value in prior["fingerprints"].items()))
    b.dump(out/"manifest.json",manifest)
    write_report(out,manifest,calibration,subgroup_rows,target_noise,high_errors,layout_rows,concentration)
    print("DONE",out,flush=True)


def write_report(out,manifest,calibration,subgroups,noise,high,layouts,concentration):
    lines=["# h3/v3 prediction and training-target audit","", "## Scope and separation","",
        f"Train: {manifest['train_count']} records. Verified development: {manifest['verified_development_count']}. Legacy ten clean: {len(manifest['legacy10_clean'])}/10. Exact graph-hash overlap: {manifest['family_guard']['exact_hash_overlap']}. Family guard is the previous role-aware near-topology rule extended across training and validation metadata. Audit metadata is used only for this guard; audit outcomes and Core40 are not evaluated.","",
        "Legacy ten selective interventions are historical, descriptive diagnostics; train-linked circuits are explicitly flagged and excluded from clean-subset summaries. The original graph-hash split is weaker than family separation. Frozen train performance is resubstitution, not generalization evidence.","", "## Frozen prediction metrics","",
        "| Population | Head | N | Accuracy | Balanced acc | Macro-F1 | NLL | Brier | ECE |","|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for key,m in calibration.items():
        split,head=key.split("/")
        lines.append("| "+" | ".join([split,head,str(m["n"])]+[f"{m[k]:.5f}" if m[k] is not None else "N/A" for k in ("accuracy","balanced_accuracy","macro_f1","nll","brier","ece")])+" |")
    lines += ["", "Class precision/recall/F1 and conditional Wilson intervals are in class_metrics.csv. Subgroup counts, circuit/family counts, accuracy Wilson intervals and 200-resample family-bootstrap accuracy intervals are in subgroup_metrics.csv; family intervals are unavailable with fewer than two families. Pair observations are correlated; conditional Wilson intervals are not family-independent uncertainty. NLL uses probabilities clipped only for numerical logarithms at 1e-12; Brier sums three class errors; ECE uses ten fixed equal-width maximum-confidence bins. No calibration is fitted.","", "## Target and model facts","",
        "Current labels use box centres, a per-drawing median positive device height H and tolerance 0.25H. Boundaries are strict beyond ±0.25H; exact boundary is same. Near-boundary bands 0.025H/0.05H/0.1H were predefined. Cached targets were checked against the existing label generator; no target was relabeled. Same is a tolerance relation and need not be transitive; counted triples are potential conflicts with exact solver equalities, not proof of annotation mistakes.","",
        "Encoder: four bipartite device→net→device layers, pin-role embeddings, mean aggregation, graph-mean context. Decoder sees h_i+h_j, |h_i-h_j|, h_i*h_j, h_j-h_i plus four symmetric pair features (signal sharing, rail sharing, same kind, signal-net count). It already represents pin-role-aware and multi-hop connectivity. Direct role-pair composition and explicit shortest distance are not separate pair features. Four-layer role-aware WL-equal nodes are a conservative encoder-indistinguishability test; they are not a blanket label-noise finding.","",
        "Training samples graphs uniformly in a seeded shuffle, then includes all unordered pairs. Cross-entropy is pooled over concatenated pairs per head and summed over five heads. Balanced weights are inverse square-root class frequencies, normalized over present classes; PyTorch weighted mean uses sum of class weights as denominator. Large circuits/families can contribute disproportionate pair mass, but the reported dataset mass is not a measured gradient contribution. No explicit connected-pair loss weight, family balancing, or calibration objective exists.","",
        "Training concentration: "+json.dumps(concentration),"", "## High-confidence constraints","",
        "Previous exact observational records are used for legacy ten; stable head/pair/class IDs are matched, not rounded descriptions. Other training/development records have initial-hard eligibility only and are marked not_solved. Prediction error is measured against labels; solver realization is measured separately by routed geometry. Selective interventions preserve probability multisets/maxima and correct known incorrect entries only.","",
        "## Selective interventions","",
        "Categories: direct nonbulk signal-sharing pair; head-specific reference same class; wrong confidence >=0.9; wrong confidence <0.9; wrong near-boundary within 0.05H. Categories overlap and their effects are not additive. Counts and all prior metrics are in selective_oracle_results.csv; per-correction efficiencies are descriptive and undefined with zero corrections. The checkpoint, options and router are identical to the prior experiment. Zero-correction cases reuse the exact baseline; all others reroute with the unchanged grid router.","",
        "## Interpretation and Phase 3 proposal","",
        "Numerical subgroup and paired findings must be inspected before selecting the one-change Phase 3 proposal. This file is completed by the audit result analysis; no training, fitting, new heads, production adapter, optimizer, solver/router changes, commits, pushes or merges occur in this phase."]
    (out/"REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":main()
