/* ══════════════════════════════════════════════════════════════════════
   YW AI·드라이브 공통 모듈  v1.1.0
   - 제미나이(Gemini) API 로 앱 자료를 바탕으로 묻고 답하기
   - 구글 드라이브의 문서·시트를 가져와 앱에 넣기 / 앱 결과를 드라이브로 내보내기
   - 여러 앱이 같은 열쇠(localStorage['ywGeminiApiKey.v1'])와 같은 화면을 씁니다.

   쓰는 법 (앱 index.html 끝에서):
     YWAI.init({
       app: 'ledger', appName: 'YW고객관리대장',
       launcher: '#ywaiLaunch',                     // 이미 있는 버튼(선택)
       quick: [{label:'현황 요약', prompt:'…'}],     // 앱별 빠른 실행 2~3개
       system: '…',                                 // AI 역할 설명(선택)
       context: function(){ return '앱 자료 요약'; },
       apply: function(text, meta){ … },            // 결과를 앱에 넣기(선택)
       exportName: function(){ return '고객관리대장 2026-12-05'; },
       exportFormats: ['doc','txt','csv']
     });

   공개 API : YWAI.open(tab), YWAI.ask(prompt), YWAI.hasKey(), YWAI.setKey(k),
              YWAI.drive.list(), YWAI.drive.get(id), YWAI.drive.save(...)
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var VERSION = '1.1.0';
  var K_KEY = 'ywGeminiApiKey.v1';
  var K_DRIVE = 'ywAiDrive.v1';
  var CLIENT_ID = '91800638138-023926bb7buaaqi853kdire6j29plj8o.apps.googleusercontent.com';
  /* 2026-12: 신규·무료 계정에서 gemini-2.5-flash 가 404(no longer available) → 아래 두 모델을 씁니다. */
  var MODELS = ['gemini-3.5-flash-lite', 'gemini-flash-latest'];
  var API_BASE = 'https://generativelanguage.googleapis.com/v1beta/models/';
  var SCOPE = 'https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/drive.file';
  var FOLDER_NAME = 'YW 공유함 (제미나이 연동)';
  var MAX_CTX = 9000;
  var MAX_DOC = 26000;

  var C = {};                 // 앱이 준 설정
  var built = false;
  var busy = false;
  var last = null;            // 마지막 결과 {text, meta}
  var lastAnswer = '';
  var driveListCache = [];
  var driveParent = '';       // '' = 전체
  var driveTrail = [];        // [{id,name}]
  var driveDoc = null;        // {file, text}

  /* ── 작은 도구들 ───────────────────────────────────────── */
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function el(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); return true; } catch (e) { return false; } }
  function lsDel(k) { try { localStorage.removeItem(k); } catch (e) {} }
  function pad2(n) { n = Number(n) || 0; return (n < 10 ? '0' : '') + n; }
  function ymd(d) { d = d || new Date(); return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
  function nowHM() { var d = new Date(); return pad2(d.getHours()) + ':' + pad2(d.getMinutes()); }
  function trim(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n) + '…' : s; }

  var toastTimer = null;
  function toast(msg) {
    var root = document.getElementById('ywaiRoot');
    var inSheet = root && !root.hidden ? document.getElementById('ywaiSnack') : null;
    if (inSheet) {
      inSheet.textContent = msg;
      inSheet.classList.add('show');
      if (toastTimer) clearTimeout(toastTimer);
      toastTimer = setTimeout(function () { inSheet.classList.remove('show'); }, 3200);
      return;
    }
    var t = $('.ywai-toast');
    if (!t) { t = el('div', 'ywai-toast'); document.body.appendChild(t); }
    t.textContent = msg;
    t.classList.add('show');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove('show'); }, 3200);
  }

  /* ── API 열쇠 ─────────────────────────────────────────── */
  function apiKey() { return String(lsGet(K_KEY) || '').trim(); }
  function hasKey() { return !!apiKey(); }
  function setKey(k) {
    k = String(k || '').trim();
    if (k) lsSet(K_KEY, k); else lsDel(K_KEY);
    syncKeyUI();
    return k;
  }
  function maskKey(k) {
    if (!k) return '';
    if (k.length < 14) return k.slice(0, 3) + '••••';
    return k.slice(0, 6) + '••••••' + k.slice(-4);
  }

  /* ── 주소 해시로 열쇠 받기 : #gemini=… (받은 뒤 주소창에서 지움) ── */
  function takeHashKey() {
    var h = String(location.hash || '');
    if (!h || h.indexOf('gemini=') < 0) return false;
    var m = /(?:^#|&)gemini=([^&]*)/.exec(h);
    if (!m) return false;
    var raw = m[1] || '';
    var key = '';
    try { key = decodeURIComponent(raw); } catch (e) { key = raw; }
    if (key) setKey(key);
    var rest = h.replace(/([#&])gemini=[^&]*/, '');
    if (rest === '#' || rest === '&' || rest === '#&') rest = '';
    if (rest && rest.charAt(0) !== '#') rest = '#' + rest.replace(/^&/, '');
    try {
      history.replaceState(null, '', location.pathname + location.search + rest);
    } catch (e) {
      try { location.hash = rest; } catch (e2) {}
    }
    if (key) toast('제미나이 API 열쇠를 이 기기에 저장했습니다.');
    return !!key;
  }

  /* ── 제미나이 호출 ────────────────────────────────────── */
  function parseGeminiError(status, body) {
    var msg = '';
    try {
      var j = JSON.parse(body);
      msg = (j && j.error && (j.error.message || j.error.status)) || '';
    } catch (e) { msg = String(body || '').slice(0, 160); }
    if (status === 400 && /API_KEY_INVALID|API key not valid/i.test(msg)) return 'API 열쇠가 올바르지 않습니다. ⚙️ 설정에서 다시 확인해 주세요.';
    if (status === 403) return '이 열쇠로는 호출할 수 없습니다(권한·지역 제한). Google AI Studio 에서 열쇠와 사용 설정을 확인해 주세요.';
    if (status === 429) return '무료 호출 한도를 넘었습니다. 잠시 뒤 다시 해 보세요.';
    if (status === 404) return '모델을 찾지 못했습니다(404). 모델 이름이 바뀌었을 수 있습니다.';
    if (status >= 500) return '제미나이 서버가 잠시 응답하지 않습니다(‘' + status + '’). 잠시 뒤 다시 해 보세요.';
    return '제미나이 호출에 실패했습니다(' + status + '). ' + msg;
  }
  function extractText(data) {
    var out = [];
    var cands = (data && data.candidates) || [];
    for (var i = 0; i < cands.length; i++) {
      var parts = (cands[i].content && cands[i].content.parts) || [];
      for (var j = 0; j < parts.length; j++) {
        if (typeof parts[j].text === 'string') out.push(parts[j].text);
      }
    }
    return out.join('').trim();
  }

  function callModel(model, prompt, system) {
    var body = {
      contents: [{ role: 'user', parts: [{ text: prompt }] }],
      generationConfig: { temperature: 0.4, maxOutputTokens: 2600 }
    };
    if (system) body.systemInstruction = { role: 'system', parts: [{ text: system }] };
    return fetch(API_BASE + model + ':generateContent?key=' + encodeURIComponent(apiKey()), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (r) {
      return r.text().then(function (txt) { return { ok: r.ok, status: r.status, txt: txt }; });
    }).then(function (res) {
      if (res.ok) {
        var data = null;
        try { data = JSON.parse(res.txt); } catch (e) {}
        var text = extractText(data);
        if (!text) {
          var reason = data && data.candidates && data.candidates[0] && data.candidates[0].finishReason;
          throw mkErr(reason === 'SAFETY'
            ? '제미나이가 이 내용은 답하지 않았습니다(안전 필터). 질문을 조금 바꿔 보세요.'
            : '제미나이가 빈 답을 보냈습니다. 다시 시도해 주세요.', 0);
        }
        return { text: text, model: model };
      }
      var e = mkErr(parseGeminiError(res.status, res.txt), res.status);
      throw e;
    });
  }
  function mkErr(msg, status) { var e = new Error(msg); e.status = status; return e; }

  function ask(prompt, system) {
    if (!apiKey()) return Promise.reject(mkErr('NO_KEY', 0));
    var sys = system != null ? system : (C.system || '');
    function attempt(idx) {
      return callModel(MODELS[idx], prompt, sys).catch(function (err) {
        var s = Number(err.status) || 0;
        var retry = (s === 404 || s === 0 && /모델/.test(err.message)) && idx < MODELS.length - 1;
        if (retry) return attempt(idx + 1);
        throw err;
      });
    }
    return attempt(0);
  }

  /* ── 구글 드라이브 ────────────────────────────────────── */
  var Token = { value: '', exp: 0, waiting: null };
  var gisLoading = null;

  function loadGis() {
    if (global.google && google.accounts && google.accounts.oauth2) return Promise.resolve();
    if (gisLoading) return gisLoading;
    gisLoading = new Promise(function (resolve, reject) {
      if (!navigator.onLine) { gisLoading = null; reject(mkErr('인터넷이 연결되어 있지 않습니다.')); return; }
      var s = document.createElement('script');
      s.src = 'https://accounts.google.com/gsi/client';
      s.async = true; s.defer = true;
      s.onload = function () {
        if (global.google && google.accounts && google.accounts.oauth2) resolve();
        else { gisLoading = null; reject(mkErr('구글 로그인 도구를 불러오지 못했습니다.')); }
      };
      s.onerror = function () { gisLoading = null; reject(mkErr('구글 로그인 도구를 불러오지 못했습니다(인터넷 확인).')); };
      document.head.appendChild(s);
    });
    return gisLoading;
  }

  function driveConf() { try { return JSON.parse(lsGet(K_DRIVE) || '{}') || {}; } catch (e) { return {}; } }
  function driveSet(patch) {
    var c = driveConf();
    for (var k in patch) if (Object.prototype.hasOwnProperty.call(patch, k)) c[k] = patch[k];
    lsSet(K_DRIVE, JSON.stringify(c));
  }
  function driveConnected() { return !!driveConf().on; }

  function getToken(interactive) {
    if (Token.value && Date.now() < Token.exp) return Promise.resolve(Token.value);
    if (Token.waiting) return Token.waiting;
    Token.waiting = loadGis().then(function () {
      return new Promise(function (resolve, reject) {
        var done = false;
        function finish(err, tk) {
          if (done) return;
          done = true;
          if (tk) resolve(tk); else reject(err || mkErr('구글 연결이 취소되었습니다.'));
        }
        try {
          var client = google.accounts.oauth2.initTokenClient({
            client_id: CLIENT_ID,
            scope: SCOPE,
            callback: function (resp) {
              if (resp && resp.access_token) {
                Token.value = resp.access_token;
                Token.exp = Date.now() + (Number(resp.expires_in) || 3600) * 1000 - 90000;
                driveSet({ on: true, at: Date.now() });
                paintDriveState();
                finish(null, resp.access_token);
              } else {
                finish(mkErr('구글 연결이 취소되었습니다.'));
              }
            },
            error_callback: function (err) {
              var t = err && err.type ? err.type : '';
              finish(mkErr(t === 'popup_closed' ? '구글 로그인 창이 닫혔습니다.' :
                (t === 'popup_failed_to_open' ? '팝업이 막혔습니다. 브라우저의 팝업 허용을 확인해 주세요.' :
                  '구글 연결에 실패했습니다(' + (t || 'error') + ').')));
            }
          });
          client.requestAccessToken({ prompt: interactive ? 'consent' : '' });
        } catch (e) { finish(e); }
      });
    }).then(function (tk) { Token.waiting = null; return tk; }, function (e) { Token.waiting = null; throw e; });
    return Token.waiting;
  }

  function driveFetch(url, opts, retried) {
    opts = opts || {};
    return getToken(false).catch(function () { return getToken(true); }).then(function (tk) {
      opts.headers = opts.headers || {};
      opts.headers.Authorization = 'Bearer ' + tk;
      return fetch(url, opts);
    }).then(function (r) {
      if (r.status === 401 && !retried) {
        Token.value = ''; Token.exp = 0;
        return driveFetch(url, opts, true);
      }
      if (!r.ok) {
        return r.text().then(function (t) {
          var m = '';
          try { m = JSON.parse(t).error.message || ''; } catch (e) {}
          if (r.status === 403 && /insufficient|scope/i.test(m)) throw mkErr('드라이브 읽기 권한이 없습니다. ⚙️ 설정에서 드라이브를 다시 연결해 주세요.');
          if (r.status === 401) throw mkErr('구글 연결이 만료되었습니다. ⚙️ 설정에서 다시 연결해 주세요.');
          throw mkErr('드라이브 요청 실패(' + r.status + ')' + (m ? ': ' + m : ''));
        });
      }
      return r;
    });
  }

  var TYPE_LABEL = {
    'application/vnd.google-apps.document': { ic: '📄', t: 'Google 문서' },
    'application/vnd.google-apps.spreadsheet': { ic: '📊', t: 'Google 시트' },
    'application/vnd.google-apps.folder': { ic: '📁', t: '폴더' },
    'text/plain': { ic: '📝', t: '텍스트' },
    'text/markdown': { ic: '📝', t: '마크다운' },
    'text/csv': { ic: '📈', t: 'CSV' },
    'application/json': { ic: '🧾', t: 'JSON' },
    'text/tab-separated-values': { ic: '📈', t: 'TSV' }
  };
  var SUPPORTED = "mimeType='application/vnd.google-apps.document' or mimeType='application/vnd.google-apps.spreadsheet' or mimeType='application/vnd.google-apps.folder' or mimeType='text/plain' or mimeType='text/markdown' or mimeType='text/csv' or mimeType='application/json'";

  function driveList(q) {
    var query = 'trashed=false and (' + SUPPORTED + ')';
    if (driveParent) query += " and '" + driveParent + "' in parents";
    if (q) query += " and name contains '" + String(q).replace(/'/g, "\\'") + "'";
    var url = 'https://www.googleapis.com/drive/v3/files?pageSize=50&orderBy=folder,name_natural,modifiedTime desc' +
      '&fields=' + encodeURIComponent('files(id,name,mimeType,modifiedTime,size,webViewLink,parents)') +
      '&q=' + encodeURIComponent(query);
    return driveFetch(url).then(function (r) { return r.json(); }).then(function (j) {
      driveListCache = (j.files || []);
      return driveListCache;
    });
  }

  function driveGet(file) {
    var id = file.id, mime = file.mimeType;
    var url;
    if (mime === 'application/vnd.google-apps.document') url = 'https://www.googleapis.com/drive/v3/files/' + id + '/export?mimeType=text/plain';
    else if (mime === 'application/vnd.google-apps.spreadsheet') url = 'https://www.googleapis.com/drive/v3/files/' + id + '/export?mimeType=text/csv';
    else url = 'https://www.googleapis.com/drive/v3/files/' + id + '?alt=media';
    return driveFetch(url).then(function (r) { return r.text(); }).then(function (t) {
      var text = String(t || '');
      driveDoc = { file: file, text: text.length > MAX_DOC ? text.slice(0, MAX_DOC) + '\n\n…(뒤는 잘랐습니다)' : text };
      return driveDoc;
    });
  }

  function ensureFolder() {
    var q = "name='" + FOLDER_NAME + "' and mimeType='application/vnd.google-apps.folder' and trashed=false";
    var url = 'https://www.googleapis.com/drive/v3/files?fields=' + encodeURIComponent('files(id,name)') + '&q=' + encodeURIComponent(q);
    return driveFetch(url).then(function (r) { return r.json(); }).then(function (j) {
      var f = (j.files || [])[0];
      if (f) return f.id;
      return driveFetch('https://www.googleapis.com/drive/v3/files?fields=' + encodeURIComponent('id,name'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: FOLDER_NAME, mimeType: 'application/vnd.google-apps.folder' })
      }).then(function (r2) { return r2.json(); }).then(function (j2) { return j2.id; });
    });
  }

  function driveSave(opt) {
    opt = opt || {};
    var name = String(opt.name || '').trim() || (C.appName || 'YW 자료') + ' ' + ymd();
    var fmt = opt.format || 'doc';
    var content = String(opt.text || '');
    var meta = { name: name };
    var mime = 'text/plain';
    if (fmt === 'doc') { meta.mimeType = 'application/vnd.google-apps.document'; mime = 'text/plain'; }
    else if (fmt === 'csv') { meta.mimeType = 'text/csv'; mime = 'text/csv'; name += /\.csv$/i.test(name) ? '' : '.csv'; }
    else if (fmt === 'md') { meta.mimeType = 'text/markdown'; mime = 'text/markdown'; name += /\.md$/i.test(name) ? '' : '.md'; }
    else { meta.mimeType = 'text/plain'; mime = 'text/plain'; name += /\.txt$/i.test(name) ? '' : '.txt'; }
    meta.name = name;
    return ensureFolder().then(function (folderId) {
      meta.parents = [folderId];
      var boundary = 'ywai' + Date.now().toString(36);
      var body = '--' + boundary + '\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n' +
        JSON.stringify(meta) + '\r\n--' + boundary + '\r\nContent-Type: ' + mime + '; charset=UTF-8\r\n\r\n' +
        content + '\r\n--' + boundary + '--';
      return driveFetch('https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=' +
        encodeURIComponent('id,name,mimeType,webViewLink'), {
        method: 'POST',
        headers: { 'Content-Type': 'multipart/related; boundary=' + boundary },
        body: body
      }).then(function (r) { return r.json(); });
    });
  }

  /* ══════════════════ 화면 ══════════════════ */
  function build() {
    if (built) return;
    built = true;
    var root = el('div');
    root.id = 'ywaiRoot';
    root.hidden = true;
    root.innerHTML =
      '<div class="ywai-bg" data-ywai-close="1"></div>' +
      '<div class="ywai-sheet" role="dialog" aria-modal="true" aria-labelledby="ywaiH2">' +
        '<div class="ywai-head">' +
          '<span class="ywai-logo" aria-hidden="true">✨</span>' +
          '<div style="min-width:0"><h2 id="ywaiH2">제미나이 · 드라이브</h2>' +
            '<p id="ywaiAppName">' + esc(C.appName || 'YW 앱') + '</p></div>' +
          '<button type="button" class="ywai-x" data-ywai-close="1" aria-label="닫기">✕</button>' +
        '</div>' +
        '<div class="ywai-tabs" role="tablist">' +
          '<button type="button" class="ywai-tab" role="tab" data-ywai-tab="ai" aria-selected="true">✨ 제미나이</button>' +
          '<button type="button" class="ywai-tab" role="tab" data-ywai-tab="drive" aria-selected="false">📁 드라이브</button>' +
          '<button type="button" class="ywai-tab" role="tab" data-ywai-tab="out" aria-selected="false">📤 내보내기</button>' +
          '<button type="button" class="ywai-tab" role="tab" data-ywai-tab="set" aria-selected="false">⚙️ 설정</button>' +
        '</div>' +
        '<div class="ywai-body">' +
          /* ── AI ── */
          '<div class="ywai-pane" data-ywai-pane="ai">' +
            '<span class="ywai-label">빠른 실행</span>' +
            '<div class="ywai-quick" id="ywaiQuick"></div>' +
            '<label class="ywai-label" for="ywaiPrompt">제미나이에게 물어보기</label>' +
            '<textarea id="ywaiPrompt" placeholder="예) 이번 달 고객 현황에서 챙길 일을 정리해 줘"></textarea>' +
            '<div class="ywai-row">' +
              '<label class="ywai-check"><input type="checkbox" id="ywaiUseCtx" checked> 앱 자료 함께 보내기</label>' +
              '<button type="button" class="ywai-go" id="ywaiSend">제미나이에게 묻기</button>' +
            '</div>' +
            '<div class="ywai-status" id="ywaiStatus" hidden></div>' +
            '<div class="ywai-out" id="ywaiOut" hidden>' +
              '<div class="ywai-outhead"><span id="ywaiOutMeta">답변</span></div>' +
              '<pre class="ywai-pre" id="ywaiOutText"></pre>' +
              '<div class="ywai-actions">' +
                '<button type="button" class="ywai-btn2 primary" id="ywaiApply">' + esc(C.applyLabel || '앱에 넣기') + '</button>' +
                '<button type="button" class="ywai-btn2" id="ywaiCopy">📋 복사</button>' +
                '<button type="button" class="ywai-btn2 ghost" id="ywaiAskMore">이어서 묻기</button>' +
              '</div>' +
            '</div>' +
          '</div>' +
          /* ── 드라이브 가져오기 ── */
          '<div class="ywai-pane" data-ywai-pane="drive" hidden>' +
            '<span class="ywai-label">내 드라이브의 문서·시트에서 가져오기</span>' +
            '<div class="ywai-row" style="margin-top:0">' +
              '<input type="text" id="ywaiDriveQ" placeholder="문서 이름으로 찾기" style="flex:1;min-width:160px">' +
              '<button type="button" class="ywai-btn2 primary" id="ywaiDriveSearch">찾기</button>' +
            '</div>' +
            '<div class="ywai-crumb" id="ywaiCrumb"></div>' +
            '<div class="ywai-list" id="ywaiDriveList"></div>' +
            '<div class="ywai-out" id="ywaiDocOut" hidden>' +
              '<div class="ywai-outhead"><span id="ywaiDocName">문서</span></div>' +
              '<pre class="ywai-pre" id="ywaiDocText"></pre>' +
              '<div class="ywai-actions">' +
                '<button type="button" class="ywai-btn2 primary" id="ywaiDocApply">' + esc(C.applyLabel || '앱에 넣기') + '</button>' +
                '<button type="button" class="ywai-btn2" id="ywaiDocAsk">제미나이에게 묻기</button>' +
                '<button type="button" class="ywai-btn2 ghost" id="ywaiDocCopy">📋 복사</button>' +
                '<button type="button" class="ywai-btn2 ghost" id="ywaiDocExport">📤 다시 내보내기</button>' +
              '</div>' +
            '</div>' +
          '</div>' +
          /* ── 내보내기 ── */
          '<div class="ywai-pane" data-ywai-pane="out" hidden>' +
            '<span class="ywai-label">이 앱의 자료를 드라이브에 저장</span>' +
            '<input type="text" id="ywaiOutName" placeholder="파일 이름">' +
            '<div class="ywai-row">' +
              '<select id="ywaiOutFmt" aria-label="저장 형식" style="flex:1;min-width:150px">' +
                '<option value="doc">Google 문서</option>' +
                '<option value="txt">텍스트(.txt)</option>' +
                '<option value="csv">CSV(.csv)</option>' +
                '<option value="md">마크다운(.md)</option>' +
              '</select>' +
              '<button type="button" class="ywai-btn2 ghost" id="ywaiOutFromAnswer">최근 답변 넣기</button>' +
            '</div>' +
            '<label class="ywai-label" for="ywaiOutText">보낼 내용</label>' +
            '<textarea id="ywaiOutText" style="min-height:150px"></textarea>' +
            '<div class="ywai-status" id="ywaiOutStatus" hidden></div>' +
            '<div class="ywai-row"><button type="button" class="ywai-go" id="ywaiOutSave">드라이브에 저장</button></div>' +
            '<p class="ywai-hint" id="ywaiOutHint">‘' + esc(FOLDER_NAME) + '’ 폴더에 저장되어 제미나이·다른 기기에서 바로 열 수 있습니다.</p>' +
          '</div>' +
          /* ── 설정 ── */
          '<div class="ywai-pane" data-ywai-pane="set" hidden>' +
            '<div class="ywai-card">' +
              '<h3>제미나이 API 열쇠</h3>' +
              '<p>Google AI Studio 에서 무료로 받은 열쇠를 넣으면 이 브라우저에만 저장되고, 같은 주소의 YW 앱들이 함께 씁니다.</p>' +
              '<div class="ywai-row"><span class="st" id="ywaiKeyState">확인 중</span>' +
                '<button type="button" class="ywai-btn2 ghost" id="ywaiKeyTest">연결 시험</button>' +
                '<button type="button" class="ywai-btn2 ghost" id="ywaiKeyDel">지우기</button></div>' +
              '<div class="ywai-row"><input type="password" id="ywaiKeyInput" placeholder="AIza… 열쇠 붙여넣기" autocomplete="off" spellcheck="false" style="flex:1;min-width:170px">' +
                '<button type="button" class="ywai-btn2 primary" id="ywaiKeySave">저장</button></div>' +
              '<p class="ywai-hint" id="ywaiKeyHint">저장 위치: 이 기기의 <code>localStorage</code> · 서버로 보내지 않습니다.<br>' +
                '주소 끝에 <code>#gemini=열쇠</code> 를 붙여 열면 자동으로 저장되고 주소에서는 지워집니다.</p>' +
            '</div>' +
            '<div class="ywai-card">' +
              '<h3>구글 드라이브</h3>' +
              '<p>문서·시트를 읽고(읽기 전용), 이 앱이 만든 파일만 저장합니다.</p>' +
              '<div class="ywai-row"><span class="st" id="ywaiDriveState">미연결</span>' +
                '<button type="button" class="ywai-btn2 primary" id="ywaiDriveConnect">연결하기</button>' +
                '<button type="button" class="ywai-btn2 ghost" id="ywaiDriveOff">연결 해제</button></div>' +
              '<p class="ywai-hint">처음 한 번 구글 로그인 창에서 허용하면 됩니다. 저장 폴더: <code>' + esc(FOLDER_NAME) + '</code></p>' +
            '</div>' +
            '<div class="ywai-card">' +
              '<h3>쓰는 모델</h3>' +
              '<p id="ywaiModelInfo">' + esc(MODELS.join(' → ')) + '</p>' +
              '<p class="ywai-hint">앞 모델이 없거나 막히면 다음 모델로 자동으로 다시 시도합니다.</p>' +
            '</div>' +
            '<div class="ywai-card">' +
              '<h3>이 앱 자료에 대해</h3>' +
              '<p id="ywaiCtxInfo">—</p>' +
            '</div>' +
          '</div>' +
        '</div>' +
        '<div class="ywai-snack" id="ywaiSnack" role="status" aria-live="polite"></div>' +
      '</div>';
    document.body.appendChild(root);

    bindUI(root);
    paintQuick();
    syncKeyUI();
    paintDriveState();
  }

  function bindUI(root) {
    root.addEventListener('click', function (e) {
      var t = e.target;
      var close = t.closest ? t.closest('[data-ywai-close]') : null;
      if (close) { closeModal(); return; }
      var tab = t.closest ? t.closest('[data-ywai-tab]') : null;
      if (tab) { showTab(tab.getAttribute('data-ywai-tab')); return; }
      var q = t.closest ? t.closest('[data-ywai-quick]') : null;
      if (q) { runQuick(Number(q.getAttribute('data-ywai-quick'))); return; }
      var item = t.closest ? t.closest('[data-ywai-file]') : null;
      if (item) { openDriveFile(Number(item.getAttribute('data-ywai-file'))); return; }
      var up = t.closest ? t.closest('[data-ywai-up]') : null;
      if (up) { goParent(); return; }
    });

    $('#ywaiSend', root).addEventListener('click', function () { send(); });
    $('#ywaiPrompt', root).addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); send(); }
    });
    $('#ywaiCopy', root).addEventListener('click', function () { copy(last ? last.text : ''); });
    $('#ywaiApply', root).addEventListener('click', function () { applyLast(); });
    $('#ywaiAskMore', root).addEventListener('click', function () {
      var ta = $('#ywaiPrompt', root);
      if (last) ta.value = '앞의 답변에 이어서 ';
      ta.focus();
      ta.setSelectionRange(ta.value.length, ta.value.length);
    });

    $('#ywaiDriveSearch', root).addEventListener('click', function () { loadDrive($('#ywaiDriveQ', root).value.trim()); });
    $('#ywaiDriveQ', root).addEventListener('keydown', function (e) { if (e.key === 'Enter') loadDrive(this.value.trim()); });
    $('#ywaiDocApply', root).addEventListener('click', function () {
      if (!driveDoc) return;
      doApply(driveDoc.text, { source: 'drive', name: driveDoc.file.name, file: driveDoc.file });
    });
    $('#ywaiDocCopy', root).addEventListener('click', function () { if (driveDoc) copy(driveDoc.text); });
    $('#ywaiDocAsk', root).addEventListener('click', function () {
      if (!driveDoc) return;
      showTab('ai');
      var ta = $('#ywaiPrompt', root);
      ta.value = '아래 문서 내용을 바탕으로 ' + (C.appName || '이 앱') + ' 자료로 정리해 줘.\n\n[문서: ' + driveDoc.file.name + ']\n' + trim(driveDoc.text, 6000);
      ta.focus();
    });
    $('#ywaiDocExport', root).addEventListener('click', function () {
      if (!driveDoc) return;
      $('#ywaiOutText', root).value = driveDoc.text;
      $('#ywaiOutName', root).value = (driveDoc.file.name || '드라이브 문서') + ' (사본)';
      showTab('out');
    });

    $('#ywaiOutSave', root).addEventListener('click', saveToDrive);
    $('#ywaiOutFmt', root).addEventListener('change', function () {
      if (typeof C.exportTextFor === 'function') {
        try { $('#ywaiOutText', root).value = C.exportTextFor(this.value) || ''; } catch (e) {}
      }
    });
    $('#ywaiOutFromAnswer', root).addEventListener('click', function () {
      if (!lastAnswer) { toast('아직 제미나이 답변이 없습니다.'); return; }
      $('#ywaiOutText', root).value = lastAnswer;
    });

    $('#ywaiKeySave', root).addEventListener('click', function () {
      var v = $('#ywaiKeyInput', root).value.trim();
      if (!v) { toast('열쇠를 붙여넣어 주세요.'); return; }
      setKey(v);
      $('#ywaiKeyInput', root).value = '';
      setStatus('ok', '열쇠를 저장했습니다. ‘연결 시험’으로 확인해 보세요.');
      toast('API 열쇠를 저장했습니다.');
    });
    $('#ywaiKeyDel', root).addEventListener('click', function () {
      setKey('');
      setStatus('', '열쇠를 지웠습니다.');
      toast('API 열쇠를 지웠습니다.');
    });
    $('#ywaiKeyTest', root).addEventListener('click', testKey);
    $('#ywaiKeyInput', root).addEventListener('keydown', function (e) { if (e.key === 'Enter') $('#ywaiKeySave', root).click(); });
    $('#ywaiDriveConnect', root).addEventListener('click', function () {
      getToken(true).then(function () {
        setDriveStatus('ok', '연결됨');
        toast('구글 드라이브에 연결했습니다.');
        loadDrive('');
      }).catch(function (e) {
        setDriveStatus('warn', '연결 실패');
        setStatus('err', driveErrText(e));
      });
    });
    $('#ywaiDriveOff', root).addEventListener('click', function () {
      Token.value = ''; Token.exp = 0;
      driveSet({ on: false });
      paintDriveState();
      toast('드라이브 연결을 해제했습니다. (다음에 다시 허용할 수 있습니다.)');
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !$('#ywaiRoot').hidden) closeModal();
    });
  }

  function paintQuick() {
    var box = $('#ywaiQuick');
    if (!box) return;
    var qs = C.quick || [];
    box.innerHTML = qs.map(function (q, i) {
      return '<button type="button" class="ywai-q" data-ywai-quick="' + i + '">' +
        '<span class="e" aria-hidden="true">' + esc(q.icon || '✨') + '</span><span>' + esc(q.label) + '</span></button>';
    }).join('');
    if (!qs.length) box.hidden = true;
  }

  function showTab(name) {
    $$('#ywaiRoot .ywai-tab').forEach(function (b) {
      b.setAttribute('aria-selected', b.getAttribute('data-ywai-tab') === name ? 'true' : 'false');
    });
    $$('#ywaiRoot .ywai-pane').forEach(function (p) {
      var on = p.getAttribute('data-ywai-pane') === name;
      if (on) p.removeAttribute('hidden'); else p.setAttribute('hidden', '');
    });
    if (name === 'drive') {
      if (!driveConnected()) {
        setDriveStatus('warn', '미연결');
        $('#ywaiDriveList').innerHTML = '<div class="ywai-empty">구글 드라이브를 먼저 연결해 주세요.<br>' +
          '<button type="button" class="ywai-btn2 primary" id="ywaiDriveGo" style="margin-top:10px">구글 드라이브 연결</button></div>';
        var go = $('#ywaiDriveGo');
        if (go) go.addEventListener('click', function () { $('#ywaiDriveConnect').click(); });
      } else if (!driveListCache.length) {
        loadDrive('');
      }
    }
    if (name === 'out') prepareExport();
    if (name === 'set') paintCtxInfo();
  }

  function open(tab) {
    build();
    var root = $('#ywaiRoot');
    root.hidden = false;
    document.documentElement.style.overflow = 'hidden';
    showTab(tab || 'ai');
    syncKeyUI();
    if (!hasKey()) {
      setStatus('', '아직 제미나이 API 열쇠가 없습니다. ⚙️ 설정에서 열쇠를 넣거나 ‘주소#gemini=열쇠’로 한 번 열어 주세요.');
    }
  }
  function closeModal() {
    var root = $('#ywaiRoot');
    if (!root) return;
    root.hidden = true;
    document.documentElement.style.overflow = '';
  }

  function setStatus(kind, msg) {
    var s = $('#ywaiStatus');
    if (!s) return;
    if (!msg) { s.hidden = true; return; }
    s.hidden = false;
    s.className = 'ywai-status' + (kind ? ' ' + kind : '');
    s.innerHTML = esc(msg).replace(/\n/g, '<br>');
  }
  function driveErrText(e) {
    var m = (e && e.message) || '구글 드라이브 연결에 실패했습니다.';
    if (/invalid_scope|access_denied|immediate_failed|not granted|scope/i.test(m)) {
      m += '\n구글 클라우드의 OAuth 동의 화면에 “드라이브 읽기(drive.readonly)” 범위가 등록되어 있어야 합니다. 계속 안 되면 이 화면을 캡처해 알려 주세요.';
    }
    return m;
  }
  function setOutStatus(kind, msg) {
    var s = $('#ywaiOutStatus');
    if (!s) return;
    if (!msg) { s.hidden = true; return; }
    s.hidden = false;
    s.className = 'ywai-status' + (kind ? ' ' + kind : '');
    s.textContent = msg;
  }
  function setDriveStatus(kind, msg) {
    var s = $('#ywaiDriveState');
    if (!s) return;
    s.className = 'st' + (kind ? ' ' + kind : '');
    s.textContent = msg;
  }

  function appContext() {
    try {
      var v = C.context ? C.context() : '';
      return trim(String(v || ''), MAX_CTX);
    } catch (e) { return ''; }
  }

  function buildPrompt(question, useCtx) {
    var parts = [];
    if (useCtx) {
      var ctx = appContext();
      if (ctx) parts.push('【' + (C.appName || '앱') + ' 자료】\n' + ctx);
    }
    parts.push('【요청】\n' + question);
    return parts.join('\n\n');
  }

  function runQuick(i) {
    var q = (C.quick || [])[i];
    if (!q) return;
    var ta = $('#ywaiPrompt');
    ta.value = typeof q.prompt === 'function' ? q.prompt() : String(q.prompt || '');
    ta.focus();
    if (q.fill) { ta.setSelectionRange(ta.value.length, ta.value.length); return; }
    send();
  }

  function send() {
    if (busy) return;
    var q = $('#ywaiPrompt').value.trim();
    if (!q) { setStatus('', '질문을 적어 주세요. 위의 빠른 실행을 눌러도 됩니다.'); return; }
    if (!hasKey()) {
      setStatus('err', 'API 열쇠가 없습니다. ⚙️ 설정에서 열쇠를 넣어 주세요.');
      showTab('set');
      return;
    }
    busy = true;
    var btn = $('#ywaiSend');
    btn.disabled = true;
    btn.textContent = '제미나이가 생각하는 중…';
    setStatus('', '제미나이에게 묻는 중입니다…');
    $('#ywaiOut').hidden = true;
    var started = Date.now();
    ask(buildPrompt(q, $('#ywaiUseCtx').checked)).then(function (res) {
      last = { text: res.text, meta: res.model };
      lastAnswer = res.text;
      setStatus('ok', '답변을 받았습니다 (' + res.model + ' · ' + ((Date.now() - started) / 1000).toFixed(1) + '초)');
      $('#ywaiOutMeta').textContent = res.model + ' · ' + res.text.length.toLocaleString() + '자';
      $('#ywaiOutText').textContent = res.text;
      $('#ywaiOut').hidden = false;
      try { $('#ywaiOut').scrollIntoView({ block: 'nearest', behavior: 'smooth' }); } catch (e) {}
    }).catch(function (e) {
      if (e && e.message === 'NO_KEY') { setStatus('err', 'API 열쇠가 없습니다.'); showTab('set'); return; }
      setStatus('err', (e && e.message) || '제미나이 호출에 실패했습니다.');
    }).then(function () {
      busy = false;
      btn.disabled = false;
      btn.textContent = '제미나이에게 묻기';
    });
  }

  function copy(text) {
    if (!text) { toast('복사할 내용이 없습니다.'); return; }
    function fallback() {
      var ta = el('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      document.body.removeChild(ta);
      toast(ok ? '복사했습니다.' : '복사하지 못했습니다. 길게 눌러 선택해 주세요.');
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { toast('복사했습니다.'); }, fallback);
    } else fallback();
  }

  function doApply(text, meta) {
    if (!text) return;
    if (typeof C.apply !== 'function') {
      copy(text);
      toast('이 앱에는 넣을 곳이 없어 복사했습니다.');
      return;
    }
    var r;
    try { r = C.apply(text, meta || { source: 'ai' }); } catch (e) { r = { ok: false, msg: (e && e.message) || '앱에 넣지 못했습니다.' }; }
    if (r === false) return;
    if (typeof r === 'string') { toast(r); return; }
    if (r && typeof r === 'object') {
      toast(r.msg || (r.ok ? '앱에 넣었습니다.' : '앱에 넣지 못했습니다.'));
      if (r.ok) closeModal();
    } else {
      toast('앱에 넣었습니다.');
      closeModal();
    }
  }
  function applyLast() { if (last) doApply(last.text, { source: 'ai' }); }

  /* ── 드라이브 화면 ─────────────────────────────────────── */
  function loadDrive(q) {
    var box = $('#ywaiDriveList');
    box.innerHTML = '<div class="ywai-empty">드라이브에서 찾는 중…</div>';
    paintCrumb();
    driveList(q).then(function (files) {
      renderDriveList(files);
    }).catch(function (e) {
      if (e && /구글 연결|권한|로그인|scope/i.test(e.message || '')) {
        box.innerHTML = '<div class="ywai-empty">' + esc(driveErrText(e)).replace(/\n/g, '<br>') + '<br><button type="button" class="ywai-btn2 primary" id="ywaiDriveGo2" style="margin-top:10px">다시 연결</button></div>';
        var b = $('#ywaiDriveGo2');
        if (b) b.addEventListener('click', function () { $('#ywaiDriveConnect').click(); });
      } else {
        box.innerHTML = '<div class="ywai-empty">' + esc((e && e.message) || '드라이브 목록을 불러오지 못했습니다.') + '</div>';
      }
    });
  }

  function renderDriveList(files) {
    var box = $('#ywaiDriveList');
    if (!files || !files.length) {
      box.innerHTML = '<div class="ywai-empty">가져올 문서가 없습니다.<br>Google 문서·시트·텍스트·CSV 파일을 찾습니다.</div>';
      return;
    }
    box.innerHTML = files.map(function (f, i) {
      var ty = TYPE_LABEL[f.mimeType] || { ic: '📄', t: '파일' };
      var when = f.modifiedTime ? String(f.modifiedTime).slice(0, 10) : '';
      return '<button type="button" class="ywai-item" data-ywai-file="' + i + '">' +
        '<span class="ic" aria-hidden="true">' + ty.ic + '</span>' +
        '<span class="tx"><b>' + esc(f.name) + '</b><small>' + esc(ty.t) + (when ? ' · ' + when : '') + '</small></span>' +
        '<span class="go" aria-hidden="true">' + (f.mimeType === 'application/vnd.google-apps.folder' ? '›' : '↓') + '</span></button>';
    }).join('');
  }

  function paintCrumb() {
    var c = $('#ywaiCrumb');
    if (!c) return;
    if (!driveParent) { c.innerHTML = '<span>📍 내 드라이브 전체</span>'; return; }
    var names = driveTrail.map(function (t) { return esc(t.name); }).join(' / ');
    c.innerHTML = '<button type="button" class="ywai-btn2 ghost" data-ywai-up="1" style="min-height:34px">‹ 위로</button><span>' + names + '</span>';
  }

  function goParent() {
    driveTrail.pop();
    driveParent = driveTrail.length ? driveTrail[driveTrail.length - 1].id : '';
    loadDrive('');
  }

  function openDriveFile(i) {
    var f = driveListCache[i];
    if (!f) return;
    if (f.mimeType === 'application/vnd.google-apps.folder') {
      driveTrail.push({ id: f.id, name: f.name });
      driveParent = f.id;
      $('#ywaiDocOut').hidden = true;
      loadDrive('');
      return;
    }
    $('#ywaiDocOut').hidden = false;
    $('#ywaiDocName').textContent = f.name;
    $('#ywaiDocText').textContent = '가져오는 중…';
    driveGet(f).then(function (doc) {
      $('#ywaiDocText').textContent = doc.text || '(내용이 비어 있습니다)';
    }).catch(function (e) {
      $('#ywaiDocText').textContent = (e && e.message) || '문서를 가져오지 못했습니다.';
    });
  }

  /* ── 내보내기 ─────────────────────────────────────────── */
  function prepareExport() {
    var n = $('#ywaiOutName');
    if (!n.value) n.value = (C.exportName ? C.exportName() : (C.appName || 'YW 자료') + ' ' + ymd());
    var fmts = C.exportFormats || ['doc', 'txt', 'csv'];
    $$('#ywaiOutFmt option').forEach(function (o) {
      var on = fmts.indexOf(o.value) >= 0;
      o.hidden = !on; o.disabled = !on;
    });
    if (fmts.indexOf($('#ywaiOutFmt').value) < 0) $('#ywaiOutFmt').value = fmts[0];
    var t = $('#ywaiOutText');
    if (!t.value) {
      var v = '';
      try {
        v = C.exportTextFor ? C.exportTextFor($('#ywaiOutFmt').value) : (C.exportText ? C.exportText() : appContext());
      } catch (e) { v = ''; }
      t.value = v || '';
    }
  }

  function saveToDrive() {
    var name = $('#ywaiOutName').value.trim();
    var text = $('#ywaiOutText').value;
    if (!text.trim()) { setOutStatus('err', '보낼 내용이 비어 있습니다.'); return; }
    var btn = $('#ywaiOutSave');
    btn.disabled = true;
    btn.textContent = '저장하는 중…';
    setOutStatus('', '구글 드라이브에 저장하는 중입니다…');
    driveSave({ name: name, text: text, format: $('#ywaiOutFmt').value }).then(function (f) {
      setOutStatus('ok', '저장했습니다: ' + (f.name || name) +
        (f.webViewLink ? '  ·  ' + f.webViewLink : ''));
      toast('드라이브 ‘' + FOLDER_NAME + '’ 폴더에 저장했습니다.');
    }).catch(function (e) {
      setOutStatus('err', (e && e.message) || '저장하지 못했습니다.');
    }).then(function () {
      btn.disabled = false;
      btn.textContent = '드라이브에 저장';
    });
  }

  /* ── 설정 화면 ─────────────────────────────────────────── */
  function syncKeyUI() {
    var st = $('#ywaiKeyState');
    if (!st) return;
    var k = apiKey();
    st.className = 'st' + (k ? ' ok' : '');
    st.textContent = k ? ('저장됨 · ' + maskKey(k)) : '열쇠 없음';
    var hint = $('#ywaiKeyHint');
    if (hint && k) {
      hint.innerHTML = '저장 위치: 이 기기의 <code>localStorage</code> · 서버로 보내지 않습니다.<br>' +
        '바꾸려면 새 열쇠를 붙여넣고 ‘저장’을 누르세요.';
    }
  }
  function paintDriveState() {
    if (Token.value) setDriveStatus('ok', '연결됨');
    else if (driveConnected()) setDriveStatus('', '연결 기록 있음 · 다시 허용 필요');
    else setDriveStatus('warn', '미연결');
  }
  function paintCtxInfo() {
    var b = $('#ywaiCtxInfo');
    if (!b) return;
    var ctx = appContext();
    b.innerHTML = ctx
      ? ('AI 에 함께 보내는 자료: 약 ' + ctx.length.toLocaleString() + '자<br>' +
        '<span style="display:block;margin-top:6px;padding:8px 10px;background:#F8F3FF;border-radius:10px;font-family:ui-monospace,monospace;font-size:11.5px;color:#5B21B6;max-height:120px;overflow:auto;white-space:pre-wrap">' +
        esc(trim(ctx, 420)) + '</span>')
      : '이 앱은 아직 AI 에 보낼 자료를 만들지 않습니다.';
  }
  function testKey() {
    if (!hasKey()) { setStatus('err', '먼저 열쇠를 저장해 주세요.'); return; }
    var t0 = Date.now();
    setStatus('', '연결을 시험하는 중입니다…');
    ask('연결 시험입니다. "연결됨"이라고만 답해 주세요.', '짧게 답하세요.')
      .then(function (r) {
        setStatus('ok', '연결 성공 · ' + r.model + ' · ' + ((Date.now() - t0) / 1000).toFixed(1) + '초 · "' + trim(r.text, 40) + '"');
      })
      .catch(function (e) { setStatus('err', (e && e.message) || '연결에 실패했습니다.'); });
  }

  /* ══════════════════ 시작 ══════════════════ */
  function init(cfg) {
    C = cfg || {};
    var launch = C.launcher ? $(C.launcher) : null;
    if (launch) {
      launch.addEventListener('click', function (e) { e.preventDefault(); open('ai'); });
    } else {
      $$('[data-ywai-launch]').forEach(function (b) {
        if (b.__ywaiBound) return;
        b.__ywaiBound = true;
        b.addEventListener('click', function (e) { e.preventDefault(); open('ai'); });
      });
    }
    takeHashKey();
    /* 다른 탭에서 열쇠를 넣었을 때도 바로 반영 */
    window.addEventListener('storage', function (e) {
      if (e && e.key === K_KEY) syncKeyUI();
    });
    return API;
  }

  var API = {
    version: VERSION,
    models: MODELS.slice(),
    init: init,
    open: open,
    close: closeModal,
    ask: ask,
    hasKey: hasKey,
    setKey: setKey,
    toast: toast,
    drive: {
      list: function (q) { return driveList(q); },
      get: function (file) { return driveGet(file); },
      save: function (opt) { return driveSave(opt); },
      connect: function () { return getToken(true); },
      connected: driveConnected
    }
  };

  global.YWAI = API;
  /* 스크립트가 늦게 실려도 해시 열쇠는 바로 처리 */
  if (document.readyState !== 'loading') { try { takeHashKey(); } catch (e) {} }
  else document.addEventListener('DOMContentLoaded', function () { try { takeHashKey(); } catch (e) {} });

})(window);
