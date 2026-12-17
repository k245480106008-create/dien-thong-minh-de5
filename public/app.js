const supportsNativeSwitch = 'switch' in HTMLInputElement.prototype;
const DIAL_ARC_MAX = 358; // 270deg arc on r=76

const ROOM_MEDIA = {
  all: { img: '/rooms/living.jpg', kicker: 'Toàn bộ ngôi nhà', title: 'Phòng khách & Các khu vực' },
  1: { img: '/rooms/living.jpg', kicker: 'Tầng 1 · Sinh hoạt chung', title: 'Phòng khách' },
  2: { img: '/rooms/bedroom.jpg', kicker: 'Tầng 2 · Nghỉ ngơi', title: 'Phòng ngủ chính' },
  3: { img: '/rooms/gate.jpg?v=2', kicker: 'Khu vực ngoài trời', title: 'Sân & Cổng trước' },
};

const DEFAULT_LOCATION = { name: 'Hà Nội', lat: 21.0285, lon: 105.8542 };

function loadSavedLocation() {
  try {
    const raw = localStorage.getItem('smarthome_weather_loc');
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed.lat === 'number' && typeof parsed.lon === 'number') {
        return parsed;
      }
    }
  } catch {}
  return DEFAULT_LOCATION;
}

const state = {
  userId: Number(localStorage.getItem('smarthome_user_id') || '1'),
  selectedRoomId: 'all',
  activeTab: 'control',
  data: null,
  weather: null,
  weatherLoc: loadSavedLocation(),
  wsConnected: false,
  energySlots: [
    { label: '06h', w: 40 },
    { label: '09h', w: 25 },
    { label: '12h', w: 75 },
    { label: '15h', w: 40 },
    { label: '18h', w: 115 },
    { label: '21h', w: 90 },
    { label: 'Nay', w: 40, now: true },
  ],
};

const TAB_TITLES = {
  control: 'Nhà của Minh',
  automation: 'Hẹn giờ & Tự động',
  hardware: 'Mạch ESP32 & MQTT',
  logs: 'Nhật ký hoạt động',
};

function detectClientLabel() {
  const ua = navigator.userAgent || '';
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(ua)) return 'Ứng dụng Điện thoại';
  if (window.matchMedia('(display-mode: standalone)').matches) return 'Ứng dụng Máy tính';
  return 'Trình duyệt Web / PC';
}

let toastTimer = null;
function showToast(message) {
  const el = document.getElementById('toast');
  el.textContent = message;
  el.classList.add('is-visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('is-visible'), 2500);
}

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'x-user-id': String(state.userId),
      ...(options.headers || {}),
    },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || body.detail || 'Yêu cầu thất bại');
  return body;
}

function deviceIconSvg(loaiTB) {
  if (loaiTB === 'Quat') {
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="2.2" fill="currentColor"/><path d="M12 9.8C11.5 6.5 14 4 16.5 5.2c1.6.8 1.2 3.2-1.8 4.8M14.2 12c3.3-.5 5.8 2 4.6 4.5-.8 1.6-3.2 1.2-4.8-1.8M12 14.2c.5 3.3-2 5.8-4.5 4.6-1.6-.8-1.2-3.2 1.8-4.8M9.8 12c-3.3.5-5.8-2-4.6-4.5.8-1.6 3.2-1.2 4.8 1.8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`;
  }
  if (loaiTB === 'DieuHoa') {
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="8" rx="2" fill="none" stroke="currentColor" stroke-width="1.9"/><path d="M7 17l-1 3m6-3v3m5-3l1 3" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>`;
  }
  if (loaiTB === 'Ocam') {
    return `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3" fill="none" stroke="currentColor" stroke-width="1.9"/><circle cx="9.5" cy="12" r="1.5" fill="currentColor"/><circle cx="14.5" cy="12" r="1.5" fill="currentColor"/></svg>`;
  }
  return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18h6m-5 3h4M12 3a6 6 0 0 0-3.5 10.9c.7.5 1.2 1.3 1.3 2.1h4.4c.1-.8.6-1.6 1.3-2.1A6 6 0 0 0 12 3z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

function stateLabel(loaiTB, isOn) {
  if (!isOn) return 'Đang tắt';
  if (loaiTB === 'Den') return 'Đang sáng';
  if (loaiTB === 'Quat') return 'Đang quay';
  return 'Đang bật';
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function formatTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function switchAttrs(checked) {
  const fallbackClass = supportsNativeSwitch ? '' : ' class="switch-fallback" role="switch"';
  return `type="checkbox" switch${fallbackClass}${checked ? ' checked' : ''}`;
}

function buildDialTicks() {
  const g = document.getElementById('dialTicks');
  if (!g || g.childElementCount > 0) return;
  const total = 41;
  const lines = [];
  for (let i = 0; i < total; i++) {
    const deg = 135 + (i / (total - 1)) * 270;
    const rad = (deg * Math.PI) / 180;
    const r1 = 84;
    const r2 = i % 5 === 0 ? 92 : 89;
    const x1 = (110 + Math.cos(rad) * r1).toFixed(1);
    const y1 = (110 + Math.sin(rad) * r1).toFixed(1);
    const x2 = (110 + Math.cos(rad) * r2).toFixed(1);
    const y2 = (110 + Math.sin(rad) * r2).toFixed(1);
    lines.push(`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="dial-tick" data-tick="${i}" />`);
  }
  g.innerHTML = lines.join('');
}

function updateClockAndGreeting() {
  const now = new Date();
  const h = now.getHours();
  const greet = h < 12 ? 'Chào buổi sáng' : h < 18 ? 'Chào buổi chiều' : 'Chào buổi tối';
  const name = state.data?.user?.HoTen?.split('(')[0]?.trim() || 'Chủ nhà';
  document.getElementById('greetingText').textContent = `${greet}, ${name}`;
  document.getElementById('liveClock').textContent = now.toLocaleTimeString('vi-VN', {
    hour: '2-digit',
    minute: '2-digit',
  });
}

async function loadState() {
  try {
    state.data = await apiFetch('/api/state');
    renderAll();
  } catch (err) {
    showToast(err.message);
  }
}

function renderAll() {
  if (!state.data) return;
  updateClockAndGreeting();
  renderUserSelect();
  renderRoomTabs();
  renderRoomStage();
  renderTelemetry();
  renderDevices();
  renderAutomation();
  renderPermissions();
  renderHardwareBoard();
  renderLogs();
  populateFormSelects();
}

function renderUserSelect() {
  const select = document.getElementById('userSelect');
  const { users, user } = state.data;
  select.innerHTML = users
    .map(
      (u) =>
        `<option value="${u.MaND}" ${u.MaND === user.MaND ? 'selected' : ''}>${escapeHtml(u.HoTen)}</option>`
    )
    .join('');

  const isOwner = user.VaiTro === 'ChuNha';
  document.getElementById('btnAddDevice').hidden = !isOwner;
  document.getElementById('btnAddDeviceTop').hidden = !isOwner;
  document.getElementById('permissionPanel').hidden = !isOwner;
}

function renderRoomStage() {
  const { rooms, devices } = state.data;
  const key = state.selectedRoomId;
  const roomObj = rooms.find((r) => String(r.MaPhong) === String(key));
  const media = ROOM_MEDIA[key] || {
    img: '/rooms/living.jpg',
    kicker: roomObj?.MoTa || 'Khu vực trong nhà',
    title: roomObj?.TenPhong || 'Ngôi nhà của tôi',
  };

  const scopedDevices =
    key === 'all' ? devices : devices.filter((d) => String(d.MaPhong) === String(key));
  const activeScoped = scopedDevices.filter((d) => d.TrangThai === 1);

  const stage = document.getElementById('roomStage');
  const photo = document.getElementById('stagePhoto');
  if (!photo.src.endsWith(media.img)) {
    photo.src = media.img;
  }
  stage.classList.toggle('is-lit', activeScoped.length > 0);

  document.getElementById('stageKicker').textContent = media.kicker;
  document.getElementById('stageTitle').textContent = media.title;
  document.getElementById('stageActivePill').textContent = `${activeScoped.length} / ${scopedDevices.length} đang bật`;
}

function renderTelemetry() {
  const { devices, sensors } = state.data;
  const activeDevices = devices.filter((d) => d.TrangThai === 1);
  const totalWatts = activeDevices.reduce((sum, d) => sum + Number(d.CongSuatW || 0), 0);
  const maxWatts = Math.max(1, devices.reduce((sum, d) => sum + Number(d.CongSuatW || 0), 0));
  const loadPct = Math.min(100, Math.round((totalWatts / maxWatts) * 100));
  const estVnd = Math.round(((totalWatts * 6) / 1000) * 2500);

  document.getElementById('railActiveCount').textContent = `${activeDevices.length} / ${devices.length} đang bật`;
  document.getElementById('railPowerWatts').textContent = `${totalWatts} W (${loadPct}%)`;
  document.getElementById('powerValue').textContent = `${totalWatts} W`;
  document.getElementById('estCostValue').textContent = `${estVnd.toLocaleString('vi-VN')} ₫`;
  document.getElementById('powerBarFill').style.width = `${loadPct}%`;
  document.getElementById('activeSummary').textContent =
    activeDevices.length > 0
      ? `${activeDevices.length} thiết bị đang chạy · Chạm thẻ để bật/tắt`
      : 'Tất cả thiết bị đang tắt · Chạm thẻ để bật';

  // Energy bar chart (update live current slot)
  state.energySlots[state.energySlots.length - 1].w = totalWatts;
  const peakW = Math.max(maxWatts, ...state.energySlots.map((s) => s.w), 60);
  document.getElementById('energyBarChart').innerHTML = state.energySlots
    .map((slot) => {
      const hPct = Math.max(8, Math.round((slot.w / peakW) * 100));
      return `
        <div class="bar-col ${slot.now ? 'is-now' : ''}" title="${slot.label}: ${slot.w} W">
          <div class="bar-track"><div class="bar-fill" style="height:${hPct}%"></div></div>
          <span class="bar-lbl mono">${slot.label}</span>
        </div>
      `;
    })
    .join('');

  const tempSensor = sensors.find((s) => s.LoaiCB === 'NhietDo');
  const humSensor = sensors.find((s) => s.LoaiCB === 'DoAm');

  if (tempSensor) {
    const t = tempSensor.GiaTri;
    const isHot = t > 32;
    document.getElementById('tempValue').textContent = `${t.toFixed(1)}°`;
    const ratio = Math.max(0, Math.min(1, (t - 15) / 28));
    const arc = document.getElementById('dialArc');
    arc.style.strokeDashoffset = String((DIAL_ARC_MAX * (1 - ratio)).toFixed(1));
    arc.classList.toggle('is-hot', isHot);

    const litTicks = Math.round(ratio * 41);
    document.querySelectorAll('#dialTicks .dial-tick').forEach((tick, idx) => {
      tick.classList.toggle('is-lit', idx < litTicks && !isHot);
      tick.classList.toggle('is-hot', idx < litTicks && isHot);
    });

    const chip = document.getElementById('tempAlertChip');
    const modeText = document.getElementById('dialModeText');
    if (isHot) {
      chip.textContent = 'Phòng nóng (> 32°C)';
      chip.classList.add('is-hot');
      modeText.textContent = 'Đang kích hoạt quạt tự động';
    } else {
      chip.textContent = 'Nhiệt độ dễ chịu';
      chip.classList.remove('is-hot');
      modeText.textContent = 'Ngưỡng bật quạt 32°C';
    }

    document.getElementById('simTempRange').value = String(t);
    document.getElementById('simTempOut').textContent = `${t.toFixed(1)}°C`;
    renderOutdoorWeather();
  }

  if (humSensor) {
    const h = Math.round(humSensor.GiaTri);
    document.getElementById('humValue').textContent = `Ẩm ${h}%`;
    document.getElementById('simHumRange').value = String(h);
    document.getElementById('simHumOut').textContent = `${h}%`;
  }
}

function renderRoomTabs() {
  const container = document.getElementById('roomTabs');
  const { rooms, devices } = state.data;

  if (
    state.selectedRoomId !== 'all' &&
    !rooms.some((r) => String(r.MaPhong) === String(state.selectedRoomId))
  ) {
    state.selectedRoomId = 'all';
  }

  const anyOn = devices.some((d) => d.TrangThai === 1);
  const allBtn = `
    <button type="button" role="tab" class="room-pill ${state.selectedRoomId === 'all' ? 'is-active' : ''}" data-room="all">
      <span class="room-pill-dot ${anyOn ? 'is-on' : ''}"></span>
      <span>Tất cả</span>
    </button>
  `;

  const roomBtns = rooms
    .map((r) => {
      const hasOn = devices.some((d) => d.MaPhong === r.MaPhong && d.TrangThai === 1);
      return `
        <button type="button" role="tab" class="room-pill ${String(state.selectedRoomId) === String(r.MaPhong) ? 'is-active' : ''}" data-room="${r.MaPhong}">
          <span class="room-pill-dot ${hasOn ? 'is-on' : ''}"></span>
          <span>${escapeHtml(r.TenPhong)}</span>
        </button>
      `;
    })
    .join('');

  container.innerHTML = allBtn + roomBtns;

  const showBulk = state.selectedRoomId !== 'all';
  document.getElementById('btnAllOn').hidden = !showBulk;
  document.getElementById('btnAllOff').hidden = !showBulk;
}

function renderDevices() {
  const grid = document.getElementById('deviceGrid');
  const { devices, user } = state.data;
  const maxW = Math.max(1, ...devices.map((d) => Number(d.CongSuatW || 20)));
  const filtered =
    state.selectedRoomId === 'all'
      ? devices
      : devices.filter((d) => String(d.MaPhong) === String(state.selectedRoomId));

  if (!filtered.length) {
    grid.innerHTML = `<div class="panel-box"><p class="muted">Chưa có thiết bị nào trong khu vực này.</p></div>`;
    return;
  }

  grid.innerHTML = filtered
    .map((d) => {
      const isOn = d.TrangThai === 1;
      const barPct = isOn ? Math.max(28, Math.round((Number(d.CongSuatW || 20) / maxW) * 100)) : 0;
      const rightFooter =
        user.VaiTro === 'ChuNha'
          ? `<button type="button" class="btn btn-danger-text" data-delete-device="${d.MaTB}" aria-label="Xóa ${escapeHtml(d.TenTB)}">Xóa</button>`
          : `<span class="watt-chip mono">${d.CongSuatW} W</span>`;
      return `
        <article class="switch-plate type-${escapeHtml(d.LoaiTB)} ${isOn ? 'is-on' : ''}" data-card-device="${d.MaTB}">
          <div class="plate-top">
            <div class="plate-icon">${deviceIconSvg(d.LoaiTB)}</div>
            <label aria-label="Bật tắt ${escapeHtml(d.TenTB)}">
              <input ${switchAttrs(isOn)} data-toggle-device="${d.MaTB}">
            </label>
          </div>
          <div>
            <h3 class="plate-name">${escapeHtml(d.TenTB)}</h3>
            <div class="plate-meta">${escapeHtml(d.TenPhong)} · GPIO ${d.MaChanGPIO} · ${d.CongSuatW}W</div>
            <div class="plate-meter"><div class="plate-meter-fill" style="width:${barPct}%"></div></div>
          </div>
          <div class="plate-bottom">
            <span class="plate-state">${stateLabel(d.LoaiTB, isOn)}</span>
            ${rightFooter}
          </div>
        </article>
      `;
    })
    .join('');
}

function renderAutomation() {
  const { schedules, rules } = state.data;

  const schedEl = document.getElementById('scheduleList');
  schedEl.innerHTML = schedules.length
    ? schedules
        .map(
          (s) => `
          <div class="list-item">
            <div>
              <div class="list-item-title">
                <span class="mono">${escapeHtml(s.GioThucHien)}</span> · ${s.HanhDong === 'BAT' ? 'Bật' : 'Tắt'} ${escapeHtml(s.TenTB)}
              </div>
              <div class="list-item-sub">${escapeHtml(s.TenPhong)} · ${escapeHtml(s.LapLai)}</div>
            </div>
            <div class="list-item-controls">
              <label aria-label="Kích hoạt lịch hẹn ${escapeHtml(s.TenTB)}">
                <input ${switchAttrs(s.KichHoat === 1)} data-toggle-schedule="${s.MaLich}">
              </label>
              <button type="button" class="btn btn-danger-text" data-delete-schedule="${s.MaLich}">Xóa</button>
            </div>
          </div>
        `
        )
        .join('')
    : `<p class="muted">Chưa có lịch hẹn giờ nào.</p>`;

  const ruleEl = document.getElementById('ruleList');
  ruleEl.innerHTML = rules
    .map(
      (r) => `
      <div class="list-item">
        <div>
          <div class="list-item-title">${escapeHtml(r.TenKB)}</div>
          <div class="list-item-sub">
            Nếu ${escapeHtml(r.TenCB)} ${escapeHtml(r.ToanTu)} ${r.NguongGiaTri}${escapeHtml(r.DonVi)} → ${r.HanhDong === 'BAT' ? 'Bật' : 'Tắt'} ${escapeHtml(r.TenTB)}
          </div>
        </div>
        <div class="list-item-controls">
          <label aria-label="Kích hoạt kịch bản ${escapeHtml(r.TenKB)}">
            <input ${switchAttrs(r.KichHoat === 1)} data-toggle-rule="${r.MaKB}">
          </label>
        </div>
      </div>
    `
    )
    .join('');
}

function renderPermissions() {
  const container = document.getElementById('permissionList');
  const { permissions = [] } = state.data;
  if (!permissions.length) return;
  container.innerHTML = permissions
    .map(
      (p) => `
      <div class="list-item">
        <div>
          <div class="list-item-title">${escapeHtml(p.TenPhong)}</div>
          <div class="list-item-sub">${escapeHtml(p.HoTen)}</div>
        </div>
        <label aria-label="Cấp quyền phòng ${escapeHtml(p.TenPhong)}">
          <input ${switchAttrs(p.QuyenDieuKhien === 1)} data-perm-user="${p.MaND}" data-perm-room="${p.MaPhong}">
        </label>
      </div>
    `
    )
    .join('');
}

function renderHardwareBoard() {
  const { devices, iot } = state.data;
  const mqttBadge = document.getElementById('mqttBadge');
  mqttBadge.textContent = iot?.mqttConnected ? 'MQTT: Đã kết nối EMQX' : 'Chế độ ESP32 ảo nội bộ';
  if (iot?.topicPrefix) {
    document.getElementById('mqttTopicLabel').textContent = `${iot.topicPrefix}/#`;
  }

  document.getElementById('virtualRelayBank').innerHTML = devices
    .map(
      (d) => `
      <div class="relay-node ${d.TrangThai === 1 ? 'is-on' : ''}">
        <div class="relay-node-top">
          <span class="mono">GPIO ${d.MaChanGPIO}</span>
          <span class="relay-led" aria-label="${d.TrangThai === 1 ? 'Relay đang đóng' : 'Relay đang ngắt'}"></span>
        </div>
        <div>
          <strong>${escapeHtml(d.TenTB)}</strong>
          <div class="pcb-muted">${d.TrangThai === 1 ? 'RELAY: ON (220V)' : 'RELAY: OFF'}</div>
        </div>
        <button type="button" class="relay-btn" data-esp-button="${d.MaChanGPIO}">
          Bấm nút vật lý
        </button>
      </div>
    `
    )
    .join('');

  const feed = document.getElementById('mqttLogFeed');
  const packets = iot?.packetLog || [];
  feed.innerHTML = packets
    .map(
      (p) => `
      <div class="mqtt-line">
        <span class="pcb-muted">[${formatTime(p.time)}]</span>
        <span class="mqtt-dir-${escapeHtml(p.dir)}">${escapeHtml(p.dir)}</span>
        <span>${escapeHtml(p.topic)} → <strong>${escapeHtml(p.payload)}</strong></span>
      </div>
    `
    )
    .join('');
}

function renderLogs() {
  const tbody = document.getElementById('logTableBody');
  const { logs } = state.data;
  tbody.innerHTML = logs
    .map(
      (l) => `
      <tr>
        <td class="mono">${formatTime(l.ThoiGian)}</td>
        <td><strong>${escapeHtml(l.TenTB)}</strong></td>
        <td><span class="action-tag ${l.HanhDong === 'BAT' ? 'is-on' : 'is-off'}">${l.HanhDong === 'BAT' ? 'BẬT' : 'TẮT'}</span></td>
        <td>${escapeHtml(l.NguonLenh)}</td>
        <td>${escapeHtml(l.TenNguoiDung)}</td>
      </tr>
    `
    )
    .join('');
}

function populateFormSelects() {
  const { rooms, devices } = state.data;
  const roomSel = document.getElementById('deviceRoomSelect');
  if (roomSel) {
    roomSel.innerHTML = rooms
      .map((r) => `<option value="${r.MaPhong}">${escapeHtml(r.TenPhong)}</option>`)
      .join('');
  }
  const devSel = document.getElementById('scheduleDeviceSelect');
  if (devSel) {
    devSel.innerHTML = devices
      .map((d) => `<option value="${d.MaTB}">${escapeHtml(d.TenTB)} (${escapeHtml(d.TenPhong)})</option>`)
      .join('');
  }
}

function setActiveTab(tab) {
  state.activeTab = tab;
  document.getElementById('pageTitle').textContent = TAB_TITLES[tab] || TAB_TITLES.control;
  document.querySelectorAll('.tab-panel').forEach((p) => {
    p.classList.toggle('is-active', p.id === `tab-${tab}`);
  });
  document.querySelectorAll('[data-tab]').forEach((btn) => {
    btn.classList.toggle('is-active', btn.dataset.tab === tab);
  });
}

function weatherIconSvg(kind) {
  if (kind === 'sun') {
    return `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 2v2.5m0 15V22M4.9 4.9l1.8 1.8m10.6 10.6 1.8 1.8M2 12h2.5m15 0H22M4.9 19.1l1.8-1.8m10.6-10.6 1.8-1.8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`;
  }
  if (kind === 'moon') {
    return `<svg viewBox="0 0 24 24"><path d="M20.5 13.5A8.5 8.5 0 1 1 10.5 3.5a6.5 6.5 0 0 0 10 10z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>`;
  }
  if (kind === 'rain' || kind === 'storm') {
    return `<svg viewBox="0 0 24 24"><path d="M6.5 15h11a4 4 0 0 0 .5-7.95A5.5 5.5 0 0 0 7.2 6.5 3.8 3.8 0 0 0 6.5 15z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/><path d="M9 18l-1 3m4.5-3-1 3m4.5-3-1 3" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>`;
  }
  return `<svg viewBox="0 0 24 24"><path d="M6.5 17h11a4 4 0 0 0 .6-7.95A5.5 5.5 0 0 0 7.3 8.4 3.8 3.8 0 0 0 6.5 17z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/></svg>`;
}

function saveLocation(loc) {
  state.weatherLoc = { name: loc.name, lat: Number(loc.lat), lon: Number(loc.lon) };
  try {
    localStorage.setItem('smarthome_weather_loc', JSON.stringify(state.weatherLoc));
  } catch {}
}

function decodeWmoClient(code, isDay = 1) {
  if (code === 0) return ['Trời quang đãng', isDay ? 'sun' : 'moon'];
  if (code === 1 || code === 2) return ['Ít mây', isDay ? 'partly' : 'moon'];
  if (code === 3) return ['Nhiều mây', 'cloud'];
  if (code === 45 || code === 48) return ['Có sương mù', 'fog'];
  if ([51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82].includes(code)) return ['Có mưa', 'rain'];
  if ([95, 96, 99].includes(code)) return ['Mưa giông', 'storm'];
  return ['Có mây', 'cloud'];
}

async function loadOutdoorWeather() {
  const { lat, lon, name } = state.weatherLoc;
  try {
    const q = new URLSearchParams({ lat: String(lat), lon: String(lon), city: name });
    state.weather = await apiFetch(`/api/weather?${q.toString()}`);
    renderOutdoorWeather();
    return;
  } catch {
    // Direct client-side Open-Meteo fallback (uses user's own IP, immune to cloud IP rate limits)
  }
  try {
    const omUrl = `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,is_day&timezone=Asia%2FBangkok`;
    const res = await fetch(omUrl);
    if (!res.ok) throw new Error('Open-Meteo unavailable');
    const raw = await res.json();
    const c = raw.current || {};
    const [condition, icon] = decodeWmoClient(Number(c.weather_code || 0), Number(c.is_day ?? 1));
    state.weather = {
      city: name,
      temp: Number(c.temperature_2m ?? 25),
      feelsLike: Number(c.apparent_temperature ?? c.temperature_2m ?? 25),
      humidity: Math.round(Number(c.relative_humidity_2m ?? 70)),
      windKmh: Math.round(Number(c.wind_speed_10m ?? 0) * 10) / 10,
      condition,
      icon,
      presets: state.weather?.presets || [
        { name: 'Hà Nội', lat: 21.0285, lon: 105.8542 },
        { name: 'TP. Hồ Chí Minh', lat: 10.8231, lon: 106.6297 },
        { name: 'Đà Nẵng', lat: 16.0544, lon: 108.2022 },
        { name: 'Hải Phòng', lat: 20.8449, lon: 106.6881 },
        { name: 'Cần Thơ', lat: 10.0452, lon: 105.7469 },
        { name: 'Thái Nguyên', lat: 21.5942, lon: 105.8482 },
        { name: 'Đà Lạt', lat: 11.9404, lon: 108.4583 },
      ],
    };
    renderOutdoorWeather();
  } catch {
    const cond = document.getElementById('outdoorCondition');
    if (cond) cond.textContent = 'Không tải được dữ liệu thời tiết';
  }
}

function renderOutdoorWeather() {
  const w = state.weather;
  if (!w) return;
  document.getElementById('outdoorCityName').textContent = w.city;
  document.getElementById('outdoorTemp').textContent = `${w.temp.toFixed(1)}°C`;
  document.getElementById('outdoorCondition').textContent = `${w.condition} · Cảm giác ${w.feelsLike.toFixed(0)}°C`;
  document.getElementById('outdoorExtra').textContent = `Ẩm ${w.humidity}% · Gió ${w.windKmh} km/h`;

  const iconEl = document.getElementById('outdoorIcon');
  iconEl.innerHTML = weatherIconSvg(w.icon);
  iconEl.classList.toggle('is-rain', w.icon === 'rain' || w.icon === 'storm');

  const stagePill = document.getElementById('stageOutdoorPill');
  if (stagePill) {
    stagePill.textContent = `Ngoài trời ${w.temp.toFixed(1)}°C · ${w.city}`;
  }

  const deltaEl = document.getElementById('outdoorDelta');
  const indoorSensor = state.data?.sensors?.find((s) => s.LoaiCB === 'NhietDo');
  if (deltaEl && indoorSensor) {
    const diff = indoorSensor.GiaTri - w.temp;
    const sign = diff >= 0 ? '+' : '';
    deltaEl.textContent = `Trong nhà ${sign}${diff.toFixed(1)}°`;
  }

  const presetsEl = document.getElementById('cityPresetsGrid');
  if (presetsEl && w.presets) {
    presetsEl.innerHTML = w.presets
      .map(
        (c) =>
          `<button type="button" class="city-chip ${c.name === state.weatherLoc.name ? 'is-active' : ''}" data-pick-lat="${c.lat}" data-pick-lon="${c.lon}" data-pick-name="${escapeHtml(c.name)}">${escapeHtml(c.name)}</button>`
      )
      .join('');
  }
}

async function openQrDialog() {
  const dialog = document.getElementById('qrDialog');
  try {
    const info = await apiFetch('/api/qr');
    document.getElementById('qrImage').src = info.dataUrl;
    document.getElementById('qrUrlText').textContent = info.url;
    dialog.showModal();
  } catch (err) {
    showToast(err.message);
  }
}

function setupDialogLightDismissFallback() {
  if ('closedBy' in HTMLDialogElement.prototype) return;
  const outside = (e, dialog) => {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
    let pressedOutside = false;
    dialog.addEventListener('pointerdown', (e) => {
      pressedOutside = outside(e, dialog);
    });
    dialog.addEventListener('pointerup', (e) => {
      if (pressedOutside && outside(e, dialog)) dialog.close();
    });
  }
}

function connectWebSocket() {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const ws = new WebSocket(`${protocol}//${location.host}`);

  ws.addEventListener('open', () => {
    state.wsConnected = true;
    document.getElementById('liveDot').classList.remove('is-offline');
    document.getElementById('liveCaption').textContent = 'Trực tuyến · MQTT';
  });

  ws.addEventListener('message', (event) => {
    try {
      const msg = JSON.parse(event.data);
      if (['device_updated', 'sensor_updated', 'structure_updated', 'iot_status'].includes(msg.type)) {
        loadState();
      }
      if (msg.triggeredRules?.length > 0) {
        showToast(`Tự động: ${msg.triggeredRules[0].name}`);
      }
    } catch {}
  });

  ws.addEventListener('close', () => {
    state.wsConnected = false;
    document.getElementById('liveDot').classList.add('is-offline');
    document.getElementById('liveCaption').textContent = 'Đang kết nối lại...';
    setTimeout(connectWebSocket, 2500);
  });
}

async function toggleDevice(deviceId, nextState) {
  await apiFetch(`/api/devices/${deviceId}/toggle`, {
    method: 'POST',
    body: JSON.stringify({ state: nextState ? 1 : 0, clientType: detectClientLabel() }),
  });
}

async function setQuickTemp(val) {
  await apiFetch('/api/esp32/sensor', {
    method: 'POST',
    body: JSON.stringify({ temp: val }),
  });
  showToast(`Cập nhật nhiệt độ DHT22 = ${val}°C`);
}

function bindEvents() {
  document.querySelectorAll('[data-tab]').forEach((btn) => {
    btn.addEventListener('click', () => setActiveTab(btn.dataset.tab));
  });

  document.getElementById('userSelect').addEventListener('change', (e) => {
    state.userId = Number(e.target.value);
    localStorage.setItem('smarthome_user_id', String(state.userId));
    loadState();
    showToast('Đã chuyển tài khoản');
  });

  // Climate Dial quick test buttons
  document.getElementById('btnTempCool').addEventListener('click', () => setQuickTemp(24));
  document.getElementById('btnTempNormal').addEventListener('click', () => setQuickTemp(29));
  document.getElementById('btnTempHot').addEventListener('click', () => setQuickTemp(35));

  // Quick Scenes
  document.querySelectorAll('[data-scene]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        const res = await apiFetch(`/api/scenes/${btn.dataset.scene}`, {
          method: 'POST',
          body: JSON.stringify({ clientType: `${detectClientLabel()} · Ngữ cảnh` }),
        });
        showToast(`Đã kích hoạt ngữ cảnh: ${res.scene}`);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  // Room pills
  document.getElementById('roomTabs').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-room]');
    if (!btn) return;
    state.selectedRoomId = btn.dataset.room;
    renderRoomTabs();
    renderRoomStage();
    renderDevices();
  });

  document.getElementById('btnAllOn').addEventListener('click', async () => {
    if (state.selectedRoomId === 'all') return;
    await apiFetch(`/api/rooms/${state.selectedRoomId}/all`, {
      method: 'POST',
      body: JSON.stringify({ state: 1, clientType: `${detectClientLabel()} (Bật cả phòng)` }),
    });
    showToast('Đã bật toàn bộ thiết bị trong phòng');
  });

  document.getElementById('btnAllOff').addEventListener('click', async () => {
    if (state.selectedRoomId === 'all') return;
    await apiFetch(`/api/rooms/${state.selectedRoomId}/all`, {
      method: 'POST',
      body: JSON.stringify({ state: 0, clientType: `${detectClientLabel()} (Tắt cả phòng)` }),
    });
    showToast('Đã tắt toàn bộ thiết bị trong phòng');
  });

  document.getElementById('btnHouseOff').addEventListener('click', async () => {
    try {
      const res = await apiFetch('/api/devices/all', {
        method: 'POST',
        body: JSON.stringify({ state: 0, clientType: `${detectClientLabel()} (Tắt tất cả nhà)` }),
      });
      if (res.changed > 0) {
        showToast(`Đã tắt tất cả nhà (${res.changed} thiết bị)`);
      } else {
        showToast('Tất cả thiết bị trong nhà đều đang tắt');
      }
    } catch (err) {
      showToast(err.message);
    }
  });

  // Device toggle & card click
  document.getElementById('deviceGrid').addEventListener('change', async (e) => {
    const input = e.target.closest('[data-toggle-device]');
    if (!input) return;
    try {
      await toggleDevice(Number(input.dataset.toggleDevice), input.checked);
    } catch (err) {
      input.checked = !input.checked;
      showToast(err.message);
    }
  });

  document.getElementById('deviceGrid').addEventListener('click', async (e) => {
    const delBtn = e.target.closest('[data-delete-device]');
    if (delBtn) {
      e.stopPropagation();
      try {
        await apiFetch(`/api/devices/${Number(delBtn.dataset.deleteDevice)}`, { method: 'DELETE' });
        showToast('Đã xóa thiết bị');
      } catch (err) {
        showToast(err.message);
      }
      return;
    }
    if (e.target.closest('label') || e.target.closest('input') || e.target.closest('button')) return;
    const card = e.target.closest('[data-card-device]');
    if (!card) return;
    const input = card.querySelector('[data-toggle-device]');
    if (!input) return;
    try {
      await toggleDevice(Number(card.dataset.cardDevice), !input.checked);
    } catch (err) {
      showToast(err.message);
    }
  });

  // Schedules, Rules & Permissions
  document.getElementById('scheduleList').addEventListener('change', async (e) => {
    const input = e.target.closest('[data-toggle-schedule]');
    if (!input) return;
    await apiFetch(`/api/schedules/${input.dataset.toggleSchedule}`, {
      method: 'PATCH',
      body: JSON.stringify({ kichHoat: input.checked }),
    });
  });

  document.getElementById('scheduleList').addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-delete-schedule]');
    if (!btn) return;
    await apiFetch(`/api/schedules/${btn.dataset.deleteSchedule}`, { method: 'DELETE' });
    showToast('Đã xóa lịch hẹn');
  });

  document.getElementById('ruleList').addEventListener('change', async (e) => {
    const input = e.target.closest('[data-toggle-rule]');
    if (!input) return;
    await apiFetch(`/api/rules/${input.dataset.toggleRule}`, {
      method: 'PATCH',
      body: JSON.stringify({ kichHoat: input.checked }),
    });
    showToast(input.checked ? 'Đã bật kịch bản tự động' : 'Đã tạm tắt kịch bản');
  });

  document.getElementById('permissionList').addEventListener('change', async (e) => {
    const input = e.target.closest('[data-perm-room]');
    if (!input) return;
    try {
      await apiFetch('/api/permissions', {
        method: 'PATCH',
        body: JSON.stringify({
          maND: Number(input.dataset.permUser),
          maPhong: Number(input.dataset.permRoom),
          quyenDieuKhien: input.checked,
        }),
      });
      showToast('Đã cập nhật phân quyền phòng');
    } catch (err) {
      input.checked = !input.checked;
      showToast(err.message);
    }
  });

  // Virtual ESP32
  document.getElementById('virtualRelayBank').addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-esp-button]');
    if (!btn) return;
    await apiFetch(`/api/esp32/button/${btn.dataset.espButton}`, { method: 'POST' });
    showToast(`Đã nhấn nút vật lý GPIO ${btn.dataset.espButton}`);
  });

  const tempRange = document.getElementById('simTempRange');
  const humRange = document.getElementById('simHumRange');
  tempRange.addEventListener('input', () => {
    document.getElementById('simTempOut').textContent = `${Number(tempRange.value).toFixed(1)}°C`;
  });
  tempRange.addEventListener('change', async () => {
    await setQuickTemp(Number(tempRange.value));
  });
  humRange.addEventListener('input', () => {
    document.getElementById('simHumOut').textContent = `${Math.round(Number(humRange.value))}%`;
  });
  humRange.addEventListener('change', async () => {
    await apiFetch('/api/esp32/sensor', {
      method: 'POST',
      body: JSON.stringify({ hum: Number(humRange.value) }),
    });
  });

  document.querySelectorAll('[data-temp]').forEach((btn) => {
    btn.addEventListener('click', () => setQuickTemp(Number(btn.dataset.temp)));
  });

  // Modals
  document.getElementById('openQrDesktop').addEventListener('click', openQrDialog);
  document.getElementById('openQrMobile').addEventListener('click', openQrDialog);
  document.getElementById('btnAddDevice').addEventListener('click', () => {
    document.getElementById('addDeviceDialog').showModal();
  });
  document.getElementById('btnAddDeviceTop').addEventListener('click', () => {
    document.getElementById('addDeviceDialog').showModal();
  });
  document.getElementById('btnAddSchedule').addEventListener('click', () => {
    document.getElementById('addScheduleDialog').showModal();
  });
  document.querySelectorAll('[data-close-dialog]').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.getElementById(btn.dataset.closeDialog)?.close();
    });
  });

  document.getElementById('btnCopyUrl').addEventListener('click', async () => {
    const url = document.getElementById('qrUrlText').textContent;
    await navigator.clipboard?.writeText(url).catch(() => {});
    showToast('Đã sao chép địa chỉ kết nối');
  });

  document.getElementById('addDeviceForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      await apiFetch('/api/devices', {
        method: 'POST',
        body: JSON.stringify({
          tenTB: fd.get('tenTB'),
          loaiTB: fd.get('loaiTB'),
          maPhong: Number(fd.get('maPhong')),
          maChanGPIO: Number(fd.get('maChanGPIO')),
          congSuatW: Number(fd.get('congSuatW')),
        }),
      });
      e.target.reset();
      document.getElementById('addDeviceDialog').close();
      showToast('Đã thêm thiết bị mới');
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById('addScheduleForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      await apiFetch('/api/schedules', {
        method: 'POST',
        body: JSON.stringify({
          maTB: Number(fd.get('maTB')),
          gioThucHien: fd.get('gioThucHien'),
          hanhDong: fd.get('hanhDong'),
          lapLai: fd.get('lapLai'),
        }),
      });
      e.target.reset();
      document.getElementById('addScheduleDialog').close();
      showToast('Đã tạo lịch hẹn giờ');
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById('btnRefreshLogs').addEventListener('click', loadState);

  // Outdoor Weather Locality Picker & GPS
  const openWeatherModal = () => {
    renderOutdoorWeather();
    document.getElementById('weatherDialog').showModal();
  };
  document.getElementById('btnChangeCity').addEventListener('click', openWeatherModal);
  document.getElementById('stageOutdoorPill').addEventListener('click', openWeatherModal);

  const pickCity = async (name, lat, lon) => {
    saveLocation({ name, lat, lon });
    document.getElementById('weatherDialog').close();
    showToast(`Đang cập nhật thời tiết ${name}...`);
    await loadOutdoorWeather();
  };

  document.getElementById('cityPresetsGrid').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-pick-lat]');
    if (!btn) return;
    pickCity(btn.dataset.pickName, Number(btn.dataset.pickLat), Number(btn.dataset.pickLon));
  });

  document.getElementById('citySearchResults').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-pick-lat]');
    if (!btn) return;
    pickCity(btn.dataset.pickName, Number(btn.dataset.pickLat), Number(btn.dataset.pickLon));
  });

  document.getElementById('citySearchForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const q = document.getElementById('citySearchInput').value.trim();
    const box = document.getElementById('citySearchResults');
    if (!q) {
      box.hidden = true;
      return;
    }
    try {
      const res = await apiFetch(`/api/weather/search?q=${encodeURIComponent(q)}`);
      if (!res.results?.length) {
        box.innerHTML = `<p class="muted">Không tìm thấy địa phương “${escapeHtml(q)}”.</p>`;
      } else {
        box.innerHTML = res.results
          .map(
            (r) =>
              `<button type="button" class="city-result-btn" data-pick-lat="${r.lat}" data-pick-lon="${r.lon}" data-pick-name="${escapeHtml(r.shortName || r.name)}"><span>${escapeHtml(r.name)}</span><span class="muted mono">${r.lat.toFixed(2)}, ${r.lon.toFixed(2)}</span></button>`
          )
          .join('');
      }
      box.hidden = false;
    } catch (err) {
      showToast(err.message);
    }
  });

  document.getElementById('btnLocateMe').addEventListener('click', async () => {
    const locateByIpFallback = async () => {
      try {
        const loc = await apiFetch('/api/weather/locate');
        await pickCity(loc.name, loc.lat, loc.lon);
        showToast(`Đã nhận vị trí theo mạng: ${loc.name}`);
        return true;
      } catch {}
      try {
        const res = await fetch('https://get.geojs.io/v1/ip/geo.json');
        if (!res.ok) throw new Error();
        const geo = await res.json();
        const vnMap = {
          Hanoi: 'Hà Nội',
          'Ho Chi Minh City': 'TP. Hồ Chí Minh',
          'Da Nang': 'Đà Nẵng',
          Haiphong: 'Hải Phòng',
          'Can Tho': 'Cần Thơ',
          'Thai Nguyen': 'Thái Nguyên',
          'Bac Ninh': 'Bắc Ninh',
          'Da Lat': 'Đà Lạt',
          Hue: 'Huế',
        };
        const rawCity = geo.city || geo.region || 'Vị trí của bạn';
        const name = vnMap[rawCity] || rawCity;
        await pickCity(name, Number(geo.latitude), Number(geo.longitude));
        showToast(`Đã nhận vị trí của bạn: ${name}`);
        return true;
      } catch {
        showToast('Không tự định vị được – bạn hãy chọn tỉnh/thành bên dưới');
        return false;
      }
    };

    showToast('Đang tự động xác định vị trí...');
    if (!navigator.geolocation) {
      await locateByIpFallback();
      return;
    }

    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        let name = 'Vị trí của bạn';
        try {
          const rev = await apiFetch(`/api/weather/locate?lat=${lat}&lon=${lon}`);
          if (rev?.name) name = rev.name;
        } catch {}
        await pickCity(name, lat, lon);
        showToast(`Đã cập nhật vị trí GPS: ${name}`);
      },
      async () => {
        await locateByIpFallback();
      },
      { timeout: 5000, maximumAge: 300000 }
    );
  });
}

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').then((reg) => reg.update()).catch(() => {});
}

buildDialTicks();
setupDialogLightDismissFallback();
bindEvents();
connectWebSocket();
loadState();
loadOutdoorWeather();
setInterval(updateClockAndGreeting, 15000);
setInterval(loadOutdoorWeather, 600000);
