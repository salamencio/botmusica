"""Seleccion de fuentes publicas completas y codificacion para musica."""
import logging
import re
import time
import unicodedata
from urllib.parse import urlparse

OPUS_BITRATE = 192
OPUS_OPTIONS = "-application audio -vbr on -compression_level 7 -frame_duration 20"
VERSIONS = {
    "remix", "cover", "karaoke", "instrumental", "live", "slowed",
    "sped", "nightcore", "flip", "bootleg", "8d", "reverb", "acoustic",
}
STOP_WORDS = {"the", "a", "and", "official", "audio", "video", "lyrics", "hd", "hq", "music"}


def words(value):
    value = unicodedata.normalize("NFKD", str(value)).casefold()
    return set(re.findall(r"[a-z0-9]+", "".join(c for c in value if not unicodedata.combining(c))))


def is_preview(info):
    descriptions = " ".join(str(info.get(key) or "") for key in ("format_id", "format_note", "format"))
    url = str(info.get("url") or "")
    return bool(info.get("is_preview") or info.get("snipped") or
                re.search(r"\bpreview\b|\bsnippet\b", descriptions, re.I) or
                "preview" in str(info.get("format_id", "")).casefold() or
                "/preview/" in url or re.search(r"/(?:preview|playlist)/0/30/", url))


def usable(info):
    if not info or info.get("has_drm") or is_preview(info):
        return False
    if info.get("availability") in {"private", "premium_only", "subscriber_only", "needs_auth"}:
        return False
    if info.get("policy") in {"BLOCK", "SNIP"} or info.get("access") in {"blocked", "preview"}:
        return False
    return True


def audio_formats(context):
    """yt-dlp supplies formats ordered worst to best; exclude preview formats before choosing."""
    available = [
        f for f in context.get("formats", [])
        if usable(f) and f.get("acodec") not in (None, "none")
        and urlparse(f.get("url") or "").scheme in {"http", "https"}
    ]
    audio_only = [f for f in available if f.get("vcodec") == "none"]
    choices = audio_only or available
    if choices:
        yield choices[-1]


def candidate_score(item, query):
    wanted = words(query) - STOP_WORDS
    title = words(item.get("title", ""))
    metadata = title | words(item.get("uploader", "")) | words(item.get("artist", "")) | words(item.get("channel", ""))
    coverage = len(wanted & metadata) / max(1, len(wanted))
    unwanted_versions = (title & VERSIONS) - words(query)
    score = 100 * coverage - 80 * len(unwanted_versions)
    if "official" in title or item.get("channel_is_verified"):
        score += 5
    return score


def opus_options(level):
    return f"-map 0:a:0 -vn -af volume={level:.3f} {OPUS_OPTIONS}"


def resolve(query, factory=None):
    if factory is None:
        import yt_dlp
        factory = yt_dlp.YoutubeDL
    options = {
        "format": audio_formats, "quiet": True, "no_warnings": True,
        "noplaylist": True, "socket_timeout": 5, "extractor_retries": 0,
        "retries": 0, "ignoreerrors": True, "lazy_playlist": True,
    }
    direct = query.startswith(("http://", "https://"))
    if direct:
        host = urlparse(query).hostname or ""
        if host == "soundcloud.com" or host.endswith(".soundcloud.com"):
            targets = (("SoundCloud", query),)
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
            targets = (("YouTube", query),)
        else:
            raise ValueError("Solo se admiten enlaces publicos de SoundCloud o YouTube.")
    else:
        targets = (("YouTube", "ytsearch5:" + query + " official audio"),
                   ("SoundCloud", "scsearch5:" + query))
    started = time.monotonic()
    for provider, target in targets:
        try:
            if direct:
                candidates = [target]
            else:
                # Read only lightweight search entries, then resolve at most two good matches.
                with factory({**options, "extract_flat": "in_playlist"}) as ydl:
                    result = ydl.extract_info(target, download=False)
                    entries = list((result or {}).get("entries", []))
                entries = [item for item in entries if usable(item) and candidate_score(item, query) >= 45]
                entries.sort(key=lambda item: candidate_score(item, query), reverse=True)
                candidates = [
                    item.get("webpage_url") or item.get("url")
                    for item in entries[:2]
                ]
            for candidate in candidates:
                if not candidate or urlparse(candidate).scheme not in {"http", "https"}:
                    continue
                try:
                    with factory(options) as ydl:
                        item = ydl.extract_info(candidate, download=False)
                    if not usable(item) or not item.get("url"):
                        continue
                    if not direct and candidate_score(item, query) < 45:
                        continue
                    if urlparse(item["url"]).scheme not in {"http", "https"}:
                        continue
                    logging.info(
                        "Audio source selected: %s; title=%s; duration=%s; codec=%s; abr=%s; format=%s; search=%.2fs",
                        provider, item.get("title", query), item.get("duration"),
                        item.get("acodec"), item.get("abr"), item.get("format_id"),
                        time.monotonic() - started,
                    )
                    return item["url"], item.get("title") or query
                except Exception as exc:
                    logging.warning("Audio candidate unavailable: %s (%s)", provider, type(exc).__name__)
        except Exception as exc:
            logging.warning("Audio source unavailable: %s (%s)", provider, type(exc).__name__)
    raise ValueError("No se encontro una version completa y accesible de esa cancion. Prueba su enlace publico de YouTube o SoundCloud.")
