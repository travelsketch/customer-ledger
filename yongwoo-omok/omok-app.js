/*!
 * YW오목 — 화면(캔버스 판), 착수·금수 안내, AI 응수, 무르기·힌트·전적, 효과음.
 * 규칙은 omok-rules.js, 인공지능은 omok-ai.js 가 맡습니다.
 */
(function () {
  'use strict';

  var R = window.OmokRules, AI = window.OmokAI;
  var SIZE = R.SIZE, BLACK = R.BLACK, WHITE = R.WHITE;
  var LS_SET = 'ywOmokSettings.v1', LS_REC = 'ywOmokRecord.v1';
  var LEVEL_NAME = { easy: '초급', mid: '중급', hard: '상급' };
  var DEFAULT_SETTINGS = { mode: 'ai', level: 'mid', myColor: 'black', forbidMode: 'both', confirm: false, sound: true };

  function $(id) { return document.getElementById(id); }
  function clampSettings(o) {
    var s = Object.assign({}, DEFAULT_SETTINGS);
    if (!o || typeof o !== 'object') return s;
    if (o.mode === 'ai' || o.mode === 'pp') s.mode = o.mode;
    if (LEVEL_NAME[o.level]) s.level = o.level;
    if (o.myColor === 'black' || o.myColor === 'white') s.myColor = o.myColor;
    if (o.forbidMode === 'black' || o.forbidMode === 'both') s.forbidMode = o.forbidMode;
    s.confirm = !!o.confirm;
    s.sound = o.sound !== false;
    return s;
  }
  function loadJSON(key, fallback) {
    try {
      var raw = localStorage.getItem(key);
      if (!raw) return fallback;
      return JSON.parse(raw);
    } catch (e) { return fallback; }
  }
  function saveJSON(key, v) {
    try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { /* 저장 못 해도 계속 */ }
  }

  var S = clampSettings(loadJSON(LS_SET, null));
  var G = {
    board: R.createBoard(SIZE),
    history: [],
    turn: BLACK,
    status: 'playing',      // playing | thinking | over
    winner: 0,
    winLine: null,
    pending: null,
    hint: null,
    busy: false,
    gen: 0,
    forbidden: [],
    lastForbiddenCount: 0
  };

  /* ── 화면 요소 ─────────────────────────────────────── */
  var el = {
    canvas: $('board'),
    wrap: $('boardWrap'),
    turnDot: $('turnDot'), turnTx: $('turnTx'), turnSub: $('turnSub'), moveNo: $('moveNo'),
    barSub: $('barSub'), modeTx: $('modeTx'), boardFoot: $('boardFoot'),
    confirmBar: $('confirmBar'), cbTx: $('cbTx'),
    resultCard: $('resultCard'), resTitle: $('resTitle'), resSub: $('resSub'),
    recWin: $('recWin'), recLose: $('recLose'), recDraw: $('recDraw'),
    toast: $('toast'), sheet: $('sheetModal'), help: $('helpModal'),
    btnSound: $('btnSound'), btnUndo: $('btnUndo'), btnHint: $('btnHint'),
    fieldLevel: $('fieldLevel'), fieldColor: $('fieldColor')
  };
  var ctx = el.canvas.getContext('2d');
  var bgCanvas = document.createElement('canvas');
  var bgc = bgCanvas.getContext('2d');
  var geo = { size: 0, pad: 0, gap: 0, dpr: 1 };

  /* ── 효과음 (Web Audio 합성, 외부 파일 없음) ────────── */
  var Sound = (function () {
    var ac = null, noise = null;
    function acx() {
      if (!S.sound) return null;
      if (!ac) {
        var AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return null;
        try { ac = new AC(); } catch (e) { return null; }
      }
      if (ac.state === 'suspended' && ac.resume) ac.resume();
      return ac;
    }
    function noiseBuf(c) {
      if (!noise) {
        var n = Math.floor(c.sampleRate * 0.08);
        noise = c.createBuffer(1, n, c.sampleRate);
        var d = noise.getChannelData(0);
        for (var i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / n, 2);
      }
      return noise;
    }
    function tone(c, t, f0, f1, dur, type, vol) {
      var o = c.createOscillator(), g = c.createGain();
      o.type = type || 'sine';
      o.frequency.setValueAtTime(f0, t);
      if (f1 && f1 !== f0) o.frequency.exponentialRampToValueAtTime(Math.max(30, f1), t + dur);
      g.gain.setValueAtTime(vol, t);
      g.gain.exponentialRampToValueAtTime(0.0008, t + dur);
      o.connect(g).connect(c.destination);
      o.start(t); o.stop(t + dur + 0.02);
    }
    return {
      place: function () {
        var c = acx(); if (!c) return;
        var t = c.currentTime;
        var src = c.createBufferSource(); src.buffer = noiseBuf(c);
        var bp = c.createBiquadFilter(); bp.type = 'bandpass'; bp.frequency.value = 1700; bp.Q.value = 1.1;
        var g = c.createGain();
        g.gain.setValueAtTime(0.30, t); g.gain.exponentialRampToValueAtTime(0.001, t + 0.07);
        src.connect(bp).connect(g).connect(c.destination);
        src.start(t); src.stop(t + 0.09);
        tone(c, t, 330, 120, 0.10, 'sine', 0.16);
      },
      win: function () {
        var c = acx(); if (!c) return;
        var t = c.currentTime;
        [523, 659, 784, 1047].forEach(function (f, i) { tone(c, t + i * 0.11, f, f, 0.22, 'triangle', 0.16); });
      },
      lose: function () {
        var c = acx(); if (!c) return;
        var t = c.currentTime;
        [392, 330, 262].forEach(function (f, i) { tone(c, t + i * 0.14, f, f, 0.26, 'sine', 0.15); });
      },
      bad: function () {
        var c = acx(); if (!c) return;
        var t = c.currentTime;
        tone(c, t, 150, 96, 0.16, 'square', 0.10);
      },
      tap: function () {
        var c = acx(); if (!c) return;
        tone(c, c.currentTime, 720, 640, 0.05, 'triangle', 0.07);
      }
    };
  })();

  /* ── 판 그리기 ─────────────────────────────────────── */
  function px(i) { return geo.pad + i * geo.gap; }

  function paintBackground() {
    var s = geo.size, dpr = geo.dpr;
    if (!s) return;
    bgCanvas.width = Math.round(s * dpr);
    bgCanvas.height = Math.round(s * dpr);
    bgc.setTransform(dpr, 0, 0, dpr, 0, 0);
    var g = bgc.createLinearGradient(0, 0, s * 0.45, s);
    g.addColorStop(0, '#FAE8C8');
    g.addColorStop(0.48, '#EFCE9B');
    g.addColorStop(1, '#DCB174');
    bgc.fillStyle = g;
    bgc.fillRect(0, 0, s, s);

    // 나뭇결
    bgc.save();
    bgc.globalAlpha = 0.085;
    bgc.strokeStyle = '#96641d';
    bgc.lineWidth = Math.max(1, s / 460);
    for (var i = 0; i < 8; i++) {
      var y0 = s * (0.06 + i * 0.125);
      bgc.beginPath();
      bgc.moveTo(0, y0);
      bgc.bezierCurveTo(s * 0.32, y0 + s * 0.022, s * 0.62, y0 - s * 0.016, s, y0 + s * 0.01);
      bgc.stroke();
    }
    bgc.restore();

    // 격자
    bgc.strokeStyle = 'rgba(104,69,24,.82)';
    bgc.lineWidth = Math.max(1, s / 640);
    var a = px(0), b = px(SIZE - 1);
    bgc.beginPath();
    for (var k = 0; k < SIZE; k++) {
      bgc.moveTo(a, px(k)); bgc.lineTo(b, px(k));
      bgc.moveTo(px(k), a); bgc.lineTo(px(k), b);
    }
    bgc.stroke();

    // 바깥 테두리
    bgc.strokeStyle = 'rgba(92,58,16,.92)';
    bgc.lineWidth = Math.max(1.6, s / 300);
    bgc.strokeRect(a, a, b - a, b - a);

    // 화점 (천원 + 네 귀 3-3)
    bgc.fillStyle = 'rgba(92,58,16,.95)';
    [[3, 3], [9, 3], [3, 9], [9, 9], [6, 6]].forEach(function (p) {
      bgc.beginPath();
      bgc.arc(px(p[0]), px(p[1]), Math.max(2, geo.gap * 0.085), 0, Math.PI * 2);
      bgc.fill();
    });
  }

  function drawStone(x, y, color, alpha) {
    var cx = px(x), cy = px(y), r = geo.gap * 0.465;
    ctx.save();
    if (alpha != null) ctx.globalAlpha = alpha;
    // 그림자
    ctx.beginPath();
    ctx.arc(cx + r * 0.10, cy + r * 0.16, r, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(70,42,8,.30)';
    ctx.fill();
    // 돌
    var grd = ctx.createRadialGradient(cx - r * 0.34, cy - r * 0.40, r * 0.12, cx, cy, r * 1.06);
    if (color === BLACK) {
      grd.addColorStop(0, '#6e6e6e');
      grd.addColorStop(0.45, '#242424');
      grd.addColorStop(1, '#050505');
    } else {
      grd.addColorStop(0, '#ffffff');
      grd.addColorStop(0.62, '#f6f4ef');
      grd.addColorStop(1, '#d3cec4');
    }
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = grd;
    ctx.fill();
    if (color === WHITE) {
      ctx.strokeStyle = 'rgba(120,112,100,.55)';
      ctx.lineWidth = Math.max(1, geo.gap * 0.035);
      ctx.stroke();
    }
    // 반사광
    ctx.beginPath();
    ctx.arc(cx - r * 0.32, cy - r * 0.36, r * 0.22, 0, Math.PI * 2);
    ctx.fillStyle = color === BLACK ? 'rgba(255,255,255,.30)' : 'rgba(255,255,255,.85)';
    ctx.fill();
    ctx.restore();
  }

  function drawForbiddenMark(x, y) {
    var cx = px(x), cy = px(y), d = geo.gap * 0.21;
    ctx.save();
    ctx.strokeStyle = 'rgba(150,58,34,.62)';
    ctx.lineWidth = Math.max(1.6, geo.gap * 0.062);
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(cx - d, cy - d); ctx.lineTo(cx + d, cy + d);
    ctx.moveTo(cx + d, cy - d); ctx.lineTo(cx - d, cy + d);
    ctx.stroke();
    ctx.restore();
  }

  function draw(t) {
    var s = geo.size;
    if (!s) return;
    t = t || 0;
    ctx.clearRect(0, 0, s, s);
    ctx.drawImage(bgCanvas, 0, 0, s, s);

    // 금수 표시
    if (G.status === 'playing' || G.status === 'thinking') {
      for (var i = 0; i < G.forbidden.length; i++) {
        var f = G.forbidden[i];
        if (R.isEmpty(G.board, f[0], f[1])) drawForbiddenMark(f[0], f[1]);
      }
    }

    // 돌
    var last = G.history[G.history.length - 1];
    for (var y = 0; y < SIZE; y++) {
      for (var x = 0; x < SIZE; x++) {
        var c = R.get(G.board, x, y);
        if (c === BLACK || c === WHITE) drawStone(x, y, c);
      }
    }

    // 마지막 수 번호
    if (last) {
      var cx = px(last.x), cy = px(last.y), r = geo.gap * 0.465;
      ctx.save();
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = '700 ' + Math.round(r * 1.02) + 'px "Pretendard","Apple SD Gothic Neo",system-ui,sans-serif';
      ctx.fillStyle = last.color === BLACK ? '#FFC94D' : '#B3301A';
      ctx.fillText(String(G.history.length), cx, cy + r * 0.04);
      ctx.restore();
    }

    // 승리한 5돌
    if (G.winLine) {
      var pulse = 0.5 + 0.5 * Math.sin((t || 0) / 320);
      for (var w = 0; w < G.winLine.length; w++) {
        var wx = px(G.winLine[w][0]), wy = px(G.winLine[w][1]);
        ctx.save();
        ctx.strokeStyle = 'rgba(245,158,11,' + (0.65 + pulse * 0.35) + ')';
        ctx.lineWidth = Math.max(2, geo.gap * 0.11);
        ctx.beginPath();
        ctx.arc(wx, wy, geo.gap * 0.45, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      }
    }

    // 힌트 자리
    if (G.hint) {
      var hx = px(G.hint.x), hy = px(G.hint.y);
      var ph = 0.5 + 0.5 * Math.sin((t || 0) / 260);
      ctx.save();
      ctx.strokeStyle = 'rgba(14,165,233,' + (0.55 + ph * 0.45) + ')';
      ctx.lineWidth = Math.max(2, geo.gap * 0.1);
      ctx.beginPath();
      ctx.arc(hx, hy, geo.gap * (0.30 + ph * 0.12), 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = 'rgba(14,165,233,' + (0.18 + ph * 0.12) + ')';
      ctx.beginPath();
      ctx.arc(hx, hy, geo.gap * 0.28, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    // 확인 착수 미리보기
    if (G.pending) {
      var p = G.pending, qx = px(p.x), qy = px(p.y);
      drawStone(p.x, p.y, G.turn, 0.55);
      ctx.save();
      ctx.strokeStyle = 'rgba(15,118,110,.85)';
      ctx.lineWidth = Math.max(1.5, geo.gap * 0.05);
      ctx.setLineDash([geo.gap * 0.18, geo.gap * 0.16]);
      ctx.beginPath();
      ctx.moveTo(geo.pad, qy); ctx.lineTo(geo.size - geo.pad, qy);
      ctx.moveTo(qx, geo.pad); ctx.lineTo(qx, geo.size - geo.pad);
      ctx.stroke();
      ctx.restore();
    }
  }

  /* ── 애니메이션(힌트·승리 표시) ─────────────────────── */
  var rafId = null, animEnd = 0;
  function startPulse(ms) {
    animEnd = Date.now() + (ms || 2600);
    if (rafId) return;
    var last = 0;
    var step = function (ts) {
      if (ts - last > 60) { draw(ts); last = ts; }
      if (Date.now() < animEnd) rafId = requestAnimationFrame(step);
      else { rafId = null; draw(animEnd); }
    };
    rafId = requestAnimationFrame(step);
  }

  /* ── 판 크기 ───────────────────────────────────────── */
  function layout() {
    var rect = el.canvas.getBoundingClientRect();
    var css = Math.round(rect.width || el.wrap.clientWidth || 0);
    if (!css) return;
    var dpr = Math.min(window.devicePixelRatio || 1, 3);
    geo.size = css;
    geo.dpr = dpr;
    geo.pad = Math.max(12, Math.round(css * 0.052));
    geo.gap = (css - geo.pad * 2) / (SIZE - 1);
    el.canvas.width = Math.round(css * dpr);
    el.canvas.height = Math.round(css * dpr);
    el.canvas.style.height = css + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    paintBackground();
    draw();
  }

  /* ── 상태 표시 ─────────────────────────────────────── */
  function levelName() { return LEVEL_NAME[S.level] || '중급'; }
  function humanColor() { return S.myColor === 'black' ? BLACK : WHITE; }
  function aiColor() { return R.other(humanColor()); }
  function colorName(c) { return c === BLACK ? '흑' : '백'; }

  function modeSummary() {
    if (S.mode === 'pp') return '👥 2인 대전 · 번갈아 두기';
    return '🤖 AI 대전 · ' + levelName() + ' · 내 돌 ' + (S.myColor === 'black' ? '흑' : '백');
  }

  function updateForbidden() {
    if (G.status !== 'playing' && G.status !== 'thinking') { G.forbidden = []; return; }
    if (!R.forbiddenFor(G.turn, S.forbidMode) || G.history.length < 4) { G.forbidden = []; return; }
    G.forbidden = R.forbiddenPoints(G.board, G.turn, S.forbidMode);
  }

  function refresh() {
    updateForbidden();
    var isOver = G.status === 'over';
    var thinking = G.status === 'thinking';
    var who = isOver ? G.winner : G.turn;
    el.turnDot.className = 'tdot' + (who === WHITE ? ' w' : (who === 0 ? ' none' : ''));
    el.turnTx.textContent = isOver
      ? (G.winner ? colorName(G.winner) + ' 승리' : '무승부')
      : (thinking ? 'AI 생각 중…' : colorName(G.turn) + ' 차례');
    var sub;
    if (isOver) sub = '새 게임으로 다시 둘 수 있습니다';
    else if (thinking) sub = '잠시만 기다려 주세요';
    else if (S.mode === 'ai') sub = 'AI ' + levelName() + ' · 내 돌 ' + (S.myColor === 'black' ? '흑' : '백');
    else sub = '2인 대전 · ' + colorName(G.turn) + ' 차례';
    el.turnSub.textContent = sub;
    el.moveNo.textContent = String(G.history.length);
    el.modeTx.textContent = modeSummary();
    el.barSub.textContent = '13×13 · ' + (S.forbidMode === 'both' ? '흑·백 삼삼 금수' : '흑 삼삼 금수') + ' · ' + (S.mode === 'ai' ? 'AI ' + levelName() : '2인 대전');

    el.btnUndo.disabled = G.busy || G.history.length === 0;
    el.btnHint.disabled = G.busy || G.status !== 'playing';
    el.resultCard.hidden = !isOver;
    el.boardFoot.innerHTML = '✕ 는 삼삼 금수 자리입니다 · 4-3은 허용' +
      (S.mode === 'pp' ? '' : ' · 5목 완성은 금수보다 우선');
    draw();
  }

  function renderRecord() {
    var rec = loadJSON(LS_REC, { win: 0, lose: 0, draw: 0 }) || {};
    el.recWin.textContent = String(rec.win || 0);
    el.recLose.textContent = String(rec.lose || 0);
    el.recDraw.textContent = String(rec.draw || 0);
  }

  /* ── 토스트 ────────────────────────────────────────── */
  var toastTimer = null;
  function toast(msg, kind) {
    var modalOpen = !el.sheet.hidden || !el.help.hidden;
    el.toast.textContent = msg;
    el.toast.className = 'toast on' + (kind ? ' ' + kind : '') + (modalOpen ? ' top' : '');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.toast.className = 'toast' + (kind ? ' ' + kind : '') + (modalOpen ? ' top' : '');
    }, 2000);
  }

  /* ── 착수 ──────────────────────────────────────────── */
  function pointFromEvent(e) {
    var rect = el.canvas.getBoundingClientRect();
    var px_ = e.clientX - rect.left, py_ = e.clientY - rect.top;
    var gx = Math.round((px_ - geo.pad) / geo.gap);
    var gy = Math.round((py_ - geo.pad) / geo.gap);
    if (gx < 0 || gy < 0 || gx >= SIZE || gy >= SIZE) return null;
    var cx = px(gx), cy = px(gy);
    if (Math.hypot(px_ - cx, py_ - cy) > geo.gap * 0.62) return null;
    return { x: gx, y: gy };
  }

  function tryPlace(x, y) {
    if (G.busy) { toast('AI가 생각하는 중입니다'); return; }
    if (G.status === 'over') { toast('판이 끝났습니다. 새 게임으로 다시 두세요'); return; }
    if (S.mode === 'ai' && G.turn !== humanColor()) { toast('AI 차례입니다'); return; }
    if (!R.isEmpty(G.board, x, y)) { toast('이미 돌이 있는 자리입니다'); return; }
    if (R.isForbidden(G.board, x, y, G.turn, S.forbidMode)) {
      Sound.bad();
      toast('삼삼 금수 자리입니다', 'bad');
      if (el.confirmBar.hidden === false) { G.pending = null; hideConfirm(); draw(); }
      return;
    }
    place(x, y);
  }

  function place(x, y) {
    var color = G.turn;
    R.put(G.board, x, y, color);
    G.history.push({ x: x, y: y, color: color });
    G.hint = null;
    G.pending = null;
    hideConfirm();
    Sound.place();

    var line = R.winLine(G.board, x, y, color);
    if (line) { G.winLine = line; finish(color); return; }
    if (G.history.length >= SIZE * SIZE) { finish(0); return; }

    G.turn = R.other(color);
    refresh();
    if (S.mode === 'ai' && G.turn === aiColor()) scheduleAI();
  }

  function fallbackMove() {
    var cands = AI.candidates(G.board);
    for (var i = 0; i < cands.length; i++) {
      if (R.isEmpty(G.board, cands[i][0], cands[i][1]) &&
          !R.isForbidden(G.board, cands[i][0], cands[i][1], G.turn, S.forbidMode)) {
        return { x: cands[i][0], y: cands[i][1] };
      }
    }
    return null;
  }

  function scheduleAI() {
    var myGen = ++G.gen;
    G.busy = true;
    G.status = 'thinking';
    refresh();
    var level = S.level, mode = S.forbidMode;
    setTimeout(function () {
      if (myGen !== G.gen) return; // 그 사이 새 게임·무르기로 판이 바뀌었으면 그만둡니다.
      var mv = null;
      try {
        mv = AI.chooseMove(G.board, G.turn, { level: level, forbidMode: mode });
      } catch (err) {
        if (window.console) console.error('AI 오류', err);
      }
      G.busy = false;
      G.status = 'playing';
      if (!mv || !R.isEmpty(G.board, mv.x, mv.y) || R.isForbidden(G.board, mv.x, mv.y, G.turn, S.forbidMode)) {
        mv = fallbackMove();
      }
      if (!mv) { finish(0); return; }
      place(mv.x, mv.y);
    }, level === 'hard' ? 240 : 170);
  }

  /* ── 승부 ─────────────────────────────────────────── */
  function finish(winner) {
    G.status = 'over';
    G.winner = winner;
    G.busy = false;
    if (S.mode === 'ai') {
      var rec = loadJSON(LS_REC, { win: 0, lose: 0, draw: 0 }) || {};
      rec.win = rec.win || 0; rec.lose = rec.lose || 0; rec.draw = rec.draw || 0;
      if (!winner) rec.draw++;
      else if (winner === humanColor()) rec.win++;
      else rec.lose++;
      saveJSON(LS_REC, rec);
      renderRecord();
    }
    var title, sub;
    if (!winner) { title = '무승부'; sub = '판이 가득 찼습니다'; }
    else if (S.mode === 'pp') { title = colorName(winner) + ' 승리'; sub = '5목 완성'; }
    else if (winner === humanColor()) { title = '🎉 내가 이겼습니다'; sub = colorName(winner) + ' 5목 완성 · AI ' + levelName(); }
    else { title = '😅 AI가 이겼습니다'; sub = colorName(winner) + ' 5목 완성 · AI ' + levelName(); }
    el.resTitle.textContent = title;
    el.resSub.textContent = sub;
    el.resultCard.hidden = false;

    if (winner) {
      if (S.mode === 'pp' || winner === humanColor()) Sound.win(); else Sound.lose();
    }
    var good = !winner || S.mode === 'pp' || winner === humanColor();
    toast(title + (sub ? ' · ' + sub : ''), good ? '' : 'bad');
    refresh();
    if (G.winLine) startPulse(3000);
  }

  /* ── 무르기·힌트·새 게임 ───────────────────────────── */
  function undo() {
    if (G.busy) { toast('AI가 생각하는 중입니다'); return; }
    if (!G.history.length) { toast('무를 수가 없습니다'); return; }
    G.gen++;
    G.status = 'playing';
    G.winner = 0;
    G.winLine = null;
    G.pending = null;
    G.hint = null;
    el.resultCard.hidden = true;
    hideConfirm();
    var human = humanColor();
    do {
      var m = G.history.pop();
      R.put(G.board, m.x, m.y, 0);
      G.turn = m.color;
    } while (S.mode === 'ai' && G.turn !== human && G.history.length > 0);
    Sound.tap();
    refresh();
    toast('무르기 했습니다');
    if (S.mode === 'ai' && G.turn === aiColor()) scheduleAI();
  }

  function hint() {
    if (G.busy || G.status !== 'playing') { toast('지금은 힌트를 볼 수 없습니다'); return; }
    if (S.mode === 'ai' && G.turn !== humanColor()) return;
    var lv = S.level === 'hard' ? 'hard' : 'mid';
    var mv = null;
    try { mv = AI.chooseMove(G.board, G.turn, { level: lv, forbidMode: S.forbidMode }); } catch (e) { mv = null; }
    if (!mv) { toast('둘 자리가 없습니다'); return; }
    G.hint = { x: mv.x, y: mv.y };
    Sound.tap();
    draw();
    startPulse(2600);
    toast('추천 자리를 표시했습니다 (' + (mv.x + 1) + ', ' + (mv.y + 1) + ')');
  }

  function newGame(silent) {
    G.gen++;
    G.board = R.createBoard(SIZE);
    G.history = [];
    G.turn = BLACK;
    G.status = 'playing';
    G.winner = 0;
    G.winLine = null;
    G.pending = null;
    G.hint = null;
    G.busy = false;
    G.forbidden = [];
    el.resultCard.hidden = true;
    hideConfirm();
    refresh();
    if (!silent) toast(S.mode === 'ai' ? 'AI ' + levelName() + '와 새로 시작합니다' : '2인 대전을 새로 시작합니다');
    if (S.mode === 'ai' && humanColor() === WHITE) scheduleAI();
  }

  /* ── 확인 착수 ─────────────────────────────────────── */
  function showConfirm(p) {
    el.cbTx.textContent = '가로 ' + (p.x + 1) + ' · 세로 ' + (p.y + 1) + ' 에 ' + colorName(G.turn) + '을 두시겠습니까?';
    el.confirmBar.hidden = false;
  }
  function hideConfirm() {
    el.confirmBar.hidden = true;
  }

  function onPointerDown(e) {
    if (e && e.button != null && e.button > 0) return;
    var p = pointFromEvent(e);
    if (!p) return;
    if (e.pointerType === 'mouse') e.preventDefault();
    if (S.confirm && G.status === 'playing' && !G.busy && !(S.mode === 'ai' && G.turn !== humanColor())) {
      if (G.pending && G.pending.x === p.x && G.pending.y === p.y) { tryPlace(p.x, p.y); return; }
      if (!R.isEmpty(G.board, p.x, p.y)) { toast('이미 돌이 있는 자리입니다'); return; }
      if (R.isForbidden(G.board, p.x, p.y, G.turn, S.forbidMode)) {
        Sound.bad();
        toast('삼삼 금수 자리입니다', 'bad');
        return;
      }
      G.pending = { x: p.x, y: p.y };
      showConfirm(p);
      Sound.tap();
      draw();
      return;
    }
    tryPlace(p.x, p.y);
  }

  /* ── 설정 시트 ─────────────────────────────────────── */
  var draft = null;

  function syncSheet() {
    var d = draft || S;
    Array.prototype.forEach.call(document.querySelectorAll('.seg'), function (seg) {
      var g = seg.getAttribute('data-group');
      Array.prototype.forEach.call(seg.querySelectorAll('button'), function (btn) {
        var v = btn.getAttribute('data-value');
        var on;
        if (g === 'confirm') on = (d.confirm ? 'on' : 'off') === v;
        else if (g === 'sound') on = (d.sound ? 'on' : 'off') === v;
        else on = d[g] === v;
        btn.classList.toggle('on', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
    });
    el.fieldLevel.hidden = (d.mode === 'pp');
    el.fieldColor.hidden = (d.mode === 'pp');
  }

  function openSheet() {
    draft = Object.assign({}, S);
    syncSheet();
    el.sheet.hidden = false;
    document.body.style.overflow = 'hidden';
  }
  function closeSheet() {
    el.sheet.hidden = true;
    document.body.style.overflow = '';
    draft = null;
  }

  function onSegClick(e) {
    var btn = e.target.closest ? e.target.closest('button[data-value]') : null;
    if (!btn || !draft) return;
    var seg = btn.parentNode;
    var g = seg.getAttribute('data-group'), v = btn.getAttribute('data-value');
    if (g === 'confirm') draft.confirm = (v === 'on');
    else if (g === 'sound') draft.sound = (v === 'on');
    else draft[g] = v;
    syncSheet();
    // 바로 착수/확인 착수와 효과음은 지금 판에 그대로 적용합니다.
    if (g === 'confirm') { S.confirm = draft.confirm; saveJSON(LS_SET, S); if (!S.confirm) { G.pending = null; hideConfirm(); draw(); } }
    if (g === 'sound') { S.sound = draft.sound; saveJSON(LS_SET, S); syncSoundButton(); }
    Sound.tap();
  }

  function syncSoundButton() {
    el.btnSound.textContent = S.sound ? '🔊' : '🔇';
    el.btnSound.setAttribute('aria-label', S.sound ? '효과음 끄기' : '효과음 켜기');
    el.btnSound.classList.toggle('off', !S.sound);
  }

  function startFromSheet() {
    if (!draft) return;
    S = clampSettings(draft);
    saveJSON(LS_SET, S);
    syncSoundButton();
    closeSheet();
    newGame();
  }

  /* ── 이벤트 연결 ───────────────────────────────────── */
  function bind() {
    el.canvas.addEventListener('pointerdown', onPointerDown);
    el.canvas.addEventListener('contextmenu', function (e) { e.preventDefault(); });

    $('btnNew').addEventListener('click', function () { Sound.tap(); newGame(); });
    $('btnAgain').addEventListener('click', function () { Sound.tap(); newGame(); });
    $('btnCloseResult').addEventListener('click', function () { el.resultCard.hidden = true; });
    $('btnUndo').addEventListener('click', undo);
    $('btnHint').addEventListener('click', hint);

    $('btnConfirmPlace').addEventListener('click', function () {
      if (!G.pending) { hideConfirm(); return; }
      var p = G.pending;
      G.pending = null;
      hideConfirm();
      tryPlace(p.x, p.y);
    });
    $('btnCancelPlace').addEventListener('click', function () {
      G.pending = null; hideConfirm(); draw();
    });

    $('btnSettings').addEventListener('click', function () { Sound.tap(); openSheet(); });
    $('btnModeChange').addEventListener('click', function () { Sound.tap(); openSheet(); });
    $('btnCloseSheet').addEventListener('click', closeSheet);
    $('btnStartGame').addEventListener('click', function () { Sound.tap(); startFromSheet(); });
    $('btnHelp').addEventListener('click', function () { Sound.tap(); el.help.hidden = false; document.body.style.overflow = 'hidden'; });
    $('btnCloseHelp').addEventListener('click', function () { el.help.hidden = true; document.body.style.overflow = ''; });

    el.sheet.addEventListener('click', function (e) {
      if (e.target === el.sheet) closeSheet();
      else onSegClick(e);
    });
    el.help.addEventListener('click', function (e) {
      if (e.target === el.help) { el.help.hidden = true; document.body.style.overflow = ''; }
    });

    el.btnSound.addEventListener('click', function () {
      S.sound = !S.sound;
      saveJSON(LS_SET, S);
      syncSoundButton();
      if (draft) draft.sound = S.sound;
      if (el.sheet.hidden === false) syncSheet();
      Sound.tap();
      toast(S.sound ? '효과음을 켰습니다' : '효과음을 껐습니다');
    });

    var recTimer = null;
    $('btnRecReset').addEventListener('click', function () {
      if (recTimer) { clearTimeout(recTimer); recTimer = null; saveJSON(LS_REC, { win: 0, lose: 0, draw: 0 }); renderRecord(); toast('전적을 지웠습니다'); return; }
      toast('한 번 더 누르면 전적이 지워집니다');
      recTimer = setTimeout(function () { recTimer = null; }, 3000);
    });

    var ro = null;
    if (window.ResizeObserver) {
      var lastW = 0;
      ro = new ResizeObserver(function () {
        var w = Math.round(el.wrap.clientWidth || 0);
        if (w && w !== lastW) { lastW = w; layout(); }
      });
      ro.observe(el.wrap);
    }
    window.addEventListener('resize', function () { layout(); });
    window.addEventListener('orientationchange', function () { setTimeout(layout, 250); });
  }

  /* ── 시작 ─────────────────────────────────────────── */
  function init() {
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('./sw.js').catch(function () {});
    }
    syncSoundButton();
    renderRecord();
    bind();
    layout();
    refresh();
    // 첫 화면 안내
    setTimeout(function () {
      toast(S.mode === 'ai' ? 'AI ' + levelName() + ' · ' + (S.myColor === 'black' ? '흑' : '백') + '으로 시작합니다'
                            : '2인 대전 — 흑부터 번갈아 두세요');
    }, 500);
    if (S.mode === 'ai' && humanColor() === WHITE) scheduleAI();
  }

  // 테스트·디버깅용 (앱 동작에는 쓰이지 않습니다)
  window.ywOmok = {
    state: G,
    rules: R,
    ai: AI,
    geometry: function () { return { size: geo.size, pad: geo.pad, gap: geo.gap, dpr: geo.dpr }; },
    cellCenter: function (x, y) { return { x: px(x), y: px(y) }; },
    placeAt: function (x, y) { tryPlace(x, y); },
    newGame: newGame,
    setSettings: function (o) {
      S = clampSettings(Object.assign({}, S, o));
      saveJSON(LS_SET, S);
      syncSoundButton();
      newGame(true);
    }
  };
  Object.defineProperty(window.ywOmok, 'settings', { get: function () { return S; } });

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
