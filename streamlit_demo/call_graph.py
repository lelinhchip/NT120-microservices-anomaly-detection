"""Interactive Plotly rendering of the selected RCA evidence graph."""
from collections import defaultdict
from html import escape
from math import pi

import networkx as nx
import numpy as np
import plotly.graph_objects as go

from components import RANK_COLORS, decimal
from src.localization.graph_display import STATUS_LABELS

EDGE_COLORS = {
    "alert": "#c53936",
    "scored_no_alert": "#718197",
    "observed_unscored": "#9ba8b8",
    "not_observed": "#b9c3d0",
}
SERVICE_COLOR = "#3e6daa"


def edge_points(graph, positions, caller, callee):
    start, end = positions[caller], positions[callee]
    if caller == callee:
        angles = np.linspace(-pi / 2, 3 * pi / 2, 20)
        return start + .12 * np.column_stack((np.sin(angles), 1 + np.cos(angles)))
    t = np.linspace(.05, .95, 18)
    direction = end - start
    points = start + t[:, None] * direction
    if graph.has_edge(callee, caller):
        points += (.65 * t * (1 - t))[:, None] * np.array([-direction[1], direction[0]])
    return points


def plot_call_graph(edges, ranks, *, focus, support_path):
    top = ranks.head(3).set_index("service_id").to_dict("index")
    graph = nx.DiGraph()
    graph.add_nodes_from(sorted(set(edges.caller) | set(edges.callee) | set(top) | ({focus} if focus else set())))
    graph.add_edges_from(edges[["caller", "callee"]].itertuples(index=False, name=None))
    positions = (nx.spring_layout(graph, seed=19, iterations=85, weight=None)
                 if len(graph) <= 140 else nx.circular_layout(graph))
    path_edges = set(zip(support_path, support_path[1:]))
    lines = defaultdict(lambda: ([], []))
    arrows = defaultdict(lambda: ([], []))
    hover_x, hover_y, hover_labels = [], [], []

    for edge in edges.itertuples(index=False):
        caller, callee = edge.caller, edge.callee
        points = edge_points(graph, positions, caller, callee)
        on_path = (caller, callee) in path_edges
        style = "dot" if not edge.in_train else "dash" if not edge.scored_windows else "solid"
        color = EDGE_COLORS[edge.status]
        key = (color, style, 3.9 if on_path else 2.4 if edge.alert_windows else 1.3)
        for target, segment in ((lines[key], points), (arrows[color], points[-6:-4])):
            target[0].extend([*segment[:, 0], None])
            target[1].extend([*segment[:, 1], None])
        hover_x.append(points[len(points) // 2, 0])
        hover_y.append(points[len(points) // 2, 1])
        notes = "<br>Cạnh ngoài graph tham chiếu" if not edge.in_train else ""
        if on_path:
            notes += "<br>Đường hỗ trợ Multi-hop"
        hover_labels.append(
            f"{escape(caller)} → {escape(callee)}<br>{STATUS_LABELS[edge.status]}"
            f"<br>{edge.alert_windows} cảnh báo · {edge.scored_windows} đã chấm"
            f" · {edge.observed_windows} quan sát{notes}"
        )

    fig = go.Figure()
    for (color, dash, width), (x, y) in sorted(lines.items(), key=lambda item: item[0][2]):
        fig.add_trace(go.Scatter(
            x=x, y=y, mode="lines", line=dict(color=color, dash=dash, width=width),
            hoverinfo="skip", showlegend=False,
        ))
    for color, (x, y) in arrows.items():
        fig.add_trace(go.Scatter(
            x=x, y=y, mode="markers", hoverinfo="skip", showlegend=False,
            marker=dict(
                color=color, symbol="arrow", size=[0, 9, 0] * (len(x) // 3), angleref="previous",
            ),
        ))
    fig.add_trace(go.Scatter(
        x=hover_x, y=hover_y, mode="markers", marker=dict(color="rgba(100,117,138,0.02)", size=18),
        text=hover_labels, hovertemplate="%{text}<extra></extra>", showlegend=False,
    ))

    names = list(graph)
    colors, text, details = [], [], []
    for name in names:
        row = top.get(name)
        label = escape(name if len(name) <= 26 else name[:25] + "…")
        if row:
            rank = int(row["rank"])
            colors.append(RANK_COLORS[rank])
            text.append(f"<b>#{rank} {label}</b>")
            details.append(f"{escape(name)}<br>Hạng {rank} · Điểm RCA {decimal(row['score'])}")
        else:
            colors.append(SERVICE_COLOR)
            text.append(label if len(graph) <= 35 or name == focus else "")
            details.append(escape(name))
    fig.add_trace(go.Scatter(
        x=[positions[name][0] for name in names], y=[positions[name][1] for name in names],
        mode="markers+text", text=text, textposition="top center",
        textfont=dict(size=12, color="#20354f"),
        customdata=details, hovertemplate="%{customdata}<extra></extra>",
        marker=dict(
            opacity=1, color=colors, size=[26 if name in top else 16 for name in names],
            line=dict(color="#fff", width=[3 if name == focus else 1.5 for name in names]),
        ),
        showlegend=False,
    ))
    fig.update_layout(
        height=350, margin=dict(l=12, r=12, t=16, b=12),
        paper_bgcolor="white", plot_bgcolor="#f3f7fc", dragmode="pan",
        xaxis=dict(visible=False, range=[-1.3, 1.3]),
        yaxis=dict(visible=False, range=[-1.22, 1.25]),
        hoverlabel=dict(bgcolor="#142b48", font_color="#fff", font_size=12),
    )
    return fig
