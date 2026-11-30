# HU-04 / FLEET-3 — Integración pendiente con AWS

- [ ] Confirmar ARN/región del tópico de Incidentes, sobre JSON y atributo SNS.
- [ ] Autorizar el tópico de G5 en la cola de Telemetría y suscribirla con
  `event_type=severe_incident_reported_event`.
- [ ] Confirmar el ARN del tópico de salida de Telemetría y compartir el
  contrato `route_started_event` / `route_completed_event` con los consumidores.
  Cada equipo gestiona su cola y suscripción. Si corresponde, autorizar sus
  cuentas para `sns:Subscribe`.
- [ ] Configurar `SQS_DLQ_URL` y el permiso efectivo para enviar a la DLQ.
- [ ] Desplegar y verificar Incidentes → Telemetría → Vehículos con un
  vehículo de prueba y PostgreSQL, incluyendo una reentrega.

El plan de viaje de la demo se carga localmente. No es un evento requerido de
Asignaciones ni de Incidentes. Sin plan, el cálculo usa un trayecto simulado.

Ver la [guía HU-04](docs/07_hu04_interrupcion_ruta.md) para Swagger y el contrato.
