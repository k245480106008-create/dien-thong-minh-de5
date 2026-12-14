# Hệ thống Thiết bị Điện Thông Minh & Phần mềm Điều khiển (Đề tài 5)

Phần mềm điều khiển hệ thống thiết bị điện gia dụng IoT chạy đa nền tảng (**Web, Máy tính Desktop PWA, Điện thoại Android/iOS PWA**) kết nối **ESP32 (mô phỏng Wokwi / mạch thật)** qua **MQTT + WebSocket**, sử dụng **SQLite 8 bảng chuẩn hóa** theo mô hình ERD môn Phân tích và Thiết kế Hệ thống.

## Kiến trúc & Công nghệ
- **Frontend (PWA):** HTML5, CSS3 (`light-dark()`), ES Modules, WebSocket thời gian thực.
- **Backend & CSDL:** Node.js 22 (`node:sqlite`), Express, `ws`, `mqtt`, `qrcode`.
- **Phần cứng IoT:** ESP32 + 4 Relay (GPIO 26, 27, 14, 12) + Cảm biến DHT22 (GPIO 15) + Nút nhấn vật lý (`esp32-wokwi/`).

## Chạy trên máy tính (Local)
```bash
npm install
npm start
```
Mở `http://localhost:3000` (hoặc nhấp đúp `Chay-Ung-Dung-May-Tinh.bat`).

## Triển khai cố định 24/7 trên Render.com (Miễn phí)
1. Đẩy mã nguồn lên một repository GitHub.
2. Đăng nhập [render.com](https://render.com) → **New +** → **Web Service** → chọn repository vừa tạo.
3. Giữ cấu hình mặc định (Node 22 tự nhận từ `.node-version` & `render.yaml`) → **Create Web Service**.
