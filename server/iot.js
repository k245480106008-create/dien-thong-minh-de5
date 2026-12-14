import mqtt from 'mqtt';
import { db } from './db.js';

const MQTT_BROKER = process.env.MQTT_BROKER || 'mqtt://broker.emqx.io:1883';
const TOPIC_PREFIX = process.env.MQTT_PREFIX || 'smarthome/de5/demo';

export class IoTBridge {
  constructor(onStateChanged) {
    this.onStateChanged = onStateChanged;
    this.mqttConnected = false;
    this.mqttClient = null;
    this.lastScheduleMinute = '';
    this.esp32Online = true;
    this.esp32Mode = 'virtual+mqtt';
    this.topicPrefix = TOPIC_PREFIX;
    this.brokerUrl = MQTT_BROKER;
    this.packetLog = [
      { time: new Date().toISOString(), dir: 'SYS', topic: `${TOPIC_PREFIX}/status`, payload: 'ESP32 Online (Ready)' },
    ];
  }

  recordPacket(dir, topic, payload) {
    this.packetLog.unshift({
      time: new Date().toISOString(),
      dir,
      topic,
      payload: String(payload),
    });
    if (this.packetLog.length > 20) this.packetLog.pop();
  }

  start() {
    this.connectMqtt();
    this.startScheduler();
  }

  connectMqtt() {
    try {
      this.mqttClient = mqtt.connect(MQTT_BROKER, {
        clientId: `smarthome-server-${Math.random().toString(16).slice(2, 8)}`,
        connectTimeout: 5000,
        reconnectPeriod: 8000,
      });

      this.mqttClient.on('connect', () => {
        this.mqttConnected = true;
        this.mqttClient.subscribe(`${TOPIC_PREFIX}/state/#`);
        this.mqttClient.subscribe(`${TOPIC_PREFIX}/sensor/#`);
        this.mqttClient.subscribe(`${TOPIC_PREFIX}/status`);
        this.onStateChanged({ type: 'iot_status' });
      });

      this.mqttClient.on('close', () => {
        if (this.mqttConnected) {
          this.mqttConnected = false;
          this.onStateChanged({ type: 'iot_status' });
        }
      });

      this.mqttClient.on('error', () => {
        // Keep running smoothly in Virtual ESP32 mode when offline
        this.mqttConnected = false;
      });

      this.mqttClient.on('message', (topic, payloadBuf) => {
        const payload = payloadBuf.toString().trim();
        this.handleIncomingMqtt(topic, payload);
      });
    } catch {
      this.mqttConnected = false;
    }
  }

  handleIncomingMqtt(topic, payload) {
    // 1. State feedback from real/Wokwi ESP32: smarthome/de5/demo/state/<gpio>
    if (topic.startsWith(`${TOPIC_PREFIX}/state/`)) {
      const gpio = Number(topic.split('/').pop());
      const nextState = payload === '1' || payload.toUpperCase() === 'ON' ? 1 : 0;
      const device = db.prepare('SELECT * FROM ThietBi WHERE MaChanGPIO = ?').get(gpio);
      if (device && device.TrangThai !== nextState) {
        this.applyDeviceState(device.MaTB, nextState, null, 'Nút vật lý ESP32 (MQTT)', false);
      }
      return;
    }

    // 2. Sensor telemetry from ESP32: smarthome/de5/demo/sensor/dht22 -> {"temp":30.5,"hum":62}
    if (topic === `${TOPIC_PREFIX}/sensor/dht22`) {
      try {
        const data = JSON.parse(payload);
        if (typeof data.temp === 'number') {
          this.updateSensorReading('NhietDo', data.temp, 'ESP32 DHT22');
        }
        if (typeof data.hum === 'number') {
          this.updateSensorReading('DoAm', data.hum, 'ESP32 DHT22');
        }
      } catch {
        // Ignore malformed JSON
      }
    }
  }

  applyDeviceState(deviceId, nextState, userId, source, publishMqtt = true) {
    const device = db.prepare('SELECT * FROM ThietBi WHERE MaTB = ?').get(deviceId);
    if (!device) return null;

    const normalized = nextState ? 1 : 0;
    const actionLabel = normalized ? 'BAT' : 'TAT';
    const now = new Date().toISOString();

    db.prepare('UPDATE ThietBi SET TrangThai = ?, TrangThaiKetNoi = ? WHERE MaTB = ?')
      .run(normalized, this.esp32Online ? 'Online' : 'Offline', deviceId);

    db.prepare(
      `INSERT INTO NhatKyHoatDong (MaTB, MaND, HanhDong, NguonLenh, ThoiGian)
       VALUES (?, ?, ?, ?, ?)`
    ).run(deviceId, userId ?? null, actionLabel, source, now);

    this.recordPacket('TX', `${TOPIC_PREFIX}/cmd/${device.MaChanGPIO}`, normalized ? '1' : '0');
    if (publishMqtt && this.mqttConnected && this.mqttClient) {
      this.mqttClient.publish(
        `${TOPIC_PREFIX}/cmd/${device.MaChanGPIO}`,
        normalized ? '1' : '0',
        { qos: 0, retain: true }
      );
    }

    this.onStateChanged({
      type: 'device_updated',
      deviceId,
      gpio: device.MaChanGPIO,
      state: normalized,
      source,
    });

    return db.prepare('SELECT * FROM ThietBi WHERE MaTB = ?').get(deviceId);
  }

  simulatePhysicalButton(gpio) {
    const device = db.prepare('SELECT * FROM ThietBi WHERE MaChanGPIO = ?').get(gpio);
    if (!device) return null;
    const nextState = device.TrangThai ? 0 : 1;
    return this.applyDeviceState(device.MaTB, nextState, null, 'Nút nhấn vật lý ESP32', true);
  }

  updateSensorReading(loaiCB, value, source = 'Cảm biến DHT22') {
    const rounded = Math.round(Number(value) * 10) / 10;
    const now = new Date().toISOString();
    const sensor = db.prepare('SELECT * FROM CamBien WHERE LoaiCB = ?').get(loaiCB);
    if (!sensor) return null;

    db.prepare('UPDATE CamBien SET GiaTri = ?, ThoiGianCapNhat = ? WHERE MaCB = ?')
      .run(rounded, now, sensor.MaCB);

    this.recordPacket('RX', `${TOPIC_PREFIX}/sensor/${loaiCB.toLowerCase()}`, `${rounded}${sensor.DonVi}`);
    const triggeredRules = this.evaluateAutomationRules(sensor.MaCB, rounded);

    this.onStateChanged({
      type: 'sensor_updated',
      sensorId: sensor.MaCB,
      loaiCB,
      value: rounded,
      source,
      triggeredRules,
    });

    return { sensorId: sensor.MaCB, value: rounded, triggeredRules };
  }

  evaluateAutomationRules(sensorId, currentValue) {
    const rules = db.prepare(
      'SELECT * FROM KichBanTuDong WHERE MaCB = ? AND KichHoat = 1'
    ).all(sensorId);

    const triggered = [];
    for (const rule of rules) {
      let matched = false;
      if (rule.ToanTu === '>') matched = currentValue > rule.NguongGiaTri;
      else if (rule.ToanTu === '<') matched = currentValue < rule.NguongGiaTri;
      else if (rule.ToanTu === '>=') matched = currentValue >= rule.NguongGiaTri;
      else if (rule.ToanTu === '<=') matched = currentValue <= rule.NguongGiaTri;

      if (matched) {
        const targetState = rule.HanhDong === 'BAT' ? 1 : 0;
        const device = db.prepare('SELECT * FROM ThietBi WHERE MaTB = ?').get(rule.MaTB);
        if (device && device.TrangThai !== targetState) {
          this.applyDeviceState(
            device.MaTB,
            targetState,
            null,
            `Kịch bản tự động: ${rule.TenKB}`,
            true
          );
          triggered.push({ ruleId: rule.MaKB, name: rule.TenKB, deviceName: device.TenTB, action: rule.HanhDong });
        }
      }
    }
    return triggered;
  }

  startScheduler() {
    setInterval(() => {
      const now = new Date();
      const hh = String(now.getHours()).padStart(2, '0');
      const mm = String(now.getMinutes()).padStart(2, '0');
      const currentHHMM = `${hh}:${mm}`;
      if (currentHHMM === this.lastScheduleMinute) return;
      this.lastScheduleMinute = currentHHMM;

      const dueSchedules = db.prepare(
        'SELECT * FROM LichHenGio WHERE GioThucHien = ? AND KichHoat = 1'
      ).all(currentHHMM);

      for (const sch of dueSchedules) {
        const targetState = sch.HanhDong === 'BAT' ? 1 : 0;
        const device = db.prepare('SELECT * FROM ThietBi WHERE MaTB = ?').get(sch.MaTB);
        if (device && device.TrangThai !== targetState) {
          this.applyDeviceState(
            device.MaTB,
            targetState,
            null,
            `Hẹn giờ tự động (${currentHHMM})`,
            true
          );
        }
      }
    }, 5000);
  }

  getStatus() {
    return {
      esp32Online: this.esp32Online,
      mqttConnected: this.mqttConnected,
      brokerUrl: this.brokerUrl,
      topicPrefix: this.topicPrefix,
      packetLog: this.packetLog,
    };
  }
}
