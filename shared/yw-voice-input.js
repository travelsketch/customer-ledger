/* ══════════════════════════════════════════════════════════════════════
   YW 음성 입력 공통 모듈  v1.0.0
   - 모든 입력칸(글자 입력, 여러 줄 메모, 메모장 본문)에 🎤 버튼을 붙여
     말한 내용을 글로 넣습니다. (Web Speech API · 기본 언어 ko-KR)
   - 앱의 화면 배치를 건드리지 않도록, 버튼은 입력칸 위에 겹쳐 그리는
     별도 층(#ywvLayer)에 놓고 입력칸 위치를 따라 움직입니다.
   - 인식된 글은 el.value 를 바꾼 뒤 input·change 이벤트를 함께 보내므로
     검색 걸러내기, 자동 저장, 달력 맞추기 같은 앱 기능이 바로 반응합니다.

   쓰는 법 (앱 index.html 끝에서 한 줄):
     <link rel="stylesheet" href="../shared/yw-voice-input.css">
     <script src="../shared/yw-voice-input.js"></script>

   특정 칸만 빼기 :  <input data-voice="off">  또는 감싼 상자에 data-voice="off"
   숫자 칸        :  <input type="number">  → 숫자만 (이천육 → 2006)
   언어 바꾸기    :  <input data-voice-lang="en-US">

   공개 API : YWVoice.start(el), YWVoice.stop(), YWVoice.cancel(),
              YWVoice.supported(), YWVoice.refresh(), YWVoice.fields()
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var VERSION = '1.0.0';
  /* 브라우저가 음성 인식을 제공하는지 — 필요할 때마다 확인합니다. */
  function srCtor() { return global.SpeechRecognition || global.webkitSpeechRecognition || null; }
  var LANG = 'ko-KR';

  var C = {
    chip: 28,          /* 기본 버튼 크기(px) */
    minWidth: 88,      /* 이보다 좁은 칸은 포커스 때만 버튼을 보여 줌 */
    pad: 34            /* 버튼이 글자를 가리지 않도록 오른쪽 여백을 확보하는 값 */
  };

  var st = {
    built: false,
    layer: null, bar: null, barLive: null, barSub: null,
    toast: null, toastTimer: 0,
    entries: [],       /* {el, chip} */
    map: null,         /* el → chip */
    rec: null,
    active: false,     /* 지금 듣고 있는 중 */
    stopping: false,
    target: null,      /* 지금 말을 넣고 있는 칸 */
    snap: null,        /* {value, html} — 취소할 때 되돌릴 내용 */
    interim: '',
    restarts: 0,
    noSpeech: 0,
    lastFocus: null,
    raf: 0,
    mo: null
  };

  var SKIP_TYPES = {
    hidden: 1, date: 1, time: 1, month: 1, week: 1, 'datetime-local': 1,
    file: 1, checkbox: 1, radio: 1, password: 1, color: 1, range: 1,
    submit: 1, button: 1, reset: 1, image: 1
  };

  /* ── 작은 도구들 ─────────────────────────────────────────── */
  function mk(tag, cls) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    return n;
  }
  function el(tag, cls, text) {
    var n = mk(tag, cls);
    if (text != null) n.textContent = text;
    return n;
  }
  function fire(node, name) {
    try {
      node.dispatchEvent(new Event(name, { bubbles: true }));
    } catch (e) {
      try {
        var ev = document.createEvent('HTMLEvents');
        ev.initEvent(name, true, false);
        node.dispatchEvent(ev);
      } catch (e2) {}
    }
  }

  /* ── 어떤 칸에 붙일까 ────────────────────────────────────── */
  function excluded(node) {
    if (!node || node.nodeType !== 1) return true;
    if (node.getAttribute('data-voice') === 'off') return true;
    try {
      if (node.closest && node.closest('[data-voice="off"]')) return true;
    } catch (e) {}
    if (node.getAttribute('aria-hidden') === 'true') return true;
    if (node.disabled || node.readOnly) return true;
    return false;
  }

  function eligible(node) {
    if (!node || node.nodeType !== 1) return false;
    var tag = node.tagName;
    if (tag === 'TEXTAREA') return !excluded(node);
    if (tag === 'INPUT') {
      var t = (node.getAttribute('type') || 'text').toLowerCase();
      if (SKIP_TYPES[t]) return false;
      return !excluded(node);
    }
    if (tag !== 'DIV' && tag !== 'P' && tag !== 'SECTION') return false;
    if (node.isContentEditable !== true) return false;
    /* 안쪽에 또 다른 수정 가능 영역이 있으면 바깥 칸은 건너뜀 */
    if (node.querySelector && node.querySelector('[contenteditable="true"],textarea,input')) return false;
    return !excluded(node);
  }

  /* ── 한글 기본 입력 힌트 ──────────────────────────────────
     글자를 넣는 보통 칸(글자·검색)에 lang="ko"·inputmode="text" 를 붙여
     브라우저와 기기 키보드에 '한글 칸'임을 알립니다.
     숫자·전화·메일·주소·날짜·시간 등 전용 칸과 data-lang="en" 칸은 건드리지 않습니다. */
  function koreanField(node) {
    if (!node || node.nodeType !== 1) return false;
    if (node.tagName !== 'INPUT' && node.tagName !== 'TEXTAREA') return false;
    if (node.getAttribute('data-lang') === 'en') return false;
    if (node.tagName === 'INPUT') {
      var t = (node.getAttribute('type') || 'text').toLowerCase();
      if (t !== 'text' && t !== 'search') return false;
    }
    return true;
  }

  function koreanHint(node) {
    if (!koreanField(node)) return;
    if (!node.getAttribute('lang')) node.setAttribute('lang', 'ko');
    if (!node.getAttribute('inputmode')) node.setAttribute('inputmode', 'text');
  }

  function meta(node) {
    if (!node) return { el: null, textarea: false, editable: false, number: false, search: false };
    var type = (node.getAttribute && (node.getAttribute('type') || 'text') || 'text').toLowerCase();
    var im = (node.getAttribute && (node.getAttribute('inputmode') || '') || '').toLowerCase();
    return {
      el: node,
      textarea: node.tagName === 'TEXTAREA',
      editable: node.isContentEditable === true && node.tagName !== 'TEXTAREA',
      /* 숫자 칸: type=number 이거나 숫자만 받는 칸(금액·우편번호 등). 전화번호는 뺌 */
      number: type === 'number' || (im === 'numeric' || im === 'decimal'),
      search: type === 'search' || im === 'search'
    };
  }

  /* ── 화면 만들기 ─────────────────────────────────────────── */
  function build() {
    if (st.built) return;
    st.built = true;
    st.map = st.map || (global.Map ? new Map() : null);

    st.layer = mk('div', 'ywv-layer');
    st.layer.id = 'ywvLayer';

    st.bar = el('div', 'ywv-bar');
    st.bar.id = 'ywvBar';
    st.bar.hidden = true;
    st.bar.setAttribute('role', 'status');
    var dot = mk('span', 'ywv-dot');
    var txt = mk('div', 'ywv-txt');
    st.barLive = el('b', 'ywv-live', '듣고 있어요');
    st.barSub = el('span', 'ywv-sub', '');
    txt.appendChild(st.barLive);
    txt.appendChild(st.barSub);
    var bStop = el('button', 'ywv-b ywv-stop', '중지');
    bStop.type = 'button';
    var bCancel = el('button', 'ywv-b ywv-cancel', '취소');
    bCancel.type = 'button';
    bStop.addEventListener('click', function (e) { e.preventDefault(); stop(); });
    bCancel.addEventListener('click', function (e) { e.preventDefault(); cancel(); });
    st.bar.appendChild(dot);
    st.bar.appendChild(txt);
    st.bar.appendChild(bStop);
    st.bar.appendChild(bCancel);

    st.toast = el('div', 'ywv-toast');
    st.toast.id = 'ywvToast';
    st.toast.setAttribute('role', 'alert');

    document.body.appendChild(st.layer);
    document.body.appendChild(st.bar);
    document.body.appendChild(st.toast);

    wire();
    scan();
  }

  function toast(msg, ms) {
    if (!msg) return;
    if (!st.built) build();
    st.toast.textContent = msg;
    st.toast.classList.add('ywv-show');
    clearTimeout(st.toastTimer);
    st.toastTimer = setTimeout(function () {
      st.toast.classList.remove('ywv-show');
    }, ms || 3600);
  }

  /* ── 음성 인식이 안 되는 환경 안내 ───────────────────────── */
  function unsupportedMsg() {
    return '이 브라우저에서는 음성 입력을 쓸 수 없습니다.\n크롬(Chrome)이나 삼성 인터넷에서 열어 주시면 말로 입력할 수 있습니다.';
  }

  /* ── 🎤 버튼 붙이기 / 떼기 ───────────────────────────────── */
  function chipFor(node) {
    if (st.map && st.map.has(node)) return st.map.get(node);
    var chip = el('button', 'ywv-chip', '🎤');
    chip.type = 'button';
    chip.tabIndex = -1;
    chip.setAttribute('aria-label', '음성으로 입력');
    chip.title = '말로 입력';
    chip.addEventListener('pointerdown', function (e) {
      /* 버튼을 눌러도 입력칸의 커서·키보드가 유지되도록 */
      e.preventDefault();
      e.stopPropagation();
    });
    chip.addEventListener('click', function (e) {
      e.preventDefault();
      e.stopPropagation();
      if (st.active && st.target === node) stop();
      else startOn(node);
    });
    st.layer.appendChild(chip);
    st.entries.push({ el: node, chip: chip });
    if (st.map) st.map.set(node, chip);
    return chip;
  }

  var scanTimer = 0;
  function scan() {
    if (!st.built) return;
    var nodes = document.querySelectorAll('input, textarea, [contenteditable]');
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      koreanHint(n);
      if (!eligible(n)) continue;
      chipFor(n);
    }
    schedule();
  }
  function scanSoon() {
    clearTimeout(scanTimer);
    scanTimer = setTimeout(scan, 90);
  }

  function prune() {
    st.entries = st.entries.filter(function (en) {
      if (en.el.isConnected) return true;
      if (en.chip.parentNode) en.chip.parentNode.removeChild(en.chip);
      if (st.map) st.map.delete(en.el);
      return false;
    });
  }

  /* ── 버튼 위치 잡기 ──────────────────────────────────────── */
  function schedule() {
    if (st.raf) return;
    st.raf = (global.requestAnimationFrame || function (f) { return setTimeout(f, 16); })(function () {
      st.raf = 0;
      place();
    });
  }

  function onTop(node, x, y) {
    var t = document.elementFromPoint(x, y);
    if (!t) return false;
    return t === node || node.contains(t);
  }

  /* 글자를 가리지 않도록 버튼이 놓인 쪽 여백을 확보합니다(한 번만). */
  function padFor(node, side) {
    var key = 'data-ywv-pad-' + side;
    if (node.getAttribute(key) === '1') return;
    try {
      var cs = global.getComputedStyle(node);
      if (cs.boxSizing !== 'border-box') return;
      var cur = parseFloat(side === 'left' ? cs.paddingLeft : cs.paddingRight) || 0;
      if (cur < C.pad - 2) node.style.setProperty('padding-' + side, C.pad + 'px', 'important');
    } catch (e) { return; }
    node.setAttribute(key, '1');
  }

  /* 글자를 오른쪽에 붙여 쓰는 칸이면 버튼을 왼쪽에 둡니다. */
  function alignOf(node) {
    var a = node.getAttribute('data-ywv-align');
    if (a) return a;
    a = 'left';
    try {
      var ta = (global.getComputedStyle(node).textAlign || '').toLowerCase();
      if (/right|end/.test(ta)) a = 'right';
    } catch (e) {}
    node.setAttribute('data-ywv-align', a);
    return a;
  }

  function place() {
    if (!st.built) return;
    var vh = global.innerHeight || document.documentElement.clientHeight;
    var vw = global.innerWidth || document.documentElement.clientWidth;
    var vv = global.visualViewport;
    var vx2 = vv ? (vv.offsetLeft + vv.width) : vw;
    if (vv && vx2 > vw) vx2 = vw;
    prune();
    var plan = [];
    var i, en, r, w, h, m, focused, narrow, cx, cy, show, chip, side;

    st.layer.classList.add('ywv-measure');
    for (i = 0; i < st.entries.length; i++) {
      en = st.entries[i];
      chip = en.chip;
      show = false; cx = 0; cy = 0; side = 'right';
      try { r = en.el.getBoundingClientRect(); } catch (e) { r = null; }
      if (r) {
        w = r.width; h = r.height;
        m = meta(en.el);
        focused = document.activeElement === en.el;
        narrow = w < C.minWidth;
        if (w > 8 && h > 10 && r.bottom > 2 && r.top < vh - 2 && r.right > 2 && r.left < vw - 2) {
          var left = alignOf(en.el) === 'right' && w >= 140;
          cx = left ? (Math.max(r.left, 0) + 15) : (Math.min(r.right, vx2 - 4) - 15);
          cy = r.top + Math.min(Math.max(h / 2, 13), 22);
          if (!narrow || focused) {
            /* 오른쪽 끝에 지우기(✕) 버튼 같은 것이 겹쳐 있으면 그 자리를 피해 왼쪽으로 옮깁니다.
               (예: 검색창에 글자가 있어 ✕ 가 보일 때도 🎤 를 누를 수 있게) */
            var edgeL = Math.max(r.left, 0), edgeR = Math.min(r.right, vx2 - 4);
            var cands;
            if (narrow) cands = [left ? edgeL + 11 : edgeR - 11];
            else if (left) cands = [edgeL + 15, edgeL + 50, edgeL + 85, edgeL + 120];
            else cands = [edgeR - 15, edgeR - 50, edgeR - 85, edgeR - 120];
            if (!narrow) cx = cands[0];
            for (var ci = 0; ci < cands.length; ci++) {
              var hitX = Math.max(edgeL + 4, Math.min(edgeR - 4, cands[ci]));
              if (hitX <= edgeL + 2 || hitX >= edgeR - 2) continue;
              if (onTop(en.el, hitX, cy)) { show = true; side = left ? 'left' : 'right'; cx = hitX; break; }
            }
          }
        }
        plan.push({ chip: chip, node: en.el, show: show, x: cx, y: cy, narrow: narrow, focused: focused, r: r, side: side || 'right' });
      } else {
        plan.push({ chip: chip, node: en.el, show: false, x: 0, y: 0, narrow: false, focused: false });
      }
    }
    st.layer.classList.remove('ywv-measure');

    for (i = 0; i < plan.length; i++) {
      var p = plan[i];
      var c = p.chip;
      if (p.show) {
        var s = p.focused ? C.chip + 8 : C.chip;
        c.style.left = Math.round(p.x - s / 2) + 'px';
        c.style.top = Math.round(p.y - s / 2) + 'px';
        if (c.hidden) c.hidden = false;
        if (p.narrow) c.classList.add('ywv-narrow'); else c.classList.remove('ywv-narrow');
        if (p.focused) c.classList.add('ywv-focus'); else c.classList.remove('ywv-focus');
        /* 글자를 가리지 않도록 오른쪽 여백 확보 (한 번만) */
        if (p.r.width >= 110) padFor(p.node, p.side);
      } else {
        if (!c.hidden) c.hidden = true;
        c.classList.remove('ywv-focus');
      }
    }
  }

  /* ── 인식 결과를 칸에 넣기 ───────────────────────────────── */
  function numFromSpeech(text) {
    var s = String(text || '').replace(/,/g, '').replace(/\s+/g, '').replace(/원$/, '');
    var D = { '영': 0, '공': 0, '일': 1, '이': 2, '삼': 3, '사': 4, '오': 5, '육': 6, '칠': 7, '팔': 8, '구': 9 };
    var U = { '십': 10, '백': 100, '천': 1000, '만': 10000, '억': 100000000, '조': 1000000000000 };

    /* 이미 숫자(소수·음수 포함)면 그대로 */
    if (/^-?\d+(\.\d+)?$/.test(s)) return s;

    var hasUnit = /[십백천만억조]/.test(s);
    var hasDot = /[.점]/.test(s);

    /* 단위가 없으면 숫자를 차례로 이어 붙임 — 사팔공오팔 → 48058 */
    if (!hasUnit && !hasDot) {
      var dg = '', any = false;
      for (var q = 0; q < s.length; q++) {
        var cq = s.charAt(q);
        if (cq >= '0' && cq <= '9') { dg += cq; any = true; }
        else if (D.hasOwnProperty(cq)) { dg += D[cq]; any = true; }
        else if (cq === '원' || cq === '개' || cq === '명' || cq === '원짜리') continue;
        else { any = false; break; }
      }
      if (any && dg) return dg;
    }

    var total = 0, sect = 0, num = 0, found = false;
    for (var i = 0; i < s.length; i++) {
      var ch = s.charAt(i);
      if (ch >= '0' && ch <= '9') { num = num * 10 + (ch.charCodeAt(0) - 48); found = true; }
      else if (D.hasOwnProperty(ch)) { num = D[ch]; found = true; }
      else if (ch === '십' || ch === '백' || ch === '천') {
        sect += (num || 1) * U[ch]; num = 0; found = true;
      } else if (ch === '만' || ch === '억' || ch === '조') {
        sect += num; num = 0;
        total += (sect || 1) * U[ch];
        sect = 0; found = true;
      } else if (ch === '.' || ch === '점') {
        if (found) {
          var rest = s.slice(i + 1).replace(/[^0-9영공일이삼사오육칠팔구]/g, '');
          var dec = '';
          for (var j = 0; j < rest.length; j++) {
            var dj = rest.charAt(j);
            dec += (dj >= '0' && dj <= '9') ? dj : String(D[dj] == null ? '' : D[dj]);
          }
          return String(total + sect + num) + (dec ? '.' + dec : '');
        }
      }
    }
    var whole = total + sect + num;
    if (found && whole) return String(whole);
    /* 마지막 수단: 숫자만 뽑기 */
    var digits = s.replace(/[^0-9.]/g, '');
    return digits || '';
  }

  function fieldName(node) {
    if (!node) return '입력칸';
    var n = node.getAttribute('aria-label') || node.getAttribute('placeholder') || '';
    if (!n) {
      try {
        if (node.id) {
          var lb = document.querySelector('label[for="' + node.id.replace(/"/g, '\\"') + '"]');
          if (lb) n = (lb.textContent || '').trim();
        }
        if (!n && node.labels && node.labels.length) n = (node.labels[0].textContent || '').trim();
      } catch (e) {}
    }
    n = String(n).replace(/\s+/g, ' ').trim();
    if (n.length > 14) n = n.slice(0, 14) + '…';
    return n || '입력칸';
  }

  function insertText(node, text) {
    if (!node || !text) return;
    var m = meta(node);
    if (m.editable) { insertEditable(node, text); return; }

    var out = String(text).replace(/\s+$/, '');
    if (m.number) out = numFromSpeech(out);
    if (!out) return;

    var v = node.value == null ? '' : String(node.value);
    var max = parseInt(node.getAttribute('maxlength'), 10);
    var s, e;

    if (m.search || m.number) { s = 0; e = v.length; }
    else if (document.activeElement === node && typeof node.selectionStart === 'number') {
      s = node.selectionStart; e = node.selectionEnd;
    } else { s = v.length; e = v.length; }

    var before = v.slice(0, s), after = v.slice(e);
    var sep = '';
    if (!m.number && before.length && !/[\s]$/.test(before) && !/^[\s]/.test(out)) sep = m.textarea ? '\n' : ' ';

    var next = before + sep + out + after;
    if (max > 0) next = next.slice(0, max);
    node.value = next;

    var pos = Math.min((before + sep + out).length, next.length);
    try { node.setSelectionRange(pos, pos); } catch (err) {}

    fire(node, 'input');
    fire(node, 'change');
  }

  function insertEditable(node, text) {
    var add = String(text);
    if (!add) return;
    try { node.focus({ preventScroll: true }); } catch (e) { try { node.focus(); } catch (e2) {} }

    var sel = global.getSelection ? global.getSelection() : null;
    var inside = sel && sel.rangeCount && node.contains(sel.anchorNode);
    if (!inside && sel) {
      var r = document.createRange();
      r.selectNodeContents(node);
      r.collapse(false);
      sel.removeAllRanges();
      sel.addRange(r);
    }

    /* 문장이 붙어 버리지 않도록 앞 글자와 띄어 씀 */
    var pre = '';
    if (sel && sel.isCollapsed) {
      var nodeBefore = sel.anchorNode;
      if (nodeBefore && nodeBefore.nodeType === 3) {
        var t = nodeBefore.textContent.slice(0, sel.anchorOffset);
        if (t && !/[\s]$/.test(t)) pre = ' ';
      }
    }

    var ok = false;
    try { ok = document.execCommand('insertText', false, pre + add); } catch (e) { ok = false; }
    if (!ok) {
      try {
        var rg = sel.getRangeAt(0);
        rg.deleteContents();
        var tn = document.createTextNode(pre + add);
        rg.insertNode(tn);
        rg.setStartAfter(tn);
        rg.collapse(true);
        sel.removeAllRanges();
        sel.addRange(rg);
        fire(node, 'input');
      } catch (e3) {}
    }
    fire(node, 'change');
  }

  /* ── 듣기 시작 / 멈춤 / 취소 ─────────────────────────────── */
  function snapshot(node) {
    try {
      if (meta(node).editable) return { html: node.innerHTML };
      return { value: node.value };
    } catch (e) { return null; }
  }

  function restore(node) {
    if (!node || !st.snap) return;
    try {
      if (meta(node).editable) {
        if (typeof st.snap.html === 'string') { node.innerHTML = st.snap.html; fire(node, 'input'); }
      } else if (typeof st.snap.value === 'string') {
        node.value = st.snap.value;
        fire(node, 'input');
        fire(node, 'change');
      }
    } catch (e) {}
  }

  function showBar() {
    if (!st.built) build();
    st.bar.hidden = false;
    placeBar();
  }

  function placeBar() {
    if (!st.bar || st.bar.hidden) return;
    var vv = global.visualViewport;
    var vh = global.innerHeight || document.documentElement.clientHeight;
    var h = st.bar.offsetHeight || 62;
    var vTop = vv ? Math.max(vv.offsetTop, 0) : 0;
    var vBottom = vv ? Math.min(vv.offsetTop + vv.height, vh) : vh;
    var keyboard = vv ? (vh - (vv.offsetTop + vv.height)) : 0;   /* 키보드에 가려진 높이 */
    var top = vBottom - h - (keyboard > 60 ? 10 : 88);
    top = Math.min(top, vBottom - h - 4);
    top = Math.max(vTop + 8, top);
    st.bar.style.top = Math.round(top) + 'px';
  }

  function paintLive(interim) {
    if (!st.bar) return;
    var t = String(interim || '').trim();
    st.barLive.textContent = t || '듣고 있어요';
    st.barSub.textContent = t
      ? '‘' + fieldName(st.target) + '’ 칸에 들어갑니다'
      : '‘' + fieldName(st.target) + '’ 칸에 말씀하세요';
  }

  function speechLang(node) {
    var l = '';
    try {
      l = node ? (node.getAttribute('data-voice-lang') || node.getAttribute('data-lang') || node.getAttribute('lang') || '') : '';
    } catch (e) {}
    l = String(l).trim();
    if (!l) return LANG;
    if (/^ko(-|$)/i.test(l)) return 'ko-KR';
    if (/^en(-|$)/i.test(l)) return 'en-US';
    return l;
  }

  function makeRec() {
    var Ctor = srCtor();
    if (!Ctor) { finish(); toast(unsupportedMsg(), 5200); return null; }
    var rec = new Ctor();
    var node = st.target;
    rec.lang = speechLang(node);
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;

    rec.onstart = function () {
      st.noSpeech = 0;
      showBar();
      paintLive(st.interim);
    };

    rec.onresult = function (ev) {
      var interim = '', finalText = '';
      for (var i = ev.resultIndex; i < ev.results.length; i++) {
        var res = ev.results[i];
        if (!res || !res[0]) continue;
        var tr = res[0].transcript || '';
        if (res.isFinal) finalText += tr; else interim += tr;
      }
      if (finalText) {
        st.interim = '';
        insertText(st.target, finalText.trim());
        flashTarget();
      } else {
        st.interim = interim;
      }
      paintLive(st.interim);
    };

    rec.onerror = function (ev) {
      var code = (ev && ev.error) || '';
      if (code === 'aborted') return;
      if (code === 'no-speech') {
        st.noSpeech++;
        if (st.noSpeech >= 2) {
          st.stopping = true;
          toast('잘 들리지 않았습니다. 마이크 가까이에서 다시 말씀해 주세요.');
        }
        return;
      }
      st.stopping = true;
      if (code === 'not-allowed' || code === 'service-not-allowed') {
        toast('마이크 사용이 허용되지 않았습니다.\n주소창 왼쪽 자물쇠(또는 ⓘ) → 마이크 → ‘허용’으로 바꾼 뒤 다시 눌러 주세요.', 5200);
      } else if (code === 'audio-capture') {
        toast('마이크를 찾지 못했습니다. 마이크가 있는 기기인지 확인해 주세요.', 4200);
      } else if (code === 'network') {
        toast('음성 인식은 인터넷 연결이 필요합니다. 연결을 확인한 뒤 다시 눌러 주세요.', 4200);
      } else if (code === 'language-not-supported') {
        toast('이 기기에서 한국어 음성 인식을 쓸 수 없습니다. 기기 설정의 언어를 확인해 주세요.', 4200);
      } else {
        toast('음성 인식을 시작하지 못했습니다. 잠시 뒤 다시 눌러 주세요.');
      }
    };

    rec.onend = function () {
      if (!st.active) return;
      if (st.stopping) { finish(); return; }
      /* 말이 끊겨 저절로 끝나면 이어서 다시 듣습니다 (모바일에서 자주 있음) */
      st.restarts++;
      if (st.interim) { insertText(st.target, st.interim.trim()); st.interim = ''; }
      if (st.restarts > 30) { finish(); return; }
      setTimeout(function () {
        if (!st.active || st.stopping) return;
        try { st.rec.start(); } catch (e) { finish(); }
      }, 280);
    };
    return rec;
  }

  function flashTarget() {
    var node = st.target;
    if (!node) return;
    try {
      node.classList.add('ywv-typed');
      setTimeout(function () { try { node.classList.remove('ywv-typed'); } catch (e) {} }, 420);
    } catch (e) {}
  }

  function startOn(node) {
    if (!node || !eligible(node)) { toast('먼저 입력칸을 눌러 주세요.'); return false; }
    if (!srCtor()) { toast(unsupportedMsg(), 5200); return false; }
    if (navigator.onLine === false) {
      toast('음성 인식은 인터넷 연결이 필요합니다. 연결을 확인한 뒤 다시 눌러 주세요.', 4200);
      return false;
    }
    if (st.active) {
      if (st.target === node && !st.stopping) return true;
      stop();
    }
    st.seq = (st.seq || 0) + 1;
    st.target = node;
    st.snap = snapshot(node);
    st.interim = '';
    st.restarts = 0;
    st.noSpeech = 0;
    st.stopping = false;
    st.active = true;

    if (document.activeElement !== node) {
      try { node.focus({ preventScroll: false }); } catch (e) { try { node.focus(); } catch (e2) {} }
    }
    try {
      st.rec = makeRec();
      if (!st.rec) return false;
      st.rec.start();
    }
    catch (e) {
      st.active = false; st.stopping = true;
      toast('음성 인식을 시작하지 못했습니다. 잠시 뒤 다시 눌러 주세요.');
      return false;
    }
    marker();
    return true;
  }

  function marker() {
    for (var i = 0; i < st.entries.length; i++) {
      var en = st.entries[i];
      if (en.el === st.target) en.chip.classList.add('ywv-on');
      else en.chip.classList.remove('ywv-on');
    }
  }

  function stop() {
    if (!st.active) return;
    var seq = st.seq;
    st.stopping = true;
    st.interim = '';
    try { st.rec && st.rec.stop(); } catch (e) { finish(); }
    setTimeout(function () { if (st.active && st.seq === seq) finish(); }, 1400);
  }

  function cancel() {
    if (!st.active) return;
    st.stopping = true;
    st.interim = '';
    try { st.rec && st.rec.abort(); } catch (e) {}
    restore(st.target);
    finish();
    toast('음성 입력을 취소했습니다.');
  }

  function finish() {
    st.active = false;
    st.stopping = false;
    st.target = null;
    st.snap = null;
    st.interim = '';
    try { st.rec && (st.rec.onend = st.rec.onresult = st.rec.onerror = null); } catch (e) {}
    st.rec = null;
    if (st.bar) st.bar.hidden = true;
    if (st.map) {
      for (var i = 0; i < st.entries.length; i++) st.entries[i].chip.classList.remove('ywv-on');
    }
    schedule();
  }

  /* ── 이벤트 연결 ─────────────────────────────────────────── */
  function wire() {
    var opts = global.addEventListener ? { capture: true, passive: true } : true;
    global.addEventListener('scroll', schedule, opts);
    global.addEventListener('resize', function () { schedule(); placeBar(); }, true);
    global.addEventListener('orientationchange', function () { setTimeout(schedule, 120); }, true);
    if (global.visualViewport) {
      global.visualViewport.addEventListener('resize', function () { schedule(); placeBar(); });
      global.visualViewport.addEventListener('scroll', function () { schedule(); placeBar(); });
    }
    document.addEventListener('focusin', function (e) {
      var t = e.target;
      if (t && eligible(t)) { st.lastFocus = t; schedule(); }
    }, true);
    document.addEventListener('focusout', function () { setTimeout(schedule, 40); }, true);
    document.addEventListener('transitionend', schedule, true);
    document.addEventListener('click', function () { setTimeout(schedule, 30); }, true);

    st.mo = new MutationObserver(function (list) {
      var need = false;
      for (var i = 0; i < list.length; i++) {
        var m = list[i];
        if (m.type === 'childList') { need = true; break; }
        if (m.type === 'attributes') {
          var tgt = m.target;
          if (tgt && tgt.tagName && (tgt.tagName === 'INPUT' || tgt.tagName === 'TEXTAREA' || (tgt.isContentEditable))) { need = true; break; }
          if (m.attributeName === 'hidden' || m.attributeName === 'class' || m.attributeName === 'style') { need = true; break; }
        }
      }
      if (need) { scanSoon(); }
    });
    st.mo.observe(document.documentElement, {
      childList: true, subtree: true,
      attributes: true, attributeFilter: ['class', 'style', 'hidden', 'disabled', 'readonly', 'type', 'contenteditable']
    });
  }

  function boot() {
    if (st.built) return;
    build();
    /* 첫 화면이 다 그려진 뒤 한 번 더 (앱이 나중에 만든 칸까지) */
    setTimeout(scan, 400);
    setTimeout(scan, 1500);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  /* ── 바깥에 내놓는 기능 ──────────────────────────────────── */
  global.YWVoice = {
    version: VERSION,
    supported: function () { return !!srCtor(); },
    start: function (node) {
      if (node && eligible(node)) return startOn(node);
      var a = document.activeElement;
      if (a && eligible(a)) return startOn(a);
      if (st.lastFocus && st.lastFocus.isConnected) return startOn(st.lastFocus);
      toast('먼저 말을 넣을 입력칸을 눌러 주세요.');
      return false;
    },
    stop: stop,
    cancel: cancel,
    refresh: function () { scan(); },
    fields: function () {
      return st.entries.filter(function (en) { return en.el.isConnected; }).map(function (en) { return en.el; });
    },
    toast: toast
  };
})(window);
