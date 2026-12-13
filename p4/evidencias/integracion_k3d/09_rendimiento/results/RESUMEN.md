# Resultados de las pruebas de rendimiento del P4

Generado por `p4/perf/make_charts.py` en la prueba de k3d (validación, no la medición oficial). Movido aquí desde `p4/perf/results/`.

## Línea base y Rendimiento 1 · Load Balancer · carga de lectura

| réplicas | VUs | req/s | p50 ms | p95 ms | p99 ms | error % | repeticiones | variación req/s % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 50 | 98.4 | 13.7 | 81.7 | 138.0 | 0.00 | 1 | 0.0 |
| 1 | 200 | 352.3 | 64.8 | 186.1 | 429.9 | 0.00 | 1 | 0.0 |
| 1 | 500 | 722.1 | 189.6 | 486.2 | 1052.4 | 0.00 | 1 | 0.0 |
| 2 | 50 | 100.0 | 16.0 | 55.7 | 99.8 | 0.00 | 1 | 0.0 |
| 2 | 200 | 198.6 | 409.5 | 1453.0 | 1817.6 | 0.00 | 1 | 0.0 |
| 2 | 500 | 474.5 | 454.6 | 1569.0 | 2263.9 | 0.00 | 1 | 0.0 |
| 3 | 50 | 96.1 | 22.0 | 79.0 | 150.1 | 0.00 | 1 | 0.0 |
| 3 | 200 | 344.8 | 63.8 | 235.0 | 347.6 | 0.00 | 1 | 0.0 |
| 3 | 500 | 651.6 | 251.3 | 552.6 | 1312.3 | 0.00 | 1 | 0.0 |

Capacidad máxima (req/s exitosas en un nivel con < 1 % de error): 1 réplica(s) = 722 req/s (×1.00), 2 réplica(s) = 474 req/s (×0.66), 3 réplica(s) = 652 req/s (×0.90)

Corridas: `20261213T011743_base_lectura-1x-run1`, `20261213T012131_lb_lectura-2x-run1`, `20261213T012517_lb_lectura-3x-run1`

## Línea base y Rendimiento 1 · Load Balancer · carga de login y voto

| réplicas | VUs | req/s | p50 ms | p95 ms | p99 ms | error % | repeticiones | variación req/s % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10 | 18.0 | 62.3 | 112.5 | 135.4 | 0.00 | 1 | 0.0 |
| 1 | 25 | 45.0 | 68.3 | 131.4 | 186.7 | 0.00 | 1 | 0.0 |
| 1 | 50 | 72.1 | 87.8 | 1097.6 | 1771.4 | 0.00 | 1 | 0.0 |
| 2 | 10 | 16.0 | 106.1 | 464.3 | 593.4 | 0.00 | 1 | 0.0 |
| 2 | 25 | 40.0 | 114.7 | 332.3 | 413.1 | 0.00 | 1 | 0.0 |
| 2 | 50 | 80.0 | 106.9 | 397.9 | 645.1 | 0.00 | 1 | 0.0 |
| 3 | 10 | 17.0 | 84.7 | 280.4 | 295.1 | 0.00 | 1 | 0.0 |
| 3 | 25 | 40.0 | 108.6 | 342.8 | 404.9 | 0.00 | 1 | 0.0 |
| 3 | 50 | 80.0 | 113.0 | 370.1 | 662.4 | 0.00 | 1 | 0.0 |

Capacidad máxima (req/s exitosas en un nivel con < 1 % de error): 1 réplica(s) = 72 req/s (×1.00), 2 réplica(s) = 80 req/s (×1.11), 3 réplica(s) = 80 req/s (×1.11)

Corridas: `20261213T011926_base_voto-1x-run1`, `20261213T012318_lb_voto-2x-run1`, `20261213T012704_lb_voto-3x-run1`

### Reparto por réplica con 2 réplicas (lectura, `20261213T012131_lb_lectura-2x-run1`)

```text
AGORA · Prototipo 4 · RD1 · Reparto de peticiones entre las réplicas de agr-gateway-or
Fecha: 2026-12-13 01:23:07 -0500 · Ventana del log: since=99s · Réplicas listas del gateway: 2
Upstream agr_gateway: least_conn sobre agr-gateway-or-headless.agora.svc.cluster.local:8080

Peticiones al gateway: 15463 · errores 5xx: 0 (0.00 %) · réplicas que recibieron tráfico: 2 · ideal: 50.0 %

Réplica (pod)                     Nodo           IP              Peticiones        %  urt medio    5xx  Primera petición          Lista desde
agr-gateway-or-6b45d8c676-kqjqh    k3d-agora-p4-server-0 10.42.1.48            7469    48.3%    490.0 ms      0  13/Dec/2026:06:21:32 +0000 2026-12-13T06:21:05Z
agr-gateway-or-6b45d8c676-hqvqd    k3d-agora-p4-agent-0 10.42.0.91            7994    51.7%    486.5 ms      0  13/Dec/2026:06:21:31 +0000 2026-12-13T06:05:12Z

Reparto dentro de cada réplica del proxy (cada una balancea con su propia cuenta de conexiones):
  agr-proxy-rp-66db89bd89-klkhr:  agr-gateway-or-6b45d8c676-kqjqh 3861 (50.1 %)  agr-gateway-or-6b45d8c676-hqvqd 3853 (49.9 %)
  agr-proxy-rp-66db89bd89-k9kns:  agr-gateway-or-6b45d8c676-kqjqh 3608 (46.6 %)  agr-gateway-or-6b45d8c676-hqvqd 4141 (53.4 %)

Rango aceptado por réplica: 40.0 % – 60.0 %  ->  CUMPLE
```

### Reparto por réplica con 3 réplicas (lectura, `20261213T012517_lb_lectura-3x-run1`)

```text
AGORA · Prototipo 4 · RD1 · Reparto de peticiones entre las réplicas de agr-gateway-or
Fecha: 2026-12-13 01:26:53 -0500 · Ventana del log: since=99s · Réplicas listas del gateway: 3
Upstream agr_gateway: least_conn sobre agr-gateway-or-headless.agora.svc.cluster.local:8080

Peticiones al gateway: 21851 · errores 5xx: 0 (0.00 %) · réplicas que recibieron tráfico: 3 · ideal: 33.3 %

Réplica (pod)                     Nodo           IP              Peticiones        %  urt medio    5xx  Primera petición          Lista desde
agr-gateway-or-6b45d8c676-kqjqh    k3d-agora-p4-server-0 10.42.1.48            7127    32.6%    203.8 ms      0  13/Dec/2026:06:25:19 +0000 2026-12-13T06:21:05Z
agr-gateway-or-6b45d8c676-czp85    k3d-agora-p4-agent-0 10.42.0.117           7370    33.7%    196.7 ms      0  13/Dec/2026:06:25:19 +0000 2026-12-13T06:24:56Z
agr-gateway-or-6b45d8c676-hqvqd    k3d-agora-p4-agent-0 10.42.0.91            7354    33.7%    196.8 ms      0  13/Dec/2026:06:25:19 +0000 2026-12-13T06:05:12Z

Reparto dentro de cada réplica del proxy (cada una balancea con su propia cuenta de conexiones):
  agr-proxy-rp-66db89bd89-klkhr:  agr-gateway-or-6b45d8c676-kqjqh 3536 (32.7 %)  agr-gateway-or-6b45d8c676-czp85 3628 (33.5 %)  agr-gateway-or-6b45d8c676-hqvqd 3657 (33.8 %)
  agr-proxy-rp-66db89bd89-k9kns:  agr-gateway-or-6b45d8c676-kqjqh 3591 (32.6 %)  agr-gateway-or-6b45d8c676-czp85 3742 (33.9 %)  agr-gateway-or-6b45d8c676-hqvqd 3697 (33.5 %)

Rango aceptado por réplica: 23.3 % – 43.3 %  ->  CUMPLE
```

## Rendimiento 2 · Cache-Aside (3 réplicas, carga de lectura)

| caché | VUs | req/s | p50 ms | p95 ms | p99 ms | error % | repeticiones | variación req/s % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| off | 50 | 96.1 | 18.5 | 120.6 | 177.4 | 0.00 | 1 | 0.0 |
| off | 200 | 354.2 | 53.5 | 211.5 | 441.0 | 0.00 | 1 | 0.0 |
| off | 500 | 674.1 | 227.3 | 520.5 | 1296.5 | 0.00 | 1 | 0.0 |
| on | 50 | 100.0 | 9.9 | 56.6 | 216.4 | 0.00 | 1 | 0.0 |
| on | 200 | 364.1 | 46.5 | 154.0 | 306.2 | 0.00 | 1 | 0.0 |
| on | 500 | 909.2 | 43.9 | 183.6 | 684.5 | 0.00 | 1 | 0.0 |

Capacidad máxima: caché off = 674 req/s, caché on = 909 req/s (×1.35 con la caché)

- Caché off: 0 HIT y 0 MISS en agr-cache-db → tasa de HIT 0.0 %.
- Caché on: 27403 HIT y 64 MISS en agr-cache-db → tasa de HIT 99.8 %.
- CPU promedio de agr-elections-db: caché off = 273 m, caché on = 13 m

Corridas: `20261213T012909_cache_lectura-off-run1`, `20261213T013124_cache_lectura-on-run1`

