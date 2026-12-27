# TV3 V2 — Báo cáo thực nghiệm và hướng dẫn tái lập

**Phạm vi:** bổ sung RCA trên code TV3 tại `2091b2bac0b3e2f5772e2389d59893a5ab9d67b5`; không sửa công thức V1 hay detector TV2, không huấn luyện lại model Alibaba. Dữ liệu TV2 lấy tại `6904a9338f4fd49db8161cf312024e924deaf3a8`. Kết quả RCAEval dùng 10 case validation và 20 case test đã được sử dụng trong báo cáo V1; đây là thí nghiệm hồi cứu, **không phải một tập test độc lập của V2**. Thiết kế ở [TV3_DEVELOPMENT_PLAN.md](TV3_DEVELOPMENT_PLAN.md).

## A. Failure analysis trên V1

Tái lập chính xác 120 kết quả (30 ca × 2 detector × 2 phương pháp), bao gồm cả ca `RCA_0002` không đủ horizon 180 giây. Root candidate coverage là 100% validation, 95% test ở cả hai detector. Trong 19 ca test đủ horizon có ranking và root trong tập ứng viên. Lỗi chủ yếu còn lại là xếp hạng, không phải mất root khỏi candidate list.

| Detector (test, n=20) | Hạng thật cải thiện với graph | Không đổi | Xấu hơn | Không xếp hạng |
|---|---:|---:|---:|---:|
| Median/MAD | 4 | 15 | 0 | 1 |
| Isolation Forest | 7 | 10 | 2 | 1 |

Ví dụ `RCA_0005`, IF, checkoutservice: baseline hạng 2 nhưng graph hạng 3. `RCA_0012`, IF, currencyservice: hạng 3 lên 1. `RCA_0027`, MAD, recommendationservice: hạng 2 lên 1. Xem bảng case-level, thành phần A/P, failure stage và chart tại `results/failure_analysis/`. Không dùng ví dụ cá biệt để khẳng định toàn bộ graph tốt hơn.

## B. Ablation

Quét alpha 0/.2/.4/.6/.8/1 trên validation. Chọn MRR cao nhất, sau đó Top3, Top1, gần alpha V1, rồi alpha cao hơn. Kết quả chọn MAD=0, IF=.8. Các alpha thử nghiệm này **không thay đổi cấu hình của demo/V2 (.6)**.

| Detector | Phương pháp | Test Top1 | Test Top3 | Test MRR |
|---|---|---:|---:|---:|
| MAD | V1 graph alpha .6 | 40% | 55% | .5450 |
| MAD | Validation-selected alpha 0 | 40% | 70% | .5717 |
| IF | V1 graph alpha .6 | 35% | 55% | .5050 |
| IF | Validation-selected alpha .8 | 30% | 45% | .4700 |

Validation-selected alpha không ổn định nhất quán giữa các detector. `results/ablation/component_comparison.csv` còn so sánh A-only, A+D, A+U, D-only, U-only, full. Ví dụ trên test cũ, D-only MAD đạt Top3 70%, U-only IF đạt Top3 70% nhưng các chỉ số khác có thể giảm. Không chọn cấu hình dựa vào các kết quả test này. Mọi dòng đều giữ cùng candidate universe và denominator.

## C. RCA V2: known-interval localization (RCAEval)

Ba biến thể V2 dùng alpha=.6 và temporal weights .5/.25/.25 cố định. Model và score giữ nguyên, graph lấy từ train; giữ mọi case planned. Top1/Top3 là tỷ lệ ca có root thật rank 1/≤3; MRR là trung bình nghịch đảo hạng thật, không xếp hạng thì 0.

### Validation (10 ca mỗi detector)

| Detector | Method | Top1 | Top3 | MRR |
|---|---|---:|---:|---:|
| MAD | Baseline | 20% | 40% | .4043 |
| MAD | Graph V1 | 30% | 40% | .4686 |
| MAD | V2a temporal | 40% | 40% | .5102 |
| MAD | V2b coverage | 30% | 40% | .4652 |
| MAD | V2c combined | 40% | 40% | .5102 |
| IF | Baseline | 20% | 30% | .3826 |
| IF | Graph V1 | 20% | 40% | .4100 |
| IF | V2a temporal | 40% | 50% | .5483 |
| IF | V2b coverage | 20% | 40% | .4100 |
| IF | V2c combined | 40% | 50% | .5483 |

### Test đã quan sát (20 ca mỗi detector)

| Detector | Method | Top1 | Top3 | MRR |
|---|---|---:|---:|---:|
| MAD | Baseline | 25% | 55% | .4617 |
| MAD | Graph V1 | 40% | 55% | .5450 |
| MAD | V2a temporal | 45% | 50% | .5605 |
| MAD | V2b coverage | 40% | 55% | .5450 |
| MAD | V2c combined | 45% | 50% | .5605 |
| IF | Baseline | 25% | 40% | .4358 |
| IF | Graph V1 | 35% | 55% | .5050 |
| IF | V2a temporal | 45% | 50% | .5563 |
| IF | V2b coverage | 35% | 55% | .5108 |
| IF | V2c combined | 45% | 50% | .5567 |

**Diễn giải:** V2c tăng Top1 và MRR nhưng giảm Top3 của cả hai detector 5 điểm phần trăm (mỗi detector chỉ một ca). So với V1 graph, hạng thật MAD V2c tốt hơn 1 ca, xấu hơn 2, không đổi 16, không xếp hạng 1; IF tốt hơn 4, xấu hơn 6, không đổi 9, không xếp hạng 1. Coverage-only tác động nhỏ trong dữ liệu đã quan sát này. Kết quả cho thấy trade-off, không đủ bằng chứng chọn V2 làm phương pháp mặc định; giữ cả V1/V2 để kiểm tra. Mẫu chỉ là 5 loại dịch vụ và hai fault type của RCAEval, không suy rộng thành độ chính xác Alibaba.

Biểu đồ test: [comparison_test.png](../results/rca_v2/rcaeval/comparison_test.png). Dữ liệu kết quả: `results/rca_v2/rcaeval/{validation,test}/localization_summary.csv`, `all_case_results.csv`, `summary_by_fault.csv`, `rank_change_by_case.csv`, `top3.csv`, `rankings.csv`, `v1_regression_checks.csv` và `run_metadata.json` có checksum input/code.

## D. Detection → RCA tại first alert (fault-only replay)

Đã chạy `scripts/evaluate_rca_end_to_end.py` với 30 ca, cả hai detector và năm phương pháp. Dùng toàn bộ score `phase=fault` có sẵn sau calibration, tự tạo detected episode, xếp hạng ở thời điểm cửa sổ cảnh báo đầu tiên đóng (không dùng cửa sổ tương lai). Chỉ sau đó ghép episode one-to-one với nhãn trong 180 giây. Cả 10 ca validation và 20 ca test đều có episode phù hợp cho cả hai detector; median delay 8 giây. Đây là kết quả **replay fault-only**, không phải detection recall độc lập trên stream thực tế, vì dữ liệu ban đầu đã được tách phase theo injection time.

| Detector | Method | Test first-alert Top1 | Test first-alert Top3 | Test first-alert MRR |
|---|---|---:|---:|---:|
| MAD | Baseline | 25% | 70% | .5017 |
| MAD | Graph V1 | 40% | 70% | .5875 |
| MAD | V2a | 40% | 70% | .5850 |
| MAD | V2b | 40% | 70% | .5850 |
| MAD | V2c | 40% | 75% | .5892 |
| IF | Baseline | 20% | 70% | .4658 |
| IF | Graph V1 | 40% | 90% | .6208 |
| IF | V2a | 40% | 70% | .5850 |
| IF | V2b | 40% | 85% | .6167 |
| IF | V2c | 40% | 70% | .5850 |

Không tính precision/false positive khi nhãn không bao phủ toàn bộ stream: test có 543 MAD và 200 IF episode không ghép được (có thể trùng cảnh báo hoặc ngoài khoảng nhãn). Không gọi các episode đó là false positive. RCA_0002 trước đây thiếu horizon 180s vẫn được giữ; first-alert có thể xếp hạng trước khi stream kết thúc. Chỉ có một cửa sổ tại first alert nên temporal persistence chưa có nhiều thông tin. Không so trực tiếp chỉ số first-alert với bài known-interval 180 giây như hai thuật toán chạy cùng giao thức. Muốn đánh giá end-to-end thật cần stream mới gồm đoạn normal độc lập sau calibration, fault và nhãn đầy đủ. Xem [giao thức và schema input mới](end_to_end_evaluation.md), `results/end_to_end/rcaeval_replay/summary.csv` và các bảng chi tiết.

## E. Kết quả trên dữ liệu Alibaba thật từ TV2

Đã lấy bốn file score validation/test, call_graph và experiment_config trên nhánh TV2. Chạy cả **3 app × 2 detector × 2 split = 12 scope**. Tất cả 8.141 episode do detector phát hiện đều được xếp hạng; cả 12 kiểm tra hồi quy V1 đạt, so khớp chính xác interval và Top3 service/rank/score với kết quả V1 đã lưu (48.846 dòng Top3 V1). Không coi số episode này là số sự cố có nhãn thật; các detector có thể phát hiện cùng khoảng hoặc cảnh báo khác nhau.

| Split | Detector-specific episodes | V2c đổi Top1 so với V1 graph | V2c đổi tập Top3 so với V1 graph |
|---|---:|---:|---:|
| Validation | 4.180 | 1.112 (26,60%) | 1.761 (42,13%) |
| Test | 3.961 | 969 (24,46%) | 1.421 (35,87%) |

Ví dụ IF test S_119467097: 296 episode được xếp hạng, 182 episode (61,49%) đổi Top1 và 258 (87,16%) đổi tập Top3. Đây là **sự khác biệt thứ hạng**, không phải số ca dự báo đúng. Cần nhãn độc lập để kết luận phương pháp nào chính xác hơn. Mức coverage có thể giảm vì cạnh không đủ lịch sử, topology không được quan sát hoặc traffic thưa; không gán nguyên nhân cho thiếu score. `experiment_config.json` upstream có `manifest.verified=false` và `completed_shards=100`; dữ liệu handoff đã được đối chiếu với output V1/detector, nhưng TV3 không xác minh raw manifest nhiều TB.

Xem `results/rca_v2/alibaba/{validation,test}/unlabeled_ranking_summary.csv`, `top3_agreement.csv`, `v1_regression_checks.csv`, `detected_episodes.csv`, `rankings.parquet`, `top3.parquet`, `run_metadata.json`. Chạy `python scripts/evaluate_rca_v2.py --help` để xem tùy chọn xác minh lại với artifact V1 (`--verify-alibaba-v1`). Tất cả phép đánh giá sử dụng graph train-only và alpha cố định.

## F. Chạy lại các thí nghiệm

Chạy tại thư mục gốc, CPU, Python 3.10+ (đã kiểm tra Python 3.12). Không cần tải dataset gốc nhiều TB. Khi dùng model Alibaba .joblib phải cài đúng `streamlit_demo/requirements.txt` (scikit-learn 1.6.1).

```bash
python -m pip install -r requirements-tv3.txt
python scripts/analyze_rca_failures.py
python scripts/evaluate_rca_ablation.py
python scripts/evaluate_rca_v2.py --dataset rcaeval --split validation --output-dir results/rca_v2/rcaeval/validation --overwrite
python scripts/evaluate_rca_v2.py --dataset rcaeval --split test --output-dir results/rca_v2/rcaeval/test --overwrite
python scripts/evaluate_rca_end_to_end.py --rcaeval-root results/rcaeval --include-v2 --output-dir results/end_to_end/rcaeval_replay --overwrite
```

Bốn notebook 05–08 giúp xem và tái lập từng giai đoạn. Với Alibaba, lấy file output đã xử lý của TV2 (không phải tải shard raw). Có thể dùng `git archive` để không làm thay đổi nhánh TV3. Trong clone Git:

```bash
git fetch origin feature/anomaly-detection:refs/remotes/origin/feature/anomaly-detection
git archive --format=tar --output=tv2-artifacts.tar origin/feature/anomaly-detection results/full_dataset_detection
tar -xf tv2-artifacts.tar
python scripts/evaluate_rca_v2.py --dataset alibaba --split validation --output-dir results/rca_v2/alibaba/validation --verify-alibaba-v1 --overwrite
python scripts/evaluate_rca_v2.py --dataset alibaba --split test --output-dir results/rca_v2/alibaba/test --verify-alibaba-v1 --overwrite
```

Đường dẫn dữ liệu mặc định `results/full_dataset_detection`, có thể đổi qua `--input-dir`. Lệnh tổng hợp chạy cả ba app × hai detector. Có thể dùng `--app-scope S_119467097` và output riêng để thử nhanh một app. Thư mục input TV2 không được commit lại vào nhánh TV3.

### Chỉ xếp hạng từ score có sẵn

```bash
python scripts/rank_root_causes.py --scores results/full_dataset_detection/tv3_if_test.parquet --graph results/full_dataset_detection/call_graph.parquet --app-scope S_119467097 --detector isolation_forest --split test --window-ms 60000 --output-dir outputs/single_app_v2 --include-v2
```

CLI V1 mặc định không đổi; `--include-v2` mới bật thêm biến thể. Lệnh xuất full ranking, Top3, episodes và metadata, cùng candidate set.

### Kiểm thử và demo

```bash
python -m unittest discover -s tests -v
python -m pip install -r streamlit_demo/requirements.txt
python streamlit_demo/check_demo.py
python streamlit_demo/check_alibaba.py
python streamlit_demo/check_ui.py
python -m streamlit run streamlit_demo/app.py --server.port 8512
```

`check_demo` so khớp điểm, threshold và thứ hạng V1 với archive. `check_alibaba` xác nhận không gọi fit, đối chiếu detector test/validation nếu có file TV2, giữ mẫu 67/67 dòng và 9 cảnh báo. `check_ui` dùng Streamlit AppTest chạy hai luồng mẫu và model lưu. GUI so sánh Top3 và giải thích/độ phủ cả năm phương pháp, không dùng root label khi ranking.

## G. Kiểm chứng hồi quy detector và giao diện

Trong môi trường Python 3.12 với các phiên bản đúng như `streamlit_demo/requirements.txt`, `check_demo.py` tái tạo lại 3 case RCAEval × 2 detector, kiểm tra điểm, ngưỡng và ranking V1. `check_alibaba.py` chặn mọi lệnh fit và nạp model gốc: validation 254.213 dòng, test 251.134 dòng; cờ khác = 0 trên cả hai split; sai số tuyệt đối tối đa điểm IF = 1.11e-16. Số cảnh báo tương ứng 12.706 và 12.323; đây không phải accuracy.

Với mẫu `S_119467097` 180 giây (67 dòng, 9 cảnh báo), Top 3 V1 graph: `MS_37691`, `MS_72770`, `MS_28758`; V2c: `MS_72770`, `MS_28758`, `MS_33709`. Các đầu ra này được xác nhận khi replay checkpoint model Alibaba. Không có nhãn độc lập nên không đánh giá V2c đúng hơn. `check_ui.py` chạy thành công cả hai màn hình RCAEval và Alibaba.

Bộ kiểm thử tổng thể: 45/45 bài kiểm thử đạt (16 V1 cũ, 29 mới). Các notebook 05–08 đều được kiểm tra cấu trúc/cú pháp và chạy các cell Python; notebook 07 mặc định đọc kết quả đã có (bật biến RUN để tái chạy). Dữ liệu V1 lịch sử không bị thay thế.
