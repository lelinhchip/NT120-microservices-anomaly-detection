# Khoanh vùng nguyên nhân (TV3)

## Mục tiêu
Xếp hạng Top-3 dịch vụ nghi vấn từ điểm bất thường của TV2; so sánh phương pháp không đồ thị và có đồ thị trên cùng khoảng sự cố.

## Dữ liệu và cách chạy
- Đầu vào hiện tại: `results/advanced_mad_scores.csv` và `results/advanced_if_scores.csv` (dữ liệu giả lập của TV2, không phải Alibaba).
- Schema: `window_start, caller, callee, anomaly_score, is_anomaly`. Cửa sổ 60 giây, điểm cao hơn là bất thường hơn, cạnh caller → callee.
- Cài Python và các thư viện pandas, numpy, networkx, matplotlib, ipython, jupyter; mở `notebooks/03_root_cause_localization.ipynb` và Run All. Trên Kaggle, thêm dataset chứa hai CSV trên. Có thể đặt biến môi trường `TV3_INPUT_DIR` để chỉ thư mục đầu vào và `TV3_OUTPUT_DIR` để chỉ nơi lưu kết quả.
- Notebook xuất `tv3_tong_hop_results/` và ZIP tương ứng. Kết quả đã kiểm tra được lưu trong `results/tv3/`: hai thư mục detector chứa kết quả Kaggle gốc, `comparison/` chứa bảng tổng hợp tái lập từ hai CSV.

## Phương pháp
1. Gộp các cửa sổ cảnh báo liên tiếp thành khoảng sự cố [start, end).
2. Lấy max anomaly score mỗi cạnh trong khoảng và chuẩn hóa min-max. Nếu mọi điểm bằng nhau thì gán 0.
3. Baseline A(v): max điểm cạnh vào, nếu không có cạnh vào thì dùng max cạnh ra.
4. Graph: I(v), O(v) là max điểm cạnh vào/ra (mặc định 0 khi không có cạnh). S(v) là max của min(A(u), s(u,v)) trên các caller u khác v, mặc định 0. P(v) = 0.5 max(I(v)-O(v),0) + 0.5 S(v). Xếp hạng theo R(v) = alpha A(v) + (1-alpha) P(v), alpha=0.6 khi chưa có nhãn. Đồng điểm sắp theo service_id.
5. Khi có nhãn nguyên nhân độc lập: chọn alpha trên validation theo MRR, đánh giá Top-1, Top-3, MRR trên test; chưa báo cáo các chỉ số này cho dữ liệu hiện tại.

## Kết quả v1
| Detector | Bản ghi | Cảnh báo | Khoảng sự cố | Đổi Top-1 khi có graph |
|---|---:|---:|---:|---:|
| Median/MAD | 1080 | 15 | 5 | 0 |
| Isolation Forest | 1080 | 6 | 2 | 1 |

Khoảng chung 01/02/2026 03:10–03:15 (UTC quy ước): Median/MAD xếp Payment đầu tiên ở cả hai phương pháp; Isolation Forest đổi từ Payment sang Database khi dùng graph. Các bảng xếp hạng và khoảng sự cố đã được đối chiếu với kết quả Kaggle trên toàn bộ 2160 bản ghi.

## Giới hạn và bước tiếp theo
Chưa có nhãn nguyên nhân xác minh; không kết luận graph hay detector nào chính xác hơn. Đồ thị hiện dựng từ cạnh quan sát trong sự cố. Cần tích hợp latency, call graph và phạm vi ứng dụng từ TV1, điểm bất thường trên Alibaba từ TV2; thống nhất nhãn độc lập và kiểm tra lại giả định chuẩn hóa, cửa sổ thời gian, độ phủ graph. Không so sánh trực tiếp độ lớn điểm giữa hai detector.