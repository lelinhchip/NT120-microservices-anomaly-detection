#!/usr/bin/env python
"""Reproduce V1 and compare fixed V2 variants on saved detector scores.

RCAEval: known-interval localization (not detection), all manifest cases;
the existing test split has already been inspected, so all results from it
are descriptive, not independent evidence for V2. The V2 parameter
choices were fixed heuristically and are not selected on either split.

Alibaba: detector-discovered intervals and unlabeled ranking/coverage
comparisons only. No ground truth, no TopK accuracy or MRR.
"""

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.localization.cli import clean_nodes, flags, prepare_scores, require_columns, timestamp_ms
from src.localization.ranking import detected_episodes, rank_incidents
from src.localization.ranking_v2 import DEFAULT_WEIGHTS, V2_METHODS, rank_incidents_v2
from src.localization.rcaeval_artifacts import DETECTORS, load_cases

METHODS = ("baseline", "graph", *V2_METHODS)
ALPHA = .6
CASE_COLUMNS = [
    "incident_id", "split", "start_time", "end_time", "root_cause_service", "fault_type", "label_source", "detector", "method",
    "root_rank", "candidate_count", "root_in_candidates", "top1_hit", "top3_hit",
    "reciprocal_rank", "scored_eval_rows", "eval_alerts", "eligible_edges",
    "full_eval_horizon_observed",
]


def compare_rankings(frame, episodes, topology, window_ms):
    v1 = rank_incidents(frame, episodes, topology, alpha=ALPHA)
    v2 = rank_incidents_v2(
        frame, episodes, topology, alpha=ALPHA, window_ms=window_ms,
        temporal_weights=DEFAULT_WEIGHTS,
    )
    candidates = v1.groupby(["incident_id", "method"])["service_id"].agg(frozenset).to_dict()
    for (incident_id, method), services in v2.groupby(["incident_id", "method"])["service_id"]:
        if frozenset(services) != candidates[(incident_id, "graph")]:
            raise AssertionError(f"V2 candidate universe differs: {incident_id}/{method}")
    v2_keys = set(zip(v2["incident_id"], v2["method"]))
    if v2_keys != {(i, m) for i in set(v1["incident_id"]) for m in V2_METHODS}:
        raise AssertionError("Missing V2 rankings")
    if v1.empty:
        return v2
    if v2.empty:
        raise AssertionError("V2 rankings unexpectedly empty")
    return pd.concat([v1, v2], ignore_index=True)


def verify_v1(ranks, original, detector, case_id, tolerance=1e-9):
    keys = ["incident_id", "method", "service_id", "rank"]
    actual = ranks.loc[ranks["method"].isin(["baseline", "graph"]), keys + ["score"]]
    expected = original.loc[original["detector"].eq(detector), keys + ["score"]]
    actual = actual.sort_values(keys).reset_index(drop=True)
    expected = expected.sort_values(keys).reset_index(drop=True)
    pd.testing.assert_frame_equal(actual[keys], expected[keys], check_dtype=False)
    np.testing.assert_allclose(
        actual["score"].to_numpy(dtype=float), expected["score"].to_numpy(dtype=float),
        atol=tolerance, rtol=tolerance, err_msg=f"{case_id} V1 score regression",
    )


def _grade(case, detector, rankings, frame):
    """Ground-truth root enters here, after ranking."""
    rows = []
    for method in METHODS:
        r = rankings.loc[rankings["method"].eq(method)]
        root = r.loc[r["service_id"].eq(case.label["root_cause_service"]), "rank"]
        if len(root) > 1:
            raise AssertionError("Duplicate candidate")
        rank = int(root.iloc[0]) if len(root) else None
        rows.append(dict(
            incident_id=case.incident_id, split=case.label["split"],
            start_time=case.label["start_time"], end_time=case.label["end_time"],
            label_source=case.label["label_source"],
            root_cause_service=case.label["root_cause_service"], fault_type=case.label["fault_type"],
            detector=detector, method=method, root_rank=rank, candidate_count=len(r),
            root_in_candidates=rank is not None, top1_hit=int(rank == 1),
            top3_hit=int(rank is not None and rank <= 3),
            reciprocal_rank=1/rank if rank is not None else 0.0,
            scored_eval_rows=len(frame), eval_alerts=int(frame["is_anomaly"].sum()),
            eligible_edges=case.eligible_edges,
            full_eval_horizon_observed=case.full_eval_horizon_observed,
        ))
    return pd.DataFrame(rows, columns=CASE_COLUMNS)


def _summary(cases, groups):
    return cases.groupby(groups, sort=False).agg(
        n_cases=("incident_id", "size"), Top1=("top1_hit", "mean"),
        Top3=("top3_hit", "mean"), MRR=("reciprocal_rank", "mean"),
        candidate_coverage=("root_in_candidates", "mean"),
        mean_candidates=("candidate_count", "mean"),
        n_unranked=("candidate_count", lambda s: int(s.eq(0).sum())),
        n_incomplete_horizon=("full_eval_horizon_observed", lambda s: int((~s).sum())),
    ).reset_index()


def _rank_change(cases):
    baseline = cases.loc[cases["method"].eq("graph"), ["incident_id", "split", "detector", "root_rank"]]
    baseline = baseline.rename(columns={"root_rank": "v1_graph_rank"})
    merged = cases.loc[cases["method"].isin(V2_METHODS)].merge(
        baseline, on=["incident_id", "split", "detector"], validate="many_to_one"
    )
    current = pd.to_numeric(merged["root_rank"], errors="coerce").astype(float)
    previous = pd.to_numeric(merged["v1_graph_rank"], errors="coerce").astype(float)
    merged["rank_change"] = np.select(
        [current.isna() & previous.isna(), current.isna(), previous.isna(), current.lt(previous), current.gt(previous)],
        ["both_unranked", "lost_root", "gained_root", "improved", "worse"],
        default="unchanged",
    )
    return merged


def evaluate_rcaeval(input_dir, split):
    parts = []
    grades = []
    checks = []
    archive_digests = []
    cases = list(load_cases(Path(input_dir) / split))
    if not cases:
        raise ValueError("No cases found")
    for case in cases:
        window_ms = case.config["window_ms"]
        if case.config["alpha"] != ALPHA:
            raise ValueError("V1 artifact alpha does not match fixed evaluator alpha")
        archive_digests.append(case.archive_sha256)
        if case.label["split"] != split:
            raise ValueError("Split mismatch")
        # No root-cause service label is passed into the rankers.
        episodes = pd.DataFrame([{k: case.label[k] for k in ("incident_id", "start_time", "end_time")}])
        for detector in DETECTORS:
            frame = case.evaluation_frame(detector)
            rankings = compare_rankings(frame, episodes, case.topology, window_ms)
            verify_v1(rankings, case.original_rankings, detector, case.incident_id)
            grades.append(_grade(case, detector, rankings, frame))
            checks.append(dict(
                incident_id=case.incident_id, detector=detector, v1_regression="passed",
                full_eval_horizon_observed=case.full_eval_horizon_observed,
                scored_rows=len(frame), alerts=int(frame["is_anomaly"].sum()),
            ))
            if not rankings.empty:
                parts.append(rankings.assign(detector=detector, split=split))
    all_results = pd.concat(grades, ignore_index=True)
    if len(all_results) != len(cases) * len(DETECTORS) * len(METHODS):
        raise AssertionError("Case denominator mismatch")
    rankings = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    change = _rank_change(all_results)
    tables = {
        "all_case_results.csv": all_results,
        "localization_summary.csv": _summary(all_results, ["split", "detector", "method"]),
        "summary_by_fault.csv": _summary(all_results, ["split", "detector", "method", "fault_type"]),
        "rank_change_by_case.csv": change,
        "rank_change_summary.csv": change.groupby(["split", "detector", "method", "rank_change"])
        .size().rename("cases").reset_index(),
        "v1_regression_checks.csv": pd.DataFrame(checks),
        "rankings.csv": rankings,
    }
    if not rankings.empty:
        tables["top3.csv"] = rankings.loc[rankings["rank"].le(3)]
    metadata = dict(
        dataset="RCAEval RE2-OB",
        split=split,
        protocol="fixed-v2 known-interval localization on saved RCAEval detector outputs",
        alpha=ALPHA,
        temporal_weights=list(DEFAULT_WEIGHTS),
        methods=list(METHODS),
        parameter_selection="heuristic fixed defaults; no test-based selection",
        test_already_seen=True,
        claim="descriptive comparison only; not an independent test of new ranking method",
        ground_truth_available=True,
        known_incident_interval=True,
        n_cases=len(cases), window_ms=cases[0].config["window_ms"],
        archive_sha256=sorted(set(archive_digests)),
        insufficient_horizon="no ranking; counted as zero hits/RR",
    )
    return tables, metadata


def _read_alibaba(input_dir, split):
    input_dir = Path(input_dir)
    config = json.loads((input_dir / "experiment_config.json").read_text(encoding="utf-8"))
    if config.get("reference_graph_source") != "train_only":
        raise ValueError("Require a train-only reference graph")
    window_ms = int(config["window_ms"])
    if window_ms != 60_000:
        raise ValueError("Expected Alibaba TV2 window_ms=60000")
    bounds = config["split"]
    start, end = (
        (int(bounds["train_end_ms"]), int(bounds["validation_end_ms"]))
        if split == "validation"
        else (int(bounds["validation_end_ms"]), int(bounds["data_end_ms"]))
    )
    apps = [str(app) for app in config["selected_services"]]
    if not apps or len(set(apps)) != len(apps):
        raise ValueError("Invalid application scope list")
    graph = clean_nodes(pd.read_parquet(input_dir / "call_graph.parquet"))
    require_columns(graph, ["service", "caller", "callee"])
    tables = {}
    files = {
        "median_mad": f"tv3_mad_{split}.parquet",
        "isolation_forest": f"tv3_if_{split}.parquet",
    }
    for detector, filename in files.items():
        raw = pd.read_parquet(input_dir / filename)
        require_columns(raw, [
            "service", "caller", "callee", "window_start_ms", "anomaly_score",
            "is_anomaly", "is_scored", "detector", "split",
        ])
        if (raw.empty or raw["service"].isna().any()
                or set(raw["service"].astype(str)) != set(apps)
                or not raw["split"].astype(str).eq(split).all()
                or not raw["detector"].astype(str).eq(detector).all()
                or not flags(raw["is_scored"], "is_scored").eq(1).all()):
            raise ValueError(f"Invalid raw metadata: {filename}")
        times = timestamp_ms(raw["window_start_ms"], "window_start_ms")
        if not (times.ge(start) & times.lt(end)).all():
            raise ValueError(f"Timestamp outside declared {split} bounds")
        tables[detector] = raw
    source_files = [input_dir / filename for filename in files.values()] + [
        input_dir / "experiment_config.json", input_dir / "call_graph.parquet"
    ]
    return apps, graph, tables, config, window_ms, {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files
    }


def top3_agreement(ranks):
    """Set overlap against V1 graph, not Top-3 correctness (no labels)."""
    scope = ["app_scope", "split", "detector"]
    rows = []
    for key, block in ranks.loc[ranks["rank"].le(3)].groupby(scope):
        ref = block.loc[block["method"].eq("graph")].groupby("incident_id")["service_id"].agg(frozenset)
        for method in METHODS:
            current = block.loc[block["method"].eq(method)].groupby("incident_id")["service_id"].agg(frozenset)
            if set(ref.index) != set(current.index):
                raise AssertionError("Different ranked incident set")
            overlaps = [len(ref[i] & current[i]) / len(ref[i] | current[i]) for i in ref.index]
            changed = sum(ref[i] != current[i] for i in ref.index)
            rows.append(dict(
                zip(scope, key), method=method, ranked_intervals=len(ref),
                top3_set_changed_count=changed,
                top3_set_changed_fraction=changed / len(ref),
                mean_top3_jaccard=float(np.mean(overlaps)),
            ))
    return pd.DataFrame(rows, columns=[
        *scope, "method", "ranked_intervals", "top3_set_changed_count",
        "top3_set_changed_fraction", "mean_top3_jaccard"
    ])


def evaluate_alibaba(input_dir, split, app_scope=None):
    apps, graph, tables, config, window_ms, digests = _read_alibaba(input_dir, split)
    if app_scope is not None:
        if app_scope not in apps:
            raise ValueError(f"Unknown app scope {app_scope}")
        apps = [app_scope]
    combined_ranks, combined_intervals, summaries = [], [], []
    for app in apps:
        ref = graph.loc[graph["service"].astype(str).eq(app)]
        if ref.empty or ref.duplicated(["caller", "callee"]).any():
            raise ValueError(f"Empty or duplicate train topology: {app}")
        topology = set(ref[["caller", "callee"]].itertuples(index=False, name=None))
        app_scores = {
            detector: prepare_scores(raw.loc[raw["service"].astype(str).eq(app)], window_ms)
            for detector, raw in tables.items()
        }
        keys = ["window_start", "caller", "callee"]
        pd.testing.assert_frame_equal(
            app_scores["median_mad"][keys], app_scores["isolation_forest"][keys], check_dtype=False
        )
        for detector, scores in app_scores.items():
            episodes = detected_episodes(scores, window_ms)
            print(f"{split} {app} {detector}: {len(episodes)} incidents", flush=True)
            ranks = compare_rankings(scores, episodes, topology, window_ms)
            combined_ranks.append(ranks.assign(app_scope=app, detector=detector, split=split))
            combined_intervals.append(episodes.assign(app_scope=app, detector=detector, split=split))
            v1_top = ranks.loc[ranks["method"].eq("graph") & ranks["rank"].eq(1)].set_index("incident_id")["service_id"]
            for method in METHODS:
                rows = ranks.loc[ranks["method"].eq(method)]
                top = rows.loc[rows["rank"].eq(1)].set_index("incident_id")
                change = top["service_id"].ne(v1_top.reindex(top.index))
                summaries.append(dict(
                    app_scope=app, split=split, detector=detector, method=method,
                    score_rows=len(scores), alerts=int(scores["is_anomaly"].sum()),
                    detected_intervals=len(episodes), ranked_intervals=rows["incident_id"].nunique(),
                    mean_candidates=rows.groupby("incident_id").size().mean(),
                    top1_changed_vs_v1_graph_count=int(change.sum()),
                    top1_changed_vs_v1_graph_fraction=change.mean(),
                    mean_top1_incoming_coverage=top["incoming_coverage"].mean() if method in V2_METHODS else None,
                    mean_top1_outgoing_coverage=top["outgoing_coverage"].mean() if method in V2_METHODS else None,
                ))
    ranks = pd.concat(combined_ranks, ignore_index=True)
    tables = {
        "rankings.parquet": ranks,
        "top3.parquet": ranks.loc[ranks["rank"].le(3)],
        "detected_episodes.csv": pd.concat(combined_intervals, ignore_index=True),
        "unlabeled_ranking_summary.csv": pd.DataFrame(summaries),
        "top3_agreement.csv": top3_agreement(ranks),
    }
    metadata = dict(
        dataset="Alibaba Cluster Trace Microservices",
        split=split, app_scopes=apps,
        protocol="rank detector-discovered intervals on existing TV2 scored inputs",
        alpha=ALPHA, temporal_weights=list(DEFAULT_WEIGHTS), methods=list(METHODS),
        window_ms=window_ms, source_files_sha256=digests,
        reference_graph_source=config["reference_graph_source"],
        ground_truth_available=False, known_incident_interval=False,
        claim="rank change and observation coverage only; no accuracy, recall, or MRR",
    )
    return tables, metadata


def verify_saved_alibaba_v1(top3, episodes, original_root):
    """Optional exact-episode and Top-3 parity check against the shipped V1 run."""
    original_root = Path(original_root)
    scope = ["app_scope", "split", "detector"]
    check = []
    for key, interval in episodes.groupby(scope):
        app, split, detector = key
        directory = original_root / split / app / detector
        old_interval = pd.read_csv(directory / "detected_episodes.csv")
        cols = ["incident_id", "start_time", "end_time"]
        pd.testing.assert_frame_equal(
            interval[cols].sort_values("incident_id").reset_index(drop=True),
            old_interval[cols].sort_values("incident_id").reset_index(drop=True), check_dtype=False,
        )
        actual = top3.loc[
            top3["app_scope"].eq(app) & top3["split"].eq(split)
            & top3["detector"].eq(detector) & top3["method"].isin(["baseline", "graph"])
        ]
        expected = pd.read_csv(directory / "root_cause_top3.csv")
        verify_v1(actual, expected.assign(detector=detector), detector, "/".join(key))
        check.append(dict(
            app_scope=app, split=split, detector=detector, detected_intervals=len(interval),
            v1_top3_rows=len(actual), v1_regression="passed",
        ))
    return pd.DataFrame(check)


def run(dataset, input_dir, output_dir, split, app_scope=None, overwrite=False, verify_alibaba_v1=False):
    output_dir = Path(output_dir)
    if output_dir.exists() and any(output_dir.iterdir()) and not overwrite:
        raise ValueError("Output directory already nonempty (use --overwrite explicitly)")
    if output_dir.resolve() == Path(input_dir).resolve():
        raise ValueError("Output and input directories must differ")
    if dataset == "rcaeval":
        if app_scope or verify_alibaba_v1:
            raise ValueError("--app-scope and --verify-alibaba-v1 are only for Alibaba")
        tables, metadata = evaluate_rcaeval(input_dir, split)
    elif dataset == "alibaba":
        tables, metadata = evaluate_alibaba(input_dir, split, app_scope)
        if verify_alibaba_v1:
            tables["v1_regression_checks.csv"] = verify_saved_alibaba_v1(
                tables["top3.parquet"], tables["detected_episodes.csv"], ROOT / "results/root_cause_localization"
            )
    else:
        raise ValueError(f"Unsupported dataset: {dataset}")
    metadata["ranking_source_sha256"] = hashlib.sha256(
        (ROOT / "src/localization/ranking_v2.py").read_bytes()
    ).hexdigest()
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, table in tables.items():
        if filename.endswith(".parquet"):
            table.to_parquet(output_dir / filename, index=False, compression="zstd")
        else:
            table.to_csv(output_dir / filename, index=False)
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(tables.get("localization_summary.csv", tables.get("unlabeled_ranking_summary.csv")).to_string(index=False))
    print(f"Wrote {output_dir}")
    return tables, metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=["rcaeval", "alibaba"], default="rcaeval")
    parser.add_argument("--input-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["validation", "test"], required=True)
    parser.add_argument("--app-scope", help="Optional Alibaba app; otherwise all configured apps")
    parser.add_argument("--verify-alibaba-v1", action="store_true", help="Verify archived Alibaba V1 episodes and Top-3 (matching original inputs only)")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    if args.input_dir is None:
        args.input_dir = ROOT / "results" / ("rcaeval" if args.dataset == "rcaeval" else "full_dataset_detection")
    try:
        run(args.dataset, args.input_dir, args.output_dir, args.split, args.app_scope, args.overwrite, args.verify_alibaba_v1)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
