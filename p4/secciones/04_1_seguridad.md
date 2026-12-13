<!-- INICIO sección Cristian: 4.1 Seguridad -->
<!-- Borrador. Autores: Cristian (S1, S2 y S4) y Camilo (S3 y S5, medidos en k3d). Revisor: David.
     Títulos según el índice del PLAN_P4 (§4.2): 4.1.1 escenarios · 4.1.2 tácticas · 4.1.3 patrones · 4.1.4
     reverificación en k8s. Las seis partes de la plantilla (§4.3) quedan repartidas así: título y tabla de Bass en
     4.1.1, tácticas en 4.1.2, patrón en 4.1.3, evidencia y resultado medido en 4.1.4.
     Numeración de figuras provisional: el editor la vuelve continua al consolidar. -->

### 4.1 Seguridad

El enunciado del Prototipo 4 pide que los escenarios de seguridad del Prototipo 3 se sigan cumpliendo después del
rediseño para confiabilidad. Los cinco escenarios se mantienen, cada uno con el mismo patrón. Lo que cambia es dónde y
cómo se implementa cada uno, porque AGORA pasa de Docker Compose en un solo equipo a un clúster k3s de dos nodos.

**Cambios frente al P3.** En el P3 la seguridad del borde dependía de Docker: el certificado se montaba desde una
carpeta del equipo, solo el proxy publicaba puertos y once redes `internal` separaban los componentes. En k3s esas
piezas no existen. El certificado pasa a un Secret de tipo `kubernetes.io/tls`. El único Service que sale del clúster es
el de `agr-proxy-rp`, y se desactiva Traefik para que nada más ocupe los puertos 80 y 443. El `resolver` de Nginx deja
el DNS de Docker y usa el del clúster. Las redes se reemplazan por NetworkPolicies. El proxy pasa de un contenedor a dos
réplicas, una por nodo, y su Service usa `externalTrafficPolicy: Local` para que el límite de S4 siga viendo la IP real
de cada cliente. S5 no cambia en lo esencial: `agr-audit-lo` sigue con un solo escritor y su llave sale de un Secret.

| # | Patrón | En el P3 (Docker Compose) | En el P4 (k3s) |
|---|---|---|---|
| S1 | Secure Channel | Certificado montado desde `p3/s1/certs/` | Secret `agr-proxy-tls` montado en las dos réplicas del proxy |
| S2 | Reverse Proxy | Solo el proxy publicaba 80 y 443 | Solo el Service `agr-proxy-rp` sale del clúster; el resto es `ClusterIP`; sin Traefik |
| S3 | Network Segmentation | 11 redes de Docker | 22 NetworkPolicies: negar todo y abrir solo F1–F25, con las mismas zonas del P3 |
| S4 | Rate Limiting + Account Lockout | Límite por IP en el proxy y bloqueo en `agr-auth-db` | Igual, con `externalTrafficPolicy: Local`; el límite por IP cuenta por réplica |
| S5 | Tamper-evident Log | Cadena HMAC en `agr-audit-lo` | Igual; un solo escritor (`Recreate`) y `AUDIT_CHAIN_KEY` en un Secret |

#### 4.1.1 Escenarios de seguridad

Cada escenario se describe con las seis partes de Bass. Las medidas son números que se comprueban en el clúster
(sección 4.1.4).

**S1 · Secure Channel: el votante sigue hablando con AGORA solo por TLS, con dos proxies y el certificado en un Secret**

| Parte | Descripción |
|---|---|
| **Fuente** | Un atacante en la misma red que el votante (Wi-Fi compartido o un equipo intermedio), o alguien con acceso al repositorio o a las imágenes publicadas en GHCR. |
| **Estímulo** | Intercepta el tráfico mientras alguien inicia sesión, vota o consulta resultados. O busca la llave privada en el repositorio o en la imagen del proxy. |
| **Artefacto** | El canal entre el navegador y las dos réplicas de `agr-proxy-rp` (puertos 443 y 80 de cada nodo) y el Secret `agr-proxy-tls`. |
| **Entorno** | Operación normal en el clúster k3s de dos nodos, con el certificado de desarrollo. |
| **Respuesta** | Las dos réplicas atienden la aplicación solo por HTTPS, con TLS 1.2 o 1.3. El puerto 80 redirige al 443 y toda respuesta HTTPS lleva HSTS. Ambas presentan el mismo certificado, que llega del Secret y no está en Git ni en la imagen. |
| **Medida de la respuesta** | En las 2 réplicas: TLS 1.2 y 1.3 aceptados, TLS 1.1 rechazado y `ssl_protocols TLSv1.2 TLSv1.3`. HTTP responde 301 hacia la misma ruta en HTTPS. 5 de 5 respuestas HTTPS revisadas llevan `Strict-Transport-Security`, incluidos un 404 y un 413. La huella SHA-256 del certificado servido es la del Secret. 0 llaves o certificados en Git y 0 en la imagen. Inicio de sesión, consulta de elecciones y resultados en vivo funcionan por HTTPS. |

**S2 · Reverse Proxy: el proxy sigue siendo la única puerta, aunque AGORA corra en dos nodos**

| Parte | Descripción |
|---|---|
| **Fuente** | Un atacante externo, sin credenciales, con acceso de red a los nodos del clúster. |
| **Estímulo** | Explora los puertos de los nodos y envía peticiones directas. Lee los encabezados para identificar la tecnología, manda cuerpos de varios megabytes y prueba rutas de administración. |
| **Artefacto** | El borde en k3s: los Services de `agr-proxy-rp`, `agr-web-fr` y `agr-gateway-or`, el controlador Ingress que trae k3s (Traefik) y la configuración de `agr-proxy-rp`. |
| **Entorno** | Operación normal en el clúster de dos nodos, con elecciones abiertas. |
| **Respuesta** | Solo `agr-proxy-rp` es alcanzable desde fuera. La web, el gateway y los servicios son `ClusterIP`, y no hay Traefik ni recursos Ingress. El proxy quita los encabezados que revelan la tecnología, agrega los de seguridad, rechaza cuerpos de más de 1 MB y no expone `/api/admin`. Encuentra la web y el gateway con el DNS del clúster. |
| **Medida de la respuesta** | Services de tipo `LoadBalancer` o `NodePort` en todo el clúster: 1 (`agora/agr-proxy-rp`). Recursos Ingress: 0. Puertos 3000 y 8080 cerrados en los nodos. 0 respuestas con `Server`, `X-Powered-By` o `X-Nextjs-*`, y 5 de 5 respuestas con los seis encabezados de seguridad. Cuerpo de 1,1 MB: 413. `/api/admin/...`: 404. El `resolver` de Nginx es la IP de `kube-dns`. |

**S3 · Network Segmentation: sin redes de Docker, las NetworkPolicies vuelven a cerrar los caminos no autorizados**

| Parte | Descripción |
|---|---|
| **Fuente** | Un atacante que ya controla un pod interno, por ejemplo `agr-vote-lo`, por una vulnerabilidad o una dependencia comprometida. |
| **Estímulo** | Desde ese pod intenta conectarse a bases y servicios que no le corresponden (`agr-voters-db`, `agr-auth-db`, `agr-election-lo`...) o salir a internet. |
| **Artefacto** | La red de pods del clúster y las NetworkPolicies del namespace `agora`. |
| **Entorno** | Operación normal en k3s, con una elección abierta. |
| **Respuesta** | El nombre resuelve, pero la conexión no se establece. El compromiso queda contenido en el pod atacado y las funciones del sistema siguen operando. |
| **Medida de la respuesta** | 0 caminos no autorizados en la matriz de alcanzabilidad entre pods (sin políticas, k3s deja abiertos 283). Los 22 flujos internos permitidos siguen abiertos (F3–F19 y F21–F25; F4 desde el pod de la CLI, F23–F24 de IO1 y F25 de R2). 0 de 20 orígenes de AGORA con salida a internet (P3: 2 de 16). 0 caminos entre los servicios de lógica, que en el P3 compartían `agr-back-net`. Un pod nuevo sin etiquetas no alcanza ningún componente. Con las políticas, el flujo completo por HTTPS (login, voto, resultados en vivo, IO1 y auditoría) pasa 8 de 8. |

**S4 · Rate Limiting y Account Lockout: el límite por IP sigue viendo la IP real del atacante**

| Parte | Descripción |
|---|---|
| **Fuente** | Un atacante externo que conoce documentos de votantes (números de identificación, fáciles de adivinar) y no conoce sus claves. |
| **Estímulo** | Envía muchos intentos de inicio de sesión, contra una misma cuenta o con una clave común contra muchas, y los reparte entre las IP de los dos nodos. |
| **Artefacto** | `POST /api/auth/login` en las dos réplicas de `agr-proxy-rp`, el Service `agr-proxy-rp` (`externalTrafficPolicy: Local`), `agr-auth-lo` y `agr-auth-db`. |
| **Entorno** | Operación normal en k3s, con dos réplicas del proxy y dos de `agr-auth-lo`. |
| **Respuesta** | Cada réplica del proxy cuenta los intentos por IP real y responde 429 sin llamar al gateway. `agr-auth-lo` bloquea la cuenta 15 minutos al quinto fallo, sin importar qué réplica atendió cada intento, porque el contador está en `agr-auth-db`. La web muestra un mensaje claro en ambos casos. |
| **Medida de la respuesta** | La IP que registra el proxy es la del cliente, no una del clúster (10.42.x.x o 10.43.x.x) ni la de un nodo. En cada réplica, el 7.º intento seguido desde una IP recibe 429. La cuenta queda bloqueada (423) al 5.º fallo aunque los fallos lleguen por réplicas distintas (3 por una y 2 por la otra), y la clave correcta también recibe 423. Un intento rechazado con 429 no suma en `agr-auth-db` (documento 1005: 0 fallos). Límite efectivo: 5 intentos por minuto por IP en cada réplica (10 con las dos IP de nodo) y 5 claves por cuenta cada 15 minutos en total. |

**S5 · Tamper-evident Log: la cadena de auditoría conserva un solo escritor y su llave sale de un Secret**

| Parte | Descripción |
|---|---|
| **Fuente** | Un intruso, o alguien de adentro, con el usuario y la clave de `agr-audit-db`. |
| **Estímulo** | Cambia, borra o inserta eventos directamente en la base para ocultar o inventar votos. |
| **Artefacto** | `agr-audit-lo` (una réplica, estrategia `Recreate`), `agr-audit-db` (StatefulSet con volumen) y la llave `AUDIT_CHAIN_KEY` del Secret `agora-credentials`. |
| **Entorno** | Operación normal en k3s, con elecciones abiertas o cerradas. |
| **Respuesta** | La verificación (`GET /admin/audit/verify` o `agora audit verify`) recorre la cadena de hashes y señala el evento afectado y el tipo de alteración. |
| **Medida de la respuesta** | 5 de 5 tipos de ataque detectados, cada uno con el `seq` exacto; 0 falsos positivos con la cadena intacta. `AUDIT_CHAIN_KEY` llega a 1 pod (el de `agr-audit-lo`) y `agr-audit-db` rechaza toda lectura sin usuario y clave. Al borrar el pod de `agr-audit-lo` con eventos llegando, el Deployment lo recrea en 11 s, los 3 eventos que llegaron mientras tanto quedan encadenados (0 perdidos) y la cadena sigue en `valid: true` (Cold Spare, CF1). |

#### 4.1.2 Tácticas arquitectónicas aplicadas

Las tácticas se clasifican según las categorías de seguridad de Bass, Clements y Kazman: detectar, resistir, reaccionar
ante y recuperarse de los ataques. La tabla muestra cómo se aplica cada una en k3s.

| Escenario | Táctica | Categoría | Cómo se aplica en k3s |
|---|---|---|---|
| S1 | **Encrypt Data** | Resistir | TLS 1.2/1.3 con suites ECDHE y AEAD. Las dos réplicas usan la misma imagen y la misma configuración. |
| S1 | **Change Default Settings** | Resistir | El 80 solo redirige con 301. HSTS de un año hace que el navegador use HTTPS en las visitas siguientes. |
| S1 | **Limit Exposure** | Resistir | La llave vive solo en el Secret `agr-proxy-tls`. Se monta en solo lectura, con permisos 0400, en la ruta que ya esperaba `nginx.conf`. |
| S2 | **Limit Access** | Resistir | Un único Service expuesto. k3s se instala con `--disable traefik` y no hay recursos Ingress. |
| S2 | **Limit Exposure** | Resistir | Se ocultan `Server`, `X-Powered-By` y `X-Nextjs-*`, y `/api/admin` no se publica. `agr-web-fr` corre sin root y sin capacidades (`securityContext`). |
| S2 | **Separate Entities** | Resistir | El proxy no tiene lógica ni datos: comprometerlo no da acceso a las bases. |
| S2 | **Detect Service Denial** | Detectar | El proxy responde 413 a los cuerpos de más de 1 MB antes de que lleguen a los servicios. |
| S3 | **Separate Entities** | Resistir | Cada base solo acepta a su servicio. `agr-vote-lo` y `agr-voter-lo` no alcanzan la base del otro, así que nadie llega a la vez a quién votó y a qué se votó. |
| S3 | **Limit Access** | Resistir | `default-deny` para entrada y salida en el namespace `agora`; cada flujo F1–F22 se abre con una política por componente. |
| S3 | **Limit Exposure** | Resistir | Ningún pod tiene salida a internet; la consola de RabbitMQ solo se usa con `kubectl port-forward`. |
| S4 | **Detect Service Denial** | Detectar | `limit_req` por IP en `/api/auth/login`. `externalTrafficPolicy: Local` evita que los clientes compartan la IP del nodo. |
| S4 | **Lock Computer** | Reaccionar | Bloqueo de 15 minutos al quinto fallo. El contador está en `agr-auth-db` y es el mismo para las dos réplicas de `agr-auth-lo`. |
| S4 | **Authenticate Actors** | Resistir | Sin cambios: BCrypt, costoso a propósito, y lectura del votante con bloqueo de fila. |
| S4 | **Inform Actors** | Reaccionar | 423 y 429 llevan un `detail` que la web convierte en mensaje. Cada rechazo queda en el log de la réplica del proxy, con la IP del cliente. |
| S5 | **Verify Message Integrity** | Detectar | Cada evento lleva un HMAC-SHA256 que cubre su contenido, su `seq` y el hash anterior. Sin cambios frente al P3. |
| S5 | **Detect Intrusion** | Detectar | La verificación compara la cadena guardada con la esperada y nombra el evento alterado. |
| S5 | **Maintain Audit Trail** | Recuperarse | Los eventos esperan en la cola `audit.vote-registered` mientras el pod se recrea, así que la cadena no queda con huecos. |
| S5 | **Limit Exposure** | Resistir | `AUDIT_CHAIN_KEY` llega del Secret y solo la recibe `agr-audit-lo`; con S3, solo `agr-audit-lo` alcanza `agr-audit-db`. |
| S5 | **Authenticate Actors** | Resistir | `agr-audit-db` corre con `mongod --auth`: solo entra quien tiene el usuario y la clave de la base. |

#### 4.1.3 Patrones arquitectónicos aplicados

**S1 · Secure Channel.** Un canal cifrado y autenticado entre el cliente y el borde del sistema, que en AGORA termina en
el proxy.

- **Dónde está en AGORA.** En `agr-proxy-rp/nginx.conf` (bloque `server` del 443, directivas `ssl_*` y HSTS). En el
  volumen `tls` de `k8s/apps/agr-proxy-rp.yaml`, que monta las llaves `tls.crt` y `tls.key` del Secret como
  `localhost.crt` y `localhost.key`; así `nginx.conf` no cambia entre Docker Compose y k3s. Y en
  `p4/seguridad/crear-secret-tls.sh`, que crea el Secret en el clúster. El certificado de desarrollo se emitió para
  `localhost`: las pruebas lo validan con `curl --resolve localhost:443:<IP del nodo>`, y el mismo script puede emitir
  uno que incluya las IP de los nodos (`NODE_IPS`) para entrar desde el navegador sin error de nombre.
- **Riesgos que quedan.** Detrás del proxy el tráfico sigue en HTTP, ahora por la red de pods. Entre nodos esa red va
  cifrada porque Flannel viaja sobre Tailscale (`--flannel-iface tailscale0`) o con `--flannel-backend wireguard-native`;
  con VXLAN sobre la red local iría en claro. Los Secrets de k3s quedan sin cifrar en la base del servidor, salvo que
  se instale con `--secrets-encryption`. El certificado sigue siendo autofirmado.

**S2 · Reverse Proxy.** Un intermediario único que recibe todas las peticiones externas y las reenvía a los servicios
internos, que quedan ocultos.

- **Dónde está en AGORA.** `agr-proxy-rp`: un Deployment de dos réplicas y un Service `LoadBalancer` en
  `k8s/apps/agr-proxy-rp.yaml`, con las rutas, los encabezados y los límites de `agr-proxy-rp/nginx.conf`. El Service
  publica también los NodePort fijos 30443 y 30080 como respaldo; llevan al mismo proxy, así que no abren otra entrada.
  Los destinos llegan por variables de entorno (`GATEWAY_UPSTREAM` y `WEB_UPSTREAM`), de modo que la misma imagen sirve
  en Docker Compose y en k3s. Como el `resolver` de Nginx no usa los dominios de búsqueda, en k3s los destinos van con
  su nombre completo: `agr-web-fr.agora.svc.cluster.local:3000` y `agr-gateway-or-headless.agora.svc.cluster.local:8080`.
- **Riesgos que quedan.** Cada nodo atiende con su propia réplica del proxy. Si un nodo cae, su IP deja de responder y
  los clientes deben usar la del otro; una IP virtual compartida (MetalLB o keepalived) lo evitaría y queda fuera del
  alcance. Durante una actualización del proxy, un nodo deja de atender unos segundos mientras se reemplaza su réplica.

**S3 · Network Segmentation.** Dividir la red en zonas y permitir solo los flujos necesarios entre ellas.

- **Dónde está en AGORA.** En `k8s/policies/`: `00-base.yaml` (negar todo y permitir el DNS del clúster),
  `10-borde.yaml`, `20-logica.yaml` y `30-datos.yaml`. Se construyeron a partir de `p3/s3/flujos-permitidos.md`, con las
  etiquetas `app=<componente>` y los puertos de los manifiestos. k3s las aplica con su controlador embebido
  (kube-router).
- **Riesgos que quedan.** Las políticas se basan en etiquetas: quien pueda crear pods en `agora` con la etiqueta de otro
  componente hereda sus permisos de red, así que el acceso a la API de Kubernetes debe quedar restringido. El proxy
  acepta 443 y 80 desde cualquier origen, porque con `externalTrafficPolicy: Local` el origen es la IP del cliente.
  kube-router programa las reglas de un pod nuevo unos segundos después de que arranca: en esa ventana sus primeras
  conexiones no se filtran y los destinos todavía no lo aceptan. Todo pod nuevo del namespace queda cubierto por
  `default-deny`: un pod de pruebas (k6) dentro del clúster necesita su propia política.

**S4 · Rate Limiting y Account Lockout.** *Rate Limiting* limita cuántas peticiones acepta el sistema de un mismo
origen en un intervalo; *Account Lockout* suspende una cuenta después de varios fallos.

- **Dónde está en AGORA.** El límite está en `agr-proxy-rp/nginx.conf` (`limit_req_zone $binary_remote_addr`,
  `LOGIN_RATE=5r/m` y `LOGIN_BURST=5`, solo en `location = /api/auth/login`). El bloqueo está en `agr-auth-lo`
  (`failed_attempts` y `locked_until` en `agr-auth-db`). Lo nuevo en k3s es `externalTrafficPolicy: Local` en el
  Service del proxy (`k8s/apps/agr-proxy-rp.yaml`). kube-proxy entrega el tráfico a la réplica del mismo nodo sin
  cambiar la dirección de origen, así que `$remote_addr` sigue siendo la IP del cliente. Con el valor por defecto
  (`Cluster`), todos los clientes que entraran por un nodo compartirían la IP de ese nodo, y un solo atacante dejaría sin
  inicio de sesión a todos los demás. Para que cada nodo tenga su réplica, el Deployment usa `podAntiAffinity`
  obligatoria.
- **Riesgos que quedan.** El límite por IP cuenta por réplica: con las dos IP de nodo, un atacante duplica su cupo por
  minuto. El bloqueo por cuenta, que es uno solo, lo sigue frenando en 5 claves cada 15 minutos. Un límite común a las
  dos réplicas exigiría guardar los contadores fuera de Nginx, por ejemplo en Redis. Como en el P3, un atacante con
  muchas IP no se detiene con el límite por IP, y el bloqueo permite bloquear a propósito la cuenta de otra persona.
  La IP real se conserva cuando el cliente entra por la IP que publica el Service (`EXTERNAL-IP`) o por el NodePort.

**S5 · Tamper-evident Log.** Un registro encadenado con hashes en el que cualquier alteración se puede detectar.

- **Dónde está en AGORA.** En `agr-audit-lo` (cálculo y verificación de la cadena) y en `k8s/apps/agr-audit-lo.yaml`:
  una réplica con estrategia `Recreate`, porque una actualización continua dejaría dos escritores a la vez, y la llave
  tomada de `agora-credentials`. En `k8s/data/mongo.yaml`, `agr-audit-db` arranca por el entrypoint de la imagen
  (solo `args`), que crea el usuario de la base y activa `--auth`. Con `command: ["mongod"]`, como estaba al principio,
  la base quedaba sin usuarios ni autenticación; lo detectó la verificación de S5 en el clúster.
- **Riesgos que quedan.** La llave está en un Secret compartido (`agora-credentials`) con las claves de las bases; un
  Secret propio y una regla RBAC limitarían quién puede leerla. Siguen los riesgos del P3: quien tenga la llave o
  controle el pod de `agr-audit-lo` podría rehacer la cadena. La cabeza de la cadena vive en la memoria del pod: si
  alguien borra los últimos eventos y luego el pod se recrea, `truncated` no se detecta.

#### 4.1.4 Reverificación en k8s

S1, S2 y S4 se comprueban con `p4/seguridad/verificar-borde-k8s.sh`. El script entra por la IP de un nodo, como lo haría
un cliente externo, y valida el certificado sin desactivar la verificación (`curl --resolve` y `--cacert` con el
certificado del Secret). Debe correr en un equipo fuera del clúster. S3 se comprueba con la matriz de alcanzabilidad
entre pods (`p4/seguridad/s3/verificar-segmentacion-k8s.sh`) y S5 con los ataques del P3 contra `agr-audit-db-0`
(`p4/seguridad/s5/verificar-auditoria-k8s.sh`). S3 y S5 se midieron primero el 2026-12-11 en un clúster k3d de 3 nodos
(k3s v1.31.5). S3 se repitió el 2026-12-13 en el clúster físico de dos nodos (`agora-control` y `agora-worker`, k3s
v1.37.3), con la caché de R2 desplegada; falta repetir S5 allí.

**S1 · Secure Channel**

- **Figura 1.** Pruebas de S1 contra las dos réplicas del proxy. Comando:
  `NODE_IP2=<IP del nodo 2> SOLO=s1 bash p4/seguridad/verificar-borde-k8s.sh`. Archivo: `p4/seguridad/E-S1_tls_k3s.png`.
- **Figura 2.** Secret y montaje en el pod. Comandos: `kubectl -n agora describe secret agr-proxy-tls` y
  `kubectl -n agora exec deploy/agr-proxy-rp -- sh -c "mount | grep certs"`. Archivo: `p4/seguridad/E-S1_secret.png`.

| Comprobación (`verificar-borde-k8s.sh`) | Esperado | Obtenido | ¿Cumple? |
|---|---|---|---|
| S1.1–S1.4 · Versiones de TLS en las 2 réplicas | 1.2 y 1.3 sí; 1.1 no | | |
| S1.5 · Redirección HTTP | 301 a la misma ruta | | |
| S1.6 · HSTS | 5 de 5 | | |
| S1.7–S1.9 · Certificado del Secret, montado como `tmpfs` | igual; `tmpfs` | | |
| S1.10 · Llaves en Git (en la imagen lo revisa el CI) | 0 | | |
| S1.11–S1.14 · Página, elecciones, SSE e inicio de sesión por HTTPS | 200; `text/event-stream` | | |

**S2 · Reverse Proxy**

- **Figura 3.** Services del clúster: solo el proxy sale. Comando: `kubectl get svc -A -o wide`. Archivo:
  `p4/seguridad/E-S2_servicios.png`.
- **Figura 4.** Pruebas de S2. Comando: `SOLO=s2 bash p4/seguridad/verificar-borde-k8s.sh`. Archivo:
  `p4/seguridad/E-S2_borde_k3s.png`.

| Comprobación (`verificar-borde-k8s.sh`) | Esperado | Obtenido | ¿Cumple? |
|---|---|---|---|
| S2.1 · Services alcanzables desde fuera | `agora/agr-proxy-rp` | | |
| S2.2–S2.3 · Recursos Ingress y Traefik | 0 y 0 | | |
| S2.4 · Puertos 3000 y 8080 del nodo | cerrados | | |
| S2.5–S2.6 · Encabezados | 0 de tecnología; los 6 de seguridad en 5 de 5 | | |
| S2.7–S2.8 · `/api/admin` y cuerpo de 1,1 MB | 404 y 413 | | |
| S2.9–S2.10 · DNS y destinos del proxy | IP de `kube-dns`; nombres completos | | |

**S3 · Network Segmentation**

- **Figura 5.** Políticas aplicadas. Comando: `kubectl -n agora get networkpolicy`. Archivo:
  `p4/seguridad/s3/E-S3_politicas.png`.
- **Figura 6.** Matriz de alcanzabilidad entre pods, antes y después de las políticas, en k3d. Comando:
  `bash p4/seguridad/s3/verificar-segmentacion-k8s.sh`. Archivo: `p4/seguridad/s3/E-S3_matriz.png` (salidas completas en
  `matriz_antes_k8s.txt` y `matriz_despues_k8s.txt`).

<figure class="shot"><img src="../seguridad/s3/E-S3_matriz_cluster.png" alt="Evidencia"><figcaption>Figura 7. S3 en el clúster físico de dos nodos: desde un pod de cada componente (en <code>agora-control</code> o <code>agora-worker</code>), una conexión TCP al puerto de cada otro componente, por nombre y por IP del pod. Cada fila es un origen; F# es un flujo permitido abierto, «.» un camino bloqueado. Solo abren los 22 flujos permitidos y 0 caminos no autorizados, también entre nodos (por ejemplo el gateway en agora-worker hacia los servicios en agora-control). La única salida a internet es la del pod de prueba en otro namespace (<code>otro-ns</code>), que no es de AGORA. Comando: <code>bash p4/seguridad/s3/verificar-segmentacion-k8s.sh p4/seguridad/s3/matriz_cluster_2nodos.txt</code>.</figcaption></figure>

- **Figura 8.** El sistema funciona con las políticas puestas. Comando: `bash p4/seguridad/s3/probar-flujo-k8s.sh`.
  Archivo: `p4/seguridad/s3/E-S3_flujo.png` (salida en `flujo_con_politicas.txt`).

| Medida | Sin políticas (k3d) | Con políticas (k3d) | Con políticas, clúster de dos nodos | ¿Cumple? |
|---|:-:|:-:|:-:|:-:|
| NetworkPolicies en `agora` | 0 | 21 | 22 (más `agr-cache-db`) | — |
| Caminos no autorizados abiertos | 283 | **0** | **0** | Sí |
| Flujos permitidos abiertos | 21 de 21 (F3–F19, F21–F24) | 21 de 21 | 22 de 22 (con F25) | Sí |
| Orígenes de AGORA con salida a internet | 19 de 19 | **0 de 19** | **0 de 20** | Sí |
| Servicio de lógica → otro servicio de lógica (riesgo aceptado en el P3) | abierto | bloqueado | bloqueado | Sí |
| Pod sin etiquetas → cualquier componente | abierto | bloqueado | bloqueado | Sí |
| Flujo completo por HTTPS (página, elecciones, login, voto, resultados, SSE, IO1, auditoría) | — | 8 de 8 | votos y lecturas de las pruebas de 4.2 | Sí |

**S4 · Rate Limiting y Account Lockout**

- **Figura 9.** IP real del cliente en el log del proxy. Comando: `SOLO=s4 bash p4/seguridad/verificar-borde-k8s.sh`
  (comprobación S4.2). Archivo: `p4/seguridad/E-S4_ip_real.png`.
- **Figura 10.** Ataque repartido entre las dos réplicas y estado de `agr-auth-db`. Comando:
  `NODE_IP2=<IP del nodo 2> SOLO=s4 bash p4/seguridad/verificar-borde-k8s.sh`. Archivo:
  `p4/seguridad/E-S4_fuerza_bruta_k3s.png`.

| # | Réplica | Documento y clave | Esperado | Obtenido |
|---|---|---|:-:|:-:|
| 1–3 | A | 1001, clave errada | 401 | |
| 4 | B | 1001, clave errada | 401 | |
| 5 | B | 1001, clave errada (5.º fallo) | 423 | |
| 6 | B | 1001, clave correcta durante el bloqueo | 423 | |
| 7–9 | A | 1002, 1003 y 1004, clave errada | 401 | |
| 10 | A | 1005 (7.º intento seguido en A) | 429 | |
| 11–13 | B | 1002, 1003 y 1004, clave errada | 401 | |
| 14 | B | 1005 (7.º intento seguido en B) | 429 | |
| — | `agr-auth-db` | 1001: 5 fallos y bloqueada; 1002–1004: 2; 1005: 0 | coincide | |

**S5 · Tamper-evident Log**

- **Figura 11.** Los cinco ataques contra `agr-audit-db`, su detección y la caída del pod de `agr-audit-lo`. Comando:
  `bash p4/seguridad/s5/verificar-auditoria-k8s.sh`. Archivo: `p4/seguridad/s5/E-S5_ataques.png` (salida completa en
  `p4/seguridad/s5/evidencia/`).

| # | Prueba | Esperado | Obtenido | ¿Cumple? |
|---|---|---|---|:-:|
| P1 | Réplicas y estrategia de `agr-audit-lo` | 1, `Recreate` | 1, `Recreate` | Sí |
| P2 | Pods que reciben `AUDIT_CHAIN_KEY` | solo `agr-audit-lo` | solo `agr-audit-lo` | Sí |
| P3 | Lectura de `agr-audit-db` sin usuario ni clave | rechazada | `requires authentication` | Sí |
| A | Cambiar `election_id` de un evento | `altered` en su `seq` | `altered` seq 21 | Sí |
| B | Cambiarlo y rehacer el hash con SHA-256 sin la llave | `altered` | `altered` seq 21 | Sí |
| C | Borrar un evento de en medio | `missing` | `missing` seq 21 | Sí |
| D | Insertar un evento falso | `unchained` | `unchained` | Sí |
| E | Borrar el último evento | `truncated` | `truncated` seq 23 | Sí |
| — | Cadena al restaurar cada documento | `valid: true` | 5 de 5 | Sí |
| CF1 | Borrar el pod de `agr-audit-lo` con 3 eventos llegando | cadena válida, 0 eventos perdidos | 11 s sin escritor; 3 de 3 encadenados; `valid: true` | Sí |

<!-- FIN sección Cristian y Camilo: 4.1 -->
