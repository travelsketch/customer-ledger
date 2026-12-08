/* ══════════════════════════════════════════════════════════════════════
   YW풍경카메라 — 풍경 촬영 전문 Pro 카메라 웹앱
   ─ 촬영: 후면 고화질(ImageCapture 우선) → 풍경 필터 현상 → JPEG 95%
   ─ Pro: ISO · 셔터 · EV · 화이트밸런스 · 수동초점 · 줌
   ─ HUD: 실시간 히스토그램 · 전자 수평계 · 포커스 피킹 · 구도 격자
   ─ 현상실 · 사진 보관함(IndexedDB) · 이 기기에만 저장
   ══════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  var VERSION = '1.0.0';
  var FILTERS = window.YWLC_FILTERS;
  var byId = window.YWLC_FILTER_BY_ID;
  var E = window.YWLC_ENGINE;
  var LS_KEY = 'ywLandCam.v1';
  var DB_NAME = 'ywLandCam';
  var MAX_EDGE = 4096;
  var PREVIEW_MAX = 760;

  /* ── 상태 ───────────────────────────────────────────── */
  var S = {
    filterId: 'natural',
    aspect: 1.5,
    grid: 'third',          // third | golden | diag | off
    level: true,
    hist: true,
    peak: false,
    timer: 0,
    sound: true,
    mirror: true,
    hiRes: true,
    deviceId: '',
    /* Pro 수동 제어 */
    iso: 0,                 // 0 = AUTO
    shutter: 0,             // 0 = AUTO, 그 밖은 초 단위
    ev: 0,
    wb: 0,                  // 0 = AWB, 그 밖은 Kelvin
    focusMode: 'af',        // af | mf
    focus: 68,              // 0(가까이) ~ 100(무한대)
    zoom: 1,
    torch: false
  };

  var ISO_STEPS = [0, 50, 100, 200, 400, 800, 1600, 3200];
  var SHUTTER_STEPS = [0, 1 / 4000, 1 / 1000, 1 / 250, 1 / 60, 1 / 15, 1 / 4, 1];
  var WB_PRESETS = [
    { k: 0, name: 'AWB' }, { k: 5500, name: '맑음' }, { k: 6500, name: '구름' },
    { k: 7500, name: '그늘' }, { k: 4200, name: '일몰' }, { k: 3400, name: '야경' }
  ];
  var ASPECTS = [
    { v: 16 / 9, name: '16:9' }, { v: 1.5, name: '3:2' }, { v: 4 / 3, name: '4:3' },
    { v: 21 / 9, name: '21:9' }, { v: 1, name: '1:1' }
  ];

  var els = {};
  var video = null, track = null, stream = null, imageCapture = null, caps = {};
  var devices = [];
  var hw = { iso: false, shutter: false, ev: false, wb: false, focus: false, zoom: false, torch: false };
  var DB = null;
  var gallery = [];
  var galURLs = [];
  var viewer = { id: null, files: null, url: '', origURL: '', showOrig: false, armed: false };
  var devSrc = null, devName = '', devShowOrig = false, devOut = null;
  var busy = false;
  var curP = null;
  var previewScale = 1, frameTimes = [], lastPaint = 0, loopOn = false;
  var lastFrameMean = 128;
  var filterSnaps = [];
  var levelRoll = 0, levelSeen = false;
  var zoomBadgeTimer = 0;

  /* ── 작은 도구 ───────────────────────────────────────── */
  function $(id) { return document.getElementById(id); }
  function raf() { return new Promise(function (r) { requestAnimationFrame(function () { requestAnimationFrame(r); }); }); }
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function fmtDate(ts) {
    var d = new Date(ts);
    return d.getFullYear() + '.' + pad(d.getMonth() + 1) + '.' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }
  function fileStamp(d) {
    d = d || new Date();
    return '' + d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '-' + pad(d.getHours()) + pad(d.getMinutes()) + pad(d.getSeconds());
  }
  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function fmtBytes(n) {
    if (!n) return '0 MB';
    var mb = n / 1048576;
    return (mb >= 100 ? Math.round(mb) : mb.toFixed(1)) + ' MB';
  }
  function withTimeout(p, ms) {
    return Promise.race([p, new Promise(function (_, rej) { setTimeout(function () { rej(new Error('timeout')); }, ms); })]);
  }
  var toastTimer = 0;
  function toast(msg) {
    var t = els.toast;
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove('show'); }, 2400);
  }
  function showBusy(t) { els.busyText.textContent = t || '현상 중…'; els.busy.hidden = false; }
  function hideBusy() { els.busy.hidden = true; }

  function loadSettings() {
    try {
      var raw = localStorage.getItem(LS_KEY);
      if (raw) {
        var o = JSON.parse(raw);
        Object.keys(S).forEach(function (k) { if (o[k] !== undefined) S[k] = o[k]; });
      }
    } catch (e) { /* 저장값이 깨져도 기본값으로 */ }
    if (!byId[S.filterId]) S.filterId = 'natural';
    S.aspect = Number(S.aspect) || 1.5;
    S.zoom = clamp(Number(S.zoom) || 1, 0.6, 10);
    S.focus = clamp(Number(S.focus) || 68, 0, 100);
    S.ev = clamp(Number(S.ev) || 0, -2, 2);
  }
  function saveSettings() { try { localStorage.setItem(LS_KEY, JSON.stringify(S)); } catch (e) {} }

  function currentFilter() { return byId[S.filterId] || FILTERS[0]; }
  function isoLabel(v) { return v ? String(v) : 'AUTO'; }
  function shutterLabel(v) { return v ? '1/' + Math.round(1 / v) : 'AUTO'; }
  function wbLabel(v) {
    if (!v) return 'AWB';
    for (var i = 0; i < WB_PRESETS.length; i++) if (WB_PRESETS[i].k === v) return WB_PRESETS[i].name + ' ' + v + 'K';
    return v + 'K';
  }
  function aspectName(a) {
    for (var i = 0; i < ASPECTS.length; i++) if (Math.abs(ASPECTS[i].v - a) < 0.001) return ASPECTS[i].name;
    return '3:2';
  }
  function aspectValue(name) {
    for (var i = 0; i < ASPECTS.length; i++) if (ASPECTS[i].name === name) return ASPECTS[i].v;
    return 1.5;
  }
  function gridName(g) {
    return g === 'golden' ? '황금비율' : g === 'diag' ? '대각선' : g === 'off' ? '끄기' : '3분할';
  }

  /* ── 노출 · 화밸 소프트웨어 보정값 ───────────────────── */
  function swExposure() {
    var iso = (!hw.iso && S.iso) ? S.iso : 0;
    var sh = (!hw.shutter && S.shutter) ? S.shutter : 0;
    var ev = (!hw.ev && S.ev) ? S.ev : 0;
    return E.exposureGain(iso, sh, ev);
  }
  function wbGains() {
    if (hw.wb || !S.wb) return [1, 1, 1];
    return E.kelvinGains(S.wb);
  }
  function invalidateGrade() { curP = null; }
  function grade() {
    if (!curP) curP = E.prepare(currentFilter(), { exGain: swExposure(), wb: wbGains() });
    return curP;
  }
  function blurFrac() {
    /* 수동 초점 소프트웨어 표현: 무한대에서 멀어질수록 살짝 흐려집니다 */
    if (S.focusMode !== 'mf' || hw.focus) return 0;
    return (1 - S.focus / 100) * 0.0026;
  }

  /* ── 저장 ────────────────────────────────────────────── */
  function openDB() {
    return new Promise(function (res, rej) {
      var req = indexedDB.open(DB_NAME, 1);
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

  /* ── 캔버스 유틸 ─────────────────────────────────────── */
  function cropRect(sw, sh, ar, zoom) {
    zoom = zoom || 1;
    var cw = sw, ch = sh;
    if (sw / sh > ar) cw = sh * ar; else ch = sw / ar;
    cw = cw / zoom; ch = ch / zoom;
    return { x: Math.round((sw - cw) / 2), y: Math.round((sh - ch) / 2), w: Math.round(cw), h: Math.round(ch) };
  }
  function fitSize(sw, sh, maxW, maxH) {
    var s = Math.min(maxW / sw, maxH / sh, 1);
    return { w: Math.max(1, Math.round(sw * s)), h: Math.max(1, Math.round(sh * s)) };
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
  function effZoom() {
    /* 하드웨어 줌이 적용되면 스트림이 이미 확대되어 있으므로 디지털 크롭을 하지 않습니다 */
    return hw.zoom ? 1 : S.zoom;
  }

  /* 원본 → 화면비·줌·좌우반전·소프트 포커스 블러를 적용한 캔버스 */
  function sourceCanvas(src, ar, mirror, maxEdge, zoom) {
    var sw = src.width, sh = src.height;
    var r = ar ? cropRect(sw, sh, ar, zoom || 1) : { x: 0, y: 0, w: sw, h: sh };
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
    var b = blurFrac();
    if (b > 0) ctx.filter = 'blur(' + (b * outW).toFixed(2) + 'px)';
    if (mirror) { ctx.translate(outW, 0); ctx.scale(-1, 1); }
    ctx.drawImage(src, r.x, r.y, r.w, r.h, 0, 0, outW, outH);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.filter = 'none';
    return cv;
  }

  /* 풀해상도 현상 — 미리보기와 같은 필터 코드를 씁니다 */
  function develop(src, ar, mirror, maxEdge, zoom, filter) {
    var cv = sourceCanvas(src, ar, mirror, maxEdge, zoom);
    var ctx = cv.getContext('2d', { willReadFrequently: true });
    var img = ctx.getImageData(0, 0, cv.width, cv.height);
    E.apply(img.data, cv.width, cv.height, E.prepare(filter || currentFilter(), { exGain: swExposure(), wb: wbGains() }));
    ctx.putImageData(img, 0, 0);
    return cv;
  }

  /* JPEG 헤더에서 크기만 읽어 200MP 원본도 안전하게 디코드 */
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
        return { w: (buf[i + 7] << 8) | buf[i + 8], h: (buf[i + 5] << 8) | buf[i + 6] };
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
    catch (e) { return await createImageBitmap(blob); }
  }

  /* ══════════════════════════════════════════════════════
     카메라
     ══════════════════════════════════════════════════════ */
  function stopTracks() {
    if (stream) stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} });
    stream = null; track = null; imageCapture = null; caps = {};
    hw = { iso: false, shutter: false, ev: false, wb: false, focus: false, zoom: false, torch: false };
    if (video) video.srcObject = null;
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
    if (/전면|front|user|face/i.test(l)) return '전면 카메라';
    if (/후면|back|rear|environment/i.test(l)) return '후면 카메라';
    return l.length > 24 ? l.slice(0, 24) + '…' : l;
  }
  function lensName() {
    for (var i = 0; i < devices.length; i++) if (devices[i].deviceId === S.deviceId) return shortLens(devices[i].label, i);
    if (track && track.getSettings) {
      var f = track.getSettings().facingMode;
      if (f === 'user') return '전면 카메라';
      if (f === 'environment') return '후면 카메라';
    }
    return devices.length ? '카메라' : '';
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
    els.vfMsgText.innerHTML = text;
    els.btnStart.hidden = !showBtn;
    els.vfMsg.classList.add('show');
  }

  async function startCamera(opts) {
    opts = opts || {};
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      camMsg('카메라를 쓸 수 없어요', '이 브라우저는 카메라 기능을 지원하지 않습니다.<br>최신 Chrome에서 열어 주세요.', false);
      return false;
    }
    stopTracks();
    var video0 = { width: { ideal: 4096 }, height: { ideal: 3072 } };
    if (S.deviceId) video0.deviceId = { exact: S.deviceId };
    else video0.facingMode = { ideal: 'environment' };

    camMsg('카메라를 여는 중…', '후면 고화질 카메라를 준비하고 있습니다.', false);
    els.btnStart.hidden = true;

    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: video0 });
    } catch (err) {
      if (err && (err.name === 'NotAllowedError' || err.name === 'SecurityError')) {
        camMsg('카메라 권한이 필요해요', '브라우저 설정에서 이 사이트의 카메라를 허용한 뒤<br>다시 눌러 주세요.', true);
        return false;
      }
      if (S.deviceId) {
        S.deviceId = ''; saveSettings();
        try { stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 4096 }, height: { ideal: 3072 } } }); }
        catch (e2) { stream = null; }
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
    await readCapabilities();
    await applyHardware();
    els.vfMsg.classList.remove('show');
    els.btnStart.hidden = false;
    updateProUI();
    startPreviewLoop();
    initOrientation();
    paintThumbsSoon();
    if (opts.toast) toast('카메라를 켰어요 · ' + (lensName() || '후면 카메라'));
    else toast('카메라 준비 완료 · ' + (lensName() || '카메라'));
    return true;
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
    if (initial && !S.deviceId && devices.length) {
      var best = devices[0], bs = deviceScore(best);
      for (var i = 1; i < devices.length; i++) {
        var s = deviceScore(devices[i]);
        if (s > bs) { bs = s; best = devices[i]; }
      }
      S.deviceId = best.deviceId || '';
      saveSettings();
    }
    renderCameraList();
    updateProUI();
  }

  function renderCameraList() {
    if (!els.setCameras) return;
    if (!devices.length) { els.setCameras.textContent = '카메라를 켜면 표시됩니다.'; return; }
    els.setCameras.innerHTML = devices.map(function (d, i) {
      return '· ' + shortLens(d.label, i);
    }).join('<br>');
  }

  async function readCapabilities() {
    caps = {};
    if (track && track.getCapabilities) {
      try { caps = track.getCapabilities() || {}; } catch (e) { caps = {}; }
    }
    els.pbtnTorch.disabled = !caps.torch;
    els.pbtnTorch.setAttribute('aria-disabled', caps.torch ? 'false' : 'true');
    var n = [];
    if (caps.iso) n.push('ISO');
    if (caps.exposureTime) n.push('셔터');
    if (caps.exposureCompensation) n.push('EV');
    if (caps.colorTemperature) n.push('색온도');
    if (caps.focusDistance) n.push('수동초점');
    if (caps.zoom) n.push('줌');
    if (caps.torch) n.push('토치');
    els.asCaps.textContent = n.length
      ? '이 렌즈 하드웨어 지원: ' + n.join(' · ')
      : '이 렌즈는 Pro 직접 제어를 지원하지 않아 소프트웨어 보정으로 동작합니다.';
    updateProUI();
  }

  async function applyHardware() {
    hw = { iso: false, shutter: false, ev: false, wb: false, focus: false, zoom: false, torch: false };
    if (!track) { invalidateGrade(); return; }
    var adv = [];
    if (caps.iso && S.iso) { adv.push({ iso: S.iso }); hw.iso = true; }
    if (caps.exposureTime && S.shutter) {
      var et = S.shutter;
      if (caps.exposureTime.min != null) et = Math.max(et, caps.exposureTime.min);
      if (caps.exposureTime.max != null) et = Math.min(et, caps.exposureTime.max);
      adv.push({ exposureTime: et }); hw.shutter = true;
    }
    if (caps.exposureCompensation && S.ev) { adv.push({ exposureCompensation: S.ev }); hw.ev = true; }
    if (caps.colorTemperature && S.wb) { adv.push({ whiteBalanceMode: 'manual' }); adv.push({ colorTemperature: S.wb }); hw.wb = true; }
    if (S.focusMode === 'mf' && caps.focusMode && caps.focusDistance) {
      adv.push({ focusMode: 'manual' }); adv.push({ focusDistance: focusDistance() }); hw.focus = true;
    }
    if (caps.zoom && S.zoom !== 1) { adv.push({ zoom: clamp(S.zoom, caps.zoom.min || 1, caps.zoom.max || 1) }); hw.zoom = true; }
    if (caps.torch && S.torch) { adv.push({ torch: true }); hw.torch = true; }
    if (adv.length) {
      try { await track.applyConstraints({ advanced: adv }); }
      catch (e) {
        /* 한 항목이라도 거부되면 소프트웨어 보정으로 전환 */
        hw = { iso: false, shutter: false, ev: false, wb: false, focus: false, zoom: false, torch: false };
      }
    }
    invalidateGrade();
    updateProUI();
  }

  function focusDistance() {
    /* 0(가까이 0.1m) ~ 100(무한대) → 초점거리(m) */
    var f = S.focus / 100;
    if (f > 0.96) return 1000;
    return +(0.1 + Math.pow(f, 2) * 12).toFixed(2);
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
     미리보기 루프
     ══════════════════════════════════════════════════════ */
  function startPreviewLoop() { if (!loopOn) { loopOn = true; lastPaint = 0; requestAnimationFrame(tick); } }
  function tick(ts) {
    if (!loopOn) return;
    requestAnimationFrame(tick);
    if (document.hidden) return;
    if (!video || !video.videoWidth) return;
    if (ts - lastPaint < 34) return;
    lastPaint = ts;
    try { paintPreview(); } catch (e) { /* 한 프레임 실패는 넘어갑니다 */ }
  }

  function paintPreview() {
    var fw = els.vfFrame.clientWidth || 360;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var base = Math.min(PREVIEW_MAX, Math.max(320, fw * dpr * previewScale));
    var W = Math.round(base) & ~1;
    var H = Math.round(W / S.aspect) & ~1;
    if (W < 2 || H < 2) return;

    var cv = els.previewCanvas;
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    var ctx = cv.getContext('2d', { willReadFrequently: true });
    var r = cropRect(video.videoWidth, video.videoHeight, S.aspect, effZoom());
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    var b = blurFrac();
    if (b > 0) ctx.filter = 'blur(' + Math.max(0.5, b * W).toFixed(2) + 'px)';
    if (mirrorOn()) { ctx.translate(W, 0); ctx.scale(-1, 1); }
    ctx.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, W, H);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.filter = 'none';

    var t0 = performance.now();
    var img = ctx.getImageData(0, 0, W, H);
    E.apply(img.data, W, H, grade());
    ctx.putImageData(img, 0, 0);

    /* 프레임 통계 — 히스토그램·피킹·자동 성능 조절에 함께 씁니다 */
    drawHistogram(img.data, W, H);
    if (S.peak) { prepPeakRaw(r); drawPeaking(); }
    var ms = performance.now() - t0;
    frameTimes.push(ms);
    if (frameTimes.length > 30) frameTimes.shift();
    if (frameTimes.length === 30) {
      var avg = frameTimes.reduce(function (a, c) { return a + c; }, 0) / 30;
      if (avg > 46 && previewScale > 0.58) { previewScale = Math.max(0.58, previewScale * 0.84); frameTimes = []; }
      else if (avg < 18 && previewScale < 1) { previewScale = Math.min(1, previewScale * 1.06); frameTimes = []; }
    }
  }

  /* ── 실시간 히스토그램 ──────────────────────────────── */
  var histL = new Uint32Array(64), histR = new Uint32Array(64), histG = new Uint32Array(64), histB = new Uint32Array(64);
  function drawHistogram(data, W, H) {
    if (!S.hist) return;
    histL.fill(0); histR.fill(0); histG.fill(0); histB.fill(0);
    var step = 3;
    var n = 0, sum = 0;
    for (var p = 0; p < data.length; p += 4 * step) {
      var r = data[p], g = data[p + 1], b = data[p + 2];
      var l = (r * 299 + g * 587 + b * 114) / 1000;
      histL[(l >> 2) & 63]++;
      histR[(r >> 2) & 63]++;
      histG[(g >> 2) & 63]++;
      histB[(b >> 2) & 63]++;
      sum += l; n++;
    }
    lastFrameMean = n ? sum / n : lastFrameMean;
    var cv = els.hist, ctx = cv.getContext('2d');
    var w = cv.width, h = cv.height;
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(6,11,20,.66)';
    ctx.fillRect(0, 0, w, h);
    var mx = 1;
    for (var i = 0; i < 64; i++) {
      if (histL[i] > mx) mx = histL[i];
      if (histR[i] > mx) mx = histR[i];
      if (histG[i] > mx) mx = histG[i];
      if (histB[i] > mx) mx = histB[i];
    }
    var logMax = Math.log(mx + 1);
    function bars(arr, color, mode) {
      ctx.beginPath();
      for (var i = 0; i < 64; i++) {
        var v = Math.log(arr[i] + 1) / logMax;
        var x = i / 63 * w;
        var bh = v * (h - 2);
        ctx.rect(x, h - bh, w / 64 + 0.6, bh);
      }
      ctx.globalCompositeOperation = mode || 'source-over';
      ctx.fillStyle = color;
      ctx.fill();
    }
    ctx.globalCompositeOperation = 'lighter';
    bars(histR, 'rgba(255,86,86,.62)');
    bars(histG, 'rgba(86,255,140,.58)');
    bars(histB, 'rgba(90,150,255,.66)');
    ctx.globalCompositeOperation = 'source-over';
    /* 휘도 윤곽 */
    ctx.beginPath();
    for (var j = 0; j < 64; j++) {
      var vv = Math.log(histL[j] + 1) / logMax;
      var xx = j / 63 * w, yy = h - vv * (h - 2);
      if (j === 0) ctx.moveTo(xx, yy); else ctx.lineTo(xx, yy);
    }
    ctx.strokeStyle = 'rgba(235,245,255,.82)';
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = 'rgba(255,255,255,.16)';
    ctx.fillRect(w / 2, 0, 0.7, h);
  }

  /* ── 포커스 피킹 ─────────────────────────────────────
     소프트웨어 디포커스와 무관하게, 센서가 본 원본 프레임의 윤곽을 초록으로 표시합니다. */
  var peakRaw = null;
  function prepPeakRaw(r) {
    if (!peakRaw) peakRaw = document.createElement('canvas');
    var pw = 300, ph = Math.max(2, Math.round(pw * els.previewCanvas.height / els.previewCanvas.width));
    if (peakRaw.width !== pw || peakRaw.height !== ph) { peakRaw.width = pw; peakRaw.height = ph; }
    var ctx = peakRaw.getContext('2d', { willReadFrequently: true });
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    if (mirrorOn()) { ctx.translate(pw, 0); ctx.scale(-1, 1); }
    ctx.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, pw, ph);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
  }

  function drawPeaking() {
    if (!peakRaw) return;
    var pw = peakRaw.width, ph = peakRaw.height;
    var src = peakRaw.getContext('2d').getImageData(0, 0, pw, ph).data;
    var lum = new Float32Array(pw * ph);
    for (var i = 0, p = 0; i < lum.length; i++, p += 4) {
      lum[i] = 0.299 * src[p] + 0.587 * src[p + 1] + 0.114 * src[p + 2];
    }
    var mag = new Float32Array(pw * ph);
    var sum = 0, sum2 = 0, n = 0;
    for (var y = 1; y < ph - 1; y++) {
      for (var x = 1; x < pw - 1; x++) {
        var i0 = y * pw + x;
        var gx = -lum[i0 - pw - 1] - 2 * lum[i0 - 1] - lum[i0 + pw - 1] + lum[i0 - pw + 1] + 2 * lum[i0 + 1] + lum[i0 + pw + 1];
        var gy = -lum[i0 - pw - 1] - 2 * lum[i0 - pw] - lum[i0 - pw + 1] + lum[i0 + pw - 1] + 2 * lum[i0 + pw] + lum[i0 + pw + 1];
        var m = Math.sqrt(gx * gx + gy * gy);
        mag[i0] = m; sum += m; sum2 += m * m; n++;
      }
    }
    var mean = n ? sum / n : 0;
    var sd = n ? Math.sqrt(Math.max(0, sum2 / n - mean * mean)) : 0;
    var TH = Math.max(52, mean + 1.75 * sd);

    var img = new ImageData(pw, ph);
    var out = img.data;
    for (var yy = 1; yy < ph - 1; yy++) {
      for (var xx = 1; xx < pw - 1; xx++) {
        var k = yy * pw + xx, m2 = mag[k];
        if (m2 <= TH) continue;
        /* 3×3 최대값만 남겨 윤곽을 1px로 얇게 */
        if (m2 < mag[k - 1] || m2 < mag[k + 1] || m2 < mag[k - pw] || m2 < mag[k + pw]) continue;
        if (m2 < mag[k - pw - 1] || m2 < mag[k - pw + 1] || m2 < mag[k + pw - 1] || m2 < mag[k + pw + 1]) continue;
        var o = k * 4;
        out[o] = 40; out[o + 1] = 255; out[o + 2] = 90;
        out[o + 3] = Math.min(230, 150 + (m2 - TH) * 0.6);
      }
    }
    var pc = els.peakCanvas;
    var W = els.previewCanvas.width, H = els.previewCanvas.height;
    if (pc.width !== W || pc.height !== H) { pc.width = W; pc.height = H; }
    var pctx = pc.getContext('2d');
    pctx.setTransform(1, 0, 0, 1, 0, 0);
    pctx.clearRect(0, 0, W, H);
    /* 작은 마스크를 화면 크기로 확대 */
    var tmp = document.createElement('canvas');
    tmp.width = pw; tmp.height = ph;
    tmp.getContext('2d').putImageData(img, 0, 0);
    pctx.imageSmoothingEnabled = false;
    pctx.drawImage(tmp, 0, 0, W, H);
  }

  /* ══════════════════════════════════════════════════════
     전자 수평계
     ══════════════════════════════════════════════════════ */
  var orientBound = false;
  function initOrientation() {
    if (orientBound) return;
    var handler = function (e) {
      var ang = 0;
      try { ang = screen.orientation ? screen.orientation.angle : (window.orientation || 0); } catch (x) { ang = 0; }
      var roll = (ang === 90 || ang === -90 || ang === 270) ? (e.beta || 0) : (e.gamma || 0);
      levelRoll = clamp(roll, -45, 45);
      levelSeen = true;
      paintLevel();
    };
    try {
      if (typeof DeviceOrientationEvent !== 'undefined' && typeof DeviceOrientationEvent.requestPermission === 'function') {
        DeviceOrientationEvent.requestPermission().then(function (r) {
          if (r === 'granted') { window.addEventListener('deviceorientation', handler); orientBound = true; }
          else paintLevel();
        }).catch(function () { paintLevel(); });
      } else if (typeof DeviceOrientationEvent !== 'undefined') {
        window.addEventListener('deviceorientation', handler);
        orientBound = true;
      }
    } catch (e) { /* 센서가 없어도 기준선은 보여 줍니다 */ }
    setTimeout(paintLevel, 1200);
  }
  function paintLevel() {
    var el = els.level;
    if (!S.level) { el.classList.remove('show'); return; }
    el.classList.add('show');
    var ok = levelSeen && Math.abs(levelRoll) <= 1.2;
    el.classList.toggle('ok', ok);
    el.style.setProperty('--roll', (levelSeen ? levelRoll : 0) + 'deg');
    els.lvTx.textContent = levelSeen ? '수평 ' + levelRoll.toFixed(1) + '°' : '수평 기준선 · 센서 없음';
    els.hudLevel.textContent = levelSeen ? '기울기 ' + levelRoll.toFixed(1) + '°' : '수평 기준선';
  }

  /* ══════════════════════════════════════════════════════
     Pro 설정 UI
     ══════════════════════════════════════════════════════ */
  function setPressed(el, on) { if (el) el.setAttribute('aria-pressed', on ? 'true' : 'false'); }

  function updateProUI() {
    /* Pro 바 */
    els.vIso.textContent = isoLabel(S.iso);
    els.vShutter.textContent = shutterLabel(S.shutter);
    els.vEv.textContent = (S.ev > 0 ? '+' : '') + S.ev.toFixed(1);
    els.vWb.textContent = S.wb ? (wbLabel(S.wb).replace(' ', '\u00A0')) : 'AWB';
    els.vFocus.textContent = S.focusMode === 'mf' ? ('MF ' + S.focus) : 'AF';
    els.vZoom.textContent = S.zoom.toFixed(1) + '×';
    els.vGrid.textContent = gridName(S.grid);
    els.vAspect.textContent = aspectName(S.aspect);
    els.vTimer.textContent = S.timer ? S.timer + '초' : '끔';

    els.pbtnIso.classList.toggle('changed', !!S.iso);
    els.pbtnShutter.classList.toggle('changed', !!S.shutter);
    els.pbtnEv.classList.toggle('changed', Math.abs(S.ev) > 0.001);
    els.pbtnWb.classList.toggle('changed', !!S.wb);
    els.pbtnFocus.classList.toggle('changed', S.focusMode === 'mf');
    els.pbtnZoom.classList.toggle('changed', Math.abs(S.zoom - 1) > 0.01);
    setPressed(els.pbtnLevel, S.level);
    setPressed(els.pbtnHist, S.hist);
    setPressed(els.pbtnPeak, S.peak);
    els.pbtnTorch.classList.toggle('changed', !!S.torch);
    setPressed(els.pbtnTorch, !!S.torch);

    /* HUD */
    els.hudIso.textContent = 'ISO ' + isoLabel(S.iso);
    els.hudShutter.textContent = 'S ' + shutterLabel(S.shutter);
    els.hudEv.textContent = 'EV ' + (S.ev > 0 ? '+' : '') + S.ev.toFixed(1) + (S.wb ? ' · ' + S.wb + 'K' : ' · AWB');
    els.hudFilter.textContent = currentFilter().name;
    els.hudAspect.textContent = aspectName(S.aspect) + ' · ' + outResText();
    els.hudZoom.textContent = S.zoom.toFixed(1) + '×';
    els.hudMode.textContent = (S.focusMode === 'mf' ? 'MF' : 'AF') + ' · ' + (hw.zoom ? '광학줌' : '디지털줌');
    els.hudSrc.textContent = lensName() || '카메라';

    /* 줌 UI */
    els.zoomRange.value = String(S.zoom);
    Array.prototype.forEach.call(els.zoomQuick.children, function (b) {
      b.classList.toggle('on', Math.abs(Number(b.getAttribute('data-z')) - S.zoom) < 0.05);
    });

    /* 격자 */
    els.grid.classList.toggle('show', S.grid === 'third');
    els.golden.classList.toggle('show', S.grid === 'golden');
    els.diag.classList.toggle('show', S.grid === 'diag');
    els.histWrap.hidden = !S.hist;
    els.peakCanvas.hidden = !S.peak;
    paintLevel();

    /* PC 패널 */
    els.asIso.textContent = isoLabel(S.iso) + (S.iso ? (hw.iso ? '' : ' (SW)') : '');
    els.asShutter.textContent = shutterLabel(S.shutter) + (S.shutter ? (hw.shutter ? '' : ' (SW)') : '');
    els.asEv.textContent = (S.ev > 0 ? '+' : '') + S.ev.toFixed(1);
    els.asWb.textContent = S.wb ? wbLabel(S.wb) : 'AWB';
    els.asFocus.textContent = S.focusMode === 'mf' ? 'MF ' + S.focus : 'AF';
    els.asZoom.textContent = S.zoom.toFixed(1) + '×';
    els.deckMeta.textContent = 'ISO ' + isoLabel(S.iso) + ' · S ' + shutterLabel(S.shutter) + ' · EV ' + (S.ev > 0 ? '+' : '') + S.ev.toFixed(1);
    els.roIso.textContent = isoLabel(S.iso); els.roIso.classList.toggle('on', !!S.iso);
    els.roShutter.textContent = shutterLabel(S.shutter); els.roShutter.classList.toggle('on', !!S.shutter);
    els.roEv.textContent = (S.ev > 0 ? '+' : '') + S.ev.toFixed(1); els.roEv.classList.toggle('on', Math.abs(S.ev) > 0.001);
    els.roWb.textContent = S.wb ? wbLabel(S.wb) : 'AWB'; els.roWb.classList.toggle('on', !!S.wb);
    els.roFocus.textContent = S.focusMode === 'mf' ? ('MF ' + S.focus) : 'AF'; els.roFocus.classList.toggle('on', S.focusMode === 'mf');
    els.roZoom.textContent = S.zoom.toFixed(1) + '×'; els.roZoom.classList.toggle('on', Math.abs(S.zoom - 1) > 0.01);
    els.lensLabel.textContent = isFront() ? '전면' : '후면';
    els.pbtnTorch.disabled = !caps.torch;

    /* 필터 표시 */
    paintFilterInfo();
    markFilterSelection();
  }

  function outResText() {
    var vw = video && video.videoWidth ? video.videoWidth : 4096;
    var vh = video && video.videoHeight ? video.videoHeight : 3072;
    var r = cropRect(vw, vh, S.aspect, effZoom());
    var w = r.w, h = r.h;
    var long = Math.max(w, h), lim = S.hiRes ? MAX_EDGE : 2048;
    if (long > lim) { var sc = lim / long; w = Math.round(w * sc); h = Math.round(h * sc); }
    return w + '×' + h;
  }

  /* ══════════════════════════════════════════════════════
     필터 선택
     ══════════════════════════════════════════════════════ */
  function selectFilter(id, quiet) {
    if (!byId[id]) return;
    S.filterId = id;
    saveSettings();
    invalidateGrade();
    markFilterSelection();
    paintFilterInfo();
    if (devSrc && els.scrDevelop && !els.scrDevelop.hidden) renderDevPreview();
    if (!quiet) toast(byId[id].name + ' 필터');
    paintThumbsSoon();
  }

  function markFilterSelection() {
    if (els.filterStrip) {
      Array.prototype.forEach.call(els.filterStrip.children, function (b) {
        b.setAttribute('aria-selected', b.getAttribute('data-id') === S.filterId ? 'true' : 'false');
      });
    }
    if (els.asFilterList) {
      Array.prototype.forEach.call(els.asFilterList.children, function (b) {
        b.setAttribute('aria-selected', b.getAttribute('data-id') === S.filterId ? 'true' : 'false');
      });
    }
    if (els.devFilters) {
      Array.prototype.forEach.call(els.devFilters.children, function (b) {
        b.setAttribute('aria-selected', b.getAttribute('data-id') === S.filterId ? 'true' : 'false');
      });
    }
  }

  function paintFilterInfo() {
    var f = currentFilter();
    els.hudFilter.textContent = f.name;
    els.asFilterName.textContent = f.name;
    els.asFilterEn.textContent = f.en;
    els.asFilterDesc.textContent = f.desc;
    els.asFilterTraits.innerHTML = f.traits.map(function (t) { return '<span>' + t + '</span>'; }).join('');
    els.devDesc.textContent = f.name + ' — ' + f.desc;
    if (els.tipText) els.tipText.textContent = f.desc;
  }

  function makeChip(f, thumbW, thumbH, onClick) {
    var b = document.createElement('button');
    b.className = 'fchip';
    b.setAttribute('role', 'tab');
    b.setAttribute('data-id', f.id);
    b.setAttribute('aria-selected', f.id === S.filterId ? 'true' : 'false');
    var th = document.createElement('span');
    th.className = 'fc-th';
    var cv = document.createElement('canvas');
    cv.width = thumbW * 2; cv.height = thumbH * 2;
    var no = document.createElement('span');
    no.className = 'fc-no';
    no.textContent = f.no;
    th.appendChild(cv); th.appendChild(no);
    var nm = document.createElement('span');
    nm.className = 'fc-nm';
    nm.textContent = f.name;
    b.appendChild(th); b.appendChild(nm);
    b.addEventListener('click', onClick || function () { selectFilter(f.id); paintThumbsSoon(); });
    return b;
  }

  var thumbTimer = 0;
  function paintThumbsSoon() {
    clearTimeout(thumbTimer);
    thumbTimer = setTimeout(function () { paintThumbs(); paintDevThumbs(); }, 60);
  }

  function snapshotForThumbs() {
    var cv = document.createElement('canvas');
    cv.width = 320; cv.height = 200;
    var ctx = cv.getContext('2d');
    if (video && video.videoWidth) {
      var r = cropRect(video.videoWidth, video.videoHeight, 1.6, effZoom());
      ctx.filter = blurFrac() > 0 ? 'blur(' + Math.max(0.4, blurFrac() * 320).toFixed(1) + 'px)' : 'none';
      ctx.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, 320, 200);
      ctx.filter = 'none';
    } else {
      /* 카메라 전 자리표시 — 겹친 산 능선과 노을 */
      var g = ctx.createLinearGradient(0, 0, 0, 200);
      g.addColorStop(0, '#123A63'); g.addColorStop(.55, '#2A6E8F'); g.addColorStop(.78, '#E8A44B'); g.addColorStop(1, '#8A5A2B');
      ctx.fillStyle = g; ctx.fillRect(0, 0, 320, 200);
      ctx.fillStyle = 'rgba(255,236,178,.95)';
      ctx.beginPath(); ctx.arc(232, 132, 20, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#123B32';
      ctx.beginPath(); ctx.moveTo(0, 150); ctx.lineTo(70, 92); ctx.lineTo(132, 150); ctx.closePath(); ctx.fill();
      ctx.fillStyle = '#0C2B28';
      ctx.beginPath(); ctx.moveTo(80, 178); ctx.lineTo(190, 84); ctx.lineTo(300, 178); ctx.closePath(); ctx.fill();
      ctx.fillStyle = '#081A1C';
      ctx.beginPath(); ctx.moveTo(0, 200); ctx.lineTo(0, 162); ctx.lineTo(120, 150); ctx.lineTo(320, 168); ctx.lineTo(320, 200); ctx.closePath(); ctx.fill();
    }
    return cv;
  }

  function paintThumbs() {
    if (!els.filterStrip || !els.filterStrip.children.length) return;
    var snap = snapshotForThumbs();
    Array.prototype.forEach.call(els.filterStrip.children, function (b) {
      var id = b.getAttribute('data-id');
      var f = byId[id];
      var cv = b.querySelector('canvas');
      if (!f || !cv) return;
      var ctx = cv.getContext('2d');
      ctx.clearRect(0, 0, cv.width, cv.height);
      ctx.drawImage(snap, 0, 0, cv.width, cv.height);
      var img = ctx.getImageData(0, 0, cv.width, cv.height);
      E.apply(img.data, cv.width, cv.height, E.prepare(f, { exGain: swExposure(), wb: wbGains() }));
      ctx.putImageData(img, 0, 0);
    });
  }

  function buildFilterStrip() {
    els.filterStrip.innerHTML = '';
    els.asFilterList.innerHTML = '';
    FILTERS.forEach(function (f) {
      els.filterStrip.appendChild(makeChip(f, 86, 56));
      var b = document.createElement('button');
      b.setAttribute('data-id', f.id);
      b.setAttribute('aria-selected', f.id === S.filterId ? 'true' : 'false');
      b.innerHTML = '<span class="an"></span><span class="ae"></span>';
      b.querySelector('.an').textContent = f.name;
      b.querySelector('.ae').textContent = f.en;
      b.addEventListener('click', function () { selectFilter(f.id); });
      els.asFilterList.appendChild(b);
    });
    markFilterSelection();
  }

  /* ══════════════════════════════════════════════════════
     Pro 시트
     ══════════════════════════════════════════════════════ */
  var sheetKey = '';

  function openSheet(key) {
    sheetKey = key;
    var title = {
      iso: 'ISO 감도', shutter: '셔터 스피드', ev: '노출 보정 (EV)', wb: '화이트 밸런스',
      focus: '초점 (MF / 피킹)', zoom: '줌 배율', grid: '구도 격자', aspect: '화면비', timer: '타이머'
    }[key] || key;
    els.sheetProTitle.textContent = title;
    els.sheetProBody.innerHTML = '';
    els.sheetProFoot.innerHTML = '';
    var body = els.sheetProBody;

    if (key === 'iso') buildIsoSheet(body);
    else if (key === 'shutter') buildShutterSheet(body);
    else if (key === 'ev') buildEvSheet(body);
    else if (key === 'wb') buildWbSheet(body);
    else if (key === 'focus') buildFocusSheet(body);
    else if (key === 'zoom') buildZoomSheet(body);
    else if (key === 'grid') buildGridSheet(body);
    else if (key === 'aspect') buildAspectSheet(body);
    else if (key === 'timer') buildTimerSheet(body);

    els.sheetPro.hidden = false;
  }
  function closeSheet() { els.sheetPro.hidden = true; sheetKey = ''; }

  function optRow(box, items, cur, onPick) {
    var wrap = document.createElement('div');
    wrap.className = 'opt-grid';
    items.forEach(function (it) {
      var b = document.createElement('button');
      b.className = 'opt' + (it.v === cur ? ' on' : '');
      b.setAttribute('data-val', String(it.v));
      b.innerHTML = it.label;
      b.addEventListener('click', function () {
        onPick(it.v);
        Array.prototype.forEach.call(wrap.children, function (o) { o.classList.remove('on'); });
        b.classList.add('on');
      });
      wrap.appendChild(b);
    });
    box.appendChild(wrap);
    return wrap;
  }

  function buildIsoSheet(body) {
    optRow(body, ISO_STEPS.map(function (v) { return { v: v, label: v ? String(v) : 'AUTO' }; }), S.iso, function (v) {
      S.iso = Number(v); saveSettings(); applyHardware(); updateProUI();
    });
    body.insertAdjacentHTML('beforeend', noteHtml(hw.iso, 'iso',
      'ISO를 올리면 어두운 풍경에서도 밝게 담깁니다. 대신 거친 입자가 늘어납니다.',
      '이 렌즈는 ISO 직접 제어를 지원하지 않습니다. 고른 값에 맞춰 소프트웨어 게인으로 밝기를 맞춥니다.'));
  }

  function buildShutterSheet(body) {
    optRow(body, SHUTTER_STEPS.map(function (v) { return { v: v, label: v ? '1/' + Math.round(1 / v) : 'AUTO' }; }), S.shutter, function (v) {
      S.shutter = Number(v); saveSettings(); applyHardware(); updateProUI();
    });
    body.insertAdjacentHTML('beforeend', noteHtml(hw.shutter, 'shutter',
      '셔터를 느리게 하면 물결·구름이 부드럽게 흐르고, 빠르게 하면 파도·물보라를 또렷하게 멈춥니다.',
      '이 렌즈는 셔터 스피드를 직접 제어하지 못합니다. 고른 값에 맞춰 소프트웨어 노출로 밝기를 맞춥니다.'));
  }

  function buildEvSheet(body) {
    var wrap = document.createElement('div');
    wrap.className = 'slider-wrap';
    wrap.innerHTML =
      '<div class="sl-top"><b id="evVal">' + (S.ev > 0 ? '+' : '') + S.ev.toFixed(1) + '</b><span>-2.0 ─ 0 ─ +2.0</span></div>' +
      '<input type="range" id="evRange" min="-2" max="2" step="0.1" value="' + S.ev + '" aria-label="노출 보정">' +
      '<div class="sl-marks"><span>-2.0</span><span>-1.0</span><span>0.0</span><span>+1.0</span><span>+2.0</span></div>';
    body.appendChild(wrap);
    var rng = wrap.querySelector('#evRange');
    var val = wrap.querySelector('#evVal');
    rng.addEventListener('input', function () {
      S.ev = Math.round(Number(rng.value) * 10) / 10;
      val.textContent = (S.ev > 0 ? '+' : '') + S.ev.toFixed(1);
      saveSettings(); applyHardware(); updateProUI();
    });
    optRow(body, [{ v: -1, label: '-1.0' }, { v: 0, label: '0.0' }, { v: 1, label: '+1.0' }], null, function (v) {
      S.ev = v; rng.value = String(v); val.textContent = (v > 0 ? '+' : '') + v.toFixed(1);
      saveSettings(); applyHardware(); updateProUI();
    });
    body.insertAdjacentHTML('beforeend', noteHtml(hw.ev, 'ev',
      '하늘을 살리려면 -0.5~-1.0, 어두운 숲을 살리려면 +0.5~+1.0이 좋습니다.',
      '이 렌즈는 EV 보정을 지원하지 않습니다. 미리보기 밝기에 그대로 반영합니다.'));
  }

  function buildWbSheet(body) {
    optRow(body, WB_PRESETS.map(function (p) { return { v: p.k, label: p.k ? p.name + '<small>' + p.k + 'K</small>' : 'AWB' }; }), S.wb, function (v) {
      S.wb = Number(v); saveSettings(); applyHardware(); updateProUI();
      var rng = els.sheetProBody.querySelector('#wbRange');
      if (rng) { rng.value = String(S.wb || 5500); }
    });
    var wrap = document.createElement('div');
    wrap.className = 'slider-wrap';
    wrap.innerHTML =
      '<div class="sl-top"><b id="wbVal">' + (S.wb ? S.wb + 'K' : 'AUTO') + '</b><span>2000 ─ 10000 K</span></div>' +
      '<input type="range" id="wbRange" min="2000" max="10000" step="100" value="' + (S.wb || 5500) + '" aria-label="색온도">' +
      '<div class="sl-marks"><span>야경 3400K</span><span>일몰 4200K</span><span>맑음 5500K</span><span>그늘 7500K</span></div>';
    body.appendChild(wrap);
    var rng = wrap.querySelector('#wbRange'), val = wrap.querySelector('#wbVal');
    rng.addEventListener('input', function () {
      S.wb = Number(rng.value);
      val.textContent = S.wb + 'K';
      saveSettings(); applyHardware(); updateProUI();
    });
    body.insertAdjacentHTML('beforeend', noteHtml(hw.wb, 'wb',
      '낮은 K는 푸르게, 높은 K는 따뜻하게 담깁니다. 일몰은 4200K, 새벽은 3400K 근처가 어울립니다.',
      '이 렌즈는 색온도 직접 제어를 지원하지 않습니다. 고른 K에 맞춰 픽셀 색온도를 보정합니다.'));
  }

  function buildFocusSheet(body) {
    optRow(body, [{ v: 'af', label: 'AF 자동' }, { v: 'mf', label: 'MF 수동' }], S.focusMode, function (v) {
      S.focusMode = v; saveSettings(); applyHardware(); updateProUI();
      var sw = els.sheetProBody.querySelector('#focusWrap');
      if (sw) sw.style.opacity = v === 'mf' ? '1' : '.45';
    });
    var wrap = document.createElement('div');
    wrap.className = 'slider-wrap';
    wrap.id = 'focusWrap';
    wrap.style.opacity = S.focusMode === 'mf' ? '1' : '.45';
    wrap.innerHTML =
      '<div class="sl-top"><b id="fcVal">' + (S.focus / 100).toFixed(2) + '</b><span>가까이 0.1m ─ 무한대</span></div>' +
      '<input type="range" id="fcRange" min="0" max="100" step="1" value="' + S.focus + '" aria-label="수동 초점">' +
      '<div class="sl-marks"><span>근접</span><span>중간</span><span>원경</span><span>∞</span></div>';
    body.appendChild(wrap);
    var rng = wrap.querySelector('#fcRange'), val = wrap.querySelector('#fcVal');
    rng.addEventListener('input', function () {
      S.focus = Number(rng.value);
      val.textContent = (S.focus / 100).toFixed(2);
      S.focusMode = 'mf';
      saveSettings(); applyHardware(); updateProUI();
    });
    var toggle = document.createElement('button');
    toggle.className = 'opt wide';
    toggle.style.marginTop = '12px';
    toggle.setAttribute('data-val', 'peak');
    toggle.textContent = '◈ 포커스 피킹 ' + (S.peak ? '켜짐' : '꺼짐');
    toggle.addEventListener('click', function () {
      S.peak = !S.peak; saveSettings(); updateProUI();
      toggle.textContent = '◈ 포커스 피킹 ' + (S.peak ? '켜짐' : '꺼짐');
      toast(S.peak ? '포커스 피킹 켜짐 — 초점 맞은 윤곽이 초록으로 빛납니다' : '포커스 피킹 꺼짐');
    });
    body.appendChild(toggle);
    body.insertAdjacentHTML('beforeend', noteHtml(hw.focus, 'focus',
      '풍경은 보통 무한대(∞)에 맞춥니다. 가까운 꽃·바위를 살릴 때 슬라이더를 왼쪽으로 내리세요.',
      '이 렌즈는 초점 거리를 직접 제어하지 못합니다. 슬라이더에 맞춰 소프트웨어로 흐림을 표현합니다.'));
  }

  function buildZoomSheet(body) {
    optRow(body, [{ v: 0.6, label: '0.6×' }, { v: 1, label: '1×' }, { v: 2, label: '2×' }, { v: 3, label: '3×' }, { v: 5, label: '5×' }, { v: 10, label: '10×' }], S.zoom, function (v) {
      setZoom(Number(v));
    });
    var wrap = document.createElement('div');
    wrap.className = 'slider-wrap';
    wrap.innerHTML =
      '<div class="sl-top"><b id="zmVal">' + S.zoom.toFixed(1) + '×</b><span>0.6 ─ 10×</span></div>' +
      '<input type="range" id="zmRange" min="0.6" max="10" step="0.1" value="' + S.zoom + '" aria-label="줌 배율">' +
      '<div class="sl-marks"><span>0.6×</span><span>2×</span><span>5×</span><span>10×</span></div>';
    body.appendChild(wrap);
    var rng = wrap.querySelector('#zmRange'), val = wrap.querySelector('#zmVal');
    rng.addEventListener('input', function () { setZoom(Number(rng.value), true); val.textContent = S.zoom.toFixed(1) + '×'; });
    body.insertAdjacentHTML('beforeend', noteHtml(hw.zoom, 'zoom',
      '화각을 좁혀 원경의 봉우리·능선을 크게 담습니다. 3배를 넘으면 화질이 부드러워집니다.',
      '이 렌즈는 광학 줌을 지원하지 않습니다. 고화질 센서를 잘라 디지털 줌으로 담습니다.'));
  }

  function buildGridSheet(body) {
    optRow(body, [{ v: 'third', label: '3분할' }, { v: 'golden', label: '황금비율' }, { v: 'diag', label: '대각선' }, { v: 'off', label: '끄기' }], S.grid, function (v) {
      S.grid = v; saveSettings(); updateProUI();
    });
    body.insertAdjacentHTML('beforeend', '<p class="pro-note"><span>수평선은 아래 3분할 선에 두면 안정적이고, 황금비율은 주 피사체를 교차점에 놓을 때 쓰기 좋습니다.</span></p>');
  }

  function buildAspectSheet(body) {
    optRow(body, ASPECTS.map(function (a) { return { v: a.name, label: a.name }; }), aspectName(S.aspect), function (v) {
      S.aspect = aspectValue(v); saveSettings(); updateProUI(); fitFrame(); paintThumbsSoon();
    });
    body.insertAdjacentHTML('beforeend', '<p class="pro-note"><span>3:2는 35mm 필름 비율, 21:9는 영화 같은 파노라마, 1:1은 SNS 정사각입니다.</span></p>');
  }

  function buildTimerSheet(body) {
    optRow(body, [{ v: 0, label: '끔' }, { v: 3, label: '3초' }, { v: 10, label: '10초' }], S.timer, function (v) {
      S.timer = Number(v); saveSettings(); updateProUI();
    });
    body.insertAdjacentHTML('beforeend', '<p class="pro-note"><span>삼각대 없이 긴 노출을 담거나, 셔터를 누른 손떨림 없이 풍경을 담을 때 씁니다.</span></p>');
  }

  function noteHtml(hwOk, key, hwText, swText) {
    return '<div class="pro-note"><span>' +
      (hwOk ? '<b>하드웨어 제어</b> · ' + hwText : '<b>소프트웨어 보정</b> · ' + swText) +
      '</span></div>';
  }

  function setZoom(z, quiet) {
    S.zoom = clamp(Math.round(z * 10) / 10, 0.6, 10);
    saveSettings();
    applyHardware();
    updateProUI();
    els.zoomBadge.hidden = false;
    els.zoomBadge.textContent = S.zoom.toFixed(1) + '×';
    clearTimeout(zoomBadgeTimer);
    zoomBadgeTimer = setTimeout(function () { els.zoomBadge.hidden = true; }, 1300);
    if (S.zoom === 0.6 && !hw.zoom && !quiet) {
      var ultrawide = devices.some(function (d) { return /ultra|초광|0\.6|광각/.test(d.label || ''); });
      if (!ultrawide) toast('이 기기에서는 0.6×가 1×와 같게 담깁니다');
    }
  }

  /* ══════════════════════════════════════════════════════
     촬영
     ══════════════════════════════════════════════════════ */
  /* 전자 셔터음 — Web Audio 대신 작은 WAV를 만들어 재생합니다(무음 환경에서도 오류 없음). */
  var sndCache = {};
  function toneURI(freq, dur, vol) {
    var rate = 16000, n = Math.max(1, Math.round(rate * dur));
    var buf = new ArrayBuffer(44 + n * 2), dv = new DataView(buf);
    function w(o, str) { for (var i = 0; i < str.length; i++) dv.setUint8(o + i, str.charCodeAt(i)); }
    w(0, 'RIFF'); dv.setUint32(4, 36 + n * 2, true); w(8, 'WAVE'); w(12, 'fmt ');
    dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
    dv.setUint32(24, rate, true); dv.setUint32(28, rate * 2, true);
    dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
    w(36, 'data'); dv.setUint32(40, n * 2, true);
    for (var i = 0; i < n; i++) {
      var t = i / rate;
      var env = Math.exp(-t * 42);
      var s = Math.sin(2 * Math.PI * freq * t) * 0.62 + (Math.random() * 2 - 1) * 0.16;
      var v = Math.max(-1, Math.min(1, s * env * (vol || 1)));
      dv.setInt16(44 + i * 2, v * 32767, true);
    }
    var u8 = new Uint8Array(buf), bin = '';
    for (var k = 0; k < u8.length; k++) bin += String.fromCharCode(u8[k]);
    return 'data:audio/wav;base64,' + btoa(bin);
  }
  function playTone(freq, dur, vol) {
    if (!S.sound) return;
    var key = freq + '/' + dur + '/' + (vol || 1);
    if (!sndCache[key]) sndCache[key] = toneURI(freq, dur, vol);
    try {
      var a = new Audio(sndCache[key]);
      a.play().catch(function () {});
    } catch (e) {}
  }
  function beep(freq, dur) { playTone(freq, dur, 0.9); }
  function playShutter() {
    if (!S.sound) return;
    playTone(1180, 0.035, 1);
    setTimeout(function () { playTone(760, 0.05, 0.9); }, 42);
    setTimeout(function () { playTone(520, 0.03, 0.7); }, 96);
  }

  async function countdown(sec) {
    var el = els.countdown;
    el.hidden = false;
    var n = sec;
    el.textContent = n;
    beep(784, 0.07);
    return new Promise(function (res) {
      var iv = setInterval(function () {
        n--;
        if (n <= 0) { clearInterval(iv); el.hidden = true; res(); return; }
        el.textContent = n;
        el.style.animation = 'none';
        void el.offsetWidth;
        el.style.animation = '';
        beep(784, 0.07);
      }, 1000);
    });
  }
  function flashScreen() {
    els.vfFlash.classList.remove('go');
    void els.vfFlash.offsetWidth;
    els.vfFlash.classList.add('go');
  }

  function grabFrameCanvas() {
    var vw = video.videoWidth, vh = video.videoHeight;
    var cv = document.createElement('canvas');
    cv.width = vw; cv.height = vh;
    var ctx = cv.getContext('2d');
    var b = blurFrac();
    if (b > 0) ctx.filter = 'blur(' + Math.max(0.4, b * vw).toFixed(1) + 'px)';
    if (mirrorOn()) { ctx.translate(vw, 0); ctx.scale(-1, 1); }
    ctx.drawImage(video, 0, 0, vw, vh);
    ctx.filter = 'none';
    return cv;
  }

  function makeMeta(extra) {
    var m = {
      id: 's' + Date.now() + '_' + Math.random().toString(36).slice(2, 6),
      createdAt: Date.now(),
      filterId: currentFilter().id,
      filterName: currentFilter().name,
      aspect: S.aspect,
      zoom: S.zoom,
      iso: S.iso, shutter: S.shutter, ev: S.ev, wb: S.wb,
      focusMode: S.focusMode, focus: S.focus,
      device: lensName() || '',
      hw: { iso: hw.iso, shutter: hw.shutter, ev: hw.ev, wb: hw.wb, focus: hw.focus, zoom: hw.zoom }
    };
    if (extra) Object.keys(extra).forEach(function (k) { m[k] = extra[k]; });
    return m;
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
    var t0 = Date.now();
    try {
      showBusy('풍경을 현상하는 중…');
      await raf();
      var src = null, from = 'video';
      if (imageCapture && typeof imageCapture.takePhoto === 'function') {
        try {
          var blob = await withTimeout(imageCapture.takePhoto(), 6000);
          if (blob && blob.size) {
            src = await decodeStill(blob, S.hiRes ? MAX_EDGE : 2048);
            from = 'imagecapture';
          }
        } catch (e) { src = null; }
      }
      if (!src) { src = grabFrameCanvas(); from = 'video'; }

      var out = develop(src, S.aspect, mirrorOn(), S.hiRes ? MAX_EDGE : 2048, effZoom(), currentFilter());
      var developed = await toBlob(out, 'image/jpeg', 0.95);
      var origCv = sourceCanvas(src, S.aspect, mirrorOn(), 2048, effZoom());
      var orig = await toBlob(origCv, 'image/jpeg', 0.88);
      var thumbCv = sourceCanvas(out, null, false, 520, 1);
      var thumb = await toBlob(thumbCv, 'image/jpeg', 0.8);

      var meta = makeMeta({ w: out.width, h: out.height, source: 'camera', from: from, bytes: developed.size, origBytes: orig.size });
      await rollAdd(meta, { developed: developed, orig: orig, thumb: thumb });
      window.YWLC.lastMeta = meta;
      await refreshGalleryUI(true);
      toast(meta.filterName + ' · 보관함에 담았어요 (' + out.width + '×' + out.height + ')');
      if (navigator.storage && navigator.storage.persist) { try { navigator.storage.persist(); } catch (e) {} }
      return meta;
    } catch (err) {
      toast('촬영에 실패했어요 · ' + (err && err.message ? err.message : err));
      return null;
    } finally {
      hideBusy();
      busy = false;
      els.btnShutter.disabled = false;
      var dt = Date.now() - t0;
      if (dt < 380) await new Promise(function (r) { setTimeout(r, 380 - dt); });
    }
  }

  /* ══════════════════════════════════════════════════════
     보관함
     ══════════════════════════════════════════════════════ */
  function revokeGalURLs() {
    galURLs.forEach(function (u) { try { URL.revokeObjectURL(u); } catch (e) {} });
    galURLs = [];
  }

  async function refreshGalleryUI(newest) {
    gallery = await rollAll();
    els.galCount.textContent = String(gallery.length);
    els.galSub.textContent = gallery.length + '장 · 이 기기에만 저장';
    var bytes = 0;
    gallery.forEach(function (m) { bytes += (m.bytes || 0) + (m.origBytes || 0); });
    els.galBytes.textContent = fmtBytes(bytes) + ' · ' + gallery.length + '장';

    revokeGalURLs();
    els.galGrid.innerHTML = '';
    if (!gallery.length) {
      els.galEmpty.classList.add('show');
      els.galThumb.hidden = true;
      els.galThumbPh.hidden = false;
      return;
    }
    els.galEmpty.classList.remove('show');
    var slice = gallery.slice(0, 90);
    for (var i = 0; i < slice.length; i++) {
      var m = slice[i];
      var cell = document.createElement('button');
      cell.className = 'gal-cell';
      cell.setAttribute('data-id', m.id);
      var img = document.createElement('img');
      img.alt = m.filterName + ' 사진';
      cell.appendChild(img);
      var tag = document.createElement('span');
      tag.className = 'gc-f';
      tag.textContent = m.filterName;
      cell.appendChild(tag);
      cell.addEventListener('click', function (id) { return function () { openViewer(id); }; }(m.id));
      els.galGrid.appendChild(cell);
      (function (mm, im) {
        rollFiles(mm.id).then(function (f) {
          if (!f || !f.thumb) return;
          var u = URL.createObjectURL(f.thumb);
          galURLs.push(u);
          im.src = u;
        }).catch(function () {});
      })(m, img);
    }
    var first = await rollFiles(gallery[0].id);
    if (first && first.thumb) {
      var u0 = URL.createObjectURL(first.thumb);
      galURLs.push(u0);
      els.galThumb.src = u0;
      els.galThumb.hidden = false;
      els.galThumbPh.hidden = true;
    }
    if (newest) els.galThumb.hidden = false;
  }

  function openGallery() {
    els.scrGallery.hidden = false;
    refreshGalleryUI(false);
  }
  function closeGallery() { els.scrGallery.hidden = true; }

  /* ── 사진 크게 보기 ─────────────────────────────────── */
  async function openViewer(id) {
    var m = null;
    for (var i = 0; i < gallery.length; i++) if (gallery[i].id === id) m = gallery[i];
    if (!m) return;
    var f = await rollFiles(id);
    if (!f) { toast('사진을 불러오지 못했어요'); return; }
    viewer.id = id; viewer.files = f; viewer.showOrig = false; viewer.armed = false;
    if (viewer.url) URL.revokeObjectURL(viewer.url);
    if (viewer.origURL) URL.revokeObjectURL(viewer.origURL);
    viewer.url = URL.createObjectURL(f.developed);
    viewer.origURL = f.orig ? URL.createObjectURL(f.orig) : '';
    els.vwImg.src = viewer.url;
    els.vwImg.hidden = false;
    els.vwOrig.hidden = true;
    els.vwTag.hidden = true;
    els.vwTitle.textContent = m.filterName;
    els.vwMeta.textContent = fmtDate(m.createdAt) + ' · ' + m.w + '×' + m.h;
    var bits = [];
    bits.push('ISO ' + (m.iso ? m.iso : 'AUTO'));
    bits.push('S ' + (m.shutter ? '1/' + Math.round(1 / m.shutter) : 'AUTO'));
    bits.push('EV ' + (m.ev > 0 ? '+' : '') + Number(m.ev || 0).toFixed(1));
    bits.push(m.wb ? m.wb + 'K' : 'AWB');
    bits.push('줌 ' + Number(m.zoom || 1).toFixed(1) + '×');
    bits.push(aspectName(m.aspect));
    if (m.device) bits.push(m.device);
    bits.push(m.source === 'darkroom' ? '현상실' : '촬영');
    bits.push(fmtBytes(m.bytes || 0));
    els.vwInfo.innerHTML = bits.map(function (b) { return '<span>' + b + '</span>'; }).join('');
    els.vwCompare.classList.remove('on');
    els.vwDelete.classList.remove('armed');
    els.vwDelete.querySelector('small').textContent = '삭제';
    els.viewer.hidden = false;
  }
  function closeViewer() {
    els.viewer.hidden = true;
    if (viewer.url) URL.revokeObjectURL(viewer.url);
    if (viewer.origURL) URL.revokeObjectURL(viewer.origURL);
    viewer.url = viewer.origURL = '';
  }
  function toggleCompare() {
    if (!viewer.files || !viewer.origURL) { toast('원본이 없는 사진이에요'); return; }
    viewer.showOrig = !viewer.showOrig;
    els.vwImg.hidden = viewer.showOrig;
    els.vwOrig.hidden = !viewer.showOrig;
    els.vwTag.hidden = !viewer.showOrig;
    els.vwCompare.classList.toggle('on', viewer.showOrig);
  }
  function fileNameFor(m) {
    var safe = (m.filterName || '풍경').replace(/[^\w가-힣]+/g, '');
    return 'YW풍경_' + safe + '_' + fileStamp(new Date(m.createdAt)) + '.jpg';
  }
  function downloadBlob(blob, name) {
    var a = document.createElement('a');
    var u = URL.createObjectURL(blob);
    a.href = u; a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(u); a.remove(); }, 600);
  }
  async function saveViewer() {
    if (!viewer.files) return;
    var m = gallery.filter(function (x) { return x.id === viewer.id; })[0] || {};
    downloadBlob(viewer.files.developed, fileNameFor(m));
    toast('기기에 저장했어요');
  }
  async function shareViewer() {
    if (!viewer.files) return;
    var m = gallery.filter(function (x) { return x.id === viewer.id; })[0] || {};
    var file = new File([viewer.files.developed], fileNameFor(m), { type: 'image/jpeg' });
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: 'YW풍경카메라', text: (m.filterName || '') + ' · YW풍경카메라' });
        return;
      } catch (e) { if (e && e.name === 'AbortError') return; }
    }
    downloadBlob(viewer.files.developed, fileNameFor(m));
    toast('공유 대신 기기에 저장했어요');
  }
  async function deleteViewer() {
    if (!viewer.armed) {
      viewer.armed = true;
      els.vwDelete.classList.add('armed');
      els.vwDelete.querySelector('small').textContent = '한 번 더';
      setTimeout(function () {
        if (!viewer.armed) return;
        viewer.armed = false;
        els.vwDelete.classList.remove('armed');
        els.vwDelete.querySelector('small').textContent = '삭제';
      }, 3200);
      return;
    }
    await rollDel(viewer.id);
    closeViewer();
    await refreshGalleryUI(false);
    toast('사진을 지웠어요');
  }

  /* ══════════════════════════════════════════════════════
     현상실
     ══════════════════════════════════════════════════════ */
  function openDevelop() {
    els.scrDevelop.hidden = false;
    paintDevThumbs();
  }
  function closeDevelop() { els.scrDevelop.hidden = true; }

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
      devName = file.name || 'photo';
      devShowOrig = false;
      els.devEmpty.style.display = 'none';
      els.devStage.classList.add('has-photo');
      els.devApply.disabled = false;
      els.devSave.disabled = false;
      els.devOrig.classList.remove('on');
      els.devMeta.textContent = devName + ' · ' + bmp.width + '×' + bmp.height;
      renderDevPreview();
      paintDevThumbs();
      toast('사진을 불러왔어요 · 필터를 골라 보세요');
    } catch (e) {
      toast('이 사진은 열 수 없어요 · JPG/PNG로 다시 시도해 주세요');
    }
  }

  function renderDevPreview() {
    if (!devSrc) return;
    var stageW = els.devStage.clientWidth || 360;
    var maxW = Math.min(900, Math.max(320, stageW * Math.min(window.devicePixelRatio || 1, 2)));
    var maxH = Math.max(200, Math.round(window.innerHeight * 0.44));
    var f = fitSize(devSrc.width, devSrc.height, maxW, maxH);
    var cv = els.devCanvas;
    cv.width = f.w; cv.height = f.h;
    var ctx = cv.getContext('2d', { willReadFrequently: true });
    ctx.clearRect(0, 0, f.w, f.h);
    ctx.drawImage(devSrc, 0, 0, f.w, f.h);
    if (!devShowOrig) {
      var img = ctx.getImageData(0, 0, f.w, f.h);
      E.apply(img.data, f.w, f.h, E.prepare(currentFilter(), { exGain: swExposure(), wb: wbGains() }));
      ctx.putImageData(img, 0, 0);
    }
    devOut = null;
    els.devOrig.setAttribute('aria-pressed', devShowOrig ? 'true' : 'false');
  }

  function paintDevThumbs() {
    if (!els.devFilters) return;
    var snap = null;
    if (devSrc) {
      snap = document.createElement('canvas');
      snap.width = 240; snap.height = 150;
      var s = fitSize(devSrc.width, devSrc.height, 240, 150);
      var ctx = snap.getContext('2d');
      ctx.fillStyle = '#05080F';
      ctx.fillRect(0, 0, 240, 150);
      ctx.drawImage(devSrc, (240 - s.w) / 2, (150 - s.h) / 2, s.w, s.h);
    } else {
      snap = snapshotForThumbs();
    }
    Array.prototype.forEach.call(els.devFilters.children, function (b) {
      var f = byId[b.getAttribute('data-id')];
      var cv = b.querySelector('canvas');
      if (!f || !cv) return;
      var ctx = cv.getContext('2d');
      ctx.clearRect(0, 0, cv.width, cv.height);
      ctx.drawImage(snap, 0, 0, cv.width, cv.height);
      var img = ctx.getImageData(0, 0, cv.width, cv.height);
      E.apply(img.data, cv.width, cv.height, E.prepare(f, { exGain: swExposure(), wb: wbGains() }));
      ctx.putImageData(img, 0, 0);
    });
  }

  function buildDevFilters() {
    els.devFilters.innerHTML = '';
    FILTERS.forEach(function (f) {
      var b = makeChip(f, 72, 48, function () {
        selectFilter(f.id);
        if (devSrc) renderDevPreview();
        paintDevThumbs();
      });
      b.setAttribute('data-id', f.id);
      els.devFilters.appendChild(b);
    });
    markFilterSelection();
  }

  async function developCurrent(save) {
    if (!devSrc) return;
    showBusy(save ? '기기에 저장하는 중…' : '현상하는 중…');
    try {
      var maxEdge = S.hiRes ? MAX_EDGE : 2048;
      var out = develop(devSrc, null, false, maxEdge, 1, currentFilter());
      var blob = await toBlob(out, 'image/jpeg', 0.95);
      if (save) {
        downloadBlob(blob, 'YW풍경_' + currentFilter().name.replace(/[^\w가-힣]+/g, '') + '_' + fileStamp() + '.jpg');
        toast('기기에 저장했어요 (' + out.width + '×' + out.height + ')');
        return;
      }
      var origCv = sourceCanvas(devSrc, null, false, 2048, 1);
      var orig = await toBlob(origCv, 'image/jpeg', 0.88);
      var thumbCv = sourceCanvas(out, null, false, 520, 1);
      var thumb = await toBlob(thumbCv, 'image/jpeg', 0.8);
      var meta = makeMeta({
        w: out.width, h: out.height, source: 'darkroom', from: 'file',
        bytes: blob.size, origBytes: orig.size, fileName: devName
      });
      await rollAdd(meta, { developed: blob, orig: orig, thumb: thumb });
      window.YWLC.lastMeta = meta;
      await refreshGalleryUI(true);
      toast('현상 완료 · 보관함에 담았어요 (' + out.width + '×' + out.height + ')');
    } catch (e) {
      toast('현상에 실패했어요 · ' + (e && e.message ? e.message : e));
    } finally {
      hideBusy();
    }
  }

  /* ══════════════════════════════════════════════════════
     설정
     ══════════════════════════════════════════════════════ */
  function openSettings() {
    els.sheetSettings.hidden = false;
    setPressed(els.setSound, S.sound);
    setPressed(els.setMirror, S.mirror);
    setPressed(els.setHiRes, S.hiRes);
    setVersionInfo();
  }
  async function setVersionInfo() {
    els.setStorage.textContent = '사진 보관함과 브라우저 저장 공간';
    try {
      if (navigator.storage && navigator.storage.estimate) {
        var est = await navigator.storage.estimate();
        els.setStorageVal.textContent = fmtBytes(est.usage) + ' / ' + fmtBytes(est.quota);
      } else els.setStorageVal.textContent = '—';
    } catch (e) { els.setStorageVal.textContent = '—'; }
    renderCameraList();
  }

  /* ══════════════════════════════════════════════════════
     이벤트 연결
     ══════════════════════════════════════════════════════ */
  function bind() {
    els.btnStart.addEventListener('click', function () { startCamera({ toast: true }); });
    els.btnShutter.addEventListener('click', capture);
    els.btnSwap.addEventListener('click', switchLens);
    els.btnGallery.addEventListener('click', openGallery);
    els.btnGalThumb.addEventListener('click', function () {
      if (gallery.length) { openGallery(); openViewer(gallery[0].id); }
      else openGallery();
    });
    els.btnDevelop.addEventListener('click', openDevelop);
    els.btnSettings.addEventListener('click', openSettings);

    Array.prototype.forEach.call(document.querySelectorAll('[data-pro]'), function (b) {
      b.addEventListener('click', function () { openSheet(b.getAttribute('data-pro')); });
    });
    els.pbtnLevel.addEventListener('click', function () { S.level = !S.level; saveSettings(); updateProUI(); });
    els.pbtnHist.addEventListener('click', function () {
      S.hist = !S.hist; saveSettings(); updateProUI();
      if (!S.hist) { var c = els.hist.getContext('2d'); c.clearRect(0, 0, els.hist.width, els.hist.height); }
    });
    els.pbtnPeak.addEventListener('click', function () {
      S.peak = !S.peak; saveSettings(); updateProUI();
      toast(S.peak ? '포커스 피킹 켜짐' : '포커스 피킹 꺼짐');
    });
    els.pbtnTorch.addEventListener('click', function () {
      if (!caps.torch) { toast('이 기기는 토치를 지원하지 않아요'); return; }
      S.torch = !S.torch; saveSettings(); applyHardware(); updateProUI();
      toast(S.torch ? '토치 켜짐' : '토치 꺼짐');
    });

    /* 시트 닫기 */
    Array.prototype.forEach.call(document.querySelectorAll('#sheetPro [data-close], #sheetSettings [data-close]'), function (b) {
      b.addEventListener('click', function () {
        if (els.sheetPro.contains(b)) closeSheet(); else els.sheetSettings.hidden = true;
      });
    });

    /* 줌 */
    els.zoomRange.addEventListener('input', function () { setZoom(Number(els.zoomRange.value), true); });
    els.zoomQuick.addEventListener('click', function (e) {
      var b = e.target.closest('button[data-z]');
      if (b) setZoom(Number(b.getAttribute('data-z')));
    });

    /* 현상실 */
    els.devPick.addEventListener('click', function () { els.devFile.click(); });
    els.devAgain.addEventListener('click', function () { els.devFile.click(); });
    els.devFile.addEventListener('change', function () {
      var f = els.devFile.files && els.devFile.files[0];
      els.devFile.value = '';
      loadDevFile(f);
    });
    els.devFilters.addEventListener('click', function () { /* 칩 자체 리스너 */ });
    els.devOrig.addEventListener('click', function () {
      if (!devSrc) return;
      devShowOrig = !devShowOrig;
      renderDevPreview();
      toast(devShowOrig ? '원본 (필터 없음)' : currentFilter().name + ' 적용');
    });
    els.devApply.addEventListener('click', function () { developCurrent(false); });
    els.devSave.addEventListener('click', function () { developCurrent(true); });

    /* 화면 닫기 */
    Array.prototype.forEach.call(document.querySelectorAll('[data-screen="close"]'), function (b) {
      b.addEventListener('click', function () {
        var sc = b.closest('.screen');
        if (sc) sc.hidden = true;
        if (sc && sc.id === 'scrDevelop') { devShowOrig = false; }
      });
    });

    /* 보관함 */
    els.galClear.addEventListener('click', async function () {
      if (els.galClear.getAttribute('data-armed') === '1') {
        await rollClear();
        els.galClear.removeAttribute('data-armed');
        els.galClear.textContent = '보관함 비우기';
        await refreshGalleryUI(false);
        toast('보관함을 비웠어요');
      } else {
        els.galClear.setAttribute('data-armed', '1');
        els.galClear.textContent = '정말 모두 지울까요? 한 번 더';
        setTimeout(function () {
          if (els.galClear.getAttribute('data-armed') === '1') {
            els.galClear.removeAttribute('data-armed');
            els.galClear.textContent = '보관함 비우기';
          }
        }, 3400);
      }
    });

    /* 크게 보기 */
    els.vwClose.addEventListener('click', closeViewer);
    els.vwCompare.addEventListener('click', toggleCompare);
    els.vwSave.addEventListener('click', saveViewer);
    els.vwShare.addEventListener('click', shareViewer);
    els.vwDelete.addEventListener('click', deleteViewer);

    /* 설정 */
    els.setSound.addEventListener('click', function () {
      S.sound = !S.sound; saveSettings(); setPressed(els.setSound, S.sound);
      toast(S.sound ? '셔터음 켜짐' : '셔터음 꺼짐');
    });
    els.setMirror.addEventListener('click', function () {
      S.mirror = !S.mirror; saveSettings(); setPressed(els.setMirror, S.mirror);
      updateProUI();
    });
    els.setHiRes.addEventListener('click', function () {
      S.hiRes = !S.hiRes; saveSettings(); setPressed(els.setHiRes, S.hiRes);
      updateProUI();
      toast(S.hiRes ? '고해상도 4096px로 촬영' : '표준 2048px로 촬영');
    });
    els.setClear.addEventListener('click', function () {
      openGallery();
      els.sheetSettings.hidden = true;
    });

    /* 키보드 */
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        if (!els.sheetPro.hidden) closeSheet();
        else if (!els.sheetSettings.hidden) els.sheetSettings.hidden = true;
        else if (!els.viewer.hidden) closeViewer();
        else if (!els.scrGallery.hidden) closeGallery();
        else if (!els.scrDevelop.hidden) closeDevelop();
      }
      if (e.key === ' ' && (e.target === document.body || e.target === document.documentElement)) {
        e.preventDefault(); capture();
      }
    });

    window.addEventListener('resize', function () {
      fitFrame();
      if (devSrc) renderDevPreview();
      paintThumbsSoon();
    });
    window.addEventListener('orientationchange', function () { setTimeout(function () { fitFrame(); paintLevel(); }, 220); });
    document.addEventListener('visibilitychange', function () {
      if (document.hidden) { /* 미리보기는 스스로 멈춥니다 */ }
      else if (video && video.videoWidth) startPreviewLoop();
    });
  }

  function fitFrame() {
    els.vfFrame.style.setProperty('--ar', String(S.aspect));
  }

  /* ══════════════════════════════════════════════════════
     시작
     ══════════════════════════════════════════════════════ */
  function cacheEls() {
    ['video', 'previewCanvas', 'peakCanvas', 'grid', 'golden', 'diag', 'level', 'lvTx', 'af', 'overlay',
      'hudFilter', 'hudAspect', 'hudIso', 'hudShutter', 'hudEv', 'hudMode', 'hudLevel', 'hudZoom', 'hudSrc', 'hudPro',
      'hist', 'histWrap', 'countdown', 'vfFlash', 'zoomBadge', 'vf', 'vfFrame', 'vfMsg', 'vfMsgTitle', 'vfMsgText', 'btnStart',
      'probar', 'pbtnIso', 'vIso', 'pbtnShutter', 'vShutter', 'pbtnEv', 'vEv', 'pbtnWb', 'vWb', 'pbtnFocus', 'vFocus',
      'pbtnZoom', 'vZoom', 'pbtnPeak', 'pbtnLevel', 'pbtnHist', 'pbtnGrid', 'vGrid', 'pbtnAspect', 'vAspect', 'pbtnTimer', 'vTimer', 'pbtnTorch', 'filterStrip', 'tipbar', 'tipTitle', 'tipText', 'readout', 'roIso', 'roShutter', 'roEv', 'roWb', 'roFocus', 'roZoom', 'zoomQuick', 'zoomRange', 'btnGalThumb', 'galThumb', 'galThumbPh', 'btnShutter', 'btnSwap', 'lensLabel',
      'deckMeta', 'btnDevelop', 'btnGallery', 'galCount', 'btnSettings', 'asIso', 'asShutter', 'asEv', 'asWb', 'asFocus', 'asZoom',
      'asCaps', 'asFilterName', 'asFilterEn', 'asFilterDesc', 'asFilterTraits', 'asFilterList', 'asProNote',
      'sheetPro', 'sheetProTitle', 'sheetProBody', 'sheetProFoot', 'sheetSettings', 'setSound', 'setMirror', 'setHiRes',
      'setStorage', 'setStorageVal', 'setCameras', 'setClear', 'setVer',
      'scrDevelop', 'devStage', 'devCanvas', 'devEmpty', 'devPick', 'devAgain', 'devOrig', 'devMeta', 'devFilters', 'devDesc', 'devApply', 'devSave', 'devFile',
      'scrGallery', 'galGrid', 'galEmpty', 'galSub', 'galBytes', 'galClear',
      'viewer', 'vwClose', 'vwTitle', 'vwMeta', 'vwImg', 'vwOrig', 'vwTag', 'vwStage', 'vwInfo', 'vwCompare', 'vwSave', 'vwShare', 'vwDelete',
      'toast', 'busy', 'busyText'
    ].forEach(function (id) { els[id] = $(id); });
    video = els.video;
  }

  async function boot() {
    cacheEls();
    loadSettings();
    if (els.setVer) els.setVer.textContent = VERSION;
    bind();
    buildFilterStrip();
    buildDevFilters();
    fitFrame();
    updateProUI();
    try { await openDB(); } catch (e) { toast('사진 보관함을 열지 못했어요'); }
    try { await refreshGalleryUI(false); } catch (e) {}
    if ('serviceWorker' in navigator) {
      try { navigator.serviceWorker.register('./sw.js'); } catch (e) {}
    }
    /* 매니페스트 바로가기: ?view=develop / ?view=gallery */
    try {
      var v = new URLSearchParams(location.search).get('view');
      if (v === 'develop') openDevelop();
      else if (v === 'gallery') openGallery();
    } catch (e) {}
    paintThumbsSoon();
    document.body.dataset.ready = '1';
    /* 첫 화면: 카메라 권한은 사용자가 버튼을 눌러 시작합니다 */
    if (navigator.mediaDevices && navigator.mediaDevices.enumerateDevices) {
      try {
        var list = await navigator.mediaDevices.enumerateDevices();
        devices = list.filter(function (d) { return d.kind === 'videoinput'; });
        renderCameraList();
      } catch (e) {}
    }
  }

  /* 테스트·확인용 공개 API */
  window.YWLC = {
    version: VERSION,
    state: S,
    filters: FILTERS,
    ready: function () { return !!track; },
    caps: function () { return caps; },
    hw: function () { return hw; },
    gradeParams: function () { return { exGain: swExposure(), wb: wbGains() }; },
    filter: function () { return S.filterId; },
    setFilter: function (id) { selectFilter(id, true); },
    setPro: function (key, val) {
      if (key === 'iso') S.iso = Number(val);
      else if (key === 'shutter') S.shutter = Number(val);
      else if (key === 'ev') S.ev = Math.round(Number(val) * 10) / 10;
      else if (key === 'wb') S.wb = Number(val);
      else if (key === 'focus') S.focus = Number(val);
      else if (key === 'focusMode') S.focusMode = val;
      else if (key === 'zoom') { setZoom(Number(val), true); return; }
      else if (key === 'aspect') { S.aspect = typeof val === 'number' ? val : aspectValue(val); fitFrame(); }
      else if (key === 'grid') S.grid = val;
      else if (key === 'timer') S.timer = Number(val);
      saveSettings();
      applyHardware();
      updateProUI();
    },
    openPro: function (key) { openSheet(key); },
    closePro: closeSheet,
    capture: capture,
    openGallery: openGallery,
    openDevelop: openDevelop,
    refreshGallery: refreshGalleryUI,
    galleryCount: function () { return gallery.length; },
    lastMeta: null,
    histSample: function () { return { mean: lastFrameMean, hist: Array.prototype.slice.call(histL) }; },
    previewPixels: function () {
      var cv = els.previewCanvas;
      var ctx = cv.getContext('2d');
      var d = ctx.getImageData(0, 0, cv.width, cv.height).data;
      var r = 0, g = 0, b = 0, n = 0;
      for (var i = 0; i < d.length; i += 4 * 41) { r += d[i]; g += d[i + 1]; b += d[i + 2]; n++; }
      return { r: r / n, g: g / n, b: b / n, w: cv.width, h: cv.height };
    },
    devices: function () { return devices.map(function (d) { return { id: d.deviceId, label: d.label }; }); }
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
