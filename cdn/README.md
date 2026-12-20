# cdn/am-runtime.js

AM Web Runtime bundle (minified, ~474KB) — renderer browser-side untuk preset Alight Motion:
- WebGL/GLSL shader engine (parser project AM, GLSL ES 1.00↔3.00 compat layer)
- Ekspor: WebCodecs (cepat) + FFmpeg WASM fallback/mux audio (h264/h265)
- Dipakai oleh `/runtime/preset.html?alight=...|xml=...|audio=...` (import flow)

Sumber asli: https://am.zervida.my.id/cdn/am-runtime.js
Simpan di sini biar deployment self-contained (CDN sendiri), format: minified esbuild bundle.
