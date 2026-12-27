"""Detector comparison and drill-down for the shared analysis."""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from components import decimal, download, number
from engine import K, METHODS, T, Y

COLORS = {"Median/MAD": "#126d75", "Isolation Forest": "#3e64b0"}
ALERT = "#c53936"


def show_detection(analysis, detector):
    st.subheader("Bất thường theo cạnh gọi")
    if len(analysis.outputs) == 1:
        st.caption("Nguồn Alibaba này sử dụng checkpoint Isolation Forest. Bảng đánh giá đã lưu có cả hai detector.")
    columns = st.columns(len(analysis.outputs))
    for col, (name, output) in zip(columns, analysis.outputs.items()):
        scored = output["score"].dropna(subset=["anomaly_score"])
        total = len(scored)
        alerts = int(scored.is_anomaly.sum())
        rate = f"{decimal(alerts / total * 100, 1)}%" if total else "—"
        with col.container(border=True):
            st.markdown(f"**{name}**")
            a, b, c = st.columns(3)
            a.metric("Cảnh báo", number(alerts))
            b.metric("Tỷ lệ", rate)
            c.metric("Ngưỡng", decimal(output["threshold"], 4))
            st.caption(
                f"{number(total)} đã chấm · {number(len(analysis.observed) - total)} chưa chấm"
            )

    pairs = analysis.observed[K].drop_duplicates().set_index(K).index
    alerts = pd.DataFrame(index=pairs)
    for name, output in analysis.outputs.items():
        alerts[name] = output["score"].groupby(K).is_anomaly.sum().reindex(pairs, fill_value=0)
    alerts = alerts.loc[alerts.sum(axis=1).sort_values(ascending=False, kind="stable").index]
    options = alerts.index.tolist()
    example = ("recommendationservice", "productcatalogservice")
    default = example if analysis.case and example in options else options[0]
    pair = st.selectbox(
        "Cạnh cần xem", options, index=options.index(default),
        format_func=lambda item: " → ".join(item),
    )
    fig, table = edge_plot(
        analysis.observed, analysis.outputs, pair, analysis.origin,
        title="Giây từ đầu khoảng kiểm tra", active=detector,
    )
    st.plotly_chart(fig, config={"displaylogo": False})
    with st.expander("Cạnh có cảnh báo và điểm theo cửa sổ"):
        abnormal = alerts.loc[alerts.sum(axis=1).gt(0)].reset_index()
        if abnormal.empty:
            st.info("Không có cạnh vượt ngưỡng trong khoảng kiểm tra.")
        else:
            st.dataframe(abnormal, hide_index=True, width="stretch", height=230)
        st.dataframe(table, hide_index=True, width="stretch", height=235)

    if len(analysis.outputs) == 1:
        download("Tải điểm Isolation Forest", analysis.outputs[detector]["score"], "Alibaba_scores.csv")
    else:
        scores = pd.concat([
            output["score"][K + [T, Y, "anomaly_score", "is_anomaly"]].assign(
                detector=name, threshold=output["threshold"],
            )
            for name, output in analysis.outputs.items()
        ])
        download("Tải điểm của cả hai detector", scores, "detector_scores.csv")


def edge_plot(observed, outputs, pair, origin, *, title, active=None):
    """Use the observed series for latency, including unscored windows."""
    def only_edge(frame):
        return frame.loc[frame.caller.eq(pair[0]) & frame.callee.eq(pair[1])].sort_values(T)

    observed_edge = only_edge(observed)
    names = list(outputs)
    fig = make_subplots(
        rows=len(names) + 1, cols=1, shared_xaxes=True, vertical_spacing=.10,
        subplot_titles=["Độ trễ trung vị", *names],
    )
    fig.add_trace(
        go.Scatter(x=(observed_edge[T] - origin) / 1000, y=observed_edge[Y],
                   mode="lines+markers", name="Độ trễ", line_color="#274567"),
        row=1, col=1,
    )
    table = observed_edge[[T, Y]].copy()
    for row, name in enumerate(names, start=2):
        output = outputs[name]
        series = only_edge(output["score"])
        time = (series[T] - origin) / 1000
        alert = series.is_anomaly.fillna(False).astype(bool)
        fig.add_trace(
            go.Scatter(x=time, y=series.anomaly_score, mode="lines+markers", name=name,
                       opacity=1 if active is None or name == active else .7, line_color=COLORS[name]),
            row=row, col=1,
        )
        fig.add_trace(
            go.Scatter(x=time[alert], y=series.loc[alert, "anomaly_score"], mode="markers",
                       name="Cảnh báo", marker=dict(color=ALERT, size=8)),
            row=row, col=1,
        )
        fig.add_hline(
            y=output["threshold"], line_dash="dash", line_color=ALERT,
            annotation_text=f"Ngưỡng {decimal(output['threshold'], 4)}",
            annotation_position="top left", row=row, col=1,
        )
        table = table.merge(
            series[[T, "anomaly_score", "is_anomaly"]].rename(
                columns={"anomaly_score": name, "is_anomaly": f"Cảnh báo · {name}"},
            ),
            on=T, how="left",
        )
    table.insert(0, "Giây", (table.pop(T) - origin) / 1000)
    fig.update_xaxes(title_text=title, row=len(names) + 1, col=1)
    fig.update_yaxes(rangemode="tozero", gridcolor="#e7edf5")
    fig.update_layout(
        height=490 if len(names) > 1 else 365, margin=dict(t=34, b=10, l=10, r=10),
        hovermode="x unified", showlegend=False,
    )
    return fig, table
