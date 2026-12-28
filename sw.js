/* 사료·간식 계산기 — service worker (오프라인 앱 셸 캐시)
 * - 앱 셸(index.html, styles.css, app.js, i18n, fonts, manifest, 아이콘)은 캐시 우선.
 * - 페이지 이동(navigation)은 네트워크 우선. 오프라인이면 문서별 캐시를 먼저 쓰고,
 *   캐시에 없는 문서에는 index.html 계산기를 대신 보여 주지 않고 간결한 오프라인 안내를 돌려준다.
 * - activate 는 이 앱 접두사(pet-food-calc-) 캐시만 정리해 같은 origin(supanu-a.github.io)의
 *   다른 앱 캐시는 지우지 않는다.
 * - 모든 경로는 상대경로라 GitHub Pages 하위 경로(/pet-food-calc/)와
 *   Cloudflare Pages 루트(/)에서 모두 동작한다.
 */
const CACHE_PREFIX = 'pet-food-calc-';
const CACHE_NAME = 'pet-food-calc-v5-6';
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
      // 같은 origin 의 다른 앱 캐시(다른 계산기 등)는 건드리지 않는다.
      await Promise.all(keys.filter((k) => k.startsWith(CACHE_PREFIX) && k !== CACHE_NAME).map((k) => caches.delete(k)));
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
    event.respondWith(networkFirst(req));
    return;
  }

  event.respondWith(cacheFirst(req));
});

function isAppShellRequest(req) {
  const scope = new URL(self.registration.scope);
  const path = new URL(req.url).pathname;
  return path === scope.pathname || path === scope.pathname + 'index.html';
}

async function networkFirst(req) {
  const cache = await caches.open(CACHE_NAME);
  try {
    const res = await fetch(req, { cache: 'no-store' });
    if (res && res.ok) {
      // 문서별로 캐시해 다음 오프라인 방문 때 같은 문서를 돌려준다.
      try { await cache.put(new Request(req.url), res.clone()); } catch (_) { /* noop */ }
    }
    return res;
  } catch (err) {
    const cached = await cache.match(req, { ignoreSearch: true });
    if (cached) return cached;
    if (isAppShellRequest(req)) {
      const shell = await cache.match('./index.html', { ignoreSearch: true });
      if (shell) return shell;
    }
    return offlineDocument();
  }
}

function offlineDocument() {
  const home = self.registration.scope;
  const html = '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
    + '<meta name="viewport" content="width=device-width, initial-scale=1">'
    + '<meta name="robots" content="noindex">'
    + '<title>오프라인 · 사료·간식 계산기</title>'
    + '<style>html,body{margin:0;background:#FAF6EC;color:#2E4A2E;font-family:system-ui,-apple-system,"Segoe UI",sans-serif}'
    + 'main{max-width:440px;margin:0 auto;padding:64px 24px}h1{font-size:24px;margin:0 0 12px}'
    + 'p{margin:0 0 8px;line-height:1.5}a{display:inline-flex;align-items:center;min-height:44px;margin-top:20px;'
    + 'padding:0 18px;border-radius:999px;background:#2E4A2E;color:#FAF6EC;font-weight:700;text-decoration:none}</style>'
    + '</head><body><main><h1>오프라인 상태예요</h1>'
    + '<p lang="ko">이 문서는 아직 저장되지 않았어요. 인터넷에 연결한 뒤 다시 열어 주세요.</p>'
    + '<p lang="en">You are offline and this page has not been saved yet. Reconnect and try again.</p>'
    + '<p lang="ja">オフラインのため、このページはまだ保存されていません。接続してから再度お試しください。</p>'
    + '<a href="' + home + '" lang="ko">계산기로 가기</a></main></body></html>';
  return new Response(html, {
    status: 503,
    statusText: 'Offline',
    headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' },
  });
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
