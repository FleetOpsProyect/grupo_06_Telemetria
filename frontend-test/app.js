const CONFIG = {
  cognitoUrl: "",
  clientId: "",
  apiGatewayUrl: "",
  profiles: {
    driver: { label: "Conductor", user: "", password: "" },
    driver2: { label: "Conductor 2", user: "", password: "" },
    driver_ghost: { label: "Conductor (Ghost)", user: "", password: "" },
    driver_noid: { label: "Conductor (Sin ID)", user: "", password: "" },
    employee: { label: "Empleado", user: "", password: "" },
    admin: { label: "Administrador", user: "", password: "" },
  },
};

const STORAGE_TOKEN = "fleetops_id_token";
const STORAGE_USER = "fleetops_username";
const STORAGE_ROLE = "fleetops_role";

const state = {
  selectedRole: "Conductor",
  activeTab: "current",
  myRoutes: [],
  currentRoute: null,
  assignments: [],
  filterMine: false,
  filterPending: false,
};

const el = {
  loginView: document.getElementById("login-view"),
  appView: document.getElementById("app-view"),
  loginForm: document.getElementById("login-form"),
  profileSelect: document.getElementById("profile-select"),
  loginUser: document.getElementById("login-user"),
  loginPass: document.getElementById("login-pass"),
  loginBtn: document.getElementById("login-btn"),
  loginError: document.getElementById("login-error"),
  driverLabel: document.getElementById("driver-label"),
  refreshAllBtn: document.getElementById("refresh-all-btn"),
  logoutBtn: document.getElementById("logout-btn"),
  feedback: document.getElementById("feedback"),
  tabButtons: Array.from(document.querySelectorAll("[data-tab]")),
  tabs: {
    current: document.getElementById("tab-current"),
    assignments: document.getElementById("tab-assignments"),
    history: document.getElementById("tab-history"),
    "create-assignment": document.getElementById("tab-create-assignment"),
  },
  // Tab 1: Ruta actual
  currentEmpty: document.getElementById("current-empty"),
  goAssignmentsBtn: document.getElementById("go-assignments-btn"),
  currentRouteBody: document.getElementById("current-route-body"),
  curAssignment: document.getElementById("cur-assignment"),
  curVehicle: document.getElementById("cur-vehicle"),
  curStart: document.getElementById("cur-start"),
  curOrigin: document.getElementById("cur-origin"),
  curId: document.getElementById("cur-id"),
  curStatus: document.getElementById("cur-status"),
  finishRouteForm: document.getElementById("finish-route-form"),
  destLat: document.getElementById("dest-lat"),
  destLon: document.getElementById("dest-lon"),
  incidentForm: document.getElementById("incident-form"),
  incidentDesc: document.getElementById("incident-desc"),
  // Tab 2: Mis asignaciones
  filterMineBtn: document.getElementById("filter-mine-btn"),
  filterPendingBtn: document.getElementById("filter-pending-btn"),
  assignmentsList: document.getElementById("assignments-list"),
  createAssignmentForm: document.getElementById("create-assignment-form"),
  asigEmployeeId: document.getElementById("asig-employee-id"),
  asigVehicleType: document.getElementById("asig-vehicle-type"),
  asigStartDate: document.getElementById("asig-start-date"),
  asigEndDate: document.getElementById("asig-end-date"),
  manualStartForm: document.getElementById("manual-start-form"),
  manualAssignmentId: document.getElementById("manual-assignment-id"),
  // Tab 3: Historial
  historySearchForm: document.getElementById("history-search-form"),
  historySearchInput: document.getElementById("history-search-input"),
  searchByAssignmentBtn: document.getElementById("search-by-assignment-btn"),
  searchByRouteBtn: document.getElementById("search-by-route-btn"),
  historyDetail: document.getElementById("history-detail"),
  histDetailTitle: document.getElementById("hist-detail-title"),
  closeDetailBtn: document.getElementById("close-detail-btn"),
  histId: document.getElementById("hist-id"),
  histAssignment: document.getElementById("hist-assignment"),
  histVehicle: document.getElementById("hist-vehicle"),
  histStatus: document.getElementById("hist-status"),
  histStart: document.getElementById("hist-start"),
  histEnd: document.getElementById("hist-end"),
  histOrigin: document.getElementById("hist-origin"),
  histDestination: document.getElementById("hist-destination"),
  histDistance: document.getElementById("hist-distance"),
  historyList: document.getElementById("history-list"),
};

async function loadEnv() {
  try {
    const res = await fetch("./.env", { cache: "no-store" });
    if (!res.ok) return;
    const text = await res.text();
    const map = {};
    for (const line of text.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#") || !trimmed.includes("=")) continue;
      const idx = trimmed.indexOf("=");
      map[trimmed.slice(0, idx).trim()] = trimmed.slice(idx + 1).trim();
    }
    CONFIG.cognitoUrl = map.COGNITO_URL || "";
    CONFIG.clientId = map.COGNITO_CLIENT_ID || "";
    CONFIG.apiGatewayUrl = map.API_GATEWAY_URL || "";
    CONFIG.profiles.driver.user = map.DRIVER_USER || map.DEFAULT_USER || "";
    CONFIG.profiles.driver.password = map.DRIVER_PASSWORD || map.DEFAULT_PASSWORD || "";
    CONFIG.profiles.driver2.user = map.DRIVER2_USER || "";
    CONFIG.profiles.driver2.password = map.DRIVER2_PASSWORD || "";
    CONFIG.profiles.driver_ghost.user = map.DRIVER_GHOST_USER || "";
    CONFIG.profiles.driver_ghost.password = map.DRIVER_GHOST_PASSWORD || "";
    CONFIG.profiles.driver_noid.user = map.DRIVER_NOID_USER || "";
    CONFIG.profiles.driver_noid.password = map.DRIVER_NOID_PASSWORD || "";
    CONFIG.profiles.employee.user = map.EMPLOYEE_USER || "";
    CONFIG.profiles.employee.password = map.EMPLOYEE_PASSWORD || "";
    CONFIG.profiles.admin.user = map.ADMIN_USER || "";
    CONFIG.profiles.admin.password = map.ADMIN_PASSWORD || "";
  } catch {
    // Permite ingreso manual si no existe .env
  }
}

function selectProfile(profileKey) {
  const profile = CONFIG.profiles[profileKey] || CONFIG.profiles.driver;
  state.selectedRole = profile.label;
  el.profileSelect.value = profileKey;
  el.loginUser.value = profile.user;
  el.loginPass.value = profile.password;
}

function switchTab(tabName) {
  state.activeTab = tabName;
  el.tabButtons.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  Object.entries(el.tabs).forEach(([key, section]) => {
    section.classList.toggle("hidden", key !== tabName);
  });
}

function showFeedback(text, type = "ok") {
  el.feedback.textContent = text;
  el.feedback.className = `message ${type}`;
}

function clearFeedback() {
  el.feedback.className = "message hidden";
  el.feedback.textContent = "";
}

function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("es-CO");
}

function formatCoords(obj, latField, lonField) {
  const lat = obj?.latitud ?? latField;
  const lon = obj?.longitud ?? lonField;
  return lat != null && lon != null ? `${lat}, ${lon}` : "—";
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
    throw new Error(data.message || "No fue posible iniciar sesión");
  }

  localStorage.setItem(STORAGE_TOKEN, data.AuthenticationResult.IdToken);
  localStorage.setItem(STORAGE_USER, username);
  localStorage.setItem(STORAGE_ROLE, state.selectedRole);
}

async function apiRequest(path, { method = "GET", body = null } = {}) {
  const token = localStorage.getItem(STORAGE_TOKEN);
  const base =
    window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
      ? "/api"
      : CONFIG.apiGatewayUrl;

  const res = await fetch(`${base}${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: body ? JSON.stringify(body) : undefined,
  });

  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const msg = data?.mensaje || data?.message || data?.detail || `Error HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

/* ---------- Render Tab 1: Ruta actual ---------- */
function renderCurrentRoute(route) {
  state.currentRoute = route && route.estado === "EN_CURSO" ? route : null;

  if (!state.currentRoute) {
    el.currentEmpty.classList.remove("hidden");
    el.currentRouteBody.classList.add("hidden");
    return;
  }

  const r = state.currentRoute;
  el.currentEmpty.classList.add("hidden");
  el.currentRouteBody.classList.remove("hidden");

  el.curAssignment.textContent = r.asignacion_id || "—";
  el.curVehicle.textContent = r.vehiculo_id || "—";
  el.curStart.textContent = formatDate(r.hora_inicio);
  el.curOrigin.textContent = formatCoords(r.origen, r.origen_latitud, r.origen_longitud);
  el.curId.textContent = r.id || "—";
  el.curStatus.textContent = "En curso";
}

/* ---------- Render Tab 2: Mis asignaciones ---------- */
function normalizeAssignments(payload) {
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload?.data)) return payload.data;
  if (Array.isArray(payload?.contenido)) return payload.contenido;
  if (Array.isArray(payload?.items)) return payload.items;
  return [];
}

function getLoggedDriverId() {
  const token = localStorage.getItem(STORAGE_TOKEN);
  if (!token) return null;
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return (
      payload["custom:driver_id"] ||
      payload["custom:conductor_id"] ||
      payload.conductor_id ||
      payload["cognito:username"] ||
      payload.sub ||
      null
    );
  } catch {
    return null;
  }
}

function renderAssignments() {
  const myDriverId = getLoggedDriverId();
  let items = state.assignments;

  if (state.filterMine && myDriverId) {
    items = items.filter((item) => (item.conductor_id || item.driver_id) === myDriverId);
  }
  if (state.filterPending) {
    items = items.filter((item) => (item.estado || item.status || "").toUpperCase() === "PENDIENTE");
  }

  if (items.length === 0) {
    el.assignmentsList.innerHTML = `<p class="muted">No hay asignaciones que coincidan con los filtros actuales.</p>`;
    return;
  }

  const routeByAssignment = new Map(state.myRoutes.map((r) => [r.asignacion_id, r]));
  el.assignmentsList.innerHTML = "";

  items.forEach((item) => {
    const id = item.id || item.asignacion_id || item.assignment_id;
    const rawStatus = (item.estado || item.status || "PENDIENTE").toUpperCase();
    const vehicle = item.vehiculo_id || item.vehicle_id || "Sin vehículo";
    const driver = item.conductor_id || item.driver_id || "Sin conductor";
    const localRoute = routeByAssignment.get(id);

    const row = document.createElement("div");
    row.className = "list-item";

    const isActiveInG2 = rawStatus === "EN_CURSO";
    const hasActiveRoute = localRoute?.estado === "EN_CURSO";
    const routeHint = hasActiveRoute ? ` · <span class="item-status-active">Ruta en curso</span>` : "";

    const info = document.createElement("div");
    info.innerHTML = `
      <div class="item-title">Asignación ${id}</div>
      <div class="item-meta">
        Conductor: ${driver} · Vehículo: ${vehicle} · Estado: ${rawStatus}${routeHint}
      </div>
    `;

    const action = document.createElement("button");
    action.type = "button";

    if (isActiveInG2 || hasActiveRoute) {
      action.className = "btn-secondary";
      action.textContent = "Ver ruta actual";
      action.addEventListener("click", () => switchTab("current"));
    } else if (rawStatus === "PENDIENTE") {
      action.className = "btn-primary";
      action.textContent = "Iniciar ruta";
      action.addEventListener("click", () => startRoute(id));
    } else {
      action.className = "btn-secondary";
      action.textContent = "Ver en historial";
      action.addEventListener("click", () => openHistoryDetailByAssignment(id));
    }

    row.append(info, action);
    el.assignmentsList.appendChild(row);
  });
}

/* ---------- Render Tab 3: Historial ---------- */
function renderHistoryList() {
  const closed = state.myRoutes.filter((r) => r.estado !== "EN_CURSO");

  if (closed.length === 0) {
    el.historyList.innerHTML = `<p class="muted">Todavía no tienes rutas finalizadas.</p>`;
    return;
  }

  el.historyList.innerHTML = "";
  closed.forEach((route) => {
    const row = document.createElement("div");
    row.className = "list-item";

    const dist =
      route.distancia_recorrida_km != null ? `${route.distancia_recorrida_km} km` : "—";
    const info = document.createElement("div");
    info.innerHTML = `
      <div class="item-title">Asignación ${route.asignacion_id}</div>
      <div class="item-meta">
        ${route.estado} · Vehículo: ${route.vehiculo_id} · Distancia: ${dist} · Fin: ${formatDate(route.hora_fin)}
      </div>
    `;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn-secondary";
    btn.textContent = "Ver detalle";
    btn.addEventListener("click", () => openHistoryDetailById(route.id));

    row.append(info, btn);
    el.historyList.appendChild(row);
  });
}

function showHistoryDetail(detail) {
  el.historyDetail.classList.remove("hidden");
  el.histDetailTitle.textContent = `Ruta ${detail.estado.toLowerCase()}`;
  el.histId.textContent = detail.id || "—";
  el.histAssignment.textContent = detail.asignacion_id || "—";
  el.histVehicle.textContent = detail.vehiculo_id || "—";
  el.histStatus.textContent = detail.estado || "—";
  el.histStart.textContent = formatDate(detail.hora_inicio);
  el.histEnd.textContent = formatDate(detail.hora_fin);
  el.histOrigin.textContent = formatCoords(
    detail.origen,
    detail.origen_latitud,
    detail.origen_longitud
  );
  el.histDestination.textContent = formatCoords(
    detail.destino,
    detail.destino_latitud,
    detail.destino_longitud
  );
  el.histDistance.textContent =
    detail.distancia_recorrida_km != null ? `${detail.distancia_recorrida_km} km` : "—";
}

/* ---------- Data loading & actions ---------- */
async function refreshAll() {
  // 1) Cargar mis rutas (HU-02 GET /route filtrado automáticamente por JWT)
  try {
    const res = await apiRequest("/route?page=0&size=50");
    state.myRoutes = Array.isArray(res?.contenido) ? res.contenido : [];

    const activeSummary = state.myRoutes.find((r) => r.estado === "EN_CURSO");
    if (activeSummary) {
      const full = await apiRequest(`/route/${encodeURIComponent(activeSummary.id)}`);
      renderCurrentRoute(full);
    } else {
      renderCurrentRoute(null);
    }
    renderHistoryList();
  } catch (err) {
    state.myRoutes = [];
    renderCurrentRoute(null);
    el.historyList.innerHTML = `<p class="muted">No se pudo cargar el historial (${err.message}).</p>`;
  }

  // 2) Cargar asignaciones desde G2 (GET /assignment)
  try {
    const raw = await apiRequest("/assignment");
    state.assignments = normalizeAssignments(raw);
    renderAssignments();
  } catch (err) {
    state.assignments = [];
    el.assignmentsList.innerHTML = `<p class="muted">No se pudieron cargar las asignaciones (${err.message}).</p>`;
  }
}

async function startRoute(asignacionId) {
  clearFeedback();
  try {
    const created = await apiRequest("/route/start", {
      method: "POST",
      body: { asignacion_id: asignacionId },
    });
    renderCurrentRoute(created);
    switchTab("current");
    showFeedback(`Ruta iniciada para la asignación ${asignacionId}.`, "ok");
    await refreshAll();
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

async function finishCurrentRoute(event) {
  event.preventDefault();
  if (!state.currentRoute?.asignacion_id) return;
  clearFeedback();

  const body = { asignacion_id: state.currentRoute.asignacion_id };
  const lat = el.destLat.value.trim();
  const lon = el.destLon.value.trim();
  if (lat !== "" || lon !== "") {
    body.destino_latitud = Number(lat);
    body.destino_longitud = Number(lon);
  }

  try {
    const finished = await apiRequest("/route", { method: "POST", body });
    el.destLat.value = "";
    el.destLon.value = "";
    showFeedback(
      `Ruta finalizada correctamente. Distancia recorrida: ${finished.distancia_recorrida_km} km.`,
      "ok"
    );
    await refreshAll();
    switchTab("history");
    showHistoryDetail(finished);
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

async function createAssignment(event) {
  event.preventDefault();
  clearFeedback();

  const body = {
    employee_id: el.asigEmployeeId.value.trim(),
    vehicle_type: el.asigVehicleType.value.trim(),
    start_date: el.asigStartDate.value,
    end_date: el.asigEndDate.value,
  };

  try {
    const created = await apiRequest("/assignment", { method: "POST", body });
    const newId = created?.id || created?.data?.id || "";
    showFeedback(
      newId ? `Asignación creada: ${newId}` : "Asignación creada correctamente.",
      "ok"
    );
    await refreshAll();
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

async function reportSevereIncident(event) {
  event.preventDefault();
  if (!state.currentRoute?.asignacion_id) return;
  clearFeedback();

  const body = {
    assignment_id: state.currentRoute.asignacion_id,
    vehicle_id: state.currentRoute.vehiculo_id,
    driver_id: state.currentRoute.conductor_id,
    severity: "severe",
    description: el.incidentDesc.value.trim(),
  };

  try {
    await apiRequest("/incidents", { method: "POST", body });
    el.incidentDesc.value = "";
    showFeedback(
      "Incidente grave reportado a Incidentes (G5). Cuando llegue el evento por SQS, la ruta pasará a INTERRUMPIDA.",
      "ok"
    );
    setTimeout(refreshAll, 2500);
  } catch (err) {
    showFeedback(`No se pudo reportar el incidente (${err.message}).`, "error");
  }
}

async function openHistoryDetailById(routeId) {
  clearFeedback();
  try {
    const detail = await apiRequest(`/route/${encodeURIComponent(routeId)}`);
    switchTab("history");
    showHistoryDetail(detail);
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

async function openHistoryDetailByAssignment(asignacionId) {
  clearFeedback();
  try {
    const detail = await apiRequest(
      `/route/assignment/${encodeURIComponent(asignacionId)}`
    );
    switchTab("history");
    showHistoryDetail(detail);
  } catch (err) {
    showFeedback(err.message, "error");
  }
}

function enterApp() {
  el.loginView.classList.add("hidden");
  el.appView.classList.remove("hidden");
  const role = localStorage.getItem(STORAGE_ROLE) || "Conductor";
  const user = localStorage.getItem(STORAGE_USER) || "driver1";
  el.driverLabel.textContent = `${role}: ${user}`;
  el.historyDetail.classList.add("hidden");
  switchTab("current");
  refreshAll();
}

function showLogin() {
  el.appView.classList.add("hidden");
  el.loginView.classList.remove("hidden");
}

/* ---------- Events ---------- */
el.profileSelect.addEventListener("change", () => {
  selectProfile(el.profileSelect.value);
});

el.tabButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    clearFeedback();
    switchTab(btn.dataset.tab);
  });
});

el.goAssignmentsBtn.addEventListener("click", () => switchTab("assignments"));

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

el.finishRouteForm.addEventListener("submit", finishCurrentRoute);
el.incidentForm.addEventListener("submit", reportSevereIncident);
el.createAssignmentForm.addEventListener("submit", createAssignment);

el.filterMineBtn.addEventListener("click", () => {
  state.filterMine = !state.filterMine;
  el.filterMineBtn.classList.toggle("active", state.filterMine);
  renderAssignments();
});

el.filterPendingBtn.addEventListener("click", () => {
  state.filterPending = !state.filterPending;
  el.filterPendingBtn.classList.toggle("active", state.filterPending);
  renderAssignments();
});

el.manualStartForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const id = el.manualAssignmentId.value.trim();
  if (id) {
    startRoute(id);
    el.manualAssignmentId.value = "";
  }
});

el.searchByAssignmentBtn.addEventListener("click", () => {
  const q = el.historySearchInput.value.trim();
  if (q) openHistoryDetailByAssignment(q);
});

el.searchByRouteBtn.addEventListener("click", () => {
  const q = el.historySearchInput.value.trim();
  if (q) openHistoryDetailById(q);
});

el.historySearchForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const q = el.historySearchInput.value.trim();
  if (q) openHistoryDetailByAssignment(q);
});

el.closeDetailBtn.addEventListener("click", () => {
  el.historyDetail.classList.add("hidden");
});

el.refreshAllBtn.addEventListener("click", () => {
  clearFeedback();
  refreshAll();
});

el.logoutBtn.addEventListener("click", () => {
  localStorage.removeItem(STORAGE_TOKEN);
  localStorage.removeItem(STORAGE_USER);
  localStorage.removeItem(STORAGE_ROLE);
  clearFeedback();
  selectProfile("driver");
  showLogin();
});

loadEnv().then(() => {
  const today = new Date();
  const plus3 = new Date(today.getTime() + 3 * 86400000);
  el.asigStartDate.value = today.toISOString().slice(0, 10);
  el.asigEndDate.value = plus3.toISOString().slice(0, 10);

  selectProfile("driver");
  if (localStorage.getItem(STORAGE_TOKEN)) {
    enterApp();
  } else {
    showLogin();
  }
});
