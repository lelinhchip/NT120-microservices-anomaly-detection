"""Shared RCA graph and evidence dashboard for both input pipelines."""
import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.localization.incidents import (
    discover, analyze_interval, explanation, method_edges, scored_rows, FULL, FIRST, RETRO,
)
from src.localization.multihop import ALL_METHODS, MAX_HOPS, DECAY, BETA
from rca_compare import METHOD_LABELS, show_comparison

from src.localization.graph_display import STATUS_LABELS, select_graph_edges, graph_dot

def select_incident(scores, observed, topology, window_ms, *, key, origin, threshold, detector):
    episodes = discover(scores,window_ms)
    if observed.empty:
        st.info("Không có dữ liệu kiểm tra.")
        return None,episodes
    timecol = "window_start_ms"
    start,end = int(observed[timecol].min()),int(observed[timecol].max())+window_ms
    st.subheader("Sự cố được detector phát hiện")
    st.caption("Một incident là chuỗi cửa sổ liền kề có ít nhất một cạnh cảnh báo. Cửa sổ thiếu/không cảnh báo ngắt chuỗi; đây không phải nhãn sự cố thật.")
    st.metric("Số incident",len(episodes))
    if episodes.empty:
        st.info("Không có incident vượt ngưỡng. Có thể kiểm tra graph độ phủ của toàn bộ dữ liệu, nhưng không có xếp hạng RCA.")
        mode = FULL
        iid = "FULL_TEST"
    else:
        mode = st.radio("Chế độ RCA",[RETRO,FIRST,FULL],format_func={
            RETRO:"Theo incident · hồi cứu", FIRST:"Tại cảnh báo đầu tiên", FULL:"Toàn bộ test · đối chiếu cũ"
        }.get,horizontal=True,key=key+"_mode")
        if mode != FULL:
            labels = {r.incident_id:f"{r.incident_id} · {(r.start_time-origin)/1000:g}–{(r.end_time-origin)/1000:g} s · {r.alert_rows} cảnh báo" for r in episodes.itertuples(index=False)}
            iid = st.selectbox("Incident",list(labels),format_func=labels.get,key=key+"_incident")
            e = episodes.loc[episodes.incident_id.eq(iid)].iloc[0]
            start,end = int(e.start_time),int(e.end_time)
        else:
            iid = "FULL_TEST"
            st.warning("Toàn bộ test có thể chứa nhiều sự cố; chỉ dùng để đối chiếu cách xếp hạng trước đây.")
    result = analyze_interval(scores,observed,topology,window_ms,iid,start,end,mode)
    st.caption(f"{detector} · {iid} · [{result.start}, {result.end}) ms · ngưỡng {threshold:.6g} · {len(result.scores)} dòng chấm điểm / {len(result.observed)} dòng quan sát · {int(result.scores.is_anomaly.sum())} cảnh báo")
    if mode==FIRST:
        st.info("Chỉ dùng dữ liệu có trong cửa sổ cảnh báo đầu tiên, tại lúc cửa sổ đóng. Không dùng các cửa sổ tương lai.")
    elif mode==RETRO:
        st.caption("Hồi cứu: dùng mọi cửa sổ của incident đã chọn; không phải dự đoán tại thời điểm cảnh báo đầu tiên.")
    # Timeline is a retrospective navigator, not input to first-alert rank.
    valid = scored_rows(scores,window_ms)
    if len(valid):
        trend = valid.groupby("window_start").is_anomaly.sum()
        fig = go.Figure(go.Bar(x=(trend.index-origin)/1000,y=trend.values,marker_color="#427a97",
                               hovertemplate="%{x:g} s · %{y} cảnh báo<extra></extra>"))
        fig.add_vrect(x0=(result.start-origin)/1000,x1=(result.end-origin)/1000,
                      fillcolor="#db8747",opacity=.19,line_width=1,line_color="#c56827")
        fig.update_layout(height=230,margin=dict(l=8,r=8,t=12,b=8),xaxis_title="Giây từ đầu test",
                          yaxis_title="Cảnh báo",showlegend=False)
        st.plotly_chart(fig,width="stretch",key=key+"_timeline")
    with st.expander("Danh sách incident · thời gian tuyệt đối (ms)"):
        st.dataframe(episodes,hide_index=True,width="stretch")
    return result,episodes


def show_dashboard(result, draw_rank, *, key, true_service=None, threshold=None):
    st.subheader("RCA Graph Dashboard")
    active = [m for m in ALL_METHODS if not result.ranks[m].empty]
    method = st.selectbox("Phương pháp RCA", active or ["graph"],
                          format_func=METHOD_LABELS.get,index=active.index("graph") if "graph" in active else 0,
                          key=key+"_rank_method")
    ranks = result.ranks[method]
    focus = None
    path = []
    exp = None
    if not ranks.empty:
        c1,c2 = st.columns([1,1])
        with c1:
            st.markdown("**Baseline · Top 3**")
            draw_rank(result.ranks["baseline"])
        with c2:
            st.markdown("**"+METHOD_LABELS[method]+" · Top 3**")
            draw_rank(ranks)
        if ranks.score.duplicated().any():
            st.caption("Điểm bằng nhau được xếp theo tên dịch vụ; đồng hạng điểm không thể hiện độ chắc chắn.")
        focus = st.selectbox("Dịch vụ cần giải thích",ranks.service_id.tolist(),key=key+"_focus_"+method)
        exp = explanation(result,method,focus)
        path = exp["support_path"]
    else:
        st.info("Không có ứng viên RCA. Graph chỉ thể hiện tình trạng dữ liệu.")
    edges = method_edges(result,method)
    hops = st.slider("Phạm vi láng giềng quanh Top-3 và dịch vụ đang chọn",1,3,2,key=key+"_hops")
    subset,total = select_graph_edges(edges,ranks.service_id.head(3).tolist(),focus,hops,support_path=path)
    st.graphviz_chart(graph_dot(subset,ranks,focus=focus,support_path=path),width="stretch")
    st.caption(f"Caller → callee · đỏ/cam/xanh dương: Top 1/2/3; cạnh đỏ: có cảnh báo; xám: có điểm không cảnh báo; đứt: chưa chấm/không quan sát; chấm: cạnh mới ngoài train nếu có điểm; nét đậm kèm 'path': đường hỗ trợ Multi-hop. Hiển thị {len(subset)}/{total} cạnh trong phạm vi đã lọc (tổng {len(edges)} cạnh); ranking không bị cắt theo graph.")
    edge_display = edges.assign(status=edges.status.map(STATUS_LABELS))
    with st.expander("Bằng chứng cạnh · toàn bộ graph tham chiếu và cạnh quan sát"):
        st.dataframe(edge_display,hide_index=True,width="stretch")
        st.caption("alert_windows / scored_windows là tỷ lệ cảnh báo quan sát được; không dùng cạnh thiếu dữ liệu làm cạnh bình thường. expected_windows tính theo train topology.")
    # Show raw latency and detector scores from the exact selected horizon,
    # including raw-only edges. This is separate from the full-test navigator.
    observed_edges = edges.loc[edges.observed_windows.gt(0)].sort_values(
        ["alert_windows","scored_windows","caller","callee"],ascending=[False,False,True,True])
    options = list(observed_edges[["caller","callee"]].itertuples(index=False,name=None))
    if options and "latency_median" in result.observed:
        with st.expander("Diễn biến latency và anomaly score trong khoảng đang chọn"):
            pair = st.selectbox("Cạnh trong khoảng đã chọn",options,format_func=lambda p:p[0]+" → "+p[1],key=key+"_edge_trend")
            raw = result.observed.loc[result.observed.caller.eq(pair[0])&result.observed.callee.eq(pair[1])].sort_values("window_start")
            scored = result.scores.loc[result.scores.caller.eq(pair[0])&result.scores.callee.eq(pair[1])].sort_values("window_start")
            x = (raw.window_start-result.start)/1000
            fig = make_subplots(rows=2,cols=1,shared_xaxes=True,vertical_spacing=.12,subplot_titles=["Median latency","Anomaly score"])
            fig.add_trace(go.Scatter(x=x,y=raw.latency_median,mode="lines+markers",name="Latency",line_color="#407792"),row=1,col=1)
            if not scored.empty:
                t=(scored.window_start-result.start)/1000
                fig.add_trace(go.Scatter(x=t,y=scored.anomaly_score,mode="lines+markers",name="Score",line_color="#15796d"),row=2,col=1)
                a=scored.is_anomaly.eq(1)
                fig.add_trace(go.Scatter(x=t[a],y=scored.loc[a,"anomaly_score"],mode="markers",name="Cảnh báo",marker=dict(color="#d14936",size=9)),row=2,col=1)
                if threshold is not None:
                    fig.add_hline(y=threshold,line_dash="dash",line_color="#b86815",row=2,col=1)
            else:
                st.info("Cạnh có latency quan sát nhưng không được chấm điểm.")
            fig.update_layout(height=390,margin=dict(t=36,b=10,l=5,r=5),showlegend=False)
            fig.update_xaxes(title_text="Giây từ đầu khoảng đã chọn",row=2,col=1)
            st.plotly_chart(fig,width="stretch",key=key+"_edge_plot")
    if exp:
        st.subheader("Explainable RCA")
        r,cov = exp["ranking"],exp["coverage"]
        c1,c2,c3 = st.columns(3)
        c1.metric("Hạng",int(r["rank"]))
        c2.metric("Điểm cục bộ đóng góp",f"{exp['local_contribution']:.4f}")
        c3.metric("Điểm graph đóng góp",f"{exp['graph_contribution']:.4f}")
        st.write(f"**{focus}** · {METHOD_LABELS[method]} · R = {r['score']:.4f}. Cảnh báo trên cạnh vào: {exp['incoming_alerts']}; cạnh ra: {exp['outgoing_alerts']}.")
        st.caption("A lấy bằng chứng cạnh vào mạnh nhất (nếu không có cạnh vào mới dùng cạnh ra). "
                   "Baseline/V1/V2b dùng peak min–max; V2a/V2c/Multi-hop dùng peak, mean và tỷ lệ cảnh báo. "
                   "I, O, U chỉ dùng cạnh tham chiếu train có điểm; U loại self-loop.")
        if method != "baseline":
            st.write(f"A={r['A']:.4f}; P={r['P']:.4f}; I={r['incoming']:.4f}; O={r['outgoing']:.4f}; U={r['support']:.4f}. R = 0,6A + 0,4P.")
            difference=max(r['incoming']-r['outgoing'],0)
            st.write(f"D = max(I−O,0) = {difference:.4f}. P₀ = 0,5D + 0,5U = {.5*(difference+r['support']):.4f}.")
            if method in ("v2_coverage","v2_combined","multihop"):
                st.caption("Điều chỉnh độ phủ: P_V2 = 0,5D × C_in × C_out + 0,5U × C_in.")
            if method=="multihop":
                st.write(f"P_V2c={r['P_v2']:.4f}; M={r['multi_support']:.4f}; bonus P={r['path_gain']:.4f}. Dùng tối đa {MAX_HOPS} bước, decay={DECAY}, beta={BETA}.")
                st.write("Đường hỗ trợ mạnh nhất: "+" → ".join(path) if path else "Không có đường nhiều bước đủ bằng chứng.")
                st.caption("Nếu M không vượt P_V2c thì bonus bằng 0. Đường cấu trúc không khẳng định cùng trace hay quan hệ nhân quả.")
        if cov:
            c1,c2=st.columns(2)
            c1.metric("Độ phủ slot cạnh vào",f"{cov['incoming_coverage']:.1%}",
                      help=f"{cov['observed_in_edges']}/{cov['expected_in_edges']} cạnh train có điểm")
            c2.metric("Độ phủ slot cạnh ra",f"{cov['outgoing_coverage']:.1%}",
                      help=f"{cov['observed_out_edges']}/{cov['expected_out_edges']} cạnh train có điểm")
            if not cov["reference_node"]:
                st.warning("Dịch vụ không có trong graph train. Không suy luận topology đầy đủ.")
            elif cov["structural_leaf"]:
                st.caption("Nút lá cấu trúc: graph train không có cạnh ra; độ phủ 100% là quy ước.")
            elif cov["outgoing_coverage"]<1 or cov["incoming_coverage"]<1:
                st.warning("Thiếu cạnh/cửa sổ dự kiến; không coi độ phủ thấp là bằng chứng dịch vụ tốt/xấu.")
        related = exp["related"].assign(status=exp["related"].status.map(STATUS_LABELS))
        st.dataframe(related,hide_index=True,width="stretch")
        st.caption("Các đóng góp này giải thích điểm xếp hạng, không xác nhận nguyên nhân thực tế. Nhãn RCAEval (nếu bật) chỉ dùng đối chiếu sau khi xếp hạng.")
        show_comparison(result.ranks,draw_rank,key=key+"_compare",true_service=true_service)


def show_benchmark(*, key):
    """Display reproducible archived benchmark, not metrics on current upload."""
    from pathlib import Path
    import pandas as pd
    root=Path(__file__).resolve().parents[1]/"results"/"multihop"/"rcaeval"
    if not (root/"known_summary.csv").is_file() or not (root/"first_alert_summary.csv").is_file():
        return
    with st.expander("Đánh giá RCAEval · so sánh phương pháp"):
        st.caption("Kết quả từ notebook 09, trên các ca RCAEval đã được xem trước đây; không phải chất lượng dự đoán của file hiện tại. Không chọn mô hình theo test; Alibaba không có nhãn để tính accuracy.")
        protocol=st.radio("Giao thức",["known","first"],format_func={"known":"Biết khoảng sự cố","first":"First-alert replay"}.get,horizontal=True,key=key+"_bench_protocol")
        if protocol=="known":
            df=pd.read_csv(root/"known_summary.csv")
            cols=["Top1","Top3","MRR"]
        else:
            df=pd.read_csv(root/"first_alert_summary.csv")
            df=df.rename(columns={"end_to_end_top1":"Top1","end_to_end_top3":"Top3","end_to_end_mrr":"MRR","n_truth_incidents":"n_cases"})
            cols=["Top1","Top3","MRR"]
            st.caption("Tính cả các sự cố không phát hiện vào mẫu số. Không có giai đoạn bình thường độc lập để tính precision của detector.")
        split=st.radio("Tập đánh giá",["validation","test"],index=1,horizontal=True,key=key+"_bench_split")
        detector=st.radio("Detector benchmark",["median_mad","isolation_forest"],format_func={"median_mad":"Median/MAD","isolation_forest":"Isolation Forest"}.get,horizontal=True,key=key+"_bench_det")
        d=df.loc[df.split.eq(split)&df.detector.eq(detector),["method","n_cases",*cols]].copy()
        d["method"]=d.method.map(METHOD_LABELS)
        st.dataframe(d,hide_index=True,width="stretch",column_config={c:st.column_config.NumberColumn(format="%.3f") for c in cols})
        st.bar_chart(d.set_index("method")[cols],horizontal=True,x_label="Phương pháp",y_label="Điểm [0,1]")
