# Kiểm thử RCA Dashboard + Multi-hop

Môi trường Python 3.12 với pinned requirements trong streamlit_demo/requirements.txt (Streamlit 1.50.0, scikit-learn 1.6.1, pandas 2.3.3, numpy 2.1.3, pyarrow 20.0.0, networkx 3.4.2, plotly 6.3.0).

| Kiểm thử | Kết quả |
|---|---|
| python -m unittest discover -s tests | 53/53 PASS (45 cũ, 8 mới) |
| streamlit_demo/check_ui.py | PASS chế độ RCAEval + Alibaba saved model; graph, explainability, Multi-hop, first-alert, full test |
| streamlit_demo/check_demo.py | PASS ba ca RCAEval, điểm/ngưỡng/flag/rank V1 khớp archive; đọc parquet/CSV, history/new, raw test, dữ liệu ổn định, cạnh mới |
| streamlit_demo/check_alibaba.py | PASS sample 67 dòng/9 cảnh báo, không fit lại, rank cũ, cạnh không có mô hình không chấm; phần đối chiếu toàn bộ điểm từ checkpoint không chạy nếu thiếu file graph_latency |
| Notebook 09 | Các code cell chạy tuần tự thành công, đọc kết quả benchmark đã tái lập bằng script; không yêu cầu Kaggle/GPU |
| Known-interval V1/V2 | Rank và score khớp CSV V2 cũ ở 700 dòng validation, 1.330 dòng test; 60/60 kiểm tra V1 case/detector |
| First-alert V1/V2 | 20 dòng metric cũ khớp summary mới (2 split × 2 detector × 5 method) |

Tests mới kiểm tra path đơn/cycle, coverage, chống cạnh ngoài train, trường hợp bonus dương đổi hạng, cùng candidate set, no alert, cửa sổ hoàn chỉnh, tách episode, first-alert không nhìn tương lai, phân biệt missing với scored, export interval, graph DOT. DOT mẫu đã render bằng Graphviz.

Ưu điểm: không cần rerun detector cho Multi-hop evaluation. Giới hạn: UI kiểm tra bằng Streamlit AppTest (không xác nhận phiên bản website Streamlit Cloud đang deploy), full data Alibaba chạy trên điểm đã có, không huấn luyện lại TV2, không xác nhận nhãn causal trên Alibaba.

Alibaba full test: đã chạy cả 3 ứng dụng, cả hai detector trên 251.134 scored rows mỗi detector từ TV2. Khớp 3.961 episode cũ và toàn bộ 59.415 dòng Top-3 V1/V2 so với kết quả lưu sẵn. Multi-hop đổi Top-1 54 episode so với V2c; không có nhãn để xác định thay đổi tốt/xấu. Kiểm thử UI cuối cùng sau khi thêm biểu đồ latency/anomaly trong incident đều PASS.
