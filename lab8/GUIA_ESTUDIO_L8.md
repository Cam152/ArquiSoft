# Guía de estudio · Laboratorio 8

**Confiabilidad · Equipo 1b · Arquitectura de Software 2026-II**

Para repasar en ~15 min antes de explicar el lab. Informe completo: `lab8/l8_1b.pdf`.

**Orden de lectura:** 1 → 3 → 4 son lo esencial. 5 es para defender cada captura, 6 para hacer la demo y 7 para las preguntas.

1. Pitch de un minuto
2. Qué pedía el profesor
3. Los cuatro sub-patrones
4. Cómo explicar las vistas
5. Evidencias una por una
6. Cómo correrlo
7. Preguntas probables
8. Puntos débiles y cómo responderlos
9. Checklist final

---

## 1. Pitch de un minuto

> Montamos un clúster **Kubernetes (k3s)** con **dos computadores físicos**: `esteban`, que es el *control-plane* y también corre pods, y `capitan`, que es worker. Los unimos con **Tailscale**, una VPN.
>
> Desplegamos un servicio FastAPI que responde con el **hostname del pod**, con **4 réplicas** repartidas **2 y 2** entre los nodos, detrás de un **Service NodePort** en el puerto **30080**.
>
> Con eso se ven los cuatro sub-patrones del **Clúster**: **Replicación** (4 copias que el ReplicaSet mantiene), **Hot Spare** (todas activas y repartidas en dos equipos), **Service Discovery** (el nombre `component-service` resuelve a una IP fija) e **Internal Load Balancing** (kube-proxy reparte entre réplicas).
>
> Probamos que un pod borrado **se reemplaza solo en unos 4 s**, y que al apagar el agente de un nodo el clúster lo detecta y el nodo **vuelve a `Ready`** sin perder sus pods.

---

## 2. Qué pedía el profesor

| Pedido (§11.1) | Dónde está |
|---|---|
| Nombres completos | Informe §1 |
| Vistas donde se vean los patrones | Informe §3: C&C (figura 1) y despliegue (figura 2) |
| Evidencia del laboratorio | Informe §4: E01–E07 con capturas, gráfico y línea de tiempo |

**Objetivos del enunciado** y dónde se cumplen:

| Objetivo | Dónde |
|---|---|
| Identificar el patrón Clúster y sus sub-patrones | Informe §2, tabla de sub-patrones |
| Instalar k3s en 2 máquinas | E01, E02 |
| Observar Replicación, Discovery, Load Balancing y Hot Spare | E03–E07 |
| Simular falla de pod y de nodo | E06 (pod), E07 (nodo) |
| Nodo en la nube (opcional) | **No se hizo** (§4.7) |

Entrega: **jueves 10 de diciembre de 2026, en clase**.

---

## 3. Los cuatro sub-patrones

Idea central: un **clúster** es un grupo de nodos que dan un servicio **más disponible** que cualquier nodo solo. Cuando uno falla, los demás absorben su carga. No es un mecanismo único: son **cuatro sub-patrones** trabajando juntos.

### Replicación

- **Qué es:** varias copias idénticas del componente corriendo a la vez.
- **En Kubernetes:** `Deployment` con `replicas: 4`. El **ReplicaSet controller** compara el estado **deseado** (4) con el **real** y crea o borra pods hasta igualarlos. Esto se llama **reconciliación**.
- **Evidencia:** E02 (4 pods `Running`) y E06 (borro uno y aparece otro).

### Hot Spare

- **Qué es:** la copia de respaldo **ya está encendida** y atendiendo, así que no hay arranque en frío.
- **Las tres variantes:** *cold spare* (hay que arrancarla), *warm spare* (medio inicializada) y **hot spare** (lista y recibiendo tráfico).
- **En Kubernetes:** las 4 réplicas están activas y **ninguna es primaria**. La `podAntiAffinity` **preferida** (`topologyKey: kubernetes.io/hostname`) las reparte entre nodos. Así, si cae un computador, las réplicas del otro ya están sirviendo.
- **¿Por qué "preferida" y no "requerida"?** Con `preferred…` el scheduler intenta separarlas, pero si solo queda un nodo las pone igual. Con `required…` y 2 nodos, 2 de las 4 réplicas quedarían en `Pending`.
- **Evidencia:** E02 (2 + 2) y E07 (el nodo se cae y vuelve).

### Service Discovery

- **Qué es:** el cliente usa un **nombre lógico** y no IPs de instancias.
- **En Kubernetes:** el `Service` `component-service` crea una **ClusterIP fija** (`10.43.34.10`) y un nombre DNS (`component-service.default.svc.cluster.local`). **CoreDNS** (`10.43.0.10`) lo resuelve. Los pods cambian de IP cuando se recrean, pero el nombre y la ClusterIP no cambian.
- **Evidencia:** E05 (`nslookup component-service`).

### Internal Load Balancing

- **Qué es:** repartir las peticiones entre réplicas para que ninguna sea cuello de botella.
- **En Kubernetes:** **kube-proxy**, en **cada nodo**, instala reglas **iptables**. Cuando llega una petición a la ClusterIP o al NodePort, la envía a uno de los **Endpoints**, que son los pods `Ready` que cumplen `selector: app=reliability-component`.
- **Detalle técnico:** el enunciado dice "round-robin", pero kube-proxy en modo iptables elige cada endpoint **al azar con igual probabilidad**. A la larga el reparto es parejo, aunque no en rotación estricta. Por eso en E03 no se ve 1-2-1-2 perfecto.
- **Interno, no externo:** opera entre el Service y sus pods dentro del clúster. No es un balanceador como el Nginx del lab 7.
- **Evidencia:** E03 y E04 (el campo `host` cambia).

### Tabla para recordar

| Sub-patrón | Objeto K8s | Archivo | Evidencia |
|---|---|---|---|
| Replicación | Deployment / ReplicaSet | `component-deployment.yaml` | E02, E06 |
| Hot Spare | anti-afinidad + todas activas | `component-deployment.yaml` | E02, E07 |
| Service Discovery | Service + CoreDNS | `component-service.yaml` | E05 |
| Load Balancing | kube-proxy + Endpoints | `component-service.yaml` | E03, E04 |

---

## 4. Cómo explicar las vistas

### 4.1 Vista de componentes y conectores (figura 1)

![Vista C&C](evidencias/vista_cc.png)

**Cómo recorrerla (izquierda → derecha):**

1. **Actores (óvalos azul oscuro):** el *Cliente HTTP* (curl desde fuera) y el *Cliente interno* (el pod `debug`).
2. **CoreDNS (azul claro):** el *Cliente interno* le pregunta por `component-service` y recibe `10.43.34.10`. → **Service Discovery**.
3. **`component-service` (rojo, la entrada):** recibe por el puerto **30080** (cuadrito rojo = puerto expuesto). Muestra su ClusterIP, `port 80 → targetPort 8000` y el `selector`.
4. **Caja amarilla (propiedad del conector):** el conector Service → pods tiene como propiedad el **reparto**, que hace kube-proxy entre los Endpoints. Un pod que no está `Ready` no recibe tráfico. → **Load Balancing**.
5. **Pool verde (Deployment):** 4 réplicas iguales, cada una indica su nodo y su IP de pod. "Ninguna es primaria". → **Replicación** + **Hot Spare**.
6. **ReplicaSet controller (abajo):** flecha punteada "vigila y crea pods". → **Replicación** (reconciliación).

**Frase para cerrar:** "El cliente solo conoce el Service: el nombre o el NodePort. Qué réplica responde lo decide kube-proxy, y cuántas réplicas hay lo garantiza el ReplicaSet."

**Convenciones:** rojo = entrada, verde = lógica (réplica), azul claro = componente de Kubernetes, flecha sólida = conector HTTP/DNS, flecha punteada azul = control o resolución.

### 4.2 Vista de despliegue (figura 2)

![Vista de despliegue](evidencias/vista_despliegue.png)

**Tres columnas**, igual que en el lab 7: *Actor externo* | *Elementos de entorno* | *Elementos de software*.

**Cómo recorrerla:**

1. **Recuadro punteado grande = el clúster k3s** (`v1.37.3+k3s1`). Red de pods `10.42.0.0/16`, red de servicios `10.43.0.0/16`.
2. **Nodo PC1 `esteban`** (control-plane + worker, Tailscale `100.88.208.40`). Dentro, el **entorno de ejecución** *k3s server + containerd*:
   - API server + scheduler + **controller-manager** → Replicación
   - **CoreDNS** → Service Discovery
   - **kube-proxy** → Load Balancing
   - 2 pods: `…-wjkpr` (`10.42.0.10`) y `…-wp794` (`10.42.0.13`)
3. **Línea azul entre nodos = Tailscale** (VPN WireGuard). Por ahí el agente habla con la API (`:6443`) y pasa el tráfico entre pods (flannel).
4. **Nodo PC2 `capitan`** (worker, `100.106.98.44`). Entorno *k3s agent*: **kube-proxy**, **kubelet** (reporta `Ready`/`NotReady`) y 2 pods: `…-mmhz5`, `…-mt64p` (`10.42.1.x`).
5. **Puerto naranja `:30080`** en **los dos nodos**: el NodePort se abre en todos, así que se puede llamar a cualquier IP.
6. **Llave verde + texto:** 4 réplicas activas repartidas 2 + 2 por anti-afinidad → **Hot Spare entre nodos**.
7. **Columna derecha:** réplicas 1–4 con flechas `deployed_in` a su pod. `component-service` apunta con `deployed_in` a **los dos kube-proxy**, porque un Service no es un proceso: son reglas en cada nodo.

**Frase para cerrar:** "Si se apaga cualquiera de los dos computadores, el otro tiene 2 réplicas ya encendidas y su propio kube-proxy atendiendo el NodePort. Esa es la razón de repartir las réplicas."

**¿Por qué Tailscale y no la LAN?** PC1 corre k3s dentro de **WSL 2**, que está detrás de la NAT de Windows y no tiene IP directa en la LAN. Tailscale da a cada máquina una IP `100.x` alcanzable (§9.1 del enunciado).

---

## 5. Evidencias una por una

| # | Qué muestra | Qué decir |
|---|---|---|
| **E01** | `ping` de esteban a capitan por Tailscale: 4/4, 0 % pérdida, ~101 ms | Los nodos se ven, que es el prerrequisito del clúster |
| **E02** | `get nodes`: 2 `Ready`. `get pods -o wide`: 4 `Running`, 2 por nodo | Replicación (4) + anti-afinidad (2 + 2) = Hot Spare |
| **E03** | 10 `curl` al NodePort desde esteban: `host` alterna `wp794` / `wjkpr` | Mismo endpoint, réplicas distintas → Load Balancing |
| **E04** | 6 `curl` desde capitan: responde `mt64p` | Cualquier nodo atiende el NodePort |
| **E05** | `nslookup component-service` → `10.43.34.10` | Nombre lógico → IP fija → Discovery |
| **E06** | `delete pod …-wp794` → aparece `…-hbts4`, `Running` a los 4 s | Reconciliación del ReplicaSet → Replicación |
| **E07** | `get events`: capitan `Starting` → `NodeReady`; `Killing` / `SuccessfulCreate` / `Started` del pod | Línea de tiempo de la falla de nodo y del reemplazo |

**Figura 7 (gráfico de barras):** cuenta qué pod respondió en E03 y E04. Desde esteban: `wp794` 5, `wjkpr` 3, sin respuesta 2. Desde capitan: `mt64p` 5, sin respuesta 1.

**Figura 10 (línea de tiempo):** t = 0 `Killing` + `SuccessfulCreate` (el mismo segundo), t = 2 s `Pulling`, t = 3 s `Pulled` (1,026 s) → `Created` → `Started`, t = 4 s visto en `Running`. Entre 0 y 3 s atienden las otras 3 réplicas (Hot Spare).

---

## 6. Cómo correrlo

Código en `reliability-component/` (raíz del repo). Imagen: `eprietol/reliability-component:latest`.

### Montar el clúster

```bash
# PC1 (control-plane), con la IP de Tailscale
export TS_IP=$(tailscale ip -4)
curl -sfL https://get.k3s.io | sh -s - server \
  --node-ip $TS_IP --advertise-address $TS_IP --tls-san $TS_IP
sudo cat /var/lib/rancher/k3s/server/node-token

# PC2 (worker)
export TS_IP=$(tailscale ip -4)
curl -sfL https://get.k3s.io | sh -s - agent \
  --server https://<TS_IP de PC1>:6443 \
  --token <token> --node-ip $TS_IP
```

### Desplegar y verificar

```bash
cd reliability-component
sudo kubectl apply -f component-deployment.yaml
sudo kubectl apply -f component-service.yaml
sudo kubectl get nodes -o wide
sudo kubectl get pods -o wide
sudo kubectl get endpoints component-service
```

### Demo de cada patrón

```bash
# Load Balancing
for i in $(seq 1 10); do
  curl -s --max-time 2 http://<IP nodo>:30080; echo
done

# Service Discovery
sudo kubectl run debug --image=busybox --restart=Never -- sleep 300
sudo kubectl exec debug -- nslookup component-service
sudo kubectl delete pod debug

# Replicación
sudo kubectl delete pod <pod>
sudo kubectl get pods -w

# Hot Spare (falla de nodo): terminal 1 en PC1
sudo kubectl get pods -o wide -w
# en PC2
sudo systemctl stop k3s-agent     # esperar
sudo systemctl start k3s-agent

# Línea de tiempo
sudo kubectl get events --sort-by='.lastTimestamp'
```

---

## 7. Preguntas probables

**¿Qué diferencia hay entre Replicación y Hot Spare?**
Replicación es **cuántas** copias hay y quién las mantiene (el ReplicaSet). Hot Spare es **en qué estado** están las copias de respaldo: encendidas y atendiendo, sin arranque en frío. En Kubernetes van juntas, porque todas las réplicas son hot por defecto.

**¿Quién hace el balanceo, el Service?**
El Service es la abstracción: nombre, ClusterIP y selector. El reparto real lo hace **kube-proxy** con reglas iptables en **cada nodo**. Por eso el Service no es un punto único de falla.

**¿Es round-robin?**
El enunciado lo llama así. En modo iptables, kube-proxy escoge un endpoint **aleatorio con igual probabilidad**. En modo IPVS sí se puede configurar round-robin.

**¿Qué pasa si apago un nodo?**
Tras ~40–50 s sin latidos (*node-monitor-grace-period*), el nodo pasa a `NotReady`. Sus pods salen de Endpoints y kube-proxy deja de enviarles tráfico. Si sigue caído más de **300 s** (toleración `node.kubernetes.io/unreachable`), los pods se desalojan y el ReplicaSet crea reemplazos en el otro nodo. Mientras tanto, las réplicas del nodo vivo ya atendían (Hot Spare).

**¿Por qué en E07 los pods de capitan no se movieron?**
Porque la caída duró **menos de 300 s**. Al volver, el nodo recuperó sus pods con la misma edad y 0 reinicios, que es lo esperado en una caída corta.

**¿Qué hace la anti-afinidad?**
Le dice al scheduler: "evita poner dos pods con `app=reliability-component` en el mismo `hostname`". Es *preferred* (peso 100), así que, si no se puede, igual los programa.

**¿Qué es un NodePort?**
Un Service que abre el mismo puerto (30080, rango 30000–32767) en **todos** los nodos. `port: 80` es el puerto de la ClusterIP, `targetPort: 8000` el del contenedor (uvicorn).

**¿Cómo sabe el Service a qué pods enviar?**
Por el `selector: app=reliability-component`, que coincide con el label de la plantilla del Deployment. Los pods `Ready` que lo cumplen forman los **Endpoints** (`kubectl get endpoints component-service`).

**¿Qué es k3s?**
Una distribución liviana y certificada de Kubernetes, en un solo binario. El *server* incluye control-plane, CoreDNS y flannel; el *agent* es el worker.

**¿El control-plane es un punto único de falla?**
Sí, en este montaje hay un solo server. Si cae `esteban`, los pods de `capitan` siguen corriendo y atendiendo, pero nadie reconcilia: no se crean reemplazos. Para alta disponibilidad, k3s admite 3 servers con etcd embebido.

**¿Qué relación tiene con el lab 7?**
El lab 7 era **escalabilidad**: Nginx como balanceador externo y réplicas en Docker Compose de **un solo host**. El lab 8 es **confiabilidad**: varias máquinas, balanceo **interno** (kube-proxy), descubrimiento por DNS y **auto-recuperación**, que Compose no hace.

**¿Cómo se haría el nodo en la nube?**
Se crea una VM (t2.micro o e2-micro), se instala Tailscale en la misma tailnet y se corre **el mismo** `k3s agent` que en capitan. El clúster no distingue nodos locales de remotos.

---

## 8. Puntos débiles y cómo responderlos

**Las líneas vacías en E03 y E04.**
"Son peticiones que se agotaron por `--max-time`. Todas las que respondieron vinieron de pods del mismo nodo, así que el tráfico **entre pods de nodos distintos** no pasaba. Lo más probable es que el overlay de flannel no usara la interfaz de Tailscale, por estar en WSL 2. Se corrige instalando k3s con `--flannel-iface tailscale0`. El balanceo entre las réplicas locales sí se ve, y el servicio respondió desde los dos nodos porque cada uno tenía réplicas activas, que es justo el Hot Spare."

**E07 no muestra el `NotReady`.**
"La captura usa `tail -n 18`, así que se ve el regreso del nodo (`Starting` → `NodeReady`) pero no el momento en que cayó. Los pods de capitan siguen con 0 reinicios porque la caída fue menor a 300 s."

**El pod `debug` se fijó al nodo `esteban`.**
"Fue porque CoreDNS corre en esteban y, con el overlay fallando, un pod en capitan no llegaba al DNS. Por eso el comando lleva `--overrides nodeName`."

**`nslookup` terminó con código 1.**
"La resolución principal funcionó. Los `NXDOMAIN` vienen de los otros sufijos de búsqueda que busybox también prueba."

---

## 9. Checklist final

- [ ] Sé decir los 4 sub-patrones y qué objeto de Kubernetes implementa cada uno.
- [ ] Puedo recorrer la vista C&C de izquierda a derecha.
- [ ] Puedo recorrer la vista de despliegue nodo por nodo y explicar el `deployed_in` del Service.
- [ ] Sé explicar la diferencia entre cold, warm y hot spare.
- [ ] Sé por qué los pods no se movieron en la caída corta (300 s).
- [ ] Sé explicar las líneas vacías de E03 y E04 sin titubear.
- [ ] El informe `l8_1b.pdf` está en el repo (rama `lab8`).
