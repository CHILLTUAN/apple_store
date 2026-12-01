# Phase 2B — Admin UI Revamp

Baseline: AppleStore_Phase2A.zip (commit do người dùng cung cấp: `816e683`).

## Phạm vi
- Layout Admin độc lập, navigation SVG, skip link, active page, logout POST/CSRF luôn hiển thị kể cả trên mobile. Flash lỗi giữ nguyên cho tới khi người dùng đóng.
- Tổng quan: 3 thẻ chỉ số thực, biểu đồ tháng dựa trên dữ liệu server, liên kết đúng trang đang hỗ trợ.
- Sản phẩm: chỉ xem danh sách/tồn vật lý, tìm kiếm và đặt lại bộ lọc. Không thêm CRUD hoặc truy cập danh mục/đơn hàng: các endpoint này bị guard Admin từ chối trong baseline.
- Người dùng: tìm/lọc, tạo/sửa, phân quyền, xóa theo quyền hiện tại; giải thích tài khoản có lịch sử đơn hàng không thể xóa, có thể khóa. Không thay đổi các quy tắc phía server. Email/phone/address NULL render thành chuỗi rỗng.
- Doanh thu: diễn giải đúng là doanh số hàng đã giao, theo ngày đặt; không đồng nghĩa tiền đã thu. Bảng phiên bản tính theo giá tại thời điểm mua. Không thêm số liệu giả.
- CSS/JS riêng (`admin-revamp.css`, `admin-revamp.js`) để không sửa các tài nguyên cũ đang dùng chung. Các template Admin không được Backend cho truy cập giữ nguyên.

## Tệp trong patch (đường dẫn tính từ root)
- `templates/admin/base.html`
- `templates/admin/_icons.html` (mới)
- `templates/admin/dashboard.html`
- `templates/admin/products.html`
- `templates/admin/users.html`
- `templates/admin/user_form.html`
- `templates/admin/user_role_form.html`
- `templates/admin/revenue.html`
- `static/css/admin-revamp.css` (mới)
- `static/js/admin-revamp.js` (mới)
- `docs/phase-2b-admin/README.md` (tài liệu này)

## Tích hợp
1. Tích hợp Backend 816e683 vào nhánh `feat/apple-store-revamp` trước. Không reset hoặc force-push. Nếu branch UI tách từ 7741cf8, có thể review patch trên branch riêng từ baseline đó nhưng test tổng thể phải trên nhánh đã tích hợp backend mới.
2. Giải nén patch vào thư mục tạm, đối chiếu danh sách tệp, chỉ copy tệp nêu trên vào repository. Không ghi đè cả dự án.
3. Tích hợp Staff Patch V2 riêng. Hai patch không sửa chung đường dẫn. Giữ `expected_status`, `original_stock` của Staff V2.
4. Chạy `git diff --check`, `node --check static/js/admin-revamp.js`, `node --check static/js/staff.js`, và bộ unittest hiện có từ root, bằng `.venv\Scripts\python.exe -m unittest discover -s tests -v`. Chỉ chạy integration tests với database test theo hướng dẫn Phase 2A; không dùng DB chung để ghi dữ liệu kiểm thử.
5. Chạy Flask bằng `.venv\Scripts\python.exe -m flask --app app run` với FLASK_SECRET_KEY và database nghiệm thu đã cấu hình. Kiểm tra Admin, Staff, Customer. Không merge main cho tới khi review và test thực tế đạt.

## Kiểm tra đã thực hiện trong môi trường đóng gói
- Parse Jinja2: 8/8 template được sửa/thêm; đối chiếu các tham chiếu url_for với tên endpoint trong source Python, không trỏ tới route Admin bị chặn.
- Render bằng Jinja2 StrictUndefined với dữ liệu kiểm thử: 7/7 màn hình (dashboard, products, users, new user, edit user, role, revenue), 4/4 trạng thái dữ liệu rỗng. Kiểm tra CSRF cho POST, tên field quản lý tài khoản, và sản phẩm chỉ xem.
- `node --check`: PASS.
- Chromium offline với HTML render và CSS/JS thật được nhúng trực tiếp, không gọi Backend: 7 màn hình × 4 viewport (320, 390, 768, 1440), kiểm tra không tràn ngang toàn trang, không lỗi JS, nút logout hiển thị, password toggle và đóng flash. PASS.
- Chưa chạy Flask test client, toàn bộ unittest của repo, SQL Server integration hay browser E2E với server thật: môi trường đóng gói thiếu Flask/pyodbc và SQL Server. Không suy diễn kết quả offline thành E2E PASS.

## Nghiệm thu trên máy người dùng
- Login bằng Admin thật trên database demo; kiểm tra dashboard, sản phẩm, tìm kiếm, danh sách người dùng, bộ lọc, thêm/sửa tài khoản, phân quyền hợp lệ, khóa tài khoản, từ chối xóa tài khoản có lịch sử đơn.
- Kiểm tra các route CRUD sản phẩm/danh mục/đơn của Admin vẫn bị chặn. Customer và Staff không có quyền truy cập Admin.
- Đối chiếu doanh thu với đơn đã giao; không nhầm trạng thái thanh toán.
- Kiểm tra mobile 320/390, desktop, navigation, bảng cuộn ngang nội bộ, flash và logout.
- Chỉ dùng dữ liệu demo, không xóa tài khoản thật; không chạy migration trên database chung chưa được phê duyệt.
