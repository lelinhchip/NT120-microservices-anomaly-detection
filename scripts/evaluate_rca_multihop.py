#!/usr/bin/env python
"""Evaluate fixed Multi-hop vs baseline/V1/V2 on saved RCAEval scores.

Known interval (localization only), and causal first-alert replay (fault-only
archive, no precision claim). No model fitting or parameter selection here.
Optional Alibaba ranking stability uses existing scored TV2 files; no labels.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.localization.multihop import ALL_METHODS, MAX_HOPS, DECAY, BETA, rank_all
from src.localization.rcaeval_artifacts import DETECTORS, load_cases
from scripts.evaluate_rca_v2 import verify_v1, _read_alibaba
from scripts.evaluate_rca_end_to_end import replay_rcaeval
from src.localization.cli import prepare_scores
from src.localization.ranking import detected_episodes


def evaluate_known(root,splits):
    details, rank_parts, checks, hashes = [],[],[],{}
    for split in splits:
        for case in load_cases(Path(root)/split):
            hashes[split] = case.archive_sha256
            ep = pd.DataFrame([{k:case.label[k] for k in ("incident_id","start_time","end_time")}])
            for detector in DETECTORS:
                frame = case.evaluation_frame(detector)
                ranks = rank_all(frame,ep,case.topology,window_ms=case.config["window_ms"])
                verify_v1(ranks,case.original_rankings,detector,case.incident_id)
                ranks = ranks.assign(split=split,detector=detector)
                rank_parts.append(ranks)
                checks.append(dict(split=split,incident_id=case.incident_id,detector=detector,v1_regression="passed"))
                for m in ALL_METHODS:
                    r = ranks.loc[ranks.method.eq(m)]
                    hit = r.loc[r.service_id.eq(case.label["root_cause_service"]),"rank"]
                    rank = int(hit.iloc[0]) if len(hit) else None
                    details.append(dict(split=split,incident_id=case.incident_id,detector=detector,method=m,
                        fault_type=case.label["fault_type"],root_cause_service=case.label["root_cause_service"],
                        root_rank=rank,candidate_count=len(r),top1=int(rank==1),top3=int(rank is not None and rank<=3),
                        reciprocal_rank=1/rank if rank else 0.,candidate_recall=int(rank is not None),
                        full_horizon=case.full_eval_horizon_observed,scored_rows=len(frame),alerts=int(frame.is_anomaly.sum())))
    d = pd.DataFrame(details)
    summary = d.groupby(["split","detector","method"],sort=False).agg(
        n_cases=("incident_id","size"),Top1=("top1","mean"),Top3=("top3","mean"),
        MRR=("reciprocal_rank","mean"),candidate_recall=("candidate_recall","mean"),
        unranked=("candidate_count",lambda s:int(s.eq(0).sum()))).reset_index()
    ranks = pd.concat(rank_parts,ignore_index=True)
    return {"known_summary.csv":summary,"known_case_details.csv":d,"known_top3.csv":ranks.loc[ranks["rank"].le(3)],
            "known_rankings.csv":ranks,"v1_regression.csv":pd.DataFrame(checks)},hashes


def evaluate_alibaba(root,split,app_scope=None):
    apps,graph,tables,config,window_ms,digests = _read_alibaba(root,split)
    if app_scope:
        if app_scope not in apps: raise ValueError("Unknown app scope")
        apps=[app_scope]
    summary, top3, intervals = [],[],[]
    for app in apps:
        g=graph.loc[graph.service.astype(str).eq(app)]
        topology=set(g[["caller","callee"]].itertuples(index=False,name=None))
        for detector,raw in tables.items():
            scores=prepare_scores(raw.loc[raw.service.astype(str).eq(app)],window_ms)
            episodes=detected_episodes(scores,window_ms)
            print(f"Alibaba {split} {app} {detector}: {len(episodes)} intervals",flush=True)
            ranks=rank_all(scores,episodes,topology,window_ms=window_ms)
            tags=dict(split=split,app_scope=app,detector=detector)
            intervals.append(episodes.assign(**tags))
            top3.append(ranks.loc[ranks["rank"].le(3)].assign(**tags))
            first=ranks.loc[ranks["rank"].eq(1)].pivot(index="incident_id",columns="method",values="service_id")
            multi=ranks.loc[ranks.method.eq("multihop")]
            summary.append(dict(**tags,n_scored_rows=len(scores),alerts=int(scores.is_anomaly.sum()),
                incidents=len(episodes),ranked_incidents=len(first),
                changed_top1_vs_v1=int(first.multihop.ne(first.graph).sum()) if len(first) else 0,
                changed_top1_vs_v2c=int(first.multihop.ne(first.v2_combined).sum()) if len(first) else 0,
                incidents_with_bonus=int(multi.loc[multi.path_gain.gt(0),"incident_id"].nunique())))
    return {"alibaba_summary.csv":pd.DataFrame(summary),"alibaba_top3.parquet":pd.concat(top3,ignore_index=True),
            "alibaba_incidents.csv":pd.concat(intervals,ignore_index=True)},digests


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rcaeval-root",type=Path,default=ROOT/"results/rcaeval")
    parser.add_argument("--splits",nargs="+",choices=["validation","test"],default=["validation","test"])
    parser.add_argument("--alibaba-root",type=Path,help="Optional: run Alibaba only, with TV2 scored input directory")
    parser.add_argument("--alibaba-split",choices=["validation","test"],default="test")
    parser.add_argument("--app-scope")
    parser.add_argument("--output-dir",type=Path,default=ROOT/"results/multihop/rcaeval")
    parser.add_argument("--overwrite",action="store_true")
    args=parser.parse_args(argv)
    if args.output_dir.exists() and any(args.output_dir.iterdir()) and not args.overwrite:
        parser.error("Output directory nonempty; pass --overwrite")
    if len(set(args.splits))!=len(args.splits): parser.error("Duplicate splits")
    if args.alibaba_root:
        tables,hashes=evaluate_alibaba(args.alibaba_root,args.alibaba_split,args.app_scope)
        metadata=dict(dataset="Alibaba",ground_truth_available=False,claim="Ranking changes, not accuracy",input_sha256=hashes)
    else:
        tables,hashes=evaluate_known(args.rcaeval_root,args.splits)
        replay,meta=replay_rcaeval(args.rcaeval_root,args.splits,include_v2=True,include_multihop=True)
        tables.update({"first_alert_"+k+".csv":v for k,v in replay.items()})
        metadata=dict(dataset="RCAEval RE2-OB",archive_sha256=hashes,test_already_seen=True,
                      claim="Descriptive comparisons, not independent validation",replay_protocol=meta)
    metadata.update(methods=list(ALL_METHODS),alpha=.6,max_hops=MAX_HOPS,decay=DECAY,beta=BETA,
        parameter_selection="Fixed heuristic defaults; no optimization on test",
        ranking_source_sha256=hashlib.sha256((ROOT/"src/localization/multihop.py").read_bytes()).hexdigest())
    args.output_dir.mkdir(parents=True,exist_ok=True)
    for name,table in tables.items():
        path=args.output_dir/name
        if name.endswith(".parquet"):table.to_parquet(path,index=False,compression="zstd")
        else:table.to_csv(path,index=False)
    (args.output_dir/"run_metadata.json").write_text(json.dumps(metadata,indent=2,ensure_ascii=False,default=str)+"\n",encoding="utf-8")
    for name in ("known_summary.csv","first_alert_summary.csv","alibaba_summary.csv"):
        if name in tables:
            frame=tables[name]
            if name=="first_alert_summary.csv":
                frame=frame[["split","detector","method","end_to_end_top1","end_to_end_top3","end_to_end_mrr"]]
            print(frame.to_string(index=False))
    print("Saved",args.output_dir)


if __name__=="__main__":
    main()
