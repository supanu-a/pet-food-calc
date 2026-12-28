/* 사료·간식 계산기 — service worker (오프라인 앱 셸 캐시)
 * - 앱 셸(index.html, styles.css, app.js, i18n, fonts, manifest, 아이콘)은 캐시 우선.
 * - 페이지 이동(navigation)은 네트워크 우선, 오프라인이면 캐시된 index.html.
 * - 모든 경로는 상대경로라 GitHub Pages 하위 경로(/pet-food-calc/)와
 *   Cloudflare Pages 루트(/)에서 모두 동작한다.
 */
const CACHE_NAME = 'pet-food-calc-v5-5';
// controllerchange 새로고침이 없는 이전 배포의 캐시. 여기서 넘어올 때만 서비스 워커가 창을 다시 연다.
const NO_RELOAD_CACHES = ['pet-food-calc-shell-1', 'pet-food-calc-v2-farmersdog', 'pet-food-calc-v3-patch', 'pet-food-calc-v4-breed'];

const PRECACHE = [
  './',
  './index.html',
  './styles.css',
  './app.js',
  './layout.js',
  './breeds.js',
  './nutrition.js',
  './health-guides.js',
  './care-ui.js',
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
      // cache: 'reload' — 브라우저 HTTP 캐시에 남은 옛 파일을 셸에 담지 않는다.
      // 글꼴은 화면이 방금 받은 HTTP 캐시를 그대로 쓴다(첫 방문 이중 다운로드 방지, 2026-12-28 감사).
      .then((cache) => cache.addAll(PRECACHE.map((url) => new Request(url, { cache: url.endsWith('.woff2') ? 'default' : 'reload' }))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then(async (keys) => {
      await Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)));
      await self.clients.claim();
      if (!keys.some((k) => NO_RELOAD_CACHES.includes(k))) return;
      const windows = await self.clients.matchAll({ type: 'window' });
      // navigate 는 기다리지 않는다. 활성화가 끝나야 그 요청을 처리할 수 있어 서로 멈춘다.
      windows.forEach((client) => { client.navigate(client.url).catch(() => {}); });
    })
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
