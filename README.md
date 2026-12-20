# Phát hiện bất thường độ trễ và khoanh vùng microservice nghi vấn

Đồ án NT120: phân tích dữ liệu lời gọi, phát hiện bất thường và xếp hạng Top-3 microservice cần kiểm tra.

## Trạng thái
TV3 đã tích hợp dữ liệu Alibaba của TV2, chạy Median/MAD và Isolation Forest cho ba ứng dụng trên validation/test, so sánh baseline và heuristic có graph, và xuất demo latency/graph. Dữ liệu Alibaba chưa có nhãn nguyên nhân độc lập. Đã bổ sung thí nghiệm RCAEval có nhãn: 10 case validation và 20 case test, báo cáo Top-1/Top-3/MRR riêng; không gán độ chính xác này cho Alibaba.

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
