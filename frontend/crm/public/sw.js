/*
 * AV Suite CRM service worker (D-048).
 *
 * What it caches: the app shell's static files only (hashed /_next/static
 * assets, /pwa icons, /brand images) and one offline page.
 *
 * What it NEVER caches: API calls, anything cross-origin, any request with an
 * Authorization header, anything that is not a GET, and page HTML or RSC
 * payloads. Patient data therefore cannot end up in a cache. Navigation
 * always goes to the network; the offline page is shown only when the network
 * fails.
 *
 * The base path (/crm in the hub, none standalone) is read from the worker's
 * own scope, so the same file works in both builds.
 */
const SCOPE_PATH = new URL(self.registration.scope).pathname; // "/crm/" or "/"
const CACHE = 'av-crm-shell-v1';
const OFFLINE_URL = SCOPE_PATH + 'offline.html';
const STATIC_PREFIXES = [SCOPE_PATH + '_next/static/', SCOPE_PATH + 'pwa/', SCOPE_PATH + 'brand/'];
const MAX_ENTRIES = 150;

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll([OFFLINE_URL, SCOPE_PATH + 'pwa/icon-192.png']))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE && key.startsWith('av-crm-')).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

function isStaticAsset(url) {
  return STATIC_PREFIXES.some((prefix) => url.pathname.startsWith(prefix));
}

async function trim(cache) {
  const keys = await cache.keys();
  for (let i = 0; i < keys.length - MAX_ENTRIES; i += 1) await cache.delete(keys[i]);
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  // Cross-origin means the API host: never touched.
  if (url.origin !== self.location.origin) return;
  if (request.headers.has('Authorization')) return;
  if (url.pathname.includes('/api/')) return;
  if (url.searchParams.has('_rsc')) return;

  if (request.mode === 'navigate') {
    if (!url.pathname.startsWith(SCOPE_PATH)) return;
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE_URL).then((hit) => hit || Response.error())));
    return;
  }

  if (isStaticAsset(url)) {
    event.respondWith(
      caches.open(CACHE).then(async (cache) => {
        const hit = await cache.match(request);
        if (hit) return hit;
        const response = await fetch(request);
        if (response.ok && response.type === 'basic') {
          await cache.put(request, response.clone());
          await trim(cache);
        }
        return response;
      }),
    );
  }
  // Everything else: the browser's normal network path.
});
