# Hợp đồng backend cho Admin và Sales Staff

Áp dụng cho nhánh `feat/business-hardening` dựa trên `7741cf8`. Endpoint, tên Blueprint, phương thức HTTP, CSRF và các biến Jinja hiện có được giữ nguyên.

| Người tích hợp | Màn hình | Điều cần giữ |
| --- | --- | --- |
| Tuấn · Sales Staff | Sửa sản phẩm | Gửi thêm hidden input `original_stock` bằng `product.stock_quantity` lúc mở form. `stock_quantity` vẫn là tồn vật lý mới. Nếu thiếu giá trị gốc, tồn đã thay đổi hoặc tồn mới thấp hơn lượng giữ chỗ, server giữ nguyên dữ liệu, render lại form và flash lỗi. Form tạo sản phẩm không cần trường này. |
| Tuấn · Sales Staff | Xử lý đơn | Các form gửi `order_status` như cũ và gửi thêm hidden input `expected_status` bằng `order.order_status` lúc hiển thị. Khi trạng thái đã đổi, server redirect về danh sách kèm flash. Gửi lại cùng đích đã đạt không ghi thêm. Backend vẫn nhận client cũ thiếu `expected_status` và áp dụng bảng chuyển trạng thái hiện tại. |
| Tuấn · Sales Staff | Dashboard và báo cáo | `orders_today` và `totals.order_count` đếm đơn chưa hủy. `revenue_today`, `revenue_month`, `totals.revenue`, danh sách sản phẩm bán chạy và doanh thu theo phiên bản chỉ tính đơn đã giao. |
| Claude · Admin | Dashboard và doanh thu | Các số tiền, thống kê tháng và sản phẩm bán chạy tính từ đơn đã giao. Mốc kỳ là ngày đặt. Đây là doanh số hàng đã giao. Trạng thái thu tiền là trường riêng. |
| Claude · Admin | Người dùng | Xóa tài khoản đã có bất kỳ đơn hàng nào sẽ redirect về danh sách kèm flash lỗi, kể cả tài khoản `guest_` chỉ có đơn đã hủy. Có thể khóa tài khoản khi cần ngừng truy cập. Admin vẫn chỉ xem danh sách sản phẩm. |

Hai tệp Staff có thay đổi là `templates/staff/product_form.html` và `templates/staff/orders.html`. Chỉ thêm input ẩn. Khi tích hợp UI đang phát triển song song, giữ các input này trong đúng từng form POST.

Giữ nguyên giá trị tiếng Việt của năm trạng thái. Gửi CSRF hiện tại cho mọi POST. Form mới chấp nhận ảnh raster trong các định dạng đã hỗ trợ, kiểm tra chữ ký đầu tệp và giới hạn tổng request 10 MiB.

Môi trường chạy ứng dụng cần `FLASK_SECRET_KEY` ổn định. Khi thiếu khóa, ứng dụng báo lỗi cấu hình lúc khởi động. Hướng dẫn cài đặt và database demo nằm trong [tài liệu nghiệm thu](business-hardening.md).
