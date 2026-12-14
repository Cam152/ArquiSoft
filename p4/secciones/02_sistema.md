<!-- INICIO sección Maicol: 2. Sistema de software · Revisor: Esteban (PLAN_P4 §4.2) -->

## 2. Sistema de software

### 2.1 Nombre

**AGORA**

### 2.2 Logo

![Logo de AGORA](../../artifacts/AGORA_logo.png)

### 2.3 Descripción

AGORA es un sistema distribuido de votación electrónica para elecciones estudiantiles. Un administrador crea
elecciones, registra sus candidatos y las abre o las cierra desde una consola de comandos. Un votante entra a la
aplicación web por HTTPS, inicia sesión con su documento y su clave, ve las elecciones abiertas, vota y sigue los
resultados, que se actualizan solos mientras la votación está abierta.

El sistema se construye alrededor de dos garantías, que no cambian en el Prototipo 4:

- **Una persona, un voto por elección.** La participación se guarda con la llave (`voter_id`, `election_id`). Un
  segundo intento en la misma elección se rechaza, pero la persona puede votar en otras elecciones.
- **Voto anónimo.** *Quién votó* y *qué se votó* se guardan en bases de datos distintas, de servicios distintos y sin
  ningún dato que las una.

**Qué cambia en el Prototipo 4.** El P4 rediseña AGORA para **confiabilidad**, **rendimiento y escalabilidad** e
**interoperabilidad**, y mantiene los cinco escenarios de seguridad del P3. No cambia ninguna función del usuario,
sino dónde y cómo corre cada componente:

- **De un equipo a un clúster.** AGORA deja Docker Compose en un solo equipo y pasa a un clúster **k3s de dos nodos**
  (`agora-control` y `agora-worker`). Cada componente es un objeto de Kubernetes del namespace `agora`, descrito en
  `k8s/`. Docker Compose se mantiene solo para el desarrollo local.
- **Réplicas en lugar de contenedores únicos.** Los servicios sin estado corren con dos o más réplicas activas
  repartidas entre los nodos (CF1 · Hot Spare), y Kubernetes reemplaza las que caen. El proxy reparte cada petición
  entre las réplicas del gateway, y los Services de Kubernetes entre las de `agr-election-lo` (R1 · Load Balancer).
- **Una caché delante de la base.** `agr-election-lo` guarda en Redis (`agr-cache-db`) las consultas de elecciones
  por 5 s y las borra cuando el administrador cambia algo, así que las lecturas repetidas no llegan a PostgreSQL
  (R2 · Cache-Aside).
- **Nombres en lugar de direcciones.** Cada servicio encuentra a los demás por el nombre de su Service, resuelto por
  CoreDNS, sin importar en qué nodo o con qué IP quedó cada pod (CF2 · Service Discovery). Los dos nodos
  funcionan como un solo sistema: si uno se apaga, Kubernetes vuelve a crear sus pods sin estado en el otro; para los
  votos se probó además un clúster MongoDB de 3 nodos que elige solo un nuevo primario si cae el actual (CF3 · Cluster).
- **Fallas aisladas.** El gateway corta las llamadas a un servicio que no responde con un *circuit breaker* por
  servicio, y reintenta solo las lecturas (CF4 · Circuit Breaker).
- **Seguridad rehecha para Kubernetes.** El certificado de S1 pasa a un Secret, el proxy sigue siendo la única entrada
  (S2) y las once redes de Docker de S3 se reemplazan por NetworkPolicies que niegan todo y abren solo los flujos
  permitidos.
- **Interoperabilidad.** Un voto cruza seis lenguajes y dos protocolos: la saga del voto en el gateway orquesta por
  HTTP/JSON a auth, election, voter y vote, y el evento `VoteRegistered` llega por AMQP a resultados y auditoría, que
  reaccionan cada uno por su cuenta (coreografía). Además, un sistema externo
  puede consultar los resultados de una elección por una API REST documentada con OpenAPI, en JSON o CSV, a través de
  un adaptador propio (`agr-interop-io`) publicado por el proxy (IO1).

Los componentes propios siguen escritos en seis lenguajes (TypeScript, Go, Java, Python, Rust y C#) y se comunican por
HTTP/JSON y por AMQP. Sus imágenes se publican en GitHub Container Registry desde la integración continua, para que
cualquier nodo del clúster pueda descargarlas.

**Completitud funcional.** Todas las funciones del P3 siguen funcionando de punta a punta en el clúster, a través del
proxy y con HTTPS.

| Actor | Función | Dónde |
|---|---|---|
| Votante | Iniciar sesión con documento y clave (token JWT de 1 hora) | Web |
| Votante | Ver las elecciones abiertas y sus candidatos | Web |
| Votante | Votar una vez por elección | Web |
| Votante | Ver los resultados en vivo mientras la elección está abierta | Web |
| Administrador | Crear, editar y eliminar elecciones en borrador | CLI `agora elections` |
| Administrador | Agregar y quitar candidatos en borrador | CLI `agora candidates` |
| Administrador | Abrir (con al menos dos candidatos) y cerrar elecciones | CLI `agora elections open/close` |
| Administrador | Consultar resultados y el registro de auditoría | CLI `agora results`, `agora audit list` |
| Administrador | Verificar que la auditoría no fue alterada | CLI `agora audit verify` |
| Sistema | Bloquear 15 minutos una cuenta tras cinco claves erradas | `agr-auth-lo` |
| Sistema | Limitar los intentos de inicio de sesión por dirección IP | `agr-proxy-rp` |
| Sistema externo | Consultar los resultados de una elección en JSON o CSV *(nueva en el P4, IO1)* | `agr-interop-io` |

En el clúster, la CLI corre como un pod de una sola ejecución (`k8s/tools/agora.sh <comando>`), con la etiqueta que le
permite hablar con el gateway según las NetworkPolicies de S3.

<!-- FIN sección Maicol: 2 -->
