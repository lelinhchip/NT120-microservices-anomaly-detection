"""Behavioral and saved-output regression checks for the extracted TV3 ranking."""

import ast
import contextlib
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import networkx as nx
import numpy as np
import pandas as pd

from src.localization import ranking
from src.localization.cli import main, prepare_scores, prepare_episodes, select_scope

ROOT = Path(__file__).resolve().parents[1]


def notebook_functions():
    notebook = json.loads((ROOT / "notebooks/03_root_cause_localization.ipynb").read_text(encoding="utf-8"))
    functions = {}
    for cell in notebook["cells"]:
        if cell["cell_type"] != "code":
            continue
        source = cell["source"]
        source = "".join(source) if isinstance(source, list) else source
        functions.update({node.name: node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)})
    names = ["incident_frame", "edge_evidence", "local_evidence", "graph_components",
             "rank_candidates", "all_rankings", "evaluation", "detected_episodes"]
    namespace = {"np": np, "pd": pd, "nx": nx, "WINDOW_MS": 60_000}
    tree = ast.Module(body=[functions[name] for name in names], type_ignores=[])
    exec(compile(ast.fix_missing_locations(tree), "notebook03-functions", "exec"), namespace)
    return functions, namespace


def simple_scores():
    return pd.DataFrame({
        "window_start": [0, 0, 0, 60_000, 60_000, 60_000],
        "caller": ["A", "B", "A"] * 2,
        "callee": ["B", "C", "D"] * 2,
        "anomaly_score": [0.9, 0.8, 0.1, 0.95, 0.85, 0.15],
        "is_anomaly": [1, 1, 0, 1, 1, 0],
    })


class TestRanking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen_ast, cls.frozen = notebook_functions()

    def test_core_calculation_ast_matches_executed_notebook(self):
        source = ast.parse((ROOT / "src/localization/ranking.py").read_text(encoding="utf-8"))
        extracted = {n.name: n for n in source.body if isinstance(n, ast.FunctionDef)}
        for name in ["incident_frame", "edge_evidence", "local_evidence", "rank_candidates", "all_rankings", "evaluation"]:
            self.assertEqual(ast.dump(self.frozen_ast[name]), ast.dump(extracted[name]), name)
        # Only the implicit notebook-global topology lookup becomes an explicit requirement.
        old_graph, new_graph = copy.deepcopy(self.frozen_ast["graph_components"]), copy.deepcopy(extracted["graph_components"])
        old_graph.body = old_graph.body[1:]
        new_graph.body = new_graph.body[1:]
        self.assertEqual(ast.dump(old_graph), ast.dump(new_graph))

    def test_hand_calculated_formula_direction_and_alpha_one(self):
        edges = pd.DataFrame([("A", "B", 0.9), ("B", "C", 0.8), ("A", "D", 0.1)], columns=["caller", "callee", "s"])
        topology = set(edges[["caller", "callee"]].itertuples(index=False, name=None))
        components, graph = ranking.graph_components(edges, topology)
        self.assertTrue(graph.has_edge("A", "B"))
        self.assertFalse(graph.has_edge("B", "A"))
        values = components.set_index("service_id")
        np.testing.assert_allclose(values.loc[["A", "B", "C", "D"], "P"], [0, 0.5, 0.8, 0.1])
        graph_rank = ranking.rank_candidates(components, "incident", "graph", 0.6)
        self.assertEqual(graph_rank.service_id.tolist(), ["C", "B", "A", "D"])
        np.testing.assert_allclose(graph_rank.score, [0.8, 0.74, 0.54, 0.1])
        baseline = ranking.rank_candidates(components, "incident", "baseline")
        alpha_one = ranking.rank_candidates(components, "incident", "graph", 1.0)
        self.assertEqual(baseline.service_id.tolist(), alpha_one.service_id.tolist())
        np.testing.assert_allclose(baseline.score, alpha_one.score)

    def test_outside_reference_candidates_are_retained(self):
        edges = pd.DataFrame([("A", "B", 1.0), ("B", "C", 0.5)], columns=["caller", "callee", "s"])
        components, graph = ranking.graph_components(edges, {("A", "B")})
        self.assertEqual(set(components.service_id), {"A", "B", "C"})
        self.assertFalse(graph.has_edge("B", "C"))
        self.assertEqual(float(components.set_index("service_id").loc["C", "A"]), 0.5)

    def test_ties_and_no_alerts(self):
        scores = simple_scores()
        scores["anomaly_score"] = 5.0
        edges = ranking.edge_evidence(scores)
        self.assertTrue(edges.s.eq(0).all())
        components, _ = ranking.graph_components(edges, set())
        result = ranking.rank_candidates(components, "I", "graph", 0.6)
        self.assertEqual(result.service_id.tolist(), ["A", "B", "C", "D"])
        self.assertTrue(result.score.eq(0).all())
        scores["is_anomaly"] = 0
        self.assertTrue(ranking.edge_evidence(scores).empty)
        self.assertTrue(ranking.detected_episodes(scores).empty)
        self.assertTrue(ranking.rank_incidents(scores, pd.DataFrame([("I", 0, 120000)], columns=["incident_id", "start_time", "end_time"]), set()).empty)

    def test_episode_grouping_and_half_open_intervals(self):
        for duration in [5_000, 60_000]:
            scores = pd.DataFrame({"window_start": [0, duration, 3 * duration], "is_anomaly": [1, 1, 1]})
            self.frozen["WINDOW_MS"] = duration
            pd.testing.assert_frame_equal(ranking.detected_episodes(scores, duration), self.frozen["detected_episodes"](scores))
            episode = pd.Series({"start_time": 0, "end_time": duration})
            self.assertEqual(ranking.incident_frame(scores, episode).window_start.tolist(), [0])

    def test_randomized_notebook_parity_and_input_order(self):
        rng = np.random.default_rng(42)
        for trial in range(30):
            frame = pd.DataFrame({
                "caller": rng.choice(list("ABCDE"), 24),
                "callee": rng.choice(list("ABCDE"), 24),
                "anomaly_score": rng.normal(size=24),
                "is_anomaly": rng.integers(0, 2, 24),
            })
            topology = {("A", "B"), ("B", "C"), ("C", "A"), ("D", "D")}
            expected_edges = self.frozen["edge_evidence"](frame)
            edges = ranking.edge_evidence(frame)
            pd.testing.assert_frame_equal(edges, expected_edges)
            actual, _ = ranking.graph_components(edges, topology)
            expected, _ = self.frozen["graph_components"](expected_edges, topology)
            pd.testing.assert_frame_equal(actual, expected)
            for method in ["baseline", "graph"]:
                result = ranking.rank_candidates(actual, str(trial), method, 0.6)
                frozen = self.frozen["rank_candidates"](expected, str(trial), method, 0.6)
                pd.testing.assert_frame_equal(result, frozen)
                shuffled = ranking.edge_evidence(frame.sample(frac=1, random_state=trial))
                shuffled_components, _ = ranking.graph_components(shuffled, topology)
                pd.testing.assert_frame_equal(result, ranking.rank_candidates(shuffled_components, str(trial), method, 0.6))

    def test_truth_is_not_used_for_predictions(self):
        scores = simple_scores()
        episodes = pd.DataFrame([("I", 0, 120000, "B")], columns=["incident_id", "start_time", "end_time", "root_cause_service"])
        first = ranking.rank_incidents(scores, episodes, {("A", "B"), ("B", "C")})
        episodes.root_cause_service = "unrelated"
        pd.testing.assert_frame_equal(first, ranking.rank_incidents(scores, episodes, {("A", "B"), ("B", "C")}))

    def test_explicit_topology_and_valid_alpha_required(self):
        with self.assertRaises(ValueError):
            ranking.graph_components(pd.DataFrame())
        for alpha in [-1, 1.1, np.nan]:
            with self.assertRaises(ValueError):
                ranking.rank_incidents(pd.DataFrame(), pd.DataFrame(), set(), alpha)

    def test_missing_root_and_unranked_cases_remain_in_metrics(self):
        ranks = pd.DataFrame([("I1", "A", 1)], columns=["incident_id", "service_id", "rank"])
        truth = pd.DataFrame([("I1", "A"), ("I2", "B")], columns=["incident_id", "root_cause_service"])
        metrics, details = ranking.evaluation(ranks, truth)
        self.assertEqual(metrics["n_incidents"], 2)
        self.assertEqual(metrics["top1"], 0.5)
        self.assertEqual(metrics["mrr"], 0.5)
        self.assertEqual(int(details.loc[details.incident_id.eq("I2"), "candidate_count"].iloc[0]), 0)


class TestCli(unittest.TestCase):
    def test_validation_rejects_missing_and_duplicate_scores(self):
        frame = simple_scores()
        frame.loc[0, "anomaly_score"] = np.nan
        with self.assertRaises(ValueError):
            prepare_scores(frame, 60_000)
        with self.assertRaises(ValueError):
            prepare_scores(pd.concat([simple_scores(), simple_scores().iloc[:1]]), 60_000)
        with self.assertRaises(ValueError):
            prepare_scores(simple_scores().assign(is_anomaly=None), 60_000)

    def test_ambiguous_application_or_detector_rejected(self):
        for column in ["service", "detector", "split"]:
            with self.assertRaises(ValueError):
                select_scope(pd.DataFrame({column: ["a", "b"]}), column)

    def test_canonical_ms_precedence_and_boolean_strings(self):
        frame = simple_scores().assign(window_start_ms=simple_scores().window_start, window_start="ignore_me")
        frame.is_anomaly = frame.is_anomaly.map({0: "False", 1: "True"})
        pd.testing.assert_frame_equal(prepare_scores(frame, 60_000), prepare_scores(simple_scores(), 60_000))

    def test_overlapping_intervals_rejected(self):
        episodes = pd.DataFrame([("I1", 0, 120000), ("I2", 60000, 180000)], columns=["incident_id", "start_time", "end_time"])
        with self.assertRaises(ValueError):
            prepare_episodes(episodes)

    def test_standalone_script_reads_parquet_from_another_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            simple_scores().to_parquet(base / "scores.parquet", index=False)
            pd.DataFrame([("A", "B"), ("B", "C")], columns=["caller", "callee"]).to_parquet(base / "graph.parquet", index=False)
            completed = subprocess.run([
                sys.executable, str(ROOT / "scripts/rank_root_causes.py"),
                "--scores", str(base / "scores.parquet"),
                "--graph", str(base / "graph.parquet"),
                "--output-dir", str(base / "out"),
            ], cwd=base, capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = pd.read_csv(base / "out/root_cause_ranking.csv")
            expected = ranking.rank_incidents(simple_scores(), ranking.detected_episodes(simple_scores()), {("A", "B"), ("B", "C")})
            pd.testing.assert_frame_equal(result, expected, check_dtype=False)

    def test_cli_outputs_match_api_and_refuse_accidental_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            scores = simple_scores().assign(service="app", detector="median_mad", split="test")
            scores.to_csv(base / "scores.csv", index=False)
            pd.DataFrame([("A", "B"), ("B", "C")], columns=["caller", "callee"]).assign(service="app").to_csv(base / "graph.csv", index=False)
            args = ["--scores", str(base / "scores.csv"), "--graph", str(base / "graph.csv"),
                    "--output-dir", str(base / "out"), "--app-scope", "app", "--detector", "median_mad", "--split", "test"]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(args), 0)
            actual = pd.read_csv(base / "out/root_cause_ranking.csv")
            expected = ranking.rank_incidents(simple_scores(), ranking.detected_episodes(simple_scores()), {("A", "B"), ("B", "C")})
            pd.testing.assert_frame_equal(actual, expected, check_dtype=False)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                main(args)
            self.assertEqual(raised.exception.code, 2)
            # Explicit intervals use the same half-open interval rule.
            pd.DataFrame([("EXPLICIT", 0, 60000)], columns=["incident_id", "start_time", "end_time"]).to_csv(base / "episodes.csv", index=False)
            with contextlib.redirect_stdout(io.StringIO()):
                main(args + ["--episodes", str(base / "episodes.csv"), "--overwrite"])
            self.assertEqual(set(pd.read_csv(base / "out/root_cause_top3.csv").incident_id), {"EXPLICIT"})


class TestSavedRcaevalOutputs(unittest.TestCase):
    def test_all_30_cases_120_rankings_and_metrics_match_saved_outputs(self):
        checked = 0
        combinations = 0
        for split, tag, count in [("validation", "VALIDATION", 10), ("test", "TEST", 20)]:
            path = ROOT / "results/rcaeval" / split / ("RCAEval_TV3_" + tag + "_ba5485c17301.zip")
            self.assertTrue(path.is_file(), "Missing committed regression archive: " + str(path))
            with ZipFile(path) as archive:
                config = json.loads(archive.read("experiment_config.json"))
                status = pd.read_csv(io.BytesIO(archive.read("case_status.csv")))
                self.assertEqual(len(status), count)
                summary = pd.read_csv(io.BytesIO(archive.read("localization_summary.csv")))
                metric_rows = []
                for case in status.incident_id:
                    labels = pd.read_csv(io.BytesIO(archive.read(case + "/labels.csv")))
                    audit = json.loads(archive.read(case + "/preparation_audit.json"))
                    reference = pd.read_parquet(io.BytesIO(archive.read(case + "/call_graph_train.parquet")))
                    topology = set(reference[["caller", "callee"]].itertuples(index=False, name=None))
                    saved = pd.read_csv(io.BytesIO(archive.read(case + "/root_cause_ranking.csv")))
                    for detector in ["median_mad", "isolation_forest"]:
                        scored = pd.read_parquet(io.BytesIO(archive.read(case + "/" + detector + "_scores.parquet")))
                        frame = scored.loc[
                            scored.phase.eq("fault") & scored.is_scored
                            & scored.window_start_ms.ge(audit["eval_start_ms"])
                            & (scored.window_start_ms + config["window_ms"]).le(audit["eval_end_ms"])
                        ].copy()
                        if not audit["full_eval_horizon_observed"]:
                            frame = frame.iloc[:0]
                        components, _ = ranking.graph_components(ranking.edge_evidence(frame), topology)
                        for method in ["baseline", "graph"]:
                            actual = ranking.rank_candidates(components, case, method, config["alpha"])
                            expected = saved.loc[saved.detector.eq(detector) & saved.method.eq(method), actual.columns].reset_index(drop=True)
                            pd.testing.assert_frame_equal(actual.reset_index(drop=True), expected, check_dtype=False, check_exact=False, rtol=1e-12, atol=1e-12)
                            metrics, _ = ranking.evaluation(actual, labels)
                            metric_rows.append({"detector": detector, "method": method, **metrics})
                            combinations += 1
                    checked += 1
                recomputed = pd.DataFrame(metric_rows).groupby(["detector", "method"])[["top1", "top3", "mrr"]].mean()
                for row in summary.itertuples(index=False):
                    actual = recomputed.loc[(row.detector, row.method)]
                    np.testing.assert_allclose(actual, [row.Top1, row.Top3, row.MRR], rtol=1e-12, atol=1e-12)
        self.assertEqual(checked, 30)
        self.assertEqual(combinations, 120)


if __name__ == "__main__":
    unittest.main()
