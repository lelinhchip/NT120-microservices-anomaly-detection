"""Read the existing notebook-04 RCAEval artifacts without refitting detectors.

Archives are read directly (not extracted). evaluation_frame follows the
frozen known-interval protocol: only scored fault windows entirely contained
in the declared interval and no prediction for an incomplete horizon. For a
detector-driven replay, use scores instead, retaining the full time series.
"""

from dataclasses import dataclass
from io import BytesIO
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd


DETECTORS = ("median_mad", "isolation_forest")
KEYS = ["caller", "callee"]


@dataclass
class CaseArtifact:
    incident_id: str
    label: dict
    topology: set
    scores: dict
    latency_windows: pd.DataFrame
    config: dict
    full_eval_horizon_observed: bool
    eligible_edges: int
    original_rankings: pd.DataFrame
    original_results: pd.DataFrame
    archive_sha256: str

    def evaluation_frame(self, detector):
        """Select the notebook-04 scoring interval, without changing scores."""
        result = self.scores[detector]
        frame = result.loc[
            result["phase"].eq("fault")
            & result["is_scored"]
            & result["window_start"].ge(self.label["start_time"])
            & (result["window_start"] + self.config["window_ms"]).le(
                self.label["end_time"]
            )
        ].copy()
        if not self.full_eval_horizon_observed:
            return frame.iloc[0:0].copy()
        return frame


def _window_start(frame):
    """Use integer milliseconds expected by V1; preserve phase, flags, and raw ms column."""
    frame = frame.copy()
    numeric = pd.to_numeric(frame["window_start_ms"], errors="raise")
    if numeric.isna().any() or not np.equal(numeric, np.floor(numeric)).all():
        raise ValueError("Invalid window_start_ms in RCAEval artifact")
    frame["window_start"] = numeric.astype("int64")
    return frame


def _read_score(archive, prefix, detector):
    frame = _window_start(pd.read_parquet(BytesIO(
        archive.read(prefix + detector + "_scores.parquet")
    )))
    required = set(KEYS + ["window_start", "anomaly_score", "is_scored", "is_anomaly", "phase", "detector"])
    if not required.issubset(frame.columns):
        raise ValueError(f"Missing score columns for {prefix}{detector}")
    if frame[KEYS].isna().any().any() or frame.duplicated(KEYS + ["window_start"]).any():
        raise ValueError(f"Missing or duplicate edge/window keys for {prefix}{detector}")
    if not frame["detector"].eq(detector).all() or frame["is_scored"].isna().any():
        raise ValueError(f"Invalid detector or scored flags for {prefix}{detector}")
    scored = frame.loc[frame["is_scored"]]
    if scored["is_anomaly"].isna().any() or not np.isfinite(scored["anomaly_score"]).all():
        raise ValueError(f"Invalid scored rows for {prefix}{detector}")
    return frame


def load_cases(split_dir):
    """Yield complete CaseArtifact objects in manifest order; fail on missing/errored cases.

    split_dir is a directory such as results/rcaeval/validation.
    All cases, including the known inadequate observation horizon, are retained.
    Ground-truth root names are in case.label for grading only.
    """
    split_dir = Path(split_dir)
    paths = sorted(split_dir.glob("*.zip"))
    if len(paths) != 1:
        raise ValueError(f"Expected exactly one RCAEval archive in {split_dir}, found {len(paths)}")
    path = paths[0]
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = pd.read_csv(split_dir / "case_manifest.csv", dtype={"incident_id": str})
    status = pd.read_csv(split_dir / "case_status.csv", dtype={"incident_id": str})
    config = json.loads((split_dir / "experiment_config.json").read_text(encoding="utf-8"))
    if config.get("protocol") != "nt120-rcaeval-casewise-v1":
        raise ValueError("Unsupported RCAEval artifact protocol")
    if not isinstance(config.get("window_ms"), int) or config["window_ms"] <= 0:
        raise ValueError("Invalid window_ms")
    if manifest.empty or manifest["incident_id"].isna().any() or manifest["incident_id"].duplicated().any():
        raise ValueError("Missing, empty or duplicate case manifest")
    if (status["incident_id"].duplicated().any()
            or set(status["incident_id"]) != set(manifest["incident_id"])
            or not status["status"].eq("complete").all()):
        raise ValueError("Technical processing error or incomplete case status; do not aggregate")
    with ZipFile(path) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("Duplicate archive members")
        for row in manifest.to_dict("records"):
            case_id = row["incident_id"]
            if any(s in case_id for s in ("/", "\\", "..")):
                raise ValueError(f"Invalid case id: {case_id}")
            prefix = case_id + "/"
            archive.getinfo(prefix + "_SUCCESS.json")
            labels = pd.read_csv(BytesIO(archive.read(prefix + "labels.csv")))
            if len(labels) != 1:
                raise ValueError(f"Expected one label: {case_id}")
            label = labels.iloc[0].to_dict()
            if pd.isna(label.get("root_cause_service")) or any(
                label.get(key) != row[key] for key in ("incident_id", "split", "root_cause_service")
            ) or label.get("fault_type") != row["fault"]:
                raise ValueError(f"Manifest/label mismatch: {case_id}")
            if label["start_time"] != int(row["inject_time"]) * 1000 or label["end_time"] != label["start_time"] + config["eval_seconds"] * 1000:
                raise ValueError(f"Invalid incident interval: {case_id}")
            audit = json.loads(archive.read(prefix + "preparation_audit.json"))
            if (audit["eval_start_ms"] != label["start_time"]
                    or audit["eval_end_ms"] != label["end_time"]):
                raise ValueError(f"Label/audit interval mismatch: {case_id}")
            latency = _window_start(pd.read_parquet(BytesIO(archive.read(prefix + "latency_windows.parquet"))))
            full_horizon = (not latency.empty
                            and int(latency.window_start.max()) + config["window_ms"] >= label["end_time"])
            if bool(audit["full_eval_horizon_observed"]) != full_horizon:
                raise ValueError(f"Observation horizon mismatch: {case_id}")
            reference = pd.read_parquet(BytesIO(archive.read(prefix + "call_graph_train.parquet")))
            if reference[KEYS].isna().any().any() or reference.duplicated(KEYS).any():
                raise ValueError(f"Invalid train-only topology: {case_id}")
            topology = set(reference[KEYS].itertuples(index=False, name=None))
            scores = {detector: _read_score(archive, prefix, detector) for detector in DETECTORS}
            original_rankings = pd.read_csv(BytesIO(archive.read(prefix + "root_cause_ranking.csv")))
            original_results = pd.read_csv(BytesIO(archive.read(prefix + "localization_case_results.csv")))
            if (len(original_results) != 4 or
                    set(zip(original_results.detector, original_results.method)) !=
                    {(d, m) for d in DETECTORS for m in ("baseline", "graph")} or
                    not original_results.incident_id.eq(case_id).all()):
                raise ValueError(f"Invalid saved V1 results: {case_id}")
            yield CaseArtifact(
                incident_id=case_id, label=label, topology=topology, scores=scores,
                latency_windows=latency, config=config,
                full_eval_horizon_observed=full_horizon,
                eligible_edges=int(audit["eligible_edges"]),
                original_rankings=original_rankings, original_results=original_results,
                archive_sha256=digest,
            )
