<!-- 04_2_rendimiento.md · Une: Maicol · Revisor: David (PLAN_P4 §4.2).
     4.2.1 escenarios: R1 Load Balancer (Cristian, de artifacts/04_2_rendimiento_RD1.md, solo RD1 -> R1) y R2 Cache-Aside
     (autor David según el plan; borrador de Maicol con el código de agr-election-lo/app/cache.py, para que David lo revise).
     4.2.2 tácticas y 4.2.3 patrones: unidos por Maicol sin repetir. 4.2.4 análisis y resultados: Maicol.
     Identificadores del PLAN_P4 §4.4: R1 y R2 son los escenarios; las cargas del P3 se llaman "carga de lectura" (R1 del
     P3) y "carga de voto" (R2 del P3) para no confundirlas. Resultados: p4/perf/results/RESUMEN.md (make_charts.py). -->

### 4.2 Rendimiento y escalabilidad

El Prototipo 4 responde a dos escenarios de rendimiento y escalabilidad. Los dos atacan el límite que encontró el P3:
en un solo equipo, AGORA se estancaba en unas 1050 lecturas por segundo porque `agr-election-lo` no daba más, y
replicar solo el gateway no subía la capacidad (R4 del P3). R1 reparte la carga entre más réplicas del gateway **y** de
`agr-election-lo`; R2 le quita a `agr-elections-db` las lecturas repetidas.

| # | Problema en el Prototipo 3 | Patrón | Dónde se implementa |
|---|---|---|---|
| R1 | Una sola réplica de `agr-election-lo` limitaba las lecturas; las réplicas del gateway estaban en un solo equipo | **Load Balancer** (obligatorio) | `agr-proxy-rp/nginx.conf`, `k8s/apps/agr-proxy-rp.yaml` (Service headless), Services de `k8s/apps/` |
| R2 | Cada consulta de elecciones iba a PostgreSQL, aunque la respuesta fuera la misma para todos los votantes | **Cache-Aside** (definido por el equipo) | `agr-election-lo/app/cache.py`, `k8s/data/agr-cache-db.yaml` |

#### 4.2.1 Escenarios de rendimiento y escalabilidad

**R1 · Load Balancer: el proxy reparte cada petición entre las réplicas listas del gateway**

| Parte | Descripción |
|---|---|
| **Fuente** | Los votantes, simulados con k6 desde un equipo fuera del clúster. |
| **Estímulo** | Picos de lectura (carga de lectura del P3: 50 a 1500 usuarios que consultan elecciones y resultados) y de votación (carga de voto del P3: 10 a 200 usuarios que inician sesión y votan), como al cierre de una votación. |
| **Artefacto** | `agr-proxy-rp` (upstream `agr_gateway` con `least_conn`), el Service headless `agr-gateway-or-headless` y las réplicas de `agr-gateway-or` y `agr-election-lo`. |
| **Entorno** | Operación normal en el clúster k3s de dos nodos, con 1, 2 y 3 réplicas fijas del gateway y de `agr-election-lo` (caché apagada, `CACHE_ENABLED=false`). k6 reparte los usuarios entre las IP de los dos nodos. |
| **Respuesta** | Cada réplica del proxy envía cada petición a la réplica del gateway que tiene menos peticiones en curso. Nginx vuelve a consultar el DNS cada 5 s, así que detecta las réplicas nuevas o retiradas sin reiniciarse. Al agregar réplicas, la capacidad sube sin errores. |
| **Medida de la respuesta** | (a) Con 3 réplicas del gateway, cada una atiende entre el 23 % y el 43 % de las peticiones (ideal 33 % ± 10 puntos, contado en la columna `up=` del log del proxy). (b) 0 % de respuestas 5xx en R1 y R2, en todos los niveles de carga. (c) Con 3 réplicas del gateway y de `agr-election-lo`, la capacidad máxima de lectura es al menos 1,3 veces la de una réplica. (d) Una réplica agregada durante la carga recibe su primera petición menos de 15 s después de quedar lista (hasta 5 s de caché en CoreDNS más 5 s en Nginx). |

<!-- Umbrales (a) y (c): revisados por Maicol. (c) se mide con la carga de lectura: en la de voto el límite del P3 fue
     agr-auth-lo (BCrypt), que R1 no escala. -->

**R2 · Cache-Aside: las consultas repetidas de elecciones no llegan a la base de datos**

| Parte | Descripción |
|---|---|
| **Fuente** | Los votantes, simulados con k6 desde un equipo fuera del clúster. |
| **Estímulo** | Un pico de consultas como el del cierre de una votación: 50 a 1500 usuarios que piden la lista de elecciones y los resultados una y otra vez (carga de lectura del P3). |
| **Artefacto** | `agr-election-lo` (3 réplicas, `app/cache.py`), la caché `agr-cache-db` (Redis) y `agr-elections-db`. |
| **Entorno** | Operación normal en el clúster k3s, con 3 réplicas del gateway y de `agr-election-lo`. Se compara la misma carga con `CACHE_ENABLED` apagada y encendida, sin reconstruir la imagen. |
| **Respuesta** | La primera consulta de una elección va a PostgreSQL y se guarda en Redis por 5 s; las siguientes, desde cualquier réplica, se responden desde Redis sin tocar la base. Cuando el administrador cambia una elección, su entrada se borra y la siguiente lectura ya trae el dato nuevo. Si Redis no responde, se lee de PostgreSQL y el votante no nota la falla. |
| **Medida de la respuesta** | (a) Tasa de HIT ≥ 90 % durante la carga sostenida. (b) Con la caché encendida, el p95 en el nivel de saturación es al menos 30 % menor que con la caché apagada, con 0 % de errores. (c) La CPU promedio de `agr-elections-db` baja al menos 50 %. (d) Un cambio del administrador se ve en la siguiente lectura (0 s de dato viejo tras la invalidación; como máximo 5 s si la invalidación se pierde). (e) Con `agr-cache-db` caído, 0 errores: las lecturas responden desde PostgreSQL. |

#### 4.2.2 Tácticas arquitectónicas aplicadas

| Escenario | Táctica | Categoría | Cómo se aplica en AGORA |
|---|---|---|---|
| R1 | **Maintain Multiple Copies of Computations** | Manage Resources | Varias réplicas iguales del gateway y de `agr-election-lo` atienden a la vez, y el balanceador decide cuál responde cada petición. Es la táctica que el curso asocia al patrón Load Balancer. |
| R1 | **Schedule Resources** | Manage Resources | `least_conn` es la política de planificación: cada petición va a la réplica con menos trabajo en curso. |
| R1 | **Introduce Concurrency** | Manage Resources | Las réplicas procesan peticiones en paralelo y en nodos distintos. |
| R1 | **Reduce Computational Overhead** | Control Resource Demand | `keepalive 64` reutiliza las conexiones hacia cada réplica. Es el ajuste del P3 que eliminó el 61 % de errores del proxy (R3). |
| R2 | **Maintain Multiple Copies of Data** | Manage Resources | Redis guarda una copia de la respuesta de elecciones que comparten las 3 réplicas de `agr-election-lo`. Es la táctica que Bass asocia al *caching*. |
| R2 | **Reduce Computational Overhead** | Control Resource Demand | Un HIT evita la consulta a PostgreSQL, la carga de los candidatos y la serialización: Redis guarda el JSON ya serializado. |
| R2 | **Bound Execution Times** | Control Resource Demand | Redis se consulta con un tiempo máximo de 200 ms (`CACHE_TIMEOUT_SECONDS`); si no responde a tiempo se lee de PostgreSQL, así que la caché nunca alarga una respuesta más que eso. |

#### 4.2.3 Patrones arquitectónicos aplicados

**R1 · Load Balancer.** Un intermediario que recibe los mensajes de un conjunto de clientes y decide qué instancia del
servicio responde cada uno.

- **Dónde está en AGORA.** Balanceo por software en capa 7, en el upstream `agr_gateway` de `agr-proxy-rp/nginx.conf`:
  `zone`, `least_conn`, `server ${GATEWAY_UPSTREAM} resolve` y `keepalive 64`. En k3s, `GATEWAY_UPSTREAM` apunta al
  Service headless `agr-gateway-or-headless` (`k8s/apps/agr-proxy-rp.yaml`). Ese Service no tiene IP virtual: CoreDNS
  devuelve la IP de cada pod listo del gateway, y Nginx la vuelve a consultar cada 5 s (`resolver ... valid=5s`). Para
  los demás servicios el reparto lo hace `kube-proxy` en capa 4, por conexión y al azar, a través de sus Services
  `ClusterIP` (CF2).

La configuración salió de comparar tres opciones:

| Opción | Cómo reparte | Límite |
|---|---|---|
| Service `ClusterIP` del gateway | `kube-proxy`, por conexión y al azar | Con `keepalive` las conexiones duran mucho: una réplica nueva casi no recibe tráfico hasta que se abren conexiones nuevas, y una réplica que falla no se esquiva petición por petición. |
| Service headless con *round robin* (como en el P3) | Nginx, por petición y por turnos | No mira la carga: una réplica con muchos streams SSE abiertos (hasta 1 h cada uno), o en un nodo más ocupado, recibe la misma parte que las demás. |
| Service headless con `least_conn` (P4) | Nginx, por petición, a la réplica con menos peticiones en curso | Cada réplica del proxy lleva su propia cuenta, así que el reparto total es la suma de dos repartos independientes. |

Con réplicas iguales y peticiones cortas, `least_conn` reparte casi como *round robin*. La diferencia aparece cuando una
réplica se demora, porque deja de recibir peticiones nuevas mientras tiene trabajo pendiente. Si una réplica no acepta
la conexión, Nginx pasa la petición a otra (`proxy_next_upstream error timeout`); un POST que ya llegó a una réplica no
se reenvía, así que el balanceador nunca entrega dos veces el mismo voto.

- **Frente al P3.** En el R4 del P3 el proxy repartía en *round robin* entre tres réplicas del gateway que encontraba con
  el DNS de Docker. Cada una atendió un tercio exacto de las peticiones, pero la capacidad no subió porque el límite
  estaba en `agr-election-lo`. En el P4 el reparto pasa a `least_conn` sobre un Service headless del clúster, las
  réplicas quedan en dos nodos y `agr-election-lo` también se replica. Así la prueba mide si el sistema escala cuando
  crecen las dos capas a la vez.
- **Riesgos que quedan.** Las dos réplicas del proxy no comparten su cuenta de conexiones. Durante la caché del DNS
  (hasta unos 10 s), un pod que ya salió del Service puede recibir intentos de conexión. Si la conexión falla, la
  petición pasa a otra réplica; si un POST ya alcanzó a enviarse y la réplica se cae antes de responder, no se reintenta
  y el cliente recibe el error. Las bases siguen con una sola réplica y serán el siguiente límite cuando crezcan las
  lecturas.

**R2 · Cache-Aside.** La aplicación busca primero en la caché; si el dato no está, lo lee de la base, lo guarda en la
caché y lo devuelve. Cuando el dato cambia, la aplicación borra la entrada para que la siguiente lectura lo vuelva a
cargar.

- **Dónde está en AGORA.** En `agr-election-lo/app/cache.py` y en los dos GET de `app/routers/elections.py`
  (`/elections` y `/elections/{id}`, los que usan el gateway, la saga del voto y los resultados). La caché es
  `agr-cache-db`, un Redis sin disco (`--save "" --appendonly no`, `maxmemory 64mb` con `allkeys-lru`) definido en
  `k8s/data/agr-cache-db.yaml`. Las entradas vencen a los 5 s (`CACHE_TTL_SECONDS`).
- **Invalidación.** Crear, editar o borrar una elección, agregar o quitar un candidato, y abrir o cerrar la elección
  borran la lista y el detalle afectados. Como la caché es compartida, la invalidación vale para las 3 réplicas a la vez.
- **Encender y apagar.** `CACHE_ENABLED` (en el Deployment, `true` por defecto en k3s) se cambia con
  `kubectl -n agora set env deploy/agr-election-lo CACHE_ENABLED=false`, sin reconstruir la imagen. Cada respuesta
  lleva `X-Cache: HIT`, `MISS` o `BYPASS`, y Redis cuenta los HIT y MISS (`agora:cache:hits` y `agora:cache:misses`).
- **Falla abierta.** Si Redis no responde, la lectura va a PostgreSQL y responde `BYPASS`; la fuente de verdad sigue
  siendo `agr-elections-db`. Solo `agr-election-lo` puede conectarse a la caché (NetworkPolicy F25) y además con clave
  (`CACHE_DB_PASSWORD`).
- **Frente al P3.** En el P3 cada consulta llegaba a PostgreSQL. El P3 propuso como siguiente paso "replicar
  `agr-election-lo` o poner una caché"; el P4 hace las dos cosas: R1 replica y R2 pone la caché.
- **Riesgos que quedan.** Un dato puede quedar viejo hasta 5 s si una invalidación se pierde (por ejemplo, Redis cae
  justo después de un cambio). Para AGORA es aceptable: la lista de elecciones cambia pocas veces y la validación del
  voto (si la elección está abierta) usa el mismo detalle, que se invalida al abrir o cerrar. La caché no tiene réplica:
  si cae, el sistema sigue funcionando, pero más lento. Las pruebas de rendimiento de R1 se corren con la caché apagada
  para medir solo el reparto.

#### 4.2.4 Análisis y resultados de las pruebas de rendimiento

**Objetivo.** Comprobar con datos la hipótesis del plan: en el P3 escalar solo el gateway no subió la capacidad porque
el cuello estaba en `agr-election-lo` (R4); ahora se escalan los dos (R1) y la caché le quita carga a la base (R2).

**Pruebas.** Mismos scripts de k6 del P3 (`p4/perf/`), para poder comparar:

| Prueba | Configuraciones | Carga | Qué se compara |
|---|---|---|---|
| Línea base | 1 réplica del gateway y de `agr-election-lo`, sin caché | Lectura (50 a 1500 usuarios) y voto (login y voto, 10 a 200 usuarios) | Punto de partida |
| R1 · Load Balancer | 1, 2 y 3 réplicas del gateway **y** de `agr-election-lo`, sin caché | Lectura y voto | Peticiones/s, p95 y errores contra el número de réplicas; reparto por réplica (`$upstream_addr`) |
| R2 · Cache-Aside | 3 réplicas, con `CACHE_ENABLED` apagada y encendida | Lectura | p95 y peticiones/s; tasa de HIT; CPU de `agr-elections-db` |

**Condiciones.** Clúster k3s de dos nodos conectados por Wi-Fi en la misma red: `agora-control` (Intel i7-9750H, 12
hilos, 15 GiB; servidor k3s, bases de datos, broker y caché) y `agora-worker` (Intel i7-4510U, 4 hilos, 11 GiB; agente).
k6 corre en `agora-control`, porque no había un tercer equipo, y reparte los usuarios entre las IP de los dos nodos por
HTTPS (S1 activo, a diferencia del P3). Cada nivel dura 30 s con usuarios constantes y 1 s de pausa por iteración.
Antes de cada carga de voto se borra la participación de los 40 000 votantes de carga y se sube el límite de login de
S4 solo durante la prueba, como en el P3. Las cargas de lectura se corrieron tres veces y las de voto dos; las tablas
muestran el promedio. Cada corrida guarda su configuración, en qué nodo estaba cada pod y la CPU de cada componente
(`p4/perf/results/`), y `p4/perf/nodos.sh` registró la CPU y la RAM de los dos nodos cada 5 s durante todas las
pruebas (Figura 19).

Comandos: `p4/perf/run-all.sh` (todo) y `.venv/bin/python p4/perf/make_charts.py` (gráficas y `RESUMEN.md`).

<figure class="shot"><img src="../evidencias/rendimiento/E-R1_cluster.png" alt="Evidencia"><figcaption>Figura 30. Los dos equipos del clúster (agora-control, donde corre k6, y agora-worker) y el reparto de las réplicas del proxy, del gateway y de agr-election-lo entre ellos. Los comandos están en la captura; ejecutados en agora-control.</figcaption></figure>

**Hallazgo sobre la línea base.** Con una sola réplica, el resultado depende del nodo donde Kubernetes pone el pod de
`agr-election-lo`. En las dos primeras corridas quedó en `agora-worker` (4 hilos) y la capacidad fue de 276 req/s; con
el pod fijo en `agora-control` (12 hilos, `nodeSelector`, dos corridas más) fue de 780 req/s. Por eso R1 se compara
contra las dos líneas base: la que eligió Kubernetes y la del mejor nodo, que es la comparación estricta.

**R1 · Línea base y Load Balancer con la carga de lectura**

<figure class="chart"><img src="../perf/charts/r1_lb_lectura.png" alt="R1 con la carga de lectura"><figcaption>Figura 14. R1 con la carga de lectura: respuestas correctas por segundo y p95 con 1 (línea base), 2 y 3 réplicas del gateway y de agr-election-lo, caché apagada. La línea punteada es la línea base con agr-election-lo fijo en agora-control. Comando: p4/perf/run-all.sh base lb.</figcaption></figure>

| Usuarios | 1 réplica (worker) · req/s | p95 | 1 réplica (control) · req/s | p95 | 2 réplicas · req/s | p95 | 3 réplicas · req/s | p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 50 | 75 | 817 ms | 93 | 172 ms | 92 | 196 ms | 91 | 208 ms |
| 200 | 246 | 1144 ms | 341 | 261 ms | 337 | 407 ms | 355 | 223 ms |
| 500 | 276 | 2689 ms | 705 | 543 ms | 754 | 607 ms | **794** | **456 ms** |
| 1000 | 336 (35 % error) | 4367 ms | 780 | 1533 ms | 758 (17 % error) | 3636 ms | 967 (1,2 % error) | 1764 ms |
| 1500 | 269 (37 % error) | 5041 ms | 738 (2,9 % error) | 4288 ms | 843 (33 % error) | 3586 ms | 885 (6 % error) | 4441 ms |

Respuestas correctas por segundo. Error 0 % a 0,1 % en todos los niveles sin marca, salvo 0,4 % con 3 réplicas y 50
usuarios (conexiones que se abren al empezar la corrida).

<figure class="shot"><img src="../evidencias/rendimiento/E-R1_k6_lectura.png" alt="Evidencia"><figcaption>Figura 31. Resumen de k6 de una corrida de cada configuración con la carga de lectura, tal como lo guardó <code>run.sh</code>: la línea base que eligió Kubernetes (election en agora-worker), la línea base con election en agora-control (1xc), 2 y 3 réplicas. Resaltado: 500 usuarios. La primera orden muestra la configuración guardada: k6 en agora-control repartiendo los usuarios entre las IP de los dos nodos.</figcaption></figure>

**La rodilla** (anillos de la Figura 14) es el último nivel antes de que la capacidad deje de seguir a la carga: el
siguiente nivel ya tiene 1 % o más de error, sube menos de la mitad de lo que suben los usuarios o triplica el p95.
Con 1 réplica en `agora-worker` está en **200 usuarios** (246 req/s): de 200 a 500 usuarios la capacidad sube solo 12 % y
el p95 pasa de 1,1 s a 2,7 s. Con 1 réplica en `agora-control`, con 2 y con 3 réplicas está en **500 usuarios** (705, 754 y
794 req/s, con p95 de 543, 607 y 456 ms): de 500 a 1000 usuarios la capacidad sube 10 %, 0 % y 22 % y aparecen los
errores. Replicar mueve la rodilla de 200 a 500 usuarios frente a la línea base que eligió Kubernetes, y con 3 réplicas
deja el punto de la rodilla con la mayor capacidad y el menor p95.

- **Contra la línea base que eligió Kubernetes**, la capacidad sube de 276 a 754 req/s con 2 réplicas (×2,73) y a
  794 req/s con 3 (×2,88), y el p95 con 500 usuarios baja de 2,7 s a 0,46 s.
- **Contra la línea base del mejor nodo** (780 req/s), 3 réplicas dan 794 req/s con menos de 1 % de error (×1,02) y
  967 req/s con 1000 usuarios y 1,2 % de error (×1,24). El aporte de las réplicas aquí es sostener más usuarios: con
  1000 usuarios el p95 queda en 1,8 s con 3 réplicas frente a 3,6 s con 2.
- **Frente al P3** (≈ 1055 req/s en un solo equipo, sin TLS ni red entre nodos), la capacidad absoluta es menor: cada
  petición ahora pasa por HTTPS, por dos proxies y, si la réplica está en el otro nodo, por la red Wi-Fi.

**R1 · Carga de login y voto**

<figure class="chart"><img src="../perf/charts/r1_lb_voto.png" alt="R1 con la carga de voto"><figcaption>Figura 15. R1 con la carga de voto: votos aceptados por segundo y p95 del voto con 1, 2 y 3 réplicas. Comando: p4/perf/run-all.sh base lb.</figcaption></figure>

| Usuarios | 1 réplica · votos/s | p95 del voto | 2 réplicas · votos/s | p95 del voto | 3 réplicas · votos/s | p95 del voto | Error |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 8,1 | 338 ms | 8,0 | 299 ms | 8,1 | 211 ms | 0 % |
| 50 | 39,3 | 429 ms | 38,0 | 525 ms | 42,0 | 201 ms | ≤ 0,02 % |
| 100 | 69,3 | 365 ms | 70,3 | 242 ms | 65,4 | 269 ms | 0 % |
| 200 | 95,8 | 973 ms | 117,1 | 271 ms | 96,3 | 353 ms | 0,12 % – 0,34 % |

Los votos por segundo casi no cambian con las réplicas: el límite es `agr-auth-lo`, que verifica la clave con BCrypt y
usa en promedio entre 1,8 y 2,5 núcleos (picos de 5 a 8,8) en estas corridas, muy por encima de cualquier otro
componente. R1 no replica `agr-auth-lo`, así que es el mismo límite que encontró el P3. Lo que sí mejora es el p95 del
voto con 200 usuarios: de 973 ms con 1 réplica a 271 ms con 2 y 353 ms con 3, porque el gateway ya no se satura.

La rodilla de la carga de voto (Figura 15) está en **100 usuarios** con 1 y 3 réplicas (69 y 65 votos/s): de 100 a
200 usuarios los votos por segundo suben 38 % y 47 % mientras los usuarios se duplican. Con 2 réplicas la curva no
llega a la rodilla dentro de los 200 usuarios probados (117 votos/s con 200).

<figure class="shot"><img src="../evidencias/rendimiento/E-R1_k6_voto.png" alt="Evidencia"><figcaption>Figura 32. Resumen de k6 con la carga de login y voto (una corrida por configuración, guardada por <code>run.sh</code>). Resaltado: 100 usuarios, la rodilla con 1 y 3 réplicas.</figcaption></figure>

**R1 · ¿Escala y dónde queda el límite?**

<figure class="chart"><img src="../perf/charts/r1_lb_escalabilidad.png" alt="Escalabilidad"><figcaption>Figura 16. Capacidad máxima (respuestas correctas por segundo en un nivel con menos de 1 % de error) relativa a la de 1 réplica, frente al escalado ideal y a la medida (c) de R1. La línea punteada la compara con la línea base del mejor nodo. Comando: .venv/bin/python p4/perf/make_charts.py.</figcaption></figure>

<figure class="chart"><img src="../perf/charts/r1_lb_cpu.png" alt="CPU por componente"><figcaption>Figura 17. CPU promedio por componente con la carga de lectura y 1, 2 y 3 réplicas (kubectl top pods cada 5 s, guardado por p4/perf/run.sh).</figcaption></figure>

<figure class="chart"><img src="../perf/charts/nodos_cpu_ram.png" alt="CPU y RAM de los dos nodos"><figcaption>Figura 19. CPU (% de cada nodo) y RAM de agora-control y agora-worker durante todas las pruebas, con cada corrida marcada (p4/perf/nodos.sh).</figcaption></figure>

La capacidad deja de subir después de 2 réplicas por tres razones que muestran las Figuras 17 y 19:

- **`agora-control` hace casi todo el trabajo.** Corre k6, las bases, el broker, la caché y dos de las tres réplicas, y
  llega al 85 % de su CPU con 3 réplicas. Agregar réplicas no agrega hardware.
- **`agora-worker` es mucho más lento.** Con 4 hilos llega al 98 % de su CPU en la carga de voto. Su réplica del
  gateway responde en 1,2 a 1,4 s de promedio frente a 0,5 a 1,0 s de las de `agora-control`, y la mayoría de los 5xx
  con 1000 usuarios o más salen de ella.
- **La base pasa a ser el siguiente límite.** La CPU de `agr-elections-db` sube de 190 m con 1 réplica a 600 m con 3,
  porque todas las réplicas de `agr-election-lo` consultan la misma base. Es lo que ataca R2.

**R1 · Reparto entre réplicas** (evidencias en `p4/evidencias/rendimiento/`)

<figure class="shot"><img src="../evidencias/rendimiento/E-R1_endpoints.png" alt="Evidencia"><figcaption>Figura 10. R1 · El Service headless del gateway devuelve una IP por pod (EndpointSlice y <code>nslookup</code> desde el proxy) y el upstream del proxy usa <code>least_conn</code> con <code>resolve</code> y <code>resolver ... valid=5s</code>. Ejecutado en el clúster en funcionamiento; los comandos están en la captura.</figcaption></figure>

<figure class="shot"><img src="../evidencias/rendimiento/E-R1_reparto.png" alt="Evidencia"><figcaption>Figura 11. R1 · Reparto de las peticiones entre las 3 réplicas del gateway en las tres corridas de lectura, del log del proxy (<code>reparto.txt</code>, que <code>p4/rd1/reparto-por-replica.sh</code> guardó al final de cada corrida). Resaltado: el resultado contra la medida (a).</figcaption></figure>

<figure class="shot"><img src="../evidencias/rendimiento/E-R1_replica_nueva.png" alt="Evidencia"><figcaption>Figura 13. R1 · Medida (d): réplica agregada durante la carga (de 2 a 3 réplicas con 20 clientes en paralelo); recibe su primera petición 5 s después de quedar lista. Comandos en la captura.</figcaption></figure>

| Réplica del gateway | Corrida 1 | Corrida 2 | Corrida 3 |
|---|---:|---:|---:|
| Réplica A, en agora-control | 35,4 % | 35,5 % | 43,5 % |
| Réplica B, en agora-worker | 27,0 % | 27,8 % | 11,2 % |
| Réplica C, en agora-control | 37,6 % | 36,7 % | 45,3 % |

Nombres de los pods en la Figura 11 (en la corrida 3 las réplicas B y C eran pods nuevos).

`least_conn` le manda menos peticiones a la réplica del nodo lento porque tiene más peticiones en curso. En la tercera
corrida esa réplica se saturó (respondía 5xx) y el proxy le dejó de enviar trabajo: el reparto se aleja del ideal, pero
es el comportamiento esperado de la política.

| Medida | Esperado | Obtenido | ¿Cumple? |
|---|---|---|---|
| (a) Parte de cada réplica con 3 réplicas | 23 %–43 % | 27 %–38 % en las corridas 1 y 2; 11 %–45 % en la 3 (réplica del worker saturada) | En 2 de 3 corridas |
| (b) Respuestas 5xx en R1 | 0 % | 0 % a 0,1 % de error en todos los niveles hasta 500 usuarios; con 1000 o más usuarios, 2 % a 56 % de 5xx en el gateway | Solo hasta la saturación |
| (c) Capacidad de lectura con 3 réplicas frente a 1 | ≥ 1,3 veces | ×2,88 frente a la línea base que eligió Kubernetes; ×1,02 (×1,24 con 1000 usuarios) frente a la del mejor nodo | Sí frente a la primera; no frente a la estricta |
| (d) Primera petición a una réplica nueva | < 15 s | 5 s (lista a las 19:27:04 UTC, primera petición a las 19:27:09), 0 errores durante el escalado | Cumple |

**R2 · Cache-Aside**

<figure class="chart"><img src="../perf/charts/r2_cache.png" alt="R2 Cache-Aside"><figcaption>Figura 18. R2: respuestas correctas por segundo, p95 y CPU de agr-elections-db con la caché apagada y encendida (3 réplicas, carga de lectura). Comando: p4/perf/run-all.sh cache.</figcaption></figure>

| Usuarios | Caché apagada · req/s | p95 | Error | Caché encendida · req/s | p95 | Error |
|---:|---:|---:|---:|---:|---:|---:|
| 50 | 93 | 193 ms | 0,4 % | 96 | 84 ms | 0,1 % |
| 200 | 340 | 304 ms | 0,2 % | 361 | 178 ms | 0,01 % |
| 500 | 576 | 1330 ms | 0,04 % | **844** | **367 ms** | 0 % |
| 1000 | 951 | 2235 ms | 2,4 % | 1331 | 1361 ms | 3,4 % |

Promedio de tres corridas por configuración. Con la caché encendida, 343 979 lecturas se respondieron desde Redis y
1009 fueron a PostgreSQL: tasa de HIT de 99,7 %. Con la caché apagada los contadores no se movieron (Figura 20).

<figure class="shot"><img src="../evidencias/rendimiento/E-R2_cache.png" alt="Evidencia"><figcaption>Figura 20. R2 · Cache-Aside: <code>CACHE_ENABLED=true</code>, tres lecturas seguidas desde el gateway a <code>agr-election-lo</code> (MISS y luego HIT), los contadores de <code>agr-cache-db</code> antes y después de cada corrida y el resumen de k6 con la caché apagada y encendida. Resaltado: 500 usuarios.</figcaption></figure>

- **La caché mueve la rodilla de 200 a 500 usuarios** (anillos de la Figura 18): con la caché apagada, de 200 a 500
  usuarios la capacidad sube 70 % mientras los usuarios suben 150 %; con la caché encendida sube 134 % y la rodilla queda
  en 844 req/s con un p95 de 367 ms.
- Con 500 usuarios, la caché sube la capacidad de 576 a 844 req/s (×1,47) y baja el p95 de 1,33 s a 0,37 s (72 %
  menos), sin errores.
- La CPU promedio de `agr-elections-db` baja de 655 m a 23 m (96 % menos): la base casi deja de trabajar en las lecturas.
- Con 1000 usuarios los dos casos tienen errores (2,4 % y 3,4 %), porque el límite ya es la CPU de `agora-control`
  (k6, proxies, gateway y `agr-election-lo`) y no la base.

Evidencia funcional de la caché (HIT y MISS entre réplicas, TTL de 5 s, invalidación con la CLI, encendido y apagado
sin reconstruir, falla abierta y NetworkPolicy F25): `p4/evidencias/integracion_k3d/02_cache_aside.txt`.

| Medida | Esperado | Obtenido | ¿Cumple? |
|---|---|---|---|
| (a) Tasa de HIT con la carga sostenida | ≥ 90 % | 99,7 % (343 979 HIT, 1009 MISS) | Cumple |
| (b) p95 en saturación con caché frente a sin caché · errores | ≥ 30 % menor · 0 % | 72 % menor con 500 usuarios (1330 → 367 ms), 0 % de error | Cumple |
| (c) CPU promedio de `agr-elections-db` | ≥ 50 % menor | 96 % menor (655 m → 23 m) | Cumple |
| (d) Dato nuevo tras un cambio del administrador | siguiente lectura | MISS con el nombre nuevo en otra réplica, sin esperar el TTL | Cumple (k3d) |
| (e) Errores con `agr-cache-db` caído | 0 | HTTP 200 por el proxy y `X-Cache: BYPASS` | Cumple (k3d) |

**Conclusiones de las pruebas**

- **R1 reparte la carga entre los dos nodos y se adapta a nodos distintos.** Con 3 réplicas cada una recibe una parte
  parecida y la del nodo lento recibe menos, una réplica nueva recibe tráfico a los 5 s y hasta 500 usuarios no hay
  errores. Contra la línea base que eligió Kubernetes la capacidad de lectura sube ×2,88; contra la del mejor nodo, la
  ganancia es de latencia y de usuarios sostenidos más que de peticiones por segundo.
- **El límite de R1 es el hardware de prueba, no el patrón.** Un nodo de 12 hilos corre k6, las bases y la mayoría de
  las réplicas, y el otro tiene 4 hilos. Con nodos iguales y k6 en otro equipo, las réplicas sumarían capacidad real.
- **R2 cumple todas sus medidas.** La caché responde el 99,7 % de las lecturas, baja el p95 en saturación un 72 % y la
  CPU de la base un 96 %, y es la configuración con mayor capacidad medida (844 req/s sin errores con 500 usuarios).
- **La escritura sigue limitada por `agr-auth-lo` (BCrypt).** Replicar el gateway y `agr-election-lo` no cambia los
  votos por segundo; el siguiente paso sería replicar `agr-auth-lo`.
- **Limitaciones.** Las bases siguen con una sola réplica, la red entre nodos es Wi-Fi y k6 comparte equipo con el
  sistema, así que las cifras sirven para comparar configuraciones y no como capacidad absoluta. Las repeticiones de
  un mismo nivel difieren hasta 17 % con 500 usuarios en R1 y hasta 53 % con la caché apagada (432 a 734 req/s), y más
  en los niveles saturados. Aun así, la conclusión de R2 no cambia: la mejor corrida sin caché (734 req/s, p95 de
  898 ms) queda por debajo del promedio con caché (844 req/s, p95 de 367 ms), cuyas corridas difieren solo 6 %.

<!-- FIN sección Maicol: 4.2 -->
