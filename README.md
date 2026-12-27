# Phát hiện bất thường độ trễ và khoanh vùng microservice nghi vấn

Đồ án NT120: phân tích dữ liệu lời gọi, phát hiện bất thường và xếp hạng Top-3 microservice cần kiểm tra.

## Trạng thái
TV3 đã tích hợp dữ liệu Alibaba của TV2, chạy Median/MAD và Isolation Forest cho ba ứng dụng trên validation/test, so sánh baseline và heuristic có graph, và xuất demo latency/graph. Dữ liệu Alibaba chưa có nhãn nguyên nhân độc lập. Đã bổ sung thí nghiệm RCAEval có nhãn: 10 case validation và 20 case test, báo cáo Top-1/Top-3/MRR riêng; không gán độ chính xác này cho Alibaba.

## RCA V2 — Phần mở rộng của TV3

Giữ nguyên RCA V1 và mô hình detector TV2. Bổ sung phân tích lỗi, ablation alpha/thành phần graph, ba biến thể RCA V2 (temporal, coverage, kết hợp), đánh giá end-to-end và so sánh V1/V2 trong demo. Xem [thiết kế và phân công](docs/TV3_DEVELOPMENT_PLAN.md) và [kết quả, lệnh chạy và giới hạn](docs/TV3_V2_RESULTS.md). V2 là phương pháp thử nghiệm: kết quả từ RCAEval test đã xem chỉ mang tính mô tả; Alibaba chưa có nhãn root-cause độc lập. Không coi điểm xếp hạng là xác suất.

## RCA Dashboard + Multi-hop — Phần mở rộng TV3

- Tự tách các chuỗi cửa sổ cảnh báo liên tiếp của từng detector; chọn incident hồi cứu hoặc dự đoán tại cửa sổ cảnh báo đầu tiên.
- Graph dùng topology train-only và dữ liệu khoảng được chọn, làm nổi Top-3, trạng thái từng cạnh, độ phủ và đường Multi-hop.
- Explainable RCA hiển thị điểm A/P, đóng góp vào R, cảnh báo vào/ra, bằng chứng cạnh; giữ V1 mặc định, V2/Multi-hop để so sánh.
- [Notebook 09](notebooks/09_multihop_rca.ipynb), [thiết kế, đánh giá và cách chạy](docs/TV3_DASHBOARD_MULTIHOP.md).
- Xuất ranking, incident và bằng chứng cạnh với khoảng thời gian cụ thể. Không huấn luyện thêm detector để sử dụng Multi-hop.

## Chạy demo Streamlit

Nhánh `feature/root-cause-localization` đã có mô hình Isolation Forest cho 165 cạnh của ba ứng dụng Alibaba, mẫu test 180 giây và ba ca RCAEval. Demo chạy trên CPU. Lần đầu, mở PowerShell tại thư mục gốc repo trên Windows với Python 3.10.

```powershell
py -3.10 -m venv streamlit_demo\.venv
.\streamlit_demo\.venv\Scripts\python.exe -m pip install -r streamlit_demo\requirements.txt
.\streamlit_demo\RUN.cmd
```

Những lần sau chỉ cần mở `streamlit_demo\RUN.cmd`. Trên Minato có thể dùng ngay môi trường đã cài sẵn. Nếu trình duyệt chưa tự mở, truy cập [Streamlit trên máy đang chạy](http://127.0.0.1:8512/).

1. **Alibaba** — Chọn **Alibaba · Mô hình đã lưu** → **Mẫu test 180 giây** → **Nạp mô hình và chấm điểm** — Với `S_119467097`, kiểm tra 67 dòng, 9 cảnh báo; chọn **Toàn bộ test · đối chiếu cũ** để tái lập Top-1 chuyển từ `MS_72770` sang `MS_37691` khi dùng đồ thị. Mẫu này chưa có nhãn nguyên nhân độc lập.
2. **Thử tải tệp** — Trong cùng chế độ, chọn **Tải dữ liệu Alibaba mới** và đưa [Alibaba_IF_180s.csv](streamlit_demo/examples/Alibaba_IF_180s.csv) vào. Tệp chỉ chứa dữ liệu đầu vào của cùng khoảng test. Kết quả phải trùng bước 1.
3. **RCAEval** — Chọn **Dữ liệu mẫu** → `RCA_0006`. Xem 24 cảnh báo Median/MAD và 38 cảnh báo Isolation Forest, rồi bật đối chiếu nhãn thật. Ứng dụng huấn luyện riêng theo dữ liệu trước sự cố của ca này.

Xem [hướng dẫn đầy đủ](streamlit_demo/README.md) để chạy trên macOS/Linux, kiểm thử hoặc huấn luyện lại. Chỉ dùng tệp `.joblib` từ nguồn tin cậy.

## Đánh giá RCAEval có nhãn
- [Notebook RCAEval batch](notebooks/04_rcaeval_localization_evaluation.ipynb)
- [Báo cáo giao thức, kết quả và giới hạn](docs/RCAEval_RESULTS.md)
- [ZIP gốc, CSV tổng hợp và hướng dẫn tái lập](results/rcaeval/README.md)

Trên 20 case test, Median/MAD + graph đạt Top-1/Top-3/MRR là 40%/55%/0.545; IF + graph đạt 35%/55%/0.505. Một case thiếu đủ thời gian quan sát vẫn được tính 0 trong mẫu số. Chạy notebook bằng CPU và bật Internet.

## Bắt đầu với dữ liệu Alibaba
- [Mô tả bài toán](docs/problem_statement.md)
- [Phương pháp và hướng dẫn chạy TV3](docs/localization_method.md)
- [Script xếp hạng độc lập và kiểm tra tương đương](docs/localization_script.md)
- [Kết quả TV3 và giới hạn](docs/TV3_RESULTS.md)
- [Notebook TV3](notebooks/03_root_cause_localization.ipynb)
- [Bảng tổng hợp validation/test](results/root_cause_localization/all_splits_summary.csv)

Cài thư viện cục bộ bằng `python -m pip install -r requirements-tv3.txt`; hoặc import notebook vào Kaggle và chạy bằng CPU.

Đầu vào TV3 gồm bốn file tv3_*_validation/test.parquet, call_graph.parquet và experiment_config.json ở `results/full_dataset_detection/` trên nhánh [feature/anomaly-detection](https://github.com/lelinhchip/NT120-microservices-anomaly-detection/tree/feature/anomaly-detection/results/full_dataset_detection). Trên Kaggle gắn dataset chứa sáu file; cục bộ có thể đặt TV3_INPUT_DIR trỏ đến thư mục đó.

## Kết quả được lưu
Kết quả Alibaba nằm ở `results/root_cause_localization/{validation,test}/<APP_SCOPE>/`. Mỗi ứng dụng có Top-3, khoảng phát hiện, thông tin chạy và dữ liệu/hình demo cho từng detector. ZIP và bảng ranking đầy đủ được tái tạo từ notebook.

`results/tv3/` và các CSV advanced_* là thí nghiệm giả lập v1 trước đây.
