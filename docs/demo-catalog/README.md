# Tái tạo catalog Apple Store trong Windows CMD

Catalog minh họa của nhóm có 23 mẫu thuộc 6 danh mục, 42 biến thể và 34 biến thể còn hàng khi mới khởi tạo. Giá và tồn kho phục vụ trình diễn. Apple và TopZone không phát hành catalog này.

## Chuẩn bị

Mở CMD ở thư mục gốc của bản clone có bộ seed. Cần Python 3.12, SQL Server, Microsoft ODBC Driver 18 for SQL Server và Windows Authentication. Chọn instance SQL dành cho demo của thành viên. Nếu đã có virtualenv của dự án, bỏ qua bước cài đặt.

```cmd
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
set "DB_DRIVER=ODBC Driver 18 for SQL Server"
set /p "DB_SERVER=Nhap ten SQL Server instance demo cua ban: "
```

## Chọn database demo

Nếu đã có database demo Phase 3 với schema, sáu danh mục và tám biến thể Mac ban đầu, dùng ngay tên của database đó ở bước nạp catalog.

Nếu cần tạo một database riêng trên instance vừa chọn, chạy lệnh sau với tài khoản Windows có quyền tạo database. Công cụ Phase 3 cấp tên mới dạng `AppleStore_Demo_Final_...`, khởi tạo schema, tồn kho nền và hỏi mật khẩu cho ba tài khoản demo. Ghi lại tên database được in ra.

```cmd
.venv\Scripts\python.exe -X utf8 -m scripts.create_demo
```

## Nạp catalog

Nhập chính xác tên database demo riêng khi CMD hỏi. Seed yêu cầu đối số rõ ràng, kiểm tra tiền tố `AppleStore_Demo_` và đối chiếu kết quả `SELECT DB_NAME()` trước khi ghi. Tên sau tiền tố gồm chữ ASCII, số hoặc dấu gạch dưới.

```cmd
set "DB_NAME="
set /p "DB_NAME=Nhap ten day du cua database demo rieng: "
.venv\Scripts\python.exe -X utf8 -m scripts.seed_demo_catalog --database "%DB_NAME%"
```

Trên nền Phase 3 mới, lần đầu thêm 34 dòng Products và 34 dòng ProductImages, gồm cả adapter USB-C của V1. Trên nền đã nạp V1, lần đầu thêm 33 dòng ở mỗi bảng. Chạy lại cùng lệnh để kiểm tra kết quả `0 Products, 0 ProductImages inserted`. Seed kiểm tra SHA-256 của các ảnh local và ghi trong một transaction. SKU đã có giữ giá và tồn kho thực tế. Lỗi ảnh, xung đột SKU hoặc danh mục thiếu sẽ dừng lượt nạp.

Để mở ứng dụng, giữ nguyên cửa sổ CMD và tên database vừa chọn. Nếu đã cấu hình khóa Flask cho máy, dùng khóa hiện có. Nếu cần khóa mới cho phiên demo, lệnh `for` sau đặt khóa ngẫu nhiên trong tiến trình CMD hiện tại. Khi lưu lệnh vào file batch, đổi `%K` thành `%%K`.

```cmd
for /f %K in ('.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"') do @set "FLASK_SECRET_KEY=%K"
.venv\Scripts\python.exe -m flask --app app run
```

Truy cập http://127.0.0.1:5000 và đăng nhập bằng tài khoản demo của database vừa chọn.

## Thành phần bàn giao

- [Seed CLI](../../scripts/seed_demo_catalog.py) xác định đường dẫn từ repository.
- [catalog.json](../../data/demo_catalog/catalog.json) khai báo 22 mẫu bổ sung, gồm adapter V1 và 21 mẫu V2. Mỗi SKU có giá, tồn ban đầu và các thuộc tính biến thể phù hợp.
- [Thư mục ảnh](../../static/images/demo_catalog/) chứa một bản của mỗi WebP. Adapter V1 và Mac ban đầu dùng ảnh có sẵn của dự án.
- [IMAGE_SOURCES.md](IMAGE_SOURCES.md) ghi tác giả, trang nguồn, giấy phép và các chỉnh sửa ảnh. Gửi kèm bảng ghi công khi chia sẻ bộ ảnh.
