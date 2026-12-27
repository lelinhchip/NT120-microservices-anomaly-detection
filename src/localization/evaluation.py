"""Causal event-level evaluation for scored microservice monitoring windows.

The detector and ranking parameters must already be frozen. All timestamps are
integer milliseconds. A score for [window_start, window_start + window_ms) is
treated as available when that window closes (no ingestion-delay timestamp is
stored). The first anomalous closed window
triggers an episode and a ranking; later or ground-truth-defined windows never
enter that prediction. Labels are used only after predictions exist.

With complete monitoring-stream labels, unmatched episodes are false positives.
With incomplete labeling (e.g. a benchmark's fault-only replay), unmatched
episodes remain unmatched, not inferred false positives.
"""

from dataclasses import dataclass
import heapq
from collections.abc import Callable, Sequence

import numpy as np
import pandas as pd

from .cli import clean_nodes, flags, prepare_scores, require_columns, timestamp_ms
from .ranking import detected_episodes, rank_incidents

RANK_COLUMNS = ["incident_id", "method", "service_id", "rank", "score", "A", "P", "explanation"]
DETECTION_COLUMNS = [
    "detected_episode_id", "episode_start", "episode_end", "alert_time",
    "truth_incident_id", "match_status",
]
DETAIL_COLUMNS = [
    "truth_incident_id", "start_time", "end_time", "root_cause_service", "method",
    "expected_complete_windows", "observed_complete_windows", "scored_complete_windows",
    "observation_complete", "detected_episode_id", "detected", "alert_time",
    "detection_delay_ms", "candidate_count", "candidate_recalled", "rank",
    "top1", "top3", "reciprocal_rank", "status",
]


@dataclass
class EndToEndResult:
    """Prediction, matching, per-truth and aggregate outputs."""

    episodes: pd.DataFrame
    rankings: pd.DataFrame
    detections: pd.DataFrame
    incident_details: pd.DataFrame
    summary: pd.DataFrame
    coverage: dict


def _check_window(window_ms):
    if isinstance(window_ms, bool) or not isinstance(window_ms, (int, np.integer)) or window_ms <= 0:
        raise ValueError("window_ms must be a positive integer")


def _scope_check(frame):
    for column in ("service", "split", "detector"):
        if column in frame and (frame[column].isna().any() or frame[column].nunique() > 1):
            raise ValueError(f"Evaluate one stream at a time; ambiguous {column}")


def _prepare_monitoring(scores, window_ms):
    """Keep observed-but-unscored windows distinct from normal scored rows."""
    _scope_check(scores)
    scores = scores.copy()
    if "window_start_ms" in scores:
        scores = scores.drop(columns=["window_start"], errors="ignore").rename(
            columns={"window_start_ms": "window_start"}
        )
    required = ["window_start", "caller", "callee", "anomaly_score", "is_anomaly"]
    require_columns(scores, required)
    scores = clean_nodes(scores)
    scores["window_start"] = timestamp_ms(scores.window_start, "window_start")
    if (scores.window_start % window_ms != 0).any():
        raise ValueError("Timestamps do not align with window_ms")
    if scores.duplicated(["window_start", "caller", "callee"]).any():
        raise ValueError("Duplicate edge/window keys")
    scored_mask = flags(scores.is_scored, "is_scored").eq(1) if "is_scored" in scores else pd.Series(
        True, index=scores.index, dtype=bool
    )
    scored_rows = scores.loc[scored_mask]
    if not scored_rows.empty:
        scored_rows = prepare_scores(scored_rows, window_ms)
    else:
        scored_rows = scored_rows[required].copy()
        scored_rows["anomaly_score"] = scored_rows["anomaly_score"].astype(float)
        scored_rows["is_anomaly"] = scored_rows["is_anomaly"].astype(int)
    coverage = {
        "n_observed_rows": len(scores),
        "n_scored_rows": len(scored_rows),
        "n_observed_windows": int(scores.window_start.nunique()),
        "n_scored_windows": int(scored_rows.window_start.nunique()),
    }
    return scores, scored_rows, coverage


def _prepare_intervals(frame, *, truth=False):
    cols = ["incident_id", "start_time", "end_time"]
    if truth:
        cols += ["root_cause_service"]
    require_columns(frame, cols)
    data = frame[cols].copy()
    if data.isna().any().any():
        raise ValueError("Missing interval label fields")
    for col in (["incident_id", "root_cause_service"] if truth else ["incident_id"]):
        data[col] = data[col].astype(str).str.strip()
        if data[col].eq("").any():
            raise ValueError(f"Empty identifier: {col}")
    if data.incident_id.duplicated().any():
        raise ValueError("Incident IDs must be unique within a monitoring stream")
    for col in ("start_time", "end_time"):
        data[col] = timestamp_ms(data[col], col)
    if (data.end_time <= data.start_time).any():
        raise ValueError("Expected positive-length intervals [start_time, end_time)")
    return data.sort_values(["start_time", "end_time", "incident_id"]).reset_index(drop=True)


def match_detected_incidents(episodes, truth, window_ms=60_000, *, complete_truth=True):
    """One-to-one chronological matching by first-alert availability.

    An episode's first anomalous window closes at episode.start_time + window_ms.
    It is eligible for a truth interval only if start < alert_time <= end: a
    prediction already available before injection is not a new detection.
    If several unmatched truth intervals contain that timestamp, assign the
    one ending earliest (then earlier start, then lexicographic incident ID).
    Earliest alert/earliest deadline matching maximizes cardinality for these
    point/interval matches and is deterministic even for overlapping truths.
    The inclusive end permits a window that closes exactly at fault end.

    Unmatched episodes are false positives only if complete_truth=True.
    """
    _check_window(window_ms)
    episodes = _prepare_intervals(episodes)
    truth = _prepare_intervals(truth, truth=True)
    if (
        ((episodes.start_time % window_ms != 0) | (episodes.end_time % window_ms != 0)).any()
        or (episodes.end_time - episodes.start_time < window_ms).any()
    ):
        raise ValueError("Expected aligned, complete-window detected episodes")
    if (episodes.start_time.iloc[1:].to_numpy() < episodes.end_time.iloc[:-1].to_numpy()).any():
        raise ValueError("Detected episodes must not overlap")
    truths = list(truth.itertuples(index=False))
    active = []
    cursor = 0
    out = []
    for e in episodes.itertuples(index=False):
        alert_time = int(e.start_time) + window_ms
        while cursor < len(truths) and truths[cursor].start_time < alert_time:
            t = truths[cursor]
            heapq.heappush(active, (int(t.end_time), int(t.start_time), t.incident_id))
            cursor += 1
        while active and active[0][0] < alert_time:
            heapq.heappop(active)
        match = heapq.heappop(active)[2] if active else None
        status = "matched" if match is not None else (
            "false_positive" if complete_truth else "unmatched_incomplete_truth"
        )
        out.append((e.incident_id, e.start_time, e.end_time, alert_time, match, status))
    return pd.DataFrame(out, columns=DETECTION_COLUMNS)


def compute_detection_delay(alert_time, truth_start):
    """Nonnegative milliseconds from fault start to completed-window alert."""
    if int(alert_time) < int(truth_start):
        raise ValueError("An alert before the fault cannot have a detection delay")
    return int(alert_time) - int(truth_start)


def _rate(numerator, denominator):
    return float(numerator / denominator) if denominator else np.nan


def compute_candidate_recall(details, *, conditional=False):
    """Root present among ranked candidates, per truth (or matched truths)."""
    data = details.loc[details.detected.eq(1)] if conditional else details
    return _rate(data.candidate_recalled.sum(), len(data))


def summarize_evaluation(details, detections, coverage, methods, *, complete_truth=True):
    """Aggregate event-level metrics; missing labels/denominators are NaN."""
    rows = []
    count_episodes = len(detections)
    count_matched = int(detections.match_status.eq("matched").sum())
    unmatched = count_episodes - count_matched
    for method in methods:
        part = details.loc[details.method.eq(method)]
        matched = part.loc[part.detected.eq(1)]
        count_truth = len(part)
        count_detected = len(matched)
        n_partial = int(part.observation_complete.eq(False).sum())
        rows.append({
            "method": method,
            "n_truth_incidents": count_truth,
            "n_detected_episodes": count_episodes,
            "n_matched_incidents": count_detected,
            "n_missed_incidents": count_truth - count_detected,
            "n_unmatched_episodes": unmatched,
            "n_false_positive_episodes": unmatched if complete_truth else np.nan,
            "detection_precision": _rate(count_matched, count_episodes) if complete_truth else np.nan,
            "detection_recall": _rate(count_detected, count_truth),
            "mean_detection_delay_ms": matched.detection_delay_ms.mean(),
            "median_detection_delay_ms": matched.detection_delay_ms.median(),
            "candidate_recall_all_truth": compute_candidate_recall(part),
            "candidate_recall_given_detected": compute_candidate_recall(part, conditional=True),
            "end_to_end_top1": part.top1.mean(),
            "end_to_end_top3": part.top3.mean(),
            "end_to_end_mrr": part.reciprocal_rank.mean(),
            "localization_top1_given_detected": matched.top1.mean(),
            "localization_top3_given_detected": matched.top3.mean(),
            "localization_mrr_given_detected": matched.reciprocal_rank.mean(),
            "n_truth_partial_observation": n_partial,
            "n_truth_no_scored_windows": int(part.scored_complete_windows.eq(0).sum()),
            "truth_window_observation_coverage": _rate(
                part.observed_complete_windows.sum(), part.expected_complete_windows.sum()
            ),
            "truth_window_scoring_coverage": _rate(
                part.scored_complete_windows.sum(), part.expected_complete_windows.sum()
            ),
            **coverage,
            "score_row_coverage": _rate(coverage["n_scored_rows"], coverage["n_observed_rows"]),
            "complete_truth": complete_truth,
        })
    return pd.DataFrame(rows)


def _window_count(times, start, end, window_ms):
    # A complete monitored window is counted by its availability time.
    return int(np.searchsorted(times, end - window_ms, side="right")
               - np.searchsorted(times, start - window_ms, side="right"))


def _first_alert_rankings(scored, episodes, topology, ranker, alpha, methods, window_ms):
    parts = []
    groups = scored.loc[scored.window_start.isin(episodes.start_time)].groupby("window_start", sort=False)
    for episode in episodes.itertuples(index=False):
        first = pd.DataFrame([{
            "incident_id": episode.incident_id,
            "start_time": episode.start_time,
            "end_time": int(episode.start_time) + window_ms,
        }])
        # A ranker receives only rows from the first available alert window.
        ranking = ranker(groups.get_group(episode.start_time).copy(), first, topology, alpha=alpha)
        require_columns(ranking, ["incident_id", "method", "service_id", "rank"])
        if not ranking.incident_id.eq(episode.incident_id).all():
            raise ValueError("Ranker returned an unrelated incident")
        if not ranking.method.isin(methods).all():
            raise ValueError("Ranker returned an undeclared method")
        if ranking[["method", "service_id", "rank"]].isna().any().any():
            raise ValueError("Ranker returned missing candidate data")
        if ranking.duplicated(["method", "service_id"]).any():
            raise ValueError("Ranker returned duplicate candidates")
        for _, part in ranking.groupby("method"):
            if sorted(part["rank"].tolist()) != list(range(1, len(part) + 1)):
                raise ValueError("Ranker must return unique, contiguous ranks starting at 1")
        if not ranking.empty:
            parts.append(ranking)
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=RANK_COLUMNS)


def evaluate_end_to_end(
    scores, truth, topology, *, window_ms=60_000, alpha=0.6,
    ranker: Callable = rank_incidents, methods: Sequence[str] = ("baseline", "graph"),
    complete_truth=True, episode_prefix="",
):
    """Evaluate one application/split/detector monitoring stream.

    Scores include all monitoring windows, not only known fault windows or
    detected episodes. Required columns: window_start (ms), caller, callee,
    anomaly_score, is_anomaly; optional is_scored (false rows are unavailable,
    not normal). An alias window_start_ms is accepted. Scores and train-only
    topology must be frozen before monitoring. Truth requires incident_id,
    start_time, end_time, root_cause_service and is used only in evaluation.

    Predictions are made at first-alert window close using only that window.
    Additional episode windows are tracked for event deduplication, not used
    to improve the first-alert ranking. Unmatched truths and missing candidate
    roots contribute zero to unconditional Top1/Top3/MRR. Conditional metrics
    include all matched truths, including matches whose ranker misses the root.
    """
    _check_window(window_ms)
    if not np.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError("alpha must be finite and between 0 and 1")
    methods = tuple(methods)
    if not methods or len(set(methods)) != len(methods) or any(not isinstance(x, str) or not x for x in methods):
        raise ValueError("methods must be unique nonempty strings")
    if topology is None:
        raise ValueError("Pass train-only topology explicitly")
    observed, scored, coverage = _prepare_monitoring(scores, window_ms)
    episodes = detected_episodes(scored, window_ms=window_ms)
    if episode_prefix:
        episodes["incident_id"] = episodes["incident_id"].map(lambda incident_id: episode_prefix + incident_id)
    rankings = _first_alert_rankings(scored, episodes, topology, ranker, alpha, methods, window_ms)
    # Ground truth is read for matching and metrics, after episode detection and ranking.
    truth = _prepare_intervals(truth, truth=True)
    detections = match_detected_incidents(episodes, truth, window_ms, complete_truth=complete_truth)
    matches = {r.truth_incident_id: r for r in detections.itertuples(index=False) if r.match_status == "matched"}
    ranking_by_key = {key: data for key, data in rankings.groupby(["incident_id", "method"])}
    observed_windows = np.sort(observed.window_start.unique())
    scored_windows = np.sort(scored.window_start.unique())
    records = []
    for t in truth.itertuples(index=False):
        expected = int(t.end_time // window_ms - t.start_time // window_ms)
        n_observed = _window_count(observed_windows, t.start_time, t.end_time, window_ms)
        n_scored = _window_count(scored_windows, t.start_time, t.end_time, window_ms)
        match = matches.get(t.incident_id)
        for method in methods:
            data = ranking_by_key.get((match.detected_episode_id, method)) if match is not None else None
            candidate_count = len(data) if data is not None else 0
            rank = np.nan
            if candidate_count:
                hit = data.loc[data.service_id.eq(t.root_cause_service), "rank"]
                if not hit.empty:
                    rank = int(hit.iloc[0])
            candidate_recalled = int(pd.notna(rank))
            if match is None:
                status = "missed_no_observation" if n_observed == 0 else (
                    "missed_no_scores" if n_scored == 0 else (
                        "missed_partial_observation" if n_observed < expected or n_scored < expected
                        else "missed_no_matching_alert"
                    )
                )
            else:
                status = "root_ranked" if candidate_recalled else (
                    "matched_no_candidates" if not candidate_count else "matched_root_absent"
                )
            records.append({
                "truth_incident_id": t.incident_id,
                "start_time": t.start_time, "end_time": t.end_time,
                "root_cause_service": t.root_cause_service, "method": method,
                "expected_complete_windows": expected,
                "observed_complete_windows": n_observed,
                "scored_complete_windows": n_scored,
                "observation_complete": bool(expected > 0 and expected == n_observed),
                "detected_episode_id": match.detected_episode_id if match is not None else None,
                "detected": int(match is not None),
                "alert_time": match.alert_time if match is not None else np.nan,
                "detection_delay_ms": compute_detection_delay(match.alert_time, t.start_time)
                if match is not None else np.nan,
                "candidate_count": candidate_count,
                "candidate_recalled": candidate_recalled,
                "rank": rank,
                "top1": int(rank == 1),
                "top3": int(rank <= 3),
                "reciprocal_rank": (1.0 / rank) if candidate_recalled else 0.0,
                "status": status,
            })
    details = pd.DataFrame(records, columns=DETAIL_COLUMNS)
    summary = summarize_evaluation(details, detections, coverage, methods, complete_truth=complete_truth)
    return EndToEndResult(episodes, rankings, detections, details, summary, coverage)
