#!/bin/sh
# Erzeugt die Zugriffsregel für nginx aus ACCESS_MODE / HOTSPOT_IP.
# hotspot: nur Geräte im Hotspot-Netz (x.y.z.0/24) – alles andere bekommt 403.
OUT=/etc/nginx/callbox-access.conf
if [ "${ACCESS_MODE:-network}" = "hotspot" ]; then
  NET="${HOTSPOT_IP:-192.168.4.1}"
  NET="${NET%.*}.0/24"
  printf 'allow %s;\ndeny all;\n' "$NET" > "$OUT"
  echo "Callbox: Web-Oberfläche nur für ${NET}"
else
  echo "# Zugriff aus dem ganzen Netzwerk" > "$OUT"
  echo "Callbox: Web-Oberfläche aus dem ganzen Netzwerk erreichbar"
fi
