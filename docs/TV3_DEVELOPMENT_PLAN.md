# TV3 — RCA V2: triển khai và bàn giao

## Phạm vi và mốc đối chứng

- Nguồn: nhánh `feature/root-cause-localization`, commit `2091b2bac0b3e2f5772e2389d59893a5ab9d67b5`.
- Thay đổi trên nhánh triển khai độc lập `feature/rca-v2`. Giữ nguyên `src/localization/ranking.py`, detector TV2, mô hình Isolation Forest đã lưu, notebook 02–04 và kết quả lịch sử.
- Đầu vào Alibaba lấy từ nhánh TV2 `feature/anomaly-detection` commit `6904a9338f4fd49db8161cf312024e924deaf3a8`. Không fit/chọn lại threshold cho detector khi so sánh các thuật toán RCA. `experiment_config.json` nguồn vẫn có `manifest.verified=false`, `completed_shards=100` và phạm vi ba app; các số liệu V2 chỉ xác minh trên handoff đã xử lý, không xác minh toàn bộ trace gốc. TV1/TV2 cần kiểm tra lại provenance.
- Không dùng nhãn thật để ranking. Nhãn RCAEval chỉ dùng chấm điểm; riêng giao thức known-interval lịch sử dùng thời điểm sự cố để chọn cửa sổ. Test RCAEval đã từng được xem, không còn là test độc lập cho phát triển mới.

## 1. Phân tích lỗi V1

Đọc ZIP RCAEval có sẵn tại `results/rcaeval/{validation,test}`. Khôi phục từng ca, topology train, điểm detector, cờ đủ thời gian quan sát và labels; tái lập thứ hạng V1 trước khi lập báo cáo. So sánh hạng thật baseline/graph, số ứng viên, điểm thành phần. Phân biệt thiếu thời gian quan sát, không có cảnh báo, root không có trong ứng viên, tỉ lệ Top-3 và lỗi thứ hạng. Không suy diễn nguyên nhân ngoài dữ liệu quan sát.

## 2. Ablation

Giữ nguyên dữ liệu, scope, detector, topology và tập ứng viên; chỉ thay cách dùng A, D, U hoặc alpha. Alpha là hệ số điểm cục bộ, không phải ngưỡng phát hiện. So sánh alpha 0, .2, .4, .6, .8, 1; alpha=1 phải trùng baseline. Nếu chọn alpha, chọn trên 10 ca validation theo MRR (quy tắc phân xử được ghi trong script), chạy mô tả trên 20 ca test đã biết. Không tối ưu trên test hoặc tuyên bố alpha mới tổng quát khi chưa có một test chưa xem.

## 3. Xếp hạng V2: độ bền + độ phủ

V1: max anomaly score theo cạnh, chuẩn hóa min–max theo incident; A lấy max cạnh vào (nếu không có thì cạnh ra); D=max(I−O,0), U là hỗ trợ từ caller, P=.5D+.5U, R=.6A+.4P.

V2a thay bằng `s = 0.5 * minmax(peak) + 0.25 * minmax(mean) + 0.25 * alert_fraction`. Mean và tỷ lệ cảnh báo tính trên các cửa sổ được chấm, không điền thiếu thành 0. Trọng số là giả thuyết thiết kế cố định, chưa được học hoặc tối ưu.

V2b vẫn dùng peak của V1 nhưng giảm P theo độ phủ quan sát trên đồ thị train. Đặt C_in/C_out là tỷ lệ slot (cạnh dự kiến × cửa sổ) có chấm điểm. `P_c = 0.5 * D * C_in * C_out + 0.5 * U * C_in`. Nút lá có trong graph train mà không có cạnh ra không bị phạt do thiếu cạnh ra. Node chưa từng có trong graph train là node chưa biết topology; không suy đoán nguyên nhân từ hệ thống chưa quan sát. Thiếu score/edge có thể là lưu lượng thưa, cạnh không đủ lịch sử hoặc telemetry gap, không đồng nghĩa bình thường hay lỗi.

V2c kết hợp V2a và V2b. Mọi biến thể giữ cùng ứng viên và alpha=.6 để so sánh công bằng với V1, dùng graph tham chiếu train-only, không có cảnh báo thì không xếp hạng. Tất cả điểm là heuristic ưu tiên điều tra, không phải xác suất root cause.

## 4. Đánh giá

RCAEval known-interval: Top-1, Top-3, MRR, coverage ứng viên; giữ 30 ca planned, kể cả ca thiếu quan sát. So sánh baseline, graph, ba biến thể V2. So sánh validation/test riêng; không chọn V2 thắng test một cách hậu nghiệm. Alibaba: chỉ báo cáo số incident, độ phủ, đổi Top1/Top3, ví dụ Top3; không tính accuracy/MRR do không có nhãn độc lập.

End-to-end: chỉ lấy tập giám sát chưa dùng hiệu chỉnh, phát hiện khoảng cảnh báo từ chuỗi score theo thời gian; xếp hạng khi cửa sổ cảnh báo đầu tiên đóng. Gán phát hiện với sự cố thật một-một; sự cố bị bỏ lỡ có TopK=0 và RR=0. Báo cáo cả recall detector, false positives, delay, localization conditional và end-to-end. RCAEval ZIP lịch sử không có phần normal holdout độc lập và pipeline phân phase dựa trên thời điểm inject, vì vậy replay trên fault phase chỉ là thí nghiệm hồi cứu, không phải xác minh hệ thống online trên stream độc lập. Để hoàn tất đánh giá blind end-to-end, thu thập stream mới và nhãn sự cố độc lập; để lại các giai đoạn normal chưa dùng fit/calibrate.

## 5. Demo và kiểm thử

- Streamlit: giữ engine detector, thêm bảng thứ hạng V1/V2a/V2b/V2c và thành phần A/P/độ phủ, hiển thị nhãn RCAEval theo lựa chọn, cảnh báo topology thiếu/đồng hạng. Với Alibaba, nạp mô hình đã lưu và không dùng nhãn bất kỳ.
- CLI đang dùng: `python scripts/rank_root_causes.py --help`; thêm `--include-v2` tùy chọn cho bảng score một ứng dụng/detector/split. Khi dùng interval tùy chỉnh, hai mốc phải cùng grid để V1/V2 dùng cùng cửa sổ.
- Kiểm thử: `python -m unittest discover -s tests -v` hoặc `python -m pytest -q`; `python streamlit_demo/check_demo.py`, `python streamlit_demo/check_alibaba.py` với dependencies đúng phiên bản cho detector đã lưu.

## 6. Bàn giao giữa thành viên

| Thành viên | Việc cần phối hợp / điều kiện |
|---|---|
| TV1 | Duy trì schema và train topology, xác minh đơn vị latency/thời gian, độ phủ và chất lượng source. Không cần đổi pipeline cho thí nghiệm RCA V2. |
| TV2 | Giữ detector, ngưỡng train/validation và sáu file đầu vào; xác minh provenance đầy đủ. Nếu muốn kiểm thử online độc lập, bàn giao score stream không dùng nhãn để chia normal/fault và metadata về cửa sổ không được chấm. |
| TV3 | Mã diagnostics/ablation/V2/evaluation, scripts/notebooks, bảng so sánh/hạn chế, CLI, demo và kiểm thử. Không thay detector của TV2. |

## 7. Cách dùng kết quả

Ưu tiên baseline/V1 làm đối chứng và xem V2 là nhánh thử nghiệm; nếu V2 giảm kết quả, báo cáo trung thực và phân tích các case rank giảm. Chỉ công nhận cải thiện tổng quát sau khi chạy một tập ca mới, chưa dùng để quyết định trọng số/variant. Không dùng thay đổi thứ hạng trên Alibaba để kết luận độ chính xác.
