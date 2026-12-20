# AM RENDER GATEWAY — FULL DOCS v2.0
Tanggal: 11 Des 2026 · URL: https://render.scarlettganteng.web.id · Port lokal: 8808

> ⚠️ URL ini PRIVATE — tanpa auth. Jangan disebar.
> Semua token ada di file `/opt/am-render/*.token` (chmod 600) — JANGAN dimasukkan ke kode yang ke-upload publik.

---

## 1. ARSITEKTUR

```
Bot user (.render)
      │  POST /render
      ▼
GATEWAY (VPS utama scarlett, 2c/7.4GB)
  am-gateway.service :8808  ←→  cloudflared-am.service (CF tunnel)
  - antrian job, enforcement publik, probe durasi XML
  - shard splitter + concat + validasi + rescue
  - audio TikTok otomatis (scraper omdown.site)
  - swap foto (applyMedia), penyimpanan hasil, auto-delete 12 jam
  - dashboard live GET /
      │  dispatch paralel
      ├── instabox (4c/8GB, remote via ssh instabox.sh, auto-wake)
      ├── vps-local (2c, render lokal via render-audio/render-media.mjs)
      └── WORKER POOL (pull-based, self-update otomatis):
            hermes-wb, acela (rep-ccd68a23), sakura (rep-582c1708)
            → poll GET /work/claim → render 1 part → POST /work/done (upload MP4)
```

Prinsip: **VPS utama = otak, VPS lain = tangan.** Semua state di gateway
(jobs.json, autosave 10 dtk). Worker mati/restart = tidak ada yang hilang.
Worker v1 di-skip gateway (kode lama crash saat claim).

---

## 2. ENDPOINTS

### 2.1 Render
`POST /render` — body JSON:
```json
{
  "url": "<link share Alight Motion>",
  "height": 480,
  "fps": 30,
  "duration_ms": 0,
  "shard": "auto",
  "audio_id": "013e3868e9",
  "audio_url": "https://vt.tiktok.com/...",
  "media": [
    {"slot": 1, "media_id": "m7720185a1"},
    {"slot": 2, "media_id": "mXXXXXXXXX"}
  ],
  "token": "<owner.token>"
}
```
- `height` atau `resolution` (height)
- `duration_ms` 0 = full (probe XML otomatis)
- `shard` "auto" / angka 1-12
- `audio_id` ATAU `audio_url` (opsional)
- `media` opsional (swap foto, urut slot)
- `token` opsional owner (bypass clamp)

Response: `202 {"job":"<id>","node":"shard x5","status":"running","parts":5}`
Error: `400` (body salah / audio gagal), `503` (SEMUA NODE PENUH).

**Enforcement publik** (tanpa token owner): height ≤720, fps ≤30,
shard default "auto" (cap = free_core + worker aktif 60 dtk, min 2 max 8,
hard bounds 2..12). Owner token = bebas.

### 2.2 Slot media (swap foto)
`GET /slots?url=<preset ter-urlencode>` →
```json
{"slots":[{"index":0,"id":"amproj:xxx.mp4","name":"...","type":"video","isReplaceable":true}]}
```
Cache 10 menit per preset. Slot 0 bisa video; foto biasanya mulai slot 1.
Script: `media-slots.mjs` (API engine: getMediaSlots).

### 2.3 Upload media (foto)
`POST /media/upload` — body raw jpg/png, 100B–20MB → `{"media_id":"mXXXXXXXXX"}`

### 2.4 Upload audio
`POST /audio/upload` — body raw MP3, 1KB–20MB → `{"audio_id":"<10-hex>"}`

### 2.5 Status & hasil
- `GET /job/<id>` — status, err, progress, frame, elapsed
- `GET /job/<id>/file` — download MP4 hasil (video/mp4)
- `GET /status` — node, worker lastseen, job running
- `GET /` — dashboard live (progress bar semua job)

### 2.6 Internal (X-Worker-Token)
- `GET /work/claim` + header `X-Worker-Name` / `X-Worker-Version`
- `POST /work/done?job=<id>&ok=1&save_as=<path>` (body = MP4)
- `POST /work/progress?job=&cur=&total=`
- `GET /audio/<id>` · `GET /media/<id>` · `GET /audiorender.mjs` · `GET /mediarender.mjs`
- `GET /workerscript` (worker self-update) · `GET /install.sh`

---

## 3. ALUR RENDER (INTERNAL)

1. **Probe durasi** — fetch `am.zervida.my.id/api/project-xml` → regex
   `totalTime="(\d+)"` (2x, ambil max). Probe gagal → full render tanpa flag.
   (am.js finder VARIATIF/ngawur — jangan dipakai.)
2. **Audio** — `audio_id` (prioritas) atau `audio_url`:
   scraper omdown.site (3-step browser flow: GET /id → POST next-action →
   GET /api/media/stream dengan cookie `om_sec`; IPv4; retry 6x karena
   token ke-lock ke IP egress dan VPS punya 2 WAN yang flapping).
   Fallback yt-dlp (kebanyakan IP datacenter diblokir TikTok).
3. **Even-dimensions** — probe 1 frame per preset (`--frame 100`), parse
   IHDR PNG, naikkan height sampai W×H genap semua (480→484/486).
   Dipaksa SAMA untuk semua part (anti patah di concat).
4. **Shard** — split frame-aligned (`fms=1000/fps`, snap start/end, min
   part 34ms). Audio di-slice per part. Part dikirim paralel.
5. **Worker** — claim → fetch audio/media → render via `render-audio.mjs`
   / `render-media.mjs` → upload balik → progress tiap 4 dtk via ndjson.
6. **Rescue** — part gagal/macet (>900s dispatched) → re-queue 1x id sama;
   parent fail hanya jika SEMUA part settled; stuck total >7200s.
7. **Concat** — validasi ffprobe tiap part (korup → rescue) → tunggu file
   stabil (ukuran tetap) → re-encode:
   `-f concat -vf "scale=WxH:force_original_aspect_ratio=decrease,pad=W:H:..." -r 30 -c:v libx264 -preset veryfast -crf 20 -c:a aac -b:a 128k`
   → retry 3x (8 dtk). ⚠️ BUG LAMA: `pad=` butuh `W:H` BUKAN `WxH`.
8. **Selesai** — MP4 di `/opt/am-render/results/<job>.mp4`, auto-hapus 12 jam
   (cron 30 mnt). Log: `/opt/am-render/requests.log` (event-only).

---

## 4. SWAP FOTO — ALUR BOT

```
1. User: .render <preset> <linkvt>
2. Bot: GET /slots?url=... → "Preset punya 11 foto, mau ganti? Kirim fotonya (urut)"
3. User kirim foto → bot POST /media/upload per foto → simpan media_id
4. Bot: POST /render {..., media:[{slot,media_id},...], audio_url / audio_id}
5. Poll /job/<id> → /job/<id>/file → kirim video
```
Engine API resmi: `getMediaSlots()` (isReplaceable) + `applyMedia(slot, Buffer)`.
Terbukti E2E: preset ATmYXsTOIB (12 slot), swap slot1=merah slot2=biru →
render 11.5s, warna terverifikasi di frame output.

---

## 5. FILE PENTING (VPS utama)

| Path | Fungsi |
|---|---|
| `/opt/am-render/gateway.py` | INTI semua (systemd `am-gateway`) |
| `/opt/am-render/worker.py` | v3 worker (self-update dari /workerscript) |
| `/opt/am-render/render-audio.mjs` | render + setAudio |
| `/opt/am-render/render-media.mjs` | render + applyMedia + setAudio |
| `/opt/am-render/media-slots.mjs` | getMediaSlots → JSON |
| `/opt/am-render/owner.token` / `worker.token` | [REDACTED], chmod 600 |
| `/opt/am-render/jobs.json` | persistensi job (autosave 10 dtk) |
| `/opt/am-render/results/` | MP4 hasil + part (TTL 12 jam) |
| `/opt/am-render/audio/` · `/opt/am-render/media/` | upload user |
| `/opt/am-render/requests.log` | event-only log |
| `~/.hermes/scripts/am-req-watch.sh` | watchdog event → Telegram (cron 1 mnt) |
| Engine | `/opt/am-render/node_modules/am-render` (obfuscated — orkestrasi saja) |
| Node 26 | `/home/agentuser/.hermes-prewarm-*/.../node-26...` (path EPHEMERAL — cek ulang) |

Worker remote: `/opt/am-worker/worker.py` + run.sh (token dari `.env`).
InstaBox: machine m_agrevxav62xssl66zmn4el4w74, ssh port 2222 (SSH token expired, render via cmd gateway).

## 6. CRON
- `am-gateway-request-watch` (1 mnt): event ACCEPT/REJECT/WORKER-DONE/FAIL/SEEN/RESCUE/FALLBACK/AUDIO-SCRAPER → Telegram
- `am-status-report` (15 mnt): laporan status
- `am-cleanup-12h` (30 mnt): hapus hasil >12 jam

## 7. TROUBLESHOOTING CEPAT

| Gejala | Sebab/Fix |
|---|---|
| `requires even dimensions` | probe even otomatis; muncul = probe gagal (cek CF 5xx) |
| concat `no packets` / moov | cek `/tmp/concatfail_<job>.log`; `pad=` harus `W:H` |
| `bad worker token` | token harus di `.env`, bukan inline di run.sh |
| `Link share Alight Motion tidak valid` | preset MATI — minta user share ulang |
| audio gagal download | omdown rate-limit/IP-flap → retry 6x otomatis; cek log `AUDIO-SCRAPER retry` |
| job hilang setelah restart | versi lama; sekarang jobs.json persist + `interrupted` |
| worker gak ke-detect | v1 di-skip by design; versi ≥v2 |

## 8. BENCHMARKS NYATA
- zXi3 (15.1s): shard x5 → 15.19s / 8MB ✓
- ATmYXsTOIB swap foto: 11.53s / 486x864 ✓
- Audio E2E (87be0f712a): 15.14s dengan musik TikTok ✓
- instabox 720p60 ≈ 38 mnt/job; VPS 2c ≈ 90 mnt @720p60
- omdown MP3 320k: ~499KB / video 21s, 1-2 attempt

## 9. MASIH PENDING
- PUSH GITHUB (nanti): full project, TAPI semua nilai private (domain, IP VPS,
  SSH instabox, semua token) diganti placeholder `<DOMAIN-ANDA>` dll +
  `.env.example`. .gitignore: *.token, results/, audio/, media/, node_modules/,
  jobs.json, log. Kredensial user diisi sendiri.
- InstaBox SSH token expired (auto-wake API masih jalan)
- 3 Railway VPS: caboose (password), 66.33.22.246/224 (connection reset)
- modal-cpu paused; CF credentials handoff = user buat sendiri
- BACKUP FULL PROJECT belum di-tar
