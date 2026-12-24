const DEFAULT_APP = "http://127.0.0.1:8765";
const MENU_ID = "crow-send";
const MEDIA_RE = /(\.m3u8|\.mpd|\.mp4|\.webm|\.mkv|\.mov|\.m4v)(\?|#|$)|[?&]mime=video(%2F|\/)/i;
const SKIP_RE = /(\.ts(\?|#|$)|\.m4s(\?|#|$)|init\.mp4|(?:^|[/_-])(seg|chunk|frag)[_-]?\d+)/i;
const MEDIA_CT_RE = /(mpegurl|dash\+xml|^video\/(mp4|webm|x-matroska|quicktime)|^audio\/(mpeg|mp4|aac|ogg|flac))/i;

const tabMedia = new Map();
const requestMeta = new Map();

function saveTabMediaSession(tabId) {
  if (!chrome.storage || !chrome.storage.session) return;
  const key = `media_${tabId}`;
  const list = tabMedia.get(tabId);
  if (list && list.length) {
    chrome.storage.session.set({ [key]: list }).catch(() => {});
  } else {
    chrome.storage.session.remove(key).catch(() => {});
  }
}

async function getTabMediaList(tabId) {
  const id = Number(tabId);
  if (!(id >= 0)) return [];
  const inMem = tabMedia.get(id);
  if (inMem && inMem.length) return inMem;
  if (chrome.storage && chrome.storage.session) {
    try {
      const key = `media_${id}`;
      const stored = await chrome.storage.session.get(key);
      if (Array.isArray(stored[key]) && stored[key].length) {
        tabMedia.set(id, stored[key]);
        return stored[key];
      }
    } catch { /* yoksay */ }
  }
  return [];
}

function mediaTag(url, contentType = "") {
  const low = String(url || "").toLowerCase();
  const ct = String(contentType || "").toLowerCase();
  if (low.includes(".m3u8") || ct.includes("mpegurl")) return "HLS";
  if (low.includes(".mpd") || ct.includes("dash+xml")) return "DASH";
  if (low.includes(".mp4") || low.includes(".m4v") || low.includes(".mov") || ct.includes("video/mp4")) return "MP4";
  if (low.includes(".webm") || ct.includes("video/webm")) return "WEBM";
  if (low.includes(".mkv") || ct.includes("matroska")) return "MKV";
  if (ct.startsWith("audio/")) return "SES";
  return "VIDEO";
}

function updateBadge(tabId) {
  if (tabId < 0) return;
  const list = tabMedia.get(tabId) || [];
  const text = list.length > 0 ? String(list.length) : "";
  chrome.action.setBadgeText({ tabId, text }).catch(() => {});
  if (text) {
    chrome.action.setBadgeBackgroundColor({ tabId, color: "#3b82f6" }).catch(() => {});
  }
}

function clearTabMedia(tabId) {
  if (tabId < 0) return;
  tabMedia.delete(tabId);
  saveTabMediaSession(tabId);
  updateBadge(tabId);
}

function pruneRequestMeta() {
  if (requestMeta.size < 250) return;
  const cutoff = Date.now() - 45000;
  for (const [key, val] of requestMeta.entries()) {
    if (val.ts < cutoff) requestMeta.delete(key);
  }
}

async function getCookieHeader(url) {
  try {
    const cookies = await chrome.cookies.getAll({ url });
    if (!cookies || !cookies.length) return "";
    return cookies.map((c) => `${c.name}=${c.value}`).join("; ");
  } catch {
    return "";
  }
}

async function recordMedia(tabId, url, tag, meta = {}) {
  if (tabId < 0 || !url) return;
  if (!/^https?:\/\//i.test(url)) return;
  if (/^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?(\/|$)/i.test(url)) return;
  if (SKIP_RE.test(url)) return;

  const list = await getTabMediaList(tabId);
  const existing = list.find((item) => item.url === url);
  if (existing) {
    if (!existing.referer && meta.referer) existing.referer = meta.referer;
    if (!existing.origin && meta.origin) existing.origin = meta.origin;
    if (!existing.userAgent && meta.userAgent) existing.userAgent = meta.userAgent;
    if (!existing.cookie && meta.cookie) existing.cookie = meta.cookie;
    saveTabMediaSession(tabId);
    return;
  }

  let tabTitle = "";
  let tabUrl = "";
  try {
    const tab = await chrome.tabs.get(tabId);
    tabTitle = (tab && tab.title) ? tab.title.trim() : "";
    tabUrl = (tab && tab.url) ? tab.url : "";
  } catch { /* sekme kapanmış olabilir */ }

  const entry = {
    url,
    tag,
    referer: meta.referer || meta.origin || tabUrl || "",
    origin: meta.origin || "",
    userAgent: meta.userAgent || "",
    cookie: meta.cookie || "",
    title: tabTitle,
    ts: Date.now(),
  };

  // HLS / DASH master listelerini üstte tut
  if (tag === "HLS" || tag === "DASH") {
    list.unshift(entry);
  } else {
    list.push(entry);
  }
  if (list.length > 20) list.length = 20;
  tabMedia.set(tabId, list);
  saveTabMediaSession(tabId);
  updateBadge(tabId);
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: MENU_ID,
      title: "Chester ile indir",
      contexts: ["link", "video", "audio", "image"],
    });
  });
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId !== MENU_ID) return;
  const url = info.linkUrl || info.srcUrl;
  if (!url) return;
  const cookies = await getCookieHeader(url);
  await sendToApp({
    url,
    referer: info.pageUrl || (tab && tab.url) || "",
    cookies,
    title: (tab && tab.title) || "",
  });
});

chrome.webRequest.onSendHeaders.addListener(
  (details) => {
    if (!details || details.tabId < 0) return;
    const headers = details.requestHeaders || [];
    let referer = "";
    let origin = "";
    let userAgent = "";
    let cookie = "";
    for (const h of headers) {
      const name = (h.name || "").toLowerCase();
      if (name === "referer") referer = h.value || "";
      else if (name === "origin") origin = h.value || "";
      else if (name === "user-agent") userAgent = h.value || "";
      else if (name === "cookie") cookie = h.value || "";
    }
    const meta = { referer, origin, userAgent, cookie, ts: Date.now() };
    requestMeta.set(details.requestId, meta);
    pruneRequestMeta();

    const url = details.url || "";
    if (MEDIA_RE.test(url) && !SKIP_RE.test(url)) {
      recordMedia(details.tabId, url, mediaTag(url), meta);
    }
  },
  { urls: ["<all_urls>"] },
  ["requestHeaders", "extraHeaders"]
);

chrome.webRequest.onHeadersReceived.addListener(
  (details) => {
    if (!details || details.tabId < 0) return;
    const url = details.url || "";
    if (!/^https?:\/\//i.test(url) || SKIP_RE.test(url)) return;
    const headers = details.responseHeaders || [];
    let contentType = "";
    for (const h of headers) {
      if ((h.name || "").toLowerCase() === "content-type") {
        contentType = h.value || "";
        break;
      }
    }
    if (MEDIA_CT_RE.test(contentType)) {
      const meta = requestMeta.get(details.requestId) || {};
      recordMedia(details.tabId, url, mediaTag(url, contentType), meta);
    }
  },
  { urls: ["<all_urls>"] },
  ["responseHeaders"]
);

chrome.tabs.onRemoved.addListener((tabId) => {
  tabMedia.delete(tabId);
  saveTabMediaSession(tabId);
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === "loading" && changeInfo.url) {
    clearTabMedia(tabId);
  }
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg) return false;
  if (msg.type === "getTabMedia") {
    getTabMediaList(msg.tabId).then((items) => sendResponse({ items }));
    return true;
  }
  if (msg.type === "downloadActiveMedia") {
    const tabId = sender && sender.tab ? sender.tab.id : -1;
    (async () => {
      const list = tabId >= 0 ? (await getTabMediaList(tabId)) : [];
      if (list.length > 0) {
        const best = list[0];
        const cookies = best.cookie || (await getCookieHeader(best.url));
        const ok = await sendToApp({
          url: best.url,
          referer: best.referer || (sender.tab && sender.tab.url) || "",
          origin: best.origin || "",
          user_agent: best.userAgent || "",
          cookies,
          title: best.title || (sender.tab && sender.tab.title) || "",
        });
        sendResponse({ ok });
        return;
      }
      const fallbackUrl = msg.srcUrl || (sender.tab && sender.tab.url) || "";
      if (fallbackUrl) {
        const cookies = await getCookieHeader(fallbackUrl);
        const ok = await sendToApp({
          url: fallbackUrl,
          referer: (sender.tab && sender.tab.url) || "",
          cookies,
          title: (sender.tab && sender.tab.title) || "",
        });
        sendResponse({ ok });
        return;
      }
      sendResponse({ ok: false });
    })();
    return true;
  }
  return false;
});

async function getSettings() {
  const stored = await chrome.storage.sync.get({
    appUrl: DEFAULT_APP,
    autoIntercept: true,
  });
  return {
    appUrl: String(stored.appUrl || DEFAULT_APP).replace(/\/+$/, ""),
    autoIntercept: Boolean(stored.autoIntercept),
  };
}

async function isAppOnline(base) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 1200);
  try {
    const response = await fetch(`${base}/api/status`, {
      cache: "no-store",
      signal: controller.signal,
    });
    return response.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

async function sendToApp(input) {
  const payload = typeof input === "string" ? { url: input } : (input || {});
  if (!payload.url) return false;
  const { appUrl: base } = await getSettings();
  try {
    const res = await fetch(`${base}/api/incoming`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) return true;
  } catch {
    /* sunucu yanıt vermedi */
  }
  return false;
}

chrome.downloads.onCreated.addListener(async (item) => {
  try {
    const { appUrl: base, autoIntercept } = await getSettings();
    if (!autoIntercept) return;

    const url = item.finalUrl || item.url || "";
    if (!/^https?:\/\//i.test(url)) return;
    if (/^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?(\/|$)/i.test(url)) return;

    const online = await isAppOnline(base);
    if (!online) return;

    try {
      await chrome.downloads.cancel(item.id);
    } catch { /* zaten iptal olmuş olabilir */ }
    try {
      await chrome.downloads.erase({ id: item.id });
    } catch { /* yoksay */ }

    const cookies = await getCookieHeader(url);
    await sendToApp({
      url,
      referer: item.referrer || "",
      cookies,
      filename: item.filename || "",
    });
  } catch {
    /* tarayıcı indirmeyi normal sürdürsün */
  }
});
