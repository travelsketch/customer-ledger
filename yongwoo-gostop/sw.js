/* YW고스톱 서비스 워커 — 인터넷이 없어도 앱과 화투패 그림이 열리도록 기기에 보관합니다. */
var CACHE = 'yongwoo-gostop-v1.0.0-r1';
var CARDS = [
  './cards/m1-0.webp', './cards/m1-1.webp', './cards/m1-2.webp', './cards/m1-3.webp',
  './cards/m2-0.webp', './cards/m2-1.webp', './cards/m2-2.webp', './cards/m2-3.webp',
  './cards/m3-0.webp', './cards/m3-1.webp', './cards/m3-2.webp', './cards/m3-3.webp',
  './cards/m4-0.webp', './cards/m4-1.webp', './cards/m4-2.webp', './cards/m4-3.webp',
  './cards/m5-0.webp', './cards/m5-1.webp', './cards/m5-2.webp', './cards/m5-3.webp',
  './cards/m6-0.webp', './cards/m6-1.webp', './cards/m6-2.webp', './cards/m6-3.webp',
  './cards/m7-0.webp', './cards/m7-1.webp', './cards/m7-2.webp', './cards/m7-3.webp',
  './cards/m8-0.webp', './cards/m8-1.webp', './cards/m8-2.webp', './cards/m8-3.webp',
  './cards/m9-0.webp', './cards/m9-1.webp', './cards/m9-2.webp', './cards/m9-3.webp',
  './cards/m10-0.webp', './cards/m10-1.webp', './cards/m10-2.webp', './cards/m10-3.webp',
  './cards/m11-0.webp', './cards/m11-1.webp', './cards/m11-2.webp', './cards/m11-3.webp',
  './cards/m12-0.webp', './cards/m12-1.webp', './cards/m12-2.webp', './cards/m12-3.webp'
];
var ASSETS = [
  './',
  './index.html',
  './manifest.webmanifest',
  './icon.svg',
  './icon-192.png',
  './icon-512.png',
  './icon-512-maskable.png'
].concat(CARDS);

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) {
      /* 한 파일이 실패해도 설치가 통째로 막히지 않도록 하나씩 담습니다. */
      return Promise.all(ASSETS.map(function (url) {
        return cache.add(new Request(url, { cache: 'reload' })).catch(function () { return null; });
      }));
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

  if (req.mode === 'navigate' || url.pathname.endsWith('/index.html') || url.pathname.endsWith('/yongwoo-gostop/')) {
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
