"""NT120 dashboard for anomaly detection and root cause analysis."""
from functools import partial

import streamlit as st

from engine import CASES, METHODS, REF, parse, sample
from alibaba_view import ALIBABA, alibaba_input
from components import download
from data_session import latency_analysis, resolve_analysis
from detection_view import show_detection
from evaluation_view import show_evaluation
from graph_view import show_rca
from overview_view import show_overview

SAMPLE = "Dữ liệu mẫu RCAEval"
UPLOAD = "Tải tệp CSV hoặc Parquet"
PAGES = ("Overview", "Anomaly Detection", "Root Cause Analysis", "Evaluation")

st.set_page_config(
    page_title="NT120 · Microservice Monitoring", layout="wide", initial_sidebar_state="expanded",
)

st.html("""
<style>
.block-container {max-width: 1520px; padding-top: 4.25rem; padding-bottom: 2.2rem;}
.nt120-heading {border-radius: 12px; background: #142b48; color: #f4f8fd;
    border: 1px solid #25486b; padding: .7rem 1.15rem;}
.nt120-heading h1 {color: #f4f8fd; font-size: clamp(1.35rem, 3vw, 1.8rem);
    font-weight: 700; line-height: 1.25; margin: 0; padding: 0;}
.nt120-heading p {color: #c3d6ea; margin: .2rem 0 0; font-size: .93rem;}
.candidate {border: 1px solid #e2e9f0; border-left: 4px solid var(--rank-color);
    border-radius: 9px; background: #f8fafc; padding: .55rem .7rem; margin-bottom: .5rem;
    color: #20354f;}
.candidate-title {display: grid; grid-template-columns: auto minmax(0, 1fr) auto;
    align-items: baseline; gap: .55rem; font-variant-numeric: tabular-nums;}
.candidate-title strong {overflow-wrap: anywhere;}
.candidate-title span {font-weight: 700; color: var(--rank-color);}
.candidate small {display: block; color: #435a73; margin-top: .25rem; font-size: .76rem; line-height: 1.3;}
.score-track {height: 5px; background: #e4eaf1; border-radius: 5px; margin-top: .45rem;}
.score-track span {display: block; height: 100%; border-radius: 5px; background: var(--rank-color);}
@media (max-width: 700px) {.nt120-heading {padding: .85rem;}}
</style>
<section class="nt120-heading">
<h1>Giám sát Microservices</h1>
<p>NT120 · Phát hiện bất thường độ trễ và khoanh vùng sự cố</p>
</section>
""")


@st.cache_data(show_spinner=False)
def load_sample(case):
    return sample(case)


def parsed_upload(upload, window_ms, slot):
    # Scope uploaded data to this session. The widget file ID changes on replacement.
    key = (upload.file_id, upload.name, window_ms)
    uploads = st.session_state.setdefault("parsed_inputs", {})
    cached = uploads.get(slot)
    if cached is None or cached[0] != key:
        cached = (key, parse(upload.getvalue(), upload.name, window_ms))
        uploads[slot] = cached
    return cached


def upload_input():
    current = st.file_uploader("Dữ liệu phân tích", type=["csv", "parquet"], key="current")
    with st.expander("Cấu hình nâng cao"):
        separate = st.checkbox("Dùng tệp lịch sử riêng")
        previous = st.file_uploader(
            "Lịch sử bình thường", type=["csv", "parquet"], key="past",
        ) if separate else None
        step = st.selectbox(
            "Độ dài cửa sổ (giây)", [5, 10, 30, 60],
            help="Chọn đúng lưới của dữ liệu đã chia cửa sổ. Với lời gọi thô, dùng để gộp.",
        )
        eps = 1.0 if st.checkbox(
            "Dùng sàn MAD bằng 1", help="Dành cho đơn vị gốc Alibaba. Mặc định 0,001 cho ms.",
        ) else .001
        st.caption("Mỗi cạnh cần ít nhất 60 cửa sổ train và 20 cửa sổ hiệu chỉnh.")
    if current is None or (separate and previous is None):
        st.info("Thêm tệp phân tích và tệp lịch sử nếu đã chọn dùng lịch sử riêng.")
        return None

    window_ms = step * 1000
    data_key, data = parsed_upload(current, window_ms, "latency")
    history_key = history = None
    if previous is not None:
        history_key, history = parsed_upload(previous, window_ms, "history")
        if set(data.service) == {"default"} and history.service.nunique() == 1:
            data = data.assign(service=history.service.iloc[0])
        if set(history.service) == {"default"} and data.service.nunique() == 1:
            history = history.assign(service=data.service.iloc[0])

    apps = set(data.service)
    if history is not None:
        apps &= set(history.service)
    if not apps:
        raise ValueError("Hai tệp không cùng mã service.")
    scope = st.selectbox("Ứng dụng", sorted(apps)) if len(apps) > 1 else next(iter(apps))
    if len(apps) == 1:
        st.caption(f"Ứng dụng · {scope}")
    data = data.loc[data.service.eq(scope)]
    if history is not None:
        history = history.loc[history.service.eq(scope)]

    with st.expander("Cách chia dữ liệu"):
        byphase = (
            history is None and "phase" in data
            and st.checkbox("Chia theo cột phase", value=True)
        )
        pct = st.slider("Tỷ lệ mốc cuối để kiểm tra (%)", 1, 50, 20) if history is None and not byphase else 20

    compute = partial(
        latency_analysis, data, history, pct=pct, byphase=byphase, eps=eps,
        window_ms=window_ms, dataset=current.name, scope=scope, case=None, origin=None,
    )
    return (data_key, history_key, scope, byphase, pct, eps), compute


def sample_input():
    case = st.selectbox("Ca RCAEval", CASES)
    data, origin = load_sample(case)
    st.caption("Cửa sổ 5 giây · Độ trễ tính bằng ms")
    with st.expander("Dữ liệu đầu vào"):
        download("Tải CSV mẫu", data, f"{case}.csv")
    compute = partial(
        latency_analysis, data, None, pct=20, byphase=True, eps=.001,
        window_ms=5000, dataset="RCAEval · Dữ liệu mẫu", scope=case, case=case, origin=origin,
    )
    return case, compute


def sidebar():
    st.markdown("### Dữ liệu phân tích")
    options = [SAMPLE, UPLOAD, ALIBABA] if REF.is_file() else [UPLOAD, ALIBABA]
    source = st.radio(
        "Nguồn dữ liệu", options, key="source",
        index=options.index(ALIBABA) if st.query_params.get("mode") == "alibaba" else 0,
    )
    methods = [METHODS[1]] if source == ALIBABA else METHODS
    analysis = None
    try:
        if source == ALIBABA:
            request = alibaba_input(parsed_upload)
        else:
            request = sample_input() if source == SAMPLE else upload_input()

        detectors = st.session_state.setdefault("selected_detectors", {})
        detector = st.selectbox(
            "Detector đang quan sát", methods,
            index=methods.index(detectors.get(source, METHODS[1])),
            key=f"detector_{source}", disabled=len(methods) == 1,
        )
        detectors[source] = detector
        clicked = st.button(
            "Chạy phân tích", type="primary", width="stretch", key="run_analysis",
            disabled=request is None,
        )
        if request is not None:
            signature, compute = request
            message = (
                "Đang nạp checkpoint và chấm điểm…"
                if source == ALIBABA else "Đang tính điểm Median/MAD và Isolation Forest…"
            )
            analysis = resolve_analysis(
                source, signature, run=clicked, automatic=source == SAMPLE,
                message=message, compute=compute,
            )
    except Exception as exc:
        st.error("Chưa thể phân tích dữ liệu.")
        st.text(str(exc)[:500])
        detector = methods[-1]
    return source, analysis, detector


def empty_view(source):
    if source == UPLOAD:
        st.info("Tải dữ liệu CSV hoặc Parquet ở sidebar, chọn ứng dụng rồi chạy phân tích.")
        with st.expander("Định dạng dữ liệu", expanded=True):
            st.markdown("""
- **Đã chia cửa sổ:** caller, callee, window_start_ms, latency_median. Có thể thêm service và phase (train, calibration, test).
- **Lời gọi thô:** caller, callee, timestamp_ms, latency_ms. Ứng dụng gộp theo lưới thời gian đã chọn.
- **Hai tệp:** dùng cùng đơn vị và cách chia cửa sổ. Toàn bộ lịch sử phải sớm hơn dữ liệu mới.
""")
            st.code(
                "caller,callee,window_start_ms,latency_median,phase\nfrontend,checkout,0,12.5,train",
                language="csv",
            )
    elif source == ALIBABA:
        st.info("Chọn mẫu test hoặc tải dữ liệu Alibaba ở sidebar, sau đó nhấn Chạy phân tích.")
    else:
        st.info("Chọn một ca RCAEval hợp lệ để bắt đầu.")


def main():
    with st.sidebar:
        source, analysis, detector = sidebar()
    page = st.radio("Trang dashboard", PAGES, horizontal=True, key="page", label_visibility="collapsed")
    if page == "Evaluation":
        show_evaluation()
    elif analysis is None:
        empty_view(source)
    elif page == "Overview":
        show_overview(analysis, detector)
    elif page == "Anomaly Detection":
        show_detection(analysis, detector)
    else:
        show_rca(analysis, detector)


main()
