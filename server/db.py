from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "smarthome.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, col_def: str) -> None:
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")


def init_database() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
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
              DoSang INTEGER NOT NULL DEFAULT 100,
              NhietDoMau INTEGER NOT NULL DEFAULT 3000,
              HenTatLuc TEXT DEFAULT NULL,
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

            CREATE TABLE IF NOT EXISTS CauHinhHeThong (
              Khoa TEXT PRIMARY KEY,
              GiaTri TEXT NOT NULL
            );
            """
        )

        # Nâng cấp an toàn nếu file SQLite cũ chưa có cột Dimmer / Kelvin / Hẹn giờ đếm ngược
        _ensure_column(conn, "ThietBi", "DoSang", "INTEGER NOT NULL DEFAULT 100")
        _ensure_column(conn, "ThietBi", "NhietDoMau", "INTEGER NOT NULL DEFAULT 3000")
        _ensure_column(conn, "ThietBi", "HenTatLuc", "TEXT DEFAULT NULL")

        # Khởi tạo mặc định trạng thái An ninh & Giả lập có người
        default_settings = {
            "security_mode": "ONha",       # ONha | NguDem | DiVang
            "presence_sim": "0",           # 0 | 1 (Loxone Presence Simulation)
            "alarm_triggered": "0",        # 0 | 1 (Báo động SOS)
        }
        for k, v in default_settings.items():
            conn.execute(
                "INSERT OR IGNORE INTO CauHinhHeThong (Khoa, GiaTri) VALUES (?, ?)", (k, v)
            )

        count = conn.execute("SELECT COUNT(*) AS cnt FROM NguoiDung").fetchone()["cnt"]
        if count == 0:
            _seed_initial_data(conn)
        conn.commit()
    finally:
        conn.close()


def get_system_settings() -> dict[str, str]:
    conn = get_conn()
    try:
        rows = conn.execute("SELECT Khoa, GiaTri FROM CauHinhHeThong").fetchall()
        return {r["Khoa"]: r["GiaTri"] for r in rows}
    finally:
        conn.close()


def set_system_setting(key: str, value: str) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """INSERT INTO CauHinhHeThong (Khoa, GiaTri) VALUES (?, ?)
               ON CONFLICT(Khoa) DO UPDATE SET GiaTri = excluded.GiaTri""",
            (key, str(value)),
        )
        conn.commit()
    finally:
        conn.close()


def _seed_initial_data(conn: sqlite3.Connection) -> None:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()

    cur.execute(
        "INSERT INTO NguoiDung (HoTen, Email, MatKhau, VaiTro) VALUES (?, ?, ?, ?)",
        ("Nguyễn Minh (Chủ nhà)", "admin@smarthome.vn", "123456", "ChuNha"),
    )
    admin_id = cur.lastrowid

    cur.execute(
        "INSERT INTO NguoiDung (HoTen, Email, MatKhau, VaiTro) VALUES (?, ?, ?, ?)",
        ("Trần Lan (Thành viên)", "thanhvien@smarthome.vn", "123456", "ThanhVien"),
    )
    member_id = cur.lastrowid

    cur.execute(
        "INSERT INTO Phong (TenPhong, MoTa, MaChuNha) VALUES (?, ?, ?)",
        ("Phòng khách", "Tầng 1 – Không gian sinh hoạt chung", admin_id),
    )
    living_id = cur.lastrowid

    cur.execute(
        "INSERT INTO Phong (TenPhong, MoTa, MaChuNha) VALUES (?, ?, ?)",
        ("Phòng ngủ", "Tầng 2 – Phòng ngủ chính", admin_id),
    )
    bed_id = cur.lastrowid

    cur.execute(
        "INSERT INTO Phong (TenPhong, MoTa, MaChuNha) VALUES (?, ?, ?)",
        ("Sân & Cổng", "Khu vực ngoại thất & cổng trước", admin_id),
    )
    gate_id = cur.lastrowid

    cur.executemany(
        "INSERT INTO PhanQuyenPhong (MaND, MaPhong, QuyenDieuKhien) VALUES (?, ?, ?)",
        [(member_id, living_id, 1), (member_id, bed_id, 1), (member_id, gate_id, 0)],
    )

    cur.execute(
        """INSERT INTO ThietBi (TenTB, LoaiTB, MaChanGPIO, TrangThai, TrangThaiKetNoi, CongSuatW, MaPhong, DoSang, NhietDoMau)
           VALUES (?, ?, ?, ?, 'Online', ?, ?, ?, ?)""",
        ("Đèn phòng khách", "Den", 26, 1, 40, living_id, 85, 2700),
    )
    d1 = cur.lastrowid

    cur.execute(
        """INSERT INTO ThietBi (TenTB, LoaiTB, MaChanGPIO, TrangThai, TrangThaiKetNoi, CongSuatW, MaPhong, DoSang, NhietDoMau)
           VALUES (?, ?, ?, ?, 'Online', ?, ?, ?, ?)""",
        ("Quạt trần phòng khách", "Quat", 27, 0, 75, living_id, 66, 4000),
    )
    d2 = cur.lastrowid

    cur.execute(
        """INSERT INTO ThietBi (TenTB, LoaiTB, MaChanGPIO, TrangThai, TrangThaiKetNoi, CongSuatW, MaPhong, DoSang, NhietDoMau)
           VALUES (?, ?, ?, ?, 'Online', ?, ?, ?, ?)""",
        ("Đèn phòng ngủ", "Den", 14, 0, 25, bed_id, 60, 2700),
    )

    cur.execute(
        """INSERT INTO ThietBi (TenTB, LoaiTB, MaChanGPIO, TrangThai, TrangThaiKetNoi, CongSuatW, MaPhong, DoSang, NhietDoMau)
           VALUES (?, ?, ?, ?, 'Online', ?, ?, ?, ?)""",
        ("Đèn cổng tự động", "Den", 12, 0, 50, gate_id, 100, 4000),
    )
    d4 = cur.lastrowid

    cur.execute(
        """INSERT INTO CamBien (LoaiCB, TenCB, GiaTri, DonVi, ThoiGianCapNhat, MaPhong)
           VALUES (?, ?, ?, ?, ?, ?)""",
        ("NhietDo", "Nhiệt độ phòng khách (DHT22)", 29.4, "°C", now, living_id),
    )
    s_temp = cur.lastrowid

    cur.execute(
        """INSERT INTO CamBien (LoaiCB, TenCB, GiaTri, DonVi, ThoiGianCapNhat, MaPhong)
           VALUES (?, ?, ?, ?, ?, ?)""",
        ("DoAm", "Độ ẩm phòng khách (DHT22)", 63.0, "%", now, living_id),
    )

    cur.executemany(
        """INSERT INTO LichHenGio (MaTB, GioThucHien, HanhDong, LapLai, KichHoat)
           VALUES (?, ?, ?, ?, 1)""",
        [(d4, "18:00", "BAT", "Hàng ngày"), (d4, "23:00", "TAT", "Hàng ngày")],
    )

    cur.executemany(
        """INSERT INTO KichBanTuDong (TenKB, MaCB, ToanTu, NguongGiaTri, MaTB, HanhDong, KichHoat)
           VALUES (?, ?, ?, ?, ?, ?, 1)""",
        [
            ("Tự bật quạt khi phòng nóng (> 32°C)", s_temp, ">", 32, d2, "BAT"),
            ("Tự tắt quạt khi phòng mát (< 26°C)", s_temp, "<", 26, d2, "TAT"),
        ],
    )

    cur.execute(
        """INSERT INTO NhatKyHoatDong (MaTB, MaND, HanhDong, NguonLenh, ThoiGian)
           VALUES (?, ?, ?, ?, ?)""",
        (d1, admin_id, "BAT", "Khởi tạo hệ thống (Python)", now),
    )


def get_full_state_for_user(user_id: int) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        user_row = conn.execute(
            "SELECT MaND, HoTen, Email, VaiTro FROM NguoiDung WHERE MaND = ?", (user_id,)
        ).fetchone()
        if not user_row:
            return None
        user = dict(user_row)

        if user["VaiTro"] == "ChuNha":
            rooms = _rows_to_dicts(conn.execute("SELECT * FROM Phong ORDER BY MaPhong").fetchall())
        else:
            rooms = _rows_to_dicts(
                conn.execute(
                    """SELECT p.* FROM Phong p
                       JOIN PhanQuyenPhong pq ON pq.MaPhong = p.MaPhong
                       WHERE pq.MaND = ? AND pq.QuyenDieuKhien = 1
                       ORDER BY p.MaPhong""",
                    (user_id,),
                ).fetchall()
            )

        allowed_room_ids = [r["MaPhong"] for r in rooms]
        if allowed_room_ids:
            placeholders = ",".join("?" for _ in allowed_room_ids)
            devices = _rows_to_dicts(
                conn.execute(
                    f"""SELECT tb.*, p.TenPhong
                        FROM ThietBi tb
                        JOIN Phong p ON p.MaPhong = tb.MaPhong
                        WHERE tb.MaPhong IN ({placeholders})
                        ORDER BY tb.MaPhong, tb.MaTB""",
                    allowed_room_ids,
                ).fetchall()
            )
        else:
            devices = []

        sensors = _rows_to_dicts(
            conn.execute(
                """SELECT cb.*, p.TenPhong
                   FROM CamBien cb
                   JOIN Phong p ON p.MaPhong = cb.MaPhong
                   ORDER BY cb.MaCB"""
            ).fetchall()
        )

        schedules = _rows_to_dicts(
            conn.execute(
                """SELECT lh.*, tb.TenTB, p.TenPhong
                   FROM LichHenGio lh
                   JOIN ThietBi tb ON tb.MaTB = lh.MaTB
                   JOIN Phong p ON p.MaPhong = tb.MaPhong
                   ORDER BY lh.GioThucHien"""
            ).fetchall()
        )

        rules = _rows_to_dicts(
            conn.execute(
                """SELECT kb.*, cb.TenCB, cb.DonVi, tb.TenTB
                   FROM KichBanTuDong kb
                   JOIN CamBien cb ON cb.MaCB = kb.MaCB
                   JOIN ThietBi tb ON tb.MaTB = kb.MaTB
                   ORDER BY kb.MaKB"""
            ).fetchall()
        )

        logs = _rows_to_dicts(
            conn.execute(
                """SELECT nk.*, tb.TenTB, COALESCE(nd.HoTen, 'Hệ thống / ESP32') AS TenNguoiDung
                   FROM NhatKyHoatDong nk
                   JOIN ThietBi tb ON tb.MaTB = nk.MaTB
                   LEFT JOIN NguoiDung nd ON nd.MaND = nk.MaND
                   ORDER BY nk.MaLog DESC
                   LIMIT 40"""
            ).fetchall()
        )

        users = _rows_to_dicts(
            conn.execute("SELECT MaND, HoTen, Email, VaiTro FROM NguoiDung ORDER BY MaND").fetchall()
        )

        permissions = _rows_to_dicts(
            conn.execute(
                """SELECT pq.MaND, pq.MaPhong, pq.QuyenDieuKhien, nd.HoTen, p.TenPhong
                   FROM PhanQuyenPhong pq
                   JOIN NguoiDung nd ON nd.MaND = pq.MaND
                   JOIN Phong p ON p.MaPhong = pq.MaPhong
                   ORDER BY pq.MaND, pq.MaPhong"""
            ).fetchall()
        )

        settings = get_system_settings()

        return {
            "user": user,
            "users": users,
            "permissions": permissions,
            "rooms": rooms,
            "devices": devices,
            "sensors": sensors,
            "schedules": schedules,
            "rules": rules,
            "logs": logs,
            "security": {
                "mode": settings.get("security_mode", "ONha"),
                "presenceSim": settings.get("presence_sim", "0") == "1",
                "alarmTriggered": settings.get("alarm_triggered", "0") == "1",
            },
        }
    finally:
        conn.close()


def can_user_control_device(user_id: int, device_id: int) -> bool:
    conn = get_conn()
    try:
        user = conn.execute("SELECT VaiTro FROM NguoiDung WHERE MaND = ?", (user_id,)).fetchone()
        if not user:
            return False
        if user["VaiTro"] == "ChuNha":
            return True
        row = conn.execute(
            """SELECT pq.QuyenDieuKhien
               FROM ThietBi tb
               JOIN PhanQuyenPhong pq ON pq.MaPhong = tb.MaPhong
               WHERE tb.MaTB = ? AND pq.MaND = ?""",
            (device_id, user_id),
        ).fetchone()
        return bool(row and row["QuyenDieuKhien"] == 1)
    finally:
        conn.close()
