const byId = (id) => document.getElementById(id);

const state = {
  authenticated: false,
  timer: null,
  status: null,
  lastState: "",
  logTab: "all",
  inspectedSource: null,
};

const BUSY_STATES = new Set(["VALIDATING", "STARTING", "RUNNING", "RECONNECTING", "STOPPING"]);
const STATE_LABELS = {
  IDLE: "Chưa phát",
  VALIDATING: "Đang kiểm tra nguồn",
  STARTING: "Đang khởi động",
  RUNNING: "Đang gửi luồng",
  RECONNECTING: "Đang kết nối lại",
  STOPPING: "Đang dừng",
  COMPLETED: "Đã phát hết",
  STOPPED: "Đã dừng",
  ERROR: "Có lỗi",
};
const DEST_STATUS = {
  pending: "Chờ",
  connecting: "Đang kết nối",
  running: "Đang gửi · chưa xác nhận LIVE",
  error: "Lỗi",
  stopped: "Đã dừng",
  completed: "Hoàn tất",
};
const DEST_LABELS = { youtube: "YouTube Live", tiktok: "TikTok Live" };

function getCookie(name) {
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const item = part.trim();
    if (item.startsWith(prefix)) return decodeURIComponent(item.slice(prefix.length));
  }
  return "";
}

function message(element, text, isError = false) {
  if (!element) return;
  element.textContent = text || "";
  element.className = "msg" + (text ? (isError ? " error" : " ok") : "");
}

async function api(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const token = getCookie("toolnet_csrf");
    if (token) headers["X-CSRF-Token"] = token;
  }
  const response = await fetch(path, {
    credentials: "same-origin",
    cache: "no-store",
    ...options,
    method,
    headers,
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== "/api/login") {
    showLogin();
    throw new Error(data.detail || "Cần đăng nhập.");
  }
  if (!response.ok) {
    const detail = data.detail || `HTTP ${response.status}`;
    throw new Error(typeof detail === "string" ? detail : "Dữ liệu không hợp lệ.");
  }
  return data;
}

function showLogin() {
  state.authenticated = false;
  state.lastState = "";
  state.inspectedSource = null;
  if (state.timer) clearInterval(state.timer);
  state.timer = null;
  byId("login-screen").classList.remove("hidden");
  byId("dashboard").classList.add("hidden");
  byId("logout").classList.add("hidden");
  byId("badge").textContent = "Yêu cầu đăng nhập";
  byId("badge").className = "pill";
}

async function showDashboard() {
  state.authenticated = true;
  byId("login-screen").classList.add("hidden");
  byId("dashboard").classList.remove("hidden");
  byId("logout").classList.remove("hidden");
  await updateStatus();
  if (state.timer) clearInterval(state.timer);
  state.timer = setInterval(updateStatus, 2000);
}

function pillClass(name) {
  if (name === "RUNNING") return "warn";
  if (name === "ERROR") return "bad";
  if (["VALIDATING", "STARTING", "STOPPING", "RECONNECTING"].includes(name)) return "warn";
  return "";
}

function badgeClass(name) {
  if (name === "RUNNING") return "warn";
  if (name === "ERROR") return "bad";
  if (["VALIDATING", "STARTING", "STOPPING", "RECONNECTING"].includes(name)) return "warn";
  if (name === "COMPLETED") return "ok";
  return "";
}

function liveLabel(value) {
  if (value === "live") return "Đang phát";
  if (value === "replay") return "Bản phát lại";
  return "Chưa xác định";
}

function sourceStatusLabel(source) {
  if (!source || !source.platform) return "Chưa kiểm tra";
  const live = source.live_status === "live" ? "Live" : source.live_status === "replay" ? "Replay" : "Không rõ";
  return `${source.platform_label || source.platform} · ${live}`;
}

function renderSource(source) {
  const data = source || {};
  byId("meta-platform").textContent = data.platform_label || data.platform || "—";
  byId("meta-title").textContent = data.title || "—";
  byId("meta-live").textContent = liveLabel(data.live_status);
  byId("meta-resolution").textContent = data.resolution || "—";
  byId("meta-fps").textContent = data.fps ? String(data.fps) : "—";
  byId("meta-vcodec").textContent = data.video_codec ? data.video_codec.toUpperCase() : "—";
  byId("meta-acodec").textContent = data.audio_codec ? data.audio_codec.toUpperCase() : "—";
  byId("meta-duration").textContent = data.duration || "—";

  const badge = byId("source-badge");
  if (!data.platform) {
    badge.textContent = "Chưa kiểm tra";
    badge.className = "badge";
    return;
  }
  badge.textContent = liveLabel(data.live_status);
  badge.className = "badge " + (data.live_status === "live" ? "live" : data.live_status === "replay" ? "ok" : "warn");
}

function destBadgeClass(status) {
  if (status === "running") return "warn";
  if (status === "error") return "bad";
  if (status === "completed") return "ok";
  if (status === "stopped") return "warn";
  return "warn";
}

function renderDestinations(destinations) {
  const container = byId("destination-status");
  container.textContent = "";
  let items = destinations;
  if (!items.length) {
    items = [];
    if (byId("dest-youtube").checked) {
      items.push({ platform: "youtube", label: "YouTube Live", host: "a.rtmps.youtube.com", status: "pending" });
    }
    if (byId("dest-tiktok").checked) {
      items.push({ platform: "tiktok", label: "TikTok Live", host: "Chưa nhập Server URL", status: "pending" });
    }
  }
  if (!items.length) {
    const empty = document.createElement("p");
    empty.className = "muted";
    empty.textContent = "Chưa chọn đầu ra.";
    container.append(empty);
    return;
  }
  for (const item of items) {
    const row = document.createElement("div");
    row.className = "dest-row";

    const head = document.createElement("div");
    head.className = "dest-row-head";

    const name = document.createElement("b");
    name.textContent = item.label || DEST_LABELS[item.platform] || item.platform;

    const badge = document.createElement("span");
    badge.className = "badge " + destBadgeClass(item.status);
    badge.textContent = DEST_STATUS[item.status] || item.status;

    head.append(name, badge);
    row.append(head);

    const host = document.createElement("small");
    host.textContent = item.host || "—";
    row.append(host);

    const globalState = (state.status && state.status.state) || "IDLE";
    const activeStatus = ["pending", "connecting", "running"].includes(item.status);
    const restartable = ["stopped", "error", "completed"].includes(item.status) && globalState === "RUNNING";
    if (activeStatus || restartable) {
      const actions = document.createElement("div");
      actions.className = "dest-actions";
      const button = document.createElement("button");
      button.type = "button";
      button.className = activeStatus ? "mini-btn danger" : "mini-btn secondary";
      button.dataset.destination = item.platform;
      button.dataset.action = activeStatus ? "stop" : "start";
      button.textContent = activeStatus ? "Dừng riêng" : "Chạy lại";
      actions.append(button);
      row.append(actions);
    }

    if (item.error) {
      const error = document.createElement("div");
      error.className = "dest-error";
      error.textContent = item.error;
      row.append(error);
    }
    container.append(row);
  }
}

function renderLogs(status) {
  const allLogs = Array.isArray(status.logs) ? status.logs : [];
  const destinationLogs = status.destination_logs || {};
  const lines = state.logTab === "all" ? allLogs : destinationLogs[state.logTab] || [];
  const logs = byId("logs");
  logs.textContent = lines.length ? lines.join("\n") : "Chưa có hoạt động.";
  logs.scrollTop = logs.scrollHeight;
}

function syncDestinationInputs(busy) {
  const youtube = byId("dest-youtube").checked;
  const tiktok = byId("dest-tiktok").checked;
  byId("youtube-fields").classList.toggle("hidden", !youtube);
  byId("tiktok-fields").classList.toggle("hidden", !tiktok);
  byId("youtube-key").disabled = busy || !youtube;
  byId("tiktok-server").disabled = busy || !tiktok;
  byId("tiktok-key").disabled = busy || !tiktok;
  byId("validate-youtube").disabled = busy || !youtube;
  byId("validate-tiktok").disabled = busy || !tiktok;
}

function renderStatus(status) {
  const name = status.state || "IDLE";
  const busy = BUSY_STATES.has(name);
  const stopping = name === "STOPPING";

  byId("session-state").textContent = name;
  byId("session-id").textContent = status.session_id ? `ID ${status.session_id}` : "—";

  const badge = byId("badge");
  badge.textContent = STATE_LABELS[name] || name;
  badge.className = "pill " + pillClass(name);

  const engineBadge = byId("engine-badge");
  engineBadge.textContent = status.engine_pid ? `PID ${status.engine_pid}` : STATE_LABELS[name] || name;
  engineBadge.className = "badge " + badgeClass(name);

  byId("start-btn").disabled = busy;
  byId("stop-btn").disabled = !busy || stopping;
  byId("source").disabled = busy;
  byId("inspect-btn").disabled = busy;
  byId("dest-youtube").disabled = busy;
  byId("dest-tiktok").disabled = busy;
  byId("authorized").disabled = busy;
  byId("video-mode").disabled = busy;
  syncDestinationInputs(busy);

  byId("elapsed").textContent = status.elapsed_media || "00:00:00";
  byId("bitrate").textContent = status.bitrate || "—";
  byId("speed").textContent = status.speed || "—";
  byId("engine-fps").textContent = status.engine_fps || "—";
  byId("resolution").textContent = status.resolution || "—";
  byId("total").textContent = status.total_size || "—";
  byId("cpu").textContent = status.cpu_percent ? `${status.cpu_percent}%` : "—";
  byId("ram").textContent = status.rss_mb ? `${status.rss_mb} MB` : "—";
  byId("system-cpu").textContent = status.system_cpu_percent ? `${status.system_cpu_percent}%` : "—";
  byId("system-ram").textContent = status.system_ram_percent ? `${status.system_ram_percent}%` : "—";
  const activeSource = status.source && status.source.platform ? status.source : state.inspectedSource;
  byId("source-status").textContent = sourceStatusLabel(activeSource);

  if (activeSource) renderSource(activeSource);
  renderDestinations(Array.isArray(status.destinations) ? status.destinations : []);
  renderLogs(status);

  const actionMessage = byId("action-message");
  if (status.error) {
    message(actionMessage, status.error, name === "ERROR");
  } else if (name === "COMPLETED" && state.lastState !== "COMPLETED") {
    message(actionMessage, "Đã phát hết nguồn.", false);
  } else if (name === "STOPPED" && state.lastState !== "STOPPED") {
    message(actionMessage, "Đã dừng phiên phát.", false);
  }
  state.lastState = name;
}

async function updateStatus() {
  if (!state.authenticated) return;
  try {
    const status = await api("/api/status");
    state.status = status;
    renderStatus(status);
  } catch (error) {
    if (state.authenticated) {
      message(byId("action-message"), `Mất kết nối quản lý: ${error.message}`, true);
    }
  }
}

async function inspectSource() {
  const url = byId("source").value.trim();
  if (!url) {
    message(byId("source-message"), "Nhập URL nguồn trước.", true);
    return;
  }
  const button = byId("inspect-btn");
  button.disabled = true;
  message(byId("source-message"), "Đang kiểm tra nguồn...", false);
  try {
    const result = await api("/api/sources/inspect", {
      method: "POST",
      body: JSON.stringify({ url }),
    });
    state.inspectedSource = result.source || null;
    renderSource(result.source || {});
    message(byId("source-message"), "Đã kiểm tra nguồn.", false);
  } catch (error) {
    message(byId("source-message"), error.message, true);
    byId("source-badge").textContent = "Lỗi";
    byId("source-badge").className = "badge bad";
  } finally {
    const name = (state.status && state.status.state) || "IDLE";
    button.disabled = BUSY_STATES.has(name);
  }
}

async function validateDestination(platform) {
  const payload = { platform };
  if (platform === "youtube") {
    payload.stream_key = byId("youtube-key").value.trim();
    if (!payload.stream_key) {
      message(byId("youtube-message"), "Nhập YouTube Stream Key trước.", true);
      return;
    }
  } else {
    payload.server_url = byId("tiktok-server").value.trim();
    payload.stream_key = byId("tiktok-key").value.trim();
    if (!payload.server_url || !payload.stream_key) {
      message(byId("tiktok-message"), "Nhập TikTok Server URL và Stream Key trước.", true);
      return;
    }
  }
  const button = byId(`validate-${platform}`);
  const target = byId(`${platform}-message`);
  button.disabled = true;
  message(target, "Đang kiểm tra cấu hình...", false);
  try {
    const result = await api("/api/destinations/validate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    message(target, result.message || (result.ok ? "Cấu hình hợp lệ." : "Không kết nối được."), !result.ok);
  } catch (error) {
    message(target, error.message, true);
  } finally {
    const name = (state.status && state.status.state) || "IDLE";
    syncDestinationInputs(BUSY_STATES.has(name));
  }
}

function selectedDestinations() {
  const destinations = [];
  if (byId("dest-youtube").checked) {
    const key = byId("youtube-key").value.trim();
    if (!key) throw new Error("Nhập YouTube Stream Key hoặc bỏ chọn YouTube.");
    destinations.push({ platform: "youtube", stream_key: key });
  }
  if (byId("dest-tiktok").checked) {
    const server = byId("tiktok-server").value.trim();
    const key = byId("tiktok-key").value.trim();
    if (!server || !key) throw new Error("Nhập TikTok Server URL và Stream Key hoặc bỏ chọn TikTok.");
    destinations.push({ platform: "tiktok", server_url: server, stream_key: key });
  }
  if (!destinations.length) throw new Error("Chọn ít nhất một đầu ra YouTube hoặc TikTok.");
  return destinations;
}

function clearKeys() {
  for (const [inputId, buttonId] of [
    ["youtube-key", "toggle-youtube"],
    ["tiktok-key", "toggle-tiktok"],
  ]) {
    const input = byId(inputId);
    input.value = "";
    input.type = "password";
    byId(buttonId).textContent = "Hiện";
  }
}

async function startLive() {
  const url = byId("source").value.trim();
  if (!url) {
    message(byId("action-message"), "Nhập URL nguồn trước.", true);
    return;
  }
  if (!byId("authorized").checked) {
    message(byId("action-message"), "Cần xác nhận quyền sử dụng nội dung.", true);
    return;
  }
  let destinations;
  try {
    destinations = selectedDestinations();
  } catch (error) {
    message(byId("action-message"), error.message, true);
    return;
  }
  byId("start-btn").disabled = true;
  message(byId("action-message"), "Đang gửi yêu cầu bắt đầu...", false);
  try {
    await api("/api/start", {
      method: "POST",
      body: JSON.stringify({
        source_url: url,
        authorized: true,
        destinations,
        settings: {
          video_mode: byId("video-mode").value,
          audio_mode: "auto",
          keep_aspect: true,
          replay_realtime: true,
        },
      }),
    });
    clearKeys();
    message(byId("action-message"), "Đã bắt đầu. Đang kiểm tra nguồn và kết nối đầu ra...", false);
    await updateStatus();
  } catch (error) {
    message(byId("action-message"), error.message, true);
    byId("start-btn").disabled = false;
  }
}

function openStopDialog() {
  const dialog = byId("stop-dialog");
  if (typeof dialog.showModal === "function") {
    dialog.showModal();
  } else if (window.confirm("Dừng phiên phát?")) {
    confirmStop();
  }
}

function closeStopDialog() {
  const dialog = byId("stop-dialog");
  if (dialog.open) dialog.close();
}

async function confirmStop() {
  const button = byId("confirm-stop");
  button.disabled = true;
  try {
    await api("/api/stop", { method: "POST", body: "{}" });
    message(byId("action-message"), "Đã yêu cầu dừng phiên phát.", false);
    await updateStatus();
  } catch (error) {
    message(byId("action-message"), error.message, true);
  } finally {
    button.disabled = false;
    closeStopDialog();
  }
}

async function controlDestination(button) {
  const platform = button.dataset.destination;
  const action = button.dataset.action;
  button.disabled = true;
  try {
    await api(`/api/destinations/${platform}/${action}`, { method: "POST", body: "{}" });
    message(byId("action-message"), action === "stop" ? "Đã yêu cầu dừng riêng đầu ra." : "Đã yêu cầu chạy lại đầu ra.", false);
    await updateStatus();
  } catch (error) {
    message(byId("action-message"), error.message, true);
  } finally {
    button.disabled = false;
  }
}

function toggleVisibility(inputId, buttonId) {
  const input = byId(inputId);
  const button = byId(buttonId);
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  button.textContent = show ? "Ẩn" : "Hiện";
}

function bindEvents() {
  byId("login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const password = byId("password").value;
    if (!password) {
      message(byId("login-message"), "Nhập mật khẩu quản trị.", true);
      return;
    }
    try {
      await api("/api/login", { method: "POST", body: JSON.stringify({ password }) });
      byId("password").value = "";
      message(byId("login-message"), "", false);
      await showDashboard();
    } catch (error) {
      message(byId("login-message"), error.message, true);
    }
  });

  byId("logout").addEventListener("click", async () => {
    try {
      await api("/api/logout", { method: "POST", body: "{}" });
    } catch {
      // Session may already be invalid.
    }
    showLogin();
  });

  byId("inspect-btn").addEventListener("click", inspectSource);
  byId("start-btn").addEventListener("click", startLive);
  byId("stop-btn").addEventListener("click", openStopDialog);
  byId("cancel-stop").addEventListener("click", closeStopDialog);
  byId("confirm-stop").addEventListener("click", confirmStop);
  byId("toggle-youtube").addEventListener("click", () => toggleVisibility("youtube-key", "toggle-youtube"));
  byId("toggle-tiktok").addEventListener("click", () => toggleVisibility("tiktok-key", "toggle-tiktok"));
  byId("validate-youtube").addEventListener("click", () => validateDestination("youtube"));
  byId("validate-tiktok").addEventListener("click", () => validateDestination("tiktok"));

  for (const id of ["dest-youtube", "dest-tiktok"]) {
    byId(id).addEventListener("change", () => {
      const name = (state.status && state.status.state) || "IDLE";
      syncDestinationInputs(BUSY_STATES.has(name));
    });
  }

  byId("destination-status").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-destination][data-action]");
    if (button) controlDestination(button);
  });

  byId("log-tabs").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-tab]");
    if (!button) return;
    state.logTab = button.dataset.tab;
    for (const tab of document.querySelectorAll(".tab")) {
      tab.classList.toggle("active", tab === button);
    }
    if (state.status) renderLogs(state.status);
  });

  const dialog = byId("stop-dialog");
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) closeStopDialog();
  });
}

async function init() {
  bindEvents();
  try {
    const session = await api("/api/session");
    if (session.authenticated && getCookie("toolnet_csrf")) {
      await showDashboard();
      return;
    }
    showLogin();
    if (session.authenticated) {
      message(byId("login-message"), "Phiên cũ thiếu mã CSRF. Hãy đăng nhập lại.", true);
    }
  } catch {
    showLogin();
  }
}

init();
