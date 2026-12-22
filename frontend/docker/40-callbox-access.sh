#!/bin/sh
# Erzeugt die Zugriffsregel für nginx aus ACCESS_MODE / HOTSPOT_IP.
#   hotspot: nur Geräte im Hotspot-Netz (x.y.z.0/24)
#   both:    Hotspot-Netz und private LAN-Netze (10/8, 172.16/12, 192.168/16)
#   network: keine Einschränkung
# Die genaue Trennung nach Schnittstelle übernimmt die Firewall (callbox-firewall).
OUT=/etc/nginx/callbox-access.conf
NET="${HOTSPOT_IP:-192.168.4.1}"
NET="${NET%.*}.0/24"
case "${ACCESS_MODE:-network}" in
  hotspot)
    printf 'allow %s;\ndeny all;\n' "$NET" > "$OUT"
    echo "Callbox: Web-Oberfläche nur für ${NET}" ;;
  both)
    printf 'allow %s;\nallow 10.0.0.0/8;\nallow 172.16.0.0/12;\nallow 192.168.0.0/16;\ndeny all;\n' "$NET" > "$OUT"
    echo "Callbox: Web-Oberfläche für Hotspot und LAN" ;;
  *)
    echo "# Zugriff aus dem ganzen Netzwerk" > "$OUT"
    echo "Callbox: Web-Oberfläche aus dem ganzen Netzwerk erreichbar" ;;
esac
