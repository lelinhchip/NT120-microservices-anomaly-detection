"""RCA V2: temporal persistence and coverage-aware directed graph evidence.

Requires scored edge/window rows scoped to one application, detector and
split; the reference topology must be obtained from train only. No labels
or detector fitting are used. Ranking remains a heuristic, not a calibrated
probability or proof of fault. V1 in ranking.py remains unchanged.

V2 variants use the identical candidate universe as V1, and return the
same core ranking schema with additional evidence for inspection.
"""

import numpy as np
import pandas as pd

from .ranking import edge_evidence, graph_components, incident_frame


DEFAULT_WEIGHTS = (0.50, 0.25, 0.25)  # peak, mean, alert persistence
V2_METHODS = ("v2_temporal", "v2_coverage", "v2_combined")
EDGE_KEYS = ["caller", "callee"]
EDGE_COLS = [
    *EDGE_KEYS, "raw_score", "raw_mean", "observed_windows", "alert_windows",
    "alert_fraction", "peak_norm", "mean_norm", "s",
]
COVERAGE_COLS = [
    "expected_in_edges", "observed_in_edges",
    "expected_out_edges", "observed_out_edges",
    "incoming_edge_coverage", "outgoing_edge_coverage",
    "incoming_coverage", "outgoing_coverage", "reference_node", "structural_leaf",
]
COMPONENT_COLS = [
    "service_id", "A", "incoming", "outgoing", "support", "difference",
    "P_unadjusted", "P", *COVERAGE_COLS,
]
RANK_COLUMNS = [
    "incident_id", "method", "service_id", "rank", "score", "A", "P",
    "explanation", "incoming", "outgoing", "support", "difference",
    "P_unadjusted", *COVERAGE_COLS,
]


def _check_weights(weights):
    w = np.asarray(weights, dtype=float)
    if w.shape != (3,) or not np.isfinite(w).all() or (w < 0).any():
        raise ValueError("temporal_weights must contain three finite nonnegative values")
    if not np.isclose(w.sum(), 1.0, atol=1e-10, rtol=0.0):
        raise ValueError("temporal_weights must sum to 1")
    return w


def _check_alpha(alpha):
    if not np.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError("alpha must be finite and between 0 and 1")


def _scored_frame(frame):
    required = {*EDGE_KEYS, "window_start", "anomaly_score", "is_anomaly"}
    missing = required - set(frame)
    if missing:
        raise ValueError(f"Missing score columns: {sorted(missing)}")
    if frame.empty:
        return frame.copy()
    x = frame.copy()
    if x[list(required)].isna().any().any():
        raise ValueError("Missing values in scored data; filter unscored rows first")
    if "is_scored" in x and not x["is_scored"].isin([True, 1]).all():
        raise ValueError("Filter unscored rows first")
    numeric = pd.to_numeric(x["anomaly_score"], errors="raise").astype(float)
    if not np.isfinite(numeric).all():
        raise ValueError("Scores must be finite")
    times = pd.to_numeric(x["window_start"], errors="raise")
    if (pd.api.types.is_datetime64_any_dtype(x["window_start"])
            or not np.isfinite(times.to_numpy(dtype=float)).all()
            or (times % 1 != 0).any() or (times < 0).any()):
        raise ValueError("window_start must contain nonnegative integer milliseconds")
    if not x["is_anomaly"].isin([0, 1, False, True]).all():
        raise ValueError("is_anomaly must be Boolean/0/1")
    if x.duplicated(["window_start", *EDGE_KEYS]).any():
        raise ValueError("Duplicate scored edge/window keys")
    return x.assign(
        anomaly_score=numeric, window_start=times.astype("int64"),
        is_anomaly=x["is_anomaly"].astype(int),
    )


def _normalize(values):
    lo, hi = values.min(), values.max()
    if hi > lo:
        # Scale first to avoid overflowing hi-lo for extreme finite floats.
        scale = max(abs(lo), abs(hi))
        return ((values / scale - lo / scale) / (hi / scale - lo / scale)).clip(0, 1)
    return pd.Series(0.0, index=values.index)


def temporal_edge_evidence(frame, temporal_weights=DEFAULT_WEIGHTS):
    """Aggregate all scored edges in an alert-containing incident.

    s = w_peak*minmax(max(score)) + w_mean*minmax(mean(score))
        + w_alert*observed_alert_fraction.

    The two min-max normalizations are across edges within this same
    incident/detector. Mean and alert fraction use observed, scored windows
    only; missing windows are not filled with zeros/normal values. A single
    extreme spike can therefore receive less emphasis than V1's peak-only
    score. Returns no evidence when the incident has no detector alerts.
    """
    weights = _check_weights(temporal_weights)
    frame = _scored_frame(frame)
    if frame.empty or not frame["is_anomaly"].any():
        return pd.DataFrame(columns=EDGE_COLS)
    edges = frame.groupby(EDGE_KEYS, as_index=False, observed=True).agg(
        raw_score=("anomaly_score", "max"),
        raw_mean=("anomaly_score", "mean"),
        observed_windows=("window_start", "nunique"),
        alert_windows=("is_anomaly", "sum"),
    )
    edges["alert_fraction"] = edges["alert_windows"] / edges["observed_windows"]
    edges["peak_norm"] = _normalize(edges["raw_score"])
    edges["mean_norm"] = _normalize(edges["raw_mean"])
    edges["s"] = (
        weights[0] * edges["peak_norm"]
        + weights[1] * edges["mean_norm"]
        + weights[2] * edges["alert_fraction"]
    ).clip(0, 1)
    if not np.isfinite(edges["s"]).all():
        raise ValueError("Nonfinite edge evidence")
    return edges[EDGE_COLS]


def compute_graph_coverage(edges, topology, expected_windows):
    """Compute service observation coverage against train-only topology.

    Edge coverage = observed expected directed edges / expected edges.
    Edge-window coverage = observed scored edge/window slots /
    (expected edges * number of full windows in interval). Empty structural
    neighborhoods have coverage 1 by convention; expected but absent
    neighborhoods have coverage 0. A new service absent from train has
    reference_node=False and is not considered a structural leaf, even
    though both neighborhood coverage values are vacuously 1. Missingness can be normal traffic
    sparsity or a telemetry gap, not necessarily evidence of failure.
    The candidate set includes endpoints of *all* scored edges, including
    edges absent from train, just as in V1.
    """
    if topology is None:
        raise ValueError("Pass train-only reference topology")
    if not isinstance(expected_windows, (int, np.integer)) or expected_windows <= 0:
        raise ValueError("expected_windows must be a positive integer")
    if edges.empty:
        return pd.DataFrame(columns=["service_id", *COVERAGE_COLS])
    if edges.duplicated(EDGE_KEYS).any():
        raise ValueError("Duplicate edge evidence")
    if (edges["observed_windows"].le(0).any()
            or edges["observed_windows"].gt(expected_windows).any()):
        raise ValueError("Observed windows exceed interval capacity or are nonpositive")
    nodes = sorted(set(edges["caller"]) | set(edges["callee"]))
    observed = {
        (r.caller, r.callee): int(r.observed_windows)
        for r in edges.itertuples(index=False)
    }
    incoming = {v: [] for v in nodes}
    outgoing = {v: [] for v in nodes}
    topology = set(topology)
    reference_nodes = {node for edge in topology for node in edge}
    for u, v in topology:
        if v in incoming:
            incoming[v].append((u, v))
        if u in outgoing:
            outgoing[u].append((u, v))

    def summarize(neighbors):
        expected = len(neighbors)
        count = sum(edge in observed for edge in neighbors)
        slots = sum(observed.get(edge, 0) for edge in neighbors)
        return (
            expected, count,
            count / expected if expected else 1.0,
            slots / (expected * expected_windows) if expected else 1.0,
        )

    rows = []
    for v in nodes:
        ni, oi, ei, ci = summarize(incoming[v])
        no, oo, eo, co = summarize(outgoing[v])
        known = v in reference_nodes
        rows.append((v, ni, oi, no, oo, ei, eo, ci, co, known, known and no == 0))
    return pd.DataFrame(rows, columns=["service_id", *COVERAGE_COLS])


def graph_components_v2(edges, topology, expected_windows, *, coverage_adjusted=True):
    """Apply V1 graph components, optionally discount observation gaps.

    D = max(I - O, 0); P0 = .5*D + .5*U
    P_coverage = .5*D*C_in*C_out + .5*U*C_in

    Requiring outgoing observations for the difference term prevents a
    service with unobserved expected calls from looking like a graph leaf.
    The support term uses incoming coverage only. An actual train leaf
    (no outgoing expected edges) has C_out=1 and incurs no leaf penalty.
    """
    local, graph = graph_components(edges, topology=topology)
    coverage = compute_graph_coverage(edges, topology, expected_windows)
    if local.empty:
        return pd.DataFrame(columns=COMPONENT_COLS), graph
    local = local.merge(coverage, on="service_id", validate="one_to_one")
    local["difference"] = (local["incoming"] - local["outgoing"]).clip(lower=0)
    local["P_unadjusted"] = local["P"]
    if coverage_adjusted:
        local["P"] = (
            0.5 * local["difference"] * local["incoming_coverage"] * local["outgoing_coverage"]
            + 0.5 * local["support"] * local["incoming_coverage"]
        )
    for column in ("A", "P", "P_unadjusted", "incoming_coverage", "outgoing_coverage"):
        if not local[column].between(0, 1).all():
            raise ValueError(f"Unexpected unbounded {column}")
    return local[COMPONENT_COLS], graph


def rank_candidates_v2(components, incident_id, method, alpha=0.6):
    """Rank deterministically with a V1-compatible core output schema."""
    _check_alpha(alpha)
    if method not in V2_METHODS:
        raise ValueError(f"Unknown V2 method: {method}")
    if components.empty:
        return pd.DataFrame(columns=RANK_COLUMNS)
    x = components.copy()
    x["score"] = alpha * x["A"] + (1 - alpha) * x["P"]
    x = x.sort_values(["score", "service_id"], ascending=[False, True]).reset_index(drop=True)
    x["rank"] = np.arange(1, len(x) + 1)
    x["incident_id"], x["method"] = incident_id, method

    def explain(r):
        evidence = "peak/mean/persistence" if method != "v2_coverage" else "peak"
        graph_note = "coverage-adjusted" if method != "v2_temporal" else "unadjusted"
        return (
            f"{evidence}: A={r.A:.3f}; P={r.P:.3f} ({graph_note}, P0={r.P_unadjusted:.3f}); "
            f"I={r.incoming:.3f}; O={r.outgoing:.3f}; U={r.support:.3f}; "
            f"C_in={r.incoming_coverage:.3f} ({r.observed_in_edges}/{r.expected_in_edges} edges); "
            f"C_out={r.outgoing_coverage:.3f} ({r.observed_out_edges}/{r.expected_out_edges} edges); "
            f"reference_node={r.reference_node}; structural_leaf={r.structural_leaf}. Observation coverage, not fault probability."
        )
    x["explanation"] = x.apply(explain, axis=1)
    return x[RANK_COLUMNS]


def rank_incidents_v2(
    scores, episodes, topology, alpha=0.6, *, window_ms=60_000,
    temporal_weights=DEFAULT_WEIGHTS, methods=V2_METHODS
):
    """Run V2 variants using fully contained scored windows in each interval.

    Inputs must contain integer millisecond window_start and unique
    caller/callee/window_start keys. Episodes contain incident_id, start_time,
    end_time in ms. For unaligned incident boundaries, windows are included
    only if both ends lie inside the interval (as in RCAEval notebook 04).
    The returned candidates are identical to V1 when V1 gets the same fully
    contained rows; no-alert incidents yield no candidates.
    """
    _check_alpha(alpha)
    weights = _check_weights(temporal_weights)
    if not isinstance(window_ms, (int, np.integer)) or window_ms <= 0:
        raise ValueError("window_ms must be a positive integer")
    methods = tuple(methods)
    if len(set(methods)) != len(methods) or any(m not in V2_METHODS for m in methods):
        raise ValueError(f"methods must be unique elements of {V2_METHODS}")
    if topology is None:
        raise ValueError("Pass train-only reference topology")
    topology = set(topology)
    scores = _scored_frame(scores)
    if (scores["window_start"] % window_ms != 0).any():
        raise ValueError("window_start must align with window_ms")
    required = {"incident_id", "start_time", "end_time"}
    if not required.issubset(episodes):
        raise ValueError("Missing episode interval columns")
    if episodes[list(required)].isna().any().any() or episodes["incident_id"].duplicated().any():
        raise ValueError("Missing or duplicate episode fields")
    parts = []
    for episode in episodes.itertuples(index=False):
        start, end = episode.start_time, episode.end_time
        if (not isinstance(start, (int, np.integer)) or not isinstance(end, (int, np.integer))
                or start < 0 or end <= start):
            raise ValueError("Episode bounds must be integer milliseconds with end > start")
        frame = incident_frame(scores, episode)
        frame = frame.loc[(frame["window_start"] + window_ms).le(end)]
        n_windows = max(0, end // window_ms - ((start + window_ms - 1) // window_ms))
        if n_windows == 0 or frame.empty or not frame["is_anomaly"].any():
            continue
        temporal = temporal_edge_evidence(frame, weights)
        peaks = temporal.copy()
        # Preserve V1 exact normalization for the coverage-only variant.
        v1 = edge_evidence(frame)
        peaks = peaks.drop(columns="s").merge(v1[EDGE_KEYS + ["s"]], on=EDGE_KEYS, validate="one_to_one")
        temporal_components = None
        if "v2_temporal" in methods or "v2_combined" in methods:
            temporal_components, _ = graph_components_v2(
                temporal, topology, n_windows, coverage_adjusted=True
            )
        for method in methods:
            if method == "v2_coverage":
                components, _ = graph_components_v2(
                    peaks, topology, n_windows, coverage_adjusted=True
                )
            elif method == "v2_temporal":
                components = temporal_components.assign(P=temporal_components["P_unadjusted"])
            else:
                components = temporal_components
            parts.append(rank_candidates_v2(components, episode.incident_id, method, alpha))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=RANK_COLUMNS)
