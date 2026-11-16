# Phát hiện bất thường độ trễ và khoanh vùng dịch vụ trong microservices

> Tài liệu mô tả bài toán và sơ đồ lời gọi cho đồ án NT120.
> Trạng thái: đề xuất triển khai; chưa phải báo cáo kết quả thực nghiệm.

## 1. Bối cảnh và vấn đề

Một ứng dụng microservices được chia thành nhiều dịch vụ nhỏ. Khi xử lý một yêu cầu, các dịch vụ có thể gọi và chờ kết quả từ những dịch vụ khác.

Ví dụ, Frontend gọi dịch vụ Đơn hàng, Đơn hàng gọi Thanh toán và Kho hàng. Nếu Thanh toán xử lý chậm, Đơn hàng có thể phải chờ và Frontend cũng trả kết quả chậm theo. Vì vậy, dịch vụ có độ trễ cao chưa chắc là nơi khởi phát vấn đề.

Nhóm phân tích dữ liệu lời gọi để phát hiện những khoảng thời gian chậm bất thường, sau đó kết hợp quan hệ gọi để xếp hạng các dịch vụ cần kiểm tra trước.

## 2. Mục tiêu và câu hỏi nghiên cứu

- **Phát hiện bất thường:** Khi nào độ trễ tăng bất thường và quan hệ gọi nào bị ảnh hưởng?
- **Khoanh vùng:** Những dịch vụ nào nên được ưu tiên kiểm tra?
- **So sánh:** Kết hợp đồ thị lời gọi có giúp xếp hạng tốt hơn chỉ sử dụng điểm bất thường không?

Kết quả khoanh vùng là danh sách ứng viên hỗ trợ điều tra, không phải bằng chứng khẳng định quan hệ nhân quả.

## 3. Đầu vào, xử lý và đầu ra

| Thành phần | Nội dung dự kiến |
| --- | --- |
| Dữ liệu | Một phần Alibaba Microservices v2022, chọn sau khi kiểm tra dữ liệu mẫu |
| Thông tin cần có | Thời gian, dịch vụ gọi, dịch vụ được gọi và độ trễ; xác minh tên cột, đơn vị và mức tổng hợp từ dữ liệu thực tế |
| Tiền xử lý | Kiểm tra thiếu/trùng, xử lý bản ghi không hợp lệ và tổng hợp theo cửa sổ thời gian |
| Đặc trưng | Thống kê latency và số lượng lời gọi; lựa chọn cụ thể sau khi khảo sát dữ liệu |
| Detection | Baseline median/MAD; thử nghiệm Isolation Forest nếu dữ liệu phù hợp |
| Localization | So sánh xếp hạng chỉ theo điểm bất thường với xếp hạng kết hợp đồ thị lời gọi |
| Đầu ra | Khoảng thời gian cảnh báo, điểm bất thường, biểu đồ latency, call graph và Top-3 dịch vụ cần kiểm tra |

## 4. Sơ đồ lời gọi minh họa

Sơ đồ sau minh họa một ứng dụng thương mại điện tử. Đây không phải kiến trúc đã được xác nhận từ dữ liệu Alibaba.

```mermaid
flowchart TD
    U["Người dùng"] --> F["Frontend"]
    F --> O["Dịch vụ Đơn hàng"]
    O --> P["Dịch vụ Thanh toán"]
    O --> I["Dịch vụ Kho hàng"]
    P --> G["Cổng thanh toán"]
    I --> D["Cơ sở dữ liệu tồn kho"]
```

- Mũi tên `A → B` nghĩa là A gọi B: A là **caller**, B là **callee**.
- Frontend gọi Đơn hàng; Đơn hàng gọi Thanh toán và Kho hàng.
- Sơ đồ thể hiện quan hệ phụ thuộc, chưa quy định lời gọi chạy tuần tự hay song song.
- Chỉ vẽ chiều gọi; phản hồi quay về phía dịch vụ gọi.
- Người dùng, cổng thanh toán và cơ sở dữ liệu được thêm để giải thích bối cảnh. Khi dựng graph thực tế, chỉ dùng các thực thể và quan hệ có thể xác minh trong dữ liệu.

Với graph thực tế, mỗi nút đại diện cho một dịch vụ và mỗi cạnh có hướng đại diện cho quan hệ caller–callee. Có thể gắn số lượng lời gọi, thống kê latency và điểm bất thường theo từng cửa sổ thời gian lên cạnh.

## 5. Ví dụ tình huống bất thường

Các số liệu dưới đây hoàn toàn là minh họa, không phải kết quả đo từ dataset.

| Quan hệ gọi | Latency bình thường | Khi xảy ra vấn đề |
| --- | ---: | ---: |
| Frontend → Đơn hàng | 200 ms | 2.500 ms |
| Đơn hàng → Thanh toán | 100 ms | 2.300 ms |
| Đơn hàng → Kho hàng | 50 ms | 55 ms |

Nhánh Thanh toán tăng độ trễ rõ rệt trong khi nhánh Kho hàng gần như ổn định. Hệ thống phân tích nên ưu tiên kiểm tra Thanh toán và các thành phần phía sau nó.

Chưa thể kết luận Thanh toán là nguyên nhân: cổng thanh toán hoặc đường truyền cũng có thể gặp vấn đề. Nếu có dữ liệu lời gọi từ Thanh toán đến cổng thanh toán, nhóm phân tích thêm cạnh này để khoanh vùng.

## 6. Các bước triển khai

| Bước | Việc cần làm | Đầu ra |
| --- | --- | --- |
| 1 | Mở mẫu dữ liệu, đọc schema, xác minh đơn vị và tình trạng nhãn | Bảng mô tả dữ liệu và phạm vi mẫu |
| 2 | Làm sạch, tổng hợp theo thời gian, khảo sát latency và dựng graph | Bảng đặc trưng, biểu đồ và graph |
| 3 | Xây median/MAD, thử Isolation Forest, chọn ngưỡng trên validation | Điểm bất thường và cảnh báo |
| 4 | Xây hai cách xếp hạng: không graph và có graph | Top-3 ứng viên kèm lý do |
| 5 | So sánh trên cùng tập sự cố và phân tích trường hợp sai | Bảng đánh giá và nhận xét |
| 6 | Tích hợp notebook demo và hướng dẫn chạy | Mã nguồn, notebook, báo cáo và slide |

## 7. Phạm vi và phương án đánh giá

- Tập trung vào bất thường độ trễ, không coi mọi bất thường là tấn công mạng.
- Dùng một mẫu dữ liệu phù hợp tài nguyên máy; không yêu cầu triển khai lại toàn bộ hạ tầng Alibaba.
- Xác minh riêng nhãn thời điểm sự cố và nhãn dịch vụ nguyên nhân. Có nhãn bất thường không đồng nghĩa có nhãn nguyên nhân.
- Nếu có nhãn phù hợp, đánh giá detector bằng precision, recall và F1; đánh giá khoanh vùng bằng tỷ lệ sự cố có dịch vụ nguyên nhân nằm trong Top-1/Top-3.
- Nếu thiếu nhãn, không tự công bố độ chính xác trên dữ liệu chưa được xác minh. Cần bổ sung thực nghiệm có nguyên nhân biết trước hoặc giới hạn ở phân tích tình huống và nêu rõ hạn chế.
- Nếu dùng dữ liệu bất thường tổng hợp, báo cáo riêng kết quả này; không xem đó là bằng chứng về khả năng tìm nguyên nhân trong sự cố thực tế.
- Giữ cùng detector và cùng tập sự cố khi so sánh hai phương pháp xếp hạng để đánh giá đóng góp của graph.
- Chia dữ liệu theo thời gian khi phù hợp; chỉ học tham số tiền xử lý và mô hình trên tập train, chọn ngưỡng trên validation và đánh giá cuối trên test.

## 8. Checklist bắt đầu

- [ ] Mở được một mẫu dữ liệu nhỏ.
- [ ] Giải thích được các cột, đơn vị và ý nghĩa mỗi dòng.
- [ ] Xác minh có hay không có nhãn bất thường và nhãn nguyên nhân.
- [ ] Vẽ được latency của một cặp caller–callee theo thời gian.
- [ ] Dựng được call graph nhỏ từ dữ liệu thật.
- [ ] Thống nhất cửa sổ thời gian, đặc trưng đầu vào và cách đánh giá.

## 9. Sản phẩm cuối kỳ dự kiến

1. Tài liệu mô tả dữ liệu và tiền xử lý.
2. Notebook EDA, biểu đồ latency và call graph.
3. Mã nguồn detector và phương pháp xếp hạng dịch vụ.
4. Bảng so sánh phương pháp, điều kiện thí nghiệm và các hạn chế.
5. Notebook demo: chọn khoảng thời gian, xem cảnh báo và Top-3 dịch vụ cần kiểm tra.
6. README hướng dẫn chạy, báo cáo và slide thuyết trình.
