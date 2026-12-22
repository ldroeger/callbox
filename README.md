# 📞 Callbox

> GSM/LTE-Anrufsteuerung für den Raspberry Pi – mit Web-Oberfläche für alle Einstellungen

Callbox erkennt eingehende Anrufe auf einer SIM-Karte, prüft die Rufnummer gegen eine Nutzerliste und spielt die zugeordneten Audiodateien über den Lautsprecher ab. Unbekannte Nummern werden abgelehnt. Alles – Nutzer, Audio, Zuordnung, Verhalten, Lautstärke, Ruhezeiten, Zugangsdaten – wird im Browser verwaltet und wirkt **sofort, ohne Neustart**.

---

## 🚀 Installation

```bash
curl -fsSL https://raw.githubusercontent.com/ldroeger/callbox/main/install.sh -o /tmp/callbox_install.sh
sudo bash /tmp/callbox_install.sh
```

Der Installer
1. installiert Docker **inkl. Compose v2** (offizielles Paket – das Debian-Paket `docker-compose` reicht nicht),
2. klont das Repository nach `/opt/callbox`,
3. startet den Setup-Assistenten (Modem-Anschluss, Audio-Gerät, Zugang, Hotspot),
4. baut die Container – **bricht mit klarer Meldung ab, wenn der Build fehlschlägt**,
5. prüft, ob die Web-Oberfläche antwortet, und richtet den Autostart ein.

Einen anderen Branch testen: `sudo CALLBOX_BRANCH=<branch> bash /tmp/callbox_install.sh`

---

## 🧰 Hardware

| Komponente | Empfehlung |
|---|---|
| Computer | Raspberry Pi 4 (2–4 GB RAM) |
| Modem | Waveshare SIM7600E-H LTE HAT |
| Audio | USB-Soundkarte **oder** DAC-HAT |
| Lautsprecher | Aktivlautsprecher (3,5 mm) |
| Speicher | 32 GB microSD (Industrial) oder USB-SSD |

**SIM-Karte:** muss Sprachtelefonie (Voice) und Rufnummernanzeige (CLIP) unterstützen.

---

## 🌐 Web-Oberfläche

Erreichbar unter `http://<Pi-IP>:3000` bzw. `http://<hostname>.local:3000`.

| Seite | Inhalt |
|---|---|
| **Übersicht** | Anrufe heute, 14-Tage-Diagramm, letzte Anrufe, Modem (Signal, Netz, SIM, PIN-Eingabe), Hotspot, Einrichtungs-Checkliste |
| **Nutzer** | Anlegen, bearbeiten, aktiv/inaktiv, Notiz, Audio direkt zuordnen, Anrufzähler |
| **Audio** | Telefonansage und Audiodateien hochladen, **im Browser anhören**, **auf der Callbox testen**, umbenennen |
| **Zuordnung** | Matrix Nutzer × Audio per Klick |
| **Protokoll** | Filter nach Ergebnis/Zeitraum, Suche, **CSV-Export** |
| **Einstellungen** | Alle Verhaltensoptionen (siehe unten) – sofort aktiv |
| **Audit & Doku** | Änderungsprotokoll (wer, wann, was, von wo – nicht löschbar), CSV-Export, **Anlagendokumentation** zum Drucken/als PDF mit Prüfvermerk |
| **System** | Gerät, Laufzeit, Temperatur, Speicher, Engine-Status, **Benutzername/Passwort ändern** |

### Einstellungen (in der Web-Oberfläche)

| Bereich | Optionen |
|---|---|
| Anrufe | Unbekannte ablehnen · Annehmen + Ansage **oder** direkt auflegen (kostenlos für Anrufer) · Verzögerung · Haltezeit · Sperrzeit pro Anrufer |
| Rufnummern | Landesvorwahl – `0170…`, `+49170…` und `0049170…` gelten als dieselbe Nummer |
| Wiedergabe | Ausgabegerät (Liste vom Gerät) · Mono/Stereo · Lautstärke 0–150 % · Wiederholungen · Pause · Maximaldauer |
| Ruhezeiten | Zeitraum, in dem Anrufe protokolliert, aber nichts abgespielt wird |
| Steuercodes | Anrufen und per Tastatur `1#` (Alarm) bzw. `0#` (Stopp) tippen · optional persönliche PIN (`4711*1#`) · Bestätigungstöne · Verhalten ohne Eingabe |
| Überwachung | Lebenszeichen-SMS (z. B. jeden Montag 08:00) · Empfänger · Neustart-Meldung · Test-SMS-Knopf |
| Modem | Abfrageintervall |
| System | Gerätename · Aufbewahrung des Protokolls |

Beim Update von v2 werden die bisherigen Werte aus der `.env` übernommen.

---

## 🔐 Zugriff: Hotspot + LAN

Im Setup-Assistenten wählbar (`ACCESS_MODE`):

| Modus | Verhalten |
|---|---|
| `both` (Standard) | Eigenes WPA2-WLAN der Callbox ist **immer an** (Zugang vor Ort), zusätzlich über das **LAN-Kabel** erreichbar, wenn vorhanden. Alle anderen Wege (z. B. mobile Daten) sind gesperrt. |
| `hotspot` | Nur aus dem Callbox-WLAN; aus dem LAN kommt „Kein Zugriff“. |
| `network` | Ohne Sperre; Hotspot startet nur, wenn kein Netz da ist. |

- Umsetzung doppelt: Firewall-Regeln (`callbox-firewall.service`) und Sperre in nginx.
- Hotspot-Passwort mind. 12 Zeichen oder zufällig erzeugt; der Hotspot lässt sich in der Oberfläche nicht abschalten.
- Optional SSH auf die erlaubten Wege beschränken (`LOCK_SSH="true"`).

Umstellen: `sudo bash /opt/callbox/scripts/reconfigure.sh`

## 📟 Lebenszeichen per SMS

Die Box schickt zum eingestellten Termin (Standard: montags 08:00) eine SMS mit Signal, Netz, SIM-Status und Anrufen der letzten 7 Tage an die Verantwortlichen. **Kommt die SMS nicht, ist die Box oder der Mobilfunkweg gestört.** Nach einem Neustart (z. B. Stromausfall) kommt zusätzlich eine Neustart-Meldung.

---

## ⚙️ Anruf-Ablauf

```
Anruf (+CLIP) ─► Nummer normalisieren ─► aktiver Nutzer?
                                           │ nein ─► ablehnen (oder klingeln lassen) · „Abgelehnt“
                                           ▼ ja
                                    Sperrzeit aktiv? ─► auflegen · „Sperrzeit“
                                           ▼
                                    Audio zugeordnet? ─► nein: auflegen · „Kein Audio“
                                           ▼
                        Modus „Ansage“: annehmen, Ansage, auflegen
                        Modus „Auflegen“: direkt auflegen
                                           ▼
                        Ruhezeit? ─► „Ruhezeit“ (nichts abspielen)
                                           ▼
                        Audiodateien abspielen (Lautstärke, Wiederholungen) · „Abgespielt“
```

---

## 🔧 Konfiguration auf dem Gerät

In der `.env` stehen nur noch Hardware und Zugang:

```env
CONNECTION_MODE="usb"          # usb (UART-Jumper A) oder gpio (Jumper B)
MODEM_PORT="/dev/ttyUSB2"      # oder /dev/serial0; auch socket://host:port (ser2net)
MODEM_DEVICE="/dev/ttyUSB2"    # wird automatisch gesetzt (aufgelöster Gerätepfad)
AUDIO_DEVICE="default"         # Startwert, danach in der Web-Oberfläche wählbar
ADMIN_USER="admin"             # Startwert, danach unter „System“ änderbar
ADMIN_PASS="…"
SECRET_KEY="…"
WEB_PORT="3000"                # optional
```

Hardware neu einrichten: `sudo bash /opt/callbox/scripts/reconfigure.sh`

### USB oder GPIO-UART

| Jumper | Verbindung | Modem-Port |
|---|---|---|
| **A** | USB (Micro-USB-Kabel HAT → Pi) | `/dev/ttyUSB2` |
| **B** | GPIO-UART | `/dev/serial0` |

Für GPIO-UART in `/boot/firmware/config.txt` `enable_uart=1` und `dtoverlay=disable-bt` setzen, `sudo systemctl disable hciuart`, neu starten.

---

## 📋 Befehle

```bash
cd /opt/callbox
docker compose ps                    # Status
docker compose logs -f call-engine   # Anrufe live mitverfolgen
sudo systemctl restart callbox       # Neustart
sudo bash scripts/update.sh          # Update
```

---

## 🧪 Testen ohne Hardware

Ein Modem-Simulator ersetzt das SIM7600; der End-to-End-Test spielt über die echte Web-Schnittstelle alle Fälle durch (Login, Einstellungen, PIN, bekannte/unbekannte Anrufer, Ansage-/Auflegemodus, Sperrzeit, Ruhezeit, Testwiedergabe, Export, Passwortänderung):

```bash
docker compose -f tests/docker-compose.test.yml up -d --build
python3 tests/e2e_test.py
docker compose -f tests/docker-compose.test.yml down -v
```

Läuft auch automatisch in der GitHub-CI.

Oberfläche entwickeln: `cd frontend && npm install && CALLBOX_API=http://<pi>:8000 npm run dev`
(auf dem Pi ist das Backend nur lokal erreichbar – dafür z. B. per `ssh -L 8000:localhost:8000 pi@<pi>` tunneln).

---

## 📁 Aufbau

```
callbox/
├── install.sh                 Installer
├── docker-compose.yml         statisch, liest .env
├── backend/                   FastAPI: REST-API, Einstellungen, Auth
│   ├── main.py  db.py  auth.py
│   └── settings_schema.py     alle Web-Einstellungen an einer Stelle
├── engine/call_engine.py      Modem, Anrufe, Wiedergabe (sox)
├── frontend/                  React + Vite, ausgeliefert über nginx (/api → Backend)
├── scripts/                   Assistent, Update, Hotspot, lib.sh
└── tests/                     Modem-Simulator, E2E-Test
```

---

## 🔒 Sicherheit

- Passwort wird nach der ersten Änderung gehasht (PBKDF2) in der Datenbank gespeichert; Hinweis, solange das Standardpasswort aktiv ist
- Backend nur lokal erreichbar, Zugriff ausschließlich über die Web-Oberfläche
- Fehlt ein `SECRET_KEY`, wird ein zufälliger erzeugt und gespeichert
- Für Fernzugriff VPN (z. B. WireGuard) statt Portfreigabe

---

## 🐛 Fehlerbehebung

- **„Engine offline“ in der Oberfläche:** `docker compose logs call-engine` – meist ist das Modem-Gerät nicht vorhanden (`ls -la /dev/ttyUSB*`, `lsusb`).
- **Kein Ton:** unter *Audio* → „Auf Callbox“ testen; unter *Einstellungen → Wiedergabe* das richtige Ausgabegerät wählen.
- **Keine Rufnummer erkannt:** SIM muss CLIP unterstützen; Landesvorwahl unter *Einstellungen → Rufnummern* prüfen.
- **Installation bricht beim Build ab:** Ausgabe lesen; `docker compose version` muss v2 melden.

---

MIT License
