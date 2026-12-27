# RCA V2 — kết quả so sánh ở cấu hình cố định

Các bảng trong thư mục này được sinh bởi `scripts/evaluate_rca_v2.py`, sử dụng đúng điểm detector đã có. Không huấn luyện lại Median/MAD hay Isolation Forest, không chỉnh nhãn và không thay đổi dữ liệu nguồn. `run_metadata.json` của mỗi lượt chạy ghi SHA-256 nguồn và cấu hình. V1 giữ nguyên; V2 có ba biến thể (temporal, coverage, combined) với alpha=0,6, trọng số peak/mean/alert_fraction = 0,50/0,25/0,25.

## RCAEval: known-interval localization

Dùng archive notebook 04 có sẵn trong repo: validation 10 case, test 20 case. Cùng chân trời 180 giây và rule cửa sổ nằm trọn trong khoảng, cùng tập ứng viên, giữ case thiếu chân trời trong mẫu số (đóng góp 0). Nhãn nguyên nhân không đưa vào thuật toán xếp hạng. V1 được đối chiếu lại với bảng hạng gốc của từng case và detector.

| Split | Detector | V1 graph Top1 / Top3 / MRR | V2 combined Top1 / Top3 / MRR |
| --- | --- | --- | --- |
| validation | MAD | 30% / 40% / 0,4686 | 40% / 40% / 0,5102 |
| validation | IF | 20% / 40% / 0,4100 | 40% / 50% / 0,5483 |
| test | MAD | 40% / 55% / 0,5450 | 45% / 50% / 0,5605 |
| test | IF | 35% / 55% / 0,5050 | 45% / 50% / 0,5567 |

**Không kết luận V2 tốt hơn toàn diện:** Top-1 và MRR tăng trong bảng mô tả nhưng Top-3 test giảm 5 điểm phần trăm ở cả hai detector. Tập test đã được quan sát trong V1, nên đây không phải kiểm định độc lập cho V2. Cần đánh giá trên case chưa dùng, ứng dụng/loại lỗi khác. Không gọi đây là end-to-end detection.

- `localization_summary.csv`: Top-1, Top-3, MRR, độ phủ nguyên nhân thật, mẫu số.
- `summary_by_fault.csv`, `rank_change_by_case.csv`, `rank_change_summary.csv`: phân tích theo loại lỗi và dịch chuyển thứ hạng so với V1 graph.
- `all_case_results.csv`, `rankings.csv`, `top3.csv`: kết quả chi tiết.
- `v1_regression_checks.csv`: đối chiếu với artifact V1.
- `run_metadata.json`: giao thức và nguồn.

## Alibaba: chỉ so sánh thứ hạng và độ phủ

Graph tham chiếu lấy từ train, khoảng sự cố do detector tìm. Không có nhãn nguyên nhân độc lập: thay đổi Top-1 hoặc tập Top-3 **không** chứng minh root cause hoặc accuracy tăng. Coverage đo tỷ lệ cạnh/cửa sổ có điểm so với các cạnh tham chiếu; thấp có thể do thiếu telemetry, traffic thưa, hoặc cạnh không đủ lịch sử.

| Split | Khoảng detector phát hiện | V2 combined đổi Top-1 so với V1 graph | V2 combined đổi tập Top-3 |
| --- | ---: | ---: | ---: |
| validation | 4.180 | 1.112 (26,60%) | 1.761 (42,13%) |
| test | 3.961 | 969 (24,46%) | 1.421 (35,87%) |

Cả 12 tổ hợp ứng dụng × detector × split đều đối chiếu V1 thành công (khoảng sự cố và dịch vụ/hạng/điểm Top-3). Tổng cộng 8.141 khoảng theo detector, **không phải** 8.141 sự cố thực độc lập (các khoảng giữa hai detector có thể trùng nhau).

- `unlabeled_ranking_summary.csv`: số khoảng phát hiện, số khoảng đã xếp hạng, thay đổi Top-1 so với V1 graph, độ phủ trung bình của ứng viên đầu tiên (V2).
- `top3_agreement.csv`: số/tỷ lệ tập Top-3 thay đổi so với V1 graph và Jaccard trung bình; không phải Top-3 Accuracy.
- `detected_episodes.csv`: các khoảng do detector xác định.
- `rankings.parquet`, `top3.parquet`: bảng chi tiết lưu Parquet nén ZSTD để giảm kích thước. Đọc bằng pandas.read_parquet.
- `v1_regression_checks.csv`: đối chiếu khoảng sự cố và bảng Top-3 đã lưu của V1 (khi dùng `--verify-alibaba-v1`).
- `run_metadata.json`: nguồn và giao thức. Các file TV2 thực tế đặt trong results/full_dataset_detection/ và không cần commit lại.

## Tái lập

Từ thư mục gốc, cài `python -m pip install -r requirements-tv3.txt`.

```bash
python scripts/evaluate_rca_v2.py --split validation --output-dir results/rca_v2/rcaeval/validation --overwrite
python scripts/evaluate_rca_v2.py --split test --output-dir results/rca_v2/rcaeval/test --overwrite
python scripts/evaluate_rca_v2.py --dataset alibaba --split validation --output-dir results/rca_v2/alibaba/validation --verify-alibaba-v1 --overwrite
python scripts/evaluate_rca_v2.py --dataset alibaba --split test --output-dir results/rca_v2/alibaba/test --verify-alibaba-v1 --overwrite
```

Để chạy riêng một ứng dụng Alibaba, thêm `--app-scope S_119467097` và đặt output riêng. Cần có sáu file TV2 theo docs/localization_method.md. Notebook 07 đọc kết quả hoặc chạy lại script nếu bật cờ tương ứng.
