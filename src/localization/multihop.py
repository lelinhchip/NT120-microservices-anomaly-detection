"""Bounded directed multi-hop RCA, an experimental extension of V2c.

Use only observed/scored train-reference edges. Propagation follows caller ->
callee (investigation direction), not proven causality. No new candidates,
no ground truth, no future windows, no repeated-node paths. Scores are
heuristics, not probabilities. Fixed defaults are not tuned on the old test.
"""
import json
import numpy as np
import pandas as pd
import networkx as nx

from .ranking import rank_incidents
from .ranking_v2 import (
    DEFAULT_WEIGHTS, V2_METHODS, RANK_COLUMNS, _scored_frame,
    temporal_edge_evidence, rank_incidents_v2,
)

METHOD = "multihop"
ALL_METHODS = ("baseline", "graph", *V2_METHODS, METHOD)
MAX_HOPS = 3
DECAY = .8
BETA = .5
EXTRA = ["P_v2", "multi_support", "path_hops", "support_path", "path_gain"]


def path_support(edges, components, topology, expected_windows, *,
                 max_hops=MAX_HOPS, decay=DECAY):
    """Best simple path of length 2..max_hops, with deterministic ties.

    Edge strength = temporal evidence * scored-slot coverage. Path support
    = min(A(source), strengths on path) * decay**(hops-1).
    A positive path alone does not establish a request trace or fault.
    """
    if (not isinstance(max_hops, int) or isinstance(max_hops, bool)
            or not 2 <= max_hops <= 4):
        raise ValueError("max_hops must be an integer in [2,4]")
    if not np.isfinite(decay) or not 0 < decay <= 1:
        raise ValueError("decay must be in (0,1]")
    if not isinstance(expected_windows, (int, np.integer)) or expected_windows <= 0:
        raise ValueError("expected_windows must be positive")
    topology = set(topology)
    a = components.set_index("service_id").A.to_dict()
    graph = nx.DiGraph()
    graph.add_nodes_from(a)
    for r in edges.itertuples(index=False):
        if r.caller != r.callee and (r.caller, r.callee) in topology:
            w = float(r.s) * int(r.observed_windows) / expected_windows
            if w > 0:
                graph.add_edge(r.caller, r.callee, weight=w)
    best = {v: (0., ()) for v in a}
    # Bound hops; avoid feedback amplification even in cyclic graphs.
    def walk(path, bottleneck):
        depth = len(path) - 1
        if depth >= 2:
            v = path[-1]
            val = bottleneck * decay ** (depth - 1)
            old, oldpath = best[v]
            if val > old or (val == old and val > 0 and (len(path), path) < (len(oldpath), oldpath)):
                best[v] = (val, path)
        if depth == max_hops:
            return
        for v in sorted(graph.successors(path[-1])):
            if v not in path:
                walk((*path, v), min(bottleneck, graph[path[-1]][v]["weight"]))
    for source in sorted(a):
        if a[source] > 0:
            walk((source,), float(a[source]))
    return best


def rank_incidents_multihop(scores, episodes, topology, alpha=.6, *,
                            window_ms=60_000, max_hops=MAX_HOPS,
                            decay=DECAY, beta=BETA):
    """Rank V2c with a nonnegative, bounded path bonus.

    P_multi = P_v2 + beta * max(0, M - P_v2).
    R_multi = alpha*A + (1-alpha)*P_multi.
    If no path is stronger than V2 support, ranking equals V2c exactly.
    """
    if not np.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError("alpha must be in [0,1]")
    if not np.isfinite(beta) or not 0 <= beta <= 1:
        raise ValueError("beta must be in [0,1]")
    if topology is None:
        raise ValueError("Pass train-only topology")
    topology = set(topology)
    # V2 validates window alignment, duplicate keys and interval boundaries.
    v2 = rank_incidents_v2(scores, episodes, topology, alpha=alpha,
                           window_ms=window_ms, methods=("v2_combined",))
    return _extend_v2(scores, episodes, topology, v2, alpha, window_ms, max_hops, decay, beta)


def _extend_v2(scores, episodes, topology, v2, alpha, window_ms, max_hops, decay, beta):
    scores = _scored_frame(scores).sort_values("window_start")
    times = scores.window_start.to_numpy()
    groups = {iid:rows for iid,rows in v2.groupby("incident_id",sort=False)}
    parts = []
    for e in episodes.itertuples(index=False):
        base = groups.get(e.incident_id, v2.iloc[:0]).copy()
        if base.empty:
            continue
        left = np.searchsorted(times,e.start_time,side="left")
        right = np.searchsorted(times,e.end_time-window_ms,side="right")
        frame = scores.iloc[left:right]
        n = e.end_time // window_ms - ((e.start_time + window_ms - 1) // window_ms)
        edges = temporal_edge_evidence(frame, DEFAULT_WEIGHTS)
        best = path_support(edges, base, topology, n, max_hops=max_hops, decay=decay)
        base["P_v2"] = base.P
        base["multi_support"] = base.service_id.map(lambda v: best[v][0])
        base["path_hops"] = base.service_id.map(lambda v: max(0, len(best[v][1])-1))
        base["support_path"] = base.service_id.map(lambda v: json.dumps(best[v][1], ensure_ascii=False))
        base["path_gain"] = beta * (base.multi_support - base.P_v2).clip(lower=0)
        base["P"] = base.P_v2 + base.path_gain
        base["score"] = alpha * base.A + (1-alpha) * base.P
        base["method"] = METHOD
        base["explanation"] = base.apply(
            lambda r: f"A={r.A:.3f}; P_v2={r.P_v2:.3f}; M={r.multi_support:.3f}; "
                      f"path_gain={r.path_gain:.3f}; P_multi={r.P:.3f}; "
                      f"path={r.support_path}; hops={r.path_hops}. Heuristic, not causal proof.", axis=1)
        base = base.sort_values(["score", "service_id"], ascending=[False, True]).reset_index(drop=True)
        base["rank"] = np.arange(1, len(base)+1)
        parts.append(base[RANK_COLUMNS+EXTRA])
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=RANK_COLUMNS+EXTRA)


def rank_all(scores, episodes, topology, alpha=.6, *, window_ms=60_000):
    """Same scored rows and fully contained windows for all methods.

    V1 is not modified. For unaligned known bounds, rank V1 only on fully
    contained windows too, exactly like the existing RCAEval protocol.
    """
    scores = _scored_frame(scores)
    # The V2 ranker enforces valid aligned score windows and episode schema.
    v2 = rank_incidents_v2(scores, episodes, topology, alpha=alpha, window_ms=window_ms)
    multi = _extend_v2(scores,episodes,topology,v2.loc[v2.method.eq("v2_combined")],
                       alpha,window_ms,MAX_HOPS,DECAY,BETA)
    v1_parts = []
    for e in episodes.itertuples(index=False):
        selected = scores.loc[scores.window_start.ge(e.start_time)
                              & (scores.window_start + window_ms).le(e.end_time)]
        ep = pd.DataFrame([(e.incident_id,e.start_time,e.end_time)], columns=["incident_id","start_time","end_time"])
        v1_parts.append(rank_incidents(selected, ep, topology, alpha))
    v1 = pd.concat(v1_parts, ignore_index=True) if v1_parts else pd.DataFrame()
    frames = [x for x in (v1, v2, multi) if not x.empty]
    if not frames:
        return pd.DataFrame(columns=RANK_COLUMNS+EXTRA)
    result = pd.concat(frames, ignore_index=True)
    for iid, group in result.groupby("incident_id"):
        candidates = group.groupby("method").service_id.agg(frozenset)
        if set(candidates.index) != set(ALL_METHODS) or len(set(candidates)) != 1:
            raise AssertionError(f"Candidate universe differs for {iid}")
    return result
