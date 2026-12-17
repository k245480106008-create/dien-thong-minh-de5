"""
Ứng dụng Client Windows (Python + pywebview / Edge WebView2).
Tải trực tiếp giao diện sống từ https://dien-thong-minh-de5.onrender.com
nên mọi cập nhật trên web sẽ tự động đồng bộ vào app mà không cần cài lại.
"""

import os
from pathlib import Path
import webview

APP_TITLE = "Nhà Thông Minh – Điều Khiển IoT"
APP_URL = "https://dien-thong-minh-de5.onrender.com"


def main() -> None:
    storage_dir = Path(os.getenv("LOCALAPPDATA", Path.home())) / "DienThongMinhIoT" / "WebView2"
    storage_dir.mkdir(parents=True, exist_ok=True)

    webview.create_window(
        title=APP_TITLE,
        url=APP_URL,
        width=1260,
        height=820,
        min_size=(420, 640),
        background_color="#0E0F12",
        text_select=True,
    )
    webview.start(
        gui="edgechromium",
        private_mode=False,
        storage_path=str(storage_dir),
    )


if __name__ == "__main__":
    main()
