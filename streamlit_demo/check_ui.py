"""Smoke-test dashboard, incident modes, Multi-hop and persisted Alibaba UI."""
from pathlib import Path
from streamlit.testing.v1 import AppTest


def assert_dashboard(app):
    assert not app.exception, [x.message for x in app.exception]
    assert not app.error, [x.value for x in app.error]
    titles=[x.value for x in app.subheader]
    assert "RCA Graph Dashboard" in titles
    assert "Explainable RCA" in titles
    assert any("So sánh khoanh vùng V1 và V2" in x for x in titles)
    assert len(app.get("graphviz_chart")) == 1


def select(app, label, val):
    next(x for x in app.selectbox if x.label==label).set_value(val).run()
    assert_dashboard(app)


def main():
    app=AppTest.from_file(str(Path(__file__).resolve().parent/"app.py"),default_timeout=90).run()
    assert_dashboard(app)
    select(app,"Phương pháp RCA","multihop")
    next(x for x in app.radio if x.label=="Chế độ RCA").set_value("first_alert").run()
    assert_dashboard(app)
    assert any("Không dùng các cửa sổ tương lai" in x.value for x in app.info)
    next(x for x in app.radio if x.label=="Chế độ RCA").set_value("full_test").run()
    assert_dashboard(app)
    assert any("Toàn bộ test có thể chứa nhiều sự cố" in x.value for x in app.warning)
    print("PASS RCAEval UI: graph, explainability, multi-hop, first-alert, full test")
    next(r for r in app.radio if r.label=="Nguồn dữ liệu").set_value("Alibaba · Mô hình đã lưu").run()
    app.button(key="ali_predict").click().run()
    assert_dashboard(app)
    select(app,"Phương pháp RCA","multihop")
    next(x for x in app.radio if x.label=="Chế độ RCA").set_value("first_alert").run()
    assert_dashboard(app)
    print("PASS Alibaba saved-model UI: graph, explainability, multi-hop, first-alert")


if __name__=="__main__":
    main()
