# CF4 · Circuit Breaker + Retry en `agr-gateway-or`

## Escenario de confiabilidad

| Parte | Descripción |
|---|---|
| **Fuente** | Un servicio interno (p. ej. `agr-election-lo`) que deja de responder: se cuelga, se reinicia o se cae. |
| **Estímulo** | El gateway sigue recibiendo peticiones que dependen de ese servicio. |
| **Artefacto** | `agr-gateway-or`, en sus llamadas a los seis servicios de lógica. |
| **Entorno** | Operación normal con carga de usuarios; el resto de servicios sigue sano. |
| **Respuesta** | Tras 5 fallos seguidos el gateway deja de llamar al servicio y responde de inmediato con `503` y `Retry-After`. Cada 10 s deja pasar una sola llamada de prueba y, cuando el servicio vuelve, se recupera solo. Las lecturas (GET) que fallan por un error pasajero se reintentan antes de darse por perdidas. |
| **Medida** | Con el circuito abierto la respuesta tarda milisegundos en vez de los 5 s del tiempo máximo. Ninguna petición llega al servicio caído salvo la de prueba. Recuperación automática a los ≤ 10 s de volver el servicio. El voto nunca queda a medias (la saga compensa). |

## Tácticas y patrones

- **Táctica de detección de fallos:** cada llamada termina en éxito (respuesta < 500) o en fallo (timeout, conexión rechazada o 5xx). Un 4xx cuenta como éxito porque prueba que el servicio está vivo.
- **Táctica de recuperación:**
  - *Retry*: solo las lecturas (GET) se reintentan, ante 502/503/504 o conexión rechazada, hasta 2 veces. La espera es exponencial con jitter (100 ms, 200 ms…).
  - Un timeout no se reintenta. Si el servicio está lento, reintentar solo multiplica la espera.
  - Las escrituras (`POST /votes`, login) no se reintentan para no duplicar efectos.
- **Táctica de prevención de fallos / degradación:** *Circuit Breaker*. Con el circuito abierto se falla rápido y se libera al servicio caído de carga mientras se recupera.
- **Patrón:** *Circuit Breaker* (cerrado → abierto → semiabierto → cerrado), combinado con *Retry with exponential backoff*. Hay un circuito por servicio, así que la caída de uno no afecta las llamadas a los demás (aislamiento, en la línea de *Bulkhead*).

```
            5 fallos seguidos                pasan 10 s
 CERRADO ─────────────────────▶ ABIERTO ───────────────▶ SEMIABIERTO
    ▲                             ▲                          │
    │                             │ la llamada de prueba     │
    │                             └──────── falla ───────────┤
    └──────────────── la llamada de prueba sale bien ────────┘
```

## Diseño

| Pieza | Archivo |
|---|---|
| Circuito y conjunto de circuitos por servicio | `agr-gateway-or/src/resilience/breaker.ts` |
| Llamada protegida: circuito + reintentos + `503`/`Retry-After` | `agr-gateway-or/src/clients/upstream.ts` |
| Clientes de cada servicio, con su circuito | `agr-gateway-or/src/clients/*.ts`, `src/routes/forward.ts` |
| Saga del voto ante un circuito abierto | `agr-gateway-or/src/saga/vote.ts` |
| Estado de los circuitos: `GET /admin/circuits` (llave de administración) | `agr-gateway-or/src/routes/index.ts` |
| Pruebas (12): circuito con reloj simulado y gateway contra servicios simulados | `agr-gateway-or/test/resilience.test.ts` |

Decisiones:

- **Saga del voto.** Si el circuito del Vote Service está abierto, el voto no sale del gateway. El votante se desmarca y recibe `503` "Tu voto no quedó registrado; intenta de nuevo en unos segundos".
- **La compensación no usa el circuito.** `unmarkVoted` va directo al Voter Service, sin pasar por el circuito. Si se bloqueara, el votante quedaría marcado sin voto.
- **SSE sin circuito.** El SSE de resultados no lleva circuito. Es una conexión larga y su reconexión ya la maneja el navegador.
- **Circuito por réplica.** Cada réplica del gateway tiene su propio circuito, en memoria. Con varias réplicas (k8s), cada una aprende por su cuenta que el servicio cayó, en máximo 5 peticiones.
- **Configuración** por variables de entorno (en `docker-compose.yml` y `.env.example`):

  | Variable | Valor por defecto | Efecto |
  |---|---|---|
  | `CB_FAILURE_THRESHOLD` | `5` | Fallos seguidos que abren el circuito (`0` lo desactiva). |
  | `CB_RESET_TIMEOUT_MS` | `10000` | Tiempo abierto antes de la llamada de prueba. |
  | `RETRY_MAX` | `2` | Reintentos de cada GET. |
  | `RETRY_BASE_MS` | `100` | Espera antes del primer reintento (se duplica). |

## Verificación

Pruebas automáticas (sin Docker):

```bash
cd agr-gateway-or && npm test
```

Prueba de punta a punta. Usa Git Bash, desde la raíz, con AGORA levantado; tarda alrededor de un minuto:

```bash
bash p4/cf4/verificar-cf4.sh | tee p4/cf4/evidencia_cf4.txt
```

El script congela `agr-election-lo` (`docker compose pause`), mide `GET /api/elections` por el proxy en cada fase y muestra `/admin/circuits` y las transiciones del log. Al final descongela el servicio. Resultado esperado:

| Fase | Respuesta | Tiempo |
|---|---|---|
| Normal | 200 | ms |
| Servicio congelado, circuito cerrado (5 peticiones) | 502 | ≈ 5 s cada una |
| Circuito abierto | 503 + `Retry-After` | ms |
| Llamada de prueba con el servicio aún congelado | 502, el circuito se reabre | ≈ 5 s |
| Servicio de vuelta: llamada de prueba y siguientes | 200, el circuito se cierra | ms |

## Resultado obtenido (10 de diciembre de 2026)

13/13 comprobaciones OK (`evidencia_cf4.txt`):

| Fase | Respuesta | Tiempo medido |
|---|---|---|
| Normal | 200 | 177 ms |
| Servicio congelado, circuito cerrado (5 peticiones) | 502 | 4990 – 5145 ms |
| Circuito abierto (3 peticiones) | 503, `Retry-After: 10` | 25 – 51 ms |
| Llamada de prueba con el servicio aún congelado | 502, el circuito se reabre | 5011 ms |
| Siguiente petición | 503, `Retry-After: 10` | 23 ms |
| Servicio de vuelta: llamada de prueba y siguiente | 200, el circuito se cierra | 33 ms y 54 ms |

Con el circuito abierto, el usuario recibe la respuesta unas 200 veces más rápido: ≈ 25 ms frente a ≈ 5000 ms. Además, el servicio caído no recibe carga: `/admin/circuits` registra 4 peticiones rechazadas sin llamarlo y 2 aperturas. Los otros cinco circuitos siguieron cerrados durante toda la prueba, de modo que el fallo quedó aislado en el Election Service.

Transiciones registradas por el gateway:

```
closed → open        5 fallos seguidos (último: timeout)
open → half_open     pasó el tiempo de espera: llamada de prueba
half_open → open     la llamada de prueba falló (timeout)
open → half_open     pasó el tiempo de espera: llamada de prueba
half_open → closed   la llamada de prueba salió bien
```

Evidencia: `evidencia_cf4.txt` (corrida de las 09:34) y las capturas de `capturas/`:

| Captura | Contenido |
|---|---|
| `01a-typecheck-y-pruebas.png`, `01b-pruebas.png`, `01c-pruebas-cf4.png` | `npm run typecheck` sin errores y `npm test`: 47/47, incluidas las 12 pruebas de CF4 |
| `02-servicio-congelado-y-circuito-abierto.png` | Pasos 1 a 3: 5 peticiones de ≈ 5 s y luego 503 en 20–35 ms con el circuito abierto |
| `03-recuperacion-y-transiciones.png` | Pasos 4 a 6: llamada de prueba fallida, recuperación, transiciones y 13/13 OK |

Las capturas 02 y 03 son de una segunda corrida (09:57) sin reiniciar el gateway. Por eso los contadores de aperturas y rechazadas de `/admin/circuits` arrancan en 2 y 4, y no en 0: se acumulan desde que arrancó el gateway.
