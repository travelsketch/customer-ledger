/* ══════════════════════════════════════════════════════════════════════
   YW바둑 — 한국기원 표준 룰 바둑 앱 (2026-12)
   · 19×19 표준 / 13×13·9×9 연습판
   · 호선(덤 6.5집)·정선·접바둑 2~9점
   · 자충수·패 금지, 연속 2회 패스 자동 계가(한국식 집 계산)
   · 중급 AI(Web Worker + 인라인 폴백), 무르기·힌트·형세·기보(SGF)
   ══════════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  var BLACK = 1, WHITE = 2;
  var SAVE_KEY = 'ywBaduk.save.v1';
  var SET_KEY = 'ywBaduk.settings.v1';
  var APP_VER = '1.0.0';

  var LEVEL_NAME = { easy: '초급', mid: '중급', hard: '상급' };
  var LETTERS = 'ABCDEFGHJKLMNOPQRSTUVWXYZ';

  /* ── 상태 ─────────────────────────────────────────────────── */
  var S = {
    size: 19, board: null, turn: BLACK, komi: 6.5, handicap: 0,
    captures: { 1: 0, 2: 0 }, moves: [], hashes: [], koPoint: -1,
    passes: 0, lastMove: -1, mode: 'ai', level: 'mid',
    userColor: BLACK, aiColor: WHITE, names: { b: '흑', w: '백' },
    scoring: false, dead: new Set(), over: false, result: null, resultCode: '',
    pending: -1, thinking: false, hint: -1,
    confirmTap: true, zoom: 1, showNumbers: false, sound: true, showCoords: true
  };

  /* ── DOM ───────────────────────────────────────────────────── */
  function $(id) { return document.getElementById(id); }
  var cv = $('board'), cx = cv.getContext('2d');
  var elWrap = $('boardWrap');
  var elInner = cv.parentNode;
  var geo = { css: 0, pad: 16, cell: 16 };

  /* ── 작은 도구 ─────────────────────────────────────────────── */
  var toastTimer = 0;
  function toast(msg, bad) {
    var t = $('toast');
    var modalOpen = !!document.querySelector('.modal:not([hidden])');
    t.textContent = msg;
    t.className = 'toast on' + (bad ? ' bad' : '') + (modalOpen ? ' top' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      t.className = 'toast' + (bad ? ' bad' : '') + (modalOpen ? ' top' : '');
    }, bad ? 2600 : 1900);
  }
  function openModal(id) {
    var m = $(id);
    if (m) m.hidden = false;
    var t = $('toast');
    if (t && t.classList.contains('on')) t.classList.add('top');
  }
  function closeModal(id) { var m = $(id); if (m) m.hidden = true; }
  function closeAll() {
    ['mNew', 'mSet', 'mRules', 'mSgf', 'mEst', 'mResult', 'mConfirm'].forEach(closeModal);
  }
  var confirmYes = null;
  function askConfirm(title, text, yesLabel, fn) {
    $('mConfirmTitle').textContent = title;
    $('confirmText').textContent = text;
    $('btnConfirmYes').textContent = yesLabel || '확인';
    confirmYes = fn;
    openModal('mConfirm');
  }

  function other(c) { return c === BLACK ? WHITE : BLACK; }
  function pxy(p) { return { x: p % S.size, y: (p / S.size) | 0 }; }
  function label(p) {
    if (p < 0) return '패스';
    var o = pxy(p);
    return LETTERS[o.x] + (S.size - o.y);
  }
  function ymd() {
    var d = new Date(), p = function (n) { return (n < 10 ? '0' : '') + n; };
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }

  /* ── 이웃·그룹·규칙 ───────────────────────────────────────── */
  var NB_CACHE = {};
  function neighbors(size) {
    if (NB_CACHE[size]) return NB_CACHE[size];
    var n = size * size, nb = new Array(n);
    for (var y = 0; y < size; y++) {
      for (var x = 0; x < size; x++) {
        var p = y * size + x, a = [];
        if (x > 0) a.push(p - 1);
        if (x < size - 1) a.push(p + 1);
        if (y > 0) a.push(p - size);
        if (y < size - 1) a.push(p + size);
        nb[p] = a;
      }
    }
    NB_CACHE[size] = nb;
    return nb;
  }

  function groupOf(board, size, start) {
    var color = board[start], nb = neighbors(size);
    var stones = [], libs = [], seen = {}, libSeen = {}, stack = [start];
    seen[start] = 1;
    while (stack.length) {
      var p = stack.pop();
      stones.push(p);
      var ns = nb[p];
      for (var i = 0; i < ns.length; i++) {
        var q = ns[i], v = board[q];
        if (v === 0) { if (!libSeen[q]) { libSeen[q] = 1; libs.push(q); } }
        else if (v === color && !seen[q]) { seen[q] = 1; stack.push(q); }
      }
    }
    return { stones: stones, libs: libs, color: color };
  }

  /* 돌을 놓아 봄 — 자충수면 ok:false */
  function simulate(board, size, p, color) {
    if (p < 0 || p >= size * size) return { ok: false, why: '자리 밖' };
    if (board[p] !== 0) return { ok: false, why: '이미 돌이 있습니다' };
    var b = board.slice();
    b[p] = color;
    var opp = other(color), nb = neighbors(size), captured = [], checked = {};
    var ns = nb[p];
    for (var i = 0; i < ns.length; i++) {
      var q = ns[i];
      if (b[q] === opp && !checked[q]) {
        var g = groupOf(b, size, q);
        for (var k = 0; k < g.stones.length; k++) checked[g.stones[k]] = 1;
        if (g.libs.length === 0) {
          for (var k2 = 0; k2 < g.stones.length; k2++) { b[g.stones[k2]] = 0; captured.push(g.stones[k2]); }
        }
      }
    }
    var own = groupOf(b, size, p);
    if (own.libs.length === 0) return { ok: false, why: '자충수' };
    return { ok: true, board: b, captured: captured, libs: own.libs.length, stones: own.stones };
  }

  function hashPos(board, turn) {
    var h = 2166136261 ^ (turn * 977);
    for (var i = 0; i < board.length; i++) {
      h ^= board[i] * (i + 1);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  function checkMove(p, color) {
    if (S.over) return { ok: false, why: '대국이 끝났습니다' };
    if (S.scoring) return { ok: false, why: '계가 중입니다 — 계속 두기를 누르세요' };
    if (p < 0 || p >= S.size * S.size) return { ok: false, why: '자리 밖' };
    if (S.board[p] !== 0) return { ok: false, why: '이미 돌이 있습니다' };
    var r = simulate(S.board, S.size, p, color);
    if (!r.ok) return { ok: false, why: '자충수는 둘 수 없습니다' };
    var h = hashPos(r.board, other(color));
    if (S.hashes.length >= 2 && h === S.hashes[S.hashes.length - 2]) {
      return { ok: false, why: '패 — 바로 되따낼 수 없습니다' };
    }
    return { ok: true, r: r };
  }

  function handicapPoints(size, h) {
    if (!h) return [];
    var c = size >= 17 ? 3 : (size === 13 ? 3 : 2);
    var mid = size >= 17 ? 9 : (size === 13 ? 6 : 4);
    var f = size - 1 - c;
    var corners = [[f, c], [c, f], [f, f], [c, c]];
    var sides = [[c, mid], [f, mid], [mid, c], [mid, f]];
    var center = [[mid, mid]];
    var seq = corners.concat(sides, center);
    var out = [];
    for (var i = 0; i < Math.min(h, 9); i++) out.push(seq[i][1] * size + seq[i][0]);
    return out;
  }

  /* ── 화면 배치·그리기 ─────────────────────────────────────── */
  function layout() {
    var host = elWrap.parentElement || elWrap;
    var avail = host.clientWidth || elWrap.clientWidth;
    if (!avail) avail = 360;
    var maxAvail = Math.min(avail, 720);
    if (window.innerWidth >= 960) {
      /* PC: 한 화면에 판과 조작 단추가 함께 보이도록 높이도 맞춥니다 */
      maxAvail = Math.min(maxAvail, Math.max(360, window.innerHeight - 300));
    }
    var css = Math.round(maxAvail * S.zoom);
    var dpr = Math.min(window.devicePixelRatio || 1, 2.5);
    cv.style.width = css + 'px';
    cv.style.height = css + 'px';
    cv.width = Math.round(css * dpr);
    cv.height = Math.round(css * dpr);
    cx.setTransform(dpr, 0, 0, dpr, 0, 0);
    geo.css = css;
    geo.pad = Math.max(13, Math.round(css * 0.052));
    geo.cell = (css - geo.pad * 2) / (S.size - 1);
    draw();
  }

  function starList(size) {
    var ls = size >= 17 ? [3, 9, 15] : (size === 13 ? [3, 6, 9] : (size === 9 ? [2, 4, 6] : []));
    var out = [];
    if (!ls.length) { var c = Math.floor(size / 2); return [[c, c]]; }
    for (var i = 0; i < ls.length; i++) {
      for (var j = 0; j < ls.length; j++) out.push([ls[i], ls[j]]);
    }
    return out;
  }

  function roundRect(g, x, y, w, h, r) {
    g.beginPath();
    g.moveTo(x + r, y);
    g.lineTo(x + w - r, y); g.quadraticCurveTo(x + w, y, x + w, y + r);
    g.lineTo(x + w, y + h - r); g.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    g.lineTo(x + r, y + h); g.quadraticCurveTo(x, y + h, x, y + h - r);
    g.lineTo(x, y + r); g.quadraticCurveTo(x, y, x + r, y);
    g.closePath();
  }

  function drawStone(g, x, y, r, color, alpha) {
    g.save();
    g.globalAlpha = (alpha == null ? 1 : alpha);
    g.beginPath();
    g.arc(x + r * 0.1, y + r * 0.14, r * 0.99, 0, Math.PI * 2);
    g.fillStyle = 'rgba(58,34,6,.30)';
    g.fill();
    var gr = g.createRadialGradient(x - r * 0.34, y - r * 0.4, r * 0.1, x, y, r * 1.03);
    if (color === BLACK) {
      gr.addColorStop(0, '#7a7a7a'); gr.addColorStop(0.5, '#232323'); gr.addColorStop(1, '#000');
    } else {
      gr.addColorStop(0, '#ffffff'); gr.addColorStop(0.62, '#f6f6f6'); gr.addColorStop(1, '#cecece');
    }
    g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fillStyle = gr; g.fill();
    if (color === WHITE) {
      g.strokeStyle = 'rgba(120,110,95,.55)';
      g.lineWidth = Math.max(0.8, r * 0.055);
      g.stroke();
    }
    g.restore();
  }

  function draw() {
    if (!geo.css) return;
    var g = cx, css = geo.css, pad = geo.pad, cell = geo.cell, size = S.size, last = size - 1;
    var N = size * size;

    g.clearRect(0, 0, css, css);
    var wood = g.createLinearGradient(0, 0, css * 0.5, css);
    wood.addColorStop(0, '#F1D195');
    wood.addColorStop(0.45, '#E8BF7D');
    wood.addColorStop(1, '#D6A856');
    g.fillStyle = wood;
    g.fillRect(0, 0, css, css);
    var edge = g.createRadialGradient(css * 0.5, css * 0.45, css * 0.2, css * 0.5, css * 0.5, css * 0.78);
    edge.addColorStop(0, 'rgba(255,255,255,.20)');
    edge.addColorStop(1, 'rgba(112,66,8,.18)');
    g.fillStyle = edge; g.fillRect(0, 0, css, css);

    /* 격자 */
    g.strokeStyle = 'rgba(72,46,14,.95)';
    g.lineWidth = Math.max(1.2, css * 0.0025);
    g.beginPath();
    for (var i = 0; i < size; i++) {
      var t = pad + i * cell;
      g.moveTo(pad, t); g.lineTo(pad + last * cell, t);
      g.moveTo(t, pad); g.lineTo(t, pad + last * cell);
    }
    g.stroke();
    g.lineWidth = Math.max(1.8, css * 0.004);
    g.strokeStyle = 'rgba(64,40,10,.98)';
    g.strokeRect(pad, pad, last * cell, last * cell);

    /* 화점 */
    var stars = starList(size);
    g.fillStyle = 'rgba(54,34,8,.95)';
    for (var s = 0; s < stars.length; s++) {
      var sx = pad + stars[s][0] * cell, sy = pad + stars[s][1] * cell;
      g.beginPath(); g.arc(sx, sy, Math.max(2, cell * 0.1), 0, Math.PI * 2); g.fill();
    }

    /* 좌표 */
    if (S.showCoords) {
      g.fillStyle = 'rgba(68,44,14,.92)';
      g.font = '800 ' + Math.max(9, Math.round(cell * 0.52)) + 'px "Noto Sans KR",system-ui,sans-serif';
      g.textAlign = 'center'; g.textBaseline = 'middle';
      for (var c2 = 0; c2 < size; c2++) {
        g.fillText(LETTERS[c2], pad + c2 * cell, pad * 0.48);
        g.fillText(String(size - c2), pad * 0.48, pad + c2 * cell);
      }
    }

    /* 계가 모드 집 표시 */
    var terr = null;
    if (S.scoring) terr = territoryMap(S.board, S.dead);

    if (terr) {
      for (var p = 0; p < N; p++) {
        if (terr.owner[p] === 0) continue;
        var o = pxy(p);
        var mx = pad + o.x * cell, my = pad + o.y * cell;
        var sz = Math.max(3, cell * 0.24);
        if (terr.owner[p] === BLACK) {
          g.fillStyle = 'rgba(10,10,10,.85)';
          g.fillRect(mx - sz / 2, my - sz / 2, sz, sz);
        } else {
          g.fillStyle = 'rgba(255,255,255,.95)';
          g.strokeStyle = 'rgba(70,70,70,.8)';
          g.lineWidth = Math.max(1, cell * 0.035);
          g.fillRect(mx - sz / 2, my - sz / 2, sz, sz);
          g.strokeRect(mx - sz / 2, my - sz / 2, sz, sz);
        }
      }
    }

    /* 돌 */
    var r = Math.max(3, cell * 0.475);
    var numOf = null;
    if (S.showNumbers) {
      numOf = {};
      var n = 0;
      for (var m = 0; m < S.moves.length; m++) {
        var mv = S.moves[m];
        if (mv.p < 0) continue;
        n++;
        numOf[mv.p] = n;
      }
    }
    for (var q = 0; q < N; q++) {
      var v = S.board[q];
      if (!v) continue;
      var oq = pxy(q);
      var x = pad + oq.x * cell, y = pad + oq.y * cell;
      var dead = S.dead.has(q);
      drawStone(g, x, y, r, v, dead ? 0.34 : 1);
      if (dead) {
        g.save();
        g.strokeStyle = 'rgba(200,30,30,.92)';
        g.lineWidth = Math.max(1.6, r * 0.22);
        g.beginPath();
        g.moveTo(x - r * 0.62, y - r * 0.62); g.lineTo(x + r * 0.62, y + r * 0.62);
        g.moveTo(x + r * 0.62, y - r * 0.62); g.lineTo(x - r * 0.62, y + r * 0.62);
        g.stroke();
        g.restore();
      }
      if (numOf && numOf[q]) {
        g.fillStyle = (v === BLACK) ? '#fff' : '#1a1a1a';
        g.font = '800 ' + Math.max(8, Math.round(cell * 0.46)) + 'px system-ui,sans-serif';
        g.textAlign = 'center'; g.textBaseline = 'middle';
        g.fillText(String(numOf[q]), x, y + 0.5);
      }
    }

    /* 마지막 수 */
    if (S.lastMove >= 0 && S.board[S.lastMove]) {
      var ol = pxy(S.lastMove);
      var lx = pad + ol.x * cell, ly = pad + ol.y * cell;
      g.save();
      g.beginPath();
      g.arc(lx, ly, r * 0.3, 0, Math.PI * 2);
      g.fillStyle = S.board[S.lastMove] === BLACK ? '#fff' : '#111';
      g.fill();
      g.restore();
    }

    /* 패 금지 표시 */
    if (S.koPoint >= 0) {
      var ok2 = pxy(S.koPoint);
      var kx = pad + ok2.x * cell, ky = pad + ok2.y * cell;
      g.save();
      g.strokeStyle = '#c8102e';
      g.lineWidth = Math.max(1.8, cell * 0.09);
      g.beginPath(); g.arc(kx, ky, r * 0.98, 0, Math.PI * 2); g.stroke();
      g.fillStyle = '#c8102e';
      g.font = '900 ' + Math.max(9, Math.round(cell * 0.42)) + 'px "Noto Sans KR",sans-serif';
      g.textAlign = 'center'; g.textBaseline = 'middle';
      g.fillText('패', kx, ky + 0.5);
      g.restore();
    }

    /* 힌트 */
    if (S.hint >= 0 && !S.board[S.hint]) {
      var oh = pxy(S.hint);
      var hx = pad + oh.x * cell, hy = pad + oh.y * cell;
      g.save();
      g.strokeStyle = '#0e8f8f';
      g.lineWidth = Math.max(2, cell * 0.1);
      g.setLineDash([cell * 0.3, cell * 0.22]);
      g.beginPath(); g.arc(hx, hy, r * 1.02, 0, Math.PI * 2); g.stroke();
      g.restore();
      drawStone(g, hx, hy, r * 0.9, S.turn, 0.4);
    }

    /* 착수 확인 미리보기 */
    if (S.pending >= 0 && !S.board[S.pending]) {
      var op = pxy(S.pending);
      var px = pad + op.x * cell, py = pad + op.y * cell;
      g.save();
      g.strokeStyle = 'rgba(124,58,237,.85)';
      g.lineWidth = Math.max(1.4, cell * 0.06);
      g.setLineDash([cell * 0.28, cell * 0.22]);
      g.beginPath();
      g.moveTo(pad, py); g.lineTo(pad + last * cell, py);
      g.moveTo(px, pad); g.lineTo(px, pad + last * cell);
      g.stroke();
      g.restore();
      drawStone(g, px, py, r, S.turn, 0.55);
    }
  }

  /* ── 집 지도(계가) ─────────────────────────────────────────── */
  function regionsOf(board) {
    var size = S.size, n = size * size, nb = neighbors(size);
    var id = new Int16Array(n); id.fill(-1);
    var regions = [];
    for (var p = 0; p < n; p++) {
      if (board[p] !== 0 || id[p] !== -1) continue;
      var rid = regions.length, stack = [p], cells = [], b = 0, w = 0;
      id[p] = rid;
      while (stack.length) {
        var q = stack.pop(); cells.push(q);
        var ns = nb[q];
        for (var i = 0; i < ns.length; i++) {
          var t = ns[i], v = board[t];
          if (v === 0) { if (id[t] === -1) { id[t] = rid; stack.push(t); } }
          else if (v === BLACK) b++;
          else if (v === WHITE) w++;
        }
      }
      regions.push({ id: rid, cells: cells, size: cells.length, black: b > 0, white: w > 0 });
    }
    return { id: id, regions: regions };
  }

  function territoryMap(board, dead) {
    var size = S.size, n = size * size;
    var b = board.slice();
    if (dead) dead.forEach(function (p) { if (b[p]) b[p] = 0; });
    var ri = regionsOf(b);
    var owner = new Int8Array(n);
    for (var i = 0; i < ri.regions.length; i++) {
      var r = ri.regions[i];
      var c = (r.black && !r.white) ? BLACK : ((r.white && !r.black) ? WHITE : 0);
      if (!c) continue;
      for (var k = 0; k < r.cells.length; k++) owner[r.cells[k]] = c;
    }
    return { owner: owner, regions: ri.regions };
  }

  /* ── 계가(한국식) ──────────────────────────────────────────── */
  function computeScore(dead) {
    var size = S.size, n = size * size;
    var b = S.board.slice();
    if (dead) dead.forEach(function (p) { if (b[p]) b[p] = 0; });
    var ri = regionsOf(b);
    var blackT = 0, whiteT = 0, neutral = 0;
    for (var i = 0; i < ri.regions.length; i++) {
      var r = ri.regions[i];
      if (r.black && !r.white) blackT += r.size;
      else if (r.white && !r.black) whiteT += r.size;
      else neutral += r.size;
    }
    var deadB = 0, deadW = 0;
    if (dead) {
      dead.forEach(function (p) {
        if (S.board[p] === BLACK) deadB++;
        else if (S.board[p] === WHITE) deadW++;
      });
    }
    var blackP = S.captures[BLACK], whiteP = S.captures[WHITE];
    var black = blackT + blackP + deadW;
    var white = whiteT + whiteP + deadB + S.komi;
    return {
      blackT: blackT, whiteT: whiteT, neutral: neutral,
      blackP: blackP, whiteP: whiteP, deadB: deadB, deadW: deadW,
      black: black, white: white, diff: black - white
    };
  }

  /* 형세용 — 미확정 빈터는 영향력으로 나눠 셈 */
  function influenceMap(board) {
    var size = S.size, n = size * size, v = new Float32Array(n), t = new Float32Array(n);
    for (var i = 0; i < n; i++) v[i] = board[i] === BLACK ? 1 : (board[i] === WHITE ? -1 : 0);
    var iters = size >= 17 ? 6 : 9, w = 0.55;
    for (var it = 0; it < iters; it++) {
      for (var y = 0; y < size; y++) {
        for (var x = 0; x < size; x++) {
          var p = y * size + x, sum = v[p], cnt = 1;
          if (x > 0) { sum += v[p - 1] * w; cnt += w; }
          if (x < size - 1) { sum += v[p + 1] * w; cnt += w; }
          if (y > 0) { sum += v[p - size] * w; cnt += w; }
          if (y < size - 1) { sum += v[p + size] * w; cnt += w; }
          t[p] = sum / cnt;
        }
      }
      for (var k = 0; k < n; k++) {
        if (board[k] === BLACK) t[k] = 1; else if (board[k] === WHITE) t[k] = -1;
      }
      v.set(t);
    }
    return v;
  }

  function estimateScore(dead) {
    var size = S.size, n = size * size;
    var b = S.board.slice();
    if (dead) dead.forEach(function (p) { if (b[p]) b[p] = 0; });
    var ri = regionsOf(b);
    var inf = influenceMap(b);
    var blackT = 0, whiteT = 0;
    for (var i = 0; i < ri.regions.length; i++) {
      var r = ri.regions[i];
      if (r.black && !r.white) { blackT += r.size; continue; }
      if (r.white && !r.black) { whiteT += r.size; continue; }
      for (var k = 0; k < r.cells.length; k++) {
        var v = inf[r.cells[k]];
        if (v > 0.06) blackT += 1; else if (v < -0.06) whiteT += 1;
      }
    }
    var deadB = 0, deadW = 0;
    if (dead) {
      dead.forEach(function (p) {
        if (S.board[p] === BLACK) deadB++; else if (S.board[p] === WHITE) deadW++;
      });
    }
    var black = Math.round(blackT + S.captures[BLACK] + deadW);
    var white = Math.round(whiteT + S.captures[WHITE] + deadB + S.komi);
    return { blackT: Math.round(blackT), whiteT: Math.round(whiteT), black: black, white: white, diff: black - white };
  }

  function resultText(diff) {
    if (Math.abs(diff) < 0.001) return '무승부';
    var win = diff > 0 ? '흑' : '백';
    var a = Math.abs(diff), whole = Math.floor(a), frac = a - whole;
    var amt;
    if (frac === 0) amt = whole + '집';
    else if (whole === 0) amt = '반집';
    else amt = whole + '집반';
    return win + ' ' + amt + ' 승';
  }

  /* 사석 1차 자동 추정 */
  function estimateDead(board) {
    var size = S.size, n = size * size, nb = neighbors(size);
    var ri = regionsOf(board);
    var dead = new Set(), seen = {};
    for (var p = 0; p < n; p++) {
      if (!board[p] || seen[p]) continue;
      var g = groupOf(board, size, p);
      for (var k = 0; k < g.stones.length; k++) seen[g.stones[k]] = 1;
      var libRegions = {};
      for (var l = 0; l < g.libs.length; l++) {
        var rid = ri.id[g.libs[l]];
        if (rid >= 0) libRegions[rid] = 1;
      }
      var eyes = 0, escape = false;
      for (var key in libRegions) {
        var r = ri.regions[key];
        if (!r) continue;
        var ownOnly = (g.color === BLACK) ? (r.black && !r.white) : (r.white && !r.black);
        if (ownOnly) eyes++;
        else if (r.size >= 8) escape = true;
      }
      var libs = g.libs.length;
      if (eyes >= 2 || escape) continue;
      if ((eyes === 0 && libs <= 3) || (eyes === 1 && libs <= 2)) {
        for (var k2 = 0; k2 < g.stones.length; k2++) dead.add(g.stones[k2]);
      }
    }
    return dead;
  }

  /* ── 대국 진행 ─────────────────────────────────────────────── */
  function newGame(opts) {
    var o = opts || {};
    S.size = o.size || 19;
    S.komi = typeof o.komi === 'number' ? o.komi : 6.5;
    S.handicap = o.handicap || 0;
    S.mode = o.mode === '2p' ? '2p' : 'ai';
    S.level = o.level || S.level || 'mid';
    var uc = o.userColor;
    if (uc !== BLACK && uc !== WHITE) uc = (Math.random() < 0.5 ? BLACK : WHITE);
    S.userColor = uc;
    if (S.handicap > 0) S.userColor = WHITE;
    S.names = { b: (o.nameB || '흑').slice(0, 12) || '흑', w: (o.nameW || '백').slice(0, 12) || '백' };

    S.board = new Int8Array(S.size * S.size);
    var hp = handicapPoints(S.size, S.handicap);
    for (var i = 0; i < hp.length; i++) S.board[hp[i]] = BLACK;
    S.captures = { 1: 0, 2: 0 };
    S.moves = [];
    S.turn = S.handicap > 0 ? WHITE : BLACK;
    S.hashes = [hashPos(S.board, S.turn)];
    S.koPoint = -1; S.passes = 0; S.lastMove = -1;
    S.scoring = false; S.dead = new Set(); S.over = false; S.result = null; S.resultCode = '';
    S.pending = -1; S.hint = -1; S.thinking = false;
    S.aiColor = S.mode === '2p' ? 0 : other(S.userColor);

    $('resumeBar').hidden = true;
    layout();
    save();
    render();
    maybeAI();
  }

  function applyMove(p, color) {
    var r = simulate(S.board, S.size, p, color);
    if (!r.ok) return false;
    S.board = r.board;
    S.captures[color] += r.captured.length;
    S.moves.push({ p: p, c: color, cap: r.captured.slice() });
    S.lastMove = p;
    S.passes = 0;
    S.turn = other(color);
    S.hashes.push(hashPos(S.board, S.turn));
    S.koPoint = -1;
    if (r.captured.length === 1) {
      var kp = r.captured[0];
      var t = simulate(S.board, S.size, kp, S.turn);
      if (t.ok) {
        var h2 = hashPos(t.board, other(S.turn));
        if (S.hashes.length >= 2 && h2 === S.hashes[S.hashes.length - 2]) S.koPoint = kp;
      }
    }
    return true;
  }

  function quietMove(p, color) {
    if (p < 0) {
      S.moves.push({ p: -1, c: color, cap: [] });
      S.passes++;
      S.turn = other(color);
      S.lastMove = -1;
      S.koPoint = -1;
      S.hashes.push(hashPos(S.board, S.turn));
      return true;
    }
    return applyMove(p, color);
  }

  function commitMove(p) {
    if (S.over || S.scoring) return;
    var chk = checkMove(p, S.turn);
    if (!chk.ok) { toast(chk.why, true); beep('bad'); return; }
    var color = S.turn;
    if (!applyMove(p, color)) { toast('둘 수 없는 자리입니다', true); return; }
    S.pending = -1;
    S.hint = -1;
    beep('place');
    save();
    render();
    maybeAI();
  }

  function doPass(silent) {
    if (S.over || S.scoring) return;
    if (!silent && S.passes === 1) { /* 두 번째 패스 → 종국 */ }
    var color = S.turn;
    quietMove(-1, color);
    S.pending = -1;
    S.hint = -1;
    if (!silent) beep('pass');
    save();
    render();
    if (S.passes >= 2) { startScoring(); return; }
    maybeAI();
  }

  function rebuild(keep) {
    var old = S.moves.slice();
    var size = S.size;
    S.board = new Int8Array(size * size);
    var hp = handicapPoints(size, S.handicap);
    for (var i = 0; i < hp.length; i++) S.board[hp[i]] = BLACK;
    S.captures = { 1: 0, 2: 0 };
    S.moves = [];
    S.turn = S.handicap > 0 ? WHITE : BLACK;
    S.hashes = [hashPos(S.board, S.turn)];
    S.koPoint = -1; S.passes = 0; S.lastMove = -1;
    for (var k = 0; k < keep && k < old.length; k++) {
      var m = old[k];
      if (m.p < 0) {
        S.moves.push({ p: -1, c: m.c, cap: [] });
        S.passes++;
        S.turn = other(m.c);
        S.lastMove = -1;
        S.hashes.push(hashPos(S.board, S.turn));
      } else {
        var r = simulate(S.board, size, m.p, m.c);
        if (!r.ok) break;
        S.board = r.board;
        S.captures[m.c] += r.captured.length;
        S.moves.push({ p: m.p, c: m.c, cap: r.captured.slice() });
        S.lastMove = m.p;
        S.passes = 0;
        S.turn = other(m.c);
        S.hashes.push(hashPos(S.board, S.turn));
      }
    }
    /* 마지막 수의 패 표시 복원 */
    var lastM = S.moves[S.moves.length - 1];
    if (lastM && lastM.p >= 0 && lastM.cap && lastM.cap.length === 1) {
      var kp = lastM.cap[0];
      var t = simulate(S.board, size, kp, S.turn);
      if (t.ok) {
        var h2 = hashPos(t.board, other(S.turn));
        if (S.hashes.length >= 2 && h2 === S.hashes[S.hashes.length - 2]) S.koPoint = kp;
      }
    }
    S.over = false; S.result = null; S.resultCode = '';
    S.scoring = false; S.dead = new Set();
    S.pending = -1; S.hint = -1;
  }

  function undo() {
    if (S.over) { toast('대국이 끝났습니다'); return; }
    if (!S.moves.length) { toast('되돌릴 수가 없습니다'); return; }
    if (S.thinking) { toast('AI가 생각 중입니다'); return; }
    var step = (S.mode === 'ai') ? ((S.turn === S.userColor) ? 2 : 1) : 1;
    while (step > 0 && S.moves.length) {
      S.moves.pop();
      step--;
    }
    rebuild(S.moves.length);
    if (S.scoring) S.scoring = false;
    beep('pass');
    save();
    render();
    toast('무르기 — ' + S.moves.length + '수로 되돌렸습니다');
    if (S.mode === 'ai' && S.turn === S.aiColor) maybeAI();
  }

  function resign() {
    if (S.over) return;
    var loser = S.mode === 'ai' ? S.userColor : S.turn;
    askConfirm('🏳️ 기권', (loser === BLACK ? '흑' : '백') + ' 기권하면 ' + (loser === BLACK ? '백' : '흑') + ' 불계승이 됩니다. 기권할까요?', '기권', function () {
      S.over = true;
      S.scoring = false;
      S.result = (loser === BLACK ? '백' : '흑') + ' 불계승';
      S.resultCode = (loser === BLACK ? 'W' : 'B') + '+R';
      save(); render(); showResult(null);
    });
  }

  /* ── 계가 ─────────────────────────────────────────────────── */
  function startScoring() {
    if (S.over) return;
    S.scoring = true;
    S.pending = -1; S.hint = -1;
    S.dead = estimateDead(S.board);
    beep('pass');
    save();
    render();
    toast('연속 두 번 패스 — 계가 모드입니다');
    var panel = $('scorePanel');
    if (panel && panel.scrollIntoView) {
      try { panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } catch (e) {}
    }
  }

  function toggleDead(p) {
    if (!S.board[p]) { toast('돌이 있는 자리를 눌러 주세요'); return; }
    var g = groupOf(S.board, S.size, p);
    var anyDead = false;
    for (var i = 0; i < g.stones.length; i++) if (S.dead.has(g.stones[i])) anyDead = true;
    for (var k = 0; k < g.stones.length; k++) {
      if (anyDead) S.dead.delete(g.stones[k]); else S.dead.add(g.stones[k]);
    }
    beep('pass');
    save();
    render();
  }

  function updateScorePanel() {
    var r = computeScore(S.dead);
    $('spBlack').textContent = '집 ' + r.blackT + ' + 따낸 돌 ' + (r.blackP + r.deadW) + ' = ' + r.black;
    $('spWhite').textContent = '집 ' + r.whiteT + ' + 따낸 돌 ' + (r.whiteP + r.deadB) + ' + 덤 ' + S.komi + ' = ' + r.white;
    var d = r.diff;
    $('spDiff').textContent = Math.abs(d) < 0.001 ? '무승부입니다'
      : (d > 0 ? '흑' : '백') + ' ' + (Math.abs(d) % 1 === 0 ? Math.abs(d) + '집' : (Math.floor(Math.abs(d)) === 0 ? '반집' : Math.floor(Math.abs(d)) + '집반')) + ' 앞섬';
  }

  function finishScore() {
    var r = computeScore(S.dead);
    S.over = true;
    S.scoring = false;
    S.result = resultText(r.diff);
    S.resultCode = (Math.abs(r.diff) < 0.001) ? '0' : ((r.diff > 0 ? 'B' : 'W') + '+' + Math.abs(r.diff));
    save();
    render();
    showResult(r);
  }

  function showResult(r) {
    var table = $('resultTable');
    var html = '<tr><th>구분</th><th>흑 ⚫</th><th>백 ⚪</th></tr>';
    if (r) {
      html += '<tr><td class="l">집 (빈 점)</td><td>' + r.blackT + '</td><td>' + r.whiteT + '</td></tr>';
      html += '<tr><td class="l">따낸 돌 (포로)</td><td>' + r.blackP + '</td><td>' + r.whiteP + '</td></tr>';
      html += '<tr><td class="l">판 위 사석</td><td>' + r.deadW + '</td><td>' + r.deadB + '</td></tr>';
      html += '<tr><td class="l">덤</td><td>0</td><td>' + S.komi + '</td></tr>';
      html += '<tr class="tot"><td class="l">합계</td><td>' + r.black + '</td><td>' + r.white + '</td></tr>';
    } else {
      html += '<tr><td class="l">따낸 돌 (포로)</td><td>' + S.captures[BLACK] + '</td><td>' + S.captures[WHITE] + '</td></tr>';
      html += '<tr class="tot"><td class="l">결과</td><td colspan="2">기권</td></tr>';
    }
    table.innerHTML = html;
    $('winLine').textContent = S.result || '—';
    openModal('mResult');
  }

  /* ── 형세 ─────────────────────────────────────────────────── */
  function showEstimate() {
    if (!S.moves.length) { toast('아직 둔 수가 없습니다'); return; }
    var dead = estimateDead(S.board);
    var r = estimateScore(dead);
    var tot = Math.max(1, r.black + r.white);
    var bp = Math.max(6, Math.min(94, Math.round(r.black / tot * 100)));
    $('barB').style.width = bp + '%';
    $('barW').style.width = (100 - bp) + '%';
    $('barBTx').textContent = '흑 ' + r.black;
    $('barWTx').textContent = '백 ' + r.white;
    var d = r.diff;
    $('estDiff').textContent = Math.abs(d) < 1 ? '형세는 거의 같습니다'
      : (d > 0 ? '흑이 ' : '백이 ') + (Math.abs(d) % 1 === 0 ? Math.abs(d) + '집' : '약 ' + Math.round(Math.abs(d)) + '집') + ' 앞섭니다';
    $('estNote').textContent = '흑 집 ' + r.blackT + ' · 백 집 ' + r.whiteT + ' (덤 ' + S.komi + '집 반영, 사석 ' + dead.size + '점 추정)';
    openModal('mEst');
  }

  /* ── AI ───────────────────────────────────────────────────── */
  var newGameOpts = { size: 19, handi: '0', mode: 'ai', level: 'mid', color: BLACK };

  var worker = null, workerBroken = false, aiSeq = 0;
  var aiPending = {}, aiPayload = {}, aiTimers = {};

  function getWorker() {
    if (worker || workerBroken) return worker;
    try {
      worker = new Worker('ai-worker.js');
      worker.onmessage = function (ev) {
        var d = ev.data || {};
        var cb = aiPending[d.id];
        if (cb) {
          delete aiPending[d.id];
          if (aiTimers[d.id]) { clearTimeout(aiTimers[d.id]); delete aiTimers[d.id]; }
          S.lastAI = d.info || null;
          cb(d.move, d.info);
        }
      };
      worker.onerror = function () {
        workerBroken = true;
        worker = null;
        /* 대기 중인 요청은 메인 스레드에서 처리 */
        for (var id in aiPending) {
          var cb = aiPending[id], pl = aiPayload[id];
          delete aiPending[id];
          if (aiTimers[id]) { clearTimeout(aiTimers[id]); delete aiTimers[id]; }
          localThink(pl, cb);
        }
      };
    } catch (e) {
      workerBroken = true;
      worker = null;
    }
    return worker;
  }

  function localThink(payload, cb) {
    setTimeout(function () {
      var mv = -1;
      try {
        if (window.YWBadukAI) {
          var out = window.YWBadukAI.think(payload);
          mv = out.move;
          S.lastAI = out.info || null;
        }
      } catch (e) { mv = -1; }
      cb(mv, S.lastAI);
    }, 40);
  }

  function askAI(level, cb) {
    var payload = {
      size: S.size, board: Array.prototype.slice.call(S.board), turn: S.turn,
      komi: S.komi, koPoint: S.koPoint, moveNumber: S.moves.length,
      lastMove: S.lastMove, passes: S.passes, level: level || S.level
    };
    var w = getWorker();
    if (!w) { localThink(payload, cb); return; }
    var id = ++aiSeq;
    aiPending[id] = cb;
    aiPayload[id] = payload;
    try { w.postMessage(payload); } catch (e) { delete aiPending[id]; localThink(payload, cb); return; }
    aiTimers[id] = setTimeout(function () {
      if (!aiPending[id]) return;
      delete aiPending[id];
      localThink(payload, cb);
    }, 12000);
  }

  function setThinking(on) {
    S.thinking = on;
    $('thinking').hidden = !on;
    renderControls();
  }

  function requestAIMove() {
    if (S.mode !== 'ai' || S.over || S.scoring) return;
    if (S.turn !== S.aiColor) return;
    setThinking(true);
    var t0 = Date.now();
    askAI(S.level, function (mv, info) {
      S.lastAI = info || null;
      var wait = Math.max(0, 300 - (Date.now() - t0));
      setTimeout(function () {
        setThinking(false);
        if (S.over || S.scoring) return;
        if (S.mode !== 'ai' || S.turn !== S.aiColor) return;
        if (mv >= 0 && mv < S.size * S.size && S.board[mv] === 0) {
          var chk = checkMove(mv, S.turn);
          if (chk.ok) {
            var color = S.turn;
            applyMove(mv, color);
            S.pending = -1; S.hint = -1;
            beep('place');
            save(); render();
            return;
          }
        }
        /* 둘 곳이 없거나 규칙상 불가 → 패스 */
        var fallback = -1;
        for (var p = 0; p < S.size * S.size; p++) {
          if (S.board[p]) continue;
          if (checkMove(p, S.turn).ok) { fallback = p; break; }
        }
        if (fallback >= 0 && mv >= 0) { commitMove(fallback); return; }
        doPass(true);
      }, wait);
    });
  }

  function maybeAI() { requestAIMove(); }

  function hint() {
    if (S.over || S.scoring) { toast('지금은 힌트를 쓸 수 없습니다'); return; }
    if (S.thinking) { toast('AI가 생각 중입니다'); return; }
    if (S.mode === 'ai' && S.turn !== S.userColor) { toast('내 차례에만 힌트를 볼 수 있습니다'); return; }
    setThinking(true);
    askAI('hard', function (mv) {
      setThinking(false);
      if (mv >= 0 && !S.board[mv]) {
        S.hint = mv;
        render();
        toast('💡 AI 추천: ' + label(mv));
      } else {
        toast('💡 지금은 패스가 좋습니다');
      }
    });
  }

  /* ── 소리 ─────────────────────────────────────────────────── */
  var actx = null;
  function beep(kind) {
    if (!S.sound) return;
    try {
      if (!actx) actx = new (window.AudioContext || window.webkitAudioContext)();
      if (actx.state === 'suspended') actx.resume();
      var t = actx.currentTime;
      var o = actx.createOscillator(), gn = actx.createGain();
      o.connect(gn); gn.connect(actx.destination);
      if (kind === 'bad') {
        o.type = 'square';
        o.frequency.setValueAtTime(190, t);
        o.frequency.exponentialRampToValueAtTime(110, t + 0.12);
        gn.gain.setValueAtTime(0.12, t);
        gn.gain.exponentialRampToValueAtTime(0.001, t + 0.16);
        o.start(t); o.stop(t + 0.17);
      } else if (kind === 'pass') {
        o.type = 'sine';
        o.frequency.setValueAtTime(330, t);
        o.frequency.exponentialRampToValueAtTime(220, t + 0.1);
        gn.gain.setValueAtTime(0.1, t);
        gn.gain.exponentialRampToValueAtTime(0.001, t + 0.13);
        o.start(t); o.stop(t + 0.14);
      } else {
        /* 바둑돌 놓는 소리 — 짧은 나무 두드림 */
        o.type = 'triangle';
        o.frequency.setValueAtTime(620, t);
        o.frequency.exponentialRampToValueAtTime(230, t + 0.06);
        gn.gain.setValueAtTime(0.22, t);
        gn.gain.exponentialRampToValueAtTime(0.001, t + 0.09);
        o.start(t); o.stop(t + 0.1);
        if (actx.createBuffer) {
          var len = Math.floor(actx.sampleRate * 0.045);
          var buf = actx.createBuffer(1, len, actx.sampleRate);
          var ch = buf.getChannelData(0);
          for (var i = 0; i < len; i++) ch[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3);
          var src = actx.createBufferSource(), ng = actx.createGain();
          src.buffer = buf; ng.gain.value = 0.16;
          src.connect(ng); ng.connect(actx.destination);
          src.start(t);
        }
      }
    } catch (e) {}
  }

  /* ── 화면 갱신 ─────────────────────────────────────────────── */
  function metaText() {
    var t = S.size + '×' + S.size + ' · ' + (S.komi > 0 ? '덤 ' + S.komi + '집' : '덤 없음');
    if (S.handicap > 0) t += ' · 접' + S.handicap + '점';
    t += ' · ' + (S.mode === '2p' ? '2인 대국' : LEVEL_NAME[S.level] + ' AI');
    if (S.mode === 'ai') t += ' · 내 돌 ' + (S.userColor === BLACK ? '흑' : '백');
    return t;
  }

  function renderControls() {
    var busy = S.thinking;
    var myTurn = S.mode === '2p' || S.turn === S.userColor;
    $('btnUndo').disabled = S.over || !S.moves.length || busy;
    $('btnPass').disabled = S.over || S.scoring || busy || !myTurn;
    $('btnResign').disabled = S.over || S.scoring;
    $('btnHint').disabled = S.over || S.scoring || busy || !myTurn;
    $('btnEstimate').disabled = S.over || !S.moves.length;
    $('btnScore').disabled = S.over;
    $('btnPlace').disabled = S.pending < 0;
  }

  function render() {
    var dot = $('turnDot'), tx = $('turnTx');
    if (S.over) {
      dot.className = 'tdot none';
      tx.innerHTML = (S.result || '대국 종료') + '<small>새 대국으로 다시 시작하세요</small>';
    } else if (S.scoring) {
      dot.className = 'tdot none';
      tx.innerHTML = '계가 모드<small>죽은 돌을 눌러 조정하세요</small>';
    } else if (S.thinking) {
      dot.className = 'tdot' + (S.turn === WHITE ? ' w' : '');
      tx.innerHTML = 'AI 생각 중…<small>잠시만 기다려 주세요</small>';
    } else {
      dot.className = 'tdot' + (S.turn === WHITE ? ' w' : '');
      var who = S.mode === '2p' ? '번갈아 두기' : (S.turn === S.userColor ? '내 차례' : 'AI 차례');
      tx.innerHTML = (S.turn === BLACK ? '흑' : '백') + ' 차례<small>' + who + ' · ' + S.size + '×' + S.size + '</small>';
    }
    $('capB').textContent = S.captures[BLACK];
    $('capW').textContent = S.captures[WHITE];
    $('moveNo').textContent = S.moves.filter(function (m) { return m.p >= 0; }).length;
    $('metaTx').textContent = metaText();

    $('scorePanel').hidden = !S.scoring;
    if (S.scoring) updateScorePanel();
    updateConfirmBar();
    renderControls();
    renderLog();
    draw();
  }

  function updateConfirmBar() {
    var bar = $('confirmBar');
    if (S.pending >= 0 && !S.over && !S.scoring) {
      bar.hidden = false;
      $('cbTx').textContent = '착수 지점 ' + label(S.pending) + ' — 착수 버튼이나 같은 자리를 다시 누르세요';
    } else {
      bar.hidden = true;
    }
    $('btnPlace').disabled = S.pending < 0;
  }

  function renderLog() {
    var box = $('log');
    var arr = [];
    var num = 0;
    for (var i = 0; i < S.moves.length; i++) if (S.moves[i].p >= 0) num++;
    var start = Math.max(0, S.moves.length - 7);
    for (var k = start; k < S.moves.length; k++) {
      var m = S.moves[k];
      var seq = 0;
      for (var j = 0; j <= k; j++) if (S.moves[j].p >= 0) seq++;
      var who = m.c === BLACK ? '⚫' : '⚪';
      var txt = (m.p < 0 ? '패스' : label(m.p));
      if (m.cap && m.cap.length) txt += ' (따냄 ' + m.cap.length + ')';
      arr.push('<div>' + seq + '. ' + who + ' ' + txt + '</div>');
    }
    if (!arr.length) arr.push('<div>아직 둔 수가 없습니다. 판을 눌러 첫 수를 두세요.</div>');
    box.innerHTML = arr.join('');
    box.scrollTop = box.scrollHeight;
  }

  /* ── 저장 ─────────────────────────────────────────────────── */
  function save() {
    try {
      var o = {
        v: 1, size: S.size, komi: S.komi, handicap: S.handicap, mode: S.mode, level: S.level,
        userColor: S.userColor, names: S.names, moves: S.moves.map(function (m) { return [m.p, m.c]; }),
        scoring: S.scoring, dead: Array.from(S.dead), over: S.over, result: S.result,
        resultCode: S.resultCode, savedAt: Date.now()
      };
      localStorage.setItem(SAVE_KEY, JSON.stringify(o));
    } catch (e) {}
  }

  function saveSettings() {
    try {
      localStorage.setItem(SET_KEY, JSON.stringify({
        confirmTap: S.confirmTap, zoom: S.zoom, showNumbers: S.showNumbers,
        sound: S.sound, showCoords: S.showCoords, level: S.level
      }));
    } catch (e) {}
  }

  function loadSettings() {
    try {
      var raw = localStorage.getItem(SET_KEY);
      if (!raw) return;
      var o = JSON.parse(raw);
      if (typeof o.confirmTap === 'boolean') S.confirmTap = o.confirmTap;
      if (typeof o.zoom === 'number') S.zoom = o.zoom;
      if (typeof o.showNumbers === 'boolean') S.showNumbers = o.showNumbers;
      if (typeof o.sound === 'boolean') S.sound = o.sound;
      if (typeof o.showCoords === 'boolean') S.showCoords = o.showCoords;
      if (o.level) S.level = o.level;
    } catch (e) {}
  }

  function restore() {
    var raw = null;
    try { raw = localStorage.getItem(SAVE_KEY); } catch (e) {}
    if (!raw) return false;
    var o;
    try { o = JSON.parse(raw); } catch (e) { return false; }
    if (!o || !o.moves || !o.moves.length) return false;
    S.size = o.size || 19;
    S.komi = typeof o.komi === 'number' ? o.komi : 6.5;
    S.handicap = o.handicap || 0;
    S.mode = o.mode === '2p' ? '2p' : 'ai';
    S.level = o.level || 'mid';
    S.userColor = o.userColor === WHITE ? WHITE : BLACK;
    S.names = o.names || { b: '흑', w: '백' };
    S.aiColor = S.mode === '2p' ? 0 : other(S.userColor);
    S.moves = o.moves.map(function (m) { return { p: m[0], c: m[1], cap: [] }; });
    S.board = new Int8Array(S.size * S.size);
    var hp = handicapPoints(S.size, S.handicap);
    for (var i = 0; i < hp.length; i++) S.board[hp[i]] = BLACK;
    S.hashes = [hashPos(S.board, S.handicap > 0 ? WHITE : BLACK)];
    S.captures = { 1: 0, 2: 0 };
    S.turn = S.handicap > 0 ? WHITE : BLACK;
    S.koPoint = -1; S.passes = 0; S.lastMove = -1;
    var orig = S.moves.slice();
    S.moves = [];
    for (var k = 0; k < orig.length; k++) {
      var m = orig[k];
      if (m.p < 0) {
        S.moves.push({ p: -1, c: m.c, cap: [] });
        S.passes++;
        S.turn = other(m.c);
        S.lastMove = -1;
        S.hashes.push(hashPos(S.board, S.turn));
      } else {
        var r = simulate(S.board, S.size, m.p, m.c);
        if (!r.ok) break;
        S.board = r.board;
        S.captures[m.c] += r.captured.length;
        S.moves.push({ p: m.p, c: m.c, cap: r.captured.slice() });
        S.lastMove = m.p;
        S.passes = 0;
        S.turn = other(m.c);
        S.hashes.push(hashPos(S.board, S.turn));
      }
    }
    var lastM = S.moves[S.moves.length - 1];
    if (lastM && lastM.p >= 0 && lastM.cap && lastM.cap.length === 1) {
      var kp = lastM.cap[0];
      var t = simulate(S.board, S.size, kp, S.turn);
      if (t.ok) {
        var h2 = hashPos(t.board, other(S.turn));
        if (S.hashes.length >= 2 && h2 === S.hashes[S.hashes.length - 2]) S.koPoint = kp;
      }
    }
    S.dead = new Set(o.dead || []);
    S.scoring = !!o.scoring;
    S.over = !!o.over;
    S.result = o.result || null;
    S.resultCode = o.resultCode || '';
    S.pending = -1; S.hint = -1;
    return true;
  }

  /* ── 기보(SGF) ─────────────────────────────────────────────── */
  function sgfCoord(p) {
    if (p < 0) return '';
    var o = pxy(p);
    return LETTERS_ABC[o.x] + LETTERS_ABC[o.y];
  }
  var LETTERS_ABC = 'abcdefghijklmnopqrstuvwxyz';

  function escapeSgf(s) {
    return String(s || '').replace(/\\/g, '\\\\').replace(/\]/g, '\\]');
  }

  function toSGF() {
    var s = '(;GM[1]FF[4]CA[UTF-8]AP[YW바둑:' + APP_VER + ']';
    s += 'SZ[' + S.size + ']KM[' + S.komi + ']HA[' + S.handicap + ']RU[Korean]';
    s += 'PB[' + escapeSgf(S.names.b) + ']PW[' + escapeSgf(S.names.w) + ']';
    s += 'DT[' + ymd() + ']';
    if (S.resultCode) s += 'RE[' + S.resultCode + ']';
    if (S.handicap > 0) {
      var hp = handicapPoints(S.size, S.handicap);
      s += 'AB';
      for (var i = 0; i < hp.length; i++) s += '[' + sgfCoord(hp[i]) + ']';
    }
    for (var k = 0; k < S.moves.length; k++) {
      var m = S.moves[k];
      s += ';' + (m.c === BLACK ? 'B' : 'W') + '[' + sgfCoord(m.p) + ']';
    }
    s += ')';
    return s;
  }

  function downloadSGF() {
    var text = toSGF();
    try {
      var blob = new Blob([text], { type: 'application/x-go-sgf;charset=utf-8' });
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'YW바둑-' + ymd() + '-' + (S.moves.length) + '수.sgf';
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
      toast('기보를 내려받았습니다');
    } catch (e) {
      toast('기보 저장에 실패했습니다', true);
    }
  }

  function parseSGF(text) {
    var out = { size: 19, komi: 6.5, handicap: 0, ab: [], moves: [] };
    var m = /SZ\[(\d+)\]/.exec(text);
    if (m) out.size = parseInt(m[1], 10);
    var km = /KM\[([-\d.]+)\]/.exec(text);
    if (km) out.komi = parseFloat(km[1]);
    var ha = /HA\[(\d+)\]/.exec(text);
    if (ha) out.handicap = parseInt(ha[1], 10);
    var ab = /AB((?:\[[a-zA-Z]{0,2}\])+)/.exec(text);
    if (ab) {
      var re = /\[([a-zA-Z]{0,2})\]/g, mm;
      while ((mm = re.exec(ab[1]))) {
        if (mm[1].length === 2) out.ab.push(sgfToPoint(mm[1], out.size));
      }
    }
    var re2 = /;\s*([BW])\s*\[([a-zA-Z]{0,2})\]/g, mv;
    while ((mv = re2.exec(text))) {
      var p = mv[2].length === 2 ? sgfToPoint(mv[2], out.size) : -1;
      out.moves.push({ p: p, c: mv[1] === 'B' ? BLACK : WHITE });
    }
    return out;
  }

  function sgfToPoint(s, size) {
    var x = LETTERS_ABC.indexOf(s[0]), y = LETTERS_ABC.indexOf(s[1]);
    if (x < 0 || y < 0 || x >= size || y >= size) return -1;
    if (size <= 19 && s[0] === 't' && s[1] === 't') return -1;
    return y * size + x;
  }

  function loadSGF(text) {
    var g;
    try { g = parseSGF(text); } catch (e) { toast('기보를 읽을 수 없습니다', true); return; }
    if (!g.moves.length && !g.ab.length) { toast('기보에 수가 없습니다', true); return; }
    S.size = (g.size >= 5 && g.size <= 25) ? g.size : 19;
    S.komi = isNaN(g.komi) ? 6.5 : g.komi;
    S.handicap = g.ab.length ? 2 : (g.handicap || 0);
    S.mode = '2p';
    S.level = S.level;
    S.userColor = BLACK;
    S.aiColor = 0;
    S.board = new Int8Array(S.size * S.size);
    if (g.ab.length) {
      for (var i = 0; i < g.ab.length; i++) S.board[g.ab[i]] = BLACK;
      S.handicap = Math.min(9, Math.max(2, g.ab.length));
    } else {
      var hp = handicapPoints(S.size, S.handicap);
      for (var k = 0; k < hp.length; k++) S.board[hp[k]] = BLACK;
    }
    S.moves = [];
    S.captures = { 1: 0, 2: 0 };
    S.turn = g.moves.length ? g.moves[0].c : (S.handicap > 0 ? WHITE : BLACK);
    S.hashes = [hashPos(S.board, S.turn)];
    S.koPoint = -1; S.passes = 0; S.lastMove = -1;
    S.over = false; S.result = null; S.resultCode = ''; S.scoring = false; S.dead = new Set();
    S.pending = -1; S.hint = -1;
    for (var n = 0; n < g.moves.length; n++) {
      var m = g.moves[n];
      if (m.p < 0) {
        S.moves.push({ p: -1, c: m.c, cap: [] });
        S.passes++;
        S.turn = other(m.c);
        S.lastMove = -1;
        S.hashes.push(hashPos(S.board, S.turn));
        continue;
      }
      var r = simulate(S.board, S.size, m.p, m.c);
      if (!r.ok) break;
      S.board = r.board;
      S.captures[m.c] += r.captured.length;
      S.moves.push({ p: m.p, c: m.c, cap: r.captured.slice() });
      S.lastMove = m.p;
      S.passes = 0;
      S.turn = other(m.c);
      S.hashes.push(hashPos(S.board, S.turn));
    }
    closeModal('mSgf');
    layout();
    save();
    render();
    toast('기보를 불러왔습니다 (' + S.size + '×' + S.size + ' · ' + S.moves.length + '수)');
  }

  /* ── 입력 ─────────────────────────────────────────────────── */
  function hitTest(clientX, clientY) {
    var r = cv.getBoundingClientRect();
    var x = clientX - r.left, y = clientY - r.top;
    var i = Math.round((x - geo.pad) / geo.cell);
    var j = Math.round((y - geo.pad) / geo.cell);
    if (i < 0 || i >= S.size || j < 0 || j >= S.size) return -1;
    var cx0 = geo.pad + i * geo.cell, cy0 = geo.pad + j * geo.cell;
    var d = Math.sqrt((x - cx0) * (x - cx0) + (y - cy0) * (y - cy0));
    if (d > geo.cell * 0.74) return -1;
    return j * S.size + i;
  }

  function onBoardTap(clientX, clientY) {
    if (S.over) { toast('대국이 끝났습니다 — 새 대국을 시작하세요'); return; }
    var p = hitTest(clientX, clientY);
    if (p < 0) return;
    if (S.scoring) { toggleDead(p); return; }
    if (S.thinking) { toast('AI가 생각 중입니다'); return; }
    if (S.mode === 'ai' && S.turn !== S.userColor) { toast('AI 차례입니다'); return; }
    if (S.board[p] !== 0) { toast('이미 돌이 있습니다'); beep('bad'); return; }
    var chk = checkMove(p, S.turn);
    if (!chk.ok) { toast(chk.why, true); beep('bad'); return; }
    if (S.confirmTap) {
      if (S.pending === p) { commitMove(p); return; }
      S.pending = p;
      beep('pass');
      render();
    } else {
      commitMove(p);
    }
  }

  /* ── 이벤트 연결 ───────────────────────────────────────────── */
  function wire() {
    var tapInfo = null;
    cv.addEventListener('pointerdown', function (e) {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      tapInfo = { x: e.clientX, y: e.clientY, t: Date.now(), id: e.pointerId };
    });
    cv.addEventListener('pointerup', function (e) {
      if (!tapInfo || tapInfo.id !== e.pointerId) { tapInfo = null; return; }
      var dx = e.clientX - tapInfo.x, dy = e.clientY - tapInfo.y;
      var far = Math.sqrt(dx * dx + dy * dy) > 14;
      var slow = Date.now() - tapInfo.t > 900;
      tapInfo = null;
      if (far || slow) return;
      onBoardTap(e.clientX, e.clientY);
    });
    cv.addEventListener('pointercancel', function () { tapInfo = null; });
    cv.addEventListener('contextmenu', function (e) { e.preventDefault(); });

    $('btnPlace').addEventListener('click', function () {
      if (S.pending >= 0) commitMove(S.pending);
    });
    $('btnPlaceCancel').addEventListener('click', function () {
      S.pending = -1; render();
    });

    document.querySelectorAll('.zbtn[data-zoom]').forEach(function (b) {
      b.addEventListener('click', function () {
        S.zoom = parseFloat(b.getAttribute('data-zoom')) || 1;
        document.querySelectorAll('.zbtn[data-zoom]').forEach(function (x) { x.classList.toggle('on', x === b); });
        saveSettings();
        layout();
      });
    });
    $('btnConfirmToggle').addEventListener('click', function () {
      S.confirmTap = !S.confirmTap;
      this.classList.toggle('on', S.confirmTap);
      this.textContent = S.confirmTap ? '확인 착수' : '바로 착수';
      S.pending = -1;
      saveSettings();
      render();
      toast(S.confirmTap ? '첫 탭은 미리보기, 다시 눌러 확정합니다' : '탭하면 바로 착수합니다');
    });

    $('btnNew').addEventListener('click', openNewDialog);
    $('btnResumeSave') && $('btnResumeSave').addEventListener('click', openNewDialog);
    $('btnDiscardSave') && $('btnDiscardSave').addEventListener('click', function () { $('resumeBar').hidden = true; });
    $('btnNewAfterResult').addEventListener('click', function () { closeModal('mResult'); openNewDialog(); });
    $('btnConfirmYes').addEventListener('click', function () {
      var fn = confirmYes;
      confirmYes = null;
      closeModal('mConfirm');
      if (fn) fn();
    });
    $('btnUndo').addEventListener('click', undo);
    $('btnPass').addEventListener('click', function () { doPass(false); });
    $('btnResign').addEventListener('click', resign);
    $('btnHint').addEventListener('click', hint);
    $('btnEstimate').addEventListener('click', showEstimate);
    $('btnScore').addEventListener('click', function () {
      if (S.scoring) { toast('이미 계가 모드입니다'); return; }
      askConfirm('🧮 계가 시작', '지금 국면에서 계가를 시작할까요? 죽은 돌을 직접 조정할 수 있습니다.', '계가 시작', startScoring);
    });
    $('btnSgf').addEventListener('click', function () { openModal('mSgf'); });
    $('btnRules').addEventListener('click', function () { openModal('mRules'); });
    $('btnHelp').addEventListener('click', function () { openModal('mRules'); });
    $('btnSettings').addEventListener('click', openSettings);
    $('btnFinishScore').addEventListener('click', finishScore);
    $('btnResumePlay').addEventListener('click', function () {
      S.scoring = false;
      S.dead = new Set();
      S.passes = 0;
      save(); render();
      toast('계가를 취소하고 다시 둡니다');
      maybeAI();
    });
    $('btnEstToScore').addEventListener('click', function () { closeModal('mEst'); startScoring(); });

    $('btnSgfSave').addEventListener('click', downloadSGF);
    $('btnSgfLoad').addEventListener('click', function () { $('sgfFile').click(); });
    $('sgfFile').addEventListener('change', function (e) {
      var f = e.target.files && e.target.files[0];
      if (!f) return;
      var fr = new FileReader();
      fr.onload = function () { loadSGF(String(fr.result || '')); };
      fr.readAsText(f);
      e.target.value = '';
    });
    $('btnClearSave').addEventListener('click', function () {
      askConfirm('저장 지우기', '저장된 대국 기록을 지우고 새 대국을 시작할까요?', '지우기', function () {
        try { localStorage.removeItem(SAVE_KEY); } catch (e) {}
        closeModal('mSet');
        newGame({ size: S.size, komi: S.komi, handicap: S.handicap, mode: S.mode, level: S.level, userColor: S.userColor, nameB: S.names.b, nameW: S.names.w });
        toast('저장을 지우고 새 대국을 시작했습니다');
      });
    });

    /* 모달 닫기 */
    document.querySelectorAll('[data-close]').forEach(function (b) {
      b.addEventListener('click', function () { closeModal(b.getAttribute('data-close')); });
    });
    document.querySelectorAll('.modal').forEach(function (m) {
      m.addEventListener('click', function (e) { if (e.target === m) m.hidden = true; });
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { closeAll(); S.pending = -1; render(); }
    });

    /* 새 대국 다이얼로그 */
    var ng = newGameOpts;
    function segPick(sel, fn) {
      document.querySelectorAll(sel + ' button').forEach(function (b) {
        b.addEventListener('click', function () {
          document.querySelectorAll(sel + ' button').forEach(function (x) { x.classList.toggle('on', x === b); });
          fn(b.getAttribute('data-v'));
        });
      });
    }
    segPick('#segSize', function (v) { ng.size = parseInt(v, 10) || 19; });
    segPick('#segMode', function (v) {
      ng.mode = v;
      $('fLevel').hidden = v === '2p';
      $('fColor').hidden = v === '2p';
    });
    segPick('#segLevel', function (v) { ng.level = v; });
    segPick('#segColor', function (v) { ng.color = parseInt(v, 10); });
    $('selHandicap').addEventListener('change', function () {
      ng.handi = this.value;
      var h = parseInt(this.value, 10) || 0;
      $('handiHint').hidden = h === 0;
    });

    $('btnStartGame').addEventListener('click', function () {
      var h = parseInt(ng.handi, 10) || 0;
      var komi = (ng.handi === '0j') ? 0 : (h > 0 ? 0 : 6.5);
      newGame({
        size: ng.size, komi: komi, handicap: h, mode: ng.mode, level: ng.level,
        userColor: ng.color, nameB: $('inNameB').value, nameW: $('inNameW').value
      });
      closeModal('mNew');
      layout();
      toast('새 대국 — ' + ng.size + '×' + ng.size + (h > 0 ? ' 접' + h + '점' : (komi > 0 ? ' 덤 6.5집' : ' 정선'))
        + (ng.mode === '2p' ? ' · 2인 대국' : ' · 내 돌 ' + (S.userColor === BLACK ? '흑' : '백')));
    });

    /* 설정 */
    segPick('#segConfirm', function (v) {
      S.confirmTap = v === 'on';
      $('btnConfirmToggle').classList.toggle('on', S.confirmTap);
      $('btnConfirmToggle').textContent = S.confirmTap ? '확인 착수' : '바로 착수';
      S.pending = -1;
      saveSettings(); render();
    });
    segPick('#segLevel2', function (v) {
      S.level = v;
      saveSettings(); render();
      toast('AI 난이도: ' + LEVEL_NAME[v]);
    });
    document.querySelectorAll('#segView button').forEach(function (b) {
      var k = b.getAttribute('data-k');
      b.classList.toggle('on', !!S[k]);
      b.addEventListener('click', function () {
        S[k] = !S[k];
        b.classList.toggle('on', S[k]);
        saveSettings();
        render();
      });
    });

    window.addEventListener('resize', function () { layout(); });
    if (window.ResizeObserver) {
      var ro = new ResizeObserver(function () { layout(); });
      ro.observe(elWrap.parentElement || elWrap);
    }
  }

  function openNewDialog() {
    /* 지금 설정을 기본값으로 */
    newGameOpts.size = S.size;
    newGameOpts.handi = S.handicap > 0 ? String(S.handicap) : (S.komi === 0 ? '0j' : '0');
    newGameOpts.mode = S.mode;
    newGameOpts.level = S.level;
    newGameOpts.color = S.userColor;
    $('segSize').querySelectorAll('button').forEach(function (b) {
      b.classList.toggle('on', parseInt(b.getAttribute('data-v'), 10) === S.size);
    });
    $('segLevel').querySelectorAll('button').forEach(function (b) {
      b.classList.toggle('on', b.getAttribute('data-v') === S.level);
    });
    $('segMode').querySelectorAll('button').forEach(function (b) {
      b.classList.toggle('on', b.getAttribute('data-v') === S.mode);
    });
    $('segLevel').querySelectorAll('button').forEach(function (b) {
      b.classList.toggle('on', b.getAttribute('data-v') === S.level);
    });
    $('segColor').querySelectorAll('button').forEach(function (b) {
      b.classList.toggle('on', parseInt(b.getAttribute('data-v'), 10) === S.userColor);
    });
    $('selHandicap').value = newGameOpts.handi;
    $('handiHint').hidden = !(S.handicap > 0);
    $('fLevel').hidden = S.mode === '2p';
    $('fColor').hidden = S.mode === '2p';
    $('inNameB').value = S.names.b;
    $('inNameW').value = S.names.w;
    openModal('mNew');
  }

  function openSettings() {
    $('segConfirm').querySelectorAll('button').forEach(function (b) {
      b.classList.toggle('on', (b.getAttribute('data-v') === 'on') === S.confirmTap);
    });
    $('segLevel2').querySelectorAll('button').forEach(function (b) {
      b.classList.toggle('on', b.getAttribute('data-v') === S.level);
    });
    document.querySelectorAll('#segView button').forEach(function (b) {
      b.classList.toggle('on', !!S[b.getAttribute('data-k')]);
    });
    openModal('mSet');
  }

  /* ── 시작 ─────────────────────────────────────────────────── */
  function init() {
    loadSettings();
    wire();

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('./sw.js').catch(function () {});
    }

    /* 화면 표시 버튼 초기 상태 */
    function syncUI() {
      $('btnConfirmToggle').classList.toggle('on', S.confirmTap);
      $('btnConfirmToggle').textContent = S.confirmTap ? '확인 착수' : '바로 착수';
      document.querySelectorAll('.zbtn[data-zoom]').forEach(function (b) {
        b.classList.toggle('on', parseFloat(b.getAttribute('data-zoom')) === S.zoom);
      });
    }

    var restored = false;
    try { restored = restore(); } catch (e) { restored = false; }
    if (!restored) {
      newGame({ size: 19, komi: 6.5, handicap: 0, mode: 'ai', level: S.level, userColor: BLACK });
    } else {
      syncUI();
      layout();
      render();
      $('resumeTx').textContent = '이어서 두는 중 — ' + S.size + '×' + S.size + ' · ' + S.moves.length + '수';
      $('resumeBar').hidden = false;
      if (!S.over && !S.scoring && S.mode === 'ai' && S.turn === S.aiColor) maybeAI();
    }
    syncUI();
    layout();
    render();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  /* 테스트용 노출 */
  window.__YWBaduk = {
    S: S, geo: geo, newGame: newGame, commitMove: commitMove, doPass: doPass, undo: undo,
    startScoring: startScoring, finishScore: finishScore, computeScore: computeScore,
    estimateDead: estimateDead, checkMove: checkMove, simulate: simulate, hashPos: hashPos,
    label: label, layout: layout, toSGF: toSGF, loadSGF: loadSGF, applyMove: applyMove,
    rebuild: rebuild, estimateScore: estimateScore, toggleDead: toggleDead, render: render
  };
})();
