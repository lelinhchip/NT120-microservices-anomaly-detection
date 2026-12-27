"""Compare rankings within the selected RCA interval."""
import pandas as pd
import streamlit as st

from engine import truth

METHOD_LABELS = {
    "baseline": "Baseline",
    "graph": "Graph V1",
    "v2_combined": "Graph V2c",
    "multihop": "Multi-hop",
    "v2_temporal": "V2a · Độ bền",
    "v2_coverage": "V2b · Độ phủ",
}
MAIN_METHODS = ["baseline", "graph", "v2_combined", "multihop"]


def comparison_table(ranks):
    parts = [
        ranks[method].set_index("service_id")["rank"].rename(label)
        for method, label in METHOD_LABELS.items() if not ranks[method].empty
    ]
    if not parts:
        return pd.DataFrame()
    table = pd.concat(parts, axis=1)
    if {"Graph V1", "Graph V2c"} <= set(table):
        table["Thay đổi hạng (V1 − V2c)"] = table["Graph V1"] - table["Graph V2c"]
    order = "Graph V2c" if "Graph V2c" in table else table.columns[0]
    return table.sort_values(order, kind="stable").reset_index()


def show_comparison(ranks, *, case, method):
    if case and st.checkbox("Đối chiếu nhãn thật của ca mẫu", key=f"truth_{case}"):
        service = truth(case)
        result = ranks[method].loc[ranks[method].service_id.eq(service), "rank"]
        rank = f"Hạng {int(result.iloc[0])} trong {METHOD_LABELS[method]}." if len(result) else "Chưa có hạng trong khoảng đang chọn."
        st.write(f"**Nhãn RCAEval:** {service} · {rank}")
        st.caption("Nhãn thuộc ca mẫu và chỉ dùng để đối chiếu. Mỗi incident được detector tách độc lập.")
        hits = []
        for key, label in METHOD_LABELS.items():
            rows = ranks[key]
            hit = rows.loc[rows.service_id.eq(service), "rank"]
            hits.append({"Phương pháp": label, "Hạng nhãn thật": int(hit.iloc[0]) if len(hit) else None})
        st.dataframe(pd.DataFrame(hits), hide_index=True, width="stretch", height=245)

    table = comparison_table(ranks)
    if not table.empty:
        st.dataframe(table, hide_index=True, width="stretch", height=245)
        st.caption("Các cột cùng detector và khoảng thời gian. Thay đổi dương là được ưu tiên hơn ở Graph V2c.")
