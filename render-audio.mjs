// Render preset + ganti audio dari file lokal (untuk fitur audio TikTok)
// Usage: node render-audio.mjs <presetUrl> <audioFile> <out.mp4> [resolution] [fps] [startMs] [durationMs] [logFile]
import { createAM } from 'am-render';

const [url, audioFile, out, res, fps, startMs, durMs, logFile] = process.argv.slice(2);

const am = createAM({ cacheDir: '/tmp/am-cache-audio' });
try {
  await am.loadPreset(url);
  await am.setAudio(audioFile);
  const opts = {
    outputFile: out,
    resolution: res ? Number(res) : undefined,
    fps: Number(fps || 30),
    startMs: startMs ? Number(startMs) : 0,
    durationMs: durMs ? Number(durMs) : undefined,
    overwrite: true,
    audio: true,
    logFile: logFile || undefined,
  };
  const r = await am.renderVideo(opts);
  console.log(`AUDIO-RENDER-OK ${r.durationSec}s ${r.width}x${r.height} ${r.sizeBytes}b`);
} catch (e) {
  console.error('AUDIO-RENDER-FAIL', e?.message || e);
  process.exitCode = 1;
} finally {
  await am.close().catch(() => {});
}
