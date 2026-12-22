"""
End-to-End-Test der Callbox gegen den Test-Stack (tests/docker-compose.test.yml).

Prüft über die echte Web-Schnittstelle (nginx -> Backend) und den
Modem-Simulator den kompletten Ablauf: Anmeldung, Einstellungen, Nutzer,
Audio, Zuordnung, PIN, eingehende Anrufe in allen Varianten, Testwiedergabe,
Protokoll, Export und Passwortänderung.

    python tests/e2e_test.py
"""

import io
import json
import math
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
import wave

WEB = os.environ.get("CALLBOX_WEB", "http://localhost:13000")
API = WEB + "/api"
SIM = os.environ.get("CALLBOX_SIM", "http://localhost:17001")

TOKEN = None
PASSED = []


def req(method, url, body=None, token=True, raw=False, headers=None):
    h = dict(headers or {})
    data = None
    if body is not None and not isinstance(body, bytes):
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    elif isinstance(body, bytes):
        data = body
    if token and TOKEN:
        h["Authorization"] = f"Bearer {TOKEN}"
    r = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=20) as res:
            content = res.read()
            if raw:
                return res.status, content, dict(res.headers)
            ctype = res.headers.get("Content-Type", "")
            return res.status, json.loads(content) if "json" in ctype else content.decode(errors="ignore")
    except urllib.error.HTTPError as e:
        content = e.read()
        try:
            return e.code, json.loads(content)
        except ValueError:
            return e.code, content.decode(errors="ignore")


def api(method, path, body=None, **kw):
    return req(method, API + path, body, **kw)


def multipart(fields, files):
    boundary = uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, (name, content) in files.items():
        out.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                  f"Content-Type: application/octet-stream\r\n\r\n".encode())
        out.write(content + b"\r\n")
    out.write(f"--{boundary}--\r\n".encode())
    return out.getvalue(), {"Content-Type": f"multipart/form-data; boundary={boundary}"}


def make_wav(seconds=1.0, freq=440):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        frames = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / 16000)))
                          for i in range(int(16000 * seconds)))
        w.writeframes(frames)
    return buf.getvalue()


def check(name, cond, detail=""):
    if not cond:
        print(f"  ✗ {name}  {detail}")
        sys.exit(1)
    PASSED.append(name)
    print(f"  ✓ {name}")


def wait_for(fn, timeout=25, interval=0.5):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = fn()
        if last:
            return last
        time.sleep(interval)
    return last


def sim_log():
    return req("GET", SIM + "/log", token=False)[1]["log"]


def sim_reset():
    req("POST", SIM + "/reset", b"", token=False)


def last_log_id():
    logs = api("GET", "/logs?limit=1")[1]
    return logs[0]["id"] if logs else 0


def call(number):
    """Anruf simulieren und auf den neuen Protokolleintrag warten."""
    before = last_log_id()
    sim_reset()
    req("POST", SIM + f"/call?number={urllib.request.quote(number)}", b"", token=False)

    def new_entry():
        logs = api("GET", "/logs?limit=1")[1]
        return logs[0] if logs and logs[0]["id"] > before else None
    entry = wait_for(new_entry, timeout=20)
    time.sleep(1.2)  # Auflegen/Annehmen im Simulator ankommen lassen
    return entry, sim_log()


def call_keys(number, keys=None, hangup_after=None):
    """Anruf mit Tastendrücken: Engine nimmt an, dann werden die Tasten gesendet."""
    before = last_log_id()
    sim_reset()
    req("POST", SIM + f"/call?number={urllib.request.quote(number)}", b"", token=False)
    wait_for(lambda: "ATA" in sim_log(), timeout=10)
    time.sleep(0.5)
    if keys:
        req("POST", SIM + f"/dtmf?keys={urllib.request.quote(keys)}", b"", token=False)
    if hangup_after is not None:
        time.sleep(hangup_after)
        req("POST", SIM + "/hangup", b"", token=False)

    def new_entry():
        logs = api("GET", "/logs?limit=1")[1]
        return logs[0] if logs and logs[0]["id"] > before else None
    entry = wait_for(new_entry, timeout=25)
    time.sleep(1.0)
    return entry, sim_log()


def settings(**values):
    code, res = api("PUT", "/settings", {"values": values})
    assert code == 200, res
    time.sleep(3.5)  # Engine liest Einstellungen mit max. 3 s Verzögerung


def check_ui():
    print("\nOberfläche")
    code, html = req("GET", WEB + "/", token=False)
    check("index.html ausgeliefert", code == 200 and '<div id="root">' in html)
    check("SPA-Route liefert index.html", req("GET", WEB + "/irgendwas", token=False)[0] == 200)
    js = re.search(r'src="(/assets/[^"]+\.js)"', html)
    check("JS-Bundle ladbar", js and req("GET", WEB + js.group(1), token=False)[0] == 200)


def main():
    global TOKEN
    print("Warte auf Stack …")
    check("Web-Oberfläche/nginx erreichbar",
          wait_for(lambda: req("GET", API + "/health", token=False)[0] == 200, timeout=90))

    if os.environ.get("CALLBOX_SKIP_UI"):
        print("\n(Oberflächen-Prüfung übersprungen)")
    else:
        check_ui()

    print("\nAnmeldung")
    check("Öffentliche Infos", api("GET", "/public", token=False)[1]["device_name"] == "Callbox")
    check("Ohne Token abgewiesen", api("GET", "/users", token=False)[0] in (401, 403))
    check("Falsches Passwort abgewiesen",
          api("POST", "/auth/login", {"username": "admin", "password": "x"}, token=False)[0] == 401)
    code, res = api("POST", "/auth/login", {"username": "admin", "password": "admin123"}, token=False)
    check("Login", code == 200 and res.get("token"))
    TOKEN = res["token"]
    check("Standardpasswort erkannt", api("GET", "/auth/me")[1]["default_password"] is True)

    print("\nEinstellungen")
    code, s = api("GET", "/settings")
    check("Einstellungen laden", code == 200 and len(s["schema"]) >= 15)
    check("Startwert aus .env übernommen (AUDIO_CHANNELS=mono)", s["values"]["audio_channels"] == "mono")
    code, res = api("PUT", "/settings", {"values": {"volume": 999, "quiet_start": "25:00"}})
    check("Ungültige Werte abgewiesen", code == 400 and set(res["detail"]["fields"]) == {"volume", "quiet_start"})
    settings(announcement_hold_sec=0, answer_delay_sec=0, device_name="Testbox")
    check("Gerätename gespeichert", api("GET", "/public", token=False)[1]["device_name"] == "Testbox")

    print("\nEngine")
    check("Engine meldet sich (Heartbeat)",
          wait_for(lambda: api("GET", "/status")[1]["engine"]["alive"], timeout=40))
    check("Modem verbunden", wait_for(lambda: api("GET", "/modem")[1]["connected"] == 1, timeout=20))
    check("SIM verlangt PIN",
          wait_for(lambda: api("GET", "/modem")[1]["sim_status"] == "pin_required", timeout=30))
    check("PIN-Format geprüft", api("POST", "/modem/pin", {"pin": "12"})[0] == 400)
    api("POST", "/modem/pin", {"pin": "1234"})
    res = wait_for(lambda: (lambda r: r if r.get("result") else None)(api("GET", "/modem/pin/status")[1]), timeout=15)
    check("PIN akzeptiert", res and res["result"] == "ok", res)
    m = wait_for(lambda: (lambda m: m if m["operator"] else None)(api("GET", "/modem")[1]), timeout=40)
    check("Netz/Signal/Betreiber gelesen",
          m and m["sim_status"] == "ready" and m["network_status"] == "registered_home"
          and m["signal_raw"] == 18 and m["operator"] == "Telekom.de", m)

    print("\nNutzer & Audio")
    code, res = api("POST", "/users", {"name": "Max Muster", "phone": "0170 1234567", "note": "Test"})
    check("Nutzer anlegen", code == 200)
    uid = res["id"]
    code, res = api("POST", "/users", {"name": "Doppelt", "phone": "+49 170 1234567"})
    check("Gleiche Nummer in anderem Format abgewiesen", code == 400 and "Max Muster" in res["detail"])
    check("Ungültige Nummer abgewiesen", api("POST", "/users", {"name": "X", "phone": "abc"})[0] == 400)
    users = api("GET", "/users")[1]
    check("Nummer normalisiert", users[0]["phone_normalized"] == "+491701234567")

    body, h = multipart({"title": "Gong"}, {"file": ("gong.wav", make_wav())})
    code, res = req("POST", API + "/audio", body, headers=h)
    check("Audio hochladen", code == 200, res)
    aid = res["id"]
    body, h = multipart({"title": "Böse"}, {"file": ("x.exe", b"MZ")})
    check("Falsches Format abgewiesen", req("POST", API + "/audio", body, headers=h)[0] == 400)
    code, content, hdr = req("GET", API + f"/audio/{aid}/file", raw=True)
    check("Audio im Browser abrufbar", code == 200 and content[:4] == b"RIFF")
    body, h = multipart({}, {"file": ("ansage.wav", make_wav(0.3, 880))})
    check("Ansage hochladen", req("POST", API + "/announcement", body, headers=h)[0] == 200)
    check("Ansage vorhanden", api("GET", "/announcement")[1]["exists"])

    status = api("GET", "/status")[1]
    check("Fehlende Zuordnung erkannt", status["unassigned_users"] == 1)
    check("Zuordnung setzen", api("PUT", f"/users/{uid}/audio", {"audio_ids": [aid]})[0] == 200)
    check("Zuordnung in Matrix", {"user_id": uid, "audio_id": aid} in api("GET", "/matrix")[1])

    print("\nAnrufe")
    entry, log = call("+491701234567")
    check("Bekannter Anrufer -> abgespielt", entry and entry["status"] == "accepted", entry)
    check("Nutzername im Protokoll", entry["user_name"] == "Max Muster")
    check("Modus 'Ansage': angenommen (ATA) und aufgelegt", "ATA" in log and "AT+CHUP" in log, log)

    entry, log = call("01701234567")
    check("Nationales Format wird erkannt", entry and entry["status"] == "accepted", entry)

    entry, log = call("+4930999999")
    check("Unbekannter Anrufer abgelehnt", entry and entry["status"] == "rejected", entry)
    check("Abgelehnt ohne Annehmen", "AT+CHUP" in log and "ATA" not in log, log)

    settings(answer_mode="hangup")
    entry, log = call("+491701234567")
    check("Modus 'direkt auflegen' (Einstellung live übernommen)",
          entry["status"] == "accepted" and "ATA" not in log and "AT+CHUP" in log, log)

    settings(caller_cooldown_sec=120)
    entry, _ = call("+491701234567")
    check("Sperrzeit pro Anrufer", entry["status"] == "cooldown", entry)
    settings(caller_cooldown_sec=0, quiet_enabled=True, quiet_start="00:00", quiet_end="23:59")
    entry, _ = call("+491701234567")
    check("Ruhezeit: keine Wiedergabe", entry["status"] == "quiet", entry)
    settings(quiet_enabled=False)

    api("PATCH", f"/users/{uid}/toggle")
    entry, _ = call("+491701234567")
    check("Deaktivierter Nutzer wird abgelehnt", entry["status"] == "rejected", entry)
    api("PATCH", f"/users/{uid}/toggle")

    settings(reject_unknown=False)
    entry, log = call("+4930111111")
    check("Ablehnen aus: unbekannt wird ignoriert", entry["status"] == "ignored" and "AT+CHUP" not in log, log)

    print("\nTestwiedergabe")
    code, res = api("POST", f"/audio/{aid}/play")
    cmd = wait_for(lambda: (lambda c: c if c["processed"] else None)(api("GET", f"/engine/commands/{res['command_id']}")[1]))
    check("Testwiedergabe von Engine übernommen", cmd and cmd["result"] == "queued", cmd)
    code, res = api("POST", "/engine/stop")
    cmd = wait_for(lambda: (lambda c: c if c["processed"] else None)(api("GET", f"/engine/commands/{res['command_id']}")[1]))
    check("Stopp ausgeführt", cmd and cmd["result"] == "stopped", cmd)

    print("\nÜberwachung (SMS)")
    check("Test-SMS ohne Empfänger abgewiesen", api("POST", "/monitor/test-sms")[0] == 400)
    code, res = api("PUT", "/settings", {"values": {"admin_numbers": "0170 1111111, kaputt"}})
    check("Ungültige Empfängernummer abgewiesen", code == 400 and "admin_numbers" in res["detail"]["fields"])
    settings(admin_numbers="0170 1111111; 0171 222000")  # ...000 lässt der Simulator scheitern
    sim_reset()
    code, res = api("POST", "/monitor/test-sms")
    cmd = wait_for(lambda: (lambda c: c if c["result"] and c["result"] != "running" else None)(
        api("GET", f"/engine/commands/{res['command_id']}")[1]), timeout=40)
    check("Test-SMS: Ergebnis pro Empfänger (1 von 2)", cmd and cmd["result"] == "sent 1/2", cmd)
    sms = req("GET", SIM + "/sms", token=False)[1]["sms"]
    check("SMS an normalisierte Nummern", [s["to"] for s in sms] == ["+491701111111", "+49171222000"], sms)
    check("SMS-Inhalt: Gerät, Status, nur ASCII, max. 160 Zeichen",
          sms and sms[0]["text"].startswith("Testbox TEST") and "Signal" in sms[0]["text"]
          and sms[0]["text"].isascii() and len(sms[0]["text"]) <= 160, sms[:1])
    last = api("GET", "/system")[1]["engine"]["alive_last"]
    check("Letzte Meldung für die Oberfläche", last and last["kind"] == "test" and last["ok"] == 1 and last["total"] == 2, last)

    sim_reset()
    today = str(time.localtime().tm_wday)
    settings(admin_numbers="0170 1111111", alive_enabled=True, alive_day=today, alive_time="00:00")
    sms = wait_for(lambda: req("GET", SIM + "/sms", token=False)[1]["sms"], timeout=20)
    check("Wöchentliches Lebenszeichen zum Termin gesendet",
          sms and sms[0]["text"].startswith("Testbox OK") and "Naechste Meldung" in sms[0]["text"], sms)
    time.sleep(5)
    check("Lebenszeichen pro Termin nur einmal", len(req("GET", SIM + "/sms", token=False)[1]["sms"]) == 1)
    other = str((int(today) + 1) % 7)
    sim_reset()
    settings(alive_day=other)
    time.sleep(3)
    check("Anderer Wochentag: keine Meldung", req("GET", SIM + "/sms", token=False)[1]["sms"] == [])
    settings(alive_enabled=False, admin_numbers="")

    print("\nSteuercodes (Telefontastatur)")
    code, res = api("PUT", "/settings", {"values": {"dtmf_trigger_code": "5", "dtmf_stop_code": "5"}})
    check("Gleicher Auslöse-/Stopp-Code abgewiesen", code == 400 and "dtmf_stop_code" in res["detail"]["fields"])
    settings(dtmf_enabled=True, dtmf_trigger_code="1", dtmf_stop_code="0", dtmf_timeout_sec=6,
             dtmf_no_input="nothing", reject_unknown=True)
    entry, log = call_keys("+491701234567", "1#")
    check("Code 1#: Alarm ausgelöst", entry and entry["status"] == "accepted", entry)
    check("Code 1#: angenommen, Eingabeton + 2 Bestätigungstöne, aufgelegt",
          "ATA" in log and log.count("AT+VTS=1") == 3 and "AT+CHUP" in log, log)
    entry, log = call_keys("+491701234567", "0#")
    check("Code 0#: Alarm gestoppt", entry and entry["status"] == "stopped", entry)
    entry, log = call_keys("+491701234567", "9#9#9#")
    check("3x falscher Code: abgewiesen", entry and entry["status"] == "wrong_code", entry)
    check("Falscher Code: Fehlertöne", log.count("AT+VTS=1") >= 8, log)
    entry, _ = call_keys("+491701234567", None, hangup_after=1)
    check("Ohne Eingabe aufgelegt ('Nichts tun'): kein Alarm", entry and entry["status"] == "no_code", entry)
    settings(dtmf_no_input="trigger")
    entry, _ = call_keys("+491701234567", None, hangup_after=1)
    check("Ohne Eingabe aufgelegt ('Alarm auslösen'): Alarm", entry and entry["status"] == "accepted", entry)
    entry, log = call_keys("+4930999999", "1#")
    check("Unbekannte Nummer: Code wirkungslos", entry["status"] == "rejected" and "ATA" not in log, log)

    settings(dtmf_pin_required=True, dtmf_no_input="nothing")
    entry, _ = call_keys("+491701234567", "1#")
    check("PIN verlangt, keine PIN: abgewiesen", entry["status"] == "wrong_code", entry)
    check("Telefon-PIN Format geprüft",
          api("PUT", f"/users/{uid}", {"name": "Max Muster", "phone": "0170 1234567", "call_pin": "12"})[0] == 400)
    api("PUT", f"/users/{uid}", {"name": "Max Muster", "phone": "0170 1234567", "call_pin": "4711"})
    u = next(x for x in api("GET", "/users")[1] if x["id"] == uid)
    check("Telefon-PIN gesetzt, nicht auslesbar", u["has_pin"] and "call_pin" not in u, u)
    entry, _ = call_keys("+491701234567", "1234*1#")
    check("Falsche PIN: abgewiesen", entry["status"] == "wrong_code", entry)
    entry, _ = call_keys("+491701234567", "4711*1#")
    check("Richtige PIN + Code: Alarm", entry["status"] == "accepted", entry)
    entry, _ = call_keys("+491701234567", "4711*0#")
    check("Richtige PIN + Stopp-Code: gestoppt", entry["status"] == "stopped", entry)
    api("PUT", f"/users/{uid}", {"name": "Max Muster", "phone": "0170 1234567", "call_pin": ""})
    check("Telefon-PIN entfernt", not next(x for x in api("GET", "/users")[1] if x["id"] == uid)["has_pin"])
    settings(dtmf_enabled=False, dtmf_pin_required=False)

    print("\nAudit & Dokumentation")
    audit_rows = api("GET", "/audit?limit=1000")[1]
    actions = [r["action"] for r in audit_rows]
    for expected in ("Anmeldung", "Anmeldung fehlgeschlagen", "Nutzer angelegt", "Audio hochgeladen",
                     "Audio-Zuordnung geändert", "Einstellungen geändert", "SIM-PIN eingegeben",
                     "Test-SMS gesendet", "Lebenszeichen-SMS gesendet", "Call-Engine gestartet",
                     "Alarm ausgelöst", "Alarm gestoppt", "Falscher Steuercode"):
        check(f"Audit enthält „{expected}“", expected in actions, sorted(set(actions)))
    s_entry = next((r for r in audit_rows if r["action"] == "Einstellungen geändert"
                    and "Verhalten bei bekannten" in (r["detail"] or "")), None)
    check("Audit: Einstellungsänderung mit alt → neu und Benutzer",
          s_entry and "→" in s_entry["detail"] and s_entry["actor"] == "admin", s_entry)
    fail = next(r for r in audit_rows if r["action"] == "Anmeldung fehlgeschlagen")
    check("Audit: fehlgeschlagene Anmeldung mit Benutzername, ohne Passwort",
          fail["actor"] == "admin" and not fail["detail"], fail)
    check("Audit: SMS-Ergebnis je Empfänger",
          any("+49171222000 FEHLER" in (r["detail"] or "") for r in audit_rows))
    check("Audit-Suche", all("SMS" in (r["action"] + (r["detail"] or "")) for r in api("GET", "/audit?q=SMS")[1]))
    check("Audit nicht löschbar", api("DELETE", "/audit")[0] in (404, 405))
    code, content, hdr = req("GET", API + "/audit/export", raw=True)
    check("Audit-CSV-Export", code == 200 and "Zeitpunkt;Benutzer;Aktion" in content.decode("utf-8-sig"))
    code, content, hdr = req("GET", API + "/report?days=30", raw=True)
    html = content.decode("utf-8")
    check("Dokumentation erzeugt (HTML)", code == 200 and "Anlagendokumentation" in html, code)
    for part in ("Testbox", "Berechtigte Rufnummern", "Max Muster", "+491701234567", "Gong",
                 "Lebenszeichen-SMS", "Audit-Protokoll", "Prüfvermerk", "Unterschrift"):
        check(f"Dokumentation enthält „{part}“", part in html)
    check("Dokumentation ohne Passwörter/Token", "admin123" not in html and "SECRET" not in html)
    check("Dokument-Erzeugung im Audit",
          api("GET", "/audit?limit=5")[1][0]["action"] == "Dokumentation erzeugt")

    print("\nProtokoll & Übersicht")
    logs = api("GET", "/logs?status=rejected")[1]
    check("Filter nach Status", logs and all(x["status"] == "rejected" for x in logs))
    check("Suche nach Name", all(x["user_name"] == "Max Muster" for x in api("GET", "/logs?q=Max")[1]))
    code, content, hdr = req("GET", API + "/logs/export", raw=True)
    check("CSV-Export", code == 200 and "Zeitpunkt;Rufnummer" in content.decode("utf-8-sig"))
    st = api("GET", "/status")[1]
    check("Statistik", st["calls_today"] >= 8 and len(st["per_day"]) == 14 and st["per_day"][-1]["accepted"] >= 3, st["per_day"][-1])
    users = api("GET", "/users")[1]
    check("Anrufzähler pro Nutzer", users[0]["calls"] >= 5)
    sysinfo = api("GET", "/system")[1]
    check("Systeminfo", sysinfo["engine"]["alive"] and sysinfo["disk_total"] > 0)

    print("\nZugang")
    code, res = api("POST", "/auth/password", {"current_password": "falsch", "new_password": "geheim12345"})
    check("Falsches aktuelles Passwort abgewiesen", code == 400)
    check("Zu kurzes Passwort abgewiesen",
          api("POST", "/auth/password", {"current_password": "admin123", "new_password": "kurz"})[0] == 400)
    code, res = api("POST", "/auth/password", {"current_password": "admin123", "new_password": "geheim12345",
                                               "new_username": "chef"})
    check("Passwort und Benutzername geändert", code == 200)
    old = TOKEN
    TOKEN = res["token"]
    check("Alter Token nach Umbenennung ungültig",
          req("GET", API + "/users", headers={"Authorization": f"Bearer {old}"}, token=False)[0] == 401)
    check("Altes Passwort gilt nicht mehr",
          api("POST", "/auth/login", {"username": "admin", "password": "admin123"}, token=False)[0] == 401)
    check("Neues Passwort gilt",
          api("POST", "/auth/login", {"username": "chef", "password": "geheim12345"}, token=False)[0] == 200)
    check("Kein Standardpasswort mehr", api("GET", "/auth/me")[1]["default_password"] is False)

    print("\nAufräumen")
    check("Audio löschen", api("DELETE", f"/audio/{aid}")[0] == 200 and not api("GET", "/matrix")[1])
    check("Nutzer löschen", api("DELETE", f"/users/{uid}")[0] == 200 and not api("GET", "/users")[1])

    print(f"\nAlle {len(PASSED)} Prüfungen bestanden.")


if __name__ == "__main__":
    main()
