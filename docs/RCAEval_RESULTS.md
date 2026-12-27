# NT120 — Đánh giá localization có nhãn trên tập con RCAEval

Nguồn kết quả: RCAEval_TV3_VALIDATION_ba5485c17301.zip và RCAEval_TV3_TEST_ba5485c17301.zip do người dùng cung cấp. Ngày tổng hợp: 20/12/2026.

## 1. Kết luận chính

Đã có kết quả cho 10 case validation và 20 case test, không có lỗi kỹ thuật trong các gói được cung cấp. Mỗi case đánh giá bốn tổ hợp detector–phương pháp. Đã kiểm tra độc lập bảng hạng và tính lại Top-1, Top-3, MRR.

Trên 20 case test, Median/MAD + graph đạt Top-1=40%, Top-3=55%, MRR=0.5450; Isolation Forest + graph đạt Top-1=35%, Top-3=55%, MRR=0.5050. Đây là kết quả quan sát trên một tập con nhỏ của một hệ thống, chưa chứng minh ưu thế tổng quát hoặc ý nghĩa thống kê.

Có một case không đủ chân trời quan sát 180 giây. Theo quy tắc đã thiết lập, case đó không xuất dự đoán và được tính 0 trong cả bốn tổ hợp; mẫu số vẫn là 20.

## 2. Dữ liệu và giao thức

- Dataset: RE2-OB, Online Boutique; chỉ chọn lỗi cpu và delay, năm dịch vụ nguyên nhân.
- Validation: repetition=1, 10 case. Test: repetition=2 hoặc 3, 20 case.
- Hai tập không trùng case. Đây là các lần lặp khác nhau của cùng cặp dịch vụ–loại lỗi, không phải đánh giá trên ứng dụng/loại lỗi hoàn toàn mới.
- Mỗi case có dữ liệu normal trước thời điểm chèn lỗi. Hai phần ba thời gian normal đầu làm train; phần còn lại làm calibration.
- Chấm localization trên 180 giây đầu sau thời điểm chèn lỗi; chỉ dùng cửa sổ nằm trọn trong khoảng đó.
- Các mô hình được fit riêng từ normal của từng case, kể cả khi đánh giá case test. Đây là giao thức thích nghi theo ngữ cảnh normal trước sự cố, không phải một mô hình duy nhất fit trên toàn bộ validation rồi chuyển nguyên sang test.
- Nhãn dịch vụ nguyên nhân từ metadata chỉ dùng sau khi tạo dự đoán để chấm kết quả. Khoảng sự cố được biết trước; chưa đo khả năng phát hiện thời điểm sự cố đầu cuối.

## 3. Cấu hình được giữ nguyên giữa validation và test

| Thành phần | Giá trị |
| --- | --- |
| Cửa sổ | 5.000 ms |
| Median/MAD | causal rolling 30 quan sát, min 20 |
| Epsilon MAD | 0.001 ms |
| IF | 100 cây, random_state=42; chỉ giữ tín hiệu tăng latency so với median train |
| Điều kiện cạnh | Ít nhất 60 cửa sổ train và 20 cửa sổ calibration |
| Chọn ngưỡng | Quantile 0.95 trên điểm normal calibration của case |
| Thành phần graph | alpha=0.6 |
| Graph tham chiếu | Cạnh trong phần train của case |
| Cạnh được xếp hạng | Cạnh có điểm trong khoảng xét; giữ cùng tập ứng viên cho baseline/graph |
| Thời gian đánh giá | 180 giây đầu sau injection |

Giữ nguyên bốn hàm TV3 từ commit 5849a7adeae3c5993f70d12e88fe6678338ac3fc. Nguồn detector TV2: 9730bcc3342704a553a3d0d1c9dcfd0c7819991f.

Dataset revision: 8b6c06a7a15bcecdbf70b611a13b789c5925dc17.
Pipeline SHA-256: b3ec6ada40b535c836d778d62766e62fcd08642304670ca3ecc6c08d1233fd7b.
Hai experiment_config.json giống nhau, bao gồm phiên bản thư viện và tham số.

## 4. Định nghĩa chỉ số

Với r_i là hạng của nguyên nhân thật trong bảng hạng đầy đủ của case i:

- Top-1 = số case r_i=1 chia N.
- Top-3 = số case r_i<=3 chia N.
- MRR = trung bình 1/r_i. Trường hợp không có dự đoán hoặc nguyên nhân không nằm trong tập ứng viên đóng góp 0.

Case khó, không có cảnh báo, thiếu lịch sử hoặc thiếu đủ chân trời quan sát không bị xóa để nâng chỉ số. Lỗi kỹ thuật được tách riêng; pipeline chỉ công bố số liệu tổng hợp khi không còn lỗi kỹ thuật.

## 5. Validation

| Detector | Phương pháp | N | Trúng Top-1 | Trúng Top-3 | Top-1 | Top-3 | MRR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| median_mad | baseline | 10 | 2 | 4 | 20.0% | 40.0% | 0.4043 |
| median_mad | graph | 10 | 3 | 4 | 30.0% | 40.0% | 0.4686 |
| isolation_forest | baseline | 10 | 2 | 3 | 20.0% | 30.0% | 0.3826 |
| isolation_forest | graph | 10 | 2 | 4 | 20.0% | 40.0% | 0.4100 |

## 6. Test — kết quả chính

| Detector | Phương pháp | N | Trúng Top-1 | Trúng Top-3 | Top-1 | Top-3 | MRR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| median_mad | baseline | 20 | 5 | 11 | 25.0% | 55.0% | 0.4617 |
| median_mad | graph | 20 | 8 | 11 | 40.0% | 55.0% | 0.5450 |
| isolation_forest | baseline | 20 | 5 | 8 | 25.0% | 40.0% | 0.4358 |
| isolation_forest | graph | 20 | 7 | 11 | 35.0% | 55.0% | 0.5050 |

So với baseline trên cùng detector:

- Median/MAD + graph tăng Top-1 từ 5/20 lên 8/20, tương đương +15 điểm phần trăm; Top-3 giữ 11/20; MRR tăng khoảng 0.0833.
- IF + graph tăng Top-1 từ 5/20 lên 7/20 (+10 điểm phần trăm); Top-3 từ 8/20 lên 11/20 (+15 điểm phần trăm); MRR tăng khoảng 0.0692.
- Hạng nguyên nhân với Median/MAD: graph cải thiện 4 case, giữ nguyên 15, không tạo hạng ở 1 case; không có case hạng nguyên nhân bị giảm trong tập test này.
- Hạng nguyên nhân với IF: graph cải thiện 7 case, giảm ở 2 case, giữ nguyên 10; 1 case không có dự đoán.

Mức kỳ vọng của xếp hạng ngẫu nhiên trên tập ứng viên hiện có là khoảng 13.57% Top-1 và 40.71% Top-3 khi giữ case không có dự đoán trong mẫu số. Đây là kỳ vọng lý thuyết có điều kiện theo độ phủ ứng viên, không phải một baseline ngẫu nhiên đã được chạy nhiều seed. Kết quả 55% Top-3 chỉ cho thấy chênh lệch mô tả trên tập nhỏ này.

## 7. Case thiếu độ phủ thời gian

RCA_0002 — re2ob_checkoutservice_cpu_2:

- Thời điểm injection: 1708475361000 ms.
- Khoảng đánh giá được định trước: [1708475361000, 1708475541000) ms.
- Dữ liệu cạnh–cửa sổ sau xử lý chỉ phủ đến khoảng 39 giây sau injection; không đủ 180 giây.
- eligible_edges=9, nhưng full_eval_horizon_observed=false.
- Cả bốn tổ hợp được giữ trong bảng kết quả với candidate_count=0, Top-1=0, Top-3=0 và reciprocal_rank=0.
- Trạng thái xử lý complete nghĩa là xử lý kỹ thuật hoàn tất; không có nghĩa case có đủ dữ liệu để dự đoán.

Không loại case này sau khi thấy kết quả test. Nếu muốn thay đổi quy tắc thời gian, cần khai báo một thí nghiệm khác và báo cáo riêng.

## 8. Phân tích theo loại lỗi trên test

| Lỗi | Detector | Phương pháp | N | Top-1 | Top-3 | MRR |
| --- | --- | --- | --- | --- | --- | --- |
| cpu | median_mad | baseline | 10 | 30.0% | 60.0% | 0.4917 |
| cpu | median_mad | graph | 10 | 40.0% | 60.0% | 0.5583 |
| cpu | isolation_forest | baseline | 10 | 40.0% | 40.0% | 0.5017 |
| cpu | isolation_forest | graph | 10 | 40.0% | 60.0% | 0.5317 |
| delay | median_mad | baseline | 10 | 20.0% | 50.0% | 0.4317 |
| delay | median_mad | graph | 10 | 40.0% | 50.0% | 0.5317 |
| delay | isolation_forest | baseline | 10 | 10.0% | 40.0% | 0.3700 |
| delay | isolation_forest | graph | 10 | 30.0% | 50.0% | 0.4783 |

Mỗi nhóm loại lỗi chỉ có 10 case. Kết quả theo nhóm có độ phân giải 10 điểm phần trăm cho mỗi case, cần diễn giải thận trọng.

## 9. Tình huống trình bày demo

### Ví dụ graph giúp ưu tiên đúng nguyên nhân

RCA_0012 — currencyservice, lỗi delay, repetition 3. Với IF, nguyên nhân từ hạng 3 ở baseline lên hạng 1 khi có graph. Cả hai vẫn trúng Top-3, nhưng graph thay đổi ưu tiên điều tra. Có thể mở thư mục RCA_0012 trong ZIP test để xem labels.csv, edge_diagnostics.csv và root_cause_top3.csv.

RCA_0027 — recommendationservice, lỗi CPU, repetition 3. Với Median/MAD, nguyên nhân từ hạng 2 lên hạng 1.

### Ví dụ cần giữ để phân tích hạn chế

RCA_0001 ở validation: checkoutservice, lỗi CPU. Median/MAD xếp hạng 6 ở baseline và 7 khi có graph; IF xếp hạng 6 ở cả hai. Median latency của cạnh frontendservice→checkoutservice tăng khoảng 2.03%, nhưng cần đối chiếu biến động normal và điểm detector để giải thích mức bất thường. Không suy ra nguyên nhân chỉ từ chênh lệch latency tuyệt đối.

RCA_0005 ở test: checkoutservice, lỗi delay. Với IF, graph làm nguyên nhân từ hạng 2 xuống hạng 3. Tình huống này minh họa graph không cải thiện mọi case.

Các ví dụ được chọn để giải thích hành vi, không dùng thay cho chỉ số trên toàn bộ tập test.

## 10. Kiểm tra kết quả đã thực hiện

- ZIP đọc được; đủ 10/20 case, tương ứng 40/80 dòng case–detector–phương pháp.
- Đối chiếu nhãn với manifest và khoảng injection; kiểm tra case validation/test tách biệt.
- Tính lại hạng nguyên nhân, Top-1, Top-3 và reciprocal rank từ bảng ranking đầy đủ; tổng hợp lại khớp CSV được xuất.
- Kiểm tra khóa ứng viên không trùng, thứ hạng liên tục, điểm hữu hạn và sắp giảm dần.
- Baseline/graph giữ cùng ứng viên và A(v), điểm graph khớp công thức 0.6*A+0.4*P.
- Đọc điểm calibration normal từ Parquet, tính lại quantile 0.95 khớp thresholds.json. Điểm ở phần train được giữ thiếu.
- Xác nhận cấu hình validation/test giống nhau, đồng thời phát hiện và giữ nguyên case thiếu đủ thời gian quan sát.

Đây là audit output được cung cấp; không phải chạy lại toàn bộ quá trình thu thập telemetry hoặc thí nghiệm chèn lỗi gốc.

## 11. Cách ghép vào báo cáo NT120

Tách rõ hai thí nghiệm:

1. Alibaba: ba ứng dụng, so sánh thứ hạng và demo trên dữ liệu không có nhãn nguyên nhân độc lập.
2. RCAEval: đánh giá Top-1/Top-3/MRR có nhãn, trên tập con 30 case CPU/delay của Online Boutique.

Không gọi các tỷ lệ đổi Top-1 trong Alibaba là accuracy. Không dùng kết quả RCAEval để gán độ chính xác cho Alibaba.

Đoạn kết luận có thể sử dụng:

“Trên tập con 20 case test có nhãn của RCAEval RE2-OB, phương pháp kết hợp graph đạt Top-1/Top-3/MRR lần lượt 40%/55%/0.545 với Median/MAD và 35%/55%/0.505 với Isolation Forest. So với baseline không graph, thứ hạng nguyên nhân được cải thiện ở một số case, nhưng có cả trường hợp giảm hạng. Kết quả được đánh giá trên khoảng sự cố biết trước, quy mô nhỏ và một hệ thống; một case thiếu đủ 180 giây dữ liệu vẫn được tính 0 trong mẫu số.”

## 12. Tệp bàn giao trong repo

- [Notebook RCAEval batch](../notebooks/04_rcaeval_localization_evaluation.ipynb): bản nguồn đã dùng để sinh kết quả; không nhúng output vào notebook.
- [Kết quả validation](../results/rcaeval/validation/) và [test](../results/rcaeval/test/): ZIP gốc đầy đủ và CSV/JSON xem nhanh.
- [Bảng tổng hợp 8 dòng](../results/rcaeval/validation_test_summary.csv).
- [Hướng dẫn tái lập và bố trí output](../results/rcaeval/README.md), [manifest kiểm tra tệp](../results/rcaeval/artifact_manifest.json).
- Giữ phiên bản thí nghiệm này cố định. Các cải tiến tiếp theo cần được đặt tên và đánh giá thành thí nghiệm riêng.

## Nguồn dữ liệu và mã

- RCAEval: https://github.com/phamquiluan/RCAEval
- Dataset tại revision đã dùng: https://huggingface.co/datasets/phamquiluan/RCAEval/tree/8b6c06a7a15bcecdbf70b611a13b789c5925dc17
- Nguồn TV2 và hàm xếp hạng TV3 theo các commit ở mục 3; không tuyên bố tái lập toàn bộ phương pháp trong paper RCAEval.
