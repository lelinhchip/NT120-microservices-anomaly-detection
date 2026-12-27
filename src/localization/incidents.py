"""UI-independent incident selection, graph evidence and explainable ranking."""
from dataclasses import dataclass
import json
import numpy as np
import pandas as pd

from .ranking import detected_episodes, edge_evidence, graph_components
from .ranking_v2 import temporal_edge_evidence, compute_graph_coverage, _scored_frame
from .multihop import ALL_METHODS, rank_all

KEYS = ["caller", "callee"]
TIME = "window_start_ms"
FULL = "full_test"
FIRST = "first_alert"
RETRO = "episode"
PEAK_METHODS = ("baseline", "graph", "v2_coverage")


def scored_rows(scores, window_ms):
    """Normalize ms timestamps and drop—not zero-fill—unscored rows."""
    if not isinstance(window_ms, int) or window_ms <= 0:
        raise ValueError("window_ms must be a positive integer")
    x = scores.copy()
    if TIME in x:
        x["window_start"] = x[TIME]
    valid = x.anomaly_score.notna()
    if "is_scored" in x:
        valid &= x.is_scored.eq(True)
    x = _scored_frame(x.loc[valid])
    if not x.window_start.mod(window_ms).eq(0).all():
        raise ValueError("Timestamps must align with window_ms")
    return x


def discover(scores, window_ms):
    x = scored_rows(scores, window_ms)
    episodes = detected_episodes(x, window_ms)
    # Counts are detector-specific; use closed windows only.
    by_time = x.groupby("window_start").is_anomaly.agg(["size","sum"]).sort_index()
    times = by_time.index.to_numpy()
    n_prefix = np.r_[0, by_time["size"].cumsum().to_numpy()]
    a_prefix = np.r_[0, by_time["sum"].cumsum().to_numpy()]
    records = []
    for e in episodes.itertuples(index=False):
        left = np.searchsorted(times,e.start_time,side="left")
        right = np.searchsorted(times,e.end_time-window_ms,side="right")
        records.append((int(n_prefix[right]-n_prefix[left]),int(a_prefix[right]-a_prefix[left]),
                        int((e.end_time-e.start_time)//window_ms)))
    episodes[["scored_rows","alert_rows","n_windows"]] = pd.DataFrame(
        records, index=episodes.index, columns=["scored_rows","alert_rows","n_windows"])
    episodes["first_alert_time"] = episodes.start_time + window_ms
    return episodes


@dataclass
class IncidentResult:
    incident_id: str
    mode: str
    start: int
    end: int
    window_ms: int
    scores: pd.DataFrame
    observed: pd.DataFrame
    topology: set
    ranks: dict
    edges: pd.DataFrame
    coverage: pd.DataFrame
    components: pd.DataFrame


def analyze_interval(scores, observed, topology, window_ms, incident_id, start, end, mode=RETRO):
    """Do not inspect future rows in first-alert mode. Observed may include
    unscored raw windows. Ranking only receives scored rows; topology is train.
    """
    if mode not in (FIRST, RETRO, FULL):
        raise ValueError("Unknown incident mode")
    if start % window_ms or end % window_ms or end <= start:
        raise ValueError("Incident bounds must be aligned and nonempty")
    if mode == FIRST:
        end = start + window_ms
    x = scored_rows(scores, window_ms)
    x = x.loc[x.window_start.ge(start) & (x.window_start + window_ms).le(end)].copy()
    o = observed.copy()
    if TIME in o:
        o["window_start"] = o[TIME]
    o = o.loc[o.window_start.ge(start) & (o.window_start + window_ms).le(end)].copy()
    topology = set(topology)
    n_windows = (end-start)//window_ms
    ep = pd.DataFrame([(incident_id,start,end)],columns=["incident_id","start_time","end_time"])
    ranked = rank_all(x, ep, topology, window_ms=window_ms)
    ranks = {m:ranked.loc[ranked.method.eq(m)].reset_index(drop=True) for m in ALL_METHODS}
    peak = edge_evidence(x)
    temporal = temporal_edge_evidence(x)
    components,_ = graph_components(peak,topology)
    coverage = compute_graph_coverage(temporal, topology, n_windows)
    # Include observed-unscored, expected-unobserved and new edges. Absence is
    # not interpreted as normal. All edge rows have actual observation counts.
    obs = o.groupby(KEYS).window_start.nunique().rename("observed_windows")
    scored = x.groupby(KEYS).agg(scored_windows=("window_start","nunique"), alert_windows=("is_anomaly","sum"),
                                  raw_score=("anomaly_score","max"),mean_score=("anomaly_score","mean"))
    if "latency_median" in x:
        lat = x.groupby(KEYS).latency_median.agg(median_latency="median",peak_latency="max")
        scored = scored.join(lat)
    idx = pd.MultiIndex.from_tuples(sorted(topology | set(obs.index) | set(scored.index)),names=KEYS)
    edges = pd.DataFrame(index=idx).join(obs).join(scored)
    for col in ["observed_windows","scored_windows","alert_windows"]:
        edges[col] = edges[col].fillna(0).astype(int)
    edges["in_train"] = [p in topology for p in edges.index]
    edges["expected_windows"] = np.where(edges.in_train,n_windows,np.nan)
    edges["slot_coverage"] = edges.scored_windows / n_windows
    edges["status"] = np.select(
        [edges.alert_windows.gt(0),edges.scored_windows.gt(0),edges.observed_windows.gt(0)],
        ["alert","scored_no_alert","observed_unscored"],default="not_observed")
    if not peak.empty:
        edges = edges.join(peak.set_index(KEYS).s.rename("peak_s"))
        edges = edges.join(temporal.set_index(KEYS).s.rename("temporal_s"))
    else:
        edges = edges.assign(peak_s=np.nan,temporal_s=np.nan)
    return IncidentResult(incident_id,mode,int(start),int(end),window_ms,x,o,topology,ranks,
                          edges.reset_index(),coverage,components)


def method_edges(result, method):
    if method not in ALL_METHODS:
        raise ValueError("Unknown ranking method")
    return result.edges.assign(evidence=result.edges["peak_s" if method in PEAK_METHODS else "temporal_s"])


def explanation(result, method, service):
    """Structured values and actual contributing edges; no invented causes."""
    row = result.ranks[method].loc[lambda x:x.service_id.eq(service)]
    if row.empty:
        raise ValueError("Unknown service")
    r = row.iloc[0].to_dict()
    edge_table = method_edges(result,method)
    related = edge_table.loc[edge_table.caller.eq(service)|edge_table.callee.eq(service)].copy()
    related["direction"] = np.where(related.callee.eq(service),"incoming","outgoing")
    related = related.sort_values(["alert_windows","evidence","caller","callee"],ascending=[False,False,True,True])
    incoming = related.loc[related.callee.eq(service)]
    outgoing = related.loc[related.caller.eq(service)]
    c = result.coverage.loc[result.coverage.service_id.eq(service)]
    cov = c.iloc[0].to_dict() if len(c) else {}
    if method in ("baseline","graph"):
        comp = result.components.loc[result.components.service_id.eq(service)].iloc[0]
        r.update({k:float(comp[k]) for k in ("incoming","outgoing","support")})
    return dict(ranking=r,coverage=cov,related=related,
                incoming_alerts=int(incoming.alert_windows.sum()),outgoing_alerts=int(outgoing.alert_windows.sum()),
                local_contribution=float(r["A"])*(1 if method=="baseline" else .6),
                graph_contribution=0. if method=="baseline" else float(r["P"])*.4,
                support_path=json.loads(r["support_path"]) if method=="multihop" else [])


def export_ranks(result, detector, threshold):
    """Export selected prediction only, including exact horizon and method."""
    return pd.concat(result.ranks.values(),ignore_index=True).assign(
        detector=detector,threshold=threshold,incident_id=result.incident_id,
        interval_start_ms=result.start,interval_end_ms=result.end,ranking_mode=result.mode,
        window_ms=result.window_ms)


def export_edges(result, detector, threshold):
    return result.edges.assign(detector=detector,threshold=threshold,incident_id=result.incident_id,
                               interval_start_ms=result.start,interval_end_ms=result.end,
                               ranking_mode=result.mode,window_ms=result.window_ms)
