from __future__ import annotations

import math
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import paho.mqtt.client as mqtt
from flask import Flask, jsonify, render_template, request

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "voyager_dashboard.db"

VOYAGER_UNITS = {
    "dhtTemp": "C",
    "dhtHr": "%",
    "apogRad": "W/m2",
    "bmpPres": "hPa",
    "bmpTemp": "C",
    "pvI1": "A",
    "pvI2": "A",
    "hall": "%",
}

WATCHED_VARIABLES = ["apogRad", "dhtTemp", "dhtHr", "bmpPres"]
WATCHED_STATUS_VARIABLES = ["voltBMS", "ampBMS"]
CONFIG_BASE_TOPIC = "/CONFIG"
APN_OPTIONS = [
    "MOVISTAR_CL",
    "ENTEL_CL",
    "CLARO_CL",
    "WOM_CL",
    "ALAI_CL",
    "SIMYO_ES",
    "MOVISTAR_ES",
    "VODAFONE_ES",
    "YOIGO_ES",
    "O2_ES",
]
CONFIG_PARAM_DEFS: dict[str, dict[str, Any]] = {
    "time2Sample": {"type": "int", "min": 60, "max": 3600, "step": 60},
    "nsample2Send": {"type": "int", "min": 1, "max": 60, "step": 1},
    "nsend2getIcc": {"type": "int", "min": 1, "max": 60, "step": 1},
    "hIni": {"type": "int", "min": 0, "max": 23, "step": 1},
    "hEnd": {"type": "int", "min": 0, "max": 23, "step": 1},
    "flagVerbosity": {"type": "int", "min": 0, "max": 1, "step": 1},
    "flagEnLogData": {"type": "int", "min": 0, "max": 1, "step": 1},
    "flagEnLogDbg": {"type": "int", "min": 0, "max": 1, "step": 1},
    "flagApnSelect": {"type": "select", "options": APN_OPTIONS},
    "flagReadFile": {"type": "int", "min": 0, "max": 1, "step": 1},
    "flagEnGprs": {"type": "int", "min": 0, "max": 1, "step": 1},
    "flagEnWifi": {"type": "int", "min": 0, "max": 1, "step": 1},
    "flagEnEth": {"type": "int", "min": 0, "max": 1, "step": 1},
    "flagFname2read": {"type": "string"},
    "wifiSSID": {"type": "string"},
    "wifiPass": {"type": "string"},
    "gpsLon": {"type": "float", "min": -180, "max": 180, "step": 0.000001},
    "gpsLat": {"type": "float", "min": -90, "max": 90, "step": 0.000001},
    "timePreOnSIM": {"type": "int", "min": 0, "max": 600, "step": 1},
    "flagEnIcc": {"type": "int", "min": 0, "max": 1, "step": 1},
    "radMin": {"type": "float", "min": -100, "max": 100, "step": 0.000001},
    "unixtime": {"type": "int", "min": 0, "max": 4294967295, "step": 1},
}
CONFIG_PARAM_ORDER = list(CONFIG_PARAM_DEFS.keys())
CONFIG_PARAM_DEFAULTS: dict[str, str] = {
    "time2Sample": "60",
    "nsample2Send": "1",
    "nsend2getIcc": "10",
    "hIni": "0",
    "hEnd": "23",
    "flagVerbosity": "1",
    "flagEnLogData": "1",
    "flagEnLogDbg": "0",
    "flagApnSelect": "",
    "flagReadFile": "0",
    "flagEnGprs": "0",
    "flagEnWifi": "1",
    "flagEnEth": "0",
    "flagFname2read": "",
    "wifiSSID": "WALDHAUS",
    "wifiPass": "554433221c",
    "gpsLon": "0.0",
    "gpsLat": "0.0",
    "timePreOnSIM": "30",
    "flagEnIcc": "0",
    "radMin": "2.5",
    "unixtime": "0",
}

DEFAULT_SETTINGS = {
    "mqtt_host": "voyager.cloud.shiftr.io",
    "mqtt_port": "1883",
    "mqtt_username": "voyager",
    "mqtt_password": "v0y4g3r769813",
    "mqtt_user_id": "",
    "mqtt_data_base_topic": "/DATA",
    "mqtt_config_base_topic": "/CONFIG",
    "mqtt_topic_pattern": "",
    "ui_background": "#0b1220",
    "ui_surface": "#111a2e",
    "ui_accent": "#22d3ee",
    "ui_refresh_seconds": "300",
    "ui_chart_hours": "24",
}


class Database:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS measurements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    user_id TEXT,
                    category TEXT,
                    variable TEXT NOT NULL,
                    value REAL NOT NULL,
                    unit TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS config_state (
                    user_id TEXT NOT NULL,
                    param TEXT NOT NULL,
                    value_text TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    PRIMARY KEY(user_id, param)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS status_measurements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    variable TEXT NOT NULL,
                    value_text TEXT NOT NULL,
                    value_num REAL,
                    topic TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS status_state (
                    user_id TEXT NOT NULL,
                    variable TEXT NOT NULL,
                    value_text TEXT NOT NULL,
                    value_num REAL,
                    topic TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    PRIMARY KEY(user_id, variable)
                )
                """
            )
            conn.commit()

        for key, value in DEFAULT_SETTINGS.items():
            if self.get_setting(key) is None:
                self.set_setting(key, value)

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, str(value)),
                )
                conn.commit()

    def get_setting(self, key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else None

    def get_settings(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {row["key"]: row["value"] for row in rows}

    def upsert_config_param(
        self,
        ts: str,
        user_id: str,
        param: str,
        value_text: str,
        topic: str,
    ) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO config_state(user_id, param, value_text, topic, ts)
                    VALUES(?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, param)
                    DO UPDATE SET
                        value_text = excluded.value_text,
                        topic = excluded.topic,
                        ts = excluded.ts
                    """,
                    (user_id, param, value_text, topic, ts),
                )
                conn.commit()

    def get_config_params(self, user_id: str) -> dict[str, dict[str, str]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT param, value_text, topic, ts
                FROM config_state
                WHERE user_id = ?
                """,
                (user_id,),
            ).fetchall()
        return {
            row["param"]: {
                "value": row["value_text"],
                "topic": row["topic"],
                "updated_at": row["ts"],
            }
            for row in rows
        }

    def insert_status_measurement(
        self,
        ts: str,
        user_id: str,
        variable: str,
        value_text: str,
        value_num: float | None,
        topic: str,
    ) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO status_measurements(ts, user_id, variable, value_text, value_num, topic)
                    VALUES(?, ?, ?, ?, ?, ?)
                    """,
                    (ts, user_id, variable, value_text, value_num, topic),
                )
                conn.execute(
                    """
                    INSERT INTO status_state(user_id, variable, value_text, value_num, topic, ts)
                    VALUES(?, ?, ?, ?, ?, ?)
                    ON CONFLICT(user_id, variable)
                    DO UPDATE SET
                        value_text = excluded.value_text,
                        value_num = excluded.value_num,
                        topic = excluded.topic,
                        ts = excluded.ts
                    """,
                    (user_id, variable, value_text, value_num, topic, ts),
                )
                conn.execute(
                    "DELETE FROM status_measurements WHERE id IN "
                    "(SELECT id FROM status_measurements ORDER BY id DESC LIMIT -1 OFFSET 250000)"
                )
                conn.commit()

    def insert_measurement(
        self,
        ts: str,
        topic: str,
        user_id: str,
        category: str,
        variable: str,
        value: float,
        unit: str,
    ) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO measurements(ts, topic, user_id, category, variable, value, unit)
                    VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (ts, topic, user_id, category, variable, value, unit),
                )
                conn.execute(
                    "DELETE FROM measurements WHERE id IN "
                    "(SELECT id FROM measurements ORDER BY id DESC LIMIT -1 OFFSET 250000)"
                )
                conn.commit()

    def get_latest_values(
        self,
        variables: list[str],
        user_id: str | None = None,
    ) -> dict[str, dict[str, Any] | None]:
        latest: dict[str, dict[str, Any] | None] = {}
        with self._connect() as conn:
            for var in variables:
                if user_id:
                    row = conn.execute(
                        """
                        SELECT variable, value, unit, ts, topic
                        FROM measurements
                        WHERE variable = ? AND user_id = ?
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (var, user_id),
                    ).fetchone()
                else:
                    row = conn.execute(
                        """
                        SELECT variable, value, unit, ts, topic
                        FROM measurements
                        WHERE variable = ?
                        ORDER BY id DESC
                        LIMIT 1
                        """,
                        (var,),
                    ).fetchone()
                if row:
                    latest[var] = {
                        "value": row["value"],
                        "unit": row["unit"],
                        "timestamp": row["ts"],
                        "topic": row["topic"],
                    }
                else:
                    latest[var] = None
        return latest

    def get_series(self, variable: str, hours: int, user_id: str | None = None) -> list[dict[str, Any]]:
        t_from = datetime.now(timezone.utc) - timedelta(hours=hours)
        with self._connect() as conn:
            if user_id:
                rows = conn.execute(
                    """
                    SELECT ts, value
                    FROM measurements
                    WHERE variable = ? AND ts >= ? AND user_id = ?
                    ORDER BY id ASC
                    """,
                    (variable, t_from.isoformat(), user_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT ts, value
                    FROM measurements
                    WHERE variable = ? AND ts >= ?
                    ORDER BY id ASC
                    """,
                    (variable, t_from.isoformat()),
                ).fetchall()
        return [{"ts": row["ts"], "value": row["value"]} for row in rows]

    def get_status_series(
        self,
        variables: list[str],
        hours: int,
        user_id: str | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        t_from = datetime.now(timezone.utc) - timedelta(hours=hours)
        output: dict[str, list[dict[str, Any]]] = {v: [] for v in variables}
        with self._connect() as conn:
            if user_id:
                rows = conn.execute(
                    """
                    SELECT ts, variable, value_num
                    FROM status_measurements
                    WHERE ts >= ? AND user_id = ? AND value_num IS NOT NULL
                      AND variable IN (?, ?)
                    ORDER BY id ASC
                    """,
                    (t_from.isoformat(), user_id, variables[0], variables[1]),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT ts, variable, value_num
                    FROM status_measurements
                    WHERE ts >= ? AND value_num IS NOT NULL
                      AND variable IN (?, ?)
                    ORDER BY id ASC
                    """,
                    (t_from.isoformat(), variables[0], variables[1]),
                ).fetchall()
        for row in rows:
            output[row["variable"]].append({"ts": row["ts"], "value": row["value_num"]})
        return output


@dataclass
class MqttState:
    connected: bool = False
    last_message_at: str | None = None
    subscriptions: list[str] | None = None
    device_active: bool = False
    active_user_id: str | None = None
    last_flag_active_at: str | None = None
    configured_user_id: str | None = None


class MqttIngestor:
    def __init__(self, db: Database):
        self.db = db
        self.client: mqtt.Client | None = None
        self.state = MqttState(connected=False, last_message_at=None, subscriptions=[])
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._cycle_latest: dict[str, dict[str, Any]] = {}

    def _build_subscriptions(self, settings: dict[str, str]) -> list[str]:
        def add_topic_variants(target: set[str], topic: str) -> None:
            if not topic:
                return
            normalized = topic if topic.startswith("/") else f"/{topic}"
            target.add(normalized)
            target.add(normalized.lstrip("/"))

        user_id = settings.get("mqtt_user_id", "").strip()
        data_base = settings.get("mqtt_data_base_topic", "/DATA").strip() or "/DATA"
        if not data_base.startswith("/"):
            data_base = f"/{data_base}"
        config_base = settings.get("mqtt_config_base_topic", CONFIG_BASE_TOPIC).strip() or CONFIG_BASE_TOPIC
        if not config_base.startswith("/"):
            config_base = f"/{config_base}"
        status_base = "/STATUS"

        custom = settings.get("mqtt_topic_pattern", "").strip()
        topics: set[str] = set()
        if custom:
            add_topic_variants(topics, custom)
        else:
            if user_id:
                add_topic_variants(topics, f"/{user_id}{data_base}/+")
                add_topic_variants(topics, f"/{user_id}{config_base}/+")
                add_topic_variants(topics, f"/{user_id}{status_base}/+")
            add_topic_variants(topics, f"/+{data_base}/+")
            add_topic_variants(topics, f"/+{config_base}/+")
            add_topic_variants(topics, f"/+{status_base}/+")

        return sorted(topics)

    def start(self) -> None:
        with self._lock:
            settings = self.db.get_settings()
            host = settings.get("mqtt_host", "").strip()
            port = int(settings.get("mqtt_port", "1883"))
            username = settings.get("mqtt_username", "").strip()
            password = settings.get("mqtt_password", "")
            user_id = settings.get("mqtt_user_id", "").strip()
            subscriptions = self._build_subscriptions(settings)

            if self.client:
                try:
                    self.client.loop_stop()
                    self.client.disconnect()
                except Exception:
                    pass

            self.client = mqtt.Client(client_id="voyager-dashboard")
            self.client.on_connect = self._on_connect
            self.client.on_disconnect = self._on_disconnect
            self.client.on_message = self._on_message

            if username:
                self.client.username_pw_set(username=username, password=password)

            self.state.subscriptions = subscriptions
            self.state.configured_user_id = user_id or None

            if not host:
                return

            try:
                self.client.connect_async(host, port, 60)
                self.client.loop_start()
            except Exception:
                self.state.connected = False

    def restart(self) -> None:
        self.start()

    def _on_connect(
        self,
        client: mqtt.Client,
        _userdata: Any,
        _flags: Any,
        rc: int,
        *_extra: Any,
    ) -> None:
        self.state.connected = rc == 0
        if rc == 0:
            for topic in self.state.subscriptions or []:
                client.subscribe(topic)

    def _on_disconnect(self, _client: mqtt.Client, _userdata: Any, *_extra: Any) -> None:
        self.state.connected = False

    def _on_message(self, _client: mqtt.Client, _userdata: Any, msg: mqtt.MQTTMessage) -> None:
        payload_raw = msg.payload.decode("utf-8", errors="ignore").strip()

        topic = msg.topic
        tokens = topic.strip("/").split("/")
        if len(tokens) < 3:
            return

        user_id = tokens[0]
        category = tokens[-2]
        variable = tokens[-1]
        unit = VOYAGER_UNITS.get(variable, "")

        now_utc = datetime.now(timezone.utc).isoformat()
        configured_user_id = self.state.configured_user_id
        matches_configured_user = (not configured_user_id) or (configured_user_id == user_id)
        if not matches_configured_user:
            return

        if category == "CONFIG":
            self.db.upsert_config_param(
                ts=now_utc,
                user_id=user_id,
                param=variable,
                value_text=payload_raw,
                topic=topic,
            )
            with self._state_lock:
                self.state.last_message_at = now_utc
            return

        status_num: float | None = None
        if category == "STATUS":
            try:
                parsed = float(payload_raw)
                if math.isfinite(parsed):
                    status_num = parsed
            except ValueError:
                status_num = None

            self.db.insert_status_measurement(
                ts=now_utc,
                user_id=user_id,
                variable=variable,
                value_text=payload_raw,
                value_num=status_num,
                topic=topic,
            )
            if variable == "flagActive":
                flag_val = int(status_num) if status_num is not None else 0
                with self._state_lock:
                    self.state.device_active = flag_val == 1
                    self.state.active_user_id = user_id
                    if self.state.device_active:
                        self.state.last_flag_active_at = now_utc
                        self._cycle_latest = {}

        try:
            value = float(payload_raw)
        except ValueError:
            with self._state_lock:
                self.state.last_message_at = now_utc
            return
        if not math.isfinite(value):
            with self._state_lock:
                self.state.last_message_at = now_utc
            return

        self.db.insert_measurement(
            ts=now_utc,
            topic=topic,
            user_id=user_id,
            category=category,
            variable=variable,
            value=value,
            unit=unit,
        )
        with self._state_lock:
            if (
                category == "DATA"
                and self.state.device_active
                and self.state.active_user_id == user_id
            ):
                self._cycle_latest[variable] = {
                    "value": value,
                    "unit": unit,
                    "timestamp": now_utc,
                    "topic": topic,
                }
            self.state.last_message_at = now_utc

    def get_cycle_latest(self, variables: list[str]) -> dict[str, dict[str, Any] | None]:
        with self._state_lock:
            return {var: self._cycle_latest.get(var) for var in variables}

    def can_publish_config_for_user(self, user_id: str) -> tuple[bool, str]:
        if not user_id:
            return False, "Define mqtt_user_id para publicar CONFIG."
        if self.client is None:
            return False, "Cliente MQTT no inicializado."
        with self._state_lock:
            if not self.state.connected:
                return False, "Broker MQTT desconectado."
            if not self.state.device_active or self.state.active_user_id != user_id:
                return False, "Solo se puede publicar cuando flagActive=1 para ese UserID."
        return True, ""

    def publish_config_updates(
        self,
        user_id: str,
        config_base_topic: str,
        updates: dict[str, str],
    ) -> tuple[bool, str]:
        ok, reason = self.can_publish_config_for_user(user_id)
        if not ok:
            return False, reason

        config_base = config_base_topic.strip() or CONFIG_BASE_TOPIC
        if not config_base.startswith("/"):
            config_base = f"/{config_base}"
        config_base_no_slash = config_base.lstrip("/")

        now_utc = datetime.now(timezone.utc).isoformat()
        with self._lock:
            if self.client is None:
                return False, "Cliente MQTT no disponible."
            for param, value in updates.items():
                topic = f"{user_id}/{config_base_no_slash}/{param}"
                info = self.client.publish(topic, str(value))
                if info.rc != mqtt.MQTT_ERR_SUCCESS:
                    return False, f"No se pudo publicar {param} (rc={info.rc})."
                self.db.upsert_config_param(
                    ts=now_utc,
                    user_id=user_id,
                    param=param,
                    value_text=str(value),
                    topic=topic,
                )
        return True, f"Se publicaron {len(updates)} parametros CONFIG."

    def publish_unixtime_now(
        self,
        user_id: str,
        config_base_topic: str,
    ) -> tuple[bool, str, int | None]:
        now_unix = int(datetime.now(timezone.utc).timestamp())
        ok, msg = self.publish_config_updates(
            user_id=user_id,
            config_base_topic=config_base_topic,
            updates={"unixtime": str(now_unix)},
        )
        return ok, msg, (now_unix if ok else None)


app = Flask(__name__)
db = Database(DB_PATH)
mqtt_ingestor = MqttIngestor(db)
mqtt_ingestor.start()


@app.route("/")
def index() -> str:
    return render_template("index.html")


@app.route("/unixtime-tool")
def unixtime_tool() -> str:
    return render_template("unixtime_tool.html")


@app.get("/api/status")
def api_status():
    settings = db.get_settings()
    return jsonify(
        {
            "mqtt": {
                "connected": mqtt_ingestor.state.connected,
                "last_message_at": mqtt_ingestor.state.last_message_at,
                "subscriptions": mqtt_ingestor.state.subscriptions,
            },
            "device": {
                "active": mqtt_ingestor.state.device_active,
                "active_user_id": mqtt_ingestor.state.active_user_id,
                "last_flag_active_at": mqtt_ingestor.state.last_flag_active_at,
            },
            "settings": settings,
            "watched_variables": WATCHED_VARIABLES,
        }
    )


@app.get("/api/latest")
def api_latest():
    configured_user_id = db.get_setting("mqtt_user_id")
    user_id = configured_user_id.strip() if configured_user_id else None
    latest = db.get_latest_values(WATCHED_VARIABLES, user_id=user_id)
    cycle_latest = mqtt_ingestor.get_cycle_latest(WATCHED_VARIABLES)
    return jsonify({"latest": latest, "cycle_latest": cycle_latest})


@app.get("/api/config/params")
def api_config_params():
    configured_user_id = (db.get_setting("mqtt_user_id") or "").strip()
    if not configured_user_id:
        return jsonify(
            {
                "user_id": "",
                "can_publish": False,
                "reason": "Define mqtt_user_id en Configuracion.",
                "params": [],
            }
        )

    stored = db.get_config_params(configured_user_id)
    has_broker_values = len(stored) > 0
    params: list[dict[str, Any]] = []
    for name in CONFIG_PARAM_ORDER:
        meta = CONFIG_PARAM_DEFS.get(name, {})
        state_item = stored.get(name, {})
        state_value = state_item.get("value")
        default_value = CONFIG_PARAM_DEFAULTS.get(name, "")
        params.append(
            {
                "name": name,
                "type": meta.get("type", "string"),
                "min": meta.get("min"),
                "max": meta.get("max"),
                "step": meta.get("step"),
                "options": meta.get("options"),
                "value": state_value if state_value is not None else default_value,
                "value_source": "broker" if state_value is not None else "default",
                "updated_at": state_item.get("updated_at"),
                "topic": state_item.get("topic"),
            }
        )
    for extra in sorted(k for k in stored.keys() if k not in CONFIG_PARAM_DEFS):
        state_item = stored[extra]
        params.append(
            {
                "name": extra,
                "type": "string",
                "min": None,
                "max": None,
                "step": None,
                "options": None,
                "value": state_item.get("value", ""),
                "updated_at": state_item.get("updated_at"),
                "topic": state_item.get("topic"),
            }
        )

    can_publish, reason = mqtt_ingestor.can_publish_config_for_user(configured_user_id)
    if not reason and not has_broker_values:
        reason = "Sin valores CONFIG recibidos aun; se muestran valores base por defecto."
    return jsonify(
        {
            "user_id": configured_user_id,
            "can_publish": can_publish,
            "reason": reason,
            "params": params,
        }
    )


@app.post("/api/config/params")
def api_publish_config_params():
    configured_user_id = (db.get_setting("mqtt_user_id") or "").strip()
    body = request.get_json(silent=True) or {}
    updates = body.get("updates", {})

    if not configured_user_id:
        return jsonify({"ok": False, "error": "Define mqtt_user_id en Configuracion."}), 400
    if not isinstance(updates, dict) or not updates:
        return jsonify({"ok": False, "error": "No se recibieron parametros para publicar."}), 400

    sanitized: dict[str, str] = {}
    allowed_names = set(CONFIG_PARAM_DEFS.keys())
    for key, value in updates.items():
        if key not in allowed_names:
            continue
        sanitized[key] = str(value).strip()

    if not sanitized:
        return jsonify({"ok": False, "error": "No hay parametros CONFIG validos para publicar."}), 400

    config_base_topic = db.get_setting("mqtt_config_base_topic") or CONFIG_BASE_TOPIC
    ok, message = mqtt_ingestor.publish_config_updates(configured_user_id, config_base_topic, sanitized)
    if not ok:
        return jsonify({"ok": False, "error": message}), 409
    return jsonify({"ok": True, "message": message})


@app.post("/api/config/sync-unixtime")
def api_sync_unixtime():
    configured_user_id = (db.get_setting("mqtt_user_id") or "").strip()
    if not configured_user_id:
        return jsonify({"ok": False, "error": "Define mqtt_user_id en Configuracion."}), 400

    config_base_topic = db.get_setting("mqtt_config_base_topic") or CONFIG_BASE_TOPIC
    ok, message, unix_sent = mqtt_ingestor.publish_unixtime_now(configured_user_id, config_base_topic)
    if not ok:
        return jsonify({"ok": False, "error": message}), 409
    return jsonify(
        {
            "ok": True,
            "message": message,
            "unixtime_sent": unix_sent,
            "sent_at_utc": datetime.now(timezone.utc).isoformat(),
        }
    )


@app.get("/api/time/compare")
def api_time_compare():
    configured_user_id = (db.get_setting("mqtt_user_id") or "").strip()
    if not configured_user_id:
        return jsonify(
            {
                "ok": False,
                "error": "Define mqtt_user_id en Configuracion.",
                "configured_user_id": "",
            }
        )

    params = db.get_config_params(configured_user_id)
    unixtime_raw = (params.get("unixtime") or {}).get("value")
    ntp_unix = int(datetime.now(timezone.utc).timestamp())

    if unixtime_raw is None or str(unixtime_raw).strip() == "":
        return jsonify(
            {
                "ok": True,
                "configured_user_id": configured_user_id,
                "has_unixtime": False,
                "ntp_unix": ntp_unix,
                "ntp_utc": datetime.now(timezone.utc).isoformat(),
                "delta_seconds": None,
                "status": "SIN_DATO",
                "source": "config_state",
            }
        )

    try:
        unixtime_val = int(float(str(unixtime_raw).strip()))
    except ValueError:
        return jsonify(
            {
                "ok": True,
                "configured_user_id": configured_user_id,
                "has_unixtime": False,
                "ntp_unix": ntp_unix,
                "ntp_utc": datetime.now(timezone.utc).isoformat(),
                "delta_seconds": None,
                "status": "INVALIDO",
                "source": "config_state",
            }
        )

    delta = unixtime_val - ntp_unix
    abs_delta = abs(delta)
    if abs_delta <= 5:
        status = "OK"
    elif abs_delta <= 60:
        status = "DESFASE_LEVE"
    else:
        status = "DESFASE_ALTO"

    return jsonify(
        {
            "ok": True,
            "configured_user_id": configured_user_id,
            "has_unixtime": True,
            "unixtime": unixtime_val,
            "unixtime_utc": datetime.fromtimestamp(unixtime_val, tz=timezone.utc).isoformat(),
            "ntp_unix": ntp_unix,
            "ntp_utc": datetime.now(timezone.utc).isoformat(),
            "delta_seconds": delta,
            "status": status,
            "source": "config_state",
        }
    )


@app.get("/api/series")
def api_series():
    try:
        hours = int(request.args.get("hours", db.get_setting("ui_chart_hours") or "24"))
    except ValueError:
        hours = 24

    hours = max(1, min(hours, 168))
    configured_user_id = db.get_setting("mqtt_user_id")
    user_id = configured_user_id.strip() if configured_user_id else None
    payload = {var: db.get_series(var, hours, user_id=user_id) for var in WATCHED_VARIABLES}
    return jsonify({"hours": hours, "series": payload})


@app.get("/api/status/series")
def api_status_series():
    try:
        hours = int(request.args.get("hours", db.get_setting("ui_chart_hours") or "24"))
    except ValueError:
        hours = 24

    hours = max(1, min(hours, 168))
    configured_user_id = db.get_setting("mqtt_user_id")
    user_id = configured_user_id.strip() if configured_user_id else None
    payload = db.get_status_series(WATCHED_STATUS_VARIABLES, hours, user_id=user_id)
    return jsonify({"hours": hours, "series": payload})


@app.post("/api/settings")
def api_settings():
    body = request.get_json(silent=True) or {}

    keys = [
        "mqtt_host",
        "mqtt_port",
        "mqtt_username",
        "mqtt_password",
        "mqtt_user_id",
        "mqtt_data_base_topic",
        "mqtt_config_base_topic",
        "mqtt_topic_pattern",
        "ui_background",
        "ui_surface",
        "ui_accent",
        "ui_refresh_seconds",
        "ui_chart_hours",
    ]

    for key in keys:
        if key in body:
            db.set_setting(key, str(body[key]).strip())

    mqtt_ingestor.restart()
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
