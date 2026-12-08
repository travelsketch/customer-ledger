/* YW오목 규칙 엔진 단위 테스트 — 실행: node --test yongwoo-omok/test/rules.test.js */
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const R = require(path.join(__dirname, '..', 'omok-rules.js'));
const { BLACK, WHITE, EMPTY } = R;

function board(stones) {
  const b = R.createBoard(13);
  for (const [x, y, c] of stones) R.put(b, x, y, c);
  return b;
}
const X = (x, y) => [x, y, BLACK];
const O = (x, y) => [x, y, WHITE];

/* ── 기본 ───────────────────────────────────────────── */

test('13×13 판을 만들고 판 밖은 벽으로 다룬다', () => {
  const b = R.createBoard();
  assert.equal(b.size, 13);
  assert.equal(R.get(b, 0, 0), EMPTY);
  assert.equal(R.get(b, 12, 12), EMPTY);
  assert.equal(R.get(b, -1, 5), -1);
  assert.equal(R.get(b, 13, 5), -1);
  R.put(b, 12, 12, BLACK);
  assert.equal(R.get(b, 12, 12), BLACK);
  assert.equal(R.isEmpty(b, 0, 0), true);
  assert.equal(R.isEmpty(b, 0, 0), true);
  const g = R.toGrid(b);
  assert.equal(g.length, 13);
  assert.equal(g[12][12], 'X');
});

test('가로·세로·대각선 5목을 찾는다', () => {
  for (const dir of [[1, 0], [0, 1], [1, 1], [1, -1]]) {
    const b = R.createBoard();
    const xs = [];
    for (let i = 0; i < 5; i++) {
      const x = 2 + dir[0] * i, y = 6 + dir[1] * i;
      R.put(b, x, y, BLACK);
      xs.push([x, y]);
    }
    const line = R.winLine(b, xs[2][0], xs[2][1], BLACK);
    assert.ok(line, 'dir ' + dir.join(',') + ' 에서 5목을 못 찾음');
    assert.equal(line.length, 5);
  }
});

test('4목은 승리가 아니고, 6목 이상도 승리다', () => {
  const four = board([X(3, 6), X(4, 6), X(5, 6), X(6, 6)]);
  assert.equal(R.winLine(four, 5, 6, BLACK), null);
  const six = board([X(2, 6), X(3, 6), X(4, 6), X(5, 6), X(6, 6), X(7, 6)]);
  const line = R.winLine(six, 5, 6, BLACK);
  assert.ok(line && line.length >= 5);
});

test('끊긴 돌은 이어지지 않는다 (판 경계에서 줄이 넘어가지 않음)', () => {
  const b = board([X(10, 6), X(11, 6), X(12, 6), X(0, 7), X(1, 7)]);
  assert.equal(R.winLine(b, 11, 6, BLACK), null);
  assert.equal(R.winLine(b, 0, 7, BLACK), null);
});

test('winsAt 은 빈 자리에만 참이다', () => {
  const b = board([X(3, 6), X(4, 6), X(5, 6), X(6, 6)]);
  assert.equal(R.winsAt(b, 7, 6, BLACK), true);
  assert.equal(R.winsAt(b, 2, 6, BLACK), true);
  assert.equal(R.winsAt(b, 7, 7, BLACK), false);
  assert.equal(R.winsAt(b, 4, 6, BLACK), false); // 이미 돌이 있음
});

/* ── 활삼 판정 ───────────────────────────────────────── */

test('붙은 활삼(● ● ●)과 막힌 삼을 구별한다', () => {
  // _ ● ● ● _ : 활삼
  const open = board([X(5, 6), X(6, 6), X(7, 6)]);
  assert.equal(R.isThreeInDir(open, 6, 6, BLACK, 1, 0, 1, 'both'), true);
  // O ● ● ● _ : 한쪽이 막혀 활삼이 아님
  const blocked = board([O(4, 6), X(5, 6), X(6, 6), X(7, 6)]);
  assert.equal(R.isThreeInDir(blocked, 6, 6, BLACK, 1, 0, 1, 'both'), false);
  // 벽에 붙은 삼(● ● ● |)은 활삼이 아님
  const wall = board([X(0, 6), X(1, 6), X(2, 6)]);
  assert.equal(R.isThreeInDir(wall, 1, 6, BLACK, 1, 0, 1, 'both'), false);
});

test('한 칸 띈 활삼(● ●●, ●● ●)을 활삼으로 본다', () => {
  // ● ● . ● :  가운데를 메우면 _●●●●_ 가 되는 활삼
  const a = board([X(5, 6), X(6, 6), X(8, 6)]);
  assert.equal(R.isThreeInDir(a, 6, 6, BLACK, 1, 0, 1, 'both'), true);
  // ● . ● ●
  const b = board([X(5, 6), X(7, 6), X(8, 6)]);
  assert.equal(R.isThreeInDir(b, 7, 6, BLACK, 1, 0, 1, 'both'), true);
  // 띈 삼의 반대편 끝까지 막히면 활삼이 아님: O ● ● . ●
  const c = board([O(4, 6), X(5, 6), X(6, 6), X(8, 6)]);
  assert.equal(R.isThreeInDir(c, 6, 6, BLACK, 1, 0, 1, 'both'), false);
});

test('사(4)는 활삼으로 세지 않는다', () => {
  const b = board([X(4, 6), X(5, 6), X(6, 6), X(7, 6)]);
  assert.equal(R.isThreeInDir(b, 5, 6, BLACK, 1, 0, 1, 'both'), false);
});

/* ── 삼삼 금수 ───────────────────────────────────────── */

test('연속 삼삼(가로 활삼 + 세로 활삼)은 금수다', () => {
  const b = board([X(4, 6), X(5, 6), X(6, 4), X(6, 5)]);
  const dirs = R.doubleThreeDirs(b, 6, 6, BLACK, 'both', 1);
  assert.equal(dirs.length, 2);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), true);
});

test('한 칸 띈 삼삼(띈 삼 두 방향)도 금수다', () => {
  const b = board([X(5, 6), X(8, 6), X(6, 4), X(6, 7)]);
  assert.equal(R.doubleThreeDirs(b, 6, 6, BLACK, 'both', 1).length, 2);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), true);
});

test('대각선 두 방향 삼삼도 금수다', () => {
  // ↘ : (4,4),(5,5) → (6,6) ; ↙ : (8,4),(7,5)
  const b = board([X(4, 4), X(5, 5), X(8, 4), X(7, 5)]);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), true);
});

test('4-3(사삼)은 금수가 아니다', () => {
  const b = board([X(3, 6), X(4, 6), X(5, 6), X(6, 4), X(6, 7)]);
  const dirs = R.doubleThreeDirs(b, 6, 6, BLACK, 'both', 1);
  assert.equal(dirs.length, 1, '활삼은 한 방향뿐이어야 함');
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), false);
});

test('양쪽이 막힌 3은 활삼이 아니므로 삼삼이 아니다', () => {
  const b = board([O(3, 6), X(4, 6), X(5, 6), O(6, 3), X(6, 4), X(6, 5)]);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), false);
});

test('한쪽만 막힌 3 두 개도 삼삼이 아니다', () => {
  const b = board([
    O(3, 6), X(4, 6), X(5, 6),
    O(6, 3), X(6, 4), X(6, 5)
  ]);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), false);
});

test('5목이 완성되는 수는 삼삼이어도 금수가 아니다', () => {
  // ↘ 5목 완성 + 가로 활삼 + 세로 활삼
  const b = board([X(2, 2), X(3, 3), X(4, 4), X(5, 5), X(5, 6), X(8, 6), X(6, 4), X(6, 7)]);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), false);
  assert.equal(R.winsAt(b, 6, 6, BLACK), true);
});

test('이미 돌이 있는 자리는 금수 판정 대상이 아니다', () => {
  const b = board([X(4, 6), X(5, 6), X(6, 4), X(6, 5), X(6, 6)]);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), false);
});

test("금수 설정: '흑만'이면 백의 삼삼은 허용된다", () => {
  const b = board([O(4, 6), O(5, 6), O(6, 4), O(6, 5)]);
  assert.equal(R.isForbidden(b, 6, 6, WHITE, 'black'), false);
  assert.equal(R.isForbidden(b, 6, 6, WHITE, 'both'), true);
  const bb = board([X(4, 6), X(5, 6), X(6, 4), X(6, 5)]);
  assert.equal(R.isForbidden(bb, 6, 6, BLACK, 'black'), true);
  assert.equal(R.isForbidden(bb, 6, 6, BLACK, 'none'), false);
});

test('판 가장자리 삼삼도 처리한다 (벽은 막힌 것으로 계산)', () => {
  // 왼쪽 벽에 붙은 세로 활삼 + 가로 활삼 → 삼삼
  const edge = board([X(0, 4), X(0, 5), X(1, 6), X(2, 6)]);
  // (0,6): 세로 활삼(위 (0,3) 빈, 아래 (0,7) 빈) 이지만 가로는 벽에 막힘
  assert.equal(R.isForbidden(edge, 0, 6, BLACK, 'both'), false);
  // (0,6) 세로만 활삼이므로 금수 아님
  assert.equal(R.doubleThreeDirs(edge, 0, 6, BLACK, 'both', 1).length, 1);
});

test('forbiddenPoints 는 금수 자리 목록을 돌려준다', () => {
  const b = board([X(4, 6), X(5, 6), X(6, 4), X(6, 5)]);
  const list = R.forbiddenPoints(b, BLACK, 'both');
  assert.equal(list.length, 1);
  assert.deepEqual(list[0], [6, 6]);
  assert.equal(R.forbiddenPoints(b, WHITE, 'both').length, 0);
});

test('판정은 판을 바꾸지 않는다', () => {
  const b = board([X(4, 6), X(5, 6), X(6, 4), X(6, 5)]);
  const before = R.toGrid(b).join('');
  R.isForbidden(b, 6, 6, BLACK, 'both');
  R.doubleThreeDirs(b, 6, 6, BLACK, 'both', 1);
  R.forbiddenPoints(b, BLACK, 'both');
  assert.equal(R.toGrid(b).join(''), before);
});

test('모든 빈 자리 삼삼 검사가 13×13에서 빠르게 끝난다', () => {
  const b = R.createBoard();
  for (let i = 0; i < 30; i++) {
    R.put(b, (i * 5) % 13, (i * 7) % 13, i % 2 ? BLACK : WHITE);
  }
  const t0 = Date.now();
  R.forbiddenPoints(b, BLACK, 'both');
  R.forbiddenPoints(b, WHITE, 'both');
  const ms = Date.now() - t0;
  assert.ok(ms < 3000, '너무 느림: ' + ms + 'ms');
});
