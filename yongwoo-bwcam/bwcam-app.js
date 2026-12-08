/* ══════════════════════════════════════════════════════════════════════
   YW모노카메라 — 80~90년대 흑백 필름 카메라 (모바일 전용, 이 기기에만 저장)
   ─ 촬영: 후면 고화질 카메라(ImageCapture 우선) → 13종 필름 현상 → JPEG 95%
   ─ 현상실: 갤러리 사진 불러와 같은 필름으로 풀해상도 현상
   ─ 필름 롤: IndexedDB 보관 · 크게 보기 · 원본 비교 · 저장 · 공유 · 삭제
   ══════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  var VERSION = '1.0.0';
  var FILMS = window.YWBW_FILMS;
  var filmById = window.YWBW_FILM_BY_ID;
  var LS_KEY = 'ywMonoCamera.v1';
  var MAX_EDGE = 4096;          // 저장 최대 장변(약 1,260만 화소) — 200MP 원본도 안전하게
  var MAX_ROLL_PIXELS = 16e6;

  /* ── 상태 ─────────────────────────────────────────────── */
  var S = {
    film: 'trix400',
    aspect: 1.5,
    grid: true,
    prism: false,
    stamp: false,
    timer: 0,
    sound: true,
    mirror: true,
    ev: 0,
    bright: 0,
    contrast: 0,
    exp: 1,
    deviceId: ''
  };

  var els = {};
  var video = null, track = null, stream = null, imageCapture = null, caps = {};
  var devices = [];
  var roll = [];
  var thumbURLs = [];
  var viewer = { id: null, files: null, urls: [], showOrig: false, delArmed: false };
  var devSrc = null, devSourceName = '';
  var busy = false;
  var previewScale = 1;
  var frameTimes = [];
  var SC = {};                   // 시트 열림 상태

  /* ── 유틸 ─────────────────────────────────────────────── */
  function $(id) { return document.getElementById(id); }
  function raf() { return new Promise(function (r) { requestAnimationFrame(function () { requestAnimationFrame(r); }); }); }
  function now() { return Date.now(); }
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function fmtDate(ts) {
    var d = new Date(ts);
    return d.getFullYear() + '.' + pad(d.getMonth() + 1) + '.' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }
  function stampText(d) {
    d = d || new Date();
    return "'" + String(d.getFullYear()).slice(2) + ' ' + pad(d.getMonth() + 1) + ' ' + pad(d.getDate());
  }
  function fileStamp(d) {
    d = d || new Date();
    return '' + d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '_' + pad(d.getHours()) + pad(d.getMinutes()) + pad(d.getSeconds());
  }
  function safeName(s) { return String(s).replace(/[^\w가-힣]+/g, '').slice(0, 24) || 'YW모노'; }
  function clamp01(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
  function toast(msg) {
    els.toast.textContent = msg;
    els.toast.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { els.toast.classList.remove('show'); }, 2400);
  }
  function showBusy(t) { els.busyText.textContent = t || '현상 중…'; els.busy.hidden = false; }
  function hideBusy() { els.busy.hidden = true; }
  function withTimeout(p, ms) {
    return new Promise(function (res, rej) {
      var done = false;
      var t = setTimeout(function () { if (!done) { done = true; rej(new Error('timeout')); } }, ms);
      Promise.resolve(p).then(function (v) { if (!done) { done = true; clearTimeout(t); res(v); } },
        function (e) { if (!done) { done = true; clearTimeout(t); rej(e); } });
    });
  }

  /* ── 설정 저장 ────────────────────────────────────────── */
  function loadSettings() {
    try {
      var raw = localStorage.getItem(LS_KEY);
      if (!raw) return;
      var o = JSON.parse(raw);
      Object.keys(S).forEach(function (k) { if (o[k] !== undefined) S[k] = o[k]; });
    } catch (e) { /* 저장값이 깨져도 기본값으로 시작 */ }
    if (!filmById(S.film)) S.film = FILMS[0].id;
  }
  function saveSettings() {
    try { localStorage.setItem(LS_KEY, JSON.stringify(S)); } catch (e) {}
  }

  /* ══════════════════════════════════════════════════════
     필름 현상 엔진 — 미리보기와 최종 저장이 같은 코드를 씁니다.
     ══════════════════════════════════════════════════════ */
  var toneCache = {};

  function buildLuts(film, bright, contrast) {
    var lut = new Uint8ClampedArray(768);
    var k = film.k, black = film.black, white = film.white, gamma = film.gamma,
      lift = film.lift, roll = film.rolloff;
    var bAdj = (bright || 0) / 100 * 0.16;
    var cAdj = 1 + (contrast || 0) / 100 * 1.1;
    for (var v = 0; v < 256; v++) {
      var x = (v / 255 - black) / (white - black);
      x = x < 0 ? 0 : x > 1 ? 1 : x;
      var sm = x * x * (3 - 2 * x);              // S-커브
      var y = x * (1 - k) + sm * k;
      if (gamma !== 1) y = Math.pow(y, gamma);
      if (roll > 0) y = 1 - Math.pow(1 - y, 1 + roll);   // 하이라이트 롤오프
      y = lift + y * (1 - lift);                  // 매트 블랙(들뜬 암부)
      y = 0.5 + (y - 0.5) * cAdj;
      y += bAdj;
      y = y < 0 ? 0 : y > 1 ? 1 : y;
      var Y = y * 255;
      for (var c = 0; c < 3; c++) {
        var t = film.toneS[c] * (1 - y) + film.toneH[c] * y;   // 셀레늄·웜실버 토닝
        lut[v * 3 + c] = Y + t;
      }
    }
    return lut;
  }

  var NOISE = null;
  function noiseTile() {
    if (NOISE) return NOISE;
    NOISE = new Float32Array(256 * 256);
    var s = 0x2f6e2b1;
    for (var i = 0; i < NOISE.length; i++) {
      s = (s * 1664525 + 1013904223) & 0xffffffff;
      NOISE[i] = ((s >>> 8) & 255) / 255;
    }
    return NOISE;
  }

  /* 픽셀 단위 현상 — 채널 믹서 → 톤 커브 → 토닝 → 비네팅 → 그레인 */
  function processPixels(data, W, H, film, opts) {
    opts = opts || {};
    var lut = toneCache[film.id] && (opts.bright || 0) === 0 && (opts.contrast || 0) === 0
      ? toneCache[film.id]
      : buildLuts(film, opts.bright, opts.contrast);
    if ((opts.bright || 0) === 0 && (opts.contrast || 0) === 0) toneCache[film.id] = lut;

    var wr = Math.round(film.w[0] * 256);
    var wg = Math.round(film.w[1] * 256);
    var wb = 256 - wr - wg;
    var vig = film.vig * (opts.vignetteMul == null ? 1 : opts.vignetteMul);
    var amp = film.grain * 0.62 * (opts.grainMul == null ? 1 : opts.grainMul);
    var cell = Math.max(1, (W / 760) * film.gsize);

    var gxs = new Int32Array(W), vx2 = new Float32Array(W);
    var cx = (W - 1) / 2, cy = (H - 1) / 2;
    var maxR = Math.sqrt(cx * cx + cy * cy) || 1;
    for (var x = 0; x < W; x++) {
      var dx = (x - cx) / maxR;
      vx2[x] = dx * dx;
      gxs[x] = ((x / cell) | 0) & 255;
    }
    var noise = noiseTile();
    var p = 0;
    for (var y = 0; y < H; y++) {
      var dy = (y - cy) / maxR, vy2 = dy * dy;
      var gy = (((y / cell) | 0) & 255) << 8;
      for (var xx = 0; xx < W; xx++, p += 4) {
        var Y = (data[p] * wr + data[p + 1] * wg + data[p + 2] * wb) >> 8;
        if (Y > 255) Y = 255;
        var o = Y * 3;
        var f = 1 - vig * (vx2[xx] + vy2);
        if (f < 0) f = 0;
        var yn = Y * 0.00392157;
        var mid = 0.5 + 1.0 * (4 * yn * (1 - yn));       // 중간 계조에서 그레인이 가장 강함
        var g = ((noise[gy | gxs[xx]] - 0.5) * 2) * amp * mid;
        data[p] = lut[o] * f + g;
        data[p + 1] = lut[o + 1] * f + g;
        data[p + 2] = lut[o + 2] * f + g;
        data[p + 3] = 255;
      }
    }
  }

  function drawStamp(ctx, W, H, when) {
    var fs = Math.max(9, Math.round(W * 0.038));
    var pad = Math.round(W * 0.03);
    var txt = stampText(when);
    ctx.save();
    ctx.font = '700 ' + fs + 'px "Courier New", ui-monospace, SFMono-Regular, monospace';
    try { ctx.letterSpacing = Math.round(fs * 0.06) + 'px'; } catch (e) {}
    ctx.textAlign = 'right';
    ctx.textBaseline = 'bottom';
    ctx.fillStyle = '#ff9f43';
    ctx.shadowColor = 'rgba(255,150,40,.9)';
    ctx.shadowBlur = fs * 0.5;
    ctx.fillText(txt, W - pad, H - pad);
    ctx.shadowBlur = fs * 0.16;
    ctx.fillText(txt, W - pad, H - pad);
    ctx.restore();
  }

  function cropRect(sw, sh, ar) {
    var cw = sw, ch = sh;
    if (sw / sh > ar) cw = Math.round(sh * ar); else ch = Math.round(sw / ar);
    return { x: Math.round((sw - cw) / 2), y: Math.round((sh - ch) / 2), w: cw, h: ch };
  }

  function fitSize(sw, sh, maxW, maxH) {
    var s = Math.min(maxW / sw, maxH / sh, 1);
    return { w: Math.max(1, Math.round(sw * s)), h: Math.max(1, Math.round(sh * s)) };
  }

  /* 원본을 잘라/뒤집어 캔버스로 */
  function sourceCanvas(src, ar, mirror, maxEdge) {
    var sw = src.width, sh = src.height;
    var r = ar ? cropRect(sw, sh, ar) : { x: 0, y: 0, w: sw, h: sh };
    var outW = r.w, outH = r.h;
    var long = Math.max(outW, outH);
    if (maxEdge && long > maxEdge) {
      var sc = maxEdge / long;
      outW = Math.max(1, Math.round(outW * sc));
      outH = Math.max(1, Math.round(outH * sc));
    }
    var cv = document.createElement('canvas');
    cv.width = outW; cv.height = outH;
    var ctx = cv.getContext('2d');
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = 'high';
    if (mirror) { ctx.translate(outW, 0); ctx.scale(-1, 1); }
    ctx.drawImage(src, r.x, r.y, r.w, r.h, 0, 0, outW, outH);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    return cv;
  }

  /* 풀해상도 현상 — 최종 저장과 같은 경로 */
  function developSource(src, film, opts) {
    opts = opts || {};
    var cv = sourceCanvas(src, opts.aspect, opts.mirror, opts.maxEdge || MAX_EDGE);
    var ctx = cv.getContext('2d');
    var img = ctx.getImageData(0, 0, cv.width, cv.height);
    processPixels(img.data, cv.width, cv.height, film, { bright: opts.bright, contrast: opts.contrast });
    ctx.putImageData(img, 0, 0);
    if (opts.stamp) drawStamp(ctx, cv.width, cv.height, opts.date);
    return cv;
  }

  function toBlob(canvas, type, quality) {
    return new Promise(function (res, rej) {
      if (canvas.toBlob) canvas.toBlob(function (b) { b ? res(b) : rej(new Error('blob fail')); }, type, quality);
      else {
        try {
          var b64 = canvas.toDataURL(type, quality).split(',')[1];
          var bin = atob(b64), arr = new Uint8Array(bin.length);
          for (var i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
          res(new Blob([arr], { type: type }));
        } catch (e) { rej(e); }
      }
    });
  }

  function currentFilm() { return filmById(S.film); }

  function filmToneCSS(film) {
    if (film._tone) return film._tone;
    var lut = buildLuts(film, 0, 0);
    var stops = [0, 40, 80, 120, 160, 200, 240, 255].map(function (v) {
      var o = v * 3;
      return 'rgb(' + lut[o] + ',' + lut[o + 1] + ',' + lut[o + 2] + ') ' + Math.round(v / 255 * 100) + '%';
    });
    film._tone = 'linear-gradient(90deg,' + stops.join(',') + ')';
    return film._tone;
  }

  /* ══════════════════════════════════════════════════════
     IndexedDB 필름 롤
     ══════════════════════════════════════════════════════ */
  var DB = null;
  function openDB() {
    return new Promise(function (res, rej) {
      var req = indexedDB.open('ywMonoCamera', 1);
      req.onupgradeneeded = function () {
        var db = req.result;
        if (!db.objectStoreNames.contains('roll')) db.createObjectStore('roll', { keyPath: 'id' });
        if (!db.objectStoreNames.contains('files')) db.createObjectStore('files', { keyPath: 'id' });
      };
      req.onsuccess = function () { DB = req.result; res(DB); };
      req.onerror = function () { rej(req.error); };
    });
  }
  function store(name, mode) { return DB.transaction(name, mode).objectStore(name); }
  function reqP(r) {
    return new Promise(function (res, rej) { r.onsuccess = function () { res(r.result); }; r.onerror = function () { rej(r.error); }; });
  }
  function rollAdd(meta, files) {
    return new Promise(function (res, rej) {
      var t = DB.transaction(['roll', 'files'], 'readwrite');
      t.objectStore('roll').put(meta);
      t.objectStore('files').put({ id: meta.id, developed: files.developed, orig: files.orig, thumb: files.thumb });
      t.oncomplete = function () { res(); };
      t.onerror = function () { rej(t.error); };
      t.onabort = function () { rej(t.error); };
    });
  }
  function rollAll() {
    return reqP(store('roll', 'readonly').getAll()).then(function (list) {
      return list.sort(function (a, b) { return b.createdAt - a.createdAt; });
    });
  }
  function rollFiles(id) { return reqP(store('files', 'readonly').get(id)); }
  function rollDel(id) {
    return new Promise(function (res, rej) {
      var t = DB.transaction(['roll', 'files'], 'readwrite');
      t.objectStore('roll').delete(id);
      t.objectStore('files').delete(id);
      t.oncomplete = function () { res(); };
      t.onerror = function () { rej(t.error); };
    });
  }
  function rollClear() {
    return new Promise(function (res, rej) {
      var t = DB.transaction(['roll', 'files'], 'readwrite');
      t.objectStore('roll').clear();
      t.objectStore('files').clear();
      t.oncomplete = function () { res(); };
      t.onerror = function () { rej(t.error); };
    });
  }

  /* ══════════════════════════════════════════════════════
     카메라
     ══════════════════════════════════════════════════════ */
  function stopTracks() {
    if (stream) { stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} }); }
    stream = null; track = null; imageCapture = null; caps = {};
    if (video) video.srcObject = null;
  }

  function mirrorOn() { return !!S.mirror && isFront(); }
  function isFront() {
    if (S.deviceId) {
      for (var i = 0; i < devices.length; i++) if (devices[i].deviceId === S.deviceId) return /전면|front|user|face/i.test(devices[i].label || '');
    }
    if (track && track.getSettings) {
      var f = track.getSettings().facingMode;
      if (f) return f === 'user';
    }
    return false;
  }

  function deviceScore(d) {
    var l = (d.label || '').toLowerCase();
    var s = 0;
    if (/후면|back|rear|environment/.test(l)) s += 100;
    if (/전면|front|user|face/.test(l)) s -= 1000;
    if (/tele|망원/.test(l)) s -= 14;
    if (/ultra|초광|어안|macro|접사/.test(l)) s -= 20;
    if (/main|메인|wide|광각/.test(l)) s += 8;
    return s;
  }

  function shortLens(label, i) {
    var l = (label || '').trim();
    if (!l) return '카메라 ' + (i + 1);
    if (l.indexOf('/') >= 0) l = l.split('/').pop();
    l = l.replace(/camera/ig, '카메라').replace(/\s*\([^)]*\)\s*/g, ' ').replace(/\s+/g, ' ').trim();
    if (!l) return '카메라 ' + (i + 1);
    if (/전면|front|user|face/i.test(l) && l.length > 22) return '전면 카메라';
    if (/후면|back|rear|environment/i.test(l) && l.length > 22) return '후면 카메라';
    return l.length > 26 ? l.slice(0, 26) + '…' : l;
  }

  async function startCamera(opts) {
    opts = opts || {};
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      camMsg('카메라를 쓸 수 없어요', '이 브라우저는 카메라 기능을 지원하지 않습니다. 최신 Chrome에서 열어 주세요.', false);
      return false;
    }
    stopTracks();
    var video0 = { width: { ideal: 4096 }, height: { ideal: 3072 } };
    if (S.deviceId) video0.deviceId = { exact: S.deviceId };
    else video0.facingMode = { ideal: 'environment' };

    camMsg('카메라를 여는 중…', '후면 고화질 카메라를 준비하고 있습니다.', false);
    els.vfMsg.classList.add('show');
    els.btnStart.hidden = true;

    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: video0 });
    } catch (err) {
      if (err && (err.name === 'NotAllowedError' || err.name === 'SecurityError')) {
        camMsg('카메라 권한이 필요해요', '브라우저 설정에서 이 사이트의 카메라를 허용한 뒤 다시 눌러 주세요.', true);
        return false;
      }
      if (S.deviceId) {
        S.deviceId = ''; saveSettings();
        try {
          stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 4096 }, height: { ideal: 3072 } } });
        } catch (e2) { stream = null; }
      }
      if (!stream) {
        try { stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: true }); }
        catch (e3) {
          camMsg('카메라를 열지 못했어요', errText(e3), true);
          return false;
        }
      }
    }

    video.srcObject = stream;
    try { await video.play(); } catch (e) {}
    track = stream.getVideoTracks()[0] || null;
    if (!track) { camMsg('카메라를 열지 못했어요', '사용할 수 있는 카메라를 찾지 못했습니다.', true); return false; }

    try { imageCapture = ('ImageCapture' in window) ? new ImageCapture(track) : null; } catch (e) { imageCapture = null; }

    await refreshDevices(true);
    await applyHardware();
    els.vfMsg.classList.remove('show');
    updateCameraUI();
    startPreviewLoop();
    if (opts.toast) toast('카메라를 켰어요 · ' + (lensName() || '후면'));
    return true;
  }

  function errText(e) {
    if (!e) return '알 수 없는 오류입니다.';
    if (e.name === 'NotAllowedError') return '권한이 거부되었습니다. 브라우저 설정에서 카메라를 허용해 주세요.';
    if (e.name === 'NotFoundError') return '사용할 수 있는 카메라가 없습니다.';
    if (e.name === 'NotReadableError') return '다른 앱이 카메라를 쓰고 있습니다. 다른 앱을 닫고 다시 시도해 주세요.';
    return (e.name || 'Error') + ': ' + (e.message || '');
  }

  function camMsg(title, text, showBtn) {
    els.vfMsgTitle.textContent = title;
    els.vfMsgText.textContent = text;
    els.btnStart.hidden = !showBtn;
    els.vfMsg.classList.add('show');
  }

  async function refreshDevices(initial) {
    try {
      var list = await navigator.mediaDevices.enumerateDevices();
      devices = list.filter(function (d) { return d.kind === 'videoinput'; });
    } catch (e) { devices = []; }

    if (!devices.length && track) {
      var st = track.getSettings ? track.getSettings() : {};
      devices = [{ deviceId: st.deviceId || '', label: '현재 카메라', kind: 'videoinput' }];
    }
    // 자동 선택: 후면 메인
    if (initial && !S.deviceId && devices.length) {
      var best = devices[0], bs = deviceScore(best);
      for (var i = 1; i < devices.length; i++) {
        var s = deviceScore(devices[i]);
        if (s > bs) { bs = s; best = devices[i]; }
      }
      S.deviceId = best.deviceId || '';
      saveSettings();
    }
    buildLensList();
    updateCameraUI();
    readCapabilities();
  }

  function readCapabilities() {
    caps = {};
    if (track && track.getCapabilities) {
      try { caps = track.getCapabilities() || {}; } catch (e) { caps = {}; }
    }
    var torchOk = !!caps.torch;
    els.qFlash.disabled = !torchOk;
    els.qFlash.setAttribute('aria-disabled', torchOk ? 'false' : 'true');
    var evOk = typeof caps.exposureCompensation !== 'undefined';
    els.rngEv.disabled = !evOk;
    els.evNote.textContent = evOk ? '이 렌즈 지원' : '이 렌즈 미지원';
    if (!evOk) { S.ev = 0; } else {
      els.rngEv.min = caps.exposureCompensation.min != null ? caps.exposureCompensation.min : -2;
      els.rngEv.max = caps.exposureCompensation.max != null ? caps.exposureCompensation.max : 2;
      els.rngEv.step = caps.exposureCompensation.step || 0.5;
    }
    els.rngEv.value = S.ev;
    els.outEv.textContent = Number(S.ev).toFixed(1);
    if (!torchOk && S.flash) { S.flash = false; saveSettings(); }
    paintQuick();
  }

  async function applyHardware() {
    if (!track) return;
    var adv = [];
    if (typeof caps.exposureCompensation !== 'undefined' && S.ev) adv.push({ exposureCompensation: Number(S.ev) });
    if (caps.torch) adv.push({ torch: !!S.flash });
    if (!adv.length) return;
    try { await track.applyConstraints({ advanced: adv }); } catch (e) {}
  }

  function lensName() {
    for (var i = 0; i < devices.length; i++) if (devices[i].deviceId === S.deviceId) return shortLens(devices[i].label, i);
    return S.deviceId ? '카메라' : '';
  }

  function buildLensList() {
    var box = els.lensList;
    box.innerHTML = '';
    var auto = document.createElement('button');
    auto.className = 'lens-item';
    auto.setAttribute('aria-pressed', S.deviceId ? 'false' : 'true');
    auto.innerHTML = '<span class="li-ic">◎</span><span class="li-tx">자동 (후면 고화질 우선)</span>';
    auto.addEventListener('click', function () { S.deviceId = ''; saveSettings(); startCamera({ toast: true }); });
    box.appendChild(auto);

    devices.forEach(function (d, i) {
      var b = document.createElement('button');
      b.className = 'lens-item';
      var on = d.deviceId === S.deviceId;
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      var front = /전면|front|user|face/i.test(d.label || '');
      b.innerHTML = '<span class="li-ic">' + (front ? '🤳' : '📷') + '</span><span class="li-tx"></span>';
      b.querySelector('.li-tx').textContent = shortLens(d.label, i);
      b.addEventListener('click', function () {
        S.deviceId = d.deviceId || '';
        saveSettings();
        startCamera({ toast: true });
      });
      box.appendChild(b);
    });
  }

  async function switchLens() {
    if (!devices.length) { toast('전환할 렌즈가 없어요'); return; }
    var idx = 0;
    for (var i = 0; i < devices.length; i++) if (devices[i].deviceId === S.deviceId) idx = i;
    var next = devices[(idx + 1) % devices.length];
    S.deviceId = next.deviceId || '';
    saveSettings();
    await startCamera({ toast: true });
  }

  /* ══════════════════════════════════════════════════════
     미리보기 루프 (실시간 현상)
     ══════════════════════════════════════════════════════ */
  var loopOn = false, lastPaint = 0, paintMs = 0;
  function startPreviewLoop() { if (!loopOn) { loopOn = true; lastPaint = 0; requestAnimationFrame(tick); } }
  function tick(ts) {
    if (!loopOn) return;
    requestAnimationFrame(tick);
    if (!video || !video.videoWidth) return;
    if (document.hidden) return;
    if (ts - lastPaint < 33) return;              // 약 30fps
    lastPaint = ts;
    try { paintPreview(); } catch (e) { /* 한 프레임 실패는 넘어갑니다 */ }
  }

  function paintPreview() {
    var fw = els.vfFrame.clientWidth || 360;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var base = Math.min(900, Math.max(340, fw * dpr));
    var W = Math.round(base * previewScale);
    var ar = S.aspect;
    var H = Math.round(W / ar);
    W &= ~1; H &= ~1;
    if (W < 2 || H < 2) return;

    var cv = els.previewCanvas;
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    var ctx = cv.getContext('2d', { willReadFrequently: true });
    var r = cropRect(video.videoWidth, video.videoHeight, ar);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    if (mirrorOn()) { ctx.translate(W, 0); ctx.scale(-1, 1); }
    ctx.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, W, H);
    ctx.setTransform(1, 0, 0, 1, 0, 0);

    var t0 = performance.now();
    var img = ctx.getImageData(0, 0, W, H);
    processPixels(img.data, W, H, currentFilm(), { bright: S.bright, contrast: S.contrast });
    ctx.putImageData(img, 0, 0);
    if (S.stamp) drawStamp(ctx, W, H);
    paintMs = performance.now() - t0;

    frameTimes.push(paintMs);
    if (frameTimes.length > 30) frameTimes.shift();
    if (frameTimes.length === 30) {
      var avg = frameTimes.reduce(function (a, b) { return a + b; }, 0) / 30;
      if (avg > 42 && previewScale > 0.55) { previewScale = Math.max(0.55, previewScale * 0.82); frameTimes = []; }
      else if (avg < 16 && previewScale < 1) { previewScale = Math.min(1, previewScale * 1.08); frameTimes = []; }
    }
  }

  /* ══════════════════════════════════════════════════════
     촬영
     ══════════════════════════════════════════════════════ */
  /* JPEG 헤더에서 크기만 읽어, 200MP 원본도 안전한 크기로 디코드합니다. */
  function jpegSize(buf) {
    if (!buf || buf.length < 24) return null;
    if (buf[0] !== 0xFF || buf[1] !== 0xD8) return null;
    var i = 2;
    while (i < buf.length - 9) {
      if (buf[i] !== 0xFF) { i++; continue; }
      var m = buf[i + 1];
      if (m === 0xD8 || m === 0x01 || (m >= 0xD0 && m <= 0xD7)) { i += 2; continue; }
      if (m === 0xD9 || m === 0xDA) break;
      var len = (buf[i + 2] << 8) | buf[i + 3];
      if (len < 2) break;
      if ((m >= 0xC0 && m <= 0xC3) || (m >= 0xC5 && m <= 0xC7) || (m >= 0xC9 && m <= 0xCB) || (m >= 0xCD && m <= 0xCF)) {
        var h = (buf[i + 5] << 8) | buf[i + 6];
        var w = (buf[i + 7] << 8) | buf[i + 8];
        return { w: w, h: h };
      }
      i += 2 + len;
    }
    return null;
  }

  async function decodeStill(blob, maxEdge) {
    var dim = null;
    try {
      var head = new Uint8Array(await blob.slice(0, 131072).arrayBuffer());
      dim = jpegSize(head);
      if (dim && (!dim.w || !dim.h)) dim = null;
    } catch (e) { dim = null; }
    var opts = { imageOrientation: 'from-image' };
    if (dim && Math.max(dim.w, dim.h) > maxEdge) {
      if (dim.w >= dim.h) opts.resizeWidth = maxEdge; else opts.resizeHeight = maxEdge;
      opts.resizeQuality = 'high';
    }
    try { return await createImageBitmap(blob, opts); }
    catch (e) {
      return await createImageBitmap(blob);
    }
  }

  function grabFrame() {
    var vw = video.videoWidth, vh = video.videoHeight;
    var cv = document.createElement('canvas');
    cv.width = vw; cv.height = vh;
    var ctx = cv.getContext('2d');
    if (mirrorOn()) { ctx.translate(vw, 0); ctx.scale(-1, 1); }
    ctx.drawImage(video, 0, 0, vw, vh);
    return cv;
  }

  async function countdown(sec) {
    var el = els.countdown;
    el.hidden = false;
    var n = sec;
    el.textContent = n;
    beep(784, .07);
    return new Promise(function (res) {
      var iv = setInterval(function () {
        n--;
        if (n <= 0) {
          clearInterval(iv);
          el.hidden = true;
          res();
          return;
        }
        el.textContent = n;
        el.style.animation = 'none';
        void el.offsetWidth;
        el.style.animation = '';
        beep(784, .07);
      }, 1000);
    });
  }

  function flashScreen() {
    els.vfFlash.classList.remove('go');
    void els.vfFlash.offsetWidth;
    els.vfFlash.classList.add('go');
  }

  async function capture() {
    if (busy) return null;
    if (!track) { toast('카메라를 먼저 켜 주세요'); startCamera(); return null; }
    if (S.timer > 0) {
      els.btnShutter.disabled = true;
      await countdown(S.timer);
      els.btnShutter.disabled = false;
    }
    busy = true;
    els.btnShutter.disabled = true;
    flashScreen();
    playShutter();

    var film = currentFilm();
    var useStamp = !!S.stamp;
    var ar = S.aspect, mir = mirrorOn();
    var t0 = now();
    try {
      showBusy('현상 중…');
      await raf();

      var src = null, from = 'video';
      if (imageCapture && typeof imageCapture.takePhoto === 'function') {
        try {
          var blob = await withTimeout(imageCapture.takePhoto(), 6000);
          if (blob && blob.size) {
            src = await decodeStill(blob, MAX_EDGE);
            from = 'imagecapture';
          }
        } catch (e) { src = null; }
      }
      if (!src) { src = grabFrame(); from = 'video'; }

      var out = developSource(src, film, {
        aspect: ar, mirror: mir, stamp: useStamp, date: new Date(),
        maxEdge: MAX_EDGE, bright: S.bright, contrast: S.contrast
      });
      var developed = await toBlob(out, 'image/jpeg', 0.95);

      var origCv = sourceCanvas(src, ar, mir, 2048);
      var orig = await toBlob(origCv, 'image/jpeg', 0.88);

      var thumbCv = sourceCanvas(out, null, false, 520);
      var thumb = await toBlob(thumbCv, 'image/jpeg', 0.8);

      var id = 's' + now() + '_' + Math.random().toString(36).slice(2, 6);
      var meta = {
        id: id, createdAt: now(), filmId: film.id, filmName: film.name,
        w: out.width, h: out.height, aspect: ar, source: 'camera',
        stamp: useStamp, bytes: developed.size, origBytes: orig.size,
        from: from, device: lensName() || ''
      };
      await rollAdd(meta, { developed: developed, orig: orig, thumb: thumb });

      S.exp = S.exp >= 36 ? 1 : S.exp + 1;
      saveSettings();
      updateExp();
      await refreshRollUI();
      toast(film.name + ' · 필름 롤에 담았어요');

      if (navigator.storage && navigator.storage.persist) { try { navigator.storage.persist(); } catch (e) {} }
      return meta;
    } catch (err) {
      toast('촬영에 실패했어요 · ' + (err && err.message ? err.message : err));
      return null;
    } finally {
      hideBusy();
      busy = false;
      els.btnShutter.disabled = false;
      paintMeta();
      var dt = now() - t0;
      if (dt < 300) await new Promise(function (r) { setTimeout(r, 300 - dt); });
    }
  }

  /* ══════════════════════════════════════════════════════
     현상실 (사진 불러오기)
     ══════════════════════════════════════════════════════ */
  async function loadDevFile(file) {
    if (!file) return;
    if (!/^image\//.test(file.type || '') && !/\.(jpe?g|png|webp|heic|heif)$/i.test(file.name || '')) {
      toast('사진 파일이 아니에요');
      return;
    }
    try {
      var bmp;
      try { bmp = await createImageBitmap(file, { imageOrientation: 'from-image' }); }
      catch (e1) { bmp = await createImageBitmap(file); }
      if (devSrc && devSrc.close && devSrc !== bmp) { try { devSrc.close(); } catch (e) {} }
      devSrc = bmp;
      devSourceName = file.name || 'photo';
      els.devEmpty.hidden = true;
      els.devStage.classList.add('has-photo');
      els.devApply.disabled = false;
      els.devAgain.hidden = false;
      renderDevPreview();
      toast('사진을 불러왔어요 · 필름을 골라 보세요');
    } catch (e) {
      toast('이 사진은 열 수 없어요 · JPG/PNG로 다시 시도해 주세요');
    }
  }

  function renderDevPreview() {
    if (!devSrc) return;
    var stageW = els.devStage.clientWidth || 360;
    var maxW = Math.min(900, Math.max(320, stageW * Math.min(window.devicePixelRatio || 1, 2)));
    var maxH = Math.max(240, Math.round(window.innerHeight * 0.38));
    var f = fitSize(devSrc.width, devSrc.height, maxW, maxH);
    var cv = els.devCanvas;
    cv.width = f.w; cv.height = f.h;
    var ctx = cv.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(devSrc, 0, 0, f.w, f.h);
    var img = ctx.getImageData(0, 0, f.w, f.h);
    processPixels(img.data, f.w, f.h, currentFilm(), { bright: Number(els.devBright.value), contrast: 0 });
    ctx.putImageData(img, 0, 0);
    if (els.devStamp.checked) drawStamp(ctx, f.w, f.h);
    els.devEmpty.hidden = true;
    els.devStage.classList.add('has-photo');
  }

  var devTimer = 0;
  function renderDevPreviewSoon() {
    clearTimeout(devTimer);
    devTimer = setTimeout(function () { renderDevPreview(); }, 40);
  }

  async function applyDevelop() {
    if (!devSrc || busy) return;
    busy = true;
    els.devApply.disabled = true;
    try {
      showBusy('풀해상도로 현상 중…');
      await raf();
      var film = currentFilm();
      var out = developSource(devSrc, film, {
        aspect: null, mirror: false, stamp: els.devStamp.checked, date: new Date(),
        maxEdge: MAX_EDGE, bright: Number(els.devBright.value), contrast: 0
      });
      var developed = await toBlob(out, 'image/jpeg', 0.95);
      var origCv = sourceCanvas(devSrc, null, false, 2048);
      var orig = await toBlob(origCv, 'image/jpeg', 0.88);
      var thumbCv = sourceCanvas(out, null, false, 520);
      var thumb = await toBlob(thumbCv, 'image/jpeg', 0.8);

      var id = 'd' + now() + '_' + Math.random().toString(36).slice(2, 6);
      var meta = {
        id: id, createdAt: now(), filmId: film.id, filmName: film.name,
        w: out.width, h: out.height, aspect: out.width / out.height, source: 'import',
        stamp: els.devStamp.checked, bytes: developed.size, origBytes: orig.size,
        from: 'file', name: devSourceName
      };
      await rollAdd(meta, { developed: developed, orig: orig, thumb: thumb });

      await refreshRollUI();
      closeSheet('sheetDevelop');
      S.exp = S.exp >= 36 ? 1 : S.exp + 1;
      saveSettings();
      updateExp();
      toast(film.name + ' · 현상 완료, 필름 롤에 담았어요');
      openViewer(id);
    } catch (e) {
      toast('현상에 실패했어요 · ' + (e && e.message ? e.message : e));
    } finally {
      hideBusy();
      busy = false;
      els.devApply.disabled = !devSrc;
    }
  }

  /* ══════════════════════════════════════════════════════
     필름 롤 UI
     ══════════════════════════════════════════════════════ */
  async function refreshRollUI() {
    try { roll = await rollAll(); } catch (e) { roll = []; }
    thumbURLs.forEach(function (u) { try { URL.revokeObjectURL(u); } catch (e) {} });
    thumbURLs = [];

    var n = roll.length;
    els.rollCount.textContent = n;
    els.rollCountSheet.textContent = n;
    els.rollCountAside.textContent = n + '장';
    els.rollEmpty.hidden = n > 0;
    els.rollEmptyAside.hidden = n > 0;

    // 그리드
    var grid = els.rollGrid;
    grid.innerHTML = '';
    roll.forEach(function (rec) {
      grid.appendChild(shotButton(rec));
    });

    // PC 보조 패널 (최근 4장)
    var strip = els.rollDesktop;
    strip.innerHTML = '';
    roll.slice(0, 4).forEach(function (rec) { strip.appendChild(shotButton(rec)); });

    // 하단 썸네일
    if (roll.length) {
      var f = await rollFiles(roll[0].id);
      if (f && f.thumb) {
        var u = URL.createObjectURL(f.thumb);
        thumbURLs.push(u);
        els.rollThumb.src = u;
        els.rollThumb.hidden = false;
        els.rollThumbPh.hidden = true;
      }
    } else {
      els.rollThumb.hidden = true;
      els.rollThumbPh.hidden = false;
    }
    updateStorageNote();
  }

  function shotButton(rec) {
    var b = document.createElement('button');
    b.className = 'shot';
    b.type = 'button';
    b.dataset.id = rec.id;
    b.setAttribute('aria-label', rec.filmName + ' 사진 크게 보기');
    var img = document.createElement('img');
    img.alt = '';
    img.loading = 'lazy';
    b.appendChild(img);
    var lab = document.createElement('span');
    lab.className = 'sh-film';
    lab.textContent = rec.filmName;
    b.appendChild(lab);
    b.addEventListener('click', function () { openViewer(rec.id); });
    rollFiles(rec.id).then(function (f) {
      if (!f || !f.thumb) return;
      var u = URL.createObjectURL(f.thumb);
      thumbURLs.push(u);
      img.src = u;
    }).catch(function () {});
    return b;
  }

  function updateStorageNote() {
    var el = els.storageNote;
    if (!el) return;
    var total = roll.reduce(function (a, r) { return a + (r.bytes || 0); }, 0);
    var txt = '필름 롤 ' + roll.length + '장 · 약 ' + (total / 1048576).toFixed(1) + 'MB';
    if (navigator.storage && navigator.storage.estimate) {
      navigator.storage.estimate().then(function (est) {
        var use = est.usage ? (est.usage / 1048576).toFixed(1) : null;
        var quota = est.quota ? Math.round(est.quota / 1048576) : null;
        el.textContent = txt + (use && quota ? ' · 이 기기 사용 ' + use + 'MB / ' + quota + 'MB' : '');
      }).catch(function () { el.textContent = txt; });
    } else el.textContent = txt;
  }

  /* ══════════════════════════════════════════════════════
     큰 보기 (비교·저장·공유·삭제)
     ══════════════════════════════════════════════════════ */
  async function openViewer(id) {
    var rec = null;
    for (var i = 0; i < roll.length; i++) if (roll[i].id === id) rec = roll[i];
    if (!rec) { toast('사진을 찾을 수 없어요'); return; }
    var files = await rollFiles(id);
    if (!files) { toast('사진을 불러오지 못했어요'); return; }

    viewer.id = id;
    viewer.files = files;
    viewer.files.meta = rec;
    viewer.showOrig = false;
    viewer.delArmed = false;
    viewer.urls.forEach(function (u) { try { URL.revokeObjectURL(u); } catch (e) {} });
    viewer.urls = [];

    var du = URL.createObjectURL(files.developed);
    var ou = URL.createObjectURL(files.orig);
    viewer.urls.push(du, ou);

    els.vwImg.src = du;
    els.vwOrig.src = ou;
    els.vwOrig.hidden = true;
    els.vwImg.hidden = false;
    els.vwImg.classList.remove('cmp');
    els.vwTag.hidden = true;
    els.vwCompare.classList.remove('on');
    els.vwCompare.innerHTML = '<span aria-hidden="true">🔍</span>원본 비교';

    els.vwTitle.textContent = rec.filmName;
    els.vwMeta.textContent = rec.w + '×' + rec.h + ' · ' + (rec.bytes / 1048576).toFixed(1) + 'MB · ' + fmtDate(rec.createdAt) + (rec.source === 'import' ? ' · 현상실' : '');
    els.vwDelete.textContent = '';
    els.vwDelete.innerHTML = '<span aria-hidden="true">🗑</span>삭제';
    els.vwDelete.classList.remove('confirm');
    els.vwShare.disabled = false;
    els.viewer.hidden = false;
    document.body.style.overflow = 'hidden';
    document.body.classList.add('sheet-open');
    document.body.classList.add('viewer-open');
  }

  function closeViewer() {
    els.viewer.hidden = true;
    els.vwImg.removeAttribute('src');
    els.vwOrig.removeAttribute('src');
    viewer.urls.forEach(function (u) { try { URL.revokeObjectURL(u); } catch (e) {} });
    viewer.urls = [];
    viewer.files = null; viewer.id = null;
    document.body.classList.remove('viewer-open');
    if (document.querySelector('.sheet:not([hidden])')) {
      document.body.style.overflow = 'hidden';
      document.body.classList.add('sheet-open');
    } else {
      document.body.style.overflow = '';
      document.body.classList.remove('sheet-open');
    }
  }

  function fileNameFor(rec) {
    return 'YW모노_' + fileStamp(new Date(rec.createdAt)) + '_' + safeName(rec.filmName).replace(/\s+/g, '') + '.jpg';
  }

  function downloadBlob(blob, name) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = name || ('YW모노_' + fileStamp() + '.jpg');
    a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    setTimeout(function () {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 1200);
  }

  function saveCurrent() {
    if (!viewer.files) return;
    downloadBlob(viewer.files.developed, fileNameFor(viewer.files.meta));
    toast('저장했어요 · 다운로드/갤러리에서 확인하세요');
  }

  async function shareCurrent() {
    if (!viewer.files) return;
    var rec = viewer.files.meta;
    var file = new File([viewer.files.developed], fileNameFor(rec), { type: 'image/jpeg' });
    try {
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], title: 'YW모노카메라 · ' + rec.filmName, text: rec.filmName + ' 필름으로 담은 흑백 사진' });
        return;
      }
    } catch (e) {
      if (e && e.name === 'AbortError') return;
    }
    toast('이 브라우저는 사진 공유를 지원하지 않아 저장으로 대신합니다');
    saveCurrent();
  }

  function toggleCompare() {
    if (!viewer.files) return;
    viewer.showOrig = !viewer.showOrig;
    els.vwImg.hidden = viewer.showOrig;
    els.vwOrig.hidden = !viewer.showOrig;
    els.vwTag.hidden = !viewer.showOrig;
    els.vwCompare.classList.toggle('on', viewer.showOrig);
    els.vwCompare.innerHTML = '<span aria-hidden="true">🔍</span>' + (viewer.showOrig ? '현상본 보기' : '원본 비교');
  }

  async function deleteCurrent() {
    if (!viewer.files) return;
    if (!viewer.delArmed) {
      viewer.delArmed = true;
      els.vwDelete.classList.add('confirm');
      els.vwDelete.innerHTML = '<span aria-hidden="true">🗑</span>정말 삭제?';
      setTimeout(function () {
        if (!viewer.delArmed) return;
        viewer.delArmed = false;
        els.vwDelete.classList.remove('confirm');
        els.vwDelete.innerHTML = '<span aria-hidden="true">🗑</span>삭제';
      }, 3500);
      return;
    }
    var id = viewer.id;
    await rollDel(id);
    closeViewer();
    await refreshRollUI();
    toast('사진을 삭제했어요');
  }

  /* ══════════════════════════════════════════════════════
     UI 렌더
     ══════════════════════════════════════════════════════ */
  function makeChip(film, target) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'fchip';
    b.dataset.id = film.id;
    b.setAttribute('role', 'tab');
    b.setAttribute('aria-selected', film.id === S.film ? 'true' : 'false');
    b.setAttribute('aria-label', film.name + (film.portrait ? ' — 인물 전용' : ''));
    var bar = document.createElement('span');
    bar.className = 'fc-bar';
    bar.style.background = filmToneCSS(film);
    var nm = document.createElement('span');
    nm.className = 'fc-nm';
    nm.textContent = film.name;
    var iso = document.createElement('span');
    iso.className = 'fc-iso';
    iso.textContent = 'ISO ' + film.iso + ' · ' + film.shutter;
    b.appendChild(bar); b.appendChild(nm); b.appendChild(iso);
    if (film.portrait) {
      var bd = document.createElement('span');
      bd.className = 'fc-badge';
      bd.textContent = '인물';
      b.appendChild(bd);
    }
    b.addEventListener('click', function () { selectFilm(film.id); });
    target.appendChild(b);
    return b;
  }

  function makeCard(film) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'fcard';
    b.dataset.id = film.id;
    b.setAttribute('aria-selected', film.id === S.film ? 'true' : 'false');
    var sw = document.createElement('span');
    sw.className = 'fcs';
    sw.style.background = filmToneCSS(film);
    var body = document.createElement('span');
    body.className = 'fc-body';
    body.innerHTML =
      '<span class="fc-t"><b></b>' + (film.portrait ? '<span class="badge-p">인물 전용</span>' : '') + '</span>' +
      '<span class="fc-m"></span><span class="fc-d"></span>' +
      '<span class="fc-tr"><span>대비 <b>' + film.traits.contrast + '</b></span><span>입자 <b>' + film.traits.grain + '</b></span><span>추천 <b>' + film.traits.best + '</b></span></span>';
    body.querySelector('.fc-t b').textContent = film.name;
    body.querySelector('.fc-m').textContent = film.meta;
    body.querySelector('.fc-d').textContent = film.desc;
    b.appendChild(sw); b.appendChild(body);
    b.addEventListener('click', function () { selectFilm(film.id); });
    return b;
  }

  function renderFilms() {
    els.filmstrip.innerHTML = '';
    FILMS.forEach(function (f) { makeChip(f, els.filmstrip); });
    els.filmstripDev.innerHTML = '';
    FILMS.forEach(function (f) { makeChip(f, els.filmstripDev); });
    els.libSheet.innerHTML = '';
    FILMS.forEach(function (f) { els.libSheet.appendChild(makeCard(f)); });
    els.libDesktop.innerHTML = '';
    FILMS.forEach(function (f) { els.libDesktop.appendChild(makeCard(f)); });
    markFilmSelection();
  }

  function markFilmSelection() {
    [els.filmstrip, els.filmstripDev, els.libSheet, els.libDesktop].forEach(function (box) {
      if (!box) return;
      Array.prototype.forEach.call(box.children, function (el) {
        if (el.dataset && el.dataset.id) el.setAttribute(el.classList.contains('fchip') ? 'aria-selected' : 'aria-selected', el.dataset.id === S.film ? 'true' : 'false');
      });
    });
    [els.filmstrip, els.filmstripDev].forEach(function (box) {
      if (!box || box.offsetParent === null) return;
      var sel = box.querySelector('[data-id="' + S.film + '"]');
      if (sel && sel.scrollIntoView) {
        try { sel.scrollIntoView({ block: 'nearest', inline: 'center', behavior: 'smooth' }); } catch (e) {}
      }
    });
  }

  function selectFilm(id) {
    if (!filmById(id)) return;
    S.film = id;
    saveSettings();
    markFilmSelection();
    paintFilm();
    if (!els.sheetFilm.hidden) closeSheet('sheetFilm');
    if (devSrc) renderDevPreviewSoon();
  }

  function paintFilm() {
    var f = currentFilm();
    els.fiName.textContent = f.name;
    els.fiMeta.textContent = f.meta;
    els.fiDesc.textContent = f.desc;
    els.fiContrast.textContent = f.traits.contrast;
    els.fiGrain.textContent = f.traits.grain;
    els.fiBest.textContent = f.traits.best;
    els.hudFilm.textContent = f.name;
    els.hudIso.textContent = 'ISO ' + f.iso + (f.push ? ' · PUSH ' + f.push : '');
    els.hudShutter.textContent = f.shutter;
    els.hudF.textContent = f.aperture;
    paintMeta();
  }

  function paintMeta() {
    var f = currentFilm();
    els.deckMeta.textContent = 'ISO ' + f.iso + ' · ' + f.shutter + ' · ' + f.aperture;
  }

  function updateExp() {
    els.hudExp.textContent = 'EXP ' + pad(S.exp);
    els.hudLeft.textContent = (36 - ((S.exp - 1) % 36)) + ' EXP';
    paintQuick();
  }

  function aspectText(a) {
    return a === 1 ? '1:1' : a === 1.5 ? '3:2' : a === 1.33333 ? '4:3' : '16:9';
  }

  function setAspect(a) {
    S.aspect = Number(a);
    saveSettings();
    els.vfFrame.style.setProperty('--ar', S.aspect);
    els.vfFrame.dataset.aspect = aspectText(S.aspect);
    els.qAspectTx.textContent = aspectText(S.aspect);
    fitFrame();
    paintQuick();
    paintResolution();
  }

  function setTimer(sec) {
    S.timer = Number(sec) || 0;
    saveSettings();
    paintQuick();
  }

  function toggleFlash() {
    if (!caps.torch) { toast('이 렌즈는 플래시(토치)를 지원하지 않아요'); return; }
    S.flash = !S.flash;
    saveSettings();
    applyHardware();
    paintQuick();
    toast(S.flash ? '플래시를 켰어요' : '플래시를 껐어요');
  }

  function paintQuick() {
    setPressed(els.qGrid, !!S.grid);
    setPressed(els.qPrism, !!S.prism);
    setPressed(els.qStamp, !!S.stamp);
    setPressed(els.qTimer, S.timer > 0);
    setPressed(els.qAspect, true);
    setPressed(els.qFlash, !!S.flash);
    els.qTimerTx.textContent = S.timer ? '타이머 ' + S.timer + '초' : '타이머 끔';
    els.qAspectTx.textContent = aspectText(S.aspect);
    els.grid.classList.toggle('on', !!S.grid);
    els.prism.classList.toggle('on', !!S.prism);
    els.qFlash.classList.toggle('on', !!S.flash);
    // 설정 시트
    setPressedAll(els.segAspect, 'aspect', S.aspect);
    setPressedAll(els.segTimer, 'timer', S.timer);
    if (els.swSound) els.swSound.checked = !!S.sound;
    if (els.swMirror) els.swMirror.checked = !!S.mirror;
    if (els.swGrid) els.swGrid.checked = !!S.grid;
    if (els.swPrism) els.swPrism.checked = !!S.prism;
    if (els.swStamp) els.swStamp.checked = !!S.stamp;
  }

  function setPressed(el, on) { if (el) el.setAttribute('aria-pressed', on ? 'true' : 'false'); }
  function setPressedAll(box, key, val) {
    if (!box) return;
    Array.prototype.forEach.call(box.children, function (b) {
      var v = b.dataset[key];
      b.setAttribute('aria-pressed', v !== undefined && Number(v) === Number(val) ? 'true' : 'false');
    });
  }

  function fitFrame() {
    var stage = els.vfStage;
    if (!stage) return;
    var aw = stage.clientWidth, ah = stage.clientHeight;
    if (!aw || !ah) return;
    var ar = S.aspect;
    var w = aw, h = w / ar;
    if (h > ah) { h = ah; w = h * ar; }
    if (w < 40 || h < 30) return;
    els.vfFrame.style.width = Math.round(w) + 'px';
    els.vfFrame.style.height = Math.round(h) + 'px';
  }

  function paintResolution() {
    if (track && track.getSettings) {
      var s = track.getSettings();
      if (s.width && s.height) {
        els.hudRes.textContent = s.width + '×' + s.height;
        els.deckSize.textContent = s.width + '×' + s.height + ' 최고 화질';
        return;
      }
    }
    els.hudRes.textContent = '4096×3072';
    els.deckSize.textContent = '최고 화질';
  }

  function updateCameraUI() {
    els.lensLabel.textContent = lensName() || '후면 카메라';
    paintResolution();
  }

  /* ── 시트 ─────────────────────────────────────────────── */
  var lastFocus = null;
  function openSheet(id) {
    var el = $(id);
    if (!el) return;
    lastFocus = document.activeElement;
    el.hidden = false;
    document.body.style.overflow = 'hidden';
    document.body.classList.add('sheet-open');
    if (id === 'sheetFilm') markFilmSelection();
    if (id === 'sheetRoll') refreshRollUI();
    if (id === 'sheetSettings') { updateStorageNote(); buildLensList(); paintQuick(); }
    var x = el.querySelector('.x');
    if (x) setTimeout(function () { try { x.focus({ preventScroll: true }); } catch (e) {} }, 60);
  }
  function closeSheet(id) {
    var el = $(id);
    if (!el) return;
    el.hidden = true;
    if (!document.querySelector('.sheet:not([hidden])') && els.viewer.hidden) {
      document.body.style.overflow = '';
      document.body.classList.remove('sheet-open');
    }
    if (lastFocus && lastFocus.focus) { try { lastFocus.focus({ preventScroll: true }); } catch (e) {} }
  }

  /* ══════════════════════════════════════════════════════
     사운드
     ══════════════════════════════════════════════════════ */
  var AC = null;
  function audioCtx() {
    if (!AC) {
      var C = window.AudioContext || window.webkitAudioContext;
      if (!C) return null;
      try { AC = new C(); } catch (e) { return null; }
    }
    if (AC.state === 'suspended') { try { AC.resume(); } catch (e) {} }
    return AC;
  }
  function noiseClick(ac, at, gain, freq, dur) {
    var len = Math.max(1, Math.ceil(ac.sampleRate * dur));
    var buf = ac.createBuffer(1, len, ac.sampleRate);
    var d = buf.getChannelData(0);
    for (var i = 0; i < len; i++) {
      var e = Math.pow(1 - i / len, 2.2);
      d[i] = (Math.random() * 2 - 1) * e;
    }
    var src = ac.createBufferSource(); src.buffer = buf;
    var bp = ac.createBiquadFilter(); bp.type = 'bandpass'; bp.frequency.value = freq; bp.Q.value = 1.1;
    var g = ac.createGain(); g.gain.value = gain;
    src.connect(bp); bp.connect(g); g.connect(ac.destination);
    src.start(at);
  }
  function playShutter() {
    if (!S.sound) return;
    var ac = audioCtx(); if (!ac) return;
    var t = ac.currentTime + 0.005;
    noiseClick(ac, t, 0.5, 2700, 0.05);              // 미러 업 '찰'
    noiseClick(ac, t + 0.085, 0.3, 3600, 0.03);      // 셔터 '칵'
    var osc = ac.createOscillator(), g = ac.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(165, t);
    osc.frequency.exponentialRampToValueAtTime(58, t + 0.1);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.3, t + 0.006);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.17);
    osc.connect(g); g.connect(ac.destination);
    osc.start(t); osc.stop(t + 0.19);
    noiseClick(ac, t + 0.14, 0.2, 1900, 0.05);       // 필름 감기
  }
  function beep(freq, dur) {
    if (!S.sound) return;
    var ac = audioCtx(); if (!ac) return;
    var t = ac.currentTime + 0.005;
    var o = ac.createOscillator(), g = ac.createGain();
    o.type = 'sine'; o.frequency.value = freq || 880;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.12, t + 0.005);
    g.gain.exponentialRampToValueAtTime(0.0001, t + (dur || 0.06));
    o.connect(g); g.connect(ac.destination);
    o.start(t); o.stop(t + (dur || 0.07));
  }

  /* ══════════════════════════════════════════════════════
     초기화
     ══════════════════════════════════════════════════════ */
  function bindEls() {
    ['app', 'brand', 'topbar', 'vf', 'vfFrame', 'video', 'previewCanvas', 'overlay', 'grid', 'prism',
      'vfStage', 'countdown', 'vfFlash', 'vfMsg', 'vfMsgTitle', 'vfMsgText', 'btnStart', 'hudFilm', 'hudIso',
      'hudShutter', 'hudF', 'hudExp', 'hudLeft', 'hudRes', 'fiName', 'fiMeta', 'fiDesc', 'fiContrast',
      'fiGrain', 'fiBest', 'filmstrip', 'filmstripDev', 'qGrid', 'qPrism', 'qStamp', 'qTimer', 'qTimerTx',
      'qAspect', 'qAspectTx', 'qFlash', 'rollThumb', 'rollThumbPh', 'btnRollThumb', 'btnShutter', 'btnSwap',
      'lensLabel', 'deckMeta', 'deckSize', 'btnDevelop', 'btnRoll', 'btnSettings', 'rollCount',
      'libSheet', 'libDesktop', 'sheetFilm', 'sheetRoll', 'sheetSettings', 'sheetDevelop', 'rollGrid',
      'rollEmpty', 'rollCountSheet', 'rollCountAside', 'rollDesktop', 'rollEmptyAside',
      'lensList', 'segAspect', 'segTimer', 'rngEv', 'outEv', 'evNote', 'rngBright', 'outBright',
      'rngContrast', 'outContrast', 'swSound', 'swMirror', 'swGrid', 'swPrism', 'swStamp',
      'storageNote', 'btnResetRoll', 'devStage', 'devCanvas', 'devEmpty', 'devPick', 'devApply',
      'devAgain', 'devStamp', 'devBright', 'devOutBright', 'fileInput', 'viewer', 'vwClose', 'vwTitle',
      'vwStage', 'vwImg', 'vwOrig', 'vwTag', 'vwMeta', 'vwSave', 'vwShare', 'vwCompare', 'vwDelete',
      'busy', 'busyText', 'toast'].forEach(function (id) { els[id] = $(id); });
    video = els.video;
    els.canvas = els.previewCanvas;
  }

  function wire() {
    els.btnStart.addEventListener('click', function () {
      audioCtx();
      startCamera({ toast: false });
    });
    els.btnShutter.addEventListener('click', function () { audioCtx(); capture(); });
    els.btnSwap.addEventListener('click', switchLens);
    els.btnRollThumb.addEventListener('click', function () { openSheet('sheetRoll'); });
    els.btnRoll.addEventListener('click', function () { openSheet('sheetRoll'); });
    els.btnDevelop.addEventListener('click', function () {
      openSheet('sheetDevelop');
      if (!devSrc) { /* 사진을 고르게 안내 */ }
    });
    els.btnSettings.addEventListener('click', function () { openSheet('sheetSettings'); });
    els.devPick.addEventListener('click', function () { els.fileInput.value = ''; els.fileInput.click(); });
    els.devAgain.addEventListener('click', function () { els.fileInput.value = ''; els.fileInput.click(); });
    els.fileInput.addEventListener('change', function (e) {
      var f = e.target.files && e.target.files[0];
      if (f) loadDevFile(f);
    });
    els.qGrid.addEventListener('click', function () { S.grid = !S.grid; saveSettings(); paintQuick(); });
    els.qPrism.addEventListener('click', function () { S.prism = !S.prism; saveSettings(); paintQuick(); });
    els.qStamp.addEventListener('click', function () { S.stamp = !S.stamp; saveSettings(); paintQuick(); });
    els.qFlash.addEventListener('click', toggleFlash);
    els.qTimer.addEventListener('click', function () {
      var order = [0, 3, 10];
      var i = order.indexOf(S.timer);
      setTimer(order[(i + 1) % order.length]);
    });
    els.qAspect.addEventListener('click', function () {
      var order = [1.5, 1.33333, 1, 1.77778];
      var i = order.indexOf(S.aspect);
      setAspect(order[(i + 1) % order.length]);
    });
    els.qAspect.addEventListener('dblclick', function () { openSheet('sheetFilm'); });

    // 필름 정보 카드를 누르면 라이브러리
    els.filmstrip.addEventListener('wheel', function (e) {
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) { els.filmstrip.scrollLeft += e.deltaY; e.preventDefault(); }
    }, { passive: false });

    // 설정
    els.segAspect.addEventListener('click', function (e) {
      var b = e.target.closest('button[data-aspect]');
      if (b) setAspect(Number(b.dataset.aspect));
    });
    els.segTimer.addEventListener('click', function (e) {
      var b = e.target.closest('button[data-timer]');
      if (b) setTimer(Number(b.dataset.timer));
    });
    els.swGrid.addEventListener('change', function () { S.grid = els.swGrid.checked; saveSettings(); paintQuick(); });
    els.swPrism.addEventListener('change', function () { S.prism = els.swPrism.checked; saveSettings(); paintQuick(); });
    els.swStamp.addEventListener('change', function () { S.stamp = els.swStamp.checked; saveSettings(); paintQuick(); });
    els.swSound.addEventListener('change', function () { S.sound = els.swSound.checked; saveSettings(); paintQuick(); if (S.sound) beep(880, .06); });
    els.swMirror.addEventListener('change', function () { S.mirror = els.swMirror.checked; saveSettings(); paintQuick(); });
    els.rngEv.addEventListener('input', function () {
      S.ev = Number(els.rngEv.value);
      els.outEv.textContent = S.ev.toFixed(1);
      saveSettings();
      applyHardware();
    });
    els.rngBright.addEventListener('input', function () {
      S.bright = Number(els.rngBright.value);
      els.outBright.textContent = S.bright;
      saveSettings();
    });
    els.rngContrast.addEventListener('input', function () {
      S.contrast = Number(els.rngContrast.value);
      els.outContrast.textContent = S.contrast;
      saveSettings();
    });
    els.btnResetRoll.addEventListener('click', async function () {
      if (!roll.length) { toast('필름 롤이 이미 비어 있어요'); return; }
      if (!confirm('필름 롤의 사진 ' + roll.length + '장을 모두 지울까요? 되돌릴 수 없습니다.')) return;
      await rollClear();
      await refreshRollUI();
      toast('필름 롤을 비웠어요');
    });

    // 현상실
    els.devStamp.addEventListener('change', renderDevPreviewSoon);
    els.devBright.addEventListener('input', function () {
      els.devOutBright.textContent = els.devBright.value;
      renderDevPreviewSoon();
    });
    els.devApply.addEventListener('click', applyDevelop);

    // 시트 닫기
    document.addEventListener('click', function (e) {
      var closer = e.target.closest('[data-close]');
      if (closer) {
        var sheet = closer.closest('.sheet');
        if (sheet) closeSheet(sheet.id);
      }
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        if (!els.viewer.hidden) { closeViewer(); return; }
        var open = document.querySelector('.sheet:not([hidden])');
        if (open) closeSheet(open.id);
      }
    });

    // 뷰어
    els.vwClose.addEventListener('click', closeViewer);
    els.vwSave.addEventListener('click', saveCurrent);
    els.vwShare.addEventListener('click', shareCurrent);
    els.vwCompare.addEventListener('click', toggleCompare);
    els.vwDelete.addEventListener('click', deleteCurrent);

    // 화면 회전·크기 변화
    window.addEventListener('resize', function () {
      if (!els.sheetDevelop.hidden) renderDevPreviewSoon();
      paintResolution();
      fitFrame();
    });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) { lastPaint = 0; }
    });
  }

  function openFromQuery() {
    try {
      var q = new URLSearchParams(location.search);
      var v = q.get('view');
      if (v === 'roll') openSheet('sheetRoll');
      if (v === 'develop') openSheet('sheetDevelop');
    } catch (e) {}
  }

  async function init() {
    bindEls();
    els.vfFrame.style.setProperty('--ar', S.aspect);
    renderFilms();
    paintFilm();
    paintQuick();
    updateExp();
    setAspect(S.aspect);
    els.rngBright.value = S.bright;
    els.outBright.textContent = S.bright;
    els.rngContrast.value = S.contrast;
    els.outContrast.textContent = S.contrast;
    els.devBright.value = 0;
    els.devOutBright.textContent = '0';
    wire();
    fitFrame();
    requestAnimationFrame(fitFrame);
    if (window.ResizeObserver) {
      try {
        new ResizeObserver(function () { fitFrame(); }).observe(els.vfStage);
      } catch (e) {}
    }

    try { await openDB(); } catch (e) { toast('사진 저장 공간을 열지 못했어요'); }
    await refreshRollUI();
    document.body.dataset.ready = '1';

    // 서비스 워커 (이 앱 폴더 범위로만)
    if ('serviceWorker' in navigator) {
      try { navigator.serviceWorker.register('./sw.js', { scope: './' }).catch(function () {}); } catch (e) {}
    }

    openFromQuery();

    // 후면 고화질 카메라 자동 시작 (권한이 이미 있으면 바로, 없으면 안내)
    setTimeout(function () {
      if (!track) startCamera({ toast: false });
    }, 350);
  }

  /* 테스트·디버그용 공개 인터페이스 */
  window.YWBW = {
    version: VERSION,
    get state() { return JSON.parse(JSON.stringify(S)); },
    films: FILMS,
    capture: capture,
    selectFilm: selectFilm,
    setAspect: setAspect,
    setTimer: setTimer,
    startCamera: startCamera,
    switchLens: switchLens,
    developSource: function (src, filmId, opts) { return developSource(src, filmById(filmId), opts || {}); },
    processPixels: processPixels,
    loadDevFile: loadDevFile,
    applyDevelop: applyDevelop,
    refreshRoll: refreshRollUI,
    getRoll: function () { return roll.slice(); },
    openViewer: openViewer,
    openSheet: openSheet,
    closeSheet: closeSheet,
    stats: function () {
      var cv = els.previewCanvas;
      if (!cv || !cv.width) return null;
      var ctx = cv.getContext('2d', { willReadFrequently: true });
      var d = ctx.getImageData(0, 0, cv.width, cv.height).data;
      var sum = 0, n = 0, min = 255, max = 0;
      var step = Math.max(4, Math.floor(d.length / 4 / 20000) * 4);
      for (var i = 0; i < d.length; i += step) {
        var v = d[i];
        sum += v; n++;
        if (v < min) min = v;
        if (v > max) max = v;
      }
      return { w: cv.width, h: cv.height, mean: sum / n, min: min, max: max, paintMs: paintMs, scale: previewScale, film: S.film };
    },
    ready: function () { return !!track; },
    dropImageCapture: function () { imageCapture = null; return true; }
  };

  document.addEventListener('DOMContentLoaded', init);
})();
