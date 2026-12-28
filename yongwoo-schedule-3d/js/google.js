/* ==== google.js ==== */
/* ══════════════ 구글 로그인 (드라이브·캘린더 공통) ══════════════
   한 번 승인하면 구글 드라이브(앱 전용 공간)와 구글 캘린더를 함께 씁니다.
   승인 창은 두 기능이 따로 띄우지 않고 이 한 곳에서만 엽니다. */
var GOOGLE_SCOPE_DRIVE = 'https://www.googleapis.com/auth/drive.appdata';
var GOOGLE_SCOPE_CALENDAR = 'https://www.googleapis.com/auth/calendar.events';
var GOOGLE_SCOPES = GOOGLE_SCOPE_DRIVE + ' ' + GOOGLE_SCOPE_CALENDAR;
var KEY_GOOGLE = 'yongwooSchedule.google.v1';

var GoogleAuth = (function () {
  var token = '';
  var tokenExp = 0;
  var scope = readScope();
  var gsiPromise = null;
  var inflight = null;
  var clientIdFn = null;

  function readScope() {
    try { return String((JSON.parse(localStorage.getItem(KEY_GOOGLE)) || {}).scope || ''); } catch (e) { return ''; }
  }
  function writeScope(s) {
    scope = String(s || '');
    try {
      localStorage.setItem(KEY_GOOGLE, JSON.stringify({ scope: scope, at: Date.now() }));
    } catch (e) {}
  }
  function clientId() {
    var v = '';
    try { v = clientIdFn ? String(clientIdFn() || '') : ''; } catch (e) { v = ''; }
    return v.trim() || DRIVE_DEFAULT_CLIENT_ID;
  }
  function loadGis() {
    if (window.google && window.google.accounts && window.google.accounts.oauth2) return Promise.resolve();
    if (gsiPromise) return gsiPromise;
    gsiPromise = new Promise(function (resolve, reject) {
      if (!navigator.onLine) { reject(new Error('offline')); return; }
      var s = document.createElement('script');
      s.src = 'https://accounts.google.com/gsi/client';
      s.async = true; s.defer = true;
      s.onload = function () {
        if (window.google && window.google.accounts && window.google.accounts.oauth2) resolve();
        else { gsiPromise = null; reject(new Error('gsi-unavailable')); }
      };
      s.onerror = function () { gsiPromise = null; reject(new Error('gsi-failed')); };
      document.head.appendChild(s);
    });
    return gsiPromise;
  }
  /* interactive=false 이면 조용히(팝업 없이) 토큰을 받아 봅니다.
     forceConsent=true 이면 캘린더 권한까지 다시 물어보는 동의 창을 엽니다. */
  function request(interactive, forceConsent) {
    if (inflight) return inflight;
    var p = loadGis().then(function () {
      return new Promise(function (resolve, reject) {
        var done = false;
        function finish(err, tk) {
          if (done) return;
          done = true;
          if (tk) resolve(tk); else reject(err || new Error('no-token'));
        }
        try {
          var client = window.google.accounts.oauth2.initTokenClient({
            client_id: clientId(),
            scope: GOOGLE_SCOPES,
            callback: function (resp) {
              if (resp && resp.access_token) {
                token = resp.access_token;
                tokenExp = Date.now() + (Number(resp.expires_in) || 3600) * 1000 - 90000;
                if (resp.scope) writeScope(resp.scope);
                finish(null, token);
              } else {
                finish(new Error(resp && resp.error ? resp.error : 'no-token'));
              }
            },
            error_callback: function (err) { finish(new Error(err && err.type ? err.type : 'popup')); }
          });
          client.requestAccessToken({ prompt: (forceConsent || interactive) ? 'consent' : '' });
        } catch (e) { finish(e); }
      });
    });
    inflight = p.then(function (tk) { inflight = null; return tk; }, function (e) { inflight = null; throw e; });
    return inflight;
  }
  function ensure(interactive) {
    if (token && Date.now() < tokenExp) return Promise.resolve(token);
    return request(!!interactive, false);
  }
  return {
    setClientIdSource: function (fn) { clientIdFn = fn; },
    clientId: clientId,
    ensure: ensure,
    consent: function () { return request(true, true); },
    invalidate: function () { token = ''; tokenExp = 0; },
    scope: function () { return scope; },
    /* 승인 기록이 없으면 아직 모르는 상태(권한 부족은 API 응답 403으로 판별) */
    calendarGranted: function () { return !scope || scope.indexOf('calendar') >= 0; },
    driveGranted: function () { return !scope || scope.indexOf('drive') >= 0; }
  };
})();
GoogleAuth.setClientIdSource(function () { return ScheduleDrive.clientId(); });
