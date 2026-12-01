# Contratos de API REST, Eventos y Modelo de Datos

Este documento define los contratos de interfaz REST, las especificaciones de eventos sobre **AWS SNS/SQS** y el esquema relacional del microservicio **Telemetría y Rutas** (`grupo_06_Telemetria`). Su fuente de verdad es la sección **10. Especificación Técnica** del Documento de Arquitectura de Software (**DAS v3**, 19/11/2026): **10.1 Tabla de eventos**, **10.2 Tabla de endpoints** (incluyendo configuración y reglas transversales del API Gateway) y **10.3 Modelo relacional**.

---

## 1. Catálogo de Errores Estandarizados

Todos los errores retornados por la API REST siguen la misma estructura JSON:

```json
{
  "codigo": "CODIGO_ERROR",
  "mensaje": "Descripción legible del error",
  "errores": [
    {
      "campo": "nombre_campo",
      "detalle": "Razón del fallo de validación"
    }
  ]
}
```

| Código | HTTP Status | Causa | Mensaje sugerido |
| :--- | :--- | :--- | :--- |
| `DATOS_INVALIDOS` | `400 Bad Request` | Campo requerido ausente, vacío o fuera de rango. | `"El campo <campo> es obligatorio"` o detalle en `errores`. |
| `JSON_INVALIDO` | `400 Bad Request` | El cuerpo de la petición no es un JSON bien formado. | `"El formato del cuerpo JSON es inválido"` |
| `NO_AUTENTICADO` | `401 Unauthorized` | Token JWT ausente, inválido o expirado. | `"Se requiere un token JWT válido para acceder a esta ruta"` |
| `ACCESO_DENEGADO` | `403 Forbidden` | Rol insuficiente o intento de acceder a rutas de otro conductor (Anti-IDOR). | `"No tiene permisos para consultar rutas de otro conductor"` |
| `ASIGNACION_NO_ENCONTRADA` | `404 Not Found` | La asignación no existe en el MS Asignaciones (HU-01). | `"No existe una asignación con id <asignacion_id>"` |
| `ASIGNACION_NO_PENDIENTE` | `409 Conflict` | La asignación no está en estado `PENDIENTE`. | `"La asignación no se encuentra en estado PENDIENTE para iniciar ruta"` |
| `RUTA_DUPLICADA` | `409 Conflict` | Ya existe una ruta asociada a esa asignación. | `"Ya existe una ruta registrada para la asignación <asignacion_id>"` |
| `RUTA_NO_ENCONTRADA` | `404 Not Found` | No existe la ruta (por `id` o por `asignacion_id`). | `"No existe una ruta asociada a <id o asignacion_id>"` |
| `ESTADO_RUTA_INVALIDO` | `409 Conflict` | La ruta no está `EN_CURSO` al intentar finalizarla. | `"La ruta no se encuentra en estado EN_CURSO para ser finalizada"` |
| `DEPENDENCIA_NO_DISPONIBLE` | `503 Service Unavailable` | Timeout (`2.0 s`) o Circuit Breaker abierto hacia Asignaciones. | `"No fue posible validar la asignación, intente nuevamente"` |
| `SERVICIO_NO_DISPONIBLE` | `503 Service Unavailable` | Fallo de la base de datos PostgreSQL de Telemetría. | `"Servicio de persistencia no disponible"` |
| `SERVICIO_DEGRADADO` | `503 Service Unavailable` | Fallo del sondeo de BD o de AWS SNS/SQS en `/health`. | `"Dependencias de infraestructura no disponibles"` |

---

## 2. Endpoints REST (DAS v3 §10.2)

### 2.1. Tabla de Endpoints

| Método | Ruta / Endpoint | Historia | Descripción | Respuestas HTTP |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/route/start` | HU-01 | Inicia el recorrido de una ruta asociada a una asignación operativa previa validación de estado. | `201 Created`, `400 Bad Request`, `404 Not Found`*, `409 Conflict`, `503 Service Unavailable` |
| `POST` | `/route` | HU-03 | Finaliza una ruta activa, calcula distancia recorrida y registra métricas finales. | `200 OK`, `400 Bad Request`, `404 Not Found`, `409 Conflict`, `503 Service Unavailable` |
| `GET` | `/route` | HU-05 *(y HU-02)* | Listado paginado de rutas con filtros por estado, asignación, vehículo y fechas. | `200 OK`, `400 Bad Request`, `503 Service Unavailable` |
| `GET` | `/route/{id}` | HU-05 | Obtiene el detalle específico de una ruta mediante su identificador único UUID. | `200 OK`, `404 Not Found`, `503 Service Unavailable` |
| `GET` | `/route/assignment/{asignacion_id}` | HU-01 / HU-03 *(y HU-02)* | El conductor consulta la ruta (en curso o finalizada) asociada a su asignación. | `200 OK`, `404 Not Found`, `503 Service Unavailable` |
| `GET` | `/health` | HU-06 | Endpoint público de verificación de salud del microservicio, base de datos y broker. | `200 OK`, `503 Service Unavailable` |

*\* `404 Not Found` (`ASIGNACION_NO_ENCONTRADA`) requerido por el criterio 2 de HU-01 cuando Asignaciones no encuentra la asignación.*

### 2.2. Configuración en API Gateway

| Ruta / Endpoint | Tipo | Gateway Auth | Rol | Timeout | Observación |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `POST /route/start` | Síncrono REST | JWT Cognito (obligatorio) | `CONDUCTOR` | `2.0 s` hacia Asignaciones | Dependencia síncrona `GET /asignaciones/{id}`; Circuit Breaker 5 fallos / 30 s. |
| `POST /route` | Síncrono REST | JWT Cognito (obligatorio) | `CONDUCTOR` | `2.0 s` (autocontenido) | Simulación Haversine; patrón Transactional Outbox. |
| `GET /route` | Síncrono REST | JWT Cognito (obligatorio) | `GERENCIA / ADMINISTRADOR DE FLOTA` *(y `CONDUCTOR` filtrado por JWT en HU-02)* | `1.0 s` (Reportes) | Paginado; filtros por estado, asignación, vehículo y fechas. |
| `GET /route/{id}` | Síncrono REST | JWT Cognito (obligatorio) | `GERENCIA / ADMINISTRADOR DE FLOTA` | `1.0 s` (Reportes) | `404 RUTA_NO_ENCONTRADA` si no existe. |
| `GET /route/assignment/{asignacion_id}` | Síncrono REST | JWT Cognito (obligatorio) | `CONDUCTOR` | `1.0 s` | `404` si no existe ruta para la asignación (`403` Anti-IDOR si es de otro conductor). |
| `GET /health` | Síncrono REST | Público (Sin token) | `N/A` | `150 ms` | Probes de Kubernetes/Docker y balanceador AWS; `503 SERVICIO_DEGRADADO`. |

### 2.3. Reglas Transversales del Gateway

| Regla | Configuración | Origen |
| :--- | :--- | :--- |
| **Autenticación** | Cognito Authorizer en todas las rutas excepto `/health`. | Manual de Desarrollo v0.2 §4.5 (HU-06.1) |
| **Validación de payload** | Modelos de request en el Gateway + Pydantic en el servicio. | HU-01.1, HU-03.1, HU-05.1 |
| **Formato de error** | Código + mensaje sugerido para respuestas `400`, `404`, `409`, `503`; `200`/`201` siguen el contrato de éxito de cada HU. | Manejador global de excepciones |
| **Trazabilidad** | Header de correlación (`X-Correlation-Id`) propagado a los logs `INFO`/`ERROR`. | HU-01, HU-02, HU-03, HU-04, HU-05 |
| **Idempotencia** | Validación de `evento_id` contra `eventos_procesados` antes de procesar; si ya existe, ACK sin cambios en BD ni emisión de eventos. | HU-02.5, HU-04.3 |
| **Reintentos y DLQ** | Ante fallo de persistencia local: 3 reintentos con espera creciente; si persiste, desvío a `q.telemetria.dlq` y log `ERROR`. Mensajes inválidos o incompletos van a la DLQ sin reintentos. | HU-02.1, HU-02.7, HU-04.2, HU-04.7 |
| **Resiliencia de dependencias** | Timeout configurable por variable de entorno (inicial `2 s`) hacia Asignaciones; Circuit Breaker abre tras 5 fallos consecutivos durante `30 s` y responde `503 DEPENDENCIA_NO_DISPONIBLE`. | HU-01.7 |
| **Healthcheck no intrusivo** | Ejecución `< 150 ms`, sin dejar conexiones abiertas en el pool de BD ni saturar el broker; sondeo con timeout de `1.0 s` por dependencia. | HU-06.2, HU-06.3, HU-06.6 |
| **Frontera de responsabilidades** | Sin llamadas salientes desde consumidores asíncronos; el servicio no muta el estado de otros microservicios, solo publica eventos. | HU-01.9, HU-02.4, HU-04.8 |

---

### 2.4. Iniciar Ruta — `POST /route/start` (HU-01)

Inicia formalmente un recorrido fijando la salida en el Centro de Operaciones de FleetCorp (`3.4516, -76.5320`). El frontend **no** envía coordenadas.

* **Headers:** `Content-Type: application/json`, `Authorization: Bearer <jwt_token>`
* **Solicitud:**
  ```json
  {
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479"
  }
  ```
* **Respuesta `201 Created`:**
  ```json
  {
    "id": "c9bf9e57-1685-4c89-bafb-ff5af830be8a",
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "vehiculo_id": "a3bb189e-8bf9-3888-9912-ace4e6543001",
    "conductor_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "estado": "EN_CURSO",
    "hora_inicio": "2026-10-29T08:00:00Z",
    "origen_latitud": 3.4516,
    "origen_longitud": -76.5320
  }
  ```
* **Errores:**
  * `400`: `DATOS_INVALIDOS` / `JSON_INVALIDO`.
  * `404`: `ASIGNACION_NO_ENCONTRADA`.
  * `409`: `ASIGNACION_NO_PENDIENTE` / `RUTA_DUPLICADA`.
  * `503`: `DEPENDENCIA_NO_DISPONIBLE` (Circuit Breaker hacia Asignaciones) / `SERVICIO_NO_DISPONIBLE` (BD local).
* **Efecto asíncrono:** publica `route_started_event` en AWS SNS (ver §3.5).

---

### 2.5. Finalizar Ruta — `POST /route` (HU-03)

Cierra la ruta activa, calcula la distancia con la fórmula de Haversine (redondeo a 2 decimales, mínimo `0.50 km` si la duración es menor a 1 minuto) y propaga el kilometraje. Si no se envían coordenadas de destino, el servidor genera un destino simulado en un radio de 5 a 25 km.

* **Headers:** `Content-Type: application/json`, `Authorization: Bearer <jwt_token>`
* **Solicitud:**
  ```json
  {
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "destino_latitud": 3.4372,
    "destino_longitud": -76.5225
  }
  ```
* **Respuesta `200 OK`:**
  ```json
  {
    "id": "c9bf9e57-1685-4c89-bafb-ff5af830be8a",
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "estado": "FINALIZADA",
    "hora_inicio": "2026-10-29T08:00:00Z",
    "hora_fin": "2026-10-29T10:30:00Z",
    "distancia_recorrida_km": 18.45,
    "origen": {
      "latitud": 3.4516,
      "longitud": -76.5320
    },
    "destino": {
      "latitud": 3.4372,
      "longitud": -76.5225
    }
  }
  ```
* **Errores:**
  * `400`: `DATOS_INVALIDOS` / `JSON_INVALIDO`.
  * `404`: `RUTA_NO_ENCONTRADA`.
  * `409`: `ESTADO_RUTA_INVALIDO` (la ruta ya estaba `FINALIZADA` o `INTERRUMPIDA`).
  * `503`: `SERVICIO_NO_DISPONIBLE`.
* **Efecto asíncrono:** inserta `route_completed_event` en `outbox_eventos` en la misma transacción y el worker lo publica en AWS SNS. Si SNS no está disponible, la respuesta `200 OK` no falla.

---

### 2.6. Listado Paginado — `GET /route` (HU-05 / HU-02, Proceso 6)

Consultado por Gerencia, MS Reportes Operativos (agregación *Scatter-Gather* para KPIs) y por el Conductor autenticado (cuando el JWT tiene rol `CONDUCTOR`, se restringe automáticamente al `conductor_id` del token).

* **Headers:** `Authorization: Bearer <jwt_token>`
* **Query params opcionales:** `asignacion_id`, `vehiculo_id`, `estado` (`EN_CURSO` | `FINALIZADA` | `INTERRUMPIDA`), `fecha_desde` y `fecha_hasta` (`AAAA-MM-DD`), `page` (≥ 0, por defecto `0`) y `size` (1 a 100, por defecto `20`).
* **Respuesta `200 OK`** (orden descendente estable por `hora_inicio`; si no hay resultados devuelve `contenido: []` y `total: 0`, nunca `404`):
  ```json
  {
    "contenido": [
      {
        "id": "c9bf9e57-1685-4c89-bafb-ff5af830be8a",
        "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
        "vehiculo_id": "a3bb189e-8bf9-3888-9912-ace4e6543001",
        "estado": "FINALIZADA",
        "hora_inicio": "2026-10-29T08:00:00Z",
        "hora_fin": "2026-10-29T10:30:00Z",
        "distancia_recorrida_km": 18.45
      }
    ],
    "page": 0,
    "size": 20,
    "total": 1
  }
  ```
* **Errores:** `400 DATOS_INVALIDOS`, `401 NO_AUTENTICADO`, `503 SERVICIO_NO_DISPONIBLE`.
* **Rendimiento:** `< 1.0 s`, respaldado por el índice `(estado, hora_inicio)`.

---

### 2.7. Detalle de Ruta por ID — `GET /route/{id}` (HU-05)

* **Headers:** `Authorization: Bearer <jwt_token>`
* **Respuesta `200 OK`:**
  ```json
  {
    "id": "c9bf9e57-1685-4c89-bafb-ff5af830be8a",
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "vehiculo_id": "a3bb189e-8bf9-3888-9912-ace4e6543001",
    "conductor_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "estado": "FINALIZADA",
    "hora_inicio": "2026-10-29T08:00:00Z",
    "hora_fin": "2026-10-29T10:30:00Z",
    "distancia_recorrida_km": 18.45,
    "origen": { "latitud": 3.4516, "longitud": -76.5320 },
    "destino": { "latitud": 3.4372, "longitud": -76.5225 }
  }
  ```
* **Errores:** `404 RUTA_NO_ENCONTRADA`, `503 SERVICIO_NO_DISPONIBLE`.

---

### 2.8. Consultar Ruta por Asignación — `GET /route/assignment/{asignacion_id}` (HU-01 / HU-02 / HU-03)

Permite al conductor consultar la ruta (`EN_CURSO`, `FINALIZADA` o `INTERRUMPIDA`) asociada a su asignación específica contra la base de datos local (solo lectura, con aislamiento Anti-IDOR por JWT).

* **Headers:** `Authorization: Bearer <jwt_token>`
* **Respuesta `200 OK`** (ruta en curso: `hora_fin`, `distancia_recorrida_km` y `destino` en `null`):
  ```json
  {
    "id": "c9bf9e57-1685-4c89-bafb-ff5af830be8a",
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "vehiculo_id": "a3bb189e-8bf9-3888-9912-ace4e6543001",
    "conductor_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "estado": "EN_CURSO",
    "hora_inicio": "2026-10-29T08:00:00Z",
    "hora_fin": null,
    "distancia_recorrida_km": null,
    "origen": { "latitud": 3.4516, "longitud": -76.5320 },
    "destino": null
  }
  ```
* **Errores:** `400 DATOS_INVALIDOS`, `401 NO_AUTENTICADO`, `403 ACCESO_DENEGADO`, `404 RUTA_NO_ENCONTRADA`, `503 SERVICIO_NO_DISPONIBLE`.

---

### 2.9. Salud y Diagnóstico — `GET /health` (HU-06)

Endpoint público para el AWS ALB y el orquestador de contenedores. **No requiere JWT.**

* **Sondeo activo (timeout de 1.0 s por dependencia; respuesta total < 150 ms):**
  * PostgreSQL: `SELECT 1`.
  * AWS SNS/SQS: verificación de acceso al tópico `fleetops-events` (`fleetops-eventos`) y a la cola `q.telemetria`.
* **Respuesta `200 OK`:**
  ```json
  {
    "status": "UP",
    "database": "UP",
    "broker": "UP",
    "timestamp": "2026-10-29T16:27:00Z"
  }
  ```
* **Respuesta `503 Service Unavailable`** (`SERVICIO_DEGRADADO`):
  ```json
  {
    "status": "DOWN",
    "database": "DOWN",
    "broker": "UP",
    "timestamp": "2026-10-29T16:27:00Z"
  }
  ```

---

## 3. Contratos de Mensajería y Eventos — AWS SNS/SQS (DAS v3 §10.1)

### 3.1. Infraestructura de Mensajería

| Recurso | Servicio AWS | Uso |
| :--- | :--- | :--- |
| `fleetops-telemetria_events` / `fleetops-events` *(prod: `arn:aws:sns:us-east-2:381999184349:fleetops-eventos`)* | Tópico **SNS** | Telemetría publica los **dos únicos eventos salientes**: `route_started_event` y `route_completed_event`. Los suscriptores de cada microservicio reciben los eventos en sus propias colas. |
| `q.telemetria` | Cola **SQS** | Cola propia de Telemetría, suscrita al tópico SNS. De aquí se consume `severe_incident_reported_event`. |
| `q.telemetria.dlq` | Cola **SQS** (DLQ) | Recibe los mensajes malformados (sin reintentos) y los que fallan tras los reintentos configurados. |

> [!IMPORTANT]
> Las URLs/ARNs del tópico y de las colas, la región y las credenciales/rol IAM se leen **siempre de variables de entorno**; nunca se escriben en el código.

### 3.2. Tabla de Eventos (DAS v3 §10.1)

| Nombre del Evento | Tipo | Canal / Tópico / Cola | Origen / Destino | Descripción y Patrón | Dead Letter Queue (DLQ) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `route_started_event` | Publicado | `fleetops-telemetria_events` (AWS SNS) | Telemetría → Asignaciones / Vehículos / Combustible / Reportes operativos | Notifica el inicio formal del recorrido. Publicado mediante **Transactional Outbox** (almacena en `outbox_eventos` dentro de la transacción ACID) hacia el tópico AWS SNS `fleetops-events`. Combustible y Reportes guardan la información mediante **Event-Carried State Transfer**. | N/A (Gestionado por suscriptores) |
| `route_completed_event` | Publicado | `fleetops-telemetria_events` (AWS SNS) | Telemetría → Vehículos / Asignaciones / Combustible / Reportes operativos | Notifica la conclusión (`FINALIZADA`) o interrupción (`INTERRUMPIDA`) del trayecto con la distancia recorrida. Usa **Transactional Outbox**. Combustible y Reportes actualizan la información mediante **Event-Carried State Transfer**. | N/A (Gestionado por suscriptores) |
| `severe_incident_reported_event` | Consumido | `q.telemetria` (AWS SQS) | Incidentes → Telemetría | Indica la interrupción por incidente grave. Procesado mediante **Idempotent Consumer** (registro de `evento_id` en `eventos_procesados`) y **Tolerant Reader**. | `q.telemetria.dlq` (AWS SQS) |

### 3.3. Componentes de Infraestructura y Patrones de Resiliencia

* **Transactional Outbox:** almacena eventos en la tabla local `outbox_eventos` dentro de la misma transacción ACID de la base de datos. Un proceso en segundo plano los publica hacia el tópico de AWS SNS (`fleetops-events`), garantizando entrega **al menos una vez** (*at-least-once delivery*) incluso si el servicio de mensajería no está disponible al momento del cambio de estado.
* **Idempotent Consumer (Inbox):** garantiza el procesamiento **exactamente una vez** a nivel de aplicación mediante el registro del identificador único del evento (`evento_id`) en `eventos_procesados`. Si se recibe un mensaje duplicado, se descarta silenciosamente enviando confirmación manual (`DeleteMessage` en SQS) sin reejecutar la lógica de negocio.
* **Tolerant Reader:** del mensaje entrante solo se exigen `evento_id`, `tipo_evento` y `asignacion_id`; los demás campos adicionales se ignoran sin error.
* **Dead Letter Queue:** los mensajes con JSON inválido o incompletos van a `q.telemetria.dlq` sin reintentos; los fallos transitorios de BD se reintentan hasta 3 veces con espera creciente antes de ir a la DLQ.

---

### 3.4. Sobre Estándar (*Event Envelope*)

Todos los eventos emitidos y consumidos comparten esta estructura:

| Campo | Tipo | Descripción |
| :--- | :--- | :--- |
| `evento_id` | `string` (UUID v4) | Identificador único del evento; clave de idempotencia. |
| `tipo_evento` | `string` | `route_started_event`, `route_completed_event` o `severe_incident_reported_event`. |
| `origen` | `string` | Servicio emisor (`fleetops-telemetria` para los eventos propios). |
| `timestamp` | `string` (ISO-8601 UTC) | Momento en que ocurrió el evento. |
| `version` | `string` | Versión del esquema del evento (`1.0`). |
| `payload` | `object` | Datos específicos del evento. |

---

### 3.5. Eventos Publicados por Telemetría (Únicos 2 Eventos Salientes)

#### A. `route_started_event` (HU-01)
* **Se publica cuando:** se confirma en la BD local el inicio de la ruta (`POST /route/start`).
* **Consumidores:** Asignaciones (cambia la asignación a `EN_CURSO`), Vehículos, Combustible y Reportes Operativos (*Event-Carried State Transfer*).

```json
{
  "evento_id": "3b29a1f4-90e8-4c12-b34e-89a1c89f0123",
  "tipo_evento": "route_started_event",
  "origen": "fleetops-telemetria",
  "timestamp": "2026-10-29T08:00:00Z",
  "version": "1.0",
  "payload": {
    "ruta_id": "c9bf9e57-1685-4c89-bafb-ff5af830be8a",
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "vehiculo_id": "a3bb189e-8bf9-3888-9912-ace4e6543001",
    "conductor_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "estado": "EN_CURSO",
    "hora_inicio": "2026-10-29T08:00:00Z"
  }
}
```

#### B. `route_completed_event` (HU-03 y HU-04)
* **Se publica cuando:** la ruta se finaliza normalmente (`POST /route`, `estado: "FINALIZADA"`) o se interrumpe por un incidente grave (HU-04, `estado: "INTERRUMPIDA"` con la distancia parcial simulada).
* **Consumidores:**
  * **Vehículos:** suma `distancia_recorrida_km` a su `kilometraje_actual`.
  * **Asignaciones:** cambia la asignación a `FINALIZADA` (si ya está en `INTERRUMPIDA_POR_INCIDENTE`, ignora el evento).
  * **Combustible y Reportes Operativos:** actualizan su proyección local mediante *Event-Carried State Transfer*.

```json
{
  "evento_id": "7f8a912b-10c9-4b34-89d1-02b4d5e6f789",
  "tipo_evento": "route_completed_event",
  "origen": "fleetops-telemetria",
  "timestamp": "2026-10-29T10:30:00Z",
  "version": "1.0",
  "payload": {
    "ruta_id": "c9bf9e57-1685-4c89-bafb-ff5af830be8a",
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "vehiculo_id": "a3bb189e-8bf9-3888-9912-ace4e6543001",
    "conductor_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "estado": "FINALIZADA",
    "hora_inicio": "2026-10-29T08:00:00Z",
    "hora_fin": "2026-10-29T10:30:00Z",
    "distancia_recorrida_km": 18.45
  }
}
```

---

### 3.6. Eventos Consumidos por Telemetría

#### A. `severe_incident_reported_event` (HU-04, Proceso 2B)
* **Origen:** MS Incidentes, al registrar un incidente grave (`cancela_ruta: true`).
* **Cola:** `q.telemetria` (AWS SQS) → DLQ `q.telemetria.dlq`.
* **Acción en Telemetría:**
  1. Si el `evento_id` ya está en `eventos_procesados`, confirma el mensaje y termina.
  2. Busca la ruta `EN_CURSO` de `asignacion_id`. Si no existe o ya está cerrada, confirma el mensaje y registra un log `INFO`.
  3. Calcula la distancia parcial con Haversine, cambia la ruta a `INTERRUMPIDA` (nunca la borra) y, en la misma transacción, registra el `evento_id` y escribe `route_completed_event` con `estado: "INTERRUMPIDA"` en `outbox_eventos`.
* **Ejemplo de mensaje esperado** (solo `evento_id`, `tipo_evento` y `payload.asignacion_id` son obligatorios; el resto se ignora por *Tolerant Reader*):

```json
{
  "evento_id": "b1d2c3e4-5f60-4a7b-8c9d-0e1f2a3b4c5d",
  "tipo_evento": "severe_incident_reported_event",
  "origen": "fleetops-incidentes",
  "timestamp": "2026-10-29T09:15:00Z",
  "version": "1.0",
  "payload": {
    "incidente_id": "e2f3a4b5-6c7d-4e8f-9a0b-1c2d3e4f5a6b",
    "asignacion_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479",
    "vehiculo_id": "a3bb189e-8bf9-3888-9912-ace4e6543001",
    "conductor_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "tipo": "GRAVE",
    "cancela_ruta": true,
    "coordenadas": { "latitud": 3.4401, "longitud": -76.5260 }
  }
}
```

---

## 4. Modelo de Datos Relacional (DAS v3 §10.3)

Bajo el patrón **Database-per-Service**, la base PostgreSQL solo es accesible por Telemetría. El esquema define las tablas núcleo:

```mermaid
erDiagram
    RUTAS {
        varchar(64) id PK
        varchar(64) asignacion_id UK
        varchar(64) vehiculo_id
        varchar(64) conductor_id
        varchar(20) estado
        timestamptz hora_inicio
        timestamptz hora_fin
        numeric latitud_origen
        numeric longitud_origen
        numeric latitud_destino
        numeric longitud_destino
        numeric distancia_recorrida_km
        timestamptz created_at
        timestamptz updated_at
    }

    OUTBOX_EVENTOS {
        varchar(64) id PK
        varchar(64) evento_id
        varchar(64) tipo_evento
        varchar(100) routing_key
        text payload_json
        varchar(20) estado
        int intentos
        timestamptz created_at
        timestamptz sent_at
    }

    EVENTOS_PROCESADOS {
        varchar(64) evento_id PK
        varchar(64) tipo_evento
        timestamptz procesado_at
    }

    RUTAS ||--o{ OUTBOX_EVENTOS : genera
```

### Definición DDL

```sql
-- Historial inmutable de recorridos
CREATE TABLE rutas (
    id                     VARCHAR(64) PRIMARY KEY,
    asignacion_id          VARCHAR(64) NOT NULL UNIQUE,
    vehiculo_id            VARCHAR(64) NOT NULL,
    conductor_id           VARCHAR(64) NOT NULL,
    estado                 VARCHAR(20) NOT NULL
                           CHECK (estado IN ('EN_CURSO', 'FINALIZADA', 'INTERRUMPIDA')),
    hora_inicio            TIMESTAMPTZ NOT NULL,
    hora_fin               TIMESTAMPTZ,
    latitud_origen         NUMERIC(10, 6) NOT NULL DEFAULT 3.451600,18.226.192.131:8000/route/{id}
    longitud_origen        NUMERIC(10, 6) NOT NULL DEFAULT -76.532000,
    latitud_destino        NUMERIC(10, 6),
    longitud_destino       NUMERIC(10, 6),
    distancia_recorrida_km NUMERIC(12, 2),
    created_at             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Índices compuestos
CREATE INDEX idx_rutas_estado_hora_inicio ON rutas (estado, hora_inicio DESC);  -- HU-05 (< 1.0 s)
CREATE INDEX idx_rutas_asignacion_estado  ON rutas (asignacion_id, estado);     -- HU-02 (P95 < 200 ms)
CREATE INDEX idx_rutas_vehiculo_fecha     ON rutas (vehiculo_id, hora_inicio DESC);
CREATE INDEX idx_rutas_conductor_fecha    ON rutas (conductor_id, hora_inicio DESC);

-- Transactional Outbox (eventos pendientes y publicados hacia AWS SNS)
CREATE TABLE outbox_eventos (
    id           VARCHAR(64) PRIMARY KEY,
    evento_id    VARCHAR(64) NOT NULL,
    tipo_evento  VARCHAR(64) NOT NULL,   -- route_started_event | route_completed_event
    routing_key  VARCHAR(100) NOT NULL,  -- atributo de mensaje SNS para filter policies
    payload_json TEXT NOT NULL,          -- sobre estándar completo
    estado       VARCHAR(20) NOT NULL DEFAULT 'PENDIENTE'
                 CHECK (estado IN ('PENDIENTE', 'PUBLICADO', 'FALLIDO')),
    intentos     INT NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at      TIMESTAMPTZ
);

CREATE INDEX idx_outbox_estado ON outbox_eventos (estado, created_at);

-- Idempotent Consumer (deduplicación de eventos consumidos desde SQS)
CREATE TABLE eventos_procesados (
    evento_id    VARCHAR(64) PRIMARY KEY,
    tipo_evento  VARCHAR(64) NOT NULL,
    procesado_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

> [!NOTE]
> El diagrama [modelo_relacional.jpg](img/modelo_relacional.jpg) usa nombres en inglés (`routes`, `outbox_events`, `processed_events`) y agrega tablas de trazabilidad opcionales (`logs`, `events`). Los nombres en español de esta sección son los que usa el texto del DAS v3 y el código actual (`app/infrastructure/db/orm_models.py`).

---

## 5. Correspondencia Historia → Endpoint / Evento

| Historia | Endpoint(s) | Evento(s) |
| :--- | :--- | :--- |
| HU-01 Iniciar ruta | `POST /route/start`, `GET /route/assignment/{asignacion_id}` | Publica `route_started_event` |
| HU-02 Ruta activa e historial del conductor (JWT) | `GET /route/assignment/{asignacion_id}`, `GET /route` (filtrado por `conductor_id` del token) | — |
| HU-03 Finalizar ruta | `POST /route`, `GET /route/assignment/{asignacion_id}` | Publica `route_completed_event` (`FINALIZADA`) |
| HU-04 Interrupción por incidente | — | Consume `severe_incident_reported_event`; publica `route_completed_event` (`INTERRUMPIDA`) |
| HU-05 Historial y detalle de rutas | `GET /route`, `GET /route/{id}` | — |
| HU-06 Salud | `GET /health` | — |

---

## 6. Notas de Consistencia con el DAS v3

1. **`POST /route/start`:** la tabla 10.2 del DAS v3 lista `201`, `400`, `409`, `503`; adicionalmente HU-01 exige `404 ASIGNACION_NO_ENCONTRADA` cuando el MS de Asignaciones no encuentra la asignación.
2. **Tabla de Configuración en API Gateway (DAS v3 pág. 29):** la fila del listado paginado para Gerencia/Administrador aparece rotulada como `POST /route`, pero corresponde a `GET /route` según la tabla 10.2 (`GET /route` — HU-05).
3. **`route_completed_event` (DAS v3 pág. 27–28):** el ejemplo omite el campo `origen`, pero el sobre estándar definido en la misma sección y la implementación en código incluyen `"origen": "fleetops-telemetria"`.
