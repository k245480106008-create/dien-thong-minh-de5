import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express from 'express';
import { WebSocketServer } from 'ws';
import QRCode from 'qrcode';
import { db, initDatabase, getFullStateForUser, canUserControlDevice } from './db.js';
import { IoTBridge } from './iot.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.PORT || 3000);

initDatabase();

const app = express();
app.use(express.json());
app.use(express.static(path.join(__dirname, '..', 'public')));

const server = http.createServer(app);
const wss = new WebSocketServer({ server });

function detectLanIp() {
  const nets = os.networkInterfaces();
  const candidates = [];
  for (const [name, addrs] of Object.entries(nets)) {
    for (const addr of addrs || []) {
      if (addr.family !== 'IPv4' || addr.internal) continue;
      if (addr.address.startsWith('169.254.')) continue;
      const lower = name.toLowerCase();
      let priority = 3;
      if (lower.includes('wi-fi') || lower.includes('wifi') || lower.includes('wlan')) priority = 1;
      else if (lower.includes('ethernet') && !addr.address.startsWith('192.168.56.')) priority = 2;
      else if (lower.includes('vmware') || lower.includes('virtual') || lower.includes('zerotier')) priority = 9;
      candidates.push({ name, address: addr.address, priority });
    }
  }
  candidates.sort((a, b) => a.priority - b.priority);
  return candidates[0]?.address || '127.0.0.1';
}

function broadcastEvent(payload) {
  const text = JSON.stringify(payload);
  for (const client of wss.clients) {
    if (client.readyState === 1) {
      client.send(text);
    }
  }
}

const iot = new IoTBridge((event) => {
  broadcastEvent({ ...event, iot: iot.getStatus(), timestamp: new Date().toISOString() });
});
iot.start();

wss.on('connection', (ws) => {
  ws.send(JSON.stringify({ type: 'connected', iot: iot.getStatus() }));
});

function getUserIdFromReq(req) {
  const raw = req.header('x-user-id') || req.query.userId || '1';
  return Number(raw) || 1;
}

// --- API ROUTES ---

app.get('/api/state', (req, res) => {
  const userId = getUserIdFromReq(req);
  const state = getFullStateForUser(userId);
  if (!state) return res.status(404).json({ error: 'Không tìm thấy người dùng' });
  const users = db.prepare('SELECT MaND, HoTen, Email, VaiTro FROM NguoiDung ORDER BY MaND').all();
  const permissions = db.prepare(`
    SELECT pq.MaND, pq.MaPhong, pq.QuyenDieuKhien, nd.HoTen, p.TenPhong
    FROM PhanQuyenPhong pq
    JOIN NguoiDung nd ON nd.MaND = pq.MaND
    JOIN Phong p ON p.MaPhong = pq.MaPhong
    ORDER BY pq.MaND, pq.MaPhong
  `).all();
  const lanIp = detectLanIp();
  res.json({
    ...state,
    users,
    permissions,
    iot: iot.getStatus(),
    network: {
      lanIp,
      port: PORT,
      lanUrl: `http://${lanIp}:${PORT}`,
      localUrl: `http://localhost:${PORT}`,
      publicUrl: process.env.PUBLIC_URL || process.env.RENDER_EXTERNAL_URL || '',
    },
  });
});

app.get('/api/qr', async (req, res) => {
  const lanIp = detectLanIp();
  const lanUrl = `http://${lanIp}:${PORT}`;
  const publicUrl = process.env.PUBLIC_URL || process.env.RENDER_EXTERNAL_URL || '';
  const url = publicUrl || `${req.protocol}://${req.get('host')}` || lanUrl;
  try {
    const dataUrl = await QRCode.toDataURL(url, {
      width: 240,
      margin: 2,
      color: { dark: '#14181F', light: '#FFFFFF' },
    });
    res.json({ url, lanUrl, publicUrl, lanIp, port: PORT, dataUrl });
  } catch (err) {
    res.status(500).json({ error: 'Không tạo được mã QR' });
  }
});

// Quick Smart Scenes (Về nhà, Thư giãn, Đi ngủ, Ra ngoài)
app.post('/api/scenes/:sceneId', (req, res) => {
  const userId = getUserIdFromReq(req);
  const sceneId = req.params.sceneId;
  const clientType = req.body?.clientType || 'Ngữ cảnh nhanh';
  const devices = db.prepare('SELECT * FROM ThietBi ORDER BY MaTB').all();

  const scenes = {
    've-nha': { name: 'Về nhà', onGpios: [26, 12], offGpios: [] },
    'thu-gian': { name: 'Thư giãn', onGpios: [26, 27], offGpios: [12] },
    'di-ngu': { name: 'Đi ngủ', onGpios: [14], offGpios: [26, 27, 12] },
    'ra-ngoai': { name: 'Ra ngoài (Tiết kiệm điện)', onGpios: [], offGpios: devices.map((d) => d.MaChanGPIO) },
  };

  const scene = scenes[sceneId];
  if (!scene) return res.status(404).json({ error: 'Không tìm thấy ngữ cảnh' });

  let changed = 0;
  for (const d of devices) {
    if (!canUserControlDevice(userId, d.MaTB)) continue;
    let target = null;
    if (scene.onGpios.includes(d.MaChanGPIO)) target = 1;
    else if (scene.offGpios.includes(d.MaChanGPIO)) target = 0;
    if (target !== null && d.TrangThai !== target) {
      iot.applyDeviceState(d.MaTB, target, userId, `${clientType}: ${scene.name}`, true);
      changed++;
    }
  }
  res.json({ ok: true, scene: scene.name, changed });
});

app.patch('/api/permissions', (req, res) => {
  const userId = getUserIdFromReq(req);
  const user = db.prepare('SELECT VaiTro FROM NguoiDung WHERE MaND = ?').get(userId);
  if (!user || user.VaiTro !== 'ChuNha') {
    return res.status(403).json({ error: 'Chỉ Chủ nhà mới được thay đổi phân quyền phòng' });
  }
  const { maND, maPhong, quyenDieuKhien } = req.body || {};
  db.prepare(`
    INSERT INTO PhanQuyenPhong (MaND, MaPhong, QuyenDieuKhien)
    VALUES (?, ?, ?)
    ON CONFLICT(MaND, MaPhong) DO UPDATE SET QuyenDieuKhien = excluded.QuyenDieuKhien
  `).run(Number(maND), Number(maPhong), quyenDieuKhien ? 1 : 0);
  broadcastEvent({ type: 'structure_updated' });
  res.json({ ok: true });
});

app.post('/api/auth/login', (req, res) => {
  const { email, password } = req.body || {};
  const user = db.prepare(
    'SELECT MaND, HoTen, Email, VaiTro FROM NguoiDung WHERE Email = ? AND MatKhau = ?'
  ).get(email, password);
  if (!user) {
    return res.status(401).json({ error: 'Sai email hoặc mật khẩu' });
  }
  res.json({ user });
});

app.post('/api/devices/all', (req, res) => {
  const userId = getUserIdFromReq(req);
  const targetState = req.body?.state ? 1 : 0;
  const clientType = req.body?.clientType || (targetState ? 'Bật tất cả nhà' : 'Tắt tất cả nhà');

  const devices = db.prepare('SELECT MaTB, TrangThai FROM ThietBi ORDER BY MaTB').all();
  let changed = 0;
  for (const d of devices) {
    if (canUserControlDevice(userId, d.MaTB) && d.TrangThai !== targetState) {
      iot.applyDeviceState(d.MaTB, targetState, userId, clientType, true);
      changed++;
    }
  }
  res.json({ ok: true, changed });
});

app.post('/api/devices/:id/toggle', (req, res) => {
  const userId = getUserIdFromReq(req);
  const deviceId = Number(req.params.id);
  if (!canUserControlDevice(userId, deviceId)) {
    return res.status(403).json({ error: 'Tài khoản này không có quyền điều khiển thiết bị trong phòng này' });
  }
  const device = db.prepare('SELECT * FROM ThietBi WHERE MaTB = ?').get(deviceId);
  if (!device) return res.status(404).json({ error: 'Không tìm thấy thiết bị' });

  const requestedState = typeof req.body?.state === 'number'
    ? req.body.state
    : typeof req.body?.state === 'boolean'
      ? (req.body.state ? 1 : 0)
      : (device.TrangThai ? 0 : 1);

  const clientType = req.body?.clientType || 'Ứng dụng điều khiển';
  const updated = iot.applyDeviceState(deviceId, requestedState, userId, clientType, true);
  res.json({ device: updated });
});

app.post('/api/rooms/:id/all', (req, res) => {
  const userId = getUserIdFromReq(req);
  const roomId = Number(req.params.id);
  const targetState = req.body?.state ? 1 : 0;
  const clientType = req.body?.clientType || 'Điều khiển nhanh theo phòng';

  const devices = db.prepare('SELECT MaTB FROM ThietBi WHERE MaPhong = ?').all(roomId);
  for (const d of devices) {
    if (canUserControlDevice(userId, d.MaTB)) {
      iot.applyDeviceState(d.MaTB, targetState, userId, clientType, true);
    }
  }
  res.json({ ok: true });
});

app.post('/api/devices', (req, res) => {
  const userId = getUserIdFromReq(req);
  const user = db.prepare('SELECT VaiTro FROM NguoiDung WHERE MaND = ?').get(userId);
  if (!user || user.VaiTro !== 'ChuNha') {
    return res.status(403).json({ error: 'Chỉ Chủ nhà mới được thêm thiết bị mới' });
  }
  const { tenTB, loaiTB = 'Den', maChanGPIO = 25, congSuatW = 30, maPhong } = req.body || {};
  if (!tenTB || !maPhong) {
    return res.status(400).json({ error: 'Vui lòng nhập tên thiết bị và chọn phòng' });
  }
  const info = db.prepare(
    `INSERT INTO ThietBi (TenTB, LoaiTB, MaChanGPIO, TrangThai, TrangThaiKetNoi, CongSuatW, MaPhong)
     VALUES (?, ?, ?, 0, 'Online', ?, ?)`
  ).run(tenTB.trim(), loaiTB, Number(maChanGPIO), Number(congSuatW), Number(maPhong));

  broadcastEvent({ type: 'structure_updated' });
  res.status(201).json({ MaTB: Number(info.lastInsertRowid) });
});

app.delete('/api/devices/:id', (req, res) => {
  const userId = getUserIdFromReq(req);
  const user = db.prepare('SELECT VaiTro FROM NguoiDung WHERE MaND = ?').get(userId);
  if (!user || user.VaiTro !== 'ChuNha') {
    return res.status(403).json({ error: 'Chỉ Chủ nhà mới được xóa thiết bị' });
  }
  db.prepare('DELETE FROM ThietBi WHERE MaTB = ?').run(Number(req.params.id));
  broadcastEvent({ type: 'structure_updated' });
  res.json({ ok: true });
});

app.post('/api/schedules', (req, res) => {
  const { maTB, gioThucHien, hanhDong = 'BAT', lapLai = 'Hàng ngày' } = req.body || {};
  if (!maTB || !gioThucHien) {
    return res.status(400).json({ error: 'Thiếu thiết bị hoặc giờ hẹn' });
  }
  const info = db.prepare(
    `INSERT INTO LichHenGio (MaTB, GioThucHien, HanhDong, LapLai, KichHoat)
     VALUES (?, ?, ?, ?, 1)`
  ).run(Number(maTB), gioThucHien, hanhDong, lapLai);
  broadcastEvent({ type: 'structure_updated' });
  res.status(201).json({ MaLich: Number(info.lastInsertRowid) });
});

app.patch('/api/schedules/:id', (req, res) => {
  const id = Number(req.params.id);
  const active = req.body?.kichHoat ? 1 : 0;
  db.prepare('UPDATE LichHenGio SET KichHoat = ? WHERE MaLich = ?').run(active, id);
  broadcastEvent({ type: 'structure_updated' });
  res.json({ ok: true });
});

app.delete('/api/schedules/:id', (req, res) => {
  db.prepare('DELETE FROM LichHenGio WHERE MaLich = ?').run(Number(req.params.id));
  broadcastEvent({ type: 'structure_updated' });
  res.json({ ok: true });
});

app.patch('/api/rules/:id', (req, res) => {
  const id = Number(req.params.id);
  const active = req.body?.kichHoat ? 1 : 0;
  db.prepare('UPDATE KichBanTuDong SET KichHoat = ? WHERE MaKB = ?').run(active, id);
  broadcastEvent({ type: 'structure_updated' });
  res.json({ ok: true });
});

// Virtual ESP32 simulator endpoints (so users can test 2-way physical sync & DHT22 rules directly)
app.post('/api/esp32/button/:gpio', (req, res) => {
  const gpio = Number(req.params.gpio);
  const updated = iot.simulatePhysicalButton(gpio);
  if (!updated) return res.status(404).json({ error: 'Không có thiết bị gắn chân GPIO này' });
  res.json({ device: updated });
});

app.post('/api/esp32/sensor', (req, res) => {
  const { temp, hum } = req.body || {};
  const results = {};
  if (typeof temp === 'number') {
    results.temp = iot.updateSensorReading('NhietDo', temp, 'Mô phỏng DHT22');
  }
  if (typeof hum === 'number') {
    results.hum = iot.updateSensorReading('DoAm', hum, 'Mô phỏng DHT22');
  }
  res.json(results);
});

server.listen(PORT, '0.0.0.0', () => {
  const lanIp = detectLanIp();
  console.log(`SmartHome IoT Server dang chay:`);
  console.log(`  - May tinh / Web : http://localhost:${PORT}`);
  console.log(`  - Dien thoai LAN : http://${lanIp}:${PORT}`);
  console.log(`  - MQTT Topic     : ${iot.topicPrefix}/#`);
});
