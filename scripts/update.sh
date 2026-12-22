#!/bin/bash
# Callbox Update Script
set -e

INSTALL_DIR="/opt/callbox"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

log()  { echo -e "${GREEN}[✓]${NC} $1"; }
info() { echo -e "${CYAN}[i]${NC} $1"; }
warn() { echo -e "${YELLOW}[!]${NC} $1"; }
fail() { echo -e "${RED}[✗]${NC} $1"; exit 1; }

echo ""
echo -e "${BOLD}${CYAN}  Callbox Update${NC}"
echo ""

if [ "$EUID" -ne 0 ]; then
  fail "Bitte als root ausführen: sudo bash /opt/callbox/scripts/update.sh"
fi

cd "$INSTALL_DIR"

# .env und Daten liegen nicht im Git und bleiben unberührt.
# Ältere Versionen haben docker-compose.yml generiert -> lokale Änderungen verwerfen.
info "Lade aktuelle Version..."
git checkout -- docker-compose.yml 2>/dev/null || true
git stash --quiet 2>/dev/null || true
git pull --quiet
git stash drop --quiet 2>/dev/null || true
log "Code aktualisiert: $(git log -1 --format='%h %s')"

# shellcheck disable=SC1091
source "$INSTALL_DIR/scripts/lib.sh"

# Ältere .env-Dateien ohne Anführungszeichen migrieren
if [ -f .env ] && grep -qE '^[A-Z_]+=[^"]' .env; then
  info "Aktualisiere .env-Format..."
  TMP_ENV=$(mktemp)
  while IFS= read -r line; do
    if [[ "$line" =~ ^([A-Z_]+)=(.*)$ ]]; then
      key="${BASH_REMATCH[1]}"
      val="${BASH_REMATCH[2]}"
      if [[ "$val" == \"*\" ]]; then echo "${key}=${val}"; else echo "${key}=\"${val}\""; fi
    else
      echo "$line"
    fi
  done < .env > "$TMP_ENV"
  mv "$TMP_ENV" .env
  chmod 600 .env
fi

ensure_docker || fail "Docker Compose v2 nicht verfügbar"
write_modem_device "$INSTALL_DIR/.env"
apply_access_mode "${INSTALL_DIR}/.env"
if ! grep -q "^ACCESS_MODE=" "${INSTALL_DIR}/.env"; then
  warn "Web-Oberfläche ist aus dem ganzen Netzwerk erreichbar."
  warn "Für Zugriff nur über den Callbox-Hotspot: sudo bash ${INSTALL_DIR}/scripts/reconfigure.sh"
fi

info "Baue Container (kann einige Minuten dauern)..."
if ! docker compose build --pull; then
  fail "Build fehlgeschlagen – die bisherige Version läuft weiter."
fi

info "Starte Dienste neu..."
if ! docker compose up -d --remove-orphans; then
  warn "Nicht alle Container konnten starten – meist fehlt das Modem-Gerät. Web-Oberfläche wird trotzdem gestartet."
  docker compose up -d --no-deps backend frontend || true
fi
docker compose ps

log "Update abgeschlossen!"
echo ""
IP=$(hostname -I | awk '{print $1}')
echo -e "  Web-Oberfläche: ${CYAN}http://${IP}:${WEB_PORT:-3000}${NC}"
echo ""
