from __future__ import annotations

import json
import os
import random
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

import paho.mqtt.client as mqtt

from .db import get_conn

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
        self._stop_event = threading.Event()
        self.packet_log: list[dict[str, str]] = [
            {
                "time": datetime.now(timezone.utc).isoformat(),
                "dir": "SYS",
                "topic": f"{TOPIC_PREFIX}/status",
                "payload": "Python IoT Bridge Online (Ready)",
            }
        ]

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
        if len(self.packet_log) > 20:
            self.packet_log.pop()

    def start(self) -> None:
        self._connect_mqtt()
        scheduler_thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        scheduler_thread.start()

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
                self.on_state_changed({"type": "iot_status"})

            def on_disconnect(c: mqtt.Client, userdata: Any, flags: Any, rc: Any, props: Any = None) -> None:
                if self.mqtt_connected:
                    self.mqtt_connected = False
                    self.on_state_changed({"type": "iot_status"})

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

            conn.execute(
                "UPDATE ThietBi SET TrangThai = ?, TrangThaiKetNoi = ? WHERE MaTB = ?",
                (normalized, status_text, device_id),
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
        self.record_packet("TX", f"{TOPIC_PREFIX}/cmd/{gpio}", "1" if normalized else "0")
        if publish_mqtt and self.mqtt_connected and self.mqtt_client is not None:
            try:
                self.mqtt_client.publish(f"{TOPIC_PREFIX}/cmd/{gpio}", "1" if normalized else "0", qos=0, retain=True)
            except Exception:
                pass

        self.on_state_changed(
            {
                "type": "device_updated",
                "deviceId": device_id,
                "gpio": gpio,
                "state": normalized,
                "source": source,
            }
        )
        return updated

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

        self.on_state_changed(
            {
                "type": "sensor_updated",
                "sensorId": sensor_id,
                "loaiCB": loai_cb,
                "value": rounded,
                "source": source,
                "triggeredRules": triggered,
            }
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

    def _scheduler_loop(self) -> None:
        while not self._stop_event.is_set():
            now = datetime.now()
            hhmm = now.strftime("%H:%M")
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
                        self.apply_device_state(
                            dev["MaTB"],
                            target_state,
                            None,
                            f"Hẹn giờ tự động ({hhmm})",
                            True,
                        )
            time.sleep(5)

    def get_status(self) -> dict[str, Any]:
        return {
            "esp32Online": self.esp32_online,
            "mqttConnected": self.mqtt_connected,
            "brokerUrl": self.broker_url,
            "topicPrefix": self.topic_prefix,
            "packetLog": self.packet_log,
        }
