const watched = ["apogRad", "dhtTemp", "dhtHr", "bmpPres"];
const labels = {
  apogRad: "Radiacion Solar (W/m2)",
  dhtTemp: "Temperatura (C)",
  dhtHr: "Humedad Relativa (%)",
  bmpPres: "Presion Atmosferica (hPa)",
};

const chartColor = {
  apogRad: "#f59e0b",
  dhtTemp: "#ef4444",
  dhtHr: "#3b82f6",
  bmpPres: "#10b981",
};

const charts = {};
let bmsChart = null;
let chartTimer = null;
let liveTimer = null;
let currentChartRefreshSeconds = null;
let configParamSignature = "";

function setField(name, value) {
  const el = document.querySelector(`[name='${name}']`);
  if (el && value !== undefined && value !== null) {
    if (document.activeElement !== el) {
      el.value = value;
    }
  }
}

function toLocal(ts) {
  if (!ts) return "--";
  return new Date(ts).toLocaleString();
}

function setTheme(settings) {
  const root = document.documentElement;
  root.style.setProperty("--bg", settings.ui_background || "#0b1220");
  root.style.setProperty("--surface", settings.ui_surface || "#111a2e");
  root.style.setProperty("--accent", settings.ui_accent || "#22d3ee");
}

function buildChart(variable) {
  const ctx = document.getElementById(`chart-${variable}`);
  if (!ctx) return;

  charts[variable] = new Chart(ctx, {
    type: "line",
    data: {
      labels: [],
      datasets: [
        {
          label: labels[variable],
          data: [],
          borderColor: chartColor[variable],
          backgroundColor: `${chartColor[variable]}33`,
          pointRadius: 0,
          tension: 0.25,
          fill: true,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: {
          ticks: { color: "#9fb3d6", maxTicksLimit: 8 },
          grid: { color: "#2a3b58" },
        },
        y: {
          ticks: { color: "#9fb3d6" },
          grid: { color: "#2a3b58" },
        },
      },
      plugins: {
        legend: { labels: { color: "#d7e3ff" } },
      },
    },
  });
}

function buildBmsChart() {
  const ctx = document.getElementById("chart-bms-status");
  if (!ctx) return;

  bmsChart = new Chart(ctx, {
    type: "line",
    data: {
      labels: [],
      datasets: [
        {
          label: "voltBMS (V)",
          data: [],
          borderColor: "#14b8a6",
          backgroundColor: "#14b8a633",
          pointRadius: 0,
          tension: 0.25,
          fill: false,
          yAxisID: "y",
        },
        {
          label: "ampBMS (A)",
          data: [],
          borderColor: "#f97316",
          backgroundColor: "#f9731633",
          pointRadius: 0,
          tension: 0.25,
          fill: false,
          yAxisID: "y1",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: {
        x: {
          ticks: { color: "#9fb3d6", maxTicksLimit: 10 },
          grid: { color: "#2a3b58" },
        },
        y: {
          type: "linear",
          position: "left",
          ticks: { color: "#9fb3d6" },
          grid: { color: "#2a3b58" },
        },
        y1: {
          type: "linear",
          position: "right",
          ticks: { color: "#9fb3d6" },
          grid: { drawOnChartArea: false },
        },
      },
      plugins: {
        legend: { labels: { color: "#d7e3ff" } },
      },
    },
  });
}

function setConfigStatus(text) {
  const status = document.getElementById("config-status");
  if (status) status.textContent = text;
}

function renderConfigParams(params) {
  const grid = document.getElementById("config-params-grid");
  if (!grid) return;

  grid.innerHTML = "";
  params.forEach((param) => {
    const wrapper = document.createElement("label");
    wrapper.className = "config-param";
    wrapper.textContent = param.name;

    let field;
    if (param.type === "select" && Array.isArray(param.options)) {
      field = document.createElement("select");
      const emptyOption = document.createElement("option");
      emptyOption.value = "";
      emptyOption.textContent = "-- seleccionar --";
      field.appendChild(emptyOption);
      param.options.forEach((opt) => {
        const option = document.createElement("option");
        option.value = String(opt);
        option.textContent = String(opt);
        field.appendChild(option);
      });
    } else {
      field = document.createElement("input");
      if (param.type === "int" || param.type === "float") {
        field.type = "number";
        if (param.step !== null && param.step !== undefined) field.step = String(param.step);
        if (param.min !== null && param.min !== undefined) field.min = String(param.min);
        if (param.max !== null && param.max !== undefined) field.max = String(param.max);
      } else {
        field.type = "text";
      }
    }
    field.id = `config-${param.name}`;
    field.dataset.param = param.name;
    field.dataset.type = param.type || "string";
    field.value = param.value ?? "";
    wrapper.setAttribute("for", field.id);

    const meta = document.createElement("small");
    meta.id = `config-meta-${param.name}`;
    if (param.updated_at) {
      meta.textContent = `Actualizado: ${toLocal(param.updated_at)}`;
    } else if (param.value_source === "default") {
      meta.textContent = "Valor base por defecto";
    } else {
      meta.textContent = "Sin valor recibido desde broker";
    }

    wrapper.appendChild(field);
    wrapper.appendChild(meta);
    grid.appendChild(wrapper);
  });
}

function patchConfigParams(params) {
  params.forEach((param) => {
    const field = document.querySelector(`[data-param='${param.name}']`);
    if (!field) return;

    if (document.activeElement !== field) {
      field.value = param.value ?? "";
    }

    const meta = document.getElementById(`config-meta-${param.name}`);
    if (meta) {
      if (param.updated_at) {
        meta.textContent = `Actualizado: ${toLocal(param.updated_at)}`;
      } else if (param.value_source === "default") {
        meta.textContent = "Valor base por defecto";
      } else {
        meta.textContent = "Sin valor recibido desde broker";
      }
    }
  });
}

function getConfigUpdatesPayload() {
  const updates = {};
  const fields = document.querySelectorAll("#config-params-grid [data-param]");
  fields.forEach((field) => {
    updates[field.dataset.param] = field.value;
  });
  return updates;
}

async function loadStatusAndSettings() {
  const res = await fetch("/api/status");
  const data = await res.json();

  const dot = document.getElementById("mqtt-dot");
  const status = document.getElementById("mqtt-status");
  const last = document.getElementById("last-update");
  dot.className = `dot ${data.mqtt.connected ? "on" : "off"}`;
  const deviceState = data.device?.active ? "activo (flagActive=1)" : "inactivo";
  const activeUser = data.device?.active_user_id || "--";
  status.textContent = `MQTT: ${data.mqtt.connected ? "conectado" : "desconectado"} | Dispositivo: ${deviceState} | userId: ${activeUser}`;
  last.textContent = `Ultimo MQTT: ${toLocal(data.mqtt.last_message_at)} | Ultimo flagActive=1: ${toLocal(data.device?.last_flag_active_at)}`;

  const s = data.settings;
  Object.keys(s).forEach((key) => setField(key, s[key]));
  setTheme(s);

  const chartRefreshSec = Math.max(2, Number(s.ui_refresh_seconds || 300));
  if (currentChartRefreshSeconds !== chartRefreshSec) {
    currentChartRefreshSeconds = chartRefreshSec;
    if (chartTimer) clearInterval(chartTimer);
    chartTimer = setInterval(refreshCharts, currentChartRefreshSeconds * 1000);
    refreshCharts();
  }
}

async function loadLatest() {
  const res = await fetch("/api/latest");
  const data = await res.json();
  watched.forEach((v) => {
    const target = document.getElementById(v);
    const item = data.cycle_latest?.[v] || data.latest[v];
    target.textContent = item ? `${item.value.toFixed(2)} ${item.unit || ""}` : "--";
  });
}

async function loadSeries() {
  const hours = Number(document.querySelector("[name='ui_chart_hours']")?.value || 24);
  const res = await fetch(`/api/series?hours=${hours}`);
  const data = await res.json();

  watched.forEach((v) => {
    const rows = data.series[v] || [];
    const chart = charts[v];
    if (!chart) return;

    chart.data.labels = rows.map((r) => new Date(r.ts).toLocaleTimeString());
    chart.data.datasets[0].data = rows.map((r) => r.value);
    chart.update("none");
  });
}

async function loadStatusSeries() {
  if (!bmsChart) return;
  const hours = Number(document.querySelector("[name='ui_chart_hours']")?.value || 24);
  const res = await fetch(`/api/status/series?hours=${hours}`);
  const data = await res.json();

  const voltRows = data.series?.voltBMS || [];
  const ampRows = data.series?.ampBMS || [];
  const allRows = [...voltRows, ...ampRows].sort((a, b) => new Date(a.ts) - new Date(b.ts));
  const labels = [...new Set(allRows.map((r) => new Date(r.ts).toLocaleTimeString()))];
  const voltMap = new Map(voltRows.map((r) => [new Date(r.ts).toLocaleTimeString(), r.value]));
  const ampMap = new Map(ampRows.map((r) => [new Date(r.ts).toLocaleTimeString(), r.value]));

  bmsChart.data.labels = labels;
  bmsChart.data.datasets[0].data = labels.map((label) => (voltMap.has(label) ? voltMap.get(label) : null));
  bmsChart.data.datasets[1].data = labels.map((label) => (ampMap.has(label) ? ampMap.get(label) : null));
  bmsChart.update("none");
}

async function loadConfigParams() {
  const publishBtn = document.getElementById("config-publish-btn");

  try {
    const res = await fetch("/api/config/params");
    const data = await res.json();

    const signature = (data.params || []).map((p) => p.name).join("|");
    if (signature !== configParamSignature) {
      configParamSignature = signature;
      renderConfigParams(data.params || []);
    } else {
      patchConfigParams(data.params || []);
    }

    const reason = data.reason || "";
    const header = data.user_id
      ? `UserID CONFIG: ${data.user_id}`
      : "CONFIG sin UserID configurado";

    if (data.can_publish) {
      setConfigStatus(`${header} | listo para publicar (flagActive=1)`);
    } else {
      setConfigStatus(reason ? `${header} | ${reason}` : header);
    }

    if (publishBtn) {
      publishBtn.disabled = !(data.can_publish && (data.params || []).length > 0);
    }
  } catch (_err) {
    setConfigStatus("No fue posible cargar parametros CONFIG.");
    if (publishBtn) publishBtn.disabled = true;
  }
}

async function publishConfigParams() {
  const updates = getConfigUpdatesPayload();
  if (!Object.keys(updates).length) {
    setConfigStatus("No hay parametros CONFIG para publicar.");
    return;
  }

  const res = await fetch("/api/config/params", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ updates }),
  });
  const data = await res.json();

  if (res.ok && data.ok) {
    setConfigStatus(data.message || "Parametros CONFIG publicados en broker.");
    await loadConfigParams();
    return;
  }

  setConfigStatus(data.error || "No fue posible publicar parametros CONFIG.");
}

async function refreshData() {
  await Promise.all([loadStatusAndSettings(), loadLatest(), loadConfigParams()]);
}

async function refreshCharts() {
  await Promise.all([loadSeries(), loadStatusSeries()]);
}

async function saveSettings(evt) {
  evt.preventDefault();
  const fd = new FormData(evt.target);
  const payload = Object.fromEntries(fd.entries());

  const res = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (res.ok) {
    configParamSignature = "";
    await refreshData();
  }
}

function init() {
  watched.forEach(buildChart);
  buildBmsChart();

  const settingsForm = document.getElementById("settings-form");
  settingsForm.addEventListener("submit", saveSettings);

  const refreshBtn = document.getElementById("config-refresh-btn");
  if (refreshBtn) refreshBtn.addEventListener("click", loadConfigParams);

  const publishBtn = document.getElementById("config-publish-btn");
  if (publishBtn) publishBtn.addEventListener("click", publishConfigParams);

  refreshData();
  if (liveTimer) clearInterval(liveTimer);
  liveTimer = setInterval(refreshData, 5000);
}

init();
