"""
Ứng dụng Desktop Windows viết bằng Python (pywebview + Edge WebView2).
Tự động tải giao diện sống từ https://dien-thong-minh-de5.onrender.com
nên mọi cập nhật trên web sẽ tự động hiển thị trên file .exe mà không cần cài lại.
"""

import webview

APP_TITLE = "Điện Thông Minh – Hệ Thống Điều Khiển IoT"
APP_URL = "https://dien-thong-minh-de5.onrender.com"


def main() -> None:
    webview.create_window(
        title=APP_TITLE,
        url=APP_URL,
        width=1220,
        height=800,
        min_size=(420, 640),
        background_color="#0E131B",
        text_select=True,
    )
    webview.start(gui="edgechromium", private_mode=False)


if __name__ == "__main__":
    main()
