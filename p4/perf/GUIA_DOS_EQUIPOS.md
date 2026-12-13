# Guía corta: AGORA y las pruebas de rendimiento en los dos equipos

Para la corrida oficial del PLAN_P4 §6 (línea base, R1 Load Balancer y R2 Cache-Aside) en el clúster k3s de dos
equipos. Todo se ejecuta desde la raíz del repositorio, en la rama `p4-maicol`, con `kubectl` apuntando al clúster
(en Windows: `export KUBECTL="wsl kubectl"` y Git Bash o WSL). Tiempo total: unas 3 horas, 2 de ellas de pruebas.

## 0. Antes de empezar: las imágenes

El clúster descarga las imágenes de GHCR, pero **GitHub Actions solo las publica para `main` y para ramas `p4/…`**.
Sin este paso corre el `agr-election-lo` viejo, sin caché, y R2 no mide nada.

```bash
git push origin p4-maicol:p4/maicol      # CI publica las 11 imágenes con la etiqueta p4-maicol
```

Espere a que el workflow termine en verde (pestaña *Actions* del repositorio). Si las imágenes de GHCR son privadas,
cada nodo necesita poder descargarlas (`docker login ghcr.io` o un `imagePullSecret`).

## 1. Los dos nodos (con Esteban)

```bash
kubectl get nodes -o wide                       # dos nodos Ready (agora-control y agora-worker)
kubectl label node agora-control agora-data=true --overwrite   # las bases y el broker van a este nodo
kubectl -n kube-system get deploy metrics-server  # lo usa run.sh para la CPU de cada pod
```

La red entre pods de nodos distintos tiene que funcionar antes de desplegar: k3s instalado con
`--flannel-iface tailscale0` (o `--flannel-backend wireguard-native`) y `--disable traefik` (README, sección del P4).
**Use cable en los dos equipos** y cierre todo lo demás (Docker Compose de AGORA incluido) mientras se mide.

> Sin acceso al equipo de Esteban: clúster propio con dos equipos por Wi-Fi en
> [`GUIA_CASA_WIFI.md`](GUIA_CASA_WIFI.md).

## 2. Configuración que no está en Git (una sola vez)

```bash
git fetch && git checkout p4-maicol && git pull
bash k8s/preparar-configuracion.sh              # Secret agora-credentials (incluye CACHE_DB_PASSWORD)
bash p4/seguridad/crear-secret-tls.sh           # Secret agr-proxy-tls (S1)
bash p4/io1/crear-secret-interop.sh             # Secret agr-interop-keys (IO1)
```

## 3. Desplegar con las imágenes de la rama

Un overlay que cambia la etiqueta `main` por `p4-maicol`. Es una etiqueta nueva, así que ningún nodo usa una copia
vieja (`imagePullPolicy: IfNotPresent`).

```bash
mkdir -p ../agora-overlay
{
  echo "resources: [ $(realpath --relative-to=../agora-overlay k8s) ]"
  echo "images:"
  for c in agr-proxy-rp agr-web-fr agr-gateway-or agr-auth-lo agr-voter-lo agr-election-lo agr-vote-lo \
           agr-results-lo agr-audit-lo agr-admin-fr agr-interop-io; do
    echo "  - {name: ghcr.io/cam152/arquisoft/$c, newTag: p4-maicol}"
  done
} > ../agora-overlay/kustomization.yaml

kubectl apply -k ../agora-overlay
kubectl -n agora get pods -o wide -w             # Ctrl+C cuando todos estén Running y 1/1 (unos 3 minutos)
```

Comprobaciones rápidas:

```bash
kubectl -n agora get pods --no-headers | awk '{split($2,a,"/"); if($3!="Running"||a[1]!=a[2]) print}'   # vacío = bien
kubectl -n agora get pods -l app=agr-gateway-or -o wide  # réplicas en los dos nodos
NODE_IP=<IP de un nodo> bash p4/seguridad/s3/probar-flujo-k8s.sh   # 8/8: flujo completo por HTTPS
```

## 4. Pruebas de rendimiento

k6 corre en Docker. Lo ideal es **un tercer equipo** en la misma red, con `kubectl` y el kubeconfig del clúster; si
no hay, el mismo equipo en **todas** las corridas (PLAN_P4 §6). Anote en `config.txt` cuál fue.

```bash
export KUBECTL=kubectl                          # o "wsl kubectl"
export BASE_URL=https://<IP de un nodo>/api     # opcional: si no, la toma del Service del proxy
p4/perf/run-all.sh                               # base, lb y cache, dos veces cada una (~1,5 a 2 h)
```

- Por fases, si hay que repartir el tiempo: `p4/perf/run-all.sh base`, luego `lb` y luego `cache`.
- Siembra los votantes de carga, borra los votos entre corridas y sube el límite de login solo durante la prueba. Al
  terminar (también si falla o se cancela con Ctrl+C) deja gateway 2, election 3, la caché encendida y el límite
  original.
- **Nadie despliega ni corre otra prueba mientras tanto** (la ventana de pruebas del sábado en el plan).

Al terminar:

```bash
python3 p4/perf/make_charts.py                   # gráficas en p4/perf/charts/ y p4/perf/results/RESUMEN.md
```

Revise en `RESUMEN.md`: **0 % de error** en los niveles que cuentan, el **reparto entre réplicas** (`CUMPLE`), la
**tasa de HIT** con la caché encendida (≥ 90 %) y los avisos de **variación > 10 %** entre repeticiones (en ese caso se
repite esa configuración: `REPEAT=1 p4/perf/run-all.sh lb`). Para la sección 4.2.4 hace falta además el **CPU y la
RAM de los dos equipos** (`lscpu`, `free -h`).

## 5. Apoyo a Esteban (C3) y Camilo (C1, C4)

```bash
# terminal 1: carga constante de 3 minutos
p4/perf/run.sh r5_c3-nodo r5-steady.js "$BASE_URL" DURATION=3m
# terminal 2: la falla, con la hora anotada en la misma corrida
p4/perf/mark.sh "apago agora-worker"
```

## 6. Guardar

```bash
git add p4/perf/results p4/perf/charts
git commit -m "P4: resultados de rendimiento en el clúster de dos equipos"
git push origin p4-maicol
```

## Si algo falla

| Síntoma | Qué hacer |
|---|---|
| `ImagePullBackOff` | La etiqueta `p4-maicol` no existe todavía (paso 0) o el nodo no puede entrar a GHCR. `kubectl -n agora describe pod <pod>` dice cuál |
| Pods `Pending` en las bases | Falta la etiqueta `agora-data=true` en un nodo (paso 1) |
| Un servicio no llega a otro del otro nodo | La red entre nodos (flannel). Pruebe un pod contra la IP de un pod del otro nodo antes de seguir |
| `VOTERS=… no alcanza` | Si subió `R2_LEVELS`, suba `VOTERS` a VUs máximos × 200 |
| Muchos 429 en el login durante R2 | `run-all.sh` sube el límite; si corrió `run.sh` suelto, súbalo a mano como en el README de `p4/perf` |
| La caché no da HIT | `kubectl -n agora get deploy agr-election-lo -o yaml \| grep -A1 CACHE_ENABLED` y la imagen debe ser `:p4-maicol` |
| Disco lleno en un nodo | kubelet borra imágenes que no están en uso cuando el disco pasa del 85 %. Libere espacio antes de empezar |

Más detalle: [`p4/perf/README.md`](README.md) y la prueba previa en k3d:
[`p4/evidencias/integracion_k3d/`](../evidencias/integracion_k3d/README.md).
