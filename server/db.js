import { DatabaseSync } from 'node:sqlite';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const dataDir = path.join(__dirname, '..', 'data');
if (!fs.existsSync(dataDir)) {
  fs.mkdirSync(dataDir, { recursive: true });
}

const dbPath = path.join(dataDir, 'smarthome.db');
export const db = new DatabaseSync(dbPath);

db.exec('PRAGMA foreign_keys = ON;');

export function initDatabase() {
  db.exec(`
    CREATE TABLE IF NOT EXISTS NguoiDung (
      MaND INTEGER PRIMARY KEY AUTOINCREMENT,
      HoTen TEXT NOT NULL,
      Email TEXT NOT NULL UNIQUE,
      MatKhau TEXT NOT NULL,
      VaiTro TEXT NOT NULL CHECK (VaiTro IN ('ChuNha', 'ThanhVien'))
    );

    CREATE TABLE IF NOT EXISTS Phong (
      MaPhong INTEGER PRIMARY KEY AUTOINCREMENT,
      TenPhong TEXT NOT NULL,
      MoTa TEXT DEFAULT '',
      MaChuNha INTEGER NOT NULL,
      FOREIGN KEY (MaChuNha) REFERENCES NguoiDung(MaND) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS PhanQuyenPhong (
      MaND INTEGER NOT NULL,
      MaPhong INTEGER NOT NULL,
      QuyenDieuKhien INTEGER NOT NULL DEFAULT 1,
      PRIMARY KEY (MaND, MaPhong),
      FOREIGN KEY (MaND) REFERENCES NguoiDung(MaND) ON DELETE CASCADE,
      FOREIGN KEY (MaPhong) REFERENCES Phong(MaPhong) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS ThietBi (
      MaTB INTEGER PRIMARY KEY AUTOINCREMENT,
      TenTB TEXT NOT NULL,
      LoaiTB TEXT NOT NULL,
      MaChanGPIO INTEGER NOT NULL,
      TrangThai INTEGER NOT NULL DEFAULT 0,
      TrangThaiKetNoi TEXT NOT NULL DEFAULT 'Online',
      CongSuatW INTEGER NOT NULL DEFAULT 20,
      MaPhong INTEGER NOT NULL,
      FOREIGN KEY (MaPhong) REFERENCES Phong(MaPhong) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS CamBien (
      MaCB INTEGER PRIMARY KEY AUTOINCREMENT,
      LoaiCB TEXT NOT NULL,
      TenCB TEXT NOT NULL,
      GiaTri REAL NOT NULL,
      DonVi TEXT NOT NULL,
      ThoiGianCapNhat TEXT NOT NULL,
      MaPhong INTEGER NOT NULL,
      FOREIGN KEY (MaPhong) REFERENCES Phong(MaPhong) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS LichHenGio (
      MaLich INTEGER PRIMARY KEY AUTOINCREMENT,
      MaTB INTEGER NOT NULL,
      GioThucHien TEXT NOT NULL,
      HanhDong TEXT NOT NULL CHECK (HanhDong IN ('BAT', 'TAT')),
      LapLai TEXT NOT NULL DEFAULT 'HangNgay',
      KichHoat INTEGER NOT NULL DEFAULT 1,
      FOREIGN KEY (MaTB) REFERENCES ThietBi(MaTB) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS KichBanTuDong (
      MaKB INTEGER PRIMARY KEY AUTOINCREMENT,
      TenKB TEXT NOT NULL,
      MaCB INTEGER NOT NULL,
      ToanTu TEXT NOT NULL CHECK (ToanTu IN ('>', '<', '>=', '<=')),
      NguongGiaTri REAL NOT NULL,
      MaTB INTEGER NOT NULL,
      HanhDong TEXT NOT NULL CHECK (HanhDong IN ('BAT', 'TAT')),
      KichHoat INTEGER NOT NULL DEFAULT 1,
      FOREIGN KEY (MaCB) REFERENCES CamBien(MaCB) ON DELETE CASCADE,
      FOREIGN KEY (MaTB) REFERENCES ThietBi(MaTB) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS NhatKyHoatDong (
      MaLog INTEGER PRIMARY KEY AUTOINCREMENT,
      MaTB INTEGER NOT NULL,
      MaND INTEGER,
      HanhDong TEXT NOT NULL,
      NguonLenh TEXT NOT NULL,
      ThoiGian TEXT NOT NULL,
      FOREIGN KEY (MaTB) REFERENCES ThietBi(MaTB) ON DELETE CASCADE,
      FOREIGN KEY (MaND) REFERENCES NguoiDung(MaND) ON DELETE SET NULL
    );
  `);

  const userCount = db.prepare('SELECT COUNT(*) AS cnt FROM NguoiDung').get().cnt;
  if (userCount === 0) {
    seedInitialData();
  }
}

function seedInitialData() {
  const now = new Date().toISOString();

  const insertUser = db.prepare(
    'INSERT INTO NguoiDung (HoTen, Email, MatKhau, VaiTro) VALUES (?, ?, ?, ?)'
  );
  const adminId = Number(
    insertUser.run('Nguyễn Minh (Chủ nhà)', 'admin@smarthome.vn', '123456', 'ChuNha').lastInsertRowid
  );
  const memberId = Number(
    insertUser.run('Trần Lan (Thành viên)', 'thanhvien@smarthome.vn', '123456', 'ThanhVien').lastInsertRowid
  );

  const insertRoom = db.prepare(
    'INSERT INTO Phong (TenPhong, MoTa, MaChuNha) VALUES (?, ?, ?)'
  );
  const livingId = Number(insertRoom.run('Phòng khách', 'Tầng 1 – khu vực sinh hoạt chung', adminId).lastInsertRowid);
  const bedId = Number(insertRoom.run('Phòng ngủ', 'Tầng 2 – phòng ngủ chính', adminId).lastInsertRowid);
  const gateId = Number(insertRoom.run('Sân & Cổng', 'Khu vực ngoài trời & cổng trước', adminId).lastInsertRowid);

  // Member được cấp quyền Phòng khách & Phòng ngủ (không có quyền Sân & Cổng)
  const insertPerm = db.prepare(
    'INSERT INTO PhanQuyenPhong (MaND, MaPhong, QuyenDieuKhien) VALUES (?, ?, ?)'
  );
  insertPerm.run(memberId, livingId, 1);
  insertPerm.run(memberId, bedId, 1);
  insertPerm.run(memberId, gateId, 0);

  const insertDevice = db.prepare(
    `INSERT INTO ThietBi (TenTB, LoaiTB, MaChanGPIO, TrangThai, TrangThaiKetNoi, CongSuatW, MaPhong)
     VALUES (?, ?, ?, ?, 'Online', ?, ?)`
  );
  const d1 = Number(insertDevice.run('Đèn phòng khách', 'Den', 26, 1, 40, livingId).lastInsertRowid);
  const d2 = Number(insertDevice.run('Quạt trần phòng khách', 'Quat', 27, 0, 75, livingId).lastInsertRowid);
  const d3 = Number(insertDevice.run('Đèn phòng ngủ', 'Den', 14, 0, 25, bedId).lastInsertRowid);
  const d4 = Number(insertDevice.run('Đèn cổng tự động', 'Den', 12, 0, 50, gateId).lastInsertRowid);

  const insertSensor = db.prepare(
    `INSERT INTO CamBien (LoaiCB, TenCB, GiaTri, DonVi, ThoiGianCapNhat, MaPhong)
     VALUES (?, ?, ?, ?, ?, ?)`
  );
  const sTemp = Number(insertSensor.run('NhietDo', 'Nhiệt độ phòng khách (DHT22)', 29.4, '°C', now, livingId).lastInsertRowid);
  insertSensor.run('DoAm', 'Độ ẩm phòng khách (DHT22)', 63.0, '%', now, livingId);

  const insertSched = db.prepare(
    `INSERT INTO LichHenGio (MaTB, GioThucHien, HanhDong, LapLai, KichHoat)
     VALUES (?, ?, ?, ?, 1)`
  );
  insertSched.run(d4, '18:00', 'BAT', 'Hàng ngày');
  insertSched.run(d4, '23:00', 'TAT', 'Hàng ngày');

  const insertRule = db.prepare(
    `INSERT INTO KichBanTuDong (TenKB, MaCB, ToanTu, NguongGiaTri, MaTB, HanhDong, KichHoat)
     VALUES (?, ?, ?, ?, ?, ?, 1)`
  );
  insertRule.run('Tự bật quạt khi phòng nóng (> 32°C)', sTemp, '>', 32, d2, 'BAT');
  insertRule.run('Tự tắt quạt khi phòng mát (< 26°C)', sTemp, '<', 26, d2, 'TAT');

  const insertLog = db.prepare(
    `INSERT INTO NhatKyHoatDong (MaTB, MaND, HanhDong, NguonLenh, ThoiGian)
     VALUES (?, ?, ?, ?, ?)`
  );
  insertLog.run(d1, adminId, 'BAT', 'Khởi tạo hệ thống', now);
}

export function getFullStateForUser(userId) {
  const user = db.prepare('SELECT MaND, HoTen, Email, VaiTro FROM NguoiDung WHERE MaND = ?').get(userId);
  if (!user) return null;

  let rooms;
  if (user.VaiTro === 'ChuNha') {
    rooms = db.prepare('SELECT * FROM Phong ORDER BY MaPhong').all();
  } else {
    rooms = db.prepare(`
      SELECT p.* FROM Phong p
      JOIN PhanQuyenPhong pq ON pq.MaPhong = p.MaPhong
      WHERE pq.MaND = ? AND pq.QuyenDieuKhien = 1
      ORDER BY p.MaPhong
    `).all(userId);
  }

  const allowedRoomIds = rooms.map((r) => r.MaPhong);
  const devices = allowedRoomIds.length
    ? db.prepare(`
        SELECT tb.*, p.TenPhong
        FROM ThietBi tb
        JOIN Phong p ON p.MaPhong = tb.MaPhong
        WHERE tb.MaPhong IN (${allowedRoomIds.map(() => '?').join(',')})
        ORDER BY tb.MaPhong, tb.MaTB
      `).all(...allowedRoomIds)
    : [];

  const sensors = db.prepare(`
    SELECT cb.*, p.TenPhong
    FROM CamBien cb
    JOIN Phong p ON p.MaPhong = cb.MaPhong
    ORDER BY cb.MaCB
  `).all();

  const schedules = db.prepare(`
    SELECT lh.*, tb.TenTB, p.TenPhong
    FROM LichHenGio lh
    JOIN ThietBi tb ON tb.MaTB = lh.MaTB
    JOIN Phong p ON p.MaPhong = tb.MaPhong
    ORDER BY lh.GioThucHien
  `).all();

  const rules = db.prepare(`
    SELECT kb.*, cb.TenCB, cb.DonVi, tb.TenTB
    FROM KichBanTuDong kb
    JOIN CamBien cb ON cb.MaCB = kb.MaCB
    JOIN ThietBi tb ON tb.MaTB = kb.MaTB
    ORDER BY kb.MaKB
  `).all();

  const logs = db.prepare(`
    SELECT nk.*, tb.TenTB, COALESCE(nd.HoTen, 'Hệ thống / ESP32') AS TenNguoiDung
    FROM NhatKyHoatDong nk
    JOIN ThietBi tb ON tb.MaTB = nk.MaTB
    LEFT JOIN NguoiDung nd ON nd.MaND = nk.MaND
    ORDER BY nk.MaLog DESC
    LIMIT 40
  `).all();

  const users = db.prepare('SELECT MaND, HoTen, Email, VaiTro FROM NguoiDung ORDER BY MaND').all();

  return { user, users, rooms, devices, sensors, schedules, rules, logs };
}

export function canUserControlDevice(userId, deviceId) {
  const user = db.prepare('SELECT VaiTro FROM NguoiDung WHERE MaND = ?').get(userId);
  if (!user) return false;
  if (user.VaiTro === 'ChuNha') return true;
  const row = db.prepare(`
    SELECT pq.QuyenDieuKhien
    FROM ThietBi tb
    JOIN PhanQuyenPhong pq ON pq.MaPhong = tb.MaPhong
    WHERE tb.MaTB = ? AND pq.MaND = ?
  `).get(deviceId, userId);
  return Boolean(row && row.QuyenDieuKhien === 1);
}
