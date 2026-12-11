<!-- INICIO sección Cristian: 4.2 Rendimiento y escalabilidad · RD1 (patrón) -->
<!-- Borrador. RD1 en el repositorio = R1 en el PLAN_P4 (evidencia E-LB1 en el plan). Según el índice del PLAN (§4.2),
     Maicol une la sección 4.2: cada bloque de abajo va en la subsección que indica su comentario, junto al de RD2.
     Las pruebas, las gráficas y el análisis (4.2.4) son de Maicol. Numeración de figuras provisional. -->

<!-- ===== Para 4.2.1 Escenarios de rendimiento y escalabilidad ===== -->

**RD1 · Load Balancer: el proxy reparte cada petición entre las réplicas listas del gateway**

| Parte | Descripción |
|---|---|
| **Fuente** | Los votantes, simulados con k6 desde un equipo fuera del clúster. |
| **Estímulo** | Picos de lectura (prueba R1 del P3: 200 a 1000 usuarios que consultan elecciones y resultados) y de votación (prueba R2: 10 a 200 usuarios que inician sesión y votan), como al cierre de una votación. |
| **Artefacto** | `agr-proxy-rp` (upstream `agr_gateway` con `least_conn`), el Service headless `agr-gateway-or-headless` y las réplicas de `agr-gateway-or` y `agr-election-lo`. |
| **Entorno** | Operación normal en el clúster k3s de dos nodos, con 1, 2 y 3 réplicas fijas del gateway y de `agr-election-lo` (sin el autoscaler de RD2). k6 reparte los usuarios entre las IP de los dos nodos. |
| **Respuesta** | Cada réplica del proxy envía cada petición a la réplica del gateway que tiene menos peticiones en curso. Nginx vuelve a consultar el DNS cada 5 s, así que detecta las réplicas nuevas o retiradas sin reiniciarse. Al agregar réplicas, la capacidad sube sin errores. |
| **Medida de la respuesta** | (a) Con 3 réplicas del gateway, cada una atiende entre el 23 % y el 43 % de las peticiones (ideal 33 % ± 10 puntos, contado en la columna `up=` del log del proxy). (b) 0 % de respuestas 5xx en R1 y R2, en todos los niveles de carga. (c) Con 3 réplicas del gateway y de `agr-election-lo`, la capacidad máxima de lectura es al menos 1,3 veces la de una réplica. (d) Una réplica agregada durante la carga recibe su primera petición menos de 15 s después de quedar lista (hasta 5 s de caché en CoreDNS más 5 s en Nginx). |

<!-- Umbrales (a) y (c): propuesta. Confirmarlos con Maicol después de la primera corrida en el clúster. -->

<!-- ===== Para 4.2.2 Tácticas arquitectónicas aplicadas (filas de RD1) ===== -->

| Escenario | Táctica | Categoría | Cómo se aplica en AGORA |
|---|---|---|---|
| RD1 | **Maintain Multiple Copies of Computations** | Manage Resources | Varias réplicas iguales del gateway y de `agr-election-lo` atienden a la vez, y el balanceador decide cuál responde cada petición. Es la táctica que el curso asocia al patrón Load Balancer. |
| RD1 | **Schedule Resources** | Manage Resources | `least_conn` es la política de planificación: cada petición va a la réplica con menos trabajo en curso. |
| RD1 | **Introduce Concurrency** | Manage Resources | Las réplicas procesan peticiones en paralelo y en nodos distintos. |
| RD1 | **Reduce Computational Overhead** | Control Resource Demand | `keepalive 64` reutiliza las conexiones hacia cada réplica. Es el ajuste del P3 que eliminó el 61 % de errores del proxy (R3). |

<!-- ===== Para 4.2.3 Patrones arquitectónicos aplicados ===== -->

**RD1 · Load Balancer.** Un intermediario que recibe los mensajes de un conjunto de clientes y decide qué instancia del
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

<!-- ===== Para 4.2.4 (Maicol): evidencia del reparto y resultado medido de RD1 ===== -->

- **Figura 10.** Una IP por pod del gateway detrás del Service headless. Comandos:
  `kubectl -n agora get endpointslices -l kubernetes.io/service-name=agr-gateway-or-headless` y
  `kubectl -n agora exec deploy/agr-proxy-rp -- nslookup agr-gateway-or-headless.agora.svc.cluster.local`. Archivo:
  `p4/rd1/E-RD1_endpoints.png`.
- **Figura 11.** Reparto por réplica del gateway después de la corrida con 3 réplicas. Comando:
  `SINCE=15m bash p4/rd1/reparto-por-replica.sh`. Archivo: `p4/rd1/E-RD1_reparto.png`.
- **Figura 12.** Peticiones por segundo y p95 con 1, 2 y 3 réplicas, en R1 y R2 (k6, gráfica de `make_charts.py`).
  Archivo: `p4/rd1/E-RD1_capacidad.png`.
- **Figura 13.** Réplica agregada durante la carga. Comandos: `kubectl -n agora scale deployment/agr-gateway-or --replicas=3`
  y, al minuto, `SINCE=5m bash p4/rd1/reparto-por-replica.sh` (columnas "Primera petición" y "Lista desde"). Archivo:
  `p4/rd1/E-RD1_replica_nueva.png`.

| Medida | Esperado | Obtenido | ¿Cumple? |
|---|---|---|---|
| (a) Parte de cada réplica con 3 réplicas | 23 %–43 % | | |
| (b) Respuestas 5xx en R1 y R2 | 0 % | | |
| (c) Capacidad de lectura con 3 réplicas frente a 1 | ≥ 1,3 veces | | |
| (d) Primera petición a una réplica nueva | < 15 s | | |

<!-- FIN sección Cristian: 4.2 · RD1 -->
