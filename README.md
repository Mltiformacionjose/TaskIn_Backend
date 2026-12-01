# TaskIn — Backend

TaskIn es una aplicación web de gestión de tareas y listas personales y compartidas. Este repositorio contiene el **backend**: la API, la lógica de negocio y el acceso a datos. El frontend vive en otro repositorio y se comunica con este por HTTP; **nunca accede directamente a PostgreSQL**.

> **Estado real (2026-11-26):** hay infraestructura, modelos ORM, migraciones, las **cuentas** (registro, acceso, cierre de sesión, perfil, ajustes y recuperación de contraseña), las **listas** (crear, listar con su resumen, ver, borrar y miembros) las **tareas** (crear, listar con filtro por estado y orden por fecha, ver, editar, cambiar estado, responsables y borrar), las **invitaciones** (invitar por correo o usuario, aceptar, rechazar, cancelar y expulsar), los **avisos** (asignación, vencimiento e invitación) y el **dashboard** personal. El inicio de sesión y la recuperación tienen límite de intentos (429). Existen la aplicación FastAPI con el router `/api/v1`, CORS, CSRF y el formato de error único, la configuración, la conexión a PostgreSQL, las migraciones `0001` y `0002` de Alembic, los modelos ORM de las 7 tablas del modelo de datos v0.6 (**definitivo**, en `TaskIn-Documentation/11-backend/database/`) y sus pruebas. Las sesiones siguen ADR-0008 (Aceptada): cookie opaca y tabla `user_sessions`. Endpoints: los 27 del contrato más `GET /lists/{list_id}/invitations` (P-31) y `GET /me/tasks` (P-34) los cinco de los deseables de P-35 (editar, abandonar y transferir listas, perfil y contraseña) y los cuatro de P-37 y P-39 (verificar el correo, reenviar el enlace, estadísticas e historial): 38, más los cuatro de los requisitos posteriores (papelera, recuperar lista y tarea, eliminar la cuenta): 42, todos implementados. Las migraciones `0003` y `0004` son las propuestas de modelo v0.7 y v0.8 (pendientes de la profesora). Tareas diarias (cron o Programador de tareas): `python -m app.jobs.due_emails` (correos de vencimiento, RF-35) y `python -m app.jobs.purge_trash` (vacía la papelera a los 30 días).
>
> El nombre del proyecto es TaskIn (ADR-0012). Las bases locales son `taskin_dev` y `taskin_test` y el rol es `taskin`.

## Responsabilidad

Exponer la API, validar entradas, aplicar reglas de negocio, autorizar y comunicarse con PostgreSQL. Ver ARCHITECTURE_BACKEND (`TaskIn-Documentation/11-backend/ARCHITECTURE_BACKEND.md`).

## Tecnologías

Python, FastAPI 0.162.7, Uvicorn 0.54.0, SQLAlchemy 2.1.8, Psycopg 3.3.9, Alembic 1.20.1, pydantic-settings 2.16.3, pytest 9.2.0, pytest-bdd 9.0.1, httpx 0.28.1. Base de datos: **PostgreSQL 18**.

## Requisitos previos

- Python 3 reciente (el proyecto se ha usado con Python 3.14; la versión mínima no está documentada).
- PostgreSQL 18 en marcha con dos bases vacías: `taskin_dev` para desarrollo y `taskin_test` para pruebas.
- Un rol de base de datos con permisos sobre ambas bases (sin privilegios de superusuario).

## Instalación (PowerShell, desde esta carpeta)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Variables de entorno

Copia `.env.example` a `.env` y sustituye los marcadores. **Nunca subas `.env` ni escribas credenciales reales en documentos.**

| Variable | Obligatoria | Descripción |
|---|---|---|
| `DATABASE_URL` | Sí | `postgresql+psycopg://USUARIO:CLAVE@host:puerto/base_de_desarrollo` |
| `TEST_DATABASE_URL` | Solo para pruebas de integración | Debe apuntar exactamente a la base `taskin_test` y ser distinta de `DATABASE_URL` |
| `FRONTEND_ORIGIN` | No (por defecto `http://localhost:3000`) | Origen del frontend; aún no se usa en CORS |
| `DATABASE_DENYLIST` | No | Otras bases de tu equipo que TaskIn nunca debe usar, separadas por comas (por ejemplo, las de otros proyectos). `postgres` siempre está bloqueada. Si una URL apunta a una de ellas, la aplicación no arranca |

Pendientes de decisión, aún sin definir: `SECRET_KEY`, correo electrónico, CORS/SameSite/CSRF.

## PostgreSQL

Versión principal: 18 (decisión ADR-0001). El proyecto **no crea el esquema** ni ejecuta migraciones; la configuración concreta de tu instalación (puerto, roles, rutas) es local y no se documenta aquí. Para comprobar la conexión:

```powershell
python -m app.db.check          # base de desarrollo (SELECT 1)
python -m app.db.check --test   # base de pruebas
```

## Arranque local

```powershell
python -m uvicorn app.main:app --reload
```

La API queda en `http://localhost:8000/api/v1` (la que espera el frontend) y la documentación interactiva en `/docs` y `/openapi.json`, que es la fuente técnica del contrato (ADR-0009; guía en `TaskIn-Documentation/11-backend/API_CONTRACT.md`). Las peticiones que cambian datos deben llevar la cabecera `Origin` igual a `FRONTEND_ORIGIN` (protección CSRF): desde `/docs` darán 403. Correo (RF-34): con `EMAIL_BACKEND=console` (por defecto) los correos de recuperación y de asignación aparecen en la consola del servidor; con `EMAIL_BACKEND=smtp` y los `SMTP_*` de `.env.example` se envían de verdad. Para verlos en local sin proveedor, [Mailpit](https://mailpit.axllent.org) (`SMTP_PORT=1025`, bandeja en `http://localhost:8025`).

## Pruebas

```powershell
python -m pytest                       # todas (integración requiere PostgreSQL)
python -m pytest -m "not integration"  # sin base de datos
```

Detalle en TESTING_BACKEND (`TaskIn-Documentation/11-backend/TESTING_BACKEND.md`). Este README no afirma que las pruebas pasen.

GitHub Actions (`.github/workflows/ci.yml`) ejecuta todas las pruebas en cada cambio contra un PostgreSQL 18 temporal (bases `taskin_dev` y `taskin_test`, como en local).

Todas las respuestas llevan cabeceras de seguridad (`app/core/security_headers.py`): `nosniff`, `X-Frame-Options: DENY` y `Referrer-Policy`; las de `/api/v1`, además, una CSP que lo prohíbe todo y `Cache-Control: no-store`.

## Migraciones

Alembic toma la URL de `DATABASE_URL`. La migración `0001` crea las seis primeras tablas de los modelos ORM, la `0002` la tabla `user_sessions` (modelo definitivo v0.6), la `0003` la verificación del correo y `activities` (propuesta v0.7) y la `0004` la papelera, el borrado de cuenta y los ajustes (propuesta v0.8; ver DATABASE_DESIGN, `TaskIn-Documentation/11-backend/DATABASE_DESIGN.md`); `tests/test_migrations.py` comprueba en un esquema temporal de `taskin_test` que crea lo mismo que los modelos y que se puede deshacer.

```powershell
python -m alembic upgrade head    # aplica las migraciones a DATABASE_URL
python -m alembic current         # revisión aplicada (0004 (head))
python -m alembic check           # "No new upgrade operations detected."
python -m alembic downgrade base  # deshace todo (borra las tablas y sus datos)
```

Las pruebas no usan las migraciones: crean las tablas en esquemas temporales de `taskin_test`.

## Despliegue en Vercel

El backend y el frontend son **dos proyectos de Vercel**, uno por repositorio. Vercel detecta FastAPI en `app/main.py` e instala `requirements.txt` con Python 3.14 (`.python-version`). `vercel.json` fija la región de Frankfurt (`fra1`, la misma que Neon) y dos tareas diarias, en hora UTC: vaciar la papelera (03:00) y los avisos de tareas vencidas (07:00). Vercel las lanza con un GET a `/api/v1/jobs/purge-trash` y `/api/v1/jobs/due-emails` con `Authorization: Bearer <CRON_SECRET>`; sin `CRON_SECRET` esas rutas no existen (en local se siguen usando `python -m app.jobs.*`).

Vercel → Add New → Project → este repositorio (Framework: FastAPI). Variables de entorno:

| Variable | Valor |
|---|---|
| `DATABASE_URL` | URL de Neon **con pooler**, rama `production` |
| `FRONTEND_ORIGIN` | `https://<dominio-del-frontend>` (sin barra final) |
| `COOKIE_SECURE` | `true` |
| `CRON_SECRET` | cadena larga y aleatoria |
| `CLIENT_IP_HEADER` | `x-forwarded-for` (IP real para el límite de intentos) |
| `EMAIL_BACKEND` | `console`: los correos quedan en los registros de Vercel |

Las migraciones no se ejecutan en Vercel. Cuando cambien, se aplican desde un equipo a la rama `production` (con su `DATABASE_URL_UNPOOLED`): `python -m alembic upgrade head`.

**Ramas de Neon:** `production` es solo para la web publicada. Para desarrollar se usa la rama `dev` (copia de `production` del 2026-11-30): `neon checkout dev` escribe sus URLs en `.env`.

## Estructura del proyecto

```
app/        main.py, core/ (config, errores, seguridad, CSRF, límite de intentos, correo), db/ (base, sesión, comprobaciones)
            models/ (8 tablas), schemas/, routers/ (auth, me, lists, tasks, invitations, notifications, dashboard, trash),
            services/, dependencies/, jobs/ (due_emails, purge_trash)
alembic/    configuración y migraciones (versions/0001 a 0004)
tests/      pruebas (unitarias, integración, API, Gherkin de infraestructura)
```

## Documentación

Este repositorio no contiene documentación (petición de la profesora; ADR-0002 v0.2). Toda la documentación del proyecto, incluida la técnica del backend, está en la carpeta independiente **TaskIn-Documentation**: `11-backend/` (arquitectura, estructura, pruebas y demás) y el resto de carpetas (requisitos, flujos, dominio, diseño, decisiones).
