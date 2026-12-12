# P4 · Seguridad del borde en k3s (S1, S2 y S4)

Responsable: Cristian. S3 y S5 en k3s: Camilo (`p4/seguridad/s3/` y `p4/seguridad/s5/`).

El enunciado pide que los escenarios de seguridad del P3 se sigan cumpliendo en el clúster. Esta carpeta tiene lo
necesario para desplegar el borde de AGORA en k3s y comprobarlo desde fuera, como lo haría un cliente.

| Archivo | Para qué |
|---|---|
| `crear-secret-tls.sh` | Crea el Secret `agr-proxy-tls` (tipo `kubernetes.io/tls`) con el certificado de desarrollo. No se versiona. |
| `verificar-borde-k8s.sh` | Pruebas de S1, S2 y S4 contra el clúster (TLS, encabezados, Services expuestos, IP real, fuerza bruta). |
| `E-S1_*.png`, `E-S2_*.png`, `E-S4_*.png` | Capturas de evidencia (se agregan al correr las pruebas). |

## Requisitos del clúster

- k3s instalado con `--disable traefik`: Traefik ocupa los puertos 80 y 443 de cada nodo y el Service
  `LoadBalancer` del proxy no podría usarlos.
- Controlador de NetworkPolicies activo (viene por defecto; no instalar con `--disable-network-policy`).
- Si los nodos están detrás de NAT, no definir `node-external-ip`: con NAT el tráfico entra por el pod de ServiceLB y
  se pierde la IP del cliente (S4).

## Despliegue

Desde la raíz del repositorio:

```bash
bash k8s/preparar-configuracion.sh         # Secret agora-credentials y ConfigMap del broker (Miguel)
bash p4/seguridad/crear-secret-tls.sh      # Secret agr-proxy-tls
kubectl apply -k k8s/
kubectl -n agora get pods -l app=agr-proxy-rp -o wide     # una réplica por nodo
kubectl -n agora get svc agr-proxy-rp                     # EXTERNAL-IP: las IP de los nodos
```

Para entrar por la IP de un nodo sin error de nombre en el navegador:
`NODE_IPS="<IP nodo 1> <IP nodo 2>" bash p4/seguridad/crear-secret-tls.sh` y luego
`kubectl -n agora rollout restart deployment/agr-proxy-rp`.

## Verificación

Desde un equipo fuera del clúster, con `kubectl` apuntando a él (Git Bash en Windows):

```bash
NODE_IP2=<IP del nodo 2> bash p4/seguridad/verificar-borde-k8s.sh 2>&1 | tee p4/seguridad/evidencia_borde_k8s.txt
```

`SOLO=s1`, `SOLO=s2` o `SOLO=s4` corre una sola parte. `PUERTO=30443` prueba el NodePort en lugar del
LoadBalancer. El script valida TLS sin `-k`: conecta con `curl --resolve localhost:443:<IP del nodo>` y verifica el
certificado contra el del Secret. Al final de S4 desbloquea las cuentas 1001–1005.

## Evidencias

| Figura | Comando | Archivo |
|---|---|---|
| S1 · TLS en las dos réplicas | `NODE_IP2=... SOLO=s1 bash p4/seguridad/verificar-borde-k8s.sh` | `E-S1_tls_k3s.png` |
| S1 · Secret y montaje | `kubectl -n agora describe secret agr-proxy-tls` y `kubectl -n agora exec deploy/agr-proxy-rp -- sh -c "mount \| grep certs"` | `E-S1_secret.png` |
| S2 · Solo el proxy sale del clúster | `kubectl get svc -A -o wide` | `E-S2_servicios.png` |
| S2 · Encabezados, 413, 404, DNS | `SOLO=s2 bash p4/seguridad/verificar-borde-k8s.sh` | `E-S2_borde_k3s.png` |
| S4 · IP real del cliente | `SOLO=s4 bash p4/seguridad/verificar-borde-k8s.sh` (S4.2) | `E-S4_ip_real.png` |
| S4 · Ataque repartido entre réplicas | `NODE_IP2=... SOLO=s4 bash p4/seguridad/verificar-borde-k8s.sh` | `E-S4_fuerza_bruta_k3s.png` |
