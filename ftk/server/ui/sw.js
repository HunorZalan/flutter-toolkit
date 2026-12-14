const CACHE_NAME = 'ftk-v1.1.0';
const PRECACHE_ASSETS = [
    './', './index.html', './manifest.json', './favicon.ico', './ui.css', './ui.js',
    './features/features.css', './features/main.js', './features/selection.js', './features/awake.js', './features/queue.js',
    './icons/192.png', './icons/512.png',
];
self.addEventListener('install', (event) => {
    event.waitUntil(
        (async () => {
            const cache = await caches.open(CACHE_NAME);
            const results = await Promise.allSettled(
                PRECACHE_ASSETS.map(async (url) => {
                    const res = await fetch(url);
                    if (!res.ok) { throw new Error(`${url} -> ${res.status}`); }
                    return cache.put(url, res);
                })
            );
            const failed = results.filter(r => r.status === 'rejected');
            if (failed.length) { console.warn('FTK SW: some assets failed to precache:', failed.map(f => f.reason?.message)); }
            await globalThis.skipWaiting();
        })()
    );
});
self.addEventListener('activate', (event) => {
    event.waitUntil(
        (async () => {
            const cacheNames = await caches.keys();
            await Promise.all(cacheNames.map((cache) => { if (cache !== CACHE_NAME) { return caches.delete(cache); } }));
            await globalThis.clients.claim();
        })()
    );
});
self.addEventListener('fetch', (event) => {
    const req = event.request;
    if (req.method !== 'GET') { return; }
    if (req.headers.has('range')) { return; }
    if (req.cache === 'only-if-cached' && req.mode !== 'same-origin') { return; } // DevTools open
    const url = new URL(req.url);
    // chrome-extension://, other origins, ws:// ... are not ours
    if (!url.protocol.startsWith('http') || url.origin !== self.location.origin) { return; }
    if (url.pathname.startsWith('/api/')) { return; }
    event.respondWith((async () => {
        try {
            const res = await fetch(req);
            if (res.status === 200 && res.type === 'basic') {
                const copy = res.clone();
                caches.open(CACHE_NAME).then(c => c.put(req, copy)).catch(() => { });
            }
            return res;
        } catch {
            const cached = await caches.match(req);
            if (cached) { return cached; }
            if (req.mode === 'navigate') {
                const index = await caches.match('./index.html');
                if (index) { return index; }
            }
            return Response.error();
        }
    })());
});
