"""Controlled V1 graph ablation on precomputed detector outputs.

The candidate set, alerts, intervals and train-only topology never change.
Alpha is chosen from validation by a predeclared ranking of metrics; the
provided test set was already published in V1 and is descriptive, not a new
untouched test. Do not tune alpha/components from test outcomes.
"""
import numpy as np
import pandas as pd

from .diagnostics import case_components
from .rcaeval_artifacts import DETECTORS

DEFAULT_ALPHAS = (0., .2, .4, .6, .8, 1.)


def rank_ablation(components, variant, alpha):
    """Rank the same candidates by an alternative combination.

    V1 uses alpha*A + (1-alpha)*(0.5*D+0.5*U).
    D=max(incoming-outgoing,0), U=caller support. Single-component
    variants remove the other terms; + variants preserve the V1 alpha
    budget but assign all graph weight to one graph feature.
    """
    if not np.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError("alpha must be finite and in [0,1]")
    x = components.copy()
    scores = {
        "A_only": lambda: x.A,
        "D_only": lambda: x.D,
        "U_only": lambda: x.U,
        "A_plus_D": lambda: alpha * x.A + (1 - alpha) * x.D,
        "A_plus_U": lambda: alpha * x.A + (1 - alpha) * x.U,
        "full": lambda: alpha * x.A + (1 - alpha) * x.P,
    }
    if variant not in scores:
        raise ValueError(f"Unknown ablation variant: {variant}")
    x["score"] = scores[variant]()
    if not np.isfinite(x["score"].to_numpy(dtype=float)).all():
        raise ValueError("Non-finite ablation score")
    x = x.sort_values(["score", "service_id"], ascending=[False, True]).reset_index(drop=True)
    x["rank"] = np.arange(1, len(x) + 1)
    return x[["service_id", "score", "rank"]]


def _grade(case, detector, frame, ranking, experiment, variant, method, alpha):
    # Labels are consulted here only, after ranking has finished.
    match = ranking.loc[ranking.service_id.eq(case.label["root_cause_service"]), "rank"]
    position = int(match.iloc[0]) if not match.empty else None
    return {
        **case.label, "detector": detector, "experiment": experiment,
        "variant": variant, "method": method, "alpha": alpha,
        "root_rank": position, "candidate_count": len(ranking),
        "root_in_candidates": position is not None, "top1": int(position == 1),
        "top3": int(position is not None and position <= 3),
        "reciprocal_rank": 1.0 / position if position is not None else 0.0,
        "scored_eval_rows": len(frame), "eval_alerts": int(frame.is_anomaly.sum()),
        "full_eval_horizon_observed": case.full_eval_horizon_observed,
    }


def summarize_ablation(details):
    keys = ["split", "detector", "experiment", "variant", "method", "alpha"]
    if details.duplicated(keys + ["incident_id"]).any():
        raise ValueError("Duplicate ablation results")
    return details.groupby(keys, dropna=False, sort=True).agg(
        n_cases=("incident_id", "size"), Top1=("top1", "mean"), Top3=("top3", "mean"),
        MRR=("reciprocal_rank", "mean"), candidate_recall=("root_in_candidates", "mean"),
        mean_candidates=("candidate_count", "mean"),
        n_unranked=("candidate_count", lambda values: int(values.eq(0).sum())),
    ).reset_index()


def _validate_cases(cases, split):
    if not cases or any(c.label["split"] != split for c in cases):
        raise ValueError(f"Expected nonempty {split} split")
    if len({c.incident_id for c in cases}) != len(cases):
        raise ValueError("Duplicate incident IDs")
    if any(c.config != cases[0].config for c in cases):
        raise ValueError("Inconsistent source configs")


def run_alpha_ablation(validation_cases, alphas=DEFAULT_ALPHAS):
    """Sweep graph alpha ONLY on validation cases, including both endpoints."""
    validation_cases = list(validation_cases)
    _validate_cases(validation_cases, "validation")
    alphas = tuple(float(x) for x in alphas)
    if (not alphas or len(set(alphas)) != len(alphas)
            or any(not np.isfinite(x) or not 0 <= x <= 1 for x in alphas)
            or not {0., 1.}.issubset(alphas)):
        raise ValueError("Alpha grid must be unique, finite, in [0,1], include 0 and 1")
    rows = []
    for case in validation_cases:
        for detector in DETECTORS:
            components, frame, _ = case_components(case, detector)
            baseline = rank_ablation(components, "A_only", 1.0)
            for alpha in alphas:
                ranks = rank_ablation(components, "full", alpha)
                if alpha == 1:
                    pd.testing.assert_frame_equal(ranks, baseline, check_dtype=False)
                rows.append(_grade(case, detector, frame, ranks, "alpha_sweep", "full", "graph", alpha))
    details = pd.DataFrame(rows)
    return details, summarize_ablation(details)


def select_validation_alpha(summary, reference_alpha=.6):
    """Per detector: maximize MRR, then Top3, Top1; prefer V1 proximity, then larger alpha."""
    if set(summary.split) != {"validation"} or set(summary.experiment) != {"alpha_sweep"}:
        raise ValueError("Select alpha from validation alpha_sweep only")
    chosen = {}
    for detector in DETECTORS:
        rows = summary.loc[summary.detector.eq(detector)].copy()
        if rows.empty or rows.alpha.duplicated().any() or rows.n_cases.nunique() != 1:
            raise ValueError(f"Incomplete or inconsistent validation grid: {detector}")
        rows["distance_to_v1"] = (rows.alpha - reference_alpha).abs().round(12)
        row = rows.sort_values(
            ["MRR", "Top3", "Top1", "distance_to_v1", "alpha"],
            ascending=[False, False, False, True, False]
        ).iloc[0]
        chosen[detector] = float(row.alpha)
    return chosen


def run_component_ablation(cases):
    """Compare isolated and combined graph features at the unmodified V1 alpha."""
    cases = list(cases)
    if not cases:
        raise ValueError("No cases")
    variant_specs = (
        ("A_only", 1.), ("D_only", 0.), ("U_only", 0.),
        ("A_plus_D", None), ("A_plus_U", None), ("full", None)
    )
    rows = []
    for case in cases:
        for detector in DETECTORS:
            components, frame, _ = case_components(case, detector)
            for variant, fixed in variant_specs:
                alpha = case.config["alpha"] if fixed is None else fixed
                ranks = rank_ablation(components, variant, alpha)
                rows.append(_grade(case, detector, frame, ranks, "components", variant, variant, alpha))
    details = pd.DataFrame(rows)
    return details, summarize_ablation(details)


def evaluate_selected_alpha(test_cases, selected):
    """Evaluate V1 baseline, frozen V1 and validation-selected alpha on observed test."""
    cases = list(test_cases)
    _validate_cases(cases, "test")
    if set(selected) != set(DETECTORS):
        raise ValueError("Provide validation-selected alpha for each detector")
    rows = []
    for case in cases:
        for detector in DETECTORS:
            components, frame, _ = case_components(case, detector)
            variants = [("baseline_A", "A_only", 1.),
                        ("frozen_graph_v1", "full", case.config["alpha"]),
                        ("validation_selected_graph", "full", selected[detector])]
            for method, variant, alpha in variants:
                ranks = rank_ablation(components, variant, alpha)
                rows.append(_grade(case, detector, frame, ranks, "test_transfer", variant, method, alpha))
    details = pd.DataFrame(rows)
    return details, summarize_ablation(details)
