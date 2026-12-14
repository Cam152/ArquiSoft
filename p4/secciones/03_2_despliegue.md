<!-- 03_2_despliegue.md · Autor: Esteban · Revisor: Cristian (PLAN_P4 §4.2). Esqueleto creado por Maicol.
     Plantilla de estructura (PLAN_P4 §4.3): la vista como figura (página horizontal si es grande), tabla de
     elementos (nombre, tipo, tecnología, responsabilidad), tabla de relaciones (origen, destino, protocolo, sincronía),
     patrones con el elemento donde se ven, y un párrafo "Cambios frente al P3". Nombres iguales a k8s/. -->

### 3.2 Estructura de despliegue

#### 3.2.1 Vista de despliegue

<!-- Figura y texto en borrador, generados por Maicol a partir del clúster en funcionamiento (kubectl get pods -o json,
     guardado en p4/diagramas/) y de k8s/. Esteban: revisar. La figura se ajusta en vista_despliegue() de p4/gen_diagramas.py. -->

La vista muestra dónde corre cada componente: los dos equipos físicos (nodos), el entorno de ejecución de k3s en cada
uno, los pods que Kubernetes puso en cada nodo y, dentro de cada pod, sus contenedores. Cada componente de la vista C&C
(columna central) está desplegado (*deployed_in*) en el contenedor que lleva su nombre. Las franjas rojas son las
zonas de red de S3: igual que las redes de Docker del P3, separan borde, presentación, orquestación, lógica, mensajería
y datos, y cada zona dice qué flujos entran y salen. Los nombres de pods, IP, imágenes y puertos son los del clúster el
2026-12-13.

<figure><img src="../../artifacts/p4_despliegue.png" alt="Vista de despliegue del P4"><figcaption>Figura 2. Vista de despliegue del Prototipo 4: nodos, entornos de ejecución, pods, contenedores, el componente desplegado en cada uno y las zonas de red (S3). Generada con <code>.venv/bin/python p4/gen_diagramas.py despliegue</code> a partir de <code>kubectl get pods -o json</code>.</figcaption></figure>

#### 3.2.2 Descripción de los elementos arquitectónicos y sus relaciones

**Elementos**

| Elemento | Tipo | Tecnología | Responsabilidad |
|---|---|---|---|
| `agora-control` | Nodo | Equipo Intel i7-9750H, 12 hilos, 15 GiB, Ubuntu 26.04 | Servidor k3s (plano de control). Corre las bases, el broker y la caché (etiqueta `agora-data=true`) y una parte de las réplicas sin estado. |
| `agora-worker` | Nodo | Equipo Intel i7-4510U, 4 hilos, 11 GiB, Ubuntu 22.04 | Agente k3s. Corre la otra parte de las réplicas sin estado. |
| k3s + containerd | Entorno de ejecución | k3s v1.37.3, containerd 2.3.7 | Crea, vigila y reemplaza los pods de cada nodo; descarga las imágenes de GitHub Container Registry. |
| Pod de un Deployment | Elemento de ejecución | Deployment (ReplicaSet) | Una réplica sin estado de `agr-proxy-rp`, `agr-web-fr`, `agr-interop-io`, `agr-gateway-or` o de un servicio de lógica. Puede quedar en cualquier nodo. |
| Pod de un StatefulSet | Elemento de ejecución | StatefulSet | Una base de datos o el broker, con nombre fijo (`agr-auth-db-0`) y su propio volumen. Fijo en `agora-control`. |
| Contenedor | Elemento de ejecución | Imagen OCI | Proceso del componente dentro del pod. Cada pod de AGORA tiene un contenedor; `agr-broker-as-0` tiene además un contenedor de inicio (`generate-definitions`) que prepara su configuración y termina. |
| Pod `agr-admin-fr` | Elemento de ejecución | `kubectl run` | La CLI del administrador: se crea al ejecutar un comando (`k8s/tools/agora.sh`) y se borra al terminar. |
| PVC `data-agr-<x>-0` | Volumen | local-path, 2 GiB | Guarda los datos de cada base y del broker en el disco de `agora-control`. |
| Service | Elemento de red | ClusterIP, headless, LoadBalancer | Nombre estable para llegar a los pods de un componente, estén en el nodo que estén. |
| NetworkPolicy (22) | Elemento de red | `k8s/policies/`, aplicadas por k3s (kube-router) en cada nodo | `default-deny` cierra toda entrada y salida del namespace `agora`; `allow-dns` abre el DNS; una política por componente abre sus flujos F1–F25. Forman las zonas de la tabla siguiente. |
| CoreDNS | Pod de `kube-system` | CoreDNS 1.15 | Resuelve los nombres de los Services (CF2). |
| ServiceLB | Pods de `kube-system` (uno por nodo) | klipper-lb | Publica los puertos 443 y 80 del Service `agr-proxy-rp` en la IP de cada nodo. |

**Zonas de red (S3).** En Kubernetes la red de pods es plana: cualquier pod llega a cualquier otro, en cualquier nodo.
Las zonas del P3 se mantienen con NetworkPolicies, que se aplican en cada pod y no dependen del nodo donde quedó.

| Zona | Componentes | Red del P3 que reemplaza | Puede recibir de | Puede enviar a |
|---|---|---|---|---|
| Borde | `agr-proxy-rp` | `agr-public-net` | Cualquier origen, solo :443 y :80 (F1, F2) | Web, adaptador y gateway (F21–F23) |
| Presentación | `agr-web-fr`, `agr-interop-io`, `agr-admin-fr` | `agr-edge-net` | Solo el proxy (F21, F23); la CLI no recibe | Solo el gateway (F3, F4, F24) |
| Orquestación | `agr-gateway-or` | `agr-edge-net` + `agr-back-net` | Proxy, web, CLI y adaptador (F22, F3, F4, F24) | Solo los seis servicios (F5–F10) |
| Lógica | Los seis servicios `-lo` | `agr-back-net` | Solo el gateway (F5–F10) | Su propia base, el broker si usa eventos y, para election, la caché (F11–F19, F25) |
| Mensajería | `agr-broker-as` | `agr-bus-net` | `agr-vote-lo`, `agr-results-lo`, `agr-audit-lo` (F17–F19) | Nadie |
| Datos | Las seis bases y `agr-cache-db` | Una `agr-<x>-data-net` por servicio | Solo el servicio dueño (F11–F16, F25) | Nadie |

Todos los pods de AGORA pueden consultar CoreDNS (puerto 53) y ninguno tiene salida a internet. Medido en este
clúster, con los pods repartidos entre los dos nodos: 22 flujos permitidos abiertos y 0 caminos no autorizados
(matriz de alcanzabilidad de S3 en 4.1.4).

**Relaciones**

| Origen | Destino | Protocolo | Sincronía |
|---|---|---|---|
| Navegador y sistema externo | ServiceLB de cualquiera de los dos nodos (:443, :80) | HTTPS | Síncrona |
| ServiceLB | Contenedor `agr-proxy-rp` del mismo nodo (`externalTrafficPolicy: Local`) | TCP | Síncrona |
| Contenedor `agr-proxy-rp` | Pods de `agr-gateway-or`, `agr-web-fr` y `agr-interop-io` en los dos nodos | HTTP, por el Service | Síncrona |
| Contenedores de un nodo | Pods del otro nodo | Red de pods (flannel VXLAN sobre la red Wi-Fi) | Síncrona o asíncrona (AMQP), según el conector |
| Cualquier contenedor | CoreDNS | DNS (UDP/TCP 53) | Síncrona |
| Contenedor de una zona | Contenedor de otra zona | Solo los flujos F1–F25 que abre su NetworkPolicy; el resto se descarta | — |
| Pod de un StatefulSet | Su PVC | Montaje de volumen | — |
| Componente | Contenedor | *deployed_in* | — |
| Pod | Nodo | *se ejecuta en* (lo asigna el planificador de k3s) | — |
| Administrador | API de Kubernetes en `agora-control` (:6443) | HTTPS (kubectl) | Síncrona |

#### 3.2.3 Descripción de los patrones arquitectónicos utilizados

| Patrón | Dónde se ve en la vista |
|---|---|
| **Cluster** (CF3) | Dos nodos administrados por k3s como un solo sistema: si `agora-worker` cae, sus pods sin estado se vuelven a crear en `agora-control` (tras el tiempo de desalojo de Kubernetes, 300 s por defecto). Las bases y el servidor de k3s están en `agora-control`. El clúster MongoDB de 3 nodos de CF3 corre en una topología aparte con Docker Compose y no aparece en esta vista (4.3.3). |
| **Replication · Hot Spare** (CF1) | Dos réplicas activas de proxy, web, interoperabilidad, gateway, auth, voter y vote, y tres de election, repartidas entre los dos nodos con anti-afinidad (la del proxy es obligatoria: una por nodo). |
| **Replication · Cold Spare** (CF1) | `agr-audit-lo` tiene un solo pod (un solo escritor de la cadena de S5, `Recreate`): si cae, Kubernetes crea otro. `agr-results-lo` también tiene un pod, porque guarda los streams SSE en memoria. |
| **Load Balancer** (R1) | ServiceLB reparte la entrada entre los dos nodos; el proxy reparte entre los pods del gateway (Service headless) y cada Service reparte entre sus pods. |
| **Service Discovery** (CF2) | Los contenedores se encuentran por el nombre del Service, resuelto por CoreDNS, sin conocer el nodo ni la IP del pod. |
| **Network Segmentation** (S3) | Seis zonas (borde, presentación, orquestación, lógica, mensajería y datos) definidas con 22 NetworkPolicies: negar todo por defecto y abrir cada flujo en la salida del origen y en la entrada del destino. Preserva las zonas de las 11 redes del P3 y además cierra dos caminos que el P3 dejaba: entre servicios de lógica y en sentido inverso (de una base hacia su servicio). |
| **Init Container** | `generate-definitions` prepara la configuración de RabbitMQ antes de que arranque `rabbitmq` en el mismo pod. |

**Cambios frente al P3.** En el P3 todo corría en un equipo, con Docker Compose: un contenedor por componente y once
redes de Docker. En el P4 hay dos equipos y un clúster k3s. Cada componente corre en pods (uno o varios) con un
contenedor, las réplicas sin estado se reparten entre los nodos, los datos quedan en volúmenes persistentes de
`agora-control` y las 11 redes de Docker se reemplazan por la red de pods, los Services y 22 NetworkPolicies que
mantienen las mismas zonas de segmentación (S3).
