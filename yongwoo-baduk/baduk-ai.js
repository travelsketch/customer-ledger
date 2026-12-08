/* ══════════════════════════════════════════════════════════════════════
   YW바둑 AI v1.0.0 — 순수 자바스크립트 바둑 엔진
   · Web Worker(ai-worker.js)와 메인 스레드 폴백에서 함께 씁니다.
   · 외부 라이브러리·CDN 없이 동작합니다.
   · 중급: 후보수 상위 20~35개 추출 → 1~2수 수읽기 + 영향력·집 가치 평가
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var EMPTY = 0, BLACK = 1, WHITE = 2;

  function other(c) { return c === BLACK ? WHITE : BLACK; }

  /* ── 엔진(보드 크기별 계산 버퍼) ─────────────────────────────── */
  var ENGINES = {};

  function engine(size) {
    var e = ENGINES[size];
    if (e) return e;
    var n = size * size;
    var nb = new Array(n);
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
    e = {
      size: size, n: n, nb: nb,
      seen: new Int32Array(n), libSeen: new Int32Array(n), gen: 0,
      stars: starsFor(size)
    };
    ENGINES[size] = e;
    return e;
  }

  /* 화점(星) 좌표 — 19로는 4·10·16선, 13로는 4·7·10선, 9로는 3·5·7선 */
  function starsFor(size) {
    if (size >= 17) return [3, 9, 15];
    if (size === 13) return [3, 6, 9];
    if (size === 9) return [2, 4, 6];
    var c = Math.floor(size / 2);
    return [c];
  }

  /* ── 기초 규칙 ──────────────────────────────────────────────── */
  function groupAt(e, board, start) {
    var color = board[start], nb = e.nb;
    var gen = ++e.gen, seen = e.seen, libSeen = e.libSeen;
    var stones = [], libs = [], stack = [start];
    seen[start] = gen;
    while (stack.length) {
      var p = stack.pop();
      stones.push(p);
      var ns = nb[p];
      for (var i = 0; i < ns.length; i++) {
        var q = ns[i], v = board[q];
        if (v === EMPTY) {
          if (libSeen[q] !== gen) { libSeen[q] = gen; libs.push(q); }
        } else if (v === color && seen[q] !== gen) {
          seen[q] = gen; stack.push(q);
        }
      }
    }
    return { stones: stones, libs: libs, color: color, libCount: libs.length, size: stones.length };
  }

  /* 돌을 놓아 보고 결과 보드를 돌려줍니다. 자충수·이미 돌이 있으면 null */
  function playFast(e, board, p, color) {
    if (board[p] !== EMPTY) return null;
    var nb = e.nb;
    var nb2 = board.slice();
    nb2[p] = color;
    var opp = other(color), captured = [], checked = {};
    var ns = nb[p];
    for (var i = 0; i < ns.length; i++) {
      var q = ns[i];
      if (nb2[q] === opp && !checked[q]) {
        var g = groupAt(e, nb2, q);
        for (var k = 0; k < g.stones.length; k++) checked[g.stones[k]] = 1;
        if (g.libCount === 0) {
          for (var k2 = 0; k2 < g.stones.length; k2++) {
            captured.push(g.stones[k2]);
            nb2[g.stones[k2]] = EMPTY;
          }
        }
      }
    }
    var own = groupAt(e, nb2, p);
    if (own.libCount === 0) return null;
    return { board: nb2, captured: captured, libs: own.libCount, groupSize: own.size };
  }

  /* 빈 점 영역(집 후보) — 한 번만 계산해 두고 씁니다. */
  function regionInfo(e, board) {
    var n = e.n, nb = e.nb;
    var region = new Int16Array(n);
    for (var i0 = 0; i0 < n; i0++) region[i0] = -1;
    var regions = [];
    for (var p = 0; p < n; p++) {
      if (board[p] !== EMPTY || region[p] !== -1) continue;
      var id = regions.length, stack = [p], cells = [], b = 0, w = 0;
      region[p] = id;
      while (stack.length) {
        var q = stack.pop();
        cells.push(q);
        var ns = nb[q];
        for (var i = 0; i < ns.length; i++) {
          var r = ns[i], v = board[r];
          if (v === EMPTY) {
            if (region[r] === -1) { region[r] = id; stack.push(r); }
          } else if (v === BLACK) b++;
          else if (v === WHITE) w++;
        }
      }
      regions.push({ id: id, cells: cells, size: cells.length, black: b > 0, white: w > 0 });
    }
    return { region: region, regions: regions };
  }

  /* ── 집 계산(한국식 영역 점수) ──────────────────────────────── */
  function territoryDiff(e, board) {
    var ri = regionInfo(e, board), black = 0, white = 0;
    for (var i = 0; i < ri.regions.length; i++) {
      var r = ri.regions[i];
      if (r.black && !r.white) black += r.size;
      else if (r.white && !r.black) white += r.size;
    }
    return { black: black, white: white };
  }

  /* ── 영향력(확산) 평가 ─────────────────────────────────────── */
  function influenceDiff(e, board) {
    var size = e.size, n = e.n, v = new Float32Array(n), t = new Float32Array(n);
    for (var i = 0; i < n; i++) {
      v[i] = board[i] === BLACK ? 1 : (board[i] === WHITE ? -1 : 0);
    }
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
      for (var s = 0; s < n; s++) {
        if (board[s] === BLACK) t[s] = 1;
        else if (board[s] === WHITE) t[s] = -1;
      }
      v.set(t);
    }
    var score = 0;
    for (var k = 0; k < n; k++) {
      if (board[k] !== EMPTY) continue;
      var val = v[k];
      if (val > 0.07) score += Math.min(1, val * 1.9);
      else if (val < -0.07) score -= Math.min(1, -val * 1.9);
    }
    return score;
  }

  /* 흑 관점 → color 관점 점수 (덤 반영) */
  function evalPos(e, board, color, komi) {
    var t = territoryDiff(e, board);
    var d = t.black - (t.white + komi);
    var inf = influenceDiff(e, board);
    if (color === WHITE) { d = -d; inf = -inf; }
    return d * 0.62 + inf * 0.42;
  }

  /* ── 후보수 정적 평가 ──────────────────────────────────────── */
  function evalMoveStatic(e, board, ri, p, color, ctx) {
    var res = playFast(e, board, p, color);
    if (!res) return null;
    var size = e.size, nb = e.nb, opp = other(color);
    var s = 0, cap = res.captured.length;
    s += cap * 17;

    /* 인접한 내 그룹·상대 그룹 */
    var ownGroups = [], oppGroups = [], seenOwn = {}, seenOpp = {};
    var ns = nb[p];
    for (var i = 0; i < ns.length; i++) {
      var q = ns[i];
      if (board[q] === color && !seenOwn[q]) {
        var g = groupAt(e, board, q);
        for (var a = 0; a < g.stones.length; a++) seenOwn[g.stones[a]] = 1;
        ownGroups.push(g);
      } else if (board[q] === opp && !seenOpp[q]) {
        var go = groupAt(e, board, q);
        for (var b = 0; b < go.stones.length; b++) seenOpp[go.stones[b]] = 1;
        oppGroups.push(go);
      }
    }

    /* 자충 회피 / 단수 탈출 */
    var mustSave = false;
    for (var c = 0; c < ownGroups.length; c++) {
      if (ownGroups[c].libCount === 1) mustSave = true;
    }
    if (res.libs === 1 && cap === 0) s -= 44;
    else if (mustSave && res.libs >= 2) s += 30 + 8 * Math.min(res.groupSize, 8);
    if (mustSave && res.libs === 2 && cap === 0) s += 3;

    /* 상대 단수(아타리) 잡기 — 2집반·축 머리 쪽은 조금 더 */
    for (var d = 0; d < oppGroups.length; d++) {
      var g2 = oppGroups[d];
      if (g2.libCount === 2) s += 10 + 4 * Math.min(g2.size, 6);
      else if (g2.libCount === 3) s += 2;
    }

    /* 연결 / 끊기 */
    if (ownGroups.length >= 2) s += 7 * (ownGroups.length - 1);
    if (oppGroups.length >= 2) s += 6 * (oppGroups.length - 1);

    /* 빈삼각(나쁜 모양) */
    for (var i1 = 0; i1 < ns.length; i1++) {
      for (var i2 = i1 + 1; i2 < ns.length; i2++) {
        var u = ns[i1], v2 = ns[i2];
        if (board[u] === color && board[v2] === color && nb[u].indexOf(v2) >= 0) s -= 5;
      }
    }

    /* 변(線) 가치 — 초반에는 1·2선 회피, 3·4선 선호 */
    var x = p % size, y = (p / size) | 0;
    var line = Math.min(x, y, size - 1 - x, size - 1 - y);
    var early = ctx.moveNumber < size * 1.5;
    var good = size >= 17 ? [3, 4] : [2, 3];
    if (line === 0) s -= early ? (size >= 17 ? 20 : 12) : 7;
    else if (line === 1) s -= early ? (size >= 17 ? 11 : 5) : 4;
    else if (line === good[0] || line === good[1]) s += early ? 8 : 3;
    else if (line === good[0] - 1) s += early ? 2 : 1;

    /* 포석: 화점·소목 근처, 빈 코너 우선 */
    if (ctx.moveNumber < ctx.openingMoves) {
      var best = 99;
      for (var si = 0; si < ctx.stars.length; si++) {
        for (var sj = 0; sj < ctx.stars.length; sj++) {
          var dd = Math.max(Math.abs(ctx.stars[si] - x), Math.abs(ctx.stars[sj] - y));
          if (dd < best) best = dd;
        }
      }
      if (best === 0) s += ctx.openingBonus;
      else if (best === 1) s += ctx.openingBonus * 0.45;
    }
    if (ctx.moveNumber < ctx.openingMoves) {
      var near = 99, m;
      for (m = 0; m < ctx.n; m++) {
        if (board[m] === EMPTY) continue;
        var mx = m % size, my = (m / size) | 0;
        var d2 = Math.max(Math.abs(mx - x), Math.abs(my - y));
        if (d2 < near) near = d2;
      }
      if (near >= Math.round(size / 3)) s += 5;   /* 빈 곳에 두는 편이 좋음 */
    }

    /* 직전 상대 수 근처 대응 */
    if (ctx.lastMove >= 0) {
      var lx = ctx.lastMove % size, ly = (ctx.lastMove / size) | 0;
      var dist = Math.max(Math.abs(lx - x), Math.abs(ly - y));
      if (dist <= 1) s += 7;
      else if (dist <= 2) s += 4;
      else if (dist === 3) s += 1;
      else if (dist >= 7 && ctx.moveNumber < size * size * 0.3) s -= 2;
    }

    /* 집 영역 안의 수 — 내 집 메우기·상대 집 침입 */
    var rid = ri.region[p];
    if (rid >= 0) {
      var r = ri.regions[rid];
      if (r) {
        var ownOnly = (color === BLACK) ? (r.black && !r.white) : (r.white && !r.black);
        var oppOnly = (color === BLACK) ? (r.white && !r.black) : (r.black && !r.white);
        if (ownOnly) s -= (r.size === 1 ? 70 : 46);
        else if (oppOnly) s -= (r.size >= 5 ? 6 : 30);
        if (r.size >= 12 && r.black && r.white) s += 2;
      }
    }

    /* 끝내기: 판이 차면 상대 돌에 붙는 수·경계 수 */
    if (ctx.moveNumber > ctx.n * 0.32) {
      var touchesOpp = false, touchesOwn = false;
      for (var t2 = 0; t2 < ns.length; t2++) {
        if (board[ns[t2]] === opp) touchesOpp = true;
        else if (board[ns[t2]] === color) touchesOwn = true;
      }
      if (touchesOpp && touchesOwn) s += 4;
    }

    return { score: s, result: res };
  }

  /* ── 상대 응수 후보(빠른 가지치기) ─────────────────────────── */
  function replyCandidates(e, board, opp, lastMove, want, koPoint) {
    var n = e.n, nb = e.nb, size = e.size;
    var map = {}, list = [];
    function add(p) {
      if (p >= 0 && p < n && board[p] === EMPTY && p !== koPoint && !map[p]) { map[p] = 1; list.push(p); }
    }
    /* 단수 그룹의 활로·잡는 자리 */
    var visited = new Int32Array(n);
    for (var p = 0; p < n; p++) {
      if (board[p] === EMPTY || visited[p]) continue;
      var g = groupAt(e, board, p);
      for (var k = 0; k < g.stones.length; k++) visited[g.stones[k]] = 1;
      if (g.libCount === 1) add(g.libs[0]);
      else if (g.libCount === 2) { add(g.libs[0]); add(g.libs[1]); }
    }
    /* 직전 수 근처 */
    if (lastMove >= 0) {
      var lx = lastMove % size, ly = (lastMove / size) | 0, rad = size >= 17 ? 3 : 2;
      for (var dy = -rad; dy <= rad; dy++) {
        for (var dx = -rad; dx <= rad; dx++) {
          var xx = lx + dx, yy = ly + dy;
          if (xx >= 0 && xx < size && yy >= 0 && yy < size) add(yy * size + xx);
        }
      }
    }
    var ctx = {
      moveNumber: 999, lastMove: lastMove, stars: e.stars,
      openingBonus: 0, openingMoves: 0, n: n
    };
    var ri = regionInfo(e, board);
    var scored = [];
    for (var i = 0; i < list.length; i++) {
      var ev = evalMoveStatic(e, board, ri, list[i], opp, ctx);
      if (ev) scored.push({ p: list[i], s: ev.score });
    }
    scored.sort(function (a, b) { return b.s - a.s; });
    return scored.slice(0, want);
  }

  /* 패 금지 자리(단순 패) — 두 수 전 국면 반복은 메인 앱이 막습니다. */
  function koPointOf(e, board, color, move, captured) {
    if (captured.length !== 1) return -1;
    var p = captured[0];
    var test = playFast(e, board, p, other(color));
    if (!test) return -1;
    return p;
  }

  /* ── 결정적 난수(같은 국면에서 같은 실수 반복 방지) ──────────── */
  function noise(seed, salt) {
    var h = Math.imul(seed + 1, 2654435761) ^ Math.imul(salt + 7, 40503);
    h ^= h >>> 13;
    h = Math.imul(h, 1274126177);
    h ^= h >>> 16;
    return (h >>> 0) / 4294967296;
  }

  var LEVELS = {
    easy: { top: 12, reps: 0, noise: 24, tactic: 0.16, budget: 800, pool: 40, posW: 0.7 },
    mid: { top: 18, reps: 10, noise: 4, tactic: 0.22, budget: 2200, pool: 72, posW: 1.0 },
    hard: { top: 26, reps: 16, noise: 1.5, tactic: 0.26, budget: 3600, pool: 120, posW: 1.15 }
  };

  /* ── 메인 사고 루틴 ───────────────────────────────────────── */
  function think(st) {
    var hasPerf = (typeof performance !== 'undefined' && performance.now);
    var t0 = hasPerf ? performance.now() : Date.now();
    function elapsed() { return (hasPerf ? performance.now() : Date.now()) - t0; }

    var size = (st.size | 0) || 19;
    var e = engine(size), n = e.n;
    var board = new Int8Array(n);
    for (var i = 0; i < n; i++) board[i] = (st.board && st.board[i]) | 0;
    var color = st.turn === WHITE ? WHITE : BLACK;
    var opp = other(color);
    var koPoint = (typeof st.koPoint === 'number' && st.koPoint >= 0) ? st.koPoint : -1;
    var komi = typeof st.komi === 'number' ? st.komi : 6.5;
    var moveNumber = st.moveNumber | 0;
    var lastMove = (typeof st.lastMove === 'number') ? st.lastMove : -1;
    var level = LEVELS[st.level] ? st.level : 'mid';
    var cfg = LEVELS[level];
    var passes = st.passes | 0;

    var stoneCount = 0;
    for (var s0 = 0; s0 < n; s0++) if (board[s0] !== EMPTY) stoneCount++;

    /* 빈 판 첫 수: 화점 */
    if (stoneCount === 0) {
      var starsY = e.stars, pick = -1, bestD = 1e9;
      for (var sy = 0; sy < starsY.length; sy++) {
        for (var sx = 0; sx < starsY.length; sx++) {
          var pp = starsY[sy] * size + starsY[sx];
          var dc = Math.abs(sx - (starsY.length - 1) / 2) + Math.abs(sy - (starsY.length - 1) / 2);
          if (dc < bestD) { bestD = dc; pick = pp; }
        }
      }
      if (level === 'easy') {
        var arr = [];
        for (var sy2 = 0; sy2 < starsY.length; sy2++) {
          for (var sx2 = 0; sx2 < starsY.length; sx2++) {
            arr.push(starsY[sy2] * size + starsY[sx2]);
          }
        }
        pick = arr[Math.floor(noise(moveNumber * 31 + size, stoneCount) * arr.length) % arr.length];
      }
      return { move: pick, info: { reason: 'opening', level: level, ms: Math.round(elapsed()), considered: 0 } };
    }

    var ri = regionInfo(e, board);
    var ctx = {
      moveNumber: moveNumber, lastMove: lastMove, stars: e.stars,
      openingBonus: size >= 17 ? 20 : (size >= 13 ? 11 : 6),
      openingMoves: Math.max(5, Math.round(size * 0.45)),
      n: n
    };

    /* 후보수 추출 */
    var cands = [];
    for (var p = 0; p < n; p++) {
      if (board[p] !== EMPTY) continue;
      if (p === koPoint) continue;
      var ev = evalMoveStatic(e, board, ri, p, color, ctx);
      if (ev) cands.push({ p: p, s: ev.score, res: ev.result });
    }
    if (!cands.length) {
      return { move: -1, info: { reason: 'no-legal-move', level: level, ms: Math.round(elapsed()), considered: 0 } };
    }
    cands.sort(function (a, b) { return b.s - a.s; });

    /* 전술 점수 상위 후보를 집·영향력 변화까지 반영해 다시 줄세움 */
    var passValue = evalPos(e, board, color, komi);
    var pool = cands.slice(0, Math.min(cfg.pool, cands.length));
    for (var pi = 0; pi < pool.length; pi++) {
      var pf = pool[pi];
      pf.pos = evalPos(e, pf.res.board, color, komi) - passValue;
      pf.s2 = pf.s * 0.45 + pf.pos * 8 * cfg.posW;
    }
    pool.sort(function (a, b) { return b.s2 - a.s2; });

    var bestVal = -1e9, bestMove = -1, bestStatic = -1e9;
    var finals = pool.slice(0, Math.min(cfg.top, pool.length));

    for (var fi = 0; fi < finals.length; fi++) {
      var f = finals[fi];
      var v = evalPos(e, f.res.board, color, komi) + f.s * cfg.tactic;
      if (cfg.reps > 0 && elapsed() < cfg.budget * 0.75) {
        var worst = v;
        var reps = replyCandidates(e, f.res.board, opp, f.p, cfg.reps, -1);
        for (var r2 = 0; r2 < reps.length; r2++) {
          var rr = playFast(e, f.res.board, reps[r2].p, opp);
          if (!rr) continue;
          var v2 = evalPos(e, rr.board, color, komi) + f.s * cfg.tactic + reps[r2].s * 0.06;
          if (v2 < worst) worst = v2;
          if (elapsed() > cfg.budget) break;
        }
        v = v * 0.34 + worst * 0.66;
      }
      v += (noise(f.p, moveNumber) - 0.5) * cfg.noise;
      if (v > bestVal) { bestVal = v; bestMove = f.p; bestStatic = f.s; }
    }

    /* 패스 판단 — 쓸 만한 수가 없거나 모두 내 집 메우기일 때 */
    var settled = (moveNumber > n * 0.3) || passes >= 1;
    if (settled && (bestStatic < -12 || bestVal < passValue - 1.0)) bestMove = -1;

    return {
      move: bestMove,
      info: {
        level: level, ms: Math.round(elapsed()), considered: cands.length,
        value: Math.round(bestVal * 10) / 10, static: Math.round(bestStatic * 10) / 10
      }
    };
  }

  var API = {
    think: think,
    engine: engine,
    groupAt: groupAt,
    playFast: playFast,
    regionInfo: regionInfo,
    territoryDiff: territoryDiff,
    influenceDiff: influenceDiff,
    evalPos: evalPos,
    evalMoveStatic: evalMoveStatic,
    other: other,
    BLACK: BLACK, WHITE: WHITE
  };

  global.YWBadukAI = API;
  if (typeof module !== 'undefined' && module.exports) module.exports = API;
})(typeof self !== 'undefined' ? self : this);
