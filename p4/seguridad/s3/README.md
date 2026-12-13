# P4 · S3 Network Segmentation en k3s

Responsable: Camilo. Políticas: [`k8s/policies/`](../../../k8s/policies/) (propuesta inicial de Cristian, revisada y
completada aquí). Contrato de flujos: [`flujos-k8s.md`](flujos-k8s.md).

En el P3 la segmentación eran once redes de Docker. En Kubernetes esas redes no existen: sin políticas, **todo pod
alcanza a todo pod** y todos salen a internet. La segmentación se rehace con NetworkPolicies, que k3s aplica con su
controlador embebido (kube-router): se niega todo, entrada y salida, y se abre cada flujo F1–F24 por separado.

## Qué se hizo

| Cambio | Detalle |
|---|---|
| Revisión de la propuesta de Cristian | Se comprobaron puertos y etiquetas contra los manifiestos de `k8s/apps/` y `k8s/data/`, y cada flujo contra la matriz del P3. Sin cambios de fondo: las políticas abren justo F3–F22. |
| IO1 | Flujos nuevos **F23** (proxy → `agr-interop-io:8006`) y **F24** (`agr-interop-io` → gateway). Política `agr-interop-io`: solo el proxy entra y solo sale hacia el gateway. |
| `k8s/kustomization.yaml` | Incluye `policies`: las políticas se aplican con el resto del sistema (`kubectl apply -k k8s/`). |
| `verificar-segmentacion-k8s.sh` | **Nuevo.** Matriz de alcanzabilidad entre pods (versión k8s de `p3/s3/verify-segmentation.sh`). |
| `probar-flujo-k8s.sh` | **Nuevo.** Con las políticas puestas, recorre el sistema por HTTPS: página, elecciones, login, voto, resultados, SSE, IO1 y auditoría. |

## Cómo se mide

`verificar-segmentacion-k8s.sh` prueba cada par origen → destino **desde la red del pod de origen**, así que se aplican
las políticas de ese pod:

- Para cada componente, un contenedor efímero de busybox dentro de un pod real (`kubectl debug`). Comparte la red del
  pod y hereda sus políticas.
- `agr-admin-fr` (pod bajo demanda), un pod **intruso** sin etiquetas en `agora` y un pod en **otro namespace**.
- Cada destino se prueba por el nombre del Service y, si no abre, por la IP del pod. También se prueba que el DNS del
  clúster responda y la salida a internet.

```bash
# Antes: sin políticas
kubectl delete -k k8s/policies/
bash p4/seguridad/s3/verificar-segmentacion-k8s.sh p4/seguridad/s3/matriz_antes_k8s.txt
# Después
kubectl apply -k k8s/policies/
bash p4/seguridad/s3/verificar-segmentacion-k8s.sh p4/seguridad/s3/matriz_despues_k8s.txt
# El sistema sigue funcionando con las políticas (NODE_IP=<IP de un nodo>; en k3d local, PORT=9443)
bash p4/seguridad/s3/probar-flujo-k8s.sh
```

## Resultados

Medido el 2026-12-11 en un clúster **k3d de 3 nodos** (1 servidor y 2 agentes, k3s v1.31.5) en un solo equipo, con
todos los componentes desplegados (rama `p4/camilo` con los Deployments de `p4/miguel`). Todavía no se repite en el
clúster físico de dos nodos.

| Medida | Sin políticas | Con políticas |
|---|:-:|:-:|
| NetworkPolicies en `agora` | 0 | 21 |
| Caminos no autorizados abiertos (X) | **283** | **0** |
| Flujos permitidos abiertos (F3–F19, F21–F24) | 21 de 21 | 21 de 21 |
| Pares bloqueados | 0 | 301 |
| Pods de AGORA con salida a internet | 19 de 19 | **0 de 19** |
| Orígenes que resuelven el DNS del clúster | 20 de 20 | 20 de 20 |
| Servicio de lógica → otro servicio de lógica (B8, riesgo aceptado en el P3) | abierto | **bloqueado** |
| Pod sin etiquetas → cualquier componente (B14) | abierto | bloqueado |
| Flujo completo por HTTPS (`probar-flujo-k8s.sh`) | — | **8 de 8** |

Archivos: [`matriz_antes_k8s.txt`](matriz_antes_k8s.txt), [`matriz_despues_k8s.txt`](matriz_despues_k8s.txt),
[`matriz_ventana_arranque_k8s.txt`](matriz_ventana_arranque_k8s.txt) y
[`flujo_con_politicas.txt`](flujo_con_politicas.txt). La única fila con salida a internet después es la del pod de
otro namespace, que no es de AGORA y no tiene políticas.

Comparación con el P3: en Docker quedaban abiertos los inversos de cada flujo (un bridge no es direccional) y los
servicios de lógica entre sí (B8). Una NetworkPolicy es direccional y por pod, así que en k3s esos caminos también se
cierran.

## Riesgos que quedan

- **Ventana de arranque.** kube-router programa las reglas de un pod unos segundos después de que arranca. En esa
  ventana, las conexiones que el pod nuevo abre no se filtran (con `WARMUP=0`, los pods nuevos alcanzaron
  `proxy:443` en sus primeras conexiones: [`matriz_ventana_arranque_k8s.txt`](matriz_ventana_arranque_k8s.txt)), y los
  destinos todavía no lo aceptan (la CLI recibe `connection refused` si se conecta en el primer segundo). Ningún
  componente de AGORA depende de conectarse en ese primer segundo, y los que lo intentan reintentan.
- **Las políticas se basan en etiquetas.** Quien pueda crear pods en `agora` con la etiqueta de otro componente
  hereda su red. El acceso a la API de Kubernetes debe estar restringido (RBAC).
- **Pods nuevos sin política propia quedan aislados.** Un pod de k6 dentro del clúster (RD1/RD2) necesita su propia
  política, o la prueba se corre desde fuera por el proxy.
- **La consola de RabbitMQ** solo se usa con `kubectl port-forward`, que no pasa por la red de pods: quien tenga
  acceso a la API del clúster la alcanza igual.
