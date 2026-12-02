# FILES_CHANGED — Phase 2C: Sales Staff Dashboard Redesign

Branch đích: `feat/staff-dashboard` (từ baseline `7741cf8`)

## Tệp chỉnh sửa
- `templates/staff/base.html` — Tách stylesheet/script riêng cho Staff (`css/staff.css`, `js/staff.js`), bổ sung skip link, điều hướng SVG nhất quán, mobile drawer navigation đầy đủ mục, trạng thái active và flash message có nút đóng.
- `templates/staff/dashboard.html` — Tái thiết kế tổng quan theo tác vụ ưu tiên (`pending_orders` nổi bật), thanh tác vụ nhanh tới các trang hiện có, bảng đơn hàng gần đây với status badge nhất quán và responsive mobile.
- `templates/staff/orders.html` — Nâng cấp danh sách đơn hàng với lọc server-side hiện có (`q`, `from_date`, `to_date`), thanh lọc nhanh client-side trên dữ liệu đã tải (có ghi chú rõ phạm vi 250 đơn mới nhất), badge trạng thái thống nhất, giữ nguyên form POST/CSRF riêng biệt cho từng thao tác chuyển trạng thái.
- `templates/staff/invoice.html` — Nâng cấp giao diện chi tiết đơn hàng kiêm hóa đơn chuẩn in ấn, trình bày rõ thông tin khách hàng, giao nhận, thanh toán, sản phẩm/màu/khắc laser, ghi chú và nút in.
- `templates/staff/products.html` — Nâng cấp danh sách sản phẩm với bộ lọc nhanh client-side trên dữ liệu đã tải (còn hàng/hết hàng/đang bán/đã ẩn), hiển thị tồn kho và trạng thái trực quan.
- `templates/staff/product_form.html` — Tối ưu bố cục form sản phẩm, xem trước ảnh hiện có và ảnh mới chọn trước khi tải lên.
- `templates/staff/categories.html` — Nâng cấp bảng danh mục có ảnh xem trước, slug, trạng thái và xác nhận xóa an toàn.
- `templates/staff/category_form.html` — Cải thiện form danh mục với xem trước ảnh và bố cục nhất quán.
- `templates/staff/reports.html` — Bổ sung nút chọn nhanh khoảng thời gian (Hôm nay, 7 ngày qua, Tháng này) điền vào `from_date`/`to_date` hiện có, giữ nguyên 2 bảng báo cáo thực từ Backend.
- `templates/staff/settings.html` — Đồng bộ giao diện cài đặt hệ thống theo design system Apple Store.

## Tệp thêm mới
- `templates/staff/_macros.html` — Macro dùng chung trong khu vực Staff: `staff_icon` (SVG) và `status_badge` (nhãn trạng thái đơn hàng nhất quán).
- `static/css/staff.css` — Stylesheet độc lập cho Sales Staff (Apple Store palette `#FFFFFF`, `#F5F5F7`, `#1D1D1F`, `#86868B`, `#0071E3`, responsive drawer, table/card layout và `@media print`).
- `static/js/staff.js` — Script độc lập cho Staff: mobile sidebar drawer + focus management, đóng/tự ẩn flash thành công, chống double-submit giữ nguyên `submitter` name/value, lọc nhanh client-side trên dữ liệu đã tải, xem trước ảnh upload và nút chọn nhanh ngày báo cáo.
- `tests/test_staff_ui.py` — Kiểm thử đơn vị cho giao diện Staff mới (CSS/JS tách biệt, điều hướng, badge trạng thái, form CSRF, print/detail view, không nested forms).
- `docs/phase-2c-staff/README.md` — Tài liệu tích hợp, danh sách nâng cấp, yêu cầu Backend, giới hạn và checklist kiểm thử thủ công.
- `docs/phase-2c-staff/FILES_CHANGED.md` — Danh sách tệp thay đổi.
