"""Incident navigation, call graph and evidence for every input source."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from call_graph import plot_call_graph
from components import decimal, download, edge_table, number, rank_cards
from detection_view import edge_plot
from engine import T
from rca_compare import METHOD_LABELS, show_comparison
from src.localization.graph_display import select_graph_edges
from src.localization.incidents import (
    FIRST, FULL, RETRO, explanation, export_edges, export_ranks, method_edges, scored_rows,
)
from src.localization.multihop import BETA, DECAY, MAX_HOPS

MODES = {
    RETRO: "Theo incident · hồi cứu",
    FIRST: "Tại cảnh báo đầu tiên",
    FULL: "Toàn bộ test · đối chiếu cũ",
}


def choice(label, options, *, saved, key, formatter=str, default=None):
    value = saved.get(key, default)
    picked = st.selectbox(
        label, options, index=options.index(value) if value in options else 0,
        format_func=formatter, key=key,
    )
    saved[key] = picked
    return picked


def show_rca(analysis, detector):
    episodes = analysis.episodes[detector]
    output = analysis.outputs[detector]
    threshold = output["threshold"]
    controls = analysis.controls
    start, end = analysis.bounds

    with st.container(border=True):
        mode_col, incident_col, method_col = st.columns([1.0, 1.1, 1.0])
        with mode_col:
            mode = choice("Chế độ RCA", list(MODES), saved=controls, key="rca_mode", formatter=MODES.get) if len(episodes) else FULL
            if episodes.empty:
                st.caption(MODES[FULL])
        incident = "FULL_TEST"
        if mode != FULL:
            labels = {
                r.incident_id: f"{r.incident_id} · {(r.start_time - analysis.origin) / 1000:g}–"
                f"{(r.end_time - analysis.origin) / 1000:g} s · {r.alert_rows} cảnh báo"
                for r in episodes.itertuples(index=False)
            }
            with incident_col:
                incident = choice(
                    "Incident", list(labels), saved=controls,
                    key=f"incident_{detector}", formatter=labels.get,
                )
            row = episodes.loc[episodes.incident_id.eq(incident)].iloc[0]
            start, end = int(row.start_time), int(row.end_time)
        else:
            incident_col.caption("Khoảng phân tích · Toàn bộ test")

        methods = list(METHOD_LABELS)
        with method_col:
            method = choice(
                "Phương pháp RCA", methods, saved=controls, key="rca_method",
                formatter=METHOD_LABELS.get, default="graph",
            )
        result = analysis.interval(detector, incident, start, end, mode)
        st.caption(
            f"{detector} · [{number(result.start)}, {number(result.end)}) ms · "
            f"{number(len(result.scores))}/{number(len(result.observed))} đã chấm · "
            f"{number(int(result.scores.is_anomaly.sum()))} cảnh báo"
        )

    if episodes.empty:
        st.info("Không phát hiện incident vượt ngưỡng. Đồ thị hiển thị trạng thái dữ liệu của toàn bộ test.")
    elif mode == FIRST:
        st.caption("First-alert chỉ dùng cửa sổ cảnh báo đầu tiên. Không dùng các cửa sổ tương lai.")
    elif mode == FULL:
        st.warning("Toàn bộ test có thể chứa nhiều sự cố. Chế độ này dùng để đối chiếu cách xếp hạng cũ.")

    ranks = result.ranks[method]
    edges = method_edges(result, method)
    graph_col, top_col = st.columns([.65, .35], gap="medium")
    with top_col:
        st.subheader("Top-3 ứng viên")
        rank_cards(ranks, result=result, method=method)
        if not ranks.empty:
            st.caption("Điểm RCA dùng để ưu tiên điều tra, không phải xác suất nguyên nhân.")
            if ranks.score.duplicated().any():
                st.caption("Dịch vụ bằng điểm được sắp xếp theo tên.")
            focus = choice(
                "Dịch vụ cần giải thích", ranks.service_id.tolist(), saved=controls, key="rca_focus",
            )
            evidence = explanation(result, method, focus)
        else:
            focus, evidence = None, None

    with graph_col:
        st.subheader("Call Graph Dashboard")
        support_path = evidence["support_path"] if evidence else []
        graph_slot = st.empty()
        with st.expander("Phạm vi hiển thị đồ thị"):
            full_graph = st.checkbox("Hiển thị toàn bộ graph", key="full_graph")
            if not full_graph:
                hops = st.slider("Số bước quanh ứng viên", 1, 3, 2)
                if len(edges) > 4:
                    limit = min(len(edges), 100)
                    edge_limit = st.slider("Số cạnh tối đa", 4, limit, min(limit, 24))
                else:
                    edge_limit = len(edges)

        subset = edges if full_graph else select_graph_edges(
            edges, ranks.service_id.head(3).tolist(), focus, hops,
            max_edges=edge_limit, support_path=support_path,
        )[0]
        if subset.empty and ranks.empty:
            graph_slot.info("Không có cạnh hoặc dịch vụ để hiển thị.")
        else:
            graph_slot.plotly_chart(
                plot_call_graph(subset, ranks, focus=focus, support_path=support_path),
                config={"displaylogo": False, "scrollZoom": True,
                        "modeBarButtonsToRemove": ["select2d", "lasso2d"]},
                key="call_graph",
            )
            st.caption(
                f"{number(len(subset))}/{number(len(edges))} cạnh · Caller → callee · "
                "Nút đỏ / cam / vàng: Top-1 / 2 / 3 · Xanh: dịch vụ còn lại"
            )
            st.caption(
                "Cạnh đỏ: có cảnh báo · Xám liền: đã chấm, không cảnh báo · Đứt: chưa chấm hoặc thiếu quan sát · "
                "Chấm: cạnh mới · Đậm: đường hỗ trợ Multi-hop"
            )

    show_timeline(analysis, detector, result)
    show_evidence(analysis, detector, result, method, focus, evidence, threshold)
    show_exports(analysis, detector, result, episodes, threshold)


def show_timeline(analysis, detector, result):
    st.subheader("Timeline sự cố")
    valid = scored_rows(analysis.outputs[detector]["score"], analysis.window_ms)
    if valid.empty:
        st.info("Không có cửa sổ được chấm điểm để hiển thị timeline.")
        return
    trend = valid.groupby("window_start").is_anomaly.sum()
    origin = analysis.origin
    fig = go.Figure(go.Bar(
        x=(trend.index - origin) / 1000, y=trend.values, marker_color="#3e6daa",
        hovertemplate="%{x:g} s · %{y} cảnh báo<extra></extra>",
    ))
    fig.add_vrect(
        x0=(result.start - origin) / 1000, x1=(result.end - origin) / 1000,
        fillcolor="#c76b19", opacity=.2, line_width=1, line_color="#c76b19",
    )
    fig.update_layout(
        height=200, xaxis_title="Giây từ đầu khoảng kiểm tra", yaxis_title="Cảnh báo",
        margin=dict(t=12, b=8, l=8, r=8),
    )
    st.plotly_chart(fig, config={"displaylogo": False}, key="incident_timeline")
    with st.expander("Danh sách incident"):
        st.dataframe(analysis.episodes[detector], hide_index=True, width="stretch", height=220)


def show_evidence(analysis, detector, result, method, focus, evidence, threshold):
    st.subheader("Explainable RCA")
    if evidence is None:
        st.caption("Khoảng đã chọn không có điểm xếp hạng để giải thích.")
    else:
        incoming = evidence["incoming_alerts"]
        outgoing = evidence["outgoing_alerts"]
        local = decimal(evidence["local_contribution"])
        structural = decimal(evidence["graph_contribution"])
        st.write(f"**{focus}** · {incoming} cảnh báo vào, {outgoing} cảnh báo ra.")
        st.caption(f"Đóng góp vào điểm RCA · Cục bộ {local} · Graph {structural}")
        if method == "multihop":
            path = evidence["support_path"]
            st.caption("Đường hỗ trợ: " + " → ".join(path) if path else "Không có đường nhiều bước đủ bằng chứng.")
        with st.expander("Công thức, thành phần và độ phủ"):
            r = evidence["ranking"]
            data = {"A": r["A"], "P": r["P"], "R": r["score"]}
            if method != "baseline":
                data.update(I=r["incoming"], O=r["outgoing"], U=r["support"], D=max(r["incoming"] - r["outgoing"], 0))
            if method == "multihop":
                data.update(M=r["multi_support"], P_V2c=r["P_v2"], bonus_P=r["path_gain"])
                st.caption(f"Multi-hop dùng tối đa {MAX_HOPS} bước, decay {DECAY}, beta {BETA}.")
            st.dataframe(pd.DataFrame([data]), hide_index=True, width="stretch")
            st.caption("Baseline dùng R = A. Các phương pháp graph dùng R = 0,6A + 0,4P.")
            if method in ("v2_coverage", "v2_combined", "multihop"):
                st.caption("Độ phủ điều chỉnh P_V2 = 0,5D × C_in × C_out + 0,5U × C_in.")
            coverage = evidence["coverage"]
            if coverage:
                st.dataframe(pd.DataFrame([coverage]), hide_index=True, width="stretch", height=110)
                if not coverage["reference_node"]:
                    st.caption("Dịch vụ nằm ngoài graph train.")
                elif coverage["structural_leaf"]:
                    st.caption("Dịch vụ là nút lá trong graph train.")
        with st.expander("Bằng chứng từ các cạnh liên quan"):
            st.dataframe(edge_table(evidence["related"]), hide_index=True, width="stretch", height=260)

    with st.expander("Toàn bộ bằng chứng cạnh và diễn biến trong khoảng đã chọn"):
        st.dataframe(edge_table(result.edges), hide_index=True, width="stretch", height=260)
        options = result.observed[["caller", "callee"]].drop_duplicates()
        if not options.empty:
            pair = st.selectbox(
                "Cạnh trong khoảng đã chọn", list(options.itertuples(index=False, name=None)),
                format_func=lambda item: " → ".join(item),
            )
            fig, _ = edge_plot(
                result.observed, {detector: {"score": result.scores.assign(**{T: result.scores.window_start}), "threshold": threshold}},
                pair, result.start, title="Giây từ đầu khoảng đã chọn",
            )
            st.plotly_chart(fig, config={"displaylogo": False}, key="incident_edge_plot")

    if not result.ranks[method].empty or analysis.case:
        with st.expander("So sánh phương pháp và đối chiếu nhãn"):
            show_comparison(result.ranks, case=analysis.case, method=method)
    if analysis.dataset.startswith("Alibaba"):
        st.caption("Alibaba chưa có nhãn nguyên nhân độc lập.")


def show_exports(analysis, detector, result, episodes, threshold):
    st.markdown("#### Tải kết quả")
    prefix = "Alibaba_" if analysis.dataset.startswith("Alibaba") else ""
    a, b, c = st.columns(3)
    with a:
        download("Tải ranking khoảng đang chọn", export_ranks(result, detector, threshold), prefix + "service_ranking.csv")
    with b:
        download(
            "Tải danh sách incident",
            episodes.assign(detector=detector, threshold=threshold, window_ms=result.window_ms),
            prefix + "detected_incidents.csv",
        )
    with c:
        download(
            "Tải bằng chứng cạnh", export_edges(result, detector, threshold), prefix + "incident_edges.csv",
        )
