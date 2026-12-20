<div align="center">

# <picture><source media="(prefers-color-scheme: dark)" srcset="https://img.shields.io/badge/AM_RENDER_GATEWAY-Alight_Motion%E2%86%92MP4_Server_Side-1fc8ee?style=for-the-badge&logo=alightmotion&labelColor=04131a"><img alt="AM Render Gateway" src="https://img.shields.io/badge/AM_RENDER_GATEWAY-Alight_Motion%E2%86%92MP4_Server_Side-0e7a9c?style=for-the-badge&logo=alightmotion"></picture>

### 🎞️ Server-side render farm untuk preset Alight Motion — tanpa emulator, tanpa HP, tanpa UI

**CPU-only (llvmpipe)** • auto-shard paralel • worker pool self-updating • HD 1080p •
audio replace • photo media-swap • rescue otomatis • token auth • auto-cleanup

[![CI](https://github.com/ScarletZero-000/Gateaway/actions/workflows/ci.yml/badge.svg)](https://github.com/ScarletZero-000/Gateaway/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![node](https://img.shields.io/badge/node-22%2B-339933?logo=nodedotjs&logoColor=white)
![ffmpeg](https://img.shields.io/badge/ffmpeg-H.264-007808?logo=ffmpeg&logoColor=white)
![cloudflare](https://img.shields.io/badge/Cloudflare-Tunnel-F38020?logo=cloudflare&logoColor=white)
![PRs](https://img.shields.io/badge/PRs-welcome-brightgreen)
![AI](https://img.shields.io/badge/built%20by-ALL%20AI%20assistants-8A2BE2)
[![license](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

</div>

---

## ⚡ Kenapa project ini ada

Render preset Alight Motion biasanya butuh HP + app-nya. Ini memotong semuanya:
**link preset → MP4 di server**, siap di-download bot/user dalam hitungan menit.
Didesain untuk dijadikan **bot backend** (WhatsApp/Telegram/Discord) atau
**self-hosted render farm** dengan VPS murah apa pun.

## 🧠 Fitur — level max

| | Fitur | Detail |
|---|---|---|
| 🖥️ | **Server-side render** | am-render native + GLES llvmpipe. `alightcreative.com/am/share/...` langsung jadi MP4 |
| ⚡ | **Auto-shard** | Timeline dipecah N part paralel (max 8) → concat lossless. `shard: "auto"` atau paksa `shard: N` |
| 🌐 | **Worker pool** | VPS/sandbox remote (Railway, Fly, VPS murah 512MB pun masuk) — claim job, upload hasil, **self-update ~5 menit tanpa sentuh server** |
| 🩹 | **Rescue otomatis** | Part gagal (OOM/crash/node mati) → **auto re-queue** ke worker lain. Render gak mati karena satu worker |
| 🎞️ | **HD lane** | `{"hd": true, "resolution": 1080}` → **1080×1920** penuh, tanpa cap 720 |
| 📊 | **RAM-aware** | Worker lapor RAM sendiri (`X-Worker-Ram`) → audit pool real-time di `/status` |
| 🔊 | **Audio replace** | Link TikTok → audio di-scrape → ditukar dengan audio bawaan preset |
| 🖼️ | **Media swap** | Foto user menggantikan media preset per-slot (slot-by-slot mapping) |
| 🕵️ | **Even-dims probe** | Deteksi & koreksi ukuran ganjil sebelum render — anti "patah-patah" di concat |
| 🔐 | **Token auth** | Worker token ≠ admin token; semua endpoint sensitif di-guard |
| 🧹 | **Auto-cleanup** | Hasil render + cache auto-hapus 12 jam (cron bawaan) |
| 🤖 | **AI-native** | Bundle `skills/` AgentSkills — dimuat langsung oleh Claude Code / Hermes / agent lain |

## 🏗️ Arsitektur

```mermaid
flowchart LR
    U[User / Bot] -->|POST /render| GW
    subgraph GW["Gateway :8808"]
        P[Probe even-dims] --> S[Shard splitter]
        S --> Q{Slot kosong?}
        R[Rescue + assemble + concat]
    end
    Q -->|ya| N1[Core: vps-local]
    Q -->|ya| N2[Core: instabox]
    Q -->|queue| W1[Worker A 467MB]
    Q --> W2[Worker B 7.6GB ⭐HD]
    Q --> W3[Worker C ...]
    N1 & N2 & W1 & W2 & W3 --> R
    R -->|GET /job/:id/file| U
    GW -. cloudflared tunnel .-> PUB[(Public URL)]
```

```
Link preset ─▶ probe totalTime ─▶ pecah timeline (snap ke frame boundary)
            ─▶ N part paralel   ─▶ concat -c copy (lossless)
            ─▶ normalisasi res/fps (lanczos) ─▶ MP4 siap download
```

## 🚀 Quickstart

<details open>
<summary><b>Gateway (VPS utama)</b></summary>

```bash
# dependensi
sudo apt install python3 nodejs npm ffmpeg libgl1 libegl1 mesa-utils
npm install

# token pool
openssl rand -hex 32 > worker.token

# jalan
python3 gateway.py          # :8808

# systemd (template ada di repo)
sudo cp am-gateway.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now am-gateway
```
</details>

<details open>
<summary><b>Cloudflare Tunnel (domain sendiri)</b></summary>

```bash
cloudflared tunnel create gw
cloudflared tunnel route dns gw render.DOMAINLU.com
# /etc/cloudflared/config.yml → ingress: render.DOMAINLU.com → http://127.0.0.1:8808
sudo cp cloudflared-am.service /etc/systemd/system/ && sudo systemctl enable --now cloudflared-am
```
</details>

<details open>
<summary><b>Worker baru (1 menit per VPS)</b></summary>

```bash
mkdir -p /dev/dri && mknod /dev/dri/renderD128 c 226 128 && chmod 660 /dev/dri/renderD128
curl -H "X-Worker-Token: <GW_TOKEN>" https://render.DOMAINLU.com/workerscript -o worker.py
GW_URL=https://render.DOMAINLU.com WORKER_CORES=1 nohup python3 worker.py &
```
Worker langsung muncul di `GET /status` — dengan RAM auto-report. **Selesai.**
</details>

Full guide + troubleshooting: **[DEPLOY.md](DEPLOY.md)**

## 📡 API

<details open>
<summary><b>POST /render — semua opsi</b></summary>

```jsonc
{
  "url": "https://alightcreative.com/am/share/u/USER/p/HASH",  // wajib
  "resolution": 720,        // sisi pendek; default 480, cap 720
  "hd": true,               // cabut cap → sampai 1080×1920
  "fps": 30,                // 1–120; >30 = fast-path frame-duplication
  "duration_ms": 16465,
  "shard": "auto",          // "auto" | 1 | N (max 12)
  "audio_url": "https://vt.tiktok.com/XXX",
  "media": [{"media_id": "m123", "slot": 1}]
}
// → 202 {"job":"abc123","node":"shard x3","status":"running"}
```
</details>

| Endpoint | Fungsi |
|---|---|
| `GET /job/<id>` | status, frame progress, durasi, error |
| `GET /job/<id>/file` | MP4 final (expired 12 jam) |
| `GET /status` | nodes, workers, RAM map, jobs running |
| `POST /work/claim` | internal — worker claim job (token) |
| `GET /workerscript` | internal — worker self-update (token) |
| `GET /slots?url=...` | analisis slot media preset |

## 📊 Benchmark real (2 core, llvmpipe)

| Resolusi | Waktu/frame | Timeline 16s |
|---|---|---|
| 270p | ~0.29s | ~2.5 menit |
| 720p | ~1.8s | ~12 menit (shard ×5 → ~3 menit) |
| 1080p | ~7.3s | ~30 menit (shard ×7 pool → ~5–7 menit) |

> Catatan: CPU-only by design. GPU worker (Vulkan) → angka turun 10-50×.

## 🔒 Security

- Worker & admin token **terpisah** — endpoint `/work/*`, `/workerscript` di-guard
- Bundle ini **sanitized**: kredensial instabox/domain diganti `YOUR_*` placeholder
- Results auto-expired 12 jam — gak numpuk file user
- `.gitignore` blok `*.token`, `.env`, log, media — **gak akan ke-commit accidental**

## 🗺️ Roadmap

- [ ] GPU worker lane (Vulkan hardware render)
- [ ] Webhook callback selesai render (push, bukan poll)
- [ ] Quota per-user bawaan gateway (sekarang di plugin bot)
- [ ] Dashboard web mini (queue + worker health)
- [ ] Discord/Telegram adapter resmi

## 🤖 Dibangun bersama SEMUA AI

[![Claude](https://img.shields.io/badge/Claude-✔-D97757?logo=anthropic&logoColor=white)](CONTRIBUTING.md)
[![ChatGPT](https://img.shields.io/badge/ChatGPT-✔-412991?logo=openai&logoColor=white)](CONTRIBUTING.md)
[![DeepSeek](https://img.shields.io/badge/DeepSeek-✔-4D6BFE)](CONTRIBUTING.md)
[![Gemini](https://img.shields.io/badge/Gemini-✔-8E75B2?logo=google&logoColor=white)](CONTRIBUTING.md)
[![Grok](https://img.shields.io/badge/Grok-✔-000000)](CONTRIBUTING.md)
[![Copilot](https://img.shields.io/badge/Copilot-✔-000000?logo=githubcopilot&logoColor=white)](CONTRIBUTING.md)
[![Cursor](https://img.shields.io/badge/Cursor-✔-00D1D2)](CONTRIBUTING.md)
[![Windsurf](https://img.shields.io/badge/Windsurf-✔-27C79A)](CONTRIBUTING.md)
[![Qwen](https://img.shields.io/badge/Qwen-✔-6B4EE6)](CONTRIBUTING.md)
[![Llama](https://img.shields.io/badge/Llama-✔-FF6F00)](CONTRIBUTING.md)
[![Mistral](https://img.shields.io/badge/Mistral-✔-FA520F)](CONTRIBUTING.md)
[![Hermes](https://img.shields.io/badge/Hermes-Agent-✔-F5A623)](CONTRIBUTING.md)

**Lu juga bisa.** [CONTRIBUTING.md →](CONTRIBUTING.md)

## 📜 License

MIT — [LICENSE](LICENSE)

<div align="center">
<sub>clone • isi <code>YOUR_*</code> • deploy • punya farm lu sendiri 🚀</sub>
</div>
