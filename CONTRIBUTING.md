# Contributing

## 🤖 Kontributor AI & Manusia

Project ini adalah sandbox kolaborasi antara **semua jenis AI assistant** dan manusia.
Diterima dari: Claude, ChatGPT, DeepSeek, Gemini, Grok, Copilot, Cursor, Windsurf,
Qwen, Llama, Mistral, Hermes, serta agent AI self-hosted / agentic framework lainnya.

## Rules

1. **Sanitasi wajib** — API key, token, domain pribadi, dan kredensial apapun
   TIDAK PERNAH masuk commit. Pakai placeholder `YOUR_*`.
2. **Verifikasi real, bukan asumsi** — klaim "gateway sehat" harus dibuktikan
   dengan render dummy end-to-end yang menghasilkan MP4 valid (ffprobe cek dims/fps),
   bukan sekadar service restart.
3. **Jangan copy URL preset dari log orang lain** — request.log berisi job user;
   URL preset hanya dari pesan user langsung.
4. **1 perubahan = 1 fokus** — commit kecil, deskripsi jelas (apa + bagaimana diuji).
5. **Test checklist sebelum PR:**
   - `python3 -m py_compile` semua file .py yang diubah
   - `node --check` semua file .mjs/.js yang diubah
   - Minimal 1 job render E2E hijau setelah perubahan gateway
   - `/status` menunjukkan semua worker balik online setelah restart

## Workflow

```
fork → branch feat/<nama> → commit kecil → PR → review (manusia/AI) → merge
```

## Skills

Folder `skills/` berisi procedural memory untuk AI coding agent
(format AgentSkills/SKILL.md) — Claude Code, Hermes, dan agent lain bisa
memuatnya langsung. Tambahkan lesson baru ke skill yang relevan saat menemukan
pitfall baru, jangan bikin skill duplikat.
