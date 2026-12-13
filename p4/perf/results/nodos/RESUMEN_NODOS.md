# CPU y RAM de cada nodo por corrida

Fuente: `results/nodos/nodos.csv` (`p4/perf/nodos.sh`, `kubectl top nodes` cada 5 s). Pods = pods de AGORA en el nodo durante la corrida.

| Corrida | Nodo | CPU prom. (núcleos) | CPU máx. (núcleos) | CPU máx. (% del nodo) | RAM prom. (GiB) | Pods |
|---|---|---:|---:|---:|---:|---:|
| base_lectura-1x-run1 | agora-control | 1.82 | 2.44 | 20 % | 7.1 | 16 |
| base_lectura-1x-run1 | agora-worker | 1.12 | 2.41 | 60 % | 6.4 | 8 |
| base_voto-1x-run1 | agora-control | 2.47 | 6.87 | 57 % | 6.8 | 16 |
| base_voto-1x-run1 | agora-worker | 1.47 | 3.96 | 98 % | 6.4 | 8 |
| base_lectura-1x-run2 | agora-control | 1.86 | 3.03 | 25 % | 7.1 | 16 |
| base_lectura-1x-run2 | agora-worker | 0.94 | 1.83 | 45 % | 6.4 | 8 |
| base_voto-1x-run2 | agora-control | 2.42 | 5.74 | 47 % | 6.8 | 16 |
| base_voto-1x-run2 | agora-worker | 1.52 | 3.93 | 98 % | 6.4 | 8 |
| lb_lectura-2x-run1 | agora-control | 3.14 | 5.98 | 49 % | 7.3 | 17 |
| lb_lectura-2x-run1 | agora-worker | 0.90 | 1.96 | 48 % | 6.5 | 9 |
| lb_voto-2x-run1 | agora-control | 2.31 | 7.66 | 63 % | 7.0 | 17 |
| lb_voto-2x-run1 | agora-worker | 1.54 | 3.97 | 99 % | 6.5 | 9 |
| lb_lectura-2x-run2 | agora-control | 3.29 | 6.72 | 56 % | 7.4 | 17 |
| lb_lectura-2x-run2 | agora-worker | 0.96 | 1.98 | 49 % | 6.5 | 9 |
| lb_voto-2x-run2 | agora-control | 2.33 | 5.80 | 48 % | 7.0 | 17 |
| lb_voto-2x-run2 | agora-worker | 1.53 | 3.95 | 98 % | 6.5 | 9 |
| lb_lectura-3x-run1 | agora-control | 4.24 | 10.21 | 85 % | 7.7 | 19 |
| lb_lectura-3x-run1 | agora-worker | 0.87 | 1.91 | 47 % | 6.6 | 9 |
| lb_voto-3x-run1 | agora-control | 4.19 | 10.86 | 90 % | 7.5 | 19 |
| lb_voto-3x-run1 | agora-worker | 1.40 | 3.86 | 96 % | 6.5 | 9 |
| lb_lectura-3x-run2 | agora-control | 5.60 | 10.24 | 85 % | 7.8 | 19 |
| lb_lectura-3x-run2 | agora-worker | 0.87 | 1.77 | 44 % | 6.6 | 9 |
| lb_voto-3x-run2 | agora-control | 2.83 | 7.30 | 60 % | 7.4 | 19 |
| lb_voto-3x-run2 | agora-worker | 1.32 | 3.97 | 99 % | 6.6 | 9 |
| cache_lectura-off-run1 | agora-control | 5.27 | 11.43 | 95 % | 7.8 | 19 |
| cache_lectura-off-run1 | agora-worker | 0.87 | 1.67 | 41 % | 6.6 | 9 |
| cache_lectura-off-run2 | agora-control | 5.17 | 10.87 | 90 % | 7.9 | 19 |
| cache_lectura-off-run2 | agora-worker | 0.79 | 1.73 | 43 % | 6.6 | 9 |
| cache_lectura-on-run1 | agora-control | 3.32 | 8.99 | 74 % | 7.8 | 19 |
| cache_lectura-on-run1 | agora-worker | 0.66 | 1.69 | 42 % | 6.6 | 9 |
| cache_lectura-on-run2 | agora-control | 3.86 | 7.00 | 58 % | 7.9 | 19 |
| cache_lectura-on-run2 | agora-worker | 0.72 | 1.70 | 42 % | 6.6 | 9 |
| base_lectura-1xc-run1 | agora-control | 3.55 | 6.27 | 52 % | 7.7 | 17 |
| base_lectura-1xc-run1 | agora-worker | 0.26 | 0.39 | 9 % | 6.4 | 7 |
| lb_lectura-2x-run3 | agora-control | 3.22 | 6.31 | 52 % | 7.8 | 17 |
| lb_lectura-2x-run3 | agora-worker | 1.01 | 2.71 | 67 % | 6.6 | 9 |
| lb_lectura-3x-run3 | agora-control | 4.05 | 9.73 | 81 % | 8.1 | 19 |
| lb_lectura-3x-run3 | agora-worker | 0.70 | 1.41 | 35 % | 6.6 | 9 |
| cache_lectura-off-run3 | agora-control | 4.75 | 9.86 | 82 % | 8.1 | 19 |
| cache_lectura-off-run3 | agora-worker | 0.86 | 1.71 | 42 % | 6.6 | 9 |
| cache_lectura-on-run3 | agora-control | 2.76 | 6.24 | 51 % | 7.8 | 18 |
| cache_lectura-on-run3 | agora-worker | 0.81 | 1.80 | 45 % | 6.8 | 10 |
| base_lectura-1xc-run2 | agora-control | 3.59 | 6.52 | 54 % | 7.7 | 17 |
| base_lectura-1xc-run2 | agora-worker | 0.26 | 0.52 | 13 % | 6.4 | 7 |
