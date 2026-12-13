## Equipo A · agora-control (servidor k3s, bases de datos, k6)

- Equipo: Legion Y540-15IRH (81SX), Ubuntu 26.04.1 LTS, kernel 7.0.0-48-generic
- CPU: Intel(R) Core(TM) i7-9750HF CPU @ 2.60GHz, 12 hilos
- RAM: 15Gi
- Disco raíz: 196G en total, 29% usado
- Red: Wi-Fi `wlp7s0`, IP 192.168.100.69, banda 5 GHz (5240 MHz), señal -36 dBm, ahorro de energía apagado
- k3s: k3s version v1.37.3+k3s1 (77c47460), servicio k3s (server), perfil AppArmor de p4/perf/k3s-apparmor-fix.sh
- k6: grafana/k6:0.54.0 en Docker, en este equipo (no hay un tercer equipo)
- Fecha: 2026-12-13T12:40:09-05:00

```
$ kubectl get nodes -o wide
NAME            STATUS   ROLES           AGE   VERSION        INTERNAL-IP      EXTERNAL-IP   OS-IMAGE             KERNEL-VERSION              CONTAINER-RUNTIME
agora-control   Ready    control-plane   40m   v1.37.3+k3s1   192.168.100.69   <none>        Ubuntu 26.04.1 LTS   7.0.0-48-generic (amd64)    containerd://2.3.7-k3s1
agora-worker    Ready    <none>          34m   v1.37.3+k3s1   192.168.100.67   <none>        Ubuntu 22.04.5 LTS   6.8.0-138-generic (amd64)   containerd://2.3.7-k3s1

$ lscpu | head -20
Architecture:                            x86_64
CPU op-mode(s):                          32-bit, 64-bit
Address sizes:                           39 bits physical, 48 bits virtual
Byte Order:                              Little Endian
CPU(s):                                  12
On-line CPU(s) list:                     0-11
Vendor ID:                               GenuineIntel
Model name:                              Intel(R) Core(TM) i7-9750HF CPU @ 2.60GHz
CPU family:                              6
Model:                                   158
Thread(s) per core:                      2
Core(s) per socket:                      6
Socket(s):                               1
Stepping:                                13
CPU(s) scaling MHz:                      90%
CPU max MHz:                             4500.0000
CPU min MHz:                             800.0000
BogoMIPS:                                5199.98
Flags:                                   fpu vme de pse tsc msr pae mce cx8 apic sep mtrr pge mca cmov pat pse36 clflush dts acpi mmx fxsr sse sse2 ss ht tm pbe syscall nx pdpe1gb rdtscp lm constant_tsc art arch_perfmon pebs bts rep_good nopl xtopology nonstop_tsc cpuid aperfmperf pni pclmulqdq dtes64 monitor ds_cpl vmx est tm2 ssse3 sdbg fma cx16 xtpr pdcm pcid sse4_1 sse4_2 x2apic movbe popcnt tsc_deadline_timer aes xsave avx f16c rdrand lahf_lm abm 3dnowprefetch cpuid_fault epb ssbd ibrs ibpb stibp ibrs_enhanced tpr_shadow flexpriority ept vpid ept_ad fsgsbase tsc_adjust bmi1 avx2 smep bmi2 erms invpcid mpx rdseed adx smap clflushopt intel_pt xsaveopt xsavec xgetbv1 xsaves dtherm ida arat pln pts hwp hwp_notify hwp_act_window hwp_epp vnmi md_clear flush_l1d arch_capabilities
Virtualization:                          VT-x

$ free -h
               total        used        free      shared  buff/cache   available
Mem:            15Gi       6.7Gi       786Mi       237Mi       8.1Gi       8.3Gi
Swap:          4.0Gi       480Ki       4.0Gi
```
