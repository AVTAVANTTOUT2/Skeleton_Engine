const state = { token: "", status: {}, gestures: [], actions: [], profiles: [], macros: [], preview: false, ws: null, tutorial: null, tutorialOn: false, tutorialPicked: new Set(), tutorialPassed: new Set(), tutorialLog: [], tutorialLogTimer: null };

const VERDICTS = {
  fired: "Reconnu ✓", holding: "Maintenez…", cooldown: "Pause", close: "Presque",
  low: "Non détecté", ambiguous: "Ambigu", moving: "Bougez moins",
  reserved: "Réservé curseur", disabled: "Désactivé", waiting: "En attente",
};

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

function renderTutorial() {
  const data = state.tutorial;
  if (!data) return;
  const banner = [];
  banner.push(`<span>Main de contrôle : <b>${escapeHtml(data.control_hand)}</b></span>`);
  banner.push(`<span>Armer : <b>${escapeHtml(data.arm_gesture)}</b> · Désarmer : <b>${escapeHtml(data.disarm_gesture)}</b></span>`);
  if (data.cursor_mode && data.reserved.length) banner.push(`<span class="warn">Mode curseur actif — ${data.reserved.map(escapeHtml).join(" et ")} sont réservés (clic / défilement)</span>`);
  $("#tutorial-banner").innerHTML = banner.join("");
  const rows = data.gestures.filter((gesture) => gesture.kind !== "reserved");
  if (!state.tutorialPicked.size) rows.forEach((gesture) => state.tutorialPicked.add(gesture.name));
  $("#tutorial-list").innerHTML = rows.map((gesture) => {
    const picked = state.tutorialPicked.has(gesture.name);
    const marker = Math.round((gesture.threshold || 0) * 100);
    return `<article class="tuto-card ${picked ? "" : "muted"}" data-gesture="${escapeHtml(gesture.name)}">
      <label><input type="checkbox" data-pick ${picked ? "checked" : ""} aria-label="Tester ${escapeHtml(gesture.label)}"></label>
      <div class="tuto-body">
        <div class="tuto-head"><strong>${escapeHtml(gesture.label)}</strong><code>${escapeHtml(gesture.name)}</code><span class="tuto-pass" data-pass hidden>✓ réussi</span><span class="tuto-verdict" data-verdict-el>—</span></div>
        <p class="tuto-howto">${escapeHtml(gesture.howto)}</p>
        <p class="tuto-advice" data-advice>${escapeHtml(gesture.detail)}</p>
        ${gesture.kind === "static" ? `<div class="tuto-meter"><i data-bar></i><b style="left:${marker}%"></b></div>` : ""}
        <div class="tuto-foot"><span>${gesture.action ? `→ ${escapeHtml(gesture.action)}` : "aucune action mappée"}</span><span data-score>${gesture.kind === "static" ? `seuil ${marker}%` : `${escapeHtml(gesture.kind)}`}</span></div>
      </div>
    </article>`;
  }).join("");
}

function applyCoaching(payload) {
  $("#tuto-hand").textContent = payload.hands ? `${payload.hand || "?"} (${payload.hands})` : "aucune";
  $("#tuto-stability").textContent = payload.hands ? (payload.stable ? "stable" : "en mouvement") : "—";
  $("#tuto-armed").textContent = payload.armed ? "armé" : "désarmé";
  for (const [name, info] of Object.entries(payload.gestures || {})) {
    const card = $(`.tuto-card[data-gesture="${CSS.escape(name)}"]`);
    if (!card) continue;
    const picked = state.tutorialPicked.has(name);
    const badge = $("[data-verdict-el]", card);
    badge.dataset.verdict = picked ? info.verdict : "";
    badge.textContent = picked ? (VERDICTS[info.verdict] || info.verdict) : "—";
    if (picked) $("[data-advice]", card).textContent = info.advice || "";
    const bar = $("[data-bar]", card);
    if (bar && info.kind === "static") {
      const score = Math.max(0, Math.min(1, info.score ?? 0));
      bar.style.width = `${Math.round(score * 100)}%`;
      bar.className = score >= info.threshold ? "pass" : score >= info.threshold - 0.12 ? "near" : "";
      $("[data-score]", card).textContent = `${Math.round(score * 100)}% / seuil ${Math.round(info.threshold * 100)}%`;
    }
    if (picked && info.verdict === "fired" && !state.tutorialPassed.has(name)) {
      state.tutorialPassed.add(name);
      $("[data-pass]", card).hidden = false;
      $("#tuto-passed").textContent = state.tutorialPassed.size;
      toast(`${name} reconnu`);
    }
    card.classList.toggle("hit", picked && ["fired", "holding"].includes(info.verdict));
  }
}


const STAGE_FR = {
  dispatched: ["Action lancée", "ok"],
  test_mode: ["Reconnu (mode test)", "ok"],
  no_mapping: ["Aucune action associée", "bad"],
  not_armed: ["Moteur désarmé", "bad"],
  reserved: ["Réservé au curseur", "warn"],
  dwell: ["Maintien en cours", "warn"],
  cooldown: ["En temporisation", "warn"],
  below_confidence: ["Score trop bas", "warn"],
  motion_rejected: ["Mouvement rejeté", "bad"],
  outranked: ["Classé comme un autre geste", "warn"],
};

const GATE_FR = {
  displacement: "amplitude insuffisante",
  linearity: "trajectoire pas assez droite",
  dominance: "direction pas assez nette",
  duration_too_short: "trop bref",
  too_fast_for_a_drag: "trop rapide pour un mouvement lent",
  timing: "durée hors plage",
};

function logWhy(entry) {
  const d = entry.detail || {};
  if (entry.kind === "motion") {
    const bits = [];
    if (d.rejected_by) bits.push(GATE_FR[d.rejected_by] || d.rejected_by);
    if (d.speed !== undefined) bits.push(`vitesse ${d.speed} (pic ${d.peak_speed}, seuil swipe ${d.swipe_speed_threshold})`);
    if (d.displacement !== undefined) bits.push(`amplitude ${d.displacement}`);
    if (d.won_in_subwindow) bits.push("classé sur une portion rapide du mouvement");
    return bits.join(" · ");
  }
  const bits = [];
  if (d.confidence !== undefined) bits.push(`score ${d.confidence} / seuil ${d.threshold}`);
  if (d.dwell_progress) bits.push(`maintien ${Math.round(d.dwell_progress * 100)}%`);
  if (d.action) bits.push(d.action);
  if (d.application) bits.push(`dans ${d.application}`);
  if (d.safety_mode) bits.push(d.safety_mode);
  return bits.join(" · ");
}

async function refreshTutorialLog() {
  if (!state.tutorialOn) return;
  let data;
  try { data = await api("/api/tutorial/logs?limit=120"); } catch { return; }
  state.tutorialLog = data.entries || [];
  const box = $("#tuto-log");
  if (!state.tutorialLog.length) { box.innerHTML = `<p class="empty">Aucun geste enregistré pour l'instant.</p>`; return; }
  box.innerHTML = state.tutorialLog.map((entry) => {
    const [label, tone] = STAGE_FR[entry.stage] || [entry.stage, ""];
    const clock = new Date(entry.at * 1000).toLocaleTimeString("fr-FR", { hour12: false });
    return `<div class="row"><time>${clock}</time><b>${escapeHtml(entry.gesture)}</b>` +
      `<span class="stage ${tone}">${escapeHtml(label)}</span>` +
      `<span class="why">${escapeHtml(logWhy(entry))}</span></div>`;
  }).join("");
}

async function setTutorial(on) {
  state.tutorialOn = on;
  await api("/api/coaching", { method: "POST", body: JSON.stringify({ enabled: on }) });
  await api("/api/preview", { method: "POST", body: JSON.stringify({ enabled: on }) });
  if (on && !state.status.test_mode) await api("/api/engine/test-mode", { method: "POST", body: JSON.stringify({ enabled: true }) });
  $("#tutorial-placeholder").hidden = on;
  $("#tutorial-stream").hidden = !on;
  $("#tutorial-stream").src = on ? `/api/preview.mjpeg?token=${encodeURIComponent(state.token)}&t=${Date.now()}` : "";
  $("#tutorial-toggle").textContent = on ? "Arrêter le tuto" : "Démarrer le tuto";
  clearInterval(state.tutorialLogTimer);
  if (on) { state.tutorialLogTimer = setInterval(refreshTutorialLog, 1000); refreshTutorialLog(); }
  $("#tuto-hint").textContent = on
    ? "Le mode test est activé : les gestes sont reconnus et affichés, mais aucune action n'est exécutée."
    : "Le tuto n'exécute aucune action : le mode test est activé automatiquement.";
}

async function loadAll() {
  const [status, gestures, actions, profiles, macros, settings, cameras] = await Promise.all([api("/api/status"), api("/api/gestures"), api("/api/actions"), api("/api/profiles"), api("/api/macros"), api("/api/settings"), api("/api/cameras")]);
  state.gestures = gestures; state.actions = actions; state.profiles = profiles; state.macros = macros;
  renderStatus(status); renderGestures(); renderActions(); renderProfiles(); renderMacros();
  const mouse = settings.mouse; for (const field of ["smoothing","sensitivity","speed","dead_zone"]) { const input = $(`#calibration-form [name="${field}"]`); input.value = mouse[field]; $(`#out-${field}`).value = mouse[field]; }
  for (const field of ["left","top","right","bottom"]) $(`#calibration-form [name="${field}"]`).value = mouse.active_zone[field];
  $("#camera-select").innerHTML = cameras.devices.map((camera) => `<option value="${camera.index}" ${camera.index === settings.camera.index ? "selected" : ""}>${escapeHtml(camera.name)}</option>`).join("") || `<option value="0">Camera 0</option>`;
  $("#cal-permission").textContent = cameras.authorization;
  state.tutorial = await api("/api/tutorial");
  renderTutorial();
  renderLogs(await api("/api/logs?limit=300"));
  connectWebSocket();
}

function connectWebSocket() {
  state.ws?.close(); const protocol = location.protocol === "https:" ? "wss" : "ws";
  state.ws = new WebSocket(`${protocol}://${location.host}/api/ws?token=${encodeURIComponent(state.token)}`);
  state.ws.onmessage = ({ data }) => { const event = JSON.parse(data); if (["status","metrics","engine_state"].includes(event.type)) renderStatus(event.payload); if (event.type === "gesture") { $("#live-gesture").textContent = `Gesture: ${event.payload.gesture}`; $("#live-confidence").textContent = `Confidence: ${Math.round(event.payload.confidence * 100)}%`; } if (event.type === "coaching") applyCoaching(event.payload); if (event.type === "action") { toast(`${event.payload.name}: ${event.payload.success ? "completed" : event.payload.error}`); api("/api/logs?limit=300").then(renderLogs); } };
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
  $("#tutorial-toggle").onclick = () => setTutorial(!state.tutorialOn).catch((error) => toast(error.message, true));
  $("#tutorial-list").onchange = (event) => { if (!event.target.matches("[data-pick]")) return; const card = event.target.closest(".tuto-card"); const name = card.dataset.gesture; if (event.target.checked) state.tutorialPicked.add(name); else state.tutorialPicked.delete(name); card.classList.toggle("muted", !event.target.checked); };
  $("#tuto-log-copy").onclick = async () => {
    const text = (state.tutorialLog || []).map((e) =>
      `${new Date(e.at * 1000).toISOString()} ${e.gesture} [${e.stage}] ${JSON.stringify(e.detail)}`).join("\n");
    await navigator.clipboard.writeText(text || "(journal vide)");
    toast("Journal copié");
  };
  $("#tuto-log-clear").onclick = () => { state.tutorialLog = []; $("#tuto-log").innerHTML = `<p class="empty">Journal vidé.</p>`; };
  $("#tutorial-all").onclick = () => { state.tutorial?.gestures.forEach((gesture) => { if (gesture.kind !== "reserved") state.tutorialPicked.add(gesture.name); }); renderTutorial(); };
  $("#tutorial-none").onclick = () => { state.tutorialPicked.clear(); $$("#tutorial-list [data-pick]").forEach((box) => { box.checked = false; box.closest(".tuto-card").classList.add("muted"); }); };
  $("#refresh-logs").onclick = async () => renderLogs(await api("/api/logs?limit=300"));
  $("#token-form").onsubmit = (event) => { event.preventDefault(); state.token = $("#token-input").value.trim(); localStorage.setItem("skeleton-token", state.token); $("#token-dialog").close(); loadAll().catch((error) => toast(error.message, true)); };
}

state.token = currentToken(); bindEvents(); addMacroStep("keypress", "cmd+space"); addMacroStep("delay", "300"); addMacroStep("text", "Safari"); addMacroStep("keypress", "enter");
if (!state.token) $("#token-dialog").showModal();
loadAll().catch((error) => { toast(error.message, true); if (/token|401/i.test(error.message)) $("#token-dialog").showModal(); });
openView(location.hash.slice(1) || "dashboard");
