/* ==== core.js ==== */
'use strict';
/* ═══════════════════════════════════════════════════════════════
   YW일정표2.0 — 매일 일정·체크와 일간·주간·월간·연간 일정표 (단일 파일 PWA)
   일정은 이 기기의 localStorage, 사진·파일은 IndexedDB 에 저장되고
   원하면 구글 드라이브 앱 전용 공간(appDataFolder)으로 PC·폰이 자동으로
   맞춰집니다. 음력은 한국천문연구원(KASI) 월력요항 표로 계산합니다.
   ═══════════════════════════════════════════════════════════════ */

var APP_NAME = 'YW일정표2.0';
var APP_VERSION = '2.0.5';
var DB_NAME = 'yongwoo-schedule';
var DB_VER = 1;
var KEY_EV = 'yongwooSchedule.events.v1';
var KEY_SYNC = 'yongwooSchedule.sync.v1';
var KEY_PREF = 'yongwooSchedule.pref.v1';
var SYNC_FILE = 'yongwoo-schedule-sync.json';
var DRIVE_DEFAULT_CLIENT_ID = '91800638138-023926bb7buaaqi853kdire6j29plj8o.apps.googleusercontent.com';
var MAX_ONE = 8 * 1024 * 1024;
var MAX_ALL = 30 * 1024 * 1024;

var COLORS = [
  { id: 'blue', name: '파랑', c: '#1b6fd0' },
  { id: 'green', name: '초록', c: '#0f8a4a' },
  { id: 'orange', name: '주황', c: '#d9760a' },
  { id: 'red', name: '빨강', c: '#c53030' },
  { id: 'purple', name: '보라', c: '#7b3fbf' },
  { id: 'gray', name: '회색', c: '#5f6b78' }
];
var WEEK_KO = ['일', '월', '화', '수', '목', '금', '토'];

var $ = function (sel, root) { return (root || document).querySelector(sel); };
var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

function esc(s) {
  return String(s === undefined || s === null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function pad2(n) { return String(n).padStart(2, '0'); }
function uid() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }
function clamp(n, a, b) { return Math.max(a, Math.min(b, n)); }

/* ── 날짜 ─────────────────────────────────────────────── */
function ymd(d) { return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
function parseYMD(s) {
  var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || ''));
  if (!m) return null;
  var d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  if (d.getFullYear() !== Number(m[1]) || d.getMonth() !== Number(m[2]) - 1 || d.getDate() !== Number(m[3])) return null;
  return d;
}
function todayYMD() { return ymd(new Date()); }
function addDays(s, n) {
  var d = parseYMD(s) || new Date();
  return ymd(new Date(d.getFullYear(), d.getMonth(), d.getDate() + n));
}
function dayDiff(a, b) {
  var A = parseYMD(a), B = parseYMD(b);
  if (!A || !B) return 0;
  return Math.round((B - A) / 86400000);
}
function startOfWeek(s) { var d = parseYMD(s) || new Date(); return addDays(s, -d.getDay()); }
function wdOf(s) { var d = parseYMD(s); return d ? d.getDay() : 0; }
function fmtMD(s) { var d = parseYMD(s); return d ? (d.getMonth() + 1) + '.' + d.getDate() + '.' : ''; }
function fmtLongDate(s) {
  var d = parseYMD(s);
  if (!d) return '';
  return d.getFullYear() + '년 ' + (d.getMonth() + 1) + '월 ' + d.getDate() + '일';
}
function fmtTime(t) {
  var m = /^(\d{1,2}):(\d{2})$/.exec(String(t || ''));
  if (!m) return '';
  var h = Number(m[1]), mi = Number(m[2]);
  var ap = h < 12 ? '오전' : '오후';
  var hh = h % 12; if (hh === 0) hh = 12;
  return ap + ' ' + hh + ':' + pad2(mi);
}
function fmtSize(b) {
  b = Number(b) || 0;
  if (b < 1024) return b + 'B';
  if (b < 1024 * 1024) return (b / 1024).toFixed(0) + 'KB';
  return (b / 1024 / 1024).toFixed(1) + 'MB';
}

/* ── 음력 표 (1900~2100, 윤달 포함) ─────────────────────
   한 해에 한 값. 비트 구성(표준 lunarInfo):
     bit16        윤달 길이(1=30일, 0=29일)
     bits15..4    정월~12월 길이(m월은 0x10000>>m 자리, 1=30일)
     bits3..0     윤달이 있는 달(0이면 윤달 없음)
   1900~2050년은 YW일정표2.0이 쓰던 한국천문연구원(KASI) 월력요항 표를
   같은 뜻으로 옮긴 것이고, 2051~2100년은 같은 표준 음력 표를 이어 붙였습니다. */
var LUNAR_Y0 = 1900;
var LUNAR_Y1 = 2100;
var LUNAR_INFO = [
  19416, 19168, 42352, 21717, 53856, 55632, 91476, 22176, 39632, 21970,
  19168, 42422, 42192, 53840, 55957, 46416, 22176, 44450, 38352, 19383,
  18864, 42160, 46261, 27280, 44352, 47956, 11104, 38320, 21362, 18800,
  25958, 58528, 59984, 92821, 23376, 11104, 101091, 37600, 116951, 51536,
  54432, 120998, 46736, 22224, 75188, 9680, 37584, 53938, 43344, 54615,
  46240, 46416, 87381, 19888, 9648, 99699, 21168, 43448, 26960, 27296,
  44710, 43856, 19296, 43748, 42352, 21104, 29283, 55632, 27479, 22176,
  39632, 19925, 19168, 42208, 54484, 53840, 54680, 46400, 54944, 103846,
  38320, 18864, 43444, 42160, 45690, 27216, 27968, 46934, 11104, 38320,
  19317, 18800, 25776, 29859, 59984, 28056, 23248, 11104, 38629, 37600,
  51552, 59732, 54432, 55888, 30034, 22208, 43959, 9680, 37584, 51893,
  43344, 46240, 111779, 46416, 21977, 19360, 42416, 21877, 21168, 43344,
  47444, 27296, 44368, 27474, 19296, 42726, 42352, 21104, 27237, 55600,
  23200, 46755, 38608, 19195, 19168, 42192, 118998, 53840, 54560, 56645,
  46752, 38608, 21938, 18864, 42359, 42160, 45648, 111189, 27968, 44448,
  101219, 84835, 37744, 18936, 18800, 25776, 92326, 59984, 27296, 108228,
  43744, 37600, 53987, 51552, 54615, 54432, 55888, 23893, 22176, 42704,
  21972, 21200, 43448, 43344, 46240, 46758, 44368, 21920, 43940, 42416,
  21168, 45683, 26928, 29495, 27296, 44368, 84821, 19296, 42352, 21732,
  53600, 59752, 54560, 55968, 92838, 22224, 19168, 43476, 41680, 53584,
  62034
];

var LUNAR_MONTHS = null;      // [{y,m,leap,start(일서수),days}]
var LUNAR_FIRST = 0;          // 1900-01-31 의 일서수
var LUNAR_LAST = 0;

function ordOf(y, m, d) { return Math.round(Date.UTC(y, m - 1, d) / 86400000); }
function ordOfYMD(s) { var d = parseYMD(s); return d ? ordOf(d.getFullYear(), d.getMonth() + 1, d.getDate()) : NaN; }
function ymdOfOrd(n) {
  var d = new Date(n * 86400000);
  return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate());
}
function lunarData(y) {
  var i = y - LUNAR_Y0;
  if (i < 0 || i >= LUNAR_INFO.length) return null;
  return LUNAR_INFO[i];
}
function buildLunar() {
  if (LUNAR_MONTHS) return;
  LUNAR_MONTHS = [];
  var start = ordOf(1900, 1, 31);     // 음 1900.1.1
  LUNAR_FIRST = start;
  for (var y = LUNAR_Y0; y <= LUNAR_Y1; y++) {
    var v = lunarData(y);
    if (v === null) break;
    var leap = v & 0xF;
    for (var m = 1; m <= 12; m++) {
      var big = ((v & (0x10000 >> m)) > 0);
      var days = big ? 30 : 29;
      LUNAR_MONTHS.push({ y: y, m: m, leap: false, start: start, days: days });
      start += days;
      if (leap === m) {
        var ldays = (v & 0x10000) ? 30 : 29;
        LUNAR_MONTHS.push({ y: y, m: m, leap: true, start: start, days: ldays });
        start += ldays;
      }
    }
  }
  LUNAR_LAST = start - 1;
}
function lunarOf(dateStr) {
  buildLunar();
  var o = ordOfYMD(dateStr);
  if (!(o >= LUNAR_FIRST && o <= LUNAR_LAST)) return null;
  var lo = 0, hi = LUNAR_MONTHS.length - 1, i = 0;
  while (lo <= hi) {
    var mid = (lo + hi) >> 1;
    if (LUNAR_MONTHS[mid].start <= o) { i = mid; lo = mid + 1; } else { hi = mid - 1; }
  }
  var mm = LUNAR_MONTHS[i];
  return { y: mm.y, m: mm.m, d: o - mm.start + 1, leap: mm.leap };
}
/* 음력 → 양력. 없으면 '' */
function solarOfLunar(y, m, d, leap) {
  buildLunar();
  for (var i = 0; i < LUNAR_MONTHS.length; i++) {
    var mm = LUNAR_MONTHS[i];
    if (mm.y === y && mm.m === m && mm.leap === !!leap) {
      if (d < 1 || d > mm.days) return '';
      return ymdOfOrd(mm.start + d - 1);
    }
  }
  return '';
}
/* 화면 표기: 윤달은 '윤', 초하루는 '음 M.1', 그 밖은 '음 M.D' */
function lunarText(dateStr) {
  var l = lunarOf(dateStr);
  if (!l) return '';
  return '음 ' + (l.leap ? '윤' : '') + l.m + '.' + l.d;
}
/* 칸에 작게 적는 숫자: 음력 1일은 '11.1', 그 밖은 날짜 숫자만 */
function lunarCellLabel(dateStr) {
  var l = lunarOf(dateStr);
  if (!l) return '';
  return l.d === 1 ? ((l.leap ? '윤' : '') + l.m + '.1') : String(l.d);
}
/* 머리글 요약: '음력 11월 22일' (윤달은 '음력 윤6월 3일') */
function lunarLongText(dateStr) {
  var l = lunarOf(dateStr);
  if (!l) return '';
  return '음력 ' + (l.leap ? '윤' : '') + l.m + '월 ' + l.d + '일';
}
function lunarParts(dateStr) {
  var l = lunarOf(dateStr);
  if (!l) return { text: '', first: false, full: false };
  return {
    text: '음 ' + (l.leap ? '윤' : '') + l.m + '.' + l.d,
    first: l.d === 1,
    full: l.d === 15
  };
}

/* ── 24절기 (태양 황경으로 계산, KST) ─────────────────────
   태양의 겉보기 황경이 15°의 배수가 되는 순간이 절기입니다.
   입춘 315°에서 시작해 춘분 0°, 동지 270° 순서입니다.
   계산은 NOAA·Meeus 저정밀 태양 위치식(오차 몇 분)으로 하고,
   외부 표·API 없이 1900~2100년 어느 해든 같은 방식으로 구합니다. */
var SOLAR_TERMS = [
  { lon: 285, name: '소한' }, { lon: 300, name: '대한' }, { lon: 315, name: '입춘' }, { lon: 330, name: '우수' },
  { lon: 345, name: '경칩' }, { lon: 0, name: '춘분' }, { lon: 15, name: '청명' }, { lon: 30, name: '곡우' },
  { lon: 45, name: '입하' }, { lon: 60, name: '소만' }, { lon: 75, name: '망종' }, { lon: 90, name: '하지' },
  { lon: 105, name: '소서' }, { lon: 120, name: '대서' }, { lon: 135, name: '입추' }, { lon: 150, name: '처서' },
  { lon: 165, name: '백로' }, { lon: 180, name: '추분' }, { lon: 195, name: '한로' }, { lon: 210, name: '상강' },
  { lon: 225, name: '입동' }, { lon: 240, name: '소설' }, { lon: 255, name: '대설' }, { lon: 270, name: '동지' }
];
var TERM_CACHE = {};
var KST_OFFSET_MS = 9 * 3600 * 1000;

function solarLonDeg(jd) {
  var T = (jd - 2451545.0) / 36525.0;
  var L0 = 280.46646 + 36000.76983 * T + 0.0003032 * T * T;
  var M = (357.52911 + 35999.05029 * T - 0.0001537 * T * T) * Math.PI / 180;
  var C = (1.914602 - 0.004817 * T - 0.000014 * T * T) * Math.sin(M) +
          (0.019993 - 0.000101 * T) * Math.sin(2 * M) + 0.000289 * Math.sin(3 * M);
  var om = (125.04 - 1934.136 * T) * Math.PI / 180;
  var lam = L0 + C - 0.00569 - 0.00478 * Math.sin(om);
  lam = lam % 360;
  return lam < 0 ? lam + 360 : lam;
}
function jdToKSTYMD(jd) {
  var d = new Date((jd - 2440587.5) * 86400000 + KST_OFFSET_MS);
  return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate());
}
/* 한 해(1월~12월)에 드는 24절기 → { 'YYYY-MM-DD': '동지', ... } */
function solarTermsOf(year) {
  year = Number(year);
  if (TERM_CACHE[year]) return TERM_CACHE[year];
  var out = {};
  var jd0 = (Date.UTC(year, 0, 1) / 86400000) + 2440587.5 - 9 / 24;   /* 1월 1일 0시(KST) */
  var jdEnd = (Date.UTC(year + 1, 0, 8) / 86400000) + 2440587.5;      /* 다음 해 1월 8일 */
  var step = 1;                                                        /* 하루씩 짚어 지나는 절기를 찾음 */
  var prev = solarLonDeg(jd0);
  for (var jd = jd0; jd < jdEnd; jd += step) {
    var cur = solarLonDeg(jd + step);
    for (var i = 0; i < SOLAR_TERMS.length; i++) {
      var t = SOLAR_TERMS[i].lon;
      var d0 = (prev - t + 720) % 360, d1 = (cur - t + 720) % 360;    /* 절기 지난 정도(0~360) */
      if (d0 > 180 && d1 < 180) {                                    /* prev→cur 사이에 t를 지남 */
        var a = jd, b = jd + step;
        for (var k = 0; k < 40; k++) {
          var mid = (a + b) / 2;
          var dm = (solarLonDeg(mid) - t + 720) % 360;
          if (dm < 180) b = mid; else a = mid;
        }
        var ds = jdToKSTYMD(b);
        if (ds.slice(0, 4) === String(year) && !out[ds]) out[ds] = SOLAR_TERMS[i].name;
      }
    }
    prev = cur;
  }
  TERM_CACHE[year] = out;
  return out;
}
function termOf(dateStr) {
  var y = Number(String(dateStr).slice(0, 4));
  if (!y) return '';
  return solarTermsOf(y)[dateStr] || '';
}

/* ── 공휴일 ───────────────────────────────────────────── */
var FIXED_HOL = [
  ['01-01', '신정', false], ['03-01', '삼일절', true], ['05-05', '어린이날', true],
  ['06-06', '현충일', false], ['08-15', '광복절', true], ['10-03', '개천절', true],
  ['10-09', '한글날', true], ['12-25', '기독탄신일', true]
];
/* 선거일·임시공휴일처럼 법정 규칙으로 계산되지 않는 날 (확인된 날만) */
var SPECIAL_HOL = {
  '2024-04-10': '국회의원선거',
  '2025-01-27': '임시공휴일',
  '2025-06-03': '대통령선거',
  '2026-06-03': '지방선거'
};
var HOL_CACHE = {};

function holidaysOf(year) {
  if (HOL_CACHE[year]) return HOL_CACHE[year];
  var out = {};          // 날짜 → 이름
  var count = {};        // 날짜 → 기본 공휴일 개수
  var elig = {};         // 날짜 → 대체공휴일 대상 여부
  function put(ds, name, isEligible) {
    if (!ds || ds.slice(0, 4) !== String(year)) return;
    if (!out[ds]) out[ds] = name;
    count[ds] = (count[ds] || 0) + 1;
    if (isEligible) elig[ds] = true;
  }
  FIXED_HOL.forEach(function (h) {
    put(year + '-' + h[0], h[1], h[2]);
  });
  /* 설날·부처님오신날·추석 — 음력 (해당 양력 연도에 드는 것만) */
  [year - 1, year, year + 1].forEach(function (ly) {
    var seol = solarOfLunar(ly, 1, 1, false);
    if (seol && seol.slice(0, 4) === String(year)) {
      put(addDays(seol, -1), '설날 연휴', true);
      put(seol, '설날', true);
      put(addDays(seol, 1), '설날 연휴', true);
    }
    var bud = solarOfLunar(ly, 4, 8, false);
    if (bud && bud.slice(0, 4) === String(year)) put(bud, '부처님오신날', true);
    var chu = solarOfLunar(ly, 8, 15, false);
    if (chu && chu.slice(0, 4) === String(year)) {
      put(addDays(chu, -1), '추석 연휴', true);
      put(chu, '추석', true);
      put(addDays(chu, 1), '추석 연휴', true);
    }
  });
  Object.keys(SPECIAL_HOL).forEach(function (ds) {
    if (ds.slice(0, 4) === String(year)) put(ds, SPECIAL_HOL[ds], false);
  });

  /* 대체공휴일: 주말(토·일)과 겹치거나 공휴일끼리 겹치면 연휴 묶음 뒤 첫 평일 하루 */
  if (year >= 2023) {
    var dates = Object.keys(out).sort();
    var groups = [], cur = [];
    dates.forEach(function (ds) {
      if (!cur.length) { cur.push(ds); return; }
      if (dayDiff(cur[cur.length - 1], ds) === 1) { cur.push(ds); return; }
      groups.push(cur); cur = [ds];
    });
    if (cur.length) groups.push(cur);

    groups.forEach(function (g) {
      var need = false, hasElig = false;
      g.forEach(function (ds) {
        var w = wdOf(ds);
        if (w === 0 || w === 6) need = true;
        if (count[ds] > 1) need = true;
        if (elig[ds]) hasElig = true;
      });
      if (!need || !hasElig) return;
      var from = addDays(g[g.length - 1], 1);
      for (var i = 0; i < 14; i++) {
        var wd = wdOf(from);
        if (!out[from] && wd !== 0 && wd !== 6) {
          out[from] = '대체공휴일';
          count[from] = 1;
          return;
        }
        from = addDays(from, 1);
      }
    });
  }
  HOL_CACHE[year] = out;
  return out;
}
function holidayOf(dateStr) {
  var y = Number(String(dateStr).slice(0, 4));
  if (!y) return '';
  return holidaysOf(y)[dateStr] || '';
}
