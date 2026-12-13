## Equipo B · agora-worker (agente k3s)

- Equipo: Lenovo Z50-70, Ubuntu 22.04.5 LTS, kernel 6.8.0-138-generic
- CPU: Intel Core i7-4510U @ 2.00 GHz (máx. 3.1 GHz), 2 núcleos / 4 hilos
- RAM: 11Gi (swap 5,7Gi)
- Disco raíz: 93G en total, 84% usado
- Red: Wi-Fi `wlp2s0`, IP 192.168.100.67, banda 2.4 GHz (2412 MHz), 130 Mbit/s, señal 100 %
- k3s: k3s version v1.37.3+k3s1 (77c47460), servicio k3s-agent, subred de pods 10.42.1.0/24
- Fecha: 2026-12-13T12:07:41-05:00

```
$ lscpu | head -20
Architecture:                            x86_64
CPU op-mode(s):                          32-bit, 64-bit
Address sizes:                           39 bits physical, 48 bits virtual
Byte Order:                              Little Endian
CPU(s):                                  4
On-line CPU(s) list:                     0-3
Vendor ID:                               GenuineIntel
Model name:                              Intel(R) Core(TM) i7-4510U CPU @ 2.00GHz
CPU family:                              6
Model:                                   69
Thread(s) per core:                      2
Core(s) per socket:                      2
Socket(s):                               1
Stepping:                                1
CPU max MHz:                             3100,0000
CPU min MHz:                             800,0000
BogoMIPS:                                5187.98
Virtualization:                          VT-x
L1d cache:                               64 KiB (2 instances)

$ free -h
               total        used        free      shared  buff/cache   available
Mem:            11Gi       4,6Gi       1,0Gi       336Mi       6,0Gi       6,4Gi
Swap:          5,7Gi          0B       5,7Gi
```
