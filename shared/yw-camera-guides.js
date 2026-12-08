/* ══════════════════════════════════════════════════════════════════════
   YW 카메라 공통 촬영 가이드 (shared/yw-camera-guides.js)
   ─ 3×3 격자 · 수직·수평선(전자 수평계)의 센서와 화면 처리를 맡습니다.
   ─ 기울기는 DeviceOrientationEvent 의 gamma/beta 로 읽고,
     화면이 옆으로 눕(가로) 모드에서는 beta 를 씁니다.
   ─ 센서가 없는 환경(권한 거부·미지원)에서도 중앙 십자 기준선은 그대로 보입니다.
   ─ 촬영 가이드일 뿐이라 저장되는 사진에는 들어가지 않습니다.

   쓰는 법
     var g = YWGuides.attach({ root: document.getElementById('ywg'),
                               readout: document.getElementById('ywgRd'),
                               tolerance: 1.2,          // '맞춤'으로 볼 각도
                               onChange: function (s) { ... } });
     g.setGrid(true); g.setLevel(true);
   검증용
     YWGuides.simulate(1.4)   // 기울기 센서 값 흉내
     YWGuides.simulateOff()   // 센서 없음 상태로
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var TOL = 1.2;                 // 기본 '맞춤' 각도(도)
  var MAX_TILT = 45;             // 표시·회전 한계
  var roll = 0, seen = false;
  var bound = false, perm = 'idle', gestureHooked = false;
  var list = [];

  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function paintAll() { for (var i = 0; i < list.length; i++) list[i].paint(); }

  function screenAngle() {
    try {
      if (global.screen && global.screen.orientation && typeof global.screen.orientation.angle === 'number') {
        return global.screen.orientation.angle;
      }
      return Number(global.orientation) || 0;
    } catch (e) { return 0; }
  }

  function onOrient(e) {
    if (!e) return;
    var g = e.gamma, b = e.beta;
    if ((g === null || g === undefined) && (b === null || b === undefined)) return;  // 센서 없음
    var ang = screenAngle();
    var land = (ang === 90 || ang === -90 || ang === 270);
    var v = land ? (b || 0) : (g || 0);
    if (land && v > 90) v = 180 - v;
    if (land && v < -90) v = -180 - v;
    roll = clamp(v, -MAX_TILT, MAX_TILT);
    seen = true;
    paintAll();
  }

  function bind() {
    if (bound) return true;
    if (typeof global.DeviceOrientationEvent === 'undefined') return false;
    try {
      global.addEventListener('deviceorientation', onOrient);
      bound = true;
      return true;
    } catch (e) { return false; }
  }

  /* iOS 처럼 사용자 손길 없이 센서를 쓸 수 없는 환경인가? */
  function needsGesture() {
    return typeof global.DeviceOrientationEvent !== 'undefined' &&
      typeof global.DeviceOrientationEvent.requestPermission === 'function';
  }

  /* iOS 13+ 는 사용자가 화면을 만진 순간에만 센서 사용을 묻습니다. */
  function hookGesture() {
    if (gestureHooked) return;
    gestureHooked = true;
    var ask = function () {
      /* 수평계를 모두 꺼 둔 사람에게는 묻지 않습니다. */
      var wanted = false;
      for (var i = 0; i < list.length; i++) { if (list[i].state().level) { wanted = true; break; } }
      if (wanted) request();
    };
    global.addEventListener('pointerdown', ask, { passive: true });
    global.addEventListener('touchstart', ask, { passive: true });
    global.addEventListener('click', ask, { passive: true });
  }

  function request() {
    if (bound || perm === 'asking') return;
    if (typeof global.DeviceOrientationEvent === 'undefined') return;
    try {
      if (!needsGesture()) { bind(); return; }
      perm = 'asking';
      var p = global.DeviceOrientationEvent.requestPermission();
      if (!p || typeof p.then !== 'function') { perm = 'idle'; return; }
      p.then(function (r) {
        perm = (r === 'granted') ? 'granted' : 'denied';
        if (perm === 'granted') bind();
        paintAll();
      }).catch(function () { perm = 'denied'; paintAll(); });
    } catch (e) { perm = 'idle'; }
  }

  function attach(opts) {
    opts = opts || {};
    var root = opts.root || null;
    var readout = opts.readout || (root && root.querySelector ? root.querySelector('.ywg-rd') : null);
    var tol = typeof opts.tolerance === 'number' ? opts.tolerance : TOL;
    var grid = opts.grid !== false;
    var level = opts.level !== false;

    var api = {
      setGrid: function (on) { on = !!on; if (on === grid) return api; grid = on; api.paint(); return api; },
      setLevel: function (on) { on = !!on; if (on === level) return api; level = on; api.paint(); return api; },
      state: function () {
        return { roll: roll, seen: seen, ok: seen && Math.abs(roll) <= tol, grid: grid, level: level };
      },
      paint: function () {
        var ok = seen && Math.abs(roll) <= tol;
        if (root) {
          var gv = grid ? '1' : '0', lv = level ? '1' : '0';
          if (root.getAttribute('data-grid') !== gv) root.setAttribute('data-grid', gv);
          if (root.getAttribute('data-lvl') !== lv) root.setAttribute('data-lvl', lv);
          if (root.classList.contains('ok') !== ok) root.classList.toggle('ok', ok);
          /* 기울기와 반대 방향으로 돌려야 화면 속 선이 실제 수평과 나란해집니다. */
          root.style.setProperty('--ywg-roll', (seen ? -roll : 0).toFixed(2) + 'deg');
        }
        if (readout) {
          var txt = !seen
            ? '수직·수평 기준선'
            : (ok ? '수평 · 수직 맞춤' : '수평 ' + (roll > 0 ? '+' : '') + roll.toFixed(1) + '°');
          if (readout.textContent !== txt) readout.textContent = txt;
          if (readout.classList.contains('ok') !== ok) readout.classList.toggle('ok', ok);
        }
        if (typeof opts.onChange === 'function') opts.onChange(api.state());
        return api;
      },
      request: request,
      simulate: function (deg) { roll = clamp(Number(deg) || 0, -MAX_TILT, MAX_TILT); seen = true; api.paint(); return api; },
      simulateOff: function () { roll = 0; seen = false; api.paint(); return api; }
    };

    list.push(api);
    if (needsGesture()) hookGesture();   /* 첫 터치에 한 번 물어봅니다 */
    else bind();
    api.paint();
    return api;
  }

  global.YWGuides = {
    version: '1.0.0',
    attach: attach,
    request: request,
    simulate: function (deg) { roll = clamp(Number(deg) || 0, -MAX_TILT, MAX_TILT); seen = true; paintAll(); },
    simulateOff: function () { roll = 0; seen = false; paintAll(); },
    state: function () { return { roll: roll, seen: seen, bound: bound, perm: perm }; }
  };
})(window);
