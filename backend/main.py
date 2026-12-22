import csv
import io
import os
import re
import shutil
import socket
import sqlite3
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel

import audit
import report
import db as database
import settings_schema
from auth import create_token, hash_password, require_auth, uses_default_password, verify_login

VERSION = "3.0"
AUDIO_PATH = os.environ.get("AUDIO_PATH", "/app/audio")
AUDIO_EXTS = (".mp3", ".wav", ".ogg")
MAX_UPLOAD_MB = 50
ENGINE_TIMEOUT_SEC = 30
ACCESS_MODE = os.environ.get("ACCESS_MODE", "network")

app = FastAPI(title="Callbox API", version=VERSION)

os.makedirs(AUDIO_PATH, exist_ok=True)
database.init_db()


@app.middleware("http")
async def audit_middleware(request: Request, call_next):
    """Jede ändernde Anfrage ins Audit-Protokoll schreiben."""
    data, token = audit.begin()
    try:
        response = await call_next(request)
    finally:
        audit.end(token)
    path = request.url.path.rstrip("/")
    action = audit.describe(request.method, path) if request.method != "GET" else None
    is_login = path == "/api/auth/login"
    if action and (response.status_code < 400 or (is_login and response.status_code == 401)):
        if is_login and response.status_code == 401:
            action = "Anmeldung fehlgeschlagen"
            data.pop("detail", None)
        ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() \
            or (request.client.host if request.client else None)
        audit.write(data.get("actor"), action, data.get("detail"), ip)
    return response


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _save_upload(upload: UploadFile, dest: str):
    """Datei speichern und dabei die Größe begrenzen."""
    limit = MAX_UPLOAD_MB * 1024 * 1024
    written = 0
    with open(dest, "wb") as f:
        while True:
            chunk = upload.file.read(1024 * 1024)
            if not chunk:
                break
            written += len(chunk)
            if written > limit:
                f.close()
                os.remove(dest)
                raise HTTPException(413, f"Datei ist größer als {MAX_UPLOAD_MB} MB")
            f.write(chunk)


def _check_ext(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in AUDIO_EXTS:
        raise HTTPException(400, "Nur MP3, WAV oder OGG erlaubt")
    return ext


# ─── Öffentlich ──────────────────────────────────────────────────────────────

@app.get("/api/health")
def health():
    return {"ok": True, "version": VERSION}


@app.get("/api/public")
def public_info():
    """Infos für den Login-Bildschirm (ohne Anmeldung)."""
    return {"device_name": database.get_settings()["device_name"], "version": VERSION,
            "access_mode": ACCESS_MODE}


# ─── Anmeldung ───────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def login(req: LoginRequest):
    audit.note(actor=req.username.strip()[:64])
    if not verify_login(req.username, req.password):
        audit.note(detail="fehlgeschlagen – falsches Passwort")
        raise HTTPException(401, "Benutzername oder Passwort falsch")
    return {"token": create_token(req.username), "username": req.username}


@app.get("/api/auth/me")
def me(user=Depends(require_auth)):
    return {"username": user, "default_password": uses_default_password()}


class PasswordChange(BaseModel):
    current_password: str
    new_password: str
    new_username: Optional[str] = None


@app.post("/api/auth/password")
def change_password(data: PasswordChange, user=Depends(require_auth)):
    if not verify_login(user, data.current_password):
        raise HTTPException(400, "Aktuelles Passwort ist falsch")
    if len(data.new_password) < 8:
        raise HTTPException(400, "Das neue Passwort muss mindestens 8 Zeichen haben")
    username = (data.new_username or user).strip()
    if not re.match(r"^[\w.\-@]{3,32}$", username):
        raise HTTPException(400, "Benutzername: 3–32 Zeichen, Buchstaben, Ziffern, . - _ @")
    database.set_admin(username, hash_password(data.new_password))
    audit.note(detail="Passwort geändert" + (f", Benutzername {user} → {username}" if username != user else ""))
    return {"ok": True, "token": create_token(username), "username": username}


# ─── Nutzer ──────────────────────────────────────────────────────────────────

class UserIn(BaseModel):
    name: str
    phone: str
    note: Optional[str] = None
    active: Optional[bool] = None
    # Telefon-PIN für Steuercodes: None = unverändert, "" = entfernen, 4–8 Ziffern = setzen
    call_pin: Optional[str] = None


def _pin_update(data: UserIn):
    """(sql_fragment, args) für die Telefon-PIN oder (None, None), wenn unverändert."""
    if data.call_pin is None:
        return None, None
    pin = data.call_pin.strip()
    if pin == "":
        return "call_pin=NULL", ()
    if not re.fullmatch(r"\d{4,8}", pin):
        raise HTTPException(400, "Telefon-PIN: 4–8 Ziffern")
    return "call_pin=?", (database.hash_call_pin(pin),)


def _clean_user(data: UserIn):
    name = data.name.strip()
    phone = data.phone.strip()
    if not name:
        raise HTTPException(400, "Name fehlt")
    if not re.match(r"^\+?[\d\s/()\-]{3,25}$", phone):
        raise HTTPException(400, "Ungültige Rufnummer")
    cc = database.get_settings()["country_code"]
    return name, phone, database.normalize_phone(phone, cc), (data.note or "").strip() or None


def _ensure_unique(conn, normalized, exclude_id=None):
    row = conn.execute(
        "SELECT name FROM users WHERE phone_normalized=? AND id IS NOT ?", (normalized, exclude_id)
    ).fetchone()
    if row:
        raise HTTPException(400, f"Diese Nummer ist bereits bei „{row['name']}“ eingetragen")


@app.get("/api/users")
def get_users(user=Depends(require_auth)):
    conn = database.get_conn()
    users = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY name COLLATE NOCASE")]
    links = conn.execute("SELECT user_id, audio_id FROM matrix").fetchall()
    stats = conn.execute("""
        SELECT user_id, COUNT(*) AS calls, MAX(call_time) AS last_call
        FROM call_log WHERE user_id IS NOT NULL GROUP BY user_id
    """).fetchall()
    conn.close()
    by_user = {}
    for link in links:
        by_user.setdefault(link["user_id"], []).append(link["audio_id"])
    st = {s["user_id"]: s for s in stats}
    for u in users:
        u["has_pin"] = bool(u.pop("call_pin", None))
        u["audio_ids"] = by_user.get(u["id"], [])
        u["calls"] = st[u["id"]]["calls"] if u["id"] in st else 0
        u["last_call"] = st[u["id"]]["last_call"] if u["id"] in st else None
    return users


@app.post("/api/users")
def create_user(data: UserIn, user=Depends(require_auth)):
    name, phone, normalized, note = _clean_user(data)
    conn = database.get_conn()
    try:
        _ensure_unique(conn, normalized)
        pin_sql, pin_args = _pin_update(data)
        cur = conn.execute(
            "INSERT INTO users (name, phone, phone_normalized, note, active) VALUES (?,?,?,?,?)",
            (name, phone, normalized, note, 0 if data.active is False else 1),
        )
        if pin_sql:
            conn.execute(f"UPDATE users SET {pin_sql} WHERE id=?", (*pin_args, cur.lastrowid))
        conn.commit()
        audit.note(detail=f"{name} ({normalized})" + ("; Telefon-PIN gesetzt" if pin_sql and pin_args else ""))
        return {"ok": True, "id": cur.lastrowid}
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Diese Nummer ist bereits eingetragen")
    finally:
        conn.close()


@app.put("/api/users/{user_id}")
def update_user(user_id: int, data: UserIn, user=Depends(require_auth)):
    name, phone, normalized, note = _clean_user(data)
    conn = database.get_conn()
    try:
        if not conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone():
            raise HTTPException(404, "Nutzer nicht gefunden")
        _ensure_unique(conn, normalized, user_id)
        old = conn.execute("SELECT name, phone_normalized, active FROM users WHERE id=?", (user_id,)).fetchone()
        pin_sql, pin_args = _pin_update(data)
        pin_txt = "" if pin_sql is None else ("; Telefon-PIN entfernt" if "NULL" in pin_sql else "; Telefon-PIN gesetzt")
        audit.note(detail=f"{old['name']} ({old['phone_normalized']}) → {name} ({normalized}){pin_txt}")
        if pin_sql:
            conn.execute(f"UPDATE users SET {pin_sql} WHERE id=?", (*pin_args, user_id))
        conn.execute(
            "UPDATE users SET name=?, phone=?, phone_normalized=?, note=?, "
            "active=COALESCE(?, active) WHERE id=?",
            (name, phone, normalized, note,
             None if data.active is None else int(data.active), user_id),
        )
        conn.commit()
        return {"ok": True}
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Diese Nummer ist bereits eingetragen")
    finally:
        conn.close()


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, user=Depends(require_auth)):
    conn = database.get_conn()
    old = conn.execute("SELECT name, phone_normalized FROM users WHERE id=?", (user_id,)).fetchone()
    if old:
        audit.note(detail=f"{old['name']} ({old['phone_normalized']})")
    conn.execute("DELETE FROM matrix WHERE user_id=?", (user_id,))
    conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.patch("/api/users/{user_id}/toggle")
def toggle_user(user_id: int, user=Depends(require_auth)):
    conn = database.get_conn()
    conn.execute("UPDATE users SET active = 1 - active WHERE id=?", (user_id,))
    conn.commit()
    row = conn.execute("SELECT active, name FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Nutzer nicht gefunden")
    audit.note(detail=f"{row['name']}: {'aktiv' if row['active'] else 'inaktiv'}")
    return {"active": row["active"]}


class UserAudio(BaseModel):
    audio_ids: List[int]


@app.put("/api/users/{user_id}/audio")
def set_user_audio(user_id: int, data: UserAudio, user=Depends(require_auth)):
    conn = database.get_conn()
    conn.execute("DELETE FROM matrix WHERE user_id=?", (user_id,))
    for aid in dict.fromkeys(data.audio_ids):
        conn.execute("INSERT OR IGNORE INTO matrix (user_id, audio_id) VALUES (?,?)", (user_id, aid))
    conn.commit()
    names = [r["title"] for r in conn.execute(
        "SELECT a.title FROM matrix m JOIN audio a ON a.id=m.audio_id WHERE m.user_id=?", (user_id,))]
    u = conn.execute("SELECT name FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    audit.note(detail=f"{u['name'] if u else user_id}: {', '.join(names) or 'keine'}")
    return {"ok": True}


# ─── Audio ───────────────────────────────────────────────────────────────────

def _find_announcement_path():
    for ext in AUDIO_EXTS:
        path = os.path.join(AUDIO_PATH, f"announcement{ext}")
        if os.path.exists(path):
            return path
    return None


@app.get("/api/audio")
def get_audio(user=Depends(require_auth)):
    conn = database.get_conn()
    rows = [dict(r) for r in conn.execute("SELECT * FROM audio ORDER BY title COLLATE NOCASE")]
    counts = {r["audio_id"]: r["c"] for r in
              conn.execute("SELECT audio_id, COUNT(*) AS c FROM matrix GROUP BY audio_id")}
    conn.close()
    for r in rows:
        path = os.path.join(AUDIO_PATH, r["filename"])
        r["exists"] = os.path.exists(path)
        r["size"] = os.path.getsize(path) if r["exists"] else 0
        r["users"] = counts.get(r["id"], 0)
    return rows


@app.post("/api/audio")
async def upload_audio(title: str = Form(...), file: UploadFile = File(...), user=Depends(require_auth)):
    _check_ext(file.filename)
    title = title.strip()
    if not title:
        raise HTTPException(400, "Bezeichnung fehlt")
    base = re.sub(r"[^\w.\-]", "_", Path(file.filename).name)
    safe_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{base}"
    _save_upload(file, os.path.join(AUDIO_PATH, safe_name))
    conn = database.get_conn()
    cur = conn.execute("INSERT INTO audio (filename, title) VALUES (?,?)", (safe_name, title))
    conn.commit()
    conn.close()
    audit.note(detail=f"{title} ({safe_name})")
    return {"ok": True, "id": cur.lastrowid}


class AudioRename(BaseModel):
    title: str


@app.put("/api/audio/{audio_id}")
def rename_audio(audio_id: int, data: AudioRename, user=Depends(require_auth)):
    if not data.title.strip():
        raise HTTPException(400, "Bezeichnung fehlt")
    conn = database.get_conn()
    old = conn.execute("SELECT title FROM audio WHERE id=?", (audio_id,)).fetchone()
    audit.note(detail=f"{old['title'] if old else audio_id} → {data.title.strip()}")
    conn.execute("UPDATE audio SET title=? WHERE id=?", (data.title.strip(), audio_id))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.delete("/api/audio/{audio_id}")
def delete_audio(audio_id: int, user=Depends(require_auth)):
    conn = database.get_conn()
    row = conn.execute("SELECT filename, title FROM audio WHERE id=?", (audio_id,)).fetchone()
    if row:
        audit.note(detail=f"{row['title']} ({row['filename']})")
        path = os.path.join(AUDIO_PATH, row["filename"])
        if os.path.exists(path):
            os.remove(path)
        conn.execute("DELETE FROM matrix WHERE audio_id=?", (audio_id,))
        conn.execute("DELETE FROM audio WHERE id=?", (audio_id,))
        conn.commit()
    conn.close()
    return {"ok": True}


def _audio_row(audio_id: int):
    conn = database.get_conn()
    row = conn.execute("SELECT * FROM audio WHERE id=?", (audio_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Audiodatei nicht gefunden")
    return dict(row)


@app.get("/api/audio/{audio_id}/file")
def audio_file(audio_id: int, user=Depends(require_auth)):
    """Datei zum Vorhören im Browser."""
    path = os.path.join(AUDIO_PATH, _audio_row(audio_id)["filename"])
    if not os.path.exists(path):
        raise HTTPException(404, "Datei fehlt auf dem Gerät")
    return FileResponse(path)


@app.post("/api/audio/{audio_id}/play")
def audio_play(audio_id: int, user=Depends(require_auth)):
    """Testwiedergabe über den Lautsprecher der Callbox."""
    row = _audio_row(audio_id)
    audit.note(detail=row["title"])
    cmd_id = database.queue_engine_command("play", {"filename": row["filename"], "title": row["title"]})
    return {"ok": True, "command_id": cmd_id}


@app.get("/api/announcement")
def get_announcement(user=Depends(require_auth)):
    path = _find_announcement_path()
    if not path:
        return {"exists": False}
    return {"exists": True, "filename": os.path.basename(path), "size": os.path.getsize(path),
            "updated_at": datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="seconds")}


@app.post("/api/announcement")
async def upload_announcement(file: UploadFile = File(...), user=Depends(require_auth)):
    ext = _check_ext(file.filename)
    tmp = os.path.join(AUDIO_PATH, f".announcement_upload{ext}")
    _save_upload(file, tmp)
    old = _find_announcement_path()
    if old:
        os.remove(old)
    os.replace(tmp, os.path.join(AUDIO_PATH, f"announcement{ext}"))
    audit.note(detail=file.filename)
    return {"ok": True}


@app.delete("/api/announcement")
def delete_announcement(user=Depends(require_auth)):
    path = _find_announcement_path()
    if path:
        os.remove(path)
    return {"ok": True}


@app.get("/api/announcement/file")
def announcement_file(user=Depends(require_auth)):
    path = _find_announcement_path()
    if not path:
        raise HTTPException(404, "Keine Ansage vorhanden")
    return FileResponse(path)


@app.post("/api/announcement/play")
def announcement_play(user=Depends(require_auth)):
    path = _find_announcement_path()
    if not path:
        raise HTTPException(404, "Keine Ansage vorhanden")
    cmd_id = database.queue_engine_command("play", {"filename": os.path.basename(path), "title": "Ansage"})
    return {"ok": True, "command_id": cmd_id}


# ─── Call-Engine steuern ─────────────────────────────────────────────────────


@app.post("/api/engine/stop")
def engine_stop(user=Depends(require_auth)):
    return {"ok": True, "command_id": database.queue_engine_command("stop")}


@app.post("/api/monitor/test-sms")
def monitor_test_sms(user=Depends(require_auth)):
    if not database.get_settings().get("admin_numbers", "").strip():
        raise HTTPException(400, "Keine Empfänger eingetragen (Einstellungen → Überwachung)")
    return {"ok": True, "command_id": database.queue_engine_command("send_test_sms")}


@app.get("/api/engine/commands/{cmd_id}")
def engine_command(cmd_id: int, user=Depends(require_auth)):
    cmd = database.get_engine_command(cmd_id)
    if not cmd:
        raise HTTPException(404, "Auftrag nicht gefunden")
    return {"processed": bool(cmd["processed"]), "result": cmd["result"]}


def _engine_summary():
    state = database.get_engine_state()
    hb = state.get("heartbeat", {}).get("updated_at")
    alive = False
    if hb:
        try:
            alive = datetime.now() - datetime.fromisoformat(hb) < timedelta(seconds=ENGINE_TIMEOUT_SEC)
        except ValueError:
            pass
    return {
        "alive": alive,
        "heartbeat": hb,
        "now_playing": state.get("now_playing", {}).get("value"),
        "audio_devices": state.get("audio_devices", {}).get("value") or [],
        "started_at": state.get("started_at", {}).get("value"),
        "version": state.get("version", {}).get("value"),
        "alive_last": state.get("alive_last", {}).get("value"),
    }


# ─── Matrix ──────────────────────────────────────────────────────────────────

@app.get("/api/matrix")
def get_matrix(user=Depends(require_auth)):
    conn = database.get_conn()
    rows = conn.execute("SELECT user_id, audio_id FROM matrix").fetchall()
    conn.close()
    return [{"user_id": r["user_id"], "audio_id": r["audio_id"]} for r in rows]


class ToggleRequest(BaseModel):
    user_id: int
    audio_id: int


@app.post("/api/matrix/toggle")
def toggle_matrix(data: ToggleRequest, user=Depends(require_auth)):
    conn = database.get_conn()
    exists = conn.execute("SELECT 1 FROM matrix WHERE user_id=? AND audio_id=?",
                          (data.user_id, data.audio_id)).fetchone()
    if exists:
        conn.execute("DELETE FROM matrix WHERE user_id=? AND audio_id=?", (data.user_id, data.audio_id))
    else:
        conn.execute("INSERT OR IGNORE INTO matrix (user_id, audio_id) VALUES (?,?)",
                     (data.user_id, data.audio_id))
    conn.commit()
    names = conn.execute("SELECT (SELECT name FROM users WHERE id=?) AS u, (SELECT title FROM audio WHERE id=?) AS a",
                         (data.user_id, data.audio_id)).fetchone()
    conn.close()
    audit.note(detail=f"{names['u']} – {names['a']}: {'entfernt' if exists else 'zugeordnet'}")
    return {"active": not exists}


# ─── Protokoll ───────────────────────────────────────────────────────────────

def _query_logs(conn, limit=200, status=None, q=None, days=None):
    sql = "SELECT * FROM call_log WHERE 1=1"
    args = []
    if status:
        sql += " AND status=?"
        args.append(status)
    if q:
        sql += " AND (phone LIKE ? OR user_name LIKE ?)"
        args += [f"%{q}%", f"%{q}%"]
    if days:
        sql += " AND call_time >= ?"
        args.append((datetime.now() - timedelta(days=days)).isoformat())
    sql += " ORDER BY call_time DESC LIMIT ?"
    args.append(limit)
    return [dict(r) for r in conn.execute(sql, args)]


@app.get("/api/logs")
def get_logs(limit: int = 200, status: Optional[str] = None, q: Optional[str] = None,
             days: Optional[int] = None, user=Depends(require_auth)):
    conn = database.get_conn()
    rows = _query_logs(conn, min(max(limit, 1), 5000), status, q, days)
    conn.close()
    return rows


@app.get("/api/logs/export")
def export_logs(status: Optional[str] = None, q: Optional[str] = None,
                days: Optional[int] = None, user=Depends(require_auth)):
    conn = database.get_conn()
    rows = _query_logs(conn, 100000, status, q, days)
    conn.close()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Zeitpunkt", "Rufnummer", "Nutzer", "Status", "Audio"])
    for r in rows:
        w.writerow([r["call_time"], r["phone"], r.get("user_name") or "", r["status"], r["audio_played"] or ""])
    name = f"callbox-protokoll-{datetime.now():%Y%m%d}.csv"
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.delete("/api/logs")
def clear_logs(user=Depends(require_auth)):
    conn = database.get_conn()
    conn.execute("DELETE FROM call_log")
    conn.commit()
    conn.close()
    return {"ok": True}


# ─── Übersicht ───────────────────────────────────────────────────────────────

@app.get("/api/status")
def get_status(user=Depends(require_auth)):
    conn = database.get_conn()
    one = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    since = (datetime.now() - timedelta(days=13)).strftime("%Y-%m-%d")
    per_day = {r["d"]: dict(r) for r in conn.execute("""
        SELECT substr(call_time, 1, 10) AS d,
               SUM(status IN ('accepted','quiet')) AS accepted,
               SUM(status NOT IN ('accepted','quiet')) AS other
        FROM call_log WHERE call_time >= ? GROUP BY d
    """, (since,))}
    recent = _query_logs(conn, 6)
    result = {
        "active_users": one("SELECT COUNT(*) FROM users WHERE active=1"),
        "users": one("SELECT COUNT(*) FROM users"),
        "audio_files": one("SELECT COUNT(*) FROM audio"),
        "total_calls": one("SELECT COUNT(*) FROM call_log"),
        "calls_today": one("SELECT COUNT(*) FROM call_log WHERE call_time >= ?",
                           datetime.now().strftime("%Y-%m-%d")),
        "unassigned_users": one("""SELECT COUNT(*) FROM users WHERE active=1
                                   AND id NOT IN (SELECT user_id FROM matrix)"""),
        "last_call": recent[0] if recent else None,
        "recent_calls": recent,
    }
    conn.close()
    days = []
    for i in range(13, -1, -1):
        d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
        row = per_day.get(d, {})
        days.append({"date": d, "accepted": row.get("accepted") or 0, "other": row.get("other") or 0})
    result["per_day"] = days
    result["engine"] = _engine_summary()
    m = database.get_modem_status() or {}
    result["modem"] = {
        # Nur verlässlich, solange die Engine lebt – sonst gilt das Modem als getrennt
        "connected": bool(m.get("connected")) and result["engine"]["alive"],
        "sim_status": m.get("sim_status"), "network_status": m.get("network_status"),
        "operator": m.get("operator"), "signal_percent": m.get("signal_percent"),
        "updated_at": m.get("last_updated"),
    }
    result["announcement"] = _find_announcement_path() is not None
    return result


# ─── Modem ───────────────────────────────────────────────────────────────────

@app.get("/api/modem")
def get_modem(user=Depends(require_auth)):
    status = database.get_modem_status()
    if not status:
        raise HTTPException(404, "Noch kein Modemstatus vorhanden")
    return status


class PinSubmit(BaseModel):
    pin: str


@app.post("/api/modem/pin")
def submit_pin(data: PinSubmit, user=Depends(require_auth)):
    if not data.pin.isdigit() or len(data.pin) not in (4, 5, 6, 7, 8):
        raise HTTPException(400, "Die PIN muss 4 bis 8 Ziffern haben")
    database.request_pin_entry(data.pin)
    return {"ok": True, "queued": True}


@app.get("/api/modem/pin/status")
def pin_status(user=Depends(require_auth)):
    result = database.get_pin_request_result()
    if not result:
        return {"processed": True, "result": None}
    return result


# ─── Einstellungen ───────────────────────────────────────────────────────────

@app.get("/api/settings")
def get_settings(user=Depends(require_auth)):
    return {
        "groups": settings_schema.GROUPS,
        "schema": settings_schema.SCHEMA,
        "values": database.get_settings(),
        "audio_devices": _engine_summary()["audio_devices"],
    }


class SettingsUpdate(BaseModel):
    values: dict


@app.put("/api/settings")
def put_settings(data: SettingsUpdate, user=Depends(require_auth)):
    cleaned, errors = {}, {}
    for key, value in data.values.items():
        try:
            cleaned[key] = settings_schema.validate(key, value)
        except ValueError as e:
            errors[key] = str(e)
    merged = {**database.get_settings(), **cleaned}
    if "dtmf_stop_code" not in errors and merged["dtmf_trigger_code"] == merged["dtmf_stop_code"]:
        errors["dtmf_stop_code"] = "Auslöse- und Stopp-Code müssen sich unterscheiden"
    if errors:
        raise HTTPException(400, {"message": "Bitte Eingaben prüfen", "fields": errors})
    before = database.get_settings()
    database.save_settings(cleaned)
    labels = {s["key"]: s["label"] for s in settings_schema.SCHEMA}
    changes = [f"{labels.get(k, k)}: {_fmt(before.get(k))} → {_fmt(v)}"
               for k, v in cleaned.items() if before.get(k) != v]
    audit.note(detail="; ".join(changes) or "keine Änderung")
    return {"ok": True, "values": database.get_settings()}


def _fmt(v):
    if isinstance(v, bool):
        return "an" if v else "aus"
    return "–" if v in (None, "") else str(v)


# ─── System ──────────────────────────────────────────────────────────────────

def _uptime():
    try:
        with open("/proc/uptime") as f:
            return int(float(f.read().split()[0]))
    except (OSError, ValueError):
        return None


def _cpu_temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return round(int(f.read().strip()) / 1000, 1)
    except (OSError, ValueError):
        return None


@app.get("/api/system")
def system_info(user=Depends(require_auth)):
    disk = shutil.disk_usage(AUDIO_PATH)
    return {
        "version": VERSION,
        "hostname": os.environ.get("HOST_HOSTNAME") or socket.gethostname(),
        "host_ip": os.environ.get("HOST_IP"),
        "uptime_sec": _uptime(),
        "cpu_temp": _cpu_temp(),
        "disk_total": disk.total,
        "disk_free": disk.free,
        "modem_port": os.environ.get("MODEM_PORT"),
        "connection_mode": os.environ.get("CONNECTION_MODE"),
        "access_mode": ACCESS_MODE,
        "lock_ssh": os.environ.get("LOCK_SSH") == "true",
        "audio_label": os.environ.get("AUDIO_LABEL"),
        "engine": _engine_summary(),
        "time": now_iso(),
    }


# ─── WLAN-Hotspot ────────────────────────────────────────────────────────────

def _nmcli(*args):
    try:
        r = subprocess.run(["nmcli"] + list(args), capture_output=True, text=True, timeout=10)
        return r.returncode, (r.stdout or r.stderr).strip()
    except Exception as e:  # nmcli fehlt oder D-Bus nicht erreichbar
        return -1, str(e)


HOST_ENV = os.environ.get("HOST_ENV_FILE", "/app/host.env")


def _host_env(key):
    """Aktueller Wert aus der .env des Hosts (kann sich zur Laufzeit ändern)."""
    try:
        with open(HOST_ENV, encoding="utf-8") as f:
            for line in f:
                if line.startswith(key + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return os.environ.get(key)


def _set_host_env(key, value):
    with open(HOST_ENV, encoding="utf-8") as f:
        lines = f.readlines()
    new = f'{key}="{value}"\n'
    for i, line in enumerate(lines):
        if line.startswith(key + "="):
            lines[i] = new
            break
    else:
        lines.append(new)
    # In-place schreiben: die Datei ist einzeln eingebunden, ein Umbenennen ginge nicht
    with open(HOST_ENV, "w", encoding="utf-8") as f:
        f.writelines(lines)


def hotspot_password():
    return _host_env("HOTSPOT_PASS") or None


class HotspotPasswordIn(BaseModel):
    password: str


@app.put("/api/hotspot/password")
def hotspot_set_password(data: HotspotPasswordIn, user=Depends(require_auth)):
    pw = data.password
    if not (12 <= len(pw) <= 63) or not all(33 <= ord(c) <= 126 for c in pw) or any(c in pw for c in "\"'\\$`"):
        raise HTTPException(400, "Das Passwort braucht 12–63 Zeichen ohne Leerzeichen, Anführungszeichen, \\, $ oder `")
    code, out = _nmcli("-t", "-f", "NAME", "connection", "show")
    if code != 0 or "Callbox-Hotspot" not in out:
        raise HTTPException(409, "Auf diesem Gerät ist kein Callbox-Hotspot eingerichtet")
    code, out = _nmcli("connection", "modify", "Callbox-Hotspot", "wifi-sec.psk", pw)
    if code != 0:
        raise HTTPException(500, f"Passwort konnte nicht gesetzt werden: {out}")
    try:
        _set_host_env("HOTSPOT_PASS", pw)
    except OSError as e:
        raise HTTPException(500, f"Passwort im Hotspot gesetzt, aber nicht in der .env gespeichert: {e}")
    # Neu starten, damit das Passwort gilt – verbundene Geräte müssen sich neu anmelden
    code_up, out_up = _nmcli("connection", "up", "Callbox-Hotspot")
    return {"ok": True, "restarted": code_up == 0}


@app.get("/api/hotspot")
def hotspot_status(user=Depends(require_auth)):
    code, out = _nmcli("-t", "-f", "NAME", "connection", "show", "--active")
    active = code == 0 and "Callbox-Hotspot" in out
    code2, out2 = _nmcli("-t", "-f", "NAME", "connection", "show")
    configured = code2 == 0 and "Callbox-Hotspot" in out2
    return {"active": active, "configured": configured, "access_mode": ACCESS_MODE,
            "ssid": os.environ.get("HOTSPOT_SSID") or None,
            "password": hotspot_password(),
            "ip": os.environ.get("HOTSPOT_IP", "192.168.4.1")}


@app.post("/api/hotspot/start")
def hotspot_start(user=Depends(require_auth)):
    code, out = _nmcli("connection", "up", "Callbox-Hotspot")
    if code != 0:
        raise HTTPException(500, f"Hotspot konnte nicht gestartet werden: {out}")
    return {"ok": True, "active": True}


@app.post("/api/hotspot/stop")
def hotspot_stop(user=Depends(require_auth)):
    if ACCESS_MODE in ("hotspot", "both"):
        raise HTTPException(409, "Der Hotspot ist der feste Zugang vor Ort und kann hier nicht abgeschaltet werden")
    code, out = _nmcli("connection", "down", "Callbox-Hotspot")
    if code != 0:
        raise HTTPException(500, f"Hotspot konnte nicht gestoppt werden: {out}")
    return {"ok": True, "active": False}


# ─── Audit & Dokumentation ───────────────────────────────────────────────────

@app.get("/api/audit")
def get_audit(limit: int = 500, q: Optional[str] = None, days: Optional[int] = None,
              user=Depends(require_auth)):
    return audit.query(min(max(limit, 1), 5000), q, days)


@app.get("/api/audit/export")
def export_audit(q: Optional[str] = None, days: Optional[int] = None, user=Depends(require_auth)):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Zeitpunkt", "Benutzer", "Aktion", "Details", "Adresse", "Quelle"])
    for r in audit.query(1000000, q, days):
        w.writerow([r["time"], r["actor"] or "", r["action"], r["detail"] or "", r["ip"] or "", r["source"]])
    audit.write(user, "Audit-Protokoll exportiert", None, None)
    name = f"callbox-audit-{datetime.now():%Y%m%d}.csv"
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/report", response_class=HTMLResponse)
def get_report(days: int = 90, user=Depends(require_auth)):
    days = min(max(days, 1), 3650)
    system = system_info(user)
    system["announcement"] = _find_announcement_path() is not None
    system["hotspot"] = {"ssid": os.environ.get("HOTSPOT_SSID"), "password": hotspot_password(),
                         "ip": os.environ.get("HOTSPOT_IP", "192.168.4.1"),
                         "enabled": os.environ.get("HOTSPOT_ENABLED") == "true"}
    html = report.build(user, system, system["engine"], days)
    audit.write(user, "Dokumentation erzeugt", f"Zeitraum {days} Tage", None)
    return HTMLResponse(html)
