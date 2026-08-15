const state = { token: "", status: {}, gestures: [], actions: [], profiles: [], macros: [], preview: false, ws: null };

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const escapeHtml = (value) => String(value ?? "").replace(/[&<>'"]/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[character]);

function toast(message, error = false) {
  const target = $("#toast"); target.textContent = message; target.className = error ? "show error" : "show";
  clearTimeout(toast.timer); toast.timer = setTimeout(() => target.className = "", 3200);
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers["X-Gesture-Token"] = state.token;
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try { const body = await response.json(); detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail); } catch {}
    if (response.status === 401) $("#token-dialog").showModal();
    throw new Error(detail);
  }
  if (response.status === 204) return null;
  return response.json();
}

function currentToken() {
  const query = new URLSearchParams(location.search);
  const token = query.get("token") || localStorage.getItem("skeleton-token") || "";
  if (query.has("token")) { history.replaceState({}, "", `${location.pathname}${location.hash}`); }
  if (token) localStorage.setItem("skeleton-token", token);
  return token;
}

function openView(name) {
  $$(".view").forEach((item) => item.classList.toggle("active", item.id === `view-${name}`));
  $$(".nav").forEach((item) => item.classList.toggle("active", item.dataset.view === name));
  const button = $(`.nav[data-view="${name}"]`);
  $("#page-title").textContent = button?.textContent || name;
  history.replaceState({}, "", `#${name}`);
}

function renderStatus(status) {
  state.status = status;
  const running = Boolean(status.running); const mode = status.safety_mode || "disarmed";
  $("#engine-dot").className = running ? mode : "offline";
  $("#engine-label").textContent = running ? `Engine ${mode}` : "Engine offline";
  $("#hero-mode").textContent = mode.toUpperCase();
  $("#hero-copy").textContent = status.test_mode ? "Test mode: actions are simulated and logged." : mode === "armed" ? "Live actions are enabled. Use STOP or Pause at any time." : "Actions are blocked until you arm the engine.";
  $("#test-mode").checked = Boolean(status.test_mode);
  $("#current-gesture").textContent = status.current_gesture || "No gesture";
  $("#current-confidence").textContent = `${Math.round((status.confidence || 0) * 100)}%`;
  const values = { "capture-fps": status.capture_fps, "tracking-fps": status.tracking_fps, "hands-count": status.hands_detected, "cpu-value": status.cpu_percent, "memory-value": status.memory_mb, "latency-value": status.gesture_latency_ms };
  for (const [id, value] of Object.entries(values)) $(`#${id}`).textContent = Number(value || 0).toFixed(id.includes("fps") ? 1 : 0);
  $("#runtime-camera").textContent = status.camera_name || `Camera ${status.camera_index ?? 0}`;
  $("#runtime-app").textContent = status.current_app || "—"; $("#runtime-action").textContent = status.last_action || "—"; $("#runtime-revision").textContent = status.config_revision ?? "—";
  $("#live-hand").textContent = `Hands: ${status.hands_detected || 0}`; $("#live-gesture").textContent = `Gesture: ${status.current_gesture || "—"}`; $("#live-confidence").textContent = `Confidence: ${Math.round((status.confidence || 0) * 100)}%`; $("#live-fps").textContent = `FPS: ${Number(status.tracking_fps || 0).toFixed(1)}`;
  $("#cal-app").textContent = status.current_app || "—"; $("#cal-hands").textContent = status.hands_detected || 0; $("#cal-gesture").textContent = status.current_gesture || "—";
}

function renderGestures() {
  $("#gesture-rows").innerHTML = state.gestures.map((gesture) => `<tr data-id="${gesture.id}"><td><input data-field="enabled" type="checkbox" ${gesture.enabled ? "checked" : ""} ${gesture.kind === "reserved" ? "disabled" : ""}></td><td><strong>${escapeHtml(gesture.name)}</strong><small>${escapeHtml(gesture.description)}</small></td><td><span class="tag">${escapeHtml(gesture.kind)}</span></td><td><input data-field="confidence_threshold" type="number" min="0" max="1" step="0.01" value="${gesture.confidence_threshold}"></td><td><input data-field="dwell_ms" type="number" min="0" max="10000" value="${gesture.dwell_ms}"> ms</td><td><input data-field="cooldown_ms" type="number" min="0" max="60000" value="${gesture.cooldown_ms}"> ms</td><td><select data-field="hand">${["Any","Left","Right","Both"].map((hand) => `<option ${gesture.hand === hand ? "selected" : ""}>${hand}</option>`)}</select></td><td><div class="row-actions"><button class="button compact" data-save-gesture>Save</button>${gesture.kind !== "reserved" ? `<button class="button compact secondary" data-record-gesture>Record</button>` : ""}</div></td></tr>`).join("");
  $("#mapping-gesture").innerHTML = state.gestures.filter((item) => item.kind !== "reserved").map((item) => `<option value="${escapeHtml(item.name)}">${escapeHtml(item.name)}</option>`).join("");
}

function renderActions() {
  $("#action-list").innerHTML = state.actions.length ? state.actions.map((action) => `<article class="list-card"><div><strong>${escapeHtml(action.name)}</strong><small>${escapeHtml(action.type)}</small></div><span class="tag ${action.dangerous ? "warn" : ""}">${action.dangerous ? (action.approved ? "approved" : "blocked") : "built-in"}</span></article>`).join("") : `<p class="empty">No actions yet. Create one without editing JSON.</p>`;
  $("#mapping-action").innerHTML = state.actions.map((item) => `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join("");
}

function renderProfiles() {
  $("#profile-list").innerHTML = state.profiles.map((profile) => `<article class="list-card"><div><strong>${escapeHtml(profile.name)}</strong><small>${escapeHtml(profile.bundle_id || profile.application || "All applications")}</small></div><span>${profile.mappings?.length || 0} mappings</span></article>`).join("");
  $("#mapping-profile").innerHTML = state.profiles.map((item) => `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join("");
  $("#mapping-list").innerHTML = `<div class="panel-title"><h3>Current mappings</h3></div>${state.profiles.map((profile) => `<h4>${escapeHtml(profile.name)}</h4>${(profile.mappings || []).map((mapping) => `<div class="mapping-row"><span>${escapeHtml(mapping.gesture_name)}</span><b>→</b><span>${escapeHtml(mapping.action_name)}</span></div>`).join("") || `<p class="empty">No mappings</p>`}`).join("")}`;
}

function renderMacros() { $("#macro-list").innerHTML = state.macros.map((macro) => `<div><strong>${escapeHtml(macro.name)}</strong><small>${macro.steps.length} steps · ${macro.timeout_ms} ms</small></div>`).join(""); }

function renderLogs(logs) {
  $("#log-rows").innerHTML = logs.map((event) => `<tr><td>${new Date(event.timestamp * 1000).toLocaleTimeString()}</td><td>${escapeHtml(event.gesture || "—")}</td><td>${escapeHtml(event.hand || "—")}</td><td>${event.confidence == null ? "—" : `${Math.round(event.confidence * 100)}%`}</td><td>${escapeHtml(event.application || "—")}</td><td>${escapeHtml(event.action || "—")}</td><td><span class="tag ${event.success === 0 ? "bad" : ""}">${event.success == null ? "detected" : event.success ? "success" : "error"}</span></td><td>${event.latency_ms == null ? "—" : `${event.latency_ms.toFixed(1)} ms`}</td></tr>`).join("");
}

async function loadAll() {
  const [status, gestures, actions, profiles, macros, settings, cameras] = await Promise.all([api("/api/status"), api("/api/gestures"), api("/api/actions"), api("/api/profiles"), api("/api/macros"), api("/api/settings"), api("/api/cameras")]);
  state.gestures = gestures; state.actions = actions; state.profiles = profiles; state.macros = macros;
  renderStatus(status); renderGestures(); renderActions(); renderProfiles(); renderMacros();
  const mouse = settings.mouse; for (const field of ["smoothing","sensitivity","speed","dead_zone"]) { const input = $(`#calibration-form [name="${field}"]`); input.value = mouse[field]; $(`#out-${field}`).value = mouse[field]; }
  for (const field of ["left","top","right","bottom"]) $(`#calibration-form [name="${field}"]`).value = mouse.active_zone[field];
  $("#camera-select").innerHTML = cameras.devices.map((camera) => `<option value="${camera.index}" ${camera.index === settings.camera.index ? "selected" : ""}>${escapeHtml(camera.name)}</option>`).join("") || `<option value="0">Camera 0</option>`;
  $("#cal-permission").textContent = cameras.authorization;
  renderLogs(await api("/api/logs?limit=300"));
  connectWebSocket();
}

function connectWebSocket() {
  state.ws?.close(); const protocol = location.protocol === "https:" ? "wss" : "ws";
  state.ws = new WebSocket(`${protocol}://${location.host}/api/ws?token=${encodeURIComponent(state.token)}`);
  state.ws.onmessage = ({ data }) => { const event = JSON.parse(data); if (["status","metrics","engine_state"].includes(event.type)) renderStatus(event.payload); if (event.type === "gesture") { $("#live-gesture").textContent = `Gesture: ${event.payload.gesture}`; $("#live-confidence").textContent = `Confidence: ${Math.round(event.payload.confidence * 100)}%`; } if (event.type === "action") { toast(`${event.payload.name}: ${event.payload.success ? "completed" : event.payload.error}`); api("/api/logs?limit=300").then(renderLogs); } };
  state.ws.onclose = () => setTimeout(connectWebSocket, 1800);
}

function actionFromForm(form) {
  const data = new FormData(form); const type = data.get("type"); const value = String(data.get("value") || "").trim(); const extra = String(data.get("extra") || "").trim(); const action = { type };
  if (type === "keypress") action.keys = value;
  else if (type === "text") action.value = value;
  else if (type === "mouse_click") { action.button = value || "left"; action.count = Number(extra || 1); }
  else if (["mouse_down", "mouse_up"].includes(type)) action.button = value || "left";
  else if (type === "scroll") { const [dx, dy] = value.split(",").map(Number); action.dx = dx || 0; action.dy = dy || 0; }
  else if (type === "system") action.system_action = value;
  else if (type === "media") { action.media_command = value; if (extra) action.value = Number(extra); }
  else if (type === "window") action.window_action = value;
  else if (type === "open_app") action.application = value;
  else if (type === "shortcut") action.name = value;
  else if (type === "http") { action.url = value; action.method = extra || "POST"; const body = String(data.get("body") || "").trim(); if (body) action.body = JSON.parse(body); }
  else if (type === "shell") action.command = value;
  else if (type === "applescript") action.script = value;
  return action;
}

function addMacroStep(type = "keypress", value = "") {
  const step = document.createElement("div"); step.className = "macro-step"; step.innerHTML = `<span class="handle">⋮⋮</span><select><option value="keypress">Keypress</option><option value="delay">Wait</option><option value="text">Type text</option><option value="mouse_click">Mouse click</option><option value="mouse_down">Mouse down</option><option value="mouse_up">Mouse up</option><option value="scroll">Scroll dx,dy</option><option value="open_app">Open app</option><option value="shortcut">Shortcut</option><option value="system">macOS action</option><option value="window">Window action</option><option value="media">Media</option><option value="shell">Shell</option><option value="applescript">AppleScript</option><option value="http">HTTP URL</option><option value="macro">Nested macro ID</option></select><input value="${escapeHtml(value)}" placeholder="cmd+space or 300"><button type="button" aria-label="Remove">×</button>`; $("select", step).value = type; $("button", step).onclick = () => step.remove(); $("#macro-steps").append(step);
}

function macroStepData(step) { const type = $("select", step).value; const value = $("input", step).value; if (type === "delay") return { type, ms: Number(value) }; if (type === "text") return { type, value }; if (type === "keypress") return { type, keys: value }; if (["mouse_click", "mouse_down", "mouse_up"].includes(type)) return { type, button: value || "left" }; if (type === "scroll") { const [dx, dy] = value.split(",").map(Number); return { type, dx: dx || 0, dy: dy || 0 }; } if (type === "open_app") return { type, application: value }; if (type === "shortcut") return { type, name: value }; if (type === "system") return { type, system_action: value }; if (type === "window") return { type, window_action: value }; if (type === "shell") return { type, command: value }; if (type === "applescript") return { type, script: value }; if (type === "http") return { type, url: value, method: "POST" }; if (type === "macro") return { type, macro_id: Number(value) }; return { type, media_command: value }; }

function bindEvents() {
  $$(".nav").forEach((button) => button.onclick = () => openView(button.dataset.view)); $$('[data-open-view]').forEach((button) => button.onclick = () => openView(button.dataset.openView));
  $("#arm-button").onclick = async () => { renderStatus(await api("/api/engine/arm", { method: "POST", body: "{}" })); };
  $("#pause-button").onclick = async () => { renderStatus(await api("/api/engine/pause", { method: "POST", body: "{}" })); };
  $("#test-mode").onchange = async (event) => renderStatus(await api("/api/engine/test-mode", { method: "POST", body: JSON.stringify({ enabled: event.target.checked }) }));
  $("#preview-toggle").onclick = async () => { state.preview = !state.preview; await api("/api/preview", { method: "POST", body: JSON.stringify({ enabled: state.preview }) }); $("#camera-placeholder").hidden = state.preview; $("#camera-stream").hidden = !state.preview; $("#preview-toggle").textContent = state.preview ? "Disable preview" : "Enable preview"; $("#camera-stream").src = state.preview ? `/api/preview.mjpeg?token=${encodeURIComponent(state.token)}&t=${Date.now()}` : ""; };
  $("#new-gesture").onclick = () => $("#gesture-form").classList.remove("hidden"); $$('[data-cancel-form]').forEach((button) => button.onclick = () => $(`#${button.dataset.cancelForm}`).classList.add("hidden"));
  $("#gesture-form").onsubmit = async (event) => { event.preventDefault(); const body = Object.fromEntries(new FormData(event.target)); const expression = body.expression.trim(); delete body.expression; body.metadata = expression ? { expression } : {}; await api("/api/gestures", { method: "POST", body: JSON.stringify(body) }); state.gestures = await api("/api/gestures"); renderGestures(); event.target.reset(); event.target.classList.add("hidden"); toast("Gesture created"); };
  $("#gesture-rows").onclick = async (event) => { const row = event.target.closest("tr"); if (!row) return; if (event.target.matches("[data-save-gesture]")) { const body = {}; $$('[data-field]', row).forEach((input) => body[input.dataset.field] = input.type === "checkbox" ? input.checked : input.type === "number" ? Number(input.value) : input.value); await api(`/api/gestures/${row.dataset.id}`, { method: "PATCH", body: JSON.stringify(body) }); toast("Gesture settings applied"); } else if (event.target.matches("[data-record-gesture]")) { if (!state.status.running) await api("/api/engine/start", { method: "POST", body: "{}" }); const recording = await api("/api/recording"); if (recording.active) { const result = await api("/api/recording/stop", { method: "POST", body: "{}" }); toast(`Sample saved (${result.frames} frames)`); $$('[data-record-gesture]').forEach((button) => button.textContent = "Record"); } else { await api("/api/recording/start", { method: "POST", body: JSON.stringify({ gesture_id: Number(row.dataset.id) }) }); event.target.textContent = "Stop & save"; toast("Recording started — perform the gesture several times"); } } };
  $("#action-type").onchange = (event) => $("#danger-zone").classList.toggle("hidden", !["shell","applescript"].includes(event.target.value));
  $("#action-form").onsubmit = async (event) => { event.preventDefault(); const form = event.target; const action = actionFromForm(form); const dangerous = ["shell","applescript"].includes(action.type); const approve = new FormData(form).get("approve") === "on"; const body = { name: new FormData(form).get("name"), action, approve_dangerous: approve, confirmation: dangerous && approve ? "APPROVE DANGEROUS ACTION" : null }; await api("/api/actions", { method: "POST", body: JSON.stringify(body) }); state.actions = await api("/api/actions"); renderActions(); renderProfiles(); form.reset(); $("#danger-zone").classList.add("hidden"); toast("Action saved"); };
  $("#test-action").onclick = async () => { const action = actionFromForm($("#action-form")); if (["shell","applescript","macro"].includes(action.type)) return toast("Save and explicitly approve dangerous actions before testing", true); const result = await api("/api/test/action", { method: "POST", body: JSON.stringify(action) }); toast(result.message || "Action tested"); };
  $("#mapping-form").onsubmit = async (event) => { event.preventDefault(); const data = Object.fromEntries(new FormData(event.target)); data.profile_id = Number(data.profile_id); data.action_id = Number(data.action_id); data.conditions = {}; await api("/api/mappings", { method: "POST", body: JSON.stringify(data) }); state.profiles = await api("/api/profiles"); renderProfiles(); toast("Mapping active immediately"); };
  $("#profile-form").onsubmit = async (event) => { event.preventDefault(); const body = Object.fromEntries(new FormData(event.target)); body.priority = Number(body.priority); if (!body.bundle_id) body.bundle_id = null; if (!body.application) body.application = null; await api("/api/profiles", { method: "POST", body: JSON.stringify(body) }); state.profiles = await api("/api/profiles"); renderProfiles(); event.target.reset(); toast("Profile created"); };
  $("#add-macro-step").onclick = () => addMacroStep(); $("#macro-form").onsubmit = async (event) => { event.preventDefault(); const data = new FormData(event.target); const steps = $$(".macro-step").map(macroStepData); const approve = data.get("approve") === "on"; const dangerous = steps.some((step) => ["shell", "applescript"].includes(step.type)); const body = { name: data.get("name"), timeout_ms: Number(data.get("timeout_ms")), steps, approve_dangerous: approve, confirmation: dangerous && approve ? "APPROVE DANGEROUS ACTION" : null }; await api("/api/macros", { method: "POST", body: JSON.stringify(body) }); state.macros = await api("/api/macros"); renderMacros(); toast("Macro created"); };
  $$(`#calibration-form input[type="range"]`).forEach((input) => input.oninput = () => $(`#out-${input.name}`).value = input.value); $("#calibration-form").onsubmit = async (event) => { event.preventDefault(); const data = new FormData(event.target); const active_zone = {}; for (const name of ["left","top","right","bottom"]) active_zone[name] = Number(data.get(name)); const body = { data: { camera: { index: Number(data.get("camera")) }, mouse: { smoothing: Number(data.get("smoothing")), sensitivity: Number(data.get("sensitivity")), speed: Number(data.get("speed")), dead_zone: Number(data.get("dead_zone")), active_zone } } }; await api("/api/settings", { method: "PATCH", body: JSON.stringify(body) }); toast("Calibration applied"); };
  $("#refresh-logs").onclick = async () => renderLogs(await api("/api/logs?limit=300"));
  $("#token-form").onsubmit = (event) => { event.preventDefault(); state.token = $("#token-input").value.trim(); localStorage.setItem("skeleton-token", state.token); $("#token-dialog").close(); loadAll().catch((error) => toast(error.message, true)); };
}

state.token = currentToken(); bindEvents(); addMacroStep("keypress", "cmd+space"); addMacroStep("delay", "300"); addMacroStep("text", "Safari"); addMacroStep("keypress", "enter");
if (!state.token) $("#token-dialog").showModal();
loadAll().catch((error) => { toast(error.message, true); if (/token|401/i.test(error.message)) $("#token-dialog").showModal(); });
openView(location.hash.slice(1) || "dashboard");
