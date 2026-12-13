#!/usr/bin/env bash
# Instala k3s en un equipo del clúster de casa por Wi-Fi (GUIA_CASA_WIFI.md).
#
#   sudo bash p4/perf/k3s-casa.sh server                       # equipo A (agora-control)
#   sudo bash p4/perf/k3s-casa.sh agent <IP del server> <token> # equipo B (agora-worker)
#
# Detecta la interfaz Wi-Fi y su IP, apaga el ahorro de energía del Wi-Fi (también tras reiniciar),
# abre los puertos en ufw si está activo e instala k3s con el nombre de nodo correcto.
set -euo pipefail

ROLE=${1:-}
[[ $EUID -eq 0 ]] || { echo "Ejecute con sudo"; exit 1; }
[[ $ROLE == server || $ROLE == agent ]] || { sed -n 4,5p "$0"; exit 1; }

IFACE=${IFACE:-$(iw dev 2>/dev/null | awk '/Interface/{print $2; exit}')}
[[ -n $IFACE ]] || { echo "No encontré interfaz Wi-Fi; pásela con IFACE=<interfaz>"; exit 1; }
IP=${NODE_IP:-$(ip -4 -o addr show "$IFACE" | awk '{split($4,a,"/"); print a[1]; exit}')}
[[ -n $IP ]] || { echo "La interfaz $IFACE no tiene IP"; exit 1; }
echo "== Interfaz $IFACE, IP $IP"

echo "== Ahorro de energía del Wi-Fi: apagado"
iw dev "$IFACE" set power_save off || true
if [[ -d /etc/NetworkManager/conf.d ]]; then
  printf '[connection]\nwifi.powersave = 2\n' >/etc/NetworkManager/conf.d/99-agora-wifi-powersave.conf
fi

if command -v ufw >/dev/null && ufw status | grep -q 'Status: active'; then
  echo "== ufw: abriendo puertos de k3s"
  for p in 6443/tcp 8472/udp 10250/tcp 80/tcp 443/tcp; do ufw allow "$p" >/dev/null; done
  # tráfico de pods y servicios de k3s
  ufw allow from 10.42.0.0/16 >/dev/null
  ufw allow from 10.43.0.0/16 >/dev/null
fi

# Ubuntu 24.04+: sin esto las bases se quedan colgadas en el equipo (ver k3s-apparmor-fix.sh)
NO_RESTART=1 bash "$(dirname "$0")/k3s-apparmor-fix.sh"

if [[ $ROLE == server ]]; then
  curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="server \
    --node-name agora-control \
    --node-ip $IP \
    --flannel-iface $IFACE \
    --disable traefik \
    --write-kubeconfig-mode 644" sh -
  echo
  echo "== Listo. Token para el equipo B:"
  cat /var/lib/rancher/k3s/server/node-token
  echo
  echo "En el equipo B:  sudo bash p4/perf/k3s-casa.sh agent $IP <token>"
else
  SERVER=${2:?falta la IP del server}; TOKEN=${3:?falta el token}
  curl -sfL https://get.k3s.io | K3S_URL="https://$SERVER:6443" K3S_TOKEN="$TOKEN" INSTALL_K3S_EXEC="agent \
    --node-name agora-worker \
    --node-ip $IP \
    --flannel-iface $IFACE" sh -
  echo "== Listo. En el equipo A: kubectl get nodes -o wide"
fi
