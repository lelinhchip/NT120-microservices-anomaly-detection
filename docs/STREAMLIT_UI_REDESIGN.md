# Thiết kế giao diện Streamlit NT120

Giao diện trước đặt thống kê, detector, RCA, biểu đồ và benchmark trên cùng một trang. Khi trình chiếu, người xem phải cuộn qua các phần phụ mới thấy được đồ thị và ứng viên. Dashboard mới chia nội dung theo bốn bước của phiên phân tích.

| Trang | Nội dung chính |
| --- | --- |
| **Overview** | Nguồn, phạm vi, khoảng test, số dịch vụ, cạnh, edge-window, cảnh báo, incident và chất lượng dữ liệu. Tỷ lệ cảnh báo có mẫu số là các edge-window được chấm. |
| **Anomaly Detection** | Số cạnh/cửa sổ đã chấm và chưa chấm, ngưỡng và cảnh báo của từng detector có sẵn. Chọn cạnh rồi xem độ trễ và điểm qua thời gian. |
| **Root Cause Analysis** | Chọn chế độ hồi cứu theo incident, first-alert hoặc toàn bộ test. Đồ thị caller → callee nằm cạnh Top-3, với timeline, giải thích, đối chiếu nhãn RCAEval và xuất CSV phía dưới. |
| **Evaluation** | Đọc CSV từ `results/` để trình bày Top-1, Top-3, MRR, phân tích lỗi, ablation và thay đổi thứ hạng Multi-hop trên Alibaba. |

Sidebar giữ nguồn dữ liệu, phạm vi, detector, nút **Chạy phân tích** và trạng thái xử lý. Thiết lập tải tệp và checkpoint nằm trong các phần mở rộng. Streamlit chỉ dựng trang đang xem. `st.session_state` giữ lượt phân tích gần nhất cho mỗi nguồn trong phiên trình duyệt. Đổi trang, detector hoặc phương pháp RCA dùng lại điểm đã tính. Đổi incident gọi lại hàm xếp hạng cho khoảng được chọn khi cần. Bộ lọc cạnh chỉ đổi hình vẽ. Chế độ Alibaba nạp checkpoint sẵn có, và nút huấn luyện cục bộ vẫn nằm trong cấu hình nâng cao.

## Chạy trên Windows

Từ thư mục gốc repo:

```powershell
py -3.10 -m venv streamlit_demo\.venv
.\streamlit_demo\.venv\Scripts\python.exe -m pip install -r streamlit_demo\requirements.txt
.\streamlit_demo\.venv\Scripts\python.exe -m streamlit run streamlit_demo/app.py --server.address 127.0.0.1 --server.port 8512
```

Mở [http://127.0.0.1:8512](http://127.0.0.1:8512). Có thể dùng `streamlit_demo\RUN.cmd` sau khi cài môi trường. Trên macOS/Linux, xem [README của demo](../streamlit_demo/README.md).

## Luồng trình bày

1. Chọn **Dữ liệu mẫu RCAEval**, ca `RCA_0006`. Ở **Overview**, giới thiệu khoảng quan sát và đổi detector để so sánh KPI.
2. Mở **Anomaly Detection** và chọn cạnh. Đối chiếu latency, điểm và ngưỡng Median/MAD với Isolation Forest.
3. Mở **Root Cause Analysis**. Chọn incident, lần lượt xem Graph V1, Graph V2c và Multi-hop. Chuyển sang first-alert để xem cùng incident tại cửa sổ đầu tiên. Rê chuột trên cạnh hoặc nút để xem chi tiết. Mở bằng chứng, đánh dấu đối chiếu nhãn thật của ca và xuất ranking nếu cần.
4. Ở **Evaluation**, so sánh known interval và first-alert trên cùng detector và split. Chọn **Alibaba · Multi-hop** để xem tỷ lệ thay đổi thứ hạng trên tập không nhãn.
5. Với Alibaba live demo, chọn **Alibaba · Mô hình đã lưu**, giữ **Mẫu test 180 giây**, rồi nhấn **Chạy phân tích**. Mẫu đi kèm có 67 edge-window và 9 cảnh báo Isolation Forest.

## Tệp triển khai

- Điều hướng và quản lý nguồn dữ liệu — `streamlit_demo/app.py`, `alibaba_view.py`, `data_session.py`.
- Các trang — `overview_view.py`, `detection_view.py`, `graph_view.py`, `evaluation_view.py`.
- Trình bày — `components.py`, `call_graph.py`, `rca_compare.py`, `.streamlit/config.toml`.
- Chạy và bàn giao — `streamlit_demo/RUN.cmd`, `check_ui.py`, README và tài liệu này.

## Kiểm thử và giới hạn

- **53 unit test** và ba script `check_demo.py`, `check_alibaba.py`, `check_ui.py` thành công trên Python 3.10 với Streamlit 1.50. AppTest xác nhận chuyển trang hay chỉnh lựa chọn RCA không gọi lại detector. Luồng Alibaba không gọi `fit`.
- Đối chiếu phiên bản trước và sau trên ba ca RCAEval, một CSV và mẫu Alibaba. Điểm và ngưỡng detector, cờ cảnh báo, ranh giới incident, toàn bộ ranking và bằng chứng cạnh đều trùng với cùng đầu vào và cấu hình ở ba chế độ RCA. Các CSV đánh giá, thuật toán, checkpoint và notebook giữ nguyên.
- Chrome kiểm tra bốn trang ở 1920×1080 và 1366×768. Bài kiểm tra trình duyệt dùng CSV hợp lệ, CSV sai trường, dữ liệu không cảnh báo, Alibaba và tải tệp ranking/bằng chứng thực tế.
- Phiên tải tệp và phân tích thuộc về trình duyệt hiện tại. Đồ thị đầy đủ có thể dày với ứng dụng lớn, nên mặc định giới hạn vùng lân cận. Đường Multi-hop giải thích hỗ trợ xếp hạng từ topology tham chiếu. Alibaba thiếu nhãn nguyên nhân để tính accuracy.
