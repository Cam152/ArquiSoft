#!/usr/bin/env bash
# verificar-auditoria-k8s.sh — S5 · Tamper-evident Log en k3s (Prototipo 4). Responsable: Camilo.
# Versión para Kubernetes de p3/s5/verificar-auditoria.ps1, más las comprobaciones propias del clúster.
#
#   P1  agr-audit-lo tiene UNA réplica y estrategia Recreate (un solo escritor de la cadena)
#   P2  AUDIT_CHAIN_KEY solo llega a los pods de agr-audit-lo (ningún otro pod la recibe del Secret)
#   P3  agr-audit-db exige usuario y clave (mongod --auth; sin credenciales no se lee la colección)
#   01  publica 5 VoteRegistered de prueba SOLO en la cola audit.vote-registered (exchange por defecto: no llegan
#       a agr-results-lo ni cambian resultados)
#   02  la cadena está intacta (agora audit verify)
#   03  ataque A: cambiar election_id de un evento                         -> altered
#   04  ataque B: cambiarlo y rehacer el hash con SHA-256 sin la llave      -> altered
#   05  ataque C: borrar un evento de en medio                              -> missing
#   06  ataque D: insertar un evento falso                                  -> unchained
#   07  ataque E: borrar el último evento                                   -> truncated
#       Cada ataque se hace con mongosh dentro de agr-audit-db-0 y con el usuario de la base (como un intruso que
#       tiene la clave), se verifica, se restaura el documento y se comprueba que la cadena vuelve a ser válida.
#   08  CF1 · Cold Spare: se borra el pod de agr-audit-lo y, mientras Kubernetes crea otro, llegan 3 eventos. Al
#       volver, la cadena sigue válida y los 3 eventos quedan encadenados (esperaron en la cola durable).
#
# La CLI corre como pod bajo demanda con la etiqueta app=agr-admin-fr (flujo F4 de las NetworkPolicies).
# Uso (Git Bash o Linux, desde la raíz del repo, con kubectl apuntando al clúster):
#   bash p4/seguridad/s5/verificar-auditoria-k8s.sh
# Variables: NS (agora), CLI_IMAGE (ghcr.io/cam152/arquisoft/agr-admin-fr:main), EVENTOS (5), ELECCION (1).
# Evidencias en p4/seguridad/s5/evidencia/ (00_resumen.txt + un archivo por prueba).
set -uo pipefail
export MSYS_NO_PATHCONV=1

NS="${NS:-agora}"
CLI_IMAGE="${CLI_IMAGE:-ghcr.io/cam152/arquisoft/agr-admin-fr:main}"
EVENTOS="${EVENTOS:-5}"
ELECCION="${ELECCION:-1}"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$DIR/evidencia"
mkdir -p "$OUT"
RUN=$(LC_ALL=C tr -dc 'a-z0-9' </dev/urandom | head -c 8)
CLI_POD="agr-admin-fr-s5-$RUN"
k() { kubectl -n "$NS" "$@"; }
secret() { k get secret agora-credentials -o jsonpath="{.data.$1}" | base64 -d; }

AUDIT_DB_USER=$(secret AUDIT_DB_USER); AUDIT_DB_PASSWORD=$(secret AUDIT_DB_PASSWORD)
BROKER_USER=$(secret BROKER_USER);     BROKER_PASSWORD=$(secret BROKER_PASSWORD)
ADMIN_API_KEY=$(secret ADMIN_API_KEY)
AUDIT_DB=$(k get configmap agora-config -o jsonpath='{.data.AUDIT_MONGO_DB}'); AUDIT_DB="${AUDIT_DB:-audit}"

declare -a SUMMARY=()
fails=0
check() { # $1 id  $2 nombre  $3 ok(0/1/info)  $4 detalle
  local st
  case "$3" in 0) st=OK;; info) st=INFO;; *) st=FALLA; fails=$((fails + 1));; esac
  printf '  [%-5s] %-4s %-50s %s\n' "$st" "$1" "$2" "$4"
  SUMMARY+=("$(printf '%-4s %-50s %-6s %s' "$1" "$2" "$st" "$4")")
}
save() { # $1 archivo  (contenido por stdin)
  { echo "AGORA - Prototipo 4 - S5 Auditoría a prueba de alteraciones en k3s"
    echo "Fecha: $(date '+%Y-%m-%d %H:%M:%S %z')   Rama: $(git rev-parse --abbrev-ref HEAD 2>/dev/null)   Clúster: $(kubectl config current-context)"
    printf '=%.0s' $(seq 1 78); echo; echo
    cat; } >"$OUT/$1"
}

# mongosh dentro de agr-audit-db-0, con el usuario de la base.
mongo() { k exec agr-audit-db-0 -c mongo -- mongosh --quiet -u "$AUDIT_DB_USER" -p "$AUDIT_DB_PASSWORD" \
  --authenticationDatabase admin "$AUDIT_DB" --eval "$1" 2>&1; }
show_doc() { mongo "print(EJSON.stringify(db.events.findOne({_id: \"$1\"})))"; }
backup_doc() { mongo "db.s5_backup.deleteMany({_id: \"$1\"}); db.s5_backup.insertOne(db.events.findOne({_id: \"$1\"}));" >/dev/null; }
restore_doc() { mongo "const d = db.s5_backup.findOne({_id: \"$1\"}); db.events.replaceOne({_id: d._id}, d, {upsert: true}); db.s5_backup.deleteOne({_id: d._id});" >/dev/null; }

# CLI de administración (agr-admin-fr) desde su pod. Devuelve la salida; el código de salida queda en CLI_CODE.
cli() { CLI_OUT=$(k exec "$CLI_POD" -- agora "$@" 2>&1); CLI_CODE=$?; }
verify() { # deja VJSON (compacto), VTEXT y VCODE
  cli --json audit verify; VJSON=$(printf '%s' "$CLI_OUT" | tr -d '\n' | sed 's/  */ /g; s/": /":/g; s/, "/,"/g; s/{ "/{"/g; s/\[ {/[{/g')
  cli audit verify; VTEXT="$CLI_OUT"; VCODE=$CLI_CODE
}
field() { printf '%s' "$VJSON" | sed -n "s/.*\"$1\":\([^,}]*\).*/\1/p" | head -1 | tr -d '"'; }
has_problem() { # $1 kind  $2 seq (opcional)
  if [[ -n "${2:-}" ]]; then printf '%s' "$VJSON" | grep -q "\"kind\":\"$1\",\"seq\":$2[,}]"
  else printf '%s' "$VJSON" | grep -q "\"kind\":\"$1\""; fi
}
problem_text() { printf '%s' "$VJSON" | grep -o '"kind":"[a-z_]*","seq":[0-9a-z]*' | head -3 | tr '\n' ' '; }

publish() { # $1 event_id -> 0 si RabbitMQ lo enrutó a la cola
  local now payload body
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  payload="{\\\"event_id\\\":\\\"$1\\\",\\\"type\\\":\\\"VoteRegistered\\\",\\\"version\\\":1,\\\"election_id\\\":$ELECCION,\\\"occurred_at\\\":\\\"$now\\\"}"
  body="{\"properties\":{\"content_type\":\"application/json\",\"delivery_mode\":2},\"routing_key\":\"audit.vote-registered\",\"payload\":\"$payload\",\"payload_encoding\":\"string\"}"
  # La API de administración se usa desde dentro del pod del broker (127.0.0.1): no pasa por la red de pods.
  k exec agr-broker-as-0 -c rabbitmq -- wget -qO- --header 'Content-Type: application/json' --post-data "$body" \
    "http://$BROKER_USER:$BROKER_PASSWORD@127.0.0.1:15672/api/exchanges/%2F/amq.default/publish" 2>/dev/null | grep -q '"routed":true'
}
count_run() { mongo "print(db.events.countDocuments({event_id: {\$regex: \"^s5-$RUN-\"}}))" | tail -1 | tr -d '\r'; }

cleanup() { k delete pod "$CLI_POD" --ignore-not-found --wait=false >/dev/null 2>&1; }
trap cleanup EXIT

echo
echo "AGORA - S5 Auditoría a prueba de alteraciones en k3s (namespace $NS, corrida $RUN)"
echo

# ---- Precondiciones del clúster --------------------------------------------------------------------------------
rep=$(k get deploy agr-audit-lo -o jsonpath='{.spec.replicas} {.spec.strategy.type}')
check P1 "agr-audit-lo: 1 réplica y estrategia Recreate" "$([[ "$rep" == "1 Recreate" ]]; echo $?)" "$rep"

holders=$(k get pods -o jsonpath='{range .items[*]}{.metadata.labels.app}{" "}{range .spec.containers[*]}{range .env[*]}{.valueFrom.secretKeyRef.key}{","}{end}{end}{"\n"}{end}' \
  | grep 'AUDIT_CHAIN_KEY' | awk '{print $1}' | sort -u | tr '\n' ' ')
check P2 "AUDIT_CHAIN_KEY solo en pods de agr-audit-lo" "$([[ "$holders" == "agr-audit-lo " ]]; echo $?)" "pods con la llave: ${holders:-ninguno}"

cmdline=$(k exec agr-audit-db-0 -c mongo -- cat /proc/1/cmdline 2>/dev/null | tr '\0' ' ')
anon=$(k exec agr-audit-db-0 -c mongo -- mongosh --quiet --eval "db.getSiblingDB('$AUDIT_DB').events.countDocuments()" 2>&1 | grep -m1 -i 'error\|^[0-9]')
ok=1; [[ "$cmdline" == *--auth* ]] && [[ "$anon" == *"requires authentication"* || "$anon" == *[Uu]nauthorized* ]] && ok=0
check P3 "agr-audit-db exige usuario y clave" "$ok" "mongod: ${cmdline% }; sin clave: $(echo "$anon" | cut -c1-60)"
{
  echo "P1  kubectl -n $NS get deploy agr-audit-lo -> replicas y strategy: $rep"
  echo; echo "P2  Pods que reciben AUDIT_CHAIN_KEY del Secret agora-credentials: ${holders:-ninguno}"
  echo; echo "P3  Proceso 1 de agr-audit-db-0: $cmdline"
  echo "    Lectura sin usuario ni clave: $anon"
  echo; echo "Deployment agr-audit-lo:"; k get deploy agr-audit-lo -o wide
  echo; echo "NetworkPolicies que tocan agr-audit-lo y agr-audit-db:"; k get networkpolicy agr-audit-lo agr-audit-db -o wide 2>&1
} | save "00_precondiciones.txt"

k run "$CLI_POD" --restart=Never --labels=app=agr-admin-fr --image="$CLI_IMAGE" \
  --env="AGORA_GATEWAY_URL=http://agr-gateway-or:8080" --env="AGORA_ADMIN_KEY=$ADMIN_API_KEY" --command -- sleep 1800 >/dev/null
k wait --for=condition=Ready "pod/$CLI_POD" --timeout=120s >/dev/null || { echo "La CLI no arrancó ($CLI_IMAGE)." >&2; exit 1; }
# kube-router tarda unos segundos en sumar la IP de un pod nuevo a las reglas del gateway (F4).
for _ in $(seq 1 20); do cli --json audit verify; [[ $CLI_OUT == *'"valid"'* ]] && break; sleep 2; done

# ---- 01 · Eventos de prueba ------------------------------------------------------------------------------------
ids=(); routed=0
for i in $(seq 1 "$EVENTOS"); do id="s5-$RUN-$i"; ids+=("$id"); publish "$id" && routed=$((routed + 1)); done
stored=0
for _ in $(seq 1 30); do stored=$(count_run); [[ "${stored:-0}" -ge "$EVENTOS" ]] && break; sleep 1; done
{ echo "Eventos publicados en audit.vote-registered (exchange por defecto): $routed/$EVENTOS"
  echo "Eventos guardados en agr-audit-db: $stored"; echo
  mongo "db.events.find({event_id: {\$regex: \"^s5-$RUN-\"}}, {_id: 0}).sort({seq: 1}).forEach(d => print(EJSON.stringify(d)))"
} | save "01_eventos_de_prueba.txt"
check 01 "eventos de prueba guardados" "$([[ "${stored:-0}" -ge "$EVENTOS" ]]; echo $?)" "$stored de $EVENTOS"
[[ "${stored:-0}" -ge "$EVENTOS" ]] || { echo "agr-audit-lo no guardó los eventos; revise: kubectl -n $NS logs deploy/agr-audit-lo" >&2; exit 1; }

# ---- 02 · Línea base -------------------------------------------------------------------------------------------
verify
{ echo "Estado de la cadena antes de cualquier ataque."; echo; echo "> agora audit verify  (código $VCODE)"; echo "$VTEXT"; echo; echo "JSON: $VJSON"; } | save "02_cadena_intacta.txt"
check 02 "cadena intacta antes de atacar" "$([[ $(field valid) == true ]]; echo $?)" "valid=$(field valid), eventos=$(field total_events)"
[[ $(field valid) == true ]] || { echo "La cadena ya estaba alterada antes de empezar." >&2; exit 1; }

target="${ids[2]}"
seq_of() { show_doc "$1" | sed -n 's/.*"seq":\([0-9]*\).*/\1/p' | head -1; }

attack() { # $1 id  $2 archivo  $3 título  $4 evento  $5 js  $6 kind esperado  $7 explicación
  local id="$1" file="$2" title="$3" ev="$4" js="$5" kind="$6" explain="$7" before after mout seq ok
  backup_doc "$ev"; before=$(show_doc "$ev"); seq=$(seq_of "$ev")
  mout=$(mongo "$js"); after=$(show_doc "$ev")
  verify; local j1="$VJSON" t1="$VTEXT" c1="$VCODE" detected=1
  if [[ "$kind" == unchained ]]; then has_problem "$kind" && detected=0; else has_problem "$kind" "$seq" && detected=0; fi
  [[ $c1 == 0 ]] && detected=1
  local got; got=$(problem_text)
  restore_doc "$ev"; verify
  ok=$([[ $(field valid) == true ]]; echo $?)
  { echo "$title"; echo "$explain"; echo
    echo "--- Documento original en agr-audit-db (seq $seq)"; echo "$before"; echo
    echo "--- Ataque (mongosh dentro de agr-audit-db-0, con el usuario de la base)"; echo "$js"; echo "$mout"; echo
    echo "--- Documento después del ataque"; echo "$after"; echo
    echo "--- Verificación después del ataque: agora audit verify (código $c1)"; echo "$t1"; echo; echo "JSON: $j1"; echo
    echo "--- Se restaura el documento y se verifica otra vez (código $VCODE)"; echo "$VTEXT"; } | save "$file"
  check "$id" "$title" "$detected" "esperado $kind seq $seq; señalado: ${got:-nada}"
  check "${id}b" "cadena intacta al restaurar" "$ok" ""
}

attack 03 03_ataque_modificar.txt "Ataque A: modificar un evento" "$target" \
  "printjson(db.events.updateOne({_id: \"$target\"}, {\$set: {election_id: 999}}));" altered \
  "Se cambia election_id del evento en la base, sin tocar seq ni hash."

JS_B='const crypto = require("crypto");
const d = db.events.findOne({_id: "__ID__"});
d.election_id = 999;
const iso = (x) => x.toISOString();
const canon = JSON.stringify(["agora-audit-v1", Number(d.seq), d.event_id, d.type, Number(d.election_id), iso(d.occurred_at), iso(d.recorded_at), d.prev_hash]);
const forged = crypto.createHash("sha256").update(canon).digest("hex");
printjson(db.events.updateOne({_id: d._id}, {$set: {election_id: 999, hash: forged}}));'
attack 04 04_ataque_rehacer_hash.txt "Ataque B: modificar y recalcular el hash" "$target" "${JS_B//__ID__/$target}" altered \
  "El atacante conoce el formato y recalcula el hash con SHA-256, pero no tiene AUDIT_CHAIN_KEY (HMAC)."

attack 05 05_ataque_borrar.txt "Ataque C: borrar un evento" "$target" \
  "printjson(db.events.deleteOne({_id: \"$target\"}));" missing "Se borra un evento de en medio de la cadena."

# 06 · Ataque D: insertar un evento falso (restaurar = borrarlo)
fake="s5-$RUN-falso"
jsD="printjson(db.events.insertOne({_id: \"$fake\", event_id: \"$fake\", type: \"VoteRegistered\", election_id: $ELECCION, occurred_at: new Date(), recorded_at: new Date()}));"
mout=$(mongo "$jsD"); after=$(show_doc "$fake"); verify; j1="$VJSON"; t1="$VTEXT"; c1=$VCODE
d=1; has_problem unchained && [[ $c1 != 0 ]] && d=0
mongo "db.events.deleteOne({_id: \"$fake\"})" >/dev/null; verify
{ echo "Ataque D: insertar un evento falso"; echo "Se agrega un VoteRegistered directo en la base, sin pasar por agr-audit-lo."; echo
  echo "--- Ataque (mongosh dentro de agr-audit-db-0)"; echo "$jsD"; echo "$mout"; echo; echo "--- Documento insertado"; echo "$after"; echo
  echo "--- Verificación después del ataque (código $c1)"; echo "$t1"; echo; echo "JSON: $j1"; echo
  echo "--- Se borra el evento falso y se verifica otra vez (código $VCODE)"; echo "$VTEXT"; } | save "06_ataque_insertar.txt"
check 06 "Ataque D: insertar un evento falso" "$d" "esperado unchained; código $c1"
check 06b "cadena intacta al restaurar" "$([[ $(field valid) == true ]]; echo $?)" ""

last=$(mongo 'print(db.events.find({seq: {$exists: true}}).sort({seq: -1}).limit(1).toArray()[0]._id)' | tail -1 | tr -d '\r')
attack 07 07_ataque_truncar.txt "Ataque E: borrar el último evento" "$last" \
  "printjson(db.events.deleteOne({_id: \"$last\"}));" truncated \
  "Se borra el evento más reciente: no queda hueco en la cadena, pero agr-audit-lo conoce la cabeza."

# ---- 08 · CF1 · Cold Spare: el pod de agr-audit-lo cae y llegan eventos mientras tanto ----------------------
verify; seq0=$(field head_seq); tot0=$(field total_events)
old=$(k get pods -l app=agr-audit-lo -o jsonpath='{.items[0].metadata.name}')
t0=$(date +%s)
k delete pod "$old" --wait=false >/dev/null
late=0
for i in 1 2 3; do publish "s5-$RUN-caida-$i" && late=$((late + 1)); done
k wait --for=delete "pod/$old" --timeout=120s >/dev/null 2>&1
new=""
for _ in $(seq 1 120); do
  new=$(k get pods -l app=agr-audit-lo -o jsonpath='{range .items[?(@.status.containerStatuses[0].ready==true)]}{.metadata.name}{end}')
  [[ -n "$new" && "$new" != "$old" ]] && break; sleep 1
done
t1=$(date +%s)
n=0; for _ in $(seq 1 30); do n=$(mongo "print(db.events.countDocuments({event_id: {\$regex: \"^s5-$RUN-caida-\"}, seq: {\$exists: true}}))" | tail -1 | tr -d '\r'); [[ "$n" -ge 3 ]] && break; sleep 1; done
verify
ok=$([[ $(field valid) == true && "$n" -ge 3 && $(field head_seq) -eq $((seq0 + 3)) ]]; echo $?)
{ echo "CF1 · Cold Spare de agr-audit-lo con eventos llegando durante la caída."; echo
  echo "Pod borrado: $old  ·  pod nuevo listo: $new  ·  tiempo sin escritor: $((t1 - t0)) s"
  echo "Eventos publicados mientras no había escritor: $late/3 (esperaron en la cola durable audit.vote-registered)"
  echo "Cabeza antes: seq $seq0, $tot0 eventos  ·  después: seq $(field head_seq), $(field total_events) eventos"
  echo; mongo "db.events.find({event_id: {\$regex: \"^s5-$RUN-caida-\"}}, {_id: 0, event_id: 1, seq: 1, hash: 1}).sort({seq: 1}).forEach(d => print(EJSON.stringify(d)))"
  echo; echo "> agora audit verify (código $VCODE)"; echo "$VTEXT"; } | save "08_cold_spare.txt"
check 08 "Cold Spare: pod recreado, eventos encadenados" "$ok" "sin escritor $((t1 - t0)) s; $n de 3 eventos encadenados; seq $seq0 -> $(field head_seq)"

# ---- Resumen ---------------------------------------------------------------------------------------------------
{ printf '%-4s %-50s %-6s %s\n' "Id" "Prueba" "Estado" "Detalle"; printf -- '-%.0s' $(seq 1 100); echo
  printf '%s\n' "${SUMMARY[@]}"; echo; echo "Fallas: $fails"; } | save "00_resumen.txt"
echo
[[ $fails -gt 0 ]] && { echo "Hay $fails falla(s). Ver p4/seguridad/s5/evidencia/00_resumen.txt"; exit 1; }
echo "Listo. Evidencias en p4/seguridad/s5/evidencia/"
