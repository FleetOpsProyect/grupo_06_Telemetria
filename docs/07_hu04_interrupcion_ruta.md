# HU-04 — Interrumpir una ruta por incidente

## Qué dispara el cierre

Según el [BPMN del proceso 2B](https://drive.google.com/file/d/1RzeGietnMRfEyDMnqRaNCdKZe6GKnj5n/view)
y el contrato confirmado por el lead, solo **Incidentes (G5)** dispara el
cierre. Telemetría no espera un aviso de Asignaciones, no cierra por incidentes
menores y no llama por HTTP a otros microservicios para esta HU.

```text
Incidentes → SNS de Incidentes → SQS de Telemetría
    → validar y deduplicar → cerrar ruta + outbox (una transacción)
    → borrar de SQS → worker del outbox → SNS de Telemetría
    → SQS de Vehículos / Asignaciones, según las suscripciones
```

Entrada: `event_id`, `event_type=severe_incident_reported_event`,
`occurred_at`, `source=incident`, `correlation_id` (si existe) y
`data.assignment_id`. Se toleran campos extra. Si llega `data.severity`
con un valor diferente de `severe`, se rechaza.

Ejemplo del cuerpo de entrada (el atributo SNS `event_type` es un `String`
con el mismo nombre de evento):

```json
{
  "event_id": "4edb78c6-dd82-45dc-b187-00a89abf519a",
  "event_type": "severe_incident_reported_event",
  "occurred_at": "2026-10-05T09:15:00-05:00",
  "source": "incident",
  "data": {
    "assignment_id": "asig-8472",
    "severity": "severe"
  }
}
```

Se genera un solo registro de outbox con un solo ID:
`event_type=route_completed_event`, `data.route_status=INTERRUPTED` y
`data.distance_km`. HU-03 usa el mismo contrato con `COMPLETED`.
El mismo mensaje incluye la proyección del DAS `tipo_evento=route_completed_event`,
`payload.estado=INTERRUMPIDA` y `payload.distancia_recorrida_km`; no son dos
publicaciones distintas. Vehículos debe deduplicar por
`route_id` o `event_id` para no sumar el odómetro dos veces. Asignaciones
no debe cambiar a FINALIZADA una asignación ya interrumpida por incidente.

## Probar en Swagger sin AWS

1. Arrancá Telemetría en local, con Python 3.12+ y las dependencias ya instaladas:

   ```powershell
   $env:ENVIRONMENT = "development"
   $env:HU04_DEMO_ENABLED = "true"
   $env:MESSAGING_WORKERS_ENABLED = "false"
   $env:DATABASE_URL = "sqlite:///./hu04-dev.db"
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

2. Abrí [Swagger local](http://127.0.0.1:8000/docs), buscá **Demo local ·
   HU-04** → `POST /api/v1/demo/route-interruption` → **Try it out**.
3. Enviá `{"elapsed_minutes": 15, "include_plan": true}`. Esperá
   `route.estado = "INTERRUMPIDA"`, `distancia_recorrida_km ≈ 11.12`,
   `outbox_count = 1` y el evento saliente. La demo ya entrega dos veces el
   mismo mensaje para comprobar que no se duplica la salida.
4. Probá con `"include_plan": false` para ver la estimación sin plan. Con
   `"elapsed_minutes": 0` la distancia es 0 km.

La demo crea y descarta su propia base SQLite en memoria por llamada. No usa la
BD de la aplicación, no publica en AWS y no existe en producción. Para ver los
adaptadores SNS/SQS funcionando con un broker simulado, ejecutá:

```bash
python -m pytest -q tests/integration/test_hu04_swagger_demo.py tests/integration/test_assignment_message_flow.py tests/integration/test_sns_sqs_messaging.py
```

## Qué hace el código

- `sqs_consumer.py` lee SQS y extrae el JSON si SNS lo envolvió. Mensajes
  inválidos: registra el ID/campo sin volcar el payload y copia a la DLQ antes
  de borrar el original. Fallos transitorios de BD: reentrega a los 2, 4 y 8 s;
  al agotar los tres reintentos, envía a la DLQ.
- `assignment_handler.py` valida el sobre y crea la transacción.
  `assignment_message_service.py` reclama el ID, busca una ruta activa y
  calcula el progreso como `min(1, tiempo_transcurrido / duración)`.
  `travel_plan.py` interpola en el arco geodésico y aplica Haversine. Si no
  hay plan, el destino queda entre 5 y 25 km del origen, con velocidad
  simulada de 40 km/h. La distancia no es GPS ni kilometraje vial.
- `assignment_message_store.py` reutiliza el UPDATE condicional de HU-03:
  solo modifica la ruta si sigue `EN_CURSO`. Así, una finalización normal y
  una interrupción simultáneas no producen dos cierres. Guarda posición,
  distancia, hora final, estado, deduplicación y outbox; si algo falla, revierte.
- `publisher.py` despacha el outbox a SNS después del commit. No cambia el
  ID cuando se reintenta. En una ruta real, `GET /api/v1/route/{route_id}`
  (detalle HU-05) permite consultar la distancia y la posición persistidas.

## Configuración en AWS (no se modifica desde este código)

- `SQS_QUEUE_URL`: cola de Telemetría; suscripción al tópico de entrada con
  filtro `{"event_type":["severe_incident_reported_event"]}`. Usar el ARN y
  la región reales de G5, y autorizar el envío desde ese tópico en la policy
  de la cola. La suscripción anterior de Asignaciones no es la de esta HU.
- `SNS_TOPIC_ARN`: ARN real del tópico de salida de Telemetría
  (`fleetops-telemetria_events` según el lead). Cada consumidor configura
  su propia suscripción e indica qué eventos quiere recibir:
  `route_started_event` para Asignaciones, Vehículos, Combustible y Reportes
  según la matriz; `route_completed_event` para Asignaciones y Vehículos.
  Para otras cuentas se comparte su Account ID para autorizar `sns:Subscribe`.
- `SQS_DLQ_URL`: URL de la DLQ. El rol de Telemetría necesita recibir,
  borrar y cambiar visibilidad en la cola origen, y enviar a la DLQ. Si no
  hay URL o falla el envío, conserva el mensaje en la cola origen; el redrive
  nativo de SQS puede moverlo si está configurado. El límite nativo debe
  permitir la entrega inicial y los tres reintentos.
- Confirmar que Incidentes publica realmente el evento y que Vehículos tiene
  el consumidor y filtro del contrato vigente. Las pruebas locales no
  acreditan esa configuración en AWS ni sustituyen una prueba con PostgreSQL.
