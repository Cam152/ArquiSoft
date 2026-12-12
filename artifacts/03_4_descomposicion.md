<!-- INICIO sección Camilo: 3.4 Estructura de descomposición -->

### 3.4 Estructura de descomposición

#### 3.4.1 Vista de descomposición

La vista descompone AGORA en módulos funcionales, submódulos y funcionalidades, con la relación *is part of*. Junto a
cada módulo va el componente que lo implementa. Frente al Prototipo 3 hay dos módulos nuevos: **(8) Interoperabilidad**
(IO1) y **(9) Tolerancia a fallas** (CF4). El módulo (7) Acceso seguro suma dos funcionalidades. Lo nuevo del
Prototipo 4 está resaltado.

```mermaid
flowchart TB
  AGORA(["AGORA"])

  subgraph M1["(1) Autenticación · agr-auth-lo"]
    direction TB
    F11["1.1 Iniciar sesión"]; F12["1.2 Emitir JWT"]; F13["1.3 Validar JWT"]
    F14["1.4 Contar intentos fallidos"]; F15["1.5 Bloquear la cuenta"]
  end

  subgraph M2["(2) Gestión de elecciones · agr-election-lo"]
    direction TB
    subgraph M21["(2.1) Elecciones"]
      F211["2.1.1 Crear"]; F212["2.1.2 Editar"]; F213["2.1.3 Eliminar"]
      F214["2.1.4 Listar y consultar"]; F215["2.1.5 Abrir"]; F216["2.1.6 Cerrar"]
    end
    subgraph M22["(2.2) Candidatos"]
      F221["2.2.1 Agregar"]; F222["2.2.2 Quitar"]; F223["2.2.3 Consultar"]
    end
  end

  subgraph M3["(3) Participación · agr-voter-lo"]
    direction TB
    F31["3.1 Marcar participación"]; F32["3.2 Rechazar un segundo voto"]; F33["3.3 Desmarcar"]
  end

  subgraph M4["(4) Votación · agr-gateway-or y agr-vote-lo"]
    direction TB
    F41["4.1 Emitir voto (saga)"]; F42["4.2 Guardar voto anónimo"]
    F43["4.3 Evitar duplicados"]; F44["4.4 Publicar VoteRegistered"]
  end

  subgraph M5["(5) Resultados · agr-results-lo y agr-gateway-or"]
    direction TB
    F51["5.1 Contar votos"]; F52["5.2 Ignorar eventos repetidos"]
    F53["5.3 Consultar resultados"]; F54["5.4 Transmitir en vivo"]
  end

  subgraph M6["(6) Auditoría · agr-audit-lo"]
    direction TB
    subgraph M61["(6.1) Registro"]
      F611["6.1.1 Registrar evento"]; F612["6.1.2 Encadenar"]
      F613["6.1.3 Encadenar previos"]; F614["6.1.4 Consultar eventos"]
    end
    subgraph M62["(6.2) Verificación de integridad"]
      F621["6.2.1 Verificar la cadena"]
    end
  end

  subgraph M7["(7) Acceso seguro · agr-proxy-rp"]
    direction TB
    F71["7.1 Cifrar el canal"]; F72["7.2 Enrutar peticiones"]; F73["7.3 Proteger la entrada"]
    F74["7.4 Limitar inicio de sesión por IP"]; F75["7.5 Repartir entre réplicas del gateway"]
    F76["7.6 Rechazar métodos sin revelar la tecnología"]; F77["7.7 Enrutar y limitar a sistemas externos"]
  end

  subgraph M8["(8) Interoperabilidad · agr-interop-io"]
    direction TB
    subgraph M81["(8.1) Contrato"]
      F811["8.1.1 Publicar el contrato OpenAPI"]
    end
    subgraph M82["(8.2) Consulta para sistemas externos"]
      F821["8.2.1 Autenticar al sistema externo"]; F822["8.2.2 Listar elecciones"]
      F823["8.2.3 Consultar una elección"]; F824["8.2.4 Consultar resultados en JSON o CSV"]
      F825["8.2.5 Informar errores (RFC 9457)"]
    end
  end

  subgraph M9["(9) Tolerancia a fallas · agr-gateway-or"]
    direction TB
    F91["9.1 Abrir el circuito de un servicio"]; F92["9.2 Probar de nuevo (semiabierto)"]
    F93["9.3 Reintentar lecturas"]; F94["9.4 Consultar el estado de los circuitos"]
  end

  M1 & M2 & M3 & M4 & M5 & M6 & M7 & M8 & M9 -- "is part of" --> AGORA

  classDef nuevo fill:#fff3c4,stroke:#b7791f,stroke-width:2px,color:#000;
  class M8,M81,M82,M9,F76,F77,F75,F811,F821,F822,F823,F824,F825,F91,F92,F93,F94 nuevo;
```

**Notación.** Cada caja es un elemento de la descomposición; un elemento dentro de otro *is part of* ese otro. Los
módulos llevan, después del punto, el componente que los implementa. En amarillo, lo nuevo o lo modificado en el
Prototipo 4.

#### 3.4.2 Descripción de los elementos arquitectónicos y sus relaciones

**Módulos y submódulos**

| Elemento | Tipo | Implementado en | Descripción |
|---|---|---|---|
| (1) Autenticación | Módulo | `agr-auth-lo` | Inicio de sesión, JWT y bloqueo de cuentas (S4). Sin cambios. |
| (2) Gestión de elecciones | Módulo | `agr-election-lo` | Ciclo de vida de las elecciones (2.1) y sus candidatos (2.2). Sin cambios. |
| (3) Participación | Módulo | `agr-voter-lo` | Qué votante ya votó en qué elección. Sin cambios. |
| (4) Votación | Módulo | `agr-gateway-or` y `agr-vote-lo` | Saga del voto, voto anónimo y publicación del evento. Sin cambios. |
| (5) Resultados | Módulo | `agr-results-lo` y `agr-gateway-or` | Conteo, consulta y transmisión en vivo. Sin cambios. |
| (6) Auditoría | Módulo | `agr-audit-lo`, `agr-gateway-or` y `agr-admin-fr` | Registro encadenado (6.1) y verificación de integridad (6.2) (S5). Sin cambios funcionales. |
| (7) Acceso seguro | Módulo | `agr-proxy-rp` | Canal cifrado, enrutamiento, protección del borde, límite por IP y reparto entre réplicas. **Modificado:** reparte por petición entre los pods del gateway (RD1) y agrega 7.6 y 7.7. |
| **(8) Interoperabilidad** | **Módulo nuevo** | `agr-interop-io` | Expone las elecciones y sus resultados a sistemas externos con un contrato estándar (IO1). |
| (8.1) Contrato | Submódulo | `agr-interop-io` | El contrato OpenAPI 3.1, escrito a mano y publicado por el servidor. |
| (8.2) Consulta para sistemas externos | Submódulo | `agr-interop-io` | Operaciones de solo lectura, en JSON o CSV, con llave por sistema. |
| **(9) Tolerancia a fallas** | **Módulo nuevo** | `agr-gateway-or` | Protege las llamadas del gateway a los seis servicios de lógica (CF4). |

**Funcionalidades nuevas o modificadas en el Prototipo 4** (las demás son las del Prototipo 3)

| Código | Funcionalidad | Regla de negocio |
|---|---|---|
| 7.5 | Repartir entre réplicas del gateway | Petición por petición (`least_conn`) entre los pods listos del Service *headless* del gateway, que se resuelven con el DNS del clúster. |
| 7.6 | Rechazar métodos sin revelar la tecnología | Un método que el proxy no admite (por ejemplo `TRACE`) recibe 405 en JSON, con `Allow` y los encabezados de seguridad, nunca la página de Nginx. |
| 7.7 | Enrutar y limitar a sistemas externos | `/interop/` va a `agr-interop-io` con el prefijo; máximo 10 peticiones por segundo por IP, con ráfaga de 20 (429 en RFC 9457). |
| 8.1.1 | Publicar el contrato | `GET /interop/v1/openapi.yaml`, sin llave. Un cambio que rompa a los clientes exige `/interop/v2`; agregar campos opcionales no. |
| 8.2.1 | Autenticar al sistema externo | Llave propia de cada sistema en `X-Interop-Key`, comparada en tiempo constante. Sin llave válida: 401. Los logs guardan un identificador de la llave, nunca la llave. |
| 8.2.2 | Listar elecciones | Identificador, nombre, estado (`draft`, `active`, `closed`), `is_final`, fechas RFC 3339 en UTC y número de candidatos. |
| 8.2.3 | Consultar una elección | Con sus candidatos en el orden del tarjetón. No expone campos internos (`is_open`, `created_at`). |
| 8.2.4 | Consultar resultados en JSON o CSV | Votos, porcentaje con dos decimales y puesto de cada candidato, incluidos los que no tienen votos. JSON por defecto; CSV (RFC 4180) con `Accept: text/csv` o `?format=csv`. Nunca dice quién votó. `Cache-Control: no-store`. |
| 8.2.5 | Informar errores | `application/problem+json` (RFC 9457): 400 parámetro inválido, 401, 404, 406 formato no aceptable, 503 con `Retry-After` si AGORA no responde. |
| 9.1 | Abrir el circuito de un servicio | Tras 5 fallos seguidos (timeout, conexión rechazada o 5xx) el gateway responde 503 con `Retry-After` sin llamar al servicio. Un circuito por servicio y por réplica del gateway. |
| 9.2 | Probar de nuevo | A los 10 s deja pasar una sola llamada de prueba (semiabierto): si sale bien, el circuito se cierra. |
| 9.3 | Reintentar lecturas | Solo los GET, ante 502, 503, 504 o conexión rechazada, hasta 2 veces con espera exponencial (100 ms, 200 ms). Las escrituras (voto, login) no se reintentan. |
| 9.4 | Consultar el estado de los circuitos | `GET /admin/circuits`, con la llave de administración. |

**Relaciones**

- Cada funcionalidad *is part of* un submódulo o un módulo, y cada módulo *is part of* AGORA.
- (8) Interoperabilidad usa a (2) y (5) a través del gateway, igual que la web: no los llama directamente. Llega a los
  sistemas externos a través de (7), que agrega TLS, los encabezados de seguridad y el límite 7.7.
- (9) Tolerancia a fallas protege las llamadas del gateway en (4), (5) y (6) y en las lecturas de (2). La saga de (4)
  no reintenta el voto: si el circuito del Vote Service está abierto, desmarca la participación (3.3) y responde 503.
  (8.2.5) traduce el 503 de (9) a un error RFC 9457 para el sistema externo.
- Como en el P3, las decisiones de despliegue (réplicas, Service Discovery, Cluster, autoscaling y NetworkPolicies) no
  son funciones del sistema y no aparecen en esta vista; están en las estructuras de despliegue y C&C.

#### 3.4.3 Descripción de los patrones arquitectónicos utilizados

| Patrón | Cómo se aplica |
|---|---|
| **Descomposición funcional jerárquica** | Módulos, submódulos y funcionalidades con la relación *is part of*. |
| **Descomposición por capacidad de negocio** | Cada módulo es una capacidad del dominio. La interoperabilidad es una capacidad propia (publicar resultados a otros sistemas), no una variante de (5). |
| **Adapter** | (8) traduce el modelo interno de (2) y (5) a un contrato externo estable, sin cambiar esos módulos. |
| **Alta cohesión y bajo acoplamiento** | (8) depende solo del contrato público del gateway, y los sistemas externos dependen solo del contrato de (8). Un cambio interno en (2) o (5) se absorbe en (8). |
| **Separación de responsabilidades** | La tolerancia a fallas (9) está en un módulo propio y no se repite en cada cliente del gateway. |

<!-- FIN sección Camilo: 3.4 -->
