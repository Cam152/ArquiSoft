#!/usr/bin/env bash
# k8s/tools/agora.sh · CLI de administración (agr-admin-fr) en k3s, como pod bajo demanda (Maicol).
#
#   k8s/tools/agora.sh elections list
#   k8s/tools/agora.sh elections create --name "Elección 2026" --description "Prueba"
#   k8s/tools/agora.sh candidates add --election 4 --name "Ana Torres"
#   k8s/tools/agora.sh audit verify
#
# Equivale a "docker compose run --rm agr-admin-fr <comando>" del P3: crea un pod de una sola ejecución con la etiqueta
# app=agr-admin-fr, corre el comando y lo borra (--rm). La etiqueta es la que abre el flujo F4 de las NetworkPolicies de
# S3 (k8s/policies/10-borde.yaml): agr-admin-fr -> agr-gateway-or:8080, por el nombre del Service (CF2). La llave de
# administración sale del Secret agora-credentials (ADMIN_API_KEY) y nunca se escribe en la línea de comandos.
#
# Por qué al gateway y no al proxy: la CLI no acepta el certificado autofirmado de S1 y el flujo F4 del P3 ya era
# directo al gateway; el pod corre dentro del clúster, así que nunca expone el gateway hacia afuera (S2 se mantiene).
#
# Espera inicial: un pod recién creado no queda en las reglas de las NetworkPolicies de k3s (kube-router) hasta unos
# segundos después de tener IP; si la CLI se conecta antes, el gateway la rechaza ("connection refused"). Por eso un
# initContainer espera NETPOL_WAIT segundos (8) antes de arrancar la CLI (igual que E8 de probar-flujo-k8s.sh).
#
# Variables: KUBECTL (kubectl; en Windows "wsl kubectl"), NS (agora), IMAGE (ghcr.io/cam152/arquisoft/agr-admin-fr:main),
#            NETPOL_WAIT (8).
set -euo pipefail
NS=${NS:-agora}
IMAGE=${IMAGE:-ghcr.io/cam152/arquisoft/agr-admin-fr:main}
read -ra KC <<<"${KUBECTL:-kubectl}"
[[ $# -gt 0 ]] || set -- --help

args_json=$(printf '%s\n' "$@" | python3 -c 'import json,sys; print(json.dumps([l.rstrip("\n") for l in sys.stdin]))')
overrides=$(cat <<JSON
{"apiVersion":"v1","spec":{"initContainers":[{"name":"espera-netpol","image":"busybox:1.36","command":["sleep","${NETPOL_WAIT:-8}"]}],
  "containers":[{"name":"agr-admin-fr","image":"$IMAGE","args":$args_json,"stdin":true,
  "env":[{"name":"AGORA_GATEWAY_URL","value":"http://agr-gateway-or:8080"},
         {"name":"AGORA_ADMIN_KEY","valueFrom":{"secretKeyRef":{"name":"agora-credentials","key":"ADMIN_API_KEY"}}}],
  "resources":{"requests":{"cpu":"10m","memory":"16Mi"},"limits":{"memory":"64Mi"}}}]}}
JSON
)
exec "${KC[@]}" -n "$NS" run "agr-admin-fr-$(date +%s)" --rm -i --quiet --restart=Never \
  --labels=app=agr-admin-fr,app.kubernetes.io/part-of=agora --image="$IMAGE" --overrides="$overrides"
