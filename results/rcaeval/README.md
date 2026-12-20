# RCAEval — kết quả localization có nhãn

Tập con RE2-OB (Online Boutique): năm dịch vụ, lỗi CPU/delay. Có 10 case validation (repetition 1), 20 case test (repetition 2/3); không trùng case. Đây là các lần lặp của cùng cặp dịch vụ–loại lỗi, không phải ứng dụng hoặc loại lỗi mới.

## Tệp kết quả

| Đường dẫn | Nội dung |
| --- | --- |
| `validation/` và `test/` | ZIP gốc và bảy tệp CSV/JSON/TXT xem nhanh được sao chép nguyên byte từ ZIP |
| `validation_test_summary.csv` | Tám dòng kết quả, gồm Top1/Top3/MRR và số case trúng |
| `artifact_manifest.json` | Kích thước, SHA-256 của ZIP/notebook và kết quả kiểm tra bàn giao |

Mỗi ZIP chứa toàn bộ output đã tải từ Kaggle: nhãn, manifest, cấu hình, trạng thái, đặc trưng và điểm Parquet, bảng hạng đầy đủ, Top-3 và chẩn đoán từng case. Trace thô/cache tải từ Hugging Face không nằm trong ZIP. Không cần giải nén để đọc các CSV tổng hợp; chỉ giải nén khi cần kiểm tra từng case. Giữ hai ZIP làm bằng chứng gốc.

## Kết quả test

| Detector | Phương pháp | Top-1 | Top-3 | MRR |
| --- | --- | --- | --- | --- |
| Median/MAD | baseline | 25% | 55% | 0.4617 |
| Median/MAD | graph | 40% | 55% | 0.5450 |
| Isolation Forest | baseline | 25% | 40% | 0.4358 |
| Isolation Forest | graph | 35% | 55% | 0.5050 |

Mẫu số là 20. RCA_0002 thiếu đủ 180 giây quan sát nên không xuất dự đoán và đóng góp 0 ở cả bốn tổ hợp. `status=complete` là hoàn tất xử lý kỹ thuật, không bảo đảm đủ dữ liệu dự đoán. Không loại case này sau khi xem test.

## Chạy lại

1. Import [notebook](../../notebooks/04_rcaeval_localization_evaluation.ipynb) vào Kaggle. Chọn CPU (Accelerator=None), bật Internet; không cần GPU hay gắn dataset Alibaba. Cục bộ có thể cài `python -m pip install -r requirements-tv3.txt` tại gốc repo và thay `WORK_DIR`.
2. Trong cell cấu hình, đặt `HF_REVISION="8b6c06a7a15bcecdbf70b611a13b789c5925dc17"` để dùng đúng dữ liệu của bản bàn giao. Bản notebook nguồn giữ nguyên `HF_REVISION=None` (tự ghim revision lần đầu); mặc định đó có thể lấy revision mới trong một WORK_DIR mới.
3. Giữ `CASE_LIMIT=None`, `BATCH_SPLIT="validation"`, `RESUME=True`, chạy toàn bộ. Giữ phương pháp/tham số cố định, đổi `BATCH_SPLIT="test"` và chạy lại. Tải ZIP của từng lượt trước khi dừng session.
4. Đối chiếu `experiment_config.json` với bản lưu. Môi trường đã chạy: Python 3.13.18, pandas 2.3.3, NumPy 2.1.3, NetworkX 3.7, scikit-learn 1.6.1. `requirements-tv3.txt` là danh sách thư viện dùng chung, không phải lockfile; khác phiên bản có thể làm thay đổi kết quả và dấu vân tay cấu hình.

Mỗi case fit detector từ normal trước sự cố và chọn ngưỡng trên calibration normal. Nhãn nguyên nhân chỉ dùng sau dự đoán; đánh giá trên khoảng sự cố biết trước. Đây chưa phải đánh giá phát hiện sự cố đầu cuối. Quy mô nhỏ, một hệ thống; không gán các chỉ số này cho Alibaba và không khẳng định ưu thế tổng quát của graph.

Xem [báo cáo chi tiết](../../docs/RCAEval_RESULTS.md) về giao thức, nguồn mã/dữ liệu đã ghim, ví dụ thành công/thất bại và audit output. Thuật toán và kết quả gốc không được chỉnh trong lần đưa lên Git này.
