"""Reproduce existing V1 RCAEval rankings and analyze failure stages."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from src.localization.diagnostics import analyze_cases
from src.localization.rcaeval_artifacts import load_cases

ROOT = Path(__file__).resolve().parents[1]


def rank_change_chart(comparison, output):
    categories = ["improved", "unchanged", "worsened", "unranked"]
    counts = comparison.groupby(["split", "detector", "rank_change"]).size().unstack(fill_value=0)
    counts = counts.reindex(columns=categories, fill_value=0)
    counts.index = [f"{split} | {detector}" for split, detector in counts.index]
    ax = counts.plot.barh(stacked=True, figsize=(10, 4.8),
                          color=["#217a61", "#a8b1bc", "#ba4242", "#59575d"])
    for container in ax.containers:
        ax.bar_label(container, labels=[str(int(v)) if v else "" for v in container.datavalues], label_type="center", color="white")
    ax.set_xlabel("Cases (all planned cases retained)")
    ax.set_ylabel("")
    ax.set_title("V1: graph rank change compared with local-only baseline")
    ax.legend(title="", loc="lower center", bbox_to_anchor=(0.5, -0.34), ncol=4)
    ax.figure.tight_layout()
    ax.figure.savefig(output, dpi=150, bbox_inches="tight")
    plt.close(ax.figure)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "results" / "rcaeval")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results" / "failure_analysis")
    args = parser.parse_args(argv)
    validation = list(load_cases(args.input_dir / "validation"))
    test = list(load_cases(args.input_dir / "test"))
    if {c.incident_id for c in validation} & {c.incident_id for c in test}:
        raise ValueError("Validation/test case overlap")
    if validation[0].config != test[0].config:
        raise ValueError("Different validation/test source configuration")
    tables = analyze_cases(validation + test)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(args.output_dir / f"{name}.csv", index=False)
    rank_change_chart(tables["case_rank_comparison"], args.output_dir / "rank_change.png")
    meta = {
        "protocol": "v1-known-interval-posthoc-diagnostics",
        "scope": "RCAEval RE2-OB subset; existing observed test, not an end-to-end detector evaluation",
        "v1_reproduction": "Every saved service rank and score checked against replay",
        "window_ms": validation[0].config["window_ms"], "alpha": validation[0].config["alpha"],
        "source_archives_sha256": {"validation": validation[0].archive_sha256, "test": test[0].archive_sha256},
        "planned_cases": {"validation": len(validation), "test": len(test)},
        "failure_stage_precedence": ["insufficient_observation", "no_scored_rows", "no_alert", "no_candidates", "root_absent", "top1_hit", "top3_only", "outside_top3"],
    }
    (args.output_dir / "run_metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(tables["candidate_coverage"].to_string(index=False))
    print(f"Saved diagnostics to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
