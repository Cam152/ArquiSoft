
# CF3 · Clúster de persistencia en `agr-vote-lo` (MongoDB Replica Set)

## Escenario de confiabilidad

| Parte | Descripción |
|---|---|
| **Fuente** | El nodo primario de la base de datos (`mongo-node1`) que deja de responder de forma abrupta (caída del contenedor o fallo de red). |
| **Estímulo** | El sistema sigue recibiendo y registrando votos durante la indisponibilidad del nodo primario. |
| **Artefacto** | Capa de almacenamiento con estado del servicio de votación (`agr-vote-lo` / clúster MongoDB `rs-agora`). |
| **Entorno** | Operación normal con replicación activa de estado entre nodos. |
| **Respuesta** | Al perderse los *heartbeats* del nodo `PRIMARY`, los nodos secundarios restantes forman mayoría (quórum), eligen automáticamente un nuevo `PRIMARY` y continúan confirmando escrituras sin perder votos. Cuando el nodo caído regresa, sincroniza automáticamente su *oplog* y se reincorpora como `SECONDARY`. |
| **Medida** | Elección automática de nuevo primario (*failover*) en ≤ 12 s. Cero pérdida de votos confirmados ($RPO = 0$) y disponibilidad continua de escritura tras el *failover*. |

## Tácticas y patrones

- **Táctica de detección de fallos:** *Ping / Echo* mediante *heartbeats* internos cada 2 s entre los miembros del *Replica Set*. Si un nodo no responde dentro de la ventana de elección (10 s por defecto), los demás lo marcan como `(not reachable/healthy)` (`health: 0`).
- **Táctica de recuperación:**
  - *Active/Passive Redundancy* con elección por mayoría (quórum de 2 sobre 3 nodos). Al caer `mongo-node1`, `mongo-node2` asume el rol de `PRIMARY`.
  - *State Resynchronization*: al reiniciar `mongo-node1`, el clúster replica automáticamente desde el *oplog* las escrituras ocurridas mientras estuvo fuera de línea, sin intervención manual.
- **Táctica de prevención de fallos / consistencia:** Escrituras confirmadas por mayoría (*write concern: `majority`*) y cadena de conexión multi-host (`replicaSet=rs-agora`), de modo que los clientes descubren automáticamente qué nodo es `PRIMARY` sin apuntar a una IP fija.
- **Patrón:** *Cluster Pattern* (*Active/Passive* con quórum de 3 nodos asimétricos), aplicado específicamente porque la base de datos mantiene estado crítico (*stateful*) que debe replicarse entre instancias para operar como una sola unidad tolerante a fallos.

### Flujo de recuperación

```text
1 PRIMARY + 2 SECONDARY
          |
          | Cae mongo-node1
          v
    QUÓRUM ACTIVO
          |
          v
  ELECCIÓN AUTOMÁTICA
          |
          v
  mongo-node2 = PRIMARY
          |
          v
  Sigue aceptando votos
          |
          v
  Reingresa mongo-node1
          |
          v
  Sincroniza oplog
          |
          v
  mongo-node1 = SECONDARY
```

## Diseño

| Pieza | Archivo |
|---|---|
| Topología del clúster (3 nodos MongoDB + init + broker + vote service) | `p4/cf3/docker-compose.cf3.yml` |
| Cadena de conexión multi-nodo con tolerancia a *failover* | `MONGO_URI` en `docker-compose.cf3.yml` |
| Script de prueba de replicación, caída, continuidad y recuperación | `p4/cf3/verificar-cf3.sh` |
| Salida registrada de la ejecución de punta a punta | `p4/cf3/evidencias/evidencia_cf3.txt` |

### Decisiones de diseño

- **Topología de 3 nodos (`N+1` con quórum).** Se definieron 3 nodos (`mongo-node1` con prioridad 2, `mongo-node2` y `mongo-node3` con prioridad 1) porque un clúster con estado requiere mayoría estricta ($\lfloor N/2 \rfloor + 1 = 2$) para elegir un nuevo primario y evitar escenarios de *split-brain*.
- **Límites de memoria por contenedor.** Cada nodo del clúster se acotó a `350M` y `--oplogSize 64` para permitir ejecutar la topología completa en un entorno local de recursos limitados sin degradar el sistema anfitrión.
- **Descubrimiento transparente para el cliente.** `agr-vote-lo` se conecta mediante la URI `mongodb://mongo-node1:27017,mongo-node2:27017,mongo-node3:27017/?replicaSet=rs-agora&w=majority&readPreference=primaryPreferred`, delegando en el driver la redirección automática tras el *failover*.

## Verificación

Levantar el clúster aislado desde `p4/cf3`:

```bash
cd p4/cf3
docker compose -f docker-compose.cf3.yml up -d
```

Esperar aproximadamente 15 segundos a que `agr-mongo-cluster-init` inicialice el *Replica Set* `rs-agora` y ejecutar la prueba de punta a punta:

```bash
chmod +x verificar-cf3.sh
./verificar-cf3.sh
```

El script valida el quórum inicial, inserta un voto en el `PRIMARY`, verifica la lectura en un `SECONDARY`, detiene abruptamente `agr-mongo-node1`, comprueba la promoción de `mongo-node2`, inserta un segundo voto en estado degradado y finalmente reinicia `agr-mongo-node1` para verificar la resincronización completa.

Al finalizar, liberar recursos:

```bash
docker compose -f docker-compose.cf3.yml down -v
```

### Resultados esperados

| Fase | Estado esperado | Resultado en datos |
|---|---|---|
| Inicialización del clúster | 1 `PRIMARY` + 2 `SECONDARY` (`health: 1`) | Quórum activo |
| Escritura inicial en `PRIMARY` | `acknowledged: true` | Voto `hash-votante-001` replicado en `SECONDARY` |
| Caída de `agr-mongo-node1` | `node1` en `health: 0`; `node2` promovido a `PRIMARY` | *Failover* automático en ≤ 12 s |
| Escritura durante la caída | `acknowledged: true` sobre nuevo `PRIMARY` | Voto `hash-votante-002` confirmado |
| Recuperación de `agr-mongo-node1` | Reingreso como `SECONDARY` (`health: 1`) | Ambos votos (`001` y `002`) presentes en `node1` |

## Resultado obtenido (14 de diciembre de 2026)

**8/8 fases completadas** (`evidencias/evidencia_cf3.txt`).

| Fase | Estado observado | Evidencia en datos |
|---|---|---|
| `[1]` Estado inicial | `node1`: `PRIMARY` (`health: 1`), `node2` y `node3`: `SECONDARY` (`health: 1`) | Clúster `rs-agora` con 3 miembros activos |
| `[2]–[3]` Replicación | Inserción en `node1` y lectura inmediata en `node2` (`secondaryPreferred`) | `hash-votante-001` (`03:38:03.070Z`) replicado |
| `[4]–[5]` Fallo y *failover* | `node1`: `(not reachable/healthy)` (`health: 0`); `node2`: `PRIMARY` (`health: 1`) | Elección completada dentro de la ventana de 12 s |
| `[6]` Continuidad | Escritura aceptada directamente por `node2` como nuevo `PRIMARY` | `hash-votante-002` (`03:38:24.134Z`) confirmado |
| `[7]–[8]` Recuperación | `node1` reiniciado y resincronizado | Consulta en `node1` devuelve `hash-votante-001` y `hash-votante-002` |

Durante la caída abrupta del nodo principal, el sistema mantuvo disponibilidad de escritura sin perder ningún voto confirmado ($RPO = 0$) y recuperó la redundancia completa automáticamente al volver el nodo caído.

### Transiciones registradas por el clúster

```text
node1: PRIMARY ──(docker stop)──▶ (not reachable/healthy) ──(docker start + sync)──▶ SECONDARY

node2: SECONDARY ──(elección por quórum ≤ 12 s)──────────▶ PRIMARY
```

### Evidencias

Evidencia principal: `evidencias/evidencia_cf3.txt`.

Capturas almacenadas en `p4/cf3/capturas/`:

| Captura | Contenido |
|---|---|
| `01-cluster-activo-y-replicacion.png` | Pasos `[1]` a `[3]`: quórum inicial (1 `PRIMARY` + 2 `SECONDARY`) y replicación del voto `001`. |
| `02-caida-primary-y-failover.png` | Pasos `[4]` y `[5]`: detención de `agr-mongo-node1` y promoción automática de `mongo-node2`. |
| `03-escritura-durante-fallo-y-recuperacion.png` | Pasos `[6]` a `[8]`: escritura del voto `002` durante la caída y resincronización total en `node1`. |
| `04-diagrama-despliegue-cf3.png` | Vista de despliegue actualizada mostrando el clúster MongoDB de 3 nodos (`rs-agora`). |
