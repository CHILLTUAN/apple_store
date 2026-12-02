# Tài liệu tích hợp — Phase 2C: Sales Staff Dashboard Redesign

## 1. Tổng quan thay đổi

Giao diện khu vực nhân viên bán hàng (`/staff/*`) được tách hoàn toàn khỏi stylesheet của Admin (`admin.css`) sang `static/css/staff.css` và `static/js/staff.js`, áp dụng ngôn ngữ thiết kế tối giản của Apple Store (`#FFFFFF`, `#F5F5F7`, `#1D1D1F`, `#86868B`, `#0071E3`).

Mọi endpoint, phương thức HTTP, tên biến Jinja2 và tên trường form trong `routes/sales.py` đều được giữ nguyên 100%.

## 2. Danh sách chức năng Staff đã nâng cấp

1. **Khung giao diện & Điều hướng (`templates/staff/base.html`, `static/css/staff.css`, `static/js/staff.js`)**
   - Tách CSS/JS riêng cho Staff, không dùng chung với Admin.
   - Sidebar cố định trên desktop và drawer trượt đầy đủ toàn bộ menu (kể cả `Cài đặt` và `Về cửa hàng`) trên màn hình nhỏ (`<= 960px`), hỗ trợ phím `Escape` và quản lý focus.
   - Skip link `#staff-main`, focus ring rõ ràng (`:focus-visible`), hiển thị tài khoản `g.sales_staff` và form đăng xuất `POST /logout` kèm `csrf_token`.
   - Flash messages phân biệt `success` / `error`, có nút đóng thủ công; thông báo `success` tự ẩn sau 5 giây, `error` giữ nguyên để nhân viên kịp xử lý.
2. **Tổng quan bán hàng (`templates/staff/dashboard.html`)**
   - Làm nổi bật thẻ **Đơn chờ duyệt** (`stats.pending_orders`) với trạng thái nhấn mạnh khi có đơn cần duyệt và nút `Xử lý ngay`.
   - Hiển thị 4 chỉ số thực từ Backend (`pending_orders`, `orders_today`, `revenue_today`, `revenue_month`) — không tạo dữ liệu giả.
   - Thanh tác vụ nhanh dẫn tới các route sẵn có (`/staff/orders`, `/staff/products/new`, `/staff/categories`, `/staff/reports`).
   - Bảng 8 đơn gần đây không bị hủy với status badge đồng nhất và nút mở nhanh chi tiết/hóa đơn.
3. **Danh sách & Xử lý đơn hàng (`templates/staff/orders.html`)**
   - Giữ nguyên bộ lọc server-side (`q`, `from_date`, `to_date`) và nút đặt lại khi đang lọc.
   - Bổ sung thanh lọc nhanh client-side theo trạng thái trên **dữ liệu đã tải** kèm chú thích phạm vi (*tối đa 250 đơn mới nhất, không gồm đơn đã hủy*).
   - Mỗi thao tác chuyển trạng thái nằm trong `<form method="post">` độc lập (không nested form) kèm `csrf_token`.
   - Giữ nguyên luồng trạng thái từ Backend:
     - `Chờ duyệt` → nút `Duyệt đơn` (`Đang chuẩn bị`) và `Không duyệt` (`Đã hủy`, có hộp thoại xác nhận).
     - `Đang chuẩn bị` → nút `Hoàn thành đơn` (`Đã giao`, có xác nhận) và `Hủy giao` (`Đã hủy`, có xác nhận).
     - `Đang giao` → dropdown `status_options['Đang giao']` và nút `Cập nhật` kèm xác nhận khi hoàn tất hoặc hủy.
   - Chống double-submit trong `staff.js` bằng cơ chế khóa nút gửi sau khi xác nhận `confirm()`, đồng thời bảo toàn `name`/`value` của nút được nhấn (`submitter`) qua input ẩn tạm thời.
4. **Chi tiết đơn hàng & In hóa đơn (`templates/staff/invoice.html`)**
   - Hiển thị rõ thông tin khách hàng (`full_name`, `phone`, `email`), địa chỉ giao hàng, trạng thái đơn, phương thức & trạng thái thanh toán, danh sách sản phẩm kèm màu sắc, nội dung khắc laser (`engraving_text`), phí vận chuyển, tổng thanh toán (dùng nguyên giá trị từ Backend) và ghi chú đơn hàng.
   - Stylesheet `@media print` ẩn sidebar, topbar, footer, flash và nút điều khiển (`.no-print`), định dạng trang giấy sạch, tránh ngắt dòng sản phẩm giữa trang.
5. **Sản phẩm, Danh mục, Báo cáo & Cài đặt (`products.html`, `product_form.html`, `categories.html`, `category_form.html`, `reports.html`, `settings.html`)**
   - Lọc nhanh client-side cho danh sách sản phẩm đã tải (Tất cả / Còn hàng / Hết hàng / Đang bán / Đã ẩn).
   - Xem trước ảnh hiện tại và ảnh vừa chọn trên form thêm/sửa sản phẩm và danh mục.
   - Báo cáo bán hàng có thêm nút chọn nhanh khoảng ngày (Hôm nay / 7 ngày qua / Tháng này) điền vào form lọc GET hiện có.

## 3. Yêu cầu Backend (nếu muốn mở rộng ở pha sau)

Trong phạm vi Phase 2C, Backend không thay đổi và toàn bộ giao diện hiện tại hoạt động với dữ liệu Backend hiện có. Nếu mở rộng ở pha tiếp theo, Backend có thể cân nhắc bổ sung:
- Lọc trạng thái đơn hàng (`status`) và phân trang trực tiếp bằng SQL trên `/staff/orders` để áp dụng cho toàn bộ lịch sử thay vì 250 đơn mới nhất.
- Thống kê số lượng đơn theo từng trạng thái (`Đang chuẩn bị`, `Đang giao`, `Đã giao`, `Đã hủy`) trên `/staff/` nếu muốn hiển thị thêm card thống kê theo trạng thái.
- Route riêng hoặc bổ sung `status_options` vào context của `/staff/orders/<id>/invoice` nếu muốn cho phép duyệt/chuyển trạng thái ngay trong màn hình chi tiết đơn.

## 4. Giới hạn đã biết (Known Limitations)

- **Chưa kiểm thử runtime Flask / SQL Server**: Môi trường bàn giao mã nguồn hiện tại không có tiến trình Flask và SQL Server đang chạy để kiểm thử end-to-end; cần chạy `unittest` và kiểm thử thủ công theo checklist bên dưới khi tích hợp vào repo.
- **Chưa kiểm thử máy in vật lý**: Bố cục `@media print` được thiết kế theo chuẩn CSS print, chưa in thử trên máy in vật lý thực tế.
- **Phạm vi lọc nhanh client-side**: Thanh chip trạng thái trên `/staff/orders` và `/staff/products` chỉ lọc trên tập bản ghi đã được Backend trả về ở lần tải trang hiện tại.

## 5. Checklist kiểm thử thủ công (Manual Verification Checklist)

1. Chạy bộ kiểm thử tự động:
   ```powershell
   .\.venv\Scripts\python.exe -m unittest tests/test_sales_auth.py tests/test_staff_ui.py -v
   ```
2. Đăng nhập bằng tài khoản nhân viên bán hàng (`role = 2`), kiểm tra chuyển hướng vào `/staff/`.
3. Kiểm tra trang **Tổng quan** (`/staff/`): đối chiếu số `Đơn chờ duyệt`, `Đơn hôm nay`, doanh thu và liên kết tới `/staff/orders`, `/staff/orders/<id>/invoice`.
4. Kiểm tra trang **Đơn hàng** (`/staff/orders`):
   - Tìm theo mã đơn/tên khách và lọc theo `from_date` / `to_date`.
   - Thử các chip lọc trạng thái client-side và nút đặt lại bộ lọc.
   - Thực hiện `Duyệt đơn` (từ `Chờ duyệt` → `Đang chuẩn bị`), `Hoàn thành đơn`, và `Không duyệt` / `Hủy giao` (kiểm tra hộp thoại xác nhận, double-submit và flash message).
5. Kiểm tra trang **Hóa đơn / Chi tiết đơn** (`/staff/orders/<id>/invoice`):
   - Đối chiếu đầy đủ sản phẩm, màu sắc, nội dung khắc laser, phí giao hàng, tổng tiền, ghi chú.
   - Nhấn `In / Lưu hóa đơn` (`Ctrl+P`) và kiểm tra bản xem trước in không còn sidebar, topbar, nút bấm.
6. Kiểm tra **Sản phẩm**, **Danh mục**, **Báo cáo bán hàng** (các nút chọn nhanh ngày), **Cài đặt** (`/staff/settings`).
7. Kiểm tra responsive tại `1440px`, `768px`, `390px`: mở/đóng menu drawer trên mobile, nhấn `Escape` để đóng, kiểm tra điều hướng bằng phím `Tab` và xác nhận không bị tràn ngang trang.

## Cập nhật tích hợp Phase 2A

Bản patch sửa đổi đã đối chiếu backend `816e683`. Xem `INTEGRATION_REVIEW.md` để biết các thay đổi bổ sung và phạm vi kiểm tra thực tế. Các mô tả cũ ở trên về doanh thu cần hiểu theo hợp đồng mới: doanh số chỉ tính đơn đã giao; số đơn vận hành không gồm đơn hủy. Chưa xác minh Flask/SQL Server hay Chromium runtime cho bản patch này.
