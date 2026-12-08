"""YW바둑 로컬 검증 (Playwright) — 390×844 모바일 + 1280×800 PC.

검증 항목
 1) 19×19·13×13·9×9 보드 렌더링, 흑/백 착수, AI(중급) 응수
 2) 따내기(사석 카운트), 자충수 차단, 패(Ko) 규칙 차단
 3) 무르기·힌트·형세·연속 2회 패스 후 계가(사석 토글 + 6.5집 덤)
 4) 콘솔 오류 0건, 페이지 오류 0건, 가로 넘침 0px
실행: python3 yongwoo-baduk/test/ui-test.py
"""
import json
import os
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SHOTS = '/workspace/artifacts/yw-baduk'
PORT = 8899
BASE = 'http://127.0.0.1:%d' % PORT

results = []


def check(name, cond, detail=''):
    ok = bool(cond)
    results.append({'name': name, 'ok': ok, 'detail': str(detail)})
    print(('PASS ' if ok else 'FAIL ') + name + (('  [' + str(detail) + ']') if detail else ''))


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = partial(Quiet, directory=REPO)
    httpd = ThreadingHTTPServer(('127.0.0.1', PORT), handler)
    httpd.serve_forever()


def tap(page, idx, double=False):
    pt = page.evaluate("""(i)=>{
        const B = window.__YWBaduk, g = B.geo, s = B.S.size;
        const r = document.getElementById('board').getBoundingClientRect();
        return {x: r.left + g.pad + (i % s) * g.cell, y: r.top + g.pad + Math.floor(i / s) * g.cell};
    }""", idx)
    page.mouse.click(pt['x'], pt['y'])
    if double:
        page.wait_for_timeout(60)
        page.mouse.click(pt['x'], pt['y'])


def fresh(page, size=None):
    """저장을 지우고 새 대국 (2인 대국이면 size 만)"""
    page.evaluate("()=>{ try{localStorage.clear();}catch(e){} }")
    page.reload()
    page.wait_for_function("()=>window.__YWBaduk && window.__YWBaduk.S.board")


def state(page):
    return page.evaluate("""()=>{const S=window.__YWBaduk.S;return{
        size:S.size, turn:S.turn, moves:S.moves.length, stones:Array.from(S.board).filter(v=>v).length,
        capB:S.captures[1], capW:S.captures[2], ko:S.koPoint, thinking:S.thinking,
        scoring:S.scoring, over:S.over, result:S.result, komi:S.komi, dead:S.dead.size,
        pending:S.pending, userColor:S.userColor, aiColor:S.aiColor, mode:S.mode}}""")


def main():
    os.makedirs(SHOTS, exist_ok=True)
    threading.Thread(target=serve, daemon=True).start()
    time.sleep(0.7)

    console_errors = []
    page_errors = []
    failed_requests = []

    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ── 모바일 390×844 ────────────────────────────────────
        ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=3,
                                  is_mobile=True, has_touch=True, locale='ko-KR')
        page = ctx.new_page()
        page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: page_errors.append(str(e)))
        page.on('requestfailed', lambda r: failed_requests.append(r.url))
        page.goto(BASE + '/yongwoo-baduk/', wait_until='load')
        page.wait_for_function("()=>window.__YWBaduk && window.__YWBaduk.S.board")

        st = state(page)
        check('19×19 기본 대국 시작', st['size'] == 19 and st['komi'] == 6.5 and st['turn'] == 1, st)

        dims = page.evaluate("""()=>{const c=document.getElementById('board');
            return {w:c.getBoundingClientRect().width, sw:document.documentElement.scrollWidth,
                    iw:window.innerWidth}}""")
        check('모바일 보드 렌더 크기', 330 < dims['w'] <= 390, dims)
        check('모바일 가로 넘침 0px', dims['sw'] <= dims['iw'], dims)

        # 첫 수: 확인 착수(2번 탭)
        tap(page, 15 * 19 + 3)   # D16 근처
        page.wait_for_timeout(120)
        st = state(page)
        check('확인 착수 1차 탭 = 미리보기', st['pending'] >= 0 and st['stones'] == 0, st)
        page.screenshot(path=os.path.join(SHOTS, 'mobile-confirm.png'))
        tap(page, 15 * 19 + 3)
        page.wait_for_function("()=>window.__YWBaduk.S.moves.length>=1")
        st = state(page)
        check('같은 자리 재탭 = 확정', st['stones'] == 1 and st['turn'] == 2, st)

        t0 = time.time()
        page.wait_for_function("()=>!window.__YWBaduk.S.thinking && window.__YWBaduk.S.moves.length>=2", timeout=20000)
        ai_ms = int((time.time() - t0) * 1000)
        st = state(page)
        ai_info = page.evaluate("()=>window.__YWBaduk.S.lastAI")
        check('AI(중급) 응수 완료', st['stones'] == 2 and st['turn'] == 1, st)
        check('AI 탐색 동작(후보수·소요시간)', bool(ai_info) and ai_info.get('considered', 0) > 50 and ai_info.get('ms', 9999) < 3000, ai_info)

        # ── AI 전술·속도 확인 ────────────────────────
        tac = page.evaluate("""()=>{
            const AI = window.YWBadukAI;
            function mk(n, stones){ const b=new Array(n*n).fill(0); stones.forEach(s=>{b[s[1]*n+s[0]]=s[2];}); return b; }
            const out = {};
            // ①따내기: 흑이 백 1점을 따낼 수 있는 자리(백 활로 1)
            out.capture = AI.think({size:9, board:mk(9,[[0,1,1],[2,1,1],[1,0,1],[1,1,2]]), turn:1,
                komi:0, koPoint:-1, moveNumber:20, lastMove:-1, passes:0, level:'mid'}).move;
            // ②살리기: 흑 1점이 단수 — 활로를 늘려야 함
            out.save = AI.think({size:9, board:mk(9,[[1,1,1],[0,1,2],[2,1,2],[1,0,2]]), turn:1,
                komi:0, koPoint:-1, moveNumber:20, lastMove:-1, passes:0, level:'mid'}).move;
            // ③내 집 메우기 회피 → 패스 (바깥 테두리가 모두 흑, 안쪽은 흑집)
            const ring=[]; for(let x=0;x<9;x++){ ring.push([x,0,1]); ring.push([x,8,1]); }
            for(let y=1;y<8;y++){ ring.push([0,y,1]); ring.push([8,y,1]); }
            out.pass = AI.think({size:9, board:mk(9,ring), turn:1, komi:0, koPoint:-1,
                moveNumber:60, lastMove:-1, passes:0, level:'mid'}).move;
            // ④19×19 중반 포석 속도
            const b=new Array(361).fill(0);
            const bs=[[3,3],[15,3],[3,15],[15,15],[9,9],[9,3],[3,9],[15,9]];
            bs.forEach(s=>b[s[1]*19+s[0]]=1);
            const ws=[[2,2],[16,16],[2,16],[16,2],[9,15],[15,9],[10,10],[4,10]];
            ws.forEach(s=>b[s[1]*19+s[0]]=2);
            const t0=performance.now();
            const r=AI.think({size:19, board:b, turn:2, komi:6.5, koPoint:-1, moveNumber:16, lastMove:19*10+4, passes:0, level:'mid'});
            out.ms19 = Math.round(performance.now()-t0); out.move19 = r.move; out.considered19 = r.info.considered;
            return out;
        }""")
        check('AI — 따낼 수 있는 돌을 잡는다', tac['capture'] == 2 * 9 + 1, tac)
        check('AI — 단수에 몰린 자기 돌을 살린다', tac['save'] == 2 * 9 + 1, tac)
        check('AI — 내 집 메우기는 피하고 패스', tac['pass'] == -1, tac)
        check('AI — 19×19 중반 0.5~2초 내외 응수', tac['ms19'] < 2000 and tac['considered19'] > 100, tac)

        # 몇 수 더 두어 화면 확인 (포석 자리를 골라 둡니다)
        for _ in range(3):
            before = state(page)['moves']
            idx = page.evaluate("""()=>{const B=window.__YWBaduk,S=B.S, n=S.size;
                const pref=[(n-4)*n+(n-4),(n-4)*n+3,4*n+4,4*n+(n-4),3*n+3,3*n+(n-4),(n-4)*n+3];
                for(const p of pref){ if(!S.board[p] && B.checkMove(p,S.turn).ok) return p; }
                for(let i=0;i<n*n;i++){ if(!S.board[i] && B.checkMove(i,S.turn).ok) return i; } return -1;}""")
            if idx < 0:
                break
            tap(page, idx, double=True)
            page.wait_for_function("(n)=>window.__YWBaduk.S.moves.length>=n || window.__YWBaduk.S.scoring", arg=before + 2, timeout=20000)
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(SHOTS, 'mobile-board.png'))

        # ── 새로고침 후 이어두기 ─────────────────────
        before_reload = state(page)
        page.reload(wait_until='load')
        page.wait_for_function('()=>window.__YWBaduk && window.__YWBaduk.S.board')
        page.wait_for_timeout(400)
        st = state(page)
        check('새로고침해도 이어 두기(자동 저장)', st['moves'] == before_reload['moves']
              and st['stones'] == before_reload['stones'], (before_reload['moves'], st['moves']))
        check('이어두기 안내 표시', page.is_visible('#resumeBar'))

        # ── 따내기(사석) ─────────────────────────────────────
        page.evaluate("""()=>{
            const B=window.__YWBaduk, S=B.S, n=9;
            B.newGame({size:9, mode:'2p', komi:0});
            S.board=new Int8Array(n*n); S.moves=[]; S.captures={1:0,2:0};
            S.turn=1; S.passes=0; S.lastMove=-1; S.koPoint=-1;
            // 백 1점 (1,1) — 활로는 (1,2) 하나뿐, 흑이 그곳을 두면 따냄
            const set=(x,y,c)=>S.board[y*n+x]=c;
            set(0,1,1); set(2,1,1); set(1,0,1); set(1,1,2);
            S.hashes=[B.hashPos(S.board,1)];
            B.render();
        }""")
        page.wait_for_timeout(80)
        st = state(page)
        check('따내기 준비(흑 3점·백 1점)', st['stones'] == 4, st)
        tap(page, 2 * 9 + 1, double=True)  # (1,2)에 흑 → 백 (1,1) 따냄
        page.wait_for_timeout(180)
        st = state(page)
        check('따내기 — 사석 카운트 증가·백 돌 제거', st['capB'] == 1 and st['stones'] == 4, st)

        # ── 자충수 차단 ──────────────────────────────────────
        page.evaluate("""()=>{
            const B=window.__YWBaduk, S=B.S, n=9;
            B.newGame({size:9, mode:'2p', komi:0});
            S.board=new Int8Array(n*n); S.moves=[]; S.captures={1:0,2:0};
            S.turn=2; S.passes=0; S.lastMove=-1; S.koPoint=-1;
            // 백이 (0,0)에 두면 활로 0 — 흑 (0,1)·(1,0)은 다른 활로가 있어 따낼 수 없음
            S.board[1*9+0]=1; S.board[0*9+1]=1;
            S.hashes=[B.hashPos(S.board,2)];
            B.render();
        }""")
        page.wait_for_timeout(80)
        tap(page, 0, double=True)   # 백이 0활로 자리에 착수 시도 → 자충수
        page.wait_for_timeout(150)
        st = state(page)
        toast_tx = page.inner_text('#toast')
        check('자충수 차단', st['stones'] == 2 and '자충' in toast_tx, toast_tx)

        # ── 패(Ko) 차단 ─────────────────────────────────────
        page.evaluate("""()=>{
            const B=window.__YWBaduk, S=B.S, n=9;
            B.newGame({size:9, mode:'2p', komi:0});
            S.board=new Int8Array(n*n); S.moves=[]; S.captures={1:0,2:0};
            S.turn=1; S.passes=0; S.lastMove=-1; S.koPoint=-1;
            const set=(x,y,c)=>S.board[y*n+x]=c;
            set(1,0,1); set(0,1,1); set(1,2,1);
            set(2,0,2); set(1,1,2); set(3,1,2); set(2,2,2);
            S.hashes=[B.hashPos(S.board,1)];
            B.render();
        }""")
        page.wait_for_timeout(80)
        tap(page, 1 * 9 + 2, double=True)   # 흑 (2,1) → 백 (1,1) 따냄 (패)
        page.wait_for_timeout(180)
        st = state(page)
        check('패 형태 — 흑이 1점 따냄', st['capB'] == 1 and st['ko'] >= 0, st)
        ko_idx = st['ko']
        tap(page, ko_idx, double=True)      # 백이 즉시 되따내기 시도
        page.wait_for_timeout(150)
        st2 = state(page)
        toast_tx = page.inner_text('#toast')
        check('패(Ko) 되따내기 차단', st2['capW'] == 0 and '패' in toast_tx, toast_tx)

        # ── 무르기·힌트·형세 (AI 대국) ───────────────────────
        fresh(page)
        tap(page, 3 * 19 + 3, double=True)
        page.wait_for_function("()=>!window.__YWBaduk.S.thinking && window.__YWBaduk.S.moves.length>=2", timeout=20000)
        before = state(page)['moves']
        page.click('#btnHint')
        page.wait_for_function("()=>window.__YWBaduk.S.hint>=0", timeout=20000)
        hint = page.evaluate("()=>window.__YWBaduk.S.hint")
        check('힌트 — 추천수 표시', hint >= 0, hint)

        page.click('#btnEstimate')
        page.wait_for_timeout(250)
        est_visible = page.is_visible('#mEst')
        bar_w = page.evaluate("()=>document.getElementById('barB').style.width")
        check('형세판단 — 우세 바 표시', est_visible and bar_w.endswith('%'), bar_w)
        page.click('#mEst [data-close]')

        page.click('#btnUndo')
        page.wait_for_timeout(250)
        st = state(page)
        check('무르기 — AI 대국 2수 되돌림', st['moves'] == before - 2 and st['turn'] == 1, (before, st['moves']))

        # ── 계가: 판이 꽉 찬 모양 + 연속 2패스 ────────────────
        page.evaluate("""()=>{
            const B=window.__YWBaduk, S=B.S, n=9;
            B.newGame({size:9, mode:'2p', komi:6.5});
            S.board=new Int8Array(n*n); S.moves=[]; S.captures={1:0,2:0};
            S.turn=1; S.passes=0; S.lastMove=-1; S.koPoint=-1;
            for(let y=0;y<n;y++){ S.board[y*n+4]=1; S.board[y*n+5]=2; }
            S.hashes=[B.hashPos(S.board,1)];
            B.render();
        }""")
        page.wait_for_timeout(100)
        page.click('#btnPass')
        page.wait_for_timeout(150)
        page.click('#btnPass')
        page.wait_for_timeout(350)
        st = state(page)
        check('연속 2회 패스 → 계가 모드', st['scoring'] and page.is_visible('#scorePanel'), st)
        sc = page.evaluate("()=>window.__YWBaduk.computeScore(window.__YWBaduk.S.dead)")
        check('계가 — 흑집 36 / 백집 27 (벽 모양)', sc['blackT'] == 36 and sc['whiteT'] == 27, sc)
        check('계가 — 6.5집 덤 반영', abs(sc['white'] - (sc['whiteT'] + sc['whiteP'] + sc['deadB'] + 6.5)) < 0.001 and sc['white'] == 33.5, sc)
        check('계가 — 흑 2집반 우세', abs(sc['diff'] - 2.5) < 0.001, sc['diff'])
        page.screenshot(path=os.path.join(SHOTS, 'mobile-scoring.png'))

        page.click('#btnFinishScore')
        page.wait_for_timeout(300)
        st = state(page)
        winline = page.inner_text('#winLine')
        check('계가 확정 — 결과 표시', st['over'] and winline == '흑 2집반 승', winline)
        page.screenshot(path=os.path.join(SHOTS, 'mobile-result.png'))
        page.click('#mResult [data-close]')

        # ── 사석 자동 추정 + 토글 ──────────────────────
        page.evaluate("""()=>{
            const B=window.__YWBaduk, S=B.S, n=9;
            B.newGame({size:9, mode:'2p', komi:6.5});
            S.board=new Int8Array(n*n); S.moves=[]; S.captures={1:0,2:0};
            S.turn=1; S.passes=0; S.lastMove=-1; S.koPoint=-1;
            const set=(x,y,c)=>S.board[y*n+x]=c;
            for(let x=0;x<4;x++){ set(x,0,1); set(x,3,1); }
            for(let y=0;y<4;y++){ set(0,y,1); set(3,y,1); }
            set(1,1,2); set(2,1,2);   // 살아날 수 없는 백 2점
            S.hashes=[B.hashPos(S.board,1)];
            B.render();
        }""")
        page.wait_for_timeout(100)
        auto_dead = page.evaluate("()=>Array.from(window.__YWBaduk.estimateDead(window.__YWBaduk.S.board))")
        check('사석 자동 추정 — 백 2점 검출', sorted(auto_dead) == [10, 11], auto_dead)
        raw = page.evaluate("()=>window.__YWBaduk.computeScore(new Set())")
        auto = page.evaluate("()=>window.__YWBaduk.computeScore(new Set(window.__YWBaduk.estimateDead(window.__YWBaduk.S.board)))")
        check('사석 반영 — 흑 합계 +6 (집 4 + 사석 2)', auto['black'] - raw['black'] == 6, (raw['black'], auto['black']))
        page.evaluate("(i)=>window.__YWBaduk.toggleDead(i)", 10)
        page.wait_for_timeout(120)
        dead_after = page.evaluate("()=>Array.from(window.__YWBaduk.S.dead)")
        check('사석 수동 토글(그룹 단위)', sorted(dead_after) == [10, 11], dead_after)
        page.evaluate("(i)=>window.__YWBaduk.toggleDead(i)", 10)
        page.wait_for_timeout(120)
        dead_after2 = page.evaluate("()=>Array.from(window.__YWBaduk.S.dead)")
        check('사석 지정 해제', dead_after2 == [], dead_after2)

        # ── 13×13 / 9×9 렌더링 ──────────────────────────────
        for size in (13, 9):
            page.click('#btnNew')
            page.wait_for_timeout(120)
            page.click('#segSize button[data-v="%d"]' % size)
            page.click('#segMode button[data-v="ai"]')
            page.click('#segLevel button[data-v="mid"]')
            page.click('#segColor button[data-v="1"]')
            page.click('#btnStartGame')
            page.wait_for_timeout(250)
            st = state(page)
            check('%d×%d 새 대국' % (size, size), st['size'] == size and st['moves'] == 0, st)
            tap(page, 2 * size + 2, double=True)
            page.wait_for_timeout(150)
            st = state(page)
            hit = st['moves'] >= 1
            if st['turn'] == 2:
                page.wait_for_function("()=>!window.__YWBaduk.S.thinking && window.__YWBaduk.S.moves.length>=2", timeout=20000)
                st = state(page)
                hit = st['stones'] == 2
            check('%d×%d 착수·AI 응수' % (size, size), hit, st)

        # ── SGF 저장/불러오기 ───────────────────────────────
        sgf = page.evaluate("()=>window.__YWBaduk.toSGF()")
        check('SGF 내보내기 형식', sgf.startswith('(;GM[1]') and 'SZ[9]' in sgf and 'KM[6.5]' in sgf, sgf[:90])
        page.evaluate("(t)=>window.__YWBaduk.loadSGF(t)", sgf)
        page.wait_for_timeout(300)
        st = state(page)
        check('SGF 불러오기 — 수 복원', st['size'] == 9 and st['moves'] >= 2, st)

        # ── 접바둑 3점 ────────────────────────
        page.click('#btnNew')
        page.wait_for_timeout(120)
        page.click('#segSize button[data-v="19"]')
        page.click('#segMode button[data-v="ai"]')
        page.select_option('#selHandicap', '3')
        page.click('#btnStartGame')
        page.wait_for_timeout(300)
        st = state(page)
        hp = page.evaluate("""()=>{const S=window.__YWBaduk.S;const n=S.size;const out=[],pts=[15*19+3,3*19+15,15*19+15];
            pts.forEach(p=>out.push(S.board[p]));return {stones:out, turn:S.turn, komi:S.komi, uc:S.userColor};}""")
        check('접바둑 3점 — 화점에 흑 3점, 백부터, 덤 0', hp['stones'] == [1, 1, 1] and hp['turn'] == 2
              and hp['komi'] == 0 and hp['uc'] == 2, hp)
        page.screenshot(path=os.path.join(SHOTS, 'mobile-handicap.png'))

        # ── 기권 → 불계승 ─────────────────────
        page.click('#btnResign')
        page.wait_for_timeout(200)
        page.click('#btnConfirmYes')
        page.wait_for_timeout(300)
        st = state(page)
        check('기권 — 불계승 처리', st['over'] and '불계승' in (st['result'] or ''), st['result'])
        page.click('#mResult [data-close]')

        # ── 내 돌 랜덤 ────────────────────────
        page.click('#btnNew')
        page.wait_for_timeout(120)
        page.click('#segSize button[data-v="9"]')
        page.click('#segMode button[data-v="ai"]')
        page.select_option('#selHandicap', '0')
        page.click('#segColor button[data-v="0"]')
        page.click('#btnStartGame')
        page.wait_for_timeout(600)
        st = state(page)
        ok_rand = st['userColor'] in (1, 2) and st['aiColor'] == (3 - st['userColor'])
        if st['aiColor'] == 1:      # AI가 흑이면 먼저 둔다
            ok_rand = ok_rand and st['moves'] >= 1
        check('내 돌 랜덤 — 흑/백 배정과 AI 선수 처리', ok_rand, st)

        page.evaluate("()=>window.__YWBaduk.newGame({size:9,mode:'ai',userColor:2})")
        page.wait_for_function("()=>window.__YWBaduk.S.moves.length>=1 && !window.__YWBaduk.S.thinking", timeout=20000)
        st = state(page)
        check('내가 백이면 AI(흑)가 먼저 둔다', st['aiColor'] == 1 and st['moves'] >= 1 and st['turn'] == 2, st)

        # ── 오프라인(서비스 워커) ────────────────────────────
        page.goto(BASE + '/yongwoo-baduk/', wait_until='load')
        page.wait_for_timeout(1200)
        sw = page.evaluate("()=>navigator.serviceWorker ? !!navigator.serviceWorker.controller : false")
        check('서비스 워커 등록', sw, sw)
        ctx.set_offline(True)
        page.reload(wait_until='load')
        page.wait_for_timeout(600)
        offline_ok = page.evaluate("()=>!!(window.__YWBaduk && window.__YWBaduk.S.board)")
        check('오프라인에서도 앱 열림', offline_ok, offline_ok)
        ctx.set_offline(False)

        # 모바일 넘침 재확인 (각 화면)
        dims = page.evaluate("()=>({sw:document.documentElement.scrollWidth, iw:window.innerWidth})")
        check('모바일 넘침 0px(마지막)', dims['sw'] <= dims['iw'], dims)

        # ── PC 1280×800 ─────────────────────────────────────
        ctx2 = browser.new_context(viewport={'width': 1280, 'height': 800}, device_scale_factor=2, locale='ko-KR')
        page2 = ctx2.new_page()
        page2.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
        page2.on('pageerror', lambda e: page_errors.append(str(e)))
        page2.on('requestfailed', lambda r: failed_requests.append(r.url))
        page2.goto(BASE + '/yongwoo-baduk/', wait_until='load')
        page2.wait_for_function("()=>window.__YWBaduk && window.__YWBaduk.S.board")
        page2.evaluate("()=>{try{localStorage.clear();}catch(e){}}")
        page2.reload()
        page2.wait_for_function("()=>window.__YWBaduk && window.__YWBaduk.S.board")
        for idx in [3 * 19 + 15, 15 * 19 + 3]:
            tap(page2, idx, double=True)
            page2.wait_for_function("()=>!window.__YWBaduk.S.thinking", timeout=20000)
            page2.wait_for_timeout(200)
        d2 = page2.evaluate("""()=>{const c=document.getElementById('board');
            return {w:c.getBoundingClientRect().width, sw:document.documentElement.scrollWidth, iw:window.innerWidth}}""")
        st2 = state(page2)
        check('PC(1280) 보드 렌더', 400 < d2['w'] <= 760 and st2['stones'] >= 2, d2)
        check('PC 가로 넘침 0px', d2['sw'] <= d2['iw'], d2)
        page2.screenshot(path=os.path.join(SHOTS, 'pc-board.png'))

        # 모달 화면 캡처 (PC 룰 안내)
        page2.click('#btnRules')
        page2.wait_for_timeout(250)
        page2.screenshot(path=os.path.join(SHOTS, 'pc-rules.png'))

        browser.close()

    check('콘솔 오류 0건', len(console_errors) == 0, console_errors[:4])
    check('페이지 오류 0건', len(page_errors) == 0, page_errors[:4])
    check('네트워크 실패 0건', len(failed_requests) == 0, failed_requests[:4])

    passed = sum(1 for r in results if r['ok'])
    total = len(results)
    print('\n=== %d/%d 통과 ===' % (passed, total))
    with open(os.path.join(SHOTS, 'test-report.json'), 'w', encoding='utf-8') as f:
        json.dump({'passed': passed, 'total': total, 'results': results,
                   'console_errors': console_errors, 'page_errors': page_errors,
                   'failed_requests': failed_requests}, f, ensure_ascii=False, indent=2)
    return 0 if passed == total else 1


if __name__ == '__main__':
    sys.exit(main())
