/* YW프롬프트카메라 서비스 워커 — 인터넷이 없어도 앱이 열리도록 파일을 기기에 보관합니다.
   범위는 /customer-ledger/yongwoo-promptcam/ 안으로만 한정되어 다른 YW 앱에 영향을 주지 않습니다. */
var CACHE = 'yongwoo-promptcam-v1.1.0-r1';
var ASSETS = [
  './',
  './index.html',
  './promptcam.css',
  './promptcam-presets.js',
  './promptcam-engine.js',
  './promptcam-ai.js',
  './promptcam-app.js',
  './manifest.webmanifest',
  './icon.svg',
  './icon-192.png',
  './icon-512.png',
  './icon-512-maskable.png',
  '../shared/yw-korean-input.css',
  '../shared/yw-korean-input.js',
  '../shared/yw-camera-guides.css',
  '../shared/yw-camera-guides.js'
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

/* 화면(index.html)은 새 버전을 먼저 확인하고, 없으면 보관본을 씁니다. */
self.addEventListener('fetch', function (event) {
  var req = event.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.indexOf(self.registration.scope.replace(self.location.origin, '')) !== 0) return;

  if (req.mode === 'navigate' || url.pathname.endsWith('/index.html')) {
    event.respondWith(
      fetch(req).then(function (res) {
        var copy = res.clone();
        caches.open(CACHE).then(function (c) { c.put('./index.html', copy); });
        return res;
      }).catch(function () {
        return caches.match('./index.html').then(function (hit) {
          return hit || caches.match('./');
        });
      })
    );
    return;
  }

  event.respondWith(
    caches.match(req).then(function (hit) {
      if (hit) return hit;
      return fetch(req).then(function (res) {
        if (res && res.status === 200 && res.type === 'basic') {
          var copy = res.clone();
          caches.open(CACHE).then(function (c) { c.put(req, copy); });
        }
        return res;
      }).catch(function () {
        return new Response('', { status: 504, statusText: 'offline' });
      });
    })
  );
});
