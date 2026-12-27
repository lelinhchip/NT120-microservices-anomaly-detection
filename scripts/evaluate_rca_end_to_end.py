"""Evaluate first-alert root-cause rankings on a labeled monitoring stream.

Two modes:
  * Supply continuous, frozen-detector scores, train-only graph and truth table.
    Explicitly declare whether labels cover the full monitored stream.
  * Replay shipped RCAEval artifacts after per-case calibration. These are
    fault-phase-only independent scores, not a held-out normal monitoring
    stream. The replay cannot establish false-alarm precision/rates.

Run from the repository root; see notebook 08 and docs/end_to_end_evaluation.md.
"""

import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.localization.cli import clean_nodes, read_table, require_columns
from src.localization.evaluation import evaluate_end_to_end, summarize_evaluation
from src.localization.ranking import rank_incidents

V1_METHODS = ("baseline", "graph")
V2_METHODS = ("v2_temporal", "v2_coverage", "v2_combined")
COVERAGE_KEYS = ("n_observed_rows", "n_scored_rows", "n_observed_windows", "n_scored_windows")


def create_ranker(window_ms, include_v2, include_multihop=False):
    """V2 is optional and shares the exact V1 first-alert input."""
    if include_multihop:
        from src.localization.multihop import ALL_METHODS, rank_all
        def ranker(scores, episodes, topology, alpha=0.6):
            return rank_all(scores,episodes,topology,alpha=alpha,window_ms=window_ms)
        return ranker, ALL_METHODS
    if not include_v2:
        return rank_incidents, V1_METHODS
    from src.localization.ranking_v2 import rank_incidents_v2

    def ranker(scores, episodes, topology, alpha=0.6):
        return pd.concat([
            rank_incidents(scores, episodes, topology, alpha=alpha),
            rank_incidents_v2(scores, episodes, topology, alpha=alpha, window_ms=window_ms),
        ], ignore_index=True)

    return ranker, V1_METHODS + V2_METHODS


def _scope_value(frame, column):
    if column not in frame:
        return None
    unique = frame[column].drop_duplicates()
    if frame[column].isna().any() or len(unique) > 1:
        raise ValueError(f"Select one monitoring stream; ambiguous {column}")
    return str(unique.iloc[0]) if len(unique) else None


def _file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(part)
    return digest.hexdigest()


def _tag(frame, **tags):
    return frame.assign(**tags)


def replay_rcaeval(root, splits, include_v2=False, alpha=None, include_multihop=False):
    """Fault-only archive replay, never report unmatched episodes as FP."""
    from src.localization.rcaeval_artifacts import DETECTORS, load_cases

    parts = {name: [] for name in ("summary", "details", "detections", "top3", "coverage")}
    inputs = []
    for split in splits:
        cases = list(load_cases(Path(root) / split))
        if not cases:
            raise ValueError(f"No cases in {split}")
        config = cases[0].config
        window_ms = config["window_ms"]
        use_alpha = config["alpha"] if alpha is None else alpha
        ranker, methods = create_ranker(window_ms, include_v2, include_multihop)
        inputs.append({
            "split": split,
            "archive_sha256": cases[0].archive_sha256,
            "n_cases": len(cases),
            "window_ms": window_ms,
            "alpha": use_alpha,
            "source_protocol": config["protocol"],
        })
        for detector in DETECTORS:
            details, detections, coverage_rows = [], [], []
            for case in cases:
                # Thresholds were fitted on all calibration rows. Never count
                # calibration alerts as held-out test alerts. Independent
                # archived data begins in phase=fault after label-aware
                # preprocessing. Do not slice to label start/end for ranking.
                independent = case.scores[detector].loc[
                    case.scores[detector]["phase"].eq("fault")
                ].copy()
                result = evaluate_end_to_end(
                    independent, pd.DataFrame([case.label]), case.topology,
                    window_ms=window_ms, alpha=use_alpha,
                    ranker=ranker, methods=methods, complete_truth=False,
                    episode_prefix=f"{case.incident_id}_{detector}_",
                )
                tags = {
                    "split": split, "detector": detector,
                    "case_id": case.incident_id, "fault_type": case.label["fault_type"],
                    "original_full_eval_horizon_observed": case.full_eval_horizon_observed,
                }
                details.append(_tag(result.incident_details, **tags))
                detections.append(_tag(result.detections, **tags))
                parts["top3"].append(_tag(result.rankings.loc[result.rankings["rank"].le(3)], **tags))
                coverage_rows.append({**tags, **result.coverage})
            details = pd.concat(details, ignore_index=True)
            detections = pd.concat(detections, ignore_index=True)
            coverage = pd.DataFrame(coverage_rows)
            totals = {key: int(coverage[key].sum()) for key in COVERAGE_KEYS}
            summary = summarize_evaluation(
                details, detections, totals, methods, complete_truth=False
            ).assign(split=split, detector=detector,
                     n_cases_original_incomplete_horizon=int((~coverage.original_full_eval_horizon_observed).sum()))
            parts["summary"].append(summary)
            parts["details"].append(details)
            parts["detections"].append(detections)
            parts["coverage"].append(coverage)
    metadata = {
        "mode": "rcaeval_post_calibration_fault_only_replay",
        "inputs": inputs, "include_v2": include_v2 or include_multihop, "include_multihop": include_multihop,
        "ranking_time": "first_alert_window_close",
        "episode_matching": "one_to_one_first_alert_time",
        "complete_truth": False,
        "precision_available": False,
        "test_already_observed": True,
        "caveats": [
            "The archive uses known injection labels to define training/calibration/fault phases "
            "and removes crossing-injection spans/windows before scoring.",
            "No independent labeled normal monitoring period is available; calibration rows are excluded.",
            "Alert availability is approximated by window close; actual trace completion, telemetry "
            "ingestion, and processing delays are not measured by the archive.",
            "Replay uses all available fault-phase rows. The truth label covers only the first 180 s. "
            "Unmatched episodes include episodes outside that labeled interval and duplicate alerts; "
            "they are not interpreted as false positives.",
            "The first-alert rank uses one closed window, not the original 180 s known-interval ranking. "
            "Consequently temporal persistence has very limited information in this protocol.",
            "Incomplete observation cases are kept. A first-alert ranking can succeed if a sufficient "
            "window exists even when the full original 180 s horizon was not observed.",
            "Previously viewed test cases are descriptive; not a new independent final benchmark.",
        ],
    }
    return {name: pd.concat(items, ignore_index=True) for name, items in parts.items()}, metadata


def evaluate_stream(args):
    scores, truth, graph = map(read_table, (args.scores, args.truth, args.graph))
    require_columns(graph, ["caller", "callee"])
    graph = clean_nodes(graph)
    if graph.duplicated(["caller", "callee"]).any():
        raise ValueError("Train-only graph contains duplicate edges")
    # Avoid accidentally evaluating labeled calibration/training rows as held-out monitoring.
    if "phase" in scores and scores.phase.isin(["train", "calibration"]).any():
        raise ValueError("Supply only independent monitoring scores; exclude train and calibration")
    for column in ("service", "split", "detector"):
        metadata = [_scope_value(table, column) for table in (scores, truth, graph)]
        if len({value for value in metadata if value is not None}) > 1:
            raise ValueError(f"Input tables disagree on {column}")
    topology = set(graph[["caller", "callee"]].itertuples(index=False, name=None))
    alpha = 0.6 if args.alpha is None else args.alpha
    ranker, methods = create_ranker(args.window_ms, args.include_v2, args.include_multihop)
    result = evaluate_end_to_end(
        scores, truth, topology,
        window_ms=args.window_ms, alpha=alpha, ranker=ranker, methods=methods,
        complete_truth=args.label_coverage == "complete",
    )
    metadata = {
        "mode": "supplied_monitoring_stream",
        "complete_truth": args.label_coverage == "complete",
        "ranking_time": "first_alert_window_close",
        "episode_matching": "one_to_one_first_alert_time",
        "window_ms": args.window_ms, "alpha": alpha, "include_v2": args.include_v2 or args.include_multihop, "include_multihop": args.include_multihop,
        "input_sha256": {name: _file_hash(path) for name, path in [
            ("scores", args.scores), ("truth", args.truth), ("graph", args.graph)]},
        "assumptions": [
            "Supplied scores must include all monitoring windows and be produced without access to "
            "evaluation truth or future windows; detector calibration and topology precede monitoring.",
            "Full truth coverage is declared by the caller, not inferred from score data.",
            "Score availability is approximated by window close; ingestion and compute delay are not measured.",
        ],
    }
    tables = {
        "summary": result.summary,
        "details": result.incident_details,
        "detections": result.detections,
        "top3": result.rankings.loc[result.rankings["rank"].le(3)],
        "coverage": pd.DataFrame([result.coverage]),
    }
    return tables, metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scores", type=Path, help="Continuous .csv or .parquet monitoring scores")
    mode.add_argument("--rcaeval-root", type=Path, help="Root of shipped RCAEval archive split directories")
    parser.add_argument("--truth", type=Path)
    parser.add_argument("--graph", type=Path)
    parser.add_argument("--label-coverage", choices=["complete", "incomplete"],
                        help="Required with --scores. Complete means all faults in the monitoring stream are labeled.")
    parser.add_argument("--window-ms", type=int, default=60_000)
    parser.add_argument("--alpha", type=float, help="Frozen graph weight; default 0.6 or archive configuration")
    parser.add_argument("--splits", nargs="+", choices=["validation", "test"], default=["validation", "test"])
    parser.add_argument("--include-v2", action="store_true", help="Also run V2 variants on the same first alert window")
    parser.add_argument("--include-multihop", action="store_true", help="Compare V1, V2 and fixed Multi-hop on the first alert")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    output_names = {
        "summary": "summary.csv",
        "details": "incident_details.csv",
        "detections": "detected_episodes.csv",
        "top3": "first_alert_top3.csv",
        "coverage": "score_coverage.csv",
    }
    outputs = [args.output_dir / name for name in [*output_names.values(), "run_metadata.json"]]
    try:
        if args.alpha is not None and (not np.isfinite(args.alpha) or not 0 <= args.alpha <= 1):
            raise ValueError("alpha must be finite and between 0 and 1")
        if not args.overwrite and any(path.exists() for path in outputs):
            raise ValueError("Output files already exist; use a fresh directory or --overwrite")
        inputs = {path.resolve() for path in (args.scores, args.truth, args.graph) if path is not None}
        if any(path.resolve() in inputs for path in outputs):
            raise ValueError("Output paths cannot overwrite input tables")
        if args.rcaeval_root:
            if args.truth or args.graph or args.label_coverage:
                raise ValueError("With --rcaeval-root, the archive supplies labels/graph; truth coverage is incomplete")
            if len(set(args.splits)) != len(args.splits):
                raise ValueError("Select each split only once")
            archive_inputs = [
                (args.rcaeval_root / split / filename).resolve()
                for split in args.splits
                for filename in ("case_manifest.csv", "case_status.csv", "experiment_config.json")
            ]
            if any(path.resolve() in archive_inputs for path in outputs):
                raise ValueError("Output paths cannot overwrite archive inputs")
            tables, metadata = replay_rcaeval(args.rcaeval_root, args.splits, args.include_v2, args.alpha, args.include_multihop)
        else:
            if args.truth is None or args.graph is None or args.label_coverage is None:
                raise ValueError("--scores requires --truth, --graph and --label-coverage")
            tables, metadata = evaluate_stream(args)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for key, filename in output_names.items():
            tables[key].to_csv(args.output_dir / filename, index=False)
        (args.output_dir / "run_metadata.json").write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
        )
    except (FileNotFoundError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print("Saved evaluation:", args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
