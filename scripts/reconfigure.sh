#!/bin/bash
# Callbox Reconfigure – Setup-Assistent erneut ausführen
#
# Hinweis: Verhalten, Wiedergabe, Ruhezeiten usw. werden in der
# Web-Oberfläche unter „Einstellungen“ geändert. Dieses Skript ist nur
# für Hardware/Zugang (Modem-Port, Audio-Gerät, Hotspot) nötig.

INSTALL_DIR="/opt/callbox"

if [ ! -t 0 ] && [ -e /dev/tty ]; then
  exec < /dev/tty
fi

if [ "$EUID" -ne 0 ]; then
  echo "Bitte als root ausführen: sudo bash /opt/callbox/scripts/reconfigure.sh"
  exit 1
fi

export INSTALL_DIR

bash "${INSTALL_DIR}/scripts/setup_wizard.sh" || exit 1

# shellcheck disable=SC1091
source "${INSTALL_DIR}/scripts/lib.sh"
write_modem_device "${INSTALL_DIR}/.env"
apply_access_mode "${INSTALL_DIR}/.env"

echo ""
echo "Konfiguration angewendet. Starte Dienste neu..."
cd "$INSTALL_DIR" || exit 1
docker compose up -d --build --remove-orphans

echo ""
echo "✓ Neustart abgeschlossen."
