/*!
 * YW오목 규칙 엔진 — 13×13 오목판, 승리 판정, 삼삼(3-3) 금수 판정.
 *
 * - 돌: 0 빈 칸, 1 흑, 2 백. 판 밖은 벽(-1)으로 보고 막힌 것으로 셉니다.
 * - 활삼(열린 3): 그 자리에 한 수 더 두어 양 끝이 모두 빈 사(4)를 만들 수 있는 3.
 *   붙은 삼(● ● ●)뿐 아니라 한 칸 띈 삼(● ●●, ●● ●)까지 4방향으로 검사합니다.
 * - 삼삼: 한 수로 서로 다른 두 방향에 활삼이 동시에 생기면 금수. (4-3은 허용)
 * - 5목이 완성되는 수는 금수보다 앞서 승리로 인정합니다.
 *
 * Node 단위 테스트와 브라우저(app)가 같은 파일을 씁니다.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.OmokRules = factory();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  var SIZE = 13;
  var EMPTY = 0, BLACK = 1, WHITE = 2;
  var DIRS = [[1, 0], [0, 1], [1, 1], [1, -1]];

  /* ── 판 ─────────────────────────────────────────────── */

  function createBoard(size) {
    size = size || SIZE;
    return { size: size, cells: new Uint8Array(size * size) };
  }

  function clone(b) {
    var n = createBoard(b.size);
    n.cells.set(b.cells);
    return n;
  }

  function inside(b, x, y) {
    return x >= 0 && y >= 0 && x < b.size && y < b.size;
  }

  function get(b, x, y) {
    return inside(b, x, y) ? b.cells[y * b.size + x] : -1; // -1 = 벽
  }

  function put(b, x, y, c) {
    if (inside(b, x, y)) b.cells[y * b.size + x] = c;
  }

  function other(c) {
    return c === BLACK ? WHITE : BLACK;
  }

  function isEmpty(b, x, y) {
    return inside(b, x, y) && b.cells[y * b.size + x] === EMPTY;
  }

  /* ── 줄 계산 ─────────────────────────────────────────── */

  /** (x,y)가 속한 (dx,dy) 방향 한 줄의 길이와 양 끝 상태. */
  function lineRun(b, x, y, dx, dy) {
    var c = get(b, x, y);
    if (c === EMPTY || c === -1) return { len: 0, openEnds: 0, sx: x, sy: y, ex: x, ey: y, color: c };
    var sx = x, sy = y, ex = x, ey = y, len = 1;
    while (get(b, sx - dx, sy - dy) === c) { sx -= dx; sy -= dy; len++; }
    while (get(b, ex + dx, ey + dy) === c) { ex += dx; ey += dy; len++; }
    var openEnds = 0;
    if (get(b, sx - dx, sy - dy) === EMPTY) openEnds++;
    if (get(b, ex + dx, ey + dy) === EMPTY) openEnds++;
    return { len: len, openEnds: openEnds, sx: sx, sy: sy, ex: ex, ey: ey, color: c, dx: dx, dy: dy };
  }

  /** (x,y)에 color 돌이 있다고 보고, 그 방향이 양 끝 빈 사(4)인지. */
  function isOpenFourInDir(b, x, y, color, dx, dy) {
    if (get(b, x, y) !== color) return false;
    var r = lineRun(b, x, y, dx, dy);
    return r.len === 4 && r.openEnds === 2;
  }

  /** 5목(5개 이상 연속)이면 그 돌들의 좌표 목록, 아니면 null. */
  function winLine(b, x, y, color) {
    for (var i = 0; i < DIRS.length; i++) {
      var r = lineRun(b, x, y, DIRS[i][0], DIRS[i][1]);
      if (r.color === color && r.len >= 5) {
        var cells = [];
        for (var k = 0; k < r.len; k++) {
          cells.push([r.sx + DIRS[i][0] * k, r.sy + DIRS[i][1] * k]);
        }
        return cells;
      }
    }
    return null;
  }

  /** 이 자리에 두면 5목이 되는가. */
  function winsAt(b, x, y, color) {
    if (!isEmpty(b, x, y)) return false;
    put(b, x, y, color);
    var line = winLine(b, x, y, color);
    put(b, x, y, EMPTY);
    return !!line;
  }

  /** (x,y)에 color 돌이 있을 때, 이 방향에서 한 수로 5목을 만들 수 있는 빈 자리가 있는가(= 사). */
  function canMakeFiveInDir(b, x, y, color, dx, dy) {
    for (var k = -5; k <= 5; k++) {
      if (k === 0) continue;
      var qx = x + dx * k, qy = y + dy * k;
      if (!isEmpty(b, qx, qy)) continue;
      put(b, qx, qy, color);
      var r = lineRun(b, x, y, dx, dy);
      put(b, qx, qy, EMPTY);
      if (r.len >= 5) return true;
    }
    return false;
  }

  /* ── 활삼(열린 3) · 삼삼 금수 ─────────────────────────── */

  /**
   * (x,y)에 color 돌이 이미 있다고 보고, 이 방향에 활삼이 있는지.
   * 활삼 = 그 방향에 한 수(q)를 더 두어 (x,y)를 포함하는 양 끝 빈 사(4)가 생기는 것.
   * depth > 0 이면 q 자리 자체가 금수인지도 따집니다(진짜 활삼만 인정).
   */
  function isThreeInDir(b, x, y, color, dx, dy, depth, mode) {
    if (get(b, x, y) !== color) return false;
    for (var k = -5; k <= 5; k++) {
      if (k === 0) continue;
      var qx = x + dx * k, qy = y + dy * k;
      if (!isEmpty(b, qx, qy)) continue;
      put(b, qx, qy, color);
      var r = lineRun(b, x, y, dx, dy);
      // q 를 두어서야 생긴 사여야 합니다(이미 있던 사는 활삼이 아님).
      var ok = r.len === 4 && r.openEnds === 2 &&
        qx >= Math.min(r.sx, r.ex) && qx <= Math.max(r.sx, r.ex) &&
        qy >= Math.min(r.sy, r.ey) && qy <= Math.max(r.sy, r.ey);
      put(b, qx, qy, EMPTY);
      if (!ok) continue;
      if (depth > 0 && isForbidden(b, qx, qy, color, mode || 'both', depth - 1)) continue;
      return true;
    }
    return false;
  }

  /** 이 색의 삼삼 금수가 켜져 있는가. mode: 'black' | 'both' | 'none' */
  function forbiddenFor(color, mode) {
    if (mode === 'none') return false;
    if (mode === 'black') return color === BLACK;
    return true;
  }

  /**
   * (x,y)에 color 가 둘 때 삼삼 금수인가.
   * 5목이 되는 수는 금수보다 앞서므로 false.
   */
  function isForbidden(b, x, y, color, mode, depth) {
    if (!isEmpty(b, x, y)) return false;
    if (!forbiddenFor(color, mode || 'both')) return false;
    if (winsAt(b, x, y, color)) return false;
    return doubleThreeDirs(b, x, y, color, mode || 'both', depth == null ? 1 : depth).length >= 2;
  }

  /** 이 자리가 만드는 활삼 방향 목록. (금수 판정의 핵심) */
  function doubleThreeDirs(b, x, y, color, mode, depth) {
    var out = [];
    if (!isEmpty(b, x, y)) return out;
    put(b, x, y, color);
    for (var i = 0; i < DIRS.length; i++) {
      if (isThreeInDir(b, x, y, color, DIRS[i][0], DIRS[i][1], depth, mode)) {
        out.push(i);
      }
    }
    put(b, x, y, EMPTY);
    return out;
  }

  /** 이 색이 둘 수 없는(삼삼 금수) 자리 전부.
   *  삼삼은 자기 돌 3개가 필요하므로, 돌에서 두 칸 안쪽의 빈 자리만 살펴봅니다. */
  function forbiddenPoints(b, color, mode) {
    var out = [];
    if (!forbiddenFor(color, mode || 'both')) return out;
    for (var y = 0; y < b.size; y++) {
      for (var x = 0; x < b.size; x++) {
        if (!isEmpty(b, x, y) || !nearStone(b, x, y, 2)) continue;
        if (isForbidden(b, x, y, color, mode || 'both', 1)) out.push([x, y]);
      }
    }
    return out;
  }

  function nearStone(b, x, y, radius) {
    for (var dy = -radius; dy <= radius; dy++) {
      for (var dx = -radius; dx <= radius; dx++) {
        if (!dx && !dy) continue;
        var v = get(b, x + dx, y + dy);
        if (v === BLACK || v === WHITE) return true;
      }
    }
    return false;
  }

  /* ── 편의 ─────────────────────────────────────────────── */

  /** 문자판 → 판. 'X'=흑, 'O'=백, '.'=빈 칸 (테스트용) */
  function fromGrid(rows) {
    var b = createBoard(rows.length);
    for (var y = 0; y < rows.length; y++) {
      for (var x = 0; x < rows[y].length; x++) {
        var ch = rows[y][x];
        put(b, x, y, ch === 'X' ? BLACK : ch === 'O' ? WHITE : EMPTY);
      }
    }
    return b;
  }

  function toGrid(b) {
    var rows = [];
    for (var y = 0; y < b.size; y++) {
      var s = '';
      for (var x = 0; x < b.size; x++) {
        var c = get(b, x, y);
        s += c === BLACK ? 'X' : c === WHITE ? 'O' : '.';
      }
      rows.push(s);
    }
    return rows;
  }

  return {
    SIZE: SIZE,
    EMPTY: EMPTY,
    BLACK: BLACK,
    WHITE: WHITE,
    DIRS: DIRS,
    createBoard: createBoard,
    clone: clone,
    inside: inside,
    isEmpty: isEmpty,
    get: get,
    put: put,
    other: other,
    lineRun: lineRun,
    isOpenFourInDir: isOpenFourInDir,
    canMakeFiveInDir: canMakeFiveInDir,
    winLine: winLine,
    winsAt: winsAt,
    isThreeInDir: isThreeInDir,
    doubleThreeDirs: doubleThreeDirs,
    forbiddenFor: forbiddenFor,
    isForbidden: isForbidden,
    forbiddenPoints: forbiddenPoints,
    nearStone: nearStone,
    fromGrid: fromGrid,
    toGrid: toGrid
  };
});
