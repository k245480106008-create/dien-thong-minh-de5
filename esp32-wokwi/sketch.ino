/*
 * Đề tài 5: Hệ thống thiết bị điện thông minh (ESP32 + 4 Relay/LED + DHT22 + Nút vật lý)
 * - Chạy trực tiếp trên Wokwi (https://wokwi.com/projects/new/esp32) hoặc mạch ESP32 thật.
 * - HỖ TRỢ ĐỘNG MỌI CHÂN GPIO AN TOÀN: Khi thêm thiết bị mới trên App (VD: GPIO 25, 18, 19...),
 *   ESP32 tự nhận lệnh MQTT cho chân GPIO đó mà KHÔNG CẦN SỬA CODE!
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <DHTesp.h>

const char* WIFI_SSID    = "Wokwi-GUEST";
const char* WIFI_PASS    = "";
const char* MQTT_HOST    = "broker.emqx.io";
const int   MQTT_PORT    = 1883;
const char* TOPIC_PREFIX = "smarthome/de5/demo";

// 4 thiết bị mặc định khớp sẵn với CSDL trên App
const int DEFAULT_OUTPUTS[4] = {26, 27, 14, 12};
// 2 nút nhấn vật lý trên Wokwi (điều khiển ngược GPIO 26 - Đèn PK và GPIO 27 - Quạt PK)
const int BUTTON_PINS[2]     = {32, 33};
const int BUTTON_TARGETS[2]  = {26, 27};
const int DHT_PIN            = 15;

// Danh sách chân GPIO an toàn có thể điều khiển động từ App mà không cần sửa firmware
const int SAFE_OUTPUT_GPIOS[] = {2, 4, 5, 12, 13, 14, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27};
bool gpioInitialized[40] = {false};
bool gpioStates[40]      = {false};
bool lastBtnState[2]     = {HIGH, HIGH};
unsigned long lastDhtMs  = 0;

WiFiClient espClient;
PubSubClient mqtt(espClient);
DHTesp dht;

bool isSafeOutputGpio(int pin) {
  for (int p : SAFE_OUTPUT_GPIOS) {
    if (p == pin) return true;
  }
  return false;
}

void ensureOutputPin(int pin) {
  if (!gpioInitialized[pin]) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
    gpioInitialized[pin] = true;
  }
}

void publishGpioState(int pin) {
  String topic = String(TOPIC_PREFIX) + "/state/" + String(pin);
  mqtt.publish(topic.c_str(), gpioStates[pin] ? "1" : "0", true);
}

void setOutputGpio(int pin, bool state, bool publishBack) {
  if (!isSafeOutputGpio(pin)) return;
  ensureOutputPin(pin);
  gpioStates[pin] = state;
  digitalWrite(pin, state ? HIGH : LOW);
  Serial.printf("[ESP32] GPIO %d -> %s\n", pin, state ? "BAT (ON)" : "TAT (OFF)");
  if (publishBack) {
    publishGpioState(pin);
  }
}

void onMqttMessage(char* topic, byte* payload, unsigned int len) {
  String t = String(topic);
  String prefixCmd = String(TOPIC_PREFIX) + "/cmd/";
  if (!t.startsWith(prefixCmd)) return;

  int pin = t.substring(prefixCmd.length()).toInt();
  String msg;
  for (unsigned int i = 0; i < len; i++) msg += (char)payload[i];
  msg.trim();
  msg.toUpperCase();

  bool next = (msg == "1" || msg == "ON" || msg == "TRUE");
  setOutputGpio(pin, next, true);
}

void ensureMqtt() {
  while (!mqtt.connected()) {
    String cid = "esp32-wokwi-de5-" + String((uint32_t)ESP.getEfuseMac(), HEX);
    Serial.print("Dang ket noi MQTT broker.emqx.io... ");
    if (mqtt.connect(cid.c_str())) {
      Serial.println("OK!");
      String sub = String(TOPIC_PREFIX) + "/cmd/#";
      mqtt.subscribe(sub.c_str());
      mqtt.publish((String(TOPIC_PREFIX) + "/status").c_str(), "ESP32 Wokwi Online", true);
    } else {
      Serial.printf("Loi rc=%d, thu lai sau 1.5s\n", mqtt.state());
      delay(1500);
    }
  }
}

void setup() {
  Serial.begin(115200);
  dht.setup(DHT_PIN, DHTesp::DHT22);

  for (int pin : DEFAULT_OUTPUTS) {
    ensureOutputPin(pin);
  }
  for (int i = 0; i < 2; i++) {
    pinMode(BUTTON_PINS[i], INPUT_PULLUP);
  }

  Serial.print("Dang ket noi WiFi");
  WiFi.mode(WIFI_STA);
  // Trên Wokwi cần chỉ định kênh 6 để bắt sóng Wokwi-GUEST ngay trong ~1 giây
  WiFi.begin(WIFI_SSID, WIFI_PASS, 6);
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
    Serial.print(".");
  }
  Serial.println("\nWiFi da ket noi! IP: " + WiFi.localIP().toString());

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqttMessage);
}

void loop() {
  if (!mqtt.connected()) ensureMqtt();
  mqtt.loop();

  // Đọc nút nhấn vật lý -> bật/tắt tại chỗ & đồng bộ ngược lên App điện thoại/máy tính
  for (int i = 0; i < 2; i++) {
    bool reading = digitalRead(BUTTON_PINS[i]);
    if (lastBtnState[i] == HIGH && reading == LOW) {
      int targetPin = BUTTON_TARGETS[i];
      setOutputGpio(targetPin, !gpioStates[targetPin], true);
      delay(200); // chống dội nút
    }
    lastBtnState[i] = reading;
  }

  // Gửi dữ liệu cảm biến DHT22 mỗi 4 giây -> App tự cập nhật đồng hồ & chạy kịch bản bật quạt >32°C
  if (millis() - lastDhtMs > 4000) {
    lastDhtMs = millis();
    TempAndHumidity data = dht.getTempAndHumidity();
    if (!isnan(data.temperature) && !isnan(data.humidity)) {
      String json = "{\"temp\":" + String(data.temperature, 1) + ",\"hum\":" + String(data.humidity, 0) + "}";
      mqtt.publish((String(TOPIC_PREFIX) + "/sensor/dht22").c_str(), json.c_str());
      Serial.println("[DHT22] Gui len App: " + json);
    }
  }
}
