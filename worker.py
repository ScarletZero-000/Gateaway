#!/usr/bin/env python3
"""Worker render node — pasang di VPS tambahan.
Poll gateway → claim job → render lokal (am-render) → upload MP4 balik.
Jalan sebagai systemd service. Gak butuh port terbuka / SSH keluar-masuk.
"""
import json, os, subprocess, sys, time, urllib.request

WORKER_VER = "v3"
GW = os.environ.get("GW_URL", "https://render.scarlettganteng.web.id")
TOKEN = os.environ.get("GW_TOKEN", "")
NAME = os.environ.get("WORKER_NAME", os.uname().nodename[:20])
AMDIR = os.environ.get("AM_DIR", "/opt/amr")
ENGINE_VER = "0.2.2"  # tarball cdn GitHub; _ensure_amdir reinstall kalau beda
NODEBIN = os.environ.get("NODE_BIN", "/usr/local/bin")

def req(path, data=None, raw=None, method=None, ctype="application/json"):
    # curl-based (urllib gak jalan di beberapa sandbox)
    cmd = ["curl", "-s", "-m", "120", "-H", f"X-Worker-Token: {TOKEN}", "-H", f"X-Worker-Name: {NAME}", "-H", f"X-Worker-Version: {WORKER_VER}",
           "-H", f"X-Worker-Cores: {os.environ.get('WORKER_CORES') or (os.cpu_count() or 2)}",
           "-H", f"X-Worker-Ram: {int(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 1048576)}"]
    if data is not None:
        cmd += ["-X", "POST", "-H", f"Content-Type: {ctype}", "-d", json.dumps(data)]
    elif raw is not None:
        cmd += ["-X", "POST", "-H", "Content-Type: application/octet-stream", "--data-binary", "@-"]
    cmd.append(GW + path)
    try:
        if raw is not None:
            r = subprocess.run(cmd, input=raw, capture_output=True, timeout=300)
        else:
            r = subprocess.run(cmd, capture_output=True, timeout=130)
        return json.loads(r.stdout.decode())
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}

def _report_progress(jid, logf):
    # parse ndjson lokal tiap 4 dtk → POST /work/progress
    import re
    while True:
        try:
            last = ""
            for line in open(logf, errors="ignore"):
                if '"frame"' in line or 'frame' in line.lower():
                    last = line.strip()
            m = re.search(r'"frame"\s*:\s*(\d+)', last)
            mt = re.search(r'"frames"\s*:\s*(\d+)', last) or re.search(r'"total"\s*:\s*(\d+)', last)
            if m:
                cur = int(m.group(1))
                tot = int(mt.group(1)) if mt else 0
                req(f"/work/progress?job={jid}&cur={cur}&total={tot}", data={"job": jid})
        except Exception:
            pass
        time.sleep(4)


def _pick_even_height(spec, logf_fn=None):
    """Probe 1 frame → cari --resolution/--height yang hasilkan dimensi genap semua.
    Return nilai flag yang valid (atau None = pakai nilai asli)."""
    import re as _re
    base = int(spec.get("resolution") or spec.get("height") or 480)
    # --height dipakai SELALU: CLI v0.2.0 tak mengenal --resolution (flag diabaikan → native dims)
    flag = "--height"
    env = f"PATH={NODEBIN}:$PATH"
    url = spec["url"]
    for h in [base, base+1, base+2, base+3, base+4, base+5, base+6, base+8]:
        cmd = (f"cd {AMDIR} && {env} npx am-render '{url}' --frame 100 {flag} {h} "
               f"--overwrite -o /tmp/dimprobe_{NAME}.png 2>&1 | tail -1")
        subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=180)
        try:
            out = subprocess.run(["python3", "-c",
                "import struct;d=open('/tmp/dimprobe_{n}.png','rb').read();print(struct.unpack('>II', d[16:24]))".format(n=NAME)],
                capture_output=True, text=True, timeout=10).stdout.strip()
            w, hh = eval(out)
            if w % 2 == 0 and hh % 2 == 0:
                return h, flag
        except Exception:
            pass
    return None, flag

def _fetch(path, dest):
    try:
        r = subprocess.run(["curl", "-s", "-m", "120", "-H", f"X-Worker-Token: {TOKEN}",
                            GW + path, "-o", dest], capture_output=True, timeout=130)
        return os.path.exists(dest) and os.path.getsize(dest) > 500
    except Exception:
        return False

def _ensure_amdir():
    """Bootstrap /opt/amr + auto-upgrade kalau versi engine gak match tarball."""
    global ENGINE_VER
    try:
        want = ENGINE_VER  # tarball cdn = versi ini
        pj = os.path.join(AMDIR, "node_modules", "am-render", "package.json")
        have = ""
        if os.path.exists(pj):
            try: have = json.load(open(pj)).get("version", "")
            except Exception: have = ""
        if have == want:
            return True
        if have:
            print(f"[{time.strftime('%H:%M:%S')}] engine upgrade {have or '?'} -> {want}", flush=True)
        os.makedirs(AMDIR, exist_ok=True)
        r = subprocess.run(["bash", "-c",
            "(curl -sL https://raw.githubusercontent.com/ScarletZero-000/Gateaway/main/cdn/am-render-0.2.2.tgz -o /tmp/amr.tgz || true); [ -s /tmp/amr.tgz ] || curl -sL https://am.zervida.my.id/downloads/am-render-0.2.0.tgz -o /tmp/amr.tgz; "
            "rm -rf /tmp/amr-x && mkdir -p /tmp/amr-x /opt/amr-src && tar xzf /tmp/amr.tgz -C /tmp/amr-x && "
            "cp -r /tmp/amr-x/package/* /opt/amr-src/ && "
            f"cd {AMDIR} && [ -f package.json ] || npm init -y >/dev/null 2>&1; "
            f"cp -r /opt/amr-src ./amr-pkg 2>/dev/null; PATH={NODEBIN}:$PATH npm install ./amr-pkg @napi-rs/canvas --no-audit --no-fund >/dev/null 2>&1 && "
            f"cd {AMDIR} && PATH={NODEBIN}:$PATH npx am-render setup >/dev/null 2>&1; true"], timeout=900)
        return os.path.exists(os.path.join(AMDIR, "node_modules", "am-render"))
    except Exception as e:
        print(f"[{time.strftime('%H:%M:%S')}] _ensure_amdir gagal: {e}", flush=True)
        return False

def render(spec):
    if not _ensure_amdir():
        return False, "", f"bootstrap {AMDIR} gagal (npm i am-render)"
    out = f"/tmp/{spec['job']}.mp4"
    # jalur swap media (foto) — render-media.mjs
    if spec.get("media"):
        jid = spec["job"]
        swaps = []
        for m_ in spec["media"]:
            mid = m_.get("media_id")
            mf = f"/tmp/media_{jid}_{mid}"
            if not _fetch(f"/media/{mid}", mf):
                return False, "", f"gagal download media {mid}"
            swaps.append({"slot": m_.get("slot"), "file": mf})
        mj = f"/tmp/media_{jid}.json"
        import json as _js
        open(mj, "w").write(_js.dumps(swaps))
        rs = "/opt/amr/render-media.mjs"
        _fetch("/mediarender.mjs", rs)
        ev = _pick_even_height(spec)
        res = int(ev or spec.get("resolution") or spec.get("height") or 480)
        af = "-"
        if spec.get("audio_id"):
            af = f"/tmp/audio_{jid}.mp3"
            if not _fetch(f"/audio/{spec['audio_id']}", af):
                return False, "", "gagal download audio"
        st = int(spec.get("start_ms") or 0); du = int(spec.get("duration_ms") or 0)
        cmd = (f"cd {AMDIR} && PATH={NODEBIN}:$PATH node {rs} '{spec['url']}' {mj} {af} {out} "
               f"{res} {int(spec.get('fps', 30))} {st or '-'} {du or '-'} /tmp/gw_{jid}.ndjson")
        return _run_cmd(cmd, out, spec)
    # jalur audio TikTok: pakai render-audio.mjs
    if spec.get("audio_id"):
        jid = spec["job"]
        af = f"/tmp/audio_{jid}.mp3"
        if not _fetch(f"/audio/{spec['audio_id']}", af):
            return False, "", "gagal download audio"
        rs = "/opt/amr/render-audio.mjs"
        _fetch("/audiorender.mjs", rs)
        flags = ""
        res = int(spec.get("resolution") or spec.get("height") or 480)
        cmd = (f"cd {AMDIR} && PATH={NODEBIN}:$PATH node {rs} '{spec['url']}' {af} {out} "
               f"{res} {int(spec.get('fps', 30))} {int(spec.get('start_ms', 0))} {int(spec.get('duration_ms', 0))} "
               f"/tmp/gw_{jid}.ndjson")
        return _run_cmd(cmd, out, spec)
    logf = f"/tmp/gw_{spec['job']}.ndjson"
    flags = ""
    if spec.get("start_ms"): flags += f" --start-ms {spec['start_ms']}"
    if spec.get("duration_ms"): flags += f" --duration-ms {spec['duration_ms']}"
    ev, evflag = _pick_even_height(spec)
    if ev:
        print(f"[{time.strftime('%H:%M:%S')}] even-dims: {evflag}={ev}", flush=True)
        flags += f" {evflag} {ev}"
    elif spec.get("resolution") or spec.get("height"):
        flags += f" --height {int(spec.get('resolution') or spec.get('height', 480))}"
    cmd = (f"cd {AMDIR} && PATH={NODEBIN}:$PATH npx am-render '{spec['url']}' "
           f"--fps {spec.get('fps', 30)} {flags} --overwrite --log-file {logf} -o {out}")
    return _run_cmd(cmd, out, spec)

def _run_cmd(cmd, out, spec=None):
    import threading
    logf = f"/tmp/gw_{spec['job']}.ndjson" if spec else "/tmp/gw_x.ndjson"
    import threading as _th
    t = threading.Thread(target=_report_progress, args=(spec['job'], logf), daemon=True)
    t.start()
    r = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=1800)
    ok = os.path.exists(out) and os.path.getsize(out) > 1000
    # odd-dimension fix: preset mixed-aspect bisa hasilkan lebar/tinggi ganjil → retry +2
    import re as _re
    cmd2 = cmd
    for _att in range(3):
        if ok: break
        outp = r.stdout + r.stderr
        if "even dimensions" in outp:
            m = _re.search(r"--(?:resolution|height) (\d+)", cmd2)
            if not m: break
            h2 = int(m.group(1)) + 1
            tok = ("--resolution" if "--resolution" in cmd2 else "--height") + " " + m.group(1)
            cmd2 = cmd2.replace(tok, tok.rsplit(" ", 1)[0] + f" {h2}")
            r = subprocess.run(["bash", "-c", cmd2], capture_output=True, text=True, timeout=1800)
            ok = os.path.exists(out) and os.path.getsize(out) > 1000
            print(f"[{time.strftime('%H:%M:%S')}] odd-dims retry h={h2} → {'OK' if ok else 'gagal lagi'}", flush=True)
        elif "HTTP 5" in outp or " 502" in outp:
            time.sleep(15)
            r = subprocess.run(["bash", "-c", cmd2], capture_output=True, text=True, timeout=1800)
            ok = os.path.exists(out) and os.path.getsize(out) > 1000
            print(f"[{time.strftime('%H:%M:%S')}] CF 5xx retry → {'OK' if ok else 'gagal'}", flush=True)
        elif "Audio source missing" in outp and "--no-audio" not in cmd2:
            # preset embed audio internal AM (amproj:) yang gak bisa diambil publik → silent render
            cmd2 = cmd2.replace(" --overwrite", " --no-audio --overwrite", 1)
            r = subprocess.run(["bash", "-c", cmd2], capture_output=True, text=True, timeout=1800)
            ok = os.path.exists(out) and os.path.getsize(out) > 1000
            print(f"[{time.strftime('%H:%M:%S')}] audio-missing fallback (--no-audio) → {'OK' if ok else 'gagal'}", flush=True)
        else:
            break
    return ok, out, (r.stdout + r.stderr)[-800:] if not ok else ""

def selfupdate():
    # SELFUPDATE: cek versi worker di gateway; kalau beda, download + restart diri sendiri
    try:
        r = subprocess.run(["curl", "-s", "-m", "30", "-H", f"X-Worker-Token: {TOKEN}",
                            GW + "/workerscript"], capture_output=True, timeout=40)
        new = r.stdout.decode()
        cur = open("/proc/self/cmdline").read().split(chr(0))[0]  # noqa — path exe
        try:
            mine = open(os.path.abspath(__file__)).read()
        except Exception:
            return
        if new.strip() and len(new) > 500 and new != mine and "def main" in new:
            open(os.path.abspath(__file__), "w").write(new)
            print(f"[{time.strftime('%H:%M:%S')}] SELFUPDATE: script baru terdeteksi → restart", flush=True)
            os.execv(sys.executable, [sys.executable] + sys.argv)
    except Exception as e:
        pass

def main():
    log = lambda m: print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)
    log(f"worker {NAME} → {GW} [v2-selfupdate]")
    up = 0
    while True:
        up += 1
        if up % 60 == 0:   # tiap ~5 menit cek update
            selfupdate()
        j = req("/work/claim")
        if j.get("error"):
            log(f"poll err: {j['error'][:120]}")
        if j.get("job"):
            spec = j["job"]
            log(f"claim {spec.get('job') or spec.get('id')} h={spec.get('height')} res={spec.get('resolution')} fps={spec.get('fps')}")
            ok, out, err = render(spec)
            if ok:
                raw = open(out, "rb").read()
                sa = spec.get("save_as", ""); resp = req(f"/work/done?job={spec.get('job') or spec.get('id')}&ok=1&save_as={sa}", raw=raw)
                log(f"done {spec['job']} ({len(raw)} bytes) → {resp}")
                os.remove(out)
            else:
                req("/work/done", data={"job": spec.get("job") or spec.get("id"), "ok": 0, "err": err})
                try: os.remove(out)
                except Exception: pass
                log(f"FAILED {spec['job']}: {err[:120]}")
        else:
            time.sleep(5)

if __name__ == "__main__":
    main()
