# -*- coding: utf-8 -*-
"""Segmentli HTTP indirme motoru.

yt-dlp'den bağımsız çalışır: doğrudan dosya bağlantılarını (zip, pdf,
exe, mp4...) sunucu destekliyorsa birden çok bağlantıyla indirir.
Yarıda kalan indirmeyi ``.indirici.part`` + ``.indirici.json`` ile
sürdürür; sunucu Range desteklemiyorsa tek akışa düşer.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests

CHUNK = 64 * 1024
THROTTLE_CHUNK = 16 * 1024
TIMEOUT = (15, 75)
MAX_RETRIES = 3
PART_SUFFIX = ".indirici.part"
META_SUFFIX = ".indirici.json"

_RATE_LOCK = threading.Lock()
_RATE_BPS = 0.0  # 0 = sınırsız
_RATE_TOKENS = 0.0
_RATE_LAST = time.monotonic()


def set_speed_limit_kbps(kbps: int | float) -> int:
    """Genel HTTP indirme hız sınırını KB/sn olarak ayarlar (0 = sınırsız)."""
    global _RATE_BPS, _RATE_TOKENS, _RATE_LAST
    try:
        val = max(0, int(kbps or 0))
    except (TypeError, ValueError):
        val = 0
    with _RATE_LOCK:
        _RATE_BPS = float(val * 1024)
        _RATE_TOKENS = _RATE_BPS * 0.25 if _RATE_BPS > 0 else 0.0
        _RATE_LAST = time.monotonic()
    return val


def get_speed_limit_kbps() -> int:
    with _RATE_LOCK:
        return int(_RATE_BPS // 1024) if _RATE_BPS > 0 else 0


def _throttle(nbytes: int, is_stopped) -> None:
    """Token-bucket hız sınırlayıcı; iptalde anında döner."""
    global _RATE_TOKENS, _RATE_LAST
    if nbytes <= 0:
        return
    while True:
        if is_stopped():
            return
        with _RATE_LOCK:
            rate = _RATE_BPS
            if rate <= 0:
                return
            now = time.monotonic()
            elapsed = max(0.0, now - _RATE_LAST)
            _RATE_LAST = now
            burst = max(rate * 0.5, float(THROTTLE_CHUNK))
            _RATE_TOKENS = min(burst, _RATE_TOKENS + elapsed * rate)
            if _RATE_TOKENS >= nbytes:
                _RATE_TOKENS -= nbytes
                return
            wait = (nbytes - _RATE_TOKENS) / rate
            _RATE_TOKENS -= nbytes
            break
    # İptali bekletmeden küçük adımlarla uyu.
    end_at = time.monotonic() + min(wait, 2.0)
    while time.monotonic() < end_at:
        if is_stopped():
            return
        time.sleep(min(0.05, max(0.0, end_at - time.monotonic())))


def remove_partials(folder: Path, name: str) -> bool:
    """Yarım kalmış .indirici.part ve .indirici.json dosyalarını temizler."""
    if not name:
        return False
    removed = False
    base = folder / name
    part, meta = _part_paths(base)
    for item in (part, meta):
        if item.exists():
            item.unlink(missing_ok=True)
            removed = True
    return removed

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

CONTENT_TYPE_EXT = {
    "application/zip": ".zip",
    "application/x-zip-compressed": ".zip",
    "application/x-rar-compressed": ".rar",
    "application/x-7z-compressed": ".7z",
    "application/pdf": ".pdf",
    "application/x-msdownload": ".exe",
    "application/vnd.android.package-archive": ".apk",
    "application/x-iso9660-image": ".iso",
    "application/gzip": ".gz",
    "application/x-tar": ".tar",
    "application/epub+zip": ".epub",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/x-matroska": ".mkv",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/flac": ".flac",
    "audio/wav": ".wav",
    "audio/ogg": ".ogg",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


class DownloadError(RuntimeError):
    """Kullanıcıya gösterilebilecek indirme hatası."""


class Cancelled(RuntimeError):
    """Kullanıcı indirmeyi iptal etti."""


class RangeUnsupported(RuntimeError):
    """Sunucu Range isteğini yok saydı."""


# --------------------------------------------------------------------------- #
#  Yardımcılar
# --------------------------------------------------------------------------- #
def _headers(referrer: str = "", cookies: str = "", user_agent: str = "", origin: str = "") -> dict:
    headers = {
        "User-Agent": user_agent or USER_AGENT,
        "Accept": "*/*",
        "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
        # Aralık isteklerinde sıkıştırma, bayt konumlarını bozar.
        "Accept-Encoding": "identity",
    }
    if referrer:
        headers["Referer"] = referrer
    if origin:
        headers["Origin"] = origin
    if cookies:
        headers["Cookie"] = cookies
    return headers


def _content_disposition_name(value: str) -> str:
    if not value:
        return ""
    match = re.search(r"filename\*\s*=\s*([^;]+)", value, re.I)
    if match:
        raw = match.group(1).strip().strip('"')
        if "''" in raw:
            charset, _, rest = raw.partition("''")
            try:
                return unquote(rest, encoding=charset or "utf-8", errors="replace")
            except Exception:
                return unquote(rest)
        return unquote(raw)
    match = re.search(r'filename\s*=\s*"([^"]*)"', value, re.I)
    if match:
        return match.group(1)
    match = re.search(r"filename\s*=\s*([^;]+)", value, re.I)
    if match:
        return match.group(1).strip()
    return ""


def safe_filename(name: str, fallback: str = "dosya") -> str:
    name = unquote(str(name or "")).replace("\\", "/")
    name = name.rsplit("/", 1)[-1].strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        return fallback
    stem, ext = os.path.splitext(name)
    if stem.upper() in RESERVED_NAMES:
        stem = "_" + stem
    stem = stem[:150].rstrip(" .") or fallback
    if len(ext) > 16 or not re.fullmatch(r"\.[\w.-]+", ext or ""):
        ext = ""
    return stem + ext


def filename_from_url(url: str) -> str:
    try:
        base = unquote(Path(urlparse(url).path).name)
    except Exception:
        base = ""
    return safe_filename(base or "dosya")


def _guess_extension(content_type: str) -> str:
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype in CONTENT_TYPE_EXT:
        return CONTENT_TYPE_EXT[ctype]
    guessed = mimetypes.guess_extension(ctype) if ctype else ""
    if guessed in (".jpe", ".jpeg"):
        return ".jpg"
    return guessed or ""


def auto_segments(size: int) -> int:
    if size <= 0:
        return 1
    if size < 2 * 1024 * 1024:
        return 1
    if size < 10 * 1024 * 1024:
        return 4
    if size < 100 * 1024 * 1024:
        return 6
    return 8


def _part_paths(target: Path) -> tuple[Path, Path]:
    return (
        target.with_name(target.name + PART_SUFFIX),
        target.with_name(target.name + META_SUFFIX),
    )


def _read_meta(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_meta(path: Path, data: dict) -> None:
    try:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        pass


def _meta_matches(meta: dict | None, url: str, size: int, etag: str, modified: str) -> bool:
    if not isinstance(meta, dict):
        return False
    if meta.get("url") != url:
        return False
    if size and int(meta.get("size") or 0) != int(size):
        return False
    if etag and meta.get("etag") and meta.get("etag") != etag:
        return False
    if modified and meta.get("last_modified") and meta.get("last_modified") != modified:
        return False
    return True


def _choose_target(
    folder: Path, name: str, url: str, size: int, etag: str, modified: str
) -> tuple[Path, Path, Path, dict | None]:
    base = folder / name
    part, meta_path = _part_paths(base)
    meta = _read_meta(meta_path)
    if part.is_file() and _meta_matches(meta, url, size, etag, modified):
        return base, part, meta_path, meta

    # Eski/yarım kalmış parçaları temizle (yalnızca kendi uzantılarımız).
    part.unlink(missing_ok=True)
    meta_path.unlink(missing_ok=True)

    if base.exists():
        stem, ext = os.path.splitext(name)
        for index in range(1, 1000):
            candidate = folder / f"{stem} ({index}){ext}"
            cpart, cmeta_path = _part_paths(candidate)
            cmeta = _read_meta(cmeta_path)
            if cpart.is_file() and _meta_matches(cmeta, url, size, etag, modified):
                return candidate, cpart, cmeta_path, cmeta
            if candidate.exists() or cpart.exists():
                continue
            return candidate, cpart, cmeta_path, None
        raise DownloadError("Dosya adı çakışması çözülemedi.")
    return base, part, meta_path, None


def _plan(size: int, count: int) -> list[dict] | None:
    if size <= 0:
        return None
    count = max(1, min(int(count or 0), 32))
    if count == 1:
        return None
    step = max(size // count, 256 * 1024)
    ranges: list[dict] = []
    start = 0
    while start < size:
        is_last = len(ranges) >= count - 1
        end = size - 1 if is_last else min(size - 1, start + step - 1)
        ranges.append({"start": start, "end": end, "done": 0})
        start = end + 1
    if len(ranges) <= 1:
        return None
    return ranges


def _same_ranges(first: list[dict], second: list[dict]) -> bool:
    if len(first) != len(second):
        return False
    for left, right in zip(first, second):
        if int(left.get("start", -1)) != int(right.get("start", -2)):
            return False
        if int(left.get("end", -1)) != int(right.get("end", -2)):
            return False
    return True


# --------------------------------------------------------------------------- #
#  Ön kontrol
# --------------------------------------------------------------------------- #
def probe(
    url: str,
    referrer: str = "",
    cookies: str = "",
    user_agent: str = "",
    origin: str = "",
    timeout: int = 25,
) -> dict:
    base_headers = _headers(referrer, cookies, user_agent, origin)
    headers = {**base_headers, "Range": "bytes=0-0"}
    session = requests.Session()
    try:
        try:
            response = session.get(
                url, headers=headers, stream=True, timeout=timeout, allow_redirects=True
            )
        except requests.RequestException as exc:
            raise DownloadError(f"Bağlantı kurulamadı: {exc}") from exc

        # Bazı sunucular Range: bytes=0-0 isteğine 400/403/405/416/501 döndürür;
        # Range olmadan düz GET ile tekrar dene.
        if response.status_code in (400, 403, 405, 416, 501):
            response.close()
            try:
                response = session.get(
                    url, headers=base_headers, stream=True, timeout=timeout, allow_redirects=True
                )
            except requests.RequestException as exc:
                raise DownloadError(f"Bağlantı kurulamadı: {exc}") from exc

        with response:
            if response.status_code >= 400:
                raise DownloadError(f"Sunucu HTTP {response.status_code} döndürdü.")
            size = 0
            resumable = False
            if response.status_code == 206:
                match = re.search(r"/(\d+)\s*$", response.headers.get("Content-Range", ""))
                if match:
                    size = int(match.group(1))
                resumable = size > 0
            else:
                raw_size = response.headers.get("Content-Length", "")
                if raw_size.isdigit():
                    size = int(raw_size)

            content_type = response.headers.get("Content-Type", "")
            etag = response.headers.get("ETag", "")
            modified = response.headers.get("Last-Modified", "")
            disposition = response.headers.get("Content-Disposition", "")
            final_url = response.url or url
    finally:
        session.close()

    name = _content_disposition_name(disposition)
    if not name:
        name = unquote(Path(urlparse(final_url).path).name)
    name = safe_filename(name or "dosya")
    if "." not in name:
        extension = _guess_extension(content_type)
        if extension:
            name += extension

    return {
        "url": url,
        "final_url": final_url,
        "filename": name,
        "size": size,
        "resumable": resumable,
        "content_type": content_type,
        "etag": etag,
        "last_modified": modified,
    }


# --------------------------------------------------------------------------- #
#  Tek akış
# --------------------------------------------------------------------------- #
def _single_stream(
    info: dict,
    part: Path,
    meta_path: Path,
    job: dict,
    resume_from: int = 0,
) -> None:
    size = int(info.get("size") or 0)
    headers = _headers(
        job.get("_referrer", ""),
        job.get("_cookies", ""),
        job.get("_user_agent", ""),
        job.get("_origin", ""),
    )
    start = resume_from if info.get("resumable") and size and 0 < resume_from < size else 0

    session = requests.Session()
    request_headers = dict(headers)
    if start:
        request_headers["Range"] = f"bytes={start}-"
    try:
        response = session.get(
            info["final_url"],
            headers=request_headers,
            stream=True,
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise DownloadError(f"Bağlantı kurulamadı: {exc}") from exc

    # Sunucu Range'i yok saydıysa baştan başla.
    if start and response.status_code == 200:
        response.close()
        start = 0
        try:
            response = session.get(
                info["final_url"], headers=headers, stream=True, timeout=TIMEOUT
            )
        except requests.RequestException as exc:
            raise DownloadError(f"Bağlantı kurulamadı: {exc}") from exc

    if response.status_code >= 400:
        response.close()
        raise DownloadError(f"Sunucu HTTP {response.status_code} döndürdü.")
    if start and response.status_code != 206:
        response.close()
        raise DownloadError("Sunucu kaldığı yerden devam etmeyi desteklemiyor.")

    if not size:
        length = response.headers.get("Content-Length", "")
        if length.isdigit():
            size = start + int(length)
        info["size"] = size

    done = start
    speed = 0.0
    last_time = time.monotonic()
    last_done = done
    last_save = 0.0
    mode = "ab" if start else "wb"

    try:
        chunk_size = THROTTLE_CHUNK if get_speed_limit_kbps() > 0 else CHUNK
        with response, open(part, mode, buffering=0) as handle:
            for chunk in response.iter_content(chunk_size):
                if job.get("cancel"):
                    raise Cancelled("İptal edildi")
                if not chunk:
                    continue
                handle.write(chunk)
                done += len(chunk)
                _throttle(len(chunk), lambda: bool(job.get("cancel")))
                now = time.monotonic()
                if now - last_time >= 0.4:
                    speed = _speed(last_done, done, now - last_time, speed)
                    _report(job, done, size, speed)
                    last_done, last_time = done, now
                if now - last_save >= 2.0:
                    _save_single_meta(meta_path, info, done)
                    last_save = now
    finally:
        session.close()

    if job.get("cancel"):
        _save_single_meta(meta_path, info, done)
        raise Cancelled("İptal edildi")
    _report(job, done, size, 0.0, final=False)
    _save_single_meta(meta_path, info, done)


def _save_single_meta(meta_path: Path, info: dict, done: int) -> None:
    _write_meta(
        meta_path,
        {
            "url": info["url"],
            "final_url": info["final_url"],
            "size": info.get("size") or 0,
            "etag": info.get("etag", ""),
            "last_modified": info.get("last_modified", ""),
            "single_done": done,
            "segments": None,
            "updated": time.time(),
        },
    )


def _speed(last_done: int, done: int, elapsed: float, previous: float) -> float:
    if elapsed <= 0:
        return previous
    instant = max(0.0, (done - last_done) / elapsed)
    return instant if previous <= 0 else previous * 0.7 + instant * 0.3


def _report(job: dict, done: int, size: int, speed: float, final: bool = False) -> None:
    job["downloaded"] = done
    job["size"] = size or job.get("size")
    if size:
        job["percent"] = 100.0 if final else min(99.5, done * 100.0 / size)
        job["eta"] = int((size - done) / speed) if speed > 0 and not final else (0 if final else None)
    else:
        job["percent"] = 100.0 if final else 0.0
        job["eta"] = None
    job["speed"] = None if final else speed or None
    job["indeterminate"] = not bool(size) and not final


# --------------------------------------------------------------------------- #
#  Segmentli akış
# --------------------------------------------------------------------------- #
def _segmented(
    info: dict,
    part: Path,
    meta_path: Path,
    plan: list[dict],
    job: dict,
) -> None:
    size = int(info.get("size") or 0)
    headers = _headers(
        job.get("_referrer", ""),
        job.get("_cookies", ""),
        job.get("_user_agent", ""),
        job.get("_origin", ""),
    )
    lock = threading.Lock()
    stop = threading.Event()
    errors: list[BaseException] = []
    done = sum(int(segment.get("done") or 0) for segment in plan)
    state = {"done": done, "speed": 0.0}

    part.touch(exist_ok=True)

    def worker(segment: dict) -> None:
        position = int(segment["start"]) + int(segment.get("done") or 0)
        if position > int(segment["end"]):
            return
        session = requests.Session()
        failures = 0
        try:
            with open(part, "r+b", buffering=0) as handle:
                while position <= int(segment["end"]):
                    if stop.is_set() or job.get("cancel"):
                        return
                    request_headers = {
                        **headers,
                        "Range": f"bytes={position}-{int(segment['end'])}",
                    }
                    try:
                        response = session.get(
                            info["final_url"],
                            headers=request_headers,
                            stream=True,
                            timeout=TIMEOUT,
                        )
                    except requests.RequestException as exc:
                        failures += 1
                        if stop.is_set() or job.get("cancel"):
                            return
                        if failures >= MAX_RETRIES:
                            raise DownloadError(f"Bağlantı koptu: {exc}") from exc
                        time.sleep(0.7 * failures)
                        continue

                    with response:
                        if response.status_code == 200:
                            # Sunucu aralık isteğini yok saydı.
                            raise RangeUnsupported()
                        if response.status_code == 416:
                            return
                        if response.status_code in (429, 503):
                            failures += 1
                            if failures >= MAX_RETRIES:
                                raise DownloadError(
                                    f"Sunucu yoğun veya sınır koydu (HTTP {response.status_code})."
                                )
                            time.sleep(1.2 * (2 ** failures))
                            continue
                        if response.status_code != 206:
                            failures += 1
                            if failures >= MAX_RETRIES:
                                raise DownloadError(
                                    f"Sunucu HTTP {response.status_code} döndürdü."
                                )
                            time.sleep(0.7 * failures)
                            continue

                        chunk_size = THROTTLE_CHUNK if get_speed_limit_kbps() > 0 else CHUNK
                        for chunk in response.iter_content(chunk_size):
                            if stop.is_set() or job.get("cancel"):
                                return
                            if not chunk:
                                continue
                            limit = int(segment["end"]) + 1 - position
                            if len(chunk) > limit:
                                chunk = chunk[:limit]
                            handle.seek(position)
                            handle.write(chunk)
                            position += len(chunk)
                            with lock:
                                state["done"] += len(chunk)
                                segment["done"] = int(segment.get("done") or 0) + len(chunk)
                            _throttle(len(chunk), lambda: stop.is_set() or bool(job.get("cancel")))
                            if position > int(segment["end"]):
                                break
                        failures = 0
        except RangeUnsupported:
            errors.append(RangeUnsupported())
            stop.set()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
            stop.set()
        finally:
            session.close()

    threads = [
        threading.Thread(target=worker, args=(segment,), daemon=True, name="indirici-seg")
        for segment in plan
    ]
    for thread in threads:
        thread.start()

    last_done = done
    last_time = time.monotonic()
    last_save = 0.0
    try:
        while any(thread.is_alive() for thread in threads):
            time.sleep(0.35)
            if job.get("cancel"):
                stop.set()
            now = time.monotonic()
            with lock:
                current = state["done"]
                seg_pct = []
                for s in plan:
                    span = max(1, int(s["end"]) - int(s["start"]) + 1)
                    seg_pct.append(round(min(100.0, int(s.get("done") or 0) * 100.0 / span), 1))
                job["segments_pct"] = seg_pct
            if now - last_time >= 0.5:
                state["speed"] = _speed(last_done, current, now - last_time, state["speed"])
                _report(job, current, size, state["speed"])
                last_done, last_time = current, now
            if now - last_save >= 1.6:
                _write_meta(
                    meta_path,
                    {
                        "url": info["url"],
                        "final_url": info["final_url"],
                        "size": size,
                        "etag": info.get("etag", ""),
                        "last_modified": info.get("last_modified", ""),
                        "segments": [dict(segment) for segment in plan],
                        "single_done": 0,
                        "updated": time.time(),
                    },
                )
                last_save = now
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=2)

    if job.get("cancel"):
        # Kaldığı yerden devam edilebilsin diye parçayı ve bilgiyi koru.
        _write_meta(
            meta_path,
            {
                "url": info["url"],
                "final_url": info["final_url"],
                "size": size,
                "etag": info.get("etag", ""),
                "last_modified": info.get("last_modified", ""),
                "segments": [dict(segment) for segment in plan],
                "single_done": 0,
                "updated": time.time(),
            },
        )
        raise Cancelled("İptal edildi")

    for exc in errors:
        if isinstance(exc, RangeUnsupported):
            raise exc
    if errors:
        raise errors[0]

    with lock:
        total = state["done"]
    if size and total < size:
        raise DownloadError("Bağlantı kesildi; indirme tamamlanamadı.")
    job["segments_pct"] = [100.0 for _ in plan]
    _report(job, total, size, 0.0, final=True)


# --------------------------------------------------------------------------- #
#  Genel giriş
# --------------------------------------------------------------------------- #
def download_file(
    url: str,
    folder: Path,
    job: dict,
    filename: str = "",
    segments: int = 0,
    referrer: str = "",
    cookies: str = "",
    user_agent: str = "",
    origin: str = "",
) -> Path:
    """Dosyayı indirir ve son yolunu döndürür. İptalde ``Cancelled`` atar."""
    folder.mkdir(parents=True, exist_ok=True)
    job["_referrer"] = referrer
    job["_cookies"] = cookies
    job["_user_agent"] = user_agent
    job["_origin"] = origin
    try:
        info = probe(url, referrer=referrer, cookies=cookies, user_agent=user_agent, origin=origin)
        name = safe_filename(filename, fallback="dosya") if filename else info["filename"]
        target, part, meta_path, meta = _choose_target(
            folder,
            name,
            url,
            int(info.get("size") or 0),
            info.get("etag", ""),
            info.get("last_modified", ""),
        )
        job["filename"] = target.name
        job["title"] = target.name
        job["size"] = info.get("size") or None
        job["percent"] = 0.0
        job["status"] = "downloading"
        job["indeterminate"] = not bool(info.get("size"))

        count = int(segments or 0) or auto_segments(int(info.get("size") or 0))
        plan = _plan(int(info.get("size") or 0), count) if info.get("resumable") else None

        if plan:
            if meta and isinstance(meta.get("segments"), list) and _same_ranges(meta["segments"], plan):
                plan = meta["segments"]
            else:
                meta = None
            job["connections"] = len(plan)
            try:
                _segmented(info, part, meta_path, plan, job)
            except RangeUnsupported:
                part.unlink(missing_ok=True)
                meta_path.unlink(missing_ok=True)
                job["connections"] = 1
                _single_stream(info, part, meta_path, job)
        else:
            resume_from = 0
            if meta and int(meta.get("single_done") or 0) > 0:
                resume_from = int(meta["single_done"])
            job["connections"] = 1
            _single_stream(info, part, meta_path, job, resume_from)

        if job.get("cancel"):
            raise Cancelled("İptal edildi")
        if info.get("size") and part.stat().st_size != int(info["size"]):
            raise DownloadError("İndirilen dosya boyutu beklenenle uyuşmuyor.")
        final_path = _finalize(part, target)
        meta_path.unlink(missing_ok=True)
        job["filename"] = final_path.name
        job["title"] = final_path.name
        job["status"] = "done"
        final_size = int(info.get("size") or job.get("downloaded") or 0)
        _report(job, final_size, int(info.get("size") or 0), 0.0, final=True)
        return final_path
    except Cancelled:
        raise
    except Exception as exc:
        if job.get("cancel"):
            raise Cancelled("İptal edildi") from exc
        if isinstance(exc, DownloadError):
            raise
        raise DownloadError(str(exc) or "İndirme başarısız oldu.") from exc
    finally:
        job.pop("_referrer", None)
        job.pop("_cookies", None)
        job.pop("_user_agent", None)
        job.pop("_origin", None)


def _finalize(part: Path, target: Path) -> Path:
    if target.exists():
        stem, ext = os.path.splitext(target.name)
        for index in range(1, 1000):
            candidate = target.with_name(f"{stem} ({index}){ext}")
            if not candidate.exists():
                target = candidate
                break
    os.replace(part, target)
    return target
