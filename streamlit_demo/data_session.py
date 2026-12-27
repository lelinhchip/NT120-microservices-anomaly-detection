"""Adapt the existing detector pipelines to a shared dashboard session."""
from dataclasses import dataclass, field
from time import perf_counter

import pandas as pd
import streamlit as st

import alibaba_if as ai
from engine import METHODS, T, analyze, prepare
from src.localization.incidents import analyze_interval, discover


@dataclass
class Analysis:
    dataset: str
    scope: str
    observed: pd.DataFrame
    frame: pd.DataFrame
    window_ms: int
    origin: int
    outputs: dict
    quality: pd.DataFrame | None = None
    case: str | None = None
    episodes: dict = field(init=False)
    intervals: dict = field(default_factory=dict, init=False)
    controls: dict = field(default_factory=dict, init=False)

    def __post_init__(self):
        self.episodes = {
            detector: discover(output["score"], self.window_ms)
            for detector, output in self.outputs.items()
        }

    @property
    def bounds(self):
        return int(self.observed[T].min()), int(self.observed[T].max()) + self.window_ms

    def interval(self, detector, incident, start, end, mode):
        key = (incident, start, end, mode)
        cached = self.intervals.get(detector)
        if cached is None or cached[0] != key:
            output = self.outputs[detector]
            result = analyze_interval(
                output["score"], self.observed, output["topology"],
                self.window_ms, incident, start, end, mode,
            )
            self.intervals[detector] = (key, result)
        return self.intervals[detector][1]


def latency_analysis(data, history, *, pct, byphase, eps, window_ms, dataset, scope, case, origin):
    frame = prepare(data, history, pct, byphase)
    outputs, quality = analyze(frame, eps, window_ms=window_ms)
    observed = frame.loc[frame.phase.eq("test")]
    return Analysis(
        dataset, scope, observed, frame, window_ms,
        int(observed[T].min()) if origin is None else origin,
        outputs, quality, case,
    )


def alibaba_analysis(data, meta):
    bundle = ai.load_bundle(meta)
    scope = str(data.service.iloc[0])
    output = {
        "score": ai.score(bundle, data),
        "threshold": float(meta["threshold"]),
        "topology": set(bundle["topology"][scope]),
    }
    return Analysis(
        "Alibaba · Isolation Forest đã lưu", scope, data, data,
        int(meta["window_ms"]), int(data[T].min()), {METHODS[1]: output},
    )


def resolve_analysis(source, signature, *, run, automatic, message, compute):
    """Keep at most one analysis per source in the current browser session."""
    analyses = st.session_state.setdefault("analyses", {})
    cached = analyses.get(source)
    if run or (automatic and (cached is None or cached[0] != signature)):
        with st.spinner(message):
            start = perf_counter()
            analysis = compute()
            cached = (signature, analysis, perf_counter() - start)
        analyses[source] = cached
    if cached is None or cached[0] != signature:
        st.info("Dữ liệu sẵn sàng. Nhấn Chạy phân tích để tính điểm.")
        return None
    st.success(f"Phân tích đã sẵn sàng · {cached[2]:.2f} giây")
    return cached[1]
