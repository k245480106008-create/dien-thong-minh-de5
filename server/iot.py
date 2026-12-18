from __future__ import annotations

import json
import os
import random
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import paho.mqtt.client as mqtt

from .db import can_user_control_device, get_conn, get_system_settings, set_system_setting

MQTT_BROKER_HOST = os.getenv("MQTT_BROKER_HOST", "broker.emqx.io")
MQTT_BROKER_PORT = int(os.getenv("MQTT_BROKER_PORT", "1883"))
TOPIC_PREFIX = os.getenv("MQTT_PREFIX", "smarthome/de5/demo")


class IoTBridge:
    def __init__(self, on_state_changed: Callable[[dict[str, Any]], None]) -> None:
        self.on_state_changed = on_state_changed
        self.mqtt_connected = False
        self.mqtt_client: mqtt.Client | None = None
        self.esp32_online = True
        self.topic_prefix = TOPIC_PREFIX
        self.broker_url = f"mqtt://{MQTT_BROKER_HOST}:{MQTT_BROKER_PORT}"
        self.last_schedule_minute = ""
        self.last_presence_tick = 0.0
        self._stop_event = threading.Event()
        self.packet_log: list[dict[str, str]] = [
            {
                "time": datetime.now(timezone.utc).isoformat(),
                "dir": "SYS",
                "topic": f"{TOPIC_PREFIX}/status",
                "payload": "Python IoT Bridge Online (Ready)",
            }
        ]

    def notify_change(self, event_type: str = "structure_updated", extra: dict[str, Any] | None = None) -> None:
        payload = {"type": event_type, **(extra or {})}
        self.on_state_changed(payload)

    def record_packet(self, direction: str, topic: str, payload: Any) -> None:
        self.packet_log.insert(
            0,
            {
                "time": datetime.now(timezone.utc).isoformat(),
                "dir": direction,
                "topic": topic,
                "payload": str(payload),
            },
        )
        if len(self.packet_log) > 25:
            self.packet_log.pop()

    def start(self) -> None:
        self._connect_mqtt()
        worker = threading.Thread(target=self._background_loop, daemon=True)
        worker.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self.mqtt_client is not None:
            try:
                self.mqtt_client.loop_stop()
                self.mqtt_client.disconnect()
            except Exception:
                pass

    def _connect_mqtt(self) -> None:
        try:
            client_id = f"smarthome-py-{random.randint(100000, 999999)}"
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)

            def on_connect(c: mqtt.Client, userdata: Any, flags: Any, rc: Any, props: Any = None) -> None:
                self.mqtt_connected = True
                c.subscribe(f"{TOPIC_PREFIX}/state/#")
                c.subscribe(f"{TOPIC_PREFIX}/sensor/#")
                c.subscribe(f"{TOPIC_PREFIX}/status")
                self.record_packet("SYS", f"{TOPIC_PREFIX}/#", "MQTT Connected (EMQX)")
                self.notify_change("iot_status")

            def on_disconnect(c: mqtt.Client, userdata: Any, flags: Any, rc: Any, props: Any = None) -> None:
                if self.mqtt_connected:
                    self.mqtt_connected = False
                    self.notify_change("iot_status")

            def on_message(c: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
                payload = msg.payload.decode("utf-8", errors="ignore").strip()
                self._handle_incoming_mqtt(msg.topic, payload)

            client.on_connect = on_connect
            client.on_disconnect = on_disconnect
            client.on_message = on_message
            client.connect_async(MQTT_BROKER_HOST, MQTT_BROKER_PORT, keepalive=60)
            client.loop_start()
            self.mqtt_client = client
        except Exception:
            self.mqtt_connected = False

    def _publish(self, subtopic: str, payload: str, retain: bool = True) -> None:
        full_topic = f"{TOPIC_PREFIX}/{subtopic}"
        self.record_packet("TX", full_topic, payload)
        if self.mqtt_connected and self.mqtt_client is not None:
            try:
                self.mqtt_client.publish(full_topic, payload, qos=0, retain=retain)
            except Exception:
                pass

    def _handle_incoming_mqtt(self, topic: str, payload: str) -> None:
        if topic.startswith(f"{TOPIC_PREFIX}/state/"):
            try:
                gpio = int(topic.rsplit("/", 1)[-1])
            except ValueError:
                return
            next_state = 1 if payload in ("1", "ON", "on", "true") else 0
            conn = get_conn()
            try:
                device = conn.execute("SELECT * FROM ThietBi WHERE MaChanGPIO = ?", (gpio,)).fetchone()
            finally:
                conn.close()
            if device and device["TrangThai"] != next_state:
                self.apply_device_state(device["MaTB"], next_state, None, "Nút vật lý ESP32 (MQTT)", False)
            return

        if topic == f"{TOPIC_PREFIX}/sensor/dht22":
            try:
                data = json.loads(payload)
                if isinstance(data.get("temp"), (int, float)):
                    self.update_sensor_reading("NhietDo", float(data["temp"]), "ESP32 DHT22")
                if isinstance(data.get("hum"), (int, float)):
                    self.update_sensor_reading("DoAm", float(data["hum"]), "ESP32 DHT22")
            except Exception:
                pass

    def apply_device_state(
        self,
        device_id: int,
        next_state: int | bool,
        user_id: int | None,
        source: str,
        publish_mqtt: bool = True,
    ) -> dict[str, Any] | None:
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone()
            if not row:
                return None

            normalized = 1 if next_state else 0
            action_label = "BAT" if normalized else "TAT"
            now = datetime.now(timezone.utc).isoformat()
            status_text = "Online" if self.esp32_online else "Offline"

            # Khi tắt thiết bị thì xóa luôn hẹn giờ đếm ngược cũ
            if normalized == 0:
                conn.execute(
                    "UPDATE ThietBi SET TrangThai = 0, TrangThaiKetNoi = ?, HenTatLuc = NULL WHERE MaTB = ?",
                    (status_text, device_id),
                )
            else:
                conn.execute(
                    "UPDATE ThietBi SET TrangThai = 1, TrangThaiKetNoi = ? WHERE MaTB = ?",
                    (status_text, device_id),
                )

            conn.execute(
                """INSERT INTO NhatKyHoatDong (MaTB, MaND, HanhDong, NguonLenh, ThoiGian)
                   VALUES (?, ?, ?, ?, ?)""",
                (device_id, user_id, action_label, source, now),
            )
            conn.commit()
            updated = dict(conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone())
        finally:
            conn.close()

        gpio = updated["MaChanGPIO"]
        if publish_mqtt:
            self._publish(f"cmd/{gpio}", "1" if normalized else "0", retain=True)
        else:
            self.record_packet("RX", f"{TOPIC_PREFIX}/state/{gpio}", "1" if normalized else "0")

        self.notify_change(
            "device_updated",
            {"deviceId": device_id, "gpio": gpio, "state": normalized, "source": source},
        )
        return updated

    def set_device_level(self, device_id: int, level: int, user_id: int | None, source: str = "Chỉnh mức hoạt động") -> dict[str, Any] | None:
        lvl = max(10, min(100, int(level)))
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone()
            if not row:
                return None
            was_off = row["TrangThai"] == 0
            conn.execute("UPDATE ThietBi SET DoSang = ?, TrangThai = 1 WHERE MaTB = ?", (lvl, device_id))
            conn.execute(
                """INSERT INTO NhatKyHoatDong (MaTB, MaND, HanhDong, NguonLenh, ThoiGian)
                   VALUES (?, ?, 'BAT', ?, ?)""",
                (device_id, user_id, f"{source} ({lvl}%)", datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
            updated = dict(conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone())
        finally:
            conn.close()

        gpio = updated["MaChanGPIO"]
        if was_off:
            self._publish(f"cmd/{gpio}", "1", retain=True)
        self._publish(f"level/{gpio}", str(lvl), retain=True)
        self.notify_change("device_updated", {"deviceId": device_id, "level": lvl})
        return updated

    def set_device_kelvin(self, device_id: int, kelvin: int, user_id: int | None) -> dict[str, Any] | None:
        k = 2700 if kelvin < 3400 else (4000 if kelvin < 5200 else 6500)
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone()
            if not row:
                return None
            conn.execute("UPDATE ThietBi SET NhietDoMau = ?, TrangThai = 1 WHERE MaTB = ?", (k, device_id))
            conn.commit()
            updated = dict(conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone())
        finally:
            conn.close()

        self._publish(f"cmd/{updated['MaChanGPIO']}", "1", retain=True)
        self._publish(f"kelvin/{updated['MaChanGPIO']}", str(k), retain=True)
        self.notify_change("device_updated", {"deviceId": device_id, "kelvin": k})
        return updated

    def set_countdown_timer(self, device_id: int, minutes: int, user_id: int | None, source: str = "Hẹn tắt đếm ngược") -> dict[str, Any] | None:
        conn = get_conn()
        try:
            row = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone()
            if not row:
                return None
            if minutes <= 0:
                conn.execute("UPDATE ThietBi SET HenTatLuc = NULL WHERE MaTB = ?", (device_id,))
            else:
                target_iso = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()
                conn.execute(
                    "UPDATE ThietBi SET TrangThai = 1, HenTatLuc = ? WHERE MaTB = ?",
                    (target_iso, device_id),
                )
                conn.execute(
                    """INSERT INTO NhatKyHoatDong (MaTB, MaND, HanhDong, NguonLenh, ThoiGian)
                       VALUES (?, ?, 'BAT', ?, ?)""",
                    (device_id, user_id, f"{source} ({minutes} phút)", datetime.now(timezone.utc).isoformat()),
                )
            conn.commit()
            updated = dict(conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (device_id,)).fetchone())
        finally:
            conn.close()

        if minutes > 0:
            self._publish(f"cmd/{updated['MaChanGPIO']}", "1", retain=True)
        self.notify_change("device_updated", {"deviceId": device_id})
        return updated

    def set_all_devices(self, target_state: int, user_id: int, source: str) -> int:
        conn = get_conn()
        try:
            devices = [dict(r) for r in conn.execute("SELECT MaTB, TrangThai FROM ThietBi ORDER BY MaTB").fetchall()]
        finally:
            conn.close()
        changed = 0
        for d in devices:
            if can_user_control_device(user_id, d["MaTB"]) and d["TrangThai"] != target_state:
                self.apply_device_state(d["MaTB"], target_state, user_id, source, True)
                changed += 1
        return changed

    def run_scene(self, scene_id: str, user_id: int, source: str) -> int:
        conn = get_conn()
        try:
            devices = [dict(r) for r in conn.execute("SELECT * FROM ThietBi ORDER BY MaTB").fetchall()]
        finally:
            conn.close()

        scenes = {
            "ve-nha": {"on": [26, 12], "off": [], "kelvin": 4000, "level": 90},
            "thu-gian": {"on": [26, 27], "off": [12], "kelvin": 2700, "level": 55},
            "di-ngu": {"on": [14], "off": [26, 27, 12], "kelvin": 2700, "level": 30},
            "ra-ngoai": {"on": [], "off": [d["MaChanGPIO"] for d in devices], "kelvin": None, "level": None},
        }
        sc = scenes.get(scene_id)
        if not sc:
            return 0
        changed = 0
        for d in devices:
            if not can_user_control_device(user_id, d["MaTB"]):
                continue
            gpio = d["MaChanGPIO"]
            if gpio in sc["on"]:
                if d["TrangThai"] != 1:
                    self.apply_device_state(d["MaTB"], 1, user_id, source, True)
                    changed += 1
                if d["LoaiTB"] == "Den" and sc["level"]:
                    self.set_device_level(d["MaTB"], sc["level"], user_id, source)
                if d["LoaiTB"] == "Den" and sc["kelvin"]:
                    self.set_device_kelvin(d["MaTB"], sc["kelvin"], user_id)
            elif gpio in sc["off"] and d["TrangThai"] != 0:
                self.apply_device_state(d["MaTB"], 0, user_id, source, True)
                changed += 1
        return changed

    def trigger_sos_alarm(self, user_id: int) -> None:
        set_system_setting("alarm_triggered", "1")
        set_system_setting("security_mode", "DiVang")
        # Bật sáng toàn bộ đèn cảnh báo đột nhập (giống Loxone Security Alarm)
        conn = get_conn()
        try:
            lamps = [dict(r) for r in conn.execute("SELECT MaTB FROM ThietBi WHERE LoaiTB = 'Den'").fetchall()]
        finally:
            conn.close()
        for lamp in lamps:
            self.apply_device_state(lamp["MaTB"], 1, user_id, "CẢNH BÁO AN NINH (SOS)", True)
        self._publish("alarm", "SOS_ON", retain=False)
        self.notify_change("security_updated")

    def simulate_physical_button(self, gpio: int) -> dict[str, Any] | None:
        conn = get_conn()
        try:
            device = conn.execute("SELECT * FROM ThietBi WHERE MaChanGPIO = ?", (gpio,)).fetchone()
        finally:
            conn.close()
        if not device:
            return None
        next_state = 0 if device["TrangThai"] else 1
        return self.apply_device_state(device["MaTB"], next_state, None, "Nút nhấn vật lý ESP32", True)

    def update_sensor_reading(self, loai_cb: str, value: float, source: str = "Cảm biến DHT22") -> dict[str, Any] | None:
        rounded = round(float(value), 1)
        now = datetime.now(timezone.utc).isoformat()
        conn = get_conn()
        try:
            sensor = conn.execute("SELECT * FROM CamBien WHERE LoaiCB = ?", (loai_cb,)).fetchone()
            if not sensor:
                return None
            sensor_id = sensor["MaCB"]
            don_vi = sensor["DonVi"]
            conn.execute(
                "UPDATE CamBien SET GiaTri = ?, ThoiGianCapNhat = ? WHERE MaCB = ?",
                (rounded, now, sensor_id),
            )
            conn.commit()
        finally:
            conn.close()

        self.record_packet("RX", f"{TOPIC_PREFIX}/sensor/{loai_cb.lower()}", f"{rounded}{don_vi}")
        triggered = self._evaluate_automation_rules(sensor_id, rounded)

        self.notify_change(
            "sensor_updated",
            {"sensorId": sensor_id, "loaiCB": loai_cb, "value": rounded, "source": source, "triggeredRules": triggered},
        )
        return {"sensorId": sensor_id, "value": rounded, "triggeredRules": triggered}

    def _evaluate_automation_rules(self, sensor_id: int, current_value: float) -> list[dict[str, Any]]:
        conn = get_conn()
        try:
            rules = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM KichBanTuDong WHERE MaCB = ? AND KichHoat = 1", (sensor_id,)
                ).fetchall()
            ]
        finally:
            conn.close()

        triggered: list[dict[str, Any]] = []
        for rule in rules:
            op = rule["ToanTu"]
            threshold = float(rule["NguongGiaTri"])
            matched = (
                (op == ">" and current_value > threshold)
                or (op == "<" and current_value < threshold)
                or (op == ">=" and current_value >= threshold)
                or (op == "<=" and current_value <= threshold)
            )
            if not matched:
                continue

            target_state = 1 if rule["HanhDong"] == "BAT" else 0
            conn = get_conn()
            try:
                dev = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (rule["MaTB"],)).fetchone()
            finally:
                conn.close()
            if dev and dev["TrangThai"] != target_state:
                self.apply_device_state(
                    dev["MaTB"],
                    target_state,
                    None,
                    f"Kịch bản tự động: {rule['TenKB']}",
                    True,
                )
                triggered.append(
                    {
                        "ruleId": rule["MaKB"],
                        "name": rule["TenKB"],
                        "deviceName": dev["TenTB"],
                        "action": rule["HanhDong"],
                    }
                )
        return triggered

    def _background_loop(self) -> None:
        """Luồng nền thuần Python: Hẹn giờ hàng ngày + Hẹn tắt đếm ngược + Giả lập có người ở nhà."""
        while not self._stop_event.is_set():
            now_utc = datetime.now(timezone.utc)

            # 1. Kiểm tra hẹn tắt đếm ngược (Countdown Auto-Off)
            conn = get_conn()
            try:
                timed_devs = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT MaTB, HenTatLuc FROM ThietBi WHERE TrangThai = 1 AND HenTatLuc IS NOT NULL"
                    ).fetchall()
                ]
            finally:
                conn.close()
            for td in timed_devs:
                try:
                    deadline = datetime.fromisoformat(td["HenTatLuc"])
                    if now_utc >= deadline:
                        self.apply_device_state(td["MaTB"], 0, None, "Tự động tắt (Hết giờ đếm ngược)", True)
                except Exception:
                    pass

            # 2. Kiểm tra lịch hẹn giờ cố định theo phút (HH:MM)
            hhmm = datetime.now().strftime("%H:%M")
            if hhmm != self.last_schedule_minute:
                self.last_schedule_minute = hhmm
                conn = get_conn()
                try:
                    due = [
                        dict(r)
                        for r in conn.execute(
                            "SELECT * FROM LichHenGio WHERE GioThucHien = ? AND KichHoat = 1", (hhmm,)
                        ).fetchall()
                    ]
                finally:
                    conn.close()
                for sch in due:
                    target_state = 1 if sch["HanhDong"] == "BAT" else 0
                    conn = get_conn()
                    try:
                        dev = conn.execute("SELECT * FROM ThietBi WHERE MaTB = ?", (sch["MaTB"],)).fetchone()
                    finally:
                        conn.close()
                    if dev and dev["TrangThai"] != target_state:
                        self.apply_device_state(dev["MaTB"], target_state, None, f"Hẹn giờ tự động ({hhmm})", True)

            # 3. Giả lập có người ở nhà (Loxone Presence Simulation) – luân phiên đèn mỗi 45 giây khi Đi vắng
            settings = get_system_settings()
            if settings.get("security_mode") == "DiVang" and settings.get("presence_sim") == "1":
                now_ts = time.time()
                if now_ts - self.last_presence_tick >= 45:
                    self.last_presence_tick = now_ts
                    conn = get_conn()
                    try:
                        lamps = [
                            dict(r)
                            for r in conn.execute(
                                "SELECT MaTB, TrangThai FROM ThietBi WHERE LoaiTB = 'Den' ORDER BY MaTB"
                            ).fetchall()
                        ]
                    finally:
                        conn.close()
                    if lamps:
                        pick = random.choice(lamps)
                        self.apply_device_state(
                            pick["MaTB"],
                            0 if pick["TrangThai"] else 1,
                            None,
                            "Giả lập có người ở nhà (An ninh)",
                            True,
                        )

            time.sleep(2)

    def get_status(self) -> dict[str, Any]:
        return {
            "esp32Online": self.esp32_online,
            "mqttConnected": self.mqtt_connected,
            "brokerUrl": self.broker_url,
            "topicPrefix": self.topic_prefix,
            "packetLog": self.packet_log,
        }
