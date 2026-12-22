import json
import os
import re
import sqlite3
from datetime import datetime

import settings_schema

DB_PATH = os.environ.get("DB_PATH", "/app/data/callbox.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_call_pin(pin: str) -> str:
    """Telefon-PIN als salt$hash (PBKDF2) speichern – die Engine prüft mit check_call_pin."""
    import hashlib
    import secrets
    salt = secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 50000).hex()
    return f"{salt}${digest}"


def now_local():
    return datetime.now().isoformat(timespec="seconds")


def _columns(conn, table):
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _add_column(conn, table, column, ddl):
    if column not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = get_conn()
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT UNIQUE NOT NULL,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS audio (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS matrix (
            user_id INTEGER NOT NULL,
            audio_id INTEGER NOT NULL,
            PRIMARY KEY (user_id, audio_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (audio_id) REFERENCES audio(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS call_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT NOT NULL,
            status TEXT NOT NULL,
            audio_played TEXT,
            call_time TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS modem_status (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            connected INTEGER DEFAULT 0,
            sim_status TEXT,
            network_status TEXT,
            network_status_code INTEGER,
            signal_raw INTEGER,
            signal_percent INTEGER,
            signal_quality TEXT,
            operator TEXT,
            gnss_fix INTEGER DEFAULT 0,
            gnss_lat REAL,
            gnss_lon REAL,
            gnss_alt REAL,
            gnss_satellites INTEGER,
            gnss_utc_time TEXT,
            gnss_speed REAL,
            last_updated TEXT
        );
        INSERT OR IGNORE INTO modem_status (id) VALUES (1);

        CREATE TABLE IF NOT EXISTS pin_request (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            pin TEXT,
            requested_at TEXT,
            processed INTEGER DEFAULT 0,
            result TEXT
        );

        -- Einstellungen aus der Web-Oberfläche (key -> JSON)
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        -- Zustand, den die Call-Engine meldet (Heartbeat, Audiogeräte, ...)
        CREATE TABLE IF NOT EXISTS engine_state (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TEXT
        );

        -- Audit: wer hat wann was getan (wird nicht über die Oberfläche gelöscht)
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            time TEXT NOT NULL,
            actor TEXT,
            action TEXT NOT NULL,
            detail TEXT,
            ip TEXT,
            source TEXT DEFAULT 'web'
        );

        -- Aufträge Web -> Call-Engine (Testwiedergabe, Stopp, ...)
        CREATE TABLE IF NOT EXISTS engine_commands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            payload TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            processed INTEGER DEFAULT 0,
            result TEXT
        );

        -- Zugangsdaten, die in der Web-Oberfläche geändert wurden
        CREATE TABLE IF NOT EXISTS admin (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            username TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            updated_at TEXT
        );
    """)

    # Migrationen für bestehende Datenbanken
    _add_column(conn, "users", "note", "TEXT")
    _add_column(conn, "users", "phone_normalized", "TEXT")
    _add_column(conn, "call_log", "user_name", "TEXT")
    _add_column(conn, "call_log", "user_id", "INTEGER")
    _add_column(conn, "users", "call_pin", "TEXT")  # Hash der Telefon-PIN (Steuercodes)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_call_log_time ON call_log(call_time)")

    # Fehlende Einstellungen anlegen (Startwert aus alter .env, sonst Default)
    existing = {r["key"] for r in conn.execute("SELECT key FROM settings")}
    for spec in settings_schema.SCHEMA:
        if spec["key"] not in existing:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?)",
                (spec["key"], json.dumps(settings_schema.env_default(spec, os.environ))),
            )
    conn.commit()

    cc = get_settings(conn)["country_code"]
    for row in conn.execute("SELECT id, phone FROM users WHERE phone_normalized IS NULL").fetchall():
        conn.execute("UPDATE users SET phone_normalized=? WHERE id=?",
                     (normalize_phone(row["phone"], cc), row["id"]))
    conn.commit()
    conn.close()


# ─── Rufnummern ──────────────────────────────────────────────────────────────

def normalize_phone(phone: str, country_code: str = "49") -> str:
    """
    Bringt eine Rufnummer in eine vergleichbare Form (+<Land><Nummer>).
    0170 123, +49 170 123, 0049-170-123 -> +49170123
    """
    if not phone:
        return ""
    p = re.sub(r"[^\d+]", "", phone.strip())
    if p.startswith("+"):
        return "+" + re.sub(r"\D", "", p)
    if p.startswith("00"):
        return "+" + p[2:]
    if p.startswith("0"):
        return f"+{country_code}{p[1:]}"
    return p


# ─── Einstellungen ───────────────────────────────────────────────────────────

def get_settings(conn=None):
    own = conn is None
    conn = conn or get_conn()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    if own:
        conn.close()
    values = {s["key"]: s["default"] for s in settings_schema.SCHEMA}
    for r in rows:
        if r["key"] in values:
            try:
                values[r["key"]] = json.loads(r["value"])
            except ValueError:
                pass
    return values


def save_settings(changes: dict):
    conn = get_conn()
    now = datetime.now().isoformat(timespec="seconds")
    for key, value in changes.items():
        conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, json.dumps(value), now),
        )
    if "country_code" in changes:
        for row in conn.execute("SELECT id, phone FROM users").fetchall():
            conn.execute("UPDATE users SET phone_normalized=? WHERE id=?",
                         (normalize_phone(row["phone"], changes["country_code"]), row["id"]))
    conn.commit()
    conn.close()


# ─── Engine-Zustand & Aufträge ───────────────────────────────────────────────

def get_engine_state():
    conn = get_conn()
    rows = conn.execute("SELECT key, value, updated_at FROM engine_state").fetchall()
    conn.close()
    out = {}
    for r in rows:
        try:
            out[r["key"]] = {"value": json.loads(r["value"]), "updated_at": r["updated_at"]}
        except (TypeError, ValueError):
            out[r["key"]] = {"value": r["value"], "updated_at": r["updated_at"]}
    return out


def queue_engine_command(cmd_type: str, payload: dict = None) -> int:
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO engine_commands (type, payload, created_at) VALUES (?,?,?)",
        (cmd_type, json.dumps(payload or {}), datetime.now().isoformat(timespec="seconds")),
    )
    # Alte, erledigte Aufträge aufräumen
    conn.execute("DELETE FROM engine_commands WHERE processed=1 AND id < ?", (cur.lastrowid - 50,))
    conn.commit()
    conn.close()
    return cur.lastrowid


def get_engine_command(cmd_id: int):
    conn = get_conn()
    row = conn.execute("SELECT * FROM engine_commands WHERE id=?", (cmd_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# ─── Admin-Zugang ────────────────────────────────────────────────────────────

def get_admin():
    conn = get_conn()
    row = conn.execute("SELECT username, password_hash FROM admin WHERE id=1").fetchone()
    conn.close()
    return dict(row) if row else None


def set_admin(username: str, password_hash: str):
    conn = get_conn()
    conn.execute(
        "INSERT INTO admin (id, username, password_hash, updated_at) VALUES (1,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET username=excluded.username, "
        "password_hash=excluded.password_hash, updated_at=excluded.updated_at",
        (username, password_hash, datetime.now().isoformat(timespec="seconds")),
    )
    conn.commit()
    conn.close()


# ─── Modem-Status ────────────────────────────────────────────────────────────

def get_modem_status():
    conn = get_conn()
    row = conn.execute("SELECT * FROM modem_status WHERE id=1").fetchone()
    conn.close()
    return dict(row) if row else None


# ─── PIN-Übergabe (Web -> Call-Engine) ───────────────────────────────────────

def request_pin_entry(pin: str):
    conn = get_conn()
    conn.execute("""
        INSERT INTO pin_request (id, pin, requested_at, processed, result)
        VALUES (1, ?, ?, 0, NULL)
        ON CONFLICT(id) DO UPDATE SET
            pin=excluded.pin,
            requested_at=excluded.requested_at,
            processed=0,
            result=NULL
    """, (pin, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def get_pin_request_result():
    conn = get_conn()
    row = conn.execute("SELECT processed, result FROM pin_request WHERE id=1").fetchone()
    conn.close()
    return dict(row) if row else None
