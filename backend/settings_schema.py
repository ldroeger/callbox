"""
Zentrale Definition aller Einstellungen, die über die Web-Oberfläche
geändert werden können.

Die Werte liegen in der SQLite-Tabelle `settings` (key -> JSON-Wert).
Die Call-Engine liest sie zur Laufzeit; Änderungen wirken ohne Neustart.

Beim ersten Start werden fehlende Werte aus der alten .env übernommen
(`env`), damit bestehende Installationen ihre Konfiguration behalten.
"""

GROUPS = [
    {"id": "calls",    "label": "Anrufe",          "icon": "phone"},
    {"id": "numbers",  "label": "Rufnummern",      "icon": "hash"},
    {"id": "playback", "label": "Wiedergabe",      "icon": "speaker"},
    {"id": "quiet",    "label": "Ruhezeiten",      "icon": "moon"},
    {"id": "codes",    "label": "Steuercodes",     "icon": "hash"},
    {"id": "monitor",  "label": "Überwachung",     "icon": "shield"},
    {"id": "modem",    "label": "Modem",           "icon": "antenna"},
    {"id": "system",   "label": "System",          "icon": "gear"},
]

SCHEMA = [
    # ─── Anrufe ──────────────────────────────────────────────────────────────
    {
        "key": "reject_unknown", "group": "calls", "type": "bool", "default": True,
        "env": "REJECT_UNKNOWN",
        "label": "Unbekannte Nummern ablehnen",
        "help": "Anrufe von Nummern, die nicht in der Nutzerliste stehen, werden sofort aufgelegt. "
                "Ausgeschaltet klingelt es beim Anrufer einfach weiter.",
    },
    {
        "key": "answer_mode", "group": "calls", "type": "select", "default": "announce",
        "label": "Verhalten bei bekannten Anrufern",
        "options": [
            {"value": "announce", "label": "Annehmen, kurz halten, auflegen"},
            {"value": "hangup",   "label": "Nicht annehmen, direkt auflegen (kostenlos für Anrufer)"},
        ],
        "help": "Bei „Annehmen“ merkt der Anrufer an der zustande gekommenen Verbindung, dass die Box reagiert hat. "
                "Bei „Direkt auflegen“ entsteht keine Verbindung und keine Kosten. "
                "Die Durchsage läuft in beiden Fällen über die Lautsprecher vor Ort.",
    },
    {
        "key": "answer_delay_sec", "group": "calls", "type": "number", "default": 0,
        "min": 0, "max": 30, "step": 0.5, "unit": "s",
        "label": "Verzögerung vor dem Annehmen/Auflegen",
        "help": "Wartezeit nach dem Erkennen der Rufnummer. Nützlich, damit der Anrufer hört, dass es klingelt.",
    },
    {
        "key": "announcement_hold_sec", "group": "calls", "type": "number", "default": 4,
        "env": "ANNOUNCEMENT_DURATION_SEC",
        "min": 0, "max": 30, "step": 0.5, "unit": "s",
        "label": "Haltezeit nach dem Annehmen",
        "help": "Wie lange die Leitung offen bleibt, bevor die Box auflegt.",
    },
    {
        "key": "caller_cooldown_sec", "group": "calls", "type": "number", "default": 0,
        "min": 0, "max": 3600, "step": 5, "unit": "s",
        "label": "Sperrzeit pro Anrufer",
        "help": "Ruft dieselbe Nummer innerhalb dieser Zeit erneut an, wird nur aufgelegt und nichts abgespielt. 0 = aus.",
    },

    # ─── Rufnummern ──────────────────────────────────────────────────────────
    {
        "key": "country_code", "group": "numbers", "type": "text", "default": "49",
        "pattern": r"^\d{1,4}$",
        "label": "Landesvorwahl",
        "help": "Ohne „+“. Damit werden 0170…, +49170… und 0049170… als dieselbe Nummer erkannt.",
    },

    # ─── Wiedergabe ──────────────────────────────────────────────────────────
    {
        "key": "audio_device", "group": "playback", "type": "audio_device", "default": "default",
        "env": "AUDIO_DEVICE",
        "label": "Ausgabegerät",
        "help": "ALSA-Gerät für den Lautsprecher. Die Liste kommt direkt von der Call-Engine.",
    },
    {
        "key": "audio_channels", "group": "playback", "type": "select", "default": "stereo",
        "env": "AUDIO_CHANNELS",
        "options": [
            {"value": "stereo", "label": "Stereo"},
            {"value": "mono",   "label": "Mono (auf beide Kanäle gemischt)"},
        ],
        "label": "Kanäle",
        "help": "Mono reicht für Sprachansagen und ist sinnvoll bei nur einem Lautsprecher.",
    },
    {
        "key": "volume", "group": "playback", "type": "range", "default": 100,
        "min": 0, "max": 150, "step": 5, "unit": "%",
        "label": "Lautstärke",
        "help": "Software-Lautstärke der lokalen Wiedergabe. Über 100 % wird verstärkt (kann verzerren).",
    },
    {
        "key": "repeat_count", "group": "playback", "type": "number", "default": 1,
        "min": 1, "max": 10, "step": 1, "unit": "×",
        "label": "Wiederholungen",
        "help": "Wie oft die zugewiesene Audiodatei pro Anruf abgespielt wird.",
    },
    {
        "key": "repeat_pause_sec", "group": "playback", "type": "number", "default": 1,
        "min": 0, "max": 60, "step": 0.5, "unit": "s",
        "label": "Pause zwischen Wiederholungen",
    },
    {
        "key": "max_playback_sec", "group": "playback", "type": "number", "default": 180,
        "min": 5, "max": 1800, "step": 5, "unit": "s",
        "label": "Maximale Wiedergabedauer",
        "help": "Sicherheitsgrenze pro Datei, danach wird die Wiedergabe abgebrochen.",
    },

    # ─── Ruhezeiten ──────────────────────────────────────────────────────────
    {
        "key": "quiet_enabled", "group": "quiet", "type": "bool", "default": False,
        "label": "Ruhezeit aktiv",
        "help": "In der Ruhezeit werden Anrufe wie gewohnt behandelt und protokolliert, "
                "aber nichts über den Lautsprecher abgespielt.",
    },
    {
        "key": "quiet_start", "group": "quiet", "type": "time", "default": "22:00",
        "label": "Beginn",
    },
    {
        "key": "quiet_end", "group": "quiet", "type": "time", "default": "07:00",
        "label": "Ende",
    },

    # ─── Steuercodes (Telefontastatur / DTMF) ────────────────────────────────
    {
        "key": "dtmf_enabled", "group": "codes", "type": "bool", "default": False,
        "label": "Steuercodes per Telefontastatur",
        "help": "Die Callbox nimmt Anrufe berechtigter Nummern an und wartet auf einen Code mit # am Ende: "
                "z. B. 1# löst den Alarm aus, 0# stoppt ihn. Zwei Töne bestätigen, vier Töne = falsch. "
                "Ersetzt die Einstellung „Verhalten bei bekannten Anrufern“.",
    },
    {
        "key": "dtmf_trigger_code", "group": "codes", "type": "text", "default": "1",
        "pattern": r"^\d{1,6}$", "label": "Code „Alarm auslösen“",
        "help": "1–6 Ziffern, beim Anruf mit # abschließen.",
    },
    {
        "key": "dtmf_stop_code", "group": "codes", "type": "text", "default": "0",
        "pattern": r"^\d{1,6}$", "label": "Code „Stopp / Entwarnung“",
        "help": "Stoppt die laufende Durchsage sofort – von jeder berechtigten Nummer aus.",
    },
    {
        "key": "dtmf_pin_required", "group": "codes", "type": "bool", "default": False,
        "label": "Persönliche PIN verlangen",
        "help": "Dann wird PIN * Code # eingegeben, z. B. 4711*1#. Die PIN wird pro Nutzer festgelegt; "
                "Nutzer ohne PIN können dann nichts auslösen.",
    },
    {
        "key": "dtmf_timeout_sec", "group": "codes", "type": "number", "default": 10,
        "min": 5, "max": 60, "step": 1, "unit": "s",
        "label": "Wartezeit auf die Eingabe",
    },
    {
        "key": "dtmf_no_input", "group": "codes", "type": "select", "default": "trigger",
        "label": "Ohne Eingabe",
        "options": [
            {"value": "trigger", "label": "Alarm auslösen"},
            {"value": "nothing", "label": "Nichts tun"},
        ],
        "help": "Was passiert, wenn der Anrufer innerhalb der Wartezeit keinen Code eingibt oder vorher auflegt. "
                "„Alarm auslösen“ hilft, wenn in der Notsituation niemand tippen kann.",
    },

    # ─── Überwachung ─────────────────────────────────────────────────────────
    {
        "key": "alive_enabled", "group": "monitor", "type": "bool", "default": False,
        "label": "Lebenszeichen per SMS",
        "help": "Die Callbox schickt regelmäßig eine SMS mit ihrem Zustand. Bleibt sie aus, "
                "ist die Box oder der Mobilfunkweg gestört – dann muss jemand nachsehen.",
    },
    {
        "key": "alive_day", "group": "monitor", "type": "select", "default": "0",
        "label": "Wann",
        "options": [
            {"value": "0", "label": "Montags"}, {"value": "1", "label": "Dienstags"},
            {"value": "2", "label": "Mittwochs"}, {"value": "3", "label": "Donnerstags"},
            {"value": "4", "label": "Freitags"}, {"value": "5", "label": "Samstags"},
            {"value": "6", "label": "Sonntags"}, {"value": "daily", "label": "Täglich"},
        ],
    },
    {
        "key": "alive_time", "group": "monitor", "type": "time", "default": "08:00",
        "label": "Uhrzeit",
    },
    {
        "key": "admin_numbers", "group": "monitor", "type": "phone_list", "default": "",
        "label": "Empfänger",
        "help": "Rufnummern der Verantwortlichen, getrennt durch Komma (höchstens 10).",
    },
    {
        "key": "notify_restart", "group": "monitor", "type": "bool", "default": True,
        "label": "Neustart melden",
        "help": "SMS an die Empfänger, sobald die Callbox nach einem Neustart (z. B. Stromausfall) wieder bereit ist.",
    },

    # ─── Modem ───────────────────────────────────────────────────────────────
    {
        "key": "status_interval_sec", "group": "modem", "type": "number", "default": 15,
        "env": "STATUS_INTERVAL_SECONDS",
        "min": 5, "max": 600, "step": 5, "unit": "s",
        "label": "Abfrageintervall Modemstatus",
        "help": "Wie oft Signal, Netz und SIM-Status abgefragt werden.",
    },

    # ─── System ──────────────────────────────────────────────────────────────
    {
        "key": "device_name", "group": "system", "type": "text", "default": "Callbox",
        "pattern": r"^.{1,40}$",
        "label": "Gerätename",
        "help": "Wird in der Kopfzeile und im Browser-Tab angezeigt.",
    },
    {
        "key": "log_retention_days", "group": "system", "type": "number", "default": 30,
        "env": "LOG_RETENTION_DAYS",
        "min": 0, "max": 3650, "step": 1, "unit": "Tage",
        "label": "Protokoll aufbewahren",
        "help": "Ältere Einträge werden automatisch gelöscht. 0 = unbegrenzt.",
    },
]

BY_KEY = {s["key"]: s for s in SCHEMA}


def _env_value(spec, raw: str):
    """Convert a legacy .env string into the setting's type."""
    t = spec["type"]
    if t == "bool":
        return raw.strip().lower() in ("1", "true", "yes", "ja", "on")
    if t in ("number", "range"):
        try:
            return float(raw) if "." in raw else int(raw)
        except ValueError:
            return spec["default"]
    return raw


def env_default(spec, environ):
    if spec.get("env") and environ.get(spec["env"]) not in (None, ""):
        return _env_value(spec, environ[spec["env"]])
    return spec["default"]


def validate(key: str, value):
    """Return the cleaned value or raise ValueError with a German message."""
    import re
    spec = BY_KEY.get(key)
    if not spec:
        raise ValueError(f"Unbekannte Einstellung: {key}")
    t = spec["type"]
    label = spec["label"]

    if t == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{label}: Ja/Nein erwartet")
        return value

    if t in ("number", "range"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{label}: Zahl erwartet")
        if value < spec.get("min", float("-inf")) or value > spec.get("max", float("inf")):
            raise ValueError(f"{label}: muss zwischen {spec['min']} und {spec['max']} liegen")
        return int(value) if float(value).is_integer() else float(value)

    if t == "select":
        allowed = [o["value"] for o in spec["options"]]
        if value not in allowed:
            raise ValueError(f"{label}: ungültige Auswahl")
        return value

    if t == "time":
        if not isinstance(value, str) or not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", value):
            raise ValueError(f"{label}: Uhrzeit im Format HH:MM erwartet")
        return value

    if t == "phone_list":
        if not isinstance(value, str):
            raise ValueError(f"{label}: Text erwartet")
        numbers = [n.strip() for n in re.split(r"[,;\n]+", value) if n.strip()]
        if len(numbers) > 10:
            raise ValueError(f"{label}: höchstens 10 Nummern")
        for n in numbers:
            if not re.match(r"^\+?[\d\s/()\-]{3,25}$", n):
                raise ValueError(f"{label}: ungültige Nummer „{n}“")
        return ", ".join(numbers)

    if t in ("text", "audio_device"):
        if not isinstance(value, str):
            raise ValueError(f"{label}: Text erwartet")
        value = value.strip()
        if t == "audio_device" and not re.match(r"^[\w:,.=\-]{1,80}$", value):
            raise ValueError(f"{label}: ungültiger Gerätename")
        if spec.get("pattern") and not re.match(spec["pattern"], value):
            raise ValueError(f"{label}: ungültiges Format")
        return value

    raise ValueError(f"{label}: unbekannter Typ")
