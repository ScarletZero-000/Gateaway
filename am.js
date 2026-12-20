/**
 * Alight Motion Izz Web Scraper & Renderer
 * Creator: IzzXd
 * Base: https://am.izzxd.my.id
 * Saluran: https://whatsapp.com/channel/0029VbDyL6d9RZAh3JjEM325
 * Note: pliss guys jangan di klaim 100% buatan lu, lu boleh kok modifikasi trs share lagi tapi tolong jangan ilangin header creator sama ch-nya
 */

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const readline = require('readline');
const axios = require('axios');
const FormData = require('form-data');
const AdmZip = require('adm-zip');
const os = require('os');
const child_process = require('child_process');

const _p = ["fJMupwGtP5IrlSHzB608x3nEdfsErTvFeMd081GnP5Ap", "w3XyVqs9w32RI6cD+GrEeJYnpgT4PsEolCOiAao8xw=="];
const _k = [0x4d, 0xa1, 0x17, 0xc3, 0x62, 0x9e, 0x0b, 0xf4];

function _ld() {
    const raw = Buffer.from(_p.join(''), 'base64');
    const out = Buffer.alloc(raw.length);
    for (let i = 0; i < raw.length; i++) out[i] = raw[i] ^ _k[i % _k.length];
    return out.toString('utf8');
}

function _hd() {
    try {
        const src = fs.readFileSync(__filename, 'utf8');
        const m = src.match(/^\s*\/\*\*[\s\S]*?\*\//);
        if (!m) return '';
        const keys = ['Creator:', 'Saluran:', 'Note:'];
        const lines = m[0].split('\n').map(l => l.replace(/^\s*\*?\s*/, '').replace(/\s+/g, ''));
        const pick = keys.map(k => lines.find(l => l.startsWith(k)));
        if (pick.some(x => !x)) return '';
        return crypto.createHash('sha256').update(pick.join('')).digest('hex');
    } catch (_) {
        return '';
    }
}

function _ck() {
    const h = _hd();
    if (!h || h !== _ld()) throw new Error('ctx invalid');
}

const CREATOR = 'IzzXd';
const SALURAN = 'https://whatsapp.com/channel/0029VbDyL6d9RZAh3JjEM325';
const BASE_URL = 'https://am.izzxd.my.id';
const DEFAULT_TIMEOUT = 30000;

function formatResult(startTime, data) {
    const duration = `${Date.now() - startTime}ms`;
    return {
        Creator: CREATOR,
        Saluran: SALURAN,
        time: duration,
        status: true,
        ...data
    };
}

function formatError(startTime, err) {
    const duration = `${Date.now() - startTime}ms`;
    let msg = (err && err.message) ? err.message : String(err);
    if (err && err.response && err.response.data) {
        if (typeof err.response.data === 'string') msg = err.response.data;
        else if (err.response.data.error) msg = err.response.data.error;
        else if (err.response.data.message) msg = err.response.data.message;
    }
    return {
        Creator: CREATOR,
        Saluran: SALURAN,
        time: duration,
        status: false,
        error: msg
    };
}

function escapeRegex(str) {
    return String(str || '').replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function detectImageExt(buf) {
    if (!buf || buf.length < 4) return '.png';
    if (buf[0] === 0xFF && buf[1] === 0xD8 && buf[2] === 0xFF) return '.jpg';
    if (buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4E && buf[3] === 0x47) return '.png';
    if (buf[0] === 0x47 && buf[1] === 0x49 && buf[2] === 0x46) return '.gif';
    if (buf[0] === 0x52 && buf[1] === 0x49 && buf[2] === 0x46 && buf[3] === 0x46) return '.webp';
    return '.png';
}

function bufferToDataUrl(buf, mime = 'image/png') {
    return `data:${mime};base64,${buf.toString('base64')}`;
}

async function resolveMediaBuffer(input) {
    if (!input) return null;
    if (Buffer.isBuffer(input)) return input;
    if (typeof input !== 'string') return null;
    const str = input.trim();
    if (str.startsWith('data:')) {
        const comma = str.indexOf(',');
        if (comma !== -1) {
            return Buffer.from(str.slice(comma + 1), 'base64');
        }
    }
    if (str.startsWith('http://') || str.startsWith('https://')) {
        const res = await axios.get(str, { responseType: 'arraybuffer', timeout: 30000 });
        return Buffer.from(res.data);
    }
    const cand1 = path.resolve(process.cwd(), str);
    if (fs.existsSync(cand1) && fs.statSync(cand1).isFile()) return fs.readFileSync(cand1);
    const cand2 = path.resolve(__dirname, str);
    if (fs.existsSync(cand2) && fs.statSync(cand2).isFile()) return fs.readFileSync(cand2);
    if (fs.existsSync(str) && fs.statSync(str).isFile()) return fs.readFileSync(str);
    return null;
}

async function apiRequest(endpoint, params = {}, options = {}) {
    _ck();
    const url = endpoint.startsWith('http') ? endpoint : `${BASE_URL}${endpoint}`;
    const conf = {
        timeout: options.timeout || DEFAULT_TIMEOUT,
        headers: {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
            'Referer': BASE_URL,
            ...(options.headers || {})
        },
        params: options.method === 'POST' ? undefined : params,
        data: options.method === 'POST' ? params : undefined,
        method: options.method || 'GET',
        responseType: options.responseType || 'json'
    };
    const res = await axios(url, conf);
    return res.data;
}

async function uploadToDirectHost(buffer, filename) {
    const fname = filename || `am_video_${Date.now()}.mp4`;

    try {
        const form = new FormData();
        form.append('file', buffer, { filename: fname, contentType: 'video/mp4' });
        const res = await axios.post('https://zass.in/api/upload', form, {
            headers: form.getHeaders(),
            timeout: 120000,
            maxBodyLength: Infinity,
            maxContentLength: Infinity
        });
        if (res.data && res.data.success && res.data.url) {
            return {
                provider: 'cdn.zass.in',
                url: res.data.url,
                originalUrl: res.data.url,
                filename: res.data.fileName || fname,
                size: res.data.size || buffer.length
            };
        }
    } catch (_) {}

    try {
        const form = new FormData();
        form.append('file', buffer, { filename: fname, contentType: 'video/mp4' });
        const res = await axios.post('https://api.jerexd.my.id/api/tools/upload-zass?apikey=izzmykey', form, {
            headers: form.getHeaders(),
            timeout: 120000,
            maxBodyLength: Infinity,
            maxContentLength: Infinity
        });
        const r = res.data?.result;
        if (r && r.success && r.url) {
            return {
                provider: 'cdn.zass.in',
                url: r.url,
                originalUrl: r.url,
                filename: r.fileName || fname,
                size: r.size || buffer.length
            };
        }
    } catch (_) {}

    try {
        const form = new FormData();
        form.append('file', buffer, { filename: fname, contentType: 'video/mp4' });
        const res = await axios.post('https://api.jerexd.my.id/api/tools/pone-uploader?apikey=izzmykey', form, {
            headers: form.getHeaders(),
            timeout: 120000,
            maxBodyLength: Infinity,
            maxContentLength: Infinity
        });
        if (res.data && res.data.result && res.data.result.Result_url) {
            return {
                provider: 'u.pone.rs',
                url: res.data.result.Result_url,
                originalUrl: res.data.result.Result_url,
                filename: fname,
                size: buffer.length
            };
        }
    } catch (_) {}

    try {
        const form = new FormData();
        form.append('file', buffer, { filename: fname, contentType: 'video/mp4' });
        const res = await axios.post('https://api.jerexd.my.id/api/tools/leopard-uploader?apikey=izzmykey', form, {
            headers: form.getHeaders(),
            timeout: 120000,
            maxBodyLength: Infinity,
            maxContentLength: Infinity
        });
        if (res.data && res.data.result && res.data.result.Result_url) {
            return {
                provider: 'leopard.hosting.pecon.us',
                url: res.data.result.Result_url,
                originalUrl: res.data.result.Result_url,
                filename: fname,
                size: buffer.length
            };
        }
    } catch (_) {}

    return null;
}

async function search(query, options = {}) {
    _ck();
    const t0 = Date.now();
    try {
        if (!query) throw new Error('Query pencarian wajib diisi');
        const trimmed = String(query).trim();
        const data = await apiRequest('/api/search', { q: trimmed, filter: 'preset' });
        const items = Array.isArray(data.items) ? data.items : [];
        return formatResult(t0, {
            query: trimmed,
            platform: data.platform || 'tiktok',
            total: items.length,
            cursor: data.cursor || null,
            hasMore: !!data.hasMore,
            items: items.map(it => ({
                id: it.id,
                platform: it.platform,
                url: it.url,
                title: it.title,
                author: it.author,
                thumb: it.thumb,
                duration: it.duration,
                views: it.views,
                music: it.music
            }))
        });
    } catch (e) {
        return formatError(t0, e);
    }
}

async function detail(presetTarget) {
    _ck();
    const t0 = Date.now();
    try {
        if (!presetTarget) throw new Error('Target preset wajib diisi (URL Alight/Drive atau nama XML)');
        const trimmed = String(presetTarget).trim();
        let data = null;

        if (trimmed.includes('drive.google.com')) {
            data = await apiRequest('/api/drive-xml', { url: trimmed });
        } else if (trimmed.includes('alightcreative.com') || trimmed.includes('alight.link')) {
            data = await apiRequest('/api/project-xml', { url: trimmed });
        } else if (trimmed.startsWith('http://') || trimmed.startsWith('https://')) {
            data = await apiRequest('/api/remote-xml', { url: trimmed });
        } else {
            const clean = trimmed.endsWith('.xml') ? trimmed : `${trimmed}.xml`;
            data = await apiRequest('/api/remote-xml', { url: `/preset/${encodeURIComponent(clean)}` });
        }

        if (!data || (!data.xml && !data.ok)) {
            throw new Error('Gagal mengekstrak detail XML preset');
        }

        const xml = data.xml || '';
        const titleMatch = xml.match(/<scene\b[^>]*\btitle="([^"]*)"/i);
        const widthMatch = xml.match(/<scene\b[^>]*\bwidth="([^"]*)"/i);
        const heightMatch = xml.match(/<scene\b[^>]*\bheight="([^"]*)"/i);
        const fpsMatch = xml.match(/<scene\b[^>]*\bfps="([^"]*)"/i);
        const totalTimeMatch = xml.match(/<scene\b[^>]*\btotalTime="([^"]*)"/i);

        const mediaList = [];
        const mediaRegex = /<media\b([^>]*)\/>/gi;
        let match;
        while ((match = mediaRegex.exec(xml)) !== null) {
            const attrs = match[1];
            const getAttr = (name) => {
                const m = attrs.match(new RegExp(`${name}="([^"]*)"`, 'i'));
                return m ? m[1] : '';
            };
            const uri = getAttr('uri');
            const filename = getAttr('filename') || uri;
            const type = getAttr('type');
            if (uri || filename) {
                const isAudio = type.startsWith('audio') || /\.(mp3|wav|m4a|aac|ogg)$/i.test(filename);
                const isVideo = type.startsWith('video') || /\.(mp4|mkv|webm)$/i.test(filename);
                mediaList.push({
                    uri,
                    filename,
                    title: getAttr('title') || filename,
                    type: type || (isAudio ? 'audio/mpeg' : (isVideo ? 'video/mp4' : 'image/png')),
                    duration: getAttr('duration') ? parseInt(getAttr('duration'), 10) : null,
                    size: getAttr('size') ? parseInt(getAttr('size'), 10) : null,
                    width: getAttr('width') ? parseInt(getAttr('width'), 10) : null,
                    height: getAttr('height') ? parseInt(getAttr('height'), 10) : null,
                    url: uri.startsWith('http') ? uri : `${BASE_URL}/preset/${encodeURIComponent(uri)}`
                });
            }
        }

        const fillImages = [];
        const fillRegex = /fillImage="([^"]*)"/gi;
        while ((match = fillRegex.exec(xml)) !== null) {
            if (match[1] && match[1] !== 'null.' && !fillImages.includes(match[1])) {
                fillImages.push(match[1]);
            }
        }

        const audioSources = [];
        const audioRegex = /<audio\b[^>]*\bsrc="([^"]*)"/gi;
        while ((match = audioRegex.exec(xml)) !== null) {
            if (match[1]) {
                audioSources.push({
                    src: match[1],
                    url: match[1].startsWith('http') ? match[1] : `${BASE_URL}/preset/${encodeURIComponent(match[1])}`
                });
            }
        }

        return formatResult(t0, {
            name: data.name || data.xmlName || 'project.xml',
            title: titleMatch ? titleMatch[1] : (data.title || data.name || 'Alight Motion Preset'),
            resolution: (widthMatch && heightMatch) ? `${widthMatch[1]}x${heightMatch[1]}` : null,
            fps: fpsMatch ? parseInt(fpsMatch[1], 10) : 60,
            durationMs: totalTimeMatch ? parseInt(totalTimeMatch[1], 10) : null,
            durationSec: totalTimeMatch ? (parseInt(totalTimeMatch[1], 10) / 1000).toFixed(2) : null,
            totalSlots: fillImages.length,
            imageSlots: fillImages,
            audioList: audioSources,
            mediaCount: mediaList.length,
            media: mediaList,
            packageZipUrl: data.packageZipUrl ? `${BASE_URL}${data.packageZipUrl}` : null,
            xmlLength: xml.length,
            xmlContent: xml
        });
    } catch (e) {
        return formatError(t0, e);
    }
}

async function getSlots(presetTarget) {
    _ck();
    const t0 = Date.now();
    try {
        const det = await detail(presetTarget);
        if (!det.status) throw new Error(det.error || 'Gagal membaca slot preset');

        const mediaMap = new Map();
        for (const m of det.media || []) {
            mediaMap.set(m.uri, m);
            if (m.filename) mediaMap.set(m.filename, m);
        }

        const slots = (det.imageSlots || []).map((uri, idx) => {
            const info = mediaMap.get(uri) || {};
            return {
                index: idx,
                id: uri,
                uri: uri,
                filename: info.filename || uri,
                title: info.title || uri,
                type: 'image',
                width: info.width || null,
                height: info.height || null,
                url: info.url || `${BASE_URL}/preset/${encodeURIComponent(uri)}`
            };
        });

        return formatResult(t0, {
            name: det.name,
            title: det.title,
            totalSlots: slots.length,
            slots,
            audioSlot: (det.audioList && det.audioList.length > 0) ? det.audioList[0] : null,
            allMedia: det.media
        });
    } catch (e) {
        return formatError(t0, e);
    }
}

async function finder(input) {
    _ck();
    const t0 = Date.now();
    try {
        if (!input) throw new Error('Link atau query pencarian wajib diisi');
        const trimmed = String(input).trim();

        if (trimmed.startsWith('http://') || trimmed.startsWith('https://')) {
            if (trimmed.includes('alightcreative.com') || trimmed.includes('alight.link') || trimmed.includes('drive.google.com')) {
                const det = await detail(trimmed);
                return formatResult(t0, {
                    type: 'preset_direct',
                    target: trimmed,
                    title: det.title,
                    totalSlots: det.totalSlots,
                    imageSlots: det.imageSlots,
                    audio: det.audioList,
                    presetUrl: trimmed
                });
            }

            const data = await apiRequest('/api/find', { url: trimmed });
            const presets = Array.isArray(data.presets) ? data.presets : [];
            return formatResult(t0, {
                type: 'video_resolve',
                queryUrl: trimmed,
                video: data.video,
                author: data.author,
                totalPresets: presets.length,
                topPreset: presets.length > 0 ? presets[0].url : null,
                presets: presets,
                scanned: data.scanned
            });
        }

        const searchData = await apiRequest('/api/search', { q: trimmed, filter: 'preset' });
        const items = Array.isArray(searchData.items) ? searchData.items : [];
        const autoFoundPresets = [];
        const scanItems = items.slice(0, 4);

        await Promise.all(scanItems.map(async (it) => {
            if (it && it.url) {
                try {
                    const findRes = await apiRequest('/api/find', { url: it.url }, { timeout: 10000 });
                    if (findRes && Array.isArray(findRes.presets) && findRes.presets.length > 0) {
                        it.presets = findRes.presets;
                        for (const p of findRes.presets) {
                            if (!autoFoundPresets.some(x => x.url === p.url)) {
                                autoFoundPresets.push({
                                    url: p.url,
                                    title: p.title || it.title,
                                    type: p.type,
                                    fromVideo: it.url,
                                    author: it.author
                                });
                            }
                        }
                    }
                } catch (_) {}
            }
        }));

        return formatResult(t0, {
            type: 'query_search',
            query: trimmed,
            totalVideos: items.length,
            totalAutoPresets: autoFoundPresets.length,
            topPreset: autoFoundPresets.length > 0 ? autoFoundPresets[0].url : null,
            autoFoundPresets,
            videos: items
        });
    } catch (e) {
        return formatError(t0, e);
    }
}

async function amSend(email, options = {}) {
    _ck();
    const t0 = Date.now();
    try {
        if (!email) throw new Error('Email wajib diisi');
        const trimmed = String(email).trim().toLowerCase();
        const data = await apiRequest('/api/prem/send', { email: trimmed }, { method: 'POST' });
        if (!data || data.status === false) {
            throw new Error((data && data.error) || 'Gagal mengirim link verifikasi');
        }
        try {
            const cacheFile = path.join(__dirname, '.am_session.json');
            fs.writeFileSync(cacheFile, JSON.stringify({ lastEmail: trimmed, sentAt: Date.now() }, null, 2));
        } catch (_) {}
        return formatResult(t0, {
            email: trimmed,
            message: data.message || 'Link verifikasi berhasil dikirim ke email kamu',
            instruction: 'Buka inbox email, salin link magic login, lalu jalankan: node <file> am verif <link>'
        });
    } catch (e) {
        return formatError(t0, e);
    }
}

async function amVerif(emailOrLink, linkArg, options = {}) {
    _ck();
    const t0 = Date.now();
    try {
        let email = '';
        let link = '';

        if (linkArg) {
            email = String(emailOrLink).trim();
            link = String(linkArg).trim();
        } else {
            link = String(emailOrLink).trim();
            try {
                const u = new URL(link);
                email = u.searchParams.get('email') || '';
            } catch (_) {}
            if (!email) {
                try {
                    const cacheFile = path.join(__dirname, '.am_session.json');
                    if (fs.existsSync(cacheFile)) {
                        const sess = JSON.parse(fs.readFileSync(cacheFile, 'utf8'));
                        if (sess && sess.lastEmail) email = sess.lastEmail;
                    }
                } catch (_) {}
            }
        }

        if (!email) {
            throw new Error('Email tidak ditemukan pada link atau sesi. Jalankan dengan: node <file> am verif <email> <link>');
        }
        if (!link) {
            throw new Error('Link verifikasi wajib diisi');
        }

        const data = await apiRequest('/api/prem/verify', { email, link }, { method: 'POST' });
        if (!data || data.status === false) {
            throw new Error((data && data.error) || 'Verifikasi atau aktivasi premium gagal');
        }

        return formatResult(t0, {
            email,
            uid: data.uid,
            membershipStatus: data.membershipStatus || 'PREMIUM_ACTIVE',
            planName: data.planName || 'Alight Motion Pro / Member (Annual)',
            orderId: data.orderId,
            validUntil: data.validUntil,
            valid: data.valid
        });
    } catch (e) {
        return formatError(t0, e);
    }
}

async function bulkAm(count = 1, options = {}) {
    _ck();
    const t0 = Date.now();
    try {
        const num = Math.max(1, Math.min(parseInt(count, 10) || 1, 10));
        const data = await apiRequest('/api/prem/bulk', { count: num }, { method: 'POST', timeout: 60000 });
        if (!data || data.status === false) {
            throw new Error((data && data.error) || 'Gagal membuat akun bulk Alight Motion');
        }
        return formatResult(t0, {
            total: data.total || num,
            success: data.success || 0,
            failed: data.failed || 0,
            results: data.results || []
        });
    } catch (e) {
        return formatError(t0, e);
    }
}

async function donasi() {
    _ck();
    const t0 = Date.now();
    return formatResult(t0, {
        title: 'Donasi Dukungan AM Web Player',
        qrisUrl: `${BASE_URL}/qris.png`,
        methods: [
            'QRIS (GoPay, OVO, Dana, ShopeePay, LinkAja)',
            'Semua M-Banking (BCA, Mandiri, BRI, BNI, BSI, CIMB)',
            'Transfer Bank / E-Wallet'
        ],
        channel: SALURAN,
        note: 'Bantu donasi seikhlasnya untuk server VPS & biaya operasional web AM Player.'
    });
}



function findChromium() {
    const candidatePaths = [
        process.env.CHROME_PATH,
        process.env.CHROMIUM_PATH,
        '/root/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome',
        '/usr/bin/google-chrome',
        '/usr/bin/google-chrome-stable',
        '/usr/bin/chromium',
        '/usr/bin/chromium-browser',
        '/snap/bin/chromium',
        '/data/data/com.termux/files/usr/bin/chromium'
    ].filter(Boolean);

    for (const p of candidatePaths) {
        try {
            if (fs.existsSync(p)) return p;
        } catch (_) {}
    }
    return null;
}

async function renderPresetVideo(presetTarget, options = {}) {
    _ck();
    const t0 = Date.now();
    let browser = null;
    let page = null;
    try {
        if (!presetTarget) throw new Error('Preset target wajib diisi');
        const resolution = options.resolution || 360;
        const fps = options.fps || (resolution >= 1080 ? 30 : 24);
        const quality = options.quality || (resolution >= 1080 ? 'high' : 'medium');
        const customImages = Array.isArray(options.images) ? options.images : [];
        const customAudio = options.audio || null;

        const customImageBuffers = [];
        for (const imgItem of customImages) {
            if (imgItem && String(imgItem).toUpperCase() !== 'SKIP') {
                const b = await resolveMediaBuffer(imgItem);
                customImageBuffers.push(b);
            } else {
                customImageBuffers.push(null);
            }
        }

        let playwright = null;
        let puppeteer = null;
        try {
            playwright = require('playwright');
        } catch (_) {
            try { playwright = require('playwright-core'); } catch (_) {}
        }
        if (!playwright) {
            try {
                puppeteer = require('puppeteer');
            } catch (_) {
                try { puppeteer = require('puppeteer-core'); } catch (_) {}
            }
        }

        const execPath = findChromium();
        if (!execPath) throw new Error('Chromium/Google Chrome binary tidak ditemukan di sistem');

        const launchArgs = [
            '--no-sandbox',
            '--disable-setuid-sandbox',
            '--disable-dev-shm-usage',
            '--no-first-run',
            '--no-zygote',
            '--disable-gpu',
            '--use-gl=angle',
            '--use-angle=swiftshader',
            '--enable-webgl',
            '--ignore-gpu-blocklist',
            '--autoplay-policy=no-user-gesture-required',
            '--disable-background-networking',
            '--disable-default-apps',
            '--disable-extensions'
        ];

        if (playwright) {
            browser = await playwright.chromium.launch({
                executablePath: execPath,
                headless: true,
                args: launchArgs
            });
            const context = await browser.newContext({
                viewport: { width: 720, height: 1280 }
            });

            await context.route('**/*', (route) => {
                const rawUrl = route.request().url();
                if (rawUrl.includes('google-analytics') || rawUrl.includes('googletagmanager')) {
                    return route.abort();
                }
                return route.continue();
            });

            page = await context.newPage();
        } else if (puppeteer) {
            browser = await puppeteer.launch({
                executablePath: execPath,
                headless: 'new',
                args: launchArgs
            });
            page = await browser.newPage();
            await page.setViewport({ width: 720, height: 1280 });
        } else {
            throw new Error('Module browser automation (playwright-core / puppeteer-core) tidak ditemukan');
        }

        const playerUrlRaw = `${BASE_URL}/player/preset`;
        const cleanTarget = String(presetTarget).trim();
        let loadTarget = cleanTarget;
        let playerUrl = playerUrlRaw;

        if (cleanTarget.includes('alightcreative.com') || cleanTarget.includes('alight.link')) {
            playerUrl = `${BASE_URL}/player/preset?alight=${encodeURIComponent(cleanTarget)}`;
            loadTarget = cleanTarget;
        } else if (cleanTarget.includes('drive.google.com')) {
            playerUrl = `${BASE_URL}/player/preset?xmld=${encodeURIComponent(cleanTarget)}`;
            loadTarget = cleanTarget;
        } else {
            if (cleanTarget.startsWith('http://') || cleanTarget.startsWith('https://')) {
                try {
                    const u = new URL(cleanTarget);
                    u.pathname = u.pathname.split('/').map(seg => encodeURIComponent(decodeURIComponent(seg))).join('/');
                    loadTarget = u.toString();
                } catch (_) {
                    loadTarget = cleanTarget;
                }
            } else {
                const cleanXml = cleanTarget.replace(/^\/+/, '');
                loadTarget = `${BASE_URL}/preset/${encodeURIComponent(cleanXml)}`;
            }
            playerUrl = `${BASE_URL}/player/preset?xml=${encodeURIComponent(loadTarget)}`;
        }

        if (page.setDefaultTimeout) {
            try { page.setDefaultTimeout(19800000); } catch (_) {}
        }
        if (page.setDefaultNavigationTimeout) {
            try { page.setDefaultNavigationTimeout(19800000); } catch (_) {}
        }

        await page.goto(playerUrl, { waitUntil: 'domcontentloaded', timeout: 45000 });
        await page.waitForFunction(() => typeof window.AM !== 'undefined', { timeout: 30000 });

        await page.evaluate(async (target) => {
            if (window.AM && typeof window.AM.waitReady === 'function') {
                try { await window.AM.waitReady(); } catch (_) {}
            }
            const st = (window.AM && typeof window.AM.getState === 'function') ? window.AM.getState() : null;
            if ((!st || !st.title) && target && typeof window.AM.loadPreset === 'function') {
                try {
                    await window.AM.loadPreset(target);
                    if (typeof window.AM.waitReady === 'function') {
                        await window.AM.waitReady();
                    }
                } catch (_) {}
            }
        }, loadTarget);

        await new Promise(r => setTimeout(r, 1500));

        let replacedCount = 0;
        let skippedCount = 0;

        const allSlots = await page.evaluate(() => {
            try { return (window.AM.getMediaSlots && window.AM.getMediaSlots()) || []; } catch (_) { return []; }
        });
        const imageSlots = allSlots.filter(s => {
            const t = (s.type || '').toLowerCase();
            return t === 'image' || (!t.includes('video') && !t.includes('audio'));
        });

        for (let i = 0; i < imageSlots.length; i++) {
            const s = imageSlots[i];
            let imgVal = null;
            if (Array.isArray(customImages)) {
                imgVal = customImages[i];
            } else if (customImages && typeof customImages === 'object') {
                imgVal = customImages[s.id] || customImages[s.name] || customImages[i];
            }

            if (imgVal && String(imgVal).toUpperCase() !== 'SKIP') {
                const buf = await resolveMediaBuffer(imgVal);
                if (buf && buf.length > 0) {
                    const dataUri = bufferToDataUrl(buf, 'image/png');
                    const applied = await page.evaluate(async ({ slotId, slotName, slotIdx, data }) => {
                        try {
                            const slots = (window.AM.getMediaSlots && window.AM.getMediaSlots()) || [];
                            let target = slots.find(x => x.id === slotId || x.name === slotName || x.name === slotId);
                            if (!target && typeof slotIdx === 'number' && slots[slotIdx]) {
                                target = slots[slotIdx];
                            }
                            if (target) {
                                try {
                                    await window.AM.applyMedia(target.id, data);
                                    return true;
                                } catch (_) {
                                    try {
                                        await window.AM.applyMedia(target.name, data);
                                        return true;
                                    } catch (_) {
                                        await window.AM.applyMedia(target.index ?? slotIdx, data);
                                        return true;
                                    }
                                }
                            }
                        } catch (_) {}
                        return false;
                    }, { slotId: s.id, slotName: s.name, slotIdx: s.index ?? i, data: dataUri });

                    if (applied) {
                        replacedCount++;
                        continue;
                    }
                }
            }
            skippedCount++;
        }

        let audioReplaced = false;
        if (customAudio && String(customAudio).toUpperCase() !== 'SKIP') {
            const aBuf = await resolveMediaBuffer(customAudio);
            if (aBuf && aBuf.length > 0) {
                const audioDataUri = bufferToDataUrl(aBuf, 'audio/mp3');
                await page.evaluate(async (a) => {
                    await window.AM.setAudio(a);
                }, audioDataUri);
                audioReplaced = true;
            }
        }

        await page.evaluate((cfg) => {
            window.__amRenderDone = false;
            window.__amRenderResult = null;
            window.__amRenderError = null;
            window.__amRenderProgress = null;

            window.AM.renderVideo({
                resolution: cfg.resolution,
                fps: cfg.fps,
                quality: cfg.quality,
                onProgress: (p) => {
                    window.__amRenderProgress = p;
                }
            }).then((res) => {
                window.__amRenderResult = res;
                window.__amRenderDone = true;
            }).catch((err) => {
                window.__amRenderError = err ? (err.message || String(err)) : 'Render error';
                window.__amRenderDone = true;
            });
        }, { resolution, fps, quality });

        const renderTimeoutMs = Number(options.renderTimeout) || 19800000;
        const renderStartTime = Date.now();
        let lastReportedPct = -1;
        let lastReportedFrame = -1;
        let renderRes = null;

        while (true) {
            if (Date.now() - renderStartTime > renderTimeoutMs) {
                throw new Error('Render video timeout melebihi 5.5 jam');
            }

            const state = await page.evaluate(() => {
                let prog = window.__amRenderProgress;
                if (!prog && window.AM && typeof window.AM.getRenderProgress === 'function') {
                    try { prog = window.AM.getRenderProgress(); } catch (_) {}
                }
                return {
                    done: !!window.__amRenderDone,
                    error: window.__amRenderError,
                    result: window.__amRenderResult,
                    progress: prog
                };
            });

            if (state.progress) {
                const curFrame = Number(state.progress.currentFrame) || 0;
                const totFrames = Number(state.progress.totalFrames) || 0;
                let pct = Number(state.progress.progressPct);
                if (isNaN(pct) && totFrames > 0) {
                    pct = Math.floor((curFrame / totFrames) * 100);
                }
                pct = Math.min(100, Math.max(0, Math.round(pct || 0)));

                if (totFrames > 0) {
                    if (lastReportedPct === -1 || pct >= lastReportedPct + 5 || pct === 100) {
                        if (pct !== lastReportedPct || curFrame !== lastReportedFrame) {
                            console.log(`Render: ${pct}% frame ${curFrame}/${totFrames}`);
                            lastReportedPct = pct;
                            lastReportedFrame = curFrame;
                            if (typeof options.onProgress === 'function') {
                                try { options.onProgress({ pct, currentFrame: curFrame, totalFrames: totFrames }); } catch (_) {}
                            }
                        }
                    }
                }
            }

            if (state.done) {
                if (state.error) {
                    throw new Error(`Render video gagal: ${state.error}`);
                }
                renderRes = state.result;
                break;
            }

            await new Promise(r => setTimeout(r, 1000));
        }

        let videoBuffer = null;
        if (renderRes) {
            if (Buffer.isBuffer(renderRes)) videoBuffer = renderRes;
            else if (typeof renderRes === 'string') videoBuffer = Buffer.from(renderRes.replace(/^data:video\/[^;]+;base64,/, ''), 'base64');
            else if (renderRes.base64) videoBuffer = Buffer.from(renderRes.base64.replace(/^data:video\/[^;]+;base64,/, ''), 'base64');
            else if (renderRes.buffer) videoBuffer = Buffer.from(renderRes.buffer);
        }

        if (!videoBuffer || videoBuffer.length === 0) {
            throw new Error('Hasil render video kosong');
        }

        let finalVideoBuffer = videoBuffer;
        let audioBuf = null;
        if (customAudio && String(customAudio).toUpperCase() !== 'SKIP') {
            audioBuf = await resolveMediaBuffer(customAudio);
        } else {
            try {
                const audioUrl = await page.evaluate(() => {
                    const media = (window.AM && typeof window.AM.getMediaSlots === 'function') ? window.AM.getMediaSlots() : [];
                    const aud = media.find(m => (m.type || '').toLowerCase().includes('audio'));
                    return aud ? (aud.url || aud.previewUrl || aud.src) : null;
                });
                if (audioUrl) {
                    audioBuf = await resolveMediaBuffer(audioUrl);
                }
            } catch (_) {}
        }

        if (audioBuf && audioBuf.length > 0) {
            const tmpDir = os.tmpdir();
            const stamp = `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
            const tmpInVid = path.join(tmpDir, `am_in_${stamp}.mp4`);
            const tmpInAud = path.join(tmpDir, `am_in_${stamp}.mp3`);
            const tmpOutVid = path.join(tmpDir, `am_out_${stamp}.mp4`);
            try {
                fs.writeFileSync(tmpInVid, videoBuffer);
                fs.writeFileSync(tmpInAud, audioBuf);
                child_process.execSync(`ffmpeg -y -i "${tmpInVid}" -i "${tmpInAud}" -c:v copy -c:a aac -b:a 192k -shortest "${tmpOutVid}"`, { stdio: 'ignore', timeout: 300000 });
                if (fs.existsSync(tmpOutVid) && fs.statSync(tmpOutVid).size > 0) {
                    finalVideoBuffer = fs.readFileSync(tmpOutVid);
                }
            } catch (_) {} finally {
                try { if (fs.existsSync(tmpInVid)) fs.unlinkSync(tmpInVid); } catch (_) {}
                try { if (fs.existsSync(tmpInAud)) fs.unlinkSync(tmpInAud); } catch (_) {}
                try { if (fs.existsSync(tmpOutVid)) fs.unlinkSync(tmpOutVid); } catch (_) {}
            }
        }

        let savedPath = null;
        if (options.outputPath) {
            const out = options.outputPath.endsWith('.mp4') ? options.outputPath : path.join(options.outputPath, `am_render_${Date.now()}.mp4`);
            fs.writeFileSync(out, finalVideoBuffer);
            savedPath = path.resolve(out);
        }

        const uploadResult = await uploadToDirectHost(finalVideoBuffer, `am_video_${Date.now()}.mp4`);

        return formatResult(t0, {
            preset: presetTarget,
            resolution,
            fps,
            quality,
            totalSlots: imageSlots.length,
            replacedSlots: replacedCount,
            skippedSlots: skippedCount,
            customAudio: audioReplaced,
            videoSize: finalVideoBuffer.length,
            savedPath,
            directDownloadUrl: uploadResult ? uploadResult.url : null,
            hostInfo: uploadResult
        });
    } catch (e) {
        return formatError(t0, e);
    } finally {
        if (page) {
            try { await page.close(); } catch (_) {}
        }
        if (browser) {
            try { await browser.close(); } catch (_) {}
        }
    }
}

async function runPlayerInteractive(presetTarget, extraArgs = []) {
    _ck();
    if (!presetTarget) {
        printUsage();
        return;
    }

    let det;
    try {
        det = await detail(presetTarget);
        if (!det.status) throw new Error(det.error || 'Preset tidak ditemukan');
    } catch (e) {
        console.log(JSON.stringify(formatError(Date.now(), e), null, 2));
        return;
    }

    const totalSlots = det.totalSlots || 0;
    const slots = det.imageSlots || [];
    const audioDefault = (det.audioList && det.audioList.length > 0) ? det.audioList[0].src : 'Default';

    let customImages = [];
    let customAudio = null;
    let resolution = 360;

    if (extraArgs && extraArgs.length > 0) {
        for (let i = 0; i < totalSlots; i++) {
            const val = extraArgs[i];
            if (val && String(val).toUpperCase() !== 'SKIP') {
                customImages.push(val);
            } else {
                customImages.push(null);
            }
        }
        if (extraArgs.length > totalSlots) {
            const aVal = extraArgs[totalSlots];
            if (aVal && String(aVal).toUpperCase() !== 'SKIP') {
                customAudio = aVal;
            }
        }
        if (extraArgs.length > totalSlots + 1) {
            const rVal = parseInt(extraArgs[totalSlots + 1], 10);
            if ([270, 360, 480, 720, 1080].includes(rVal)) resolution = rVal;
        }
    } else {
        console.log(`\n[AM WEB PLAYER]`);
        console.log(`Preset: ${det.title || det.name}`);
        console.log(`Total Slot Media: ${totalSlots}`);
        console.log(`Audio Bawaan: ${audioDefault}`);
        console.log(`----------------------------------------------------------------`);
        console.log(`Petunjuk: Masukkan path file / URL media untuk setiap slot.`);
        console.log(`Ketik 'SKIP' atau tekan [ENTER] langsung untuk memakai media bawaan preset.`);
        console.log(`----------------------------------------------------------------\n`);

        const rl = readline.createInterface({
            input: process.stdin,
            output: process.stdout
        });
        const ask = (q) => new Promise(resolve => rl.question(q, resolve));

        for (let i = 0; i < totalSlots; i++) {
            const slotName = slots[i] || `Slot ${i + 1}`;
            const answer = await ask(`[Slot ${i + 1}/${totalSlots}] (${slotName})\nMedia path/URL (atau SKIP): `);
            const trimmed = (answer || '').trim();
            if (!trimmed || trimmed.toUpperCase() === 'SKIP') {
                customImages.push(null);
                console.log(`   -> SKIP (Menggunakan media bawaan preset)\n`);
            } else {
                customImages.push(trimmed);
                console.log(`   -> Custom media dipasang: ${trimmed}\n`);
            }
        }

        const audioAns = await ask(`[Audio Musik] (Bawaan: ${audioDefault})\nAudio path/URL (atau SKIP): `);
        const trimmedAudio = (audioAns || '').trim();
        if (!trimmedAudio || trimmedAudio.toUpperCase() === 'SKIP') {
            console.log(`   -> SKIP (Menggunakan audio bawaan preset)\n`);
        } else {
            customAudio = trimmedAudio;
            console.log(`   -> Custom audio dipasang: ${trimmedAudio}\n`);
        }

        const resAns = await ask(`[Resolusi] Pilih resolusi (270/360/480/720/1080) [Default: 360]: `);
        let rVal = parseInt((resAns || '').trim(), 10);
        if ([270, 360, 480, 720, 1080].includes(rVal)) resolution = rVal;
        console.log(`   Resolusi diatur ke: ${resolution}p\n`);

        rl.close();
    }

    console.log(`Sedang merender preset di web engine & mengupload video... Harap tunggu...\n`);
    const renderResult = await renderPresetVideo(presetTarget, {
        images: customImages,
        audio: customAudio,
        resolution
    });

    console.log(JSON.stringify(renderResult, null, 2));
}

function printUsage() {
    const file = path.basename(__filename);
    console.log(`Usage:
 node ${file} search <query>
 node ${file} finder <video_url>
 node ${file} am send <email>
 node ${file} am verif <link>
 node ${file} bulkam <jumlah>
 node ${file} donasi
 node ${file} player <preset>`);
}

async function main() {
    const args = process.argv.slice(2);
    if (!args.length) {
        printUsage();
        return;
    }

    const command = (args[0] || '').toLowerCase();

    switch (command) {
        case 'search': {
            const query = args.slice(1).join(' ').trim();
            if (!query) {
                printUsage();
                return;
            }
            const res = await search(query);
            console.log(JSON.stringify(res, null, 2));
            break;
        }

        case 'finder':
        case 'find': {
            const input = args.slice(1).join(' ').trim();
            if (!input) {
                printUsage();
                return;
            }
            const res = await finder(input);
            console.log(JSON.stringify(res, null, 2));
            break;
        }

        case 'am': {
            const sub = (args[1] || '').toLowerCase();
            if (sub === 'send') {
                const email = args[2] || '';
                if (!email) {
                    printUsage();
                    return;
                }
                const res = await amSend(email);
                console.log(JSON.stringify(res, null, 2));
            } else if (sub === 'verif' || sub === 'verify') {
                const arg1 = args[2] || '';
                const arg2 = args[3] || '';
                if (!arg1) {
                    printUsage();
                    return;
                }
                const res = await amVerif(arg1, arg2);
                console.log(JSON.stringify(res, null, 2));
            } else {
                printUsage();
            }
            break;
        }

        case 'bulkam':
        case 'bulk': {
            const count = parseInt(args[1] || '1', 10) || 1;
            const res = await bulkAm(count);
            console.log(JSON.stringify(res, null, 2));
            break;
        }

        case 'donasi':
        case 'donate': {
            const res = await donasi();
            console.log(JSON.stringify(res, null, 2));
            break;
        }

        case 'player':
        case 'render': {
            const target = args[1];
            if (!target) {
                printUsage();
                return;
            }
            const extraArgs = args.slice(2);
            await runPlayerInteractive(target, extraArgs);
            break;
        }

        default: {
            printUsage();
            break;
        }
    }
}

module.exports = {
    search,
    finder,
    find: finder,
    amSend,
    sendVerificationLink: amSend,
    amVerif,
    verifyAndActivate: amVerif,
    bulkAm,
    bulk: bulkAm,
    donasi,
    detail,
    getSlots,
    slots: getSlots,
    renderPresetVideo,
    render: renderPresetVideo,
    player: renderPresetVideo
};

if (require.main === module) {
    main();
}
