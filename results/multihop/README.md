# Multi-hop comparison and graph example

- `rcaeval/known_summary.csv`: all methods on known fault intervals, 10 validation and 20 test cases per detector.
- `rcaeval/known_case_details.csv`, `known_rankings.csv`, `known_top3.csv`: per-case ranks and score/evidence columns, including path.
- `rcaeval/first_alert_summary.csv`, `first_alert_details.csv`, `first_alert_detections.csv`, `first_alert_top3.csv`, `first_alert_coverage.csv`: fault-only, detector-episode first-alert replay. No independent normal stream, no false-positive precision estimate.
- `rcaeval/v1_regression.csv`, `run_metadata.json`: checks and hashes.
- `demo/RCA_0006_graph.dot`, `RCA_0006_graph.png`: Multi-hop graph from first IF episode of archived RCA_0006 fault-phase scores, not a screenshot of the deployed app.
- `alibaba_test/`: optional full test ranking stability on TV2 scored inputs. Alibaba has no ground truth: changes in ranking do not measure accuracy.

Reproduce with `scripts/evaluate_rca_multihop.py`; see notebook 09 and docs/TV3_DASHBOARD_MULTIHOP.md. Results from the previously seen RCAEval test are descriptive. Multi-hop fixed defaults did not improve the reported RCAEval metrics; graph V1 remains the default.
