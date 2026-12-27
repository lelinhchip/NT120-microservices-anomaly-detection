# TV3 — Incident-based, Explainable RCA Dashboard và Multi-hop

## Mục tiêu và phạm vi

Nâng cấp phần khoanh vùng/demo, giữ nguyên pipeline dữ liệu, các detector, mô hình Isolation Forest đã lưu, công thức V1 và V2. Không chỉnh file kết quả cũ. Nhánh phát triển dựa trên main commit `1b7cc2c`.

| Thành phần | File |
|---|---|
| Tách incident, cùng khoảng phân tích, bảng bằng chứng/export | `src/localization/incidents.py` |
| Multi-hop thử nghiệm | `src/localization/multihop.py` |
| Lọc đồ thị hiển thị và DOT an toàn | `src/localization/graph_display.py` |
| UI dùng chung cho RCAEval/upload và Alibaba | `streamlit_demo/graph_view.py`, `app.py`, `alibaba_view.py`, `rca_compare.py` |
| Đánh giá | `scripts/evaluate_rca_multihop.py`, `scripts/evaluate_rca_end_to_end.py`, notebook 09 |
| Tests | `tests/test_rca_multihop.py`, `streamlit_demo/check_ui.py` |

## 1. Incident-based RCA

Với từng detector, gom các mốc cửa sổ liên tiếp mà tồn tại ít nhất một cạnh có is_anomaly = 1. Không dùng nhãn root hoặc thời gian fault để tạo incident của demo. Episode có khoảng nửa mở [start, end), theo ms; không hợp nhất qua khoảng không cảnh báo hay mất quan sát. Một episode có thể là một phần lỗi kéo dài hoặc gộp nhiều lỗi đồng thời, do đó không coi đây là incident ground truth.

- **Hồi cứu**: rank bằng toàn bộ cửa sổ hoàn chỉnh trong episode được chọn.
- **First-alert**: rank bằng cửa sổ đầu tiên [start, start + window_ms), giả định dữ liệu sẵn sàng khi cửa sổ đóng. Timeline và danh sách incident vẫn là điều hướng hồi cứu; dữ liệu tương lai không vào ranker.
- **Toàn bộ test**: giữ chế độ cũ để tái lập bảng V1/V2, không ưu tiên vì có thể trộn nhiều sự cố.

Cạnh chưa chấm không được biến thành score=0. Topology lấy từ train (engine hoặc bundle đã lưu). Mọi phương pháp dùng cùng tập ứng viên và cùng interval.

## 2. Explainable Graph Dashboard

Mỗi nút là dịch vụ, mỗi cạnh là caller → callee. Graph dùng union của cạnh train và cạnh quan sát/đã chấm trong khoảng chọn, phân biệt:

- Cạnh cảnh báo, cạnh đã chấm nhưng không cảnh báo.
- Cạnh quan sát nhưng chưa chấm điểm, cạnh train dự kiến nhưng không quan sát.
- Cạnh mới ngoài train; không dùng các cạnh này để lan truyền hỗ trợ graph.
- Top1/2/3, điểm R, đường hỗ trợ multi-hop (nếu chọn dịch vụ và phương pháp tương ứng).

Graph chỉ hiển thị tối đa 30 cạnh quanh Top3 và dịch vụ đang xem. Bảng bằng chứng giữ toàn bộ cạnh, số cửa sổ quan sát/scored/cảnh báo, peak và mean score, bằng chứng peak/temporal, độ phủ. Bộ lọc hiển thị không thay đổi ranking. Graph mẫu minh họa tại `results/multihop/demo/RCA_0006_graph.png`: archive fault-phase, detector IF, episode DET_00001, không dùng nhãn để chọn focus.

Explainable RCA trình bày A, I, O, U, P, đóng góp 0.6A/0.4P (baseline chỉ A), coverage, điểm và đường đi của từng dịch vụ. CSV xuất điểm riêng theo detector, ranking tất cả phương pháp của **khoảng đang chọn**, danh sách episode, bảng chứng cứ cạnh. Ranking và edge export có ngưỡng, incident_id, start/end, mode, window_ms.

## 3. Multi-hop heuristic cố định

Xây dựng trên V2c. Không huấn luyện GNN và không thay đổi V1/V2.

1. Từ điểm temporal V2 (s_e), tính độ mạnh cạnh (w_e=s_e \cdot n_{scored,e}/n_{expected}). Chỉ dùng cạnh train có điểm quan sát, (w_e>0), bỏ self-loop khi đi đường.
2. Duyệt đường đơn có hướng caller → callee, từ 2 đến 3 cạnh, không lặp nút. Hỗ trợ một đường (p=(v_0,\dots,v_h)) là (\min(A(v_0), w_{e_1},\dots,w_{e_h}) \cdot 0.8^{h-1}).
3. (M(v)) là hỗ trợ lớn nhất của các đường kết thúc tại v; lưu path và số hop để giải thích, bằng 0 nếu không có đường. Nếu bằng điểm, chọn đường ngắn hơn rồi thứ tự từ điển.
4. (P_{multi}=P_{V2c}+0.5\max(0,M-P_{V2c})). (R_{multi}=0.6A+0.4P_{multi}). Nếu đường không có thêm hỗ trợ thì không đổi điểm V2c. Không thêm dịch vụ ngoài tập ứng viên cũ. Điểm không phải xác suất nguyên nhân.

Cố định trước khi chạy benchmark: max_hops=3, decay=.8, beta=.5, alpha=.6. Đây là heuristic bảo thủ; bonus nhỏ/không có là kết quả có thể xảy ra. Path cấu trúc không phải trace thực tế, không chứng minh quan hệ nhân quả. Không dùng nhãn hoặc tối ưu tham số trên test đã xem.

## 4. Kết quả RCAEval (đã chạy)

10 ca validation, 20 ca test, hai detector; cùng archive và phương pháp tính mẫu số trước đây. Với known-interval, kiểm tra V1 khớp số liệu lưu sẵn ở cả 60 cặp (case, detector). Với first-alert, chỉ dùng cửa sổ đầu tiên của detector-discovered episodes. Không có nhãn bình thường độc lập để tính precision/FP; benchmark test đã dùng trong các phân tích trước, nên kết quả chỉ mô tả.

### Known interval — 20 ca test

| Detector | Phương pháp | Top1 | Top3 | MRR |
|---|---|---:|---:|---:|
| MAD | Baseline | .25 | .55 | .4617 |
| MAD | Graph V1 | .40 | .55 | .5450 |
| MAD | V2c | .45 | .50 | .5605 |
| MAD | Multi-hop | .45 | .50 | .5605 |
| IF | Baseline | .25 | .40 | .4358 |
| IF | Graph V1 | .35 | .55 | .5050 |
| IF | V2c | .45 | .50 | .5567 |
| IF | Multi-hop | .45 | .50 | .5567 |

Multi-hop tìm thấy đường nhiều bước dương ở 151/266 dòng ứng viên test nhưng không có bonus dương ở known interval. Xếp hạng trùng V2c trong cả validation/test. Điều này không chứng minh topological propagation vô ích; chỉ nói biến thể cố định hiện tại chưa có lợi ích bổ sung trong tập nhỏ đã dùng.

### First-alert replay — 20 ca test (end-to-end)

| Detector | Phương pháp | Top1 | Top3 | MRR |
|---|---|---:|---:|---:|
| MAD | Graph V1 | .40 | .70 | .5875 |
| MAD | V2c | .40 | .75 | .5892 |
| MAD | Multi-hop | .40 | .75 | .5892 |
| IF | Graph V1 | .40 | .90 | .6208 |
| IF | V2c | .40 | .70 | .5850 |
| IF | Multi-hop | .40 | .70 | .5850 |

Không tuyên bố Multi-hop cải thiện accuracy. V1 giữ làm mặc định để ưu tiên ổn định theo thiết kế cũ; V2c và Multi-hop cho đối chiếu. Việc thử nghiệm biến thể khác cần validation độc lập/tập case chưa dùng và không điều chỉnh chỉ để đạt điểm test cũ.

## 5. Cách chạy

Từ thư mục gốc repo (CPU đủ):

```bash
python -m pip install -r requirements-tv3.txt
python -m unittest discover -s tests
python scripts/evaluate_rca_multihop.py --overwrite
```

Đầu vào RCAEval đã có sẵn trong repo: mỗi split cần 1 ZIP archive, case_manifest.csv, case_status.csv và experiment_config.json ở `results/rcaeval/{validation,test}`. Notebook `notebooks/09_multihop_rca.ipynb` đọc kết quả đã chạy hoặc tạo lại bằng RUN_EVAL=True; không yêu cầu chạy notebook 05–08 trước. Không cần GPU/Internet nếu thư viện đã cài.

### Alibaba không nhãn (tùy chọn)

Tải đúng bộ handoff từ nhánh TV2 commit `6904a9338f4fd49db8161cf312024e924deaf3a8`:

```bash
git fetch origin feature/anomaly-detection
git restore --source=6904a9338f4fd49db8161cf312024e924deaf3a8 --worktree -- results/full_dataset_detection/experiment_config.json results/full_dataset_detection/call_graph.parquet results/full_dataset_detection/tv3_mad_validation.parquet results/full_dataset_detection/tv3_mad_test.parquet results/full_dataset_detection/tv3_if_validation.parquet results/full_dataset_detection/tv3_if_test.parquet
python scripts/evaluate_rca_multihop.py --alibaba-root results/full_dataset_detection --alibaba-split test --output-dir results/multihop/alibaba_test --overwrite
```

Chỉ báo ranking stability, bonus và Top1 khác V1/V2c, không báo accuracy. Có thể chọn `--app-scope S_119467097` để chạy ít hơn (dùng output-dir khác). Full test mất vài phút trên CPU. Manifest của bộ TV2 vẫn chưa được xác minh đầy đủ như ghi trong config; không coi đây là bộ dữ liệu mới đã được TV1 xác nhận.

### Streamlit

```bash
python -m pip install -r streamlit_demo/requirements.txt
python -m streamlit run streamlit_demo/app.py
python streamlit_demo/check_ui.py
```

Windows có thể tiếp tục dùng `streamlit_demo/RUN.cmd`. Để tái lập hình cũ, chọn **Toàn bộ test · đối chiếu cũ**, Graph V1. Để demo mới, chọn incident hồi cứu, rồi thử first-alert và Multi-hop. Chọn RCAEval để đối chiếu ground truth của ca (không xác nhận mọi incident phát hiện đều là fault ấy), Alibaba để trình bày real-world không nhãn.

## 6. Alibaba full test — kết quả đã chạy (3 ứng dụng, hai detector)

| App scope | Detector | Episode | Episode có bonus Multi-hop | Top1 khác V2c |
|---|---|---:|---:|---:|
| S_112291435 | MAD | 787 | 260 | 2 |
| S_112291435 | IF | 990 | 237 | 11 |
| S_119467097 | MAD | 680 | 510 | 13 |
| S_119467097 | IF | 296 | 226 | 4 |
| S_32048416 | MAD | 530 | 47 | 5 |
| S_32048416 | IF | 678 | 119 | 19 |
| **Tổng** | | **3.961** | **1.399** | **54** |

251.134 dòng scored mỗi detector, tổng 502.268 dòng cho hai detector. Multi-hop tạo bonus dương cho ít nhất một ứng viên trong 1.399/3.961 episode (35,32%); đổi Top1 so với V2c trong 54/3.961 episode (1,36%) và đổi so với Graph V1 trong 950/3.961 episode. Đây là bằng chứng heuristic có ảnh hưởng trong dữ liệu thật, **không phải accuracy** hoặc cải thiện nhân quả vì không có nhãn root.

Tất cả 3.961 episode khớp V2 cũ; 59.415 dòng Top-3 của năm phương pháp cũ (5 × 3 × 3.961) khớp rank/service/score. Các tệp kết quả được lưu ở `results/multihop/alibaba_test/`, có hash của bốn tệp input TV2 thực sự dùng trong split test. Chỉ chạy full test, chưa chạy lại Alibaba validation hoặc dữ liệu raw 45 GiB.
