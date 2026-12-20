// Render preset AM dengan swap media (foto) + audio opsional
// node render-media.mjs <presetUrl> <mediaJsonFile|-> <audioFile|-> <out.mp4> [height] [fps] [startMs] [durationMs] [logFile]
// mediaJsonFile: JSON array [{slot:<index>, file:<path>}]
import { createAM } from 'am-render';
import { readFileSync } from 'fs';

const [url, mediaJson, audioFile, out, heightArg, fpsArg, startArg, durArg, logArg] = process.argv.slice(2);
if (!url || !out) { console.error('usage: node render-media.mjs <url> <mediaJson|-> <audio|-> <out> [height] [fps] [startMs] [durationMs] [logFile]'); process.exit(1); }

const am = createAM({ cacheDir: '/tmp/am-cache-media' });
try {
  const state = await am.waitReady(60000);
  await am.loadPreset(url);

  // swap media
  let swaps = [];
  if (mediaJson && mediaJson !== '-') {
    swaps = JSON.parse(readFileSync(mediaJson, 'utf8'));
    for (const s of swaps) {
      await am.applyMedia(s.slot, readFileSync(s.file));
    }
  }

  // audio
  if (audioFile && audioFile !== '-') {
    await am.setAudio(readFileSync(audioFile));
  }

  const opts = {
    outputFile: out,
    resolution: parseInt(heightArg || '480', 10),
    fps: parseInt(fpsArg || '30', 10),
    overwrite: true,
    audio: true,
  };
  if (startArg && startArg !== '-') opts.startMs = parseInt(startArg, 10);
  if (durArg && durArg !== '-') opts.durationMs = parseInt(durArg, 10);
  if (logArg && logArg !== '-') opts.logFile = logArg;

  const r = await am.renderVideo(opts);
  console.log(`MEDIA-RENDER-OK ${r.durationSec} ${r.width}x${r.height} ${r.sizeBytes}b swaps=${swaps.length}`);
} catch (e) {
  console.error('MEDIA-RENDER-ERR ' + (e && e.message || e));
  process.exit(1);
} finally {
  try { await am.close(); } catch {}
}
