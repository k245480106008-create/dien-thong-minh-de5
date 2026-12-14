/*
 * Đề tài 5: Hệ thống thiết bị điện thông minh (ESP32 + 4 Relay + DHT22 + 4 Nút vật lý)
 * Chạy trực tiếp trên Wokwi (WiFi: Wokwi-GUEST) hoặc nạp lên mạch ESP32 thật.
 * Thư viện cần thêm trong Wokwi (libraries.txt):
 *   PubSubClient
 *   DHT sensor library for ESPx
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <DHTesp.h>

const char* WIFI_SSID = "Wokwi-GUEST";
const char* WIFI_PASS = "";
const char* MQTT_HOST = "broker.emqx.io";
const int   MQTT_PORT = 1883;
const char* TOPIC_PREFIX = "smarthome/de5/demo";

const int RELAY_PINS[4]  = {26, 27, 14, 12};
const int BUTTON_PINS[4] = {32, 33, 25, 13};
const int DHT_PIN        = 15;

bool relayState[4]       = {false, false, false, false};
bool lastBtnState[4]     = {HIGH, HIGH, HIGH, HIGH};
unsigned long lastDhtMs  = 0;

WiFiClient espClient;
PubSubClient mqtt(espClient);
DHTesp dht;

void publishRelayState(int idx) {
  String topic = String(TOPIC_PREFIX) + "/state/" + String(RELAY_PINS[idx]);
  mqtt.publish(topic.c_str(), relayState[idx] ? "1" : "0", true);
}

void onMqttMessage(char* topic, byte* payload, unsigned int len) {
  String t = String(topic);
  String msg;
  for (unsigned int i = 0; i < len; i++) msg += (char)payload[i];
  msg.trim();

  for (int i = 0; i < 4; i++) {
    String expected = String(TOPIC_PREFIX) + "/cmd/" + String(RELAY_PINS[i]);
    if (t == expected) {
      bool next = (msg == "1" || msg == "ON");
      relayState[i] = next;
      digitalWrite(RELAY_PINS[i], next ? HIGH : LOW);
      publishRelayState(i);
    }
  }
}

void ensureMqtt() {
  while (!mqtt.connected()) {
    String cid = "esp32-de5-" + String((uint32_t)ESP.getEfuseMac(), HEX);
    if (mqtt.connect(cid.c_str())) {
      String sub = String(TOPIC_PREFIX) + "/cmd/#";
      mqtt.subscribe(sub.c_str());
    } else {
      delay(1500);
    }
  }
}

void setup() {
  Serial.begin(115200);
  dht.setup(DHT_PIN, DHTesp::DHT22);

  for (int i = 0; i < 4; i++) {
    pinMode(RELAY_PINS[i], OUTPUT);
    digitalWrite(RELAY_PINS[i], LOW);
    pinMode(BUTTON_PINS[i], INPUT_PULLUP);
  }

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print(".");
  }
  Serial.println("\nWiFi connected!");

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqttMessage);
}

void loop() {
  if (!mqtt.connected()) ensureMqtt();
  mqtt.loop();

  // Đọc 4 nút nhấn vật lý (đồng bộ ngược về App điện thoại & máy tính)
  for (int i = 0; i < 4; i++) {
    bool reading = digitalRead(BUTTON_PINS[i]);
    if (lastBtnState[i] == HIGH && reading == LOW) {
      relayState[i] = !relayState[i];
      digitalWrite(RELAY_PINS[i], relayState[i] ? HIGH : LOW);
      publishRelayState(i);
      delay(180); // chống dội nút
    }
    lastBtnState[i] = reading;
  }

  // Gửi dữ liệu cảm biến DHT22 mỗi 4 giây
  if (millis() - lastDhtMs > 4000) {
    lastDhtMs = millis();
    TempAndHumidity data = dht.getTempAndHumidity();
    if (!isnan(data.temperature) && !isnan(data.humidity)) {
      String json = "{\"temp\":" + String(data.temperature, 1) + ",\"hum\":" + String(data.humidity, 0) + "}";
      String topic = String(TOPIC_PREFIX) + "/sensor/dht22";
      mqtt.publish(topic.c_str(), json.c_str());
    }
  }
}
