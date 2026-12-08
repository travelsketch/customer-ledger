"""YW바둑 AI 성능·전술 측정 (브라우저에서 직접 실행).

- 19×19 중반 국면에서 난이도별 사고 시간
- 9×9 AI 대 AI 한 판 자체 대국(규칙 엔진 포함)으로 종국까지 두어 보기
실행: python3 yongwoo-baduk/test/ai-bench.py
"""
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


class Q(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    srv = ThreadingHTTPServer(('127.0.0.1', 8904), partial(Q, directory=REPO))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={'width': 390, 'height': 844})
        pg.goto('http://127.0.0.1:8904/yongwoo-baduk/')
        pg.wait_for_function('()=>window.YWBadukAI')

        bench = pg.evaluate("""()=>{
            const AI = window.YWBadukAI;
            const b = new Array(361).fill(0);
            [[3,3],[15,3],[3,15],[15,15],[9,9],[9,3],[3,9],[15,9]].forEach(s=>b[s[1]*19+s[0]]=1);
            [[2,2],[16,16],[2,16],[16,2],[9,15],[15,9],[10,10],[4,10]].forEach(s=>b[s[1]*19+s[0]]=2);
            const st = {size:19, board:b, turn:2, komi:6.5, koPoint:-1, moveNumber:16, lastMove:19*10+4, passes:0, level:'mid'};
            const out = [];
            ['easy','mid','hard'].forEach(lv=>{
                const s2 = Object.assign({}, st, {level: lv});
                const t0 = performance.now();
                const r = AI.think(s2);
                out.push({level: lv, ms: +(performance.now()-t0).toFixed(1), info: r.info, move: r.move});
            });
            return out;
        }""")
        for row in bench:
            print(row)

        # 9×9 자체 대국 (규칙 엔진은 앱의 simulate 사용)
        game = pg.evaluate("""()=>{
            const AI = window.YWBadukAI, B = window.__YWBaduk;
            let board = new Array(81).fill(0), turn = 1, passes = 0, moves = [], last = -1, ko = -1;
            for (let i = 0; i < 220; i++) {
                const t0 = performance.now();
                const r = AI.think({size:9, board:board, turn:turn, komi:6.5, koPoint:ko,
                    moveNumber:i, lastMove:last, passes:passes, level:'mid'});
                const ms = performance.now() - t0;
                if (r.move < 0) { passes++; last = -1; moves.push([turn, -1, Math.round(ms)]); }
                else {
                    const sim = B.simulate(Int8Array.from(board), 9, r.move, turn);
                    if (!sim.ok) { moves.push(['illegal', r.move, Math.round(ms)]); break; }
                    board = Array.from(sim.board);
                    moves.push([turn, r.move, Math.round(ms)]);
                    last = r.move; passes = 0;
                }
                turn = turn === 1 ? 2 : 1;
                if (passes >= 2) break;
            }
            const score = B.computeScore(new Set());
            return {moves: moves.length, passes: passes, lastMoves: moves.slice(-6),
                    stones: board.filter(v=>v).length, black: board.filter(v=>v===1).length,
                    white: board.filter(v=>v===2).length};
        }""")
        print(json.dumps(game, ensure_ascii=False))
        b.close()


if __name__ == '__main__':
    main()
