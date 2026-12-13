# Pruebas de rendimiento del Prototipo 4 (`p4/perf/`)

Responsable: Maicol (PLAN_P4 §3 y §6). Herramientas para la **línea base**, **Rendimiento 1 · Load Balancer**,
**Rendimiento 2 · Cache-Aside** y la carga constante de apoyo a las pruebas de confiabilidad (Hot Spare, Cluster y
Circuit Breaker), contra AGORA desplegado en el clúster k3s. Parten de `p3/perf/`: mismos scripts de k6, mismos
niveles y mismos votantes de carga, así que los números del P4 se pueden comparar con los del P3.

| Archivo | Qué hace |
|---|---|
| `r1-read.js` | **Carga de lectura** (R1 del P3): `GET /elections` y `GET /results/{id}` por niveles (50 a 1500 usuarios) |
| `r2-write.js` | **Carga de voto** (R2 del P3): login y voto, la saga completa, por niveles (10 a 200 usuarios), un votante distinto por iteración |
| `r5-steady.js` | **Carga constante** (60 usuarios, 3 min, 20 % vota) para borrar pods, apagar un nodo o detener un servicio |
| `run.sh` | Corre **una** prueba y guarda la corrida con su configuración, los pods por nodo, la CPU por pod, las réplicas y los contadores de la caché |
| `run-all.sh` | Línea base + Rendimiento 1 (1, 2 y 3 réplicas) + Rendimiento 2 (caché apagada y encendida), cada una dos veces, y deja el clúster como estaba |
| `seed.sh` | Siembra los votantes de carga en `agr-auth-db` y reinicia su participación en `agr-voters-db` (por `kubectl exec`) |
| `mark.sh` | Anota la hora de una falla en la corrida en curso (aparece como línea vertical en la gráfica de la carga constante) |
| `make_charts.py` | Gráficas en `charts/` y tablas en `results/RESUMEN.md` |
| `seed-voters.sql` | Votantes `9000001` … `9040000` con la clave `123456` (copia de `p3/perf/`) |

## Requisitos

- Acceso al clúster con `kubectl` (en Windows con WSL: `export KUBECTL="wsl kubectl"`) y `metrics-server`
  respondiendo (`kubectl top nodes`; viene con k3s).
- Docker en la máquina que genera la carga (k6 corre en la imagen `grafana/k6:0.54.0`, la misma del P3). Con k6
  instalado se puede usar `K6_DOCKER=0`.
- AGORA desplegado (`kubectl apply -k k8s/`) con `agr-cache-db`, el Secret TLS del proxy y una elección abierta con
  candidatos.
- Python con `matplotlib` para las gráficas (`.venv/bin/pip install matplotlib`).

**Reglas (PLAN_P4 §6):** mismo entorno en todas las corridas (mismos nodos, red por cable, k6 siempre en la misma
máquina y nada más corriendo); nadie despliega durante la ventana de pruebas; antes de cada carga de voto se borran
las participaciones de los votantes de carga y se sube el límite de login de S4 solo para la prueba; cada corrida
importante se hace dos veces, y si difieren en más del 10 % se hace una tercera (`RESUMEN.md` lo marca).

## Cómo correr todo

```bash
export KUBECTL=kubectl                  # o "wsl kubectl"
p4/perf/run-all.sh                      # base, lb y cache; o una fase: p4/perf/run-all.sh cache
```

`BASE_URL` sale sola de la IP del Service `LoadBalancer` del proxy (`https://<IP>/api`); se puede fijar con
`BASE_URL=https://192.168.1.10/api`. `run-all.sh` sigue la tabla del PLAN_P4 §6:

| Fase | Configuraciones | Carga | Etiquetas |
|---|---|---|---|
| `base` · Línea base | 1 réplica del gateway y de `agr-election-lo`, `CACHE_ENABLED=false` | lectura y voto | `base_lectura-1x`, `base_voto-1x` |
| `lb` · Rendimiento 1 · Load Balancer | 2 y 3 réplicas del gateway **y** de `agr-election-lo`, sin caché | lectura y voto | `lb_lectura-2x`, `lb_voto-3x`, … |
| `cache` · Rendimiento 2 · Cache-Aside | 3 réplicas, `CACHE_ENABLED` apagada y encendida | lectura | `cache_lectura-off`, `cache_lectura-on` |

La configuración de 1 réplica es a la vez la línea base y el primer punto del Load Balancer. Con 2 y 3 réplicas se
guarda el reparto por réplica del log del proxy (`p4/rd1/reparto-por-replica.sh` de Cristian, columna
`$upstream_addr`). La caché se enciende y se apaga con `kubectl set env deploy/agr-election-lo CACHE_ENABLED=…`, sin
reconstruir la imagen. Al terminar (también si falla) vuelve a 2 réplicas del gateway, 3 de election, caché encendida
y el límite de login original, y genera las gráficas.

Variables: `REPEAT` (2), `R1_LEVELS` (50,200,500,1000,1500), `R2_LEVELS` (10,25,50,100,200), `LEVEL_DURATION` (30s),
`SETTLE` (30 s entre corridas) y `VOTERS` (40000). **`VOTERS` tiene que ser al menos el máximo de `R2_LEVELS` × 200**,
porque cada VU de voto usa su propio bloque de 200 votantes; si no alcanza, `run-all.sh` se niega a empezar. Para
validar la herramienta en poco tiempo (como en `p4/evidencias/integracion_k3d/`):
`REPEAT=1 R1_LEVELS=50,200,500 R2_LEVELS=10,25,50 LEVEL_DURATION=20s SETTLE=10 VOTERS=10000 p4/perf/run-all.sh`.

## Una prueba suelta

```bash
p4/perf/run.sh lb_lectura-3x-run1 r1-read.js https://192.168.1.10/api LEVELS=200,500,1000
p4/perf/seed.sh reset && p4/perf/run.sh lb_voto-3x-run1 r2-write.js https://192.168.1.10/api
.venv/bin/python p4/perf/make_charts.py
```

## Apoyo a las pruebas de confiabilidad (Esteban y Camilo)

```bash
# terminal 1: carga constante de 5 minutos
p4/perf/run.sh c3_nodo r5-steady.js https://192.168.1.10/api DURATION=5m
# terminal 2: la falla, con su hora anotada en la misma corrida
p4/perf/mark.sh "apago agora-worker"
p4/perf/mark.sh "borro un pod del gateway" -- kubectl -n agora delete pod -l app=agr-gateway-or --wait=false
```

`make_charts.py` dibuja `charts/r5_<etiqueta>.png` (respuestas correctas y errores por segundo, con las marcas) y
agrega a `RESUMEN.md` cuántas peticiones fallaron, en cuántos segundos y las marcas. Así la medida de respuesta de
C1, C3 y C4 ("0 votos fallidos, recuperación en menos de N s") sale de los datos. Para repetir con votos:
`p4/perf/seed.sh reset`.

## Qué queda en cada corrida

`results/<AAAAMMDDTHHMMSS>_<prueba>_<config>/`:

| Archivo | Contenido |
|---|---|
| `config.txt` | Fecha, commit, script, `BASE_URL`, variables, imagen de k6, equipo que generó la carga, `kubectl get nodes -o wide` y la hora de inicio y fin de k6 |
| `pods-antes.txt`, `pods-despues.txt` | `kubectl get pods -o wide`: en qué nodo estaba cada réplica |
| `deploy-antes.txt` | Réplicas e imágenes de cada Deployment y el `LOGIN_RATE` del proxy |
| `summary.txt`, `summary.json` | Resumen de k6 por nivel (p50, p95, p99, req/s, errores) |
| `k6.log` | Salida completa de k6 |
| `top-pods.csv`, `top-resumen.txt` | CPU y memoria de cada pod cada 5 s, y el promedio y el máximo por componente |
| `replicas.csv` | Réplicas listas y deseadas de cada Deployment, cada 5 s |
| `cache.txt` | `CACHE_ENABLED` de `agr-election-lo` y los contadores HIT/MISS de `agr-cache-db` antes y después |
| `requests.csv.gz` | Cada petición con su hora y su código (carga constante) |
| `eventos.txt` | Las marcas de `mark.sh` |
| `reparto.txt` | Peticiones por réplica del gateway según el proxy (con 2 y 3 réplicas) |

## Gráficas (`charts/`)

| Archivo | Para |
|---|---|
| `r1_lb_lectura.png`, `r1_lb_voto.png` | Rendimiento 1: req/s y p95 contra usuarios con 1, 2 y 3 réplicas |
| `r1_lb_escalabilidad.png` | Rendimiento 1: capacidad máxima relativa a 1 réplica, contra el escalado ideal y la medida (c) (×1,3) |
| `r1_lb_cpu.png` | Rendimiento 1: CPU por componente con la carga de lectura; muestra si el cuello pasa a `agr-elections-db` |
| `r2_cache.png` | Rendimiento 2: req/s, p95 y CPU de `agr-elections-db` con la caché apagada y encendida |
| `r5_<etiqueta>.png` | Confiabilidad: errores por segundo durante la falla |
