"""Pure graph presentation helpers: display filtering and safe DOT."""
import json
import pandas as pd
import networkx as nx

STATUS_LABELS = {
    "alert":"Có cảnh báo",
    "scored_no_alert":"Có điểm, không cảnh báo",
    "observed_unscored":"Có dữ liệu, chưa chấm điểm",
    "not_observed":"Không quan sát được trong khoảng",
}
STATUS_COLORS = {
    "alert":"#d14936", "scored_no_alert":"#71869a",
    "observed_unscored":"#b67b21", "not_observed":"#a2a8b0"
}
NODE_COLORS = {1:"#b53727",2:"#b86815",3:"#23659b"}


def select_graph_edges(edges, candidates, focus=None, hops=2, max_edges=30, support_path=()):
    """Limit display only; never truncate the graph used by the ranker."""
    seeds = list(dict.fromkeys([*candidates, *([focus] if focus else [])]))
    g = nx.Graph()
    g.add_edges_from(edges[["caller","callee"]].itertuples(index=False,name=None))
    nodes = set(seeds)
    for seed in seeds:
        if seed in g:
            nodes.update(nx.single_source_shortest_path_length(g,seed,cutoff=hops))
    x = edges.loc[edges.caller.isin(nodes)&edges.callee.isin(nodes)].copy() if seeds else edges.copy()
    path_edges = set(zip(support_path,support_path[1:]))
    # Guarantee inclusion of the chosen support path, then prioritize direct
    # neighbors of Top-3 and alerting edges. Stable ordering on ties.
    x = pd.concat([x,edges.loc[[p in path_edges for p in edges[["caller","callee"]].itertuples(index=False,name=None)]]]).drop_duplicates(["caller","callee"])
    x["_path"] = [p in path_edges for p in x[["caller","callee"]].itertuples(index=False,name=None)]
    x["_focus"] = x.caller.eq(focus)|x.callee.eq(focus)
    x["_candidate"] = x.caller.isin(candidates)|x.callee.isin(candidates)
    x["_alert"] = x.alert_windows.gt(0)
    x = x.sort_values(["_path","_focus","_candidate","_alert","alert_windows","evidence","caller","callee"],
                      ascending=[False,False,False,False,False,False,True,True])
    return x.head(max_edges).drop(columns=["_path","_focus","_candidate","_alert"]),len(x)


def _quote(s):
    # IDs are synthetic; user names occur only inside escaped DOT strings.
    return json.dumps(str(s),ensure_ascii=False)


def graph_dot(edges, ranks, *, focus=None, support_path=()):
    top = ranks.head(3).set_index("service_id").to_dict("index") if not ranks.empty else {}
    names = sorted(set(edges.caller)|set(edges.callee)|set(top)|({focus} if focus else set()))
    ids = {name:f"n{i}" for i,name in enumerate(names)}
    path_edges = set(zip(support_path,support_path[1:]))
    lines = ['digraph calls {', 'rankdir=LR; graph [bgcolor="transparent",nodesep=.36,ranksep=.65];',
             'node [shape=box,style="rounded,filled",fontname="Arial",fontsize=11,color="#9cb1bf",fillcolor="#e9f0f5",fontcolor="#20374a"];',
             'edge [fontname="Arial",fontsize=9,arrowsize=.7];']
    for name in names:
        r = top.get(name)
        color = NODE_COLORS[int(r["rank"])] if r else "#e9f0f5"
        label = f"#{int(r['rank'])} {name}\nR={r['score']:.3f}" if r else name
        lines.append(f'{ids[name]} [label={_quote(label)},fillcolor="{color}",fontcolor="{"white" if r else "#20374a"}",penwidth={3 if name==focus else 1}];')
    for r in edges.itertuples(index=False):
        color = STATUS_COLORS[r.status]
        style = "dashed" if not r.scored_windows else ("dotted" if not r.in_train else "solid")
        on_path = (r.caller,r.callee) in path_edges
        label = f"{r.alert_windows}/{r.scored_windows} cảnh báo" if r.scored_windows else ("chưa chấm" if r.observed_windows else "không thấy")
        if r.in_train and r.scored_windows and r.scored_windows < r.expected_windows:
            label += f" · {r.scored_windows}/{int(r.expected_windows)} slot"
        if not r.in_train:
            label += " · cạnh mới"
        if on_path:
            label += " · path"
        lines.append(f'{ids[r.caller]} -> {ids[r.callee]} [label={_quote(label)},color="{color}",fontcolor="{color}",style={style},penwidth={3.5 if on_path else (2.5 if r.alert_windows else 1)}];')
    return "\n".join(lines+["}"])
