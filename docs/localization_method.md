# Khoanh vùng microservice nghi vấn — TV3

## Phạm vi
Notebook `notebooks/03_root_cause_localization.ipynb` sử dụng điểm Median/MAD và Isolation Forest trên ba ứng dụng Alibaba: S_112291435, S_119467097, S_32048416. Đã có kết quả validation và test; alpha=0.6, seed=42, cửa sổ 60 giây.

## Đầu vào
Lấy từ nhánh `feature/anomaly-detection`, thư mục `results/full_dataset_detection/`:
- tv3_mad_validation.parquet, tv3_if_validation.parquet
- tv3_mad_test.parquet, tv3_if_test.parquet
- call_graph.parquet, experiment_config.json

Không cần tải lại shard gốc. Hai CSV advanced_* là đầu vào giả lập v1, được giữ cho lịch sử.

## Chạy trên Kaggle
1. Import notebook; gắn dataset chứa sáu file trên. Accelerator=None.
2. Trong cell cấu hình, chọn APP_SCOPE và RUN_SPLIT="validation", rồi Run All.
3. Chạy lần lượt S_112291435, S_119467097, S_32048416 trong cùng session. Cell cuối tự gom ZIP khi đủ ba ứng dụng.
4. Giữ phương pháp cố định, đổi RUN_SPLIT="test" và chạy lại ba ứng dụng.
5. Tải ZIP trước khi kết thúc session; CSV tổng hợp được tạo riêng cho từng split.

## Chạy cục bộ
Cài `python -m pip install -r requirements-tv3.txt`, mở notebook trong Jupyter hoặc VS Code. Đặt TV3_INPUT_DIR trỏ đến thư mục chứa sáu file và TV3_OUTPUT_DIR đến nơi lưu kết quả. Nếu nhiều bản file trùng tên tồn tại, cần chỉ rõ TV3_INPUT_DIR.

## Script xếp hạng độc lập
`src/localization/ranking.py` chứa các hàm tách từ notebook; chạy qua
`python scripts/rank_root_causes.py --help`. Script nhận điểm của một detector,
graph train và tùy chọn bảng khoảng thời gian; xuất baseline, graph và Top-3.
Xem [schema, lệnh CMD và kiểm tra đối chiếu](localization_script.md).
Công thức, tập ứng viên, xử lý đồng điểm và giải thích giữ như bản đã chạy.

## Phương pháp
Gộp cửa sổ cảnh báo liên tiếp thành các khoảng. Lấy max điểm theo cạnh trong mỗi khoảng rồi chuẩn hóa min-max. Baseline A(v) lấy max điểm cạnh vào, nếu không có thì dùng cạnh ra. Trường hợp mọi điểm cạnh bằng nhau được gán 0; đồng điểm phân xử theo ID.

Thành phần graph chỉ dùng cạnh có điểm trong khoảng và thuộc graph tham chiếu từ train; giữ cùng ứng viên với baseline. Với I/O là max điểm cạnh vào/ra và U(v)=max min(A(u),s(u,v)) trên caller u khác v:
- P(v)=0.5*max(I(v)-O(v),0)+0.5*U(v)
- R(v)=0.6*A(v)+0.4*P(v)

Đây là heuristic hỗ trợ điều tra. Đóng góp graph bằng 0 không khẳng định dịch vụ bình thường. Cạnh/cửa sổ thiếu dữ liệu không được điền thành bình thường.

## Kết quả và demo
- [Kết quả chi tiết](TV3_RESULTS.md)
- [Validation](../results/root_cause_localization/validation/all_apps_summary.csv)
- [Test](../results/root_cause_localization/test/all_apps_summary.csv)
- [Tất cả lượt chạy](../results/root_cause_localization/all_splits_summary.csv)

Demo S_119467097/test: Isolation Forest dùng DET_00141; baseline ưu tiên MS_72770, graph ưu tiên MS_37691. Xem demo_top3.csv, incident_timeline.png và incident_graph.png trong thư mục detector tương ứng. Khoảng demo trùng thời gian với Median/MAD DET_00410 và có 10 phút ngữ cảnh trước/sau.

## Giới hạn
Dữ liệu Alibaba chưa có nhãn nguyên nhân độc lập nên không báo cáo Top-1/Top-3 Accuracy hoặc MRR cho Alibaba. Đổi Top-1 chỉ là thay đổi thứ hạng. Đơn vị latency Alibaba hiện ghi đơn vị gốc, cần xác minh với TV1.

## Thí nghiệm bổ sung RCAEval có nhãn
Đã hoàn tất 10 case validation và 20 case test trên tập con RE2-OB, lỗi CPU/delay. Dùng normal trước sự cố để fit/calibrate riêng từng case; chấm trên 180 giây đầu của khoảng sự cố biết trước. Một case test thiếu đủ thời gian quan sát không xuất hạng và vẫn được tính 0.

Xem [notebook RCAEval](../notebooks/04_rcaeval_localization_evaluation.ipynb), [hướng dẫn tái lập và kết quả gốc](../results/rcaeval/README.md), [báo cáo có nhãn](RCAEval_RESULTS.md). Giao thức RCAEval dùng cửa sổ 5 giây và có khác biệt với pipeline Alibaba ở trên; chỉ số được báo cáo riêng.

Kết quả `results/tv3/` cũ là dữ liệu giả lập v1 và được giữ làm lịch sử.

## Bổ sung RCA V2 (thí nghiệm, không thay thế V1)

Các thuật toán V1 và kết quả trên vẫn giữ nguyên; xem [kế hoạch/thiết kế V2](TV3_DEVELOPMENT_PLAN.md) và [kết quả V2](TV3_V2_RESULTS.md). So sánh theo cùng detector, interval và candidate universe: temporal persistence (V2a), coverage-aware graph (V2b), kết hợp (V2c). Khi dùng script hiện có, thêm `--include-v2` để xuất cả năm phương pháp, không thêm cờ thì hành vi V1 không đổi. Các interval cung cấp thủ công phải có biên căn theo `--window-ms` để V1/V2 dùng cùng các cửa sổ. Độ phủ phản ánh mức quan sát, không phải xác suất đúng.
