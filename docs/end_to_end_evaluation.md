# TV3 — Đánh giá detection → RCA theo luồng giám sát

Notebook 08 và module mới **không thay thế** notebook 04. Notebook 04 đánh giá
localization trong khoảng lỗi 180 giây đã biết. Phép đánh giá này thử độ khó khác:
cảnh báo phải xuất hiện từ score trước khi có nhãn, sau đó xếp hạng ứng viên
tại thời điểm cảnh báo đầu tiên.

## 1. Giao thức

1. TV2 cung cấp **toàn bộ** các cửa sổ monitoring, bao gồm cửa sổ không cảnh báo;
   model/ngưỡng phải được cố định trước giai đoạn này. Đồ thị tham chiếu chỉ từ train.
2. Dùng hàm V1 `detected_episodes` ghép các cửa sổ có cảnh báo liên tiếp.
3. Tại cuối cửa sổ cảnh báo đầu tiên, gọi ranker đúng một lần với dữ liệu cửa sổ
   đó. Không đưa dữ liệu các cửa sổ tương lai hay nhãn vào ranker. Điều này khác
   với việc đợi toàn bộ incident kết thúc rồi lấy max score.
4. Sau khi có predictions, đối sánh one-to-one với nhãn thật. Một episode được
   ghép nếu thời điểm cảnh báo (cuối cửa sổ đầu tiên) thuộc
   `truth.start_time < alert_time <= truth.end_time`. Nếu nhiều nhãn chồng lấn,
   ưu tiên khoảng kết thúc sớm nhất, rồi bắt đầu sớm nhất, rồi ID. Một cảnh báo
   xuất hiện từ trước khi fault bắt đầu không được tính là phát hiện mới.
5. Mỗi fault không được ghép, hoặc ghép được nhưng root thật vắng trong danh sách
   ứng viên, đóng góp 0 vào Top-1, Top-3 và reciprocal rank. Không loại các ca khó
   ra khỏi mẫu số. Trường hợp có nhãn đầy đủ, episode dư là false positive.

Detection delay = thời điểm cửa sổ cảnh báo đầu tiên đóng − thời điểm fault bắt
đầu; không dùng timestamp đầu cửa sổ để giả sử cảnh báo có sẵn sớm hơn thực tế.
Delay chỉ tính cho fault ghép được. Đây là độ trễ theo thời gian cửa sổ giả định
score có sẵn khi cửa sổ đóng, chưa đo thời gian kết thúc span, ingest dữ liệu
hay compute thật; độ trễ live có thể lớn hơn.

**Giới hạn của cách ghép:** một episode dài xuất hiện trước sự cố không được
tính là phát hiện mới; một episode không được ghép với nhiều lỗi đồng thời.
Không suy ra delay cho sự cố bị bỏ sót. Một cửa sổ chưa được score không phải
cửa sổ bình thường; kết quả coverage cho biết khoảng nào thiếu quan sát/score.
Các cửa sổ kỳ vọng trong truth là những cửa sổ có thời điểm đóng trong
`(start_time, end_time]`, kể cả cửa sổ giao điểm bắt đầu fault.

## 2. Dữ liệu đầu vào tự cung cấp

CSV hoặc Parquet, theo một application, detector, split và một trục thời gian:

| Tệp | Cột bắt buộc |
|---|---|
| scores | `window_start` (hoặc `window_start_ms`), `caller`, `callee`, `anomaly_score`, `is_anomaly` |
| truth | `incident_id`, `start_time`, `end_time`, `root_cause_service` |
| call_graph_train | `caller`, `callee` |

Timestamps: milliseconds, cửa sổ aligned với window_ms. Điểm và cờ phải hợp lệ
trên các dòng được score. Nếu có `is_scored`, dùng false cho dòng không có
score; giữ chúng trong input để đo coverage. Không thay NA bằng 0.
Nhãn có thể chồng lấn. Truth phải bao phủ mọi fault trong monitoring mới được
khai báo complete; nếu không, khai báo incomplete.

```bash
python scripts/evaluate_rca_end_to_end.py \
  --scores monitoring_scores.parquet \
  --graph call_graph_train.parquet \
  --truth labeled_incidents.csv \
  --label-coverage complete \
  --window-ms 60000 \
  --include-v2 \
  --output-dir outputs/end_to_end
```

Dùng `--alpha` nếu đã chốt alpha từ validation; không chọn bằng test. Không
trộn train/calibration vào monitoring. TV2 cần tự bảo đảm detector không sử dụng
dữ liệu tương lai và mô hình/ngưỡng được fit theo đúng train/calibration.

## 3. Replay RCAEval có sẵn trong repo

```bash
python scripts/evaluate_rca_end_to_end.py \
  --rcaeval-root results/rcaeval \
  --splits validation test \
  --include-v2 \
  --output-dir outputs/rcaeval_first_alert_replay
```

Tên đúng của thí nghiệm này là **post-calibration fault-only retrospective
replay**, không phải end-to-end live benchmark. Lý do:

- Notebook 04 sử dụng injection time để tách train/calibration/fault và loại
  span/window cắt ngang injection. Score lưu trong ZIP là đầu vào đã qua bước
  xử lý phụ thuộc nhãn thời gian.
- Toàn bộ calibration đã được dùng để chọn ngưỡng. Không được đánh giá false
  positives trên chính calibration đó; không có đoạn normal độc lập.
- Runner lấy toàn bộ `phase=fault` của cả case, không lấy mẫu theo runtime truth
  interval 180 s để xếp hạng. Truth 180 s chỉ dùng để ghép/đo delay/đánh giá.
  Episode ngoài interval 180 s hoặc episode trùng lặp được ghi
  unmatched_incomplete_truth, **không** coi là cảnh báo sai.
- Case RCA_0002 thiếu horizon gốc 180 s vẫn giữ nguyên. Nếu có cửa sổ cảnh báo
  đóng trước khi dữ liệu kết thúc, phương pháp first-alert có thể đánh giá được
  ca này; đây là giao thức khác notebook 04.
- Với V2 temporal, tại first alert chỉ có 1 cửa sổ, nên chưa quan sát được
  persistence nhiều cửa sổ. Không kết luận hiệu quả temporal từ replay này
  thay cho phép so sánh V2 known-interval.
- Test 20 ca đã được xem kết quả trước đây: chỉ mô tả hồi cứu, không phải test
  độc lập chưa từng được sử dụng.

Để kiểm chứng end-to-end và false alarms thực sự: cần dataset có timeline trước
fault độc lập sau calibration (hoặc thiết kế lại split train/calibration/
monitoring theo thời gian, giữ cả normal lẫn fault, không loại telemetry theo
injection), nhãn đầy đủ và tập test mới không dùng để chọn phương pháp.

## 4. Kết quả đầu ra

| File | Mục đích |
|---|---|
| summary.csv | detection recall/precision (nếu có nhãn đầy đủ), delay, candidate recall, Top1/Top3/MRR toàn bộ truth và có điều kiện detected |
| incident_details.csv | Mỗi truth × phương pháp, trạng thái thiếu coverage, bị miss, root absent hoặc root ranked |
| detected_episodes.csv | Khoảng episode và alert_time, ID fault ghép được, false positive hoặc unmatched |
| first_alert_top3.csv | Top-3 của mỗi episode khi cửa sổ cảnh báo đầu tiên đóng |
| score_coverage.csv | Số edge-window và time-window được quan sát/scored |
| run_metadata.json | Giao thức, provenance, tham số cố định và giới hạn của kết quả |

Chỉ số detection precision và recall là theo episode/fault, không phải phân
loại từng edge-window. Không thể tính false-positive rate (FP/(FP+TN)) trực
tiếp từ episode do không có định nghĩa số true-negative episodes. MRR là trung
bình 1/rank, các trường hợp không có root rank = 0. Top-K end-to-end có mẫu số
toàn bộ fault; Top-K conditional chỉ có mẫu số fault được ghép; root vắng vẫn
là 0. Chỉ số không xác định (mẫu số bằng 0 hoặc nhãn không đầy đủ) xuất CSV là
ô trống, **không** ghi 0 để hiểu nhầm.

## 5. Kiểm thử

```bash
python -m unittest discover -s tests -p 'test_rca_evaluation.py' -v
```

Các fixture tổng hợp phục vụ kiểm thử hành vi: ghép một-một, độ trễ khi cửa sổ
đóng, không xem tương lai/nhãn, missed incident, false-positive episode, root
vắng, score thiếu, nhãn thiếu và input lỗi. Chúng không phải benchmark độ chính
xác của thuật toán.
