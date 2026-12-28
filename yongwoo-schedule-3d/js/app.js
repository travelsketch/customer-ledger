/* ══════════════════════════════════════════════════════════════
   YW 3D일정표 — 3D(뉴모피즘) 화면과 동작
   저장·구글 드라이브·구글 캘린더·음력·공휴일 코드는 YW일정표2.0과
   같은 저장 키(yongwooSchedule.*)와 같은 드라이브 파일을 씁니다.
   ══════════════════════════════════════════════════════════════ */
'use strict';

/* 이 앱의 이름·버전 (core.js의 YW일정표2.0 값 위에 덮어씁니다) */
APP_NAME = 'YW 3D일정표';
APP_VERSION = '1.0.1';

var S = {
  events: [],
  atts: [],
  view: 'month',            // month | week
  sel: todayYMD(),          // 선택한 날짜
  cursor: todayYMD(),       // 화면이 보여 주는 달/주 기준
  ed: null,                 // 편집 중인 일정
  edNew: false,
  edAtts: []
};

var SHORT_HOL = {
  '기독탄신일': '크리스마스', '부처님오신날': '석가탄신일',
  '설날 연휴': '설연휴', '추석 연휴': '추석연휴',
  '대체공휴일': '대체휴일', '국회의원선거': '선거일',
  '대통령선거': '선거일', '임시공휴일': '임시휴일'
};
function shortHoliday(n) { return SHORT_HOL[n] || n; }
function prefOn(k) { var p = prefs(); return p[k] === undefined ? true : !!p[k]; }

/* ── 토스트 ───────────────────────────────────── */
var toastTimer = null;
function toast(msg) {
  var el = $('#toast');
  if (!el) return;
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(function () { el.hidden = true; }, 2600);
}

/* ── 확인 대화상자 (Promise) ───────────────────── */
var _confirmResolve = null;
function askConfirm(html, yesLabel, danger) {
  return new Promise(function (resolve) {
    _confirmResolve = resolve;
    $('#confirmText').innerHTML = html;
    var yes = $('#confirmYes');
    yes.textContent = yesLabel || '확인';
    yes.className = 'btn ' + (danger ? 'danger-line' : 'primary');
    $('#confirmBack').hidden = false;
  });
}
function answerConfirm(ok) {
  $('#confirmBack').hidden = true;
  var r = _confirmResolve; _confirmResolve = null;
  if (r) r(!!ok);
}

/* ── 시트 열기/닫기 ───────────────────────────── */
function openSheetEl(id) { var el = $('#' + id); if (el) el.hidden = false; }
function closeSheetEl(id) { var el = $('#' + id); if (el) el.hidden = true; }
function closeAllSheets() {
  ['settingsBack', 'editorBack', 'dayBack', 'confirmBack'].forEach(function (id) { closeSheetEl(id); });
}

/* ── 날짜 꾸밈 (음력·절기·공휴일) ─────────────── */
function dayTag(ds) {
  var hol = prefOn('showHolidays') ? holidayOf(ds) : '';
  if (hol) return { text: shortHoliday(hol), hol: true };
  var term = prefOn('showTerms') ? termOf(ds) : '';
  if (term) return { text: term, hol: false };
  return null;
}
function dotCount(n) { return Math.min(Number(n) || 0, 3); }

/* ── 그리기 ───────────────────────────────────── */
function renderAll() {
  renderSeg();
  renderHeader();
  var wv = S.view === 'week';
  $('#monthView').hidden = wv;
  $('#weekView').hidden = !wv;
  if (wv) renderWeek(); else renderMonth();
  renderAgenda();
  paintDrive();
}
function renderSeg() {
  $$('#seg .seg-btn').forEach(function (b) {
    var on = b.getAttribute('data-view') === S.view;
    b.classList.toggle('on', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
}
function renderHeader() {
  var sel = S.sel;
  var d = parseYMD(sel) || new Date();
  $('#bigDay').textContent = String(d.getDate());
  $('#hDow').textContent = WEEK_KO[d.getDay()] + '요일';
  $('#hYm').textContent = d.getFullYear() + '년 ' + (d.getMonth() + 1) + '월';
  var parts = [];
  if (prefOn('showLunar')) {
    var lt = lunarLongText(sel);
    if (lt) parts.push(lt);
  }
  var tag = dayTag(sel);
  if (tag) parts.push(tag.text);
  $('#hLunar').textContent = parts.join(' · ') || fmtLongDate(sel);
}

function renderMonth() {
  var cur = parseYMD(S.cursor) || new Date();
  var y = cur.getFullYear(), m = cur.getMonth();
  var first = ymd(new Date(y, m, 1));
  var start = startOfWeek(first);
  var daysIn = new Date(y, m + 1, 0).getDate();
  var offset = wdOf(first);
  var total = Math.ceil((offset + daysIn) / 7) * 7;
  var today = todayYMD();
  var showLunar = prefOn('showLunar');
  var html = [];
  for (var i = 0; i < total; i++) {
    var ds = addDays(start, i);
    var dd = parseYMD(ds);
    var wd = dd.getDay();
    var cls = 'cell';
    if (dd.getMonth() !== m) cls += ' out';
    if (wd === 0) cls += ' sun'; else if (wd === 6) cls += ' sat';
    if (ds === today) cls += ' today';
    if (ds === S.sel) cls += ' sel';
    var lun = showLunar ? lunarCellLabel(ds) : '';
    var tag = dayTag(ds);
    var n = countOn(ds);
    var dots = '';
    for (var k = 0; k < dotCount(n); k++) dots += '<i></i>';
    var aria = (dd.getMonth() + 1) + '월 ' + dd.getDate() + '일 ' + WEEK_KO[wd] + '요일' + (n ? ', 일정 ' + n + '개' : '');
    html.push('<button type="button" class="' + cls + '" data-ds="' + ds + '" aria-label="' + esc(aria) + '">' +
      '<span class="dnum">' + dd.getDate() + '</span>' +
      (lun ? '<span class="lun">' + esc(lun) + '</span>' : '') +
      (tag ? '<span class="tag' + (tag.hol ? ' hol' : '') + '">' + esc(tag.text) + '</span>' : '') +
      '<span class="dots">' + dots + '</span>' +
      '</button>');
  }
  $('#grid').innerHTML = html.join('');
}

function renderWeek() {
  var ws = startOfWeek(S.sel);
  var today = todayYMD();
  var curM = (parseYMD(S.cursor) || new Date()).getMonth();
  var showLunar = prefOn('showLunar');
  var strip = [], list = [], d0 = null, d1 = null;
  for (var i = 0; i < 7; i++) {
    var ds = addDays(ws, i);
    var dd = parseYMD(ds);
    var wd = dd.getDay();
    var n = countOn(ds);
    var wcls = 'wchip';
    if (wd === 0) wcls += ' sun'; else if (wd === 6) wcls += ' sat';
    if (dd.getMonth() !== curM) wcls += ' out';
    if (ds === today) wcls += ' today';
    if (ds === S.sel) wcls += ' sel';
    var wdDots = '';
    for (var k = 0; k < dotCount(n); k++) wdDots += '<i></i>';
    strip.push('<button type="button" class="' + wcls + '" data-ds="' + ds + '" aria-label="' + (dd.getMonth() + 1) + '월 ' + dd.getDate() + '일">' +
      '<span class="wh">' + WEEK_KO[wd] + '</span><span class="wn">' + dd.getDate() + '</span><span class="wdots">' + wdDots + '</span></button>');

    /* 하루씩: 날짜 칸 + 시간순 일정 */
    var dcls = 'wday';
    if (wd === 0) dcls += ' sun'; else if (wd === 6) dcls += ' sat';
    if (ds === today) dcls += ' today';
    if (ds === S.sel) dcls += ' sel';
    var tag = dayTag(ds);
    var lun = showLunar ? lunarCellLabel(ds) : '';
    var evs = eventsOn(ds);
    var evHtml = '';
    evs.forEach(function (e) {
      var t = e.allDay ? '종일' : (e.start || '시간');
      evHtml += '<button type="button" class="wev" data-eid="' + esc(e.id) + '">' +
        '<span class="vbar"></span><span class="vt">' + esc(t) + '</span>' +
        '<span class="vtitle">' + esc(e.title || '(제목 없음)') + '</span></button>';
    });
    if (!evHtml) evHtml = '<div class="wempty">일정 없음</div>';
    list.push('<div class="' + dcls + '">' +
      '<button type="button" class="wdate" data-ds="' + ds + '" aria-label="' + (dd.getMonth() + 1) + '월 ' + dd.getDate() + '일 선택">' +
        '<div class="wn">' + dd.getDate() + '</div><div class="ww">' + WEEK_KO[wd] + '</div>' +
        (lun ? '<div class="wl">' + esc(lun) + '</div>' : '') +
        (tag ? '<div class="wt' + (tag.hol ? ' hol' : '') + '">' + esc(tag.text) + '</div>' : '') +
      '</button>' +
      '<div class="wevs">' + evHtml + '</div>' +
    '</div>');
    d0 = d0 || dd; d1 = dd;
  }
  $('#weekStrip').innerHTML = strip.join('');
  $('#weekList').innerHTML = list.join('');
  var p0 = parseYMD(ws), p6 = parseYMD(addDays(ws, 6));
  var range = (p0.getFullYear() !== p6.getFullYear())
    ? p0.getFullYear() + '년 ' + (p0.getMonth() + 1) + '월 ' + p0.getDate() + '일 – ' + p6.getFullYear() + '년 ' + (p6.getMonth() + 1) + '월 ' + p6.getDate() + '일'
    : (p0.getMonth() !== p6.getMonth())
      ? (p0.getMonth() + 1) + '월 ' + p0.getDate() + '일 – ' + (p6.getMonth() + 1) + '월 ' + p6.getDate() + '일 · ' + p6.getFullYear() + '년'
      : p6.getFullYear() + '년 ' + (p6.getMonth() + 1) + '월 ' + p0.getDate() + '일 – ' + p6.getDate() + '일';
  $('#weekRange').textContent = range;
}

function renderAgenda() {
  var evs = eventsOn(S.sel);
  var ag = $('#agenda');
  if (!evs.length) {
    ag.classList.add('empty');
    $('#aTime').textContent = '';
    $('#aTitle').textContent = '일정 없음 · + 로 추가';
    $('#aMore').textContent = '';
    return;
  }
  ag.classList.remove('empty');
  var e = evs[0];
  var t = e.allDay ? '종일' : (e.start ? e.start : '시간');
  $('#aTime').textContent = t;
  $('#aTitle').textContent = e.title || '(제목 없음)';
  $('#aMore').textContent = evs.length > 1 ? '외 ' + (evs.length - 1) + '건' : '';
}

/* ── 보기 전환 · 날짜 이동 ────────────────────── */
function setView(v) {
  S.view = (v === 'week') ? 'week' : 'month';
  setPrefs({ view: S.view });
  renderAll();
}
function selectDate(ds) {
  if (!parseYMD(ds)) return;
  S.sel = ds; S.cursor = ds;
  setPrefs({ sel: S.sel });
  renderAll();
}
function goToday() {
  S.sel = todayYMD(); S.cursor = S.sel;
  setPrefs({ sel: S.sel });
  renderAll();
}
function shiftPeriod(n) {
  if (S.view === 'week') {
    var w = addDays(S.sel, n * 7);
    S.sel = w; S.cursor = w;
  } else {
    var d0 = parseYMD(S.cursor) || new Date();
    var first = new Date(d0.getFullYear(), d0.getMonth() + n, 1);
    var last = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
    var day = (parseYMD(S.sel) || new Date()).getDate();
    var nd = new Date(first.getFullYear(), first.getMonth(), Math.min(day, last));
    S.sel = ymd(nd); S.cursor = S.sel;
  }
  setPrefs({ sel: S.sel });
  renderAll();
}

/* ── 일정 편집 ────────────────────────────────── */
function buildColorRow() {
  var box = $('#edColors');
  if (!box) return;
  box.innerHTML = COLORS.map(function (c) {
    return '<button type="button" data-color="' + c.id + '" style="background:' + c.c + '" aria-label="' + c.name + '"></button>';
  }).join('');
}
function openEditor(ev, isNew) {
  if (isNew || !ev) {
    var ds = (ev && parseYMD(ev.date)) ? ev.date : (S.sel || todayYMD());
    var now = Date.now();
    S.ed = normEvent({
      id: uid(), date: ds, allDay: false, start: '09:00', end: '10:00',
      title: '', memo: '', color: 'blue', createdAt: now, updatedAt: now
    });
    S.edNew = true;
  } else {
    S.ed = normEvent(ev);
    S.edNew = false;
  }
  $('#edBarTitle').textContent = S.edNew ? '새 일정' : '일정 수정';
  $('#edDelete').hidden = S.edNew;
  fillEditor();
  openSheetEl('editorBack');
  if (S.edNew) setTimeout(function () { try { $('#edTitle').focus(); } catch (e) {} }, 180);
}
function fillEditor() {
  var e = S.ed;
  if (!e) return;
  $('#edDate').value = e.date;
  $('#edEnd').value = e.endDate || e.date;
  $('#edMulti').checked = !!e.endDate;
  $('#edEndRow').hidden = !e.endDate;
  $('#edAllDay').checked = !!e.allDay;
  $('#edEndTimeRow').hidden = !!e.allDay;
  $('#edStart').value = e.start || '09:00';
  $('#edEndTime').value = e.end || '10:00';
  $('#edTitle').value = e.title || '';
  $('#edMemo').value = e.memo || '';
  $$('#edColors button').forEach(function (b) {
    b.classList.toggle('on', b.getAttribute('data-color') === (e.color || 'blue'));
  });
}
function closeEditor() {
  closeSheetEl('editorBack');
  S.ed = null; S.edNew = false; S.edAtts = [];
}
function saveEditor() {
  var e = S.ed;
  if (!e) return;
  var ds = $('#edDate').value;
  if (!parseYMD(ds)) { toast('날짜를 골라 주세요'); return; }
  var end = $('#edMulti').checked ? $('#edEnd').value : '';
  if (end && !parseYMD(end)) end = '';
  if (end && end < ds) { toast('마지막 날이 시작일보다 앞섭니다'); return; }
  var allDay = $('#edAllDay').checked;
  var title = $('#edTitle').value.trim();
  var memo = $('#edMemo').value;
  if (!title && !memo.trim()) { toast('제목이나 메모를 적어 주세요'); return; }
  if (!title) title = memo.trim().split('\n')[0].slice(0, 60);

  e.date = ds;
  e.endDate = end || '';
  e.allDay = allDay;
  e.start = allDay ? '' : ($('#edStart').value || '09:00');
  e.end = allDay ? '' : ($('#edEndTime').value || '');
  if (!allDay && e.end && !e.endDate && e.end <= e.start) e.end = '';
  e.title = title;
  e.memo = memo;
  var picked = $('#edColors button.on');
  e.color = picked ? picked.getAttribute('data-color') : 'blue';
  e.updatedAt = Date.now();
  e.gcalDirty = e.updatedAt;       /* 구글 캘린더에도 반영할 변경 표시 */

  var idx = -1;
  for (var i = 0; i < S.events.length; i++) if (S.events[i].id === e.id) { idx = i; break; }
  if (idx >= 0) S.events[idx] = e; else S.events.push(e);
  saveEvents();
  bumpRev();
  if (window.ScheduleCal) ScheduleCal.markChange();
  S.sel = ds; S.cursor = ds;
  setPrefs({ sel: S.sel });
  closeEditor();
  renderAll();
  toast(S.edNew ? '일정을 저장했습니다' : '일정을 고쳤습니다');
}
function deleteEvent(ev) {
  if (!ev) return;
  ev = eventById(ev.id) || ev;
  askConfirm('이 일정을 지울까요?\n' + esc(ev.title || '(제목 없음)'), '지우기', true).then(function (ok) {
    if (!ok) return;
    var now = Date.now();
    ev.deletedAt = now;
    ev.updatedAt = now;
    ev.gcalDirty = now;            /* 구글 캘린더에서도 지우도록 표시 */
    saveEvents();
    var st = syncState();
    st.deleted = st.deleted || {};
    attsOf(ev.id).forEach(function (a) {
      st.deleted[a.id] = now;
      forgetURL(a.id);
      dbDel('attachments', a.id).catch(function () {});
    });
    saveSyncState(st);
    bumpRev();
    if (window.ScheduleCal) ScheduleCal.markChange();
    loadAtts().then(function () {
      if (S.ed && S.ed.id === ev.id) closeEditor();
      closeSheetEl('dayBack');
      renderAll();
      toast('일정을 지웠습니다');
    });
  });
}

/* ── 하루 일정 목록 시트 ─────────────────────── */
function openDayList(ds) {
  ds = ds || S.sel;
  var d = parseYMD(ds) || new Date();
  var evs = eventsOn(ds);
  var head = (d.getMonth() + 1) + '월 ' + d.getDate() + '일 (' + WEEK_KO[d.getDay()] + '요일)';
  $('#dayTitle').textContent = head;
  var sub = [];
  if (prefOn('showLunar')) { var lt = lunarLongText(ds); if (lt) sub.push(lt); }
  var tag = dayTag(ds);
  if (tag) sub.push(tag.text);
  var html = '<p class="note" style="padding-bottom:2px">' + esc(sub.join(' · ')) + '</p>';
  if (!evs.length) html += '<div class="day-empty">이 날에는 일정이 없습니다</div>';
  evs.forEach(function (e) {
    var t = e.allDay ? '종일' : (e.start || '시간');
    html += '<button type="button" class="day-item" data-eid="' + esc(e.id) + '">' +
      '<span class="vbar"></span><span class="dtime">' + esc(t) + '</span>' +
      '<span class="dtitle">' + esc(e.title || '(제목 없음)') + '</span></button>';
  });
  html += '<button type="button" class="btn primary" data-act="dayAdd" style="margin-top:4px">＋ 이 날에 일정 추가</button>';
  $('#dayBody').innerHTML = html;
  window._dayDs = ds;
  openSheetEl('dayBack');
}

/* ── 구글 연동 상태 ───────────────────────────── */
function gState() {
  if (!ScheduleDrive.isOn()) return 'off';
  var d = ScheduleDrive.status(), c = ScheduleCal.status();
  if (d === 'syncing' || c === 'syncing') return 'syncing';
  if (d === 'auth') return 'auth';
  if (d === 'error') return 'error';
  if (d === 'offline' || c === 'offline') return 'offline';
  return 'on';
}
function googleAgo() {
  var t = Math.max(ScheduleDrive.lastSyncAt(), ScheduleCal.lastSyncAt());
  return t ? ScheduleDrive.ago(t) + ' 동기화' : '동기화 대기';
}
function driveDetail() {
  if (!ScheduleDrive.isOn()) return '미연결';
  var st = ScheduleDrive.status();
  if (st === 'syncing') return '동기화 중…';
  if (st === 'auth') return '연결 확인 필요';
  if (st === 'error') return '동기화 오류';
  if (st === 'offline') return '오프라인';
  var t = ScheduleDrive.lastSyncAt();
  return t ? ScheduleDrive.ago(t) + ' 동기화' : '동기화 대기';
}
function calDetail() {
  if (!ScheduleDrive.isOn()) return '미연결';
  if (ScheduleCal.perm()) return '권한 필요';
  var st = ScheduleCal.status();
  if (st === 'syncing') return '동기화 중…';
  if (st === 'auth') return '연결 확인 필요';
  if (st === 'error') return '동기화 오류';
  if (st === 'offline') return '오프라인';
  var t = ScheduleCal.lastSyncAt();
  return t ? ScheduleCal.ago(t) + ' 동기화' : '동기화 대기';
}
function paintDrive() {
  var s1 = $('#gDriveState'); if (s1) s1.textContent = driveDetail();
  var s2 = $('#gCalState'); if (s2) s2.textContent = calDetail();
  var s3 = $('#gLastSync'); if (s3) s3.textContent = googleAgo();
  var gear = $('#btnSettings');
  if (gear) {
    var st = gState();
    gear.classList.toggle('warn', st === 'auth' || st === 'error');
  }
}
function syncAll(manual) {
  if (!ScheduleDrive.isOn()) { toast('먼저 구글 캘린더를 연결해 주세요'); return Promise.resolve(false); }
  return ScheduleDrive.sync(!!manual).then(function (driveOk) {
    return ScheduleCal.sync(!!manual).then(function (calOk) { return !!driveOk && !!calOk; });
  });
}
function connectGoogle() {
  if (!navigator.onLine) { toast('인터넷에 연결된 뒤 다시 눌러 주세요'); return; }
  var btn = $('#gOn');
  if (btn) btn.disabled = true;
  toast('구글 창에서 ‘허용’을 눌러 주세요 (드라이브·캘린더)');
  ScheduleDrive.connect().then(function () {
    toast('구글에 연결했습니다');
    var before = {};
    S.events.forEach(function (e) { before[e.id] = 1; });
    return ScheduleCal.sync(true).then(function () {
      var added = S.events.filter(function (e) { return !before[e.id] && !e.deletedAt; }).length;
      renderAll();
      openSettings();
      toast(added > 0 ? '구글 캘린더 일정 ' + added + '개를 받아왔습니다' : '구글 드라이브·캘린더와 연결했습니다');
    });
  }).catch(function (err) {
    if (btn) btn.disabled = false;
    var m = String((err && err.message) || '');
    if (m === 'offline') toast('인터넷 연결을 확인해 주세요');
    else if (m === 'popup' || m === 'popup_failed_to_open') toast('팝업이 막혔습니다. 팝업 차단을 풀고 다시 눌러 주세요');
    else if (m === 'access_denied' || m === 'popup_closed') toast('허용을 누르지 않아 연결하지 않았습니다');
    else toast('연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요');
    openSettings();
  });
}

/* ── 설정 시트 ────────────────────────────────── */
function toggleRow(label, key) {
  var on = prefOn(key);
  return '<div class="sw-row"><span>' + esc(label) + '</span>' +
    '<button type="button" class="sw' + (on ? ' on' : '') + '" role="switch" aria-checked="' + (on ? 'true' : 'false') + '" aria-label="' + esc(label) + '" data-act="toggle" data-key="' + key + '"></button></div>';
}
function openSettings() {
  var on = ScheduleDrive.isOn();
  var legacy = ScheduleCal.legacyCount();
  var live = S.events.filter(function (e) { return !e.deletedAt; }).length;
  var h = '';

  /* 1. 캘린더 상호 연동 */
  h += '<div class="sec-title">캘린더 상호 연동</div>';
  h += '<div class="card">' +
    '<h3>🔄 구글 · 삼성 캘린더 <span class="badge">양방향</span></h3>' +
    '<p><b>☁️ 구글 캘린더 연결</b>을 누르면 구글(<b>bluewind312@gmail.com</b>)과 양방향으로 맞춰집니다 — 앱에서 넣고 고치고 지운 일정이 구글 캘린더에 바로 반영되고, 구글에서 바꾼 일정도 이 앱으로 들어옵니다. 연결 전에는 이 기기에만 저장됩니다.</p>' +
    '<p>폰의 <b>삼성 캘린더</b>에 같은 구글 계정이 들어 있으면 구글 캘린더와 자동으로 이어집니다. <b>삼성 캘린더 앱 → 설정 → 계정 → 구글</b>에서 계정이 켜져 있는지 보세요.</p>' +
    (on
      ? '<div class="btn-row"><button type="button" class="btn primary" data-act="gSync">🔄 지금 동기화</button>' +
        (ScheduleCal.perm() ? '<button type="button" class="btn" data-act="gConsent">📅 캘린더 권한 다시 허용</button>' : '') + '</div>'
      : '<button type="button" class="btn primary" data-act="gOn">☁️ 구글 캘린더 연결 (드라이브 · 캘린더)</button>') +
    '</div>';

  h += '<div class="card">' +
    '<h3>🟢 네이버 캘린더 <span class="badge">.ics</span></h3>' +
    '<p>네이버 캘린더는 웹앱에서 직접 API로 잇기 어려워 <b>.ics 캘린더 파일</b>로 주고받습니다.</p>' +
    '<div class="btn-row"><button type="button" class="btn" data-act="icsExport">📤 .ics 내보내기</button>' +
    '<button type="button" class="btn" data-act="icsImport">📥 .ics 가져오기</button></div>' +
    '<p class="note">내보내기: 이 앱의 일정 <b>' + live + '건</b>을 .ics 파일로 받아 <b>네이버 캘린더 → 내 캘린더 → 설정 → 가져오기</b>에서 고르면 들어갑니다.<br>' +
    '가져오기: 네이버 등 다른 캘린더에서 내보낸 .ics를 이 앱에 더합니다(같은 날짜·시각·제목은 두 번 넣지 않음).</p>' +
    '<p class="note"><b>일정 등록·변경을 망고(피클)에게 맡기시면 네이버 캘린더까지 함께 맞춰 드립니다.</b></p>' +
    '</div>';

  /* 2. 구글 연동 상태 · 관리 */
  h += '<div class="sec-title">구글 연동 상태</div>';
  h += '<div class="stat"><b>구글 드라이브</b><span id="gDriveState">' + esc(driveDetail()) + '</span></div>';
  h += '<div class="stat"><b>구글 캘린더</b><span id="gCalState">' + esc(calDetail()) + '</span></div>';
  h += '<div class="stat"><b>마지막 동기화</b><span id="gLastSync">' + esc(googleAgo()) + '</span></div>';
  if (on) {
    if (legacy > 0) h += '<button type="button" class="btn" data-act="gLegacy">⬆️ 이 기기에만 있는 일정 ' + legacy + '개 구글 캘린더에 올리기</button>';
    h += '<button type="button" class="btn danger-line" data-act="gOff">🔌 구글 연결 해제</button>';
  }
  h += '<p class="note">드라이브의 앱 전용 공간에 <b>' + esc(SYNC_FILE) + '</b> 파일로 보관되어 PC·폰 일정이 같아지고, 이어서 구글 캘린더(primary)와 맞춰집니다. YW일정표2.0과 같은 파일을 씁니다.</p>';

  /* 3. 표시 옵션 */
  h += '<div class="sec-title">달력 표시</div>';
  h += '<div class="card" style="padding:6px 14px">' +
    toggleRow('음력 날짜', 'showLunar') +
    toggleRow('24절기 (입춘~대한)', 'showTerms') +
    toggleRow('공휴일 · 대체공휴일', 'showHolidays') +
    '</div>';

  /* 4. 백업 */
  h += '<div class="sec-title">백업 · 복원</div>';
  h += '<div class="btn-row"><button type="button" class="btn" data-act="jsonExport">💾 JSON 백업</button>' +
    '<button type="button" class="btn" data-act="jsonRestore">📂 JSON 복원</button></div>';
  h += '<p class="note">JSON 백업은 YW일정표2.0과 같은 형식이라 서로 복원할 수 있습니다.</p>';

  h += '<p class="note" style="text-align:center;padding-top:6px">' + esc(APP_NAME) + ' · v' + esc(APP_VERSION) + '</p>';
  $('#settingsBody').innerHTML = h;
  openSheetEl('settingsBack');
  paintDrive();
}

function settingsClick(act, key) {
  if (act === 'toggle') {
    var cur = prefOn(key);
    var p = {}; p[key] = !cur;
    setPrefs(p);
    renderAll();
    openSettings();
    return;
  }
  if (act === 'gOn') { connectGoogle(); return; }
  if (act === 'gSync') {
    toast('드라이브·캘린더를 맞추는 중입니다…');
    syncAll(true).then(function (ok) {
      toast(ok ? '구글과 맞췄습니다' : '지금은 다 맞추지 못했습니다. 상태를 확인해 주세요');
      openSettings();
    });
    return;
  }
  if (act === 'gConsent') {
    toast('구글 창에서 캘린더 허용을 눌러 주세요');
    ScheduleCal.consentAgain().then(function () { openSettings(); });
    return;
  }
  if (act === 'gLegacy') {
    var n = ScheduleCal.legacyCount();
    askConfirm('이 기기에만 있는 일정 ' + n + '개를 구글 캘린더에 올릴까요?\n같은 날짜·제목의 일정은 겹치지 않게 잇습니다.', '올리기', false).then(function (ok) {
      if (!ok) return;
      toast(n + '개를 올리는 중입니다…');
      ScheduleCal.uploadLegacy().then(function (sent) {
        toast(sent > 0 ? sent + '개 일정을 구글 캘린더에 올렸습니다' : (sent === 0 ? '올릴 일정이 없습니다' : '일부만 올렸습니다. 잠시 뒤 다시 시도해 주세요'));
        openSettings();
      });
    });
    return;
  }
  if (act === 'gOff') {
    askConfirm('구글 연동을 해제할까요?\n이 기기의 일정은 그대로 남고 자동 동기화만 멈춥니다. 구글 캘린더의 일정도 지우지 않습니다.', '연결 해제', true).then(function (ok) {
      if (!ok) return;
      ScheduleDrive.disconnect().then(function () {
        toast('연결을 해제했습니다');
        openSettings();
      });
    });
    return;
  }
  if (act === 'gDedup') {
    toast('중복 일정을 확인하는 중입니다…');
    dedupEvents({}).then(function (r) {
      openSettings();
      toast(r && r.merged ? '중복 일정 ' + r.merged + '건을 하나로 합쳤습니다' : '합칠 중복 일정이 없습니다');
    }, function () { toast('중복 일정을 정리하지 못했습니다'); });
    return;
  }
  if (act === 'icsExport') { exportICS(); return; }
  if (act === 'icsImport') { $('#icsPick').click(); return; }
  if (act === 'jsonExport') { exportJSON(); return; }
  if (act === 'jsonRestore') { $('#restorePick').click(); return; }
}

/* ── .ics 내보내기 · 가져오기 ─────────────────── */
function safeName(s) { return String(s || 'file').replace(/[\\/:*?"<>|]+/g, '_').slice(0, 80); }
function downloadBlob(blob, name) {
  var url = URL.createObjectURL(blob);
  var a = document.createElement('a');
  a.href = url; a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(function () { document.body.removeChild(a); URL.revokeObjectURL(url); }, 800);
}
function exportICS() {
  var live = S.events.filter(function (e) { return !e.deletedAt && e.date; });
  if (!live.length) { toast('내보낼 일정이 없습니다'); return; }
  var text = ICS.build(live, { calName: 'YW 3D일정표' });
  var blob = new Blob([text], { type: 'text/calendar;charset=utf-8' });
  downloadBlob(blob, safeName('YW3D일정표-캘린더-' + todayYMD().replace(/-/g, '')) + '.ics');
  toast('네이버 캘린더에 가져올 .ics 파일을 내려받았습니다 (' + live.length + '건)');
}
function importICSText(text, label) {
  var items = ICS.parse(text);
  if (!items.length) { toast('가져올 일정이 없습니다 (.ics 파일을 확인해 주세요)'); return { total: 0, added: 0, skipped: 0 }; }
  var r = ICS.apply(items);
  renderAll();
  var msg = r.added > 0
    ? (label ? label + '에서 ' : '') + '일정 ' + r.added + '건을 가져왔습니다' + (r.skipped ? ' (이미 있는 ' + r.skipped + '건은 건너뜀)' : '')
    : '이미 있는 일정 ' + r.skipped + '건뿐이라 새로 더한 일정이 없습니다';
  toast(msg);
  if (!$('#settingsBack').hidden) openSettings();
  return r;
}
function handleICSFile(file) {
  if (!file) return;
  var fr = new FileReader();
  fr.onload = function () { importICSText(String(fr.result || ''), file.name); };
  fr.onerror = function () { toast('파일을 읽지 못했습니다'); };
  fr.readAsText(file);
}

/* ── JSON 백업 · 복원 ─────────────────────────── */
function exportJSON() {
  loadAtts().then(function (atts) {
    var jobs = atts.map(function (a) {
      return blobToB64(a.blob).then(function (d) {
        return { id: a.id, eventId: a.eventId, name: a.name, type: a.type, size: a.size, kind: a.kind, createdAt: a.createdAt, data: d };
      }).catch(function () { return null; });
    });
    return Promise.all(jobs).then(function (files) {
      var payload = {
        app: 'yongwoo-schedule', name: 'YW 3D일정표', version: 2,
        exportedAt: new Date().toISOString(), events: S.events, files: files.filter(Boolean)
      };
      var blob = new Blob([JSON.stringify(payload)], { type: 'application/json' });
      downloadBlob(blob, safeName('YW3D일정표-백업-' + todayYMD()) + '.json');
      toast('백업 파일을 내려받았습니다');
    });
  });
}
function handleRestoreFile(file) {
  if (!file) return;
  var fr = new FileReader();
  fr.onload = function () {
    var p = null;
    try { p = JSON.parse(String(fr.result)); } catch (e) { p = null; }
    if (!p || p.app !== 'yongwoo-schedule' || !Array.isArray(p.events)) { toast('YW일정표 백업 파일이 아닙니다'); return; }
    askConfirm('백업으로 복원할까요?\n이 기기의 일정 ' + liveEvents().length + '개가 백업 내용 ' + p.events.length + '개로 바뀝니다.', '복원', true).then(function (ok) {
      if (!ok) return;
      var evs = p.events.map(normEvent);
      var files = [];
      (p.files || []).forEach(function (f) {
        if (!f || !f.id || !f.data) return;
        try {
          files.push({
            id: f.id, eventId: f.eventId || '', name: f.name || '첨부파일', type: f.type || '',
            size: Number(f.size) || 0, kind: f.kind || 'file',
            blob: b64ToBlob(f.data, f.type), createdAt: Number(f.createdAt) || Date.now()
          });
        } catch (e) {}
      });
      var keep = {};
      evs.forEach(function (e) { keep[e.id] = 1; });
      var now = Date.now();
      var st = syncState();
      st.deleted = st.deleted || {};
      S.events.forEach(function (o) {
        if (keep[o.id]) return;
        keep[o.id] = 1;
        evs.push(normEvent({ id: o.id, date: o.date, title: o.title, memo: o.memo, color: o.color, createdAt: o.createdAt, updatedAt: now, deletedAt: now, allDay: o.allDay, start: o.start, end: o.end, endDate: o.endDate }));
        st.deleted[o.id] = now;
        attsOf(o.id).forEach(function (a) { st.deleted[a.id] = now; });
      });
      saveSyncState(st);
      S.events = evs;
      saveEvents();
      dbClear('attachments').then(function () { return dbPutMany('attachments', files); }).then(function () {
        return loadAtts();
      }).then(function () {
        return dedupEvents({ render: false });
      }).then(function (d) {
        urlCache.forEach(function (u) { try { URL.revokeObjectURL(u); } catch (e) {} });
        urlCache.clear();
        bumpRev();
        if (window.ScheduleCal) ScheduleCal.markChange();
        renderAll();
        toast(d && d.merged ? '백업으로 복원하고 중복 일정 ' + d.merged + '건을 하나로 합쳤습니다' : '백업으로 복원했습니다');
      });
    });
  };
  fr.readAsText(file);
}

/* ── 이벤트 연결 ──────────────────────────────── */
function bindEvents() {
  $('#seg').addEventListener('click', function (ev) {
    var b = ev.target.closest('.seg-btn');
    if (b) setView(b.getAttribute('data-view'));
  });
  $('#btnSettings').addEventListener('click', openSettings);
  $('#btnPrev').addEventListener('click', function () { shiftPeriod(-1); });
  $('#btnNext').addEventListener('click', function () { shiftPeriod(1); });
  $('#bigDay').addEventListener('click', goToday);
  $('#dateInfo').addEventListener('click', goToday);

  $('#grid').addEventListener('click', function (ev) {
    var c = ev.target.closest('.cell');
    if (c) selectDate(c.getAttribute('data-ds'));
  });
  $('#weekStrip').addEventListener('click', function (ev) {
    var c = ev.target.closest('.wchip');
    if (c) selectDate(c.getAttribute('data-ds'));
  });
  $('#weekList').addEventListener('click', function (ev) {
    var e = ev.target.closest('.wev');
    if (e) { var hit = eventById(e.getAttribute('data-eid')); if (hit) openEditor(hit); return; }
    var d = ev.target.closest('.wdate');
    if (d) selectDate(d.getAttribute('data-ds'));
  });

  $('#agenda').addEventListener('click', function () {
    var evs = eventsOn(S.sel);
    if (!evs.length) { openEditor(null, true); return; }
    if (evs.length === 1) { openEditor(evs[0]); return; }
    openDayList(S.sel);
  });
  $('#btnAdd').addEventListener('click', function () { openEditor(null, true); });

  /* 시트 닫기: 바깥 누르기 · ✕ */
  $$('.sheet-back').forEach(function (back) {
    back.addEventListener('click', function (ev) {
      if (ev.target !== back) return;
      if (back.id === 'confirmBack') { answerConfirm(false); return; }
      if (back.id === 'editorBack') { closeEditor(); return; }
      back.hidden = true;
    });
  });
  $$('[data-close]').forEach(function (b) {
    b.addEventListener('click', function () { closeSheetEl(b.getAttribute('data-close')); });
  });

  /* 편집 시트 */
  $('#edClose').addEventListener('click', closeEditor);
  $('#edCancel').addEventListener('click', closeEditor);
  $('#edSave').addEventListener('click', saveEditor);
  $('#edDelete').addEventListener('click', function () { if (S.ed) deleteEvent(S.ed); });
  $('#edColors').addEventListener('click', function (ev) {
    var b = ev.target.closest('button[data-color]');
    if (!b) return;
    $$('#edColors button').forEach(function (x) { x.classList.toggle('on', x === b); });
  });
  $('#edMulti').addEventListener('change', function () {
    var on = this.checked;
    $('#edEndRow').hidden = !on;
    if (on && !$('#edEnd').value) $('#edEnd').value = $('#edDate').value;
  });
  $('#edDate').addEventListener('change', function () {
    if ($('#edMulti').checked && $('#edEnd').value < this.value) $('#edEnd').value = this.value;
  });
  $('#edAllDay').addEventListener('change', function () {
    $('#edEndTimeRow').hidden = this.checked;
  });

  /* 설정 시트 안의 버튼 */
  $('#settingsBody').addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-act]');
    if (!b) return;
    settingsClick(b.getAttribute('data-act'), b.getAttribute('data-key'));
  });

  /* 하루 목록 시트 */
  $('#dayBody').addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-eid]');
    if (b) {
      var hit = eventById(b.getAttribute('data-eid'));
      if (hit) { closeSheetEl('dayBack'); openEditor(hit); }
      return;
    }
    var a = ev.target.closest('[data-act="dayAdd"]');
    if (a) {
      closeSheetEl('dayBack');
      openEditor({ date: window._dayDs || S.sel }, true);
    }
  });

  /* 확인 */
  $('#confirmNo').addEventListener('click', function () { answerConfirm(false); });
  $('#confirmYes').addEventListener('click', function () { answerConfirm(true); });

  /* 파일 고르기 */
  $('#icsPick').addEventListener('change', function () {
    var f = this.files && this.files[0];
    this.value = '';
    if (f) handleICSFile(f);
  });
  $('#restorePick').addEventListener('change', function () {
    var f = this.files && this.files[0];
    this.value = '';
    if (f) handleRestoreFile(f);
  });

  /* 키보드 */
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape') {
      if (!$('#confirmBack').hidden) { answerConfirm(false); return; }
      if (!$('#editorBack').hidden) { closeEditor(); return; }
      var open = $$('.sheet-back').filter(function (b) { return !b.hidden; });
      if (open.length) { open[open.length - 1].hidden = true; return; }
      return;
    }
    if (!$('#settingsBack').hidden || !$('#editorBack').hidden || !$('#dayBack').hidden || !$('#confirmBack').hidden) return;
    var tag = (ev.target && ev.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA') return;
    if (ev.key === 'ArrowLeft') shiftPeriod(-1);
    else if (ev.key === 'ArrowRight') shiftPeriod(1);
    else if (ev.key === 't' || ev.key === 'T') goToday();
  });
}

/* ── 서비스 워커 · 시작 ───────────────────────── */
function registerSW() {
  if (!('serviceWorker' in navigator)) return;
  if (location.protocol !== 'https:' && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1') return;
  navigator.serviceWorker.register('./sw.js').catch(function (e) { console.warn('서비스 워커 등록 실패', e); });
}

function initApp() {
  buildLunar();
  var p = prefs();
  S.view = (p.view === 'week') ? 'week' : 'month';
  S.sel = parseYMD(p.sel) ? p.sel : todayYMD();
  try {
    var qp = new URLSearchParams(location.search);
    var v = qp.get('view');
    if (v === 'week' || v === 'month') S.view = v;
    var dt = qp.get('date');
    if (parseYMD(dt)) S.sel = dt;
    if (qp.get('today') === '1') S.sel = todayYMD();
  } catch (e) {}
  S.cursor = S.sel;
  loadEvents();
  buildColorRow();
  bindEvents();
  loadAtts()
    .then(function () { return dedupEvents({ render: false }); })
    .catch(function () {})
    .then(function () { renderAll(); });
  renderAll();
  ScheduleDrive.init();
  ScheduleCal.init();
  registerSW();
}
document.addEventListener('DOMContentLoaded', initApp);
