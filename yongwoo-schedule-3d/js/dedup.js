/* ==== dedup.js ==== */
/* ══════════════ 중복 일정 자동 통합 ══════════════
   같은 일정이 두 줄로 보이는 것을 막습니다.
   - 같은 gcalId(구글 캘린더 일정)를 가진 일정이 여러 개면 하나로 합칩니다.
   - 같은 날짜에서 제목이 실질적으로 같은 일정(공백·쉼표 뒤 시각/장소·'재부' 같은
     지역 접두사·괄호만 다른 경우)도 하나로 합칩니다.
   - 다만 교차하지 않는 고유명사(사람 이름·진료과·차수)나 시각이 서로 다르면
     다른 일정으로 보고 절대 합치지 않습니다.
   합칠 때는 구글 캘린더에 이어진 쪽(최신 제목·시각)을 남기고, 남지 않은 쪽의
   메모·사진·파일은 남는 쪽으로 옮겨 잃지 않게 합니다. 구글 캘린더의 일정 자체는
   지우지 않습니다(앱 표기만 하나로). */
var KEY_DEDUP = 'yongwooSchedule.dedup.v1';
var DEDUP_REGION = ['재부', '부산', '경남', '경북', '서울', '대구', '울산', '창원', '김해', '양산',
  '진주', '밀양', '남해', '설천면', '설천', '수도권'];
/* 제목 끝에 덧붙는 정도의 말 — 이 말만 더 있으면 같은 일정으로 봅니다 */
var DEDUP_SOFT = ['모임', '정기모임', '송년모임', '신년모임', '총회', '회의', '행사', '일정', '약속',
  '방문', '미팅', '상담', '교육', '세미나', '설명회', '간담회', '회식', '야유회', '체육대회', '정기'];
var DEDUP_DEPT = ['내과', '외과', '소아청소년과', '소아과', '산부인과', '정형외과', '신경외과', '신경과',
  '순환기내과', '내분비내과', '소화기내과', '호흡기내과', '신장내과', '혈액종양내과', '감염내과',
  '류마티스내과', '재활의학과', '정신건강의학과', '정신과', '피부과', '안과', '이비인후과', '비뇨기과',
  '치과', '방사선종양학과', '마취통증의학과', '가정의학과', '응급의학과', '영상의학과', '병리과',
  '진단검사의학과', '건강검진'];
var DEDUP_ROLE = ['교수', '원장', '과장', '사장', '대표', '회장', '팀장', '이사', '목사', '박사', '선생',
  '실장', '부장', '차장', '소장', '전무', '상무', '대리', '변호사', '세무사', '노무사', '회계사', '선교사'];
var DEDUP_SURNAME = {};
'김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노하곽성차주우구민진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉'
  .split('').forEach(function (c) { DEDUP_SURNAME[c] = 1; });
/* 사람 이름으로 잘못 알아보기 쉬운 낱말 */
var DEDUP_WORD = {};
['사무실', '사무국', '사무소', '보험료', '보험금', '자동차', '회의실', '출장비', '관리비', '급여일',
  '카드값', '건강검진', '종합검진', '정기검진', '상담실', '강당', '공원', '시장', '은행', '병원',
  '약국', '주차장', '기차역', '공항', '학교', '교회', '성당', '센터', '지점', '본부', '지부', '지사',
  '고객님', '가족', '부부', '아들', '딸', '어머니', '아버지', '장모', '장인', '조카', '손자', '손녀',
  '예약', '결제', '납입', '입금', '출금', '계약', '청약', '갱신', '만기', '해지', '상담', '방문',
  '송년회', '신년회', '향우회', '동우회', '동창회', '동호회', '회식', '모임', '총회', '정기총회', '야유회',
  '설명회', '간담회', '세미나', '교육', '행사', '일정', '약속', '미팅', '방문', '인사회', '송년모임']
  .forEach(function (w) { DEDUP_WORD[w] = 1; });

function dedupNormText(s) {
  s = String(s === undefined || s === null ? '' : s);
  try { if (s.normalize) s = s.normalize('NFKC'); } catch (e) {}
  return s.toLowerCase();
}
function dedupTakeTimes(s) {
  var out = [];
  var re = /(?:오전|오후|아침|점심|저녁|밤)?\s*(\d{1,2})\s*(?::\s*(\d{2})|시\s*(\d{1,2})?\s*분?)/g;
  var m;
  while ((m = re.exec(s))) {
    var h = Number(m[1]);
    var mi = m[2] !== undefined ? Number(m[2]) : (m[3] !== undefined ? Number(m[3]) : 0);
    if (h >= 0 && h <= 24 && mi >= 0 && mi < 60) out.push(h * 60 + mi);
  }
  return out;
}
function dedupStripTimes(s) {
  return String(s)
    .replace(/(?:오전|오후|아침|점심|저녁|밤)?\s*\d{1,2}\s*(?::\s*\d{2}|시\s*\d{1,2}?\s*분?)/g, ' ')
    .replace(/\d{4}\s*[-./년]\s*\d{1,2}\s*[-./월]\s*\d{1,2}\s*일?/g, ' ')
    .replace(/\d{1,2}\s*월\s*\d{1,2}\s*일/g, ' ')
    .replace(/\d{1,2}\s*\/\s*\d{1,2}/g, ' ');
}
function dedupStripRegion(s) {
  var guard = 0, changed = true;
  while (changed && guard++ < 4) {
    changed = false;
    for (var i = 0; i < DEDUP_REGION.length; i++) {
      var p = DEDUP_REGION[i];
      if (s.indexOf(p) === 0 && s.length > p.length + 1) {
        s = s.slice(p.length).replace(/^[\s\-·_,]+/, '');
        changed = true;
        break;
      }
    }
  }
  return s;
}
/* 제목 → 비교용 핵심 제목. 쉼표 뒤(시각·장소)와 괄호는 부가정보로 봅니다. */
function dedupInfo(title) {
  var t = dedupNormText(title);
  t = t.replace(/\([^)]*\)|\[[^\]]*\]|\{[^}]*\}|<[^>]*>/g, ' ')
       .replace(/[「」『』“”"'’‘]/g, ' ');
  var segs = t.split(/[,;、]+/);
  var head = segs.shift() || '';
  var tail = segs.join(' ');
  var times = dedupTakeTimes(head).concat(dedupTakeTimes(tail));
  head = dedupStripTimes(head);
  head = dedupStripRegion(head.trim());
  head = head.replace(/[^0-9a-z가-힣]+/g, ' ').replace(/\s+/g, ' ').trim();
  var tokens = head ? head.split(' ') : [];
  return { core: head, compact: head.replace(/ /g, ''), tokens: tokens, times: times };
}
function dedupIsDept(t) { return DEDUP_DEPT.indexOf(t) >= 0; }
function dedupIsName(t) {
  if (!/^[가-힣]{2,4}$/.test(t)) return false;
  if (DEDUP_WORD[t] || DEDUP_SOFT.indexOf(t) >= 0 || DEDUP_REGION.indexOf(t) >= 0) return false;
  if (DEDUP_DEPT.indexOf(t) >= 0 || DEDUP_ROLE.indexOf(t) >= 0) return false;
  return !!DEDUP_SURNAME[t.charAt(0)];
}
function dedupNames(tokens) {
  var out = [];
  tokens.forEach(function (t, i) {
    var m = /^([가-힣]{2,4})(교수|원장|과장|사장|대표|회장|팀장|이사|목사|박사|선생|실장|부장|차장|소장|전무|상무|대리|변호사|세무사|노무사|회계사)$/.exec(t);
    if (m) { out.push(m[1]); return; }
    if (DEDUP_ROLE.indexOf(t) >= 0 && i > 0 && /^[가-힣]{2,4}$/.test(tokens[i - 1])) { out.push(tokens[i - 1]); return; }
    if (dedupIsName(t)) out.push(t);
  });
  return out;
}
/* 서로 다른 일정이라고 확신할 수 있는 경우 */
function dedupClash(a, b, A, B) {
  if (!A) A = dedupInfo(a && a.title);
  if (!B) B = dedupInfo(b && b.title);
  /* 적어 둔 시각이 서로 다르면 다른 약속으로 봅니다.
     다만 한쪽 제목에 적힌 시각이 다른 쪽 시각과 같으면, 예전에 적어 둔 때를 잘못 넣은
     같은 일정으로 보고 합칩니다 (예: 08:00 으로 저장된 '○○식, 17:30, △△호텔' ↔ 17:30 구글 일정). */
  if (!a.allDay && !b.allDay && a.start && b.start && hmMinutes(a.start) >= 0 && hmMinutes(b.start) >= 0) {
    var sa = hmMinutes(a.start), sb = hmMinutes(b.start);
    if (Math.abs(sa - sb) > 30) {
      var explained = A.times.some(function (t) { return Math.abs(t - sb) <= 30; }) ||
        B.times.some(function (t) { return Math.abs(t - sa) <= 30; });
      if (!explained) return true;
    }
  }
  /* 제목 속 시각이 서로 다르면(둘 다 적혀 있을 때) 다른 약속으로 봅니다 */
  if (A.times.length && B.times.length && Math.abs(A.times[0] - B.times[0]) > 30) return true;
  /* 진료과·사람 이름이 다르면 절대 합치지 않습니다 */
  var dA = A.tokens.filter(dedupIsDept), dB = B.tokens.filter(dedupIsDept);
  if (dA.length && dB.length && dA.join('|') !== dB.join('|')) return true;
  var nA = dedupNames(A.tokens), nB = dedupNames(B.tokens);
  if (nA.length && nB.length && nA.join('|') !== nB.join('|')) {
    /* 서로 다른 사람 이름이 하나씩 있으면 다른 일정입니다 */
    var onlyNA = nA.filter(function (t) { return nB.indexOf(t) < 0; });
    var onlyNB = nB.filter(function (t) { return nA.indexOf(t) < 0; });
    if (onlyNA.length && onlyNB.length) return true;
  }
  /* 1차·2차처럼 차수가 다르면 다른 일정 */
  var cA = A.tokens.filter(function (t) { return /^\d+(차|일차|회|번)$/.test(t); });
  var cB = B.tokens.filter(function (t) { return /^\d+(차|일차|회|번)$/.test(t); });
  if (cA.length && cB.length && cA.join('|') !== cB.join('|')) return true;
  return false;
}
function dedupSameDay(a, b) {
  if (!a || !b) return false;
  if (!a.date || a.date !== b.date) return false;
  return String(a.endDate || '') === String(b.endDate || '');
}
/* 두 일정의 제목이 실질적으로 같은지 */
function dedupSim(a, b) {
  var A = dedupInfo(a && a.title), B = dedupInfo(b && b.title);
  if (!A.compact || !B.compact) return false;
  if (dedupClash(a, b, A, B)) return false;
  if (A.compact === B.compact) return true;
  var s = A.compact.length <= B.compact.length ? A : B;
  var l = s === A ? B : A;
  /* 한쪽 핵심 제목이 다른 쪽에 들어 있고, 남는 말이 '모임' 정도면 같은 일정 */
  if (s.compact.length >= 4 && l.compact.indexOf(s.compact) >= 0 && s.compact.length / l.compact.length >= 0.5) {
    var extra = l.tokens.filter(function (t) { return s.tokens.indexOf(t) < 0; });
    if (extra.length && extra.every(function (t) { return DEDUP_SOFT.indexOf(t) >= 0 || /^\d+$/.test(t); })) return true;
  }
  /* 핵심 단어 2개 이상이 겹치고, 짧은 쪽 낱말의 3분의 2 이상이 같으면 같은 일정
     (다만 서로 다른 낱말이 남으면 '모임' 같은 덧붙는 말일 때만) */
  var unmatched = A.tokens.filter(function (t) { return B.tokens.indexOf(t) < 0; })
    .concat(B.tokens.filter(function (t) { return A.tokens.indexOf(t) < 0; }));
  if (unmatched.length && !unmatched.every(function (t) { return DEDUP_SOFT.indexOf(t) >= 0 || /^\d+$/.test(t); })) return false;
  var shared = A.tokens.filter(function (t) { return B.tokens.indexOf(t) >= 0; });
  var minN = Math.min(A.tokens.length, B.tokens.length);
  if (shared.length >= 2 && minN && shared.length / minN >= 0.67) {
    var minChars = Math.min(A.compact.length, B.compact.length);
    if (minChars && shared.join('').length / minChars >= 0.6) return true;
  }
  return false;
}

/* ── 합치기 ─────────────────────────────────────────── */
function dedupAttCount(id) {
  var n = 0;
  S.atts.forEach(function (a) { if (a.eventId === id) n++; });
  return n;
}
/* 남길 일정 고르기 — 구글 캘린더에 이어진 쪽 → 사진·파일이 많은 쪽 → 메모가 긴 쪽 */
function dedupScore(e) {
  if (!e) return -1;
  var s = e.gcalId ? 1000 : 0;
  s += Math.min(dedupAttCount(e.id), 9) * 20;
  var memo = String(e.memo || '').trim();
  if (memo) s += 10 + Math.min(memo.length, 300) / 30;
  if (e.color && e.color !== 'blue') s += 2;
  return s;
}
function dedupMoveAtts(fromId, toId, moved) {
  if (!fromId || !toId || fromId === toId) return;
  S.atts.forEach(function (a) {
    if (a.eventId === fromId) { a.eventId = toId; if (moved) moved.push(a); }
  });
}
/* keep 을 남기고 drop 을 합쳐 넣은 뒤 drop 을 지운 표시로 */
function dedupMergeInto(keep, drop, moved) {
  var now = Date.now();
  var keepCal = !!keep.gcalId, dropCal = !!drop.gcalId;
  keep.gcalAliasIds = (keep.gcalAliasIds || []).slice();
  (drop.gcalAliasIds || []).forEach(function (id) {
    if (id && id !== keep.gcalId && keep.gcalAliasIds.indexOf(id) < 0) keep.gcalAliasIds.push(id);
  });
  var takeDrop = false;
  if (!keepCal && dropCal) takeDrop = true;
  else if (keepCal && dropCal && keep.gcalId !== drop.gcalId) {
    if (keep.gcalAliasIds.indexOf(drop.gcalId) < 0) keep.gcalAliasIds.push(drop.gcalId);
    if (String(drop.gcalUpdated || '') > String(keep.gcalUpdated || '')) takeDrop = true;
  }
  if (takeDrop) {
    if (drop.title) keep.title = drop.title;
    keep.date = drop.date;
    keep.endDate = drop.endDate || '';
    keep.allDay = !!drop.allDay;
    keep.start = drop.allDay ? '' : (drop.start || '');
    keep.end = drop.allDay ? '' : (drop.end || '');
    if (!keepCal) {
      keep.gcalId = drop.gcalId || '';
      keep.gcalEventKey = drop.gcalEventKey || '';
      keep.gcalUpdated = drop.gcalUpdated || '';
    } else {
      keep.gcalUpdated = drop.gcalUpdated || keep.gcalUpdated;
    }
  }
  /* 메모는 어느 쪽도 잃지 않게 합칩니다 */
  var km = String(keep.memo || ''), dm = String(drop.memo || '');
  if (dm.trim()) {
    if (!km.trim()) keep.memo = dm;
    else if (km.indexOf(dm) < 0 && dm.indexOf(km) < 0) keep.memo = km.replace(/\s+$/, '') + '\n\n' + dm.trim();
    else if (dm.length > km.length && dm.indexOf(km) >= 0) keep.memo = dm;
  }
  if ((!keep.color || keep.color === 'blue') && drop.color && drop.color !== 'blue') keep.color = drop.color;
  keep.createdAt = Math.min(Number(keep.createdAt) || now, Number(drop.createdAt) || now);
  keep.updatedAt = Math.max(Number(keep.updatedAt) || 0, Number(drop.updatedAt) || 0, now);
  /* 남지 않는 쪽에 아직 올리지 못한 수정이 있었으면, 합친 내용을 대신 올립니다 */
  if (Number(drop.gcalDirty) > 0) keep.gcalDirty = Number(keep.gcalDirty) || Number(drop.gcalDirty) || now;
  drop.gcalDirty = 0;
  dedupMoveAtts(drop.id, keep.id, moved);
  drop.deletedAt = now;
  drop.updatedAt = now;
  return keep;
}
function dedupState() {
  try { return JSON.parse(localStorage.getItem(KEY_DEDUP)) || {}; } catch (e) { return {}; }
}
function dedupSaveState(patch) {
  var st = dedupState();
  for (var k in patch) if (Object.prototype.hasOwnProperty.call(patch, k)) st[k] = patch[k];
  try { localStorage.setItem(KEY_DEDUP, JSON.stringify(st)); } catch (e) {}
  return st;
}
function dedupWhen(t) {
  if (!t) return '';
  var d = new Date(t);
  return pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
}
function dedupSummary() {
  var st = dedupState();
  if (!st.lastAt) return '아직 정리한 적이 없습니다. 중복이 보이면 눌러 주세요.';
  return '마지막 정리 ' + dedupWhen(st.lastAt) + ' · ' + (Number(st.lastMerged) || 0) + '건 통합 (모두 ' + (Number(st.total) || 0) + '건)';
}
/* 중복 일정을 찾아 하나로 통합합니다. opt.render=false 이면 화면은 그리지 않습니다. */
function dedupEvents(opt) {
  opt = opt || {};
  var merged = 0;
  var moved = [];
  function mergePair(keep, drop) {
    /* 지금 편집 중인 일정은 합치지 않고 그대로 둡니다 */
    if (S.ed && (S.ed.id === drop.id || S.ed.id === keep.id)) return false;
    dedupMergeInto(keep, drop, moved);
    merged++;
    return true;
  }
  /* 1) 같은 gcalId 를 가진 일정 */
  var byG = {};
  S.events.forEach(function (e) {
    if (!e.deletedAt && e.gcalId) (byG[e.gcalId] = byG[e.gcalId] || []).push(e);
  });
  Object.keys(byG).forEach(function (g) {
    var list = byG[g];
    if (list.length < 2) return;
    list.sort(function (a, b) {
      return dedupScore(b) - dedupScore(a) || (Number(b.updatedAt) || 0) - (Number(a.updatedAt) || 0);
    });
    for (var i = 1; i < list.length; i++) mergePair(list[0], list[i]);
  });
  /* 2) 같은 날짜의 실질적으로 같은 제목 — 합칠 수 있는 동안 몇 번 더 돌립니다 */
  for (var pass = 0; pass < 3; pass++) {
    var before = merged;
    var byDate = {};
    S.events.forEach(function (e) {
      if (!e.deletedAt) (byDate[e.date] = byDate[e.date] || []).push(e);
    });
    Object.keys(byDate).forEach(function (ds) {
      var list = byDate[ds].slice().sort(function (a, b) {
        return dedupScore(b) - dedupScore(a) || (Number(b.updatedAt) || 0) - (Number(a.updatedAt) || 0);
      });
      for (var i = 0; i < list.length; i++) {
        if (list[i].deletedAt) continue;
        for (var j = i + 1; j < list.length; j++) {
          if (list[j].deletedAt) continue;
          if (!dedupSameDay(list[i], list[j])) continue;
          if (!dedupSim(list[i], list[j])) continue;
          mergePair(list[i], list[j]);
        }
      }
    });
    if (merged === before) break;
  }
  if (!merged) {
    return Promise.resolve({ merged: 0, moved: 0 });
  }
  saveEvents();
  var job = moved.length ? dbPutMany('attachments', moved) : Promise.resolve();
  return job.catch(function () {}).then(function () {
    dedupSaveState({ lastAt: Date.now(), lastMerged: merged, total: (Number(dedupState().total) || 0) + merged });
    if (opt.bump !== false) {
      try { bumpRev(); } catch (e) {}
    }
    if (opt.render !== false && typeof renderAll === 'function') {
      try { renderAll(); } catch (e) {}
    }
    return { merged: merged, moved: moved.length };
  });
}
