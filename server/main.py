"""
Máy chủ trung tâm Hệ thống Thiết bị Điện Thông Minh (Đề tài 5 – 100% Python).
Kiến trúc: FastAPI + Jinja2 (HTML Server-Side Rendering) + HTMX + SSE + SQLite + Paho-MQTT.
Toàn bộ logic giao diện, điều khiển, điện năng EVN, an ninh, lệnh tiếng Việt và IoT
đều được viết bằng Python để dễ đọc, dễ bảo trì và dễ giải thích khi bảo vệ đồ án.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import socket
import urllib.parse
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import qrcode
import qrcode.image.svg
from fastapi import FastAPI, Form, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .commands import execute_vietnamese_command
from .db import (
    can_user_control_device,
    get_conn,
    get_full_state_for_user,
    init_database,
    set_system_setting,
)
from .energy import compute_energy_summary, effective_device_watts
from .iot import IoTBridge
from .weather import PRESET_CITIES, fetch_outdoor_weather, locate_by_ip, reverse_geocode_city, search_locations

BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = BASE_DIR / "public"
TEMPLATES_DIR = BASE_DIR / "templates"
PORT = int(os.getenv("PORT", "3000"))

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.filters["vnd"] = lambda v: f"{int(round(float(v or 0))):,}".replace(",", ".")

ws_clients: set[WebSocket] = set()
sse_queues: set[asyncio.Queue[str]] = set()
main_loop: asyncio.AbstractEventLoop | None = None

# Ánh xạ ảnh kiến trúc thực tế + tọa độ điểm chạm (Hotspot %) cho từng phòng
ROOM_VISUALS: dict[str, dict[str, Any]] = {
    "all": {
        "img": "/rooms/living.jpg",
        "kicker": "Toàn cảnh ngôi nhà",
        "title": "Không gian sống thông minh",
    },
    "1": {
        "img": "/rooms/living.jpg",
        "kicker": "Tầng 1 · Sinh hoạt chung",
        "title": "Phòng khách",
    },
    "2": {
        "img": "/rooms/bedroom.jpg",
        "kicker": "Tầng 2 · Nghỉ ngơi",
        "title": "Phòng ngủ chính",
    },
    "3": {
        "img": "/rooms/gate.jpg?v=2",
        "kicker": "Ngoại thất · An ninh",
        "title": "Sân & Cổng trước",
    },
}

# Tọa độ nút chạm trực tiếp trên ảnh phòng (Savant TrueImage style) theo chân GPIO
HOTSPOT_COORDS: dict[int, tuple[int, int]] = {
    26: (32, 26),  # Đèn phòng khách (trần giật cấp trái)
    27: (54, 24),  # Quạt trần phòng khách (giữa trần)
    14: (68, 42),  # Đèn phòng ngủ (đèn thả đầu giường)
    12: (50, 48),  # Đèn cổng tự động (cổng chính)
}


def detect_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def make_qr_data_url(url: str) -> str:
    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


async def _broadcast_async(payload: dict[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    # 1. Đẩy qua WebSocket (/api & client cũ)
    dead_ws: list[WebSocket] = []
    for ws in list(ws_clients):
        try:
            await ws.send_text(text)
        except Exception:
            dead_ws.append(ws)
    for ws in dead_ws:
        ws_clients.discard(ws)

    # 2. Đẩy sự kiện SSE để HTMX tự cập nhật giao diện theo thời gian thực
    for q in list(sse_queues):
        if q.qsize() < 8:
            try:
                q.put_nowait(payload.get("type", "refresh"))
            except Exception:
                pass


def broadcast_event(payload: dict[str, Any]) -> None:
    if main_loop is not None and main_loop.is_running():
        asyncio.run_coroutine_threadsafe(_broadcast_async(payload), main_loop)


iot = IoTBridge(
    lambda event: broadcast_event(
        {**event, "iot": iot.get_status(), "timestamp": datetime.now(timezone.utc).isoformat()}
    )
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global main_loop
    main_loop = asyncio.get_running_loop()
    init_database()
    iot.start()
    yield
    iot.stop()


app = FastAPI(
    title="Nhà Thông Minh – Hệ Thống Điều Khiển IoT (100% Python)",
    version="3.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def no_stale_ui_cache(request: Request, call_next):
    response = await call_next(request)
    p = request.url.path
    if p == "/" or p.startswith("/ui/") or p.endswith((".html", ".css", ".js")):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    return response


# =============================================================================
# HÀM TIỆN ÍCH XÂY DỰNG NGỮ CẢNH GIAO DIỆN PYTHON (JINJA2 CONTEXT)
# =============================================================================


def _read_session_cookies(request: Request) -> dict[str, Any]:
    try:
        user_id = int(request.cookies.get("sh_user") or request.headers.get("x-user-id") or "1")
    except ValueError:
        user_id = 1
    tab = request.cookies.get("sh_tab") or "control"
    if tab not in ("control", "energy", "automation", "hardware", "logs"):
        tab = "control"
    room = request.cookies.get("sh_room") or "all"
    city = urllib.parse.unquote(request.cookies.get("sh_city") or "Hà Nội")
    try:
        lat = float(request.cookies.get("sh_lat") or "21.0285")
        lon = float(request.cookies.get("sh_lon") or "105.8542")
    except ValueError:
        lat, lon = 21.0285, 105.8542
    return {"user_id": user_id, "tab": tab, "room": room, "city": city, "lat": lat, "lon": lon}


def _apply_session_cookies(response: HTMLResponse, session: dict[str, Any]) -> HTMLResponse:
    max_age = 60 * 60 * 24 * 30
    response.set_cookie("sh_user", str(session["user_id"]), max_age=max_age, samesite="lax")
    response.set_cookie("sh_tab", session["tab"], max_age=max_age, samesite="lax")
    response.set_cookie("sh_room", str(session["room"]), max_age=max_age, samesite="lax")
    response.set_cookie("sh_city", urllib.parse.quote(session["city"]), max_age=max_age, samesite="lax")
    response.set_cookie("sh_lat", str(session["lat"]), max_age=max_age, samesite="lax")
    response.set_cookie("sh_lon", str(session["lon"]), max_age=max_age, samesite="lax")
    return response


def _format_vn_time(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        # Quy đổi về UTC+7 Việt Nam
        vn_dt = dt.astimezone(timezone.utc)
        from datetime import timedelta
        vn_dt = vn_dt + timedelta(hours=7)
        return vn_dt.strftime("%H:%M:%S")
    except Exception:
        return iso_str


def _remaining_minutes(hen_tat_luc: str | None) -> int:
    if not hen_tat_luc:
        return 0
    try:
        deadline = datetime.fromisoformat(hen_tat_luc)
        diff = (deadline - datetime.now(timezone.utc)).total_seconds()
        return max(1, int((diff + 59) // 60)) if diff > 0 else 0
    except Exception:
        return 0


def build_view_context(
    request: Request,
    session: dict[str, Any],
    toast: str = "",
    toast_type: str = "ok",
    search_results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    state = get_full_state_for_user(session["user_id"])
    if not state:
        session["user_id"] = 1
        state = get_full_state_for_user(1)

    rooms = state["rooms"]
    devices = state["devices"]
    allowed_room_ids = {str(r["MaPhong"]) for r in rooms}
    if session["room"] != "all" and str(session["room"]) not in allowed_room_ids:
        session["room"] = "all"

    # Bổ sung công suất thực tế, cấp gió, phút hẹn tắt cho mỗi thiết bị
    for d in devices:
        d["EffectiveW"] = effective_device_watts(d)
        lvl = int(d.get("DoSang") or 100)
        d["FanLevel"] = 1 if lvl <= 40 else (2 if lvl <= 75 else 3)
        d["RemainMin"] = _remaining_minutes(d.get("HenTatLuc")) if d["TrangThai"] else 0
        d["SpinSec"] = "2.2s" if d["FanLevel"] == 1 else ("1.25s" if d["FanLevel"] == 2 else "0.6s")

    # Thiết bị hiển thị theo phòng đang chọn
    scoped_devices = (
        devices
        if session["room"] == "all"
        else [d for d in devices if str(d["MaPhong"]) == str(session["room"])]
    )
    active_all = [d for d in devices if d["TrangThai"] == 1]
    active_scoped = [d for d in scoped_devices if d["TrangThai"] == 1]

    # Tính hiệu ứng Savant TrueImage™ trực tiếp cho ảnh phòng (độ sáng + nhiệt độ màu ấm/lạnh)
    active_lamps = [d for d in scoped_devices if d["TrangThai"] == 1 and d["LoaiTB"] == "Den"]
    if active_lamps:
        avg_brightness = sum(int(d.get("DoSang") or 100) for d in active_lamps) / len(active_lamps)
        avg_kelvin = sum(int(d.get("NhietDoMau") or 3000) for d in active_lamps) / len(active_lamps)
        img_brightness = round(0.54 + 0.48 * (avg_brightness / 100.0), 2)
        if avg_kelvin <= 3200:
            tint_css = f"rgba(245, 166, 35, {round(0.24 * (avg_brightness / 100.0), 2)})"
        elif avg_kelvin >= 5500:
            tint_css = f"rgba(147, 197, 253, {round(0.18 * (avg_brightness / 100.0), 2)})"
        else:
            tint_css = f"rgba(255, 248, 235, {round(0.10 * (avg_brightness / 100.0), 2)})"
    elif active_scoped:
        img_brightness = 0.72
        tint_css = "rgba(56, 189, 248, 0.08)"
    else:
        img_brightness = 0.42
        tint_css = "rgba(0, 0, 0, 0.20)"

    # Điểm chạm trực tiếp trên ảnh phòng (Hotspots khớp đúng ảnh đang hiển thị)
    stage_hotspots = []
    hotspot_source = (
        [d for d in devices if str(d["MaPhong"]) == "1"]
        if session["room"] == "all"
        else scoped_devices
    )
    for d in hotspot_source:
        coords = HOTSPOT_COORDS.get(int(d["MaChanGPIO"]))
        if coords:
            stage_hotspots.append({**d, "hx": coords[0], "hy": coords[1]})

    # Danh sách phòng kèm ảnh thu nhỏ cho Filmstrip
    room_cards = []
    for r in rooms:
        rid = str(r["MaPhong"])
        r_devs = [d for d in devices if d["MaPhong"] == r["MaPhong"]]
        r_on = sum(1 for d in r_devs if d["TrangThai"] == 1)
        vis = ROOM_VISUALS.get(rid, ROOM_VISUALS["1"])
        room_cards.append(
            {
                **r,
                "img": vis["img"],
                "total_count": len(r_devs),
                "on_count": r_on,
                "is_active": str(session["room"]) == rid,
            }
        )

    # Năng lượng & Biểu giá EVN
    energy = compute_energy_summary(rooms, devices)

    # Cảm biến trong nhà (DHT22)
    temp_sensor = next((s for s in state["sensors"] if s["LoaiCB"] == "NhietDo"), {"GiaTri": 29.4})
    hum_sensor = next((s for s in state["sensors"] if s["LoaiCB"] == "DoAm"), {"GiaTri": 63.0})
    indoor_temp = float(temp_sensor["GiaTri"])
    indoor_hum = int(round(float(hum_sensor["GiaTri"])))

    # Thời tiết ngoài trời thực tế (dùng cache 10 phút trên Python)
    try:
        outdoor = fetch_outdoor_weather(session["lat"], session["lon"], session["city"])
        outdoor_delta = round(indoor_temp - float(outdoor["temp"]), 1)
    except Exception:
        outdoor = {
            "city": session["city"],
            "temp": None,
            "feelsLike": None,
            "humidity": None,
            "windKmh": None,
            "condition": "Chưa tải được thời tiết",
            "icon": "cloud",
        }
        outdoor_delta = None

    # Giờ Việt Nam & lời chào
    from datetime import timedelta
    now_vn = datetime.now(timezone.utc) + timedelta(hours=7)
    h = now_vn.hour
    greeting = "Chào buổi sáng" if h < 12 else ("Chào buổi chiều" if h < 18 else "Chào buổi tối")
    short_name = state["user"]["HoTen"].split("(")[0].strip()

    # Format thời gian nhật ký & gói tin MQTT
    for log in state["logs"]:
        log["GioVN"] = _format_vn_time(log["ThoiGian"])
    iot_status = iot.get_status()
    for pkt in iot_status["packetLog"]:
        pkt["GioVN"] = _format_vn_time(pkt["time"])

    # URL & Mã QR
    lan_ip = detect_lan_ip()
    public_url = os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
    host = request.headers.get("host")
    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
    app_url = public_url or (f"{scheme}://{host}" if host else f"http://{lan_ip}:{PORT}")

    visual = ROOM_VISUALS.get(str(session["room"]), ROOM_VISUALS["all"])

    return {
        "request": request,
        "session": session,
        "state": state,
        "user": state["user"],
        "is_owner": state["user"]["VaiTro"] == "ChuNha",
        "rooms": rooms,
        "room_cards": room_cards,
        "devices": devices,
        "scoped_devices": scoped_devices,
        "stage_hotspots": stage_hotspots,
        "active_all_count": len(active_all),
        "active_scoped_count": len(active_scoped),
        "visual": visual,
        "img_brightness": img_brightness,
        "tint_css": tint_css,
        "energy": energy,
        "indoor_temp": indoor_temp,
        "indoor_hum": indoor_hum,
        "is_hot": indoor_temp > 32.0,
        "outdoor": outdoor,
        "outdoor_delta": outdoor_delta,
        "presets": PRESET_CITIES,
        "search_results": search_results,
        "iot": iot_status,
        "greeting": f"{greeting}, {short_name}",
        "clock_vn": now_vn.strftime("%H:%M"),
        "app_url": app_url,
        "toast": toast,
        "toast_type": toast_type,
    }


def render_workspace_response(
    request: Request,
    session: dict[str, Any],
    toast: str = "",
    toast_type: str = "ok",
    search_results: list[dict[str, Any]] | None = None,
) -> HTMLResponse:
    ctx = build_view_context(request, session, toast=toast, toast_type=toast_type, search_results=search_results)
    resp = templates.TemplateResponse(request, "workspace.html", ctx)
    return _apply_session_cookies(resp, session)


# =============================================================================
# GIAO DIỆN 100% PYTHON (JINJA2 + HTMX + SSE)
# =============================================================================


@app.get("/qr.svg")
def page_qr_svg(request: Request) -> Response:
    lan_ip = detect_lan_ip()
    public_url = os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
    host = request.headers.get("host")
    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
    url = public_url or (f"{scheme}://{host}" if host else f"http://{lan_ip}:{PORT}")
    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    return Response(
        content=buf.getvalue(),
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.get("/", response_class=HTMLResponse)
def page_home(request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    ctx = build_view_context(request, session)
    resp = templates.TemplateResponse(request, "base.html", ctx)
    return _apply_session_cookies(resp, session)


@app.get("/ui/workspace", response_class=HTMLResponse)
def ui_workspace(request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    return render_workspace_response(request, session)


@app.get("/events")
async def sse_events(request: Request) -> StreamingResponse:
    """Kênh Server-Sent Events thuần Python để tự cập nhật giao diện mọi thiết bị khi ESP32/App thay đổi."""
    queue: asyncio.Queue[str] = asyncio.Queue()
    sse_queues.add(queue)

    async def event_generator():
        try:
            yield "event: connected\ndata: ok\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield f"event: refresh\ndata: {evt}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            sse_queues.discard(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@app.post("/ui/tab/{tab_name}", response_class=HTMLResponse)
def ui_switch_tab(tab_name: str, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    if tab_name in ("control", "energy", "automation", "hardware", "logs"):
        session["tab"] = tab_name
    return render_workspace_response(request, session)


@app.post("/ui/room/{room_id}", response_class=HTMLResponse)
def ui_switch_room(room_id: str, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    session["room"] = room_id
    return render_workspace_response(request, session)


@app.post("/ui/user", response_class=HTMLResponse)
def ui_switch_user(request: Request, user_id: int = Form(...)) -> HTMLResponse:
    session = _read_session_cookies(request)
    session["user_id"] = user_id
    return render_workspace_response(request, session, toast="Đã chuyển tài khoản phân quyền")


@app.post("/ui/command", response_class=HTMLResponse)
def ui_quick_command(request: Request, command: str = Form("")) -> HTMLResponse:
    session = _read_session_cookies(request)
    res = execute_vietnamese_command(command, session["user_id"], iot)
    return render_workspace_response(
        request, session, toast=res["message"], toast_type="ok" if res["ok"] else "warn"
    )


@app.post("/ui/device/{device_id}/toggle", response_class=HTMLResponse)
def ui_device_toggle(device_id: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    if not can_user_control_device(session["user_id"], device_id):
        return render_workspace_response(request, session, toast="Tài khoản chưa được cấp quyền phòng này", toast_type="warn")
    conn = get_conn()
    try:
        dev = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone()
    finally:
        conn.close()
    if dev:
        nxt = 0 if dev["TrangThai"] else 1
        iot.apply_device_state(device_id, nxt, session["user_id"], "Ứng dụng Python Web/App", True)
        msg = f"Đã {'bật' if nxt else 'tắt'} {dev['TenTB']}"
        return render_workspace_response(request, session, toast=msg)
    return render_workspace_response(request, session)


@app.post("/ui/device/{device_id}/level/{level}", response_class=HTMLResponse)
def ui_device_level(device_id: int, level: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    if not can_user_control_device(session["user_id"], device_id):
        return render_workspace_response(request, session, toast="Không có quyền điều khiển phòng này", toast_type="warn")
    dev = iot.set_device_level(device_id, level, session["user_id"], "Điều chỉnh công suất")
    label = f"Đã chỉnh {dev['TenTB']} → {level}%" if dev else "Đã cập nhật"
    return render_workspace_response(request, session, toast=label)


@app.post("/ui/device/{device_id}/kelvin/{kelvin}", response_class=HTMLResponse)
def ui_device_kelvin(device_id: int, kelvin: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    if not can_user_control_device(session["user_id"], device_id):
        return render_workspace_response(request, session, toast="Không có quyền điều khiển", toast_type="warn")
    dev = iot.set_device_kelvin(device_id, kelvin, session["user_id"])
    names = {2700: "Vàng ấm 2700K", 4000: "Trung tính 4000K", 6500: "Trắng sáng 6500K"}
    label = f"{dev['TenTB']}: {names.get(kelvin, f'{kelvin}K')}" if dev else "Đã đổi ánh sáng"
    return render_workspace_response(request, session, toast=label)


@app.post("/ui/device/{device_id}/timer/{minutes}", response_class=HTMLResponse)
def ui_device_timer(device_id: int, minutes: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    if not can_user_control_device(session["user_id"], device_id):
        return render_workspace_response(request, session, toast="Không có quyền điều khiển", toast_type="warn")
    dev = iot.set_countdown_timer(device_id, minutes, session["user_id"])
    msg = (
        f"Hủy hẹn giờ tắt {dev['TenTB']}"
        if minutes <= 0
        else f"Hẹn tự tắt {dev['TenTB']} sau {minutes} phút"
    )
    return render_workspace_response(request, session, toast=msg)


@app.post("/ui/room/{room_id}/all/{target}", response_class=HTMLResponse)
def ui_room_all(room_id: int, target: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    conn = get_conn()
    try:
        devs = [dict(r) for r in conn.execute("SELECT MaTB FROM ThietBi WHERE MaPhong = ?", (room_id,)).fetchall()]
    finally:
        conn.close()
    for d in devs:
        if can_user_control_device(session["user_id"], d["MaTB"]):
            iot.apply_device_state(d["MaTB"], 1 if target else 0, session["user_id"], "Điều khiển nhanh cả phòng", True)
    return render_workspace_response(request, session, toast="Đã bật cả phòng" if target else "Đã tắt cả phòng")


@app.post("/ui/house/off", response_class=HTMLResponse)
def ui_house_off(request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    changed = iot.set_all_devices(0, session["user_id"], "Tắt tất cả nhà")
    msg = f"Đã tắt tất cả nhà ({changed} thiết bị)" if changed else "Toàn bộ thiết bị đều đang tắt"
    return render_workspace_response(request, session, toast=msg)


@app.post("/ui/scene/{scene_id}", response_class=HTMLResponse)
def ui_scene(scene_id: str, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    names = {"ve-nha": "Về nhà", "thu-gian": "Thư giãn", "di-ngu": "Đi ngủ", "ra-ngoai": "Ra ngoài"}
    iot.run_scene(scene_id, session["user_id"], f"Ngữ cảnh: {names.get(scene_id, scene_id)}")
    return render_workspace_response(request, session, toast=f"Đã kích hoạt ngữ cảnh {names.get(scene_id, scene_id)}")


@app.post("/ui/device/add", response_class=HTMLResponse)
def ui_add_device(
    request: Request,
    tenTB: str = Form(...),
    loaiTB: str = Form("Den"),
    maPhong: int = Form(...),
    maChanGPIO: int = Form(25),
    congSuatW: int = Form(35),
) -> HTMLResponse:
    session = _read_session_cookies(request)
    conn = get_conn()
    try:
        user = conn.execute("SELECT VaiTro FROM NguoiDung WHERE MaND = ?", (session["user_id"],)).fetchone()
        if not user or user["VaiTro"] != "ChuNha":
            return render_workspace_response(request, session, toast="Chỉ Chủ nhà mới được thêm thiết bị", toast_type="warn")
        conn.execute(
            """INSERT INTO ThietBi (TenTB, LoaiTB, MaChanGPIO, TrangThai, TrangThaiKetNoi, CongSuatW, MaPhong, DoSang, NhietDoMau)
               VALUES (?, ?, ?, 0, 'Online', ?, ?, 100, 3000)""",
            (tenTB.strip(), loaiTB, maChanGPIO, congSuatW, maPhong),
        )
        conn.commit()
    finally:
        conn.close()
    iot.notify_change("structure_updated")
    return render_workspace_response(request, session, toast=f"Đã thêm thiết bị: {tenTB.strip()}")


@app.post("/ui/device/{device_id}/delete", response_class=HTMLResponse)
def ui_delete_device(device_id: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    conn = get_conn()
    try:
        user = conn.execute("SELECT VaiTro FROM NguoiDung WHERE MaND = ?", (session["user_id"],)).fetchone()
        if not user or user["VaiTro"] != "ChuNha":
            return render_workspace_response(request, session, toast="Chỉ Chủ nhà mới được xóa thiết bị", toast_type="warn")
        conn.execute("DELETE FROM ThietBi WHERE MaTB = ?", (device_id,))
        conn.commit()
    finally:
        conn.close()
    iot.notify_change("structure_updated")
    return render_workspace_response(request, session, toast="Đã xóa thiết bị")


@app.post("/ui/security/mode/{mode}", response_class=HTMLResponse)
def ui_security_mode(mode: str, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    if mode not in ("ONha", "NguDem", "DiVang"):
        mode = "ONha"
    set_system_setting("security_mode", mode)
    set_system_setting("alarm_triggered", "0")
    if mode == "ONha":
        set_system_setting("presence_sim", "0")
    iot.notify_change("security_updated")
    labels = {"ONha": "Ở nhà (Tắt báo động)", "NguDem": "Bảo vệ Ngủ đêm", "DiVang": "Đi vắng (Kích hoạt An ninh)"}
    return render_workspace_response(request, session, toast=f"An ninh: {labels[mode]}")


@app.post("/ui/security/presence", response_class=HTMLResponse)
def ui_toggle_presence(request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    from .db import get_system_settings
    cur = get_system_settings().get("presence_sim", "0")
    nxt = "0" if cur == "1" else "1"
    set_system_setting("presence_sim", nxt)
    if nxt == "1":
        set_system_setting("security_mode", "DiVang")
    iot.notify_change("security_updated")
    msg = "Đã bật Giả lập có người ở nhà (luân phiên đèn khi đi vắng)" if nxt == "1" else "Đã tắt Giả lập có người ở nhà"
    return render_workspace_response(request, session, toast=msg)


@app.post("/ui/security/sos", response_class=HTMLResponse)
def ui_trigger_sos(request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    from .db import get_system_settings
    if get_system_settings().get("alarm_triggered") == "1":
        set_system_setting("alarm_triggered", "0")
        iot.notify_change("security_updated")
        return render_workspace_response(request, session, toast="Đã hủy cảnh báo SOS")
    iot.trigger_sos_alarm(session["user_id"])
    return render_workspace_response(request, session, toast="BÁO ĐỘNG KHẨN CẤP: Đã bật sáng toàn bộ đèn!", toast_type="warn")


@app.post("/ui/schedule/add", response_class=HTMLResponse)
def ui_add_schedule(
    request: Request,
    maTB: int = Form(...),
    gioThucHien: str = Form(...),
    hanhDong: str = Form("BAT"),
    lapLai: str = Form("Hàng ngày"),
) -> HTMLResponse:
    session = _read_session_cookies(request)
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO LichHenGio (MaTB, GioThucHien, HanhDong, LapLai, KichHoat) VALUES (?, ?, ?, ?, 1)",
            (maTB, gioThucHien, hanhDong, lapLai),
        )
        conn.commit()
    finally:
        conn.close()
    iot.notify_change("structure_updated")
    return render_workspace_response(request, session, toast=f"Đã thêm lịch hẹn {gioThucHien}")


@app.post("/ui/schedule/{schedule_id}/toggle", response_class=HTMLResponse)
def ui_toggle_schedule(schedule_id: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    conn = get_conn()
    try:
        row = conn.execute("SELECT KichHoat FROM LichHenGio WHERE MaLich = ?", (schedule_id,)).fetchone()
        if row:
            conn.execute("UPDATE LichHenGio SET KichHoat = ? WHERE MaLich = ?", (0 if row["KichHoat"] else 1, schedule_id))
            conn.commit()
    finally:
        conn.close()
    iot.notify_change("structure_updated")
    return render_workspace_response(request, session, toast="Đã cập nhật lịch hẹn giờ")


@app.post("/ui/schedule/{schedule_id}/delete", response_class=HTMLResponse)
def ui_delete_schedule(schedule_id: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    conn = get_conn()
    try:
        conn.execute("DELETE FROM LichHenGio WHERE MaLich = ?", (schedule_id,))
        conn.commit()
    finally:
        conn.close()
    iot.notify_change("structure_updated")
    return render_workspace_response(request, session, toast="Đã xóa lịch hẹn")


@app.post("/ui/rule/{rule_id}/toggle", response_class=HTMLResponse)
def ui_toggle_rule(rule_id: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    conn = get_conn()
    try:
        row = conn.execute("SELECT KichHoat FROM KichBanTuDong WHERE MaKB = ?", (rule_id,)).fetchone()
        if row:
            conn.execute("UPDATE KichBanTuDong SET KichHoat = ? WHERE MaKB = ?", (0 if row["KichHoat"] else 1, rule_id))
            conn.commit()
    finally:
        conn.close()
    iot.notify_change("structure_updated")
    return render_workspace_response(request, session, toast="Đã cập nhật kịch bản tự động")


@app.post("/ui/permission/{ma_nd}/{ma_phong}/toggle", response_class=HTMLResponse)
def ui_toggle_permission(ma_nd: int, ma_phong: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    conn = get_conn()
    try:
        user = conn.execute("SELECT VaiTro FROM NguoiDung WHERE MaND = ?", (session["user_id"],)).fetchone()
        if not user or user["VaiTro"] != "ChuNha":
            return render_workspace_response(request, session, toast="Chỉ Chủ nhà được sửa phân quyền", toast_type="warn")
        row = conn.execute(
            "SELECT QuyenDieuKhien FROM PhanQuyenPhong WHERE MaND = ? AND MaPhong = ?", (ma_nd, ma_phong)
        ).fetchone()
        nxt = 0 if (row and row["QuyenDieuKhien"] == 1) else 1
        conn.execute(
            """INSERT INTO PhanQuyenPhong (MaND, MaPhong, QuyenDieuKhien) VALUES (?, ?, ?)
               ON CONFLICT(MaND, MaPhong) DO UPDATE SET QuyenDieuKhien = excluded.QuyenDieuKhien""",
            (ma_nd, ma_phong, nxt),
        )
        conn.commit()
    finally:
        conn.close()
    iot.notify_change("structure_updated")
    return render_workspace_response(request, session, toast="Đã cập nhật phân quyền phòng")


@app.post("/ui/esp32/button/{gpio}", response_class=HTMLResponse)
def ui_esp32_button(gpio: int, request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    iot.simulate_physical_button(gpio)
    return render_workspace_response(request, session, toast=f"Đã nhấn nút vật lý GPIO {gpio}")


@app.post("/ui/esp32/temp", response_class=HTMLResponse)
def ui_esp32_temp(request: Request, temp: float = Form(...)) -> HTMLResponse:
    session = _read_session_cookies(request)
    res = iot.update_sensor_reading("NhietDo", temp, "Mô phỏng DHT22")
    extra = ""
    if res and res.get("triggeredRules"):
        extra = f" · Tự động: {res['triggeredRules'][0]['name']}"
    return render_workspace_response(request, session, toast=f"DHT22 = {temp:.1f}°C{extra}")


@app.post("/ui/esp32/hum", response_class=HTMLResponse)
def ui_esp32_hum(request: Request, hum: float = Form(...)) -> HTMLResponse:
    session = _read_session_cookies(request)
    iot.update_sensor_reading("DoAm", hum, "Mô phỏng DHT22")
    return render_workspace_response(request, session, toast=f"Độ ẩm DHT22 = {round(hum)}%")


@app.post("/ui/weather/city", response_class=HTMLResponse)
def ui_weather_city(
    request: Request,
    city: str = Form(...),
    lat: float = Form(...),
    lon: float = Form(...),
) -> HTMLResponse:
    session = _read_session_cookies(request)
    session["city"] = city
    session["lat"] = lat
    session["lon"] = lon
    return render_workspace_response(request, session, toast=f"Thời tiết ngoài trời: {city}")


@app.post("/ui/weather/locate", response_class=HTMLResponse)
def ui_weather_locate(request: Request) -> HTMLResponse:
    session = _read_session_cookies(request)
    try:
        fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        client_ip = fwd or (request.client.host if request.client else "")
        loc = locate_by_ip(client_ip)
        session["city"] = loc["name"]
        session["lat"] = loc["lat"]
        session["lon"] = loc["lon"]
        return render_workspace_response(request, session, toast=f"Đã định vị khu vực: {loc['name']}")
    except Exception:
        return render_workspace_response(request, session, toast="Không tự định vị được – hãy chọn tỉnh/thành bên dưới", toast_type="warn")


@app.post("/ui/weather/search", response_class=HTMLResponse)
def ui_weather_search(request: Request, q: str = Form("")) -> HTMLResponse:
    session = _read_session_cookies(request)
    try:
        found = search_locations(q)
    except Exception:
        found = []
    return templates.TemplateResponse(
        request,
        "partials/city_results.html",
        {"request": request, "results": found, "query": q},
    )


# =============================================================================
# REST API JSON & WEBSOCKET (GIỮ ĐẦY ĐỦ CHO SWAGGER /docs & TÍCH HỢP NGOÀI)
# =============================================================================


def get_user_id(request: Request) -> int:
    raw = request.headers.get("x-user-id") or request.query_params.get("userId") or "1"
    try:
        return int(raw)
    except ValueError:
        return 1


@app.websocket("/")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    ws_clients.add(ws)
    try:
        await ws.send_text(json.dumps({"type": "connected", "iot": iot.get_status()}))
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_clients.discard(ws)
    except Exception:
        ws_clients.discard(ws)


@app.get("/api/state")
def api_state(request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    state = get_full_state_for_user(user_id)
    if not state:
        raise HTTPException(status_code=404, detail="Không tìm thấy người dùng")
    lan_ip = detect_lan_ip()
    public_url = os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
    return {
        **state,
        "energy": compute_energy_summary(state["rooms"], state["devices"]),
        "iot": iot.get_status(),
        "network": {
            "lanIp": lan_ip,
            "port": PORT,
            "lanUrl": f"http://{lan_ip}:{PORT}",
            "localUrl": f"http://localhost:{PORT}",
            "publicUrl": public_url,
        },
    }


@app.get("/api/weather")
def api_weather(lat: float = 21.0285, lon: float = 105.8542, city: str = "Hà Nội") -> dict[str, Any]:
    try:
        data = fetch_outdoor_weather(lat, lon, city)
        return {**data, "presets": PRESET_CITIES}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Không tải được dữ liệu thời tiết: {exc}")


@app.get("/api/weather/search")
def api_weather_search(q: str = "") -> dict[str, Any]:
    try:
        return {"results": search_locations(q)}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Không tìm được địa phương: {exc}")


@app.get("/api/weather/locate")
def api_weather_locate(request: Request, lat: float | None = None, lon: float | None = None) -> dict[str, Any]:
    try:
        if lat is not None and lon is not None:
            return {"name": reverse_geocode_city(lat, lon), "lat": lat, "lon": lon}
        fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        client_ip = fwd or (request.client.host if request.client else "")
        return locate_by_ip(client_ip)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Không định vị được vị trí: {exc}")


@app.get("/api/qr")
def api_qr(request: Request) -> dict[str, Any]:
    lan_ip = detect_lan_ip()
    lan_url = f"http://{lan_ip}:{PORT}"
    public_url = os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
    host = request.headers.get("host")
    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
    url = public_url or (f"{scheme}://{host}" if host else lan_url)
    return {"url": url, "lanUrl": lan_url, "publicUrl": public_url, "lanIp": lan_ip, "port": PORT, "dataUrl": make_qr_data_url(url)}


@app.post("/api/command")
async def api_command(request: Request) -> dict[str, Any]:
    body = await request.json()
    return execute_vietnamese_command(str(body.get("text", "")), get_user_id(request), iot)


@app.post("/api/devices/all")
async def api_devices_all(request: Request) -> dict[str, Any]:
    body = await request.json()
    target = 1 if body.get("state") else 0
    changed = iot.set_all_devices(target, get_user_id(request), body.get("clientType") or "API Toàn nhà")
    return {"ok": True, "changed": changed}


@app.post("/api/devices/{device_id}/toggle")
async def api_toggle_device(device_id: int, request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    if not can_user_control_device(user_id, device_id):
        raise HTTPException(status_code=403, detail="Không có quyền điều khiển phòng này")
    conn = get_conn()
    try:
        device = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone()
    finally:
        conn.close()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")
    body = await request.json()
    nxt = (1 if body["state"] else 0) if "state" in body else (0 if device["TrangThai"] else 1)
    updated = iot.apply_device_state(device_id, nxt, user_id, body.get("clientType") or "REST API", True)
    return {"device": updated}


@app.post("/api/esp32/button/{gpio}")
def api_esp32_button(gpio: int) -> dict[str, Any]:
    updated = iot.simulate_physical_button(gpio)
    if not updated:
        raise HTTPException(status_code=404, detail="Không có thiết bị gắn chân GPIO này")
    return {"device": updated}


@app.post("/api/esp32/sensor")
async def api_esp32_sensor(request: Request) -> dict[str, Any]:
    body = await request.json()
    results: dict[str, Any] = {}
    if isinstance(body.get("temp"), (int, float)):
        results["temp"] = iot.update_sensor_reading("NhietDo", float(body["temp"]), "API DHT22")
    if isinstance(body.get("hum"), (int, float)):
        results["hum"] = iot.update_sensor_reading("DoAm", float(body["hum"]), "API DHT22")
    return results


# Serve static assets (CSS, room photos, icon, manifest, vendored htmx)
app.mount("/", StaticFiles(directory=str(PUBLIC_DIR)), name="public")
