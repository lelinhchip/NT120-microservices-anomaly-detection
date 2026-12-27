"""Formatting and shared presentation components."""
from html import escape

import streamlit as st

from src.localization.graph_display import STATUS_LABELS
from src.localization.incidents import explanation

RANK_COLORS = {1: "#c53936", 2: "#c76b19", 3: "#a37d0b"}


def number(value):
    return f"{value:,}".replace(",", ".")


def decimal(value, digits=3):
    return f"{value:.{digits}f}".replace(".", ",")


def csv_bytes(frame):
    data = frame.copy()
    for column in data.select_dtypes(include=["object", "string", "category"]):
        data[column] = data[column].map(
            lambda value: "'" + value
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
            else value
        )
    return data.to_csv(index=False).encode("utf-8-sig")


def download(label, frame, filename):
    st.download_button(
        label, csv_bytes(frame), filename, "text/csv",
        key=filename, width="stretch", on_click="ignore",
    )


def rank_cards(rows, *, result, method):
    if rows.empty:
        st.info("Chưa có ứng viên RCA trong khoảng đã chọn.")
        return
    cards = []
    for row in rows.head(3).itertuples(index=False):
        evidence = explanation(result, method, row.service_id)
        reason = (
            f"{evidence['incoming_alerts']} cảnh báo vào · {evidence['outgoing_alerts']} cảnh báo ra"
            f"  |  Cục bộ {decimal(evidence['local_contribution'])}"
        )
        if method != "baseline":
            reason += f" · Graph {decimal(evidence['graph_contribution'])}"
        color = RANK_COLORS[row.rank]
        width = max(0, min(100, 100 * row.score))
        cards.append(
            f'<section class="candidate" style="--rank-color:{color}">'
            f'<div class="candidate-title"><span>#{row.rank}</span>'
            f'<strong>{escape(str(row.service_id))}</strong>'
            f'<span>{decimal(row.score)}</span></div>'
            f'<div class="score-track"><span style="width:{width:.2f}%"></span></div>'
            f'<small>{escape(reason)}</small></section>'
        )
    st.html(''.join(cards))


def edge_table(edges):
    return edges.assign(status=edges.status.map(STATUS_LABELS))
