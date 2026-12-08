/* ══════════════════════════════════════════════════════════════════════
   YW프롬프트카메라 — 앱  v1.0.0
   촬영/불러오기 → 프롬프트대로 변환(AI 또는 로컬) → 원본 비교 → 보관함
   사진과 결과물은 이 기기의 IndexedDB에만 저장합니다.
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var VERSION = '1.1.0';
  var K_MODE = 'ywPromptCam.mode.v1';
  var K_PRESET = 'ywPromptCam.preset.v1';
  var K_GUIDES = 'ywPromptCam.guides.v1';

  var els = {};
  var S = {
    preset: 'sketchbook',
    tags: {},
    prompt: '',
    phrase: '',
    mode: 'auto',
    facing: 'environment',
    grid: true,            // 3×3 격자
    level: true,           // 수직·수평선(전자 수평계)
    busy: false
  };

  var stream = null, track = null, imageCapture = null;
  var DB = null, dbReady = null;
  var viewerRec = null, viewerUrls = [];
  var libUrls = [];
  var currentAbort = null;
  var compareLock = false;
  var guides = null;

  /* ── 작은 도구 ─────────────────────────────────────── */
  function $(id) { return document.getElementById(id); }
  function cache() {
    ['btnLib', 'libCount', 'btnSettings', 'vf', 'vfFrame', 'video', 'hudPreset', 'hudMode',
      'vfMsg', 'vfMsgTitle', 'vfMsgText', 'btnStart', 'vfFlash', 'btnGallery', 'btnShutter',
      'btnSwap', 'lensLabel', 'aiNote', 'btnKeyFromNote', 'presetStrip', 'presetSub',
      'promptInput', 'btnClearPrompt', 'tagStrip', 'phraseRow', 'phraseInput', 'pcHint',
      'sheetLib', 'libGrid', 'libEmpty', 'libCountSheet', 'sheetSettings', 'keyState',
      'keyInput', 'btnKeySave', 'btnKeyClear', 'segMode', 'modeNote', 'storageNote',
      'btnClearLib', 'aboutNote', 'sheetAgain', 'againPresets', 'againPrompt', 'btnAgainGo',
      'confirmBox', 'cfTitle', 'cfText', 'cfNo', 'cfYes', 'viewer', 'vwTitle', 'vwSub',
      'vwClose', 'vwStage', 'vwResult', 'vwOrig', 'vwTag', 'vwBusy', 'vwBusyText',
      'vwCompareHint', 'vwChips', 'vwPrompt', 'vwSave', 'vwShare', 'vwAgain', 'vwDelete',
      'busy', 'busyTitle', 'busyText', 'busyTime', 'busyCancel', 'toast', 'fileInput',
      'ywg', 'ywReadout', 'btnGrid', 'btnLevel', 'segGuides'
    ].forEach(function (id) { els[id] = $(id); });
  }

  function raf() { return new Promise(function (r) { requestAnimationFrame(function () { r(); }); }); }
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function withTimeout(p, ms) {
    return new Promise(function (res, rej) {
      var t = setTimeout(function () { rej(new Error('timeout')); }, ms);
      Promise.resolve(p).then(function (v) { clearTimeout(t); res(v); }, function (e) { clearTimeout(t); rej(e); });
    });
  }
  function pad(n) { return String(n).padStart(2, '0'); }
  function fileStamp(d) {
    d = d || new Date();
    return d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '_' + pad(d.getHours()) + pad(d.getMinutes()) + pad(d.getSeconds());
  }
  function fmtDate(ts) {
    var d = new Date(ts);
    return (d.getMonth() + 1) + '월 ' + d.getDate() + '일 ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }
  function toast(msg, ms) {
    els.toast.textContent = msg;
    els.toast.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { els.toast.classList.remove('show'); }, ms || 2400);
  }
  function lsGet(k) { try { return localStorage.getItem(k) || ''; } catch (e) { return ''; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  /* ── 촬영 가이드 (3×3 격자 · 수직수평선) ─────────────── */
  function loadGuides() {
    try {
      var o = JSON.parse(lsGet(K_GUIDES) || '{}');
      if (o && typeof o.grid === 'boolean') S.grid = o.grid;
      if (o && typeof o.level === 'boolean') S.level = o.level;
    } catch (e) { /* 저장값이 깨져도 기본은 켜짐 */ }
  }
  function saveGuides() {
    lsSet(K_GUIDES, JSON.stringify({ grid: !!S.grid, level: !!S.level }));
  }
  function updateGuides() {
    if (els.btnGrid) els.btnGrid.setAttribute('aria-pressed', S.grid ? 'true' : 'false');
    if (els.btnLevel) els.btnLevel.setAttribute('aria-pressed', S.level ? 'true' : 'false');
    if (els.segGuides) {
      [].forEach.call(els.segGuides.querySelectorAll('button'), function (b) {
        b.classList.toggle('on', !!S[b.dataset.guide]);
      });
    }
    if (guides) { guides.setGrid(!!S.grid); guides.setLevel(!!S.level); }
  }
  function toggleGuide(which) {
    S[which] = !S[which];
    saveGuides();
    updateGuides();
  }

  /* ── 프리셋 · 태그 그리기 ──────────────────────────── */
  function presetChip(p, small) {
    var b = document.createElement('button');
    b.className = 'chip' + (small ? ' sm' : '');
    b.type = 'button';
    b.setAttribute('role', 'tab');
    b.dataset.preset = p.id;
    b.setAttribute('aria-selected', 'false');
    b.innerHTML =
      '<span class="c-emoji" aria-hidden="true">' + p.emoji + '</span>' +
      '<span class="c-tx"><b>' + p.name + '</b>' + (small ? '' : '<i>' + p.sub + '</i>') + '</span>';
    b.addEventListener('click', function () { selectPreset(p.id, true); });
    return b;
  }

  function buildPresets() {
    var list = global.YWPC_PRESETS || [];
    els.presetStrip.innerHTML = '';
    els.againPresets.innerHTML = '';
    list.forEach(function (p) {
      els.presetStrip.appendChild(presetChip(p, false));
      els.againPresets.appendChild(presetChip(p, true));
    });
    updatePresetUI();
  }

  function buildTags() {
    els.tagStrip.innerHTML = '';
    (global.YWPC_TAGS || []).forEach(function (t) {
      var b = document.createElement('button');
      b.className = 'chip tag';
      b.type = 'button';
      b.dataset.tag = t.id;
      b.setAttribute('aria-pressed', 'false');
      b.innerHTML = '<span class="c-emoji" aria-hidden="true">' + t.emoji + '</span><span class="c-tx"><b>' + t.label + '</b></span>';
      b.addEventListener('click', function () { toggleTag(t.id); });
      els.tagStrip.appendChild(b);
    });
  }

  function selectPreset(id, announce) {
    var p = global.YWPC.presetById(id);
    S.preset = p.id;
    lsSet(K_PRESET, p.id);
    updatePresetUI();
    if (announce) {
      els.hudPreset.textContent = p.name;
      updateHint();
    }
  }

  function updatePresetUI() {
    var p = global.YWPC.presetById(S.preset);
    [].forEach.call(document.querySelectorAll('#presetStrip .chip'), function (b) {
      var on = b.dataset.preset === p.id;
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.classList.toggle('on', on);
    });
    [].forEach.call(document.querySelectorAll('#againPresets .chip'), function (b) {
      var on = b.dataset.preset === p.id;
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.classList.toggle('on', on);
    });
    els.presetSub.textContent = p.sub;
    els.hudPreset.textContent = p.name;
    els.promptInput.setAttribute('placeholder', p.id === 'sketchbook'
      ? '어떤 그림으로 바꿀까요? (예: 파도가 종이로 넘어오는 상상)'
      : p.name + '에 더하고 싶은 것을 적어 보세요 (비워도 됨)');
  }

  function toggleTag(id, force) {
    var t = global.YWPC.tagById(id);
    if (!t) return;
    var on = force == null ? !S.tags[id] : !!force;
    S.tags[id] = on;
    [].forEach.call(document.querySelectorAll('#tagStrip .chip'), function (b) {
      if (b.dataset.tag === id) {
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
        b.classList.toggle('on', on);
      }
    });
    if (id === 'phrase') {
      els.phraseRow.hidden = !on;
      if (on) setTimeout(function () { try { els.phraseInput.focus(); } catch (e) {} }, 60);
    }
    updateHint();
  }

  function syncTags() {
    (global.YWPC_TAGS || []).forEach(function (t) {
      [].forEach.call(document.querySelectorAll('#tagStrip .chip'), function (b) {
        if (b.dataset.tag === t.id) {
          var on = !!S.tags[t.id];
          b.setAttribute('aria-pressed', on ? 'true' : 'false');
          b.classList.toggle('on', on);
        }
      });
    });
    els.phraseRow.hidden = !S.tags.phrase;
  }

  function flagsFromTags(tags, text) {
    tags = tags || {};
    var f = {
      hand: !!tags.handdrawn,
      chars: !!tags.characters,
      phrase: !!tags.phrase,
      stars: !!tags.stars,
      blossom: !!tags.blossom,
      water: !!tags.water,
      grain: !!tags.grain
    };
    var s = String(text || '');
    if (!f.stars && /별빛|별이|은하수|밤하늘|starry/i.test(s)) f.stars = true;
    if (!f.blossom && /벚꽃|꽃잎|봄/i.test(s)) f.blossom = true;
    if (!f.water && /물방울|물결|파도/i.test(s)) f.water = true;
    if (!f.phrase && /문구|손글씨|글귀/.test(s)) f.phrase = true;
    return f;
  }

  function composeRequest() {
    var p = global.YWPC.presetById(S.preset);
    var user = (els.promptInput.value || '').trim();
    var parts = [p.prompt];
    if (user) parts.push(user);
    var ids = [];
    (global.YWPC_TAGS || []).forEach(function (t) {
      if (S.tags[t.id]) {
        ids.push(t.id);
        parts.push(t.add);
      }
    });
    var phrase = (els.phraseInput.value || '').trim();
    if (S.tags.phrase) {
      if (!phrase) phrase = (global.YWPC_PHRASES || [])[Math.floor(Math.random() * (global.YWPC_PHRASES || ['']).length)] || '';
      if (phrase) parts.push('손글씨로 적을 문구: "' + phrase + '"');
    }
    return { preset: p, user: user, tags: ids, phrase: phrase, text: parts.join('\n') };
  }

  function updateHint() {
    var p = global.YWPC.presetById(S.preset);
    var on = Object.keys(S.tags).filter(function (k) { return S.tags[k]; }).length;
    var head = p.emoji + ' ' + p.name + (on ? ' · 태그 ' + on + '개' : '');
    var tail;
    if (S.mode === 'local') tail = '기기 안 스케치로 만들어요 (전송 없음)';
    else if (global.YWPC_AI && global.YWPC_AI.hasKey()) tail = 'Gemini로 정밀 변환해요';
    else tail = '키가 없어 기기 안 스케치로 만들어요 · 설정에서 Gemini 키를 넣으면 AI 변환';
    els.pcHint.textContent = head + ' — ' + tail;
  }

  /* ── 설정 · 모드 ───────────────────────────────────── */
  function setMode(mode, save) {
    S.mode = mode === 'local' ? 'local' : 'auto';
    if (save !== false) lsSet(K_MODE, S.mode);
    [].forEach.call(els.segMode.querySelectorAll('button'), function (b) {
      b.setAttribute('aria-pressed', b.dataset.mode === S.mode ? 'true' : 'false');
      b.classList.toggle('on', b.dataset.mode === S.mode);
    });
    updateModeUI();
    updateHint();
  }

  function updateModeUI() {
    var ai = S.mode !== 'local' && global.YWPC_AI && global.YWPC_AI.hasKey();
    els.hudMode.textContent = S.mode === 'local' ? '🖌 로컬' : (ai ? '✨ AI' : '✨ 키 필요');
    els.hudMode.classList.toggle('local', !ai);
    els.aiNote.hidden = !(S.mode !== 'local' && !(global.YWPC_AI && global.YWPC_AI.hasKey()));
    els.modeNote.textContent = S.mode === 'local'
      ? '기기 안에서만 그림을 만듭니다. 사진은 어디로도 전송되지 않아요.'
      : '키가 있으면 Gemini로 사진 배경을 정밀하게 변환하고, 없거나 실패하면 기기 안에서 스케치로 만듭니다.';
  }

  function updateKeyUI() {
    var has = global.YWPC_AI.hasKey();
    els.keyState.textContent = has ? '등록됨 · ' + global.YWPC_AI.maskKey() : '아직 없음';
    els.keyState.classList.toggle('ok', has);
    els.keyInput.value = '';
    els.keyInput.placeholder = has ? '새 키로 바꾸려면 여기에 입력' : 'AIza… 로 시작하는 키';
    updateModeUI();
    updateHint();
  }

  function takeHashKey() {
    var h = String(location.hash || '');
    if (h.indexOf('gemini=') < 0) return false;
    var m = /(?:^#|&)gemini=([^&]*)/.exec(h);
    if (!m) return false;
    var k = '';
    try { k = decodeURIComponent(m[1] || ''); } catch (e) { k = m[1] || ''; }
    if (k) {
      global.YWPC_AI.setKey(k);
      updateKeyUI();
      toast('Gemini 키를 저장했어요');
    }
    var rest = h.replace(/([#&])gemini=[^&]*/, '').replace(/^#$/, '');
    try { history.replaceState(null, '', location.pathname + location.search + rest); } catch (e) {}
    return true;
  }

  /* ── 카메라 ────────────────────────────────────────── */
  function camMsg(title, text, showBtn) {
    els.vfMsgTitle.textContent = title;
    els.vfMsgText.textContent = text;
    els.btnStart.hidden = !showBtn;
    els.vfMsg.classList.add('show');
  }
  function errText(e) {
    if (!e) return '알 수 없는 오류입니다.';
    if (e.name === 'NotAllowedError' || e.name === 'SecurityError') return '카메라 권한이 거부되었습니다. 브라우저 설정에서 이 사이트의 카메라를 허용해 주세요.';
    if (e.name === 'NotFoundError') return '사용할 수 있는 카메라가 없습니다. 사진 불러오기로 계속할 수 있어요.';
    if (e.name === 'NotReadableError') return '다른 앱이 카메라를 쓰고 있습니다. 다른 앱을 닫고 다시 시도해 주세요.';
    return (e.name || 'Error') + ': ' + (e.message || '');
  }

  function stopCamera() {
    if (stream) {
      stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} });
    }
    stream = null; track = null; imageCapture = null;
    if (els.video) els.video.srcObject = null;
  }

  async function startCamera() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      camMsg('카메라를 쓸 수 없어요', '이 브라우저는 카메라 기능을 지원하지 않습니다. 사진 불러오기로 계속해 주세요.', false);
      return false;
    }
    stopCamera();
    camMsg('카메라를 여는 중…', '후면 고화질 카메라를 준비하고 있습니다.', false);
    var base = { width: { ideal: 4096 }, height: { ideal: 3072 } };
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: Object.assign({ facingMode: { ideal: S.facing } }, base)
      });
    } catch (e1) {
      if (e1 && (e1.name === 'NotAllowedError' || e1.name === 'SecurityError')) {
        camMsg('카메라 권한이 필요해요', errText(e1), true);
        return false;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: true });
      } catch (e2) {
        camMsg('카메라를 열지 못했어요', errText(e2), true);
        return false;
      }
    }
    els.video.srcObject = stream;
    try { await els.video.play(); } catch (e) {}
    track = stream.getVideoTracks()[0] || null;
    try { imageCapture = ('ImageCapture' in window && track) ? new ImageCapture(track) : null; } catch (e) { imageCapture = null; }
    els.vfMsg.classList.remove('show');
    els.video.classList.toggle('mirror', S.facing === 'user');
    els.lensLabel.textContent = S.facing === 'user' ? '전면' : '후면';
    return true;
  }

  async function swapCamera() {
    S.facing = S.facing === 'environment' ? 'user' : 'environment';
    if (stream) {
      await startCamera();
      toast(S.facing === 'user' ? '전면 카메라' : '후면 카메라');
    } else {
      els.lensLabel.textContent = S.facing === 'user' ? '전면' : '후면';
      startCamera();
    }
  }

  function frameCanvas() {
    var vw = els.video.videoWidth, vh = els.video.videoHeight;
    if (!vw || !vh) return null;
    var c = document.createElement('canvas');
    c.width = vw; c.height = vh;
    c.getContext('2d').drawImage(els.video, 0, 0, vw, vh);
    return c;
  }

  function blobToCanvas(blob, maxEdge) {
    if (global.createImageBitmap) {
      return createImageBitmap(blob).then(function (bm) {
        var s = Math.min(1, (maxEdge || 2400) / Math.max(bm.width, bm.height));
        var c = document.createElement('canvas');
        c.width = Math.max(1, Math.round(bm.width * s));
        c.height = Math.max(1, Math.round(bm.height * s));
        c.getContext('2d').drawImage(bm, 0, 0, c.width, c.height);
        try { bm.close(); } catch (e) {}
        return c;
      });
    }
    return new Promise(function (res, rej) {
      var img = new Image();
      img.onload = function () {
        var s = Math.min(1, (maxEdge || 2400) / Math.max(img.naturalWidth, img.naturalHeight));
        var c = document.createElement('canvas');
        c.width = Math.max(1, Math.round(img.naturalWidth * s));
        c.height = Math.max(1, Math.round(img.naturalHeight * s));
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
        res(c);
      };
      img.onerror = function () { rej(new Error('image load')); };
      img.src = URL.createObjectURL(blob);
    });
  }

  async function grabStill() {
    if (imageCapture && typeof imageCapture.takePhoto === 'function') {
      try {
        var blob = await withTimeout(imageCapture.takePhoto(), 6000);
        if (blob && blob.size) return await blobToCanvas(blob, 2400);
      } catch (e) {}
    }
    return frameCanvas();
  }

  function flash() {
    els.vfFlash.classList.remove('go');
    void els.vfFlash.offsetWidth;
    els.vfFlash.classList.add('go');
    if (global.navigator && navigator.vibrate) { try { navigator.vibrate(18); } catch (e) {} }
  }

  /* ── IndexedDB ─────────────────────────────────────── */
  function openDB() {
    if (dbReady) return dbReady;
    dbReady = new Promise(function (res, rej) {
      var req = indexedDB.open('ywPromptCam', 1);
      req.onupgradeneeded = function () {
        var db = req.result;
        if (!db.objectStoreNames.contains('shots')) {
          var st = db.createObjectStore('shots', { keyPath: 'id' });
          st.createIndex('createdAt', 'createdAt');
        }
      };
      req.onsuccess = function () { DB = req.result; res(DB); };
      req.onerror = function () { rej(req.error); };
    });
    return dbReady;
  }
  function dbPut(rec) {
    return openDB().then(function (db) {
      return new Promise(function (res, rej) {
        var t = db.transaction('shots', 'readwrite');
        t.objectStore('shots').put(rec);
        t.oncomplete = function () { res(rec); };
        t.onerror = function () { rej(t.error); };
      });
    });
  }
  function dbGet(id) {
    return openDB().then(function (db) {
      return new Promise(function (res, rej) {
        var r = db.transaction('shots', 'readonly').objectStore('shots').get(id);
        r.onsuccess = function () { res(r.result); };
        r.onerror = function () { rej(r.error); };
      });
    });
  }
  function dbAll() {
    return openDB().then(function (db) {
      return new Promise(function (res, rej) {
        var r = db.transaction('shots', 'readonly').objectStore('shots').getAll();
        r.onsuccess = function () { res((r.result || []).sort(function (a, b) { return b.createdAt - a.createdAt; })); };
        r.onerror = function () { rej(r.error); };
      });
    });
  }
  function dbDel(id) {
    return openDB().then(function (db) {
      return new Promise(function (res, rej) {
        var t = db.transaction('shots', 'readwrite');
        t.objectStore('shots').delete(id);
        t.oncomplete = function () { res(); };
        t.onerror = function () { rej(t.error); };
      });
    });
  }
  function dbClear() {
    return openDB().then(function (db) {
      return new Promise(function (res, rej) {
        var t = db.transaction('shots', 'readwrite');
        t.objectStore('shots').clear();
        t.oncomplete = function () { res(); };
        t.onerror = function () { rej(t.error); };
      });
    });
  }

  function canvasBlob(cv, maxEdge, q) {
    var out = maxEdge ? global.YWPC_ENGINE.fit(cv, maxEdge) : cv;
    return new Promise(function (res, rej) {
      out.toBlob(function (b) {
        if (b) res(b); else {
          /* toBlob 이 막힌 브라우저 */
          try {
            var url = out.toDataURL('image/jpeg', q);
            var bin = atob(url.split(',')[1]);
            var arr = new Uint8Array(bin.length);
            for (var i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
            res(new Blob([arr], { type: 'image/jpeg' }));
          } catch (e) { rej(e); }
        }
      }, 'image/jpeg', q || 0.9);
    });
  }

  /* ── 변환 파이프라인 ───────────────────────────────── */
  function showBusy(title, text, cancellable) {
    els.busyTitle.textContent = title;
    els.busyText.textContent = text;
    els.busyCancel.hidden = !cancellable;
    els.busy.hidden = false;
    var t0 = Date.now();
    clearInterval(showBusy._t);
    els.busyTime.textContent = '0초';
    showBusy._t = setInterval(function () {
      els.busyTime.textContent = Math.round((Date.now() - t0) / 1000) + '초';
    }, 500);
  }
  function hideBusy() {
    clearInterval(showBusy._t);
    els.busy.hidden = true;
    els.busyCancel.hidden = true;
  }
  function setShutterBusy(b) {
    els.btnShutter.disabled = b;
    els.btnShutter.classList.toggle('working', b);
  }

  function setImg(img, blob) {
    var url = URL.createObjectURL(blob);
    viewerUrls.push(url);
    img.src = url;
    return url;
  }

  async function makeAndShow(src, opts) {
    opts = opts || {};
    if (S.busy) return null;
    S.busy = true;
    setShutterBusy(true);
    var req = opts.request || composeRequest();
    var preset = req.preset;
    var flags = flagsFromTags(req.tags, req.text);
    var result = null, mode = 'local', model = '', note = '', aiErr = '';

    try {
      if (S.mode !== 'local' && global.YWPC_AI.hasKey() && !opts.forceLocal) {
        showBusy('사진을 그림으로 바꾸고 있어요', '사진 한 장과 프롬프트를 Google Gemini로 보내는 중입니다.', true);
        var ac = new AbortController();
        currentAbort = ac;
        var guard = setTimeout(function () { try { ac.abort(); } catch (e) {} }, 120000);
        try {
          var r = await global.YWPC_AI.generate({
            canvas: src,
            prompt: req.text,
            signal: ac.signal,
            onModel: function (m) { els.busyText.textContent = m + ' 모델로 변환 중…'; }
          });
          result = await dataUrlToCanvas(r.dataUrl);
          mode = 'ai';
          model = r.model;
        } catch (err) {
          if (err && err.name === 'AbortError') throw err;
          aiErr = global.YWPC_AI.friendly(err);
          note = 'AI 변환을 못 해 기기 안 스케치로 만들었어요 · ' + aiErr;
        } finally {
          clearTimeout(guard);
          currentAbort = null;
        }
      }

      if (!result) {
        showBusy('기기 안에서 스케치를 만들고 있어요', '전송 없이 이 기기에서 바로 그립니다.');
        await wait(30);
        result = global.YWPC_ENGINE.render(src, {
          style: preset.style,
          flags: flags,
          phrase: req.phrase,
          seed: (Date.now() % 90000) + 7,
          maxEdge: 1500
        });
        mode = 'local';
      }

      showBusy('보관함에 담고 있어요', '원본과 결과물을 이 기기에 저장합니다.');
      var rec = {
        id: 'p' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
        createdAt: Date.now(),
        presetId: preset.id,
        presetName: preset.name,
        prompt: req.user,
        tags: req.tags,
        phrase: req.phrase,
        fullPrompt: req.text,
        mode: mode,
        model: model,
        note: note,
        w: result.width,
        h: result.height,
        orig: await canvasBlob(src, 1600, 0.9),
        result: await canvasBlob(result, 2048, 0.92),
        thumb: await canvasBlob(result, 460, 0.82)
      };
      await dbPut(rec);
      refreshCount();
      hideBusy();
      S.busy = false;
      setShutterBusy(false);
      openViewer(rec);
      if (aiErr) toast('AI 변환 실패 — 로컬 스케치로 만들었어요', 3200);
      return rec;
    } catch (e) {
      hideBusy();
      S.busy = false;
      setShutterBusy(false);
      if (e && e.name === 'AbortError') toast('변환을 멈췄어요');
      else toast('결과를 만들지 못했어요: ' + ((e && e.message) || '오류'), 3200);
      return null;
    }
  }

  function dataUrlToCanvas(url) {
    return new Promise(function (res, rej) {
      var img = new Image();
      img.onload = function () {
        var c = document.createElement('canvas');
        c.width = img.naturalWidth; c.height = img.naturalHeight;
        c.getContext('2d').drawImage(img, 0, 0);
        res(c);
      };
      img.onerror = function () { rej(new Error('AI 이미지를 읽지 못했어요')); };
      img.src = url;
    });
  }

  async function shoot() {
    if (S.busy) return;
    if (!track) {
      toast('카메라를 먼저 켜 주세요');
      startCamera();
      return;
    }
    flash();
    var src = await grabStill();
    if (!src) { toast('사진을 가져오지 못했어요. 다시 시도해 주세요.'); return; }
    await makeAndShow(src);
  }

  async function importFile(file) {
    if (!file) return;
    if (!/^image\//.test(file.type || '')) { toast('사진 파일을 골라 주세요'); return; }
    if (S.busy) return;
    try {
      var cv = await blobToCanvas(file, 2400);
      await makeAndShow(cv);
    } catch (e) {
      toast('사진을 열지 못했어요');
    }
  }

  /* ── 보관함 ────────────────────────────────────────── */
  async function refreshCount() {
    try {
      var list = await dbAll();
      els.libCount.textContent = String(list.length);
      els.libCountSheet.textContent = String(list.length);
      els.libCount.hidden = list.length === 0;
      return list;
    } catch (e) {
      return [];
    }
  }

  async function openLib() {
    var list = await dbAll().catch(function () { return []; });
    libUrls.forEach(function (u) { URL.revokeObjectURL(u); });
    libUrls = [];
    els.libGrid.innerHTML = '';
    els.libEmpty.hidden = list.length > 0;
    els.libCountSheet.textContent = String(list.length);
    list.forEach(function (rec) {
      var b = document.createElement('button');
      b.className = 'lib-item';
      b.type = 'button';
      var url = URL.createObjectURL(rec.thumb || rec.result);
      libUrls.push(url);
      b.innerHTML =
        '<span class="li-img"><img alt="" src="' + url + '"></span>' +
        '<span class="li-tx"><b>' + rec.presetName + '</b>' +
        '<i>' + (rec.mode === 'ai' ? '✨ AI' : '🖌 로컬') + ' · ' + fmtDate(rec.createdAt) + '</i></span>';
      b.addEventListener('click', function () {
        closeSheet('sheetLib');
        openViewer(rec);
      });
      els.libGrid.appendChild(b);
    });
    openSheet('sheetLib');
    updateStorageNote();
  }

  async function updateStorageNote() {
    var list = await dbAll().catch(function () { return []; });
    var bytes = 0;
    list.forEach(function (r) { bytes += (r.result ? r.result.size : 0) + (r.orig ? r.orig.size : 0); });
    var mb = (bytes / 1048576).toFixed(1);
    var quota = '';
    if (navigator.storage && navigator.storage.estimate) {
      try {
        var est = await navigator.storage.estimate();
        var qmb = Math.round((est.quota || 0) / 1048576);
        if (qmb) quota = ' · 이 브라우저 허용량 약 ' + qmb + 'MB';
      } catch (e) {}
    }
    els.storageNote.textContent = list.length + '장 · 약 ' + mb + 'MB' + quota;
    els.btnClearLib.disabled = list.length === 0;
  }

  /* ── 결과 보기 ─────────────────────────────────────── */
  function chip(tx, cls) {
    var s = document.createElement('span');
    s.className = 'vw-chip ' + (cls || '');
    s.textContent = tx;
    return s;
  }

  function openViewer(rec) {
    viewerRec = rec;
    viewerUrls.forEach(function (u) { URL.revokeObjectURL(u); });
    viewerUrls = [];
    compareLock = false;
    els.vwOrig.hidden = false;
    els.vwTag.hidden = true;
    els.vwOrig.classList.remove('show');
    setImg(els.vwResult, rec.result);
    setImg(els.vwOrig, rec.orig);
    els.vwTitle.textContent = rec.presetName;
    els.vwSub.textContent = (rec.mode === 'ai' ? '✨ AI 정밀 변환' : '🖌 로컬 스케치') + ' · ' + fmtDate(rec.createdAt);
    els.vwChips.innerHTML = '';
    els.vwChips.appendChild(chip(rec.mode === 'ai' ? '✨ Gemini' : '🖌 로컬', rec.mode === 'ai' ? 'ai' : 'local'));
    (rec.tags || []).forEach(function (id) {
      var t = global.YWPC.tagById(id);
      if (t) els.vwChips.appendChild(chip(t.emoji + ' ' + t.label));
    });
    if (rec.note) els.vwChips.appendChild(chip('⚠️ ' + rec.note, 'warn'));
    els.vwPrompt.textContent = rec.fullPrompt || '';
    els.vwBusy.hidden = true;
    els.viewer.hidden = false;
    document.body.classList.add('lock');
  }

  function closeViewer() {
    els.viewer.hidden = true;
    document.body.classList.remove('lock');
    viewerUrls.forEach(function (u) { URL.revokeObjectURL(u); });
    viewerUrls = [];
    viewerRec = null;
  }

  function showOrig(on) {
    els.vwOrig.classList.toggle('show', on);
    els.vwTag.hidden = !on;
  }

  async function saveRec() {
    if (!viewerRec) return;
    var url = URL.createObjectURL(viewerRec.result);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'YW프롬프트_' + viewerRec.presetName.replace(/\s+/g, '') + '_' + fileStamp(new Date(viewerRec.createdAt)) + '.jpg';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
    toast('갤러리에 저장했어요');
  }

  async function shareRec() {
    if (!viewerRec) return;
    var name = 'YW프롬프트_' + fileStamp(new Date(viewerRec.createdAt)) + '.jpg';
    var file = null;
    try { file = new File([viewerRec.result], name, { type: 'image/jpeg' }); } catch (e) { file = null; }
    if (file && navigator.canShare && navigator.canShare({ files: [file] }) && navigator.share) {
      try {
        await navigator.share({
          files: [file],
          title: 'YW프롬프트카메라',
          text: viewerRec.presetName + ' · 프롬프트로 만든 그림'
        });
        return;
      } catch (e) {
        if (e && e.name === 'AbortError') return;
      }
    }
    saveRec();
    toast('공유를 지원하지 않아 갤러리에 저장했어요', 3000);
  }

  async function deleteRec() {
    if (!viewerRec) return;
    var ok = await askConfirm('이 결과를 지울까요?', '원본 사진과 프롬프트로 만든 그림이 보관함에서 함께 지워집니다.', '지우기');
    if (!ok) return;
    await dbDel(viewerRec.id);
    await refreshCount();
    closeViewer();
    toast('지웠어요');
  }

  /* 다시 변환 */
  function openAgain() {
    if (!viewerRec) return;
    var rec = viewerRec;
    selectPreset(rec.presetId, false);
    els.againPrompt.value = rec.prompt || '';
    [].forEach.call(document.querySelectorAll('#againPresets .chip'), function (b) {
      var on = b.dataset.preset === rec.presetId;
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.classList.toggle('on', on);
    });
    openSheet('sheetAgain');
    setTimeout(function () { try { els.againPrompt.focus(); } catch (e) {} }, 180);
  }

  async function regen() {
    if (!viewerRec) return;
    var rec = viewerRec;
    var preset = global.YWPC.presetById(S.preset);
    var user = (els.againPrompt.value || '').trim();
    var parts = [preset.prompt];
    if (user) parts.push(user);
    (rec.tags || []).forEach(function (id) {
      var t = global.YWPC.tagById(id);
      if (t) parts.push(t.add);
    });
    var phrase = rec.phrase || '';
    if ((rec.tags || []).indexOf('phrase') >= 0) {
      if (!phrase) phrase = (global.YWPC_PHRASES || [])[0] || '';
      parts.push('손글씨로 적을 문구: "' + phrase + '"');
    }
    var req = { preset: preset, user: user, tags: rec.tags || [], phrase: phrase, text: parts.join('\n') };
    closeSheet('sheetAgain');

    els.vwBusy.hidden = false;
    els.vwBusyText.textContent = '다시 만드는 중…';
    var srcCv = await blobToCanvas(rec.orig, 2400);
    var flags = flagsFromTags(req.tags, req.text);
    var result = null, mode = 'local', model = '', note = '';
    try {
      if (S.mode !== 'local' && global.YWPC_AI.hasKey()) {
        try {
          els.vwBusyText.textContent = 'Gemini로 변환 중…';
          var r = await global.YWPC_AI.generate({ canvas: srcCv, prompt: req.text });
          result = await dataUrlToCanvas(r.dataUrl);
          mode = 'ai'; model = r.model;
        } catch (err) {
          note = 'AI 변환을 못 해 기기 안 스케치로 만들었어요 · ' + global.YWPC_AI.friendly(err);
        }
      }
      if (!result) {
        els.vwBusyText.textContent = '기기 안에서 스케치 중…';
        await wait(20);
        result = global.YWPC_ENGINE.render(srcCv, {
          style: preset.style, flags: flags, phrase: req.phrase,
          seed: (Date.now() % 90000) + 7, maxEdge: 1500
        });
        mode = 'local';
      }
      var updated = Object.assign({}, rec, {
        presetId: preset.id,
        presetName: preset.name,
        prompt: user,
        fullPrompt: req.text,
        phrase: req.phrase,
        mode: mode,
        model: model,
        note: note,
        w: result.width,
        h: result.height,
        updatedAt: Date.now(),
        result: await canvasBlob(result, 2048, 0.92),
        thumb: await canvasBlob(result, 460, 0.82)
      });
      await dbPut(updated);
      refreshCount();
      els.vwBusy.hidden = true;
      openViewer(updated);
      toast(mode === 'ai' ? 'AI로 다시 만들었어요' : '다시 만들었어요');
    } catch (e) {
      els.vwBusy.hidden = true;
      toast('다시 만들지 못했어요: ' + ((e && e.message) || '오류'), 3000);
    }
  }

  /* ── 시트 · 확인 ───────────────────────────────────── */
  function openSheet(id) {
    var el = $(id);
    if (!el) return;
    el.hidden = false;
    requestAnimationFrame(function () { el.classList.add('open'); });
    document.body.classList.add('lock');
  }
  function closeSheet(id) {
    var el = $(id);
    if (!el) return;
    el.classList.remove('open');
    setTimeout(function () {
      el.hidden = true;
      if (!anySheetOpen()) document.body.classList.remove('lock');
    }, 220);
  }
  function anySheetOpen() {
    return [].some.call(document.querySelectorAll('.sheet'), function (s) { return !s.hidden; });
  }
  function askConfirm(title, text, okLabel) {
    els.cfTitle.textContent = title;
    els.cfText.textContent = text;
    els.cfYes.textContent = okLabel || '확인';
    els.confirmBox.hidden = false;
    return new Promise(function (res) {
      function done(v) {
        els.confirmBox.hidden = true;
        els.cfYes.removeEventListener('click', yes);
        els.cfNo.removeEventListener('click', no);
        res(v);
      }
      function yes() { done(true); }
      function no() { done(false); }
      els.cfYes.addEventListener('click', yes);
      els.cfNo.addEventListener('click', no);
    });
  }

  /* ── 이벤트 ────────────────────────────────────────── */
  function bind() {
    els.btnStart.addEventListener('click', function () {
      if (window.YWGuides) window.YWGuides.request();   // iOS: 수평계 센서 허용을 이 손길에 묻습니다
      startCamera();
    });
    els.busyCancel.addEventListener('click', function () {
      if (currentAbort) { try { currentAbort.abort(); } catch (e) {} }
    });
    els.btnShutter.addEventListener('click', function () {
      if (window.YWGuides) window.YWGuides.request();
      shoot();
    });
    els.btnGrid.addEventListener('click', function () { toggleGuide('grid'); });
    els.btnLevel.addEventListener('click', function () { toggleGuide('level'); });
    if (els.segGuides) {
      [].forEach.call(els.segGuides.querySelectorAll('button'), function (b) {
        b.addEventListener('click', function () { toggleGuide(b.dataset.guide); });
      });
    }
    els.btnSwap.addEventListener('click', swapCamera);
    els.btnGallery.addEventListener('click', function () { els.fileInput.click(); });
    els.fileInput.addEventListener('change', function (e) {
      var f = e.target.files && e.target.files[0];
      els.fileInput.value = '';
      importFile(f);
    });

    els.promptInput.addEventListener('input', function () {
      S.prompt = els.promptInput.value;
      els.btnClearPrompt.hidden = !els.promptInput.value;
      els.presetSub.textContent = global.YWPC.presetById(S.preset).sub;
    });
    els.btnClearPrompt.addEventListener('click', function () {
      els.promptInput.value = '';
      S.prompt = '';
      els.btnClearPrompt.hidden = true;
      els.promptInput.focus();
    });
    els.phraseInput.addEventListener('input', function () { S.phrase = els.phraseInput.value; });

    els.btnLib.addEventListener('click', openLib);
    els.btnSettings.addEventListener('click', function () {
      updateKeyUI();
      updateStorageNote();
      openSheet('sheetSettings');
    });
    els.btnKeyFromNote.addEventListener('click', function () {
      updateKeyUI();
      openSheet('sheetSettings');
      setTimeout(function () { try { els.keyInput.focus(); } catch (e) {} }, 200);
    });

    els.btnKeySave.addEventListener('click', function () {
      var k = (els.keyInput.value || '').trim();
      if (!k) { toast('키를 입력해 주세요'); return; }
      if (k.length < 20) { toast('키가 너무 짧아요. AI Studio의 키를 그대로 붙여 주세요'); return; }
      global.YWPC_AI.setKey(k);
      updateKeyUI();
      toast('Gemini 키를 저장했어요');
    });
    els.btnKeyClear.addEventListener('click', function () {
      global.YWPC_AI.clearKey();
      updateKeyUI();
      toast('키를 지웠어요 · 이제 로컬 스케치로 만들어요');
    });
    [].forEach.call(els.segMode.querySelectorAll('button'), function (b) {
      b.addEventListener('click', function () { setMode(b.dataset.mode); });
    });

    els.btnClearLib.addEventListener('click', async function () {
      var ok = await askConfirm('보관함을 모두 비울까요?', '이 기기에 저장된 원본과 결과물이 모두 지워집니다. 되돌릴 수 없어요.', '모두 지우기');
      if (!ok) return;
      await dbClear();
      await refreshCount();
      updateStorageNote();
      toast('보관함을 비웠어요');
    });

    els.vwClose.addEventListener('click', closeViewer);
    els.vwSave.addEventListener('click', saveRec);
    els.vwShare.addEventListener('click', shareRec);
    els.vwDelete.addEventListener('click', deleteRec);
    els.vwAgain.addEventListener('click', openAgain);
    els.btnAgainGo.addEventListener('click', regen);

    /* 원본 비교 : 누르고 있으면 원본 */
    var stage = els.vwStage;
    stage.addEventListener('pointerdown', function (e) {
      if (e.target.closest('button')) return;
      showOrig(true);
    });
    ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (ev) {
      stage.addEventListener(ev, function () {
        if (!compareLock) showOrig(false);
      });
    });
    els.vwCompareHint.addEventListener('click', function () {
      compareLock = !compareLock;
      showOrig(compareLock);
      els.vwCompareHint.textContent = compareLock ? '원본을 계속 보고 있어요 · 눌러서 돌아가기' : '화면을 누르고 있으면 원본이 보여요';
    });

    [].forEach.call(document.querySelectorAll('[data-close]'), function (b) {
      b.addEventListener('click', function () {
        var sheet = b.closest('.sheet');
        if (sheet) closeSheet(sheet.id);
      });
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        if (!els.viewer.hidden) closeViewer();
        const open = document.querySelector('.sheet.open');
        if (open) closeSheet(open.id);
      }
    });

    window.addEventListener('hashchange', takeHashKey);

    /* 상단 시트가 열려 있을 때 배경 스크롤 잠금 */
    new MutationObserver(function () {
      document.body.classList.toggle('lock', !els.viewer.hidden || anySheetOpen());
    }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  }

  async function registerSW() {
    if (!('serviceWorker' in navigator)) return;
    try {
      await navigator.serviceWorker.register('./sw.js', { scope: './' });
    } catch (e) {}
  }

  /* ── 시작 ──────────────────────────────────────────── */
  function boot() {
    cache();
    S.mode = lsGet(K_MODE) === 'local' ? 'local' : 'auto';
    S.preset = lsGet(K_PRESET) || 'sketchbook';
    if (!global.YWPC.presetById(S.preset)) S.preset = 'sketchbook';
    loadGuides();
    if (window.YWGuides) {
      guides = window.YWGuides.attach({ root: els.ywg, readout: els.ywReadout, tolerance: 1.2 });
    }
    updateGuides();
    buildPresets();
    buildTags();
    setMode(S.mode, false);
    syncTags();
    updateKeyUI();
    updateHint();
    bind();
    takeHashKey();
    refreshCount();
    registerSW();
    setTimeout(function () {
      if (!track && !document.hidden) startCamera();
    }, 420);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();

  /* ── 검증·확장용 훅 ────────────────────────────────── */
  global.YWPC_APP = {
    version: VERSION,
    state: S,
    guides: function () { return guides; },
    toggleGuide: toggleGuide,
    selectPreset: selectPreset,
    toggleTag: toggleTag,
    setMode: setMode,
    setPrompt: function (t) { els.promptInput.value = t; S.prompt = t; els.btnClearPrompt.hidden = !t; },
    compose: composeRequest,
    makeAndShow: makeAndShow,
    importDataUrl: function (url) {
      return new Promise(function (res, rej) {
        var img = new Image();
        img.onload = function () {
          var c = document.createElement('canvas');
          c.width = img.naturalWidth; c.height = img.naturalHeight;
          c.getContext('2d').drawImage(img, 0, 0);
          makeAndShow(c).then(res, rej);
        };
        img.onerror = function () { rej(new Error('bad image')); };
        img.src = url;
      });
    },
    openLib: openLib,
    openViewerById: async function (id) {
      var r = await dbGet(id);
      if (r) openViewer(r);
      return r;
    },
    records: dbAll,
    clearAll: dbClear,
    closeViewer: closeViewer,
    startCamera: startCamera,
    stopCamera: stopCamera,
    openSettings: function () { updateKeyUI(); updateStorageNote(); openSheet('sheetSettings'); },
    engine: global.YWPC_ENGINE,
    ready: function () { return dbReady || Promise.resolve(null); }
  };
})(window);
