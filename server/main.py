from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import socket
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import qrcode
import qrcode.image.svg
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .db import can_user_control_device, get_conn, get_full_state_for_user, init_database
from .iot import IoTBridge
from .weather import PRESET_CITIES, fetch_outdoor_weather, locate_by_ip, reverse_geocode_city, search_locations

PUBLIC_DIR = Path(__file__).resolve().parent.parent / "public"
PORT = int(os.getenv("PORT", "3000"))

ws_clients: set[WebSocket] = set()
main_loop: asyncio.AbstractEventLoop | None = None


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
    dead: list[WebSocket] = []
    for ws in list(ws_clients):
        try:
            await ws.send_text(text)
        except Exception:
            dead.append(ws)
    for ws in dead:
        ws_clients.discard(ws)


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
    title="Điện Thông Minh – Hệ Thống Điều Khiển IoT (Python FastAPI)",
    version="2.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def no_stale_ui_cache(request: Request, call_next):
    response = await call_next(request)
    p = request.url.path
    if p == "/" or p.endswith((".html", ".css", ".js")):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    return response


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


# --- API ROUTES ---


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
    return {
        "url": url,
        "lanUrl": lan_url,
        "publicUrl": public_url,
        "lanIp": lan_ip,
        "port": PORT,
        "dataUrl": make_qr_data_url(url),
    }


@app.post("/api/auth/login")
async def api_login(request: Request) -> dict[str, Any]:
    body = await request.json()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT MaND, HoTen, Email, VaiTro FROM NguoiDung WHERE Email = ? AND MatKhau = ?",
            (body.get("email"), body.get("password")),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(status_code=401, detail="Sai email hoặc mật khẩu")
    return {"user": dict(row)}


@app.post("/api/scenes/{scene_id}")
async def api_scene(scene_id: str, request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    body = await request.json()
    client_type = body.get("clientType") or "Ngữ cảnh nhanh"

    conn = get_conn()
    try:
        devices = [dict(r) for r in conn.execute("SELECT * FROM ThietBi ORDER BY MaTB").fetchall()]
    finally:
        conn.close()

    scenes = {
        "ve-nha": {"name": "Về nhà", "on": [26, 12], "off": []},
        "thu-gian": {"name": "Thư giãn", "on": [26, 27], "off": [12]},
        "di-ngu": {"name": "Đi ngủ", "on": [14], "off": [26, 27, 12]},
        "ra-ngoai": {"name": "Ra ngoài (Tiết kiệm điện)", "on": [], "off": [d["MaChanGPIO"] for d in devices]},
    }
    scene = scenes.get(scene_id)
    if not scene:
        raise HTTPException(status_code=404, detail="Không tìm thấy ngữ cảnh")

    changed = 0
    for d in devices:
        if not can_user_control_device(user_id, d["MaTB"]):
            continue
        target = None
        if d["MaChanGPIO"] in scene["on"]:
            target = 1
        elif d["MaChanGPIO"] in scene["off"]:
            target = 0
        if target is not None and d["TrangThai"] != target:
            iot.apply_device_state(d["MaTB"], target, user_id, f"{client_type}: {scene['name']}", True)
            changed += 1

    return {"ok": True, "scene": scene["name"], "changed": changed}


@app.patch("/api/permissions")
async def api_permissions(request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    conn = get_conn()
    try:
        user = conn.execute("SELECT VaiTro FROM NguoiDung WHERE MaND = ?", (user_id,)).fetchone()
        if not user or user["VaiTro"] != "ChuNha":
            raise HTTPException(status_code=403, detail="Chỉ Chủ nhà mới được thay đổi phân quyền phòng")
        body = await request.json()
        conn.execute(
            """INSERT INTO PhanQuyenPhong (MaND, MaPhong, QuyenDieuKhien)
               VALUES (?, ?, ?)
               ON CONFLICT(MaND, MaPhong) DO UPDATE SET QuyenDieuKhien = excluded.QuyenDieuKhien""",
            (int(body["maND"]), int(body["maPhong"]), 1 if body.get("quyenDieuKhien") else 0),
        )
        conn.commit()
    finally:
        conn.close()
    broadcast_event({"type": "structure_updated"})
    return {"ok": True}


@app.post("/api/devices/all")
async def api_devices_all(request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    body = await request.json()
    target_state = 1 if body.get("state") else 0
    client_type = body.get("clientType") or ("Bật tất cả nhà" if target_state else "Tắt tất cả nhà")

    conn = get_conn()
    try:
        devices = [dict(r) for r in conn.execute("SELECT MaTB, TrangThai FROM ThietBi ORDER BY MaTB").fetchall()]
    finally:
        conn.close()

    changed = 0
    for d in devices:
        if can_user_control_device(user_id, d["MaTB"]) and d["TrangThai"] != target_state:
            iot.apply_device_state(d["MaTB"], target_state, user_id, client_type, True)
            changed += 1
    return {"ok": True, "changed": changed}


@app.post("/api/devices/{device_id}/toggle")
async def api_toggle_device(device_id: int, request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    if not can_user_control_device(user_id, device_id):
        raise HTTPException(
            status_code=403, detail="Tài khoản này không có quyền điều khiển thiết bị trong phòng này"
        )
    conn = get_conn()
    try:
        device = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone()
    finally:
        conn.close()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")

    body = await request.json()
    if "state" in body:
        requested_state = 1 if body["state"] else 0
    else:
        requested_state = 0 if device["TrangThai"] else 1
    client_type = body.get("clientType") or "Ứng dụng điều khiển"
    updated = iot.apply_device_state(device_id, requested_state, user_id, client_type, True)
    return {"device": updated}


@app.post("/api/rooms/{room_id}/all")
async def api_room_all(room_id: int, request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    body = await request.json()
    target_state = 1 if body.get("state") else 0
    client_type = body.get("clientType") or "Điều khiển nhanh theo phòng"

    conn = get_conn()
    try:
        devices = [dict(r) for r in conn.execute("SELECT MaTB FROM ThietBi WHERE MaPhong = ?", (room_id,)).fetchall()]
    finally:
        conn.close()

    for d in devices:
        if can_user_control_device(user_id, d["MaTB"]):
            iot.apply_device_state(d["MaTB"], target_state, user_id, client_type, True)
    return {"ok": True}


@app.post("/api/devices", status_code=201)
async def api_add_device(request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    body = await request.json()
    conn = get_conn()
    try:
        user = conn.execute("SELECT VaiTro FROM NguoiDung WHERE MaND = ?", (user_id,)).fetchone()
        if not user or user["VaiTro"] != "ChuNha":
            raise HTTPException(status_code=403, detail="Chỉ Chủ nhà mới được thêm thiết bị mới")
        ten_tb = str(body.get("tenTB", "")).strip()
        ma_phong = body.get("maPhong")
        if not ten_tb or not ma_phong:
            raise HTTPException(status_code=400, detail="Vui lòng nhập tên thiết bị và chọn phòng")
        cur = conn.execute(
            """INSERT INTO ThietBi (TenTB, LoaiTB, MaChanGPIO, TrangThai, TrangThaiKetNoi, CongSuatW, MaPhong)
               VALUES (?, ?, ?, 0, 'Online', ?, ?)""",
            (
                ten_tb,
                body.get("loaiTB", "Den"),
                int(body.get("maChanGPIO", 25)),
                int(body.get("congSuatW", 30)),
                int(ma_phong),
            ),
        )
        conn.commit()
        new_id = cur.lastrowid
    finally:
        conn.close()
    broadcast_event({"type": "structure_updated"})
    return {"MaTB": new_id}


@app.delete("/api/devices/{device_id}")
def api_delete_device(device_id: int, request: Request) -> dict[str, Any]:
    user_id = get_user_id(request)
    conn = get_conn()
    try:
        user = conn.execute("SELECT VaiTro FROM NguoiDung WHERE MaND = ?", (user_id,)).fetchone()
        if not user or user["VaiTro"] != "ChuNha":
            raise HTTPException(status_code=403, detail="Chỉ Chủ nhà mới được xóa thiết bị")
        conn.execute("DELETE FROM ThietBi WHERE MaTB = ?", (device_id,))
        conn.commit()
    finally:
        conn.close()
    broadcast_event({"type": "structure_updated"})
    return {"ok": True}


@app.post("/api/schedules", status_code=201)
async def api_add_schedule(request: Request) -> dict[str, Any]:
    body = await request.json()
    ma_tb = body.get("maTB")
    gio = body.get("gioThucHien")
    if not ma_tb or not gio:
        raise HTTPException(status_code=400, detail="Thiếu thiết bị hoặc giờ hẹn")
    conn = get_conn()
    try:
        cur = conn.execute(
            """INSERT INTO LichHenGio (MaTB, GioThucHien, HanhDong, LapLai, KichHoat)
               VALUES (?, ?, ?, ?, 1)""",
            (int(ma_tb), str(gio), body.get("hanhDong", "BAT"), body.get("lapLai", "Hàng ngày")),
        )
        conn.commit()
        new_id = cur.lastrowid
    finally:
        conn.close()
    broadcast_event({"type": "structure_updated"})
    return {"MaLich": new_id}


@app.patch("/api/schedules/{schedule_id}")
async def api_toggle_schedule(schedule_id: int, request: Request) -> dict[str, Any]:
    body = await request.json()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE LichHenGio SET KichHoat = ? WHERE MaLich = ?",
            (1 if body.get("kichHoat") else 0, schedule_id),
        )
        conn.commit()
    finally:
        conn.close()
    broadcast_event({"type": "structure_updated"})
    return {"ok": True}


@app.delete("/api/schedules/{schedule_id}")
def api_delete_schedule(schedule_id: int) -> dict[str, Any]:
    conn = get_conn()
    try:
        conn.execute("DELETE FROM LichHenGio WHERE MaLich = ?", (schedule_id,))
        conn.commit()
    finally:
        conn.close()
    broadcast_event({"type": "structure_updated"})
    return {"ok": True}


@app.patch("/api/rules/{rule_id}")
async def api_toggle_rule(rule_id: int, request: Request) -> dict[str, Any]:
    body = await request.json()
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE KichBanTuDong SET KichHoat = ? WHERE MaKB = ?",
            (1 if body.get("kichHoat") else 0, rule_id),
        )
        conn.commit()
    finally:
        conn.close()
    broadcast_event({"type": "structure_updated"})
    return {"ok": True}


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
        results["temp"] = iot.update_sensor_reading("NhietDo", float(body["temp"]), "Mô phỏng DHT22")
    if isinstance(body.get("hum"), (int, float)):
        results["hum"] = iot.update_sensor_reading("DoAm", float(body["hum"]), "Mô phỏng DHT22")
    return results


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(PUBLIC_DIR / "index.html")


# Serve remaining static PWA assets (styles.css, app.js, sw.js, icon.svg, manifest.webmanifest)
app.mount("/", StaticFiles(directory=str(PUBLIC_DIR)), name="public")
