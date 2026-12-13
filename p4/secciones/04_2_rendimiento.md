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
| **Estímulo** | Picos de lectura (prueba R1 del P3: 200 a 1000 usuarios que consultan elecciones y resultados) y de votación (prueba R2: 10 a 200 usuarios que inician sesión y votan), como al cierre de una votación. |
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
  `ClusterIP` (C2).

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

**Pruebas (PLAN_P4 §6).** Mismos scripts de k6 del P3 (`p4/perf/`), para poder comparar:

| Prueba | Configuraciones | Carga | Qué se compara |
|---|---|---|---|
| Línea base | 1 réplica del gateway y de `agr-election-lo`, sin caché | Lectura (50 a 1500 usuarios) y voto (login y voto, 10 a 200 usuarios) | Punto de partida |
| R1 · Load Balancer | 1, 2 y 3 réplicas del gateway **y** de `agr-election-lo`, sin caché | Lectura y voto | Peticiones/s, p95 y errores contra el número de réplicas; reparto por réplica (`$upstream_addr`) |
| R2 · Cache-Aside | 3 réplicas, con `CACHE_ENABLED` apagada y encendida | Lectura | p95 y peticiones/s; tasa de HIT; CPU de `agr-elections-db` |
| Apoyo a confiabilidad | 3 réplicas y caché encendida | `r5-steady.js`, carga constante de 3 min | Errores y tiempo de recuperación cuando se borra un pod o se apaga un nodo |

**Condiciones.** Clúster k3s de dos nodos (`agora-control` y `agora-worker`) <!-- completar con config.txt: CPU y RAM
de cada nodo y red entre ellos -->. k6 corre siempre desde el mismo equipo, fuera del clúster, y entra por la IP del
Service `LoadBalancer` del proxy con HTTPS (S1 activo, a diferencia del P3). Cada nivel dura 30 s con usuarios
constantes y 1 s de pausa por iteración. Antes de cada carga de voto se borra la participación de los 40 000 votantes
de carga y se sube el límite de login de S4 solo durante la prueba, como en el P3. `agr-auth-lo`, los demás servicios
y el proxy quedan con sus réplicas de `k8s/apps/`, y las bases con una. Cada corrida se hizo dos veces; las tablas
muestran el promedio y `RESUMEN.md` marca las que difirieron en más del 10 %. Cada corrida guarda su configuración y
en qué nodo estaba cada pod (`p4/perf/results/<fecha>_<prueba>_<config>/`).

Comandos: `p4/perf/run-all.sh` (todo) y `.venv/bin/python p4/perf/make_charts.py` (gráficas y `RESUMEN.md`).

**R1 · Reparto entre réplicas** (evidencia y medidas de Cristian)

- **Figura 10.** Una IP por pod del gateway detrás del Service headless. Comandos:
  `kubectl -n agora get endpointslices -l kubernetes.io/service-name=agr-gateway-or-headless` y
  `kubectl -n agora exec deploy/agr-proxy-rp -- nslookup agr-gateway-or-headless.agora.svc.cluster.local`. Archivo:
  `p4/evidencias/E-R1_endpoints.png`.
- **Figura 11.** Reparto por réplica del gateway después de la corrida con 3 réplicas. Comando:
  `SINCE=15m bash p4/rd1/reparto-por-replica.sh`. Archivo: `p4/evidencias/E-R1_reparto.png`.
- **Figura 12.** Peticiones por segundo y p95 con 1, 2 y 3 réplicas, con las cargas de lectura y de voto (k6, gráficas de
  `make_charts.py`): Figuras 14 a 16.
- **Figura 13.** Réplica agregada durante la carga. Comandos: `kubectl -n agora scale deployment/agr-gateway-or --replicas=3`
  y, al minuto, `SINCE=5m bash p4/rd1/reparto-por-replica.sh` (columnas "Primera petición" y "Lista desde"). Archivo:
  `p4/evidencias/E-R1_replica_nueva.png`.

| Medida | Esperado | Obtenido | ¿Cumple? |
|---|---|---|---|
| (a) Parte de cada réplica con 3 réplicas | 23 %–43 % | | |
| (b) Respuestas 5xx en R1 y R2 | 0 % | | |
| (c) Capacidad de lectura con 3 réplicas frente a 1 | ≥ 1,3 veces | | |
| (d) Primera petición a una réplica nueva | < 15 s | | |

**Línea base y R1 · carga de lectura**

<figure class="chart"><img src="../perf/charts/r1_lb_lectura.png" alt="R1 con la carga de lectura"><figcaption>Figura 14. R1 con la carga de lectura: respuestas correctas por segundo y p95 con 1 (línea base), 2 y 3 réplicas del gateway y de agr-election-lo, caché apagada. Comando: p4/perf/run-all.sh base lb.</figcaption></figure>

| Usuarios | 1 réplica · req/s | p95 | 2 réplicas · req/s | p95 | 3 réplicas · req/s | p95 | Error |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 50 | | | | | | | |
| 200 | | | | | | | |
| 500 | | | | | | | |
| 1000 | | | | | | | |
| 1500 | | | | | | | |

<!-- Análisis (completar con RESUMEN.md): rodilla y capacidad máxima con 1, 2 y 3 réplicas; la de 1 réplica frente al
     P3 (≈ 1055 req/s en un equipo, sin TLS). -->

**Línea base y R1 · carga de voto**

<figure class="chart"><img src="../perf/charts/r1_lb_voto.png" alt="R1 con la carga de voto"><figcaption>Figura 15. R1 con la carga de voto: votos aceptados por segundo y p95 del voto con 1, 2 y 3 réplicas.</figcaption></figure>

| Usuarios | 1 réplica · votos/s | p95 del voto | 2 réplicas · votos/s | p95 del voto | 3 réplicas · votos/s | p95 del voto | Error |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | | | | | | | |
| 50 | | | | | | | |
| 100 | | | | | | | |
| 200 | | | | | | | |

<!-- En el P3 el quiebre de la escritura lo marcó agr-auth-lo (BCrypt) entre 100 y 200 usuarios, y R1 no escala auth:
     se espera que la carga de voto casi no cambie; confirmarlo con la CPU de agr-auth-lo en top-resumen.txt. -->

**¿Escala?**

<figure class="chart"><img src="../perf/charts/r1_lb_escalabilidad.png" alt="Escalabilidad"><figcaption>Figura 16. Capacidad máxima (respuestas correctas por segundo en un nivel con menos de 1 % de error) relativa a la de 1 réplica, frente al escalado ideal y a la medida (c) de R1.</figcaption></figure>

<figure class="chart"><img src="../perf/charts/r1_lb_cpu.png" alt="CPU por componente"><figcaption>Figura 17. CPU promedio por componente con la carga de lectura y 1, 2 y 3 réplicas (kubectl top pods cada 5 s).</figcaption></figure>

**R2 · Cache-Aside**

<figure class="chart"><img src="../perf/charts/r2_cache.png" alt="R2 Cache-Aside"><figcaption>Figura 18. R2: respuestas correctas por segundo, p95 y CPU de agr-elections-db con la caché apagada y encendida (3 réplicas, carga de lectura). Comando: p4/perf/run-all.sh cache.</figcaption></figure>

Evidencia funcional de la caché (HIT y MISS entre réplicas, TTL de 5 s, invalidación con la CLI, encendido y apagado
sin reconstruir, falla abierta y NetworkPolicy F25): `p4/evidencias/integracion_k3d/02_cache_aside.txt`.

| Medida | Esperado | Obtenido | ¿Cumple? |
|---|---|---|---|
| (a) Tasa de HIT con la carga sostenida | ≥ 90 % | | |
| (b) p95 en saturación con caché frente a sin caché · errores | ≥ 30 % menor · 0 % | | |
| (c) CPU promedio de `agr-elections-db` | ≥ 50 % menor | | |
| (d) Dato nuevo tras un cambio del administrador | siguiente lectura | MISS con el nombre nuevo en otra réplica, sin esperar el TTL | Cumple (k3d) |
| (e) Errores con `agr-cache-db` caído | 0 | HTTP 200 por el proxy y `X-Cache: BYPASS` | Cumple (k3d) |

**Conclusiones de las pruebas**

<!-- Completar con los resultados (3 a 5 viñetas): cuánto subió la capacidad de lectura con 3 réplicas frente a 1 y al
     P3; qué limita ahora la lectura y la escritura; cuánto ganó la caché en p95 y en CPU de la base; qué cuesta TLS. -->

- **Limitaciones.** Las bases siguen con una sola réplica, así que son el límite final de cualquier escalado de los
  servicios; la caché lo aleja para las lecturas, no para la escritura. k6 corre en un equipo de la misma red, así que
  las cifras sirven para comparar configuraciones y no como capacidad absoluta del sistema.

<!-- FIN sección Maicol: 4.2 -->
