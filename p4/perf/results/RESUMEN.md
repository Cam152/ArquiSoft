# Resultados de las pruebas de rendimiento del P4

Generado por `p4/perf/make_charts.py` a partir de `p4/perf/results/`. No se edita a mano.

## Línea base y Rendimiento 1 · Load Balancer · carga de lectura

| réplicas | VUs | req/s | p50 ms | p95 ms | p99 ms | error % | repeticiones | variación req/s % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 50 | 74.7 | 75.2 | 817.4 | 1323.8 | 0.02 | 2 | 3.2 |
| 1 | 200 | 245.9 | 192.2 | 1144.1 | 1885.7 | 0.00 | 2 | 13.5 |
| 1 | 500 | 276.3 | 1306.4 | 2689.1 | 3597.5 | 0.10 | 2 | 0.2 |
| 1 | 1000 | 516.3 | 1417.9 | 4366.5 | 5618.1 | 34.92 | 2 | 68.3 |
| 1 | 1500 | 426.4 | 4110.7 | 5041.4 | 5728.3 | 36.88 | 2 | 4.6 |
| 2 | 50 | 92.4 | 24.1 | 196.2 | 487.5 | 0.00 | 3 | 6.5 |
| 2 | 200 | 336.8 | 35.5 | 406.6 | 1674.2 | 0.03 | 3 | 14.8 |
| 2 | 500 | 754.1 | 86.0 | 606.5 | 1709.8 | 0.01 | 3 | 16.6 |
| 2 | 1000 | 908.7 | 227.0 | 3636.2 | 5173.5 | 16.63 | 3 | 12.5 |
| 2 | 1500 | 1263.6 | 416.3 | 3585.7 | 5542.5 | 33.32 | 3 | 77.8 |
| 3 | 50 | 91.8 | 24.7 | 208.3 | 704.8 | 0.40 | 3 | 5.4 |
| 3 | 200 | 355.2 | 32.9 | 222.5 | 626.5 | 0.00 | 3 | 9.8 |
| 3 | 500 | 794.2 | 76.4 | 455.8 | 1053.1 | 0.00 | 3 | 11.8 |
| 3 | 1000 | 978.5 | 355.9 | 1764.1 | 4602.2 | 1.21 | 3 | 24.3 |
| 3 | 1500 | 942.1 | 883.3 | 4440.6 | 5685.5 | 6.01 | 3 | 24.4 |

Capacidad máxima (req/s exitosas en un nivel con < 1 % de error): 1 réplica(s) = 276 req/s (×1.00), 2 réplica(s) = 754 req/s (×2.73), 3 réplica(s) = 794 req/s (×2.88)

**Repetir (diferencia > 10 %, PLAN_P4 §6):** 1 réplica(s), 200 VUs: las repeticiones difieren 14 % en req/s; 1 réplica(s), 1000 VUs: las repeticiones difieren 68 % en req/s; 2 réplica(s), 200 VUs: las repeticiones difieren 15 % en req/s; 2 réplica(s), 500 VUs: las repeticiones difieren 17 % en req/s; 2 réplica(s), 1000 VUs: las repeticiones difieren 12 % en req/s; 2 réplica(s), 1500 VUs: las repeticiones difieren 78 % en req/s; 3 réplica(s), 500 VUs: las repeticiones difieren 12 % en req/s; 3 réplica(s), 1000 VUs: las repeticiones difieren 24 % en req/s; 3 réplica(s), 1500 VUs: las repeticiones difieren 24 % en req/s

Corridas: `20261213T124150_base_lectura-1x-run1`, `20261213T125007_base_lectura-1x-run2`, `20261213T125840_lb_lectura-2x-run1`, `20261213T130654_lb_lectura-2x-run2`, `20261213T135606_lb_lectura-2x-run3`, `20261213T131526_lb_lectura-3x-run1`, `20261213T132347_lb_lectura-3x-run2`, `20261213T140038_lb_lectura-3x-run3`

## Línea base y Rendimiento 1 · Load Balancer · carga de login y voto

| réplicas | VUs | req/s | p50 ms | p95 ms | p99 ms | error % | repeticiones | variación req/s % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10 | 16.1 | 100.8 | 325.9 | 605.6 | 0.00 | 2 | 3.3 |
| 1 | 25 | 41.1 | 88.1 | 253.1 | 605.6 | 0.00 | 2 | 1.9 |
| 1 | 50 | 78.6 | 81.4 | 436.5 | 1030.9 | 0.02 | 2 | 4.1 |
| 1 | 100 | 138.7 | 97.0 | 923.1 | 1415.1 | 0.00 | 2 | 7.8 |
| 1 | 200 | 191.7 | 194.0 | 2741.1 | 3958.5 | 0.34 | 2 | 5.0 |
| 2 | 10 | 16.0 | 107.3 | 393.0 | 656.6 | 0.00 | 2 | 3.3 |
| 2 | 25 | 40.5 | 85.8 | 301.3 | 1053.6 | 0.00 | 2 | 0.7 |
| 2 | 50 | 76.0 | 88.4 | 595.3 | 1171.9 | 0.00 | 2 | 10.9 |
| 2 | 100 | 140.5 | 93.2 | 929.4 | 1486.6 | 0.00 | 2 | 17.2 |
| 2 | 200 | 234.3 | 100.9 | 2484.9 | 3411.4 | 0.12 | 2 | 11.6 |
| 3 | 10 | 16.2 | 103.6 | 324.1 | 588.9 | 0.00 | 2 | 1.2 |
| 3 | 25 | 39.9 | 95.1 | 371.4 | 652.6 | 0.00 | 2 | 7.7 |
| 3 | 50 | 84.0 | 80.5 | 270.8 | 530.2 | 0.02 | 2 | 4.9 |
| 3 | 100 | 130.8 | 104.2 | 953.6 | 1441.4 | 0.00 | 2 | 0.2 |
| 3 | 200 | 192.6 | 184.1 | 2555.7 | 3558.6 | 0.16 | 2 | 7.7 |

Capacidad máxima (req/s exitosas en un nivel con < 1 % de error): 1 réplica(s) = 191 req/s (×1.00), 2 réplica(s) = 234 req/s (×1.23), 3 réplica(s) = 192 req/s (×1.01)

**Repetir (diferencia > 10 %, PLAN_P4 §6):** 2 réplica(s), 50 VUs: las repeticiones difieren 11 % en req/s; 2 réplica(s), 100 VUs: las repeticiones difieren 17 % en req/s; 2 réplica(s), 200 VUs: las repeticiones difieren 12 % en req/s

Corridas: `20261213T124600_base_voto-1x-run1`, `20261213T125417_base_voto-1x-run2`, `20261213T130249_lb_voto-2x-run1`, `20261213T131103_lb_voto-2x-run2`, `20261213T131937_lb_voto-3x-run1`, `20261213T132806_lb_voto-3x-run2`

## Línea base con agr-election-lo fijo en agora-control · carga de lectura

En las corridas de 1 réplica de la tabla anterior Kubernetes puso el pod de agr-election-lo en agora-worker (4 hilos). Estas corridas repiten la línea base con el pod fijo en agora-control (12 hilos, nodeSelector) para comparar el Load Balancer contra el mejor caso de 1 réplica.

| réplicas | VUs | req/s | p50 ms | p95 ms | p99 ms | error % | repeticiones | variación req/s % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 (agora-control) | 50 | 93.0 | 22.7 | 171.8 | 351.9 | 0.00 | 2 | 0.9 |
| 1 (agora-control) | 200 | 341.1 | 77.3 | 260.5 | 428.6 | 0.00 | 2 | 5.2 |
| 1 (agora-control) | 500 | 704.9 | 185.6 | 543.2 | 965.4 | 0.00 | 2 | 4.9 |
| 1 (agora-control) | 1000 | 779.5 | 754.9 | 1533.4 | 2557.5 | 0.00 | 2 | 2.6 |
| 1 (agora-control) | 1500 | 760.0 | 1374.7 | 4288.3 | 6618.2 | 2.92 | 2 | 9.5 |

Capacidad máxima con 1 réplica en agora-control = 780 req/s. Frente a ella: 1 réplica(s) = 276 req/s (×0.35), 2 réplica(s) = 754 req/s (×0.97), 3 réplica(s) = 794 req/s (×1.02)

Corridas: `20261213T135139_base_lectura-1xc-run1`, `20261213T142211_base_lectura-1xc-run2`

### Reparto por réplica con 2 réplicas (lectura, `20261213T135606_lb_lectura-2x-run3`)

```text
AGORA · Prototipo 4 · RD1 · Reparto de peticiones entre las réplicas de agr-gateway-or
Fecha: 2026-12-13 13:59:51 -0500 · Ventana del log: since=258s · Réplicas listas del gateway: 2
Upstream agr_gateway: least_conn sobre agr-gateway-or-headless.agora.svc.cluster.local:8080

Peticiones al gateway: 53050 · errores 5xx: 4847 (9.14 %) · réplicas que recibieron tráfico: 2 · ideal: 50.0 %

Réplica (pod)                     Nodo           IP              Peticiones        %  urt medio    5xx  Primera petición          Lista desde
agr-gateway-or-79656f9cc9-tvvgc    agora-control  10.42.0.26           37766    71.2%    476.9 ms    345  13/Dec/2026:18:58:36 +0000 2026-12-13T17:34:32Z
agr-gateway-or-79656f9cc9-lq7z5    agora-worker   10.42.1.41           15284    28.8%   1674.4 ms   4502  13/Dec/2026:18:58:36 +0000 2026-12-13T18:55:20Z

Reparto dentro de cada réplica del proxy (cada una balancea con su propia cuenta de conexiones):
  agr-proxy-rp-5cc48964c5-zf4n7:  agr-gateway-or-79656f9cc9-tvvgc 24300 (73.1 %)  agr-gateway-or-79656f9cc9-lq7z5 8964 (26.9 %)
  agr-proxy-rp-5cc48964c5-dwc97:  agr-gateway-or-79656f9cc9-tvvgc 13466 (68.1 %)  agr-gateway-or-79656f9cc9-lq7z5 6320 (31.9 %)

Rango aceptado por réplica: 40.0 % – 60.0 %  ->  NO CUMPLE
```

### Reparto por réplica con 3 réplicas (lectura, `20261213T140038_lb_lectura-3x-run3`)

```text
AGORA · Prototipo 4 · RD1 · Reparto de peticiones entre las réplicas de agr-gateway-or
Fecha: 2026-12-13 14:04:16 -0500 · Ventana del log: since=252s · Réplicas listas del gateway: 3
Upstream agr_gateway: least_conn sobre agr-gateway-or-headless.agora.svc.cluster.local:8080

Peticiones al gateway: 38352 · errores 5xx: 1292 (3.37 %) · réplicas que recibieron tráfico: 3 · ideal: 33.3 %

Réplica (pod)                     Nodo           IP              Peticiones        %  urt medio    5xx  Primera petición          Lista desde
agr-gateway-or-79656f9cc9-tvvgc    agora-control  10.42.0.26           16678    43.5%    410.1 ms     79  13/Dec/2026:19:04:06 +0000 2026-12-13T17:34:32Z
agr-gateway-or-79656f9cc9-lq7z5    agora-worker   10.42.1.41            4283    11.2%   1412.0 ms   1117  13/Dec/2026:19:04:06 +0000 2026-12-13T18:55:20Z
agr-gateway-or-79656f9cc9-4zvzz    agora-control  10.42.0.52           17391    45.3%    446.2 ms     96  13/Dec/2026:19:04:06 +0000 2026-12-13T18:59:57Z

Reparto dentro de cada réplica del proxy (cada una balancea con su propia cuenta de conexiones):
  agr-proxy-rp-5cc48964c5-zf4n7:  agr-gateway-or-79656f9cc9-tvvgc 16635 (45.4 %)  agr-gateway-or-79656f9cc9-lq7z5 3772 (10.3 %)  agr-gateway-or-79656f9cc9-4zvzz 16266 (44.4 %)
  agr-proxy-rp-5cc48964c5-dwc97:  agr-gateway-or-79656f9cc9-tvvgc 43 (2.6 %)  agr-gateway-or-79656f9cc9-lq7z5 511 (30.4 %)  agr-gateway-or-79656f9cc9-4zvzz 1125 (67.0 %)

Rango aceptado por réplica: 23.3 % – 43.3 %  ->  NO CUMPLE
```

## Rendimiento 2 · Cache-Aside (3 réplicas, carga de lectura)

| caché | VUs | req/s | p50 ms | p95 ms | p99 ms | error % | repeticiones | variación req/s % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| off | 50 | 92.4 | 22.4 | 191.6 | 464.9 | 0.40 | 3 | 3.5 |
| off | 200 | 339.7 | 45.9 | 304.3 | 970.0 | 0.23 | 3 | 14.4 |
| off | 500 | 575.9 | 256.5 | 1330.3 | 2212.3 | 0.04 | 3 | 52.5 |
| off | 1000 | 951.0 | 306.6 | 2235.3 | 4203.4 | 2.41 | 3 | 23.9 |
| off | 1500 | 993.2 | 767.5 | 3422.0 | 6248.0 | 6.33 | 3 | 17.5 |
| on | 50 | 93.5 | 20.1 | 221.8 | 433.4 | 0.06 | 3 | 8.0 |
| on | 200 | 360.6 | 24.8 | 178.3 | 1149.8 | 0.01 | 3 | 9.5 |
| on | 500 | 843.5 | 37.0 | 366.8 | 824.7 | 0.00 | 3 | 5.6 |
| on | 1000 | 1330.6 | 36.4 | 1361.3 | 3855.4 | 3.40 | 3 | 8.8 |
| on | 1500 | 1849.7 | 52.1 | 1539.6 | 5338.5 | 32.03 | 3 | 37.8 |

Capacidad máxima: caché off = 576 req/s, caché on = 844 req/s (×1.47 con la caché)

- Caché off: 0 HIT y 0 MISS en agr-cache-db → tasa de HIT 0.0 %.
- Caché on: 343979 HIT y 1009 MISS en agr-cache-db → tasa de HIT 99.7 %.
- CPU promedio de agr-elections-db: caché off = 655 m, caché on = 23 m

Corridas: `20261213T133233_cache_lectura-off-run1`, `20261213T133642_cache_lectura-off-run2`, `20261213T140447_cache_lectura-off-run3`, `20261213T134126_cache_lectura-on-run1`, `20261213T134535_cache_lectura-on-run2`, `20261213T140932_cache_lectura-on-run3`

