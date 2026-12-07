/* ══════════════════════════════════════════════════════════════════════
   YW 첨부파일 검색 공통 모듈  v1.0.0
   - 앱마다 흩어져 저장된 첨부파일을 한 화면에 모아
     이름 · 유형 · 첨부한 날짜로 찾습니다.
   - 앱은 load() 로 목록만 넘겨 주면 됩니다. (IndexedDB 접근은 앱이 함)
   - 앱마다 파일을 여는 방법이 달라서 onOpen / onSave / onGo 로 넘깁니다.

   쓰는 법:
     <link rel="stylesheet" href="../shared/yw-attachment-search.css">
     <script src="../shared/yw-attachment-search.js"></script>

     YWAttach.open({
       app: 'YW고객관리대장',
       load: function () { return Promise.resolve([
         { id:'f1', name:'청약서.pdf', type:'application/pdf', size:12345,
           addedAt:'2026-12-05T10:00:00.000Z',        // 없으면 아래 date 사용
           date:'2026-12-05',                         // 항목 날짜(대신 쓰임)
           owner: '김○○',                            // 어느 항목에 붙었는지
           ownerSub: '고객',                           // 선택
           ref: { customerId:'...' } }                 // 앱이 쓰는 임의 값
       ]); },
       onOpen: function (item) { ... },   // 없으면 저장(내려받기)로 대체
       onSave: function (item) { ... },   // 없으면 <a download>
       onGo:   function (item) { ... }    // 없으면 '항목' 버튼 숨김
     });

   공개 API:
     YWAttach.open(opts), YWAttach.close(), YWAttach.kindOf(name,type),
     YWAttach.extOf(name), YWAttach.dateOf(v), YWAttach.fmtSize(n),
     YWAttach.fmtDate(v), YWAttach.TYPES
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var VERSION = '1.0.0';

  var RE = {
    image: /\.(png|jpe?g|gif|webp|bmp|heic|heif|avif|tiff?|svg)$/i,
    pdf: /\.pdf$/i,
    sheet: /\.(xlsx?|xlsm|xlsb|csv|tsv|ods|numbers)$/i,
    doc: /\.(hwp|hwpx|docx?|rtf|odt|txt|md|markdown|pptx?|odp|pages)$/i,
    media: /\.(mp4|m4v|mov|webm|avi|mkv|3gp|wmv|mp3|wav|m4a|amr|ogg|oga|flac|aac)$/i,
    zip: /\.(zip|7z|rar|tar|gz|tgz|alz|egg)$/i
  };

  var TYPES = [
    { key: 'all', label: '전체', icon: '📎' },
    { key: 'image', label: '사진', icon: '🖼️' },
    { key: 'pdf', label: 'PDF', icon: '📕' },
    { key: 'doc', label: '문서', icon: '📄' },
    { key: 'sheet', label: '엑셀·표', icon: '📊' },
    { key: 'media', label: '영상·음성', icon: '🎬' },
    { key: 'zip', label: '압축', icon: '🗜️' },
    { key: 'etc', label: '기타', icon: '📦' }
  ];

  function extOf(name) {
    var m = /\.([A-Za-z0-9]{1,8})$/.exec(String(name || '').trim());
    return m ? m[1].toLowerCase() : '';
  }

  /* 파일 이름과 MIME 으로 유형을 정합니다. 이름의 확장자를 더 믿습니다
     (안드로이드에서 .hwp 가 application/octet-stream 으로 오는 일이 많음). */
  function kindOf(name, type) {
    var t = String(type || '').toLowerCase();
    var x = extOf(name);
    var dotted = x ? '.' + x : '';
    if (RE.image.test(dotted) || t.indexOf('image/') === 0) return pick('image', '사진', '🖼️', x || 'IMG');
    if (RE.pdf.test(dotted) || t === 'application/pdf') return pick('pdf', 'PDF', '📕', 'PDF');
    if (RE.sheet.test(dotted) || /spreadsheet|ms-excel|csv/.test(t)) return pick('sheet', '엑셀·표', '📊', (x || 'XLS').toUpperCase());
    if (RE.doc.test(dotted) || /word|hwp|rtf|opendocument|^text\//.test(t)) return pick('doc', '문서', '📄', (x || 'DOC').toUpperCase());
    if (RE.media.test(dotted) || t.indexOf('video/') === 0 || t.indexOf('audio/') === 0) return pick('media', '영상·음성', '🎬', (x || 'MED').toUpperCase());
    if (RE.zip.test(dotted) || /zip|compressed|rar/.test(t)) return pick('zip', '압축', '🗜️', (x || 'ZIP').toUpperCase());
    return pick('etc', '기타', '📦', (x || 'FILE').toUpperCase());
  }
  function pick(key, label, icon, badge) { return { key: key, label: label, icon: icon, badge: badge }; }
  function typeMeta(key) {
    for (var i = 0; i < TYPES.length; i++) if (TYPES[i].key === key) return TYPES[i];
    return TYPES[TYPES.length - 1];
  }

  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function ymd(d) { return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }

  /* ISO 문자열 · epoch(ms) · YYYY-MM-DD 를 모두 'YYYY-MM-DD' 로 */
  function dateOf(v) {
    if (v == null || v === '') return '';
    if (typeof v === 'number' && isFinite(v)) {
      if (v <= 0) return '';
      var dn = new Date(v < 1e12 ? v * 1000 : v);
      return isNaN(dn.getTime()) ? '' : ymd(dn);
    }
    var s = String(v).trim();
    if (!s) return '';
    var m = /^(\d{4})[-.\/](\d{1,2})[-.\/](\d{1,2})/.exec(s);
    if (m) {
      var y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
      if (y >= 1900 && mo >= 1 && mo <= 12 && d >= 1 && d <= 31) return y + '-' + pad2(mo) + '-' + pad2(d);
      return '';
    }
    if (/^\d{4}$/.test(s)) return '';
    var dt = new Date(s);
    return isNaN(dt.getTime()) ? '' : ymd(dt);
  }

  function fmtDate(v) {
    var d = dateOf(v);
    if (!d) return '';
    var p = d.split('-');
    return p[0] + '.' + p[1] + '.' + p[2];
  }

  function fmtSize(n) {
    n = Number(n) || 0;
    if (n <= 0) return '';
    if (n < 1024) return n + 'B';
    if (n < 1024 * 1024) return Math.round(n / 1024) + 'KB';
    return (Math.round(n / 1024 / 1024 * 10) / 10) + 'MB';
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function escRe(s) { return String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  function mark(text, q) {
    var t = String(text == null ? '' : text);
    if (!q) return esc(t);
    try {
      var re = new RegExp('(' + escRe(q) + ')', 'gi');
      return t.split(re).map(function (part, i) {
        return i % 2 ? '<mark>' + esc(part) + '</mark>' : esc(part);
      }).join('');
    } catch (e) { return esc(t); }
  }

  /* ── 상태 ─────────────────────────────────────────────── */
  var S = {
    built: false,
    items: [],
    opts: null,
    q: '',
    kind: 'all',
    from: '',
    to: '',
    sort: 'date',
    loading: false,
    error: ''
  };

  function $(s, root) { return (root || document).querySelector(s); }
  function $$(s, root) { return Array.prototype.slice.call((root || document).querySelectorAll(s)); }

  /* ── 화면 만들기 ──────────────────────────────────────── */
  function build() {
    if (S.built) return;
    S.built = true;
    var back = document.createElement('div');
    back.className = 'ywa-back';
    back.id = 'ywaBack';
    back.hidden = true;
    back.innerHTML =
      '<div class="ywa-panel" role="dialog" aria-modal="true" aria-labelledby="ywaTitle">' +
        '<div class="ywa-head">' +
          '<h2 id="ywaTitle">📎 첨부파일 검색</h2>' +
          '<span class="ywa-app" id="ywaApp"></span>' +
          '<button type="button" class="ywa-x" id="ywaClose" aria-label="닫기">✕</button>' +
        '</div>' +
        '<div class="ywa-body">' +
          '<div class="ywa-search">' +
            '<span class="ywa-mag" aria-hidden="true">🔍</span>' +
            '<input type="search" id="ywaQ" lang="ko" inputmode="search" autocomplete="off" enterkeyhint="search" placeholder="파일 이름으로 찾기 (예: 청약서, 12월, 영수증)">' +
            '<button type="button" class="ywa-qclear" id="ywaQClear" aria-label="검색어 지우기" hidden>✕</button>' +
          '</div>' +
          '<div class="ywa-chips" id="ywaTypes" role="group" aria-label="파일 유형"></div>' +
          '<div class="ywa-dates">' +
            '<span class="ywa-dlabel">📅 첨부한 날짜</span>' +
            '<input type="date" id="ywaFrom" aria-label="시작 날짜">' +
            '<span class="ywa-tilde">~</span>' +
            '<input type="date" id="ywaTo" aria-label="끝 날짜">' +
            '<button type="button" class="ywa-mini" id="ywaDateClear">기간 지우기</button>' +
          '</div>' +
          '<div class="ywa-quick" id="ywaQuick">' +
            '<button type="button" data-range="today">오늘</button>' +
            '<button type="button" data-range="week">이번 주</button>' +
            '<button type="button" data-range="month">이번 달</button>' +
            '<button type="button" data-range="year">올해</button>' +
            '<select id="ywaSort" aria-label="정렬">' +
              '<option value="date">첨부한 날짜순</option>' +
              '<option value="name">이름순</option>' +
              '<option value="kind">유형순</option>' +
            '</select>' +
          '</div>' +
          '<div class="ywa-count" id="ywaCount" role="status"></div>' +
          '<div class="ywa-list" id="ywaList"></div>' +
        '</div>' +
      '</div>';
    document.body.appendChild(back);

    back.addEventListener('click', function (e) {
      if (e.target === back) close();
    });
    $('#ywaClose', back).addEventListener('click', close);

    $('#ywaTypes', back).innerHTML = TYPES.map(function (t) {
      return '<button type="button" class="ywa-chip" data-kind="' + t.key + '" aria-pressed="' +
        (t.key === 'all' ? 'true' : 'false') + '"><span aria-hidden="true">' + t.icon + '</span>' + t.label + '</button>';
    }).join('');
    $('#ywaTypes', back).addEventListener('click', function (e) {
      var b = e.target.closest('[data-kind]');
      if (!b) return;
      S.kind = b.getAttribute('data-kind');
      $$('#ywaTypes .ywa-chip', back).forEach(function (x) {
        x.setAttribute('aria-pressed', String(x.getAttribute('data-kind') === S.kind));
      });
      renderList();
    });

    var q = $('#ywaQ', back);
    q.addEventListener('input', function () {
      S.q = this.value;
      $('#ywaQClear', back).hidden = !S.q;
      renderList();
    });
    $('#ywaQClear', back).addEventListener('click', function () {
      S.q = '';
      q.value = '';
      this.hidden = true;
      renderList();
      q.focus();
    });

    $('#ywaFrom', back).addEventListener('change', function () { S.from = this.value || ''; renderList(); });
    $('#ywaTo', back).addEventListener('change', function () { S.to = this.value || ''; renderList(); });
    $('#ywaDateClear', back).addEventListener('click', function () { setRange('', ''); });

    $('#ywaQuick', back).addEventListener('click', function (e) {
      var b = e.target.closest('[data-range]');
      if (!b) return;
      var r = rangeOf(b.getAttribute('data-range'));
      setRange(r[0], r[1]);
    });
    $('#ywaSort', back).addEventListener('change', function () { S.sort = this.value; renderList(); });

    $('#ywaList', back).addEventListener('click', function (e) {
      var b = e.target.closest('[data-act]');
      if (!b) return;
      var row = b.closest('[data-id]');
      if (!row) return;
      var item = findItem(row.getAttribute('data-id'));
      if (!item) return;
      var act = b.getAttribute('data-act');
      if (act === 'open') doOpen(item);
      else if (act === 'save') doSave(item);
      else if (act === 'go') doGo(item);
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !back.hidden) close();
    });
  }

  function rangeOf(kind) {
    var now = new Date();
    var a, b;
    if (kind === 'today') { a = b = ymd(now); }
    else if (kind === 'week') {
      var day = now.getDay() || 7;               /* 월요일 시작 */
      var mon = new Date(now.getFullYear(), now.getMonth(), now.getDate() - (day - 1));
      var sun = new Date(mon.getFullYear(), mon.getMonth(), mon.getDate() + 6);
      a = ymd(mon); b = ymd(sun);
    } else if (kind === 'month') {
      a = ymd(new Date(now.getFullYear(), now.getMonth(), 1));
      b = ymd(new Date(now.getFullYear(), now.getMonth() + 1, 0));
    } else if (kind === 'year') {
      a = ymd(new Date(now.getFullYear(), 0, 1));
      b = ymd(new Date(now.getFullYear(), 11, 31));
    } else { a = b = ''; }
    return [a, b];
  }

  function setRange(a, b) {
    S.from = a || '';
    S.to = b || '';
    var f = $('#ywaFrom'), t = $('#ywaTo');
    if (f) f.value = S.from;
    if (t) t.value = S.to;
    renderList();
  }

  /* ── 목록 정리 · 걸러내기 ─────────────────────────────── */
  function normalize(raw, i) {
    if (!raw) return null;
    var name = String(raw.name || raw.fileName || '첨부파일');
    var kind = kindOf(name, raw.type || raw.mime);
    var date = dateOf(raw.addedAt) || dateOf(raw.createdAt) || dateOf(raw.date) ||
      dateOf(raw.updatedAt) || dateOf(raw.fallbackDate) || '';
    return {
      id: String(raw.id != null ? raw.id : ('ywa' + i)),
      name: name,
      type: String(raw.type || ''),
      size: Number(raw.size) || 0,
      kinds: kind,
      date: date,
      dateFromFile: !!dateOf(raw.addedAt || raw.createdAt),
      owner: String(raw.owner || ''),
      ownerSub: String(raw.ownerSub || ''),
      ref: raw.ref,
      raw: raw
    };
  }

  function findItem(id) {
    for (var i = 0; i < S.items.length; i++) if (S.items[i].id === id) return S.items[i];
    return null;
  }

  function filtered() {
    var q = S.q.trim().toLowerCase();
    var out = S.items.filter(function (it) {
      if (S.kind !== 'all' && it.kinds.key !== S.kind) return false;
      if (S.from && (!it.date || it.date < S.from)) return false;
      if (S.to && (!it.date || it.date > S.to)) return false;
      if (q && it.name.toLowerCase().indexOf(q) < 0 && it.owner.toLowerCase().indexOf(q) < 0) return false;
      return true;
    });
    out.sort(function (a, b) {
      if (S.sort === 'name') return a.name.localeCompare(b.name, 'ko');
      if (S.sort === 'kind') {
        return a.kinds.label.localeCompare(b.kinds.label, 'ko') || a.name.localeCompare(b.name, 'ko');
      }
      return String(b.date || '').localeCompare(String(a.date || '')) || a.name.localeCompare(b.name, 'ko');
    });
    return out;
  }

  function renderList() {
    var box = $('#ywaList');
    if (!box) return;
    if (S.loading) {
      box.innerHTML = '<p class="ywa-empty">첨부파일을 모으는 중입니다…</p>';
      $('#ywaCount').textContent = '';
      return;
    }
    if (S.error) {
      box.innerHTML = '<p class="ywa-empty">첨부파일을 불러오지 못했습니다.<br><small>' + esc(S.error) + '</small></p>';
      $('#ywaCount').textContent = '';
      return;
    }
    var list = filtered();
    var q = S.q.trim();

    /* 유형별 개수 */
    var counts = { all: S.items.length };
    S.items.forEach(function (it) { counts[it.kinds.key] = (counts[it.kinds.key] || 0) + 1; });
    $$('#ywaTypes .ywa-chip').forEach(function (b) {
      var k = b.getAttribute('data-kind');
      var n = counts[k] || 0;
      var label = typeMeta(k).label;
      b.innerHTML = '<span aria-hidden="true">' + typeMeta(k).icon + '</span>' + label +
        '<small>' + n + '</small>';
      b.classList.toggle('off', !n && k !== 'all');
    });

    var rangeText = (S.from || S.to)
      ? ' · 기간 ' + (S.from ? fmtDate(S.from) : '처음') + ' ~ ' + (S.to ? fmtDate(S.to) : '오늘')
      : '';
    $('#ywaCount').textContent = '첨부 ' + S.items.length + '개 중 ' + list.length + '개' + rangeText;

    if (!S.items.length) {
      box.innerHTML = '<p class="ywa-empty"><b>아직 첨부파일이 없습니다</b>앱에서 사진·PDF·문서를 붙이면 여기에 모입니다.</p>';
      return;
    }
    if (!list.length) {
      box.innerHTML = '<p class="ywa-empty"><b>조건에 맞는 첨부파일이 없습니다</b>이름·유형·날짜를 바꿔 보세요.</p>';
      return;
    }

    var html = list.map(function (it) {
      var k = it.kinds;
      return '<div class="ywa-row" data-id="' + esc(it.id) + '">' +
        '<span class="ywa-ico k-' + k.key + '" aria-hidden="true">' + k.icon + '</span>' +
        '<div class="ywa-main">' +
          '<b class="ywa-nm" title="' + esc(it.name) + '">' + mark(it.name, q) + '</b>' +
          '<span class="ywa-meta"><em class="ywa-badge k-' + k.key + '">' + esc(k.badge) + '</em>' +
            esc(k.label) + (it.size ? ' · ' + fmtSize(it.size) : '') +
            (it.date ? ' · ' + fmtDate(it.date) : '') + '</span>' +
          (it.owner
            ? '<span class="ywa-owner">' + (it.ownerSub ? esc(it.ownerSub) + ' · ' : '') + mark(it.owner, q) + '</span>'
            : '') +
        '</div>' +
        '<div class="ywa-acts">' +
          '<button type="button" data-act="open">열기</button>' +
          '<button type="button" data-act="save">저장</button>' +
          (S.opts && S.opts.onGo ? '<button type="button" data-act="go">항목</button>' : '') +
        '</div>' +
      '</div>';
    }).join('');
    box.innerHTML = html;
  }

  function doOpen(it) {
    if (S.opts && typeof S.opts.onOpen === 'function') { S.opts.onOpen(it); return; }
    doSave(it);
  }
  function doSave(it) {
    if (S.opts && typeof S.opts.onSave === 'function') { S.opts.onSave(it); return; }
    if (S.opts && typeof S.opts.onOpen === 'function') { S.opts.onOpen(it); return; }
    toast('이 앱에서는 파일을 여는 기능이 연결되지 않았습니다.');
  }
  function doGo(it) {
    if (!S.opts || typeof S.opts.onGo !== 'function') return;
    close();
    setTimeout(function () { S.opts.onGo(it); }, 60);
  }

  function toast(msg) {
    var t = $('#ywaToast');
    if (!t) {
      t = document.createElement('div');
      t.id = 'ywaToast';
      t.className = 'ywa-toast';
      document.body.appendChild(t);
    }
    t.textContent = msg;
    t.classList.add('on');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { t.classList.remove('on'); }, 2600);
  }

  /* ── 열기 / 닫기 ──────────────────────────────────────── */
  function open(opts) {
    build();
    S.opts = opts || {};
    S.q = '';
    S.kind = 'all';
    S.from = '';
    S.to = '';
    S.sort = 'date';
    S.error = '';
    S.loading = true;

    var back = $('#ywaBack');
    $('#ywaApp').textContent = S.opts.app || '';
    $('#ywaQ').value = '';
    $('#ywaQClear').hidden = true;
    $('#ywaFrom').value = '';
    $('#ywaTo').value = '';
    $('#ywaSort').value = 'date';
    $$('#ywaTypes .ywa-chip').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-kind') === 'all'));
    });
    $('#ywaList').innerHTML = '<p class="ywa-empty">첨부파일을 모으는 중입니다…</p>';
    $('#ywaCount').textContent = '';
    back.hidden = false;
    document.body.classList.add('ywa-lock');
    try { $('#ywaClose').focus(); } catch (e) {}
    if (global.YWVoice && global.YWVoice.refresh) setTimeout(function () { global.YWVoice.refresh(); }, 120);

    var load = S.opts.load;
    Promise.resolve()
      .then(function () { return typeof load === 'function' ? load() : (load || []); })
      .then(function (list) {
        S.items = (Array.isArray(list) ? list : []).map(normalize).filter(Boolean);
        S.loading = false;
        renderList();
      })
      .catch(function (err) {
        S.items = [];
        S.loading = false;
        S.error = (err && (err.message || err.name)) || '알 수 없는 오류';
        renderList();
      });
  }

  function close() {
    var back = $('#ywaBack');
    if (back) back.hidden = true;
    document.body.classList.remove('ywa-lock');
    if (global.YWVoice && global.YWVoice.stop) {
      /* 말로 입력하던 중이면 멈춥니다 (다른 화면에서 계속 듣지 않도록) */
      try { global.YWVoice.stop(); } catch (e) {}
    }
  }

  global.YWAttach = {
    version: VERSION,
    open: open,
    close: close,
    kindOf: kindOf,
    extOf: extOf,
    dateOf: dateOf,
    fmtDate: fmtDate,
    fmtSize: fmtSize,
    TYPES: TYPES
  };
})(window);
