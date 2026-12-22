"""
Audit-Protokoll: wer hat wann was an der Callbox getan.

Jede ändernde Anfrage an /api wird von einer Middleware erfasst. Endpunkte
können mit note(detail=...) Einzelheiten ergänzen (z. B. welche Einstellung
von welchem auf welchen Wert geändert wurde). Einträge lassen sich über die
Oberfläche nicht löschen.
"""

import contextvars
import re
from datetime import datetime, timedelta

import db as database

_ctx = contextvars.ContextVar("callbox_audit", default=None)

# (Methode, Pfad-Muster, Beschreibung)
ACTIONS = [
    ("POST", r"/api/auth/login", "Anmeldung"),
    ("POST", r"/api/auth/password", "Zugangsdaten geändert"),
    ("POST", r"/api/users", "Nutzer angelegt"),
    ("PUT", r"/api/users/\d+", "Nutzer geändert"),
    ("DELETE", r"/api/users/\d+", "Nutzer gelöscht"),
    ("PATCH", r"/api/users/\d+/toggle", "Nutzer aktiviert/deaktiviert"),
    ("PUT", r"/api/users/\d+/audio", "Audio-Zuordnung geändert"),
    ("POST", r"/api/audio", "Audio hochgeladen"),
    ("PUT", r"/api/audio/\d+", "Audio umbenannt"),
    ("DELETE", r"/api/audio/\d+", "Audio gelöscht"),
    ("POST", r"/api/audio/\d+/play", "Testwiedergabe"),
    ("POST", r"/api/announcement", "Telefonansage hochgeladen"),
    ("DELETE", r"/api/announcement", "Telefonansage gelöscht"),
    ("POST", r"/api/announcement/play", "Telefonansage getestet"),
    ("POST", r"/api/engine/stop", "Wiedergabe gestoppt"),
    ("POST", r"/api/monitor/test-sms", "Test-SMS angefordert"),
    ("POST", r"/api/matrix/toggle", "Audio-Zuordnung geändert"),
    ("DELETE", r"/api/logs", "Anrufprotokoll geleert"),
    ("POST", r"/api/modem/pin", "SIM-PIN eingegeben"),
    ("PUT", r"/api/settings", "Einstellungen geändert"),
    ("POST", r"/api/hotspot/start", "Hotspot gestartet"),
    ("POST", r"/api/hotspot/stop", "Hotspot gestoppt"),
    ("PUT", r"/api/hotspot/password", "Hotspot-Passwort geändert"),
]


def begin():
    data = {}
    return data, _ctx.set(data)


def end(token):
    _ctx.reset(token)


def note(**kw):
    """Aus einem Endpunkt: Benutzer/Details für den laufenden Audit-Eintrag setzen."""
    data = _ctx.get()
    if data is not None:
        data.update(kw)


def describe(method, path):
    for m, pattern, label in ACTIONS:
        if m == method and re.fullmatch(pattern, path):
            return label
    return None


def write(actor, action, detail=None, ip=None, source="web"):
    try:
        conn = database.get_conn()
        conn.execute(
            "INSERT INTO audit_log (time, actor, action, detail, ip, source) VALUES (?,?,?,?,?,?)",
            (database.now_local(), actor, action, detail, ip, source))
        conn.commit()
        conn.close()
    except Exception as e:  # Audit darf den Betrieb nie blockieren
        print(f"[AUDIT] Schreiben fehlgeschlagen: {e}", flush=True)


def query(limit=500, q=None, days=None):
    sql = "SELECT * FROM audit_log WHERE 1=1"
    args = []
    if q:
        sql += " AND (actor LIKE ? OR action LIKE ? OR detail LIKE ?)"
        args += [f"%{q}%"] * 3
    if days:
        sql += " AND time >= ?"
        args.append((datetime.now() - timedelta(days=int(days))).isoformat(timespec="seconds"))
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    conn = database.get_conn()
    rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    conn.close()
    return rows
