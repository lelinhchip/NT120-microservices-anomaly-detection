"""Command-line entry point for already scored TV3 edge/window data."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .ranking import detected_episodes, rank_incidents


def read_table(path):
    path = Path(path)
    if path.suffix.lower() == ".parquet":
        return pd.read_parquet(path)
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    raise ValueError("Expected a .csv or .parquet table: " + str(path))


def select_scope(frame, column, value=None):
    if column not in frame:
        if value is not None:
            raise ValueError("Cannot verify selection; missing column: " + column)
        return frame.copy(), None
    if frame[column].isna().any():
        raise ValueError("Missing metadata: " + column)
    values = frame[column].astype(str)
    if value is None:
        unique = values.unique()
        if len(unique) != 1:
            raise ValueError("Select exactly one " + column + " using the CLI option")
        value = str(unique[0])
    result = frame.loc[values.eq(str(value))].copy()
    if result.empty:
        raise ValueError("No rows match " + column + "=" + str(value))
    return result, str(value)


def timestamp_ms(values, name):
    # Same conversion as notebook 03; integer values already represent ms.
    numeric = pd.to_numeric(values, errors="coerce")
    if numeric.notna().all():
        if not np.isfinite(numeric).all() or (numeric % 1 != 0).any() or (numeric < 0).any():
            raise ValueError(name + " must contain nonnegative integer milliseconds")
        return numeric.astype("int64")
    if numeric.notna().any() or values.isna().any():
        raise ValueError(name + " has missing or mixed timestamp formats")
    dates = pd.to_datetime(values, utc=True, errors="raise")
    return ((dates - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(milliseconds=1)).astype("int64")


def require_columns(frame, names):
    missing = set(names) - set(frame.columns)
    if missing:
        raise ValueError("Missing columns: " + ", ".join(sorted(missing)))


def clean_nodes(frame):
    frame = frame.copy()
    require_columns(frame, ["caller", "callee"])
    for name in ["caller", "callee"]:
        if frame[name].isna().any():
            raise ValueError("Missing node ID: " + name)
        frame[name] = frame[name].astype(str).str.strip()
        if frame[name].str.upper().isin(["", "UNKNOWN", "NAN", "NONE"]).any():
            raise ValueError("Invalid node ID: " + name)
    return frame


def flags(values, name):
    result = values.astype(str).str.lower().str.strip().map(
        {"0": 0, "1": 1, "0.0": 0, "1.0": 1, "false": 0, "true": 1}
    )
    if result.isna().any():
        raise ValueError(name + " must contain 0/1 or Boolean values; missing is not normal")
    return result.astype(int)


def prepare_scores(frame, window_ms):
    frame = frame.copy()
    if "window_start_ms" in frame:
        frame = frame.drop(columns=["window_start"], errors="ignore").rename(
            columns={"window_start_ms": "window_start"}
        )
    columns = ["window_start", "caller", "callee", "anomaly_score", "is_anomaly"]
    require_columns(frame, columns)
    if frame.empty:
        raise ValueError("Empty score table")
    if "is_scored" in frame and not flags(frame.is_scored, "is_scored").eq(1).all():
        raise ValueError("Use only scored rows; prepare the input before ranking")
    result = clean_nodes(frame[columns])
    result.window_start = timestamp_ms(result.window_start, "window_start")
    if (result.window_start % window_ms != 0).any():
        raise ValueError("Timestamps do not align with --window-ms")
    result.anomaly_score = pd.to_numeric(result.anomaly_score, errors="raise")
    if not np.isfinite(result.anomaly_score).all():
        raise ValueError("Scores must be finite; missing values are not normal")
    result.is_anomaly = flags(result.is_anomaly, "is_anomaly")
    if result.duplicated(["window_start", "caller", "callee"]).any():
        raise ValueError("Duplicate edge/window keys")
    return result.sort_values(["window_start", "caller", "callee"]).reset_index(drop=True)


def prepare_episodes(frame):
    columns = ["incident_id", "start_time", "end_time"]
    require_columns(frame, columns)
    result = frame[columns].copy()
    if result.isna().any().any():
        raise ValueError("Missing interval values")
    result.incident_id = result.incident_id.astype(str).str.strip()
    if result.incident_id.eq("").any() or result.incident_id.duplicated().any():
        raise ValueError("Incident IDs must be nonempty and unique")
    for name in ["start_time", "end_time"]:
        result[name] = timestamp_ms(result[name], name)
    result = result.sort_values("start_time").reset_index(drop=True)
    if (result.end_time <= result.start_time).any():
        raise ValueError("Intervals must have end_time > start_time")
    if (result.start_time.iloc[1:].to_numpy() < result.end_time.iloc[:-1].to_numpy()).any():
        raise ValueError("Intervals must not overlap")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Rank NT120 root cause candidates from scored edge/window data")
    parser.add_argument("--scores", required=True, type=Path)
    parser.add_argument("--graph", required=True, type=Path, help="Train-only reference call graph")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--app-scope", help="Application ID in the service column")
    parser.add_argument("--detector")
    parser.add_argument("--split", choices=["validation", "test"])
    parser.add_argument("--episodes", type=Path, help="Optional incident_id/start_time/end_time table in ms")
    parser.add_argument("--window-ms", type=int, default=60_000)
    parser.add_argument("--alpha", type=float, default=0.6)
    parser.add_argument("--include-v2", action="store_true", help="Add temporal, coverage and combined RCA variants; preserve V1 baseline/graph")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.window_ms <= 0 or not np.isfinite(args.alpha) or not 0 <= args.alpha <= 1:
            raise ValueError("Use a positive window duration and finite alpha in [0,1]")
        raw, app = select_scope(read_table(args.scores), "service", args.app_scope)
        raw, detector = select_scope(raw, "detector", args.detector)
        raw, split = select_scope(raw, "split", args.split)
        scores = prepare_scores(raw, args.window_ms)
        reference = read_table(args.graph)
        if "service" in reference or app is not None:
            reference, _ = select_scope(reference, "service", app)
        reference = clean_nodes(reference)
        if reference.empty or reference.duplicated(["caller", "callee"]).any():
            raise ValueError("Reference graph must be nonempty with unique directed edges")
        topology = set(reference[["caller", "callee"]].itertuples(index=False, name=None))
        episodes = (prepare_episodes(read_table(args.episodes)) if args.episodes
                    else detected_episodes(scores, window_ms=args.window_ms))
        ranks = rank_incidents(scores, episodes, topology, alpha=args.alpha)
        if args.include_v2:
            from .ranking_v2 import rank_incidents_v2
            # Comparison must see exactly the same scored windows. V2 includes
            # only fully contained windows; V1 historically checks just starts.
            if not episodes[["start_time", "end_time"]].mod(args.window_ms).eq(0).all().all():
                raise ValueError("With --include-v2, episode bounds must align with --window-ms for a fair V1/V2 comparison")
            extra = rank_incidents_v2(scores, episodes, topology, alpha=args.alpha, window_ms=args.window_ms)
            ranks = pd.concat([ranks, extra], ignore_index=True)

        outputs = [args.output_dir / name for name in [
            "root_cause_ranking.csv", "root_cause_top3.csv", "ranking_intervals.csv", "run_metadata.json"
        ]]
        inputs = {path.resolve() for path in [args.scores, args.graph, args.episodes] if path}
        if any(path.resolve() in inputs for path in outputs):
            raise ValueError("Output paths must not overwrite input files")
        if not args.overwrite and any(path.exists() for path in outputs):
            raise ValueError("Output files already exist; choose a fresh directory or --overwrite")
        args.output_dir.mkdir(parents=True, exist_ok=True)
        ranks.to_csv(outputs[0], index=False)
        ranks.loc[ranks["rank"].le(3)].to_csv(outputs[1], index=False)
        episodes.to_csv(outputs[2], index=False)
        metadata = {
            "ranking_source_commit": "5849a7adeae3c5993f70d12e88fe6678338ac3fc",
            "app_scope": app, "detector": detector, "split": split,
            "alpha": args.alpha, "window_ms": args.window_ms,
            "include_v2": args.include_v2,
            "v2_temporal_weights": [0.5, 0.25, 0.25] if args.include_v2 else None,
            "score_rows": len(scores), "intervals": len(episodes),
            "ranked_intervals": int(ranks.incident_id.nunique()),
            "interval_source": "provided" if args.episodes else "detected",
            "scores_path": str(args.scores), "graph_path": str(args.graph),
            "graph_provenance": "train-only reference required; supplied by caller",
        }
        outputs[3].write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))
    print("Ranked", len(episodes), "intervals; output:", args.output_dir)
    return 0
