"""
Đề tài 5: Firmware MicroPython cho ESP32 (hỗ trợ điều khiển ĐỘNG mọi chân GPIO an toàn từ App)
Phần cứng mặc định:
  - 4 Relay / LED tại GPIO: 26, 27, 14, 12 (và tự động hỗ trợ thêm các chân GPIO khác khi thêm thiết bị trên App)
  - 2 Nút nhấn vật lý tại GPIO: 32 (Đèn PK), 33 (Quạt PK)
  - 1 Cảm biến DHT22 tại GPIO: 15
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

SAFE_OUTPUT_GPIOS = {2, 4, 5, 12, 13, 14, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27}
DEFAULT_OUTPUTS = [26, 27, 14, 12]
BUTTON_PAIRS = [(32, 26), (33, 27)]
DHT_GPIO = 15

output_pins = {p: Pin(p, Pin.OUT, value=0) for p in DEFAULT_OUTPUTS}
output_states = {p: 0 for p in DEFAULT_OUTPUTS}
buttons = [(Pin(b, Pin.IN, Pin.PULL_UP), target) for b, target in BUTTON_PAIRS]
last_btn = [1] * len(buttons)
sensor = dht.DHT22(Pin(DHT_GPIO))


def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    wlan.connect(WIFI_SSID, WIFI_PASS)
    while not wlan.isconnected():
        time.sleep(0.3)
    print("WiFi OK:", wlan.ifconfig()[0])


def set_gpio(client, gpio, val):
    if gpio not in SAFE_OUTPUT_GPIOS:
        return
    if gpio not in output_pins:
        output_pins[gpio] = Pin(gpio, Pin.OUT, value=0)
    output_states[gpio] = 1 if val else 0
    output_pins[gpio].value(output_states[gpio])
    client.publish(
        TOPIC_PREFIX + b"/state/" + str(gpio).encode(),
        b"1" if output_states[gpio] else b"0",
        retain=True,
    )
    print(f"[ESP32] GPIO {gpio} -> {'BAT' if output_states[gpio] else 'TAT'}")


def main():
    connect_wifi()
    client = MQTTClient("esp32-py-de5", MQTT_HOST, port=MQTT_PORT)

    def on_message(topic, msg):
        prefix = TOPIC_PREFIX + b"/cmd/"
        if not topic.startswith(prefix):
            return
        try:
            gpio = int(topic[len(prefix):].decode())
        except ValueError:
            return
        val = msg.decode().strip().upper() in ("1", "ON", "TRUE")
        set_gpio(client, gpio, val)

    client.set_callback(on_message)
    client.connect()
    client.subscribe(TOPIC_PREFIX + b"/cmd/#")
    print("MQTT Connected!")

    last_dht_ms = time.ticks_ms()
    while True:
        client.check_msg()

        for i, (btn, target_gpio) in enumerate(buttons):
            reading = btn.value()
            if last_btn[i] == 1 and reading == 0:
                set_gpio(client, target_gpio, 0 if output_states.get(target_gpio, 0) else 1)
                time.sleep_ms(200)
            last_btn[i] = reading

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
