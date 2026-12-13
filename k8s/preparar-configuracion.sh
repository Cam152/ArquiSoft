#!/usr/bin/env bash
# Prepara en el clúster lo que los manifiestos de k8s/ necesitan y que NO se guarda en Git:
#   1. Secret    agora-credentials  (claves de las bases, del broker y de la aplicación)
#   2. ConfigMap agr-broker-config  (rabbitmq.conf y definitions.template.json de agr-broker-as/)
#
# Es idempotente y se ejecuta una vez, antes de `kubectl apply -k k8s/`, desde la raíz del repositorio:
#   bash k8s/preparar-configuracion.sh
#   kubectl apply -k k8s/
#
# - Si el Secret ya existe NO se toca: cambiar la clave de una base que ya tiene volumen la dejaría inaccesible
#   (PostgreSQL y MongoDB solo leen la clave la primera vez). Para regenerarlo: FORCE=1 y borrar antes los PVC.
# - Las claves se generan al azar (solo letras y números: van dentro de URL de conexión). Se pueden fijar
#   exportando la variable antes de ejecutar (por ejemplo ADMIN_API_KEY=mi-llave).
# - El ConfigMap se actualiza siempre desde los archivos del repositorio.
# Variable opcional: NS (agora).
set -euo pipefail

NS="${NS:-agora}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
k() { kubectl -n "$NS" "$@"; }

rand() { # <longitud> -> cadena aleatoria de letras y números
  LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$1"
}

# El namespace lo crea k8s/base/namespace.yaml; aquí solo se asegura para poder crear el Secret antes del apply.
kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"

# ---------------------------------------------------------------------------------------------
if k get secret agora-credentials >/dev/null 2>&1 && [ "${FORCE:-0}" != 1 ]; then
  echo "Secret agora-credentials ya existe: no se modifica (FORCE=1 para regenerarlo)."
else
  echo "Creando Secret agora-credentials con claves aleatorias..."
  k create secret generic agora-credentials --dry-run=client -o yaml \
    --from-literal=AUTH_DB_USER="${AUTH_DB_USER:-auth}" \
    --from-literal=AUTH_DB_PASSWORD="${AUTH_DB_PASSWORD:-$(rand 24)}" \
    --from-literal=ELECTIONS_DB_USER="${ELECTIONS_DB_USER:-elections}" \
    --from-literal=ELECTIONS_DB_PASSWORD="${ELECTIONS_DB_PASSWORD:-$(rand 24)}" \
    --from-literal=VOTERS_DB_USER="${VOTERS_DB_USER:-voters}" \
    --from-literal=VOTERS_DB_PASSWORD="${VOTERS_DB_PASSWORD:-$(rand 24)}" \
    --from-literal=VOTES_DB_USER="${VOTES_DB_USER:-votes}" \
    --from-literal=VOTES_DB_PASSWORD="${VOTES_DB_PASSWORD:-$(rand 24)}" \
    --from-literal=AUDIT_DB_USER="${AUDIT_DB_USER:-audit}" \
    --from-literal=AUDIT_DB_PASSWORD="${AUDIT_DB_PASSWORD:-$(rand 24)}" \
    --from-literal=RESULTS_DB_PASSWORD="${RESULTS_DB_PASSWORD:-$(rand 24)}" \
    --from-literal=CACHE_DB_PASSWORD="${CACHE_DB_PASSWORD:-$(rand 24)}" \
    --from-literal=BROKER_USER="${BROKER_USER:-agora}" \
    --from-literal=BROKER_PASSWORD="${BROKER_PASSWORD:-$(rand 24)}" \
    --from-literal=JWT_SECRET="${JWT_SECRET:-$(rand 48)}" \
    --from-literal=SERVICE_API_KEY="${SERVICE_API_KEY:-$(rand 32)}" \
    --from-literal=ADMIN_API_KEY="${ADMIN_API_KEY:-$(rand 32)}" \
    --from-literal=AUDIT_CHAIN_KEY="${AUDIT_CHAIN_KEY:-$(rand 48)}" \
    | kubectl apply -f -
fi

# R2 · Cache-Aside (P4): un Secret creado antes no tiene la clave de agr-cache-db. Se agrega sin tocar las demás
# (la caché no guarda datos en disco, así que su clave se puede crear o cambiar en cualquier momento).
if ! k get secret agora-credentials -o jsonpath='{.data.CACHE_DB_PASSWORD}' | grep -q .; then
  echo "Agregando CACHE_DB_PASSWORD al Secret agora-credentials (agr-cache-db)..."
  k patch secret agora-credentials --type merge \
    -p "{\"stringData\":{\"CACHE_DB_PASSWORD\":\"${CACHE_DB_PASSWORD:-$(rand 24)}\"}}"
fi

# ---------------------------------------------------------------------------------------------
echo "Actualizando ConfigMap agr-broker-config desde agr-broker-as/..."
k create configmap agr-broker-config --dry-run=client -o yaml \
  --from-file=rabbitmq.conf="$ROOT/agr-broker-as/rabbitmq.conf" \
  --from-file=definitions.template.json="$ROOT/agr-broker-as/definitions.template.json" \
  | kubectl apply -f -

echo
echo "Listo. Siguiente paso: kubectl apply -k k8s/"
echo "Llave de administración (la usa la CLI): kubectl -n $NS get secret agora-credentials -o jsonpath='{.data.ADMIN_API_KEY}' | base64 -d"
