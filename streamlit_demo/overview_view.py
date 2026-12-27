"""Overview metrics use the observed test data of the active analysis."""
import streamlit as st

from components import decimal, number
from engine import K, T


def show_overview(analysis, detector):
    observed = analysis.observed
    scored = analysis.outputs[detector]["score"].dropna(subset=["anomaly_score"])
    n_alerts = int(scored.is_anomaly.sum())
    start, end = analysis.bounds
    rate = f"{decimal(n_alerts / len(scored) * 100, 1)}%" if len(scored) else "—"

    st.subheader("Tổng quan phân tích")
    with st.container(border=True):
        for col, label, value in zip(
            st.columns(3),
            ("Nguồn dữ liệu", "Phạm vi ứng dụng", "Khoảng kiểm tra [bắt đầu, kết thúc)"),
            (analysis.dataset, analysis.scope, f"{number(start)} – {number(end)} ms"),
        ):
            col.caption(label)
            col.write(value)

    metrics = (
        ("Microservices", len(set(observed.caller) | set(observed.callee))),
        ("Cạnh caller → callee", len(observed[K].drop_duplicates())),
        ("Edge-window", len(observed)),
        ("Cửa sổ thời gian", observed[T].nunique()),
    )
    for col, (label, value) in zip(st.columns(4), metrics):
        col.metric(label, number(value), border=True)
    for col, (label, value) in zip(
        st.columns(4),
        (("Cảnh báo", number(n_alerts)), ("Incident phát hiện", number(len(analysis.episodes[detector]))),
         ("Tỷ lệ cảnh báo", rate), ("Độ dài cửa sổ", f"{analysis.window_ms / 1000:g} s")),
    ):
        col.metric(label, value, border=True)

    st.markdown("#### Chất lượng dữ liệu")
    if len(observed) > len(scored):
        st.warning(
            f"{detector} đã chấm {number(len(scored))}/{number(len(observed))} edge-window. "
            f"{number(len(observed) - len(scored))} edge-window thiếu điều kiện hoặc thiếu mô hình."
        )
    else:
        st.success(f"{detector} đã chấm đủ {number(len(scored))} edge-window quan sát được.")
    with st.expander("Kiểm tra dữ liệu và phân chia theo thời gian"):
        if analysis.quality is not None:
            cols = st.columns(3)
            for col, phase, label in zip(
                cols, ("train", "calibration", "test"), ("Train", "Hiệu chỉnh", "Kiểm tra"),
            ):
                col.metric(label, number(int(analysis.frame.phase.eq(phase).sum())))
            st.dataframe(analysis.quality, hide_index=True, width="stretch", height=235)
            st.caption("eligible đánh dấu cạnh có đủ 60 cửa sổ train và 20 cửa sổ hiệu chỉnh.")
        st.dataframe(
            analysis.frame.drop(columns="window_start", errors="ignore").head(200),
            hide_index=True, width="stretch", height=245,
        )
