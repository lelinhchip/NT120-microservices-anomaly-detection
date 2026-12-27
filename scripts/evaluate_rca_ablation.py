"""Run controlled V1 alpha and graph-component ablation on RCAEval artifacts."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from src.localization.ablation import (
    DEFAULT_ALPHAS, evaluate_selected_alpha, run_alpha_ablation,
    run_component_ablation, select_validation_alpha,
)
from src.localization.rcaeval_artifacts import load_cases

ROOT = Path(__file__).resolve().parents[1]


def alpha_chart(summary, selected, path):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    for ax, (detector, rows) in zip(axes, summary.groupby("detector", sort=True)):
        for metric in ("Top1", "Top3", "MRR"):
            ax.plot(rows.alpha, rows[metric], marker="o", label=metric)
        ax.axvline(selected[detector], color="#555", linestyle=":", label="Validation-selected")
        ax.set_title(detector)
        ax.set_xlabel("Alpha (local score weight)")
        ax.set_xticks(sorted(rows.alpha.unique()))
        ax.set_ylim(0, 1)
        ax.grid(alpha=.2)
    axes[0].set_ylabel("Metric")
    axes[-1].legend(loc="upper right", fontsize=8)
    fig.suptitle("Alpha sensitivity on validation only")
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def component_chart(summary, path):
    data = summary.loc[summary.split.eq("validation")].pivot(
        index="variant", columns="detector", values="MRR"
    ).reindex(["A_only", "D_only", "U_only", "A_plus_D", "A_plus_U", "full"])
    ax = data.plot.bar(figsize=(9, 4.6), rot=0, color=["#38648c", "#d98738"])
    ax.set_ylim(0, 1)
    ax.set_ylabel("MRR (validation)")
    ax.set_xlabel("")
    ax.set_title("Controlled graph component ablation (fixed V1 alpha=0.6 for combined methods)")
    ax.legend(title="")
    ax.figure.tight_layout()
    ax.figure.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(ax.figure)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "results" / "rcaeval")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results" / "ablation")
    parser.add_argument("--alphas", nargs="+", type=float, default=DEFAULT_ALPHAS,
                        help="Validation alpha grid; include 0 and 1")
    args = parser.parse_args(argv)
    # Freeze selected weights without consulting test results.
    validation = list(load_cases(args.input_dir / "validation"))
    alpha_rows, alpha_summary = run_alpha_ablation(validation, args.alphas)
    selected = select_validation_alpha(alpha_summary, validation[0].config["alpha"])
    args.output_dir.mkdir(parents=True, exist_ok=True)
    selected_config = {
        "protocol": "v1-known-interval-ablation", "selection_split": "validation",
        "alpha_grid": list(args.alphas), "selected_alpha_by_detector": selected,
        "selection_rule": ["maximize MRR", "maximize Top3", "maximize Top1",
                           "minimize absolute difference to V1 alpha", "prefer larger alpha"],
        "frozen_v1_alpha": validation[0].config["alpha"],
        "validation_archive_sha256": validation[0].archive_sha256,
        "test_is_previously_observed": True,
        "note": "Config selected exclusively on validation. Archived test results are descriptive and not independent confirmation.",
    }
    (args.output_dir / "selected_config.json").write_text(
        json.dumps(selected_config, indent=2) + "\n", encoding="utf-8")
    test = list(load_cases(args.input_dir / "test"))
    if {c.incident_id for c in validation} & {c.incident_id for c in test}:
        raise ValueError("Validation/test case overlap")
    if validation[0].config != test[0].config:
        raise ValueError("Different validation/test source configuration")
    component_rows, component_summary = run_component_ablation(validation + test)
    test_rows, test_summary = evaluate_selected_alpha(test, selected)
    for name, table in {
        "alpha_case_details": alpha_rows, "alpha_comparison": alpha_summary,
        "component_case_details": component_rows, "component_comparison": component_summary,
        "selected_test_case_details": test_rows, "selected_test_comparison": test_summary,
    }.items():
        table.to_csv(args.output_dir / f"{name}.csv", index=False)
    alpha_chart(alpha_summary, selected, args.output_dir / "alpha_comparison.png")
    component_chart(component_summary, args.output_dir / "component_comparison.png")
    meta = {
        "protocol": "v1-known-interval-ablation",
        "source_archives_sha256": {"validation": validation[0].archive_sha256, "test": test[0].archive_sha256},
        "planned_cases": {"validation": len(validation), "test": len(test)},
        "test_is_previously_observed": True,
        "component_ablation_test": "Descriptive only; no component selected using these outcomes",
        "prediction_inputs": "Same observed scored edges, train-only topology and horizon as V1; ground truth used only for grading after ranking",
    }
    (args.output_dir / "run_metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(selected_config, indent=2))
    print(test_summary.to_string(index=False))
    print(f"Saved ablation results to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
