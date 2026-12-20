# AM Render Gateway — Full Deploy Guide (sandbox baru)

Gateway render Alight Motion → MP4, CPU-only (llvmpipe), dengan worker pool.
Ini bundle SANITIZED: kredensial diganti placeholder. Isi sendiri.

## Arsitektur
- gateway.py — HTTP server (POST /render, GET /job/<id>, /job/<id>/file, /status,
  /work/claim, /workerscript, /install.sh, /slots, /lockprank/audio)
- worker.py — remote worker (self-update dari gateway setiap ~5 menit,
  claim job via /work/claim, upload hasil via /work/done)
- am.js / media-slots.mjs / render-media.mjs / render-audio.mjs — renderer stack
  (Node + am-render native, llvmpipe CPU)
- shard: timeline dipecah N part → core nodes + worker pool paralel → concat
- HD lane: request {"hd": true, "resolution": 1080} → sampai 1080p, pool penuh
- RESCUE: part gagal auto re-queue ke worker lain

## 1. Dependensi (VPS Ubuntu 24.04)
- python3, node (rekomend: node 22+/26), ffmpeg, cloudflared
- npm i (dari package-lock.json) — atau `npm exec am-render` on-demand
- LibreGL/mesa: apt install libgl1 mesa-utils libegl1 — GLES via llvmpipe

## 2. Gateway
- Edit gateway.py: isi NODES (vps-local & optional instabox), instabox kredensial
  (YOUR_INSTABOX_API_KEY / MACHINE_ID / SSH_USER) kalau mau instabox; kalau tidak,
  hapus/biarkan node instabox — gateway jalan tanpa dia.
- Token pool: buat file worker.token (random hex 32). Gateway baca dari path yang
  dikonfigurasi (WORKER_TOKEN) — worker harus kirim X-Worker-Token yang sama.
- systemd: copy am-gateway.service → /etc/systemd/system/, sesuaikan User/WorkingDirectory,
  systemctl daemon-reload && systemctl enable --now am-gateway
- Gateway listen :8808 (cek konfigurasi listen di gateway.py)

## 3. Cloudflare Tunnel (domain lu sendiri)
- cloudflared tunnel create <nama>
- Config /etc/cloudflared/config.yml:
  tunnel: <TUNNEL_ID>
  credentials-file: /etc/cloudflared/<TUNNEL_ID>.json
  ingress:
    - hostname: render.DOMAINLU.com
      service: http://127.0.0.1:8808
    - service: http_status:404
- DNS: cloudflared tunnel route dns <nama> render.DOMAINLU.com
- systemd: copy cloudflared-am.service → edit ExecStart (tunnel run <nama>)
- Note: taruh domain di CF, proxy orange ON. Anti-bot: jangan set "Block AI bots"
  terlalu agresif — worker claim pakai curl plain.

## 4. Worker onboarding (tiap VPS worker baru)
SSH ke worker, lalu:
- mkdir /dev/dri 2>/dev/null; mknod /dev/dri/renderD128 c 226 128 2>/dev/null
  chmod 660 /dev/dri/renderD128; chown root:video /dev/dri/renderD128 (kalau ada group video)
  (butuh CAP_MKNOD — VPS umumnya lolos; Railway/Fly lolos)
- mkdir /opt/am-worker
- Simpan token: echo "<GW_TOKEN>" > /opt/am-worker/.gwtoken && chmod 600 /opt/am-worker/.gwtoken
- .env: GW_URL=https://render.DOMAINLU.com ; WORKER_CORES=1 (RAM <2GB)
- Ambil worker.py: curl -H "X-Worker-Token: <GW_TOKEN>" \
    https://render.DOMAINLU.com/workerscript -o /opt/am-worker/worker.py
- run.sh (loop restart):
  #!/bin/bash
  set -a; [ -f /opt/am-worker/.env ] && source /opt/am-worker/.env
  [ -f /opt/am-worker/.gwtoken ] && export GW_TOKEN=$(cat /opt/am-worker/.gwtoken); set +a
  cd /opt/am-worker
  while true; do AM_DIR=/opt/amr python3 /opt/am-worker/worker.py >> worker.log 2>&1; sleep 10; done
- chmod +x run.sh; nohup ./run.sh >/dev/null 2>&1 &
- Verifikasi: GET /status → worker muncul di "workers" + "ram" (RAM auto-report)

Atau pakai installer: curl -s https://render.DOMAINLU.com/install.sh | sudo bash
(cek dulu install-worker.sh / route install.sh di gateway — sesuaikan dengan domain baru)

## 5. Pakai
POST https://render.DOMAINLU.com/render  (JSON)
- wajib: url (link preset AM: alightcreative.com/am/share/u/USER/p/HASH)
- opsional: resolution (sisi pendek, default 480, max 720; hd:true → max 1080),
  fps (1-120; >30 → fast path duplikasi frame), duration_ms, shard (int/auto),
  audio_url (link tiktok utk ganti audio), media [{media_id, slot}]
- Respons: {"job":"<id>","node":"shard xN","status":"running"} → poll GET /job/<id>
  → done → GET /job/<id>/file (mp4). Hasil auto-hapus 12 jam.
- Quota plugin bot contoh: Lihat GATEWAY-DOCS.md + REBUILD-GUIDE.md

## 6. Ekspansi
- Worker tambah = tinggal onboarding (bagian 4). Pool = semua worker aktif.
- RAM tiap worker di-report (X-Worker-Ram) → tampil di /status (bagian "ram").
- Worker RAM <2GB: set WORKER_CORES=1 (hindari OOM di 720p60/1080p).
- HD 1080p CPU-only ≈ 7s/frame di 2 core — timeline panjang = pecah shard otomatis.
- auto-shard: nshard = free core + worker aktif, max 8 (bisa dipaksa shard:<N>).
- Hasil job: /opt/am-render/results, cleanup 12 jam (cron am-cleanup).
- Modal (bot WA) contoh: am_modal.py + lockprank (fitur prank terpisah, audio
  diserve gateway di /lockprank/audio).

## 7. Troubleshooting cepat
- Worker gak muncul di /status → cek token (X-Worker-Token) & GW_URL di .env
- Part failed → RESCUE otomatis; kalau semua part gagal: cek log node + ffprobe preset
- AttributeError 'list' — jangan edit cmd node jadi list/string campur
- render lambat = normal di CPU; naikkan worker, bukan resolusi
