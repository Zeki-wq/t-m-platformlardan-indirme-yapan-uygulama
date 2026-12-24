/* Chester Download Manager - video oynatıcı indirme düğmesi */
(() => {
  "use strict";
  if (window.__crowOverlayInit) return;
  window.__crowOverlayInit = true;

  let host = null;
  let btn = null;
  let activeVideo = null;
  let hideTimer = null;

  function ensureButton() {
    if (host) return;
    host = document.createElement("div");
    host.style.cssText =
      "position:fixed;z-index:2147483647;display:none;pointer-events:auto;";
    const shadow = host.attachShadow({ mode: "closed" });
    shadow.innerHTML = `
      <style>
        button {
          display:inline-flex;align-items:center;gap:6px;
          padding:6px 11px;border:1px solid rgba(56,189,248,.45);
          border-radius:8px;background:rgba(10,14,24,.92);color:#f1f5f9;
          font:600 12px/1 "Segoe UI",system-ui,sans-serif;cursor:pointer;
          box-shadow:0 6px 18px rgba(0,0,0,.45);backdrop-filter:blur(6px);
          transition:transform .12s,background .12s;
        }
        button:hover { background:#2563eb;border-color:#60a5fa;transform:translateY(-1px); }
      </style>
      <button type="button" title="Chester Download Manager ile indir"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12"/><path d="M7 10l5 5 5-5"/><path d="M4 20h16"/></svg><span>Chester ile indir</span></button>
    `;
    btn = shadow.querySelector("button");
    const labelEl = btn.querySelector("span");
    btn.addEventListener("mouseenter", () => {
      if (hideTimer) clearTimeout(hideTimer);
    });
    btn.addEventListener("mouseleave", scheduleHide);
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const src = activeVideo && /^https?:/i.test(activeVideo.currentSrc || "")
        ? activeVideo.currentSrc
        : "";
      labelEl.textContent = "Gönderiliyor…";
      chrome.runtime.sendMessage({ type: "downloadActiveMedia", srcUrl: src }, (res) => {
        labelEl.textContent = res && res.ok ? "Gönderildi" : "Chester kapalı";
        setTimeout(() => {
          if (labelEl) labelEl.textContent = "Chester ile indir";
        }, 1800);
      });
    });
    (document.body || document.documentElement).appendChild(host);
  }

  function positionFor(video) {
    if (!host || !video) return;
    const rect = video.getBoundingClientRect();
    if (rect.width < 240 || rect.height < 140 || rect.bottom < 0 || rect.top > window.innerHeight) {
      host.style.display = "none";
      return;
    }
    const top = Math.max(8, rect.top + 10);
    const left = Math.max(8, Math.min(window.innerWidth - 155, rect.right - 148));
    host.style.top = `${Math.round(top)}px`;
    host.style.left = `${Math.round(left)}px`;
    host.style.display = "block";
  }

  function scheduleHide() {
    if (hideTimer) clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      if (host) host.style.display = "none";
    }, 1600);
  }

  function showFor(video) {
    if (!video) return;
    const rect = video.getBoundingClientRect();
    if (rect.width < 240 || rect.height < 140) return;
    activeVideo = video;
    ensureButton();
    if (hideTimer) clearTimeout(hideTimer);
    positionFor(video);
  }

  document.addEventListener("mouseover", (e) => {
    const video = e.target && e.target.closest ? e.target.closest("video") : null;
    if (video) showFor(video);
  }, true);

  let lastMove = 0;
  document.addEventListener("mousemove", (e) => {
    const now = Date.now();
    if (now - lastMove < 220) return;
    lastMove = now;
    const videos = document.querySelectorAll("video");
    if (!videos.length) return;
    for (const v of videos) {
      const r = v.getBoundingClientRect();
      if (r.width >= 240 && r.height >= 140 && e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom) {
        showFor(v);
        return;
      }
    }
  }, { passive: true, capture: true });

  document.addEventListener("play", (e) => {
    if (e.target && e.target.tagName === "VIDEO") {
      showFor(e.target);
      scheduleHide();
    }
  }, true);

  window.addEventListener("scroll", () => {
    if (host && host.style.display === "block" && activeVideo) positionFor(activeVideo);
  }, { passive: true });
})();
