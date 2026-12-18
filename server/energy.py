"""
Module tính toán điện năng & biểu giá bậc thang EVN Việt Nam (100% Python).
- Tính công suất thực tế theo mức độ sáng đèn (Dimmer %) hoặc cấp gió quạt (1/2/3).
- Tính chi phí dự kiến theo 6 bậc giá điện sinh hoạt hiện hành của EVN.
- Thống kê tỷ trọng tiêu thụ điện theo từng phòng.
"""

from __future__ import annotations

from typing import Any

# Biểu giá bán lẻ điện sinh hoạt 6 bậc EVN (VNĐ / kWh, chưa VAT)
EVN_TIERS: list[tuple[int, int, str]] = [
    (50, 1893, "Bậc 1 (0–50 kWh)"),
    (50, 1956, "Bậc 2 (51–100 kWh)"),
    (100, 2271, "Bậc 3 (101–200 kWh)"),
    (100, 2860, "Bậc 4 (201–300 kWh)"),
    (100, 3197, "Bậc 5 (301–400 kWh)"),
    (10**9, 3302, "Bậc 6 (>400 kWh)"),
]


def effective_device_watts(device: dict[str, Any]) -> int:
    """Tính công suất đang tiêu thụ thực tế (W) dựa trên trạng thái và mức độ sáng/tốc độ."""
    if not device.get("TrangThai"):
        return 0
    rated = int(device.get("CongSuatW") or 20)
    level = max(10, min(100, int(device.get("DoSang") or 100)))
    loai = device.get("LoaiTB", "Den")
    if loai == "Quat":
        # Cấp 1 (33% -> ~55% W), Cấp 2 (66% -> ~78% W), Cấp 3 (100% -> 100% W)
        factor = 0.55 if level <= 40 else (0.78 if level <= 75 else 1.0)
        return max(1, round(rated * factor))
    if loai == "Den":
        # Đèn LED dimmer tiêu thụ gần tuyến tính theo độ sáng
        return max(1, round(rated * (0.15 + 0.85 * (level / 100.0))))
    return rated


def calculate_evn_bill(monthly_kwh: float) -> dict[str, Any]:
    """Tính tiền điện theo 6 bậc thang EVN Việt Nam."""
    remaining = max(0.0, float(monthly_kwh))
    total_vnd = 0.0
    current_tier = EVN_TIERS[0][2]
    current_rate = EVN_TIERS[0][1]

    for limit, price, label in EVN_TIERS:
        if remaining <= 0:
            break
        used = min(remaining, float(limit))
        total_vnd += used * price
        current_tier = label
        current_rate = price
        remaining -= used

    # Cộng 8% VAT chuẩn hóa đơn điện dân dụng
    total_with_vat = round(total_vnd * 1.08)
    return {
        "monthly_kwh": round(monthly_kwh, 1),
        "monthly_vnd": total_with_vat,
        "daily_vnd": round(total_with_vat / 30),
        "tier_label": current_tier,
        "tier_rate": current_rate,
    }


def compute_energy_summary(rooms: list[dict[str, Any]], devices: list[dict[str, Any]]) -> dict[str, Any]:
    """Tổng hợp công suất tức thời, phân bổ từng phòng và hóa đơn EVN dự kiến."""
    total_watts = 0
    max_watts = 0
    room_watts: dict[int, int] = {r["MaPhong"]: 0 for r in rooms}

    for d in devices:
        w = effective_device_watts(d)
        total_watts += w
        max_watts += int(d.get("CongSuatW") or 20)
        pid = d.get("MaPhong")
        if pid in room_watts:
            room_watts[pid] += w

    max_watts = max(1, max_watts)
    load_pct = min(100, round((total_watts / max_watts) * 100))

    # Giả định trung bình thiết bị tải hiện tại + nền gia đình (~2.2 kWh/ngày cơ bản)
    daily_kwh = round((total_watts * 6.5) / 1000.0, 2)
    monthly_kwh = round(daily_kwh * 30.0 + 42.0, 1)
    evn = calculate_evn_bill(monthly_kwh)

    # Phân bổ theo phòng
    room_breakdown = []
    denom = max(1, total_watts)
    for r in rooms:
        rw = room_watts.get(r["MaPhong"], 0)
        room_breakdown.append(
            {
                "MaPhong": r["MaPhong"],
                "TenPhong": r["TenPhong"],
                "watts": rw,
                "pct": round((rw / denom) * 100) if total_watts > 0 else 0,
            }
        )

    # 7 khung giờ biểu đồ cột (6 khung nền sinh hoạt + khung 'Hiện tại' trực tiếp)
    slots = [
        {"label": "06h", "w": 40, "now": False},
        {"label": "09h", "w": 25, "now": False},
        {"label": "12h", "w": 75, "now": False},
        {"label": "15h", "w": 45, "now": False},
        {"label": "18h", "w": 120, "now": False},
        {"label": "21h", "w": 95, "now": False},
        {"label": "Nay", "w": total_watts, "now": True},
    ]
    peak = max(max_watts, max(s["w"] for s in slots), 60)
    for s in slots:
        s["height_pct"] = max(10, round((s["w"] / peak) * 100))

    return {
        "total_watts": total_watts,
        "max_watts": max_watts,
        "load_pct": load_pct,
        "daily_kwh": daily_kwh,
        "room_breakdown": room_breakdown,
        "slots": slots,
        **evn,
    }
