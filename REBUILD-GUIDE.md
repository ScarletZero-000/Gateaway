# REBUILD GUIDE — AM Render Gateway (untuk AI lain)

Salin proyek ini ke infrastruktur baru. Yang TIDAK ikut di backup:
kredensial (CF token, InstaBox key, Modal token, worker token) — buat/beli sendiri.
Jangan pernah taruh kredensial di source code atau backup publik.

## Arsitektur
Gateway HTTP (Python stdlib, tanpa dependency) di port 8808, distribusi job ke:
  1. vps-local  — engine am-render lokal
  2. instabox   — cloud machine (API + SSH token)
  3. modal-cpu  — serverless (Modal, opsional GPU T4)
  4. worker-pool — VPS tambahan yang poll job (pull model, gak butuh port terbuka)
Publik via Cloudflare Tunnel → domain.

## Step 1 — Engine render (setiap VPS yang mau render lokal)
Syarat: Node >= 24, ffmpeg, build tools.
    apt-get install -y curl xz-utils build-essential python3 pkg-config ffmpeg libegl1 libgles2 libegl-dev libgles-dev libegl-mesa0 libgl1-mesa-dri
    curl -sL https://nodejs.org/dist/v24.11.1/node-v24.11.1-linux-x64.tar.gz | tar xz -C /usr/local --strip-components=1
    curl -sL https://am.zervida.my.id/downloads/am-render-0.2.0.tgz -o /tmp/amr.tgz
    mkdir -p /opt/amr && tar xzf /tmp/amr.tgz -C /tmp && cp -r /tmp/package /opt/amr/amr-pkg
    cd /opt/amr && npm init -y && npm install ./amr-pkg @napi-rs/canvas && npx am-render setup
    npx am-render doctor   # HARUS 5/5 OK

PITFALL (pernah kena, wajib tau):
- npm install /path → symlink → module resolution dari dist GAGAL. Solusi: copy package jadi folder real (./amr-pkg) lalu npm install ./amr-pkg.
- Base image minim: curl, xz-utils, build-essential, EGL headers eksplisit.
- apt-get update dulu sebelum install (kalau tidak, install gagal).
- Jangan edit header file am.js (hash self-check invalid).

## Step 2 — Gateway
    cp gateway.py /opt/am-render/gateway.py
    python3 -c "import secrets; print(secrets.token_hex(16))" > /opt/am-render/worker.token
unit systemd am-gateway.service: ExecStart=/usr/bin/python3 /opt/am-render/gateway.py, Restart=always, RestartSec=5, enable --now.
Untuk InstaBox node: API key di ~/.hermes/secrets/instabox.apikey (machine id via API /v1/machines). Untuk Modal: modal setup + modal deploy am_modal.py.

## Step 3 — Cloudflare Tunnel (buat sendiri, jangan pakai punya orang)
1. Akun CF → Zero Trust → Tunnels → Create tunnel → copy token
2. DNS: CNAME subdomain → tunnel-id.cfargotunnel.com (proxied)
3. Ingress: subdomain → http://localhost:8808, catchall 404
4. cloudflared service systemd (pola sama seperti gateway)
URL publik = subdomain lu. GATEWAY TANPA AUTH — jangan sebar; kalau mau publik, tambahkan token check di gateway.py dulu.

## Step 4 — Worker di VPS tambahan
Satu baris per VPS:
    curl -s https://DOMAIN/install.sh | sudo bash
Worker poll /work/claim → render lokal → POST /work/done. Gak butuh port terbuka. Tiap worker = +1 slot paralel. Semua penuh = 503.

## API (ringkas)
POST /render  {url, height|resolution, fps, duration_ms} → 202 {job,node}
GET  /status  → node + slot
GET  /job/<id> → status/secs/file/err
GET  /work/claim (worker) · POST /work/done (worker)
Dimensi akhir harus genap (H.264); height ganjil ditolak 400.

## File penting di backup
gateway.py, worker.py, install-worker.sh, am_modal.py, am.js (milik IzzXd — JANGAN hapus header creator), GATEWAY-DOCS.md, REBUILD-GUIDE.md

## Performance reference (bench nyata)
480p30: vps 38s / instabox 31s / modal-cpu 55s
720p60: instabox 38 mnt (1388 frame)
270p→1080p ~16x waktu. 720p60 di 2-core VPS ~90 mnt.
