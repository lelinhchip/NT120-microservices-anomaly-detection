"""Smoke-test both Streamlit V2 comparison screens with bundled data."""
from pathlib import Path
from streamlit.testing.v1 import AppTest


def assert_comparison(app):
    assert not app.exception, [x.message for x in app.exception]
    assert not app.error, [x.value for x in app.error]
    assert any('So sánh khoanh vùng V1 và V2' in x.value for x in app.subheader)


def main():
    app = AppTest.from_file(str(Path(__file__).resolve().parent/'app.py'), default_timeout=60).run()
    assert_comparison(app)
    print('PASS RCAEval UI comparison')
    next(r for r in app.radio if r.label == 'Nguồn dữ liệu').set_value('Alibaba · Mô hình đã lưu').run()
    app.button(key='ali_predict').click().run()
    assert_comparison(app)
    print('PASS saved Alibaba UI comparison')


if __name__ == '__main__':
    main()
