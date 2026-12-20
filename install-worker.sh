#!/bin/bash
# AM worker installer v2 — curl -s <url>/install.sh | bash
C="\033[1;36m"; G="\033[1;32m"; Y="\033[1;33m"; RD="\033[1;31m"; D="\033[2m"; R="\033[0m"
step() { echo -e "${C}┌──────────────────────────────────────────┐${R}"; echo -e "${C}│ ▶ $1${R}"; echo -e "${C}└──────────────────────────────────────────┘${R}"; }
ok()   { echo -e "${G}  ✔ $1${R}"; }
info() { echo -e "${D}  $1${R}"; }
warn() { echo -e "${Y}  ⚠ $1${R}"; }
die()  { echo -e "${RD}  ✖ $1${R}"; exit 1; }
echo -e "${C}"
echo "   ╔═══════════════════════════════════════════╗"
echo "   ║   AM RENDER WORKER — INSTALLER v2.0       ║"
echo "   ║   gateway: YOUR-CF-TUNNEL-HOST  ║"
echo "   ╚═══════════════════════════════════════════╝"
echo -e "${R}"
HOSTN=$(hostname)

for i in 1 2 3 4 5; do
  while fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1; do echo "apt lock dipakai proses lain, tunggu 10s..."; sleep 10; done
  step "1/5 · DEPENDENCIES (apt)"
apt-get update -qq >/dev/null 2>&1 && break
  sleep 5
done
apt-get install -y -qq --fix-missing curl xz-utils build-essential python3 pkg-config ffmpeg libegl1 libgles2 libegl-dev libgles-dev libegl-mesa0 libgl1-mesa-dri >/dev/null || apt-get install -y -qq curl xz-utils build-essential python3 pkg-config ffmpeg libegl1 libgles2 libegl-dev libgles-dev libegl-mesa0 libgl1-mesa-dri
step "2/5 · NODE RUNTIME"
[ "$(ok "Node $(node --version)" 2>/dev/null | grep -oE '[0-9]+' | head -1 | awk '{print $1>=24}')" = "1" ] || {
  curl -sL https://nodejs.org/dist/v24.11.1/node-v24.11.1-linux-x64.tar.gz | tar xz -C /usr/local --strip-components=1
}
ok "Node $(node --version)"
step "3/5 · ENGINE AM-RENDER v0.2.0"
mkdir -p /opt/amr /opt/amr-src
[ -d /opt/amr/node_modules/am-render ] || {
  curl -sL https://am.zervida.my.id/downloads/am-render-0.2.0.tgz -o /tmp/amr.tgz
  tar xzf /tmp/amr.tgz -C /tmp && cp -r /tmp/package/* /opt/amr-src/
  cd /opt/amr && [ -f package.json ] || npm init -y >/dev/null
  cp -r /opt/amr-src ./amr-pkg && npm install ./amr-pkg @napi-rs/canvas >/dev/null 2>&1
  npx am-render setup >/dev/null 2>&1 || true
  npx am-render doctor || { echo "✖ DOCTOR GAGAL — engine tidak sehat"; exit 1; }
}
step "4/5 · WORKER SCRIPT"
mkdir -p /opt/am-worker
curl -s "$GW/workerscript" -H "X-Worker-Token: $TOKEN" -o /opt/am-worker/worker.py
cat > /opt/am-worker/worker.py <<'PYEOF'
#!/usr/bin/env python3
"""Worker render node — pasang di VPS tambahan.
Poll gateway → claim job → render lokal (am-render) → upload MP4 balik.
Jalan sebagai systemd service. Gak butuh port terbuka / SSH keluar-masuk.
"""
import json, os, subprocess, sys, time, urllib.request

GW = os.environ.get("GW_URL", "https://YOUR-CF-TUNNEL-HOST")
TOKEN = os.environ.get("GW_TOKEN", "")
NAME = os.environ.get("WORKER_NAME", os.uname().nodename[:20])
AMDIR = os.environ.get("AM_DIR", "/opt/amr")
NODEBIN = os.environ.get("NODE_BIN", "/usr/local/bin")

def req(path, data=None, raw=None, method=None, ctype="application/json"):
    url = GW + path
    body = None
    headers = {"X-Worker-Token": TOKEN, "X-Worker-Name": NAME}
    if data is not None:
        body = json.dumps(data).encode(); headers["Content-Type"] = ctype
    elif raw is not None:
        body = raw; headers["Content-Type"] = "application/octet-stream"
    r = urllib.request.Request(url, data=body, headers=headers, method=method or ("POST" if body else "GET"))
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        return {"error": str(e)}

def render(spec):
    out = f"/tmp/{spec['job']}.mp4"
    flags = ""
    if spec.get("duration_ms"): flags += f" --duration-ms {spec['duration_ms']}"
    if spec.get("resolution"): flags += f" --resolution {spec['resolution']}"
    else: flags += f" --height {spec.get('height', 480)}"
    cmd = (f"cd {AMDIR} && PATH={NODEBIN}:$PATH npx am-render '{spec['url']}' "
           f"--fps {spec.get('fps', 30)} {flags} --overwrite -o {out}")
    r = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=7200)
    ok = os.path.exists(out) and os.path.getsize(out) > 1000
    return ok, out, (r.stdout + r.stderr)[-800:] if not ok else ""

def main():
    log = lambda m: print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)
    log(f"worker {NAME} → {GW}")
    while True:
        j = req("/work/claim")
        if j.get("job"):
            spec = j["job"]
            log(f"claim {spec['job']} h={spec.get('height')} res={spec.get('resolution')} fps={spec.get('fps')}")
            ok, out, err = render(spec)
            if ok:
                raw = open(out, "rb").read()
                resp = req(f"/work/done?job={spec['job']}&ok=1", raw=raw)
                log(f"done {spec['job']} ({len(raw)} bytes) → {resp}")
                os.remove(out)
            else:
                req("/work/done", data={"job": spec["job"], "ok": 0, "err": err})
                log(f"FAILED {spec['job']}: {err[:120]}")
        else:
            time.sleep(5)

if __name__ == "__main__":
    main()
PYEOF
step "5/5 · SERVICE (auto-start)"
cat > /etc/systemd/system/am-worker.service <<UNITEOF
[Unit]
Description=AM Render Worker
After=network.target
[Service]
Environment=GW_URL=https://YOUR-CF-TUNNEL-HOST
Environment=GW_TOKEN=84dda1a83024c66217cba3f1cfd9838e
Environment=AM_DIR=/opt/amr
ExecStart=/usr/bin/python3 /opt/am-worker/worker.py
Restart=always
RestartSec=10
[Install]
WantedBy=multi-user.target
UNITEOF
# pakai python3 sistem; kalau tidak ada, binary node installer:
which python3 >/dev/null || ln -sf /usr/bin/python3 /usr/local/bin/python3
if [ -d /run/systemd/system ]; then
  info "mode: systemd"
  systemctl daemon-reload && systemctl enable --now am-worker
  sleep 2 && systemctl is-active am-worker && echo -e "${G}"
  systemctl is-active am-worker >/dev/null && echo "  ╔═══════════════════════════════════════╗" && echo "  ║  ✔ WORKER ONLINE — $HOSTN SIAP NUNGGAK JOB  ║" && echo "  ╚═══════════════════════════════════════╝" && echo -e "${R}"
else
  # container tanpa systemd: nohup + auto-restart loop + cron @reboot
  cat > /opt/am-worker/run.sh <<'RUNEOF'
#!/bin/bash
while true; do
  GW_URL=https://YOUR-CF-TUNNEL-HOST GW_TOKEN=$GW_TOKEN AM_DIR=/opt/amr python3 /opt/am-worker/worker.py
  sleep 10
done
RUNEOF
  chmod +x /opt/am-worker/run.sh
  pkill -f am-worker/worker.py 2>/dev/null
  GW_TOKEN=$TOKEN nohup /opt/am-worker/run.sh >/var/log/am-worker.log 2>&1 &
  ( crontab -l 2>/dev/null | grep -v am-worker/run.sh; echo "@reboot GW_TOKEN=$TOKEN /opt/am-worker/run.sh >>/var/log/am-worker.log 2>&1" ) | crontab -
  sleep 3 && pgrep -f am-worker/worker.py >/dev/null && echo -e "${G}"
  pgrep -f am-worker/worker.py >/dev/null && echo "  ╔═══════════════════════════════════════╗" && echo "  ║  ✔ WORKER ONLINE — $HOSTN (nohup mode)     ║" && echo "  ╚═══════════════════════════════════════╝" && echo -e "${R}" || { die "worker gagal start — cek /var/log/am-worker.log"; }
fi
