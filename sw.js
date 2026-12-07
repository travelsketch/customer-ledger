/* YW고객관리대장 서비스 워커 — 오프라인에서도 앱이 열리도록 파일을 기기에 보관합니다. */
var CACHE = 'customer-ledger-v1.8.0-r1';   // 모든 파일 첨부 + 첨부파일 검색(이름·유형·날짜) — 캐시 갱신용
var ASSETS = [
  './',
  './index.html',
  './manifest.webmanifest',
  './icon.svg',
  './icon-192.png',
  './icon-512.png',
  './shared/yw-ai-drive.css',
  './shared/yw-ai-drive.js',
  './shared/yw-voice-input.css',
  './shared/yw-voice-input.js',
  './shared/yw-attachment-search.css',
  './shared/yw-attachment-search.js'
];

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) {
      return cache.addAll(ASSETS);
    }).then(function () {
      return self.skipWaiting();
    })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (k) {
        return k === CACHE ? null : caches.delete(k);
      }));
    }).then(function () {
      return self.clients.claim();
    })
  );
});

self.addEventListener('fetch', function (event) {
  var req = event.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  // 구글 로그인(GIS)과 드라이브 API 요청은 캐시하지 않고 그대로 네트워크로 보냅니다.
  if (/(^|\.)(google\.com|googleapis\.com)$/.test(url.hostname)) return;
  if (url.origin !== self.location.origin) return;

  event.respondWith(
    caches.match(req, { ignoreSearch: true }).then(function (cached) {
      if (cached) return cached;
      return fetch(req).then(function (res) {
        if (res && res.ok && res.type === 'basic') {
          var copy = res.clone();
          caches.open(CACHE).then(function (cache) { cache.put(req, copy); });
        }
        return res;
      }).catch(function () {
        if (req.mode === 'navigate') return caches.match('./index.html');
        return new Response('', { status: 504, statusText: 'offline' });
      });
    })
  );
});
