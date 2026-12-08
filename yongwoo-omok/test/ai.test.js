/* YW오목 AI 단위 테스트 — 실행: node --test yongwoo-omok/test/ai.test.js */
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const R = require(path.join(__dirname, '..', 'omok-rules.js'));
const AI = require(path.join(__dirname, '..', 'omok-ai.js'));
const { BLACK, WHITE } = R;

function board(stones) {
  const b = R.createBoard(13);
  for (const [x, y, c] of stones) R.put(b, x, y, c);
  return b;
}
const X = (x, y) => [x, y, BLACK];
const O = (x, y) => [x, y, WHITE];

const LEVELS = ['easy', 'mid', 'hard'];

function seeded(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

/* ── 기본 ───────────────────────────────────────────── */

test('빈 판 첫 수는 중앙(6,6)이다', () => {
  for (const level of LEVELS) {
    const mv = AI.chooseMove(R.createBoard(), BLACK, { level, forbidMode: 'both', rng: seeded(1) });
    assert.deepEqual([mv.x, mv.y], [6, 6], level);
  }
});

test('이기는 수(5목 완성)를 둔다', () => {
  const b = board([X(3, 3), X(4, 3), X(5, 3), X(6, 3), O(9, 9), O(9, 8)]);
  for (const level of LEVELS) {
    const mv = AI.chooseMove(b, BLACK, { level, forbidMode: 'both', rng: seeded(7) });
    const nb = R.clone(b);
    R.put(nb, mv.x, mv.y, BLACK);
    assert.ok(R.winLine(nb, mv.x, mv.y, BLACK), level + ' 이 5목을 완성하지 못함: ' + mv.x + ',' + mv.y);
  }
});

test('상대의 5목 완성 자리를 막는다', () => {
  const b = board([O(4, 6), O(5, 6), O(6, 6), O(7, 6), X(2, 2)]);
  for (const level of LEVELS) {
    const mv = AI.chooseMove(b, BLACK, { level, forbidMode: 'both', rng: seeded(11) });
    assert.ok((mv.x === 3 && mv.y === 6) || (mv.x === 8 && mv.y === 6), level + ' 이 사를 막지 않음: ' + mv.x + ',' + mv.y);
  }
});

test('중급·상급은 상대의 열린 사를 막는다', () => {
  // _ O O O O _  (양 끝 3,8)
  const b = board([O(4, 6), O(5, 6), O(6, 6), O(7, 6), X(6, 9), X(7, 9)]);
  for (const level of ['mid', 'hard']) {
    const mv = AI.chooseMove(b, BLACK, { level, forbidMode: 'both', rng: seeded(3) });
    assert.ok((mv.x === 3 && mv.y === 6) || (mv.x === 8 && mv.y === 6), level + ': ' + mv.x + ',' + mv.y);
  }
});

test('중급은 상대의 열린 삼을 막아 활사가 생기지 않게 한다', () => {
  const b = board([O(5, 6), O(6, 6), O(7, 6), X(6, 9), X(7, 10)]);
  const mv = AI.chooseMove(b, BLACK, { level: 'mid', forbidMode: 'both', rng: seeded(5) });
  const nb = R.clone(b);
  R.put(nb, mv.x, mv.y, BLACK);
  // 막은 뒤에도 상대의 최고 위협이 활사(3e7) 미만이어야 합니다.
  let best = 0;
  for (const [x, y] of AI.candidates(nb)) {
    if (!R.isEmpty(nb, x, y)) continue;
    best = Math.max(best, AI.evaluatePoint(nb, x, y, WHITE));
  }
  assert.ok(best < 3e7, '상대 활사가 남음: ' + best + ' / 수 ' + mv.x + ',' + mv.y);
});

test('AI는 내 삼삼 금수 자리에 두지 않는다', () => {
  // (6,6) 이 흑 삼삼인 모양. (6,6)은 점수상으로도 매력적인 자리.
  const b = board([X(4, 6), X(5, 6), X(6, 4), X(6, 5), O(9, 9), O(10, 10), O(2, 2)]);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), true);
  for (const level of LEVELS) {
    for (let seed = 1; seed <= 8; seed++) {
      const mv = AI.chooseMove(b, BLACK, { level, forbidMode: 'both', rng: seeded(seed) });
      assert.ok(!(mv.x === 6 && mv.y === 6), level + ' 이 금수 자리에 둠 (seed ' + seed + ')');
      assert.equal(R.isForbidden(b, mv.x, mv.y, BLACK, 'both'), false);
    }
  }
});

test('금수 설정이 흑만이면 백은 삼삼에 둘 수 있다', () => {
  const b = board([O(4, 6), O(5, 6), O(6, 4), O(6, 5), X(2, 2), X(3, 3), X(9, 9)]);
  assert.equal(R.isForbidden(b, 6, 6, WHITE, 'black'), false);
  const mv = AI.chooseMove(b, WHITE, { level: 'hard', forbidMode: 'black', rng: seeded(2) });
  assert.ok(R.isEmpty(b, mv.x, mv.y));
  assert.equal(R.isForbidden(b, mv.x, mv.y, WHITE, 'black'), false);
});

test('상급·중급은 4-3(사삼) 자리를 알아본다', () => {
  // 흑 (6,6): 가로는 왼쪽이 막힌 사, 세로는 활삼 → 4-3 (금수 아님)
  const b = board([X(3, 6), X(4, 6), X(5, 6), X(6, 4), X(6, 7), O(2, 6), O(10, 10), O(1, 1)]);
  assert.equal(R.isForbidden(b, 6, 6, BLACK, 'both'), false);
  for (const level of ['mid', 'hard']) {
    const mv = AI.chooseMove(b, BLACK, { level, forbidMode: 'both', rng: seeded(4) });
    assert.deepEqual([mv.x, mv.y], [6, 6], level + ': ' + mv.x + ',' + mv.y);
  }
});

test('상급 사고 시간이 1.5초를 넘지 않는다', () => {
  const b = R.createBoard();
  const stones = [[6, 6, BLACK], [7, 7, WHITE], [6, 7, BLACK], [5, 7, WHITE], [7, 6, BLACK], [8, 5, WHITE]];
  for (const [x, y, c] of stones) R.put(b, x, y, c);
  const t0 = Date.now();
  AI.chooseMove(b, WHITE, { level: 'hard', forbidMode: 'both', rng: seeded(9) });
  const ms = Date.now() - t0;
  assert.ok(ms < 1500, '상급이 너무 느림: ' + ms + 'ms');
});

test('초급·중급·상급 모두 합법수만 둔다 (자가 대국)', () => {
  const pairs = [['easy', 'mid'], ['mid', 'hard'], ['hard', 'easy']];
  for (const [a, bLevel] of pairs) {
    for (let seed = 1; seed <= 3; seed++) {
      const b = R.createBoard();
      const rng = seeded(seed * 37);
      let color = BLACK;
      let winner = null;
      let filled = 0;
      for (let n = 0; n < 200; n++) {
        if (filled >= b.size * b.size) break; // 판이 꽉 차면 무승부로 봅니다.
        const level = color === BLACK ? a : bLevel;
        const mv = AI.chooseMove(b, color, { level, forbidMode: 'both', rng });
        assert.ok(mv, '둘 자리가 없음');
        assert.ok(R.isEmpty(b, mv.x, mv.y), '이미 돌이 있는 자리에 둠');
        assert.equal(R.isForbidden(b, mv.x, mv.y, color, 'both'), false, '금수 자리에 둠: ' + mv.x + ',' + mv.y);
        R.put(b, mv.x, mv.y, color);
        filled++;
        if (R.winLine(b, mv.x, mv.y, color)) winner = color;
        color = R.other(color);
      }
      assert.ok(winner || filled >= 160, a + ' vs ' + bLevel + ' (seed ' + seed + ') 승부가 나지 않음');
    }
  }
});

test('후보 자리는 돌 근처로 좁혀진다', () => {
  const b = board([X(6, 6)]);
  const c = AI.candidates(b);
  assert.ok(c.length > 0 && c.length < 40);
  assert.ok(c.every(([x, y]) => Math.abs(x - 6) <= 2 && Math.abs(y - 6) <= 2));
});
