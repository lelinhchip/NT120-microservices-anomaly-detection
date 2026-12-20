# NT120 — Kết quả và bàn giao phần TV3

Ngày tổng hợp: 18/12/2026. Nguồn: hai gói kết quả người dùng cung cấp, `TV3_ALL_VALIDATION.zip` và `TV3_ALL_TEST.zip`.

Cập nhật 20/12/2026: đã bổ sung [đánh giá RCAEval có nhãn](RCAEval_RESULTS.md), gồm 10 case validation và 20 case test; [output đầy đủ](../results/rcaeval/README.md). Các bảng Alibaba bên dưới giữ nguyên.

## 1. Trạng thái

Đã có đủ sáu lần chạy theo ứng dụng/split: ba ứng dụng trên validation và ba ứng dụng trên test. Mỗi lần xử lý riêng Median/MAD và Isolation Forest, tổng cộng 12 tổ hợp ứng dụng–detector–split.

Đã triển khai baseline không graph, heuristic có graph, xuất Top-3 kèm lý do, bảng so sánh thứ hạng và demo latency/graph. Các kết quả Alibaba chưa có nhãn nguyên nhân độc lập. Phần đánh giá Top-1/Top-3/MRR đã được bổ sung riêng trên RCAEval; không dùng các chỉ số RCAEval để suy ra accuracy của Alibaba.

## 2. Phạm vi và cấu hình

- Đầu vào là điểm theo cạnh–cửa sổ TV2 bàn giao cho ba ứng dụng `S_112291435`, `S_119467097`, `S_32048416` trong Alibaba Microservices v2022. Không suy rộng thành đã đánh giá mọi ứng dụng của Alibaba.
- Dùng các file `tv3_mad_validation.parquet`, `tv3_if_validation.parquet`, `tv3_mad_test.parquet`, `tv3_if_test.parquet` và `call_graph.parquet` từ cùng bộ bàn giao.
- Cửa sổ 60.000 ms; alpha=0.6; seed=42. Giá trị này được giữ nguyên trong các metadata validation/test đã kiểm tra.
- Validation có mốc cửa sổ từ 725.760.000 đến 967.620.000 ms; test từ 967.680.000 đến 1.209.540.000 ms. Đây là thời gian tương đối từ đầu trace.
- Mọi lượt đều dùng cùng file graph tham chiếu, SHA-256 `4eb932b5f4d05c7f90eefbec6dce886fc45845d0d26a3b8c108a9e5e0d836fbd`. Cấu hình nguồn ghi graph dựng từ train.
- Số cạnh tham chiếu lần lượt là 142, 79, 128; số cạnh có điểm trong validation/test lần lượt là 81, 39, 32. Có graph không đồng nghĩa mọi cạnh đều được detector chấm điểm.
- Nhãn đơn vị latency trong demo còn là “đơn vị gốc”; cần đối chiếu nguồn tiền xử lý với TV1 trước khi ghi ms/us trong báo cáo.

## 3. Phương pháp đã chạy

Mỗi detector được xử lý riêng. Gộp các cửa sổ có cảnh báo liên tiếp thành khoảng bất thường. Trong mỗi khoảng, lấy điểm lớn nhất theo cạnh, chuẩn hóa min-max thành s(u,v). Baseline A(v) lấy điểm lớn nhất cạnh vào v, nếu không có cạnh vào thì dùng cạnh ra.

Phương pháp graph giữ cùng tập ứng viên với baseline. Graph phục vụ tính điểm chỉ gồm những cạnh vừa có điểm trong khoảng vừa thuộc graph tham chiếu từ train. Thành phần P(v) kết hợp chênh lệch điểm cạnh vào/ra và hỗ trợ từ caller. Điểm cuối R(v)=0.6*A(v)+0.4*P(v). Đây là heuristic xếp hạng ứng viên hỗ trợ điều tra, chưa xác lập nhân quả.

Các cửa sổ/cạnh thiếu điểm không được coi là bình thường. Đóng góp graph bằng 0 khi không có bằng chứng phù hợp cần được diễn giải là thiếu đóng góp trong công thức.

## 4. Kết quả validation

| Ứng dụng | Detector | Dòng điểm | Cảnh báo cạnh–cửa sổ | Khoảng phát hiện | Đổi Top-1 | Tỷ lệ đổi Top-1 |
| --- | --- | --- | --- | --- | --- | --- |
| S_112291435 | median_mad | 80,310 | 5,277 | 773 | 127 | 16.43% |
| S_112291435 | isolation_forest | 80,310 | 3,433 | 981 | 447 | 45.57% |
| S_119467097 | median_mad | 92,009 | 5,836 | 660 | 145 | 21.97% |
| S_119467097 | isolation_forest | 92,009 | 5,089 | 650 | 302 | 46.46% |
| S_32048416 | median_mad | 81,894 | 1,563 | 548 | 6 | 1.09% |
| S_32048416 | isolation_forest | 81,894 | 4,184 | 568 | 196 | 34.51% |

## 5. Kết quả test

| Ứng dụng | Detector | Dòng điểm | Cảnh báo cạnh–cửa sổ | Khoảng phát hiện | Đổi Top-1 | Tỷ lệ đổi Top-1 |
| --- | --- | --- | --- | --- | --- | --- |
| S_112291435 | median_mad | 79,321 | 5,191 | 787 | 131 | 16.65% |
| S_112291435 | isolation_forest | 79,321 | 2,782 | 990 | 404 | 40.81% |
| S_119467097 | median_mad | 90,122 | 5,713 | 680 | 126 | 18.53% |
| S_119467097 | isolation_forest | 90,122 | 6,861 | 296 | 132 | 44.59% |
| S_32048416 | median_mad | 81,691 | 1,077 | 530 | 17 | 3.21% |
| S_32048416 | isolation_forest | 81,691 | 2,680 | 678 | 210 | 30.97% |

Đổi Top-1 mô tả mức thay đổi ưu tiên kiểm tra giữa baseline và graph. Giá trị này không phải độ chính xác và không chứng minh graph tìm nguyên nhân tốt hơn. Một số thay đổi liên quan đến các ứng viên đồng điểm baseline: trên test, tương ứng Median/MAD và Isolation Forest là 19 và 58 trường hợp ở S_112291435; 89 và 32 ở S_119467097; 3 và 0 ở S_32048416. Phân xử đồng điểm theo ID cũng cần được nêu khi phân tích.

Cảnh báo là số dòng cạnh–cửa sổ có cờ bất thường. Khoảng phát hiện là kết quả gom các cửa sổ có cảnh báo, chưa phải sự cố đã được xác minh. Số cảnh báo và số khoảng không dùng thay cho precision/recall.

## 6. Kiểm tra tính nhất quán output

Đã kiểm tra cả 12 tổ hợp:

- ZIP đọc được, bảng đủ và metadata đúng ứng dụng/split; mốc thời gian nằm đúng khoảng của cấu hình nguồn.
- Không trùng ứng viên hoặc thứ hạng trong một khoảng/phương pháp.
- Điểm hữu hạn, trong [0,1], thứ hạng giảm dần theo điểm.
- Baseline/graph có cùng tập ứng viên và cùng A(v); điểm cuối khớp công thức.
- Bảng Top-3 khớp ba hạng đầu của bảng đầy đủ, mỗi phương pháp có đủ ba ứng viên cho các khoảng đã xuất.
- Số khoảng được xếp hạng bằng số khoảng phát hiện trong từng lượt; số lần đổi Top-1 khớp bảng tổng hợp.
- Mỗi ứng dụng/split có demo trên cùng khoảng thời gian giữa hai detector, ngữ cảnh đủ 10 phút trước và sau theo metadata và bảng context.
- `localization_comparison.csv` và `validation_alpha.csv` rỗng theo thiết kế do chưa có nhãn và alpha cố định.

Đây là kiểm tra tính nhất quán của các output được cung cấp, không phải chạy lại toàn bộ từ Parquet nguồn hoặc đánh giá độ đúng của nguyên nhân.

## 7. Tình huống dùng để trình bày demo

Ứng dụng S_119467097, split test, khoảng [1112100000, 1112280000) ms. Median/MAD dùng DET_00410; Isolation Forest dùng DET_00141. Hai ID khác nhau nhưng cùng khoảng thời gian.

Bảng dưới là kết quả Isolation Forest:

| Phương pháp | Hạng | Microservice | Điểm |
| --- | --- | --- | --- |
| baseline | 1 | MS_72770 | 1.0 |
| baseline | 2 | MS_13141 | 0.8816681508871335 |
| baseline | 3 | MS_37691 | 0.8816681508871335 |
| graph | 1 | MS_37691 | 0.8816681508871335 |
| graph | 2 | MS_72770 | 0.8 |
| graph | 3 | MS_28758 | 0.6468421316582823 |

Baseline ưu tiên MS_72770; phương pháp có graph ưu tiên MS_37691. Khi thuyết trình, mở latency và graph trong `results/root_cause_localization/test/S_119467097/isolation_forest/`, giải thích bằng chứng của các cạnh vào/ra và điểm thành phần trong `demo_top3.csv`. Chưa có nhãn xác nhận nên không kết luận dịch vụ nào là nguyên nhân thực.

Đây là tình huống minh họa cơ chế xếp hạng, không đại diện cho độ chính xác trên toàn bộ dữ liệu. Trong hình đã kiểm tra, latency có ngữ cảnh trước/sau và các đoạn thiếu dữ liệu được thể hiện bằng đoạn ngắt.

## 8. Đối chiếu phân công TV3

| Yêu cầu | Bằng chứng hiện có | Trạng thái |
| --- | --- | --- |
| Baseline không graph | Bảng ranking với method=baseline | Đã triển khai và chạy |
| Phương pháp kết hợp graph | Bảng ranking method=graph, metadata và điểm thành phần | Đã triển khai và chạy |
| Top-3 và lý do | root_cause_top3.csv, explanation | Đã có |
| So sánh có/không graph | Cùng ứng viên/khoảng; bảng thay đổi thứ hạng | Đã có so sánh mô tả |
| Đánh giá localization có nhãn | RCAEval: 10 case validation, 20 case test; Top-1/Top-3/MRR | Đã chạy và bàn giao riêng; Alibaba vẫn không có nhãn độc lập |
| Demo latency, graph, ứng viên | Hình, demo_context.csv, demo_top3.csv | Đã tạo; cần chuẩn bị trình bày |
| Script xếp hạng | `src/localization/ranking.py`, `scripts/rank_root_causes.py` | Đã tách module/CLI; có kiểm tra đối chiếu notebook và output RCAEval |
| Mã nguồn, hướng dẫn và báo cáo | Notebook, tài liệu và kết quả trong nhánh root-cause | Đã đưa vào phần bàn giao này |

## 9. Các bước tiếp theo

1. Đóng băng notebook và giữ hai ZIP nguồn; không điều chỉnh alpha trên test hiện có rồi gọi kết quả mới là test độc lập.
2. Hoàn thiện đơn vị latency với TV1 và ghi rõ phạm vi chỉ ba ứng dụng/các cạnh được chấm điểm.
3. Dùng tình huống mục 7 để viết phần phân tích và chuẩn bị demo ngắn: đầu vào, latency, baseline Top-3, graph Top-3, lý do đổi thứ hạng và giới hạn kết luận.
4. Phần đánh giá có nhãn đã bổ sung bằng RCAEval: xem [báo cáo](RCAEval_RESULTS.md). Trình bày riêng với Alibaba không nhãn; giữ case không có dự đoán trong mẫu số và nêu giới hạn của tập con nhỏ, một hệ thống.
5. Notebook, module/script xếp hạng, hướng dẫn chạy, CSV tổng hợp và hình minh họa đã có trong nhánh feature/root-cause-localization. Tạo PR nếu nhóm tích hợp phần bàn giao vào main.

## 10. Tệp bàn giao

- `notebooks/03_root_cause_localization.ipynb`: notebook cuối đã chạy và mô tả đúng dữ liệu thật.
- `src/localization/`, `scripts/rank_root_causes.py`: module và CLI xếp hạng độc lập, giữ công thức đã chạy; xem [hướng dẫn script](localization_script.md).
- `tests/test_localization.py`: kiểm tra công thức, hành vi và đối chiếu 120 bảng hạng từ 30 case RCAEval đã lưu.
- `results/root_cause_localization/validation/` và `results/root_cause_localization/test/`: bảng tổng hợp, cấu hình và hình được chọn; không cần đưa đồng thời cả ZIP lẫn bản giải nén nếu trùng nội dung.
- `docs/TV3_RESULTS.md`: phương pháp, bảng kết quả, tình huống demo và hạn chế.

Kết luận riêng cho thí nghiệm Alibaba có thể dùng: “Nhóm đã tích hợp điểm bất thường và graph tham chiếu để xếp hạng microservice nghi vấn cho ba ứng dụng trên validation và test. Kết hợp graph làm thay đổi thứ tự ưu tiên kiểm tra ở một phần các khoảng bất thường. Do thiếu nhãn nguyên nhân độc lập, thí nghiệm chưa xác định được mức cải thiện độ chính xác khoanh vùng.”


## 11. Bố trí dữ liệu trong Git

Hai gói ZIP gốc và bảng xếp hạng đầy đủ được giữ ở bản tải về. Git lưu Top-3, các khoảng phát hiện, hình và dữ liệu demo, metadata, cấu hình nguồn và bảng tổng hợp. Notebook tái tạo bảng xếp hạng đầy đủ khi chạy. results/tv3/ là thí nghiệm giả lập v1 lịch sử; kết quả Alibaba nằm trong results/root_cause_localization/.

artifact_manifest.json ghi SHA-256 của hai ZIP nguồn và notebook tải về. Notebook trong repo bổ sung cell gom gói khi đủ ba ứng dụng; công thức xếp hạng giữ nguyên.
