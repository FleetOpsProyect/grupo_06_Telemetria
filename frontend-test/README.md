# FleetOps · Frontend de Pruebas del Conductor

Interfaz web minimalista (HTML, CSS y JS puro, sin dependencias ni build) para probar el flujo real del conductor contra el **API Gateway (`fleetops-api`)** y **AWS Cognito**.

## Cómo ejecutarlo localmente (en 2 segundos)

Desde la raíz del repositorio:

```bash
python -m http.server 3000 -d frontend-test
```

Luego abre en tu navegador: **http://localhost:3000**

## Flujo incluido
- **Acceso con AWS Cognito (`USER_PASSWORD_AUTH`):** obtiene el `IdToken` (prellenado con el usuario de prueba `driver1`).
- **Mis asignaciones (`GET /assignment`):** lista las asignaciones del conductor desde el API Gateway y permite iniciar ruta con un clic (o ingresar un `asignacion_id` manualmente).
- **HU-01 · Iniciar ruta (`POST /rutas/iniciar`):** inicia la ruta y muestra su detalle activo.
- **HU-03 · Finalizar ruta (`POST /rutas`):** cierra la ruta activa con coordenadas opcionales o cálculo simulado.
- **HU-02 / HU-04 · Consultar ruta (`GET /rutas/{id}`):** consulta el estado actual (`EN_CURSO`, `FINALIZADA` o `INTERRUMPIDA`) y distancia recorrida.
