/* ══════════════════════════════════════════════════════════════════════
   YW 한글 기본 입력 힌트 공통 모듈  v1.0.0
   - 글자를 넣는 보통 칸(글자·검색)과 여러 줄 칸에 lang="ko"·inputmode="text"
     를 붙여, 브라우저와 기기 키보드에 '한글 칸'임을 알립니다.
   - 숫자·전화·메일·주소·날짜·시간 등 전용 칸과 data-lang="en" 칸의
     키패드 속성은 건드리지 않습니다.
   - 음성 입력과는 무관합니다. 화면에 아무것도 그리지 않습니다.

   쓰는 법 (앱 index.html 에서 한 줄):
     <link rel="stylesheet" href="../shared/yw-korean-input.css">
     <script src="../shared/yw-korean-input.js"></script>

   끄기 :  <input data-lang="en">  또는 감싼 상자에 data-lang="en"
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var VERSION = '1.0.0';

  /* 글자를 넣는 보통 칸인지 — 전용 칸(숫자·전화·날짜 등)은 건드리지 않습니다. */
  function koreanField(node) {
    if (!node || node.nodeType !== 1) return false;
    if (node.tagName !== 'INPUT' && node.tagName !== 'TEXTAREA') return false;
    if (node.getAttribute('data-lang') === 'en') return false;
    try {
      if (node.closest && node.closest('[data-lang="en"]')) return false;
    } catch (e) {}
    if (node.tagName === 'INPUT') {
      var t = (node.getAttribute('type') || 'text').toLowerCase();
      if (t !== 'text' && t !== 'search') return false;
    }
    return true;
  }

  function hint(node) {
    if (!koreanField(node)) return;
    if (!node.getAttribute('lang')) node.setAttribute('lang', 'ko');
    if (!node.getAttribute('inputmode')) node.setAttribute('inputmode', 'text');
  }

  var timer = 0;
  function scan() {
    var nodes = document.querySelectorAll('input, textarea');
    for (var i = 0; i < nodes.length; i++) hint(nodes[i]);
  }
  function scanSoon() {
    clearTimeout(timer);
    timer = setTimeout(scan, 90);
  }

  var mo = null;
  function watch() {
    scan();
    if (mo || !global.MutationObserver) return;
    mo = new MutationObserver(function (list) {
      for (var i = 0; i < list.length; i++) {
        var m = list[i];
        if (m.type === 'childList') { scanSoon(); return; }
        var t = m.target;
        if (t && t.tagName && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA')) { scanSoon(); return; }
      }
    });
    mo.observe(document.documentElement, {
      childList: true, subtree: true,
      attributes: true, attributeFilter: ['type', 'lang', 'inputmode', 'data-lang']
    });
  }

  function boot() {
    watch();
    /* 앱이 나중에 그리는 칸까지 한 번 더 */
    setTimeout(scan, 400);
    setTimeout(scan, 1500);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  global.YWKoreanInput = {
    version: VERSION,
    refresh: scan,
    fields: function () {
      return [].slice.call(document.querySelectorAll('input[lang="ko"], textarea[lang="ko"]'));
    }
  };
})(window);
