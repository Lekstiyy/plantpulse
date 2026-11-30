const LIGHT_LABELS = {
  bright_direct: "☀ Яркое солнце",
  bright_indirect: "🌤 Рассеянный свет",
  medium: "⛅ Полутень",
  low_light: "🌙 Тень",
};

const HEALTH_LABELS = {
  thriving: { label: "Отличное", color: "#2fd18c" },
  good: { label: "Хорошее", color: "#4cc9f0" },
  needs_attention: { label: "Внимание", color: "#f5b041" },
  critical: { label: "Критическое", color: "#f26b6b" },
};

const ACTION_LABELS = {
  water: "💧 Полив",
  fertilize: "🧪 Подкормка",
  mist: "🌫 Опрыскивание",
  repot: "🪴 Пересадка",
  prune: "✂ Обрезка",
  note: "📝 Заметка",
};

const state = {
  plants: [],
  stats: null,
  view: "grid",
  selectedRoom: "",
  selectedForecastIds: [],
  favoriteOnly: false,
  drawerPlantId: null,
  deleteConfirmId: null,
};

const el = (id) => document.getElementById(id);

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function showToast(message, isError = false) {
  const toast = document.createElement("div");
  toast.className = `toast ${isError ? "error" : ""}`;
  toast.textContent = message;
  el("toastStack").appendChild(toast);
  setTimeout(() => toast.remove(), 3400);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let detail = `Ошибка ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data.detail)) {
        detail = data.detail.map((e) => e.msg).join("; ");
      }
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

function formatUrgency(plant) {
  if (plant.urgency_status === "overdue") {
    return `Просрочено на ${Math.abs(plant.days_until_watering)} дн.`;
  }
  if (plant.urgency_status === "due_today") {
    return "Полить сегодня";
  }
  return `Через ${plant.days_until_watering} дн.`;
}

function formatDateTime(iso) {
  const d = new Date(iso);
  return d.toLocaleString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

async function checkHealth() {
  const badge = el("dbStatusBadge");
  try {
    await api("/api/health");
    badge.className = "status-pill ok";
    badge.innerHTML = '<span class="dot"></span> PostgreSQL / API OK';
  } catch {
    badge.className = "status-pill err";
    badge.innerHTML = '<span class="dot"></span> Нет связи с API';
  }
}

async function loadData() {
  const params = new URLSearchParams();
  const q = el("searchInput").value.trim();
  const urgency = el("urgencyFilter").value;
  const sunlight = el("sunlightFilter").value;
  const health = el("healthFilter").value;
  const sort = el("sortSelect").value;

  if (q) params.set("q", q);
  if (state.selectedRoom) params.set("room", state.selectedRoom);
  if (urgency) params.set("urgency", urgency);
  if (sunlight) params.set("sunlight", sunlight);
  if (health) params.set("health_status", health);
  if (state.favoriteOnly) params.set("favorite", "true");
  params.set("sort", sort);

  const [plants, stats] = await Promise.all([
    api(`/api/plants?${params.toString()}`),
    api("/api/stats"),
  ]);

  state.plants = plants;
  state.stats = stats;

  renderDashboard();
  renderRoomChips();
  renderPlants();

  if (state.drawerPlantId !== null) {
    const exists = plants.some((p) => p.id === state.drawerPlantId);
    if (exists) {
      await openDrawer(state.drawerPlantId, false);
    }
  }
}

function renderDashboard() {
  const s = state.stats;
  if (!s) return;

  el("kpiTotal").textContent = s.total_plants;
  el("kpiFavorites").textContent = `★ ${s.favorite_count} в избранном`;
  const needWater = s.overdue_count + s.due_today_count;
  el("kpiNeedWater").textContent = needWater;
  el("kpiOverdueMeta").textContent = `${s.overdue_count} просрочено · ${s.due_today_count} сегодня`;
  el("kpiMoisture").textContent = `${s.avg_moisture}%`;
  el("kpiLogs").textContent = s.total_care_logs;

  const circumference = 100.5;
  const offset = circumference - (circumference * Math.min(100, s.avg_moisture)) / 100;
  el("kpiMoistureRing").style.strokeDashoffset = offset.toFixed(1);

  const bulkBtn = el("waterOverdueBtn");
  if (needWater > 0) {
    bulkBtn.classList.remove("hidden");
    el("overdueBtnCount").textContent = needWater;
  } else {
    bulkBtn.classList.add("hidden");
  }

  // Forecast strip
  const strip = el("forecastStrip");
  strip.innerHTML = s.forecast_7_days
    .map((day) => {
      const names = day.plant_names.length ? day.plant_names.join(", ") : "Свободно";
      const isSelected =
        day.plant_ids.length > 0 &&
        day.plant_ids.every((id) => state.selectedForecastIds.includes(id)) &&
        state.selectedForecastIds.length === day.plant_ids.length;
      return `
        <button class="forecast-day ${isSelected ? "selected" : ""}" data-ids="${day.plant_ids.join(",")}" title="${escapeHtml(names)}">
          <span class="f-label">${escapeHtml(day.label)}</span>
          <span class="f-count">${day.count}</span>
          <span class="f-names">${escapeHtml(names)}</span>
        </button>
      `;
    })
    .join("");

  strip.querySelectorAll(".forecast-day").forEach((btn) => {
    btn.addEventListener("click", () => {
      const ids = btn.dataset.ids ? btn.dataset.ids.split(",").map(Number).filter(Boolean) : [];
      if (!ids.length) {
        state.selectedForecastIds = [];
      } else if (
        state.selectedForecastIds.length === ids.length &&
        ids.every((id) => state.selectedForecastIds.includes(id))
      ) {
        state.selectedForecastIds = [];
      } else {
        state.selectedForecastIds = ids;
      }
      renderDashboard();
      renderPlants();
    });
  });

  renderCharts(s);
}

function renderCharts(s) {
  const healthTotal = Object.values(s.by_health).reduce((a, b) => a + b, 0);
  const donutContainer = el("healthChartContainer");

  if (!healthTotal) {
    donutContainer.innerHTML = '<span class="hint">Нет данных</span>';
  } else {
    const radius = 38;
    const circ = 2 * Math.PI * radius;
    let offset = 0;
    const segments = Object.entries(HEALTH_LABELS)
      .map(([key, meta]) => {
        const count = s.by_health[key] || 0;
        if (!count) return "";
        const len = (count / healthTotal) * circ;
        const seg = `<circle cx="50" cy="50" r="${radius}" fill="none" stroke="${meta.color}" stroke-width="12" stroke-dasharray="${len.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" />`;
        offset += len;
        return seg;
      })
      .join("");

    donutContainer.innerHTML = `
      <svg width="100" height="100" viewBox="0 0 100 100" style="transform: rotate(-90deg)">
        <circle cx="50" cy="50" r="${radius}" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="12"/>
        ${segments}
      </svg>
      <span class="hint">Здоровье (${healthTotal})</span>
    `;
  }

  const roomContainer = el("roomBarsContainer");
  if (!s.by_room.length) {
    roomContainer.innerHTML = '<span class="hint">Добавьте растения для аналитики по комнатам</span>';
  } else {
    const maxCount = Math.max(...s.by_room.map((r) => r.count), 1);
    roomContainer.innerHTML = s.by_room
      .slice(0, 5)
      .map((r) => {
        const pct = Math.round((r.count / maxCount) * 100);
        return `
          <div class="room-bar-row">
            <span>${escapeHtml(r.room)}</span>
            <div class="room-bar-track"><div class="room-bar-fill" style="width:${pct}%"></div></div>
            <span>${r.count}${r.overdue ? ` <small style="color:var(--danger)">(${r.overdue}!)</small>` : ""}</span>
          </div>
        `;
      })
      .join("");
  }
}

function renderRoomChips() {
  const s = state.stats;
  const chips = el("roomChips");
  const rooms = s ? s.by_room.map((r) => r.room) : [];
  const allRooms = ["", ...rooms];
  chips.innerHTML = allRooms
    .map((room) => {
      const active = state.selectedRoom === room ? "active" : "";
      const label = room || "Все комнаты";
      return `<button class="chip ${active}" data-room="${escapeHtml(room)}">${escapeHtml(label)}</button>`;
    })
    .join("");

  chips.querySelectorAll(".chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedRoom = btn.dataset.room;
      loadData();
    });
  });
}

function renderPlants() {
  const container = el("plantsContainer");
  if (!state.plants.length) {
    container.innerHTML = `
      <div class="empty-state glass">
        <h3>В теплице пока пусто 🌱</h3>
        <p class="subtitle">Добавьте своё первое растение или загрузите готовую демо-коллекцию в 1 клик.</p>
        <div style="display:flex; gap:10px; flex-wrap:wrap; justify-content:center;">
          <button class="btn btn-primary" id="emptyAddBtn">+ Добавить растение</button>
          <button class="btn btn-ghost" id="emptySeedBtn">🌱 Загрузить демо-теплицу</button>
        </div>
      </div>
    `;
    el("emptyAddBtn")?.addEventListener("click", () => openPlantModal());
    el("emptySeedBtn")?.addEventListener("click", seedDemo);
    return;
  }

  if (state.view === "grid") renderGridView(container);
  else if (state.view === "kanban") renderKanbanView(container);
  else renderTableView(container);
}

function renderGridView(container) {
  container.innerHTML = `<div class="plants-grid">${state.plants
    .map((p) => {
      const hl = state.selectedForecastIds.includes(p.id) ? "highlighted" : "";
      const healthMeta = HEALTH_LABELS[p.health_status] || { label: p.health_status };
      return `
        <article class="plant-card glass ${hl}" data-plant-id="${p.id}">
          <div class="color-ribbon tag-${escapeHtml(p.color_tag)}"></div>
          <div class="card-top">
            <div>
              <button class="card-title-btn" data-action="open" data-id="${p.id}">${escapeHtml(p.name)}</button>
              <div class="card-species">${escapeHtml(p.species || "Вид не указан")}</div>
            </div>
            <button class="fav-btn ${p.favorite ? "active" : ""}" data-action="fav" data-id="${p.id}" title="В избранное">
              ${p.favorite ? "★" : "☆"}
            </button>
          </div>

          <div class="badges-row">
            <span class="badge">🏠 ${escapeHtml(p.room)}</span>
            <span class="badge">${LIGHT_LABELS[p.sunlight] || escapeHtml(p.sunlight)}</span>
            <span class="badge urgency-${escapeHtml(p.urgency_status)}">⏱ ${formatUrgency(p)}</span>
            <span class="badge">💚 ${escapeHtml(healthMeta.label)}</span>
          </div>

          <div class="moisture-control">
            <div class="moisture-header">
              <span>Влажность грунта</span>
              <strong id="m-val-${p.id}">${p.moisture_level}%</strong>
            </div>
            <input type="range" min="0" max="100" value="${p.moisture_level}" data-action="moisture" data-id="${p.id}" />
          </div>

          <p class="card-notes">${escapeHtml(p.notes || "Заметок пока нет — откройте карточку, чтобы вести журнал ухода.")}</p>

          <div class="card-actions">
            <button class="btn btn-primary" data-action="water" data-id="${p.id}">💧 Полить</button>
            <button class="btn btn-ghost" data-action="open" data-id="${p.id}">Журнал (${p.care_logs_count})</button>
          </div>
        </article>
      `;
    })
    .join("")}</div>`;

  bindCardEvents(container);
}

function renderKanbanView(container) {
  const defaultRooms = ["Гостиная", "Спальня", "Кухня", "Кабинет", "Балкон"];
  const plantRooms = Array.from(new Set(state.plants.map((p) => p.room)));
  const columns = Array.from(new Set([...defaultRooms.filter((r) => plantRooms.includes(r)), ...plantRooms]));

  container.innerHTML = `<div class="kanban-board">${columns
    .map((room) => {
      const items = state.plants.filter((p) => p.room === room);
      return `
        <div class="kanban-col glass" data-room="${escapeHtml(room)}">
          <div class="kanban-col-header">
            <span>🏠 ${escapeHtml(room)}</span>
            <span class="badge">${items.length}</span>
          </div>
          ${items
            .map(
              (p) => `
              <div class="kanban-item" draggable="true" data-id="${p.id}">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                  <button class="card-title-btn" data-action="open" data-id="${p.id}">${escapeHtml(p.name)}</button>
                  <span class="badge urgency-${escapeHtml(p.urgency_status)}">${formatUrgency(p)}</span>
                </div>
                <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.78rem; color:var(--text-muted);">
                  <span>💧 ${p.moisture_level}%</span>
                  <button class="btn btn-ghost" style="padding:4px 8px; font-size:0.76rem;" data-action="water" data-id="${p.id}">Полить</button>
                </div>
              </div>
            `
            )
            .join("")}
        </div>
      `;
    })
    .join("")}</div>`;

  bindCardEvents(container);

  container.querySelectorAll(".kanban-item").forEach((item) => {
    item.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", item.dataset.id);
    });
  });

  container.querySelectorAll(".kanban-col").forEach((col) => {
    col.addEventListener("dragover", (e) => {
      e.preventDefault();
      col.classList.add("drag-over");
    });
    col.addEventListener("dragleave", () => col.classList.remove("drag-over"));
    col.addEventListener("drop", async (e) => {
      e.preventDefault();
      col.classList.remove("drag-over");
      const plantId = Number(e.dataTransfer.getData("text/plain"));
      const targetRoom = col.dataset.room;
      const plant = state.plants.find((p) => p.id === plantId);
      if (!plant || plant.room === targetRoom) return;
      try {
        await api(`/api/plants/${plantId}`, {
          method: "PATCH",
          body: JSON.stringify({ room: targetRoom }),
        });
        showToast(`«${plant.name}» перенесено в «${targetRoom}»`);
        await loadData();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });
}

function renderTableView(container) {
  container.innerHTML = `
    <div class="table-wrap glass">
      <table>
        <thead>
          <tr>
            <th>Растение</th>
            <th>Комната</th>
            <th>Освещение</th>
            <th>Влажность</th>
            <th>График полива</th>
            <th>Действия</th>
          </tr>
        </thead>
        <tbody>
          ${state.plants
            .map(
              (p) => `
              <tr>
                <td>
                  <button class="card-title-btn" data-action="open" data-id="${p.id}">
                    ${p.favorite ? "★ " : ""}${escapeHtml(p.name)}
                  </button>
                  <div class="card-species">${escapeHtml(p.species)}</div>
                </td>
                <td>${escapeHtml(p.room)}</td>
                <td>${LIGHT_LABELS[p.sunlight] || escapeHtml(p.sunlight)}</td>
                <td>${p.moisture_level}%</td>
                <td><span class="badge urgency-${escapeHtml(p.urgency_status)}">${formatUrgency(p)}</span></td>
                <td style="display:flex; gap:6px;">
                  <button class="btn btn-primary" data-action="water" data-id="${p.id}">💧 Полить</button>
                  <button class="btn btn-ghost" data-action="open" data-id="${p.id}">Открыть</button>
                </td>
              </tr>
            `
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
  bindCardEvents(container);
}

function bindCardEvents(container) {
  container.querySelectorAll("[data-action='water']").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.id);
      const card = container.querySelector(`.plant-card[data-plant-id="${id}"]`);
      card?.classList.add("water-ripple");
      try {
        await api(`/api/plants/${id}/water`, {
          method: "POST",
          body: JSON.stringify({ note: "Быстрый полив с карточки", moisture_level: 85 }),
        });
        showToast("Растение полито 💧");
        await loadData();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });

  container.querySelectorAll("[data-action='fav']").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.id);
      const plant = state.plants.find((p) => p.id === id);
      if (!plant) return;
      try {
        await api(`/api/plants/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ favorite: !plant.favorite }),
        });
        await loadData();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });

  container.querySelectorAll("[data-action='moisture']").forEach((slider) => {
    const id = Number(slider.dataset.id);
    slider.addEventListener("input", () => {
      const label = el(`m-val-${id}`);
      if (label) label.textContent = `${slider.value}%`;
    });
    slider.addEventListener("change", async () => {
      try {
        await api(`/api/plants/${id}`, {
          method: "PATCH",
          body: JSON.stringify({ moisture_level: Number(slider.value) }),
        });
        showToast(`Влажность обновлена: ${slider.value}%`);
        await loadData();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });

  container.querySelectorAll("[data-action='open']").forEach((btn) => {
    btn.addEventListener("click", () => openDrawer(Number(btn.dataset.id)));
  });
}

async function openDrawer(plantId, resetConfirm = true) {
  try {
    const plant = await api(`/api/plants/${plantId}`);
    state.drawerPlantId = plant.id;
    if (resetConfirm) state.deleteConfirmId = null;

    el("drawerRoomBadge").textContent = `🏠 ${plant.room}`;
    el("drawerTitle").textContent = plant.name;
    el("drawerSpecies").textContent = plant.species || "Вид не указан";

    const healthMeta = HEALTH_LABELS[plant.health_status] || { label: plant.health_status };

    el("drawerBody").innerHTML = `
      <div class="drawer-section">
        <div class="badges-row">
          <span class="badge urgency-${escapeHtml(plant.urgency_status)}">⏱ ${formatUrgency(plant)}</span>
          <span class="badge">${LIGHT_LABELS[plant.sunlight] || escapeHtml(plant.sunlight)}</span>
          <span class="badge">💚 ${escapeHtml(healthMeta.label)}</span>
          <span class="badge">💧 ${plant.moisture_level}%</span>
        </div>
        <p style="margin:0; font-size:0.86rem;">${escapeHtml(plant.notes || "Нет заметок")}</p>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          <button id="drawerWaterBtn" class="btn btn-primary">💧 Полить сейчас</button>
          <button id="drawerEditBtn" class="btn btn-ghost">✏ Редактировать</button>
          <button id="drawerDeleteBtn" class="btn btn-danger">
            ${state.deleteConfirmId === plant.id ? "Подтвердить удаление?" : "🗑 Удалить"}
          </button>
        </div>
      </div>

      <form id="careLogForm" class="drawer-section">
        <h3 style="margin:0; font-size:0.95rem;">Добавить событие ухода</h3>
        <div style="display:grid; grid-template-columns:1fr 1fr; gap:8px;">
          <select id="logTypeInput">
            <option value="water">💧 Полив</option>
            <option value="mist">🌫 Опрыскивание</option>
            <option value="fertilize">🧪 Подкормка</option>
            <option value="repot">🪴 Пересадка</option>
            <option value="prune">✂ Обрезка</option>
            <option value="note">📝 Заметка</option>
          </select>
          <input id="logMoistureInput" type="number" min="0" max="100" placeholder="Влажность % (опц.)" />
        </div>
        <input id="logNoteInput" type="text" maxlength="500" placeholder="Комментарий по уходу..." />
        <button type="submit" class="btn btn-primary">Записать в журнал</button>
      </form>

      <div class="drawer-section">
        <h3 style="margin:0; font-size:0.95rem;">История ухода (${plant.care_logs.length})</h3>
        <div class="timeline">
          ${plant.care_logs
            .map(
              (log) => `
              <div class="timeline-item">
                <div class="timeline-meta">
                  <strong>${ACTION_LABELS[log.action_type] || escapeHtml(log.action_type)}</strong>
                  <span>${formatDateTime(log.performed_at)}</span>
                </div>
                <div>${escapeHtml(log.note || "Без комментария")}${log.moisture_after !== null ? ` · Влажность: ${log.moisture_after}%` : ""}</div>
              </div>
            `
            )
            .join("")}
        </div>
      </div>
    `;

    el("detailDrawer").classList.remove("hidden");

    el("drawerWaterBtn").addEventListener("click", async () => {
      await api(`/api/plants/${plant.id}/water`, { method: "POST", body: JSON.stringify({}) });
      showToast("Полив записан в журнал 💧");
      await loadData();
    });

    el("drawerEditBtn").addEventListener("click", () => openPlantModal(plant));

    el("drawerDeleteBtn").addEventListener("click", async () => {
      if (state.deleteConfirmId !== plant.id) {
        state.deleteConfirmId = plant.id;
        await openDrawer(plant.id, false);
        return;
      }
      await api(`/api/plants/${plant.id}`, { method: "DELETE" });
      showToast(`Карточка «${plant.name}» удалена`);
      closeDrawer();
      await loadData();
    });

    el("careLogForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const moistureRaw = el("logMoistureInput").value.trim();
      const payload = {
        action_type: el("logTypeInput").value,
        note: el("logNoteInput").value.trim(),
        moisture_after: moistureRaw === "" ? null : Number(moistureRaw),
      };
      try {
        await api(`/api/plants/${plant.id}/care-logs`, {
          method: "POST",
          body: JSON.stringify(payload),
        });
        showToast("Событие добавлено в журнал");
        await loadData();
      } catch (err) {
        showToast(err.message, true);
      }
    });
  } catch (err) {
    showToast(err.message, true);
  }
}

function closeDrawer() {
  state.drawerPlantId = null;
  state.deleteConfirmId = null;
  el("detailDrawer").classList.add("hidden");
}

function openPlantModal(plant = null, prefill = null) {
  el("formError").classList.add("hidden");
  el("plantIdInput").value = plant ? plant.id : "";
  el("plantModalTitle").textContent = plant ? `Редактирование: ${plant.name}` : "Новое растение";
  el("nameInput").value = plant?.name || "";
  el("speciesInput").value = plant?.species || "";
  el("roomInput").value = plant?.room || "Гостиная";
  el("sunlightInput").value = plant?.sunlight || prefill?.sunlight || "bright_indirect";
  el("intervalInput").value = plant?.watering_interval_days || prefill?.interval || 7;
  const m = plant?.moisture_level ?? prefill?.moisture ?? 65;
  el("moistureInput").value = m;
  el("moistureInputValue").textContent = m;
  el("healthInput").value = plant?.health_status || "good";
  el("colorTagInput").value = plant?.color_tag || "emerald";
  el("notesInput").value = plant?.notes || prefill?.notes || "";
  el("favoriteInput").checked = Boolean(plant?.favorite);
  el("plantModal").classList.remove("hidden");
  el("nameInput").focus();
}

function closeModal(id) {
  el(id).classList.add("hidden");
}

async function seedDemo() {
  try {
    const res = await api("/api/demo/seed", { method: "POST" });
    showToast(`Добавлено ${res.seeded_count} демо-растений 🌱`);
    await loadData();
  } catch (err) {
    showToast(err.message, true);
  }
}

function initTheme() {
  const saved = localStorage.getItem("plantpulse_theme") || "dark";
  document.documentElement.setAttribute("data-theme", saved);
  el("themeToggleBtn").textContent = saved === "dark" ? "☀" : "🌙";
}

function bindGlobalEvents() {
  el("addPlantBtn").addEventListener("click", () => openPlantModal());
  el("seedDemoBtn").addEventListener("click", seedDemo);
  el("advisorOpenBtn").addEventListener("click", () => el("advisorModal").classList.remove("hidden"));
  el("closeDrawerBtn").addEventListener("click", closeDrawer);
  el("drawerBackdrop").addEventListener("click", closeDrawer);

  document.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.close));
  });

  el("moistureInput").addEventListener("input", () => {
    el("moistureInputValue").textContent = el("moistureInput").value;
  });

  el("plantForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = el("plantIdInput").value;
    const payload = {
      name: el("nameInput").value,
      species: el("speciesInput").value,
      room: el("roomInput").value,
      sunlight: el("sunlightInput").value,
      watering_interval_days: Number(el("intervalInput").value),
      moisture_level: Number(el("moistureInput").value),
      health_status: el("healthInput").value,
      color_tag: el("colorTagInput").value,
      notes: el("notesInput").value,
      favorite: el("favoriteInput").checked,
    };
    try {
      if (id) {
        await api(`/api/plants/${id}`, { method: "PATCH", body: JSON.stringify(payload) });
        showToast("Изменения сохранены");
      } else {
        await api("/api/plants", { method: "POST", body: JSON.stringify(payload) });
        showToast("Растение добавлено 🌱");
      }
      closeModal("plantModal");
      await loadData();
    } catch (err) {
      el("formError").textContent = err.message;
      el("formError").classList.remove("hidden");
    }
  });

  el("waterOverdueBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/plants/water-overdue", { method: "POST" });
      showToast(`Полито растений: ${res.watered_count} 💧`);
      await loadData();
    } catch (err) {
      showToast(err.message, true);
    }
  });

  el("advisorForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/advisor", {
        method: "POST",
        body: JSON.stringify({
          plant_type: el("advType").value,
          sunlight: el("advLight").value,
          season: el("advSeason").value,
          pot_material: el("advPot").value,
        }),
      });
      const box = el("advisorResult");
      box.classList.remove("hidden");
      box.innerHTML = `
        <strong>Рекомендуемый интервал: раз в ${res.recommended_interval_days} дн.</strong>
        <p style="margin:6px 0;">Целевая влажность: ~${res.target_moisture}%</p>
        <ul style="margin:6px 0 12px; padding-left:18px;">
          ${res.tips.map((t) => `<li>${escapeHtml(t)}</li>`).join("")}
        </ul>
        <button id="applyAdvisorBtn" class="btn btn-primary" type="button">Создать растение с этим режимом</button>
      `;
      el("applyAdvisorBtn").addEventListener("click", () => {
        closeModal("advisorModal");
        openPlantModal(null, {
          interval: res.recommended_interval_days,
          moisture: res.target_moisture,
          sunlight: res.suggested_sunlight,
          notes: res.tips[0],
        });
      });
    } catch (err) {
      showToast(err.message, true);
    }
  });

  el("exportBtn").addEventListener("click", async () => {
    try {
      const data = await api("/api/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `plantpulse-export-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      showToast(`Экспортировано записей: ${data.count}`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  el("importFileInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text());
      const plants = Array.isArray(parsed) ? parsed : parsed.plants;
      const res = await api("/api/import", {
        method: "POST",
        body: JSON.stringify({ plants }),
      });
      showToast(`Импортировано растений: ${res.imported_count}`);
      await loadData();
    } catch (err) {
      showToast(`Ошибка импорта: ${err.message}`, true);
    } finally {
      e.target.value = "";
    }
  });

  el("themeToggleBtn").addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme");
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("plantpulse_theme", next);
    el("themeToggleBtn").textContent = next === "dark" ? "☀" : "🌙";
  });

  let searchTimer = null;
  el("searchInput").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(loadData, 200);
  });

  ["urgencyFilter", "sunlightFilter", "healthFilter", "sortSelect"].forEach((id) => {
    el(id).addEventListener("change", loadData);
  });

  el("favOnlyBtn").addEventListener("click", () => {
    state.favoriteOnly = !state.favoriteOnly;
    el("favOnlyBtn").classList.toggle("active", state.favoriteOnly);
    el("favOnlyBtn").setAttribute("aria-pressed", String(state.favoriteOnly));
    loadData();
  });

  document.querySelectorAll(".view-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".view-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.view = btn.dataset.view;
      renderPlants();
    });
  });

  document.addEventListener("keydown", (e) => {
    const tag = document.activeElement?.tagName;
    const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    if (e.key === "Escape") {
      closeModal("plantModal");
      closeModal("advisorModal");
      closeDrawer();
    } else if (!typing && (e.key === "n" || e.key === "N" || e.key === "т" || e.key === "Т")) {
      e.preventDefault();
      openPlantModal();
    } else if (!typing && e.key === "/") {
      e.preventDefault();
      el("searchInput").focus();
    }
  });
}

initTheme();
bindGlobalEvents();
checkHealth();
loadData();
