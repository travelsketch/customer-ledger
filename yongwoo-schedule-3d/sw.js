/* YW 3D일정표 서비스 워커 — 인터넷이 없어도 앱이 열리도록 파일을 기기에 보관합니다. */
var CACHE = 'yongwoo-schedule-3d-v1.0.1-r1';
var ASSETS = [
  './',
  './index.html',
  './manifest.json',
  './style.css?v=1.0.1',
  './icon.svg',
  './icon-192.png',
  './icon-512.png',
  './icon-512-maskable.png',
  './js/core.js?v=1.0.1',
  './js/google.js?v=1.0.1',
  './js/store.js?v=1.0.1',
  './js/dedup.js?v=1.0.1',
  './js/gcal.js?v=1.0.1',
  './js/ics.js?v=1.0.1',
  './js/app.js?v=1.0.1',
  '../shared/yw-korean-input.css',
  '../shared/yw-korean-input.js'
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
        /* 이 앱(YW 3D일정표)의 옛 캐시만 지웁니다. 다른 앱 캐시는 건드리지 않습니다. */
        if (k !== CACHE && k.indexOf('yongwoo-schedule-3d') === 0) return caches.delete(k);
        return null;
      }));
    }).then(function () {
      return self.clients.claim();
    })
  );
});

/* 화면(index.html)은 새 버전을 먼저 확인하고, 없으면 보관본을 씁니다.
   나머지 파일은 보관본을 바로 씁니다.
   구글 로그인(GIS)·드라이브·캘린더 API 요청은 캐시하지 않고 네트워크로 보냅니다. */
self.addEventListener('fetch', function (event) {
  var req = event.request;
  if (req.method !== 'GET') return;
  var url = new URL(req.url);
  if (/(^|\.)(google\.com|googleapis\.com|gstatic\.com)$/.test(url.hostname)) return;
  if (url.origin !== self.location.origin) return;

  if (req.mode === 'navigate' || url.pathname.endsWith('/index.html')) {
    event.respondWith(
      fetch(req, { cache: 'no-store' }).then(function (res) {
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
      });
    })
  );
});
