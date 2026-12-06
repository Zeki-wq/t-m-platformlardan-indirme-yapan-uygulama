const DEFAULT_APP = "http://127.0.0.1:8765";
const $ = (selector) => document.querySelector(selector);

function normalizeBase(value) {
  const text = String(value || "").trim().replace(/\/+$/, "");
  if (!/^https?:\/\//i.test(text)) return "";
  return text;
}

async function load() {
  const stored = await chrome.storage.sync.get({ appUrl: DEFAULT_APP });
  $("#appUrl").value = stored.appUrl || DEFAULT_APP;
}

async function save(showMessage = true) {
  const base = normalizeBase($("#appUrl").value);
  const status = $("#status");
  if (!base) {
    status.className = "status err";
    status.textContent = "Adres http:// veya https:// ile başlamalı.";
    return "";
  }
  await chrome.storage.sync.set({ appUrl: base });
  $("#appUrl").value = base;
  if (showMessage) {
    status.className = "status ok";
    status.textContent = "Kaydedildi.";
  }
  return base;
}

async function test() {
  const status = $("#status");
  const base = await save(false);
  if (!base) return;
  status.className = "status";
  status.textContent = "Bağlantı test ediliyor…";
  try {
    const response = await fetch(`${base}/api/status`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    status.className = "status ok";
    status.textContent = `Bağlantı başarılı (v${data.version}${data.ffmpeg ? "" : ", FFmpeg yok"})`;
  } catch {
    status.className = "status warn";
    status.textContent = "Uygulamaya ulaşılamadı. Uygulamanın açık olduğundan ve portun doğru olduğundan emin ol.";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  load();
  $("#save").addEventListener("click", () => save(true));
  $("#test").addEventListener("click", test);
  $("#appUrl").addEventListener("keydown", (event) => {
    if (event.key === "Enter") save(true);
  });
});
