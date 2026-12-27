"""Post-hoc diagnostics for the frozen V1 known-interval localization protocol.

Failure categories are observable stages, not causal diagnoses: lack of an
alert does not prove the detector is broken, nor does low rank prove a
particular service is healthy.
"""
import numpy as np
import pandas as pd

from . import ranking
from .rcaeval_artifacts import DETECTORS


CASE_KEYS = ["split", "incident_id", "detector"]


def classify_failure(row):
    """Classify one detector/method result, with mutually exclusive stages."""
    if not row["full_eval_horizon_observed"]:
        return "insufficient_observation"
    if row["scored_eval_rows"] == 0:
        return "no_scored_rows"
    if row["eval_alerts"] == 0:
        return "no_alert"
    if row["candidate_count"] == 0:
        return "no_candidates"
    if not row["root_in_candidates"]:
        return "root_absent"
    if row["root_rank"] == 1:
        return "top1_hit"
    if row["root_rank"] <= 3:
        return "top3_only"
    return "outside_top3"


def compare_rankings(case_results):
    """Join baseline and graph by case + detector, retaining unranked cases."""
    required = set(CASE_KEYS + ["method", "root_rank", "candidate_count",
        "root_cause_service", "fault_type", "root_in_candidates", "top1_hit",
        "top3_hit", "reciprocal_rank", "full_eval_horizon_observed",
        "scored_eval_rows", "eval_alerts"])
    if not required.issubset(case_results.columns):
        raise ValueError("Missing required case-result columns")
    if case_results.duplicated(CASE_KEYS + ["method"]).any():
        raise ValueError("Duplicate detector/method/case result")
    if set(case_results.method) != {"baseline", "graph"}:
        raise ValueError("Expected baseline and graph only")
    x = case_results.copy()
    x["failure_stage"] = x.apply(classify_failure, axis=1)
    baseline = x.loc[x.method.eq("baseline")].drop(columns="method")
    graph = x.loc[x.method.eq("graph")].drop(columns="method")
    paired = baseline.merge(graph, on=CASE_KEYS, how="outer",
                            suffixes=("_baseline", "_graph"), indicator=True,
                            validate="one_to_one")
    if not paired["_merge"].eq("both").all():
        raise ValueError("Missing baseline or graph case result")
    shared = ["root_cause_service", "fault_type", "candidate_count",
              "root_in_candidates", "full_eval_horizon_observed", "scored_eval_rows", "eval_alerts"]
    for col in shared:
        if not paired[col + "_baseline"].eq(paired[col + "_graph"]).all():
            raise ValueError(f"Different V1 input/candidate properties: {col}")
        paired[col] = paired[col + "_baseline"]
        paired = paired.drop(columns=[col + "_baseline", col + "_graph"])
    a, b = paired.root_rank_baseline, paired.root_rank_graph
    both_ranked = a.notna() & b.notna()
    if (a.notna() != b.notna()).any():
        raise ValueError("V1 baseline and graph must use the same candidates")
    paired["rank_gain"] = (a - b).where(both_ranked)
    paired["rank_change"] = np.select(
        [~both_ranked, a.gt(b), a.lt(b)],
        ["unranked", "improved", "worsened"], default="unchanged"
    )
    paired["top3_gain"] = paired.top3_hit_graph - paired.top3_hit_baseline
    paired["reciprocal_rank_gain"] = paired.reciprocal_rank_graph - paired.reciprocal_rank_baseline
    return paired.drop(columns="_merge").sort_values(CASE_KEYS).reset_index(drop=True)


def analyze_candidate_coverage(comparison):
    """Case-level denominators: no missing/alert-free case is silently dropped."""
    output = []
    for (split, detector), rows in comparison.groupby(["split", "detector"], sort=True):
        n = len(rows)
        with_alert = rows.eval_alerts.gt(0)
        with_candidates = rows.candidate_count.gt(0)
        root = rows.root_in_candidates.astype(bool)
        output.append({
            "split": split, "detector": detector, "n_cases": n,
            "full_horizon_cases": int(rows.full_eval_horizon_observed.sum()),
            "scored_cases": int(rows.scored_eval_rows.gt(0).sum()),
            "alert_cases": int(with_alert.sum()),
            "ranked_cases": int(with_candidates.sum()),
            "root_candidate_cases": int(root.sum()),
            "candidate_recall_all_cases": float(root.mean()),
            "candidate_recall_given_ranked": float(root[with_candidates].mean()) if with_candidates.any() else np.nan,
            "candidate_recall_given_alert": float(root[with_alert].mean()) if with_alert.any() else np.nan,
            "mean_candidates_all_cases": float(rows.candidate_count.mean()),
        })
    return pd.DataFrame(output)


def summarize_failures(case_results):
    """One category per case/detector/method; proportions use all planned cases."""
    x = case_results.copy()
    x["failure_stage"] = x.apply(classify_failure, axis=1)
    groups = ["split", "detector", "method"]
    counts = x.groupby(groups + ["failure_stage"], sort=True).size().rename("n_cases").reset_index()
    totals = x.groupby(groups).size().rename("total_cases").reset_index()
    counts = counts.merge(totals, on=groups, validate="many_to_one")
    counts["fraction"] = counts.n_cases / counts.total_cases
    return counts


def case_components(case, detector):
    """Replay exactly the V1 input and compute difference/support components."""
    frame = case.evaluation_frame(detector)
    edges = ranking.edge_evidence(frame)
    components, _ = ranking.graph_components(edges, topology=case.topology)
    components["D"] = (components.incoming - components.outgoing).clip(lower=0)
    components["U"] = components.support
    return components, frame, edges


def analyze_score_components(case, detector):
    """For each ranked service, show exact score components and V1 rank changes.

    Verification against the stored full rankings makes this diagnostic fail
    loudly if its inputs no longer reproduce the archived V1 experiment.
    """
    components, frame, edges = case_components(case, detector)
    alpha = case.config["alpha"]
    rankings = {}
    for method in ("baseline", "graph"):
        computed = ranking.rank_candidates(components, case.incident_id, method, alpha=alpha)
        saved = case.original_rankings
        if "detector" in saved:
            saved = saved.loc[saved.detector.eq(detector) & saved.method.eq(method)].copy()
        elif not saved.empty:
            raise ValueError("Missing detector column in archived V1 ranking")
        a = computed[["service_id", "rank", "score", "A", "P"]].sort_values("service_id").reset_index(drop=True)
        b = saved[["service_id", "rank", "score", "A", "P"]].sort_values("service_id").reset_index(drop=True)
        if list(a.service_id) != list(b.service_id) or list(a["rank"]) != list(b["rank"]):
            raise ValueError(f"V1 rank reproduction mismatch: {case.incident_id}/{detector}/{method}")
        for value in ("score", "A", "P"):
            np.testing.assert_allclose(a[value].to_numpy(dtype=float), b[value].to_numpy(dtype=float),
                                       rtol=1e-9, atol=1e-12, equal_nan=True)
        rankings[method] = computed
        saved_row = case.original_results.loc[
            case.original_results.detector.eq(detector) & case.original_results.method.eq(method)
        ].iloc[0]
        if len(frame) != saved_row.scored_eval_rows or int(frame.is_anomaly.sum()) != saved_row.eval_alerts or len(computed) != saved_row.candidate_count:
            raise ValueError(f"V1 scored frame/count reproduction mismatch: {case.incident_id}/{detector}")
        root_position = computed.loc[computed.service_id.eq(case.label["root_cause_service"]), "rank"]
        if (root_position.empty and pd.notna(saved_row.root_rank)) or (
            not root_position.empty and root_position.iloc[0] != saved_row.root_rank
        ):
            raise ValueError(f"V1 root rank mismatch: {case.incident_id}/{detector}/{method}")
    if components.empty:
        return pd.DataFrame(columns=[
            "split", "incident_id", "detector", "fault_type", "service_id",
            "is_true_root", "A", "incoming", "outgoing", "D", "U", "P",
            "rank_baseline", "score_baseline", "rank_graph", "score_graph",
            "score_graph_gap_from_top1", "rank_gain", "n_observed_edges",
            "n_reference_observed_edges", "reference_edge_fraction",
        ])
    result = components.drop(columns="support")
    for method, table in rankings.items():
        result = result.merge(
            table[["service_id", "rank", "score"]].rename(
                columns={"rank": f"rank_{method}", "score": f"score_{method}"}),
            on="service_id", validate="one_to_one",
        )
    result["split"] = case.label["split"]
    result["incident_id"] = case.incident_id
    result["detector"] = detector
    result["fault_type"] = case.label["fault_type"]
    result["is_true_root"] = result.service_id.eq(case.label["root_cause_service"])
    result["rank_gain"] = result.rank_baseline - result.rank_graph
    result["score_graph_gap_from_top1"] = result.score_graph.max() - result.score_graph
    observed = set(edges[["caller", "callee"]].itertuples(index=False, name=None))
    result["n_observed_edges"] = len(observed)
    result["n_reference_observed_edges"] = len(observed & case.topology)
    result["reference_edge_fraction"] = len(observed & case.topology) / len(case.topology) if case.topology else np.nan
    return result.sort_values("rank_graph").reset_index(drop=True)


def analyze_cases(cases):
    """Return diagnostics tables; all case-level rows are retained."""
    cases = list(cases)
    if not cases or len({(c.label["split"], c.incident_id) for c in cases}) != len(cases):
        raise ValueError("Empty or duplicate cases")
    all_results = pd.concat([c.original_results for c in cases], ignore_index=True)
    all_results["failure_stage"] = all_results.apply(classify_failure, axis=1)
    comparison = compare_rankings(all_results)
    parts = [analyze_score_components(c, detector) for c in cases for detector in DETECTORS]
    nonempty = [p for p in parts if not p.empty]
    components = pd.concat(nonempty or parts[:1], ignore_index=True)
    return {
        "case_failure_details": all_results,
        "case_rank_comparison": comparison,
        "failure_summary": summarize_failures(all_results),
        "candidate_coverage": analyze_candidate_coverage(comparison),
        "score_component_analysis": components,
    }
