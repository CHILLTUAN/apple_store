# Phase 3 · Tích hợp cuối và chuẩn bị demo

## Phạm vi và baseline

Nhánh tích hợp: `feat/apple-store-revamp`. Phase 1 (`7741cf8`) là tổ tiên của Backend Phase 2A (`816e683`); nhánh được fast-forward, không merge `main`. Hai patch Admin và Staff V2 được kiểm tra nội dung, sau đó tích hợp theo hai commit:

- `675f003` — Admin dashboard.
- `d549533` — Staff workspace V2.

Phase 3 thêm kiểm soát tương thích khi đổi trạng thái đơn, bộ khởi tạo database demo độc lập, kịch bản Chromium và tài liệu này. Chưa push nhánh Phase 3 hoặc tạo PR. Không có migration chạy trên database dùng chung.

## Tích hợp và sửa lỗi

- Admin dùng đúng quyền backend: quản lý tài khoản/quyền và xem sản phẩm, tồn kho, doanh thu; không nhận quyền CRUD Staff.
- Staff V2 giữ `original_stock`, `expected_status`, CSRF, xác nhận thao tác và trạng thái thanh toán riêng với doanh số. Backend nay yêu cầu `expected_status` trong form chuyển trạng thái và trả HTTP 400 nếu thiếu hoặc không hợp lệ.
- Tài khoản demo được tạo với mật khẩu hash mới, truyền vào script lúc chạy; không có password hoặc connection string trong source, ảnh hay tài liệu.
- `database/connection.py` nhận tên database override để tạo/kiểm tra một DB mới mà không đổi target trong `.env`.

## Database demo riêng

Đã tạo database SQL Server mới: `AppleStore_Demo_Final_ec8292d21ea2`. Script chạy schema, migration Phase 1/2A, seed và tồn demo; tạo `demo_admin`, `demo_staff`, `demo_customer`. Tồn ban đầu của biến thể MacBook product ID 6 là 5. E2E đã bán một đơn được giao và tạo/hủy một đơn khác; tồn cuối là 4. Không có thông tin khách hàng thật.

Mật khẩu được tạo ngẫu nhiên và lưu cục bộ dưới dạng Windows DPAPI-protected CLIXML trong `%LOCALAPPDATA%\AppleStoreDemo\Phase3-1796135313303\`. Chỉ tài khoản Windows hiện tại có thể giải mã. Không đưa các file này vào Git hoặc chia sẻ. Để tạo database khác từ đầu, mở PowerShell tại repository:

```powershell
$env:DB_SERVER = 'TEN_SQL_SERVER_INSTANCE'
$env:DB_DRIVER = 'ODBC Driver 18 for SQL Server'
.\.venv\Scripts\python.exe -m scripts.create_demo
```

Lệnh hỏi ba mật khẩu; dùng mật khẩu dài tối thiểu 12 ký tự và lưu an toàn. Mỗi lần chạy tạo tên database mới, không ghi đè database có sẵn. SQL Server và Windows Authentication cần quyền `CREATE DATABASE`. Để chạy ứng dụng hoặc kiểm tra E2E, đặt `DB_NAME` thành đúng DB demo. Không đổi `.env` trỏ database dùng chung.

```powershell
$env:DB_NAME = 'AppleStore_Demo_Final_ec8292d21ea2'
.\.venv\Scripts\python.exe -m flask --app app run
```

## Kiểm thử đã chạy

| Kiểm tra | Kết quả |
| --- | --- |
| unittest discovery | 91 đạt, 0 lỗi, 0 bỏ qua |
| SQL Server integration | 12 đạt, 0 lỗi, 0 bỏ qua; mỗi ca tạo DB QA riêng và tự dọn |
| Browser E2E | Chromium + Flask + SQL Server demo: đạt; 128 lượt render viewport, không HTTP/JS error, ảnh hỏng hoặc ngang tràn |
| Nghiệp vụ E2E | Khách tạo đơn; Staff duyệt và giao một đơn, hủy một đơn; notification và doanh thu Admin được đối chiếu DB |
| Hóa đơn | Print CSS và xuất PDF A4 qua Chromium; 65,048 bytes |
| Kiểm tra mã | Python compile, JavaScript parse, `git diff --check` |

Browser chạy các trang Customer, Admin và Staff ở 320, 390, 768, 1440 px. Kịch bản kiểm tra login/session riêng theo vai trò, sản phẩm/biến thể, giỏ và checkout, lịch sử đơn, notification và đánh dấu đã đọc, transition hợp lệ, doanh thu chỉ tăng khi giao thành công, form tạo/sửa user và role, CRUD category/product, setting Staff, dialog hủy/xóa, logout, ảnh và tràn ngang. Các ảnh màn hình desktop lưu trong [evidence](evidence/).

Chạy lại suite:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -X utf8 -m unittest tests.sql_checkout_integration -v
```

Để chạy Chromium E2E cần Node.js, package `playwright`, Chromium cài qua Playwright và SQL Server demo. Ví dụ trong workspace hiện tại:

```powershell
$env:DB_NAME = 'AppleStore_Demo_Final_ec8292d21ea2'
$env:NODE_PATH = 'D:/Project/BrewLite/node_modules'
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe tests/browser/phase3_browser.py
```

Runner hỏi mật khẩu nếu `PHASE3_demo_admin`, `PHASE3_demo_staff`, `PHASE3_demo_customer` chưa được đặt trong process environment. Kết quả đầu ra không in mật khẩu.

## Demo checklist

1. Mở storefront, duyệt danh mục và chọn biến thể còn hàng.
2. Đăng nhập Customer, thêm hàng vào giỏ và checkout.
3. Mở lịch sử đơn và thông báo; xác nhận đơn đang chờ duyệt.
4. Đăng nhập Staff bằng cửa sổ/session riêng; duyệt rồi hoàn thành đơn. Thử đơn khác và hủy để xem tồn được giải phóng.
5. Quay lại Customer kiểm tra trạng thái và notification cập nhật; in/lưu hóa đơn PDF.
6. Đăng nhập Admin: xem doanh thu đơn đã giao, quản lý tài khoản, trạng thái và role.
7. Đối chiếu SQL `Orders`, `OrderDetails`, `Products`, `CustomerNotifications`; doanh thu không đồng nghĩa tiền đã thu.

## Giới hạn và bàn giao

- Print được xác minh bằng Chromium PDF/print media; chưa kiểm tra máy in vật lý.
- Chưa tích hợp thu tiền thật, nên chuyển trạng thái giao hàng không xác nhận thanh toán.
- Chromium cần package/browser cài riêng; dependencies browser không thêm vào runtime Flask.
- Database demo hiện giữ lại để trình diễn. Sau hai lượt E2E, tồn product ID 6 là 3 (ban đầu 5); các lượt thử còn lại không để lại user/category/product QA. Không xóa trước khi hoàn thành demo; script tạo database mới cho lần tái tạo và không có lệnh overwrite.
- `AppleStore_Source.zip` ở repository root là tệp untracked đã tồn tại từ trước; giữ nguyên, không đưa vào commit.
- Bước tiếp theo là review diff, commit phần sửa/test/docs trên nhánh tích hợp. Push và PR chỉ thực hiện sau khi có xác nhận cho đúng repository và nhánh Phase 3.
