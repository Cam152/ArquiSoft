#!/usr/bin/env bash
# p4/io1/crear-secret-interop.sh · IO1 (Camilo)
#
# Crea en el clúster el Secret agr-interop-keys con las llaves de los sistemas externos que consultan
# /interop/v1 (encabezado X-Interop-Key). Lo lee solo agr-interop-io (k8s/apps/agr-interop-io.yaml). No se versiona.
#
# Uso, desde la raíz del repositorio y antes de `kubectl apply -k k8s/`:
#   bash p4/io1/crear-secret-interop.sh                      # una llave aleatoria para el sistema "externo-1"
#   INTEROP_API_KEYS="llave-a...,llave-b..." bash p4/io1/crear-secret-interop.sh
#
# Si el Secret ya existe no se toca (FORCE=1 lo reemplaza; luego:
#   kubectl -n agora rollout restart deployment/agr-interop-io).
# Para leer la llave:  kubectl -n agora get secret agr-interop-keys -o jsonpath='{.data.INTEROP_API_KEYS}' | base64 -d
set -euo pipefail
NS="${NS:-agora}"

kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"

if kubectl -n "$NS" get secret agr-interop-keys >/dev/null 2>&1 && [ "${FORCE:-0}" != 1 ]; then
  echo "Secret agr-interop-keys ya existe: no se modifica (FORCE=1 para reemplazarlo)."
  exit 0
fi

# "|| true": con pipefail, tr termina por SIGPIPE cuando head ya leyó sus 32 caracteres (código 141) y set -e
# cortaba el script sin crear el Secret.
KEYS="${INTEROP_API_KEYS:-externo-1-$(LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 32 || true)}"
kubectl -n "$NS" create secret generic agr-interop-keys --dry-run=client -o yaml \
  --from-literal=INTEROP_API_KEYS="$KEYS" | kubectl apply -f -
echo "Listo. Llave para el sistema externo:"
echo "  kubectl -n $NS get secret agr-interop-keys -o jsonpath='{.data.INTEROP_API_KEYS}' | base64 -d"
