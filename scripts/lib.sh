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
