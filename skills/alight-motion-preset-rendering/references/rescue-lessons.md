# AM Render — Rescue & Infra Lessons (2026-12-12)

## Box limits (WAJIB cek sebelum dispatch)
- maglev (66.33.22.251): 32 core tapi `memory.max` = **1GB** → 720p60 23-layer = OOM SIGKILL. Demote via `.env WORKER_CORES=1` (worker.py baca `WORKER_CORES` env, fallback cpu_count).
- Box 2c/467MB (240/248/252): SANGGUP 720p60 (~3.5 mnt/part) tapi 2 render paralel per box = OOM. MAX 1 render per box RAM kecil.
- Routing job berat: JANGAN by core count. RAM yang menentukan. Semua worker eligible, maglev exclude via WORKER_CORES.

## Engine cache (render dari XML saat link AM bermasalah)
- Cache: `/opt/amr/.am-render-cache/projects/<id>/{project.xml,project.json,media/}`
- Media cache key = **sha256(URL) TRUNCATED 24 hex char** (bukan full 64!), file di `projects/<id>/media/`
- Audio `amproj:<name>.mp4` = media URL Zervida `/api/link/<preset>/media/<name>.mp4?user=<uid>`
- Audio offset dalam part = identifikasi via cross-correlation audio (numpy dot, stride 400 @8kHz) vs audio full

## SSH ke worker boxes
- Render remote WAJIB `nohup bash -c '...' > log 2>&1 &` — ssh foreground sering "Connection closed by remote host" → render kepotong diam-diam
- Box 2c kadang drop ssh; selalu verifikasi FILE hasil, jangan percaya launch echo
- Acela/sakura (rep-582c1708): cred tidak berlaku — kalau mati butuh cred baru dari user

## Gateway bugs yang pernah terjadi (jangan diulang)
- `cmd_str` UnboundLocalError di jalur part biasa: blok build command hilang saat patch. Rebuild: `NODE_VPS[2]` / `NODE_INSTABOX[2]` (template di index **[2]**, bukan [1] — list = ["bash","-c",tpl])
- Patch routing TANPA tes E2E = bencana. Ritual: patch → py_compile → restart → submit dummy job kecil (480p 1s) → cek done + file 200.
- Restart gateway = WORKER_QUEUE + specs in-memory HILANG. Jangan restart saat ada job queued. Parts bisa di-upload manual: `POST /work/done?job=<partid>&ok=1&save_as=results/part_<parent>_<partid>.mp4` raw mp4 + X-Worker-Token.
- Worker.py self-update (`v2-selfupdate`) bisa bikin race saat cek proses — tunggu sebelum pgrep.

## Upload part manual recipe
```bash
curl -X POST -H "X-Worker-Token: $(cat /opt/am-render/worker.token)" \
  -H "X-Worker-Name: manual-rescue" --data-binary @part.mp4 \
  "http://127.0.0.1:8808/work/done?job=<partid>&ok=1&save_as=/opt/am-render/results/part_<parent>_<partid>.mp4"
```
Concat order = urutan part ACCEPT log di requests.log (part N start = lihat ACCEPT).
