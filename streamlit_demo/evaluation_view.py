"""Read-only evaluation dashboard backed by checked-in result tables."""
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from components import number
from rca_compare import MAIN_METHODS, METHOD_LABELS

RESULTS = Path(__file__).resolve().parents[1] / "results"
METRICS = {"Top1": "Top-1 Accuracy", "Top3": "Top-3 Accuracy", "MRR": "MRR"}
DETECTORS = {"median_mad": "Median/MAD", "isolation_forest": "Isolation Forest"}
PROTOCOLS = {"known": "Known fault interval", "first": "First-alert"}
COLORS = ["#244773", "#4175b8", "#268582"]
FAILURE_LABELS = {
    "insufficient_observation": "Thiếu thời gian quan sát",
    "candidate_miss": "Thiếu nguyên nhân trong tập ứng viên",
    "outside_top3": "Ngoài Top-3",
    "top3_only": "Top-3, ngoài Top-1",
    "top1_hit": "Top-1",
}


@st.cache_data(show_spinner=False)
def read_csv(path, stamp):
    return pd.read_csv(path)


def table(name):
    path = RESULTS / name
    if not path.is_file():
        st.warning(f"Thiếu tệp kết quả {name}.")
        return pd.DataFrame()
    return read_csv(path, path.stat().st_mtime_ns)


def bar(data, x, y, *, color, labels, percent=False, horizontal=False):
    fig = px.bar(
        data, x=x, y=y, color=color, barmode="group", labels=labels,
        color_discrete_sequence=COLORS, orientation="h" if horizontal else "v",
    )
    fig.update_layout(
        height=320, margin=dict(l=8, r=8, b=10, t=18),
        legend=dict(orientation="h", title=None, x=0, y=1.12),
    )
    if percent:
        fig.update_yaxes(range=[0, 1], tickformat=".0%")
    st.plotly_chart(fig, config={"displaylogo": False})


def show_evaluation():
    st.subheader("Đánh giá thực nghiệm")
    st.caption("Kết quả đã lưu từ RCAEval có nhãn và Alibaba chưa có nhãn nguyên nhân độc lập.")
    group = st.radio(
        "Nội dung đánh giá",
        ["RCAEval", "Failure Analysis", "Ablation Study", "Alibaba · Multi-hop"],
        horizontal=True, key="evaluation_group",
    )
    first, second, third = st.columns(3)
    detector = first.selectbox("Detector đánh giá", list(DETECTORS), format_func=DETECTORS.get)
    split = second.selectbox("Tập đánh giá", ["test", "validation"]) if not group.startswith("Alibaba") else "test"
    if group == "RCAEval":
        protocol = third.selectbox("Giao thức RCAEval", list(PROTOCOLS), format_func=PROTOCOLS.get)
        show_rcaeval(detector, split, protocol)
    elif group == "Failure Analysis":
        show_failure(detector, split)
    elif group == "Ablation Study":
        runs = {"components": "Thành phần graph", "alpha": "Trọng số alpha"}
        experiment = third.selectbox("Thí nghiệm ablation", list(runs), format_func=runs.get)
        show_ablation(detector, split, experiment)
    else:
        show_alibaba(detector)


def show_rcaeval(detector, split, protocol):
    path = "known_summary.csv" if protocol == "known" else "first_alert_summary.csv"
    data = table(f"multihop/rcaeval/{path}")
    if data.empty:
        return
    if protocol == "first":
        data = data.rename(columns={
            "end_to_end_top1": "Top1", "end_to_end_top3": "Top3",
            "end_to_end_mrr": "MRR", "n_truth_incidents": "n_cases",
        })
        st.caption("First-alert tính cả sự cố bỏ sót trong mẫu số và chỉ dùng cửa sổ đầu tiên để xếp hạng.")
    else:
        st.caption("Known fault interval xếp hạng trong khoảng sự cố đã biết.")
    selected = data.loc[
        data.split.eq(split) & data.detector.eq(detector) & data.method.isin(MAIN_METHODS),
        ["method", "n_cases", *METRICS],
    ].copy()
    selected["method"] = selected.method.map(METHOD_LABELS)
    long = selected.melt(id_vars="method", value_vars=list(METRICS), var_name="metric", value_name="value")
    long["metric"] = long.metric.map(METRICS)
    bar(long, "method", "value", color="metric", labels={"method": "Phương pháp", "value": "Điểm"}, percent=True)
    st.dataframe(
        selected.rename(columns={"method": "Phương pháp", "n_cases": "Số ca", **METRICS}),
        hide_index=True, width="stretch",
        column_config={v: st.column_config.NumberColumn(format="%.3f") for v in METRICS.values()},
    )
    st.caption("Tập test RCAEval này đã được dùng trong các phân tích trước. Đọc điểm Multi-hop cùng Graph V2c trên cùng giao thức.")


def show_failure(detector, split):
    data = table("failure_analysis/failure_summary.csv")
    if data.empty:
        return
    selected = data.loc[data.detector.eq(detector) & data.split.eq(split)].copy()
    selected["method"] = selected.method.map(METHOD_LABELS).fillna(selected.method)
    selected["failure_stage"] = selected.failure_stage.map(FAILURE_LABELS).fillna(selected.failure_stage)
    bar(
        selected, "n_cases", "failure_stage", color="method", horizontal=True,
        labels={"n_cases": "Số ca", "failure_stage": "Kết quả", "method": "Phương pháp"},
    )
    with st.expander("Bảng phân tích từng nhóm kết quả"):
        st.dataframe(selected[["method", "failure_stage", "n_cases", "total_cases", "fraction"]], hide_index=True, width="stretch")


def show_ablation(detector, split, experiment):
    path = "alpha_comparison.csv" if experiment == "alpha" else "component_comparison.csv"
    data = table(f"ablation/{path}")
    if data.empty:
        return
    selected = data.loc[data.detector.eq(detector) & data.split.eq(split)].copy()
    if selected.empty:
        st.info("Thí nghiệm alpha dùng tập validation. Chọn validation để xem bảng đã lưu.")
        return
    selected["Cấu hình"] = selected.alpha.map(lambda value: f"α = {value:g}") if experiment == "alpha" else selected.variant
    long = selected.melt(id_vars="Cấu hình", value_vars=list(METRICS), var_name="metric", value_name="value")
    long["metric"] = long.metric.map(METRICS)
    bar(long, "Cấu hình", "value", color="metric", labels={"value": "Điểm"}, percent=True)
    with st.expander("Bảng kết quả ablation"):
        st.dataframe(
            selected[["Cấu hình", "n_cases", *METRICS]].rename(columns=METRICS),
            hide_index=True, width="stretch",
        )


def show_alibaba(detector):
    data = table("multihop/alibaba_test/alibaba_summary.csv")
    if data.empty:
        return
    selected = data.loc[data.detector.eq(detector)]
    st.caption("Alibaba thiếu nhãn nguyên nhân độc lập. Biểu đồ mô tả thay đổi xếp hạng trên tập test.")
    indicators = {
        "incidents": "Incident",
        "incidents_with_bonus": "Có hỗ trợ tăng điểm",
        "changed_top1_vs_v2c": "Top-1 khác Graph V2c",
    }
    for col, (field, label) in zip(st.columns(3), indicators.items()):
        col.metric(label, number(int(selected[field].sum())), border=True)
    long = selected.melt(id_vars="app_scope", value_vars=list(indicators)[1:], var_name="metric", value_name="value")
    long["metric"] = long.metric.map(indicators)
    bar(long, "app_scope", "value", color="metric", labels={"app_scope": "Ứng dụng", "value": "Số incident"})
    with st.expander("Kết quả Multi-hop theo ứng dụng"):
        st.dataframe(selected, hide_index=True, width="stretch")
