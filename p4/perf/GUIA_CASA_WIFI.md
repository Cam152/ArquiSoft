# Clúster propio de dos equipos por Wi-Fi (sin el equipo de Esteban)

Variante de [`GUIA_DOS_EQUIPOS.md`](GUIA_DOS_EQUIPOS.md) para montar el clúster k3s con **dos equipos propios en la
misma red Wi-Fi de casa**. Aquí solo se cambia la instalación del clúster (pasos 1 a 4). Después se sigue la guía
original desde su **paso 1** (etiqueta, Secrets, overlay, despliegue y pruebas).

| Equipo | Nombre del nodo | Papel |
|---|---|---|
| Equipo A (IP Wi-Fi `192.168.100.69`, interfaz `wlp7s0`) | `agora-control` | servidor k3s, bases de datos y broker (`agora-data=true`), corre k6 |
| Equipo B | `agora-worker` | agente k3s, réplicas de los servicios |

Los dos equipos usan Linux. Si las IP cambian (DHCP), reemplácelas en todos los comandos. Lo mejor es reservarlas en el
router.

## 0. Imágenes (una sola vez, ya hecho)

`git push origin p4-maicol:p4/maicol` publica en GHCR las imágenes con la etiqueta `p4-maicol`. Espere el check verde
en *Actions*. Si vuelve a cambiar código de un servicio, repita el push.

## Atajo: `k3s-casa.sh` (hace los pasos 1 a 3)

Detecta la interfaz Wi-Fi y la IP, apaga el ahorro de energía (también tras reiniciar), abre los puertos en ufw e
instala k3s con el nombre de nodo correcto:

```bash
sudo bash p4/perf/k3s-casa.sh server                         # equipo A: imprime el token
sudo bash p4/perf/k3s-casa.sh agent 192.168.100.69 <token>   # equipo B
```

Antes, en B: `ping -c 5 192.168.100.69` y `df -h /` (menos del 70 %). Luego siga en el paso 4.

## 1. Preparar los dos equipos (A y B)

```bash
ip -4 -br addr                         # IP e interfaz Wi-Fi (normalmente wlp…); anótelas
ping -c 5 <IP del otro equipo>         # debe responder. Si no, el router aísla clientes (AP isolation): desactívelo
sudo iw dev <interfaz wifi> set power_save off   # el ahorro de energía del Wi-Fi mete picos de 100+ ms
df -h /                                 # menos del 70 % usado; si no, libere espacio (docker system prune -a)
docker compose down                     # en la carpeta de AGORA, si estaba corriendo
```

Si hay firewall (`ufw status`), abra en los dos: `6443/tcp`, `8472/udp` (VXLAN de flannel), `10250/tcp`, `80/tcp` y
`443/tcp`.

```bash
sudo ufw allow 6443/tcp; sudo ufw allow 8472/udp; sudo ufw allow 10250/tcp; sudo ufw allow 80/tcp; sudo ufw allow 443/tcp
```

## 2. Equipo A: servidor k3s

```bash
curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="server \
  --node-name agora-control \
  --node-ip 192.168.100.69 \
  --flannel-iface wlp7s0 \
  --disable traefik \
  --write-kubeconfig-mode 644" sh -

sudo cat /var/lib/rancher/k3s/server/node-token     # token para el equipo B
```

## 3. Equipo B: agente k3s

```bash
curl -sfL https://get.k3s.io | K3S_URL=https://192.168.100.69:6443 K3S_TOKEN=<token del paso 2> \
  INSTALL_K3S_EXEC="agent \
  --node-name agora-worker \
  --node-ip <IP Wi-Fi de B> \
  --flannel-iface <interfaz Wi-Fi de B>" sh -
```

## 4. kubeconfig y comprobaciones (equipo A)

```bash
[ -f ~/.kube/config ] && cp ~/.kube/config ~/.kube/config.bak   # guarda el kubeconfig anterior (k3d)
mkdir -p ~/.kube && cp /etc/rancher/k3s/k3s.yaml ~/.kube/config
kubectl get nodes -o wide                    # agora-control y agora-worker, los dos Ready
```

Red entre pods de nodos distintos (sin esto el gateway no llega a los servicios del otro nodo):

```bash
kubectl run net-a --image=busybox --restart=Never --overrides='{"spec":{"nodeName":"agora-control"}}' -- sleep 600
kubectl run net-b --image=busybox --restart=Never --overrides='{"spec":{"nodeName":"agora-worker"}}' -- sleep 600
kubectl wait --for=condition=Ready pod/net-a pod/net-b --timeout=120s
kubectl exec net-a -- ping -c 5 $(kubectl get pod net-b -o jsonpath='{.status.podIP}')   # 0 % de pérdida
kubectl delete pod net-a net-b
```

Si falla el ping entre pods: revise que `8472/udp` esté abierto en los dos equipos y que `--flannel-iface` sea la
interfaz Wi-Fi correcta.

Si se quiere usar `kubectl` también desde el equipo B: copie `/etc/rancher/k3s/k3s.yaml` de A a `~/.kube/config` de B y
cambie `127.0.0.1` por `192.168.100.69`. Ese archivo tiene credenciales de administrador: **no lo suba a Git**.

## 5. Desplegar y medir

Siga [`GUIA_DOS_EQUIPOS.md`](GUIA_DOS_EQUIPOS.md) desde el **paso 1** (el paso 0 ya está hecho), con
`BASE_URL=https://192.168.100.69/api`. k6 corre en el equipo A en **todas** las corridas.

Antes de `run-all.sh`, deje constancia del entorno (va con los resultados):

```bash
mkdir -p p4/perf/results
{
  echo "# Entorno de la corrida"
  echo "- Clúster k3s propio de dos equipos (no el de Esteban), conectados por **Wi-Fi** (sin cable)."
  echo "- k6 en agora-control (no hay tercer equipo)."
  echo "- Fecha: $(date -Iseconds)"
  echo; echo '```'; kubectl get nodes -o wide; echo '```'
} > p4/perf/results/ENTORNO.md
```

Y añada el CPU y la RAM de los dos equipos (`lscpu | head -20` y `free -h` en cada uno) a ese archivo.

### Wi-Fi: qué esperar

- Más latencia y más variación que con cable. Por eso: power save apagado (paso 1), nadie más usando la red durante las
  pruebas (streaming, descargas), los dos equipos cerca del router y conectados a la banda de 5 GHz si existe.
- Si `RESUMEN.md` marca **variación > 10 %** entre repeticiones, repita esa configuración
  (`REPEAT=1 p4/perf/run-all.sh lb`). Si sigue, se reporta tal cual en el documento, con la nota de que la red es Wi-Fi.
- Si un nodo pasa a `NotReady` durante una prueba, esa corrida no vale: espere a que vuelva y repítala.

## Ubuntu 24.04 o más nuevo: las bases no arrancan

Síntoma: las bases quedan en `CrashLoopBackOff` sin ningún log, `gosu` al 99 % de CPU dentro del pod, pods que se
quedan en `Terminating`, y `journalctl -k | grep apparmor=\"DENIED\"` muestra `operation="signal"` con
`profile="cri-containerd.apparmor.d"`. Causa: AppArmor de Ubuntu no da perfil al `runc` que trae k3s. Arreglo (una vez,
en el equipo afectado; `k3s-casa.sh` ya lo aplica al instalar):

```bash
sudo bash p4/perf/k3s-apparmor-fix.sh
```

## Desinstalar al terminar

```bash
/usr/local/bin/k3s-uninstall.sh          # equipo A
/usr/local/bin/k3s-agent-uninstall.sh    # equipo B
cp ~/.kube/config.bak ~/.kube/config     # equipo A: recupera el kubeconfig anterior
```
