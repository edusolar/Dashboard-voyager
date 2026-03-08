function toLocal(ts) {
  if (!ts) return "--";
  return new Date(ts).toLocaleString();
}

function setField(id, value) {
  const el = document.getElementById(id);
  if (el) el.value = value ?? "--";
}

function setSummary(text) {
  const el = document.getElementById("time-summary");
  if (el) el.textContent = text;
}

function setStatus(status, ok) {
  const text = document.getElementById("time-status");
  const dot = document.getElementById("time-dot");
  if (text) text.textContent = status;
  if (dot) dot.className = `dot ${ok ? "on" : "off"}`;
}

async function loadComparison() {
  try {
    const res = await fetch("/api/time/compare");
    const data = await res.json();

    if (!data.ok) {
      setStatus("Comparacion no disponible", false);
      setSummary(data.error || "No disponible");
      setField("field-userid", data.configured_user_id || "--");
      return;
    }

    setField("field-userid", data.configured_user_id || "--");
    setField("field-compare-status", data.status || "--");
    setField("field-unixtime", data.has_unixtime ? data.unixtime : "--");
    setField("field-unixtime-utc", data.has_unixtime ? toLocal(data.unixtime_utc) : "--");
    setField("field-ntp", data.ntp_unix);
    setField("field-ntp-utc", toLocal(data.ntp_utc));
    setField("field-delta", data.delta_seconds ?? "--");

    const isOk = data.status === "OK";
    setStatus(`Estado: ${data.status}`, isOk);

    if (data.has_unixtime) {
      setSummary(`Comparacion actual: delta ${data.delta_seconds}s (${data.status}).`);
    } else {
      setSummary(`No hay unixtime valido en CONFIG (${data.status}).`);
    }
  } catch (_err) {
    setStatus("Error al consultar comparacion", false);
    setSummary("No fue posible consultar /api/time/compare.");
  }
}

async function syncUnixtime() {
  const btn = document.getElementById("sync-unixtime-btn");
  if (btn) btn.disabled = true;

  try {
    const res = await fetch("/api/config/sync-unixtime", { method: "POST" });
    const data = await res.json();
    if (res.ok && data.ok) {
      setSummary(`Sincronizado: unixtime enviado ${data.unixtime_sent}.`);
      await loadComparison();
    } else {
      setSummary(data.error || "No se pudo sincronizar unixtime.");
      setStatus("Sincronizacion bloqueada", false);
    }
  } catch (_err) {
    setSummary("Error al ejecutar sincronizacion.");
    setStatus("Sincronizacion con error", false);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function init() {
  const refreshBtn = document.getElementById("refresh-compare-btn");
  if (refreshBtn) refreshBtn.addEventListener("click", loadComparison);

  const syncBtn = document.getElementById("sync-unixtime-btn");
  if (syncBtn) syncBtn.addEventListener("click", syncUnixtime);

  loadComparison();
  setInterval(loadComparison, 5000);
}

init();
