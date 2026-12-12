# S3 en k3s · Flujos permitidos y bloqueados

**Patrón:** Network Segmentation. **Responsable en el P4:** Camilo. Parte del contrato del P3
([`p3/s3/flujos-permitidos.md`](../../../p3/s3/flujos-permitidos.md)) y lo traslada a NetworkPolicies
([`k8s/policies/`](../../../k8s/policies/)). Todo flujo que no aparece en la sección 1 debe quedar bloqueado.
[`verificar-segmentacion-k8s.sh`](verificar-segmentacion-k8s.sh) lo comprueba entre pods.

## 1. Flujos permitidos

Los flujos F1–F22 son los del P3, con los mismos números. Los únicos nuevos son F23 y F24, de IO1.

| # | Origen | Destino | Puerto | Política que lo abre |
|---|---|---|---|---|
| F1, F2 | Cliente externo | `agr-proxy-rp` | 443 (80 redirige) | `agr-proxy-rp` (entrada sin `from`) |
| F3 | `agr-web-fr` | `agr-gateway-or` | 8080 | `agr-web-fr` (salida) y `agr-gateway-or-ingress` |
| F4 | `agr-admin-fr` (pod con `app=agr-admin-fr`) | `agr-gateway-or` | 8080 | `agr-admin-fr` y `agr-gateway-or-ingress` |
| F5–F10 | `agr-gateway-or` | auth 8081, voter 8001, election 8000, vote 8002, results 8004, audit 8005 | — | `agr-gateway-or-egress` y la política de cada servicio |
| F11–F16 | Cada servicio de lógica | Su propia base | 5432 / 27017 / 6379 | La del servicio (salida) y la de la base (entrada) |
| F17–F19 | `agr-vote-lo`, `agr-results-lo`, `agr-audit-lo` | `agr-broker-as` | 5672 | La del servicio y `agr-broker-as` |
| F20 | Operador | Consola de RabbitMQ | 15672 | Ninguna: solo con `kubectl port-forward`, que no pasa por la red de pods |
| F21 | `agr-proxy-rp` | `agr-web-fr` | 3000 | `agr-proxy-rp` y `agr-web-fr` |
| F22 | `agr-proxy-rp` | `agr-gateway-or` (pods del Service *headless*) | 8080 | `agr-proxy-rp` y `agr-gateway-or-ingress` |
| **F23** | `agr-proxy-rp` | `agr-interop-io` | 8006 | `agr-proxy-rp` y `agr-interop-io` |
| **F24** | `agr-interop-io` | `agr-gateway-or` | 8080 | `agr-interop-io` y `agr-gateway-or-ingress` |
| DNS | Todos los pods de `agora` | CoreDNS (`kube-system`) | 53 UDP/TCP | `allow-dns` |

## 2. Flujos que deben quedar bloqueados

| # | Origen | Destino | P3 (Docker) | P4 (k3s) | Por qué importa |
|---|---|---|---|---|---|
| B1 | `agr-vote-lo` | `agr-voters-db` | bloqueado | **bloqueado** | Cruzar votante y voto (anonimato) |
| B2 | `agr-voter-lo` | `agr-votes-db` | bloqueado | **bloqueado** | Cruzar votante y voto (anonimato) |
| B3 | Cualquier servicio que no sea `agr-auth-lo` | `agr-auth-db` | bloqueado | **bloqueado** | Robo de credenciales |
| B4 | Pods de AGORA | Internet | 2 de 16 con salida | **0 de 19** | Exfiltración o descarga de malware |
| B5 | `agr-web-fr` | Servicios de lógica, bases o broker | bloqueado | **bloqueado** | El borde solo ve al gateway |
| B6 | `agr-gateway-or` | Bases o broker | bloqueado | **bloqueado** | El gateway no toca datos |
| B7 | `agr-election-lo`, `agr-voter-lo`, `agr-auth-lo` | `agr-broker-as` | bloqueado | **bloqueado** | Solo los clientes reales del bus |
| B8 | Servicio de lógica | Otro servicio de lógica | **alcanzable** (riesgo aceptado) | **bloqueado** | En el P3 compartían `agr-back-net` |
| B9 | Cualquier pod | Consola 15672 | bloqueado | **bloqueado** | Administración expuesta |
| B10 | `agr-proxy-rp` | Servicios de lógica, bases o broker | bloqueado | **bloqueado** | El proxy solo ve web, gateway y el adaptador |
| B11 | Cliente externo | `agr-web-fr:3000`, `agr-gateway-or:8080` | bloqueado | **bloqueado** (S2.4) | Solo se entra por el proxy |
| B12 | Una base o un servicio | El que lo llama (sentido inverso) | **alcanzable** (bridge no direccional) | **bloqueado** | Una base comprometida no puede atacar a su servicio |
| **B13** | `agr-interop-io` | Cualquier destino distinto del gateway | — | **bloqueado** | El adaptador ve lo mismo que la web |
| **B14** | Pod nuevo sin etiquetas en `agora` | Cualquier componente | — | **bloqueado** | `default-deny` cubre también los pods que nadie declaró |
| **B15** | Pod de otro namespace | Cualquier componente, salvo `agr-proxy-rp:443` | — | **bloqueado** | Otra aplicación del clúster entra como un cliente externo |

## 3. Decisiones

1. **Negar todo por defecto, entrada y salida** (`default-deny`), y abrir cada flujo dos veces: en la salida del origen
   y en la entrada del destino. Un error en una política cierra el flujo en lugar de abrir uno de más.
2. **Una política por componente**, con el selector `app=<componente>` de los manifiestos, y los flujos anotados con
   su número.
3. **El DNS es lo único común**: sin `allow-dns` ningún pod encontraría los Services (CF2).
4. **El proxy acepta 443 y 80 desde cualquier origen.** Con `externalTrafficPolicy: Local` el origen es la IP real del
   cliente (S4), así que no se puede limitar a las IP de los nodos. Los pods de `agora` no llegan al proxy porque su
   propia salida no lo permite; un pod de otro namespace sí, por la misma puerta que usa un cliente externo (celda P
   de la matriz).
