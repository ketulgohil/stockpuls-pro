// Service Worker for StockPulse Pro PWA
// Caches shell + API GETs for offline/degraded experience

const CACHE_NAME = 'stockpulse-v2';
const SHELL_CACHE = 'stockpulse-shell-v3';
const API_CACHE = 'stockpulse-api-v1';

const SHELL_ASSETS = [
  '/',
  '/index.html',
  '/manifest.json',
  '/favicon.svg',
];

const CACHE_STRATEGIES = {
  shell: 'cache-first',
  api: 'stale-while-revalidate',
  assets: 'cache-first',
};

async function installSW() {
  const cache = await caches.open(SHELL_CACHE);
  await cache.addAll(SHELL_ASSETS);
  await self.skipWaiting();
}

async function activateSW() {
  await self.clients.claim();
  const cacheNames = await caches.keys();
  await Promise.all(
    cacheNames
      .filter(name => name !== SHELL_CACHE || name.startsWith('stockpulse-api-'))
      .map(name => caches.delete(name))
  );
}

async function fetchWithCache(request) {
  const url = new URL(request.url);

  // Never cache API requests or cross-origin responses (may contain private or stale data).
  if (url.pathname.startsWith('/api/') || url.hostname !== location.hostname) {
    return fetch(request);
  }

  // Network-first for HTML navigations so deployments update immediately.
  if (request.mode === 'navigate') {
    const cache = await caches.open(SHELL_CACHE);
    try {
      const response = await fetch(request);
      if (response.ok) cache.put(request, response.clone());
      return response;
    } catch {
      return (await cache.match(request)) || (await cache.match('/index.html')) || new Response('Offline', { status: 503 });
    }
  }

  // Static assets - cache first
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request);

  if (cached) {
    return cached;
  }

  try {
    const response = await fetch(request);
    if (response.ok) {
      cache.put(request, response.clone());
    }
    return response;
  } catch {
    return new Response('Offline', { status: 503 });
  }
}

self.addEventListener('install', event => {
  event.waitUntil(installSW());
});

self.addEventListener('activate', event => {
  event.waitUntil(activateSW());
});

self.addEventListener('fetch', event => {
  // Only handle GET requests
  if (event.request.method !== 'GET') return;

  // Skip chrome-extension, blob, data URLs
  const url = new URL(event.request.url);
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return;

  event.respondWith(fetchWithCache(event.request));
});

// Handle messages from clients
self.addEventListener('message', event => {
  if (event.data === 'skipWaiting') {
    self.skipWaiting();
  }

  if (event.data === 'clearCache') {
    caches.keys().then(names => {
      names.forEach(name => caches.delete(name));
    });
  }
});

// Background sync for failed requests
self.addEventListener('sync', event => {
  if (event.tag === 'sync-failed-requests') {
    event.waitUntil(syncFailedRequests());
  }
});

async function syncFailedRequests() {
  // Implementation for background sync of failed mutations
  // Would store failed requests in IndexedDB and retry
  console.log('[SW] Background sync triggered');
}
