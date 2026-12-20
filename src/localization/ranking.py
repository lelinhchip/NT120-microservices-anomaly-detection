"""TV3 ranking functions extracted from notebook 03 at commit 5849a7a.

The score formulas, normalization, candidate set, tie-breaking and explanation
strings match the executed notebook. Pass reference topology explicitly and
choose the window duration when detecting episodes. Inputs must already be
validated and scoped to one application, split and detector; see the CLI.
"""

import networkx as nx
import numpy as np
import pandas as pd

def detected_episodes(frame, window_ms=60_000):
    ts = sorted(frame.loc[frame.is_anomaly.eq(1), "window_start"].unique())
    groups = []
    for t in ts:
        if not groups or t != groups[-1][-1]+window_ms:
            groups.append([int(t)])
        else: groups[-1].append(int(t))
    return pd.DataFrame([(f"DET_{i+1:05}",g[0],g[-1]+window_ms) for i,g in enumerate(groups)],
                        columns=["incident_id","start_time","end_time"])

def incident_frame(scores, e):
    return scores[(scores.window_start >= e.start_time) & (scores.window_start < e.end_time)]

def edge_evidence(frame):
    if frame.empty or not frame.is_anomaly.any():
        return pd.DataFrame(columns=["caller","callee","raw_score","s"])
    edges = frame.groupby(["caller","callee"],as_index=False).agg(raw_score=("anomaly_score","max"))
    lo, hi = edges.raw_score.min(), edges.raw_score.max()
    edges["s"] = (edges.raw_score-lo)/(hi-lo) if hi>lo else 0.0
    return edges

def local_evidence(edges):
    if edges.empty: return pd.DataFrame(columns=["service_id","A","incoming","outgoing"])
    inc = edges.groupby("callee").s.max().to_dict()
    out = edges.groupby("caller").s.max().to_dict()
    nodes = sorted(set(inc)|set(out))
    return pd.DataFrame([(v,inc.get(v,out.get(v,0.0)),inc.get(v,0.0),out.get(v,0.0)) for v in nodes],
                        columns=["service_id","A","incoming","outgoing"])

def rank_candidates(components, incident_id, method, alpha=1.0):
    x=components.copy()
    if x.empty: return pd.DataFrame(columns=["incident_id","method","service_id","rank","score","A","P","explanation"])
    x["score"] = x.A if method=="baseline" else alpha*x.A+(1-alpha)*x.P
    if method=="baseline": x["P"]=np.nan
    x = x.sort_values(["score","service_id"],ascending=[False,True]).reset_index(drop=True)
    x["rank"] = np.arange(1,len(x)+1)
    x["incident_id"],x["method"]=incident_id,method
    if method=="baseline":
        x["explanation"] = x.apply(lambda r:f"Điểm cục bộ A={r.A:.3f}; không dùng đồ thị",axis=1)
    else:
        x["explanation"] = x.apply(lambda r:f"A={r.A:.3f}; P={r.P:.3f}; cạnh vào={r.incoming:.3f}; cạnh ra={r.outgoing:.3f}; hỗ trợ từ caller={r.support:.3f}",axis=1)
    return x[["incident_id","method","service_id","rank","score","A","P","explanation"]]

def graph_components(edges, topology=None):
    if topology is None:
        raise ValueError("Pass the train-only reference topology explicitly")
    local = local_evidence(edges)
    g = nx.DiGraph()
    g.add_nodes_from(local["service_id"])
    if local.empty:
        return local.assign(
            support=pd.Series(dtype=float), P=pd.Series(dtype=float)
        ), g
    for row in edges.itertuples(index=False):
        if (row.caller, row.callee) in topology:
            g.add_edge(row.caller, row.callee, weight=float(row.s))
    a = local.set_index("service_id")["A"].to_dict()
    local["incoming"] = [
        max((data["weight"] for _, _, data in g.in_edges(v, data=True)), default=0.0)
        for v in local["service_id"]
    ]
    local["outgoing"] = [
        max((data["weight"] for _, _, data in g.out_edges(v, data=True)), default=0.0)
        for v in local["service_id"]
    ]
    local["support"] = [
        max((min(a[u], g[u][v]["weight"]) for u in g.predecessors(v) if u != v), default=0.0)
        for v in local["service_id"]
    ]
    local["P"] = 0.5 * (local["incoming"] - local["outgoing"]).clip(lower=0) + 0.5 * local["support"]
    assert local["P"].between(0, 1).all()
    return local, g

def all_rankings(components, ids, method, alpha=1.0):
    parts = [rank_candidates(components[i],i,method,alpha) for i in ids]
    parts = [p for p in parts if not p.empty]
    return pd.concat(parts,ignore_index=True) if parts else pd.DataFrame(
        columns=["incident_id","method","service_id","rank","score","A","P","explanation"])

def evaluation(ranking, truth):
    hits=ranking.merge(truth[["incident_id","root_cause_service"]],on="incident_id",how="inner")
    hits=hits.loc[hits.service_id.eq(hits.root_cause_service),["incident_id","rank"]]
    details=truth.merge(hits,on="incident_id",how="left")
    sizes=ranking.groupby("incident_id").size()
    details["candidate_count"]=details.incident_id.map(sizes).fillna(0).astype(int)
    details["top1"]=details["rank"].eq(1).astype(int)
    details["top3"]=details["rank"].le(3).astype(int)
    details["reciprocal_rank"]=(1/details["rank"]).fillna(0.0)
    metrics={"n_incidents":len(details),"top1":details.top1.mean(),"top3":details.top3.mean(),
             "mrr":details.reciprocal_rank.mean(),"mean_candidates":details.candidate_count.mean(),
             "n_unranked":int(details.candidate_count.eq(0).sum())}
    return metrics,details


def rank_incidents(scores, episodes, topology, alpha=0.6):
    """Rank baseline and graph on the same prepared rows and intervals.

    ``episodes`` contains incident_id/start_time/end_time in milliseconds,
    with intervals [start_time, end_time). This function does not fit a
    detector, select alpha or infer dataset-specific evaluation intervals.
    """
    if not np.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError("alpha must be finite and between 0 and 1")
    components = {
        e.incident_id: graph_components(
            edge_evidence(incident_frame(scores, e)), topology=topology
        )[0]
        for e in episodes.itertuples(index=False)
    }
    ids = episodes.incident_id.tolist()
    baseline = all_rankings(components, ids, "baseline")
    graph = all_rankings(components, ids, "graph", alpha)
    return pd.concat([baseline, graph], ignore_index=True)
