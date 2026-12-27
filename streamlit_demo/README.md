# Demo NT120 trên Streamlit

## Khởi động

Trên Windows, làm theo [hướng dẫn cài đặt ở README chính](../README.md#chạy-demo-streamlit). `RUN.cmd` ưu tiên `streamlit_demo\.venv`, sau đó tìm `F:\NT120-demo-env` trên Minato. Giữ cửa sổ lệnh mở khi trình bày. Dùng Ctrl+C để dừng tiến trình đã khởi động trong cửa sổ đó.

Trên Linux hoặc macOS, chạy từ thư mục gốc repo với Python 3.10.

```bash
python3.10 -m venv streamlit_demo/.venv
source streamlit_demo/.venv/bin/activate
python -m pip install -r streamlit_demo/requirements.txt
python -m streamlit run streamlit_demo/app.py --server.address 127.0.0.1 --server.port 8512
```

## Điều hướng dashboard

- **Overview** xem KPI, phạm vi và chất lượng dữ liệu.
- **Anomaly Detection** so sánh detector và xem biểu đồ theo từng cạnh.
- **Root Cause Analysis** chọn incident, phương pháp xếp hạng, graph, giải thích và xuất kết quả.
- **Evaluation** xem kết quả thực nghiệm đã lưu, gồm RCAEval, Failure Analysis, Ablation Study và Alibaba Multi-hop.

Sidebar dùng chung nguồn và detector đang quan sát. Dùng **Chạy phân tích** khi đổi dữ liệu đã tải hoặc muốn tính lại. [Thiết kế và kịch bản demo](../docs/STREAMLIT_UI_REDESIGN.md).

## Alibaba với mô hình đã lưu

1. Mở [chế độ Alibaba](http://127.0.0.1:8512/?mode=alibaba) và mở **Cấu hình nâng cao · mô hình Alibaba**. [current.json](models/current.json) ghi số mô hình, ngưỡng, phiên bản scikit-learn và SHA-256. Gói Joblib chứa cây đã học, trung vị train theo từng cạnh và đồ thị tham chiếu. Chỉ nạp model từ repo hoặc máy tin cậy.
2. Giữ **Mẫu test 180 giây** rồi nhấn **Chạy phân tích**. Ứng dụng đọc [67 dòng đầu vào](examples/Alibaba_IF_180s.csv) của `S_119467097` trong khoảng [1112100000, 1112280000) ms. Mỗi dòng thể hiện một cạnh trong cửa sổ 60 giây. Ứng dụng gọi `score_samples` trên mô hình đã lưu, giữ điểm khi độ trễ vượt trung vị train và cảnh báo khi điểm lớn hơn 0,5428344453688294. Kết quả dự kiến có 26 cạnh, 9 cảnh báo.
3. Ở **Root Cause Analysis**, chọn **Toàn bộ test · đối chiếu cũ** để so sánh Top-3 của phiên bản cũ. Baseline lần lượt là `MS_72770`, `MS_13141`, `MS_37691`. Đồ thị ưu tiên `MS_37691`, `MS_72770`, `MS_28758`. Đây là thứ tự kiểm tra đề xuất vì Alibaba thiếu nhãn nguyên nhân độc lập.
4. Với dữ liệu khác, chọn **Tải dữ liệu Alibaba mới** trong cùng chế độ. Dùng CSV hoặc Parquet có `service`, `caller`, `callee`, `window_start_ms`, `latency_median`. Mỗi tệp chỉ chứa một ứng dụng đã học, các mốc là bội số của 60000 từ 967680000 ms trở đi, theo cùng trục thời gian và đơn vị độ trễ gốc. Cạnh chưa có mô hình sẽ để trống điểm và bị loại khỏi xếp hạng.

| Mã ứng dụng | Số mô hình theo cạnh |
|---|---:|
| S_112291435 | 81 |
| S_119467097 | 39 |
| S_32048416 | 45 |

## Huấn luyện lại Alibaba khi cần

Demo có sẵn chạy được ngay sau khi cài thư viện. Để huấn luyện lại, đặt ba tệp `graph_latency.parquet`, `call_graph.parquet` và `experiment_config.json` trong `results/full_dataset_detection/`. Để đối chiếu toàn bộ, bổ sung `tv3_if_test.parquet` và `tv3_if_validation.parquet`. Lấy các tệp từ [bản TV2 đã dùng](https://github.com/lelinhchip/NT120-microservices-anomaly-detection/tree/9730bcc3342704a553a3d0d1c9dcfd0c7819991f/results/full_dataset_detection).

Từ thư mục gốc repo, nếu chưa có năm tệp trên, có thể lấy bằng Git mà vẫn giữ nguyên nhánh root-cause.

```bash
git fetch origin feature/anomaly-detection
git restore --source=9730bcc3342704a553a3d0d1c9dcfd0c7819991f --worktree -- results/full_dataset_detection/graph_latency.parquet results/full_dataset_detection/call_graph.parquet results/full_dataset_detection/experiment_config.json results/full_dataset_detection/tv3_if_test.parquet results/full_dataset_detection/tv3_if_validation.parquet
```

Mở **Cấu hình nâng cao · mô hình Alibaba** → **Huấn luyện và lưu trên máy**. Quy trình dùng 721.009 dòng train, 100 cây mỗi cạnh, seed 42 và phân vị 95% trên 254.213 dòng validation. Phiên bản mới nằm trong `streamlit_demo/.local_models/` và được ưu tiên khi nạp. Muốn quay về bản đi kèm, đổi tên thư mục này rồi tải lại trang. Thư mục `models/` giữ nguyên.

## RCAEval và chế độ tải tệp để chạy cả hai detector

1. Mở **Dữ liệu mẫu RCAEval**, chọn RCA_0006. Ứng dụng tự chạy từ độ trễ, không lấy điểm từ CSV đã tính. Nhấn **Chạy phân tích** nếu muốn chạy lại.
2. Xem 294 cửa sổ theo cạnh, 24 cảnh báo Median/MAD và 38 cảnh báo Isolation Forest. Chọn Isolation Forest và **Toàn bộ test · đối chiếu cũ** để xem Top-3 Graph V1 cũ gồm checkoutservice, productcatalogservice và frontendservice. Chế độ mặc định tách incident nên Top-3 có thể khác. Mở Explainable RCA để xem các thành phần và bằng chứng cạnh.
3. Mở biểu đồ recommendationservice → productcatalogservice, xem giây 18. Một detector vượt ngưỡng và một detector không vượt ngưỡng. Bật đối chiếu nhãn sau khi đã xếp hạng.
4. Chọn **Tải tệp CSV hoặc Parquet**. Riêng trên Minato, thử F:\NT120-demo-env\examples\fresh.csv (lời gọi mô phỏng, 5 giây) hoặc RCA_0006.csv (đã chia theo phase). Nhấn **Chạy phân tích**. Đổi detector để so sánh Top 3. Tải điểm và bảng xếp hạng CSV.
5. Trên Minato, thử Dùng tệp lịch sử riêng. Chọn new.parquet cho **Dữ liệu phân tích** và history.csv cho **Lịch sử bình thường** trong cùng thư mục examples. Đây là hai phần của RCA_0006.

## Dữ liệu bên ngoài

- CSV UTF-8 hoặc Parquet. Một tệp tối đa 50 MB và 500.000 dòng. Cột service nếu có dùng để chọn ứng dụng. Chọn tối đa 300 cạnh đủ điều kiện cho một lần chạy.
- Dữ liệu cửa sổ cần caller, callee, window_start_ms, latency_median. Mỗi cạnh có một dòng trên mỗi mốc. Tất cả thời gian là số nguyên mili giây. Dùng cùng đơn vị độ trễ trong cả hai tệp. Tùy chọn phase có ba giá trị train, calibration, test theo thời gian, cũng chấp nhận validation thay cho calibration và fault thay cho test.
- Dữ liệu lời gọi cần caller, callee, timestamp_ms, latency_ms. Ứng dụng căn cửa sổ theo bội số độ dài cửa sổ từ mốc 0 và lấy trung vị. Cột phase không được giữ khi gộp. Với hai tệp, dùng cùng độ dài và cách căn cửa sổ.
- Nếu đưa vào một tệp không có phase, chọn tỷ lệ mốc cuối dành cho test, mặc định 20%. Khi dùng hai tệp, toàn bộ tệp mới là test. Lịch sử phải sớm hơn đoạn kiểm tra và đại diện cho vận hành bình thường. Dữ liệu lịch sử tự chia theo các mốc thời gian duy nhất, khoảng 2/3 train và 1/3 hiệu chỉnh. Cần tối thiểu 60 cửa sổ train và 20 cửa sổ hiệu chỉnh trên từng cạnh. Cạnh thiếu lịch sử sẽ được báo và loại khỏi phân tích.
- Ứng dụng tự tách các chuỗi cửa sổ liên tiếp có cảnh báo; chọn incident và chế độ xếp hạng. Tải ranking của khoảng đang chọn. Không cần nhãn nguyên nhân hoặc điểm detector. Kết quả gắn với phiên trình duyệt, hãy tải CSV để lưu lại.

## Cách tính khi chạy cả hai detector

engine.py gọi trực tiếp mã trong src/detection và src/localization của nhóm. Mỗi lần bấm chạy đều tính lại Median/MAD với tối đa 30 cửa sổ quá khứ (tối thiểu 20) và fit Isolation Forest theo cạnh với 100 cây, seed 42, đặc trưng latency_median. IF chỉ giữ điểm khi độ trễ cao hơn trung vị train. Với từng detector, ngưỡng chung là phân vị 95% của điểm hiệu chỉnh trên các cạnh đủ lịch sử. Điểm lớn hơn ngưỡng mới tạo cảnh báo.

Nếu có cảnh báo, TV3 lấy điểm lớn nhất của từng cạnh trên khoảng đang chọn (không nhất thiết toàn test) và chuẩn hóa min–max. Baseline dùng A. Xếp hạng đồ thị dùng R = 0,6 A + 0,4 P. U là giá trị lớn nhất của min(A của caller, điểm cạnh vào) trên các caller khác dịch vụ đang xét. P = 0,5 max(điểm vào lớn nhất − điểm ra lớn nhất, 0) + 0,5 U. Trường hợp đồng điểm sắp theo tên. Không có cảnh báo thì không xếp hạng. Top 3 là gợi ý điều tra, không phải xác suất nguyên nhân.

## Kiểm thử

Mở PowerShell tại thư mục gốc và chạy bằng môi trường vừa cài.

```powershell
.\streamlit_demo\.venv\Scripts\python.exe streamlit_demo\check_alibaba.py
.\streamlit_demo\.venv\Scripts\python.exe streamlit_demo\check_demo.py
.\streamlit_demo\.venv\Scripts\python.exe streamlit_demo\check_ui.py
.\streamlit_demo\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Trên Minato có thể thay đường dẫn Python bằng `F:\NT120-demo-env\Scripts\python.exe`. Trên Linux hoặc macOS đã kích hoạt môi trường, dùng `python`.

`check_alibaba.py` chặn `fit()`, nạp lại mô hình và kiểm tra mẫu 180 giây, thứ hạng và cạnh chưa từng thấy. Khi đủ tệp đối chiếu, script kiểm tra thêm điểm và cờ trên toàn bộ validation/test. Nếu thiếu, script báo `SKIP` cho phần này. `check_demo.py` đối chiếu ba ca với ZIP RCAEval trong repo và thử dữ liệu người dùng tải lên.

## Bổ sung demo RCA V2

Demo so sánh V1 với V2a (temporal), V2b (graph coverage), V2c (kết hợp), giữ nguyên detector và checkpoint. Sau khi chạy hai detector ở Dữ liệu mẫu/Tải tệp mới hoặc nạp model Alibaba, mở **Root Cause Analysis** để xem Top-3 theo phương pháp, bảng so sánh, thành phần A/P và bằng chứng cạnh. Với file đã chia cửa sổ, chọn đúng độ dài cửa sổ đầu vào (ví dụ RCAEval 5 giây, Alibaba 60 giây) và mốc căn theo lưới. Chưa có nhãn thật trên Alibaba nên thay đổi hạng không được diễn giải là tăng accuracy. Nhãn ca RCAEval chỉ đưa vào UI đối chiếu khi người dùng bật tùy chọn; ranking không dùng nhãn.

Kiểm thử giữ nguyên `check_demo.py` và `check_alibaba.py`, bổ sung kiểm tra tập ứng viên V2 và điểm nằm trong [0,1]. Xem thêm [thiết kế](../docs/TV3_DEVELOPMENT_PLAN.md) và [kết quả](../docs/TV3_V2_RESULTS.md).

## RCA Graph Dashboard, incident, Multi-hop

1. Chọn detector; bảng incident và timeline được xây dựng riêng cho detector đó. Mốc nối tiếp có cảnh báo mới thuộc cùng incident; mốc thiếu hoặc không cảnh báo ngắt episode.
2. Chọn **Theo incident · hồi cứu**, **Tại cảnh báo đầu tiên**, hoặc **Toàn bộ test · đối chiếu cũ**. First-alert chỉ dùng cửa sổ đầu tiên, mặc dù timeline mang tính điều hướng hồi cứu.
3. Chọn Graph V1 (mặc định), V2 hoặc Multi-hop. Top-3 cùng graph, bảng bằng chứng và explanation được tính cho cùng một khoảng. Không tô cạnh thiếu điểm thành bình thường; bộ lọc giới hạn số cạnh hiển thị và có tùy chọn xem toàn bộ. Ranking dùng đầy đủ dữ liệu của khoảng đã chọn.
4. Tải CSV ranking (kèm detector, ngưỡng, incident, chế độ, cận thời gian) và bằng chứng cạnh. Nhãn mẫu chỉ đối chiếu, không phải nhãn của từng episode.
5. Mở **Evaluation** để đối chiếu số liệu RCAEval đã lưu từ notebook 09 theo detector, split và giao thức. Không xem đây là accuracy của file upload.

```bash
python -m unittest discover -s tests
python streamlit_demo/check_ui.py
python scripts/evaluate_rca_multihop.py --overwrite
```

Xem [chi tiết thuật toán và giới hạn](../docs/TV3_DASHBOARD_MULTIHOP.md).
