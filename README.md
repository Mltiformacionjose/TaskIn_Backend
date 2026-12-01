<p align="center">
  <img src="https://raw.githubusercontent.com/Mltiformacionjose/TaskIn_Frontend/main/public/icons/icon-192.png" alt="" width="88" height="88">
</p>

<h1 align="center">TaskIn · API</h1>

<p align="center">
  <strong>El motor de TaskIn:</strong> cuentas, listas compartidas, tareas, avisos y correo,<br>
  con la seguridad y las reglas del negocio en un solo lugar.
</p>

<p align="center">
  <a href="https://task-in-frontend.vercel.app"><strong>Abrir TaskIn →</strong></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/Mltiformacionjose/TaskIn_Frontend">Frontend</a>
  &nbsp;·&nbsp;
  <a href="#para-desarrolladores">Para desarrolladores</a>
</p>

<p align="center">
  <img alt="Python 3.14" src="https://img.shields.io/badge/Python-3.14-3776ab?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.162-009688?logo=fastapi&logoColor=white">
  <img alt="PostgreSQL 18" src="https://img.shields.io/badge/PostgreSQL-18-4169e1?logo=postgresql&logoColor=white">
  <img alt="546 pruebas" src="https://img.shields.io/badge/pruebas-546-2e7d32">
  <img alt="Desplegado en Vercel" src="https://img.shields.io/badge/Vercel-Frankfurt-000?logo=vercel">
</p>

## Qué es

[TaskIn](https://task-in-frontend.vercel.app) es una aplicación web para organizar tareas personales y de grupo. Este repositorio es su **API**: la parte que no se ve. Guarda los datos, decide quién puede ver y cambiar cada cosa, envía los correos y hace las tareas diarias de mantenimiento.

La interfaz vive en el [frontend](https://github.com/Mltiformacionjose/TaskIn_Frontend) y habla con esta API por HTTP. Nunca toca la base de datos directamente.

```mermaid
flowchart LR
    A["Navegador"] -->|HTTPS| B["Frontend<br/>Next.js · Vercel"]
    B -->|"/api/v1"| C["API<br/>FastAPI · Vercel"]
    C --> D[("PostgreSQL<br/>Neon · Frankfurt")]
    C -->|SMTP| E["Correo<br/>Gmail"]
    F["Cron de Vercel"] -->|"cada día"| C
```

## Lo que hace

| | |
|---|---|
| 👤 **Cuentas** | Registro, inicio de sesión, confirmación del correo, recuperación de contraseña, cambio de usuario, correo o contraseña, y eliminar la cuenta. |
| 📋 **Listas** | Personales o compartidas, con historial de cambios, fecha límite obligatoria si la lista lo pide, y transferir o abandonar listas. |
| ✅ **Tareas** | Estados, fechas, varios responsables, búsqueda rápida y una papelera que guarda lo borrado 30 días. |
| ✉️ **Invitaciones** | Por usuario o por correo: aceptar, rechazar, cancelar y expulsar. Solo el propietario decide. |
| 🔔 **Avisos y correo** | Avisos de asignación, vencimiento e invitación, también por correo si la persona los activa. |
| 📊 **Resumen y estadísticas** | El panel de Inicio, «mis tareas» de todas las listas y la evolución semanal. |
| ⏰ **Mantenimiento diario** | Cada día vacía la papelera antigua y envía los avisos de tareas vencidas. |

**45 rutas** documentadas en `/docs` (OpenAPI) y en el contrato de la API.

## Seguridad, de serie

- **Contraseñas** cifradas con **Argon2id**. Nunca se guardan ni se registran tal cual.
- **Sesiones** con cookie opaca `HttpOnly` y `Secure`, guardada en la base de datos, de 7 días como máximo. Cambiar la contraseña cierra las demás sesiones.
- **CSRF y CORS:** solo se aceptan cambios desde el dominio de TaskIn.
- **Límite de intentos** en el inicio de sesión y la recuperación de contraseña (429).
- **Sin pistas para curiosos:** la recuperación responde igual, y tarda lo mismo, exista o no la cuenta. Así no se puede averiguar qué correos están registrados.
- **Acceso por pertenencia:** cada consulta filtra por las listas de las que eres miembro. Nadie ve lo que no es suyo.
- **Cabeceras de seguridad** en todas las respuestas, y la API con una CSP que lo prohíbe todo y `no-store`.
- **Datos en Europa:** la API y la base de datos funcionan en Frankfurt.

---

## Para desarrolladores

### Tecnologías

Python 3.14, FastAPI 0.162.7, Uvicorn 0.54.0, SQLAlchemy 2.1.8, Psycopg 3.3.9, Alembic 1.20.1, pydantic-settings 2.16.3, pwdlib (Argon2), y pytest 9.2.0 con pytest-bdd 9.0.1. Base de datos: **PostgreSQL 18**, Neon en producción.

### Puesta en marcha

Necesitas Python 3.14 y PostgreSQL 18 con dos bases vacías, `taskin_dev` y `taskin_test`, y un rol sin privilegios de superusuario con permisos sobre ambas. También puedes usar una rama de Neon para desarrollar.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env          # y sustituye los marcadores
python -m alembic upgrade head       # crea las tablas en DATABASE_URL
python -m uvicorn app.main:app --reload
```

La API queda en `http://localhost:8000/api/v1`, y la documentación interactiva en `/docs`. Las peticiones que cambian datos deben llevar un `Origin` igual a `FRONTEND_ORIGIN` (CSRF). Para probarlas desde `/docs`, pon `DOCS_ORIGIN=http://localhost:8000`, solo en desarrollo.

<details>
<summary><strong>Variables de entorno</strong></summary>

Todas están explicadas en `.env.example`. **Nunca subas `.env` ni escribas credenciales reales en documentos.**

| Variable | Para qué sirve |
|---|---|
| `DATABASE_URL` | Base de la aplicación. En Neon, la URL **con pooler**. |
| `DATABASE_URL_UNPOOLED` | Solo Neon: conexión directa, la que usan las migraciones. |
| `TEST_DATABASE_URL` | Base `taskin_test` para las pruebas. Siempre un PostgreSQL local, nunca Neon. |
| `FRONTEND_ORIGIN` | Dominio del frontend (CORS y CSRF). Por defecto `http://localhost:3000`. |
| `COOKIE_SECURE` | `true` en producción (cookie solo por HTTPS). |
| `EMAIL_BACKEND` | `console`: los correos se escriben en el registro. `smtp`: se envían de verdad. |
| `EMAIL_SEND_MODE` | `background` (por defecto) o `inline`, que en Vercel es obligatorio. |
| `EMAIL_FROM`, `SMTP_*` | Remitente y servidor SMTP (host, puerto, `starttls`/`ssl`/`none`, usuario y contraseña). |
| `CRON_SECRET` | Activa las rutas `/jobs/*` de las tareas diarias. Sin él, no existen. |
| `CLIENT_IP_HEADER` | En Vercel, `x-forwarded-for`: la IP real para el límite de intentos. |
| `DOCS_ORIGIN` | Solo desarrollo: permite cambiar datos desde `/docs`. |
| `DATABASE_DENYLIST` | Otras bases de tu equipo que TaskIn nunca debe tocar. `postgres` siempre está bloqueada. |

Para ver los correos en local sin un proveedor real, usa [Mailpit](https://mailpit.axllent.org): `EMAIL_BACKEND=smtp`, `SMTP_PORT=1025`, `SMTP_SECURITY=none`, y la bandeja en `http://localhost:8025`.
</details>

### Pruebas

```powershell
python -m pytest                       # todas (las de integración necesitan PostgreSQL)
python -m pytest -m "not integration"  # sin base de datos
```

**Calidad (2026-12-01):** pasan las 546 pruebas (unitarias, de integración, de API y escenarios Gherkin). GitHub Actions las repite en cada cambio contra un PostgreSQL 18 temporal. Las pruebas nunca envían correos ni usan las migraciones: crean las tablas en esquemas temporales de `taskin_test`.

<details>
<summary><strong>Migraciones</strong></summary>

Alembic toma la URL de `DATABASE_URL_UNPOOLED` si existe, y si no, la de `DATABASE_URL`.

| Migración | Qué añade |
|---|---|
| `0001` | Las seis tablas iniciales |
| `0002` | Sesiones (`user_sessions`) |
| `0003` | Verificación del correo e historial (`activities`) |
| `0004` | Papelera, eliminación de cuenta y ajustes |

```powershell
python -m alembic upgrade head    # aplica las migraciones
python -m alembic current         # revisión aplicada: 0004 (head)
python -m alembic check           # "No new upgrade operations detected."
```

`tests/test_migrations.py` comprueba que crean lo mismo que los modelos y que se pueden deshacer.
</details>

<details>
<summary><strong>Despliegue en Vercel</strong></summary>

El backend y el frontend son **dos proyectos de Vercel**, uno por repositorio. Vercel detecta FastAPI en `app/main.py` y usa Python 3.14 (`.python-version`). `vercel.json` fija la región de Frankfurt (`fra1`, la misma que Neon) y dos tareas diarias, en hora UTC: vaciar la papelera (03:00) y los avisos de tareas vencidas (07:00). Vercel las lanza con `Authorization: Bearer <CRON_SECRET>`.

En producción: `DATABASE_URL` (Neon con pooler, rama `production`), `FRONTEND_ORIGIN`, `COOKIE_SECURE=true`, `CRON_SECRET`, `CLIENT_IP_HEADER=x-forwarded-for`, y el correo con `EMAIL_BACKEND=smtp`, `EMAIL_SEND_MODE=inline` y los `SMTP_*` (Gmail: `smtp.gmail.com`, 587, `starttls` y una contraseña de aplicación).

Las migraciones no se ejecutan en Vercel: se aplican desde un equipo contra la rama `production`. **Ramas de Neon:** `production` es solo para la web publicada. Para desarrollar se usa `dev` (`neon checkout dev` escribe sus URLs en `.env`).
</details>

<details>
<summary><strong>Estructura del proyecto</strong></summary>

```
app/core/       configuración, errores, seguridad, CSRF, límite de intentos, correo, cabeceras
app/db/         base, sesión y comprobaciones de conexión
app/models/     modelos ORM
app/schemas/    entrada y salida de la API (Pydantic)
app/routers/    auth, me, lists, tasks, invitations, notifications, dashboard, trash, search, jobs
app/services/   reglas de negocio
app/jobs/       tareas diarias (due_emails, purge_trash)
alembic/        migraciones 0001 a 0004
tests/          unitarias, integración, API y Gherkin
```
</details>

### Documentación

Este repositorio no incluye documentación técnica (petición de la profesora, ADR-0002). Toda está en la carpeta independiente **TaskIn-Documentation**: `11-backend/` (arquitectura, contrato de la API, base de datos, seguridad y pruebas) y el resto de carpetas (requisitos, flujos, dominio, diseño y decisiones).
