/* ══════════════ .ics (iCalendar) 내보내기 · 가져오기 ══════════════
   네이버 캘린더 등 다른 캘린더 앱과 일정을 주고받는 표준 iCalendar(RFC 5545) 파일.
   - 내보내기: 앱의 일정을 VEVENT로 만들어 .ics 파일로 내려받습니다.
     네이버 캘린더 → 내 캘린더 → 설정 → 가져오기 로 그 파일을 고르면 바로 들어갑니다.
   - 가져오기: 다른 캘린더에서 내보낸 .ics를 읽어 일정으로 더합니다.
     이미 같은 날짜·시각·제목의 일정이 있으면 두 번 넣지 않습니다. */
var ICS = (function () {
  'use strict';

  function pad(n, w) { n = String(n); while (n.length < w) n = '0' + n; return n; }
  function icsEsc(s) {
    return String(s === undefined || s === null ? '' : s)
      .replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,')
      .replace(/\r\n/g, '\\n').replace(/\n/g, '\\n').replace(/\r/g, '\\n');
  }
  function icsUnesc(s) {
    return String(s || '').replace(/\\n/gi, '\n').replace(/\\,/g, ',').replace(/\\;/g, ';').replace(/\\\\/g, '\\');
  }
  function utf8Len(ch) {
    var c = ch.codePointAt(0);
    return c < 0x80 ? 1 : (c < 0x800 ? 2 : (c < 0x10000 ? 3 : 4));
  }
  /* 한 줄이 75바이트를 넘지 않게 접습니다(이어지는 줄은 공백으로 시작). */
  function fold(line) {
    var out = [], cur = '', bytes = 0;
    Array.from(String(line)).forEach(function (ch) {
      var b = utf8Len(ch);
      var limit = out.length ? 74 : 75;
      if (bytes + b > limit) { out.push(cur); cur = ' ' + ch; bytes = 1 + b; }
      else { cur += ch; bytes += b; }
    });
    out.push(cur);
    return out.join('\r\n');
  }
  function stampUTC(ms) {
    var d = new Date(Number(ms) || Date.now());
    return d.getUTCFullYear() + pad(d.getUTCMonth() + 1, 2) + pad(d.getUTCDate(), 2) + 'T' +
      pad(d.getUTCHours(), 2) + pad(d.getUTCMinutes(), 2) + pad(d.getUTCSeconds(), 2) + 'Z';
  }
  function compact(ds) { return String(ds || '').replace(/-/g, ''); }
  function hmCompact(t) { var m = /^(\d{1,2}):(\d{2})$/.exec(String(t || '')); return m ? pad(m[1], 2) + m[2] + '00' : ''; }
  function addMinutesHM(t, mins) {
    var m = /^(\d{1,2}):(\d{2})$/.exec(String(t || ''));
    var v = (m ? Number(m[1]) * 60 + Number(m[2]) : 540) + mins;
    v = ((v % 1440) + 1440) % 1440;
    return pad(Math.floor(v / 60), 2) + ':' + pad(v % 60, 2);
  }

  function veventLines(e, dtstamp) {
    var id = String(e.id || '').replace(/[^A-Za-z0-9_-]/g, '');
    var L = [];
    L.push('BEGIN:VEVENT');
    L.push('UID:yw3d-' + id + '@yongwoo-schedule');
    L.push('DTSTAMP:' + dtstamp);
    L.push('LAST-MODIFIED:' + stampUTC(Number(e.updatedAt) || Number(e.createdAt) || Date.now()));
    L.push('SEQUENCE:0');
    L.push('SUMMARY:' + icsEsc(e.title || '(제목 없음)'));

    var memo = String(e.memo || '').replace(/\r\n/g, '\n');
    var location = '';
    var mm = /^📍[ \t]*(.+?)(\n|$)/.exec(memo);
    if (mm) { location = mm[1].trim(); memo = memo.slice(mm[0].length).replace(/^\n+/, ''); }
    if (location) L.push('LOCATION:' + icsEsc(location));
    if (memo.trim()) L.push('DESCRIPTION:' + icsEsc(memo.trim()));

    if (e.allDay) {
      var endEx = addDaysICS(e.endDate && e.endDate > e.date ? e.endDate : e.date, 1);
      L.push('DTSTART;VALUE=DATE:' + compact(e.date));
      L.push('DTEND;VALUE=DATE:' + compact(endEx));
    } else {
      var st = /^\d{1,2}:\d{2}$/.test(e.start || '') ? e.start : '09:00';
      var stHm = hmCompact(st);
      var endDate = (e.endDate && e.endDate > e.date) ? e.endDate : e.date;
      var et = /^\d{1,2}:\d{2}$/.test(e.end || '') ? e.end : '';
      var etHm;
      if (!et) { etHm = hmCompact(addMinutesHM(st, 60)); }
      else if (endDate === e.date && et <= st) {
        etHm = hmCompact(addMinutesHM(st, 60));
        if (addMinutesHM(st, 60) <= st) endDate = addDaysICS(e.date, 1);
      } else { etHm = hmCompact(et); }
      L.push('DTSTART;TZID=Asia/Seoul:' + compact(e.date) + 'T' + stHm);
      L.push('DTEND;TZID=Asia/Seoul:' + compact(endDate) + 'T' + etHm);
    }
    L.push('STATUS:CONFIRMED');
    L.push('TRANSP:OPAQUE');
    if (e.color) L.push('X-YW-COLOR:' + String(e.color).replace(/[^a-z]/g, ''));
    L.push('END:VEVENT');
    return L;
  }
  function addDaysICS(ds, n) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(ds || ''));
    if (!m) return ds;
    var d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + n));
    return d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1, 2) + '-' + pad(d.getUTCDate(), 2);
  }

  /* 일정 목록 → .ics 글자 */
  function build(events, opt) {
    opt = opt || {};
    var now = Date.now();
    var dtstamp = stampUTC(now);
    var L = [];
    L.push('BEGIN:VCALENDAR');
    L.push('VERSION:2.0');
    L.push('PRODID:-//YW 3D일정표//Yongwoo Schedule 3D//KO');
    L.push('CALSCALE:GREGORIAN');
    L.push('METHOD:PUBLISH');
    L.push('X-WR-CALNAME:' + icsEsc(opt.calName || 'YW 3D일정표'));
    L.push('X-WR-TIMEZONE:Asia/Seoul');
    L.push('BEGIN:VTIMEZONE');
    L.push('TZID:Asia/Seoul');
    L.push('BEGIN:STANDARD');
    L.push('DTSTART:19700101T000000');
    L.push('TZOFFSETFROM:+0900');
    L.push('TZOFFSETTO:+0900');
    L.push('TZNAME:KST');
    L.push('END:STANDARD');
    L.push('END:VTIMEZONE');
    var list = (events || []).filter(function (e) { return e && !e.deletedAt && e.date; });
    list.sort(function (a, b) {
      var ka = (a.date || '') + ' ' + (a.allDay ? '00:00' : (a.start || '00:00'));
      var kb = (b.date || '') + ' ' + (b.allDay ? '00:00' : (b.start || '00:00'));
      return ka < kb ? -1 : (ka > kb ? 1 : 0);
    });
    list.forEach(function (e) { L = L.concat(veventLines(e, dtstamp)); });
    L.push('END:VCALENDAR');
    return L.map(fold).join('\r\n') + '\r\n';
  }

  /* ── 가져오기 ─────────────────────────────────── */
  function unfold(text) {
    var raw = String(text || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
    var out = [];
    raw.forEach(function (ln) {
      if ((ln.charAt(0) === ' ' || ln.charAt(0) === '\t') && out.length) out[out.length - 1] += ln.slice(1);
      else out.push(ln);
    });
    return out;
  }
  /* 'NAME;P1=v1;P2=v2:값' → { name, params:{...}, value } */
  function parseLine(ln) {
    var i = 0, q = false;
    for (; i < ln.length; i++) {
      var c = ln.charAt(i);
      if (c === '"') q = !q;
      else if (c === ':' && !q) break;
    }
    if (i >= ln.length) return null;
    var head = ln.slice(0, i), value = ln.slice(i + 1);
    var parts = [], cur = '', q2 = false;
    for (var k = 0; k < head.length; k++) {
      var ch = head.charAt(k);
      if (ch === '"') { q2 = !q2; continue; }
      if (ch === ';' && !q2) { parts.push(cur); cur = ''; continue; }
      cur += ch;
    }
    parts.push(cur);
    var name = parts.shift().toUpperCase();
    var params = {};
    parts.forEach(function (p) {
      var eq = p.indexOf('=');
      if (eq > 0) params[p.slice(0, eq).toUpperCase()] = p.slice(eq + 1);
    });
    return { name: name, params: params, value: value };
  }
  function tzOffsetMs(tz, utcGuessMs) {
    /* Intl로 그 시간대의 UTC 오프셋(분)을 구한다 */
    try {
      var d = new Date(utcGuessMs);
      var f = new Intl.DateTimeFormat('en-US', { timeZone: tz, hour12: false,
        year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
      var p = {};
      f.formatToParts(d).forEach(function (x) { p[x.type] = x.value; });
      var asUTC = Date.UTC(Number(p.year), Number(p.month) - 1, Number(p.day), Number(p.hour) % 24, Number(p.minute), Number(p.second));
      return asUTC - utcGuessMs;
    } catch (e) { return 0; }
  }
  /* 날짜·시각 값 → { date:'YYYY-MM-DD', hm:'HH:MM'|'', allDay:bool } */
  function parseDT(value, params) {
    var v = String(value || '').trim();
    var m = /^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$/.exec(v);
    if (!m) {
      var m2 = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?/.exec(v);
      if (!m2) return null;
      m = [m2[0], m2[1], m2[2], m2[3], m2[4], m2[5], m2[6], m2[7]];
    }
    var y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
    var isDateOnly = !m[4] || (params && String(params.VALUE || '').toUpperCase() === 'DATE');
    if (isDateOnly) return { date: m[1] + '-' + m[2] + '-' + m[3], hm: '', allDay: true };
    var hh = Number(m[4]), mi = Number(m[5]), ss = Number(m[6] || 0);
    var tz = params && params.TZID ? String(params.TZID).replace(/^"|"$/g, '') : '';
    if (m[7] === 'Z') {
      /* UTC → 한국 시각 */
      var utc = Date.UTC(y, mo - 1, d, hh, mi, ss);
      var k = new Date(utc + 9 * 3600 * 1000);
      return {
        date: k.getUTCFullYear() + '-' + pad(k.getUTCMonth() + 1, 2) + '-' + pad(k.getUTCDate(), 2),
        hm: pad(k.getUTCHours(), 2) + ':' + pad(k.getUTCMinutes(), 2), allDay: false
      };
    }
    if (tz && !/^Asia\/Seoul$|^Asia\/Pyongyang$/i.test(tz)) {
      /* 다른 시간대(TZID) → 한국 시각으로 */
      var guess = Date.UTC(y, mo - 1, d, hh, mi, ss);
      var off = tzOffsetMs(tz, guess);            /* 그 시간대 벽시계 = UTC + off */
      var utcMs = guess - off;                      /* 실제 UTC */
      var kk = new Date(utcMs + 9 * 3600 * 1000);
      return {
        date: kk.getUTCFullYear() + '-' + pad(kk.getUTCMonth() + 1, 2) + '-' + pad(kk.getUTCDate(), 2),
        hm: pad(kk.getUTCHours(), 2) + ':' + pad(kk.getUTCMinutes(), 2), allDay: false
      };
    }
    return { date: m[1] + '-' + m[2] + '-' + m[3], hm: pad(hh, 2) + ':' + pad(mi, 2), allDay: false };
  }

  /* .ics 글자 → 일정 배열 */
  function parse(text) {
    var lines = unfold(text);
    var out = [], cur = null, skipDepth = 0;
    for (var i = 0; i < lines.length; i++) {
      var ln = lines[i];
      var up = ln.trim().toUpperCase();
      if (up === 'BEGIN:VEVENT') { cur = {}; skipDepth = 0; continue; }
      if (up === 'END:VEVENT') {
        if (cur) {
          var it = toItem(cur);
          if (it) out.push(it);
        }
        cur = null; continue;
      }
      if (!cur) continue;
      if (up.indexOf('BEGIN:VALARM') === 0) { skipDepth++; continue; }
      if (up.indexOf('END:VALARM') === 0) { if (skipDepth > 0) skipDepth--; continue; }
      if (skipDepth > 0) continue;
      var p = parseLine(ln);
      if (!p) continue;
      if (p.name === 'SUMMARY') cur.summary = icsUnesc(p.value);
      else if (p.name === 'DESCRIPTION') cur.description = icsUnesc(p.value);
      else if (p.name === 'LOCATION') cur.location = icsUnesc(p.value);
      else if (p.name === 'UID') cur.uid = p.value;
      else if (p.name === 'DTSTART') cur.dtstart = parseDT(p.value, p.params);
      else if (p.name === 'DTEND') cur.dtend = parseDT(p.value, p.params);
      else if (p.name === 'RECURRENCE-ID') cur.recurrenceId = p.value;
      else if (p.name === 'RRULE') cur.rrule = p.value;
      else if (p.name === 'X-YW-COLOR') cur.color = String(p.value || '').trim();
      else if (p.name === 'STATUS') cur.status = String(p.value || '').trim().toUpperCase();
    }
    return out;
  }

  function toItem(c) {
    if (!c.dtstart || !c.dtstart.date) return null;
    if (c.status === 'CANCELLED') return null;
    var it = {
      uid: String(c.uid || ''), title: String(c.summary || '').replace(/\s+/g, ' ').trim(),
      date: c.dtstart.date, endDate: '', allDay: !!c.dtstart.allDay,
      start: c.dtstart.hm || '', end: '', memo: '', color: /^(blue|green|orange|red|purple|gray)$/.test(c.color || '') ? c.color : ''
    };
    if (!it.title) it.title = '(제목 없음)';
    var memoParts = [];
    if (c.location) memoParts.push('📍 ' + String(c.location).trim());
    if (c.description) memoParts.push(String(c.description).replace(/\r\n/g, '\n').trim());
    it.memo = memoParts.filter(Boolean).join('\n\n');
    var end = c.dtend;
    if (end && end.date) {
      if (it.allDay) {
        if (end.allDay) {
          var last = addDaysICS(end.date, -1);
          if (last > it.date) it.endDate = last;
        } else if (end.date > it.date) {
          it.endDate = end.date;
        }
      } else {
        if (end.date === it.date) {
          if (end.hm && end.hm > it.start) it.end = end.hm;
        } else if (end.hm === '00:00' && end.date === addDaysICS(it.date, 1)) {
          it.end = '23:59';
        } else if (end.date > it.date) {
          it.endDate = end.date;
          it.end = end.hm || '23:59';
        }
      }
    }
    if (c.recurrenceId) it.recurrenceId = String(c.recurrenceId);
    if (c.rrule) it.rrule = String(c.rrule);
    return it;
  }

  function normTitle(s) { return String(s || '').replace(/\s+/g, ' ').trim().toLowerCase(); }
  function sameAs(a, b) {
    if (!a || !b) return false;
    if (a.date !== b.date) return false;
    if (!!a.allDay !== !!b.allDay) return false;
    if (String(a.start || '') !== String(b.start || '')) return false;
    if (String(a.endDate || '') !== String(b.endDate || '')) return false;
    if (String(a.end || '') !== String(b.end || '')) return false;
    return normTitle(a.title) === normTitle(b.title);
  }

  /* 가져온 일정을 이 기기 일정에 더한다. opt.now 로 시각을 고정할 수 있음(시험용).
     같은 날짜·시각·제목의 일정이 이미 있으면 건너뛴다. */
  function apply(items, opt) {
    opt = opt || {};
    var now = Number(opt.now) || Date.now();
    var added = 0, skipped = 0, repeating = 0;
    (items || []).forEach(function (it) {
      if (!it || !parseYMD(it.date)) { skipped++; return; }
      var dup = S.events.some(function (e) { return !e.deletedAt && sameAs(e, it); });
      if (dup) { skipped++; if (it.rrule) repeating++; return; }
      var ev = normEvent({
        id: uid(), date: it.date, endDate: it.endDate || '', allDay: !!it.allDay,
        start: it.allDay ? '' : it.start, end: it.allDay ? '' : it.end,
        title: it.title, memo: it.memo || '', color: it.color || 'blue',
        createdAt: now, updatedAt: now
      });
      ev.gcalDirty = now;     /* 구글 캘린더를 연결해 두었다면 구글에도 함께 올라가게 */
      S.events.push(ev);
      added++;
      if (it.rrule) repeating++;
    });
    if (added > 0) {
      saveEvents();
      bumpRev();
      if (window.ScheduleCal) ScheduleCal.markChange();
    }
    return { total: (items || []).length, added: added, skipped: skipped, repeating: repeating };
  }

  return { build: build, parse: parse, apply: apply, fold: fold, stampUTC: stampUTC, _parseDT: parseDT };
})();
