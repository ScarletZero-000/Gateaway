#!/usr/bin/env python3
"""Music gateway module — dipakai gateway.py untuk route /play/*.
Jalur: reverse-engineered dari APK Auralys/Metrolist (WEB_REMIX Innertube).
Search & metadata: YouTube Music Innertube (tanpa login).
Audio: JerexD /api/downloader/ytmp3 (key di /opt/am-render/secrets/jerexd.key) -> cache lokal.
Lyrics: api-lyrics.simpmusic.org (SimpMusic provider, sama dgn app).
"""
import json, os, re, time, urllib.request, urllib.parse

MUSIC_CACHE_DIR = "/opt/am-render/music-cache"
os.makedirs(MUSIC_CACHE_DIR, exist_ok=True)
YTM_KEY = "AIzaSyC9XL3ZjWddXya6X74dJoCTL-WEYFDNX30"  # WEB_REMIX public (di dex: AIzaSy...NX30)
MAX_CACHE_MB = 2048

_SEARCH_CACHE = {}  # q -> (ts, results)
_TRACK_CACHE = {}   # vid -> dict
_SEARCH_TTL = 600
_TRACK_TTL = 1800

def _key():
    fp = "/opt/am-render/secrets/jerexd.key"
    if os.path.exists(fp):
        return open(fp).read().strip()
    return os.environ.get("JEREXD_KEY", "")

def _fetch(url, data=None, hdrs=None, timeout=30):
    h = {"User-Agent": "Mozilla/5.0 (X11; Linux) AppleWebKit/537.36 Chrome/126"}
    if hdrs:
        h.update(hdrs)
    req = urllib.request.Request(url, data=data, headers=h)
    return urllib.request.urlopen(req, timeout=timeout).read()

def ytm_search(q, limit=8):
    q = (q or "").strip()
    if not q:
        return []
    now = time.time()
    if q in _SEARCH_CACHE and now - _SEARCH_CACHE[q][0] < _SEARCH_TTL:
        return _SEARCH_CACHE[q][1]
    body = json.dumps({
        "context": {"client": {"clientName": "WEB_REMIX", "clientVersion": "1.20240101.01.00", "hl": "id"}},
        "query": q,
    }).encode()
    d = json.loads(_fetch(f"https://music.youtube.com/youtubei/v1/search?key={YTM_KEY}&prettyPrint=false",
                          body, {"Content-Type": "application/json"}))
    out = []

    def _txt(flex):
        try:
            return flex["musicResponsiveListItemFlexColumnRenderer"]["text"]["runs"][0]["text"]
        except Exception:
            return ""

    def walk(o):
        if isinstance(o, dict):
            if "musicResponsiveListItemRenderer" in o:
                r = o["musicResponsiveListItemRenderer"]
                cols = r.get("flexColumns", [])
                vid = None
                try:
                    vid = cols[0]["musicResponsiveListItemFlexColumnRenderer"]["text"]["runs"][0][
                        "navigationEndpoint"]["watchEndpoint"]["videoId"]
                except Exception:
                    try:
                        vid = r["playlistItemRenderer"]["videoId"]
                    except Exception:
                        vid = None
                if vid:
                    out.append({"id": vid, "title": _txt(cols[0]) if cols else "",
                                "artist": _txt(cols[1]) if len(cols) > 1 else "",
                                "sub": _txt(cols[2]) if len(cols) > 2 else ""})
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(d.get("contents", {}))
    seen, res = set(), []
    for x in out:
        if x["id"] not in seen:
            seen.add(x["id"])
            res.append(x)
    res = res[:limit]
    _SEARCH_CACHE[q] = (now, res)
    return res

def _ytmp3(vid):
    k = _key()
    if not k:
        raise RuntimeError("jerexd key tidak tersedia")
    u = f"https://api.jerexd.my.id/api/downloader/ytmp3?apikey={k}&url=" + urllib.parse.quote(
        f"https://music.youtube.com/watch?v={vid}")
    d = json.loads(_fetch(u, timeout=45))
    if not d.get("status"):
        raise RuntimeError(d.get("error", "ytmp3 gagal"))
    return d["result"]

def _ensure_audio(vid):
    fp = f"{MUSIC_CACHE_DIR}/{vid}.mp3"
    if os.path.exists(fp) and os.path.getsize(fp) > 50_000:
        return fp
    res = _ytmp3(vid)
    url = res.get("downloadUrl") or res.get("download_url") or res.get("download")
    if not url:
        raise RuntimeError("tidak ada downloadUrl")
    b = _fetch(url, timeout=90)
    tmp = fp + ".part"
    open(tmp, "wb").write(b)
    os.replace(tmp, fp)
    _maybe_cleanup()
    return fp

def _maybe_cleanup():
    try:
        files = [(os.path.getmtime(f"{MUSIC_CACHE_DIR}/{f}"), f)
                 for f in os.listdir(MUSIC_CACHE_DIR) if f.endswith(".mp3")]
        total = sum(os.path.getsize(f"{MUSIC_CACHE_DIR}/{f}") for _, f in files)
        if total <= MAX_CACHE_MB * 1024 * 1024:
            return
        files.sort()
        for _, f in files:
            if total <= MAX_CACHE_MB * 1024 * 1024:
                break
            os.remove(f"{MUSIC_CACHE_DIR}/{f}")
            total -= os.path.getsize(f"{MUSIC_CACHE_DIR}/{f}")
    except Exception:
        pass

def track(vid):
    vid = re.sub(r"[^A-Za-z0-9_-]", "", vid or "")[:11]
    now = time.time()
    c = _TRACK_CACHE.get(vid)
    if c and now - c["_ts"] < _TRACK_TTL and os.path.exists(f"{MUSIC_CACHE_DIR}/{vid}.mp3"):
        return c
    res = _ytmp3(vid)
    # duration & channel via innertube next/player ringan (skip; ambil dari title saja)
    fp = _ensure_audio(vid)
    info = {
        "_ts": now,
        "id": vid,
        "title": res.get("title") or vid,
        "thumb": (res.get("thumbnail") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"),
        "audio_url": f"https://render.scarlettganteng.web.id/play/audio/{vid}.mp3",
        "bytes": os.path.getsize(fp),
        "ready": True,
    }
    _TRACK_CACHE[vid] = info
    return info

def lyrics(vid):
    vid = re.sub(r"[^A-Za-z0-9_-]", "", vid or "")[:11]
    try:
        d = json.loads(_fetch(f"https://api-lyrics.simpmusic.org/v1/tracks/{vid}", timeout=20))
        data = d.get("data") or d
        # bentuk: {data:{lyrics:[{text,...}]}} variasi; cari text
        txts = []
        def dig(o):
            if isinstance(o, dict):
                if "text" in o and isinstance(o["text"], str) and len(o["text"]) > 3:
                    txts.append(o["text"])
                for v in o.values():
                    dig(v)
            elif isinstance(o, list):
                for v in o:
                    dig(v)
        dig(data)
        if txts:
            return "\n".join(txts[:200])
        return None
    except Exception:
        return None

def handle(h, path):
    """h = BaseHTTPRequestHandler; return True kalau path /play/* ditangani."""
    try:
        parts = path.split("?")[0].strip("/").split("/")  # ['play', ...]
        if parts[0] != "play":
            return False
        qs = urllib.parse.parse_qs(path.split("?")[1]) if "?" in path else {}
        if parts[1] == "search":
            q = qs.get("q", [""])[0]
            res = ytm_search(q)
            h._send(200, {"status": True, "count": len(res), "results": res})
            return True
        if parts[1] == "track" and len(parts) > 2:
            info = track(parts[2].replace(".mp3", ""))
            h._send(200, {"status": True, **{k: v for k, v in info.items() if not k.startswith("_")}})
            return True
        if parts[1] == "audio" and len(parts) > 2:
            vid = parts[2].replace(".mp3", "")
            fp = _ensure_audio(vid)
            b = open(fp, "rb").read()
            h.send_response(200)
            h.send_header("Content-Type", "audio/mpeg")
            h.send_header("Content-Length", str(len(b)))
            h.send_header("Content-Disposition", f'inline; filename="{vid}.mp3"')
            h.end_headers()
            h.wfile.write(b)
            return True
        if parts[1] == "lyrics" and len(parts) > 2:
            vid = parts[2]
            t = lyrics(vid)
            if t:
                h._send(200, {"status": True, "lyrics": t[:4000]})
            else:
                h._send(404, {"status": False, "error": "lyrics tidak ditemukan"})
            return True
        h._send(404, {"status": False, "error": "endpoint /play tidak dikenal"})
        return True
    except Exception as e:
        try:
            h._send(502, {"status": False, "error": str(e)[:300]})
        except Exception:
            pass
        return True
