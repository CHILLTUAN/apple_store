# Phase 2A · Backend và nghiệp vụ Apple Store

## Baseline và phạm vi

Ngày 01/12/2026, nhánh `feat/business-hardening` và nhánh tương ứng trên origin cùng bắt đầu tại `7741cf8`. Working tree ban đầu chỉ có tệp chưa theo dõi `AppleStore_Source.zip`. Baseline chạy lại đạt 76/76 unittest và 3/3 kiểm thử tích hợp SQL Server.

Truy vấn chỉ đọc trên database cấu hình xác nhận có khóa checkout nullable, các chỉ mục duy nhất có điều kiện cho checkout và email, cột ghi nhận trừ tồn, nội dung khắc và thiết lập homepage. Số phiên bản đang bán có tồn vật lý dương là 0. Mọi thao tác nghiệm thu ghi dữ liệu đều chạy trên database tạo riêng. Phase 2A chưa chạy migration trên database dùng chung.

## Lỗi đã sửa

| Đường nghiệp vụ | Thay đổi |
| --- | --- |
| Checkout và duyệt đơn | Checkout vẫn giữ chỗ theo từng product_id. Tổng tiền vượt kiểu DECIMAL của Orders bị chặn trước khi ghi đơn. Duyệt đơn xác minh nhân viên đang hoạt động ngay trong transaction. |
| Nhân viên thao tác đồng thời | Khóa biến thể theo thứ tự ID rồi khóa đầu đơn. Kiểm tra trạng thái mà người thao tác vừa xem. Gửi lặp cùng kết quả giữ nguyên tồn và thông báo. Đường gọi repository của Admin trước đây trùng tên hàm route. Đã tách tên và giữ chính sách cấm Admin xử lý đơn. |
| Sửa sản phẩm | Trước đây form có thể ghi đè số tồn đã thay đổi sau khi duyệt đơn, hoặc đặt tồn thấp hơn lượng đang giữ. Luồng lưu chung khóa đúng biến thể, đối chiếu tồn gốc và kiểm tra số lượng đã giữ trước khi cập nhật. |
| Sản phẩm, danh mục và ảnh | Kiểm tra giá hữu hạn đúng DECIMAL(18,2), biên INT, độ dài cấu hình, danh mục còn hoạt động, slug và phiên bản trùng. Kiểm tra phần mở rộng và chữ ký định dạng ảnh. Khi thao tác lưu thất bại, rollback SQL và dọn ảnh vừa tải lên. |
| Tài khoản | Trước đây xóa tài khoản guest có thể xóa lịch sử đơn đã hủy. Giờ giữ cả đơn, dòng hàng và tài khoản đã phát sinh đơn. Form sửa và tạo dùng chung quy tắc dữ liệu. Email hoặc username trùng được báo lỗi. Khóa tập quản trị viên đang hoạt động và kiểm tra lại người thao tác khi ghi quyền. |
| Doanh thu | Trước đây các đơn chờ duyệt đã được tính vào doanh thu. Nay dashboard và báo cáo tính doanh số đơn đã giao, dùng tổng đã lưu và đơn giá từng dòng lúc mua. Số đơn vận hành vẫn có thể bao gồm đơn đang xử lý. |
| Cấu hình và request | Bắt buộc khóa ký session từ environment, đặt SameSite=Lax, HttpOnly và tùy chọn Secure cho HTTPS. Chặn cache ở các trang tài khoản, quản trị và form được bảo vệ. CSRF không hợp lệ có ký tự Unicode được từ chối bằng HTTP 400. Đích quay lại sau đăng nhập giới hạn theo vai trò. |

## Bảng chuyển trạng thái

| Trạng thái hiện tại | Đích hợp lệ ở Phase 1 | Phase 2A và tác động trong transaction |
| --- | --- | --- |
| Chờ duyệt | Đang chuẩn bị, Đã hủy | Giữ hai đích. Duyệt trừ tồn một lần nếu `stock_committed=0`, ghi cờ và tạo thông báo duyệt. Từ chối đơn đang giữ chỗ giải phóng phần giữ. |
| Đang chuẩn bị | Đang giao, Đã giao, Đã hủy | Giữ cả đường hoàn thành trực tiếp mà giao diện Staff đang dùng. Hủy hoàn số đã trừ. |
| Đang giao | Đã giao, Đã hủy | Hoàn thành tạo thông báo giao xong. Hủy hoàn số đã trừ. |
| Đã giao | Không có đích tiếp theo | Trạng thái cuối. |
| Đã hủy | Không có đích tiếp theo | Trạng thái cuối. |

Cùng trạng thái là một lần gửi lại thành công và không tạo tác dụng phụ. Đích khác phải khớp trạng thái nguồn và bảng trên. Cả khóa sản phẩm, cập nhật Order, thay đổi tồn và ghi notification đều nằm trong một transaction. Đơn cũ có `stock_committed=1` được xử lý theo số đã trừ, kể cả khi mang trạng thái chờ duyệt. Nội dung và quyền xem thông báo tiếp tục gắn với customer sở hữu đơn.

Tồn có thể bán bằng tồn vật lý trừ tổng số lượng trong các đơn chưa hủy có `stock_committed=0`. Mỗi biến thể là một product_id. Phê duyệt chuyển phần giữ chỗ sang trừ tồn vật lý. Từ chối đơn chưa trừ tồn chỉ giải phóng phần giữ. Khi hủy đơn đã trừ tồn, hệ thống cộng lại số lượng của từng dòng và xóa cờ trong cùng lần commit.

## Thanh toán và phân quyền

Checkout ghi nhận phương thức khách chọn, bao gồm COD, chuyển khoản, thẻ, MoMo và trả góp. Giá, phí và tổng xuất hóa đơn do backend xác định. Duyệt, giao và hủy đơn không tự chuyển `payment_status` sang đã thanh toán. Báo cáo là doanh số hàng đã giao phân theo ngày đặt ban đầu. Hệ thống chưa có sổ đối soát tiền thực thu hoặc ngày ghi nhận thanh toán.

- Customer chỉ truy cập hồ sơ, chi tiết đơn, hóa đơn và thông báo của chính mình. Đăng ký công khai tạo role 3. CSRF áp dụng cho các POST thay đổi trạng thái.
- Sales Staff đang hoạt động, role 2, quản lý danh mục, biến thể và xử lý đơn. Actor lấy từ session đã được đối chiếu với Users. Repository xác minh lại trước khi chuyển trạng thái.
- Admin đang hoạt động, role 1, quản lý người dùng và quyền, xem sản phẩm và doanh thu. Giữ các route xử lý đơn, hóa đơn và sửa kho của Admin ở trạng thái 404 theo phân quyền Phase 1.
- Giữ cơ chế tạo và kiểm tra hash của Werkzeug. SQL dùng tham số cho giá trị, danh sách cột sắp xếp được chọn từ bảng cố định. Jinja tiếp tục escape nội dung HTML. Tệp raster được lưu bằng tên do server sinh. Đã rà soát template và JS cho các chỗ tắt escape hoặc ghi HTML trực tiếp.

## Migration và tương thích

`database/sql/business_integrity_migration.sql` chỉ thêm bốn CHECK cho tồn, giá sản phẩm, số lượng và đơn giá dòng đơn. Migration kiểm tra cả dữ liệu hiện hữu trong một transaction, có thể chạy lại. Nếu có giá trị cũ vi phạm, SQL Server từ chối migration. Người vận hành cần rà soát các dòng đó trước khi xin duyệt áp dụng. Schema cho database mới đã chứa các CHECK này.

Source Phase 1 dùng được với các CHECK khi ghi dữ liệu hợp lệ. Source cũ chưa truyền checkout_key vẫn có thể tạo đơn với giá trị NULL trong schema Phase 1. Tính chống gửi trùng yêu cầu chạy backend đã có khóa checkout. Không cần cài migration Phase 2A để chạy kiểm tra nghiệp vụ trong ứng dụng trên schema Phase 1. Các thay đổi cho form Staff và định nghĩa doanh thu được ghi trong [hợp đồng cho Claude và Tuấn](backend-contracts.md).

## Database demo riêng

Từ thư mục dự án, dùng PowerShell, SQL Server, ODBC Driver và Windows Authentication. Với môi trường Python mới, tạo `.venv` và cài `requirements.txt`. Đặt `DB_SERVER`, `DB_DRIVER` và `DB_NAME` trong environment hoặc `.env`. Đặt khóa Flask một lần. Lệnh sau chỉ tạo khóa trong tệp cục bộ nếu chưa có và không in giá trị khóa.

```powershell
.\.venv\Scripts\python.exe -c "import secrets; from dotenv import dotenv_values, set_key; dotenv_values('.env').get('FLASK_SECRET_KEY') or set_key('.env', 'FLASK_SECRET_KEY', secrets.token_hex(32))"
```

Máy workspace đã được cấu hình khóa riêng. Khi phục vụ qua HTTPS, đặt `SESSION_COOKIE_SECURE=1`. Đổi khóa sẽ hết hiệu lực các cookie và liên kết xác nhận đã ký bằng khóa cũ.

Tạo một database **mới** cho mỗi lần diễn tập từ đầu. Nhập tên instance nghiệm thu khi PowerShell hỏi. Các lệnh sau chỉ nạp seed sau khi tạo thành công database tên riêng.

```powershell
$demoServer = Read-Host 'SQL Server instance dành cho demo'
$demoDb = 'AppleStore_Demo_' + [guid]::NewGuid().ToString('N')
sqlcmd -S $demoServer -E -C -b -d master -Q "CREATE DATABASE [$demoDb]"
if ($LASTEXITCODE -ne 0) { throw 'Tạo database demo thất bại' }
foreach ($file in 'schema.sql', 'seed.sql', 'demo_stock.sql') {
    sqlcmd -S $demoServer -E -C -b -f 65001 -d $demoDb -i "database/sql/$file"
    if ($LASTEXITCODE -ne 0) { throw "Nạp $file thất bại" }
}
$env:DB_SERVER = $demoServer
$env:DB_NAME = $demoDb
.\.venv\Scripts\python.exe -m flask --app app create-admin
.\.venv\Scripts\python.exe -m flask --app app run
```

Seed demo đặt tồn vật lý là 5 cho ba phiên bản MacBook đã có (ID 2, 6, 8). Script kiểm tra tên database và từ chối khởi tạo lại sau khi có đơn đầu tiên. Đăng nhập Admin để tạo tài khoản nhân viên. Đăng ký Customer để đặt mua rồi dùng Staff duyệt, giao hoặc hủy đơn. Các biến DB đặt trong cửa sổ PowerShell chỉ áp dụng cho tiến trình chạy từ cửa sổ đó.

## Kiểm thử và giới hạn

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -p sql_checkout_integration.py -v
```

Unittest bao phủ xác thực, quyền theo vai trò, truy cập chéo, CSRF, giá và số lượng, trạng thái cuối, form cũ, khắc chữ và thanh toán. Bộ SQL chạy trên database tên ngẫu nhiên riêng cho từng ca và dọn sau khi kết thúc. Các ca gồm hai checkout cùng khóa, tranh đơn vị cuối, hai nhân viên cùng duyệt/hủy, rollback khi ghi thông báo thất bại, so sánh báo cáo Admin/Staff, bảo toàn lịch sử guest, kiểm tra seed demo và chạy lại migration. **Kết quả trên phiên bản bàn giao: 85/85 unittest và 12/12 kiểm thử tích hợp SQL Server đạt, 0 thất bại, 0 bỏ qua.**

- Đơn chờ duyệt giữ hàng cho đến khi Staff xử lý. Nhóm cần thống nhất thời hạn, điều kiện gia hạn và nội dung thông báo trước khi thêm cơ chế hết hạn.
- Giỏ vẫn lưu trong cookie phiên. Đổi mật khẩu chưa thu hồi tất cả cookie trên các thiết bị khác. Quyền vận hành được đọc lại từ Users. Hệ thống chưa tích hợp thu tiền thật.
- Hóa đơn giữ đơn giá và số lượng tại thời điểm mua. Tên sản phẩm và mô tả biến thể hiện lấy từ danh mục. Nếu cần lưu nguyên tên lịch sử, cần thêm snapshot riêng.
- Đã kiểm tra các hợp đồng HTTP và Jinja bằng Flask test client. Chưa chạy lại nghiệm thu trực quan cho giao diện Admin/Staff đang được phát triển ở nhánh khác.
