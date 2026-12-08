/*!
 * YW오목 AI — 초급 / 중급 / 상급.
 *
 * 위협도 순서: 5목 완성 > 열린 사(활사)/막힌 사 > 4-3 > 열린 삼 > 2연결,
 * 그리고 상대의 5목·사·열린 삼은 즉시 막습니다. 삼삼 금수 자리에는 두지 않습니다.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./omok-rules.js'));
  } else {
    root.OmokAI = factory(root.OmokRules);
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (R) {
  'use strict';

  var BLACK = R.BLACK, WHITE = R.WHITE, EMPTY = R.EMPTY;

  /* ── 위협 판정 ───────────────────────────────────────── */

  var T = { NONE: 0, FIVE: 5, OPEN_FOUR: 4.5, FOUR: 4, OPEN_THREE: 3.2, THREE: 2.4, OPEN_TWO: 1.3, TWO: 0.7, ONE: 0.2 };

  /** (x,y)에 color 돌이 있다고 보고 그 방향의 위협 단계. */
  function dirThreat(b, x, y, color, d) {
    var r = R.lineRun(b, x, y, d[0], d[1]);
    if (r.len >= 5) return T.FIVE;
    if (r.len === 4) return r.openEnds === 2 ? T.OPEN_FOUR : T.FOUR;
    // 한 칸 띈 사 (● ●_● ● 처럼 메우면 5목)
    if (R.canMakeFiveInDir(b, x, y, color, d[0], d[1])) return T.FOUR;
    if (R.isThreeInDir(b, x, y, color, d[0], d[1], 0, 'both')) return T.OPEN_THREE;
    if (r.len === 3 && r.openEnds >= 1) return T.THREE;
    if (r.len === 2) return r.openEnds === 2 ? T.OPEN_TWO : T.TWO;
    if (r.len === 1 && r.openEnds === 2) return T.ONE;
    return T.NONE;
  }

  /**
   * 이 자리에 color 가 두면 얼마나 좋은가(그 색 기준). 판은 바꾸지 않습니다.
   * 5목 1e9, 활사 3e7, 사사 1.2e7, 사삼 8e6, 삼삼 6e6, 사 3e6, 활삼 2e6 ...
   */
  function evaluatePoint(b, x, y, color) {
    if (!R.isEmpty(b, x, y)) return -Infinity;
    R.put(b, x, y, color);
    var five = 0, openFour = 0, four = 0, openThree = 0, three = 0, openTwo = 0, two = 0;
    for (var i = 0; i < 4; i++) {
      var t = dirThreat(b, x, y, color, R.DIRS[i]);
      if (t === T.FIVE) five++;
      else if (t === T.OPEN_FOUR) openFour++;
      else if (t === T.FOUR) four++;
      else if (t === T.OPEN_THREE) openThree++;
      else if (t === T.THREE) three++;
      else if (t === T.OPEN_TWO) openTwo++;
      else if (t === T.TWO) two++;
    }
    R.put(b, x, y, EMPTY);

    if (five) return 1e9;
    if (openFour) return 3e7;
    if (four >= 2) return 1.2e7;
    if (four && openThree) return 8e6;
    if (openThree >= 2) return 6e6;
    if (four) return 3e6;
    if (openThree) return 2e6;

    var s = three * 6e4 + openTwo * 9e3 + two * 900;
    // 서로 다른 방향의 2·3 연결은 조금 더 값어치가 있습니다.
    if (three >= 2) s += 4e4;
    if (openTwo >= 2) s += 6e3;
    return s;
  }

  /* ── 후보 자리 ───────────────────────────────────────── */

  function anyStone(b) {
    for (var i = 0; i < b.cells.length; i++) if (b.cells[i]) return true;
    return false;
  }

  function candidates(b, radius) {
    var r = radius == null ? 2 : radius;
    var out = [];
    if (!anyStone(b)) {
      var c = Math.floor(b.size / 2);
      return [[c, c]];
    }
    for (var y = 0; y < b.size; y++) {
      for (var x = 0; x < b.size; x++) {
        if (!R.isEmpty(b, x, y)) continue;
        var near = false;
        for (var dy = -r; dy <= r && !near; dy++) {
          for (var dx = -r; dx <= r; dx++) {
            if (!dx && !dy) continue;
            var v = R.get(b, x + dx, y + dy);
            if (v === BLACK || v === WHITE) { near = true; break; }
          }
        }
        if (near) out.push([x, y]);
      }
    }
    if (!out.length) {
      for (var yy = 0; yy < b.size; yy++) {
        for (var xx = 0; xx < b.size; xx++) if (R.isEmpty(b, xx, yy)) out.push([xx, yy]);
      }
    }
    return out;
  }

  /* ── 수 고르기 ───────────────────────────────────────── */

  function canPlay(b, x, y, color, mode) {
    return R.isEmpty(b, x, y) && !R.isForbidden(b, x, y, color, mode);
  }

  function pick(list, rng) {
    return list[Math.floor(rng() * list.length) % list.length];
  }

  /**
   * @param {object} b 판
   * @param {number} color 둘 색
   * @param {object} opts { level: 'easy'|'mid'|'hard', forbidMode: 'black'|'both'|'none', rng }
   * @returns {{x:number,y:number,score:number,reason:string}|null}
   */
  function chooseMove(b, color, opts) {
    opts = opts || {};
    var level = opts.level || 'mid';
    var mode = opts.forbidMode || 'both';
    var rng = opts.rng || Math.random;
    var opp = R.other(color);

    var cands = candidates(b).filter(function (c) { return canPlay(b, c[0], c[1], color, mode); });
    if (!cands.length) return null;

    // 1) 이기는 수가 있으면 둡니다.
    var win = null;
    for (var i = 0; i < cands.length; i++) {
      if (R.winsAt(b, cands[i][0], cands[i][1], color)) { win = cands[i]; break; }
    }
    if (win) return { x: win[0], y: win[1], score: 1e9, reason: 'five' };

    // 2) 상대가 이기는 자리는 막습니다. (초급은 가끔 놓칩니다)
    var blocks = [];
    for (var j = 0; j < cands.length; j++) {
      if (R.winsAt(b, cands[j][0], cands[j][1], opp)) blocks.push(cands[j]);
    }
    if (blocks.length) {
      if (level !== 'easy' || rng() < 0.8) {
        var best = null, bestScore = -Infinity;
        for (var k = 0; k < blocks.length; k++) {
          var bs = evaluatePoint(b, blocks[k][0], blocks[k][1], color) + evaluatePoint(b, blocks[k][0], blocks[k][1], opp);
          if (bs > bestScore) { bestScore = bs; best = blocks[k]; }
        }
        return { x: best[0], y: best[1], score: bestScore, reason: 'block_five' };
      }
    }

    if (level === 'easy') return easyMove(b, color, opp, cands, rng);

    // 3) 점수 매기기 — 내 위협 + 상대가 그 자리에 뒀을 때의 위협
    var scored = [];
    for (var m = 0; m < cands.length; m++) {
      var x = cands[m][0], y = cands[m][1];
      var mine = evaluatePoint(b, x, y, color);
      var theirs = R.isForbidden(b, x, y, opp, mode) ? 0 : evaluatePoint(b, x, y, opp);
      var sc = mine + theirs * 0.95 + centerBonus(b, x, y);
      scored.push({ x: x, y: y, mine: mine, theirs: theirs, score: sc });
    }
    scored.sort(function (a, c) { return c.score - a.score; });

    if (level === 'mid') {
      var top = scored.slice(0, 3);
      var noise = top.map(function (t) { return t.score * (1 + (rng() - 0.5) * 0.06); });
      var bi = 0;
      for (var t2 = 1; t2 < top.length; t2++) if (noise[t2] > noise[bi]) bi = t2;
      var chosen = top[bi];
      return { x: chosen.x, y: chosen.y, score: chosen.score, reason: 'score' };
    }

    // 4) 상급 — 상위 후보를 두어 보고 상대의 가장 센 응수를 견딥니다.
    var tops = scored.slice(0, 14);
    var bestMove = tops[0], bestVal = -Infinity;
    for (var n = 0; n < tops.length; n++) {
      var mv = tops[n];
      R.put(b, mv.x, mv.y, color);
      var winCheck = R.winLine(b, mv.x, mv.y, color);
      if (winCheck) {
        R.put(b, mv.x, mv.y, EMPTY);
        return { x: mv.x, y: mv.y, score: 1e9, reason: 'five' };
      }
      var reply = bestReplyValue(b, opp, color, mode);
      R.put(b, mv.x, mv.y, EMPTY);
      var val = mv.mine - reply * 0.92 + mv.theirs * 0.35;
      val *= 1 + (rng() - 0.5) * 0.02;
      if (val > bestVal) { bestVal = val; bestMove = mv; }
    }
    return { x: bestMove.x, y: bestMove.y, score: bestVal, reason: 'search' };
  }

  /** 상대(opp)가 두었을 때 얻는 최고 점수 — 내 다음 수(color)의 가치도 조금 봅니다. */
  function bestReplyValue(b, opp, color, mode) {
    var cands = candidates(b, 2);
    var best = 0;
    for (var i = 0; i < cands.length; i++) {
      var x = cands[i][0], y = cands[i][1];
      if (!canPlay(b, x, y, opp, mode)) continue;
      var e = evaluatePoint(b, x, y, opp);
      if (e > best) best = e;
      if (best >= 1e9) break;
    }
    return best;
  }

  function centerBonus(b, x, y) {
    var c = (b.size - 1) / 2;
    var d = Math.max(Math.abs(x - c), Math.abs(y - c));
    return (c - d) * 120;
  }

  /** 초급 — 가까운 자리 중에서 자기 2·3 연결만 조금 보고, 나머지는 무작위. */
  function easyMove(b, color, opp, cands, rng) {
    // 상대의 활삼·사는 절반쯤 막습니다.
    if (rng() < 0.55) {
      var danger = [];
      for (var i = 0; i < cands.length; i++) {
        var e = evaluatePoint(b, cands[i][0], cands[i][1], opp);
        if (e >= 2e6) danger.push(cands[i]);
      }
      if (danger.length) {
        var d = pick(danger, rng);
        return { x: d[0], y: d[1], score: 2e6, reason: 'easy_block' };
      }
    }
    var scored = [];
    for (var j = 0; j < cands.length; j++) {
      var s = evaluatePoint(b, cands[j][0], cands[j][1], color);
      if (s >= 3e6) s = 3e6 + s / 1e3;
      scored.push({ x: cands[j][0], y: cands[j][1], s: s + rng() * 3e4 });
    }
    scored.sort(function (a, c) { return c.s - a.s; });
    var pool = scored.slice(0, Math.min(6, scored.length));
    var chosen = pick(pool, rng);
    return { x: chosen.x, y: chosen.y, score: chosen.s, reason: 'easy' };
  }

  return {
    T: T,
    dirThreat: dirThreat,
    evaluatePoint: evaluatePoint,
    candidates: candidates,
    canPlay: canPlay,
    chooseMove: chooseMove,
    bestReplyValue: bestReplyValue
  };
});
