// List media slots yang bisa diganti dari preset AM
// node media-slots.mjs <presetUrl>
import { createAM } from 'am-render';

const url = process.argv[2];
if (!url) { console.error('usage: node media-slots.mjs <presetUrl>'); process.exit(1); }

const am = createAM({ cacheDir: '/tmp/am-cache-media' });
try {
  const state = await am.waitReady(60000);
  await am.loadPreset(url);
  const slots = am.getMediaSlots();
  const out = slots.map(s => ({
    index: s.index, id: s.id, name: s.name, type: s.type,
    isReplaceable: s.isReplaceable,
  }));
  console.log(JSON.stringify({ slots: out }));
} catch (e) {
  console.error('SLOTS-ERR ' + (e && e.message || e));
  process.exit(1);
} finally {
  try { await am.close(); } catch {}
}
