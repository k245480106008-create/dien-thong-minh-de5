"""
Đề tài 5: Firmware MicroPython cho ESP32 (chạy trên Wokwi MicroPython hoặc mạch ESP32 thật)
Phần cứng:
  - 4 Relay / LED tại GPIO: 26, 27, 14, 12
  - 4 Nút nhấn vật lý tại GPIO: 32, 33, 25, 13 (INPUT_PULLUP)
  - 1 Cảm biến DHT22 tại GPIO: 15
Giao tiếp MQTT 2 chiều qua broker.emqx.io (topic: smarthome/de5/demo/#)
"""

import json
import time
import dht
import network
from machine import Pin
from umqtt.simple import MQTTClient

WIFI_SSID = "Wokwi-GUEST"
WIFI_PASS = ""
MQTT_HOST = "broker.emqx.io"
MQTT_PORT = 1883
TOPIC_PREFIX = b"smarthome/de5/demo"

RELAY_GPIOS = [26, 27, 14, 12]
BUTTON_GPIOS = [32, 33, 25, 13]
DHT_GPIO = 15

relays = [Pin(p, Pin.OUT, value=0) for p in RELAY_GPIOS]
buttons = [Pin(p, Pin.IN, Pin.PULL_UP) for p in BUTTON_GPIOS]
relay_states = [0, 0, 0, 0]
last_btn_states = [1, 1, 1, 1]
sensor = dht.DHT22(Pin(DHT_GPIO))


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    wlan.connect(WIFI_SSID, WIFI_PASS)
    print("Dang ket noi WiFi", end="")
    while not wlan.isconnected():
        print(".", end="")
        time.sleep(0.3)
    print("\nWiFi OK:", wlan.ifconfig()[0])


def publish_state(client, idx):
    topic = TOPIC_PREFIX + b"/state/" + str(RELAY_GPIOS[idx]).encode()
    client.publish(topic, b"1" if relay_states[idx] else b"0", retain=True)


def make_callback(client):
    def on_message(topic, msg):
        val = msg.decode().strip().upper()
        for i, gpio in enumerate(RELAY_GPIOS):
            expected = TOPIC_PREFIX + b"/cmd/" + str(gpio).encode()
            if topic == expected:
                nxt = 1 if val in ("1", "ON") else 0
                relay_states[i] = nxt
                relays[i].value(nxt)
                publish_state(client, i)
    return on_message


def main():
    connect_wifi()
    client = MQTTClient("esp32-py-de5", MQTT_HOST, port=MQTT_PORT)
    client.set_callback(make_callback(client))
    client.connect()
    client.subscribe(TOPIC_PREFIX + b"/cmd/#")
    print("MQTT Connected!")

    last_dht_ms = time.ticks_ms()

    while True:
        client.check_msg()

        # Đọc 4 nút nhấn vật lý đồng bộ ngược về App
        for i, btn in enumerate(buttons):
            reading = btn.value()
            if last_btn_states[i] == 1 and reading == 0:
                relay_states[i] = 0 if relay_states[i] else 1
                relays[i].value(relay_states[i])
                publish_state(client, i)
                time.sleep_ms(180)
            last_btn_states[i] = reading

        # Gửi dữ liệu cảm biến DHT22 mỗi 4 giây
        if time.ticks_diff(time.ticks_ms(), last_dht_ms) > 4000:
            last_dht_ms = time.ticks_ms()
            try:
                sensor.measure()
                payload = json.dumps({
                    "temp": round(sensor.temperature(), 1),
                    "hum": round(sensor.humidity(), 0),
                })
                client.publish(TOPIC_PREFIX + b"/sensor/dht22", payload.encode())
            except Exception:
                pass

        time.sleep_ms(40)


if __name__ == "__main__":
    main()
