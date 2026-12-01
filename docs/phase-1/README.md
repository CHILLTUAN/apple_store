# Nghiệm thu storefront Apple Store

## Kết quả

Ngày 01/12/2026. Baseline tại `2848e46` có 65 kiểm thử đạt. Nhánh `feat/apple-store-revamp` đã tồn tại ở cùng commit với `main` và `origin/main`. Tệp `AppleStore_Source.zip` là tệp chưa được Git theo dõi từ trước. Các endpoint khách hàng đang hoạt động chủ yếu nằm trong `app.py`, còn Admin và Sales dùng Blueprint riêng.

Trang chủ chọn sản phẩm tiêu điểm trong danh sách do SQL Server trả về, ưu tiên phiên bản còn hàng. Cấu hình số sản phẩm trên trang chủ tiếp tục lấy từ StoreSettings. Catalog theo danh mục giữ bộ chọn phiên bản, đổi ảnh, giá, trạng thái và đường dẫn chi tiết cùng lúc. Tìm kiếm, khoảng giá và sắp xếp dùng truy vấn backend. Ảnh thiếu dùng hình thay thế cục bộ. Header hỗ trợ bàn phím, menu mobile, tìm kiếm, giỏ, thông báo và liên kết theo vai trò.

Trang chi tiết, giỏ hàng, checkout, đăng nhập, đăng ký, đổi mật khẩu, hồ sơ, lịch sử, chi tiết đơn, hóa đơn và thông báo đã dùng giao diện mới. Khách có thể cập nhật số lượng, giữ nội dung khắc, yêu cầu thu cũ, tư vấn và chọn kỳ hạn trả góp. Chi tiết đơn trong tài khoản có nút in riêng. Màn hình xác nhận ngay sau đặt hàng vẫn gọi chức năng in sẵn có.

## Các lỗi nghiệp vụ đã sửa

| Tình huống | Hành vi sau thay đổi |
| --- | --- |
| Khách khác có liên kết hóa đơn | Truy vấn kiểm tra chủ đơn và trạng thái tài khoản. Hai URL chi tiết và xác nhận đều trả 404 cho khách khác. |
| Một đơn có nhiều dòng | Mỗi đơn tạo một thông báo tiếp nhận trong cùng transaction với đơn và các dòng hàng. |
| Hai POST xác nhận đồng thời | Khóa khách hàng và khóa duy nhất trong Orders bảo đảm hai yêu cầu cho cùng lần xác nhận nhận cùng mã đơn. |
| Hai khách mua sản phẩm cuối cùng | Checkout khóa sản phẩm theo thứ tự ID rồi tính lại số có thể bán. Cơ chế giữ hàng chờ duyệt và trừ tồn khi nhân viên duyệt tiếp tục hoạt động. |
| Giá hoặc số lượng thay đổi | Server đối chiếu giá SQL với bản báo giá đã ký. Khách xác nhận lại khi đổi giá. Giỏ giữ sản phẩm ngừng bán để khách tự xóa. |
| Khách đăng ký bỏ trống email | Chỉ mục duy nhất có điều kiện cho phép nhiều email NULL và vẫn bảo đảm email đã nhập là duy nhất. |
| Nạp seed ở database khác | Script dùng database đang chọn trong kết nối. |

Migration `database/sql/storefront_checkout_migration.sql` đã chạy trên database cấu hình trong workspace. Đã so sánh số bản ghi trước và sau ở Users, Products, Orders và OrderDetails. Seed và các đơn nghiệm thu chỉ chạy trong database riêng.

## Kết quả kiểm thử

| Kiểm tra | Kết quả |
| --- | --- |
| Unittest mặc định | 76/76 đạt, bao gồm Customer, Admin, Sales, CSRF, tồn kho, đăng ký và truy cập tài khoản. |
| Tích hợp trực tiếp với SQL Server | 3/3 đạt. Gửi lặp đồng thời trả cùng hóa đơn. Hai khách tranh đơn vị cuối cho một đơn thành công và một HTTP 409. Lỗi ghi thông báo hoàn tác cả địa chỉ, đơn và dòng hàng, đồng thời giữ giỏ. |
| Chromium với dữ liệu công khai từ database cấu hình | Đã duyệt trang chủ, Mac, tìm kiếm có và không có kết quả, chi tiết, đăng nhập, đăng ký và đổi mật khẩu ở chiều rộng 1440, 768, 390 và 320 px. Đã kiểm tra bộ lọc giá, chuyển phiên bản, ảnh, điều hướng bàn phím, menu mobile và độ rộng trang. |
| Chromium với SQL Server nghiệm thu | Đã đăng ký, đăng nhập, sửa địa chỉ, đổi màu, thêm hai phiên bản, cập nhật số lượng, chọn trả góp, thu cũ, tư vấn, đặt hàng, mở lại chi tiết, đánh dấu đọc, xóa thông báo và đăng xuất trên desktop 1440 px và mobile 390 px. Tài khoản thứ hai nhận 404 khi mở đơn của tài khoản đầu. |
| JavaScript và HTTP | Các lượt duyệt cuối không ghi nhận exception JavaScript, ảnh lỗi, lỗi HTTP ngoài dự kiến hoặc tràn ngang ở các trang và viewport đã kiểm tra. Hai tệp JS storefront đã qua `node --check`. |

Ảnh trang chủ lấy từ database cấu hình. Ảnh checkout dùng tài khoản và địa chỉ nghiệm thu. [Trang chủ desktop](home-desktop.png) · [Trang chủ mobile](home-mobile.png) · [Checkout desktop](checkout-desktop.png) · [Checkout mobile](checkout-mobile.png)

## Chạy local và nghiệm thu lại

Tại thư mục dự án, dùng Python 3.12, Microsoft ODBC Driver cho SQL Server và Windows Authentication. Môi trường hiện tại đã có `.venv` cùng kết nối database. Với môi trường mới, tạo virtualenv và cài các gói đã khóa trong requirements.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Cấu hình `DB_SERVER`, `DB_NAME`, `DB_DRIVER` và một `FLASK_SECRET_KEY` ổn định trong `.env` cục bộ. Máy nghiệm thu đang dùng khóa Flask tạm nên khởi động lại sẽ hết phiên đăng nhập. Với một database trống, chọn đúng database trong SSMS rồi chạy `schema.sql`. Chỉ dùng `seed.sql` để nạp dữ liệu mẫu vào database nghiệm thu trống. Với bản sao đang ở baseline, chạy `storefront_checkout_migration.sql` một lần.

```powershell
.\.venv\Scripts\python.exe -m flask --app app run
```

Mở [Apple Store local](http://127.0.0.1:5000/).

1. Từ trang chủ, mở tìm kiếm bằng bàn phím, nhập Mac, lọc giá, đổi cách sắp xếp. Vào danh mục Mac, đổi phiên bản và đối chiếu ảnh, giá, màu, dung lượng trên trang chi tiết.
2. Database cấu hình hiện có sáu danh mục và tất cả sản phẩm đang bán đều hết hàng. Để nghiệm thu đặt đơn thủ công, dùng bản sao database nghiệm thu và đặt số lượng dương cho hai phiên bản có sẵn qua trang quản trị.
3. Đăng ký khách hàng, nhập địa chỉ trong hồ sơ, thêm hai phiên bản vào giỏ, cập nhật số lượng và kiểm tra tổng. Chọn dịch vụ ở checkout rồi xác nhận. Đối chiếu đơn mới trong lịch sử và một thông báo tiếp nhận.
4. Mở liên kết chi tiết bằng tài khoản thứ hai để kiểm tra quyền sở hữu. Chạy hai bộ kiểm thử sau để lặp lại các tình huống lỗi và tranh chấp tồn kho.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p sql_checkout_integration.py -v
```

Bộ tích hợp cần tài khoản SQL có quyền tạo database trên instance thử nghiệm. Mỗi ca tự tạo database tên ngẫu nhiên, nạp schema và seed vào đó rồi dọn database do chính ca đó tạo.

## Phạm vi xác minh và Phase 2

- Luồng khắc chữ đã có regression test cho nội dung khắc, giới hạn tồn và ghi vào đơn. Dữ liệu công khai chỉ có MacBook nên chưa nghiệm thu bằng trình duyệt trên sản phẩm hỗ trợ khắc.
- Kiểm thử trình duyệt dùng Chromium. Safari, Firefox, thiết bị vật lý và đầu ra máy in thực tế chưa được kiểm tra. Trong automation, lệnh in được thay bằng hàm rỗng để có thể kiểm tra trang hóa đơn.
- Đề xuất Phase 2 ưu tiên giỏ hàng lưu theo khách hàng trong database. Phase 1 vẫn dùng session cookie, nên giỏ lớn phụ thuộc giới hạn kích thước cookie và không đồng bộ giữa thiết bị. Cũng cần thống nhất thời hạn giữ hàng cho đơn chờ duyệt để có thể trả lại tồn khi đơn bị bỏ quên.

## Danh sách tệp

| Phần | Tệp thay đổi |
| --- | --- |
| Flask và repositories | `app.py`, `database/product_repository.py`, `database/notification_repository.py` |
| SQL | `database/sql/schema.sql`, `database/sql/seed.sql`, `database/sql/storefront_checkout_migration.sql` |
| CSS và JS | `static/css/{base,header,footer,main,auth}.css`, `static/js/{main,checkout}.js` |
| Ảnh | `static/images/product-placeholder.svg` |
| Jinja chung và sản phẩm | `templates/{base,storefront,error}.html`, `templates/home/index.html`, `templates/products/{list,detail}.html`. Tìm kiếm dùng chung list.html, thay thế templates/products/search.html. |
| Mua hàng | `templates/cart/{index,checkout}.html`, `templates/orders/confirmation.html` |
| Tài khoản | `templates/auth/{fields,login,register,forgot_password}.html`, `templates/account/{nav,profile,edit,orders,notifications}.html` |
| Kiểm thử | `tests/{test_customer_account,test_customer_checkout,test_product_detail,sql_checkout_integration}.py` |
| Nghiệm thu | `docs/phase-1/README.md`, bốn ảnh PNG cùng thư mục |

Chạy `git diff --name-status 2848e46..HEAD` để xem từng đường dẫn và `git log --oneline 2848e46..HEAD` để đối chiếu các commit của Phase 1.
