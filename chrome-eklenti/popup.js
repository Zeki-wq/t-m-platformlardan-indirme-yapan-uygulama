const DEFAULT_APP = "http://127.0.0.1:8765";
const $ = (selector) => document.querySelector(selector);

let appBase = DEFAULT_APP;

function normalizeUrl(value) {
  const text = String(value || "").trim();
  if (!text) return "";
  if (!/^https?:\/\//i.test(text) && /^[\w-]+(\.[\w-]+)+\//.test(text)) {
    return "https://" + text;
  }
  return text;
}

function appTarget(url) {
  return `${appBase}/#/yonetici?url=${encodeURIComponent(url)}`;
}

async function loadSettings() {
  const stored = await chrome.storage.sync.get({
    appUrl: DEFAULT_APP,
    autoIntercept: true,
  });
  appBase = String(stored.appUrl || DEFAULT_APP).replace(/\/+$/, "");
  const toggle = $("#autoIntercept");
  if (toggle) toggle.checked = Boolean(stored.autoIntercept);
}

async function currentTab() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    return tab || null;
  } catch {
    return null;
  }
}

async function currentTabUrl() {
  const tab = await currentTab();
  const url = tab && tab.url ? tab.url : "";
  return /^https?:\/\//i.test(url) ? url : "";
}

async function openUrlInCrow(item) {
  const payload = typeof item === "string"
    ? { url: item }
    : {
        url: item.url,
        referer: item.referer || "",
        origin: item.origin || "",
        user_agent: item.userAgent || "",
        cookies: item.cookie || "",
        title: item.title || "",
      };
  const status = $("#status");
  try {
    const res = await fetch(`${appBase}/api/incoming`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      window.close();
      return;
    }
  } catch {
    /* sunucu kapalı */
  }
  if (status) {
    status.className = "status warn";
    status.textContent = "Uygulama kapalı. Önce Chester Download Manager'ı başlat.";
  }
}

async function loadDetectedMedia(tab) {
  const box = $("#detectedBox");
  const listEl = $("#detectedList");
  const countEl = $("#detectedCount");
  if (!box || !listEl || !countEl || !tab || !tab.id) return;
  try {
    const res = await chrome.runtime.sendMessage({ type: "getTabMedia", tabId: tab.id });
    const items = (res && res.items) || [];
    if (!items.length) {
      box.hidden = true;
      return;
    }
    countEl.textContent = String(items.length);
    listEl.innerHTML = "";
    for (const item of items) {
      const row = document.createElement("div");
      row.className = "detected-item";

      const tag = document.createElement("span");
      tag.className = "detected-tag";
      tag.textContent = item.tag || "VIDEO";

      const name = document.createElement("span");
      name.className = "detected-url";
      name.title = item.url;
      name.textContent = item.url.replace(/^https?:\/\//i, "");

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "detected-dl";
      btn.textContent = "İndir";
      btn.addEventListener("click", () => openUrlInCrow(item));

      row.append(tag, name, btn);
      listEl.appendChild(row);
    }
    box.hidden = false;
  } catch {
    box.hidden = true;
  }
}

async function checkApp() {
  const status = $("#status");
  status.className = "status";
  status.textContent = "Uygulama kontrol ediliyor…";
  try {
    const response = await fetch(`${appBase}/api/status`, { cache: "no-store" });
    if (!response.ok) throw new Error(String(response.status));
    const data = await response.json();
    status.className = "status ok";
    status.textContent = data.ffmpeg
      ? `Bağlı · v${data.version || "1.5.0"}`
      : "Bağlı · FFmpeg bulunamadı";
    return true;
  } catch {
    status.className = "status warn";
    status.textContent = "Uygulama şu an kapalı. Önce Chester Download Manager'ı başlat.";
    return false;
  }
}

async function send() {
  const input = $("#url");
  const button = $("#send");
  const url = normalizeUrl(input.value);
  if (!/^https?:\/\//i.test(url)) {
    input.focus();
    input.classList.add("bad");
    const status = $("#status");
    status.className = "status warn";
    status.textContent = "Geçerli bir http(s) bağlantısı gir.";
    return;
  }

  button.disabled = true;
  button.textContent = "Gönderiliyor…";
  try {
    const res = await fetch(`${appBase}/api/incoming`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    if (res.ok) {
      window.close();
      return;
    }
    throw new Error("Uygulama kapalı");
  } catch {
    button.disabled = false;
    button.textContent = "İndirme yöneticisinde aç";
    const status = $("#status");
    status.className = "status warn";
    status.textContent = "Uygulama kapalı. Önce Chester Download Manager'ı başlat.";
  }
}

async function openApp() {
  const status = $("#status");
  try {
    const res = await fetch(`${appBase}/api/focus`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    if (res.ok) {
      window.close();
      return;
    }
  } catch {
    /* sunucu kapalı */
  }
  if (status) {
    status.className = "status warn";
    status.textContent = "Uygulama kapalı. Önce Chester Download Manager'ı başlat.";
  }
}

async function init() {
  await loadSettings();

  const tab = await currentTab();
  const url = tab && tab.url && /^https?:\/\//i.test(tab.url) ? tab.url : "";
  if (url) $("#url").value = url;
  await loadDetectedMedia(tab);

  $("#send").addEventListener("click", send);
  $("#openApp").addEventListener("click", openApp);
  $("#options").addEventListener("click", () => chrome.runtime.openOptionsPage());
  const toggle = $("#autoIntercept");
  if (toggle) {
    toggle.addEventListener("change", () => {
      chrome.storage.sync.set({ autoIntercept: toggle.checked });
    });
  }
  $("#url").addEventListener("input", (event) => {
    event.target.classList.remove("bad");
  });
  $("#url").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) send();
  });

  await checkApp();
}

document.addEventListener("DOMContentLoaded", init);
