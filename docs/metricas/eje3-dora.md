# TP5 · Eje 3 — Rendimiento de entrega DevOps (Métricas DORA)

> Tarjeta Trello: **Eje 3 - Métricas DORA desde GitHub Actions** (Sprint 4, estimación 5).
> Fuente de datos: historial de GitHub Actions, Pull Requests y git del repositorio `eltucuu2/tienda-online-tpi`.
> Corte de datos: **12/12/2026 13:30 (UTC-3)**. Cálculo reproducible con [`scripts/dora/dora_metrics.py`](../../scripts/dora/dora_metrics.py).

## 1. Formulación GQM

| Nivel | Contenido |
|---|---|
| **Goal** | Evaluar la velocidad y la estabilidad de entrega del pipeline CI/CD (GitHub Actions → Azure App Service) de la API .NET, desde el punto de vista del equipo de operaciones, para ubicarnos en la categorización DORA de la industria. |
| **Q1** | ¿Con qué frecuencia llega a producción una versión estable? → **Deployment Frequency** |
| **Q2** | ¿Cuánto tarda un cambio desde su primer commit hasta estar desplegado? → **Change Lead Time** |
| **Q3** | Cuando el pipeline queda en rojo, ¿cuánto tardamos en volver a verde? → **Time to Restore Service (MTTR)** |
| **Q4** | ¿Qué proporción de los despliegues falla? → **Change Failure Rate** (complementaria) |

## 2. Definiciones operativas

| Concepto | Cómo se mide en este repo |
|---|---|
| **Pipeline CI/CD** | Workflow `.github/workflows/deploy.yml` (jobs `test` → `build` → `deploy`). Se excluyen `build.yml` (SonarCloud) y `validar-pr-main.yml` (regla de origen de PR, sus “fallas” son rechazos esperados). |
| **Despliegue a producción** | Ejecución del pipeline por `push` a `main` en la que el job `deploy` (Azure App Service + smoke test) se ejecutó. Es **exitoso** si el job `deploy` termina en `success`. |
| **Período** | Desde el primer run del pipeline actual (10/11/2026) hasta el corte (12/12/2026): **4,67 semanas**. |
| **Change Lead Time** | Por cada PR de cambio mergeado (se excluyen los PRs de sincronización `main ↔ development`): `fin del job deploy exitoso que lo incluye − fecha del primer commit propio del PR`. Se informa la **mediana**. |
| **MTTR** | En las ramas de integración (`development`, `main`): `primer run en verde posterior − fin del run que dejó el pipeline en rojo`. Se informa la mediana de los episodios cerrados y se listan los abiertos. |
| **Change Failure Rate** | `despliegues a producción fallidos / intentos de despliegue a producción`. |

## 3. Tabla resumen DORA

| Métrica | Fórmula | Valor | Categoría DORA |
|---|---|---|---|
| **Deployment Frequency** | despliegues exitosos / semanas | 1 / 4,67 = **0,21 por semana** (≈ 1 por mes) | **Low** (< 1 vez por mes) |
| **Change Lead Time** | mediana(deploy − primer commit del PR) | **16,1 días** (n = 9 PRs) | **Medium** (1 semana – 1 mes) |
| **Time to Restore (MTTR)** | mediana(verde − rojo) en `development`/`main` | **43 min** (1 episodio cerrado) + 1 episodio **abierto** en `main` (1,6 h al corte) | **Elite** (< 1 h) en lo medido, con una muestra muy chica |
| **Change Failure Rate** | fallidos / intentos | 1 / 2 = **50 %** | **Low** (46–60 % en 2022) |

**Ubicación global: Low/Medium.** El pipeline está bien armado (test → build → deploy con smoke test, y el despliegue bloqueado si fallan los tests). El cuello de botella es **organizativo**: el pase de `development` a `main` se hace muy pocas veces y acumula muchos cambios.

### Rangos de referencia (Accelerate State of DevOps Report)

| Categoría | Deployment Frequency | Change Lead Time | Time to Restore | Change Failure Rate |
|---|---|---|---|---|
| Elite | A demanda (varias por día) | < 1 día | < 1 hora | 0–15 % |
| High | Entre diaria y semanal | 1 día – 1 semana | < 1 día | 0–15 % |
| Medium | Entre semanal y mensual | 1 semana – 1 mes | 1 día – 1 semana | 16–30 % |
| Low | Entre mensual y semestral | 1 – 6 meses | 1 semana – 1 mes | 46–60 % |

*High, Medium y Low según el informe 2022; Elite según el informe 2019 (en 2022 el informe no tuvo cluster Elite).*

## 4. Detalle de los datos

### 4.1 Intentos de despliegue a producción

| Fecha (hora argentina) | Commit en `main` | Run | Resultado |
|---|---|---|---|
| 10/11/2026 18:55 | `359d3cd` (PR #13 development → main) | [42909490370](https://github.com/eltucuu2/tienda-online-tpi/actions/runs/42909490370) | ✅ Desplegado, smoke test OK |
| 12/12/2026 11:51 | `8a41153` (PR #31 development → main) | [48987613475](https://github.com/eltucuu2/tienda-online-tpi/actions/runs/48987613475) | ❌ Falla en el paso *Desplegar en Azure App Service* (test y build en verde) |

Antes del 10/11 hubo intentos de despliegue desde `feature/ci-cd` (22–23/10) con un workflow previo que nunca llegó a verde y fue reemplazado. No se cuentan como despliegues a producción.

### 4.2 Change Lead Time por PR

| PR | Rama | Primer commit | Desplegado | Lead time |
|---|---|---|---|---|
| #1 | feature/dockerizar-api | 22/10 12:52 | 10/11 18:55 | 19,3 días |
| #4 | feature/variables-entorno | 22/10 20:09 | 10/11 18:55 | 18,9 días |
| #5 | feature/optimizar-dockerfile | 25/10 16:13 | 10/11 18:55 | 16,1 días |
| #7 | feature/workflow-ci-cd | 25/10 16:49 | 10/11 18:55 | 16,1 días |
| #8 | feature/etapas-pipeline | 25/10 16:55 | 10/11 18:55 | 16,1 días |
| #9 | feature/despliegue-azure | 25/10 22:23 | 10/11 18:55 | 15,9 días |
| #10 | fix/smoke-test | 26/10 17:38 | 10/11 18:55 | 15,1 días |
| #11 | fix/reintentos-sql | 26/10 14:06 | 10/11 18:55 | 15,2 días |
| #12 | feature/swagger-azure | 26/10 17:17 | 10/11 18:55 | 15,1 días |
| | | | **Mediana** | **16,1 días** |

**Cambios mergeados que todavía no llegaron a producción:** 9 PRs. Seis de ellos (#14, #15, #16, #17, #22 y #25, las pruebas del TP4) esperan hace **27 a 32 días**. Si el despliegue del 12/12 hubiera salido bien, los 7 PRs que incluía (#14 a #30) habrían tenido un lead time **mediano de 31,7 días (Low)**, y la mediana global habría pasado a 17,5 días. La tendencia empeora: el lead time real del equipo está en el límite entre **Medium y Low**.

Las fechas están en hora local (UTC-3).

### 4.3 Time to Restore

| Rama | Run en rojo | Causa | Restaurado por | Duración |
|---|---|---|---|---|
| `development` | `a5294fd` (12/12 09:44) | Falla de `dotnet test` (zona horaria al crear una orden) | `8a66ee1`, PR #30 `fix/zona-horaria` (12/12 10:28) | **43 min** |
| `main` | `8a41153` (12/12 11:51) | Falla del deploy a Azure App Service | — | **Abierto** (1,6 h al corte) |

Como dato complementario, en las ramas de trabajo (PRs) los episodios rojo → verde fueron de 16,1 h (`test/configuracion-pruebas`), 2,4 h y 43 min (`test/ci-bloqueo-deploy`), con una **mediana de 2,4 h** (High).

## 5. Análisis

1. **Throughput bajo por lotes grandes.** En un mes hubo un solo pase a `main`, que llevó 9 PRs juntos. Los cambios integrados en `development` el 10 y 11/11 seguían sin desplegar 32 días después. El pipeline no es el problema: un run completo tarda unos 2 minutos. El problema es la cadencia de release.
2. **Estabilidad del despliegue.** El único intento de despliegue desde el 10/11 falló en el paso de Azure, aunque los tests y el build estaban en verde. Eso apunta a la infraestructura o a las credenciales y no al código: perfil de publicación vencido o rotado, App Service detenido o la base serverless pausada. Con solo 2 intentos, un fallo da un CFR del 50 %. **Hoy producción no tiene la última versión y `main` está en rojo.**
3. **Recuperación rápida en integración.** Cuando falló un test en `development`, el equipo lo arregló en 43 minutos con un PR dedicado (`fix/zona-horaria`). El gate de tests (`needs: test`) cumplió su función: bloqueó el build y el deploy.
4. **Limitación de la muestra.** Hay 2 despliegues y 1 episodio cerrado. Las categorías son indicativas, no estadísticamente robustas.

## 6. Propuesta de mejora (PDCA)

| Fase | Acción |
|---|---|
| **Plan** | Objetivo para el Sprint 5: DF ≥ 1 por semana (**High**), lead time < 7 días (**High**), CFR ≤ 15 % y restaurar `main` en menos de 1 día. |
| **Do** | (a) Arreglar el deploy de `main`: revisar el secret `AZURE_WEBAPP_PUBLISH_PROFILE` y el estado del App Service, y volver a ejecutar el run. (b) Hacer un release `development → main` al cierre de cada historia, o por lo menos una vez por semana. (c) Agregar un ambiente de *staging* que se despliegue en cada push a `development`. (d) Agregar una alerta (issue o notificación) cuando `main` quede en rojo. |
| **Check** | Volver a correr `python3 scripts/dora/dora_metrics.py --fetch` al final del sprint y comparar con esta línea base. |
| **Act** | Si se cumplen los objetivos, hacer obligatorio el release semanal en la Definition of Done del sprint. Si no, analizar la causa raíz de cada despliegue fallido. |

## 7. Cómo reproducir

```bash
# Desde la raíz del repo (necesita el historial completo de git: no usar un clone --depth 1)
python3 scripts/dora/dora_metrics.py --data-dir scripts/dora/data --until 2026-12-12T16:30:00Z

# Con datos actualizados de la API de GitHub (opcional: export GITHUB_TOKEN=... para más cuota)
python3 scripts/dora/dora_metrics.py --fetch --json scripts/dora/resumen_dora.json
```

`scripts/dora/data/` guarda una copia reducida de las respuestas de la API (runs, PRs y jobs del despliegue) usada para este informe. `scripts/dora/resumen_dora.json` es la salida del cálculo.
