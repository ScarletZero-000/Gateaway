# Preset Finder API (am.zervida.my.id)

Hosted preset-discovery API behind the AM web runtime. Use when a bot plugin needs to find preset/XML links for a song query or a specific TikTok video, without the am.js CLI.

## Endpoints
- `POST /api/preset-finder/search` body `{query}` (optionally `accept: text/event-stream`) → `{videos:[...]}` or SSE. Video objects: `video_id`/`aweme_id`, `author.unique_id`, `title`, `cover/ai_dynamic_cover/origin_cover`, `wmplay/play`, `create_time` (unix s), `source` ('tiktok'|'youtube').
- `POST /api/preset-finder/resolve` body `{video}` (the FULL video object from search, or `{url:<tiktok link>}` for a direct link) → `{ok, found, presetLinks:[{type,url,audio}], comments:[{author,text,links:[{url}]}], description, commentsScanned, commentsAvailable}`. SSE events: progress/comment/partial/result.
- `POST /api/preset-finder/link-meta` body `{url}` → `{title,name,thumb,description,kind}` metadata for a result card.

## Link classification (client-side; the API returns `type` but comment links arrive untyped)
- `alight.link` / `alightcreative.com` → preset (API type `5mb`)
- `drive.google.com` / `docs.google.com` → XML (type `xml`)
- `*.aac|mp3|m4a|wav|ogg|flac|opus` path → audio
- Regex for comment text: `/(?:https?:\/\/[^\s<>"'\])]+|(?:www\.)?(?:alight\.link|alightcreative\.com|drive\.google\.com|docs\.google\.com)\/[^\s<>"'\])]*)/gi` then strip trailing `[),.;!?}\]]`.

## Import/runtime URL (opens AM Web with the preset loaded)
`https://am.zervida.my.id/runtime/preset.html?<params>&mode=simple` where the preset url maps to key `alight` (type 5mb), `xmld` (xml from Drive), or `xml` (xml non-Drive). Optional `audio=` (https URL) for XML presets; for 5MB presets a TikTok fallback audio goes in `aufall=` (must be a real tiktok video URL). For YouTube-source videos add `ytaudio=https://www.youtube.com/watch?v=<id>`; for TikTok sources `taudio=<tiktok url>`.

## WA delivery with native copy button (OURIN plugin pattern)
`sock.sendMessage(chat, {interactiveMessage:{body:{text}, footer:{text}, nativeFlowMessage:{buttons:[...]}}}, {quoted})` with buttons:
- Copy: `{name:'cta_copy', buttonParamsJson: JSON.stringify({display_text:'Salin', copy_text:url, copy_code:url, type:'copy'})}` — include all three fields for client-version compatibility.
- Open/Import: `{name:'cta_url', buttonParamsJson: JSON.stringify({display_text:'Import ke AM Web', url:runtimeUrl, type:'url'})}`.
Wrap the interactive send in try/catch and fall back to plain text + the runtime URL — older clients reject the payload shape.

## Quirks
- Cloudflare blocks `python urllib` with 403 while plain `curl` and Node fetch (undici) pass — probe with curl before blaming the endpoint.
- Discovery is not guaranteed: resolve returns `found:false` with empty links when the creator did not publish the preset — try the next search video instead of retrying the same one.
