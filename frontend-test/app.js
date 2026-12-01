const CONFIG = {
  cognitoUrl: "",
  clientId: "",
  apiGatewayUrl: "",
  defaultUser: "",
  defaultPassword: "",
};

async function loadEnv() {
  try {
    const res = await fetch("./.env", { cache: "no-store" });
    if (!res.ok) return;
    const text = await res.text();
    for (const line of text.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#") || !trimmed.includes("=")) continue;
      const idx = trimmed.indexOf("=");
      const key = trimmed.slice(0, idx).trim();
      const val = trimmed.slice(idx + 1).trim();
      if (key === "COGNITO_URL") CONFIG.cognitoUrl = val;
      if (key === "COGNITO_CLIENT_ID") CONFIG.clientId = val;
      if (key === "API_GATEWAY_URL") CONFIG.apiGatewayUrl = val;
      if (key === "DEFAULT_USER") CONFIG.defaultUser = val;
      if (key === "DEFAULT_PASSWORD") CONFIG.defaultPassword = val;
    }
  } catch {
    // Si no existe .env local, el usuario puede ingresar credenciales manualmente
  }
}

const STORAGE_TOKEN = "fleetops_id_token";
const STORAGE_USER = "fleetops_username";
const STORAGE_ROUTE = "fleetops_active_route";

const el = {
  loginView: document.getElementById("login-view"),
  appView: document.getElementById("app-view"),
  loginForm: document.getElementById("login-form"),
  loginUser: document.getElementById("login-user"),
  loginPass: document.getElementById("login-pass"),
  loginBtn: document.getElementById("login-btn"),
  loginError: document.getElementById("login-error"),
  driverLabel: document.getElementById("driver-label"),
  refreshAllBtn: document.getElementById("refresh-all-btn"),
  logoutBtn: document.getElementById("logout-btn"),
  feedback: document.getElementById("feedback"),
  assignmentsList: document.getElementById("assignments-list"),
  manualStartForm: document.getElementById("manual-start-form"),
  manualAssignmentId: document.getElementById("manual-assignment-id"),
  activeRouteEmpty: document.getElementById("active-route-empty"),
  activeRouteCard: document.getElementById("active-route-card"),
  routeId: document.getElementById("route-id"),
  routeAssignment: document.getElementById("route-assignment"),
  routeVehicle: document.getElementById("route-vehicle"),
  routeStatus: document.getElementById("route-status"),
  routeStart: document.getElementById("route-start"),
  routeEnd: document.getElementById("route-end"),
  routeOrigin: document.getElementById("route-origin"),
  routeDistance: document.getElementById("route-distance"),
  finishRouteForm: document.getElementById("finish-route-form"),
  destLat: document.getElementById("dest-lat"),
  destLon: document.getElementById("dest-lon"),
  lookupRouteForm: document.getElementById("lookup-route-form"),
  lookupRouteId: document.getElementById("lookup-route-id"),
};

let currentRoute = null;

function showFeedback(text, type = "ok") {
  el.feedback.textContent = text;
  el.feedback.className = `message ${type}`;
}

function clearFeedback() {
  el.feedback.className = "message hidden";
  el.feedback.textContent = "";
}

async function loginWithCognito(username, password) {
  const res = await fetch(CONFIG.cognitoUrl, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-amz-json-1.1",
      "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth",
    },
    body: JSON.stringify({
      AuthFlow: "USER_PASSWORD_AUTH",
      ClientId: CONFIG.clientId,
      AuthParameters: { USERNAME: username, PASSWORD: password },
    }),
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.AuthenticationResult?.IdToken) {
    throw new Error(data.message || "No fue posible iniciar sesión en Cognito");
  }

  sessionStorage.setItem(STORAGE_TOKEN, data.AuthenticationResult.IdToken);
  sessionStorage.setItem(STORAGE_USER, username);
}

async function apiRequest(path, { method = "GET", body = null } = {}) {
  const token = sessionStorage.getItem(STORAGE_TOKEN);
  const res = await fetch(`${CONFIG.apiGatewayUrl}${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: body ? JSON.stringify(body) : undefined,
  });

  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const msg =
      data?.mensaje ||
      data?.message ||
      data?.detail ||
      `Error HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("es-CO");
}

function renderRoute(route) {
  currentRoute = route;
  if (!route) {
    sessionStorage.removeItem(STORAGE_ROUTE);
    el.activeRouteEmpty.classList.remove("hidden");
    el.activeRouteCard.classList.add("hidden");
    return;
  }

  sessionStorage.setItem(STORAGE_ROUTE, JSON.stringify(route));
  el.activeRouteEmpty.classList.add("hidden");
  el.activeRouteCard.classList.remove("hidden");

  const originLat = route.origen?.latitud ?? route.origen_latitud;
  const originLon = route.origen?.longitud ?? route.origen_longitud;

  el.routeId.textContent = route.id || "—";
  el.routeAssignment.textContent = route.asignacion_id || "—";
  el.routeVehicle.textContent = route.vehiculo_id || "—";
  el.routeStatus.textContent = route.estado || "—";
  el.routeStart.textContent = formatDate(route.hora_inicio);
  el.routeEnd.textContent = formatDate(route.hora_fin);
  el.routeOrigin.textContent =
    originLat != null && originLon != null ? `${originLat}, ${originLon}` : "—";
  el.routeDistance.textContent =
    route.distancia_recorrida_km != null ? `${route.distancia_recorrida_km} km` : "—";

  if (route.estado === "EN_CURSO") {
    el.finishRouteForm.classList.remove("hidden");
  } else {
    el.finishRouteForm.classList.add("hidden");
  }
}

function normalizeAssignments(payload) {
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload?.data)) return payload.data;
  if (Array.isArray(payload?.contenido)) return payload.contenido;
  if (Array.isArray(payload?.items)) return payload.items;
  return [];
}

async function loadAssignments() {
  el.assignmentsList.innerHTML = `<p class="muted">Cargando asignaciones...</p>`;
  try {
    const raw = await apiRequest("/assignment");
    const items = normalizeAssignments(raw);

    if (items.length === 0) {
      el.assignmentsList.innerHTML = `<p class="muted">No hay asignaciones disponibles en este momento.</p>`;
      return;
    }

    el.assignmentsList.innerHTML = "";
    items.forEach((item) => {
      const id = item.id || item.asignacion_id || item.assignment_id;
      const status = (item.estado || item.status || "PENDIENTE").toUpperCase();
      const vehicle = item.vehiculo_id || item.vehicle_id || "Sin vehículo";

      const row = document.createElement("div");
      row.className = "assignment-item";

      const info = document.createElement("div");
      info.innerHTML = `
        <div class="assignment-title">Asignación ${id}</div>
        <div class="assignment-meta">Vehículo: ${vehicle} · Estado: ${status}</div>
      `;

      const action = document.createElement("button");
      action.type = "button";
      action.className = status === "PENDIENTE" ? "btn-primary" : "btn-secondary";
      action.textContent = status === "PENDIENTE" ? "Iniciar ruta" : "Ver ruta";
      action.addEventListener("click", () => {
        if (status === "PENDIENTE") {
          startRoute(id);
        } else {
          loadRouteByAssignment(id);
        }
      });

      row.append(info, action);
      el.assignmentsList.appendChild(row);
    });
  } catch (err) {
    el.assignmentsList.innerHTML = `<p class="muted">No se pudieron cargar las asignaciones (${err.message}). Puedes ingresar un ID manualmente abajo.</p>`;
  }
}

async function startRoute(asignacionId) {
  clearFeedback();
  try {
    const route = await apiRequest("/route/start", {
      method: "POST",
      body: { asignacion_id: asignacionId },
    });
    renderRoute(route);
    showFeedback(`Ruta iniciada para la asignación ${asignacionId}.`, "ok");
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

async function loadRouteByAssignment(asignacionId) {
  clearFeedback();
  try {
    const detail = await apiRequest(
      `/route/assignment/${encodeURIComponent(asignacionId)}`
    );
    renderRoute(detail);
    showFeedback(`Ruta cargada para asignación ${asignacionId} (${detail.estado}).`, "ok");
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

async function finishRoute(event) {
  event.preventDefault();
  if (!currentRoute?.asignacion_id) return;
  clearFeedback();

  const body = { asignacion_id: currentRoute.asignacion_id };
  const lat = el.destLat.value.trim();
  const lon = el.destLon.value.trim();
  if (lat !== "" || lon !== "") {
    body.destino_latitud = Number(lat);
    body.destino_longitud = Number(lon);
  }

  try {
    const finished = await apiRequest("/route", { method: "POST", body });
    renderRoute(finished);
    el.destLat.value = "";
    el.destLon.value = "";
    showFeedback(
      `Ruta finalizada. Distancia registrada: ${finished.distancia_recorrida_km} km.`,
      "ok"
    );
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

async function lookupRoute(event) {
  event.preventDefault();
  const routeId = el.lookupRouteId.value.trim();
  if (!routeId) return;
  clearFeedback();

  try {
    const detail = await apiRequest(`/route/${encodeURIComponent(routeId)}`);
    renderRoute(detail);
    showFeedback(`Ruta ${routeId} cargada (${detail.estado}).`, "ok");
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

function enterApp() {
  el.loginView.classList.add("hidden");
  el.appView.classList.remove("hidden");
  el.driverLabel.textContent = `Conductor: ${sessionStorage.getItem(STORAGE_USER) || "driver1"}`;

  const savedRoute = sessionStorage.getItem(STORAGE_ROUTE);
  if (savedRoute) {
    try {
      renderRoute(JSON.parse(savedRoute));
    } catch {
      renderRoute(null);
    }
  } else {
    renderRoute(null);
  }

  loadAssignments();
}

function showLogin() {
  el.appView.classList.add("hidden");
  el.loginView.classList.remove("hidden");
}

el.loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  el.loginError.classList.add("hidden");
  el.loginBtn.disabled = true;
  el.loginBtn.textContent = "Ingresando...";

  try {
    await loginWithCognito(el.loginUser.value.trim(), el.loginPass.value);
    enterApp();
  } catch (err) {
    el.loginError.textContent = err.message;
    el.loginError.classList.remove("hidden");
  } finally {
    el.loginBtn.disabled = false;
    el.loginBtn.textContent = "Ingresar";
  }
});

el.manualStartForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const id = el.manualAssignmentId.value.trim();
  if (id) startRoute(id);
});

el.finishRouteForm.addEventListener("submit", finishRoute);
el.lookupRouteForm.addEventListener("submit", lookupRoute);
el.refreshAllBtn.addEventListener("click", () => {
  clearFeedback();
  loadAssignments();
  if (currentRoute?.id) {
    apiRequest(`/route/${encodeURIComponent(currentRoute.id)}`)
      .then(renderRoute)
      .catch(() => {});
  }
});

el.logoutBtn.addEventListener("click", () => {
  sessionStorage.clear();
  clearFeedback();
  showLogin();
});

// Arranque: carga ./.env y abre la vista correspondiente
loadEnv().then(() => {
  if (CONFIG.defaultUser) el.loginUser.value = CONFIG.defaultUser;
  if (CONFIG.defaultPassword) el.loginPass.value = CONFIG.defaultPassword;

  if (sessionStorage.getItem(STORAGE_TOKEN)) {
    enterApp();
  } else {
    showLogin();
  }
});
