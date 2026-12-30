// Service Worker for StockPulse Pro PWA
// Placeholders below are replaced at build time by the Vite PWA plugin in vite.config.ts.

const CACHE_VERSION = '__SW_CACHE_VERSION__';
const SHELL_CACHE = `stockpulse-shell-${CACHE_VERSION}`;
const RUNTIME_CACHE = `stockpulse-runtime-${CACHE_VERSION}`;

const PRECACHE_ASSETS = /* __PRECACHE_ASSETS__ */ [
  '/',
  '/index.html',
  '/manifest.json',
  '/favicon.svg',
  '/icons/icon-192x192.png',
  '/icons/icon-512x512.png',
  '/icons/apple-touch-icon.png',
];

const BYPASS_PREFIXES = ['/api/', '/ws/', '/inngest', '/docs', '/redoc', '/openapi.json'];

function shouldBypass(url) {
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return true;
  if (url.origin !== self.location.origin) return true;
  return BYPASS_PREFIXES.some((prefix) => url.pathname.startsWith(prefix));
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then(async (cache) => {
      // Cache each asset individually so a single optional file never blocks SW install.
      await Promise.allSettled(
        PRECACHE_ASSETS.map(async (asset) => {
          const response = await fetch(asset, { cache: 'reload' });
          if (response.ok) {
            await cache.put(asset, response);
          }
        })
      );
    })
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const cacheNames = await caches.keys();
      await Promise.all(
        cacheNames
          .filter((name) => name !== SHELL_CACHE && name !== RUNTIME_CACHE)
          .map((name) => caches.delete(name))
      );
      await self.clients.claim();
    })()
  );
});

async function networkFirstNavigation(request) {
  const cache = await caches.open(SHELL_CACHE);
  try {
    const response = await fetch(request);
    if (response.ok) {
      cache.put('/index.html', response.clone());
    }
    return response;
  } catch {
    return (
      (await cache.match(request)) ||
      (await cache.match('/index.html')) ||
      new Response('You are offline. Reconnect to load StockPulse Pro.', {
        status: 503,
        headers: { 'Content-Type': 'text/plain; charset=utf-8' },
      })
    );
  }
}

async function cacheFirstAsset(request) {
  const shellCache = await caches.open(SHELL_CACHE);
  const cached = (await shellCache.match(request)) || (await caches.match(request));
  if (cached) return cached;

  try {
    const response = await fetch(request);
    const contentType = response.headers.get('content-type') || '';
    const isHtmlFallback = contentType.includes('text/html');
    if (response.ok && !isHtmlFallback) {
      const runtimeCache = await caches.open(RUNTIME_CACHE);
      runtimeCache.put(request, response.clone());
    }
    return response;
  } catch {
    return new Response('Offline', { status: 503 });
  }
}

async function staleWhileRevalidate(request) {
  const runtimeCache = await caches.open(RUNTIME_CACHE);
  const cached = (await caches.match(request));

  const networkPromise = fetch(request)
    .then((response) => {
      if (response.ok) {
        runtimeCache.put(request, response.clone());
      }
      return response;
    })
    .catch(() => null);

  if (cached) {
    return cached;
  }

  return (await networkPromise) || new Response('Offline', { status: 503 });
}

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;

  const url = new URL(event.request.url);
  if (shouldBypass(url)) return;

  // SPA navigation: network-first so new deployments take effect immediately
  if (event.request.mode === 'navigate') {
    event.respondWith(networkFirstNavigation(event.request));
    return;
  }

  // Content-hashed Vite build assets: cache-first
  if (url.pathname.startsWith('/assets/')) {
    event.respondWith(cacheFirstAsset(event.request));
    return;
  }

  // Icons, manifest, favicon, etc.: stale-while-revalidate
  event.respondWith(staleWhileRevalidate(event.request));
});

self.addEventListener('message', (event) => {
  const data = event.data;
  if (data === 'skipWaiting' || (data && data.type === 'SKIP_WAITING')) {
    self.skipWaiting();
    return;
  }

  if (data === 'clearCache' || (data && data.type === 'CLEAR_CACHE')) {
    event.waitUntil(
      caches.keys().then((names) => Promise.all(names.map((name) => caches.delete(name))))
    );
  }
});
