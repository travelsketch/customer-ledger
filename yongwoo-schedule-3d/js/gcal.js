/* ==== gcal.js ==== */
/* ══════════════ 구글 캘린더 양방향 동기화 ══════════════
   primary 캘린더와 YW일정표를 양쪽에서 맞춥니다.
   - 받아오기: 구글 캘린더의 일정을 날짜·시각·제목·장소·설명 그대로 가져오고,
     이미 이 앱에 같은 날짜·제목으로 있는 일정은 새로 만들지 않고 잇습니다(gcalId).
   - 보내기: 앱에서 추가·수정·삭제한 일정은 구글 캘린더에도 그대로 반영합니다.
   - 구글 쪽에서 고치거나 지운 일정도 다음 동기화 때 앱에 반영합니다.
   일정 본문에는 gcalId·gcalEventKey·gcalUpdated·gcalDirty 를 함께 적어 두어
   기기(드라이브 동기화)와 구글 캘린더 사이에서 같은 일정을 두 번 만들지 않습니다. */
var CAL_API = 'https://www.googleapis.com/calendar/v3/calendars/primary/events';
var CAL_TZ = 'Asia/Seoul';
var CAL_FROM = '2025-01-01T00:00:00Z';
var CAL_TO = '2028-12-31T23:59:59Z';
var CAL_FROM_DATE = '2025-01-01';
var CAL_TO_DATE = '2028-12-31';
var KEY_CAL = 'yongwooSchedule.cal.v1';

function calConf() {
  try { return JSON.parse(localStorage.getItem(KEY_CAL)) || {}; } catch (e) { return {}; }
}
function setCalConf(p) {
  var c = calConf();
  for (var k in p) if (Object.prototype.hasOwnProperty.call(p, k)) c[k] = p[k];
  try { localStorage.setItem(KEY_CAL, JSON.stringify(c)); } catch (e) {}
}
function hmMinutes(t) {
  var m = /^(\d{1,2}):(\d{2})$/.exec(String(t || ''));
  return m ? Number(m[1]) * 60 + Number(m[2]) : -1;
}
function minutesHM(n) {
  n = ((Math.round(n) % 1440) + 1440) % 1440;
  return pad2(Math.floor(n / 60)) + ':' + pad2(n % 60);
}
/* RFC3339 시각 → 한국 시각의 날짜·HH:MM */
function kstParts(iso) {
  var d = new Date(String(iso || ''));
  if (isNaN(d.getTime())) return null;
  var k = new Date(d.getTime() + 9 * 3600 * 1000);
  return {
    date: k.getUTCFullYear() + '-' + pad2(k.getUTCMonth() + 1) + '-' + pad2(k.getUTCDate()),
    hm: pad2(k.getUTCHours()) + ':' + pad2(k.getUTCMinutes())
  };
}
function calNormTitle(s) { return String(s || '').replace(/\s+/g, ' ').trim().toLowerCase(); }
function calMemoOf(it) {
  var parts = [];
  if (it && it.location) parts.push('📍 ' + String(it.location).trim());
  if (it && it.description) parts.push(String(it.description).replace(/\r\n/g, '\n').trim());
  return parts.filter(function (s) { return !!s; }).join('\n\n');
}
/* 앱 메모 → 구글 장소·설명 ('📍 장소' 첫 줄은 장소로 되돌립니다) */
function calSplitMemo(memo) {
  var text = String(memo || '').replace(/\r\n/g, '\n');
  var out = { location: '', description: text.trim() };
  var m = /^📍[ \t]*(.+?)(\n|$)/.exec(text);
  if (m) {
    out.location = m[1].trim();
    out.description = text.slice(m[0].length).replace(/^\n+/, '').trim();
  }
  return out;
}
/* 구글 일정 → 앱 일정 모양 */
function calToLocal(it) {
  if (!it || !it.id) return null;
  var s = it.start || {}, e = it.end || {};
  var out = {
    title: String(it.summary || '').slice(0, 200),
    memo: calMemoOf(it),
    gcalId: String(it.id),
    gcalEventKey: it.recurringEventId ? (String(it.recurringEventId) + ':' + String((it.originalStartTime && (it.originalStartTime.date || it.originalStartTime.dateTime)) || '')) : '',
    gcalUpdated: String(it.updated || '')
  };
  if (s.date) {
    out.allDay = true;
    out.date = String(s.date);
    out.start = ''; out.end = '';
    var lastDay = e.date ? addDays(String(e.date), -1) : '';
    out.endDate = (lastDay && lastDay > out.date) ? lastDay : '';
  } else if (s.dateTime) {
    var a = kstParts(s.dateTime), b = e.dateTime ? kstParts(e.dateTime) : null;
    if (!a) return null;
    out.allDay = false;
    out.date = a.date;
    out.start = a.hm;
    out.endDate = '';
    out.end = '';
    if (b) {
      if (b.date === a.date) {
        out.end = b.hm;
      } else if (b.hm === '00:00' && b.date === addDays(a.date, 1)) {
        /* 자정에 끝나는 일정은 그날 23:59로 적어 다음 날로 번지지 않게 합니다 */
        out.end = '23:59';
      } else if (b.date > a.date) {
        out.endDate = b.date;
        out.end = b.hm;
      } else {
        out.end = b.hm;
      }
    }
  } else {
    return null;
  }
  if (out.endDate && out.endDate < out.date) out.endDate = '';
  return out;
}
/* 앱 일정 → 구글에 보낼 본문 */
function calToGcal(e) {
  var body = {};
  var mm = calSplitMemo(e.memo);
  body.summary = String(e.title || '').slice(0, 200) || '(제목 없음)';
  if (mm.description) body.description = mm.description; else body.description = '';
  if (mm.location) body.location = mm.location;
  if (e.allDay) {
    body.start = { date: e.date };
    body.end = { date: addDays(e.endDate && e.endDate > e.date ? e.endDate : e.date, 1) };
  } else {
    var st = /^\d{1,2}:\d{2}$/.test(e.start || '') ? e.start : '09:00';
    var startMin = hmMinutes(st);
    if (startMin < 0) { st = '09:00'; startMin = 540; }
    var endDate = (e.endDate && e.endDate > e.date) ? e.endDate : e.date;
    var et = /^\d{1,2}:\d{2}$/.test(e.end || '') ? e.end : '';
    var endMin = et ? hmMinutes(et) : -1;
    if (endDate === e.date && (endMin < 0 || endMin <= startMin)) {
      et = minutesHM(startMin + 60);
      if (hmMinutes(et) <= startMin) endDate = addDays(e.date, 1);   /* 23:30 + 1시간 → 다음 날 */
    } else if (endMin < 0) {
      et = '23:59';
    }
    body.start = { dateTime: e.date + 'T' + st + ':00+09:00', timeZone: CAL_TZ };
    body.end = { dateTime: endDate + 'T' + et + ':00+09:00', timeZone: CAL_TZ };
  }
  return body;
}

function createCalendarSync(opt) {
  opt = opt || {};
  var running = null;
  var timer = null;
  var status = 'off';        // off | syncing | on | auth | error | offline
  var note = '';
  var perm = false;          // 캘린더 권한이 모자람(403 insufficientPermissions)
  var lastList = [];         // 마지막으로 받아온 구글 일정(중복 확인용)
  var lastRun = 0;           // 자동 동기화가 너무 자주 돌지 않도록

  function conf() { return calConf(); }
  function ago(t) {
    if (!t) return '';
    var d = Date.now() - t;
    if (d < 60000) return '방금';
    if (d < 3600000) return Math.floor(d / 60000) + '분 전';
    if (d < 86400000) return Math.floor(d / 3600000) + '시간 전';
    return Math.floor(d / 86400000) + '일 전';
  }
  function isOn() { return !!(window.ScheduleDrive && ScheduleDrive.isOn()); }
  function setStatus(s, msg) {
    status = s;
    if (msg !== undefined) note = msg;
    paint();
  }
  function paint() {
    try { if (opt.onStatus) opt.onStatus(status, note); } catch (e) {}
  }
  function label() {
    if (!isOn()) return '미연결';
    if (perm) return '캘린더 권한 필요';
    if (running) return '동기화 중…';
    if (status === 'offline') return '오프라인';
    if (status === 'auth') return '연결 확인 필요';
    if (status === 'error') return '동기화 오류';
    var t = Number(conf().lastSyncAt) || 0;
    return t ? '연결됨 · ' + ago(t) + ' 동기화' : '연결됨 · 동기화 대기';
  }

  function calError(res, body) {
    var e = new Error('http-' + res.status);
    e.status = res.status;
    try {
      var j = JSON.parse(body || '{}');
      var er = (j.error && j.error.errors && j.error.errors[0]) || {};
      if (er.reason) e.reason = String(er.reason);
      if (er.message) e.detail = String(er.message);
      else if (j.error && j.error.status) e.reason = e.reason || String(j.error.status);
    } catch (x) {}
    return e;
  }
  function isPermError(err) {
    var r = String((err && err.reason) || '');
    var m = String((err && err.detail) || '') + ' ' + String((err && err.message) || '');
    return r === 'insufficientPermissions' || r === 'ACCESS_TOKEN_SCOPE_INSUFFICIENT' ||
      /insufficient/i.test(r) || /insufficient authentication scopes/i.test(m);
  }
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
  function api(url, o, retried) {
    o = o || {};
    o.headers = o.headers || {};
    return GoogleAuth.ensure(false).then(function (tk) {
      o.headers.Authorization = 'Bearer ' + tk;
      return timeoutFetch(url, o);
    }).then(function (res) {
      if (res.status === 401 && !retried) {
        GoogleAuth.invalidate();
        return api(url, o, true);
      }
      if (res.status === 403) {
        return res.text().then(function (t) { throw calError(res, t); });
      }
      return res;
    });
  }
  function needJson(res) {
    if (!res.ok) {
      return res.text().then(function (t) { throw calError(res, t); });
    }
    return res.json().catch(function () { return {}; });
  }

  /* ── 받아오기 ─────────────────────────────────────── */
  function list() {
    var items = [];
    var pageToken = '';
    var guard = 0;
    function step() {
      var url = CAL_API + '?timeMin=' + encodeURIComponent(CAL_FROM) +
        '&timeMax=' + encodeURIComponent(CAL_TO) +
        '&singleEvents=true&orderBy=startTime&maxResults=2500&showDeleted=false' +
        (pageToken ? '&pageToken=' + encodeURIComponent(pageToken) : '');
      return api(url, { method: 'GET' }).then(needJson).then(function (j) {
        (j.items || []).forEach(function (it) { items.push(it); });
        pageToken = j.nextPageToken || '';
        guard++;
        if (pageToken && guard < 20) return step();
        return { items: items, complete: !pageToken };
      });
    }
    return step();
  }
  function aliasOwner(id) {
    if (!id) return null;
    for (var i = 0; i < S.events.length; i++) {
      var e = S.events[i];
      if (e.deletedAt) continue;
      if (e.gcalAliasIds && e.gcalAliasIds.indexOf(id) >= 0) return e;
    }
    return null;
  }
  /* 같은 날 같은 일정인지 — 제목의 공백·쉼표 뒤 시각/장소·지역 접두사 차이는 같은 일정으로,
     사람 이름·진료과·차수·시각이 다르면 다른 일정으로 봅니다(dedup.js). */
  function findTwin(mapped) {
    if (!mapped || !mapped.title) return null;
    var found = null;
    for (var i = 0; i < S.events.length; i++) {
      var e = S.events[i];
      if (e.deletedAt) continue;
      if (e.gcalId && e.gcalId === mapped.gcalId) continue;
      if (!dedupSameDay(e, mapped)) continue;
      if (!dedupSim(e, mapped)) continue;
      if (!found || dedupScore(e) > dedupScore(found)) found = e;
    }
    return found;
  }
  function applyFields(local, mapped, merge) {
    var now = Date.now();
    local.title = mapped.title || local.title || '';
    if (merge && local.memo) {
      /* 이 앱에 적어 둔 메모가 있으면 지키고, 구글 쪽 설명은 뒤에 덧붙입니다 */
      if (mapped.memo && String(local.memo).indexOf(String(mapped.memo)) < 0) {
        local.memo = String(local.memo).trim() + '\n\n' + String(mapped.memo).trim();
      }
    } else {
      local.memo = mapped.memo || '';
    }
    local.date = mapped.date;
    local.endDate = mapped.endDate || '';
    local.allDay = !!mapped.allDay;
    local.start = mapped.allDay ? '' : (mapped.start || '');
    local.end = mapped.allDay ? '' : (mapped.end || '');
    local.gcalId = mapped.gcalId;
    local.gcalEventKey = mapped.gcalEventKey || '';
    local.gcalUpdated = mapped.gcalUpdated || '';
    local.gcalDirty = 0;
    local.updatedAt = now;
  }
  function newLocal(mapped) {
    var now = Date.now();
    var e = normEvent({
      id: uid(), date: mapped.date, endDate: mapped.endDate, allDay: mapped.allDay,
      start: mapped.start, end: mapped.end, title: mapped.title, memo: mapped.memo,
      color: 'blue', createdAt: now, updatedAt: now
    });
    e.gcalId = mapped.gcalId;
    e.gcalEventKey = mapped.gcalEventKey || '';
    e.gcalUpdated = mapped.gcalUpdated || '';
    e.gcalDirty = 0;
    S.events.push(e);
    return e;
  }
  function pull(items, complete) {
    var changed = false, links = false, created = 0, updated = 0;
    var byId = {};
    S.events.forEach(function (e) {
      if (!e.gcalId) return;
      if (!byId[e.gcalId] || (byId[e.gcalId].deletedAt && !e.deletedAt)) byId[e.gcalId] = e;
    });
    var seen = {};
    (items || []).forEach(function (it) {
      if (!it || !it.id || it.status === 'cancelled') return;
      seen[it.id] = 1;            /* 목록에 있으면 지워진 것이 아님 */
      var mapped = calToLocal(it);
      if (!mapped || !mapped.date) return;
      if (mapped.date < CAL_FROM_DATE || mapped.date > CAL_TO_DATE) return;
      var local = byId[it.id] || aliasOwner(it.id);
      if (local) {
        if (local.deletedAt) return;
        if (local.gcalId !== String(it.id) && local.gcalAliasIds && local.gcalAliasIds.indexOf(String(it.id)) >= 0) return;   /* 합쳐 둔 다른 일정 */
        if (Number(local.gcalDirty) > 0) return;      /* 이 기기의 수정이 아직 올라가는 중 */
        if (String(it.updated || '') === String(local.gcalUpdated || '')) return;
        applyFields(local, mapped, false);
        changed = true; updated++;
        return;
      }
      var twin = findTwin(mapped);
      if (twin) {
        if (twin.gcalId && twin.gcalId !== mapped.gcalId) {
          /* 구글에 같은 일정이 두 건 — 앱에는 한 건만 보이고, 다른 건은 별칭으로 기억합니다. */
          if (String(mapped.gcalUpdated || '') > String(twin.gcalUpdated || '')) {
            if (twin.gcalAliasIds.indexOf(twin.gcalId) < 0) twin.gcalAliasIds.push(twin.gcalId);
            applyFields(twin, mapped, true);     /* 구글에서 더 최근에 정리한 제목·시각을 씁니다 */
          } else if (twin.gcalAliasIds.indexOf(mapped.gcalId) < 0) {
            twin.gcalAliasIds.push(mapped.gcalId);
          }
        } else {
          applyFields(twin, mapped, true);
        }
        byId[it.id] = twin;
        links = true; changed = true;
        return;
      }
      var made = newLocal(mapped);
      byId[it.id] = made;
      created++; changed = true;
    });
    /* 구글에서 지운 일정 반영 — 목록을 끝까지 받아온 경우에만 */
    var removed = 0;
    if (complete) {
      var gone = [];
      S.events.forEach(function (e) {
        if (!e.gcalId || e.deletedAt) return;
        if (e.date < CAL_FROM_DATE || e.date > CAL_TO_DATE) return;
        if (Number(e.gcalDirty) > 0) return;
        if (seen[e.gcalId]) return;
        /* 합쳐 둔 다른 구글 일정이 목록에 있으면 지워진 것이 아닙니다 */
        if ((e.gcalAliasIds || []).some(function (id) { return !!seen[id]; })) return;
        gone.push(e);
      });
      var linkedLive = S.events.filter(function (e) { return e.gcalId && !e.deletedAt; }).length;
      if (gone.length > 20 && gone.length > linkedLive / 2) {
        /* 구글 쪽 목록을 잘못 읽었을 수 있으니 한꺼번에 지우지 않습니다 */
        note = 'delete-guard';
      } else {
        var now = Date.now();
        gone.forEach(function (e) {
          e.deletedAt = now; e.updatedAt = now; e.gcalDirty = 0;
        });
        removed = gone.length;
        if (removed) changed = true;
      }
    }
    return { changed: changed, links: links, created: created, updated: updated, removed: removed };
  }

  /* ── 보내기 ───────────────────────────────────────── */
  function post(body) {
    return api(CAL_API + '?sendUpdates=none', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json; charset=UTF-8' },
      body: JSON.stringify(body)
    }).then(needJson);
  }
  function patch(id, body) {
    return api(CAL_API + '/' + encodeURIComponent(id) + '?sendUpdates=none', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json; charset=UTF-8' },
      body: JSON.stringify(body)
    }).then(needJson);
  }
  function remove(id) {
    return api(CAL_API + '/' + encodeURIComponent(id) + '?sendUpdates=none', { method: 'DELETE' }).then(function (res) {
      if (res.status === 404 || res.status === 410) return true;   /* 이미 지워짐 */
      if (!res.ok) return res.text().then(function (t) { throw calError(res, t); });
      return true;
    });
  }
  function push() {
    var queue = S.events.filter(function (e) { return Number(e.gcalDirty) > 0; });
    var i = 0, changed = false, done = 0;
    function step() {
      if (i >= queue.length) return Promise.resolve({ changed: changed, sent: done });
      var e = queue[i++];
      if (Number(e.gcalDirty) <= 0) return step();
      if (queue.length > 1) setStatus('syncing', '일정 ' + (i) + '/' + queue.length + ' 올리는 중');
      var p;
      if (e.deletedAt) {
        p = (e.gcalId ? remove(e.gcalId) : Promise.resolve(true)).then(function () {
          e.gcalDirty = 0; e.gcalEventKey = ''; changed = true; done++;
        });
      } else if (e.gcalId) {
        p = patch(e.gcalId, calToGcal(e)).then(function (j) {
          e.gcalId = String((j && j.id) || e.gcalId);
          e.gcalUpdated = String((j && j.updated) || '');
          e.gcalDirty = 0; changed = true; done++;
        }, function (err) {
          if (err && err.status === 404) {
            e.gcalId = ''; e.gcalUpdated = '';
            return post(calToGcal(e)).then(function (j) {
              e.gcalId = String((j && j.id) || '');
              e.gcalUpdated = String((j && j.updated) || '');
              e.gcalDirty = 0; changed = true; done++;
            });
          }
          throw err;
        });
      } else {
        p = post(calToGcal(e)).then(function (j) {
          e.gcalId = String((j && j.id) || '');
          e.gcalEventKey = j && j.recurringEventId ? String(j.recurringEventId) : '';
          e.gcalUpdated = String((j && j.updated) || '');
          e.gcalDirty = 0; changed = true; done++;
        });
      }
      /* 한 건이라도 올라갔으면 바로 기기에 적어 둡니다(중간에 끊겨도 두 번 만들지 않도록) */
      return p.then(function () { saveEvents(); return step(); });
    }
    return step();
  }

  /* ── 한 번의 동기화 ───────────────────────────────── */
  function run() {
    var res = { changed: false, links: false, dedup: 0 };
    return list().then(function (r) {
      lastList = r.items || [];
      var m = pull(lastList, r.complete);
      res.changed = m.changed; res.links = m.links;
      /* 받아온 일정까지 포함해 같은 일정이 두 줄이면 하나로 합칩니다 */
      return dedupEvents({ render: false }).then(function (d) {
        res.dedup = Number(d && d.merged) || 0;
        if (res.dedup) res.changed = true;
        return push();
      }, function () { return push(); });
    }).then(function (p) {
      res.changed = res.changed || p.changed;
      saveEvents();
      if (res.changed || res.links) {
        bumpRev();
        renderAll();
      }
      perm = false;
      setCalConf({ lastSyncAt: Date.now() });
      setStatus('on');
      return true;
    }).catch(function (err) {
      saveEvents();
      throw err;
    });
  }
  function sync(manual) {
    if (running) return running;
    if (!isOn()) { paint(); return Promise.resolve(false); }
    if (!navigator.onLine) { setStatus('offline'); return Promise.resolve(false); }
    var dirty = S.events.some(function (e) { return Number(e.gcalDirty) > 0; });
    if (!manual && !dirty && Date.now() - lastRun < 12000) { paint(); return Promise.resolve(true); }
    lastRun = Date.now();
    function attempt(fresh) {
      return run().catch(function (err) {
        if (isPermError(err)) {
          perm = true;
          if (manual && !fresh) {
            /* 사용자가 직접 누른 동기화일 때만 권한 창을 다시 띄웁니다 */
            toast('캘린더 권한을 다시 허용해 주세요');
            return GoogleAuth.consent().then(function () {
              perm = false;
              return attempt(true);
            });
          }
        }
        throw err;
      });
    }
    running = attempt(false).then(function (ok) {
      running = null;
      setStatus('on');
      return ok;
    }, function (err) {
      running = null;
      var m = String((err && err.message) || err || '');
      if (isPermError(err)) {
        perm = true;
        setStatus('auth', 'calendar-scope');
        return false;
      }
      if (!navigator.onLine || m === 'offline' || m === 'Failed to fetch' || m === 'Load failed' || m === 'http-0') {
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
  function markChange() {
    if (!isOn()) return;
    if (!navigator.onLine) { setStatus('offline'); return; }
    if (timer) clearTimeout(timer);
    timer = setTimeout(function () { timer = null; sync(false); }, 1500);
  }
  /* 이 기기에만 있고 아직 구글에 없는 일정 */
  function legacy() {
    var out = [];
    S.events.forEach(function (e) {
      if (e.deletedAt || e.gcalId) return;
      if (e.date < CAL_FROM_DATE || e.date > CAL_TO_DATE) return;
      out.push(e);
    });
    return out;
  }
  function legacyCount() { return isOn() ? legacy().length : 0; }
  /* 기존 일정을 구글 캘린더로 한 번에 올립니다(사용자가 확인한 뒤에만 호출). */
  function uploadLegacy() {
    if (running) return running;
    if (!isOn()) return Promise.resolve(0);
    if (!navigator.onLine) { setStatus('offline'); return Promise.resolve(0); }
    lastRun = Date.now();
    setStatus('syncing');
    running = list().then(function (r) {
      lastList = r.items || [];
      var m = pull(lastList, r.complete);      /* 먼저 받아 와 같은 날짜·제목은 잇습니다 */
      if (m.changed || m.links) { saveEvents(); bumpRev(); renderAll(); }
      var todo = legacy();
      if (!todo.length) return { sent: 0 };
      todo.forEach(function (e) { e.gcalDirty = Date.now(); });
      saveEvents();
      return push().then(function (p) {
        setCalConf({ lastSyncAt: Date.now() });
        return p;
      });
    }).then(function (r) {
      running = null;
      saveEvents();
      bumpRev();
      renderAll();
      perm = false;
      setStatus('on');
      return Number((r && r.sent) || 0);
    }, function (err) {
      running = null;
      saveEvents();
      if (isPermError(err)) { perm = true; setStatus('auth', 'calendar-scope'); }
      else setStatus('error', String((err && err.message) || err));
      return -1;
    });
    return running;
  }
  function consentAgain() {
    if (!navigator.onLine) { setStatus('offline'); return Promise.resolve(false); }
    return GoogleAuth.consent().then(function () {
      perm = false;
      return sync(true);
    }).catch(function (err) {
      setStatus('auth', String((err && err.message) || err));
      return false;
    });
  }
  function init() {
    status = isOn() ? (Number(conf().lastSyncAt) ? 'on' : 'on') : 'off';
    paint();
    window.addEventListener('online', function () { if (isOn()) sync(false); });
    window.addEventListener('offline', function () { if (isOn()) setStatus('offline'); });
    document.addEventListener('visibilitychange', function () { if (!document.hidden && isOn()) sync(false); });
    window.addEventListener('focus', function () { if (isOn() && !document.hidden) sync(false); });
    if (isOn()) setTimeout(function () { sync(false); }, 2600);
  }
  return {
    init: init, sync: sync, markChange: markChange, label: label, refresh: paint,
    status: function () { return status; }, note: function () { return note; }, ago: ago,
    lastSyncAt: function () { return Number(conf().lastSyncAt) || 0; },
    perm: function () { return perm; },
    legacyCount: legacyCount, uploadLegacy: uploadLegacy, consentAgain: consentAgain,
    isOn: isOn,
    /* 시험·점검용 */
    _pull: pull, _push: push, _list: list, _toLocal: calToLocal, _toGcal: calToGcal
  };
}

var ScheduleCal = createCalendarSync({
  onStatus: function () { paintDrive(); }
});
