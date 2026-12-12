
# CF3 – Cluster e infraestructura

## 1. Objetivo

Documentar la infraestructura de despliegue distribuido de AGORA mediante un clúster de Kubernetes compuesto por dos nodos, con el propósito de proporcionar una base para la disponibilidad, la comunicación entre componentes y la recuperación ante fallos.

Esta sección presenta la configuración y las pruebas iniciales de la infraestructura, correspondientes al escenario de confiabilidad basado en el patrón arquitectónico **Cluster**.

## 2. Infraestructura del clúster

La infraestructura de AGORA utiliza Kubernetes para coordinar los contenedores y distribuir las cargas de trabajo entre dos computadores conectados a través de una red.

El clúster está compuesto por los siguientes nodos:

- **agora-control:** nodo principal del clúster, encargado de coordinar el funcionamiento de Kubernetes y alojar los componentes de infraestructura asignados a este nodo.
- **agora-worker:** nodo trabajador que participa en la ejecución de cargas de trabajo y permite distribuir componentes entre los dos computadores.

Los recursos de AGORA se organizan dentro del namespace `agora`, que permite mantener agrupados los componentes relacionados con el sistema.

### 2.1. Persistencia de datos

Los componentes de almacenamiento se despliegan mediante StatefulSets, utilizando PersistentVolumeClaims (PVC) para solicitar almacenamiento persistente.

Esta configuración permite mantener los datos asociados a los servicios de infraestructura aunque los Pods sean reemplazados.

Los volúmenes persistentes se mantienen asociados a sus respectivas instancias y no dependen del ciclo de vida temporal de un Pod.

## 3. Implementación y pruebas iniciales

### 3.1. Verificación de los nodos del clúster

Se verificó que los dos nodos estuvieran registrados en Kubernetes y disponibles para ejecutar cargas de trabajo.

**Comando utilizado:**

```powershell
wsl kubectl get nodes -o wide
```

El resultado permite comprobar el estado de los nodos, sus direcciones IP, el sistema operativo y la versión de Kubernetes reportada.

**Resultado:** los dos nodos aparecen en estado `Ready`, indicando que se encuentran disponibles dentro del clúster.

**Evidencia 1. Estado de los dos nodos del clúster.**

![Evidencia 1 – Clúster de dos nodos](capturas/capturas01-cluster-nodos.png)

### 3.2. Verificación de StatefulSets y almacenamiento persistente

Se consultaron los StatefulSets y los PersistentVolumeClaims pertenecientes al namespace `agora`, con el propósito de comprobar el despliegue de los componentes de infraestructura y la disponibilidad de sus recursos de almacenamiento.

**Comandos utilizados:**

```powershell
wsl kubectl get statefulsets -n agora
wsl kubectl get pvc -n agora
```

El primer comando permite observar el estado de los StatefulSets y la cantidad de réplicas disponibles. El segundo permite verificar las solicitudes de almacenamiento persistente y su estado de vinculación.

**Resultado:** los componentes de infraestructura se encuentran desplegados y los recursos de almacenamiento persistente aparecen vinculados (`Bound`).

**Evidencia 2. Estado de StatefulSets y PersistentVolumeClaims.**

![Evidencia 2 – StatefulSets y PVC](capturas/capturas02-statefulsets-pvc.png)

### 3.3. Comunicación entre Pods ubicados en diferentes nodos

Se realizó una prueba de conectividad entre dos nodos del clúster para verificar la comunicación de red entre cargas de trabajo distribuidas.

Para ello, se utilizó un Pod temporal denominado `netcheck-worker`, ubicado en el nodo `agora-worker`. Desde este Pod se comprobó la conectividad con el servicio `agr-auth-db`, asociado al componente de base de datos de autenticación ubicado en el otro nodo.

**Comandos utilizados:**

```powershell
wsl kubectl get pods -n agora -o wide
wsl kubectl --% exec -n agora netcheck-worker -- nc -zv -w 5 agr-auth-db 5432
```

El primer comando permite identificar la ubicación de los Pods dentro del clúster. El segundo comprueba la conectividad TCP con el puerto `5432` del servicio `agr-auth-db`.

**Resultado:** la conexión fue establecida correctamente, demostrando que un Pod ubicado en `agora-worker` puede comunicarse con un servicio desplegado en el otro nodo mediante el mecanismo de red y descubrimiento de servicios de Kubernetes.

**Evidencia 3. Comunicación entre Pods de diferentes nodos.**

![Evidencia 3 – Comunicación entre nodos](capturas/capturas03-comunicacion-nodos.png)

## 4. Estado de las pruebas

Las tres pruebas iniciales permiten verificar la disponibilidad de los nodos, el despliegue de la infraestructura de datos y la comunicación entre componentes ubicados en diferentes nodos.

Las pruebas de comportamiento bajo carga, recuperación de Pods y continuidad del servicio ante la caída de un nodo se documentarán cuando se encuentren desplegados los microservicios y el proxy HTTPS del sistema.

## 5. Evidencias pendientes

Las siguientes pruebas quedan pendientes de integración con los componentes desarrollados por los demás integrantes:

- **Evidencia 4:** funcionamiento del sistema atendiendo solicitudes bajo carga.
- **Evidencia 5:** detección de fallos y recuperación automática de instancias.
- **Evidencia 6:** continuidad del servicio ante la caída de un nodo.
- **Evidencia 7:** recuperación y reintegración de los componentes después del fallo.

Estas pruebas permitirán complementar la evaluación del escenario de confiabilidad y verificar el comportamiento del sistema distribuido en condiciones de operación y fallo.
