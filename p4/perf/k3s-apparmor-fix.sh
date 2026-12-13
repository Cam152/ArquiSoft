#!/usr/bin/env bash
# Ubuntu 24.04+ (sobre todo 26.04): AppArmor restringe a los procesos "unconfined" sin perfil
# (kernel.apparmor_restrict_unprivileged_unconfined=1). El runc que trae k3s no tiene perfil (el de Ubuntu
# solo cubre /usr/bin/runc), así que dentro de los pods se niegan las señales entre procesos: gosu y otros
# programas en Go se quedan al 99 % de CPU y las bases nunca arrancan (journalctl -k: apparmor="DENIED"
# operation="signal" profile="cri-containerd.apparmor.d").
#
# Arreglo: el mismo perfil que Ubuntu da a /usr/bin/runc, para el runc de k3s. Luego reinicia k3s (o el
# agente) y recrea los pods de AGORA para que arranquen con el runc ya perfilado.
#
#   sudo bash p4/perf/k3s-apparmor-fix.sh
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Ejecute con sudo"; exit 1; }

if [[ ! -d /etc/apparmor.d ]] || ! command -v apparmor_parser >/dev/null; then
  echo "Este equipo no usa AppArmor: no hace falta"; exit 0
fi
# Solo hace falta si el kernel restringe a los "unconfined" (Ubuntu 24.04+). En 22.04 no existe ese sysctl y su
# apparmor_parser 3.0 no entiende el perfil de abajo (abi/5.0, userns, @{exec_path}): fallaría y, con set -e,
# k3s-casa.sh se detendría antes de instalar k3s.
if [[ $(cat /proc/sys/kernel/apparmor_restrict_unprivileged_unconfined 2>/dev/null || echo 0) != 1 ]]; then
  echo "AppArmor no restringe a los procesos sin perfil en este equipo: no hace falta"; exit 0
fi

# Se llama "runc" a propósito: el perfil de los contenedores (cri-containerd.apparmor.d) solo acepta las señales
# de parada (term, kill) de un perfil con ese nombre. Cubre también /usr/bin/runc (Docker sigue igual) y el archivo
# empieza por zz- para cargarse después de /etc/apparmor.d/runc de Ubuntu, que define el mismo perfil.
if [[ -f /etc/apparmor.d/k3s-runc ]]; then   # versión anterior de este script
  apparmor_parser -R /etc/apparmor.d/k3s-runc 2>/dev/null || true
  rm -f /etc/apparmor.d/k3s-runc
fi
cat >/etc/apparmor.d/zz-k3s-runc <<'EOF2'
# Perfil runc de Ubuntu, extendido al runc que trae k3s (AGORA, p4/perf/k3s-apparmor-fix.sh)
abi <abi/5.0>,
include <tunables/global>

profile runc /{usr/bin/runc,usr/sbin/runc,var/lib/rancher/k3s/data/*/bin/runc} flags=(unconfined) {
  userns,
  @{exec_path} mr,

  include if exists <local/runc>
}
EOF2
apparmor_parser -r /etc/apparmor.d/zz-k3s-runc
echo "== Perfil runc (con el runc de k3s) cargado"

[[ ${NO_RESTART:-0} == 1 ]] && exit 0
if systemctl is-active -q k3s; then
  # killall detiene también los contenedores que quedaron sin poder recibir la señal de parada
  /usr/local/bin/k3s-killall.sh >/dev/null 2>&1 || true
  systemctl start k3s; echo "== k3s reiniciado (contenedores detenidos y recreados)"
  if [[ -f /etc/rancher/k3s/k3s.yaml ]]; then
    export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
    until kubectl get nodes >/dev/null 2>&1; do sleep 2; done
    if kubectl get namespace agora >/dev/null 2>&1; then
      kubectl -n agora delete pods --all --force --grace-period=0 >/dev/null
      echo "== Pods de AGORA recreados"
    fi
    kubectl -n kube-system delete pods --all --force --grace-period=0 >/dev/null
  fi
elif systemctl is-active -q k3s-agent; then
  /usr/local/bin/k3s-killall.sh >/dev/null 2>&1 || true
  systemctl start k3s-agent; echo "== k3s-agent reiniciado"
fi
