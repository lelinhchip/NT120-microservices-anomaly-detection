"""Exercise dashboard pages, shared analysis and RCA controls using AppTest."""
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import data_session
from engine import METHODS

APP = Path(__file__).resolve().with_name("app.py")
SAMPLE = "Dữ liệu mẫu RCAEval"
UPLOAD = "Tải tệp CSV hoặc Parquet"
ALIBABA = "Alibaba · Mô hình đã lưu"


def assert_clean(app):
    assert not app.exception, [item.message for item in app.exception]
    assert not app.error, [item.value for item in app.error]


def page(app, name):
    app.radio(key="page").set_value(name).run()
    assert_clean(app)


def select(app, label, value):
    next(widget for widget in app.selectbox if widget.label == label).set_value(value).run()
    assert_clean(app)


def assert_rca(app):
    assert_clean(app)
    titles = [item.value for item in app.subheader]
    assert "Call Graph Dashboard" in titles
    assert "Top-3 ứng viên" in titles
    assert "Explainable RCA" in titles
    assert len(app.get("plotly_chart")) >= 2
    assert len(app.get("download_button")) >= 3


def main():
    with (
        patch.object(data_session, "analyze", wraps=data_session.analyze) as detect,
        patch.object(data_session.ai, "score", wraps=data_session.ai.score) as alibaba_score,
        patch.object(data_session.ai.IsolationForest, "fit", autospec=True,
                     side_effect=data_session.ai.IsolationForest.fit) as fit,
    ):
        app = AppTest.from_file(str(APP), default_timeout=90).run()
        assert_clean(app)
        assert detect.call_count == 1
        analysis = app.session_state["analyses"][SAMPLE][1]
        assert [sum(analysis.outputs[d]["score"].is_anomaly) for d in METHODS] == [24, 38]

        page(app, "Anomaly Detection")
        assert len(app.get("plotly_chart")) == 1
        select(app, "Detector đang quan sát", "Median/MAD")
        page(app, "Root Cause Analysis")
        assert_rca(app)
        incident = analysis.episodes["Median/MAD"].iloc[-1]
        select(app, "Incident", incident.incident_id)
        for method in ("baseline", "graph", "v2_combined", "multihop"):
            select(app, "Phương pháp RCA", method)
        select(app, "Chế độ RCA", "first_alert")
        result = analysis.intervals["Median/MAD"][1]
        assert (result.start, result.end) == (incident.start_time, incident.start_time + 5000)
        select(app, "Chế độ RCA", "full_test")
        assert any("Toàn bộ test có thể chứa nhiều sự cố" in item.value for item in app.warning)
        select(app, "Detector đang quan sát", "Isolation Forest")

        page(app, "Evaluation")
        select(app, "Giao thức RCAEval", "first")
        for group in ("Failure Analysis", "Ablation Study", "Alibaba · Multi-hop"):
            app.radio(key="evaluation_group").set_value(group).run()
            assert_clean(app)
            assert len(app.get("plotly_chart")) >= 1
        page(app, "Overview")
        page(app, "Root Cause Analysis")
        assert app.selectbox(key="rca_method").value == "multihop"
        assert app.selectbox(key="rca_mode").value == "full_test"
        assert detect.call_count == 1
        print("PASS RCAEval: both detectors, four views, RCA modes, methods, exports and no repeated fitting")

        app.radio(key="source").set_value(UPLOAD).run()
        assert_clean(app)
        assert app.button(key="run_analysis").proto.disabled
        assert any("Tải dữ liệu CSV hoặc Parquet" in item.value for item in app.info)
        print("PASS Upload: initial state with no input")

        fit.reset_mock()
        fit.side_effect = AssertionError("Unexpected training in saved Alibaba mode")
        app.radio(key="source").set_value(ALIBABA).run()
        app.button(key="run_analysis").click().run()
        assert_rca(app)
        select(app, "Phương pháp RCA", "multihop")
        select(app, "Chế độ RCA", "first_alert")
        page(app, "Anomaly Detection")
        page(app, "Overview")
        page(app, "Root Cause Analysis")
        assert_rca(app)
        saved = app.session_state["analyses"][ALIBABA][1]
        assert len(saved.observed) == 67
        assert int(saved.outputs["Isolation Forest"]["score"].is_anomaly.sum()) == 9
        assert alibaba_score.call_count == 1
        assert detect.call_count == 1
        fit.assert_not_called()
        print("PASS Alibaba: saved model, all dashboard routes, nine alerts and no refit/rescore")


if __name__ == "__main__":
    main()
