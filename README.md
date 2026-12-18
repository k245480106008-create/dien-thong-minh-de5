# Hệ thống Thiết bị Điện Thông Minh & Phần mềm Điều khiển (Đề tài 5)

Phần mềm điều khiển hệ thống thiết bị điện gia dụng IoT chạy đa nền tảng (**Web, Máy tính Windows `.exe`, Điện thoại Android `.apk` / PWA**), được xây dựng **100% logic bằng Python** (`FastAPI + Jinja2 + HTMX + Server-Sent Events + SQLite + Paho-MQTT + PyWebView + MicroPython`) — không viết file JavaScript nghiệp vụ riêng để dễ đọc, dễ bảo trì và dễ giải thích khi bảo vệ đồ án.

## Điểm nổi bật (Phiên bản 3.0 – 100% Python)

- **Không gian phòng trực quan (Savant TrueImage™):** Ảnh kiến trúc thực tế theo từng phòng (*Phòng khách, Phòng ngủ, Sân & Cổng*) tự thay đổi độ sáng và sắc ấm/lạnh theo trạng thái đèn thực tế, tích hợp **điểm chạm (Hotspot) trực tiếp trên ảnh** để bật/tắt ngay từng thiết bị.
- **Điều khiển tinh chỉnh cấp phần cứng (Lutron / Apple Home):**
  - Đèn: Điều chỉnh độ sáng **Dimmer (25% / 50% / 75% / 100%)** và **nhiệt độ màu Circadian (2700K Vàng ấm / 4000K Trung tính / 6500K Trắng sáng)**.
  - Quạt: Điều chỉnh **3 cấp gió (Cấp 1 / 2 / 3)** với tốc độ quay thực tế.
  - **Hẹn giờ tự tắt đếm ngược** (*15 phút / 30 phút / 60 phút*) xử lý trực tiếp bằng luồng nền Python.
- **Ra lệnh tiếng Việt tự nhiên (Pure Python NLP – `server/commands.py`):** Hỗ trợ gõ câu lệnh như *"bật đèn phòng khách 40% ánh sáng ấm"*, *"quạt mức 3"*, *"hẹn tắt đèn phòng ngủ 15 phút"*, *"đi ngủ"*, *"chống trộm"*, *"tắt tất cả nhà"*.
- **Giám sát Điện năng & Biểu giá 6 bậc EVN Việt Nam (`server/energy.py`):** Tính công suất thực tế có xét hệ số tiết kiệm Dimmer/cấp gió, ước tính sản lượng kWh/tháng và hóa đơn tiền điện 6 bậc EVN (kèm 8% VAT).
- **Trung tâm An ninh & Giả lập có người ở nhà (Loxone Guard):** 3 chế độ (*Ở nhà · Ngủ đêm · Đi vắng*), **Presence Simulation** tự luân phiên đèn khi đi vắng để chống trộm và nút **SOS Khẩn cấp**.
- **Thời tiết thực tế ngoài trời (`server/weather.py`):** Tự động định vị theo IP hoặc tìm bất kỳ tỉnh/thành nào tại Việt Nam, so sánh chênh lệch nhiệt độ trong nhà (DHT22) và ngoài trời.
- **Đồng bộ hai chiều với ESP32 Wokwi / Mạch thật qua MQTT (`broker.emqx.io`):** Hỗ trợ mở rộng thiết bị và chân GPIO động trực tiếp từ giao diện web mà không cần sửa firmware.

## Cấu trúc mã nguồn Python

| Tệp / Thư mục | Vai trò |
| :--- | :--- |
| `server/main.py` | Máy chủ FastAPI, điều phối giao diện Jinja2 + HTMX, kênh SSE thời gian thực `/events` và REST API `/api/*` |
| `server/db.py` | CSDL SQLite chuẩn hóa 8 bảng ERD + bảng cấu hình an ninh `CauHinhHeThong` |
| `server/iot.py` | Cầu nối MQTT (`paho-mqtt`), bộ lập lịch hẹn giờ, đếm ngược tự tắt và giả lập hiện diện |
| `server/energy.py` | Mô-đun tính công suất thực tế và biểu giá bậc thang 6 bậc EVN Việt Nam |
| `server/commands.py` | Bộ phân tích và thực thi lệnh điều khiển bằng tiếng Việt thuần Python |
| `server/weather.py` | Lấy thời tiết ngoài trời thực tế (MET Norway / Open-Meteo) và định vị địa phương |
| `templates/` | Mẫu giao diện HTML Server-Side Rendering bằng Jinja2 (`base.html`, `workspace.html`) |
| `public/styles.css` | Giao diện Dark Architectural Console không cần JS tùy chỉnh |
| `desktop_py/` | Ứng dụng Windows `.exe` viết bằng Python (`pywebview`) + bộ cài Inno Setup |
| `esp32-wokwi/` | Mã nguồn ESP32 (`sketch.ino` / `main.py` MicroPython) và sơ đồ mạch `diagram.json` |

## Chạy thử cục bộ

```bash
pip install -r requirements.txt
uvicorn server.main:app --host 0.0.0.0 --port 3000
```

Mở trình duyệt tại `http://localhost:3000` (hoặc tài liệu Swagger API tại `http://localhost:3000/docs`).
