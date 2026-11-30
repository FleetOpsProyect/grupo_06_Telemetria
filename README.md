# FleetOps — Telemetría y Rutas (Grupo 06)

Proyecto académico de **Desarrollo de Software III** (código 750027C), Universidad del Valle.

Microservicio FastAPI bajo **Clean Architecture** para el ecosistema **FleetOps**, encargado del ciclo de vida de los recorridos operativos, simulación geoespacial (Haversine), consulta autenticada del conductor e historial gerencial, con persistencia en **PostgreSQL 16** y mensajería asíncrona en **AWS SNS/SQS**.

[![CI](https://github.com/FleetOpsProyect/grupo_06_Telemetria/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/FleetOpsProyect/grupo_06_Telemetria/actions/workflows/ci.yml)
[![CD](https://github.com/FleetOpsProyect/grupo_06_Telemetria/actions/workflows/cd.yml/badge.svg?branch=main)](https://github.com/FleetOpsProyect/grupo_06_Telemetria/actions/workflows/cd.yml)
[![Quality Gate](https://sonarcloud.io/api/project_badges/measure?project=FleetOpsProyect_grupo_06_Telemetria&metric=alert_status)](https://sonarcloud.io/dashboard?id=FleetOpsProyect_grupo_06_Telemetria)
[![Coverage](https://sonarcloud.io/api/project_badges/measure?project=FleetOpsProyect_grupo_06_Telemetria&metric=coverage)](https://sonarcloud.io/dashboard?id=FleetOpsProyect_grupo_06_Telemetria)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

---

## Alcance del microservicio

El servicio gestiona el ciclo de vida de una ruta: inicio, consulta del conductor, finalización con cálculo de distancia, interrupción por incidente grave y consultas paginadas de auditoría. Consume el microservicio de **Asignaciones** de forma síncrona (REST + Circuit Breaker) y publica eventos vía **Transactional Outbox** hacia **AWS SNS/SQS** para **Asignaciones**, **Vehículos**, **Combustible** y **Reportes Operativos**.

### Historias de usuario

| HU | Descripción | Endpoint / Consumidor | Tipo | Estado |
| :--- | :--- | :--- | :--- | :---: |
| HU-01 | Iniciar ruta asociada a una asignación | `POST /route/start` | Síncrono REST + Outbox | ✅ |
| HU-02 | Consultar ruta activa e historial propio del conductor (JWT + Anti-IDOR) | `GET /route/assignment/{asignacion_id}`, `GET /route` | Síncrono REST (solo lectura) | ✅ |
| HU-03 | Finalizar ruta y calcular distancia (Haversine) | `POST /route` | Síncrono REST + Outbox | ✅ |
| HU-04 | Interrumpir ruta por incidente grave | Consumidor SQS `q.telemetria` | Asíncrono + Outbox | ✅ |
| HU-05 | Consultar rutas (listado paginado y detalle por ID) | `GET /route`, `GET /route/{route_id}` | Síncrono REST | ✅ |
| HU-06 | Health check para probes y balanceador | `GET /health` | Público | ✅ |

### Endpoints oficiales (DAS v3 §10.2)

| Método | Ruta | HU | Autenticación | Rol | Timeout | Nota |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `POST` | `/route/start` | HU-01 | JWT Bearer | `CONDUCTOR` | `2.0 s` | Valida `GET /asignaciones/{id}` con Circuit Breaker (5 fallos / 30 s) y publica `route_started_event` |
| `POST` | `/route` | HU-03 | JWT Bearer | `CONDUCTOR` | `2.0 s` | Simulación Haversine; publica `route_completed_event` vía Outbox |
| `GET` | `/route` | HU-05 / HU-02 | JWT Bearer | `GERENCIA / ADMIN` o `CONDUCTOR` | `1.0 s` | Paginado y filtrable; con rol `CONDUCTOR` se restringe automáticamente al `conductor_id` del JWT |
| `GET` | `/route/assignment/{asignacion_id}` | HU-02 | JWT Bearer | `CONDUCTOR` | `1.0 s` | Solo lectura en BD local; `403 ACCESO_DENEGADO` Anti-IDOR si pertenece a otro conductor |
| `GET` | `/route/{route_id}` | HU-05 | JWT Bearer | `GERENCIA / ADMIN` | `1.0 s` | Detalle completo con `origen` y `destino`; `404 RUTA_NO_ENCONTRADA` si no existe |
| `GET` | `/health` | HU-06 | Público | Ninguno | `150 ms` | Sondea PostgreSQL y AWS SNS/SQS; `503 SERVICIO_DEGRADADO` si alguna dependencia cae |

---

## Estructura del proyecto (Clean Architecture)

```text
grupo_06_Telemetria/
├── app/
│   ├── core/                  # Configuración, excepciones, logging, Circuit Breaker y JWT
│   ├── domain/                # Entidades puras (Route, Coordinate, TravelPlan), eventos y puertos
│   ├── application/           # DTOs Pydantic y servicios de casos de uso (HU-01..HU-05)
│   ├── infrastructure/        # PostgreSQL (SQLAlchemy), cliente HTTP Asignaciones y AWS SNS/SQS
│   ├── presentation/          # Routers REST, IoC, middlewares y manejador global de errores
│   └── main.py                # Fábrica de aplicación FastAPI y ciclo de vida de workers
├── deploy/                    # docker-compose.prod.yml y plantilla .env.prod.example para EC2
├── docs/                      # Contexto, backlog, DAS, contratos y diagramas
├── tests/                     # Suite unitaria y de integración (SQLite en memoria + moto AWS)
├── .github/workflows/         # Pipelines CI (ci.yml) y CD a AWS EC2 (cd.yml)
├── docker-compose.yml         # Stack local completo (Dockerfile FastAPI + PostgreSQL + pgAdmin)
├── Dockerfile                 # Imagen multi-stage no-root para producción
└── pyproject.toml             # Dependencias y configuración de Ruff, Mypy y Pytest
```

---

## Ejecución rápida con Docker Compose

`docker-compose.yml` construye automáticamente la imagen del microservicio desde el `Dockerfile` y levanta **FastAPI + PostgreSQL 16 + pgAdmin** en un solo comando:

```bash
# (Opcional) Crear archivo .env a partir de la plantilla
cp .env.example .env

# Construir el Dockerfile y levantar todo el stack local (API, PostgreSQL y pgAdmin)
docker compose up --build

# O en segundo plano
docker compose up --build -d
```

| Servicio | Contenedor | URL / Puerto | Credenciales por defecto / Verificación |
| :--- | :--- | :--- | :--- |
| **API Telemetría (`Dockerfile`)** | `fleetops_telemetria_app` | `http://localhost:8000` | Swagger: `http://localhost:8000/docs` · Health: `GET /health` |
| **PostgreSQL 16** | `fleetops_telemetria_db` | `localhost:5432` *(configurable vía `POSTGRES_PORT`)* | DB: `telemetria_db` · User: `telemetria_user` · Pass: `telemetria_password` |
| **pgAdmin 4** | `fleetops_telemetria_pgadmin` | `http://localhost:5050` | Email: `admin@fleetops.local` · Pass: `admin123` *(Host BD interno: `postgres`, Puerto: `5432`)* |

Comandos útiles:
```bash
docker compose ps                         # Ver estado de contenedores
docker compose logs -f telemetria-service # Ver logs en vivo de la API
docker compose down                       # Detener conservando datos del volumen
docker compose down -v                    # Detener y limpiar volúmenes (BD desde cero)
```

---

## Desarrollo local y pruebas

### Requisitos previos
* Python 3.12+
* Docker y Docker Compose

### Instalación, pruebas y linters
```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# Linters y type-checking
ruff check .
ruff format --check .
mypy app

# Tests unitarios e integración con cobertura (mínimo 80%)
pytest --cov=app --cov-report=term-missing
```

---

## Modelo de datos y mensajería (AWS SNS/SQS)

### Tablas PostgreSQL (5 tablas del modelo relacional)
| Tabla | Propósito |
| :--- | :--- |
| `routes` | Historial inmutable de recorridos (`IN_PROGRESS`, `COMPLETED`, `INTERRUPTED`) con índices compuestos |
| `outbox_events` | Patrón **Transactional Outbox** (`PENDING` / `PUBLISHED` / `FAILED`) hacia AWS SNS |
| `processed_events` | Deduplicación idempotente (**Idempotent Consumer**) para eventos consumidos desde SQS |
| `events` | Bitácora auditable de eventos entrantes (`INCOMING`) y salientes (`OUTGOING`) |
| `logs` | Auditoría estructurada de operaciones, resultados y errores (`DEBUG`, `INFO`, `WARN`, `ERROR`) |

### Eventos AWS SNS/SQS (DAS v3 §10.1)
| Evento | Dirección | Canal | `routing_key` |
| :--- | :--- | :--- | :--- |
| `route_started_event` | Publicado (Outbox) | Tópico SNS `fleetops-eventos` | `telemetria.ruta.iniciada` |
| `route_completed_event` | Publicado (Outbox) | Tópico SNS `fleetops-eventos` | `telemetria.ruta.finalizada` |
| `severe_incident_reported_event` | Consumido (Idempotente) | Cola SQS `q.telemetria` → DLQ `q.telemetria.dlq` | — |

---

## CI/CD

| Evento | Pipeline | Qué ejecuta |
| :--- | :--- | :--- |
| PR → `develop` o `main` | [ci.yml](.github/workflows/ci.yml) | `ruff check`, `ruff format --check`, `mypy app`, `pytest --cov=app` y Quality Gate en SonarCloud |
| Merge a `main` | [cd.yml](.github/workflows/cd.yml) | Build + push a Docker Hub (`sha-<commit>` + `latest`), despliegue por SSH/SCP en AWS EC2 y verificación de `/health` |

---

## Equipo

* Sara Julissa Hernández — `202610102`
* Ana Sofía Cantillo Bolaños — `202610112`
* Juan David Rincón — `202342032`
* Samuel Arenas Valencia — `202341928`
* Miguel Ángel Castillo — `202341975`
* Juan Esteban Pereira — `202569259`

**Curso:** Desarrollo de Software III (`750027C`) — Profesor: Manuel Alejandro Pastrana Pardo, PhD.

## Licencia

Released under the MIT License. See [LICENSE](LICENSE) for details.
