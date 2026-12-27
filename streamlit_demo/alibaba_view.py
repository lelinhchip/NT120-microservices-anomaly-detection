"""Sidebar controls for the saved Alibaba Isolation Forest pipeline."""
from functools import partial

import pandas as pd
import streamlit as st

import alibaba_if as ai
from components import download, number
from data_session import alibaba_analysis
from engine import require

ALIBABA = "Alibaba · Mô hình đã lưu"
SAMPLE = "Mẫu test 180 giây"
UPLOAD = "Tải dữ liệu Alibaba mới"


@st.cache_data(show_spinner=False)
def load_demo():
    return ai.demo_input()


def model_controls():
    with st.expander("Cấu hình nâng cao · mô hình Alibaba"):
        if ai.active_index().exists():
            meta = ai.metadata()
            st.caption(
                f"{number(meta['n'])} mô hình theo cạnh · {number(meta['trees'])} cây/mô hình · "
                f"scikit-learn {meta['sklearn']} · {meta['size'] / 1048576:.1f} MiB"
            )
            st.code(str(ai.model_path(meta)), language=None)
            st.code("SHA-256  " + meta["sha256"], language=None)
            st.dataframe(
                pd.DataFrame(list(meta["apps"].items()), columns=["Ứng dụng", "Số mô hình"]),
                hide_index=True, width="stretch",
            )
            st.caption(f"{number(meta['train'])} dòng train · {number(meta['validation'])} dòng hiệu chỉnh")
            if abs(meta["threshold"] - meta["original_threshold"]) > 1e-10:
                st.warning(f"Ngưỡng khác thí nghiệm gốc ({meta['original_threshold']:.6f}).")
        can_train = ai.can_train()
        st.caption(
            "Checkpoint đi kèm được giữ nguyên. Bản huấn luyện lại được lưu cục bộ và ưu tiên khi nạp."
            if can_train else "Huấn luyện lại cần các tệp TV2 được mô tả trong README của demo."
        )
        if st.button("Huấn luyện và lưu trên máy", key="ali_train", disabled=not can_train):
            bar = st.progress(0)
            with st.spinner("Đang đọc dữ liệu và huấn luyện…"):
                ai.build(lambda n, total: bar.progress(n / total, text=f"Đã huấn luyện {n}/{total} cạnh"))
            bar.empty()
            st.success("Đã lưu mô hình. Có thể nạp lại ngay.")


def alibaba_input(parsed_upload):
    selected = st.selectbox("Phạm vi Alibaba", [SAMPLE, UPLOAD], key="ali_input")
    file = st.file_uploader(
        "Dữ liệu Alibaba · cửa sổ 60 giây", type=["csv", "parquet"], key="ali_file",
    ) if selected == UPLOAD else None
    model_controls()
    if not ai.active_index().exists():
        st.info("Chưa có bộ mô hình đã lưu.")
        return None
    meta = ai.metadata()
    window_ms = int(meta["window_ms"])
    if selected == SAMPLE:
        data, data_key = load_demo(), SAMPLE
    elif file is None:
        st.caption("Chọn tệp chứa một ứng dụng đã học, cùng hệ mốc và đơn vị độ trễ Alibaba.")
        return None
    else:
        data_key, data = parsed_upload(file, window_ms, "alibaba")
        require(
            data.service.nunique() == 1 and data.service.iloc[0] in meta["apps"],
            "Cần đúng một mã ứng dụng có mô hình đã lưu.",
        )
    data = data[ai.COLS]
    st.caption(f"Ứng dụng · {data.service.iloc[0]} · Cửa sổ {window_ms / 1000:g} giây")
    with st.expander("Dữ liệu đầu vào"):
        st.dataframe(data.head(200), hide_index=True, width="stretch", height=205)
        download("Tải dữ liệu đầu vào CSV", data, "Alibaba_IF.csv")
    return (meta["sha256"], data_key), partial(alibaba_analysis, data, meta)
