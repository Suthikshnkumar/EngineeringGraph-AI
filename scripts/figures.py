#!/usr/bin/env python3
"""Create research figures from audited, complete normalized task-level data.
No scores, costs, or failure labels are imputed. Never writes official artifacts/.
"""
import argparse
import csv
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

DISC={"structural":4,"civil":9,"electrical":9,"mechanical":7}
TYPES=["drawing_misread","code_clause","unit_mismatch","hard_constraint",
       "solver_nonconvergence","invalid_deliverable","early_stop","other"]
FIELDS=("config","model_api","task_id","discipline","score","cost_usd","minutes",
        "input_tokens","output_tokens","cached_tokens","failure_types")

def read_metrics(path,expected=29):
    groups=defaultdict(list)
    seen=set()
    with open(path,encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or not set(FIELDS)<=set(reader.fieldnames): raise ValueError("Missing CSV columns")
        for r in reader:
            for key in ("config","model_api","task_id","discipline"):
                r[key]=r[key].strip()
                if not r[key]: raise ValueError(f"Blank {key}")
            key=(r["config"],r["model_api"],r["task_id"])
            if key in seen: raise ValueError(f"Duplicate task in configuration: {key}")
            seen.add(key)
            r["discipline"]=r["discipline"].lower()
            if r["discipline"] not in DISC: raise ValueError("Invalid discipline")
            for k in ("score","cost_usd","minutes"):
                r[k]=float(r[k])
                if not math.isfinite(r[k]) or r[k]<0: raise ValueError(f"Invalid {k}")
            if r["score"]>1: raise ValueError("Scores must be normalized from 0 to 1")
            for k in ("input_tokens","output_tokens","cached_tokens"):
                r[k]=int(r[k])
                if r[k]<0:raise ValueError(f"Invalid {k}")
            if r["cached_tokens"]>r["input_tokens"]: raise ValueError("Cached tokens are a subset of input tokens")
            if not r["failure_types"].strip(): raise ValueError("Explicitly set failure_types to none, unknown, or audited labels")
            tags=set(x.strip() for x in r["failure_types"].split(";") if x.strip())
            if not tags or tags-({"none","unknown"}|set(TYPES)) or (tags&{"none","unknown"} and len(tags)>1):
                raise ValueError("Invalid failure classification")
            r["failure_types"]=tags
            groups[key[:2]].append(r)
    if not groups: raise ValueError("No measured task rows; the template alone cannot generate findings")
    task_map=None
    for group,rows in groups.items():
        if len(rows)!=expected: raise ValueError(f"{group}: expected {expected} tasks, received {len(rows)}")
        if expected==29 and Counter(r["discipline"] for r in rows)!=Counter(DISC):
            raise ValueError(f"{group}: discipline counts do not match public dev set")
        mapping={r["task_id"]:r["discipline"] for r in rows}
        if task_map is None: task_map=mapping
        elif mapping!=task_map: raise ValueError("Configuration groups must contain the same tasks and discipline mapping")
    return groups

def architecture(out):
    fig,ax=plt.subplots(figsize=(11,6.5)); ax.set(xlim=(0,12),ylim=(0,8));ax.axis("off")
    ax.text(.4,7.66,"EngineeringGraph-AI",fontsize=22,weight="bold",color="#17324d")
    ax.text(.4,7.28,"Constraint-first control loop • version 1.0",fontsize=12,color="#47627b")
    def block(x,y,w,h,title,detail,fc="#eaf1f7",edge="#507495"):
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.08",fc=fc,ec=edge,lw=1.4))
        ax.text(x+.15,y+h-.25,title,fontsize=11,weight="bold",va="top",color="#17324d")
        ax.text(x+.15,y+.20,detail,fontsize=9,va="bottom",color="#344b60")
    def arrow(a,b,color="#507495",rad=0):
        ax.add_patch(FancyArrowPatch(a,b,arrowstyle="-|>",mutation_scale=13,lw=1.4,color=color,
                                     connectionstyle=f"arc3,rad={rad}"))
    block(.45,5.7,3.25,1.0,"Project environment","Brief · PDF · XLSX · CAD/IFC")
    block(4.35,5.7,3.25,1.0,"Evidence & planning","Revision trace · required files")
    block(8.25,5.7,3.25,1.0,"Constraint graph","Variables · sources · links")
    arrow((3.78,6.2),(4.27,6.2));arrow((7.68,6.2),(8.17,6.2))
    block(8.25,3.9,3.25,1.0,"Design & computation","LLM + sandbox tools / MCP")
    block(4.35,3.9,3.25,1.0,"Numerical verification","Unit checks · declared hard gate","#e0f2e9","#25855d")
    block(.45,3.9,3.25,1.0,"Feasible optimization","Small discrete search + solvers")
    arrow((9.88,5.62),(9.88,4.98));arrow((8.17,4.4),(7.68,4.4));arrow((4.27,4.4),(3.78,4.4))
    arrow((6.9,5.02),(8.7,5.03),"#c17c27",-.4)
    ax.text(7.76,5.25,"Repair",ha="center",fontsize=9,color="#a76212")
    block(4.35,2.23,3.25,.95,"Deliverable validation","Exact paths · integrity · summary")
    arrow((5.98,3.82),(5.98,3.25))
    arrow((2.2,5.02),(5.1,5.03),"#25855d",-.3)
    ax.text(3.65,5.23,"Recheck",fontsize=9,ha="center",color="#25855d")
    block(.45,.47,11.05,.99,"Adaptive control and protocol","Deadline · cancellation · context checkpoint · model usage · evaluator-only task access","#e8eaee","#7b8797")
    arrow((5.98,2.15),(5.98,1.48))
    ax.text(11.48,.19,"Arithmetic checks ≠ engineering certification",ha="right",fontsize=9,color="#536879")
    fig.savefig(out/"figure2_architecture.png",dpi=210,bbox_inches="tight",facecolor="white");plt.close(fig)

def measured(groups,out,selected):
    if selected not in groups: raise ValueError("Failure selection not found (config and model must match CSV)")
    fig,ax=plt.subplots(figsize=(8.8,5.2))
    table=[]
    for (config,model),rows in sorted(groups.items()):
        mean=lambda key: statistics.fmean(r[key] for r in rows)
        score,cost=mean("score"),mean("cost_usd")
        ax.scatter(cost,score*100,s=65)
        ax.annotate(f"{config} / {model.split('/')[-1]}",(cost,score*100),xytext=(5,5),
                    textcoords="offset points",fontsize=8)
        table.append({"config":config,"model_api":model,"dev_mean":score,"cost_usd_mean":cost,
                      "minutes_mean":mean("minutes"),"input_tokens_total":sum(r["input_tokens"] for r in rows),
                      "output_tokens_total":sum(r["output_tokens"] for r in rows),
                      "cached_tokens_total":sum(r["cached_tokens"] for r in rows),
                      **{d:statistics.fmean(r["score"] for r in rows if r["discipline"]==d)
                         if any(r["discipline"]==d for r in rows) else "" for d in DISC}})
    ax.set(xlabel="Mean inference cost per task (USD)",ylabel="Mean normalized score (%)",title="Measured development-set score vs. cost",ylim=(0,105))
    ax.grid(alpha=.18);fig.tight_layout();fig.savefig(out/"figure3_score_vs_cost.png",dpi=210);plt.close(fig)
    with (out/"summary.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=table[0].keys());w.writeheader();w.writerows(table)
    rows=groups[selected]; matrix=[[sum(r["discipline"]==d and t in r["failure_types"] for r in rows)
                                     for d in DISC] for t in TYPES+["unknown"]]
    fig,ax=plt.subplots(figsize=(8.8,5.9)); im=ax.imshow(matrix,cmap="Blues",vmin=0)
    ax.set_xticks(range(4),[f"{d.title()}\n(n={sum(r['discipline']==d for r in rows)})" for d in DISC])
    ax.set_yticks(range(len(matrix)),[t.replace("_"," ").title() for t in TYPES+["unknown"]])
    for i,row in enumerate(matrix):
        for j,v in enumerate(row): ax.text(j,i,str(v),ha="center",va="center",color="white" if v>max(1,im.norm.vmax*.55) else "#15344c")
    ax.set_title("Dev failures — "+selected[0]+" / "+selected[1].split("/")[-1])
    fig.colorbar(im,ax=ax,label="Number of tasks (multi-label)")
    fig.tight_layout();fig.savefig(out/"figure1_dev_failure_breakdown.png",dpi=210);plt.close(fig)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--metrics",type=Path)
    p.add_argument("--failure-config")
    p.add_argument("--failure-model")
    p.add_argument("--out",type=Path,default=Path("research/local"))
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    if args.metrics:
        if not args.failure_config or not args.failure_model: p.error("Select failure configuration and model")
        groups=read_metrics(args.metrics)
        selected=(args.failure_config,args.failure_model)
        if selected not in groups: p.error("No matching failure configuration")
        architecture(args.out);measured(groups,args.out,selected)
    else:
        architecture(args.out)
        print("Architecture only. Provide real 29-task metrics to generate figures 1 and 3.")
