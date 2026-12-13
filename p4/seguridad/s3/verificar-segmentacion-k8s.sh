#!/usr/bin/env bash
# verificar-segmentacion-k8s.sh — Matriz de alcanzabilidad entre pods (Prototipo 4, S3 en k3s, equipo 1b)
# Responsable: Camilo. Es la versión para Kubernetes de p3/s3/verify-segmentation.sh.
#
# Para cada componente de AGORA (origen) abre una conexión TCP hacia el puerto de servicio de cada otro componente
# (destino) DESDE EL ESPACIO DE RED DEL POD DE ORIGEN, así que las NetworkPolicies que se aplican son las de ese pod:
#   - Deployments y StatefulSets: un contenedor efímero busybox dentro de un pod real del componente (kubectl debug).
#     Comparte la red del pod y por eso hereda sus políticas. Queda en el pod como contenedor terminado hasta que el
#     pod se reemplace (Kubernetes no borra contenedores efímeros).
#   - agr-admin-fr: es un pod bajo demanda; se crea uno de busybox con su etiqueta (app=agr-admin-fr).
#   - "intruso": un pod nuevo en el namespace agora SIN etiquetas (por ejemplo, alguien que logra crear un pod).
#   - "otro-ns": un pod en el namespace default (otra aplicación del mismo clúster).
# Cada destino se prueba por el nombre del Service (IP virtual) y, si no abre, por la IP del pod (para que un Service
# mal configurado no oculte un camino abierto). También prueba la salida a internet y que el DNS del clúster responda.
#
# Clasificación de cada camino abierto, contra p4/seguridad/s3/flujos-k8s.md:
#   F#  flujo permitido (F3–F19, F21–F25)
#   P   la entrada pública: agr-proxy-rp:443, que acepta a cualquier origen (es la misma puerta de un cliente externo)
#   X   camino NO autorizado (por nombre) · X* solo por IP de pod   <- la medida del escenario es cuántos hay
#   .   bloqueado · -  mismo componente
# En Docker un bridge no es direccional (columna R del P3) y los seis servicios compartían agr-back-net (B8). Una
# NetworkPolicy sí es direccional y por pod: en k3s ambos casos cuentan como X.
#
# Uso (Git Bash o Linux, desde la raíz del repo, con kubectl apuntando al clúster):
#   bash p4/seguridad/s3/verificar-segmentacion-k8s.sh [archivo-salida]
#   Antes:   kubectl delete -k k8s/policies/ ; bash ... p4/seguridad/s3/matriz_antes_k8s.txt
#   Después: kubectl apply  -k k8s/policies/ ; bash ... p4/seguridad/s3/matriz_despues_k8s.txt
# Variables: NS (agora), IMG (busybox:1.36), TIMEOUT (2 s por intento), WARMUP (15 s de espera en los pods nuevos).
set -uo pipefail
export MSYS_NO_PATHCONV=1

OUT="${1:-}"
NS="${NS:-agora}"
IMG="${IMG:-busybox:1.36}"
TIMEOUT="${TIMEOUT:-2}"
# Los pods nuevos (admin, intruso, otro-ns) esperan antes de probar: kube-router programa las reglas de un pod unos
# segundos después de que arranca, y en esa ventana sus conexiones no se filtran (se mide aparte con WARMUP=0).
WARMUP="${WARMUP:-15}"
RUN="s3$(date +%H%M%S)"
k() { kubectl -n "$NS" "$@"; }

# destino -> puerto de servicio
declare -A PORT=(
  [agr-proxy-rp]=443 [agr-web-fr]=3000 [agr-interop-io]=8006 [agr-gateway-or]=8080
  [agr-auth-lo]=8081 [agr-voter-lo]=8001 [agr-election-lo]=8000
  [agr-vote-lo]=8002 [agr-results-lo]=8004 [agr-audit-lo]=8005
  [agr-auth-db]=5432 [agr-voters-db]=5432 [agr-elections-db]=5432
  [agr-votes-db]=27017 [agr-results-db]=6379 [agr-audit-db]=27017
  [agr-broker-as]=5672 [agr-cache-db]=6379
)
DESTS=(agr-proxy-rp agr-web-fr agr-interop-io agr-gateway-or agr-auth-lo agr-voter-lo agr-election-lo agr-vote-lo
       agr-results-lo agr-audit-lo agr-auth-db agr-voters-db agr-elections-db agr-votes-db agr-results-db
       agr-audit-db agr-broker-as agr-cache-db)
SHORT=(proxy web interop gw auth voter elec vote res audit authDB votrsDB elecDB votesDB resDB audDB broker cache)
SOURCES=("${DESTS[@]}" agr-admin-fr intruso otro-ns)

# Flujos permitidos (origen>destino): p3/s3/flujos-permitidos.md §3 y los nuevos del P4 (flujos-k8s.md)
declare -A FLOW=(
  [agr-proxy-rp\>agr-web-fr]=F21 [agr-proxy-rp\>agr-gateway-or]=F22 [agr-proxy-rp\>agr-interop-io]=F23
  [agr-web-fr\>agr-gateway-or]=F3 [agr-admin-fr\>agr-gateway-or]=F4 [agr-interop-io\>agr-gateway-or]=F24
  [agr-gateway-or\>agr-auth-lo]=F5 [agr-gateway-or\>agr-voter-lo]=F6
  [agr-gateway-or\>agr-election-lo]=F7 [agr-gateway-or\>agr-vote-lo]=F8
  [agr-gateway-or\>agr-results-lo]=F9 [agr-gateway-or\>agr-audit-lo]=F10
  [agr-auth-lo\>agr-auth-db]=F11 [agr-election-lo\>agr-elections-db]=F12
  [agr-voter-lo\>agr-voters-db]=F13 [agr-vote-lo\>agr-votes-db]=F14
  [agr-results-lo\>agr-results-db]=F15 [agr-audit-lo\>agr-audit-db]=F16
  [agr-vote-lo\>agr-broker-as]=F17 [agr-results-lo\>agr-broker-as]=F18
  [agr-audit-lo\>agr-broker-as]=F19
  [agr-election-lo\>agr-cache-db]=F25
)
classify() { # $1 origen  $2 destino
  local key="$1>$2"
  if [[ -n "${FLOW[$key]:-}" ]]; then echo "${FLOW[$key]}"
  elif [[ "$2" == agr-proxy-rp ]]; then echo P
  else echo X; fi
}

first_pod() { k get pods -l "app=$1" --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.name}' 2>/dev/null; }
pod_ip()    { k get pod "$1" -o jsonpath='{.status.podIP}' 2>/dev/null; }

# ---- Destinos presentes ----------------------------------------------------------------------------------------
targets=""
present=()
for d in "${DESTS[@]}"; do
  p=$(first_pod "$d")
  [[ -z "$p" ]] && continue
  present+=("$d")
  targets+="$d ${PORT[$d]} $(pod_ip "$p")"$'\n'
done
[[ ${#present[@]} -eq 0 ]] && { echo "No hay pods de AGORA en el namespace $NS." >&2; exit 1; }

# Lo que corre cada sonda: una línea "destino RESULTADO" por destino, más DNS e internet.
PROBE='
sleep "${W:-0}"
echo "$TARGETS" | while read -r name port ip; do
  [ -z "$name" ] && continue
  [ "$name" = "$SRC" ] && { echo "$name SELF"; continue; }
  if nc -z -w "$T" "$name.$NS.svc.cluster.local" "$port" 2>/dev/null; then echo "$name NAME"; continue; fi
  if [ -n "$ip" ] && nc -z -w "$T" "$ip" "$port" 2>/dev/null; then echo "$name IP"; continue; fi
  echo "$name CLOSED"
done
if nslookup agr-gateway-or.$NS.svc.cluster.local >/dev/null 2>&1; then echo "@dns YES"; else echo "@dns NO"; fi
if wget -q -T 4 -O /dev/null http://example.com 2>/dev/null; then echo "@internet YES"; else echo "@internet NO"; fi
'

TMP=$(mktemp -d); trap 'rm -rf "$TMP"; cleanup_pods' EXIT
cleanup_pods() {
  k delete pod "probe-admin-$RUN" "probe-intruso-$RUN" --ignore-not-found --wait=false >/dev/null 2>&1
  kubectl -n default delete pod "probe-otro-ns-$RUN" --ignore-not-found --wait=false >/dev/null 2>&1
}

# Contenedor efímero en el pod del componente; espera a que termine y guarda su salida.
probe_in_pod() { # $1 componente
  local src="$1" pod name code=""
  pod=$(first_pod "$src")
  [[ -z "$pod" ]] && return
  name="probe-$RUN"
  k debug "pod/$pod" -q --image="$IMG" --container="$name" --profile=general \
    --env="SRC=$src" --env="NS=$NS" --env="T=$TIMEOUT" --env="TARGETS=$targets" -- sh -c "$PROBE" >/dev/null 2>&1
  # Hasta 5 min: con todas las sondas a la vez, el nodo de 4 hilos tarda en crear su contenedor efímero.
  for _ in $(seq 1 300); do
    code=$(k get pod "$pod" -o jsonpath="{.status.ephemeralContainerStatuses[?(@.name==\"$name\")].state.terminated.exitCode}" 2>/dev/null)
    [[ -n "$code" ]] && break
    sleep 1
  done
  for _ in 1 2 3; do
    k logs "$pod" -c "$name" >"$TMP/$src" 2>/dev/null && grep -q '^@internet' "$TMP/$src" && break
    sleep 2
  done
  echo "$pod @ $(k get pod "$pod" -o jsonpath='{.spec.nodeName}' 2>/dev/null)" >"$TMP/$src.pod"
}

# Pod de busybox con o sin etiqueta: corre la sonda y termina.
probe_pod() { # $1 origen  $2 namespace  $3 nombre del pod  $4 etiquetas (o vacío)
  local src="$1" ns="$2" pod="$3" labels="$4"
  kubectl -n "$ns" run "$pod" --image="$IMG" --restart=Never ${labels:+--labels="$labels"} \
    --env="SRC=$src" --env="NS=$NS" --env="T=$TIMEOUT" --env="W=$WARMUP" --env="TARGETS=$targets" -- sh -c "$PROBE" >/dev/null 2>&1
  for _ in $(seq 1 150); do
    phase=$(kubectl -n "$ns" get pod "$pod" -o jsonpath='{.status.phase}' 2>/dev/null)
    [[ "$phase" == Succeeded || "$phase" == Failed ]] && break
    sleep 1
  done
  kubectl -n "$ns" logs "$pod" >"$TMP/$src" 2>/dev/null
  echo "$pod ($ns) @ $(kubectl -n "$ns" get pod "$pod" -o jsonpath='{.spec.nodeName}' 2>/dev/null)" >"$TMP/$src.pod"
}

for s in "${present[@]}"; do probe_in_pod "$s" & done
probe_pod agr-admin-fr "$NS" "probe-admin-$RUN" "app=agr-admin-fr" &
probe_pod intruso "$NS" "probe-intruso-$RUN" "" &
probe_pod otro-ns default "probe-otro-ns-$RUN" "" &
wait

# ---- Informe ---------------------------------------------------------------------------------------------------
REP="$TMP/report.txt"
npol=$(k get networkpolicy --no-headers 2>/dev/null | wc -l | tr -d ' ')
{
  echo "Matriz de alcanzabilidad entre pods · AGORA en Kubernetes (Prototipo 4, S3)"
  echo "$(date '+%Y-%m-%d %H:%M:%S %z') · rama $(git rev-parse --abbrev-ref HEAD 2>/dev/null) ($(git rev-parse --short HEAD 2>/dev/null))"
  echo "Clúster: $(kubectl config current-context 2>/dev/null) · $(kubectl version 2>/dev/null | grep -i '^server' | sed 's/^Server Version: //')"
  echo "Nodos: $(kubectl get nodes --no-headers 2>/dev/null | awk '{printf "%s(%s) ", $1, $2}')"
  echo "NetworkPolicies en $NS: $npol"
  k get networkpolicy 2>/dev/null | sed 's/^/  /'
  echo
  echo "Pod de origen de cada fila:"
  for s in "${SOURCES[@]}"; do [[ -f "$TMP/$s.pod" ]] && printf '  %-17s %s\n' "$s" "$(cat "$TMP/$s.pod")"; done
  echo
  echo "Leyenda: F#=flujo permitido abierto · P=entrada pública (proxy:443, abierta a todo origen)"
  echo "         X=camino NO autorizado (por nombre) · X*=solo por IP de pod · .=bloqueado · -=mismo componente"
  echo
  printf '%-17s' "origen \\ destino"
  for i in "${!DESTS[@]}"; do [[ " ${present[*]} " == *" ${DESTS[$i]} "* ]] && printf '%-8s' "${SHORT[$i]}"; done
  printf '%-5s%s\n' "dns" "internet"
} >"$REP"

declare -i nF=0 nP=0 nX=0 nNet=0 nBlocked=0 nDns=0 nSrc=0
xlist=""; flist=""
declare -A SEEN=()
for s in "${SOURCES[@]}"; do
  [[ -f "$TMP/$s" ]] || continue
  nSrc+=1
  line=$(printf '%-17s' "$s")
  for d in "${present[@]}"; do
    r=$(awk -v d="$d" '$1==d{print $2}' "$TMP/$s")
    case "$r" in
      SELF) cell="-";;
      NAME|IP)
        c=$(classify "$s" "$d"); cell="$c"
        case "$c" in
          F*) nF+=1; SEEN[$c]=1;;
          P) nP+=1;;
          X) nX+=1; xlist+="  $s -> $d:${PORT[$d]} ($r)"$'\n'; [[ $r == IP ]] && cell="X*";;
        esac;;
      "") cell="?";;
      *) cell="."; nBlocked+=1;;
    esac
    line+=$(printf '%-8s' "$cell")
  done
  dns=$(awk '$1=="@dns"{print $2}' "$TMP/$s"); inet=$(awk '$1=="@internet"{print $2}' "$TMP/$s")
  [[ "$dns" == YES ]] && { line+=$(printf '%-5s' "sí"); nDns+=1; } || line+=$(printf '%-5s' "no")
  if [[ "$inet" == YES ]]; then line+="SÍ"; nNet+=1; else line+="no"; fi
  echo "$line" >>"$REP"
done

# Flujos permitidos que deberían estar abiertos y no lo están (romperían el sistema).
for key in "${!FLOW[@]}"; do
  f="${FLOW[$key]}"; src="${key%%>*}"; dst="${key##*>}"
  [[ -f "$TMP/$src" && " ${present[*]} " == *" $dst "* ]] || continue
  [[ -z "${SEEN[$f]:-}" ]] && flist+="  $f $src -> $dst:${PORT[$dst]}"$'\n'
done

{
  echo
  echo "Resumen"
  echo "  Orígenes probados:                         $nSrc"
  echo "  Flujos permitidos abiertos (F):            $nF"
  echo "  Entrada pública proxy:443 (P):             $nP"
  echo "  Caminos NO autorizados abiertos (X):       $nX"
  echo "  Pares bloqueados:                          $nBlocked"
  echo "  Orígenes que resuelven el DNS del clúster: $nDns de $nSrc"
  echo "  Orígenes con salida a internet:            $nNet de $nSrc"
  if [[ -n "$flist" ]]; then echo; echo "Flujos permitidos CERRADOS (el sistema no funcionaría):"; printf '%s' "$flist" | sort -V; fi
  if [[ -n "$xlist" ]]; then echo; echo "Caminos no autorizados:"; printf '%s' "$xlist"; fi
} >>"$REP"

cat "$REP"; [[ -n "$OUT" ]] && cp "$REP" "$OUT"
exit 0
