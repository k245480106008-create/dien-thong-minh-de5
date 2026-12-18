"""
Bộ phân tích lệnh nhanh tiếng Việt thuần Python (không dùng AI API bên ngoài).
Giúp người dùng gõ lệnh trực tiếp như:
  - "bật đèn phòng khách", "tắt quạt", "tắt tất cả nhà"
  - "đèn phòng khách 40%", "quạt mức 3", "đèn ngủ ánh sáng ấm"
  - "hẹn tắt đèn phòng khách 15 phút"
  - "đi ngủ", "thư giãn", "về nhà", "ra ngoài"
  - "bật chống trộm", "tắt báo động", "giả lập có người"
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .db import can_user_control_device, get_conn, set_system_setting


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower().strip())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).replace("đ", "d")


def execute_vietnamese_command(raw_text: str, user_id: int, iot: Any) -> dict[str, Any]:
    """Phân tích câu lệnh tiếng Việt và thực thi ngay trên hệ thống + ESP32."""
    cmd = _strip_accents(raw_text)
    if not cmd:
        return {"ok": False, "message": "Hãy nhập lệnh (VD: bật đèn phòng khách, quạt mức 3, tắt cả nhà)"}

    # 1. Ngữ cảnh 1 chạm
    scene_map = [
        (["ve nha", "toi ve"], "ve-nha", "Về nhà"),
        (["thu gian", "xem phim", "chill"], "thu-gian", "Thư giãn"),
        (["di ngu", "chuc ngu ngon"], "di-ngu", "Đi ngủ"),
        (["ra ngoai", "di ra ngoai", "roi khoi nha"], "ra-ngoai", "Ra ngoài"),
    ]
    for keywords, scene_id, scene_name in scene_map:
        if any(k in cmd for k in keywords):
            changed = iot.run_scene(scene_id, user_id, f"Lệnh nhanh: {scene_name}")
            return {"ok": True, "message": f"Đã kích hoạt ngữ cảnh {scene_name} ({changed} thiết bị thay đổi)"}

    # 2. Chế độ An ninh & Giả lập có người ở nhà (Loxone)
    if any(k in cmd for k in ["bao dong", "sos", "khan cap"]):
        if "tat" in cmd or "huy" in cmd:
            set_system_setting("alarm_triggered", "0")
            set_system_setting("security_mode", "ONha")
            iot.notify_change("security_updated")
            return {"ok": True, "message": "Đã tắt báo động và chuyển an ninh về Ở nhà"}
        iot.trigger_sos_alarm(user_id)
        return {"ok": True, "message": "ĐÃ KÍCH HOẠT BÁO ĐỘNG KHẨN CẤP – bật sáng toàn bộ đèn!"}

    if any(k in cmd for k in ["chong trom", "an ninh", "gia lap co nguoi", "o nha", "di vang", "ngu dem"]):
        if "tat" in cmd or "huy" in cmd or "o nha" in cmd:
            set_system_setting("security_mode", "ONha")
            set_system_setting("presence_sim", "0")
            set_system_setting("alarm_triggered", "0")
            iot.notify_change("security_updated")
            return {"ok": True, "message": "Đã chuyển chế độ an ninh về Ở nhà"}
        if "ngu dem" in cmd:
            set_system_setting("security_mode", "NguDem")
            iot.notify_change("security_updated")
            return {"ok": True, "message": "Đã bật chế độ An ninh Ngủ đêm"}
        if "gia lap" in cmd:
            set_system_setting("security_mode", "DiVang")
            set_system_setting("presence_sim", "1")
            iot.notify_change("security_updated")
            return {"ok": True, "message": "Đã bật Đi vắng + Giả lập có người ở nhà (Loxone Mode)"}
        set_system_setting("security_mode", "DiVang")
        iot.notify_change("security_updated")
        return {"ok": True, "message": "Đã bật chế độ An ninh (Đi vắng)"}

    # 3. Tắt / Bật toàn bộ nhà
    if any(k in cmd for k in ["tat tat ca", "tat het", "tat ca nha", "tat toan bo"]):
        changed = iot.set_all_devices(0, user_id, "Lệnh nhanh (Tắt tất cả nhà)")
        return {"ok": True, "message": f"Đã tắt tất cả nhà ({changed} thiết bị)"}
    if any(k in cmd for k in ["bat tat ca", "bat het", "bat ca nha", "bat toan bo"]):
        changed = iot.set_all_devices(1, user_id, "Lệnh nhanh (Bật tất cả nhà)")
        return {"ok": True, "message": f"Đã bật tất cả thiết bị ({changed} thiết bị)"}

    # 4. Tìm thiết bị phù hợp nhất trong SQLite
    conn = get_conn()
    try:
        devices = [
            dict(r)
            for r in conn.execute(
                "SELECT tb.*, p.TenPhong FROM ThietBi tb JOIN Phong p ON p.MaPhong = tb.MaPhong"
            ).fetchall()
        ]
    finally:
        conn.close()

    matched = None
    best_score = 0
    for d in devices:
        dev_name = _strip_accents(d["TenTB"])
        room_name = _strip_accents(d["TenPhong"])
        score = 0
        if dev_name in cmd:
            score += 10
        for token in dev_name.split():
            if len(token) >= 2 and token in cmd:
                score += 2
        if room_name in cmd:
            score += 3
        if d["LoaiTB"] == "Quat" and "quat" in cmd:
            score += 4
        if d["LoaiTB"] == "Den" and "den" in cmd:
            score += 2
        if score > best_score:
            best_score = score
            matched = d

    if not matched or best_score < 2:
        return {
            "ok": False,
            "message": f"Chưa hiểu lệnh “{raw_text}”. Thử: “bật đèn phòng khách”, “quạt mức 3”, “đèn ngủ 40%”, “tắt tất cả nhà”.",
        }

    if not can_user_control_device(user_id, matched["MaTB"]):
        return {"ok": False, "message": f"Tài khoản không có quyền điều khiển {matched['TenTB']}"}

    # 4a. Hẹn giờ tự tắt (VD: "hẹn tắt đèn phòng khách 15 phút")
    m_min = re.search(r"(\d+)\s*(phut|p\b|min)", cmd)
    if m_min and ("hen" in cmd or "sau" in cmd or "tu tat" in cmd):
        mins = max(1, min(180, int(m_min.group(1))))
        iot.set_countdown_timer(matched["MaTB"], mins, user_id, f"Lệnh nhanh (Hẹn tắt {mins}p)")
        return {"ok": True, "message": f"Đã hẹn tự tắt {matched['TenTB']} sau {mins} phút"}

    # 4b. Chỉnh tốc độ quạt (mức 1 / 2 / 3)
    m_speed = re.search(r"(muc|so|cap)\s*([123])", cmd)
    if m_speed and matched["LoaiTB"] == "Quat":
        lvl = {1: 33, 2: 66, 3: 100}[int(m_speed.group(2))]
        iot.set_device_level(matched["MaTB"], lvl, user_id, f"Lệnh nhanh (Quạt mức {m_speed.group(2)})")
        return {"ok": True, "message": f"Đã chỉnh {matched['TenTB']} lên Mức {m_speed.group(2)}"}

    # 4c. Chỉnh độ sáng đèn % (VD: "đèn ngủ 40%")
    m_pct = re.search(r"(\d{1,3})\s*%", cmd)
    if m_pct:
        pct = max(10, min(100, int(m_pct.group(1))))
        iot.set_device_level(matched["MaTB"], pct, user_id, f"Lệnh nhanh ({pct}%)")
        return {"ok": True, "message": f"Đã chỉnh {matched['TenTB']} ở mức {pct}%"}

    # 4d. Chỉnh nhiệt độ màu đèn (2700K / 4000K / 6500K)
    if "am" in cmd or "vang" in cmd or "2700" in cmd:
        iot.set_device_kelvin(matched["MaTB"], 2700, user_id)
        return {"ok": True, "message": f"Đã chuyển {matched['TenTB']} sang ánh sáng Vàng ấm (2700K)"}
    if "trang" in cmd or "lanh" in cmd or "6500" in cmd:
        iot.set_device_kelvin(matched["MaTB"], 6500, user_id)
        return {"ok": True, "message": f"Đã chuyển {matched['TenTB']} sang ánh sáng Trắng sáng (6500K)"}

    # 4e. Bật / Tắt đơn giản
    if any(k in cmd for k in ["tat", "ngat", "dong"]):
        iot.apply_device_state(matched["MaTB"], 0, user_id, "Lệnh nhanh tiếng Việt", True)
        return {"ok": True, "message": f"Đã tắt {matched['TenTB']}"}
    if any(k in cmd for k in ["bat", "mo", "sang"]):
        iot.apply_device_state(matched["MaTB"], 1, user_id, "Lệnh nhanh tiếng Việt", True)
        return {"ok": True, "message": f"Đã bật {matched['TenTB']}"}

    return {"ok": False, "message": f"Đã tìm thấy {matched['TenTB']} – hãy thêm từ “bật”, “tắt”, “40%” hoặc “mức 2”."}
