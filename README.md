# Hệ thống Thiết bị Điện Thông Minh & Phần mềm Điều khiển (Đề tài 5 – Python)

Phần mềm điều khiển hệ thống thiết bị điện gia dụng IoT chạy đa nền tảng (**Web, Windows `.exe`, Android `.apk`**) viết bằng **Python (FastAPI + SQLite + Paho-MQTT + PyWebView)** kết hợp giao diện PWA đáp ứng thời gian thực qua WebSocket và phần cứng **ESP32 (MicroPython / Arduino C++)**.

## Kiến trúc & Công nghệ
- **Backend & CSDL (Python):** FastAPI, Uvicorn, `sqlite3` (8 bảng chuẩn hóa ERD), WebSocket, `paho-mqtt`, `qrcode`.
- **Ứng dụng Windows `.exe` (Python):** `pywebview` (Edge WebView2) đóng gói bằng PyInstaller.
- **Ứng dụng Android `.apk`:** Capacitor Android tự động đồng bộ trực tiếp giao diện web mới nhất.
- **Phần cứng IoT (ESP32):** Hỗ trợ cả **MicroPython** (`esp32-wokwi/main.py`) và **Arduino C++** (`esp32-wokwi/sketch.ino`) + sơ đồ Wokwi (`esp32-wokwi/diagram.json`).

## Chạy trên máy tính (Local)
```bash
pip install -r requirements.txt
uvicorn server.main:app --host 0.0.0.0 --port 3000
```
Mở `http://localhost:3000` (hoặc tài liệu API tự động tại `http://localhost:3000/docs`).
