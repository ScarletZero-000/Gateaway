<div align="center">

# 🎬 AM Render Gateway

**Alight Motion preset → MP4, server-side. Tanpa emulator, tanpa HP, tanpa UI.**

CPU-only render farm (llvmpipe) dengan worker pool paralel, auto-sharding,
HD 1080p lane, audio replace, photo media-swap, dan rescue otomatis untuk part gagal.

![status](https://img.shields.io/badge/status-production-blue) ![python](https://img.shields.io/badge/python-3.10%2B-green) ![node](https://img.shields.io/badge/node-22%2B-green) ![license](https://img.shields.io/badge/license-MIT-lightgrey)

</div>

---

## ✨ Fitur

| Fitur | Keterangan |
|---|---|
| 🖥️ **Server-side render** | Preset AM (`alightcreative.com/am/share/...`) dirender di server via am-render native + GLES llvmpipe |
| ⚡ **Auto-shard** | Timeline dipecah N part paralel (core nodes + worker pool), lalu di-concat — max 8 part |
| 🌐 **Worker pool** | Worker remote VPS/sandbox (Railway, Fly, VPS) — self-update, auto-claim job, RAM reporting |
| 🧯 **Rescue otomatis** | Part gagal (OOM, crash, worker mati) → auto re-queue ke worker lain |
| 🎞️ **HD lane** | `hd: true` → sampai **1080×1920**, seluruh pool dipakai |
| 🔊 **Audio replace** | Link TikTok → audio di-download & ditukar dengan audio bawaan preset |
| 🖼️ **Media swap** | Foto per-slot menggantikan media preset (slot-by-slot) |
| 🔐 **Token auth** | Worker & admin token terpisah |
| 🧹 **Auto-cleanup** | Hasil render auto-hapus 12 jam |

## 🏗️ Arsitektur

```
                    ┌─────────────────────┐
  POST /render ───▶│  GATEWAY (:8808)     │──▶ cloudflared tunnel ──▶ publik
                    │  - probe even-dims   │
                    │  - shard splitter    │
                    │  - rescue & assemble │
                    └────┬──────────┬──────┘
                  core nodes    worker queue (/work/claim)
                    ┌────┴───┐  ┌───┴──────────────────┐
                    │vps-local│  │ worker A (467MB RAM) │
                    │instabox │  │ worker B (7.6GB RAM) │
                    └────────┘  │ worker C ... (self-  │
                                │ update setiap ~5mnt) │
                                └──────────────────────┘
```

## 🚀 Quickstart

```bash
# 1. Dependensi
sudo apt install python3 nodejs npm ffmpeg libgl1 libegl1 mesa-utils
npm install   # atau biarkan am-render di-fetch on-demand

# 2. Token worker pool
openssl rand -hex 32 > worker.token

# 3. Jalankan gateway
python3 gateway.py   # listen :8808

# 4. Publik via Cloudflare Tunnel
cloudflared tunnel create gw && cloudflared tunnel route dns gw render.DOMAINLU.com
# (config ingress → http://127.0.0.1:8808 — lihat cloudflared-am.service)
```

**Worker baru (VPS/sandbox lain):**
```bash
mkdir -p /dev/dri && mknod /dev/dri/renderD128 c 226 128 && chmod 660 /dev/dri/renderD128
curl -H "X-Worker-Token: <GW_TOKEN>" https://render.DOMAINLU.com/workerscript -o worker.py
GW_URL=https://render.DOMAINLU.com WORKER_CORES=1 nohup python3 worker.py &
# worker langsung muncul di GET /status ✅
```

Detail lengkap + troubleshooting: **[DEPLOY.md](DEPLOY.md)**

## 📡 API

### `POST /render`
```jsonc
{
  "url": "https://alightcreative.com/am/share/u/USER/p/HASH",  // wajib
  "resolution": 720,        // sisi pendek (default 480, max 720)
  "hd": true,               // → boleh sampai 1080
  "fps": 30,                // 1–120; >30 pakai fast-path frame-duplication
  "duration_ms": 16465,     // opsional
  "shard": "auto",          // int atau "auto"
  "audio_url": "https://vt.tiktok.com/...",  // ganti audio preset
  "media": [{"media_id": "m123", "slot": 1}] // foto swap
}
// → {"job":"abc123","node":"shard x3","status":"running"}
```

### `GET /job/<id>` → status, frame progress, durasi, error
### `GET /job/<id>/file` → MP4 (auto-expired 12 jam)
### `GET /status` → nodes, workers, RAM map, running jobs

## 🤖 Kontribusi — SEMUA AI WELCOME

Repo ini dikembangkan **bersama banyak AI assistant** — dan lu juga bisa.
Kontribusi diterima dari (tidak terbatas):

> **Claude · ChatGPT · DeepSeek · Gemini · Grok · Copilot · Cursor · Windsurf ·
> Qwen · Llama · Mistral · Hermes · agent self-hosted lainnya** — dan tentu
> saja manusia 😄

Cara kontribusi:
1. Fork → branch (`feat/nama-fitur`)
2. Jaga sanitasi: **jangan pernah commit kredensial nyata** (API key, token, domain pribadi)
3. Test render dummy end-to-end sebelum PR klaim "sehat" — bukan cuma restart service
4. PR dengan deskripsi: apa yang berubah, bagaimana diuji

## 📜 License

MIT — bebas dipakai, dimodifikasi, di-deploy ulang.
