/* ==== store.js ==== */
/* ── 상태 ─────────────────────────────────────────────── */
var S = {
  events: [],
  atts: [],
  view: 'month',
  sel: todayYMD(),        // 선택한 날짜 (일간 기준·월간 강조)
  cursor: '',             // 화면이 보여 주는 달/주/해의 기준 날짜
  q: '',
  searching: false,
  ed: null,               // 편집 중인 일정
  edNew: false,
  edAtts: [],
  driveText: '',
  sheetKind: '',
  printKind: '',
  printList: []
};
var urlCache = new Map();
var _db = null;

function prefs() {
  try { return JSON.parse(localStorage.getItem(KEY_PREF)) || {}; } catch (e) { return {}; }
}
function setPrefs(p) {
  var c = prefs();
  Object.keys(p).forEach(function (k) { c[k] = p[k]; });
  try { localStorage.setItem(KEY_PREF, JSON.stringify(c)); } catch (e) {}
}

/* ── 일정 저장 ─────────────────────────────────────────── */
function normEvent(e) {
  e = e || {};
  var date = parseYMD(e.date) ? e.date : todayYMD();
  var endDate = parseYMD(e.endDate) ? e.endDate : '';
  if (endDate && endDate < date) endDate = '';
  return {
    id: String(e.id || uid()),
    date: date,
    endDate: endDate,
    allDay: e.allDay !== false,
    start: /^\d{1,2}:\d{2}$/.test(e.start || '') ? e.start : '',
    end: /^\d{1,2}:\d{2}$/.test(e.end || '') ? e.end : '',
    title: String(e.title || '').slice(0, 200),
    memo: String(e.memo || ''),
    color: (COLORS.some(function (c) { return c.id === e.color; }) ? e.color : 'blue'),
    createdAt: Number(e.createdAt) || Date.now(),
    updatedAt: Number(e.updatedAt) || Number(e.createdAt) || Date.now(),
    deletedAt: Number(e.deletedAt) || 0,
    /* 구글 캘린더와 이어진 일정 표시 */
    gcalId: String(e.gcalId || ''),
    gcalEventKey: String(e.gcalEventKey || ''),
    gcalUpdated: String(e.gcalUpdated || ''),
    gcalDirty: Number(e.gcalDirty) || 0,
    /* 구글에 같은 일정이 여러 건일 때 하나로 묶어 둔 나머지 일정 id */
    gcalAliasIds: Array.isArray(e.gcalAliasIds)
      ? e.gcalAliasIds.map(function (v) { return String(v); }).filter(function (v) { return !!v; }).slice(0, 20)
      : []
  };
}
function loadEvents() {
  var raw = null;
  try { raw = JSON.parse(localStorage.getItem(KEY_EV) || '[]'); } catch (e) { raw = []; }
  if (!Array.isArray(raw)) raw = [];
  S.events = raw.map(normEvent);
}
function saveEvents() {
  try { localStorage.setItem(KEY_EV, JSON.stringify(S.events)); } catch (e) { toast('저장 공간이 부족합니다. 사진·파일을 줄여 주세요'); }
}
function liveEvents() {
  return S.events.filter(function (e) { return !e.deletedAt; });
}
function eventById(id) {
  for (var i = 0; i < S.events.length; i++) if (S.events[i].id === id) return S.events[i];
  return null;
}
function colorOf(id) {
  for (var i = 0; i < COLORS.length; i++) if (COLORS[i].id === id) return COLORS[i];
  return COLORS[0];
}
function datesOf(ev) {
  var out = [];
  if (!ev) return out;
  if (!ev.endDate) return [ev.date];
  var n = clamp(dayDiff(ev.date, ev.endDate), 0, 366);
  for (var i = 0; i <= n; i++) out.push(addDays(ev.date, i));
  return out;
}
function coversDate(ev, ds) {
  if (!ev.endDate) return ev.date === ds;
  return ev.date <= ds && ds <= ev.endDate;
}
function sortEvents(list) {
  return list.slice().sort(function (a, b) {
    if (a.allDay !== b.allDay) return a.allDay ? -1 : 1;
    var at = a.start || '99:99', bt = b.start || '99:99';
    if (at !== bt) return at < bt ? -1 : 1;
    return (a.createdAt || 0) - (b.createdAt || 0);
  });
}
function eventsOn(ds, includeDeleted) {
  var out = [];
  S.events.forEach(function (e) {
    if (!includeDeleted && e.deletedAt) return;
    if (coversDate(e, ds)) out.push(e);
  });
  return sortEvents(out);
}
function countOn(ds) {
  var n = 0;
  S.events.forEach(function (e) { if (!e.deletedAt && coversDate(e, ds)) { n++; } });
  return n;
}
function countBetween(a, b) {
  var map = {};
  S.events.forEach(function (e) {
    if (e.deletedAt) return;
    datesOf(e).forEach(function (ds) { if (ds >= a && ds <= b) map[ds] = (map[ds] || 0) + 1; });
  });
  return map;
}
function eventTimeText(e) {
  if (e.allDay) return '종일';
  if (e.start && e.end) return fmtTime(e.start) + '~' + fmtTime(e.end);
  if (e.start) return fmtTime(e.start);
  return '시간 미정';
}
function eventSortKey(e) { return e.allDay ? '0' : '1' + (e.start || '99:99'); }

/* ── 첨부 IndexedDB ───────────────────────────────────── */
function dbOpen() {
  if (_db) return Promise.resolve(_db);
  return new Promise(function (resolve, reject) {
    var rq = indexedDB.open(DB_NAME, DB_VER);
    rq.onupgradeneeded = function () {
      var db = rq.result;
      if (!db.objectStoreNames.contains('attachments')) {
        var a = db.createObjectStore('attachments', { keyPath: 'id' });
        a.createIndex('eventId', 'eventId', { unique: false });
      }
      if (!db.objectStoreNames.contains('meta')) db.createObjectStore('meta', { keyPath: 'key' });
    };
    rq.onsuccess = function () { _db = rq.result; resolve(_db); };
    rq.onerror = function () { reject(rq.error || new Error('저장소를 열지 못했습니다')); };
    rq.onblocked = function () { reject(new Error('저장소가 다른 창에서 쓰이고 있습니다. 앱을 모두 닫고 다시 열어 주세요.')); };
  });
}
function dbAll(store) {
  return dbOpen().then(function (db) {
    return new Promise(function (resolve, reject) {
      var t = db.transaction(store, 'readonly');
      var r = t.objectStore(store).getAll();
      r.onsuccess = function () { resolve(r.result || []); };
      r.onerror = function () { reject(r.error); };
    });
  });
}
function dbPutMany(store, vals) {
  if (!vals || !vals.length) return Promise.resolve();
  return dbOpen().then(function (db) {
    return new Promise(function (resolve, reject) {
      var t = db.transaction(store, 'readwrite');
      var os = t.objectStore(store);
      vals.forEach(function (v) { os.put(v); });
      t.oncomplete = function () { resolve(); };
      t.onerror = function () { reject(t.error); };
    });
  });
}
function dbDel(store, key) {
  return dbOpen().then(function (db) {
    return new Promise(function (resolve, reject) {
      var t = db.transaction(store, 'readwrite');
      t.objectStore(store).delete(key);
      t.oncomplete = function () { resolve(); };
      t.onerror = function () { reject(t.error); };
    });
  });
}
function dbClear(store) {
  return dbOpen().then(function (db) {
    return new Promise(function (resolve, reject) {
      var t = db.transaction(store, 'readwrite');
      t.objectStore(store).clear();
      t.oncomplete = function () { resolve(); };
      t.onerror = function () { reject(t.error); };
    });
  });
}
function loadAtts() {
  return dbAll('attachments').then(function (list) {
    S.atts = list || [];
    return S.atts;
  }).catch(function () { S.atts = []; return []; });
}
function attOf(id) {
  for (var i = 0; i < S.atts.length; i++) if (S.atts[i].id === id) return S.atts[i];
  return null;
}
function attsOf(eventId) {
  return S.atts.filter(function (a) { return a.eventId === eventId; })
    .sort(function (a, b) { return (a.createdAt || 0) - (b.createdAt || 0); });
}
function attURL(a) {
  if (!a || !a.blob) return '';
  if (!urlCache.has(a.id)) urlCache.set(a.id, URL.createObjectURL(a.blob));
  return urlCache.get(a.id);
}
function forgetURL(id) {
  if (urlCache.has(id)) { try { URL.revokeObjectURL(urlCache.get(id)); } catch (e) {} urlCache.delete(id); }
}
function isImageAtt(a) {
  return !!a && (/^image\//.test(a.type || '') || /\.(jpe?g|png|gif|webp|heic|heif|bmp)$/i.test(a.name || ''));
}
function isPdfAtt(a) { return !!a && ((a.type || '') === 'application/pdf' || /\.pdf$/i.test(a.name || '')); }

/* ── 동기화 버전·삭제 표시 ─────────────────────────────── */
function syncState() {
  try { return JSON.parse(localStorage.getItem(KEY_SYNC)) || {}; } catch (e) { return {}; }
}
function saveSyncState(st) {
  try { localStorage.setItem(KEY_SYNC, JSON.stringify(st)); } catch (e) {}
}
function bumpRev() {
  var st = syncState();
  st.rev = Math.max(Date.now(), (Number(st.rev) || 0) + 1);
  saveSyncState(st);
  if (window.ScheduleDrive) ScheduleDrive.markChange();
}

/* ══════════════ 구글 드라이브 동기화 엔진 ══════════════ */
var SYNC_KEPT_DAILY = null;   /* 드라이브 파일 안의 '매일 자료' 원본(보존용) */
function createDriveSync(opt) {
  var KEY = opt.settingsKey;
  var FILE = opt.fileName;
  var MAX_ONE_ = opt.maxFileBytes || (8 * 1024 * 1024);
  var MAX_ALL_ = opt.maxTotalBytes || (30 * 1024 * 1024);

  var running = null;
  var timer = null;
  var status = 'off';       // off | syncing | on | offline | auth | error
  var note = '';

  function conf() {
    try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; }
  }
  function setConf(patch) {
    var c = conf();
    for (var k in patch) if (Object.prototype.hasOwnProperty.call(patch, k)) c[k] = patch[k];
    try { localStorage.setItem(KEY, JSON.stringify(c)); } catch (e) {}
  }
  function isOn() { return !!conf().on; }
  function clientId() { return String(conf().clientId || '').trim() || DRIVE_DEFAULT_CLIENT_ID; }

  function ago(t) {
    if (!t) return '';
    var d = Date.now() - t;
    if (d < 60000) return '방금';
    if (d < 3600000) return Math.floor(d / 60000) + '분 전';
    if (d < 86400000) return Math.floor(d / 3600000) + '시간 전';
    return Math.floor(d / 86400000) + '일 전';
  }
  function label() {
    if (running) return '동기화 중…';
    if (!isOn()) return '미연결';
    if (status === 'offline') return '오프라인';
    if (status === 'auth') return '연결 확인 필요';
    if (status === 'error') return '동기화 오류';
    var t = Number(conf().lastSyncAt) || 0;
    return t ? '연결됨 · ' + ago(t) + ' 동기화' : '연결됨 · 동기화 대기';
  }
  function paint() {
    try { if (opt.onStatus) opt.onStatus(label(), status, note); } catch (e) {}
  }
  function setStatus(s, msg) { status = s; if (msg !== undefined) note = msg; paint(); }

  function timeoutFetch(url, o) {
    o = o || {};
    if (window.AbortController) {
      var ac = new AbortController();
      o.signal = ac.signal;
      var tm = setTimeout(function () { try { ac.abort(); } catch (e) {} }, 90000);
      return fetch(url, o).then(function (r) { clearTimeout(tm); return r; }, function (e) { clearTimeout(tm); throw e; });
    }
    return fetch(url, o);
  }
  function api(url, o) {
    o = o || {};
    o.headers = o.headers || {};
    function call(retried) {
      return GoogleAuth.ensure(false).then(function (tk) {
        o.headers.Authorization = 'Bearer ' + tk;
        return timeoutFetch(url, o);
      }).then(function (res) {
        if (res.status !== 401 || retried) return res;
        GoogleAuth.invalidate();
        return call(true);
      });
    }
    return call(false);
  }
  function needOk(res) {
    if (!res.ok) throw new Error('http-' + res.status);
    return res.json().catch(function () { return {}; });
  }
  function findFile() {
    var q = encodeURIComponent("name = '" + FILE + "' and trashed = false");
    var url = 'https://www.googleapis.com/drive/v3/files?spaces=appDataFolder&pageSize=5&orderBy=modifiedTime desc&q=' + q +
      '&fields=' + encodeURIComponent('files(id,name,modifiedTime,size)');
    return api(url).then(needOk).then(function (j) { return (j && j.files && j.files[0]) || null; });
  }
  function download(id) {
    return api('https://www.googleapis.com/drive/v3/files/' + encodeURIComponent(id) + '?alt=media').then(function (res) {
      if (!res.ok) throw new Error('http-' + res.status);
      return res.text();
    });
  }
  function upload(text, fileId) {
    if (fileId) {
      return api('https://www.googleapis.com/upload/drive/v3/files/' + encodeURIComponent(fileId) + '?uploadType=media', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json; charset=UTF-8' },
        body: text
      }).then(needOk);
    }
    var b = 'yongwoo' + Date.now().toString(36);
    var body = '--' + b + '\r\n' +
      'Content-Type: application/json; charset=UTF-8\r\n\r\n' +
      JSON.stringify({ name: FILE, parents: ['appDataFolder'], mimeType: 'application/json' }) + '\r\n' +
      '--' + b + '\r\n' +
      'Content-Type: application/json; charset=UTF-8\r\n\r\n' + text + '\r\n' +
      '--' + b + '--';
    return api('https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id', {
      method: 'POST',
      headers: { 'Content-Type': 'multipart/related; boundary=' + b },
      body: body
    }).then(needOk);
  }
  function trim(payload) {
    var files = payload.files || [], keep = [], total = 0, skipped = 0;
    for (var i = 0; i < files.length; i++) {
      var f = files[i];
      var bytes = f && f.data ? Math.round(f.data.length * 0.75) : 0;
      if (!f || !f.data || bytes > MAX_ONE_ || total + bytes > MAX_ALL_) { skipped++; continue; }
      total += bytes;
      keep.push(f);
    }
    payload.files = keep;
    payload.skippedFiles = skipped;
    return payload;
  }
  function push(payload, fileId) {
    /* YW일정표2.0이 같은 드라이브 파일에 함께 넣어 둔 '매일 자료'(루틴·체크·할 일)를
       이 앱이 덮어써 지우지 않도록, 받아 두었던 부분을 그대로 다시 실어 보냅니다. */
    if (!payload.daily && SYNC_KEPT_DAILY) payload.daily = SYNC_KEPT_DAILY;
    if (!payload.rev) payload.rev = Date.now();
    var text = JSON.stringify(trim(payload));
    return upload(text, fileId).then(function () {
      setConf({ lastSyncRev: Number(payload.rev) || 0, lastSyncAt: Date.now() });
      setStatus('on');
      return payload;
    });
  }
  function merge(local, remote) {
    var out = { app: local.app, version: local.version, rev: Date.now(), items: [], files: [], deleted: {}, skippedFiles: 0 };
    var del = {};
    [local.deleted || {}, remote.deleted || {}].forEach(function (d) {
      Object.keys(d).forEach(function (k) { del[k] = Math.max(Number(del[k]) || 0, Number(d[k]) || 0); });
    });
    var pick = {}, fpick = {}, order = [], forder = [];
    [local.items || [], remote.items || []].forEach(function (arr) {
      arr.forEach(function (it) {
        if (!it || !it.id) return;
        var cur = pick[it.id];
        if (!cur) { pick[it.id] = it; order.push(it.id); return; }
        if ((Number(it.upd) || 0) > (Number(cur.upd) || 0)) pick[it.id] = it;
      });
    });
    order.forEach(function (id) {
      var it = pick[id];
      if (del[id] && del[id] > (Number(it.upd) || 0)) return;
      out.items.push(it);
      delete del[id];
    });
    [local.files || [], remote.files || []].forEach(function (arr) {
      arr.forEach(function (f) {
        if (!f || !f.id) return;
        var cur = fpick[f.id];
        if (!cur) { fpick[f.id] = f; forder.push(f.id); return; }
        if (!cur.data && f.data) fpick[f.id] = f;
      });
    });
    forder.forEach(function (id) { if (!del[id]) out.files.push(fpick[id]); });
    out.deleted = del;
    if (window.DlyView && (local.daily || remote.daily)) {
      out.daily = DlyView.mergeData(local.daily, remote.daily);
    } else if (local.daily || remote.daily) {
      out.daily = local.daily || remote.daily;
    }
    return out;
  }
  function run() {
    return findFile().then(function (f) {
      if (!f) {
        return Promise.resolve(opt.build()).then(function (local) { return push(local, null); }).then(function () { return true; });
      }
      return download(f.id).then(function (text) {
        var remote = null;
        try { remote = JSON.parse(text); } catch (e) { remote = null; }
        if (remote && remote.daily) SYNC_KEPT_DAILY = remote.daily;
        if (!remote || remote.app !== opt.app || !Array.isArray(remote.items)) {
          return Promise.resolve(opt.build()).then(function (local) { return push(local, f.id); }).then(function () { return true; });
        }
        var lastRev = Number(conf().lastSyncRev) || 0;
        var localRev = Number(opt.rev()) || 0;
        var remoteRev = Number(remote.rev) || 0;
        var localChanged = localRev > lastRev;
        var remoteChanged = remoteRev > lastRev;
        if (!localChanged && !remoteChanged) {
          setConf({ lastSyncAt: Date.now() });
          setStatus('on');
          return true;
        }
        if (remoteChanged && !localChanged) {
          return Promise.resolve(opt.apply(remote)).then(function () {
            setConf({ lastSyncRev: remoteRev, lastSyncAt: Date.now() });
            setStatus('on');
            return true;
          });
        }
        if (localChanged && !remoteChanged) {
          return Promise.resolve(opt.build()).then(function (local) { return push(local, f.id); }).then(function () { return true; });
        }
        return Promise.resolve(opt.build()).then(function (local) {
          var merged = merge(local, remote);
          return Promise.resolve(opt.apply(merged)).then(function () { return push(merged, f.id); }).then(function () { return true; });
        });
      });
    });
  }
  function sync(manual) {
    if (running) return running;
    if (!isOn()) { paint(); return Promise.resolve(false); }
    if (!navigator.onLine) { setStatus('offline'); return Promise.resolve(false); }
    running = run().then(function () {
      running = null;
      setStatus('on');
      return true;
    }).catch(function (err) {
      running = null;
      var m = String((err && err.message) || err || '');
      if (!navigator.onLine || m === 'offline' || m === 'gsi-failed' || m === 'Failed to fetch' || m === 'Load failed' || m === 'http-0') {
        setStatus('offline', m);
      } else if (m === 'popup' || m === 'popup_failed_to_open' || m === 'access_denied' || m === 'interaction_required' || m === 'no-token') {
        setStatus('auth', m);
      } else {
        setStatus('error', m);
      }
      return false;
    });
    setStatus('syncing');
    return running;
  }
  function connect() {
    if (!navigator.onLine) { setStatus('offline'); return Promise.reject(new Error('offline')); }
    setStatus('syncing');
    return GoogleAuth.consent().then(function () {
      setConf({ on: true, lastSyncRev: 0 });
      return sync(true);
    }).catch(function (err) {
      setConf({ on: false });
      var m = String((err && err.message) || '');
      if (!navigator.onLine) setStatus('offline', m);
      else if (m === 'gsi-failed' || m === 'gsi-unavailable') setStatus('error', m);
      else setStatus('auth', m);
      throw err;
    });
  }
  function disconnect() {
    setConf({ on: false, lastSyncRev: 0 });
    GoogleAuth.invalidate();
    if (timer) { clearTimeout(timer); timer = null; }
    setStatus('off');
    return Promise.resolve(true);
  }
  function markChange() {
    if (!isOn()) return;
    if (!navigator.onLine) { setStatus('offline'); return; }
    if (timer) clearTimeout(timer);
    timer = setTimeout(function () { timer = null; sync(false); }, 1200);
  }
  function init() {
    paint();
    window.addEventListener('online', function () { if (isOn()) sync(false); else paint(); });
    window.addEventListener('offline', function () { if (isOn()) setStatus('offline'); });
    document.addEventListener('visibilitychange', function () { if (!document.hidden && isOn()) sync(false); });
    window.addEventListener('focus', function () { if (isOn() && !document.hidden) sync(false); });
    if (isOn()) setTimeout(function () { sync(false); }, 1800);
    setInterval(function () { if (!running) paint(); }, 60000);
  }
  return {
    init: init, sync: sync, connect: connect, disconnect: disconnect, markChange: markChange,
    isOn: isOn, label: label, refresh: paint,
    status: function () { return status; }, note: function () { return note; }, ago: ago,
    clientId: clientId,
    setClientId: function (v) { setConf({ clientId: String(v || '').trim() }); paint(); },
    lastSyncAt: function () { return Number(conf().lastSyncAt) || 0; }
  };
}

/* ── 일정 자료 ↔ 드라이브 파일 ────────────────────────── */
function blobToB64(blob) {
  return new Promise(function (resolve, reject) {
    var fr = new FileReader();
    fr.onload = function () { resolve(String(fr.result).split(',')[1] || ''); };
    fr.onerror = function () { reject(fr.error); };
    fr.readAsDataURL(blob);
  });
}
function b64ToBlob(b64, type) {
  var bin = atob(b64);
  var arr = new Uint8Array(bin.length);
  for (var i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  return new Blob([arr], { type: type || 'application/octet-stream' });
}
function sBuild() {
  var st = syncState();
  var now = Date.now();
  var del = st.deleted || (st.deleted = {});
  var known = st.known || (st.known = {});
  var kI = known.items || (known.items = {});
  var kF = known.files || (known.files = {});
  var ids = {}, fids = {}, files = [], jobs = [], total = 0;
  var items = [];
  S.events.forEach(function (e) {
    ids[e.id] = 1;
    if (del[e.id]) delete del[e.id];
    items.push({
      kind: 'event', id: e.id, date: e.date, endDate: e.endDate, allDay: !!e.allDay,
      start: e.start, end: e.end, title: e.title, memo: e.memo, color: e.color,
      createdAt: e.createdAt, updatedAt: e.updatedAt, deletedAt: e.deletedAt,
      gcalId: e.gcalId || '', gcalEventKey: e.gcalEventKey || '', gcalUpdated: e.gcalUpdated || '', gcalDirty: Number(e.gcalDirty) || 0,
      gcalAliasIds: (e.gcalAliasIds || []).slice(0, 20),
      upd: Math.max(Number(e.updatedAt) || 0, Number(e.deletedAt) || 0)
    });
  });
  return loadAtts().then(function (atts) {
    atts.forEach(function (a) {
      fids[a.id] = 1;
      var size = Number(a.size) || (a.blob && a.blob.size) || 0;
      if (!a.blob || size > MAX_ONE || total + size > MAX_ALL) return;
      total += size;
      jobs.push(blobToB64(a.blob).then(function (d) {
        files.push({
          id: a.id, eventId: a.eventId || '', name: a.name || '첨부파일', type: a.type || '',
          size: size, kind: a.kind || 'file', createdAt: Number(a.createdAt) || 0, data: d
        });
      }).catch(function () {}));
    });
    return Promise.all(jobs).then(function () {
      Object.keys(kI).forEach(function (id) { if (!ids[id] && !del[id]) del[id] = now; });
      Object.keys(kF).forEach(function (id) { if (!fids[id] && !del[id]) del[id] = now; });
      known.items = ids; known.files = fids;
      st.deleted = del; st.known = known;
      saveSyncState(st);
      var out = { app: 'yongwoo-schedule', version: 2, rev: Number(st.rev) || 0, items: items, files: files, deleted: del };
      if (window.DlyView) out.daily = DlyView.dataSnapshot();
      return out;
    });
  }).catch(function (err) {
    console.warn('첨부 준비 실패 — 일정만 동기화합니다.', err);
    var out2 = { app: 'yongwoo-schedule', version: 2, rev: Number(syncState().rev) || 0, items: items, files: [], deleted: del };
    if (window.DlyView) out2.daily = DlyView.dataSnapshot();
    return out2;
  });
}
function sApply(p) {
  var events = [];
  (p.items || []).forEach(function (it) {
    if (!it || !it.id || it.kind !== 'event') return;
    events.push(normEvent(it));
  });
  var files = [], fids = {};
  (p.files || []).forEach(function (f) {
    if (!f || !f.id || !f.data) return;
    try {
      files.push({
        id: f.id, eventId: f.eventId || '', name: f.name || '첨부파일', type: f.type || '',
        size: Number(f.size) || 0, kind: f.kind || 'file',
        blob: b64ToBlob(f.data, f.type), createdAt: Number(f.createdAt) || Date.now()
      });
      fids[f.id] = 1;
    } catch (e) {}
  });
  var st = syncState();
  st.rev = Number(p.rev) || Date.now();
  st.deleted = {};
  Object.keys(p.deleted || {}).forEach(function (k) { st.deleted[k] = Number(p.deleted[k]) || 0; });
  st.known = { items: {}, files: {} };
  events.forEach(function (e) { st.known.items[e.id] = 1; if (st.deleted[e.id]) delete st.deleted[e.id]; });
  Object.keys(fids).forEach(function (id) { st.known.files[id] = 1; if (st.deleted[id]) delete st.deleted[id]; });
  saveSyncState(st);
  S.events = events;
  saveEvents();
  /* 같은 드라이브 파일에 함께 들어 있는 매일 자료(루틴·고정·상시·체크·할 일)도 반영합니다 */
  if (p.daily) SYNC_KEPT_DAILY = p.daily;
  if (p.daily && window.DlyView) {
    try { DlyView.applyData(p.daily); } catch (e) { console.warn('매일 자료를 반영하지 못했습니다.', e); }
  }
  var delIds = Object.keys(st.deleted);
  return dbClear('attachments').then(function () {
    return Promise.all(delIds.map(function (id) { return dbDel('attachments', id).catch(function () {}); }));
  }).then(function () {
    return dbPutMany('attachments', files);
  }).then(function () {
    urlCache.forEach(function (u) { try { URL.revokeObjectURL(u); } catch (e) {} });
    urlCache.clear();
    return loadAtts();
  }).then(function () {
    /* 다른 기기에서 온 일정에도 중복이 섞여 있을 수 있어 한 번 정리합니다 */
    return dedupEvents({ render: false });
  }).then(function () {
    if (S.ed) {
      var live = eventById(S.ed.id);
      if (live && !live.deletedAt) S.ed = live;
    }
    renderAll();
    /* 다른 기기에서 바뀐 일정은 구글 캘린더에도 이어서 반영합니다 */
    if (window.ScheduleCal && ScheduleCal.isOn()) ScheduleCal.markChange();
    /* 중복이 있으면 화면을 한 번 더 그려 한 줄로 보이게 합니다 */
    return dedupEvents({})
  }).then(function () {
    return true;
  }).catch(function (err) {
    console.warn('드라이브 자료를 반영하지 못했습니다.', err);
    return false;
  });
}

var ScheduleDrive = createDriveSync({
  app: 'yongwoo-schedule',
  settingsKey: 'yongwooSchedule.drive.v1',
  fileName: SYNC_FILE,
  maxFileBytes: MAX_ONE,
  maxTotalBytes: MAX_ALL,
  rev: function () { return Number(syncState().rev) || 0; },
  build: sBuild,
  apply: sApply,
  onStatus: function (text, st) { paintDrive(); }
});
