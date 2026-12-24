# -*- coding: utf-8 -*-
"""Chester Download Manager - medya ve dosya indirme yöneticisi.

Yerel bir Flask uygulamasıdır; medya için yt-dlp, doğrudan dosyalar için
segmentli HTTP motoru kullanır.
Çalıştırmak için:  python app.py   (ya da baslat.bat)
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys

if sys.platform == "win32":
    _CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    _orig_popen_init = subprocess.Popen.__init__

    def _no_window_popen_init(self, *args, **kwargs):
        if "creationflags" not in kwargs:
            kwargs["creationflags"] = _CREATE_NO_WINDOW
        return _orig_popen_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = _no_window_popen_init  # type: ignore[method-assign]
import threading
import time
import uuid
import webbrowser
import hashlib
import tempfile
from pathlib import Path

import requests
import yt_dlp
from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context
from yt_dlp.utils import DownloadCancelled

import downloader

APP_VERSION = "1.6.0"
GITHUB_REPO = "Zeki-wq/t-m-platformlardan-indirme-yapan-uygulama"
GITHUB_URL = f"https://github.com/{GITHUB_REPO}"
UPDATE_CACHE_TTL = 600
_UPDATE_CACHE = {"fetched": 0.0, "data": None}
_UPDATE_CACHE_LOCK = threading.Lock()

FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    BASE_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    _home = Path.home()
    _downloads = next(
        (folder for folder in (_home / "Downloads", _home / "İndirilenler") if folder.exists()),
        _home,
    )
    DOWNLOAD_DIR = _downloads / "Chester Download Manager"
else:
    BASE_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = BASE_DIR
    DOWNLOAD_DIR = BASE_DIR / "indirilenler"

STATIC_DIR = RESOURCE_DIR / "static"
CONFIG_PATH = BASE_DIR / "ayarlar.json"
HISTORY_PATH = BASE_DIR / "gecmis.json"
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

URL_RE = re.compile(r"^https?://", re.I)
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")


@app.after_request
def allow_extension_status(response):
    """Eklenti yerel uygulamanın durumunu okuyabilsin, pencereyi açabilsin ve doğrudan link gönderebilsin."""
    origin = request.headers.get("Origin", "")
    if request.path in ("/api/status", "/api/incoming", "/api/focus") and origin.startswith(
        ("chrome-extension://", "moz-extension://")
    ):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Vary"] = "Origin"
    return response


# --------------------------------------------------------------------------- #
#  Yardımcılar
# --------------------------------------------------------------------------- #
def find_ffmpeg() -> str | None:
    """PATH'te ffmpeg ara, yoksa imageio-ffmpeg paketinin binary'sini kullan."""
    exe = shutil.which("ffmpeg")
    if exe:
        return str(Path(exe).resolve())
    try:
        import imageio_ffmpeg

        return str(Path(imageio_ffmpeg.get_ffmpeg_exe()).resolve())
    except Exception:
        return None


FFMPEG = find_ffmpeg()


DEFAULT_CONFIG = {
    "cookies_from_browser": "",
    "cookies_file": "",
    "auto_clear_done": False,
    "auto_categorize": False,
    "auto_start_files": False,
    "speed_limit_kbps": 0,
    "max_concurrent": 2,
    "on_queue_done": "none",
    "download_dir": "",
    "language": "tr",
}

CATEGORY_EXTS = {
    "video": {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi", ".flv", ".wmv", ".ts", ".3gp"},
    "audio": {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg", ".opus", ".wma"},
    "program": {".exe", ".msi", ".msix", ".dmg", ".pkg", ".deb", ".rpm", ".appimage", ".apk", ".iso", ".img", ".bat", ".cmd", ".ps1"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz", ".zst", ".cab"},
    "document": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".csv", ".rtf", ".odt", ".ods", ".odp", ".epub", ".json", ".xml"},
    "image": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp", ".ico", ".tiff", ".avif", ".psd", ".ai"},
}

CATEGORY_SUBFOLDERS = {
    "video": "Videolar",
    "audio": "Müzikler",
    "program": "Programlar",
    "archive": "Arşivler",
    "document": "Belgeler",
    "image": "Görseller",
    "other": "Diğer",
}

MEDIA_PAGE_RE = re.compile(
    r"(\.m3u8|\.mpd)(\?|#|$)|^https?://(?:www\.|m\.|music\.)?"
    r"(?:youtube\.com|youtu\.be|instagram\.com|tiktok\.com|x\.com|twitter\.com|"
    r"vimeo\.com|dailymotion\.com|facebook\.com|fb\.watch|soundcloud\.com|"
    r"twitch\.tv|reddit\.com|pinterest\.com|pin\.it)\b",
    re.I,
)


def classify_category(mode: str | None, filename: str | None, url: str | None = "") -> str:
    """İşin dosya kategorisini belirler: video, audio, program, archive, document, image, other."""
    if mode == "audio":
        return "audio"
    if mode == "video":
        return "video"
    candidate = str(filename or "").strip()
    if not candidate and url:
        candidate = url.split("?", 1)[0].split("#", 1)[0].rsplit("/", 1)[-1]
    ext = os.path.splitext(candidate)[1].lower()
    for cat, exts in CATEGORY_EXTS.items():
        if ext in exts:
            return cat
    return "other"


def get_download_dir(custom: str = "") -> Path:
    """Etkin indirme klasörünü döndürür (işe özel > ayar > varsayılan)."""
    raw = str(custom or "").strip() or str(CONFIG.get("download_dir") or "").strip()
    if raw:
        try:
            target = Path(raw).expanduser()
            target.mkdir(parents=True, exist_ok=True)
            return target
        except Exception:
            pass
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return DOWNLOAD_DIR


def resolve_job_dir(job: dict) -> Path:
    """İşin kaydedileceği hedef klasörü belirler (otomatik alt klasörleme dahil)."""
    explicit = str(job.get("save_dir") or "").strip()
    if explicit:
        return get_download_dir(explicit)
    base = get_download_dir()
    if CONFIG.get("auto_categorize"):
        cat = classify_category(job.get("mode"), job.get("filename") or job.get("saved_name") or job.get("title"), job.get("url"))
        sub = base / CATEGORY_SUBFOLDERS.get(cat, "Diğer")
        try:
            sub.mkdir(parents=True, exist_ok=True)
            job["save_dir"] = str(sub)
            return sub
        except Exception:
            pass
    return base

BROWSERS = [
    {"value": "", "label": "Kullanma (girişsiz)"},
    {"value": "chrome", "label": "Chrome"},
    {"value": "edge", "label": "Microsoft Edge"},
    {"value": "firefox", "label": "Firefox"},
    {"value": "brave", "label": "Brave"},
    {"value": "opera", "label": "Opera"},
    {"value": "vivaldi", "label": "Vivaldi"},
    {"value": "chromium", "label": "Chromium"},
    {"value": "safari", "label": "Safari (macOS)"},
]
BROWSER_VALUES = {item["value"] for item in BROWSERS}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
        except Exception:
            pass
    else:
        try:
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
    return cfg


CONFIG = load_config()
downloader.set_speed_limit_kbps(int(CONFIG.get("speed_limit_kbps") or 0))


def save_config() -> None:
    try:
        CONFIG_PATH.write_text(
            json.dumps(CONFIG, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except Exception:
        pass


def active_cookie_source() -> str:
    """Etkin çerez kaynağını döndürür: 'dosya:yol', 'tarayıcı:ad' veya ''."""
    cookie_file = str(CONFIG.get("cookies_file") or "").strip()
    if cookie_file and Path(cookie_file).is_file():
        return f"dosya:{cookie_file}"
    browser = str(CONFIG.get("cookies_from_browser") or "").strip()
    if browser:
        return f"tarayıcı:{browser}"
    return ""


def base_opts() -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "socket_timeout": 25,
        "retries": 5,
        "fragment_retries": 5,
        "extractor_retries": 3,
        "nocheckcertificate": True,
    }
    if FFMPEG:
        opts["ffmpeg_location"] = FFMPEG
    cookie_file = str(CONFIG.get("cookies_file") or "").strip()
    if cookie_file and Path(cookie_file).is_file():
        opts["cookiefile"] = cookie_file
    elif CONFIG.get("cookies_from_browser"):
        opts["cookiesfrombrowser"] = (str(CONFIG["cookies_from_browser"]),)
    return opts


def is_url(value: str) -> bool:
    return bool(URL_RE.match((value or "").strip()))


def entry_url(entry: dict | None) -> str:
    if not entry:
        return ""
    url = entry.get("webpage_url") or entry.get("url") or ""
    if url.startswith("http"):
        return url
    if re.fullmatch(r"[\w-]{11}", url or ""):
        return f"https://www.youtube.com/watch?v={url}"
    return ""


def pick_thumbnail(info: dict | None) -> str | None:
    if not info:
        return None
    if info.get("thumbnail"):
        return info["thumbnail"]
    for thumb in reversed(info.get("thumbnails") or []):
        if thumb.get("url"):
            return thumb["url"]
    return None


def friendly_error(exc: Exception | str) -> str:
    msg = ANSI_RE.sub("", str(exc)).strip()
    msg = msg.split("\n")[0]
    msg = re.sub(r"^ERROR:\s*", "", msg).strip()
    low = msg.lower()
    if "cloudflare" in low or "anti-bot" in low or "impersonate" in low:
        return (
            "Bu site Cloudflare anti-bot koruması kullanıyor; sayfa adresi üzerinden otomatik çekilemez. "
            "Videoyu tarayıcıda oynatıp Chester eklentisinin yakaladığı doğrudan video akışını (.m3u8/.mp4) "
            "indirmeyi dene veya korumasız bir kaynak kullan."
        )
    if "sign in to confirm" in low or "not a bot" in low:
        return (
            "YouTube doğrulama istedi. Ayarlar bölümünden tarayıcı çerezlerini seç "
            "(tarayıcı kapalı olmalı) veya cookies.txt ekleyip tekrar dene."
        )
    if "ffmpeg" in low and ("not" in low or "install" in low or "missing" in low):
        return "FFmpeg bulunamadı. Uygulamayı yeniden kur veya FFmpeg ekle."
    if "unsupported url" in low:
        return "Bu bağlantı desteklenmiyor."
    if (
        "empty media response" in low
        or "login required" in low
        or "requires authentication" in low
        or "rate-limit" in low
        or "rate limit" in low
    ):
        return (
            "Bu içerik giriş (çerez) gerektiriyor. Ayarlar bölümünden tarayıcını seç "
            "veya cookies.txt dosyasını gösterip tekrar dene."
        )
    if "ip address is blocked" in low or "blocked from accessing" in low:
        return "Bu site IP adresini engelliyor. Farklı bir bağlantı veya ağ dene."
    if "could not copy" in low and "cookie" in low:
        return (
            "Tarayıcı açık olduğu için çerez dosyası okunamadı. Tarayıcıyı kapatıp "
            "tekrar dene veya Ayarlar bölümünden cookies.txt kullan."
        )
    if "unable to obtain file audio codec" in low or "no audio" in low:
        return "Bu videoda ses parçası yok. Video (MP4) olarak indirmeyi dene."
    if "private" in low:
        return "İçerik gizli veya özel olduğu için indirilemiyor."
    if "unavailable" in low:
        return "İçerik kullanılamıyor (kaldırılmış veya erişime kapalı olabilir)."
    return msg or "Bilinmeyen bir hata oluştu."


URL_HEADERS: dict[str, tuple[float, dict[str, str]]] = {}
URL_HEADERS_LOCK = threading.Lock()
URL_HEADERS_TTL = 1800


def http_headers_from(
    referer: str = "",
    user_agent: str = "",
    cookies: str = "",
    origin: str = "",
) -> dict[str, str]:
    headers: dict[str, str] = {}
    if referer:
        headers["Referer"] = referer
    if origin:
        headers["Origin"] = origin
    if user_agent:
        headers["User-Agent"] = user_agent
    if cookies:
        headers["Cookie"] = cookies
    return headers


def remember_url_headers(url: str, headers: dict[str, str] | None) -> None:
    if not url or not headers:
        return
    now = time.time()
    with URL_HEADERS_LOCK:
        existing = URL_HEADERS.get(url)
        merged = dict(existing[1]) if existing else {}
        for k, v in headers.items():
            if v:
                merged[k] = v
        if merged:
            URL_HEADERS[url] = (now, merged)
        if len(URL_HEADERS) > 200:
            for old_key in sorted(URL_HEADERS, key=lambda k: URL_HEADERS[k][0])[:50]:
                URL_HEADERS.pop(old_key, None)


def get_url_headers(url: str, override: dict[str, str] | None = None) -> dict[str, str]:
    now = time.time()
    result: dict[str, str] = {}
    with URL_HEADERS_LOCK:
        hit = URL_HEADERS.get(url)
        if hit and now - hit[0] < URL_HEADERS_TTL:
            result.update(hit[1])
    if override:
        for k, v in override.items():
            if v:
                result[k] = v
    return result


def extract(url: str, extra: dict | None = None) -> dict:
    opts = base_opts()
    if extra:
        opts.update(extra)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    return info or {}


INFO_CACHE: dict[str, tuple[float, dict]] = {}
INFO_TTL = 600


def cached_info(url: str, headers: dict | None = None) -> dict:
    now = time.time()
    cache_key = url if not headers else f"{url}|{headers.get('Referer', '')}"
    hit = INFO_CACHE.get(cache_key)
    if hit and now - hit[0] < INFO_TTL:
        return hit[1]
    extra: dict = {"extract_flat": "in_playlist", "noplaylist": True}
    if headers:
        extra["http_headers"] = headers
    info = extract(url, extra)
    INFO_CACHE[cache_key] = (now, info)
    if len(INFO_CACHE) > 80:
        for key in sorted(INFO_CACHE, key=lambda k: INFO_CACHE[k][0])[:20]:
            INFO_CACHE.pop(key, None)
    return info


AUDIO_BITRATES = [320, 256, 192, 128]


def video_heights(info: dict) -> list[int]:
    formats = info.get("formats") or []
    heights = sorted(
        {
            int(f["height"])
            for f in formats
            if f.get("height") and f.get("vcodec") not in (None, "none")
        },
        reverse=True,
    )
    return [h for h in heights if 120 <= h <= 4320]


def has_audio_stream(info: dict) -> bool:
    """İçerikte indirilebilir bir ses akışı var mı?"""
    formats = info.get("formats") or []
    if not formats:
        return (info.get("acodec") or "").lower() not in ("", "none")
    return any((f.get("acodec") or "").lower() not in ("", "none") for f in formats)


def has_progressive_video(info: dict) -> bool:
    """Tarayıcıda doğrudan oynatılabilecek (ses+görüntü tek akış) bir video formatı var mı?"""
    for f in info.get("formats") or []:
        if not f.get("url"):
            continue
        vcodec = (f.get("vcodec") or "none").lower()
        acodec = (f.get("acodec") or "none").lower()
        protocol = str(f.get("protocol") or "").lower()
        height = f.get("height") or 0
        if vcodec != "none" and acodec != "none" and "m3u8" not in protocol and 0 < height <= 720:
            return True
    return False


def preview_heights(info: dict) -> list[int]:
    """Oynatıcıda sunulacak önizleme kaliteleri (veri tasarrufu için 720p'ye kadar)."""
    base = video_heights(info) or [1080, 720, 480, 360]
    values = [h for h in base if 240 <= h <= 720]
    if values:
        return values
    return [h for h in base if h <= 720] or [720, 480, 360]


def single_payload(info: dict) -> dict:
    heights = video_heights(info)
    return {
        "title": info.get("title") or "Başlık yok",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "duration": info.get("duration"),
        "thumbnail": pick_thumbnail(info),
        "webpage_url": info.get("webpage_url") or info.get("original_url") or "",
        "is_live": bool(info.get("is_live")),
        "is_playlist": False,
        "count": 1,
        "first_url": "",
        "video_qualities": heights or [1080, 720, 480, 360],
        "preview_qualities": preview_heights(info),
        "audio_bitrates": AUDIO_BITRATES,
        "has_audio": has_audio_stream(info),
        "has_progressive": has_progressive_video(info),
    }


def info_payload(url: str, headers: dict | None = None) -> dict:
    info = cached_info(url, headers=headers)
    if info.get("_type") == "playlist":
        entries = [e for e in (info.get("entries") or []) if e]
        count = info.get("playlist_count") or len(entries)
        first = entries[0] if entries else None
        first_url = entry_url(first)
        payload = {
            "title": info.get("title") or "Oynatma listesi",
            "uploader": info.get("uploader") or info.get("channel") or "",
            "duration": None,
            "thumbnail": pick_thumbnail(info) or pick_thumbnail(first),
            "webpage_url": info.get("webpage_url") or url,
            "is_live": False,
            "is_playlist": True,
            "count": count,
            "first_url": first_url,
            "video_qualities": [2160, 1440, 1080, 720, 480, 360],
            "preview_qualities": [],
            "audio_bitrates": AUDIO_BITRATES,
            "has_audio": True,
        }
        if first_url:
            try:
                first_info = extract(first_url, {"noplaylist": True})
                options = single_payload(first_info)
                payload["video_qualities"] = options["video_qualities"]
                payload["preview_qualities"] = options["preview_qualities"]
                payload["audio_bitrates"] = options["audio_bitrates"]
                payload["has_audio"] = options["has_audio"]
                payload["thumbnail"] = payload["thumbnail"] or options["thumbnail"]
            except Exception:
                pass
        return payload
    return single_payload(info)


# --------------------------------------------------------------------------- #
#  Önizleme akışı (oynatıcı)
# --------------------------------------------------------------------------- #
STREAM_CACHE: dict[str, tuple[float, dict]] = {}
STREAM_TTL = 240


def resolve_stream(url: str, mode: str, quality: str) -> dict:
    """Oynatıcı için doğrudan medya akışını çözer (kısa süreli önbellek)."""
    key = f"{mode}|{quality}|{url}"
    now = time.time()
    hit = STREAM_CACHE.get(key)
    if hit and now - hit[0] < STREAM_TTL:
        return hit[1]

    opts = base_opts()
    opts.update({"noplaylist": True, "extract_flat": False})
    saved_headers = get_url_headers(url)
    if saved_headers:
        opts["http_headers"] = saved_headers
    if mode == "audio":
        opts["format"] = "bestaudio/best"
    else:
        digits = re.sub(r"[^0-9]", "", str(quality or ""))
        if digits:
            opts["format"] = (
                f"best[height<={digits}][vcodec!=none][acodec!=none]/"
                f"best[height<={digits}]/best"
            )
        else:
            opts["format"] = "best[vcodec!=none][acodec!=none]/best"

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if not info:
        raise RuntimeError("Medya bilgisi alınamadı.")

    if info.get("_type") == "playlist":
        entries = [e for e in (info.get("entries") or []) if e]
        if not entries:
            raise RuntimeError("Oynatma listesinde oynatılabilir içerik yok.")
        first = entry_url(entries[0]) or entries[0].get("url")
        if not first:
            raise RuntimeError("Oynatma listesinin ilk videosu okunamadı.")
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(first, download=False)

    target = info.get("url")
    if not target:
        requested = info.get("requested_downloads") or []
        if requested and requested[0].get("url"):
            target = requested[0]["url"]
    if not target:
        raise RuntimeError("Bu içerik için oynatılabilir akış bulunamadı.")

    data = {
        "url": target,
        "headers": info.get("http_headers") or {},
        "ext": info.get("ext") or ("mp3" if mode == "audio" else "mp4"),
        "title": info.get("title") or "",
    }
    STREAM_CACHE[key] = (now, data)
    if len(STREAM_CACHE) > 120:
        for old_key in sorted(STREAM_CACHE, key=lambda k: STREAM_CACHE[k][0])[:30]:
            STREAM_CACHE.pop(old_key, None)
    return data


# --------------------------------------------------------------------------- #
#  Yerel önizleme önbelleği (video için ses+görüntü birleştirme)
# --------------------------------------------------------------------------- #
PREVIEW_DIR = Path(tempfile.gettempdir()) / "crow-onizleme"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
PREVIEWS: dict[str, dict] = {}
PREVIEWS_LOCK = threading.Lock()
PREVIEW_MAX_AGE = 2 * 24 * 3600
PREVIEW_SECONDS = 60


def prune_previews() -> None:
    cutoff = time.time() - PREVIEW_MAX_AGE
    try:
        for item in PREVIEW_DIR.iterdir():
            if item.is_file() and item.stat().st_mtime < cutoff:
                item.unlink(missing_ok=True)
    except Exception:
        pass


prune_previews()


def preview_key(url: str, quality: str) -> str:
    raw = f"{url}|{re.sub(r'[^0-9]', '', str(quality or '480'))}|p{PREVIEW_SECONDS}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def find_preview_file(key: str) -> Path | None:
    files = [
        item
        for item in PREVIEW_DIR.glob(f"{key}.*")
        if item.is_file() and not item.name.endswith((".part", ".ytdl", ".temp"))
    ]
    if not files:
        return None
    return max(files, key=lambda item: item.stat().st_size)


def build_preview(key: str, url: str, quality: str) -> None:
    def update(**fields: object) -> None:
        with PREVIEWS_LOCK:
            entry = PREVIEWS.setdefault(key, {})
            entry.update(fields)
            entry["at"] = time.time()

    digits = re.sub(r"[^0-9]", "", str(quality or "480")) or "480"
    output = PREVIEW_DIR / f"{key}.mp4"

    def pick_formats(info: dict) -> tuple[dict | None, dict | None, dict | None]:
        formats = [f for f in (info.get("formats") or []) if f.get("url")]
        max_height = int(digits)
        videos = [
            f
            for f in formats
            if (f.get("vcodec") or "none") != "none"
            and (f.get("height") or 0) <= max_height
            and (f.get("height") or 0) > 0
        ]
        direct_videos = [
            f for f in videos if "m3u8" not in str(f.get("protocol") or "")
        ]
        pool = direct_videos or videos
        compatible = [
            f for f in pool
            if f.get("ext") == "mp4" and (f.get("vcodec") or "").startswith("avc1")
        ]
        video = max(compatible or pool, key=lambda f: ((f.get("height") or 0), f.get("tbr") or 0), default=None)
        audios = [
            f
            for f in formats
            if (f.get("acodec") or "none") != "none" and (f.get("vcodec") or "none") == "none"
        ]
        direct_audios = [
            f for f in audios if "m3u8" not in str(f.get("protocol") or "")
        ]
        audio_pool = direct_audios or audios
        m4a = [f for f in audio_pool if f.get("ext") == "m4a"]
        audio = max(m4a or audio_pool, key=lambda f: (f.get("abr") or f.get("tbr") or 0), default=None)
        progressive = None
        if video and (video.get("acodec") or "none") != "none":
            progressive = video
        return video, audio, progressive

    def header_block(info: dict, extra_headers: dict[str, str] | None = None) -> tuple[str, str]:
        headers = dict(info.get("http_headers") or {})
        if extra_headers:
            headers.update(extra_headers)
        user_agent = str(headers.get("User-Agent") or "Mozilla/5.0")
        skip = {"accept-encoding", "range", "connection", "content-length", "host", "user-agent"}
        lines = "".join(
            f"{key_name}: {value}\r\n"
            for key_name, value in headers.items()
            if str(key_name).lower() not in skip and value
        )
        return user_agent, lines

    try:
        if not FFMPEG:
            raise RuntimeError("FFmpeg bulunamadı; video önizlemesi oluşturulamıyor.")
        update(status="preparing", percent=3.0, error=None)
        saved_headers = get_url_headers(url)
        ydl_opts = base_opts()
        if saved_headers:
            ydl_opts["http_headers"] = saved_headers
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False) or {}
        if info.get("_type") == "playlist":
            entries = [e for e in (info.get("entries") or []) if e]
            if not entries:
                raise RuntimeError("Oynatma listesinde oynatılabilir içerik yok.")
            first = entry_url(entries[0]) or entries[0].get("url")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(first, download=False) or {}

        video, audio, progressive = pick_formats(info)
        if not video:
            raise RuntimeError("Bu içerik için uygun bir video akışı bulunamadı.")

        update(status="preparing", percent=18.0)
        user_agent, headers = header_block(info, saved_headers)
        cmd: list[str] = [str(FFMPEG), "-y", "-hide_banner", "-loglevel", "error"]

        def add_input(media_url: str) -> None:
            cmd.extend(["-user_agent", user_agent])
            if headers:
                cmd.extend(["-headers", headers])
            cmd.extend([
                "-t", str(PREVIEW_SECONDS),
                "-i", media_url,
            ])

        add_input(str(video["url"]))
        if progressive is None and audio:
            add_input(str(audio["url"]))

        cmd.extend(["-map", "0:v:0"])
        if progressive is None and audio:
            cmd.extend(["-map", "1:a:0"])
        container = "mp4"
        if (video.get("ext") or "") == "webm":
            container = "webm"
        output = PREVIEW_DIR / f"{key}.{container}"
        cmd.extend(["-c", "copy", "-avoid_negative_ts", "make_zero"])
        if container == "mp4":
            cmd.extend(["-movflags", "+faststart"])
        cmd.extend(["-progress", "pipe:1", "-nostats", str(output)])

        update(status="preparing", percent=45.0)
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        tail_lines: list[str] = []
        try:
            for raw_line in proc.stdout or []:
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith(("out_time_ms=", "out_time_us=")):
                    try:
                        micro = int(line.split("=", 1)[1])
                    except ValueError:
                        continue
                    seconds = micro / 1_000_000
                    if seconds > 0:
                        percent = 45.0 + min(53.0, seconds / PREVIEW_SECONDS * 53.0)
                        update(status="preparing", percent=round(percent, 1))
                else:
                    tail_lines.append(line)
                    if len(tail_lines) > 8:
                        tail_lines.pop(0)
            proc.wait(timeout=240)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise RuntimeError("Önizleme hazırlama zaman aşımına uğradı.")

        if proc.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
            detail = " ".join(tail_lines[-3:]).strip()
            raise RuntimeError(detail or "Önizleme klibi oluşturulamadı.")

        update(
            status="ready",
            percent=100.0,
            path=str(output),
            title=info.get("title") or "",
            error=None,
        )
    except Exception as exc:  # noqa: BLE001
        update(status="error", percent=0.0, error=friendly_error(exc))



# --------------------------------------------------------------------------- #
#  İndirme kuyruğu
# --------------------------------------------------------------------------- #
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()
HISTORY_LOCK = threading.Lock()
JOB_QUEUE: "queue.Queue[str]" = queue.Queue()
MAX_WORKERS = 5
ACTIVE_WORKERS = 0
WORKER_COND = threading.Condition()
QUEUE_DONE_TIMER: threading.Timer | None = None
QUEUE_DONE_LOCK = threading.Lock()
INCOMING_URLS: list[dict] = []
INCOMING_LOCK = threading.Lock()
FOCUS_CALLBACK = None
QUIT_CALLBACK = None
PICK_FOLDER_CALLBACK = None
WINDOW_ALIVE = False


def cancel_queue_done_timer() -> None:
    global QUEUE_DONE_TIMER
    with QUEUE_DONE_LOCK:
        if QUEUE_DONE_TIMER is not None:
            QUEUE_DONE_TIMER.cancel()
            QUEUE_DONE_TIMER = None


def maybe_schedule_queue_done() -> None:
    """Tüm aktif/sırada işler bittiğinde seçili bitiş eylemini (kapat/uyut) 5 sn sonra uygular."""
    global QUEUE_DONE_TIMER
    action = str(CONFIG.get("on_queue_done") or "none").lower()
    if action not in ("quit", "sleep"):
        return
    active_states = {"queued", "starting", "downloading", "processing", "cancelling"}
    with JOBS_LOCK:
        has_active = any(j.get("status") in active_states for j in JOBS.values())
    if has_active:
        return

    def _execute() -> None:
        with JOBS_LOCK:
            still_active = any(j.get("status") in active_states for j in JOBS.values())
        if still_active:
            return
        act = str(CONFIG.get("on_queue_done") or "none").lower()
        CONFIG["on_queue_done"] = "none"
        save_config()
        if act == "quit" and callable(QUIT_CALLBACK):
            QUIT_CALLBACK()
        elif act == "sleep" and sys.platform == "win32":
            try:
                subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
            except Exception:
                pass

    with QUEUE_DONE_LOCK:
        if QUEUE_DONE_TIMER is not None:
            QUEUE_DONE_TIMER.cancel()
        QUEUE_DONE_TIMER = threading.Timer(5.0, _execute)
        QUEUE_DONE_TIMER.daemon = True
        QUEUE_DONE_TIMER.start()


def save_jobs() -> None:
    """İndirme geçmişini atomik olarak diske kaydeder (en son 150 iş)."""
    with JOBS_LOCK:
        items = sorted(JOBS.values(), key=lambda j: j.get("created") or 0, reverse=True)[:150]
        serializable = []
        for job in items:
            entry = public_job(job)
            for extra in ("saved_name", "segment_choice", "referrer", "origin", "user_agent", "save_dir"):
                if job.get(extra) not in (None, "", 0):
                    entry[extra] = job[extra]
            serializable.append(entry)
    with HISTORY_LOCK:
        try:
            tmp = HISTORY_PATH.with_name(HISTORY_PATH.name + ".tmp")
            tmp.write_text(
                json.dumps(serializable, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp, HISTORY_PATH)
        except Exception:
            pass


def load_jobs() -> None:
    """Başlangıçta geçmişi yükler; yarım kalmış işleri iptal/durduruldu sayar."""
    if not HISTORY_PATH.is_file():
        return
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(data, list):
        return
    active_states = {"queued", "starting", "downloading", "processing", "cancelling"}
    with JOBS_LOCK:
        for raw in data[:150]:
            if not isinstance(raw, dict) or not raw.get("id") or not raw.get("url"):
                continue
            job = dict(raw)
            job["cancel"] = False
            if job.get("status") in active_states:
                job["status"] = "cancelled"
                job["speed"] = None
                job["eta"] = None
                job["indeterminate"] = False
            JOBS[str(job["id"])] = job


def public_job(job: dict) -> dict:
    return {
        "id": job["id"],
        "url": job["url"],
        "title": job.get("title") or job["url"],
        "kind": job.get("kind") or "media",
        "mode": job.get("mode"),
        "category": classify_category(
            job.get("mode"),
            job.get("filename") or job.get("saved_name") or job.get("title"),
            job.get("url"),
        ),
        "quality": job.get("quality"),
        "container": job.get("container"),
        "audio_format": job.get("audio_format"),
        "playlist": bool(job.get("playlist")),
        "status": job.get("status"),
        "percent": round(float(job.get("percent") or 0), 1),
        "speed": job.get("speed"),
        "eta": job.get("eta"),
        "size": job.get("size"),
        "downloaded": job.get("downloaded"),
        "indeterminate": bool(job.get("indeterminate")),
        "connections": job.get("connections"),
        "segments_pct": job.get("segments_pct"),
        "filename": job.get("filename"),
        "save_dir": job.get("save_dir") or "",
        "error": job.get("error"),
        "index": job.get("index"),
        "count": job.get("count"),
        "created": job.get("created"),
    }


def build_ydl_opts(job: dict) -> dict:
    def hook(d: dict) -> None:
        if job.get("cancel"):
            raise DownloadCancelled("İptal edildi")
        info = d.get("info_dict") or {}
        if info.get("playlist_index"):
            job["index"] = info.get("playlist_index")
            job["count"] = info.get("playlist_count") or job.get("count")
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes") or 0
            if total:
                job["percent"] = max(0.0, min(99.0, done * 100.0 / total))
            job["speed"] = d.get("speed")
            job["eta"] = d.get("eta")
            job["size"] = total
            job["status"] = "downloading"
            if d.get("filename"):
                job["filename"] = os.path.basename(d["filename"])
        elif status == "finished":
            job["percent"] = 100.0
            job["speed"] = None
            job["eta"] = 0
            job["status"] = "processing"
            if d.get("filename"):
                job["filename"] = os.path.basename(d["filename"])

    def pp_hook(d: dict) -> None:
        if job.get("cancel"):
            raise DownloadCancelled("İptal edildi")
        status = d.get("status")
        if status in ("started", "processing", "finished"):
            job["status"] = "processing"
        if status == "finished":
            filepath = (d.get("info_dict") or {}).get("filepath")
            if filepath:
                job["filename"] = os.path.basename(filepath)

    save_dir = resolve_job_dir(job)
    explicit_headers = http_headers_from(
        str(job.get("referrer") or ""),
        str(job.get("user_agent") or ""),
        str(job.get("cookies") or ""),
        str(job.get("origin") or ""),
    )
    headers = get_url_headers(job["url"], explicit_headers)

    raw_title = str(job.get("title") or "").strip()
    is_stream = bool(re.search(r"(\.m3u8|\.mpd)(\?|#|$)", job["url"], re.I))
    generic_names = {"master", "index", "playlist", "chunklist", "manifest", "video", "stream"}
    if is_stream and raw_title and not is_url(raw_title) and raw_title.lower() not in generic_names:
        clean_title = downloader.safe_filename(raw_title, fallback="video")
        # Yüzde işaretlerini yt-dlp şablonundan kaçır.
        clean_title = clean_title.replace("%", "%%")
        outtmpl = str(save_dir / f"{clean_title} [{job['id'][:6]}].%(ext)s")
    else:
        outtmpl = str(save_dir / "%(title).150B [%(id)s].%(ext)s")

    opts = {
        **base_opts(),
        "outtmpl": outtmpl,
        "progress_hooks": [hook],
        "postprocessor_hooks": [pp_hook],
        "noplaylist": not job.get("playlist"),
        "windowsfilenames": True,
        "concurrent_fragment_downloads": 4,
        "continuedl": True,
        "overwrites": False,
        "ignoreerrors": False,
    }
    if headers:
        opts["http_headers"] = headers
    limit_kbps = int(CONFIG.get("speed_limit_kbps") or 0)
    if limit_kbps > 0:
        opts["ratelimit"] = limit_kbps * 1024

    if job["mode"] == "audio":
        codec = (job.get("audio_format") or "mp3").lower()
        if codec not in ("mp3", "m4a", "aac", "opus", "vorbis", "wav", "flac", "best"):
            codec = "mp3"
        quality = str(job.get("quality") or "192")
        postprocessor = {"key": "FFmpegExtractAudio", "preferredcodec": codec}
        if codec in ("mp3", "m4a", "aac", "opus", "vorbis") and quality not in ("0", "best", ""):
            postprocessor["preferredquality"] = quality
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [postprocessor, {"key": "FFmpegMetadata", "add_metadata": True}]
    else:
        quality = str(job.get("quality") or "1080")
        if quality in ("best", "", "none"):
            selector = "bestvideo+bestaudio/best"
        else:
            selector = f"bestvideo[height<={quality}]+bestaudio/best[height<={quality}]/best"
        container = (job.get("container") or "mp4").lower()
        if container not in ("mp4", "mkv", "webm"):
            container = "mp4"
        opts["format"] = selector
        opts["merge_output_format"] = container
        opts["format_sort"] = ["res", "ext:mp4:m4a", "vcodec:h264"]

    return opts


def run_file_job(job: dict) -> None:
    job["status"] = "starting"
    job["started"] = time.time()
    save_dir = resolve_job_dir(job)
    saved = get_url_headers(job["url"])
    try:
        path = downloader.download_file(
            job["url"],
            save_dir,
            job,
            filename=str(job.get("saved_name") or ""),
            segments=int(job.get("segment_choice") or 0),
            referrer=str(job.get("referrer") or saved.get("Referer") or ""),
            cookies=str(job.get("cookies") or saved.get("Cookie") or ""),
            user_agent=str(job.get("user_agent") or saved.get("User-Agent") or ""),
            origin=str(job.get("origin") or saved.get("Origin") or ""),
        )
        job["filename"] = path.name
        job["title"] = path.name
        job["status"] = "done"
        job["percent"] = 100.0
        job["speed"] = None
        job["eta"] = 0
        job["indeterminate"] = False
        if CONFIG.get("auto_clear_done"):
            job["_auto_clear"] = True
    except downloader.Cancelled:
        job["status"] = "cancelled"
        job["speed"] = None
        job["eta"] = None
        job["indeterminate"] = False
    except Exception as exc:  # noqa: BLE001
        if job.get("cancel"):
            job["status"] = "cancelled"
        else:
            job["status"] = "error"
            job["error"] = friendly_error(exc)
        job["speed"] = None
        job["eta"] = None
        job["indeterminate"] = False
    finally:
        job["finished"] = time.time()
        save_jobs()


def run_job(job: dict) -> None:
    if job.get("cancel"):
        job["status"] = "cancelled"
        return

    if job.get("mode") == "file":
        run_file_job(job)
        return

    job["status"] = "starting"
    job["started"] = time.time()

    if job["mode"] == "audio" and not job.get("playlist"):
        try:
            job_headers = get_url_headers(
                job["url"],
                http_headers_from(
                    str(job.get("referrer") or ""),
                    str(job.get("user_agent") or ""),
                    str(job.get("cookies") or ""),
                    str(job.get("origin") or ""),
                ),
            )
            probe = cached_info(job["url"], headers=job_headers or None)
            if probe.get("_type") != "playlist" and not has_audio_stream(probe):
                job["status"] = "error"
                job["error"] = (
                    "Bu videoda ses parçası yok (bazı Instagram reels'leri sessizdir). "
                    "Aynı linki Video (MP4) olarak indirmeyi dene."
                )
                job["finished"] = time.time()
                save_jobs()
                return
        except Exception:
            pass
    try:
        opts = build_ydl_opts(job)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(job["url"], download=True)
            if info and info.get("_type") == "playlist":
                job["count"] = info.get("playlist_count") or job.get("count")
            elif info and info.get("filepath"):
                job["filename"] = os.path.basename(info["filepath"])
        if job.get("cancel"):
            job["status"] = "cancelled"
        else:
            job["status"] = "done"
            job["percent"] = 100.0
            job["speed"] = None
            job["eta"] = 0
            # Auto-clear completed jobs if enabled
            if CONFIG.get("auto_clear_done"):
                job["_auto_clear"] = True
    except DownloadCancelled:
        job["status"] = "cancelled"
    except Exception as exc:  # noqa: BLE001
        if job.get("cancel"):
            job["status"] = "cancelled"
        else:
            job["status"] = "error"
            job["error"] = friendly_error(exc)
    finally:
        job["finished"] = time.time()
        save_jobs()


def worker_loop() -> None:
    global ACTIVE_WORKERS
    while True:
        job_id = JOB_QUEUE.get()
        with WORKER_COND:
            while ACTIVE_WORKERS >= max(1, min(MAX_WORKERS, int(CONFIG.get("max_concurrent") or 2))):
                WORKER_COND.wait(timeout=1.0)
            ACTIVE_WORKERS += 1
        try:
            job = JOBS.get(job_id)
            if job:
                cancel_queue_done_timer()
                run_job(job)
                if job.get("status") == "done":
                    maybe_schedule_queue_done()
        except Exception:  # noqa: BLE001
            pass
        finally:
            with WORKER_COND:
                ACTIVE_WORKERS = max(0, ACTIVE_WORKERS - 1)
                WORKER_COND.notify_all()
            JOB_QUEUE.task_done()


load_jobs()
for _i in range(MAX_WORKERS):
    threading.Thread(target=worker_loop, name=f"crow-{_i + 1}", daemon=True).start()


# --------------------------------------------------------------------------- #
#  API
# --------------------------------------------------------------------------- #
@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.get("/api/status")
def api_status():
    extension_dir = RESOURCE_DIR / "chrome-eklenti"
    return jsonify(
        version=APP_VERSION,
        frozen=FROZEN,
        ffmpeg=bool(FFMPEG),
        ffmpeg_path=FFMPEG,
        ytdlp=yt_dlp.version.__version__,
        download_dir=str(get_download_dir()),
        default_download_dir=str(DOWNLOAD_DIR),
        language=str(CONFIG.get("language") or "tr"),
        speed_limit_kbps=int(CONFIG.get("speed_limit_kbps") or 0),
        max_concurrent=int(CONFIG.get("max_concurrent") or 2),
        auto_categorize=bool(CONFIG.get("auto_categorize", False)),
        auto_start_files=bool(CONFIG.get("auto_start_files", False)),
        on_queue_done=str(CONFIG.get("on_queue_done") or "none"),
        cookies=bool(active_cookie_source()),
        cookies_source=active_cookie_source(),
        cookies_from_browser=CONFIG.get("cookies_from_browser") or "",
        cookies_file=CONFIG.get("cookies_file") or "",
        extension_path=str(extension_dir),
        extension_exists=extension_dir.is_dir(),
    )


def settings_payload() -> dict:
    return {
        "version": APP_VERSION,
        "github_url": GITHUB_URL,
        "cookies_from_browser": CONFIG.get("cookies_from_browser") or "",
        "cookies_file": CONFIG.get("cookies_file") or "",
        "auto_clear_done": bool(CONFIG.get("auto_clear_done", False)),
        "auto_categorize": bool(CONFIG.get("auto_categorize", False)),
        "auto_start_files": bool(CONFIG.get("auto_start_files", False)),
        "speed_limit_kbps": int(CONFIG.get("speed_limit_kbps") or 0),
        "max_concurrent": int(CONFIG.get("max_concurrent") or 2),
        "on_queue_done": str(CONFIG.get("on_queue_done") or "none"),
        "download_dir": str(CONFIG.get("download_dir") or ""),
        "default_download_dir": str(DOWNLOAD_DIR),
        "language": str(CONFIG.get("language") or "tr"),
        "browsers": BROWSERS,
        "active": active_cookie_source(),
        "config_path": str(CONFIG_PATH),
    }


@app.get("/api/settings")
def api_get_settings():
    return jsonify(settings_payload())


@app.post("/api/settings")
def api_save_settings():
    data = request.get_json(silent=True) or {}
    browser = str(data.get("cookies_from_browser") or "").strip().lower()
    if browser and browser not in BROWSER_VALUES:
        return jsonify(error="Geçersiz tarayıcı seçimi."), 400

    cookies_file = str(data.get("cookies_file") or "").strip().strip('"')
    if cookies_file and not Path(cookies_file).is_file():
        return jsonify(error=f"Dosya bulunamadı: {cookies_file}"), 400

    if "download_dir" in data:
        dl_dir = str(data.get("download_dir") or "").strip().strip('"')
        if dl_dir:
            try:
                Path(dl_dir).expanduser().mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                return jsonify(error=f"Klasör oluşturulamadı: {exc}"), 400
        CONFIG["download_dir"] = dl_dir

    if "language" in data:
        lang = str(data.get("language") or "tr").strip().lower()
        CONFIG["language"] = "en" if lang == "en" else "tr"

    auto_clear = data.get("auto_clear_done")
    if auto_clear is not None:
        CONFIG["auto_clear_done"] = bool(auto_clear)

    if "auto_categorize" in data:
        CONFIG["auto_categorize"] = bool(data.get("auto_categorize"))

    if "auto_start_files" in data:
        CONFIG["auto_start_files"] = bool(data.get("auto_start_files"))

    if "speed_limit_kbps" in data:
        CONFIG["speed_limit_kbps"] = downloader.set_speed_limit_kbps(data.get("speed_limit_kbps"))

    if "max_concurrent" in data:
        try:
            mc = max(1, min(MAX_WORKERS, int(data.get("max_concurrent") or 2)))
        except (TypeError, ValueError):
            mc = 2
        CONFIG["max_concurrent"] = mc
        with WORKER_COND:
            WORKER_COND.notify_all()

    if "on_queue_done" in data:
        act = str(data.get("on_queue_done") or "none").strip().lower()
        CONFIG["on_queue_done"] = act if act in ("none", "quit", "sleep") else "none"
        if CONFIG["on_queue_done"] == "none":
            cancel_queue_done_timer()

    CONFIG["cookies_from_browser"] = browser
    CONFIG["cookies_file"] = cookies_file
    save_config()
    INFO_CACHE.clear()
    payload = settings_payload()
    payload["ok"] = True
    return jsonify(payload)


@app.post("/api/speed-limit")
def api_speed_limit():
    """Hız sınırını canlı olarak değiştirir (0 = sınırsız)."""
    data = request.get_json(silent=True) or {}
    val = downloader.set_speed_limit_kbps(data.get("kbps"))
    CONFIG["speed_limit_kbps"] = val
    save_config()
    return jsonify(ok=True, speed_limit_kbps=val)


@app.post("/api/pick-folder")
def api_pick_folder():
    """Yerel klasör seçme penceresi açar ve seçilen yolu döndürür."""
    initial = str(get_download_dir())
    selected = ""
    if callable(PICK_FOLDER_CALLBACK):
        try:
            selected = str(PICK_FOLDER_CALLBACK(initial) or "").strip()
            return jsonify(ok=True, path=selected)
        except Exception:
            selected = ""
    if sys.platform == "win32":
        try:
            safe_initial = initial.replace("'", "''")
            ps_cmd = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                f"$f.SelectedPath = '{safe_initial}'; "
                "$f.Description = 'İndirme klasörü seç'; "
                "if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $f.SelectedPath }"
            )
            proc = subprocess.run(
                ["powershell", "-STA", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=120,
            )
            selected = (proc.stdout or "").strip()
        except Exception:
            selected = ""
    return jsonify(ok=True, path=selected)


@app.post("/api/test-cookies")
def api_test_cookies():
    data = request.get_json(silent=True) or {}
    browser = str(data.get("cookies_from_browser") or CONFIG.get("cookies_from_browser") or "").strip().lower()
    cookies_file = str(data.get("cookies_file") or CONFIG.get("cookies_file") or "").strip().strip('"')

    if not browser and not cookies_file:
        return jsonify(error="Önce bir tarayıcı seç ya da cookies.txt dosyasının yolunu gir."), 400

    try:
        if cookies_file:
            if not Path(cookies_file).is_file():
                return jsonify(error=f"Dosya bulunamadı: {cookies_file}"), 400
            import http.cookiejar

            jar = http.cookiejar.MozillaCookieJar(cookies_file)
            jar.load(ignore_discard=True, ignore_expires=True)
            count = sum(1 for _ in jar)
            insta = sum(1 for c in jar if "instagram" in (c.domain or ""))
            return jsonify(ok=True, count=count, instagram=insta, source="dosya")

        from yt_dlp.cookies import extract_cookies_from_browser

        jar = extract_cookies_from_browser(browser)
        count = sum(1 for _ in jar)
        insta = sum(1 for c in jar if "instagram" in (c.domain or ""))
        return jsonify(ok=True, count=count, instagram=insta, source=browser)
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=friendly_error(exc)), 502



@app.get("/api/search")
def api_search():
    query = (request.args.get("q") or "").strip()
    if not query:
        return jsonify(error="Arama kutusu boş."), 400
    if len(query) > 200:
        return jsonify(error="Arama çok uzun."), 400
    try:
        limit = max(1, min(int(request.args.get("limit", 12)), 30))
    except ValueError:
        limit = 12

    try:
        info = extract(
            f"ytsearch{limit}:{query}",
            {"extract_flat": "in_playlist", "playlistend": limit, "noplaylist": False},
        )
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=friendly_error(exc)), 502

    results = []
    for entry in info.get("entries") or []:
        if not entry:
            continue
        results.append(
            {
                "id": entry.get("id"),
                "title": entry.get("title") or "Başlık yok",
                "url": entry_url(entry),
                "duration": entry.get("duration"),
                "uploader": entry.get("uploader") or entry.get("channel") or "",
                "thumbnail": pick_thumbnail(entry),
                "is_live": bool(entry.get("is_live")),
            }
        )
    return jsonify(query=query, results=results)


@app.route("/api/info", methods=["GET", "POST"])
def api_info():
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        url = str(data.get("url") or "").strip()
        explicit = http_headers_from(
            str(data.get("referer") or data.get("referrer") or "").strip(),
            str(data.get("user_agent") or "").strip(),
            str(data.get("cookies") or "").strip(),
            str(data.get("origin") or "").strip(),
        )
    else:
        url = (request.args.get("url") or "").strip()
        explicit = http_headers_from(
            str(request.args.get("referer") or request.args.get("referrer") or "").strip(),
            str(request.args.get("user_agent") or "").strip(),
            str(request.args.get("cookies") or "").strip(),
            str(request.args.get("origin") or "").strip(),
        )
    if not is_url(url):
        return jsonify(error="Geçerli bir http(s) linki gir."), 400
    remember_url_headers(url, explicit)
    headers = get_url_headers(url, explicit)
    try:
        return jsonify(info_payload(url, headers=headers or None))
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=friendly_error(exc)), 502


@app.route("/api/file-info", methods=["GET", "POST"])
def api_file_info():
    """Doğrudan dosya bağlantısını önceden kontrol eder."""
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        url = str(data.get("url") or "").strip()
        explicit = http_headers_from(
            str(data.get("referrer") or data.get("referer") or "").strip(),
            str(data.get("user_agent") or "").strip(),
            str(data.get("cookies") or "").strip(),
            str(data.get("origin") or "").strip(),
        )
    else:
        url = (request.args.get("url") or "").strip()
        explicit = http_headers_from(
            str(request.args.get("referrer") or request.args.get("referer") or "").strip(),
            str(request.args.get("user_agent") or "").strip(),
            str(request.args.get("cookies") or "").strip(),
            str(request.args.get("origin") or "").strip(),
        )
    if not is_url(url):
        return jsonify(error="Geçerli bir http(s) linki gir."), 400
    remember_url_headers(url, explicit)
    hdr = get_url_headers(url, explicit)
    try:
        info = downloader.probe(
            url,
            referrer=hdr.get("Referer", ""),
            cookies=hdr.get("Cookie", ""),
            user_agent=hdr.get("User-Agent", ""),
            origin=hdr.get("Origin", ""),
        )
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=friendly_error(exc)), 502
    return jsonify(
        url=url,
        final_url=info["final_url"],
        filename=info["filename"],
        size=info["size"],
        resumable=info["resumable"],
        content_type=info["content_type"],
    )


@app.route("/api/stream")
def api_stream():
    """Medyayı tarayıcıya proxy'ler; Range desteklediği için ileri/geri sarılabilir."""
    url = (request.args.get("url") or "").strip()
    if not is_url(url):
        return jsonify(error="Geçerli bir http(s) linki gir."), 400

    mode = "audio" if request.args.get("mode") == "audio" else "video"
    quality = (request.args.get("quality") or "720").strip()

    try:
        media = resolve_stream(url, mode, quality)
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=friendly_error(exc)), 502

    forward = {}
    merged_media_headers = dict(media.get("headers") or {})
    merged_media_headers.update(get_url_headers(url))
    for key, value in merged_media_headers.items():
        if key.lower() in ("host", "accept-encoding", "range", "connection", "content-length"):
            continue
        forward[str(key)] = str(value)
    forward.setdefault("Accept", "*/*")
    range_header = request.headers.get("Range")
    if range_header:
        forward["Range"] = range_header

    try:
        upstream = requests.get(media["url"], headers=forward, stream=True, timeout=(12, 45))
    except requests.RequestException as exc:
        return jsonify(error=f"Akış açılamadı: {exc}"), 502

    if upstream.status_code >= 400:
        status = upstream.status_code
        upstream.close()
        return jsonify(error=f"Kaynak akışı reddetti (HTTP {status})."), 502

    headers = {"Cache-Control": "no-store", "Accept-Ranges": "bytes"}
    for key in ("Content-Type", "Content-Length", "Content-Range", "Last-Modified", "ETag"):
        value = upstream.headers.get(key)
        if value:
            headers[key] = value

    def relay():
        try:
            for chunk in upstream.iter_content(chunk_size=128 * 1024):
                if chunk:
                    yield chunk
        finally:
            upstream.close()

    status = upstream.status_code if upstream.status_code in (200, 206) else 200
    return Response(stream_with_context(relay()), status=status, headers=headers, direct_passthrough=True)


@app.get("/api/preview")
def api_preview():
    """Önizleme dosyasını hazırlar; hazır olduğunda oynatılabilir adresi döndürür."""
    url = (request.args.get("url") or "").strip()
    if not is_url(url):
        return jsonify(error="Geçerli bir http(s) linki gir."), 400

    digits = re.sub(r"[^0-9]", "", str(request.args.get("quality") or "480")) or "480"
    key = preview_key(url, digits)
    start = False
    now = time.time()

    with PREVIEWS_LOCK:
        entry = PREVIEWS.get(key)
        if entry is None:
            PREVIEWS[key] = {"status": "preparing", "percent": 0.0, "at": now}
            start = True
        elif entry.get("status") == "error" and now - float(entry.get("at") or 0) > 8:
            PREVIEWS[key] = {"status": "preparing", "percent": 0.0, "at": now}
            start = True
        snapshot = dict(PREVIEWS.get(key) or {})

    if start:
        threading.Thread(
            target=build_preview,
            args=(key, url, digits),
            daemon=True,
            name=f"onizleme-{key[:6]}",
        ).start()

    if snapshot.get("status") == "ready":
        path = Path(str(snapshot.get("path") or ""))
        if path.is_file():
            return jsonify(
                status="ready",
                src=f"/api/preview/file/{key}",
                percent=100,
                title=snapshot.get("title") or "",
            )
        with PREVIEWS_LOCK:
            PREVIEWS[key] = {
                "status": "error",
                "error": "Önizleme dosyası diskte bulunamadı.",
                "at": time.time(),
            }
        return jsonify(status="error", error="Önizleme dosyası diskte bulunamadı.")

    if snapshot.get("status") == "error":
        return jsonify(status="error", error=snapshot.get("error") or "Önizleme hazırlanamadı.")
    return jsonify(
        status="preparing",
        percent=round(float(snapshot.get("percent") or 0), 1),
    )


@app.get("/api/preview/file/<key>")
def api_preview_file(key: str):
    if not re.fullmatch(r"[0-9a-f]{20}", key):
        return jsonify(error="Geçersiz önizleme."), 404
    with PREVIEWS_LOCK:
        entry = dict(PREVIEWS.get(key) or {})
    path = Path(str(entry.get("path") or ""))
    if entry.get("status") != "ready" or not path.is_file():
        return jsonify(error="Önizleme henüz hazır değil."), 404
    return send_from_directory(PREVIEW_DIR, path.name, conditional=True)


@app.post("/api/download")
def api_download():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not is_url(url):
        return jsonify(error="Geçerli bir http(s) linki gir."), 400

    if data.get("mode") == "file":
        try:
            segment_choice = max(0, min(32, int(data.get("segments") or 0)))
        except (TypeError, ValueError):
            segment_choice = 0
        saved_name = str(data.get("filename") or "").strip()[:200]
        save_dir = str(data.get("save_dir") or "").strip()[:400]
        job = {
            "id": uuid.uuid4().hex[:12],
            "url": url,
            "title": (data.get("title") or saved_name or downloader.filename_from_url(url))[:300],
            "kind": "file",
            "mode": "file",
            "quality": None,
            "container": None,
            "audio_format": None,
            "playlist": False,
            "count": 1,
            "saved_name": saved_name,
            "save_dir": save_dir,
            "segment_choice": segment_choice,
            "referrer": str(data.get("referrer") or data.get("referer") or "")[:2000],
            "origin": str(data.get("origin") or "")[:500],
            "user_agent": str(data.get("user_agent") or "")[:600],
            "cookies": str(data.get("cookies") or "")[:8000],
            "status": "queued",
            "percent": 0.0,
            "speed": None,
            "eta": None,
            "size": None,
            "downloaded": 0,
            "indeterminate": False,
            "connections": None,
            "filename": None,
            "error": None,
            "index": None,
            "created": time.time(),
            "cancel": False,
        }
        with JOBS_LOCK:
            JOBS[job["id"]] = job
        save_jobs()
        JOB_QUEUE.put(job["id"])
        return jsonify(job=public_job(job)), 202

    mode = "audio" if data.get("mode") == "audio" else "video"
    quality = str(data.get("quality") or ("192" if mode == "audio" else "1080"))
    save_dir = str(data.get("save_dir") or "").strip()[:400]
    job = {
        "id": uuid.uuid4().hex[:12],
        "url": url,
        "title": (data.get("title") or url)[:300],
        "mode": mode,
        "quality": quality,
        "container": (data.get("container") or "mp4").lower(),
        "audio_format": (data.get("audio_format") or "mp3").lower(),
        "playlist": bool(data.get("playlist")),
        "count": data.get("count"),
        "save_dir": save_dir,
        "referrer": str(data.get("referrer") or data.get("referer") or "")[:2000],
        "origin": str(data.get("origin") or "")[:500],
        "user_agent": str(data.get("user_agent") or "")[:600],
        "cookies": str(data.get("cookies") or "")[:8000],
        "status": "queued",
        "percent": 0.0,
        "speed": None,
        "eta": None,
        "size": None,
        "filename": None,
        "error": None,
        "index": None,
        "created": time.time(),
        "cancel": False,
    }
    with JOBS_LOCK:
        JOBS[job["id"]] = job
    save_jobs()
    JOB_QUEUE.put(job["id"])
    return jsonify(job=public_job(job)), 202


def _trigger_async(callback) -> bool:
    if not callable(callback):
        return False

    def _run() -> None:
        try:
            callback()
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True, name="crow-cb").start()
    return True


@app.route("/api/focus", methods=["POST", "GET", "OPTIONS"])
def api_focus():
    """Tek örnekli çalışma için mevcut pencereyi öne getirir (bloklamaz)."""
    if request.method == "OPTIONS":
        return "", 204
    has_win = bool(WINDOW_ALIVE and callable(FOCUS_CALLBACK))
    if has_win:
        _trigger_async(FOCUS_CALLBACK)
    return jsonify(ok=True, has_window=has_win)


@app.post("/api/quit")
def api_quit():
    """Uygulamayı temiz şekilde sonlandırır (kurulum/test için)."""
    if callable(QUIT_CALLBACK):
        threading.Timer(0.15, QUIT_CALLBACK).start()
    return jsonify(ok=True)


@app.route("/api/incoming", methods=["POST", "OPTIONS"])
def api_incoming():
    """Eklentiden gelen bağlantıyı sekme açmadan doğrudan uygulamaya iletir."""
    if request.method == "OPTIONS":
        return "", 204
    data = request.get_json(silent=True) or {}
    url = str(data.get("url") or "").strip()
    if not is_url(url):
        return jsonify(error="Geçerli bir http(s) bağlantısı değil."), 400
    referer = str(data.get("referer") or data.get("referrer") or "").strip()[:2000]
    origin = str(data.get("origin") or "").strip()[:500]
    user_agent = str(data.get("user_agent") or "").strip()[:600]
    cookies = str(data.get("cookies") or "").strip()[:8000]
    remember_url_headers(url, http_headers_from(referer, user_agent, cookies, origin))
    item = {
        "url": url,
        "referer": referer,
        "origin": origin,
        "user_agent": user_agent,
        "cookies": cookies,
        "title": str(data.get("title") or "").strip()[:300],
        "filename": str(data.get("filename") or "").strip()[:200],
        "auto_start": bool(CONFIG.get("auto_start_files", False)),
        "at": time.time(),
    }
    with INCOMING_LOCK:
        INCOMING_URLS.append(item)
        if len(INCOMING_URLS) > 20:
            del INCOMING_URLS[:-20]
    if WINDOW_ALIVE and callable(FOCUS_CALLBACK):
        _trigger_async(FOCUS_CALLBACK)
    return jsonify(ok=True)


@app.get("/api/jobs")
def api_jobs():
    now = time.time()
    with JOBS_LOCK:
        for job_id, job in list(JOBS.items()):
            if job.get("_auto_clear") and job.get("finished") and now - job["finished"] > 25:
                JOBS.pop(job_id, None)
        jobs = [public_job(j) for j in JOBS.values()]
    jobs.sort(key=lambda j: j["created"], reverse=True)
    with INCOMING_LOCK:
        incoming = list(INCOMING_URLS)
        INCOMING_URLS.clear()
    return jsonify(jobs=jobs[:150], incoming=incoming)


@app.post("/api/jobs/<job_id>/cancel")
def api_cancel_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="İndirme bulunamadı."), 404
    if job.get("status") in ("done", "error", "cancelled"):
        return jsonify(ok=False, error="Bu indirme zaten bitmiş."), 409
    job["cancel"] = True
    if job.get("status") == "queued":
        job["status"] = "cancelled"
    else:
        job["status"] = "cancelling"
    save_jobs()
    return jsonify(ok=True)


@app.post("/api/jobs/<job_id>/resume")
def api_resume_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="İndirme bulunamadı."), 404
    if job.get("status") not in ("cancelled", "error"):
        return jsonify(error="Bu indirme şu anda devam ettirilemez."), 409
    job["cancel"] = False
    job["status"] = "queued"
    job["error"] = None
    job["percent"] = 0.0
    job["speed"] = None
    job["eta"] = None
    job["indeterminate"] = False
    job["connections"] = None
    job["downloaded"] = 0
    job["created"] = time.time()
    for key in ("started", "finished", "_auto_clear"):
        job.pop(key, None)
    save_jobs()
    JOB_QUEUE.put(job_id)
    return jsonify(job=public_job(job)), 202


@app.post("/api/download/batch")
def api_download_batch():
    """Birden fazla URL'yi tek seferde indirme kuyruğuna ekler (en fazla 100)."""
    data = request.get_json(silent=True) or {}
    raw_urls = data.get("urls") or []
    if isinstance(raw_urls, str):
        raw_urls = raw_urls.splitlines()
    if not isinstance(raw_urls, list):
        return jsonify(error="Geçersiz bağlantı listesi."), 400

    mode_pref = str(data.get("mode") or "auto").strip().lower()
    save_dir = str(data.get("save_dir") or "").strip()[:400]
    try:
        segment_choice = max(0, min(32, int(data.get("segments") or 0)))
    except (TypeError, ValueError):
        segment_choice = 0
    quality = str(data.get("quality") or ("192" if mode_pref == "audio" else "1080"))
    container = str(data.get("container") or "mp4").lower()
    audio_format = str(data.get("audio_format") or "mp3").lower()

    added: list[dict] = []
    seen: set[str] = set()
    for entry in raw_urls:
        url = str(entry or "").strip()
        if not is_url(url) or url in seen:
            continue
        seen.add(url)
        if len(added) >= 100:
            break
        if mode_pref == "file":
            job_mode = "file"
        elif mode_pref == "audio":
            job_mode = "audio"
        elif mode_pref == "video":
            job_mode = "video"
        else:
            job_mode = "video" if MEDIA_PAGE_RE.search(url) else "file"

        if job_mode == "file":
            job = {
                "id": uuid.uuid4().hex[:12],
                "url": url,
                "title": downloader.filename_from_url(url)[:300],
                "kind": "file",
                "mode": "file",
                "quality": None,
                "container": None,
                "audio_format": None,
                "playlist": False,
                "count": 1,
                "saved_name": "",
                "save_dir": save_dir,
                "segment_choice": segment_choice,
                "referrer": "",
                "origin": "",
                "user_agent": "",
                "cookies": "",
                "status": "queued",
                "percent": 0.0,
                "speed": None,
                "eta": None,
                "size": None,
                "downloaded": 0,
                "indeterminate": False,
                "connections": None,
                "segments_pct": None,
                "filename": None,
                "error": None,
                "index": None,
                "created": time.time(),
                "cancel": False,
            }
        else:
            job = {
                "id": uuid.uuid4().hex[:12],
                "url": url,
                "title": url[:300],
                "mode": job_mode,
                "quality": quality,
                "container": container,
                "audio_format": audio_format,
                "playlist": False,
                "count": None,
                "save_dir": save_dir,
                "referrer": "",
                "origin": "",
                "user_agent": "",
                "cookies": "",
                "status": "queued",
                "percent": 0.0,
                "speed": None,
                "eta": None,
                "size": None,
                "filename": None,
                "error": None,
                "index": None,
                "created": time.time(),
                "cancel": False,
            }
        with JOBS_LOCK:
            JOBS[job["id"]] = job
        JOB_QUEUE.put(job["id"])
        added.append(public_job(job))

    if not added:
        return jsonify(error="Geçerli http(s) bağlantısı bulunamadı."), 400
    cancel_queue_done_timer()
    save_jobs()
    return jsonify(ok=True, count=len(added), jobs=added), 202


@app.post("/api/jobs/pause-all")
def api_pause_all_jobs():
    """Tüm aktif ve sıradaki indirmeleri durdurur/iptal eder."""
    affected = 0
    with JOBS_LOCK:
        for job in JOBS.values():
            st = job.get("status")
            if st in ("queued", "starting", "downloading", "processing"):
                job["cancel"] = True
                job["status"] = "cancelled" if st == "queued" else "cancelling"
                affected += 1
    if affected:
        save_jobs()
    return jsonify(ok=True, count=affected)


@app.post("/api/jobs/resume-all")
def api_resume_all_jobs():
    """Durdurulmuş veya hatalı tüm indirmeleri yeniden sıraya alır."""
    resumed: list[str] = []
    with JOBS_LOCK:
        for job_id, job in JOBS.items():
            if job.get("status") in ("cancelled", "error"):
                job["cancel"] = False
                job["status"] = "queued"
                job["error"] = None
                job["speed"] = None
                job["eta"] = None
                job["indeterminate"] = False
                for key in ("started", "finished", "_auto_clear"):
                    job.pop(key, None)
                resumed.append(job_id)
    for job_id in resumed:
        JOB_QUEUE.put(job_id)
    if resumed:
        cancel_queue_done_timer()
        save_jobs()
    return jsonify(ok=True, count=len(resumed))


@app.delete("/api/jobs/<job_id>")
def api_delete_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="İndirme bulunamadı."), 404
    if job.get("status") not in ("done", "error", "cancelled"):
        return jsonify(error="Devam eden indirme kaldırılamaz, önce iptal et."), 409
    delete_file = request.args.get("delete_file") in ("1", "true", "yes")
    deleted_disk = False
    if delete_file:
        path = job_file_path(job)
        if path and path.is_file():
            try:
                path.unlink(missing_ok=True)
                deleted_disk = True
            except Exception as exc:
                return jsonify(error=f"Dosya silinemedi: {exc}"), 500
        name = str(job.get("filename") or job.get("saved_name") or "").strip()
        if name:
            if downloader.remove_partials(get_download_dir(str(job.get("save_dir") or "")), name):
                deleted_disk = True
    with JOBS_LOCK:
        JOBS.pop(job_id, None)
    save_jobs()
    return jsonify(ok=True, deleted_file=deleted_disk)


@app.post("/api/jobs/<job_id>/open")
def api_job_open(job_id: str):
    """Tamamlanan dosyayı işletim sisteminin varsayılan uygulamasıyla açar."""
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="İndirme bulunamadı."), 404
    path = job_file_path(job)
    if not path or not path.is_file():
        return jsonify(error="Dosya diskte bulunamadı."), 404
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return jsonify(ok=True)
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=str(exc)), 500


@app.get("/api/jobs/<job_id>/checksum")
def api_job_checksum(job_id: str):
    """İndirilen dosyanın SHA-256 ve MD5 özetlerini hesaplar."""
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="İndirme bulunamadı."), 404
    path = job_file_path(job)
    if not path or not path.is_file():
        return jsonify(error="Dosya diskte bulunamadı."), 404
    sha256 = hashlib.sha256()
    md5 = hashlib.md5()
    try:
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(256 * 1024)
                if not chunk:
                    break
                sha256.update(chunk)
                md5.update(chunk)
        return jsonify(
            ok=True,
            filename=path.name,
            size=path.stat().st_size,
            sha256=sha256.hexdigest(),
            md5=md5.hexdigest(),
        )
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=str(exc)), 500


def job_file_path(job: dict) -> Path | None:
    name = str(job.get("filename") or "").strip()
    if not name:
        return None
    folder = get_download_dir(str(job.get("save_dir") or ""))
    path = folder / name
    if path.is_file():
        return path
    if job.get("status") != "done":
        return None
    matches = [
        p for p in sorted(folder.glob(Path(name).stem + ".*"))
        if p.is_file() and not p.name.endswith((".indirici.part", ".indirici.json", ".part", ".ytdl"))
    ]
    return matches[0] if matches else None


@app.get("/api/jobs/<job_id>/file")
def api_job_file(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="İndirme bulunamadı."), 404
    path = job_file_path(job)
    if not path:
        return jsonify(error="Dosya diskte bulunamadı."), 404
    return send_from_directory(path.parent, path.name, conditional=True)


@app.post("/api/jobs/<job_id>/reveal")
def api_job_reveal(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        return jsonify(error="İndirme bulunamadı."), 404
    path = job_file_path(job)
    folder = get_download_dir(str(job.get("save_dir") or ""))
    try:
        if path and sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(path or folder)])
        else:
            subprocess.Popen(["xdg-open", str(path.parent if path else folder)])
        return jsonify(ok=True)
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=str(exc)), 500


@app.post("/api/jobs/clear")
def api_clear_jobs():
    with JOBS_LOCK:
        for job_id in [
            k
            for k, j in JOBS.items()
            if j.get("status") in ("done", "error", "cancelled")
        ]:
            JOBS.pop(job_id, None)
    save_jobs()
    return jsonify(ok=True)


@app.post("/api/open-folder")
def api_open_folder():
    folder = get_download_dir()
    try:
        if sys.platform == "win32":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])
        return jsonify(ok=True)
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=str(exc)), 500


@app.post("/api/open-extension")
def api_open_extension():
    path = RESOURCE_DIR / "chrome-eklenti"
    if not path.is_dir():
        return jsonify(error="Eklenti klasörü bulunamadı."), 404
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return jsonify(ok=True, path=str(path))
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=str(exc)), 500


def parse_version(value) -> tuple[int, int, int, int] | None:
    """'v1.5.0', 'android-v1.5.0' gibi etiketlerden sayısal sürüm çıkarır."""
    match = re.search(r"(\d+(?:\.\d+){1,3})", str(value or ""))
    if not match:
        return None
    parts = [int(part) for part in match.group(1).split(".")]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])  # type: ignore[return-value]


def _version_text(version: tuple[int, int, int, int]) -> str:
    parts = list(version)
    if parts[3] == 0:
        parts = parts[:3]
    return ".".join(str(part) for part in parts)


def _github_get(url: str):
    response = requests.get(
        url,
        headers={
            "User-Agent": f"ChesterDownloadManager/{APP_VERSION}",
            "Accept": "application/vnd.github+json",
        },
        timeout=6,
    )
    response.raise_for_status()
    return response.json()


def fetch_latest_release_info() -> dict:
    """GitHub Releases ve etiketlerini tarayıp en yüksek sürümü döndürür."""
    api_root = f"https://api.github.com/repos/{GITHUB_REPO}"
    errors: list[str] = []
    tags = []
    releases = []
    try:
        tags = _github_get(f"{api_root}/tags?per_page=100") or []
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc))
    try:
        releases = _github_get(f"{api_root}/releases?per_page=20") or []
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc))
    if not tags and not releases:
        raise RuntimeError("GitHub'a ulaşılamadı")

    candidates: dict[tuple[int, int, int, int], dict] = {}
    desktop_candidates: dict[tuple[int, int, int, int], dict] = {}

    for release in releases if isinstance(releases, list) else []:
        if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
            continue
        tag = str(release.get("tag_name") or "")
        version = parse_version(tag)
        if not version:
            continue
        assets = []
        for asset in release.get("assets") or []:
            if isinstance(asset, dict) and asset.get("browser_download_url"):
                assets.append(
                    {
                        "name": str(asset.get("name") or ""),
                        "url": str(asset.get("browser_download_url") or ""),
                    }
                )
        entry = {
            "tag": tag,
            "url": str(release.get("html_url") or f"{GITHUB_URL}/releases"),
            "name": str(release.get("name") or tag),
            "notes": str(release.get("body") or "")[:1500],
            "published_at": str(release.get("published_at") or ""),
            "assets": assets,
            "is_release": True,
        }
        candidates[version] = entry
        if not tag.lower().startswith("android-"):
            desktop_candidates[version] = entry

    for tag_item in tags if isinstance(tags, list) else []:
        name = tag_item.get("name") if isinstance(tag_item, dict) else str(tag_item)
        version = parse_version(name)
        if not version:
            continue
        is_android = str(name or "").lower().startswith("android-")
        if version in candidates and (is_android or version in desktop_candidates):
            continue
        entry = {
            "tag": str(name or ""),
            "url": f"{GITHUB_URL}/releases",
            "name": str(name or ""),
            "notes": "",
            "published_at": "",
            "assets": [],
            "is_release": False,
        }
        candidates.setdefault(version, entry)
        if not is_android:
            desktop_candidates.setdefault(version, entry)

    if not candidates:
        raise RuntimeError("Sürüm bilgisi bulunamadı")

    # Masaüstü istemcisi öncelikle Windows (android- olmayan) sürümlerini karşılaştırır.
    chosen = desktop_candidates or candidates
    best_version = max(chosen)
    best = chosen[best_version]
    current_version = parse_version(APP_VERSION) or (0, 0, 0, 0)
    current_text = _version_text(current_version)
    latest_text = _version_text(best_version)
    download_url = best["url"]
    for wanted in (".exe", ".msi", ".apk"):
        for asset in best.get("assets") or []:
            if asset["name"].lower().endswith(wanted):
                download_url = asset["url"]
                break
        if download_url != best["url"]:
            break
    return {
        "current": current_text,
        "latest": latest_text,
        "latest_tag": best["tag"],
        "has_update": best_version > current_version,
        "url": best["url"],
        "download_url": download_url,
        "notes": best["notes"],
        "published_at": best["published_at"],
        "repo_url": GITHUB_URL,
        "checked_at": int(time.time()),
    }


def check_app_update(force: bool = False) -> dict:
    now = time.time()
    with _UPDATE_CACHE_LOCK:
        cached = _UPDATE_CACHE.get("data")
        if not force and cached and now - float(_UPDATE_CACHE.get("fetched") or 0) < UPDATE_CACHE_TTL:
            return cached

    try:
        data = fetch_latest_release_info()
    except Exception as exc:  # noqa: BLE001
        if cached:
            stale = dict(cached)
            stale["stale"] = True
            return stale
        return {
            "current": APP_VERSION,
            "has_update": False,
            "error": f"Güncelleme kontrol edilemedi: {exc}",
            "repo_url": GITHUB_URL,
        }

    with _UPDATE_CACHE_LOCK:
        _UPDATE_CACHE["data"] = data
        _UPDATE_CACHE["fetched"] = now
    return data


@app.get("/api/update/check")
def api_update_check():
    force = str(request.args.get("force") or "").lower() in ("1", "true", "yes")
    return jsonify(check_app_update(force=force))


@app.post("/api/open-url")
def api_open_url():
    data = request.get_json(silent=True) or {}
    url = str(data.get("url") or "").strip()
    if not (url == GITHUB_URL or url.startswith(GITHUB_URL + "/") or url.startswith("https://github.com/")):
        return jsonify(error="Yalnızca proje bağlantıları açılabilir."), 400
    try:
        webbrowser.open(url)
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=str(exc)), 500
    return jsonify(ok=True)


@app.post("/api/update")
def api_update():
    if FROZEN:
        return (
            jsonify(
                error="Bu sürüm .exe olarak paketlendiği için yt-dlp güncellemesi yapılamaz. "
                "Projenin yeni sürümünü indirip çalıştır."
            ),
            400,
        )
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"],
            capture_output=True,
            text=True,
            timeout=300,
        )
    except Exception as exc:  # noqa: BLE001
        return jsonify(error=f"Güncelleme başlatılamadı: {exc}"), 500

    output = (proc.stdout or "") + (proc.stderr or "")
    installed = ""
    match = re.search(r"Successfully installed ([^\s]+)", output)
    if match:
        installed = match.group(1)
    if proc.returncode != 0:
        tail = "\n".join([line for line in output.splitlines() if line.strip()][-6:])
        return jsonify(error=f"Güncelleme başarısız:\n{tail}"), 500
    return jsonify(ok=True, installed=installed or "yt-dlp", restart=True)


# --------------------------------------------------------------------------- #
#  Başlatma
# --------------------------------------------------------------------------- #
def pick_port(start: int) -> int:
    for port in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass

    port = pick_port(int(os.environ.get("PORT", "8765")))
    url = f"http://127.0.0.1:{port}"
    print("=" * 58)
    print("  Chester Download Manager")
    print(f"  Adres   : {url}")
    print(f"  Klasör  : {DOWNLOAD_DIR}")
    print(f"  FFmpeg  : {'hazır' if FFMPEG else 'BULUNAMADI'}")
    print(f"  yt-dlp  : {yt_dlp.version.__version__}")
    print("  Kapatmak için bu pencereyi kapat veya Ctrl+C")
    print("=" * 58)

    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    app.run(host="127.0.0.1", port=port, debug=False, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()

