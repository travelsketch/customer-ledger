/* 예전 YW매일일정표 서비스 워커 — YW일정표2.0 으로 통합되어 이 주소의 보관본을 지우고 새 앱으로 보냅니다. */
var CACHE_PREFIX = 'yongwoo-daily';

self.addEventListener('install', function (event) {
  self.skipWaiting();
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (k) {
        return k.indexOf(CACHE_PREFIX) === 0 ? caches.delete(k) : null;
      }));
    }).then(function () {
      return self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    }).then(function (list) {
      list.forEach(function (c) {
        try { c.navigate('../yongwoo-schedule/?from=daily'); } catch (e) {}
      });
      return self.registration.unregister().catch(function () {});
    }).then(function () {
      return self.clients.claim();
    })
  );
});

/* 새 앱은 자기 주소(yongwoo-schedule)의 서비스 워커가 맡습니다. 여기서는 가로채지 않습니다. */
