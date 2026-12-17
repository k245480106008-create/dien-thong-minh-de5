const supportsNativeSwitch = 'switch' in HTMLInputElement.prototype;
const ARC_LENGTH = 138.2;

const state = {
  userId: Number(localStorage.getItem('smarthome_user_id') || '1'),
  selectedRoomId: 'all',
  activeTab: 'control',
  data: null,
  wsConnected: false,
  deferredInstallPrompt: null,
  wattHistory: [20, 40, 40, 65, 40, 40],
};

const TAB_TITLES = {
  control: 'Ngôi nhà của tôi',
  automation: 'Tự động & Phân quyền',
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
  toastTimer = setTimeout(() => el.classList.remove('is-visible'), 2600);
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
  return 'Đang hoạt động';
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
  renderTelemetry();
  renderFloorplan();
  renderRoomTabs();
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

  document.getElementById('btnAddDevice').hidden = user.VaiTro !== 'ChuNha';
  document.getElementById('permissionPanel').hidden = user.VaiTro !== 'ChuNha';
}

function renderSparkline(totalWatts, maxWatts) {
  const last = state.wattHistory[state.wattHistory.length - 1];
  if (last !== totalWatts) {
    state.wattHistory.push(totalWatts);
    if (state.wattHistory.length > 14) state.wattHistory.shift();
  }
  const pts = state.wattHistory;
  const peak = Math.max(maxWatts, ...pts, 40);
  const w = 180;
  const h = 44;
  const step = w / Math.max(1, pts.length - 1);

  const coords = pts.map((v, i) => {
    const x = +(i * step).toFixed(1);
    const y = +(h - 4 - (v / peak) * (h - 10)).toFixed(1);
    return [x, y];
  });

  const lineD = coords.map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x} ${y}`).join(' ');
  const areaD = `${lineD} L${w} ${h} L0 ${h} Z`;
  document.getElementById('sparkLine').setAttribute('d', lineD);
  document.getElementById('sparkArea').setAttribute('d', areaD);
}

function renderTelemetry() {
  const { devices, sensors } = state.data;
  const activeDevices = devices.filter((d) => d.TrangThai === 1);
  const totalWatts = activeDevices.reduce((sum, d) => sum + Number(d.CongSuatW || 0), 0);
  const maxWatts = Math.max(1, devices.reduce((sum, d) => sum + Number(d.CongSuatW || 0), 0));
  const loadPct = Math.min(100, Math.round((totalWatts / maxWatts) * 100));
  const estVnd = Math.round(((totalWatts * 6) / 1000) * 2500);

  document.getElementById('railActiveCount').textContent = `${activeDevices.length} / ${devices.length}`;
  document.getElementById('railPowerWatts').textContent = `${totalWatts} W`;
  document.getElementById('powerValue').textContent = `${totalWatts} W`;
  document.getElementById('estCostValue').textContent = `${estVnd.toLocaleString('vi-VN')} ₫/ngày`;
  document.getElementById('powerBarFill').style.width = `${loadPct}%`;
  document.getElementById('activeSummary').textContent = `${activeDevices.length} / ${devices.length} thiết bị đang hoạt động (${loadPct}% tải)`;

  // Ambient living light backdrop
  const anyLampOn = activeDevices.some((d) => d.LoaiTB === 'Den');
  const anyCoolOn = activeDevices.some((d) => d.LoaiTB === 'Quat' || d.LoaiTB === 'DieuHoa');
  document.getElementById('ambientWarm')?.classList.toggle('is-lit', anyLampOn);
  document.getElementById('ambientCool')?.classList.toggle('is-lit', anyCoolOn);

  renderSparkline(totalWatts, maxWatts);

  const tempSensor = sensors.find((s) => s.LoaiCB === 'NhietDo');
  const humSensor = sensors.find((s) => s.LoaiCB === 'DoAm');

  if (tempSensor) {
    const t = tempSensor.GiaTri;
    document.getElementById('tempValue').textContent = `${t.toFixed(1)}°C`;
    const ratio = Math.max(0, Math.min(1, (t - 15) / 30));
    const arc = document.getElementById('tempArc');
    arc.style.strokeDashoffset = String((ARC_LENGTH * (1 - ratio)).toFixed(1));

    const chip = document.getElementById('tempAlertChip');
    if (t > 32) {
      chip.textContent = 'Cảnh báo nóng (> 32°C)';
      chip.classList.add('is-hot');
    } else {
      chip.textContent = 'Môi trường ổn định';
      chip.classList.remove('is-hot');
    }
    document.getElementById('simTempRange').value = String(t);
    document.getElementById('simTempOut').textContent = `${t.toFixed(1)}°C`;
  }

  if (humSensor) {
    const h = humSensor.GiaTri;
    document.getElementById('humValue').textContent = `${Math.round(h)}%`;
    const ratio = Math.max(0, Math.min(1, h / 100));
    document.getElementById('humArc').style.strokeDashoffset = String((ARC_LENGTH * (1 - ratio)).toFixed(1));
    document.getElementById('simHumRange').value = String(Math.round(h));
    document.getElementById('simHumOut').textContent = `${Math.round(h)}%`;
  }
}

function renderFloorplan() {
  const { rooms, devices } = state.data;
  const visibleIds = new Set(rooms.map((r) => r.MaPhong));

  [1, 2, 3].forEach((roomId) => {
    const group = document.getElementById(`fp-room-${roomId}`);
    const sub = document.getElementById(`fp-sub-${roomId}`);
    if (!group || !sub) return;

    if (!visibleIds.has(roomId)) {
      group.style.opacity = '0.32';
      group.classList.remove('is-lit', 'is-selected');
      sub.textContent = 'Chưa cấp quyền';
      return;
    }

    group.style.opacity = '1';
    const rDevs = devices.filter((d) => d.MaPhong === roomId);
    const onDevs = rDevs.filter((d) => d.TrangThai === 1);
    const fanOn = onDevs.some((d) => d.LoaiTB === 'Quat');
    const lampOn = onDevs.some((d) => d.LoaiTB !== 'Quat');

    group.classList.toggle('is-lit', lampOn || onDevs.length > 0);
    group.classList.toggle('is-selected', String(state.selectedRoomId) === String(roomId));

    const fanEl = document.getElementById(`fp-fan-${roomId}`);
    if (fanEl) fanEl.classList.toggle('is-spinning', fanOn);

    if (onDevs.length === 0) {
      sub.textContent = 'Đang tắt';
    } else {
      const watts = onDevs.reduce((s, d) => s + Number(d.CongSuatW || 0), 0);
      sub.textContent = `${onDevs.length} bật · ${watts}W`;
    }
  });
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

  const totalOn = devices.filter((d) => d.TrangThai === 1).length;
  const allChip = `
    <button type="button" role="tab" class="room-chip ${state.selectedRoomId === 'all' ? 'is-active' : ''}" data-room="all">
      <div>
        <div class="room-chip-name">Tất cả phòng</div>
        <div class="room-chip-meta">${totalOn}/${devices.length} đang bật</div>
      </div>
    </button>
  `;

  const roomChips = rooms
    .map((r) => {
      const rDevs = devices.filter((d) => d.MaPhong === r.MaPhong);
      const rOn = rDevs.filter((d) => d.TrangThai === 1).length;
      const dots = rDevs
        .map((d) => `<span class="room-dot ${d.TrangThai === 1 ? 'is-on' : ''}"></span>`)
        .join('');
      return `
        <button type="button" role="tab" class="room-chip ${String(state.selectedRoomId) === String(r.MaPhong) ? 'is-active' : ''}" data-room="${r.MaPhong}">
          <div>
            <div class="room-chip-name">${escapeHtml(r.TenPhong)}</div>
            <div class="room-chip-meta">${rOn}/${rDevs.length} đang bật</div>
          </div>
          <div class="room-dots" aria-hidden="true">${dots}</div>
        </button>
      `;
    })
    .join('');

  container.innerHTML = allChip + roomChips;

  const showBulk = state.selectedRoomId !== 'all';
  document.getElementById('btnAllOn').hidden = !showBulk;
  document.getElementById('btnAllOff').hidden = !showBulk;
}

function renderDevices() {
  const grid = document.getElementById('deviceGrid');
  const { devices, user } = state.data;
  const totalMax = Math.max(1, devices.reduce((s, d) => s + Number(d.CongSuatW || 0), 0));
  const filtered =
    state.selectedRoomId === 'all'
      ? devices
      : devices.filter((d) => String(d.MaPhong) === String(state.selectedRoomId));

  if (!filtered.length) {
    grid.innerHTML = `<div class="panel-box"><p class="muted">Chưa có thiết bị nào trong phòng này.</p></div>`;
    return;
  }

  grid.innerHTML = filtered
    .map((d) => {
      const isOn = d.TrangThai === 1;
      const pct = isOn ? Math.max(18, Math.min(100, Math.round((Number(d.CongSuatW || 20) / totalMax) * 180))) : 0;
      const deleteBtn =
        user.VaiTro === 'ChuNha'
          ? `<button type="button" class="btn btn-danger-text" data-delete-device="${d.MaTB}" aria-label="Xóa ${escapeHtml(d.TenTB)}">Xóa</button>`
          : `<span class="watt-pill mono">${d.CongSuatW}W</span>`;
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
            <div class="plate-load-bar"><div class="plate-load-fill" style="width:${pct}%"></div></div>
          </div>
          <div class="plate-bottom">
            <div class="plate-state-wrap">
              <span class="state-led"></span>
              <span class="plate-state">${stateLabel(d.LoaiTB, isOn)}</span>
            </div>
            ${deleteBtn}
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
  if (iot?.mqttConnected) {
    mqttBadge.textContent = 'MQTT: Đã kết nối EMQX';
    mqttBadge.className = 'status-pill is-live';
  } else {
    mqttBadge.textContent = 'Chế độ ESP32 ảo nội bộ';
    mqttBadge.className = 'status-pill is-warn';
  }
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

function toggleColorScheme() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  const systemDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  const stored = localStorage.getItem('color-scheme');
  const currentRendered = stored || (systemDark ? 'dark' : 'light');
  const target = currentRendered === 'dark' ? 'light' : 'dark';
  const systemScheme = systemDark ? 'dark' : 'light';

  if (target === systemScheme) {
    localStorage.removeItem('color-scheme');
    meta.content = 'light dark';
  } else {
    localStorage.setItem('color-scheme', target);
    meta.content = target;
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
    document.getElementById('liveCaption').textContent = 'Đồng bộ thời gian thực · ESP32 MQTT';
    document.getElementById('railSyncBadge').textContent = 'Trực tuyến';
    document.getElementById('railSyncBadge').className = 'status-pill is-live';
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
    } catch {
      // Ignore malformed messages
    }
  });

  ws.addEventListener('close', () => {
    state.wsConnected = false;
    document.getElementById('liveDot').classList.add('is-offline');
    document.getElementById('liveCaption').textContent = 'Mất kết nối – đang thử nối lại...';
    document.getElementById('railSyncBadge').textContent = 'Ngoại tuyến';
    document.getElementById('railSyncBadge').className = 'status-pill is-warn';
    setTimeout(connectWebSocket, 2500);
  });
}

async function toggleDevice(deviceId, nextState) {
  await apiFetch(`/api/devices/${deviceId}/toggle`, {
    method: 'POST',
    body: JSON.stringify({ state: nextState ? 1 : 0, clientType: detectClientLabel() }),
  });
}

function bindEvents() {
  document.querySelectorAll('[data-tab]').forEach((btn) => {
    btn.addEventListener('click', () => setActiveTab(btn.dataset.tab));
  });

  document.getElementById('themeToggle').addEventListener('click', toggleColorScheme);
  window.addEventListener('storage', (e) => {
    if (e.key === 'color-scheme') {
      document.querySelector('meta[name="color-scheme"]').content = e.newValue ?? 'light dark';
    }
  });

  document.getElementById('userSelect').addEventListener('change', (e) => {
    state.userId = Number(e.target.value);
    localStorage.setItem('smarthome_user_id', String(state.userId));
    loadState();
    showToast('Đã chuyển tài khoản');
  });

  // Floorplan room selection
  document.querySelectorAll('[data-fp-room]').forEach((el) => {
    const pickRoom = () => {
      const id = el.dataset.fpRoom;
      const allowed = state.data?.rooms?.some((r) => String(r.MaPhong) === id);
      if (!allowed) {
        showToast('Tài khoản này chưa được cấp quyền phòng này');
        return;
      }
      state.selectedRoomId = state.selectedRoomId === id ? 'all' : id;
      renderFloorplan();
      renderRoomTabs();
      renderDevices();
    };
    el.addEventListener('click', pickRoom);
    el.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        pickRoom();
      }
    });
  });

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

  // Room filter
  document.getElementById('roomTabs').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-room]');
    if (!btn) return;
    state.selectedRoomId = btn.dataset.room;
    renderFloorplan();
    renderRoomTabs();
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

  // Device switch & card tap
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
    await apiFetch('/api/esp32/sensor', {
      method: 'POST',
      body: JSON.stringify({ temp: Number(tempRange.value) }),
    });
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
    btn.addEventListener('click', async () => {
      const val = Number(btn.dataset.temp);
      await apiFetch('/api/esp32/sensor', {
        method: 'POST',
        body: JSON.stringify({ temp: val }),
      });
      showToast(`Đã đặt nhiệt độ DHT22 = ${val}°C`);
    });
  });

  // Modals
  document.getElementById('openQrDesktop').addEventListener('click', openQrDialog);
  document.getElementById('openQrMobile').addEventListener('click', openQrDialog);
  document.getElementById('btnAddDevice').addEventListener('click', () => {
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

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    state.deferredInstallPrompt = e;
    document.getElementById('installAppBtn').hidden = false;
  });

  document.getElementById('installAppBtn').addEventListener('click', async () => {
    if (!state.deferredInstallPrompt) return;
    state.deferredInstallPrompt.prompt();
    await state.deferredInstallPrompt.userChoice;
    state.deferredInstallPrompt = null;
    document.getElementById('installAppBtn').hidden = true;
  });
}

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').then((reg) => reg.update()).catch(() => {});
}

setupDialogLightDismissFallback();
bindEvents();
connectWebSocket();
loadState();
setInterval(updateClockAndGreeting, 15000);
