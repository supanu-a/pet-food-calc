/* 사료·간식 계산기 — service worker (오프라인 앱 셸 캐시)
 * - 앱 셸(index.html, styles.css, app.js, i18n, fonts, manifest, 아이콘)은 캐시 우선.
 * - 페이지 이동(navigation)은 네트워크 우선, 오프라인이면 캐시된 index.html.
 * - 모든 경로는 상대경로라 GitHub Pages 하위 경로(/pet-food-calc/)와
 *   Cloudflare Pages 루트(/)에서 모두 동작한다.
 */
const CACHE_NAME = 'pet-food-calc-v4-breed';
// 앱 셸 리비전 3 — CACHE_NAME 을 유지한 채 셸 파일을 바꾸면 이 숫자를 올린다.

const PRECACHE = [
  './',
  './index.html',
  './styles.css',
  './app.js',
  './breeds.js',
  './nutrition.js',
  './feed-ui.js',
  './manifest.json',
  './i18n/ko.json',
  './i18n/en.json',
  './i18n/ja.json',
  './fonts/PretendardVariable.woff2',
  './fonts/DMSans-400-latin.woff2',
  './fonts/DMSans-500-latin.woff2',
  './fonts/DMSans-600-latin.woff2',
  './fonts/DMSans-700-latin.woff2',
  './icon-192.png',
  './icon-512.png',
  './icon-maskable-192.png',
  './icon-maskable-512.png',
  './apple-touch-icon.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE.map((url) => new Request(url, { cache: 'reload' }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (req.mode === 'navigate') {
    event.respondWith(networkFirst(req, './index.html'));
    return;
  }

  event.respondWith(cacheFirst(req));
});

async function networkFirst(req, fallbackPath) {
  const cache = await caches.open(CACHE_NAME);
  try {
    const res = await fetch(req, { cache: 'no-store' });
    if (res && res.ok) {
      try { await cache.put(req, res.clone()); } catch (_) { /* noop */ }
    }
    return res;
  } catch (err) {
    const cached = await cache.match(req, { ignoreSearch: true });
    if (cached) return cached;
    if (fallbackPath) {
      const fb = await cache.match(fallbackPath, { ignoreSearch: true });
      if (fb) return fb;
    }
    return new Response('', { status: 504, statusText: 'Offline' });
  }
}

async function cacheFirst(req) {
  const cache = await caches.open(CACHE_NAME);
  const cached = await cache.match(req, { ignoreSearch: true });
  if (cached) return cached;
  try {
    const res = await fetch(req);
    if (res && res.ok) {
      try { await cache.put(req, res.clone()); } catch (_) { /* noop */ }
    }
    return res;
  } catch (err) {
    return new Response('', { status: 504, statusText: 'Offline' });
  }
}
