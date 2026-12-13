#!/usr/bin/env bash
# p4/perf/monitor-nodo.sh · evidencia del lado de un nodo durante las pruebas de rendimiento del P4.
#
#   p4/perf/monitor-nodo.sh [salida.csv] [IP a medir]     (Ctrl+C o kill para terminar)
#
# Cada INTERVAL segundos (5) guarda: hora, CPU usada (%), RAM usada (MiB), carga de 1 min, RTT del ping al otro nodo
# (ms), bytes recibidos/enviados por la interfaz Wi-Fi en el intervalo y si el servicio de k3s sigue activo.
# No necesita sudo ni kubectl: sirve en el agente (agora-worker), que no tiene kubeconfig.
set -uo pipefail
export LC_ALL=C   # punto decimal en el CSV

OUT=${1:-p4/perf/results/$(hostname)-monitor.csv}
PEER=${2:-192.168.100.69}
IFACE=${IFACE:-wlp2s0}
INTERVAL=${INTERVAL:-5}
UNIT=$(systemctl is-active --quiet k3s && echo k3s || echo k3s-agent)

mkdir -p "$(dirname "$OUT")"
[[ -s $OUT ]] || echo "timestamp,cpu_pct,mem_used_mib,mem_total_mib,load1,rtt_ms,rx_kib,tx_kib,k3s" >"$OUT"

cpu() { awk '/^cpu /{b=$2+$3+$4+$7+$8+$9; printf "%d %d\n", b, b+$5+$6}' /proc/stat; }   # ocupado, total (jiffies)
net() { echo "$(cat /sys/class/net/$IFACE/statistics/rx_bytes) $(cat /sys/class/net/$IFACE/statistics/tx_bytes)"; }
read -r b0 t0 < <(cpu); read -r r0 x0 < <(net)
echo "Monitor de $(hostname) -> $OUT cada ${INTERVAL}s (ping a $PEER, interfaz $IFACE, servicio $UNIT)"

while sleep "$INTERVAL"; do
  read -r b1 t1 < <(cpu); read -r r1 x1 < <(net)
  cpu_pct=$(awk -v b=$((b1-b0)) -v t=$((t1-t0)) 'BEGIN{printf "%.1f", (t>0) ? 100*b/t : 0}')
  read -r mt mu < <(free -m | awk '/Mem:/{print $2, $3}')
  load=$(cut -d' ' -f1 /proc/loadavg)
  rtt=$(ping -c1 -W1 "$PEER" 2>/dev/null | awk -F'time=' '/time=/{split($2,a," "); print a[1]}')
  echo "$(date -Iseconds),$cpu_pct,$mu,$mt,$load,${rtt:-timeout},$(((r1-r0)/1024)),$(((x1-x0)/1024)),$(systemctl is-active $UNIT)" >>"$OUT"
  b0=$b1 t0=$t1 r0=$r1 x0=$x1
done
