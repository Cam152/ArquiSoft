# Lab 7 · Escalabilidad: estado del entregable (equipo 1b)

> **Entrega:** `l7_1b.pdf` por MiCampus, **lunes 30 de noviembre de 2026 antes de las 23:59**. La sube **solo Sebastián**.
> **Qué pide el profesor (§10.1):** nombres completos, vista(s) arquitectónica(s) donde se vea el escalamiento
> horizontal y evidencias del laboratorio. Se escribe en `.md` y se exporta a `.pdf`.

## 1. Estado: el informe está completo

El laboratorio ya se ejecutó y el informe ya cumple todo lo que pide el §10.1. **Nadie tiene que escribir su sección**: el plan original repartía una sección por persona, pero el informe ya las incluye. Ahora cada integrante solo **revisa** su parte.

| Qué | Estado | Dónde |
|---|---|---|
| Código del enunciado (§4–§7) | ✅ Hecho | `scaling-patterns/` |
| Ejecución del laboratorio y evidencias E01–E13 | ✅ Hecho (29/11) | `evidencias/E*.txt` |
| Vista de componentes y conectores | ✅ Hecha | `evidencias/vista_cc.png` (fuente `diagramas/vista_cc.svg`) |
| Vista de despliegue | ✅ Hecha | `evidencias/vista_despliegue.png` (fuente `diagramas/vista_despliegue.svg`) |
| Prueba `ab` con 3 y 2 réplicas | ✅ Hecha | `evidencias/E12_*.txt`, `evidencias/E13_*.txt` |
| Informe en `.md` y `.pdf` | ✅ Hecho | `l7_1b.md`, `l7_1b.pdf` |
| Revisión del equipo | ⏳ Pendiente | ver §2 |
| Subir `l7_1b.pdf` a MiCampus | ⏳ Pendiente (Sebastián) | — |

## 2. Qué revisa cada uno

Abrir `l7_1b.pdf`, revisar la parte indicada y avisar por el grupo si hay que corregir algo.

| Integrante | Revisa | Sección del informe |
|---|---|---|
| **Miguel Angel Zamudio Villa** | Nombres completos y texto introductorio de las vistas | §1, §2 (intro) |
| **Camilo Borja Rojas** | Vista de componentes y conectores y su descripción | §2.1 |
| **David Fernando Benjumea Mora** | Vista de despliegue, aislamiento y upstreams | §2.2, §3.2–§3.5 |
| **Cristian Felipe Moreno Gómez** | Round Robin, cambio de algoritmo, Least Connections e IP Hash | §3.6–§3.9 |
| **Esteban Prieto Lugo** | Bajar y restaurar una réplica (disponibilidad) | §3.10–§3.11 |
| **Maicol Sebastián Olarte Ramírez** | Prueba de carga y armado final | §3.12 |

## 3. Cronograma restante

| Cuándo | Quién | Qué |
|---|---|---|
| **Lun 30, 18:00** | Todos | Revisan su parte y avisan correcciones |
| **Lun 30, 20:00** | Sebastián | Aplica correcciones, regenera el PDF y sube `l7_1b.pdf` a MiCampus |

## 4. Notas sobre lo que se encontró al ejecutar el laboratorio

Están explicadas en el informe; se resumen aquí para la revisión:

- **`hostname: backend_N`:** se agregó a cada réplica en `docker-compose.yml`. Con solo `container_name`, `instance` mostraba el ID del contenedor y no `backend_1`.
- **Restaurar una réplica:** `backend_3` tarda unos 10 s en volver a la rotación. Es el `fail_timeout` por defecto de Nginx.
- **`ab`:** se usó con `-l`. Sin esa opción, `ab` cuenta como fallos las respuestas de tamaño distinto, y aquí el tamaño cambia con `processing_ms`. Con `-l` hubo 0 fallos. Se corrió desde la imagen `httpd:2.4-alpine`.
- **Rendimiento con 3 y 2 réplicas casi igual (55,7 y 53,7 peticiones/s):** el límite lo pone el cliente (10 peticiones concurrentes ÷ ~0,18 s por petición ≈ 55 peticiones/s), no las réplicas.
- **Least Connections:** con réplicas iguales reparte de forma pareja, como Round Robin, aunque su reparto puede variar un poco entre corridas. La diferencia se mostró congelando `backend_1` con `docker pause` (evidencia `E07b`).
- **Evidencias en texto, no en capturas de pantalla:** cada evidencia es el comando con su salida real.
- **Puerto 80:** para ejecutar el laboratorio hay que liberarlo, porque `agr-proxy-rp` de AGORA lo ocupa (`docker stop agr-proxy-rp` y al terminar `docker start agr-proxy-rp`).

## 5. Estructura

```
lab7/
├── PLAN_LAB7.md
├── l7_1b.md / l7_1b.pdf     ← informe final
├── diagramas/               ← fuentes SVG de las vistas
├── evidencias/              ← salidas E01–E13 y vistas en PNG
└── scaling-patterns/        ← código del enunciado
```

## 6. Lista de control antes de enviar

- [x] Están los seis nombres completos.
- [x] Hay al menos una vista donde se ven las réplicas detrás del balanceador.
- [x] Hay evidencia de los tres algoritmos.
- [x] Hay evidencia de bajar y subir una réplica.
- [x] Todas las imágenes se ven en el PDF.
- [x] El archivo se llama exactamente `l7_1b.pdf`.
- [ ] El equipo revisó el informe.
- [ ] Subido a MiCampus.
