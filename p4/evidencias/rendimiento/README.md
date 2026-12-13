# Evidencias de rendimiento del P4 (R1 Load Balancer y R2 Cache-Aside)

Material para la presentación. El análisis completo está en la sección 4.2.4 del artefacto
(`p4/secciones/04_2_rendimiento.md`); los datos crudos de cada corrida, en `p4/perf/results/`.

## Entorno

Clúster k3s de **dos equipos por Wi-Fi** (misma red, 6–7 ms entre pods, 0 % de pérdida):

| Nodo | Equipo | Qué corre |
|---|---|---|
| `agora-control` (192.168.100.69) | Legion Y540, i7-9750H, 12 hilos, 15 GiB, Ubuntu 26.04 | Servidor k3s, bases, broker, caché, k6 y parte de las réplicas |
| `agora-worker` (192.168.100.67) | Lenovo Z50-70, i7-4510U, 4 hilos, 11 GiB, Ubuntu 22.04 | Agente k3s y el resto de las réplicas |

Detalle de cada equipo: `entorno/`. Dónde quedó cada pod en cada corrida: `E-ubicacion_pods.txt`.

## Archivos

| Archivo | Qué muestra |
|---|---|
| `graficas/r1_lb_lectura.png` | R1: req/s y p95 con 1, 2 y 3 réplicas (carga de lectura), con las dos líneas base |
| `graficas/r1_lb_voto.png` | R1: votos/s y p95 del voto con 1, 2 y 3 réplicas |
| `graficas/r1_lb_escalabilidad.png` | R1: capacidad relativa a 1 réplica frente al escalado ideal y a la meta ×1,3 |
| `graficas/r1_lb_cpu.png` | R1: CPU por componente; muestra que la base sube con las réplicas |
| `graficas/r2_cache.png` | R2: req/s, p95 y CPU de `agr-elections-db` con la caché apagada y encendida |
| `graficas/nodos_cpu_ram.png` | CPU (%) y RAM de **los dos nodos** durante todas las pruebas, con cada corrida marcada |
| `E-R1_endpoints.txt` | Service headless: una IP por pod del gateway, `nslookup` desde el proxy y upstream `least_conn` |
| `E-R1_reparto_3_replicas.txt` | Peticiones que atendió cada réplica (y en qué nodo) en las 3 corridas con 3 réplicas |
| `E-R1_reparto_2_replicas.txt` | Lo mismo con 2 réplicas |
| `E-R1_replica_nueva.txt` | Réplica agregada durante la carga: primera petición 5 s después de quedar lista |
| `E-R2_contadores_cache.txt` | HIT y MISS de Redis antes y después de cada corrida de R2 |
| `RESUMEN_pruebas.md` | Todas las tablas (promedios, variación entre repeticiones, capacidad) de `make_charts.py` |
| `RESUMEN_nodos.md` | CPU y RAM de cada nodo en cada corrida |

## Cifras clave

**R1 · Load Balancer** (carga de lectura; 3 corridas por configuración)

| | req/s con 500 usuarios | p95 con 500 usuarios | Capacidad (< 1 % error) |
|---|---:|---:|---:|
| 1 réplica, election en agora-worker | 276 | 2,69 s | 276 req/s |
| 1 réplica, election en agora-control | 705 | 0,54 s | 780 req/s |
| 2 réplicas | 754 | 0,61 s | 754 req/s |
| 3 réplicas | **794** | **0,46 s** | 794 req/s (967 req/s con 1000 usuarios y 1,2 % de error) |

- Reparto con 3 réplicas: 35 % / 28 % / 37 % (meta 23–43 %); la réplica del nodo lento recibe menos (`least_conn`).
- Réplica nueva: primera petición a los **5 s** (meta < 15 s), 0 errores.
- Hasta 500 usuarios: 0 % a 0,1 % de error en todas las configuraciones.
- Carga de voto: ~96–117 votos/s en todas las configuraciones; el límite es `agr-auth-lo` (BCrypt), que R1 no replica.

**R2 · Cache-Aside** (3 réplicas, carga de lectura; 3 corridas por estado)

| | Caché apagada | Caché encendida |
|---|---:|---:|
| req/s con 500 usuarios | 576 | **844** (×1,47) |
| p95 con 500 usuarios | 1,33 s | **0,37 s** (−72 %) |
| CPU de `agr-elections-db` | 655 m | **23 m** (−96 %) |
| Tasa de HIT | — | **99,7 %** (343 979 HIT, 1009 MISS) |

## Orden sugerido para las diapositivas

1. **Entorno:** los dos equipos y qué corre en cada uno (tabla de arriba + `nodos_cpu_ram.png`).
2. **R1, el patrón funciona:** `E-R1_endpoints.txt` (una IP por pod) y el reparto 35/28/37 % de `E-R1_reparto_3_replicas.txt`.
3. **R1, capacidad y latencia:** `r1_lb_lectura.png`. Mensaje: p95 de 2,7 s a 0,46 s; ×2,88 frente a la línea base
   que eligió Kubernetes.
4. **R1, el hallazgo honesto:** la línea base depende del nodo (276 vs 780 req/s) y la capacidad se estanca porque
   `agora-control` hace casi todo (85 % de CPU) y `agora-worker` tiene 4 hilos: `r1_lb_escalabilidad.png` y
   `r1_lb_cpu.png`. Con nodos iguales y k6 aparte, las réplicas sumarían capacidad.
5. **R1, escritura:** `r1_lb_voto.png`. El límite es `agr-auth-lo` (BCrypt), como en el P3.
6. **R2, Cache-Aside:** `r2_cache.png`. HIT 99,7 %, p95 −72 %, CPU de la base −96 %.
7. **Conclusión:** R2 cumple todas sus medidas; R1 cumple el reparto, la réplica nueva y la meta de capacidad frente a
   la línea base por defecto, y queda limitado por el hardware de prueba frente a la línea base estricta.

## Cómo se repite

```bash
export BASE_URL="https://192.168.100.69/api,https://192.168.100.67/api"
p4/perf/run-all.sh                      # línea base, R1 y R2, dos repeticiones (~1 h)
.venv/bin/python p4/perf/make_charts.py # gráficas y RESUMEN.md
.venv/bin/python p4/perf/chart_nodos.py # CPU y RAM de los nodos (datos de p4/perf/nodos.sh)
```
