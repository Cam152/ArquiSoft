# P4 · S5 Tamper-evident Log en k3s

Responsable: Camilo. Escenario y patrón del P3 ([`p3/s5/`](../../../p3/s5/README.md)): cada evento de auditoría se
encadena con un HMAC-SHA256 y `agora audit verify` señala qué evento se alteró y cómo. En el P4 el código de
`agr-audit-lo` no cambia. Lo que se comprueba es que el despliegue en Kubernetes conserve las condiciones de las que
depende el patrón.

| Condición | Cómo se garantiza en k3s | Comprobación |
|---|---|---|
| Un solo escritor de la cadena | `agr-audit-lo` con `replicas: 1` y estrategia `Recreate`: una actualización continua dejaría dos escritores a la vez (`k8s/apps/agr-audit-lo.yaml`, Miguel) | P1 |
| La llave solo la tiene el servicio | `AUDIT_CHAIN_KEY` sale del Secret `agora-credentials` y solo la recibe el pod de `agr-audit-lo` | P2 |
| La base exige usuario y clave | `mongod --auth` con el usuario de `MONGO_INITDB_ROOT_*` | P3 |
| Solo `agr-audit-lo` llega a la base | NetworkPolicy `agr-audit-db` (F16); el resto, bloqueado (matriz de S3) | [S3](../s3/README.md) |
| No se pierden eventos si el servicio cae | Los eventos esperan en la cola durable `audit.vote-registered` mientras el Deployment crea otro pod (Cold Spare, CF1) | 08 |

## Error encontrado y corregido: `agr-audit-db` corría sin autenticación

En `k8s/data/mongo.yaml`, el contenedor de `agr-audit-db` tenía `command: ["mongod"]`. En Kubernetes `command`
reemplaza el `ENTRYPOINT` de la imagen (en Docker Compose, `command` solo reemplaza el `CMD`). El `ENTRYPOINT` de la
imagen oficial (`docker-entrypoint.sh`) es el que crea el usuario de `MONGO_INITDB_ROOT_*` y arranca `mongod --auth`.
Sin él, la base quedaba **sin usuarios ni autenticación**: `agr-audit-lo` no podía conectarse con su usuario (se
quedaba reintentando y nunca pasaba a listo), y cualquiera que llegara a la base podía cambiarla sin clave. Se corrigió dejando solo
`args`, igual que en `agr-votes-db`. Después del cambio, el proceso es `mongod --quiet --bind_ip_all --auth` y una
lectura sin clave responde `Command aggregate requires authentication`.

> Al aplicar la corrección en un clúster donde la base ya existe, hay que borrar su volumen para que el entrypoint
> cree el usuario: `kubectl -n agora delete sts agr-audit-db && kubectl -n agora delete pvc data-agr-audit-db-0 &&
> kubectl apply -k k8s/`. Se pierden los eventos de auditoría guardados hasta ese momento.

## Cómo ejecutarlo

Con AGORA desplegado y las políticas aplicadas, desde la raíz del repositorio (Git Bash o Linux):

```bash
bash p4/seguridad/s5/verificar-auditoria-k8s.sh
# Con otra imagen de la CLI:  CLI_IMAGE=ghcr.io/cam152/arquisoft/agr-admin-fr:<etiqueta> bash ...
```

El script publica 5 eventos de prueba **solo** en la cola `audit.vote-registered` (no llegan a resultados), ataca
`agr-audit-db-0` con `mongosh` y el usuario de la base, verifica con la CLI y restaura cada documento, así que se
puede repetir. La CLI corre como pod bajo demanda con la etiqueta `app=agr-admin-fr` (flujo F4). Al final borra el pod
de `agr-audit-lo` y publica 3 eventos mientras Kubernetes crea el reemplazo.

## Resultados

Medido el 2026-12-11 en un clúster k3d de 3 nodos (k3s v1.31.5), con las 21 NetworkPolicies aplicadas. Detalle en
[`evidencia/`](evidencia/00_resumen.txt).

| # | Prueba | Esperado | Obtenido |
|---|---|---|---|
| P1 | Réplicas y estrategia de `agr-audit-lo` | 1, `Recreate` | 1, `Recreate` |
| P2 | Pods que reciben `AUDIT_CHAIN_KEY` | solo `agr-audit-lo` | solo `agr-audit-lo` |
| P3 | `agr-audit-db` sin usuario ni clave | rechazado | `requires authentication` (`mongod --auth`) |
| 02 | Cadena antes de atacar | `valid: true` | `valid: true` |
| 03 | A · cambiar `election_id` | `altered` en su `seq` | `altered` seq 21 |
| 04 | B · cambiarlo y rehacer el hash con SHA-256 sin la llave | `altered` | `altered` seq 21 (y `broken_link` en el siguiente) |
| 05 | C · borrar un evento de en medio | `missing` | `missing` seq 21 |
| 06 | D · insertar un evento falso | `unchained` | `unchained` |
| 07 | E · borrar el último evento | `truncated` | `truncated` seq 23 |
| 03b–07b | Cadena al restaurar cada documento | `valid: true` (0 falsos positivos) | 5 de 5 |
| 08 | Cold Spare: borrar el pod con 3 eventos llegando | cadena válida, 3 eventos encadenados | 11 s sin escritor; 3 de 3 encadenados (seq 23 → 26); `valid: true` |

**5 de 5 ataques detectados con el `seq` exacto, 0 falsos positivos y 0 eventos perdidos durante la caída.**

## Riesgos que quedan

- **La llave comparte Secret** con las claves de las bases (`agora-credentials`). Un Secret propio y una regla RBAC
  limitarían quién puede leerla. Los Secrets de k3s quedan sin cifrar en la base del servidor, salvo que se instale
  con `--secrets-encryption`.
- **Truncamiento después de un reinicio.** La cabeza de la cadena se guarda en la memoria de `agr-audit-lo`. Si
  alguien borra los últimos eventos y después el pod se recrea (algo más fácil en Kubernetes, porque el pod puede
  moverse de nodo), `truncated` no se detecta. Queda el `seq` y el `hash` de cada evento en
  `kubectl logs deploy/agr-audit-lo`. Publicar la cabeza en otro sistema (anclaje externo) cerraría el hueco.
- **Quien controle el pod de `agr-audit-lo`** o tenga la llave puede rehacer la cadena (igual que en el P3).
