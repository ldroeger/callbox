"""
Callbox Call Engine v3

- Lauscht am SIM7600-Modem auf eingehende Anrufe (+CLIP)
- Prüft die Nummer gegen die Nutzerliste und spielt die zugewiesenen
  Audiodateien über den Lautsprecher ab
- Liest alle Einstellungen live aus der Datenbank (kein Neustart nötig)
- Fragt Signal/Netz/SIM-Status ab und schreibt ihn für die Web-Oberfläche
- Führt Aufträge aus der Web-Oberfläche aus (PIN, Testwiedergabe, Stopp)
- Meldet Heartbeat, verfügbare Audiogeräte und aktuelle Wiedergabe
"""

import json
import os
import queue
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timedelta

import serial

VERSION = "3.0"

MODEM_PORT = os.environ.get("MODEM_PORT", "/dev/ttyUSB2")
BAUDRATE = int(os.environ.get("MODEM_BAUDRATE", "115200"))
AUDIO_PATH = os.environ.get("AUDIO_PATH", "/audio")
DB_PATH = os.environ.get("DB_PATH", "/data/callbox.db")
ANNOUNCEMENT_EXTS = (".mp3", ".wav", ".ogg")


def log(tag, msg):
    print(f"{datetime.now():%H:%M:%S} [{tag}] {msg}", flush=True)


# ─── Datenbank ────────────────────────────────────────────────────────────────

def db_conn():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def wait_for_db():
    """Warten, bis das Backend die Datenbank angelegt und migriert hat."""
    while True:
        if os.path.exists(DB_PATH):
            try:
                conn = db_conn()
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(call_log)")}
                has_settings = conn.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name IN ('settings','audit_log')").fetchone()[0] == 2
                conn.close()
                if has_settings and "user_id" in cols:
                    log("DB", "Datenbank bereit")
                    return
            except sqlite3.Error:
                pass
        log("DB", f"Warte auf Datenbank unter {DB_PATH} …")
        time.sleep(3)


def db_exec(sql, args=()):
    try:
        conn = db_conn()
        conn.execute(sql, args)
        conn.commit()
        conn.close()
    except sqlite3.Error as e:
        log("DB", f"Fehler: {e}")


def set_state(key, value):
    db_exec(
        "INSERT INTO engine_state (key, value, updated_at) VALUES (?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
        (key, json.dumps(value), datetime.now().isoformat(timespec="seconds")),
    )


def audit_event(action, detail=None):
    """Ereignis der Engine ins Audit-Protokoll (Quelle 'engine')."""
    try:
        db_exec("INSERT INTO audit_log (time, actor, action, detail, ip, source) VALUES (?,?,?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), "System", action, detail, None, "engine"))
    except Exception as e:
        log("AUDIT", f"Schreiben fehlgeschlagen: {e}")


# ─── Einstellungen (live aus der DB, kurz zwischengespeichert) ────────────────

DEFAULTS = {
    "reject_unknown": True,
    "answer_mode": "announce",
    "answer_delay_sec": 0,
    "announcement_hold_sec": 4,
    "caller_cooldown_sec": 0,
    "country_code": "49",
    "audio_device": os.environ.get("AUDIO_DEVICE", "default"),
    "audio_channels": "stereo",
    "volume": 100,
    "repeat_count": 1,
    "repeat_pause_sec": 1,
    "max_playback_sec": 180,
    "quiet_enabled": False,
    "quiet_start": "22:00",
    "quiet_end": "07:00",
    "status_interval_sec": 15,
    "log_retention_days": 30,
    "alive_enabled": False,
    "alive_day": "0",
    "alive_time": "08:00",
    "admin_numbers": "",
    "notify_restart": True,
    "device_name": "Callbox",
    "dtmf_enabled": False,
    "dtmf_trigger_code": "1",
    "dtmf_stop_code": "0",
    "dtmf_pin_required": False,
    "dtmf_timeout_sec": 10,
    "dtmf_no_input": "trigger",
}

_settings_cache = {"t": 0.0, "values": dict(DEFAULTS)}
_settings_lock = threading.Lock()


def settings():
    with _settings_lock:
        if time.time() - _settings_cache["t"] > 3:
            values = dict(DEFAULTS)
            try:
                conn = db_conn()
                for r in conn.execute("SELECT key, value FROM settings"):
                    try:
                        values[r["key"]] = json.loads(r["value"])
                    except ValueError:
                        pass
                conn.close()
            except sqlite3.Error as e:
                log("DB", f"Einstellungen nicht lesbar: {e}")
            _settings_cache.update(t=time.time(), values=values)
        return dict(_settings_cache["values"])


def in_quiet_hours(s, now=None):
    if not s.get("quiet_enabled"):
        return False
    now = (now or datetime.now()).strftime("%H:%M")
    start, end = s.get("quiet_start", "22:00"), s.get("quiet_end", "07:00")
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


# ─── Rufnummern ───────────────────────────────────────────────────────────────

def normalize_phone(phone: str, country_code: str = "49") -> str:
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


def find_user(phone: str, country_code: str):
    normalized = normalize_phone(phone, country_code)
    try:
        conn = db_conn()
        row = conn.execute(
            "SELECT id, name, call_pin FROM users WHERE active=1 AND (phone_normalized=? OR phone=?)",
            (normalized, phone),
        ).fetchone()
        conn.close()
        return dict(row) if row else None
    except sqlite3.Error as e:
        log("DB", f"Nutzersuche fehlgeschlagen: {e}")
        return None


def audio_for_user(user_id: int):
    try:
        conn = db_conn()
        rows = conn.execute("""
            SELECT audio.filename, audio.title FROM audio
            JOIN matrix ON audio.id = matrix.audio_id
            WHERE matrix.user_id = ? ORDER BY audio.title COLLATE NOCASE
        """, (user_id,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        log("DB", f"Audiosuche fehlgeschlagen: {e}")
        return []


def log_call(phone, status, audio=None, user=None):
    db_exec(
        "INSERT INTO call_log (phone, status, audio_played, call_time, user_id, user_name) "
        "VALUES (?,?,?,?,?,?)",
        (phone, status, audio, datetime.now().isoformat(timespec="seconds"),
         user["id"] if user else None, user["name"] if user else None),
    )


def update_modem_status(**fields):
    if not fields:
        return
    fields["last_updated"] = datetime.now().isoformat(timespec="seconds")
    cols = ", ".join(f"{k}=?" for k in fields)
    db_exec(f"UPDATE modem_status SET {cols} WHERE id=1", list(fields.values()))


# ─── Audio ────────────────────────────────────────────────────────────────────

HAS_SOX = shutil.which("sox") is not None


def alsa_device(name: str) -> str:
    """hw:x,y spielt nur passende Formate – plughw wandelt automatisch um."""
    name = (name or "default").strip()
    return "plug" + name if name.startswith("hw:") else name


def player_cmd(filepath: str, s: dict):
    device = alsa_device(s.get("audio_device"))
    mono = s.get("audio_channels") == "mono"
    vol = max(0.0, float(s.get("volume", 100)) / 100)
    if HAS_SOX:
        cmd = ["sox", "-q", "-G", filepath, "-t", "alsa", device, "vol", f"{vol:.2f}"]
        cmd += ["channels", "1", "channels", "2"] if mono else ["channels", "2"]
        return cmd
    # Rückfall ohne sox
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".wav":
        return ["aplay", "-q", "-D", device, filepath]
    if ext == ".ogg":
        return ["ogg123", "-q", "-d", "alsa", "-o", f"dev:{device}", filepath]
    cmd = ["mpg123", "-q", "-a", device, "-f", str(int(32768 * vol))]
    if mono:
        cmd.append("-m")
    return cmd + [filepath]


class Player:
    """Spielt Aufträge nacheinander ab und kann jederzeit gestoppt werden."""

    def __init__(self):
        self.jobs = queue.Queue()
        self.proc = None
        self.lock = threading.Lock()
        self.stop_flag = threading.Event()
        threading.Thread(target=self._worker, daemon=True).start()

    def enqueue(self, title, files, repeat=1, pause=0, source="call"):
        self.jobs.put({"title": title, "files": files, "repeat": repeat, "pause": pause, "source": source})

    def stop(self):
        self.stop_flag.set()
        while not self.jobs.empty():
            try:
                self.jobs.get_nowait()
            except queue.Empty:
                break
        with self.lock:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()

    def play_blocking(self, filepath, timeout):
        proc = subprocess.Popen(player_cmd(filepath, settings()),
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with self.lock:
            self.proc = proc
        try:
            _, err = proc.communicate(timeout=timeout)
            if proc.returncode not in (0, -15) and err:
                log("AUDIO", f"Player-Fehler: {err.decode(errors='ignore').strip()[:300]}")
        except subprocess.TimeoutExpired:
            proc.kill()
            log("AUDIO", f"Wiedergabe nach {timeout}s abgebrochen")
        finally:
            with self.lock:
                if self.proc is proc:
                    self.proc = None

    def _worker(self):
        while True:
            job = self.jobs.get()
            self.stop_flag.clear()
            s = settings()
            set_state("now_playing", {"title": job["title"], "source": job["source"],
                                      "since": datetime.now().isoformat(timespec="seconds")})
            try:
                for i in range(max(1, int(job["repeat"]))):
                    for path in job["files"]:
                        if self.stop_flag.is_set():
                            break
                        log("AUDIO", f"Spiele {os.path.basename(path)} ({i + 1}/{job['repeat']})")
                        self.play_blocking(path, float(s.get("max_playback_sec", 180)))
                    if self.stop_flag.is_set():
                        break
                    if i + 1 < int(job["repeat"]):
                        self.stop_flag.wait(float(job["pause"]))
            except Exception as e:
                log("AUDIO", f"Fehler: {e}")
            finally:
                set_state("now_playing", None)


player = Player()


def list_audio_devices():
    devices = [{"value": "default", "label": "Standardgerät (default)"}]
    try:
        out = subprocess.run(["aplay", "-l"], capture_output=True, text=True, timeout=5).stdout
        for m in re.finditer(r"card (\d+): (\S+) \[([^\]]*)\], device (\d+): [^\[]*\[([^\]]*)\]", out):
            card, card_id, card_name, dev, dev_name = m.groups()
            devices.append({"value": f"hw:{card},{dev}",
                            "label": f"{card_name} – {dev_name} (hw:{card},{dev})"})
    except Exception as e:
        log("AUDIO", f"Geräteliste nicht verfügbar: {e}")
    return devices


# ─── Modem ────────────────────────────────────────────────────────────────────

serial_lock = threading.Lock()
# Während ein Anruf mit Codeeingabe läuft, keine Statusabfragen/SMS – sonst
# können Tastendruck-Meldungen des Modems zerschnitten werden.
call_active = threading.Event()
intercepted_call_lines = queue.Queue()
ser = None

CALL_INDICATORS = ("RING", "+CRING:", "+CLIP:", "NO CARRIER", "+CIEV: call,0", "DTMF:", "VOICE CALL: END")


def modem_connect():
    global ser
    while True:
        try:
            # Gerätepfad (/dev/ttyUSB2) oder URL (socket://host:port, z. B. ser2net)
            if "://" in MODEM_PORT:
                ser = serial.serial_for_url(MODEM_PORT, baudrate=BAUDRATE, timeout=1)
            else:
                ser = serial.Serial(MODEM_PORT, BAUDRATE, timeout=1)
            time.sleep(1)
            # AT+DDET=1: Tastentöne (DTMF) des Anrufers melden – nicht jede Firmware
            # braucht/kennt das, ein ERROR ist unkritisch.
            for cmd in (b"AT+CLIP=1\r", b"AT+CRC=1\r", b"AT+COLP=1\r", b"AT+DDET=1\r"):
                ser.write(cmd)
                time.sleep(0.3)
            ser.reset_input_buffer()
            log("MODEM", f"Verbunden über {MODEM_PORT}")
            update_modem_status(connected=1)
            return
        except Exception as e:
            log("MODEM", f"Keine Verbindung ({e}) – neuer Versuch in 5s")
            update_modem_status(connected=0)
            time.sleep(5)


def _extract_call_lines(text):
    for line in text.splitlines():
        line = line.strip()
        if line and any(m in line for m in CALL_INDICATORS):
            intercepted_call_lines.put(line)


def send_at_command(command, wait=0.6, read_time=0.8):
    """AT-Befehl senden. Nur mit gehaltenem serial_lock aufrufen."""
    ser.write((command + "\r").encode())
    time.sleep(wait)
    response = ""
    deadline = time.time() + read_time
    while time.time() < deadline:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            response += chunk.decode(errors="ignore")
        else:
            time.sleep(0.05)
    # Angefangene Zeile noch zu Ende lesen, damit keine Meldung zerschnitten wird
    extra = time.time() + 0.5
    while response and not response.endswith("\n") and time.time() < extra:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            response += chunk.decode(errors="ignore")
    _extract_call_lines(response)
    return response


def modem_answer():
    try:
        with serial_lock:
            ser.write(b"ATA\r")
            time.sleep(1.0)
    except Exception as e:
        log("MODEM", f"Annehmen fehlgeschlagen: {e}")


def modem_hangup():
    try:
        with serial_lock:
            ser.write(b"AT+CHUP\r")
            time.sleep(0.3)
    except Exception as e:
        log("MODEM", f"Auflegen fehlgeschlagen: {e}")


# ─── Anrufverarbeitung ────────────────────────────────────────────────────────

_last_trigger = {}


def find_announcement():
    for ext in ANNOUNCEMENT_EXTS:
        path = os.path.join(AUDIO_PATH, f"announcement{ext}")
        if os.path.exists(path):
            return path
    return None


def play_announcement(s):
    path = find_announcement()
    if path:
        try:
            player.play_blocking(path, 60)
        except Exception as e:  # Player fehlt/defekt -> trotzdem sauber auflegen
            log("ANSAGE", f"Wiedergabe fehlgeschlagen: {e}")
    else:
        log("ANSAGE", f"Keine Ansagedatei – halte {s['announcement_hold_sec']}s")
        time.sleep(float(s["announcement_hold_sec"]))


# ─── Steuercodes (Tastentöne des Anrufers) ────────────────────────────────────

DTMF_RE = re.compile(r"\+(?:RX)?DTMF:\s*\"?([0-9*#A-D])")
CALL_END = ("NO CARRIER", "+CIEV: call,0", "VOICE CALL: END")


def check_call_pin(stored, pin):
    import hashlib
    import hmac
    if not stored or "$" not in stored:
        return False
    salt, digest = stored.split("$", 1)
    calc = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 50000).hex()
    return hmac.compare_digest(calc, digest)


def s_pin_mask():
    """Bei PIN-Pflicht die Ziffern nicht ins Log schreiben."""
    return bool(settings().get("dtmf_pin_required"))


def read_dtmf(timeout):
    """Tasten bis # lesen. Rückgabe (eingegebene Tasten oder None, aufgelegt?)."""
    keys = ""
    last_key, last_time = None, 0.0
    end = time.time() + timeout
    while time.time() < end:
        lines = []
        while True:
            try:
                lines.append(intercepted_call_lines.get_nowait())
            except queue.Empty:
                break
        with serial_lock:
            raw = ser.readline()
            if raw and not raw.endswith(b"\n"):
                raw += ser.readline()  # Zeile kam über die Lesezeitgrenze
        if raw:
            lines.append(raw.decode(errors="ignore").strip())
        for line in lines:
            if line and not DTMF_RE.search(line):
                log("MODEM", f"<< {line} (Anruf)")
            m = DTMF_RE.search(line)
            if m:
                key = m.group(1)
                # Manche SIM7600-Firmwares melden eine Taste doppelt
                if key == last_key and time.time() - last_time < 0.2:
                    continue
                last_key, last_time = key, time.time()
                log("DTMF", f"Taste {'*' if keys and s_pin_mask() else key}")
                if key == "#":
                    return keys, False
                keys += key
                if len(keys) > 20:
                    return keys, False
            elif any(x in line for x in CALL_END):
                return (keys or None), True
    return (keys or None), False


def send_tones(count):
    """Bestätigungstöne an den Anrufer (2 = OK, 4 = falsch)."""
    try:
        with serial_lock:
            for _ in range(count):
                r = send_at_command("AT+VTS=1", wait=0.35, read_time=0.05)
                if "ERROR" in r:
                    log("DTMF", f"Ton abgelehnt: {r.strip()}")
    except Exception as e:
        log("DTMF", f"Töne nicht gesendet: {e}")


def parse_code(keys, user, s):
    """Eingabe in Aktion übersetzen: ("trigger"|"stop"|None, Grund)."""
    if s.get("dtmf_pin_required"):
        if "*" not in keys:
            return None, "PIN fehlt"
        pin, code = keys.rsplit("*", 1)
        if not check_call_pin(user.get("call_pin"), pin):
            return None, "PIN falsch" if user.get("call_pin") else "keine PIN hinterlegt"
    else:
        code = keys.rsplit("*", 1)[-1]
    if code == str(s["dtmf_trigger_code"]):
        return "trigger", None
    if code == str(s["dtmf_stop_code"]):
        return "stop", None
    return None, "unbekannter Code"


def trigger_alarm(phone, user, s, via):
    """Zugeordnete Audiodateien abspielen (Sperrzeit/Ruhezeit beachten)."""
    key = normalize_phone(phone, s["country_code"])
    cooldown = float(s["caller_cooldown_sec"] or 0)
    if cooldown and time.time() - _last_trigger.get(key, 0) < cooldown:
        log("CALL", f"Sperrzeit aktiv für {user['name']}")
        log_call(phone, "cooldown", user=user)
        return
    audios = audio_for_user(user["id"])
    files = [os.path.join(AUDIO_PATH, a["filename"]) for a in audios]
    present = [f for f in files if os.path.exists(f)]
    if not present:
        status = "no_audio" if not audios else "missing_file"
        log("CALL", f"Kein Alarm – {status} für {user['name']}")
        log_call(phone, status, user=user)
        audit_event("Alarm NICHT ausgelöst", f"{user['name']} ({via}): {status}")
        return
    _last_trigger[key] = time.time()
    titles = ", ".join(a["title"] for a, f in zip(audios, files) if f in present)
    if in_quiet_hours(s):
        log("CALL", "Ruhezeit – keine lokale Wiedergabe")
        log_call(phone, "quiet", titles, user=user)
        return
    player.enqueue(titles, present, repeat=s["repeat_count"], pause=s["repeat_pause_sec"])
    log_call(phone, "accepted", titles, user=user)
    audit_event("Alarm ausgelöst", f"{user['name']} ({via}): {titles}")


def process_code_call(phone, user, s):
    call_active.set()
    try:
        _process_code_call(phone, user, s)
    finally:
        call_active.clear()


def _process_code_call(phone, user, s):
    if s["answer_delay_sec"]:
        time.sleep(float(s["answer_delay_sec"]))
    log("CALL", f"Angenommen – {user['name']}, warte auf Code")
    modem_answer()
    time.sleep(0.5)
    send_tones(1)  # Signal an den Anrufer: Code eingeben
    end = time.time() + float(s["dtmf_timeout_sec"])
    action, attempts, keys, hung = None, 0, None, False
    while not hung and time.time() < end:
        keys, hung = read_dtmf(end - time.time())
        if keys is None:
            break
        action, reason = parse_code(keys, user, s)
        if action:
            break
        attempts += 1
        log("DTMF", f"Falsche Eingabe von {user['name']}: {reason}")
        if attempts >= 3:
            break
        if not hung:
            send_tones(4)

    if action:
        if action == "trigger":
            # Alarm sofort starten, erst danach bestätigen und auflegen
            log("DTMF", f"Alarm per Code von {user['name']}")
            trigger_alarm(phone, user, s, "Code")
            send_tones(2)
            modem_hangup()
        else:
            send_tones(2)
            modem_hangup()
            log("DTMF", f"Stopp per Code von {user['name']}")
            playing = _get_state("now_playing")
            player.stop()
            log_call(phone, "stopped", (playing or {}).get("title"), user=user)
            audit_event("Alarm gestoppt", f"{user['name']} (Code)" + ("" if playing else " – es lief nichts"))
        return

    if not hung:
        if attempts:
            send_tones(4)
        modem_hangup()
    if attempts:
        log_call(phone, "wrong_code", user=user)
        audit_event("Falscher Steuercode", f"{user['name']}: {attempts} Fehlversuch(e)")
    elif s["dtmf_no_input"] == "trigger":
        log("DTMF", f"Keine Eingabe von {user['name']} – Alarm wird ausgelöst")
        trigger_alarm(phone, user, s, "Anruf ohne Code")
    else:
        log("DTMF", f"Keine Eingabe von {user['name']} – nichts ausgelöst")
        log_call(phone, "no_code", user=user)


def process_call(phone):
    s = settings()
    log("CALL", f"Eingehend: {phone}")
    user = find_user(phone, s["country_code"])

    if not user:
        if s["reject_unknown"]:
            log("CALL", f"Abgelehnt – unbekannt: {phone}")
            modem_hangup()
            log_call(phone, "rejected")
        else:
            log_call(phone, "ignored")
        return

    if s.get("dtmf_enabled"):
        process_code_call(phone, user, s)
        return

    key = normalize_phone(phone, s["country_code"])
    cooldown = float(s["caller_cooldown_sec"] or 0)
    if cooldown and time.time() - _last_trigger.get(key, 0) < cooldown:
        log("CALL", f"Sperrzeit aktiv für {user['name']} – nur aufgelegt")
        modem_hangup()
        log_call(phone, "cooldown", user=user)
        return

    audios = audio_for_user(user["id"])
    files = [os.path.join(AUDIO_PATH, a["filename"]) for a in audios]
    present = [f for f in files if os.path.exists(f)]
    if not present:
        modem_hangup()
        status = "no_audio" if not audios else "missing_file"
        log("CALL", f"Abgelehnt – {status} für {user['name']}")
        log_call(phone, status, user=user)
        return

    if s["answer_delay_sec"]:
        time.sleep(float(s["answer_delay_sec"]))

    if s["answer_mode"] == "announce":
        log("CALL", f"Angenommen – {user['name']}")
        modem_answer()
        # Ins Telefon spielen kann das Modem keine Datei – nur Leitung kurz halten
        time.sleep(float(s["announcement_hold_sec"]))
    modem_hangup()

    _last_trigger[key] = time.time()
    titles = ", ".join(a["title"] for a, f in zip(audios, files) if f in present)
    if in_quiet_hours(s):
        log("CALL", "Ruhezeit – keine lokale Wiedergabe")
        log_call(phone, "quiet", titles, user=user)
        return

    player.enqueue(titles, present, repeat=s["repeat_count"], pause=s["repeat_pause_sec"])
    log_call(phone, "accepted", titles, user=user)


# ─── Statusabfrage ────────────────────────────────────────────────────────────

SIM_STATUS_MAP = {
    "READY": "ready", "SIM PIN": "pin_required", "SIM PUK": "puk_required",
    "SIM PIN2": "pin2_required", "SIM PUK2": "puk2_required",
    "PH-SIM PIN": "phone_sim_pin_required", "NOT INSERTED": "not_inserted",
}
NETWORK_STATUS_MAP = {
    0: "not_registered", 1: "registered_home", 2: "searching",
    3: "registration_denied", 4: "unknown", 5: "registered_roaming",
}


def parse_cpin(r):
    m = re.search(r"\+CPIN:\s*([A-Z0-9 \-]+)", r)
    if not m:
        return None
    return SIM_STATUS_MAP.get(m.group(1).strip(), m.group(1).strip().lower())


def parse_creg(r):
    m = re.search(r"\+CREG:\s*\d+,\s*(\d+)", r)
    if not m:
        return None, None
    code = int(m.group(1))
    return code, NETWORK_STATUS_MAP.get(code, "unknown")


def parse_csq(r):
    m = re.search(r"\+CSQ:\s*(\d+),(\d+)", r)
    if not m:
        return None, None, None
    raw = int(m.group(1))
    if raw == 99:
        return raw, None, "no_signal"
    pct = min(100, round((raw / 31) * 100))
    quality = "excellent" if raw >= 20 else "good" if raw >= 15 else "fair" if raw >= 10 else "poor"
    return raw, pct, quality


def parse_cops(r):
    m = re.search(r'\+COPS:\s*\d+,\d+,"([^"]+)"', r)
    return m.group(1) if m else None


def poll_status_once():
    with serial_lock:
        sim_status = parse_cpin(send_at_command("AT+CPIN?"))
        net_code, net_status = parse_creg(send_at_command("AT+CREG?"))
        raw, percent, quality = parse_csq(send_at_command("AT+CSQ"))
        operator = None
        if net_code in (1, 5):
            operator = parse_cops(send_at_command("AT+COPS?", wait=0.8, read_time=1.2))
    update_modem_status(
        sim_status=sim_status, network_status_code=net_code, network_status=net_status,
        signal_raw=raw, signal_percent=percent, signal_quality=quality, operator=operator,
    )


def status_loop():
    time.sleep(10)
    while True:
        try:
            if ser is not None and not call_active.is_set():
                poll_status_once()
        except Exception as e:
            log("STATUS", f"Abfrage fehlgeschlagen: {e}")
        time.sleep(max(5, float(settings()["status_interval_sec"])))


# ─── SMS & Lebenszeichen ──────────────────────────────────────────────────────

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
_TRANSLIT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue",
                           "ß": "ss", "–": "-", "—": "-", "„": '"', "“": '"', "·": "-", "%": "%"})


def sms_text(text: str) -> bytes:
    """Auf sicheres ASCII bringen (GSM-Zeichensatz) und auf 160 Zeichen kürzen."""
    text = text.translate(_TRANSLIT).encode("ascii", "replace").decode()
    return text[:160].encode("ascii")


def _read_until(predicate, timeout):
    resp = ""
    end = time.time() + timeout
    while time.time() < end:
        chunk = ser.read(ser.in_waiting or 1)
        if chunk:
            resp += chunk.decode(errors="ignore")
            if predicate(resp):
                break
        else:
            time.sleep(0.05)
    _extract_call_lines(resp)
    return resp


def send_sms(number: str, text: str) -> bool:
    if ser is None:
        return False
    try:
        with serial_lock:
            send_at_command("AT+CMGF=1", wait=0.3, read_time=0.4)
            send_at_command('AT+CSCS="GSM"', wait=0.3, read_time=0.4)
            ser.write(f'AT+CMGS="{number}"\r'.encode())
            resp = _read_until(lambda r: ">" in r or "ERROR" in r, 8)
            if ">" not in resp:
                ser.write(b"\x1b")  # Eingabe abbrechen
                log("SMS", f"Kein Eingabe-Prompt für {number}: {resp.strip()[:80]}")
                return False
            ser.write(sms_text(text) + b"\x1a")
            # bis zur vollständigen Endzeile lesen ("OK" bzw. "+CMS ERROR: 500")
            resp = _read_until(lambda r: ("+CMGS" in r and "\nOK" in r)
                               or re.search(r"ERROR[^\r\n]*\r?\n", r), 60)
        ok = "+CMGS" in resp
        log("SMS", f"An {number}: {'gesendet' if ok else 'FEHLER ' + resp.strip()[:80]}")
        return ok
    except Exception as e:
        log("SMS", f"An {number} fehlgeschlagen: {e}")
        return False


def admin_numbers(s):
    return [normalize_phone(n, s["country_code"])
            for n in re.split(r"[,;\n]+", s.get("admin_numbers") or "") if n.strip()]


def next_alive_text(s, now):
    if s["alive_day"] == "daily":
        return f"morgen {s['alive_time']}"
    target = int(s["alive_day"])
    days = (target - now.weekday()) % 7 or 7
    nxt = now + timedelta(days=days)
    return f"{WEEKDAYS[target]} {nxt:%d.%m.} {s['alive_time']}"


def status_text(kind):
    s = settings()
    now = datetime.now()
    try:
        conn = db_conn()
        m = dict(conn.execute("SELECT * FROM modem_status WHERE id=1").fetchone() or {})
        since = (now - timedelta(days=7)).isoformat()
        calls = conn.execute("SELECT COUNT(*) FROM call_log WHERE call_time >= ?", (since,)).fetchone()[0]
        played = conn.execute("SELECT COUNT(*) FROM call_log WHERE call_time >= ? AND status='accepted'",
                              (since,)).fetchone()[0]
        conn.close()
    except sqlite3.Error:
        m, calls, played = {}, "?", "?"
    sim = "OK" if m.get("sim_status") == "ready" else (m.get("sim_status") or "?")
    net = m.get("operator") or m.get("network_status") or "?"
    sig = f"{m['signal_percent']}%" if m.get("signal_percent") is not None else "?"
    head = {"alive": "OK", "test": "TEST", "restart": "NEUSTART"}[kind]
    text = (f"{s['device_name']} {head} {now:%d.%m. %H:%M}: Signal {sig}, Netz {net}, SIM {sim}. "
            f"7 Tage: {calls} Anrufe, {played} abgespielt.")
    if s["alive_enabled"]:
        text += f" Naechste Meldung {next_alive_text(s, now)}."
    return text


_sms_busy = threading.Lock()


def send_status_sms(kind, cmd_id=None):
    """Statusmeldung an alle Empfänger; Ergebnis in engine_state (und ggf. im Auftrag)."""
    with _sms_busy:
        s = settings()
        numbers = admin_numbers(s)
        text = status_text(kind)
        results = [{"number": n, "ok": send_sms(n, text)} for n in numbers]
        ok = sum(r["ok"] for r in results)
        set_state("alive_last", {
            "at": datetime.now().isoformat(timespec="seconds"), "kind": kind,
            "slot": _alive_slot(s, datetime.now()) if kind == "alive" else None,
            "results": results, "ok": ok, "total": len(results), "text": text,
        })
        label = {"alive": "Lebenszeichen-SMS", "test": "Test-SMS", "restart": "Neustart-SMS"}[kind]
        audit_event(f"{label} gesendet", f"{ok} von {len(numbers)} zugestellt: " + ", ".join(
            f"{r['number']} {'OK' if r['ok'] else 'FEHLER'}" for r in results))
        if cmd_id is not None:
            result = "no_numbers" if not numbers else f"sent {ok}/{len(numbers)}"
            db_exec("UPDATE engine_commands SET result=? WHERE id=?", (result, cmd_id))
        return ok


def _alive_slot(s, now):
    return f"{now:%Y-%m-%d} {s['alive_time']}"


def _get_state(key):
    try:
        conn = db_conn()
        row = conn.execute("SELECT value FROM engine_state WHERE key=?", (key,)).fetchone()
        conn.close()
        return json.loads(row["value"]) if row and row["value"] else None
    except (sqlite3.Error, ValueError):
        return None


def alive_due(s, now):
    """Ist jetzt ein Lebenszeichen fällig, das noch nicht gesendet wurde?"""
    if not s.get("alive_enabled") or not admin_numbers(s):
        return False
    if s["alive_day"] != "daily" and str(now.weekday()) != str(s["alive_day"]):
        return False
    if now.strftime("%H:%M") < s["alive_time"]:
        return False
    last = _get_state("alive_last_slot")
    return last != _alive_slot(s, now)


def check_alive():
    s = settings()
    now = datetime.now()
    if alive_due(s, now) and not _sms_busy.locked() and not call_active.is_set():
        # Slot sofort merken: bei Fehlschlag kein Dauerversand, die fehlende
        # SMS ist ja gerade das Warnsignal.
        set_state("alive_last_slot", _alive_slot(s, now))
        log("SMS", "Lebenszeichen fällig")
        threading.Thread(target=send_status_sms, args=("alive",), daemon=True).start()


def restart_notice():
    """Nach dem Start melden, sobald SIM und Netz bereit sind (max. 10 Min. warten)."""
    s = settings()
    if not s.get("notify_restart") or not admin_numbers(s):
        return
    end = time.time() + 600
    while time.time() < end:
        try:
            conn = db_conn()
            m = conn.execute("SELECT sim_status, network_status_code FROM modem_status WHERE id=1").fetchone()
            conn.close()
            if m and m["sim_status"] == "ready" and m["network_status_code"] in (1, 5):
                send_status_sms("restart")
                return
        except sqlite3.Error:
            pass
        time.sleep(10)
    log("SMS", "Neustart-Meldung nicht gesendet: SIM/Netz nicht bereit")
    audit_event("Neustart-SMS nicht gesendet", "SIM/Netz 10 Minuten nach dem Start nicht bereit")


# ─── Aufträge aus der Web-Oberfläche ──────────────────────────────────────────

def handle_pin():
    conn = db_conn()
    row = conn.execute("SELECT pin FROM pin_request WHERE id=1 AND processed=0").fetchone()
    conn.close()
    if not row or not row["pin"] or ser is None:
        return
    log("PIN", "PIN wird an das Modem gesendet")
    with serial_lock:
        resp = send_at_command(f'AT+CPIN="{row["pin"]}"', wait=1.0, read_time=2.0)
    result = "ok" if "OK" in resp else "error" if "ERROR" in resp else "unknown"
    db_exec("UPDATE pin_request SET processed=1, result=?, pin=NULL WHERE id=1", (result,))
    log("PIN", f"Ergebnis: {result}")
    audit_event("SIM-PIN an Modem übergeben", {"ok": "akzeptiert", "error": "abgelehnt"}.get(result, result))


def handle_commands():
    conn = db_conn()
    rows = conn.execute(
        "SELECT id, type, payload FROM engine_commands WHERE processed=0 ORDER BY id").fetchall()
    conn.close()
    for r in rows:
        try:
            payload = json.loads(r["payload"] or "{}")
        except ValueError:
            payload = {}
        result = "unknown_command"
        if r["type"] == "play":
            name = os.path.basename(payload.get("filename", ""))
            path = os.path.join(AUDIO_PATH, name)
            if name and os.path.exists(path):
                player.enqueue(payload.get("title") or name, [path], source="test")
                result = "queued"
            else:
                result = "file_missing"
        elif r["type"] == "stop":
            player.stop()
            result = "stopped"
        elif r["type"] == "send_test_sms":
            # Erst als laufend markieren, dann im Hintergrund senden; das
            # Ergebnis überschreibt danach "running".
            db_exec("UPDATE engine_commands SET processed=1, result='running' WHERE id=?", (r["id"],))
            threading.Thread(target=send_status_sms, args=("test", r["id"]), daemon=True).start()
            log("WEB", "Auftrag send_test_sms gestartet")
            continue
        db_exec("UPDATE engine_commands SET processed=1, result=? WHERE id=?", (result, r["id"]))
        log("WEB", f"Auftrag {r['type']}: {result}")


def cleanup_logs():
    days = int(settings().get("log_retention_days") or 0)
    if days > 0:
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        db_exec("DELETE FROM call_log WHERE call_time < ?", (cutoff,))


def housekeeping_loop():
    last_devices = last_cleanup = 0.0
    while True:
        try:
            now = time.time()
            set_state("heartbeat", {"modem_connected": ser is not None})
            if now - last_devices > 300:
                set_state("audio_devices", list_audio_devices())
                last_devices = now
            if now - last_cleanup > 3600:
                cleanup_logs()
                last_cleanup = now
            handle_pin()
            handle_commands()
            check_alive()
        except Exception as e:
            log("ENGINE", f"Hintergrundfehler: {e}")
        time.sleep(1)


# ─── Anruf-Listener ───────────────────────────────────────────────────────────

def listen():
    modem_connect()
    state = {"pending_ring": False, "last_ring_time": 0.0}

    def handle_line(line, source):
        log("MODEM", f"<< {line} ({source})")
        if "RING" in line or "+CRING:" in line:
            now = time.time()
            if now - state["last_ring_time"] > 2:
                state["pending_ring"] = True
                state["last_ring_time"] = now
        if "+CLIP:" in line and state["pending_ring"]:
            state["pending_ring"] = False
            try:
                number = line.split('"')[1]
            except IndexError:
                log("CLIP", f"Nicht lesbar: {line}")
                return
            try:
                process_call(number)
            except Exception as e:
                log("CALL", f"Fehler bei der Verarbeitung: {e} – lege auf")
                modem_hangup()
        if "NO CARRIER" in line or "+CIEV: call,0" in line:
            state["pending_ring"] = False

    while True:
        try:
            while True:
                try:
                    handle_line(intercepted_call_lines.get_nowait(), "abgefangen")
                except queue.Empty:
                    break
            with serial_lock:
                raw = ser.readline()
            if not raw:
                continue
            line = raw.decode(errors="ignore").strip()
            if line:
                handle_line(line, "direkt")
        except serial.SerialException as e:
            log("MODEM", f"Serieller Fehler: {e} – verbinde neu")
            audit_event("Modem-Verbindung verloren", str(e)[:200])
            update_modem_status(connected=0)
            modem_connect()
        except Exception as e:
            log("ENGINE", f"Unerwarteter Fehler: {e}")
            time.sleep(1)


if __name__ == "__main__":
    log("ENGINE", f"Callbox Call Engine {VERSION} – Modem {MODEM_PORT}, Audio {AUDIO_PATH}, "
                  f"Player {'sox' if HAS_SOX else 'mpg123/aplay/ogg123'}")
    wait_for_db()
    set_state("version", VERSION)
    set_state("started_at", datetime.now().isoformat(timespec="seconds"))
    audit_event("Call-Engine gestartet", f"Version {VERSION}, Modem {MODEM_PORT}")
    set_state("now_playing", None)
    threading.Thread(target=housekeeping_loop, daemon=True).start()
    threading.Thread(target=status_loop, daemon=True).start()
    threading.Thread(target=restart_notice, daemon=True).start()
    listen()
