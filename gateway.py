#!/usr/bin/env python3
"""AM Auto-Render Gateway
Terima preset AM (share link / xml), distribusikan ke node render:
  node1 VPS utama (local), node2 InstaBox, node3 Modal CPU.
Aturan: node penuh (slot habis) -> pindah ke node lain; SEMUA penuh -> TOLAK.
API:  POST /render {"url": ..., "fps": 30, "height": 480}  -> {"job":"...","node":...}
      GET  /status  -> node list + slot
      GET  /job/<id>
"""
import json, os, subprocess, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AUDIO_DIR = "/opt/am-render/audio"
import music_gw
MEDIA_DIR = "/opt/am-render/media"
RESULTS = "/opt/am-render/results"
os.makedirs(RESULTS, exist_ok=True)
JOBS = {}  # id -> dict

NODES = [  # urutan prioritas: terkuat dulu (4-core) → vps → serverless
    # instabox diturunkan: upstream API XML-nya error "Link share tidak valid" (13 Des)
    {"name": "vps-local",  "slots": 1},
    {"name": "instabox",   "slots": 1},
    # modal-cpu di-pause: belum support start_ms (shard) & perlu wiring volume download
    # {"name": "modal-cpu",  "slots": 1},
]
WORKER_TOKEN = open("/opt/am-render/worker.token").read().strip() if os.path.exists("/opt/am-render/worker.token") else ""
WORKER_QUEUE = []   # job spec menunggu diklaim worker remote
WORKER_LASTSEEN = {}  # name -> ts
WORKER_RAMMAP = {}    # name -> RAM MB (dari header X-Worker-Ram; 0 = belum lapor)
WORKER_VERMAP = {}
WORKER_COREMAP = {}  # name -> cores (routing job berat)
LOCK = threading.Lock()
REQLOG = "/opt/am-render/requests.log"

JOBS_FILE = "/opt/am-render/jobs.json"

def _save_jobs():
    try:
        with LOCK:
            snap = json.dumps(JOBS)
        open(JOBS_FILE + ".tmp", "w").write(snap)
        os.replace(JOBS_FILE + ".tmp", JOBS_FILE)
    except Exception:
        pass

def _load_jobs():
    try:
        d = json.load(open(JOBS_FILE))
        JOBS.update(d)
        # job running/dispatched saat restart → tandain interrupted (worker lama bisa upload hasilnya)
        for jid, j in JOBS.items():
            if j.get("status") in ("running", "dispatched"):
                j["status"] = "interrupted"
    except Exception:
        pass

def _jobs_autosave():
    while True:
        time.sleep(10)
        _save_jobs()


OMDOWN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
OMDOWN_ACTION = "70f0fee9834a4cc82a74032ed2a05ffefcfb6fbddd"


def _omdown_tiktok(short_url):
    """Scrape omdown.site → (audio_url_path, jarfile) atau None."""
    import tempfile, json as _json, re as _re
    jar = tempfile.NamedTemporaryFile(prefix="om_", suffix=".jar", delete=False)
    jar.close()
    try:
        # step 0: GET halaman dulu (cookie session — WAJIB ala browser)
        subprocess.run(["curl", "-4", "-s", "-c", jar.name, "-b", jar.name,
            "https://www.omdown.site/id", "-H", f"User-Agent: {OMDOWN_UA}",
            "-o", "/dev/null", "-m", "30"], capture_output=True, timeout=35)
        subprocess.run(["curl", "-4", "-s", "-c", jar.name, "-b", jar.name,
            "-X", "POST", "https://www.omdown.site/id",
            "-H", "Accept: text/x-component", "-H", "Content-Type: text/plain;charset=UTF-8",
            "-H", f"User-Agent: {OMDOWN_UA}",
            "-H", "Origin: https://www.omdown.site", "-H", "Referer: https://www.omdown.site/id",
            "-H", f"next-action: {OMDOWN_ACTION}",
            "--data-raw", _json.dumps([short_url, "TikTok", "id"]),
            "-o", "/tmp/omdown-res.txt", "-m", "60"],
            capture_output=True, timeout=70)
        raw = open("/tmp/omdown-res.txt", errors="replace").read()
        i = raw.find('1:{"success"')
        if i == -1:
            return None
        chunks = []
        for m in _re.finditer(r"T([0-9a-f]{2,5}),", raw):
            ln = int(m.group(1), 16)
            d = raw[m.end():m.end() + ln]
            if d.startswith("/api/media/stream"):
                chunks.append(d)
        obj, _ = _json.JSONDecoder().raw_decode(raw[i + 2:])
        for f in obj["data"]["formats"]:
            if f["id"] != "audio_video":
                continue
            du = f["downloadUrl"]
            if du.startswith("/api/media/stream"):
                return du, jar.name  # inline
            if du.startswith("$"):
                idx = int(du[1:], 16) - 0x11
                if 0 <= idx < len(chunks):
                    return chunks[idx], jar.name
        return None
    except Exception:
        try: os.remove(jar.name)
        except Exception: pass
        return None


def fetch_tiktok_audio(url, dest):
    """Download video TikTok → ekstrak mp3. Return path atau None.
    Utama: scraper omdown.site (cookie om_sec wajib, IPv4).
    Fallback: yt-dlp.
    Catatan: VPS punya 2 IP egress flapping → token omdown ke-lock ke IP
    POST; kalau GET beda IP → 403 → retry (POST+GET baru)."""
    import re as _re
    u = _re.search(r'https?://[^\s"\']+', url)
    if not u: return None
    src = u.group(0)
    mp3 = f"{AUDIO_DIR}/{dest}.mp3"
    # 1) omdown scraper (media stream langsung mp3 192k) + retry anti IP-flap
    for attempt in range(6):
        got = _omdown_tiktok(src)
        if not got:
            time.sleep(2)
            continue
        path, jar = got
        try:
            subprocess.run(["curl", "-4", "-s", "-b", jar,
                "-H", f"User-Agent: {OMDOWN_UA}",
                "-H", "Referer: https://www.omdown.site/id",
                "-o", mp3, "-m", "180",
                f"https://www.omdown.site{path}"],
                capture_output=True, timeout=190)
            if os.path.exists(mp3) and os.path.getsize(mp3) > 10000 \
               and open(mp3, "rb").read(3) not in (b"Acc", b"<!D"):
                _log_req(f"AUDIO-SCRAPER omdown ok {dest} {os.path.getsize(mp3)}b attempt={attempt}")
                return mp3
        except Exception:
            pass
        finally:
            try: os.remove(jar)
            except Exception: pass
        _log_req(f"AUDIO-SCRAPER omdown retry {dest} attempt={attempt} (ip-flap/403)")
        time.sleep(2)
    # 2) fallback yt-dlp (kebanyakan IP datacenter diblokir)
    try:
        subprocess.run(["bash", "-c",
            f"/home/agentuser/.local/bin/yt-dlp -f 'bv*[height<=720]/b' -o '/tmp/tt_{dest}.mp4' --no-playlist -q '{src}'"],
            capture_output=True, text=True, timeout=120)
        import glob as _g
        vids = _g.glob(f"/tmp/tt_{dest}*.mp4")
        if not vids: return None
        mp3 = f"{AUDIO_DIR}/{dest}.mp3"
        subprocess.run(["ffmpeg", "-y", "-i", vids[0], "-vn", "-c:a", "libmp3lame", "-b:a", "128k", mp3],
                       capture_output=True, text=True, timeout=120)
        for v in vids:
            try: os.remove(v)
            except Exception: pass
        return mp3 if os.path.exists(mp3) and os.path.getsize(mp3) > 1000 else None
    except Exception:
        return None

def _log_req(line):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(REQLOG, "a") as f:
        f.write(f"[{ts}] {line}\n")


NODE_VPS = ["bash", "-c",
    'cd /opt/am-render && PATH=/home/agentuser/.hermes-prewarm-0230.Xhl3uR/home/.hermes/tools/node-26.12.1-linux-x64/bin:$PATH '
    'npx am-render "{url}" --fps {fps} --resolution {res} {dur} --log-file {logf} --overwrite -o {out}']
NODE_INSTABOX = ["bash", "-c",
    'ssh -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/tmp/ib_kh -p 2222 '
    'ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh '
    '"cd /data/am-render && npx am-render \'{url}\' --fps {fps} --resolution {res} {dur} --log-file /data/gw_{id}.ndjson --overwrite -o /data/gw_{id}.mp4" && '
    'scp -P 2222 -o UserKnownHostsFile=/tmp/ib_kh '
    'ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh:/data/gw_{id}.mp4 {out}']
NODE_MODAL = ["bash", "-c",
    'cd /opt/am-render && ~/.local/bin/modal run am_modal.py::main --url "{url}" '
    '--height {h} --duration-ms {durms} 2>&1 | tail -2']

def _wait_worker_job(jid):
    """Worker pool: tunggu worker selesai (status di-update di do_POST /work/done)."""
    deadline = time.time() + 7200
    while time.time() < deadline:
        time.sleep(5)
        with LOCK:
            st = JOBS.get(jid, {}).get("status")
        if st in ("done", "failed"):
            return
    with LOCK:
        JOBS[jid].update(status="failed", err="worker pool timeout (2 jam)")

def probe_duration(url):
    """Durasi PASTI dari totalTime di project-xml (Zervida API). 0 = full render."""
    import re as _re
    try:
        r = subprocess.run(["curl", "-s", "-m", "40", "-A", "Mozilla/5.0", "--data-urlencode",
            f"url={url}", "-G", "https://am.zervida.my.id/api/project-xml"],
            capture_output=True, text=True, timeout=60)
        try:
            d = json.loads(r.stdout)
        except Exception:
            _log_req(f"PROBE-FAIL non-json: {(r.stdout or '')[:100]}")
            return 0
        if d.get("error"):
            _log_req(f"PROBE-FAIL zervida: {str(d.get('error'))[:120]}")
            return 0
        xml = d.get("xml", "")
        m = _re.search(r'totalTime="(\d+)"', xml)
        if not m:
            _log_req(f"PROBE-FAIL no-totalTime len={len(xml)}")
            return 0
        return int(m.group(1))
    except Exception as e:
        _log_req(f"PROBE-FAIL {type(e).__name__}: {str(e)[:100]}")
        return 0

def _ensure_target_res(path, tgt, tgt_fps=None):
    """Normalisasi MP4 final ke resolusi yang diminta user.
    Semantik `resolution` = sisi PENDEK: portrait 9:16 + 720 → 720x1280,
    landscape 16:9 + 720 → 1280x720. Re-encode hanya jika dims/fps meleset."""
    if not tgt or not os.path.exists(path):
        return path
    tgt = int(tgt)
    try:
        raw = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=width,height,r_frame_rate",
                              "-of", "csv=s=,:p=0", path], capture_output=True, text=True,
                             timeout=60).stdout.strip().splitlines()[0]
        w_s, h_s, fps_s = raw.split(",")[:3]
        cur_w, cur_h = int(w_s), int(h_s)
        num, den = (fps_s.split("/") + ["1"])[:2]
        cur_fps = float(num) / float(den or 1)
    except Exception:
        return path
    aspect = cur_w / cur_h
    if aspect < 1:   # portrait: tgt = lebar
        tw, th = tgt, int(round(tgt / aspect / 2)) * 2
    else:            # landscape: tgt = tinggi
        tw, th = int(round(tgt * aspect / 2)) * 2, tgt
    need_scale = (cur_w, cur_h) != (tw, th)
    need_fps = tgt_fps and abs(cur_fps - tgt_fps) > 0.5
    if not need_scale and not need_fps:
        return path
    vf = f"scale={tw}:{th}:flags=lanczos,setsar=1" if need_scale else "null"
    tmpf = path + ".fix.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-i", path, "-vf", vf, "-r", str(tgt_fps or cur_fps),
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                        "-c:a", "copy", tmpf], capture_output=True, text=True, timeout=900)
    if os.path.exists(tmpf) and os.path.getsize(tmpf) > 1000:
        os.replace(tmpf, path)
        _log_req(f"RES-FIX {os.path.basename(path)}: {cur_w}x{cur_h}@{cur_fps} -> {tw}x{th}@{tgt_fps or cur_fps}")
    else:
        open(f"/tmp/resfix_fail_{os.getpid()}.log", "w").write(r.stderr or "")
    return path

def _shard_assemble(pid, parts, specs=None):
    """Gabung semua part -> MP4 final, lalu tandai done."""
    out = f"{RESULTS}/{pid}.mp4"
    fps_v = int((specs or {}).get(parts[0], {}).get("fps_out") or (specs or {}).get(parts[0], {}).get("fps", 30))
    # fallback: part yang dirender worker v1 tersimpan sebagai <partid>.mp4
    for i in parts:
        pth = f"{RESULTS}/part_{pid}_{i}.mp4"
        if not os.path.exists(pth) and os.path.exists(f"{RESULTS}/{i}.mp4"):
            try: os.rename(f"{RESULTS}/{i}.mp4", pth)
            except Exception: pass
    lst = "/tmp/shard_" + pid + ".txt"
    with open(lst, "w") as f:
        for i in parts:
            f.write(f"file '{RESULTS}/part_{pid}_{i}.mp4'\n")
    r = None
    for attempt in range(4):
        missing = [i for i in parts if not (os.path.exists(f"{RESULTS}/part_{pid}_{i}.mp4") and os.path.getsize(f"{RESULTS}/part_{pid}_{i}.mp4") > 1000)]
        if not missing:
            break
        time.sleep(8)
    # hitung dimensi induk utk scale seragam
    dim0raw = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                           "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0",
                           f"{RESULTS}/part_{pid}_{parts[0]}.mp4"], capture_output=True, text=True).stdout.strip()
    _w, _h = dim0raw.split("x")
    dim0, dim1 = _w, _h
    # fps RENDER part (bukan fps_out) — dasar trim exact
    fps_r = int((specs or {}).get(parts[0], {}).get("fps", 30) or 30)
    has_audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0",
                                "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                                f"{RESULTS}/part_{pid}_{parts[0]}.mp4"],
                               capture_output=True, text=True).stdout.strip() == "audio"
    use_audio = has_audio  # semua part satu keluarga spec; audio trim per part di filter
    # EXACT-FRAME CONCAT: trim tiap part ke jumlah frame target (dari duration_ms spec)
    # supaya sambungan antar part bebas drift/overlap (akar judder).
    inputs, fc = [], ""
    d_ms_list = []
    for k, jid in enumerate(parts):
        inputs += ["-i", f"{RESULTS}/part_{pid}_{jid}.mp4"]
        d_ms = int((specs or {}).get(jid, {}).get("duration_ms") or 0)
        d_ms_list.append(d_ms)
        chain = (f"[{k}:v]fps={fps_r},scale={dim0}x{dim1}:force_original_aspect_ratio=decrease,"
                 f"pad={dim0}:{dim1}:(ow-iw)/2:(oh-ih)/2,setsar=1")
        if d_ms > 0:
            chain += f",trim=end_frame={max(1, int(round(d_ms * fps_r / 1000.0)))}"
        fc += chain + f"[v{k}];"
        if use_audio:
            fc += f"[{k}:a]atrim=end={d_ms_list[k]/1000.0:.3f},asetpts=N/SR/TB[a{k}];"
    # pad concat HARUS interleaved per segmen: [v0][a0][v1][a1]... (bukan semua video dulu)
    segrefs = []
    for k in range(len(parts)):
        segrefs.append(f"[v{k}]")
        if use_audio:
            segrefs.append(f"[a{k}]")
    fc += "".join(segrefs) + f"concat=n={len(parts)}:v=1:a={1 if use_audio else 0}[vout]"
    if use_audio:
        fc += "[aout]"
    cmd = ["ffmpeg", "-y"] + inputs + ["-filter_complex", fc, "-map", "[vout]"]
    if use_audio: cmd += ["-map", "[aout]"]
    cmd += ["-r", str(fps_v), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-c:a", "aac", "-b:a", "128k", out]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    # retry concat 3x kalau gagal (race part baru selesai / upload lambat)
    for _rc in range(3):
        if os.path.exists(out) and os.path.getsize(out) > 1000:
            break
        time.sleep(8)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        open(f"/tmp/concatfail_{pid}.log", "w").write(r.stderr or "")
    with LOCK:
        ok = os.path.exists(out) and os.path.getsize(out) > 1000
        JOBS[pid].update(status="done" if ok else "failed",
                         secs=None, file=out if ok else None,
                         err=None if ok else "shard concat gagal: " + r.stderr[-200:])
    if ok:
        spec0 = (specs or {}).get(parts[0], {})
        fps_out = int(spec0.get("fps_out") or spec0.get("fps", 30) or 30)
        _ensure_target_res(out, int(spec0.get("res_user") or spec0.get("resolution") or 0), fps_out)
    if ok:
        for i in parts:
            try: os.remove(f"{RESULTS}/part_{pid}_{i}.mp4")
            except Exception: pass
        try: os.remove(lst)
        except Exception: pass
    _log_req(f"SHARD-DONE {pid} parts={len(parts)} ok={ok}")

def _watch_progress(job_id, logf, node):
    """Parse ndjson: update progress/frame tiap 2 dtk selama job running."""
    last_n = 0
    while True:
        time.sleep(2)
        with LOCK:
            if JOBS.get(job_id, {}).get("status") not in ("running", "queued"):
                return
        try:
            with open(logf) as f:
                lines = f.readlines()
        except Exception:
            continue
        if len(lines) <= last_n:
            continue
        last_n = len(lines)
        cur = tot = None
        for line in lines[-15:]:
            try: d = json.loads(line)
            except Exception: continue
            if d.get("event") == "frame":
                cur = d.get("frame", 0) + 1
            if d.get("event") == "start":
                pass
            if "Rendering" in str(d.get("message", "")):
                pass
        # total frame: dari pesan engine "Rendering N frames"
        for line in lines:
            try: d = json.loads(line)
            except Exception: continue
            msg = str(d.get("message", ""))
            if "Rendering" in msg and "frames" in msg:
                try: tot = int(msg.split("Rendering ")[1].split(" frames")[0])
                except Exception: pass
        with LOCK:
            if cur is not None and tot and tot > 0:
                JOBS[job_id]["progress"] = min(99, int(cur / tot * 100))
                JOBS[job_id]["frame"] = {"cur": cur, "total": tot}

def _watch_shard(pid, parts, specs=None):
    specs = specs or {}
    retries = {}  # part_id → jumlah retry
    deadline = time.time() + 7200
    while time.time() < deadline:
        time.sleep(5)
        with LOCK:
            sts = [JOBS.get(p, {}).get("status") for p in parts]
        if all(st == "done" for st in sts):
            return _shard_assemble(pid, parts, specs)
        # RESCUE: part gagal/macet → re-queue 1x (pindah ke worker pool/node lain)
        for idx, p_ in enumerate(parts):
            with LOCK:
                jj = JOBS.get(p_, {})
                st = jj.get("status")
                need_rescue = (
                    (st == "failed") or
                    (st == "dispatched" and time.time() - jj.get("dispatched", 0) > 900)
                ) and retries.get(p_, 0) < 3 and st != "running"
            if need_rescue:
                retries[p_] = retries.get(p_, 0) + 1
                spec = dict(specs.get(p_) or {})
                if spec:
                    spec["id"] = spec["job"] = p_  # id sama → status part di-update balik
                    spec.pop("save_as", None)
                    # eskalasi: attempt 2+ cuma worker RAM >= 2GB (part berat OOM di box kecil)
                    if retries[p_] >= 2:
                        spec["min_ram"] = 2000
                    with LOCK:
                        WORKER_QUEUE.append(spec)
                        JOBS[p_].update(status="dispatched", node="worker:rescue", dispatched=time.time())
                    _log_req(f"RESCUE re-queue part {p_} (attempt {retries[p_]})")
                else:
                    with LOCK: JOBS[pid].update(status="failed", err="part gagal tanpa spec: " + str(sts))
                    return
        settled = all(st in ("done", "failed") for st in sts)
        if settled and any(st == "failed" for st in sts):
            with LOCK: JOBS[pid].update(status="failed", err="part gagal setelah rescue: " + str(sts))
            return
    with LOCK: JOBS[pid].update(status="failed", err="shard timeout")

def node_active(name):
    if name == "instabox":
        try:
            k = open(os.path.expanduser("~/.hermes/secrets/instabox.apikey")).read().strip()
            MID = "m_agrevxav62xssl66zmn4el4w74"
            hdr = ["-H", f"Authorization: Bearer {k}"]
            st = subprocess.run(["curl", "-s", f"https://api.instabox.sh/v1/machines/{MID}"] + hdr,
                                capture_output=True, text=True, timeout=15)
            d = json.loads(st.stdout)
            if d.get("state") == "running":
                return True
            # auto-wake: POST start dengan Idempotency-Key, tunggu sampai running (maks ~60 dtk)
            idem = uuid.uuid4().hex
            subprocess.run(["curl", "-s", "-X", "POST", f"https://api.instabox.sh/v1/machines/{MID}/start",
                            "-H", f"Idempotency-Key: {idem}"] + hdr, capture_output=True, text=True, timeout=15)
            for _ in range(12):
                time.sleep(5)
                st = subprocess.run(["curl", "-s", f"https://api.instabox.sh/v1/machines/{MID}"] + hdr,
                                    capture_output=True, text=True, timeout=15)
                if json.loads(st.stdout).get("state") == "running":
                    print(f"[gateway] instabox woke up", flush=True)
                    return True
            print(f"[gateway] instabox wake FAILED", flush=True)
            return False
        except Exception as e:
            print(f"[gateway] instabox check err: {e}", flush=True)
            return False
    return True

def render_job(job_id, node, p):
    out = p.get("out") or f"{RESULTS}/{job_id}.mp4"
    if node is None:
        # shard part: ambil node inti kosong ATOMIS (increment busy di dalam lock)
        n = None
        with LOCK:
            for cand in NODES:
                if cand["busy"] < cand["slots"] and node_active(cand["name"]):
                    n = cand; break
            if n is not None:
                n["busy"] += 1
        if n is None and WORKER_TOKEN:
            with LOCK:
                JOBS[job_id].update(node="worker-pool")
                spec_full = dict(p)
                spec_full.update({"id": job_id, "job": job_id, "save_as": out,
                                  "start_ms": int(p.get("start_ms", 0))})
                WORKER_QUEUE.append(spec_full)
            return
        node = n["name"]
    durms = int(p.get("duration_ms", 0))
    res = int(p["resolution"]) if p.get("resolution") else 0
    if p.get("media"):
        # jalur swap media: render-media.mjs (foto diganti slot-by-slot)
        resval = int(p.get("resolution") or p.get("height") or 480)
        fps_v = int(p.get("fps", 30))
        st_v = int(p.get("start_ms", 0)); du_v = int(p.get("duration_ms", 0))
        logf = f"/tmp/gw_{job_id}.ndjson"
        PREW = "/home/agentuser/.hermes-prewarm-0230.Xhl3uR/home/.hermes/tools/node-26.12.1-linux-x64/bin"
        swaps = []
        for m_ in p["media"]:
            mid = m_.get("media_id")
            mf = f"{MEDIA_DIR}/{mid}"
            if not os.path.exists(mf):
                raise RuntimeError(f"media {mid} hilang")
            swaps.append({"slot": m_.get("slot"), "file": mf})
        mj = f"/tmp/media_{job_id}.json"
        json.dump(swaps, open(mj, "w"))
        af = p.get("_audio_file") or p.get("audio_id") and f"{AUDIO_DIR}/{p['audio_id']}.mp3" or "-"
        if node == "vps-local":
            cmd_str = (f'cd /opt/am-render && PATH={PREW}:$PATH node render-media.mjs '
                       f"'{p['url']}' '{mj}' '{af}' '{out}' {resval} {fps_v} {st_v or '-'} {du_v or '-'} {logf}")
        else:  # instabox: scp media+script → render remote → scp balik
            scps = " ".join(f'"{s["file"]}"' for s in swaps)
            cmd_str = (f'scp -P 2222 -o UserKnownHostsFile=/tmp/ib_kh "{mj}" render-media.mjs {scps} '
                       f'ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh:/data/ && '
                       f'ssh -p 2222 -o UserKnownHostsFile=/tmp/ib_kh '
                       f'ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh '
                       f'"cd /data/am-render && node /data/render-media.mjs \'{p["url"]}\' /data/media_{job_id}.json '
                       f'/data/gw_{job_id}.mp4 {resval} {fps_v} {st_v} {du_v} /data/gw_{job_id}.ndjson" && '
                       f'scp -P 2222 -o UserKnownHostsFile=/tmp/ib_kh '
                       f'ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh:/data/gw_{job_id}.mp4 {out}')
        open("/tmp/lastcmd.txt", "w").write(cmd_str)
        print(f"[gateway] CMD(media) {node} job={job_id}", flush=True)
        t0 = time.time()
        with LOCK: JOBS[job_id].update(status="running", node=node)
        threading.Thread(target=_watch_progress, args=(job_id, logf, node), daemon=True).start()
        try:
            r = subprocess.run(["bash", "-c", cmd_str], capture_output=True, text=True, timeout=3600)
            ok = os.path.exists(out) and os.path.getsize(out) > 1000
            status = "done" if ok else "failed"
            err = (r.stdout + r.stderr)[-800:] if not ok else None
        except Exception as e:
            status, err, ok = "failed", f"{type(e).__name__}: {e}"[:800], False
        if ok:
            _ensure_target_res(out, resval, int(p.get('fps_out') or fps_v))
        with LOCK:
            JOBS[job_id].update(status=status, node=node, secs=round(time.time() - t0, 1),
                                file=out if ok else None, err=err, finished=time.time())
            for n in NODES:
                if n["name"] == node: n["busy"] -= 1
        return
    audio_id = p.get("audio_id")
    if audio_id:
        # jalur audio: render-audio.mjs (audio pengganti bawaan preset)
        af = f"{AUDIO_DIR}/{audio_id}.mp3"
        resval = int(p.get("resolution") or p.get("height") or 480)
        fps_v = int(p.get("fps", 30))
        st_v = int(p.get("start_ms", 0)); du_v = int(p.get("duration_ms", 0))
        logf = f"/tmp/gw_{job_id}.ndjson" if node == "vps-local" else f"/data/gw_{job_id}.ndjson"
        PREW = "/home/agentuser/.hermes-prewarm-0230.Xhl3uR/home/.hermes/tools/node-26.12.1-linux-x64/bin"
        if node == "vps-local":
            cmd_str = (f'cd /opt/am-render && PATH={PREW}:$PATH node render-audio.mjs '
                       f"'{p['url']}' '{af}' '{out}' {resval} {fps_v} {st_v} {du_v} {logf}")
        else:  # instabox: scp audio+script → render remote → scp balik
            cmd_str = (f'scp -P 2222 -o UserKnownHostsFile=/tmp/ib_kh "{af}" render-audio.mjs '
                       f'ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh:/data/ && '
                       f'ssh -p 2222 -o UserKnownHostsFile=/tmp/ib_kh '
                       f'ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh '
                       f'"cd /data/am-render && node /data/render-audio.mjs \'{p["url"]}\' /data/audio_{audio_id}.mp3 '
                       f'/data/gw_{job_id}.mp4 {resval} {fps_v} {st_v} {du_v} /data/gw_{job_id}.ndjson" && '
                       f'scp -P 2222 -o UserKnownHostsFile=/tmp/ib_kh '
                       f'ibssh_5xr67gos6677w5hel3kgv6rjdi@ssh.instabox.sh:/data/gw_{job_id}.mp4 {out}')
        open("/tmp/lastcmd.txt", "w").write(cmd_str)
        print(f"[gateway] CMD(audio) {node} job={job_id}", flush=True)
        t0 = time.time()
        with LOCK: JOBS[job_id].update(status="running", node=node)
        threading.Thread(target=_watch_progress, args=(job_id, logf, node), daemon=True).start()
        try:
            r = subprocess.run(["bash", "-c", cmd_str], capture_output=True, text=True, timeout=3600)
            ok = os.path.exists(out) and os.path.getsize(out) > 1000
            status = "done" if ok else "failed"
            err = (r.stdout + r.stderr)[-800:] if not ok else None
        except Exception as e:
            status, err, ok = "failed", f"{type(e).__name__}: {e}"[:800], False
        if ok:
            _ensure_target_res(out, resval, int(p.get('fps_out') or fps_v))
        with LOCK:
            JOBS[job_id].update(status=status, node=node, secs=round(time.time() - t0, 1),
                                file=out if ok else None, err=err, finished=time.time())
            for n in NODES:
                if n["name"] == node: n["busy"] -= 1
        return
    flags = (f"--start-ms {int(p.get('start_ms', 0))} " if int(p.get("start_ms", 0)) else "") + \
            (f"--duration-ms {durms}" if durms else "")
    logf = f"/tmp/gw_{job_id}.ndjson" if node == "vps-local" else f"/data/gw_{job_id}.ndjson"  # part biasa
    # rebuild cmd_str part biasa (blok lama hilang saat patch — sumber UnboundLocalError)
    fps_v = int(p.get("fps", 30))
    if node == "instabox":
        cmd_str = NODE_INSTABOX[2].format(url=p['url'], fps=fps_v, res=int(p.get('resolution') or p.get('height') or 480),
                                          dur=flags, id=job_id, out=out)
    else:
        cmd_str = NODE_VPS[2].format(url=p['url'], fps=fps_v, res=int(p.get('resolution') or p.get('height') or 480),
                                     dur=flags, logf=logf, out=out)
    try:
        open("/tmp/lastcmd.txt","w").write(cmd_str)
    except NameError:
        pass  # jalur part biasa: cmd_str dibangun di bawah
    print(f"[gateway] CMD {node} → /tmp/lastcmd.txt", flush=True)
    t0 = time.time()
    with LOCK: JOBS[job_id].update(status="running", node=node)
    threading.Thread(target=_watch_progress, args=(job_id, logf, node), daemon=True).start()
    def _run(c):
        r = subprocess.run(["bash", "-c", c], capture_output=True, text=True, timeout=3600)
        ok = os.path.exists(out) and os.path.getsize(out) > 1000
        return r, ok
    try:
        import re as _re
        r, ok = _run(cmd_str)
        cur = cmd_str
        for _att in range(3):
            if ok: break
            outp = r.stdout + r.stderr
            if "even dimensions" in outp:
                m = _re.search(r"--(?:resolution|height) (\d+)", cur)
                if not m: break
                h2 = int(m.group(1)) + 1
                cur = cur.replace(f"{m.group(0)}", f"{m.group(0)[:m.group(0).rfind(' ')]} {h2}", 1)
                r, ok = _run(cur)
                print(f"[gateway] odd-dims retry h={h2} job={job_id} → {'OK' if ok else 'gagal'}", flush=True)
            elif "HTTP 5" in outp or " 502 " in outp or "503" in outp:
                time.sleep(15)
                r, ok = _run(cur)
                print(f"[gateway] CF 5xx retry job={job_id} → {'OK' if ok else 'gagal'}", flush=True)
            elif "Audio source missing" in outp and "--no-audio" not in cur:
                # preset embed audio internal AM (amproj:) yang gak bisa diambil publik
                # → silent render, audio bisa ditempel belakangan via /render audio_url
                cur = cur.replace(" --overwrite", " --no-audio --overwrite", 1)
                r, ok = _run(cur)
                print(f"[gateway] audio-missing fallback (--no-audio) job={job_id} → {'OK' if ok else 'gagal'}", flush=True)
            else:
                break
        status = "done" if ok else "failed"
        err = (r.stdout + r.stderr)[-800:] if not ok else None
    except Exception as e:
        status, err, ok = "failed", f"{type(e).__name__}: {e}"[:800], False
    if ok and not os.path.basename(out).startswith("part_"):
        # part shard: dims diseragamkan saat concat (jangan upscale per-part)
        _ensure_target_res(out, int(p.get("resolution") or p.get("height") or 0),
                           int(p.get("fps_out") or p.get("fps", 30) or 30))
    with LOCK:
        JOBS[job_id].update(status=status, node=node, secs=round(time.time() - t0, 1),
                            file=out if ok else None, err=err, finished=time.time())
        for n in NODES:
            if n["name"] == node: n["busy"] -= 1


def _pick_even_height(url, res, flag):
    """Probe 1 frame (murah) → cari nilai flag yang hasilkan dimensi genap semua."""
    import re as _re
    env = "PATH=/home/agentuser/.hermes-prewarm-0230.Xhl3uR/home/.hermes/tools/node-26.12.1-linux-x64/bin:$PATH"
    for h in [res, res+1, res+2, res+3, res+4, res+5, res+6, res+8]:
        cmd = (f'cd /opt/am-render && {env} npx am-render \'{url}\' --frame 100 {flag} {h} '
               f'--overwrite -o /tmp/dimprobe_gw.png 2>&1 | tail -1')
        subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=180)
        try:
            out = subprocess.run(["python3", "-c",
                "import struct;d=open('/tmp/dimprobe_gw.png','rb').read();print(struct.unpack('>II', d[16:24]))"],
                capture_output=True, text=True, timeout=10).stdout.strip()
            w, hh = eval(out)
            if w % 2 == 0 and hh % 2 == 0:
                return h
        except Exception:
            pass
    return None

def pick_node():
    """Node pertama yang aktif & slot-nya kosong. Semua penuh/aktif-gagal -> None."""
    for n in NODES:
        if n["busy"] < n["slots"] and node_active(n["name"]):
            return n
    return None

NODES_BY_NAME = {n["name"]: {**n, "cmd": {"vps-local": NODE_VPS, "instabox": NODE_INSTABOX,
               "modal-cpu": NODE_MODAL}[n["name"]]} for n in NODES}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        try:
            self.send_response(code); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            pass  # client disconnect duluan (timeout bot) — bukan error gateway

    def do_GET(self):
        if self.path == "/":
            try:
                running_html = ""
                for jid, j in sorted(JOBS.items(), key=lambda x: -x[1].get("created", 0))[:12]:
                    if j.get("status") not in ("running", "dispatched", "accepted", "done"):
                        continue
                    prog = j.get("progress") or (100 if j.get("status") == "done" else 0)
                    fr = j.get("frame") or {}
                    frs = f' ({fr.get("cur",0)}/{fr.get("total","?")} fr)' if fr else ""
                    cls = "done" if j.get("status") == "done" else "run"
                    running_html += (f'<tr><td>{jid[:8]}</td><td>{j.get("node","?")}</td>'
                                     f'<td><div class="bar"><div class="fill {cls}" style="width:{prog}%"></div></div>{prog}%{frs}</td>'
                                     f'<td>{j.get("status")}</td></tr>')
                ws = ""
                for w, t in WORKER_LASTSEEN.items():
                    on = "online" if time.time() - t < 60 else "offline"
                    ws += f'<tr><td>{w}</td><td class="{on}">{on}</td><td>{int(t and time.time()-t)}s lalu</td><td>{WORKER_VERMAP.get(w,"?")}</td></tr>'
                html = f"""<!doctype html><meta charset=utf-8><title>AM Render Gateway</title>
<style>body{{font-family:system-ui;background:#0d1117;color:#e6edf3;max-width:900px;margin:40px auto;padding:0 16px}}
h1{{font-size:1.3em}} table{{width:100%;border-collapse:collapse;margin:16px 0;font-size:.92em}}
td,th{{padding:6px 8px;border-bottom:#21262d 1px solid;text-align:left}}
.bar{{background:#21262d;border-radius:4px;height:10px;width:140px;display:inline-block;margin-right:8px;vertical-align:middle}}
.fill{{height:10px;border-radius:4px;background:#3fb950}} .fill.run{{background:#58a6ff}}
.online{{color:#3fb950}} .offline{{color:#f85149}} .m{{color:#8b949e;font-size:.85em}}</style>
<h1>🎬 AM Render Gateway</h1><p class=m>max 720p · fps bebas · shard otomatis · hasil auto-hapus 12 jam · refresh 5s</p>
<h3>Job aktif & terakhir</h3><table><tr><th>ID</th><th>Node</th><th>Progress</th><th>Status</th></tr>{running_html or '<tr><td colspan=4 class=m>idle — belum ada job</td></tr>'}</table>
<h3>Worker pool</h3><table><tr><th>Worker</th><th>Status</th><th>Last seen</th><th>Ver</th></tr>{ws or '<tr><td colspan=4 class=m>belum ada worker</td></tr>'}</table>
<p class=m>{len(JOBS)} job total · nodes: {', '.join(n['name'] for n in NODES)}</p>"""
                self.send_response(200); self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(html))); self.end_headers(); self.wfile.write(html.encode())
                return
            except Exception as e:
                self._send(500, {"error": str(e)}); return
        if self.path in ("/hd", "/hd/"):
            b = open("/opt/am-render/www/hd.html", "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            return
        if self.path == "/workerscript":
            b = open("/opt/am-render/worker.py", "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            return
        if self.path.startswith("/audio/"):
            if self.headers.get("X-Worker-Token") != WORKER_TOKEN:
                return self._send(403, {"error": "bad worker token"})
            aid = self.path.split("/audio/")[1].split("?")[0]
            fp = f"{AUDIO_DIR}/{aid}.mp3"
            if os.path.exists(fp) and os.path.getsize(fp) > 500:
                b = open(fp, "rb").read()
                self.send_response(200); self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            else:
                self._send(404, {"error": "audio not found"})
            return
        if self.path.startswith("/play/"):
            if music_gw.handle(self, self.path):
                return
        if self.path == "/lockprank/audio":
            b = open("/opt/am-render/lockprank-audio.b64", "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            return
        if self.path == "/mediarender.mjs":
            b = open("/opt/am-render/render-media.mjs", "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            return
        if self.path == "/audiorender.mjs":
            b = open("/opt/am-render/render-audio.mjs", "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            return
        if self.path == "/install.sh":
            b = open("/opt/am-render/install-worker.sh", "rb").read()
            self.send_response(200); self.send_header("Content-Type", "text/x-shellscript")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            return
        if self.path != "/status" and not self.path.startswith("/job/") and not self.path.startswith("/work/"):
            _log_req(f"GET {self.path}")
        if self.path == "/work/claim":
            if self.headers.get("X-Worker-Token") != WORKER_TOKEN:
                return self._send(403, {"error": "bad worker token"})
            wname = self.headers.get("X-Worker-Name", "?")
            wver = self.headers.get("X-Worker-Version", "v1")
            try:
                wcores = int(self.headers.get("X-Worker-Cores") or 2)
            except ValueError:
                wcores = 2
            try:
                wram = int(self.headers.get("X-Worker-Ram") or 0)
            except ValueError:
                wram = 0
            if wram:
                WORKER_RAMMAP[wname] = wram
            WORKER_COREMAP[wname] = wcores
            if wver == "v1":
                # skip v1: code lama crash saat claim (KeyError) — jangan kasih job
                return self._send(200, {})  # skip v1 workers
            first = wname not in WORKER_LASTSEEN
            WORKER_LASTSEEN[wname] = time.time()
            if first:
                _log_req(f"WORKER-SEEN {wname} (BARU — bergabung ke pool)")
                print(f"[gateway] worker BARU: {wname}", flush=True)
            else:
                WORKER_LASTSEEN[wname] = WORKER_LASTSEEN[wname]
            if wname not in WORKER_VERMAP or WORKER_VERMAP[wname] != wver:
                WORKER_VERMAP[wname] = wver
                _log_req(f"WORKER-VER {wname} = {wver}")
            with LOCK:
                spec = None
                for _i, _s in enumerate(WORKER_QUEUE):
                    # rescue eskalasi (min_ram) cuma boleh di-claim worker RAM-nya cukup
                    if int(_s.get("min_ram") or 0) > wram:
                        continue
                    # routing 2026-12-18: HD pakai pool penuh kayak render normal.
                    # Worker ke-RAM yang gagal ditangani RESCUE re-queue (bukan di-skip di sini).
                    spec = WORKER_QUEUE.pop(_i)
                    break
                if spec:
                    if spec.get("id") in JOBS:
                        JOBS[spec["id"]].update(status="dispatched", node="worker:" + self.headers.get("X-Worker-Name", "?"),
                                            dispatched=time.time())
                    else:
                        spec = None  # job hilang (restart) — jangan dispatch ke worker
            return self._send(200, {"job": spec} if spec else {})
        if self.path.startswith("/media/") and not self.path.startswith("/media/upload"):
            aid = self.path.split("/media/")[1].split("?")[0]
            fp = f"{MEDIA_DIR}/{aid}"
            ext = ".jpg" if aid.startswith("m") else ""
            cand = [fp, fp + ".jpg", fp + ".png", fp + ".mp4"]
            got = next((c for c in cand if os.path.exists(c)), None)
            if got and os.path.getsize(got) > 100:
                b = open(got, "rb").read()
                self.send_response(200); self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            else:
                self._send(404, {"error": "media not found"})
            return
        if self.path.startswith("/slots"):
            import hashlib as _h, subprocess as _sp
            q = self.path.split("?", 1)[1] if "?" in self.path else ""
            from urllib.parse import parse_qs, unquote
            pq = parse_qs(q)
            url = unquote(pq.get("url", [""])[0])
            if not url.startswith("http"):
                return self._send(400, {"error": "param url wajib"})
            key = _h.sha1(url.encode()).hexdigest()[:12]
            cache = f"/tmp/slots_{key}.json"
            if os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 600:
                return self._send(200, json.load(open(cache)))
            NODEPATH = "/home/agentuser/.hermes-prewarm-0230.Xhl3uR/home/.hermes/tools/node-26.12.1-linux-x64/bin"
            r = _sp.run(["bash", "-c",
                f'cd /opt/am-render && PATH={NODEPATH}:$PATH node media-slots.mjs "{url}"'],
                capture_output=True, text=True, timeout=300)
            out = (r.stdout or "").strip()
            if out.startswith("{"):
                data = json.loads(out)
                json.dump(data, open(cache, "w"))
                _log_req(f"SLOTS ok {key} n={len(data.get('slots', []))}")
                return self._send(200, data)
            _log_req(f"SLOTS fail {key}: {(r.stderr or '')[-150:]}")
            return self._send(500, {"error": "gagal baca slots"})
        if self.path == "/status":
            with LOCK:
                workers = {n: int(time.time() - t) for n, t in WORKER_LASTSEEN.items()}
                ram = dict(WORKER_RAMMAP)
                nodes = [{k: n[k] for k in ("name", "slots", "busy")} for n in NODES]
                for n in nodes: n["active"] = node_active(n["name"])
            running = [{"id": jid, **{k: j.get(k) for k in ("node", "progress", "frame", "status")}}
                       for jid, j in JOBS.items()
                       if j.get("status") in ("running", "dispatched", "accepted") and not jid.startswith("part_")]
            self._send(200, {"nodes": nodes, "workers": workers, "ram": ram, "jobs": len(JOBS), "running": running})
        elif self.path.startswith("/job/") and self.path.endswith("/file"):
            jid = self.path.split("/job/")[1].rsplit("/file", 1)[0]
            fn = f"{RESULTS}/{jid}.mp4"
            if os.path.exists(fn) and os.path.getsize(fn) > 1000:
                b = open(fn, "rb").read()
                self.send_response(200); self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            else:
                self._send(404, {"error": "file not found / belum done"})
        elif self.path.startswith("/job/"):
            j = dict(JOBS.get(self.path.split("/job/")[1]) or {"error": "not found"})
            j.setdefault("elapsed", j.get("secs"))
            self._send(200, j)
        else:
            self._send(404, {"error": "route not found"})

    def do_POST(self):
        if self.path.startswith("/work/done"):
            if self.headers.get("X-Worker-Token") != WORKER_TOKEN:
                return self._send(403, {"error": "bad worker token"})
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else b""
            jid = q.get("job", [body.decode('utf-8', 'ignore')[:0]])[0] if "job" in q else None
            if jid is None:
                try: jid = json.loads(body or b"{}").get("job")
                except Exception: jid = None
            ok = False  # default: tanpa query ok=1 → jalur JSON-fail di bawah
            if "ok" in q:
                # guard blank-render: part <20KB hampir pasti output kosong
                # (project gagal di-load → engine buang frame abu-abu ±15KB)
                if q.get("ok", ["0"])[0] == "1" and 1000 < len(body) < 20000:
                    _log_req(f"WORKER-DONE {jid} REJECTED — blank part ({len(body)}b <20KB)")
                    with LOCK:
                        if jid in JOBS:
                            JOBS[jid].update(status="failed", err="part blank — preset gagal di-load engine (cek link share AM)")
                    return self._send(200, {"saved": False})
                ok = q.get("ok", ["0"])[0] == "1" and len(body) > 1000
                sa = (q.get("save_as", [""])[0] or "")
                out = sa if sa.startswith(RESULTS) and ".." not in sa else f"{RESULTS}/{jid}.mp4"
                if ok:
                    tmpf = out + ".tmp"
                    open(tmpf, "wb").write(body)
                    os.replace(tmpf, out)  # atomic — concat gak akan baca file setengah jadi
                with LOCK:
                    if jid in JOBS:
                        JOBS[jid].update(status="done" if ok else "failed", elapsed=None,
                                         file=out if ok else None, err=None if ok else "worker file invalid")
            wn = self.headers.get("X-Worker-Name", "?")
            if ok:
                _log_req(f"WORKER-DONE {jid} ok={ok} bytes={len(body)} by={wn}")
                return self._send(200, {"saved": ok})
            try:
                d = json.loads(body or b"{}")
            except Exception:
                d = {}
            jid = d.get("job", jid)
            with LOCK:
                if jid in JOBS:
                    JOBS[jid].update(status="failed", err=d.get("err", "worker failed"))
            _log_req(f"WORKER-FAIL {jid} err={str(d.get('err',''))[:120]}")
            return self._send(200, {"saved": False})
        if self.path.startswith("/audio/upload"):
            length = int(self.headers.get("Content-Length", 0))
            if length <= 1000 or length > 20_000_000:
                return self._send(400, {"error": "ukuran audio harus 1KB-20MB"})
            body = self.rfile.read(length)
            aid = uuid.uuid4().hex[:10]
            fp = f"{AUDIO_DIR}/{aid}.mp3"
            open(fp, "wb").write(body)
            _log_req(f"AUDIO-UPLOADED {aid} bytes={length}")
            return self._send(200, {"audio_id": aid})
        if self.path.startswith("/work/progress"):
            if self.headers.get("X-Worker-Token") != WORKER_TOKEN:
                return self._send(403, {"error": "bad worker token"})
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            jid = q.get("job", [""])[0]
            cur = int(q.get("cur", [0])[0]); tot = int(q.get("total", [0])[0])
            with LOCK:
                if jid in JOBS and JOBS[jid].get("status") in ("dispatched", "running"):
                    JOBS[jid]["frame"] = {"cur": cur, "total": tot}
                    JOBS[jid]["progress"] = min(99, int(cur / tot * 100)) if tot else JOBS[jid].get("progress")
                    JOBS[jid]["status"] = "running"
            return self._send(200, {"ok": 1})
        if self.path == "/media/upload":
            length = int(self.headers.get("Content-Length", 0))
            if length <= 100 or length > 20_000_000:
                return self._send(400, {"error": "ukuran media 100B-20MB"})
            body = self.rfile.read(length)
            mid = "m" + uuid.uuid4().hex[:9]
            open(f"{MEDIA_DIR}/{mid}", "wb").write(body)
            _log_req(f"MEDIA-UPLOADED {mid} bytes={length}")
            return self._send(200, {"media_id": mid})
        if self.path != "/render":
            return self._send(404, {"error": "route not found"})
        try:
            p = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            assert p.get("url")
            h = int(p.get("height", 480))
            if h % 2: return self._send(400, {"error": "height harus genap (H.264)"})
        except AssertionError as e:
            return self._send(400, {"error": str(e)})
        except Exception:
            return self._send(400, {"error": "body JSON wajib: url, [height,fps,duration_ms]"})
        # === ATURAN TUNGGAL (tanpa tier) ===
        # audio: prioritas audio_id (upload bot), fallback audio_url (TikTok, best-effort)
        aid_in = p.get("audio_id")
        if aid_in and os.path.exists(f"{AUDIO_DIR}/{aid_in}.mp3"):
            p["_audio_file"] = f"{AUDIO_DIR}/{aid_in}.mp3"
            _log_req(f"AUDIO pakai upload {aid_in}")
        audio_url = p.get("audio_url")
        if not p.get("_audio_file") and audio_url:
            _log_req(f"AUDIO fetch tiktok url={str(audio_url)[:80]}")
            mp3 = fetch_tiktok_audio(str(audio_url), uuid.uuid4().hex[:10])
            if mp3:
                p["_audio_file"] = mp3
                _log_req(f"AUDIO ok {mp3}")
            else:
                return self._send(400, {"error": "gagal download audio TikTok — cek link"})

        res = int(p.get("resolution") or 0)
        # HD lane: hd:true atau res>720 → boleh sampai 1080; default tetap 720
        res_cap = 1080 if (p.get("hd") or res > 720) else 720
        if not res:
            h = int(p.get("height", 480))
            res = res_cap if h > 720 else h
            if h > 720: p["height"] = res_cap
        if res > res_cap: res = res_cap
        p["resolution"] = res
        p["fps"] = max(1, min(int(p.get("fps", 30)), 120))  # fps bebas
        # fast path: preset AM umumnya 30fps — render max 30fps, naikkan ke fps_out
        # saat assemble/RES-FIX (frame diduplikasi CFR, visual identik, waktu ±50%)
        p["fps_out"] = p["fps"]
        if p["fps"] > 30:
            p["fps"] = 30
        if "shard" not in p:
            p["shard"] = "auto"  # bagi tugas otomatis kalau ada slot kosong
        shard = p.get("shard")
        nshard = 1
        if shard and shard != 1:
            # mode shard: pecah timeline ke N bagian, tiap bagian ke node/worker berbeda
            dur = probe_duration(p["url"])
            if not dur or dur < 1000:
                # probe gagal → fallback full render (tanpa flag durasi = timeline utuh)
                _log_req(f"FALLBACK full render (probe gagal) url={p['url'][:80]}")
                shard = 1
                p["shard"] = 1
            if shard == 1:
                nshard = 1  # fallback full render — jangan dipaksa pecah
            elif shard == "auto":
                free_core = sum(1 for n in NODES if n["busy"] < n["slots"])
                v2_workers = sum(1 for n, t in WORKER_LASTSEEN.items() if time.time() - t < 60)
                cap = free_core + v2_workers
                nshard = min(max(cap, 2), 8)  # auto: sebanyak kapasitas bebas, maks 8
            else:
                nshard = int(shard)
            if nshard > 1: nshard = max(2, min(nshard, 12))
        if nshard < 2:
            shard = 1  # jatuh ke render full di bawah
        if shard != 1:
            seg = dur // nshard
            pid = uuid.uuid4().hex[:10]
            parts = []
            part_specs = {}
            # dimensi TUNGgal buat semua part (anti patah di concat)
            resflag_p, resval_p = ("--resolution", int(p.get("resolution") or p.get("height") or 480))
            p["res_user"] = p.get("resolution")  # simpan request asli user sebelum even-dims override
            ev_p = _pick_even_height(p["url"], resval_p, resflag_p)
            if ev_p:
                _log_req(f"SHARD even-dims parent: {resflag_p}={ev_p}")
                p["resolution"] = ev_p  # dipaksa sama utk semua part + worker
                p.pop("height", None)
            with LOCK:
                JOBS[pid] = {"job": pid, "status": "running", "node": f"shard x{nshard}", "created": time.time()}
            fps_v = int(p.get("fps", 30))
            fms = 1000.0 / fps_v
            for i in range(nshard):
                st = int(round(i * seg / fms) * fms)          # snap ke frame boundary
                en = int(round((dur if i == nshard - 1 else (i + 1) * seg) / fms) * fms)
                d = max(en - st, int(fms) * 2)
                if d < 34: d = 34
                jid = uuid.uuid4().hex[:10]
                parts.append(jid)
                part_specs[jid] = {"url": p["url"], "height": p.get("height", 480),
                    "fps": p.get("fps", 30), "fps_out": p.get("fps_out") or p.get("fps", 30), "duration_ms": d, "start_ms": st, "resolution": p.get("resolution"), "res_user": p.get("res_user"),
                    "media": p.get("media"), "audio_id": p.get("audio_id"),
                    "out": f"{RESULTS}/part_{pid}_{jid}.mp4"}
                with LOCK:
                    JOBS[jid] = {"job": jid, "status": "queued", "node": "shard-part", "created": time.time()}
                _log_req(f"ACCEPT {jid} node=shard-part url={p['url'][:60]} part={i+1}/{nshard} start={st} dur={d}")
            # audio TikTok: slice per part (align mulai part)
            aud = p.get("_audio_file")
            if aud:
                for jid, specj in part_specs.items():
                    subprocess.run(["ffmpeg", "-y", "-ss", f"{specj['start_ms']/1000:.3f}",
                                    "-t", f"{specj['duration_ms']/1000:.3f}", "-i", aud,
                                    "-c:a", "libmp3lame", "-b:a", "128k",
                                    f"{AUDIO_DIR}/{jid}.mp3"], capture_output=True, timeout=120)
                    if os.path.exists(f"{AUDIO_DIR}/{jid}.mp3"):
                        specj["audio_id"] = jid
            # dispatch SEMUA part SETELAH spec final
            for jid in parts:
                threading.Thread(target=render_job, args=(jid, None, dict(part_specs[jid])), daemon=True).start()
            threading.Thread(target=_watch_shard, args=(pid, parts, part_specs), daemon=True).start()
            _log_req(f"ACCEPT {pid} node=shard x{nshard} url={p['url'][:60]} dur={dur}")
            return self._send(202, {"job": pid, "node": f"shard x{nshard}", "status": "running", "parts": nshard})
        with LOCK:
            n = pick_node()
            if n is None and WORKER_TOKEN:
                # fallback: worker pool remote (VPS tambahan)
                spec_full = dict(p)
                jid = uuid.uuid4().hex[:10]
                spec_full.update({"id": jid, "job": jid})
                WORKER_QUEUE.append(spec_full)
                _log_req(f"ACCEPT {jid} node=worker-pool url={p['url'][:80]} h={p.get('height',480)}")
                with LOCK: JOBS[jid] = {"job": jid, "status": "queued", "node": "worker-pool", "created": time.time()}
                threading.Thread(target=_wait_worker_job, args=(jid,), daemon=True).start()
                return self._send(202, {"job": jid, "node": "worker-pool", "status": "queued"})
            if n is None:
                _log_req(f"REJECT {self.headers.get('X-Forwarded-For','-')} url={p['url'][:80]} -> PENUH")
                return self._send(503, {"status": "rejected", "reason": "SEMUA NODE PENUH"})
            n["busy"] = n.get("busy", 0) + 1
        jid = uuid.uuid4().hex[:10]
        _log_req(f"ACCEPT {jid} node={n['name']} url={p['url'][:80]} h={p.get('height',480)} fps={p.get('fps',30)} dur={p.get('duration_ms',0)}")
        with LOCK:
            JOBS[jid] = {"job": jid, "status": "queued", "node": n["name"], "created": time.time()}
        threading.Thread(target=render_job, args=(jid, n["name"], p), daemon=True).start()
        self._send(202, {"job": jid, "node": n["name"], "status": "queued"})

if __name__ == "__main__":
    _load_jobs()
    threading.Thread(target=_jobs_autosave, daemon=True).start()
    for n in NODES: n["busy"] = 0
    srv = ThreadingHTTPServer(("127.0.0.1", 8808), H)
    print("gateway on :8808")
    srv.serve_forever()
