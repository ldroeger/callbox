"""
Anlagendokumentation als druckbares HTML (im Browser als PDF speicherbar).

Enthält Konfiguration, berechtigte Rufnummern, Audio und Zuordnungen,
Zugriffsart, Überwachung, Anrufstatistik und einen Auszug aus dem
Audit-Protokoll – dazu Felder für Prüfvermerk und Unterschrift.
"""

import os
from datetime import datetime, timedelta
from html import escape

import audit
import db as database
import settings_schema

STATUS = {
    "accepted": "Abgespielt", "quiet": "Ruhezeit", "rejected": "Abgelehnt", "ignored": "Ignoriert",
    "cooldown": "Sperrzeit", "no_audio": "Kein Audio", "missing_file": "Datei fehlt",
    "stopped": "Gestoppt (Code)", "wrong_code": "Falscher Code", "no_code": "Kein Code",
}
KIND = {"alive": "Lebenszeichen", "test": "Test-Meldung", "restart": "Neustart-Meldung"}


def e(v):
    return escape("–" if v is None or v == "" else str(v))


def dt(v):
    try:
        return datetime.fromisoformat(v).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return e(v)


def fmt_setting(spec, value):
    if spec["type"] == "bool":
        return "an" if value else "aus"
    if spec["type"] == "select":
        for o in spec.get("options", []):
            if str(o["value"]) == str(value):
                return e(o["label"])
    unit = spec.get("unit")
    return e(f"{value} {unit}" if unit and value not in (None, "") else value)


def table(headers, rows, empty="Keine Einträge"):
    if not rows:
        return f'<p class="dim">{e(empty)}</p>'
    head = "".join(f"<th>{e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def build(user, system, engine, days=90):
    settings = database.get_settings()
    now = datetime.now()
    conn = database.get_conn()
    users = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY name COLLATE NOCASE")]
    audio = [dict(r) for r in conn.execute("SELECT * FROM audio ORDER BY title COLLATE NOCASE")]
    links = conn.execute("""SELECT m.user_id, a.title FROM matrix m JOIN audio a ON a.id = m.audio_id
                            ORDER BY a.title COLLATE NOCASE""").fetchall()
    since = (now - timedelta(days=days)).isoformat(timespec="seconds")
    stats = conn.execute("SELECT status, COUNT(*) AS c FROM call_log WHERE call_time >= ? GROUP BY status",
                         (since,)).fetchall()
    calls = [dict(r) for r in conn.execute(
        "SELECT * FROM call_log WHERE call_time >= ? ORDER BY call_time DESC LIMIT 100", (since,))]
    conn.close()
    modem = database.get_modem_status() or {}
    audit_rows = audit.query(limit=1000, days=days)

    by_user = {}
    for link in links:
        by_user.setdefault(link["user_id"], []).append(link["title"])
    audio_users = {}
    for u in users:
        for title in by_user.get(u["id"], []):
            audio_users.setdefault(title, []).append(u["name"])

    name = settings.get("device_name") or "Callbox"
    mode = system.get("access_mode")
    access = {
        "hotspot": "nur über den Callbox-Hotspot (Firewall + Webserver-Sperre)",
        "both": "über den Callbox-Hotspot (dauerhaft) und das kabelgebundene LAN; andere Wege gesperrt",
    }.get(mode, "aus dem gesamten Netzwerk")
    if mode in ("hotspot", "both"):
        access += "; SSH nur über Hotspot/LAN" if system.get("lock_ssh") else "; SSH nicht eingeschränkt"

    hs = system.get("hotspot") or {}
    hotspot_txt = (f'{e(hs.get("ssid"))} · Passwort <span class="mono">{e(hs.get("password"))}</span>'
                   f' · http://{e(hs.get("ip"))}:3000') if hs.get("enabled") and hs.get("ssid") else "nicht eingerichtet"

    # ── Abschnitte ──────────────────────────────────────────────────────────
    sect = []

    sect.append(("Anlage", f"""
      <dl>
        <dt>Gerätename</dt><dd>{e(name)}</dd>
        <dt>Software</dt><dd>Callbox {e(system.get('version'))}</dd>
        <dt>Hostname</dt><dd>{e(system.get('hostname'))}</dd>
        <dt>Zugriff auf die Oberfläche</dt><dd>{e(access)}</dd>
        <dt>Hotspot (WLAN)</dt><dd>{hotspot_txt}</dd>
        <dt>Modem</dt><dd>{e(system.get('modem_port'))} ({e(system.get('connection_mode'))})</dd>
        <dt>Modem-Verbindung</dt><dd>{'verbunden' if modem.get('connected') and engine.get('alive') else '<b class="bad">getrennt</b>'}
            (Stand {dt(modem.get('last_updated'))})</dd>
        <dt>SIM / Netz</dt><dd>{e(modem.get('sim_status'))} · {e(modem.get('operator') or modem.get('network_status'))}
            · Signal {e(modem.get('signal_percent'))} %</dd>
        <dt>Call-Engine</dt><dd>{'läuft' if engine.get('alive') else '<b class="bad">nicht erreichbar</b>'}
            (gestartet {dt(engine.get('started_at'))})</dd>
        <dt>Telefonansage</dt><dd>{'vorhanden' if system.get('announcement') else 'keine'}</dd>
      </dl>"""))

    rows = []
    for g in settings_schema.GROUPS:
        for spec in settings_schema.SCHEMA:
            if spec["group"] == g["id"]:
                rows.append([e(g["label"]), e(spec["label"]), fmt_setting(spec, settings.get(spec["key"]))])
    sect.append(("Einstellungen", table(["Bereich", "Einstellung", "Wert"], rows)))

    rows = [[e(u["name"]), f'<span class="mono">{e(u["phone_normalized"] or u["phone"])}</span>',
             ("aktiv" if u["active"] else '<b class="bad">inaktiv</b>') + (" · PIN" if u.get("call_pin") else ""),
             e(", ".join(by_user.get(u["id"], [])) or None), e(u.get("note"))] for u in users]
    sect.append((f"Berechtigte Rufnummern ({sum(u['active'] for u in users)} aktiv von {len(users)})",
                 table(["Name", "Rufnummer", "Status", "Audio", "Notiz"], rows, "Keine Nutzer eingetragen")))

    rows = []
    for a in audio:
        path = os.path.join(os.environ.get("AUDIO_PATH", "/app/audio"), a["filename"])
        ok = os.path.exists(path)
        rows.append([e(a["title"]), f'<span class="mono">{e(a["filename"])}</span>',
                     f"{os.path.getsize(path) / 1024:.0f} KB" if ok else '<b class="bad">Datei fehlt</b>',
                     e(", ".join(audio_users.get(a["title"], [])) or None)])
    sect.append(("Audiodateien", table(["Bezeichnung", "Datei", "Größe", "Zugeordnet zu"], rows,
                                       "Keine Audiodateien")))

    last = engine.get("alive_last")
    recipients = settings.get("admin_numbers") or "–"
    alive = "aus"
    if settings.get("alive_enabled"):
        day = next((o["label"] for o in next(s for s in settings_schema.SCHEMA if s["key"] == "alive_day")["options"]
                    if o["value"] == settings.get("alive_day")), settings.get("alive_day"))
        alive = f"{day} um {settings.get('alive_time')} Uhr"
    last_txt = (f"{e(KIND.get(last['kind'], last['kind']))} am {dt(last['at'])} – "
                f"{last['ok']} von {last['total']} zugestellt") if last else "noch keine"
    sms_rows = [[dt(r["time"]), e(r["action"]), e(r["detail"])] for r in audit_rows
                if r["source"] == "engine" and "SMS" in r["action"]][:20]
    sect.append(("Überwachung", f"""
      <dl>
        <dt>Lebenszeichen-SMS</dt><dd>{e(alive)}</dd>
        <dt>Empfänger</dt><dd class="mono">{e(recipients)}</dd>
        <dt>Neustart melden</dt><dd>{'ja' if settings.get('notify_restart') else 'nein'}</dd>
        <dt>Letzte Meldung</dt><dd>{last_txt}</dd>
      </dl>
      <h3>Gesendete Meldungen</h3>
      {table(["Zeitpunkt", "Ereignis", "Ergebnis"], sms_rows, "Keine Meldungen im Zeitraum")}"""))

    total = sum(r["c"] for r in stats)
    stat_txt = ", ".join(f"{STATUS.get(r['status'], r['status'])}: {r['c']}" for r in stats) or "keine"
    rows = [[dt(c["call_time"]), f'<span class="mono">{e(c["phone"])}</span>', e(c.get("user_name")),
             e(STATUS.get(c["status"], c["status"])), e(c.get("audio_played"))] for c in calls]
    calls_html = table(["Zeitpunkt", "Rufnummer", "Nutzer", "Ergebnis", "Audio"], rows, "Keine Anrufe im Zeitraum")
    more = '<p class="dim">Gezeigt: die letzten 100.</p>' if total > 100 else ""
    sect.append((f"Anrufe der letzten {days} Tage ({total})", f"<p>{e(stat_txt)}</p>{calls_html}{more}"))

    rows = [[dt(r["time"]), e(r["actor"] or ("System" if r["source"] == "engine" else None)),
             e(r["action"]), e(r["detail"]), f'<span class="mono">{e(r["ip"])}</span>'] for r in audit_rows]
    sect.append((f"Audit-Protokoll der letzten {days} Tage ({len(audit_rows)} Einträge)",
                 table(["Zeitpunkt", "Benutzer", "Aktion", "Details", "Adresse"], rows, "Keine Einträge")))

    sect.append(("Prüfvermerk", """
      <table class="sign"><tr><td>Geprüft von</td><td></td></tr>
      <tr><td>Datum</td><td></td></tr>
      <tr><td>Probealarm durchgeführt am</td><td></td></tr>
      <tr><td>Bemerkungen</td><td style="height:70px"></td></tr>
      <tr><td>Unterschrift</td><td style="height:50px"></td></tr></table>"""))

    body = "".join(f'<section><h2>{i}. {e(t) if "<" not in t else t}</h2>{c}</section>'
                   for i, (t, c) in enumerate(sect, 1))
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<title>{e(name)} – Anlagendokumentation {now:%d.%m.%Y}</title>
<style>
  body {{ font: 13px/1.45 system-ui, -apple-system, Segoe UI, sans-serif; color: #111; margin: 32px auto;
         max-width: 980px; padding: 0 24px; }}
  header {{ border-bottom: 2px solid #111; padding-bottom: 10px; margin-bottom: 18px; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }} h2 {{ font-size: 16px; margin: 26px 0 8px; }}
  h3 {{ font-size: 13px; margin: 14px 0 6px; }}
  .dim {{ color: #666; }} .bad {{ color: #b00020; }} .mono {{ font-family: ui-monospace, Consolas, monospace; }}
  dl {{ display: grid; grid-template-columns: 220px 1fr; gap: 4px 14px; margin: 0; }} dt {{ color: #555; }}
  dd {{ margin: 0; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ border: 1px solid #ccc; padding: 4px 7px; text-align: left; vertical-align: top; }}
  th {{ background: #f2f2f2; }}
  table.sign td:first-child {{ width: 230px; color: #555; }}
  .toolbar {{ position: sticky; top: 0; background: #fff; padding: 8px 0; text-align: right; }}
  .toolbar button {{ font: inherit; padding: 6px 14px; cursor: pointer; }}
  @media print {{ .toolbar {{ display: none; }} body {{ margin: 0; max-width: none; }}
                  section {{ break-inside: auto; }} h2 {{ break-after: avoid; }} tr {{ break-inside: avoid; }} }}
</style></head><body>
<div class="toolbar"><button onclick="window.print()">Drucken / als PDF speichern</button></div>
<header>
  <h1>{e(name)} – Anlagendokumentation</h1>
  <div class="dim">Vertraulich – enthält Zugangsdaten zum Callbox-WLAN.<br>Erstellt am {now:%d.%m.%Y um %H:%M} Uhr von {e(user)} · Callbox {e(system.get('version'))}
  · Zeitraum: letzte {days} Tage</div>
</header>
{body}
</body></html>"""
