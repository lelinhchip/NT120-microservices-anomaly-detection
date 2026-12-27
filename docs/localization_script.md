# Script xếp hạng TV3

`src/localization/ranking.py` tách các hàm từ notebook 03 tại commit
`5849a7adeae3c5993f70d12e88fe6678338ac3fc`. Lệnh chạy độc lập nằm ở
`scripts/rank_root_causes.py`. Notebook và các kết quả đã bàn giao là mốc đối chiếu.

## Công thức và hành vi

- Trong mỗi khoảng `[start_time, end_time)`, lấy max điểm theo cạnh rồi chuẩn hóa min-max thành `s(u,v)`; nếu các điểm bằng nhau thì gán 0.
- Chỉ xếp hạng khi khoảng có ít nhất một cảnh báo. Thiếu điểm không được tự điền thành bình thường.
- `A(v)` là max điểm cạnh vào; chỉ dùng max cạnh ra khi không có cạnh vào.
- Graph có hướng caller → callee, chỉ dùng cạnh có điểm và có trong topology tham chiếu từ train. Cùng tập ứng viên và `A(v)` cho baseline/graph, kể cả ứng viên có cạnh nằm ngoài topology.
- `I(v)`/`O(v)` là max trọng số cạnh vào/ra trong graph; `U(v)=max min(A(u),s(u,v))` trên caller `u != v`.
- `P(v)=0.5*max(I(v)-O(v),0)+0.5*U(v)`.
- Baseline: `score=A(v)`. Graph: `score=0.6*A(v)+0.4*P(v)` với cấu hình đã chạy.
- Sắp giảm dần theo score, đồng điểm tăng dần theo `service_id`. Giữ nguyên chuỗi giải thích và cột output.

Module yêu cầu truyền `topology` rõ ràng thay cho biến toàn cục của notebook.
`detected_episodes` nhận `window_ms` (mặc định 60.000 ms). Đây là hai thay đổi
về cách truyền tham số; phần tính điểm được đối chiếu với mã notebook.

## Chạy bằng CMD trên Windows

Chạy tại gốc repo bằng môi trường đã cài `requirements-tv3.txt`. Script riêng
chỉ cần NumPy, pandas, NetworkX và pyarrow (khi đọc Parquet). Ví dụ dùng môi
trường `.venv` trên máy minato:

```bat
cd /d F:\NT120-microservices-anomaly-detection
.venv\Scripts\activate
python scripts\rank_root_causes.py --help
```

Ví dụ Alibaba, ứng dụng S_119467097, IF, tập test:

```bat
python scripts\rank_root_causes.py ^
  --scores results\full_dataset_detection\tv3_if_test.parquet ^
  --graph results\full_dataset_detection\call_graph.parquet ^
  --app-scope S_119467097 ^
  --detector isolation_forest ^
  --split test ^
  --window-ms 60000 ^
  --alpha 0.6 ^
  --output-dir outputs\tv3_S_119467097_test_if
```

Đầu vào lấy từ bộ TV2, nhánh `feature/anomaly-detection`. Đặt file vào đường
dẫn trên hoặc thay bằng đường dẫn thực tế. Hai CSV `advanced_*` lịch sử không
phải đầu vào cạnh–cửa sổ của script này. CPU là đủ.

## Schema và lựa chọn khoảng

- Scores (CSV/Parquet): `window_start` hoặc `window_start_ms`, `caller`, `callee`, `anomaly_score`, `is_anomaly`. Ưu tiên `window_start_ms` nếu có cả hai. Timestamp là số nguyên ms hoặc chuỗi ngày giờ; không tự suy đoán giây/µs từ độ lớn.
- Nếu có `service`, `detector`, `split`: chọn đúng một giá trị. Script báo lỗi khi đầu vào còn nhiều ứng dụng/detector/split mà chưa chỉ rõ. `service` trong dữ liệu Alibaba là ID ứng dụng, khác node caller/callee.
- Graph (CSV/Parquet): `caller`, `callee`, thêm `service` khi chứa nhiều ứng dụng. Người cung cấp phải bảo đảm graph chỉ dựng từ train; script không thể xác minh nguồn train chỉ qua hai cột cạnh.
- Scores phải hữu hạn, có cờ 0/1 hoặc Boolean, khóa cạnh–cửa sổ duy nhất. Nếu có `is_scored`, mọi dòng đưa vào phải đã được chấm điểm.
- Mặc định gộp cửa sổ có cảnh báo liên tiếp thành khoảng giống notebook 03. Có thể truyền `--episodes path.csv` chứa `incident_id,start_time,end_time` để xếp hạng trên các khoảng có sẵn; thời gian ms, đầu trái đóng/đầu phải mở, không chồng lấn. Các cột nhãn bổ sung không tham gia dự đoán.

Script chạy **một detector** mỗi lần, không fit detector hay tự chọn alpha.
Với RCAEval, dùng notebook 04 cho bước lọc phase, cửa sổ nằm trọn trong 180 giây,
kiểm tra đủ chân trời quan sát và chấm nhãn. CLI tổng quát này không thay thế
giao thức đánh giá RCAEval; module xếp hạng được kiểm tra trên đúng các frame
đã lọc theo giao thức đó.

## Output

Mỗi thư mục đích có `root_cause_ranking.csv`, `root_cause_top3.csv`,
`ranking_intervals.csv`, `run_metadata.json`. Hai phương pháp nằm cùng bảng,
phân biệt bằng cột `method`; `rank <= 3` là Top-3.

Nếu không có cảnh báo, bảng hạng rỗng với đủ tên cột. Không tự tạo ứng viên.
Script yêu cầu thư mục đích mới hoặc `--overwrite` khi output đã tồn tại.
Nên dùng thư mục `outputs/` (được Git bỏ qua) cho lần chạy thử.

## Dùng như module

```python
from src.localization import edge_evidence, graph_components, rank_candidates

# frame: dữ liệu đã chuẩn hóa, của một ứng dụng/detector/khoảng thời gian.
# topology: set các cặp (caller, callee) từ graph train tương ứng.
edges = edge_evidence(frame)
components, graph = graph_components(edges, topology=topology)
baseline = rank_candidates(components, "INC_001", "baseline")
with_graph = rank_candidates(components, "INC_001", "graph", alpha=0.6)
```

`rank_incidents` chạy hai phương pháp cho nhiều khoảng.
`evaluation` nhận bảng hạng của **một phương pháp** và bảng nhãn độc lập;
case không có hạng vẫn nằm trong mẫu số. Nhãn không được đưa vào hàm tính điểm.

## Kiểm tra

```bat
python -m unittest discover -s tests -p test_localization.py -v
```

Kiểm tra AST phần tính điểm so với notebook, ví dụ tính tay, chiều cạnh,
alpha=1, đồng điểm, cạnh ngoài topology, không cảnh báo, biên khoảng thời gian,
dữ liệu thiếu/trùng, CLI và 30 case RCAEval từ hai ZIP gốc. Đối chiếu 120 bảng
hạng (30 × 2 detector × 2 phương pháp), gồm cả giải thích; tính lại Top-1,
Top-3, MRR theo đúng mẫu số 10/20. Điểm số thực đối chiếu với sai số tối đa
`atol=1e-12`, `rtol=1e-12`; ID và thứ hạng phải khớp.

Đây là kiểm tra tách mã và xếp hạng từ điểm đã lưu, không huấn luyện lại detector
hoặc chạy lại thí nghiệm chèn lỗi. Muốn chạy thêm các test detector có sẵn:

```bat
python -m pip install pytest
python -m pytest tests -q
```

### Tùy chọn V2

Thêm `--include-v2` vào lệnh xếp hạng khi cần so sánh năm phương pháp (`baseline`, `graph`, `v2_temporal`, `v2_coverage`, `v2_combined`). Các file output và cột lõi của V1 giữ nguyên, các hàng V2 bổ sung cột giải thích/độ phủ. Nếu cung cấp `--episodes`, cả start/end phải căn theo `--window-ms`; mặc định phát hiện episode từ alert đã căn lưới. Không thêm cờ thì vẫn chỉ chạy hai phương pháp gốc. Tham số alpha mặc định .6, trọng số temporal mặc định 0.5/0.25/0.25; không hiệu chỉnh theo test. Xem [thiết kế V2](TV3_DEVELOPMENT_PLAN.md).
