#!/bin/bash
# Gemeinsame Hilfsfunktionen für install.sh, update.sh und reconfigure.sh

# Docker mit Compose v2 sicherstellen. Die Debian-Pakete docker.io/docker-compose
# liefern oft nur das alte "docker-compose" (v1) – alle Callbox-Skripte nutzen
# aber "docker compose" (v2). Dann wird das offizielle Docker-Paket installiert.
ensure_docker() {
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    return 0
  fi
  echo "[i] Installiere Docker inkl. Compose-Plugin (offizielles Paket) ..."
  if command -v docker >/dev/null 2>&1; then
    # Vorhandenes docker.io durch das offizielle Paket ersetzen
    apt-get remove -y -qq docker.io docker-compose >/dev/null 2>&1 || true
  fi
  curl -fsSL https://get.docker.com -o /tmp/get-docker.sh
  sh /tmp/get-docker.sh
  rm -f /tmp/get-docker.sh
  systemctl enable docker --quiet 2>/dev/null || true
  systemctl start docker
  if ! docker compose version >/dev/null 2>&1; then
    echo "[!] docker compose ist nach der Installation nicht verfügbar." >&2
    return 1
  fi
}

# KEY="value" in einer .env setzen (ersetzt vorhandene Zeile oder hängt an)
set_env_var() {
  local file="$1" key="$2" value="$3"
  touch "$file"
  if grep -qE "^${key}=" "$file"; then
    local tmp
    tmp=$(mktemp)
    grep -vE "^${key}=" "$file" > "$tmp"
    cat "$tmp" > "$file"
    rm -f "$tmp"
  fi
  echo "${key}=\"${value}\"" >> "$file"
  chmod 600 "$file"
}

# Echten Gerätepfad des Modems ermitteln (/dev/serial0 -> /dev/ttyAMA0),
# weil das devices-Mapping von Docker mit Symlinks unzuverlässig ist.
resolve_modem_device() {
  local port="${1:-/dev/ttyUSB2}"
  if [ -L "$port" ]; then
    readlink -f "$port"
  else
    echo "$port"
  fi
}

# Modem-Gerät in die .env schreiben, damit docker-compose.yml es findet
write_modem_device() {
  local env_file="$1"
  # shellcheck disable=SC1090
  source "$env_file"
  local dev
  dev=$(resolve_modem_device "${MODEM_PORT:-/dev/ttyUSB2}")
  set_env_var "$env_file" MODEM_DEVICE "$dev"
  if [ ! -e "$dev" ]; then
    echo "[!] Modem-Gerät ${dev} existiert (noch) nicht. Ist das Modem angeschlossen?" >&2
    echo "    Die Call-Engine startet erst, wenn das Gerät vorhanden ist (Web-Oberfläche läuft trotzdem)." >&2
  fi
}

# ─── Zugriff nur über den Callbox-Hotspot ─────────────────────────────────────
#
# ACCESS_MODE="both" (Standard): Hotspot läuft dauerhaft (Zugang vor Ort ist
#   immer da), zusätzlich ist die Oberfläche über das kabelgebundene LAN
#   erreichbar, wenn vorhanden. Alle anderen Schnittstellen (z. B. mobile
#   Daten des Modems) sind gesperrt.
# ACCESS_MODE="hotspot": nur Geräte im Callbox-WLAN; LAN gesperrt.
# ACCESS_MODE="network": ohne Sperre, Hotspot nur als Fallback.

# Hotspot-Profil anlegen/aktualisieren (dauerhaft, höchste Priorität)
create_hotspot() {
  local ifname="$1" ssid="$2" pass="$3" ip="$4" channel="${5:-6}" mode="${6:-hotspot}"
  local prio=100
  [ "$mode" = "network" ] && prio=-100
  # WLAN-Funk ist bei frischen Raspberry-Pi-OS-Installationen ohne WLAN-Konfiguration oft aus
  rfkill unblock wifi >/dev/null 2>&1 || true
  nmcli radio wifi on >/dev/null 2>&1 || true
  nmcli connection delete "Callbox-Hotspot" >/dev/null 2>&1 || true
  nmcli connection add type wifi ifname "$ifname" con-name "Callbox-Hotspot" \
    autoconnect yes ssid "$ssid" -- \
    wifi.mode ap wifi.band bg wifi.channel "$channel" \
    wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$pass" \
    wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp \
    ipv4.method shared ipv4.addresses "${ip}/24" ipv6.method disabled \
    connection.autoconnect-priority "$prio" >/dev/null
}

# Firewall-Skript + systemd-Dienst schreiben und sofort anwenden
apply_access_mode() {
  local env_file="$1"
  # shellcheck disable=SC1090
  source "$env_file"
  local mode="${ACCESS_MODE:-network}"

  if [ "$mode" != "network" ]; then
    rm -f /etc/NetworkManager/dispatcher.d/99-callbox-hotspot
    if command -v nmcli >/dev/null 2>&1; then
      nmcli radio wifi on >/dev/null 2>&1 || true
      nmcli connection modify "Callbox-Hotspot" connection.autoconnect-priority 100 >/dev/null 2>&1 || true
      nmcli connection up "Callbox-Hotspot" >/dev/null 2>&1 || \
        echo "[!] Hotspot konnte nicht gestartet werden – nmcli connection up Callbox-Hotspot" >&2
    fi
  fi

  cat > /usr/local/sbin/callbox-firewall <<'FW'
#!/bin/bash
# Callbox: Zugriff auf Web-Oberfläche/SSH nur über den Hotspot (siehe /opt/callbox/.env)
ENV_FILE="${CALLBOX_ENV:-/opt/callbox/.env}"
# shellcheck disable=SC1090
[ -f "$ENV_FILE" ] && source "$ENV_FILE"
MODE="${ACCESS_MODE:-network}"
PORT="${WEB_PORT:-3000}"
IF="${HOTSPOT_IF:-wlan0}"

reset_chain() {  # $1=iptables|ip6tables $2=Kette $3=Eltern-Kette
  "$1" -N "$2" 2>/dev/null || "$1" -F "$2"
  "$1" -C "$3" -j "$2" 2>/dev/null || "$1" -I "$3" -j "$2"
}

# Erlaubte Schnittstellen: Hotspot, bei "both" zusätzlich kabelgebundenes LAN
case "$MODE" in
  hotspot) ALLOW="$IF" ;;
  both)    ALLOW="$IF eth+ en+" ;;
  *)       ALLOW="" ;;
esac

for T in iptables ip6tables; do
  command -v "$T" >/dev/null 2>&1 || continue
  reset_chain "$T" CALLBOX-IN INPUT
  if [ -n "$ALLOW" ]; then
    "$T" -A CALLBOX-IN -i lo -j RETURN
    for I in $ALLOW; do "$T" -A CALLBOX-IN -i "$I" -j RETURN; done
    "$T" -A CALLBOX-IN -p tcp --dport "$PORT" -j DROP
    if [ "${LOCK_SSH:-false}" = "true" ]; then
      "$T" -A CALLBOX-IN -p tcp --dport 22 -m conntrack --ctstate NEW -j DROP
    fi
  fi
  "$T" -A CALLBOX-IN -j RETURN
done

# Veröffentlichte Docker-Ports laufen nicht über INPUT, sondern über DOCKER-USER
if iptables -L DOCKER-USER -n >/dev/null 2>&1; then
  reset_chain iptables CALLBOX-WEB DOCKER-USER
  if [ -n "$ALLOW" ]; then
    for I in $ALLOW; do iptables -A CALLBOX-WEB -i "$I" -j RETURN; done
    iptables -A CALLBOX-WEB -p tcp -m conntrack --ctorigdstport "$PORT" --ctstate NEW -j DROP
  fi
  iptables -A CALLBOX-WEB -j RETURN
fi
logger "[Callbox] Firewall angewendet: Zugriff=${MODE}, Hotspot-Schnittstelle=${IF}, SSH gesperrt=${LOCK_SSH:-false}"
FW
  chmod 755 /usr/local/sbin/callbox-firewall

  cat > /etc/systemd/system/callbox-firewall.service <<'UNIT'
[Unit]
Description=Callbox Firewall (Zugriff nur ueber Hotspot/LAN)
After=docker.service network-online.target
PartOf=docker.service
Wants=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/callbox-firewall

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable callbox-firewall.service --quiet 2>/dev/null || true
  if ! command -v iptables >/dev/null 2>&1; then
    apt-get install -y -qq iptables >/dev/null 2>&1 || true
  fi
  /usr/local/sbin/callbox-firewall || echo "[!] Firewall-Regeln konnten nicht gesetzt werden" >&2
}
