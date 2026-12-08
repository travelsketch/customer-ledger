/* ══════════════════════════════════════════════════════════════════════
   YW프롬프트카메라 — 로컬 스케치 엔진  v1.0.0
   - 인터넷·API 키 없이 기기 안에서 사진을 그림으로 바꿉니다.
   - '상상 스케치북 전환': 위 60%는 맑은 실사, 아래 40%는 흑백 펜 손그림
     (사진의 윤곽을 그대로 이어받은 펜선 + 종이 질감 + 낙서 오버레이).
   - 그 밖의 프리셋은 채색·수묵·듀오톤·틸트시프트 등 캔버스 기법으로 흉내 냅니다.
   - 결과물은 미리보기용이며, 정밀한 표현은 Gemini 변환을 씁니다.
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var VERSION = '1.0.0';
  var PEN = [42, 39, 34];

  /* ── 기본 도구 ─────────────────────────────────────── */
  function make(w, h) {
    var c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(w));
    c.height = Math.max(1, Math.round(h));
    return c;
  }
  function clone(src) {
    var c = make(src.width, src.height);
    c.getContext('2d').drawImage(src, 0, 0);
    return c;
  }
  function fit(src, maxEdge) {
    var s = Math.min(1, maxEdge / Math.max(src.width, src.height));
    if (s >= 1) return clone(src);
    var c = make(src.width * s, src.height * s);
    var x = c.getContext('2d');
    x.imageSmoothingEnabled = true;
    x.imageSmoothingQuality = 'high';
    x.drawImage(src, 0, 0, c.width, c.height);
    return c;
  }
  function rand(seed) {
    var s = (seed >>> 0) || 1;
    return function () {
      s = (s * 1664525 + 1013904223) >>> 0;
      return s / 4294967296;
    };
  }
  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function blur(cv, px) {
    var c = make(cv.width, cv.height), x = c.getContext('2d');
    x.filter = 'blur(' + Math.max(0.2, px) + 'px)';
    x.drawImage(cv, 0, 0);
    x.filter = 'none';
    return c;
  }

  function adjust(cv, o) {
    o = o || {};
    var w = cv.width, h = cv.height;
    var out = clone(cv), ctx = out.getContext('2d');
    var img = ctx.getImageData(0, 0, w, h), d = img.data;
    var sat = o.sat == null ? 1 : o.sat;
    var con = o.contrast == null ? 1 : o.contrast;
    var bri = o.bright || 0;
    var warm = o.warm || 0;
    var ia = 1 - (o.fade || 0);
    for (var i = 0; i < d.length; i += 4) {
      var r = d[i], g = d[i + 1], b = d[i + 2];
      var l = 0.299 * r + 0.587 * g + 0.114 * b;
      r = l + (r - l) * sat;
      g = l + (g - l) * sat;
      b = l + (b - l) * sat;
      r = (r - 128) * con + 128 + bri * 255 + warm * 128;
      g = (g - 128) * con + 128 + bri * 255 + warm * 40;
      b = (b - 128) * con + 128 + bri * 255 - warm * 110;
      if (ia < 1) { r = r * ia + 236 * (1 - ia); g = g * ia + 231 * (1 - ia); b = b * ia + 218 * (1 - ia); }
      d[i] = r < 0 ? 0 : r > 255 ? 255 : r;
      d[i + 1] = g < 0 ? 0 : g > 255 ? 255 : g;
      d[i + 2] = b < 0 ? 0 : b > 255 ? 255 : b;
    }
    ctx.putImageData(img, 0, 0);
    return out;
  }

  function posterize(cv, levels) {
    var out = clone(cv), ctx = out.getContext('2d');
    var img = ctx.getImageData(0, 0, cv.width, cv.height), d = img.data;
    var n = levels - 1, step = 255 / n;
    for (var i = 0; i < d.length; i += 4) {
      d[i] = Math.round(Math.round(d[i] / step) * step);
      d[i + 1] = Math.round(Math.round(d[i + 1] / step) * step);
      d[i + 2] = Math.round(Math.round(d[i + 2] / step) * step);
    }
    ctx.putImageData(img, 0, 0);
    return out;
  }

  /* 종이 : 크림색 바탕 + 미세한 결 */
  function paper(w, h, seed, tone) {
    var c = make(w, h), ctx = c.getContext('2d');
    var r = rand(seed || 7);
    var base = tone || [251, 246, 235];
    ctx.fillStyle = 'rgb(' + base[0] + ',' + base[1] + ',' + base[2] + ')';
    ctx.fillRect(0, 0, w, h);
    /* 얼룩 */
    for (var i = 0; i < 26; i++) {
      var gx = r() * w, gy = r() * h, gr = Math.max(24, w * (0.05 + r() * 0.2));
      var g = ctx.createRadialGradient(gx, gy, 0, gx, gy, gr);
      g.addColorStop(0, 'rgba(214,203,180,' + (0.05 + r() * 0.05) + ')');
      g.addColorStop(1, 'rgba(214,203,180,0)');
      ctx.fillStyle = g;
      ctx.fillRect(gx - gr, gy - gr, gr * 2, gr * 2);
    }
    /* 종이 섬유 */
    ctx.lineWidth = 1;
    for (var k = 0; k < 900; k++) {
      var x = r() * w, y = r() * h, len = 2 + r() * 14;
      ctx.strokeStyle = r() > 0.5 ? 'rgba(150,140,120,.055)' : 'rgba(255,255,255,.5)';
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x + len, y + (r() - 0.5) * 2);
      ctx.stroke();
    }
    return c;
  }

  /* 회색조 + 픽셀 노이즈(종이 알갱이) */
  function grain(cv, amount, seed) {
    var ctx = cv.getContext('2d');
    var img = ctx.getImageData(0, 0, cv.width, cv.height), d = img.data;
    var r = rand(seed || 3), n = amount * 255;
    for (var i = 0; i < d.length; i += 4) {
      var v = (r() - 0.5) * n;
      d[i] += v; d[i + 1] += v; d[i + 2] += v;
    }
    ctx.putImageData(img, 0, 0);
    return cv;
  }

  /* ── 윤곽(펜선) 추출 ───────────────────────────────── */
  function edgeMap(cv, threshold, gain, preBlur) {
    var w = cv.width, h = cv.height;
    var g = make(w, h), gx = g.getContext('2d');
    if (preBlur) { gx.filter = 'blur(' + preBlur + 'px)'; }
    gx.drawImage(cv, 0, 0);
    gx.filter = 'none';
    var d = gx.getImageData(0, 0, w, h).data;
    var lum = new Float32Array(w * h);
    for (var i = 0, p = 0; i < d.length; i += 4, p++) {
      lum[p] = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
    }
    var out = new Uint8ClampedArray(w * h);
    var t = threshold == null ? 14 : threshold;
    var k = gain == null ? 2.4 : gain;
    for (var y = 1; y < h - 1; y++) {
      var row = y * w;
      for (var x = 1; x < w - 1; x++) {
        var i0 = row + x;
        var gxv = -lum[i0 - w - 1] - 2 * lum[i0 - 1] - lum[i0 + w - 1] +
                   lum[i0 - w + 1] + 2 * lum[i0 + 1] + lum[i0 + w + 1];
        var gyv = -lum[i0 - w - 1] - 2 * lum[i0 - w] - lum[i0 - w + 1] +
                   lum[i0 + w - 1] + 2 * lum[i0 + w] + lum[i0 + w + 1];
        var m = Math.sqrt(gxv * gxv + gyv * gyv);
        var v = (m - t) * k;
        /* 어두운 곳은 살짝 명암을 더해 펜으로 눌러 그린 느낌 */
        var shade = (74 - lum[i0]) * 0.34;
        if (shade > 0) v = Math.max(v, shade);
        out[i0] = v < 0 ? 0 : v > 255 ? 255 : v;
      }
    }
    return out;
  }

  /* 밝기 배열 — 종이 위 연필 명암에 씁니다. */
  function lumaOf(cv) {
    var d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data;
    var n = cv.width * cv.height, out = new Float32Array(n);
    for (var i = 0, p = 0; p < n; i += 4, p++) {
      out[p] = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
    }
    return out;
  }

  /* 어두운 곳을 45° 연필 해칭으로 채웁니다. */
  function hatchInto(cv, lum, strength) {
    var w = cv.width, h = cv.height, ctx = cv.getContext('2d');
    var img = ctx.getImageData(0, 0, w, h), d = img.data;
    var col = [58, 54, 46];
    for (var y = 0; y < h; y++) {
      var row = y * w;
      for (var x = 0; x < w; x++) {
        var p = row + x, L = lum[p];
        if (L > 140) continue;
        if (((x + y * 0.55) % 7) > 1.4) continue;
        var a = (140 - L) / 140 * strength;
        if (a <= 0.01) continue;
        var i = p * 4;
        d[i] = d[i] * (1 - a) + col[0] * a;
        d[i + 1] = d[i + 1] * (1 - a) + col[1] * a;
        d[i + 2] = d[i + 2] * (1 - a) + col[2] * a;
      }
    }
    ctx.putImageData(img, 0, 0);
  }

  function inkInto(cv, lines, strength, color, knee) {
    var ctx = cv.getContext('2d');
    var img = ctx.getImageData(0, 0, cv.width, cv.height), d = img.data;
    var n = cv.width * cv.height;
    var col = color || PEN;
    var k = knee || 0;
    for (var p = 0, i = 0; p < n; p++, i += 4) {
      var v = lines[p];
      if (k > 0) v = v <= k ? 0 : (v - k) / (255 - k) * 255;
      var a = (v / 255) * strength;
      if (a <= 0.012) continue;
      if (a > 1) a = 1;
      d[i] = d[i] * (1 - a) + col[0] * a;
      d[i + 1] = d[i + 1] * (1 - a) + col[1] * a;
      d[i + 2] = d[i + 2] * (1 - a) + col[2] * a;
    }
    ctx.putImageData(img, 0, 0);
    return cv;
  }

  /* 경계선 : 사진과 종이가 만나는 물결 */
  function boundary(w, h, base, amp, seed) {
    var arr = new Float32Array(w), r = rand(seed || 11);
    var p1 = r() * 6.28, p2 = r() * 6.28;
    for (var x = 0; x < w; x++) {
      var u = x / Math.max(1, w - 1);
      arr[x] = h * (base +
        amp * Math.sin(u * 6.283 * 1.35 + p1) +
        amp * 0.55 * Math.sin(u * 6.283 * 3.1 + p2) +
        amp * 0.22 * Math.sin(u * 6.283 * 7.3 + p1 * 2));
    }
    return arr;
  }

  function splitComposite(photo, paperCv, bnd, soft) {
    var w = photo.width, h = photo.height;
    var out = make(w, h), ctx = out.getContext('2d');
    ctx.drawImage(photo, 0, 0);
    var pimg = paperCv.getContext('2d').getImageData(0, 0, w, h).data;
    var img = ctx.getImageData(0, 0, w, h), d = img.data;
    for (var x = 0; x < w; x++) {
      var b = bnd[x];
      var y0 = Math.max(0, Math.floor(b - soft));
      for (var y = y0; y < h; y++) {
        var t = (y - (b - soft)) / (2 * soft);
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        t = t * t * (3 - 2 * t);
        if (t <= 0) continue;
        var i = (y * w + x) * 4;
        d[i] = d[i] * (1 - t) + pimg[i] * t;
        d[i + 1] = d[i + 1] * (1 - t) + pimg[i + 1] * t;
        d[i + 2] = d[i + 2] * (1 - t) + pimg[i + 2] * t;
      }
    }
    ctx.putImageData(img, 0, 0);
    return out;
  }

  function ripEdge(ctx, bnd, w, lw) {
    ctx.save();
    ctx.beginPath();
    for (var x = 0; x < w; x += 2) {
      if (x === 0) ctx.moveTo(x, bnd[x]); else ctx.lineTo(x, bnd[x]);
    }
    ctx.lineWidth = lw;
    ctx.strokeStyle = 'rgba(255,253,246,.92)';
    ctx.shadowColor = 'rgba(30,26,20,.30)';
    ctx.shadowBlur = Math.max(4, w * 0.006);
    ctx.shadowOffsetY = -Math.max(2, w * 0.0026);
    ctx.stroke();
    ctx.restore();
  }

  /* ── 손그림 선 도구 ─────────────────────────────────── */
  function penStyle(ctx, w) {
    ctx.strokeStyle = 'rgba(44,41,36,.82)';
    ctx.lineWidth = Math.max(1.05, w * 0.0017);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.setLineDash([]);
  }
  function dline(ctx, pts, r, amp, step) {
    step = step || Math.max(5, ctx.canvas.width * 0.008);
    ctx.beginPath();
    var first = true;
    for (var i = 0; i < pts.length - 1; i++) {
      var a = pts[i], b = pts[i + 1];
      var dx = b[0] - a[0], dy = b[1] - a[1];
      var len = Math.sqrt(dx * dx + dy * dy);
      var n = Math.max(1, Math.round(len / step));
      for (var k = 0; k <= n; k++) {
        if (i > 0 && k === 0) continue;
        var t = k / n;
        var x = a[0] + dx * t + (r() - 0.5) * amp;
        var y = a[1] + dy * t + (r() - 0.5) * amp;
        if (first) { ctx.moveTo(x, y); first = false; } else ctx.lineTo(x, y);
      }
    }
    ctx.stroke();
  }
  function circle(ctx, cx, cy, rad, r, amp) {
    var pts = [];
    for (var i = 0; i <= 18; i++) {
      var a = Math.PI * 2 * i / 18;
      pts.push([cx + Math.cos(a) * rad, cy + Math.sin(a) * rad * 0.96]);
    }
    dline(ctx, pts, r, amp || 1.1);
  }
  function drop(ctx, x, y, s, r) {
    ctx.beginPath();
    ctx.moveTo(x, y - s * 1.35);
    ctx.bezierCurveTo(x + s * 0.85, y - s * 0.35, x + s * 0.72, y + s * 0.78, x, y + s * 0.78);
    ctx.bezierCurveTo(x - s * 0.72, y + s * 0.78, x - s * 0.85, y - s * 0.35, x, y - s * 1.35);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(x - s * 0.28, y + s * 0.12, s * 0.2, 0.6, 2.6);
    ctx.stroke();
  }
  function cloud(ctx, cx, cy, s, r, amp) {
    var pts = [];
    for (var i = 0; i <= 44; i++) {
      var t = Math.PI * 2 * i / 44;
      var rad = s * (1 + 0.16 * Math.sin(t * 5 + 0.4) + 0.07 * Math.sin(t * 9 + 1.1));
      pts.push([cx + Math.cos(t) * rad * 1.55, cy + Math.sin(t) * rad * 0.62]);
    }
    dline(ctx, pts, r, amp || 1.2);
  }
  function fish(ctx, x, y, s, r) {
    ctx.beginPath();
    ctx.moveTo(x + s, y);
    ctx.quadraticCurveTo(x, y - s * 0.72, x - s * 0.9, y);
    ctx.quadraticCurveTo(x, y + s * 0.72, x + s, y);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(x - s * 0.9, y);
    ctx.lineTo(x - s * 1.55, y - s * 0.55);
    ctx.lineTo(x - s * 1.55, y + s * 0.55);
    ctx.closePath();
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(x + s * 0.5, y - s * 0.12, Math.max(0.9, s * 0.1), 0, 6.3);
    ctx.fillStyle = 'rgba(44,41,36,.75)';
    ctx.fill();
  }
  function person(ctx, x, y, s, kind, r) {
    /* 머리 */
    circle(ctx, x, y - s * 2.5, s * 0.62, r, 0.7);
    /* 몸통 */
    dline(ctx, [[x, y - s * 1.9], [x, y - s * 0.55]], r, 0.7);
    /* 다리 */
    dline(ctx, [[x, y - s * 0.55], [x - s * 0.5, y]], r, 0.6);
    dline(ctx, [[x, y - s * 0.55], [x + s * 0.5, y]], r, 0.6);
    if (kind === 'fish') {
      dline(ctx, [[x, y - s * 1.7], [x + s * 0.9, y - s * 2.15]], r, 0.6);
      /* 낚싯대 */
      dline(ctx, [[x + s * 0.9, y - s * 2.15], [x + s * 2.6, y - s * 2.9]], r, 0.6);
      ctx.beginPath();
      ctx.moveTo(x + s * 2.6, y - s * 2.9);
      ctx.quadraticCurveTo(x + s * 3.1, y - s * 1.4, x + s * 2.35, y + s * 0.15);
      ctx.stroke();
      /* 물결 */
      for (var i = 0; i < 3; i++) {
        var wy = y + s * 0.35 + i * s * 0.24;
        dline(ctx, [[x + s * 1.6, wy], [x + s * 1.95, wy - s * 0.12], [x + s * 2.3, wy], [x + s * 2.65, wy - s * 0.12]], r, 0.5, 3);
      }
    } else {
      /* 망원경 */
      dline(ctx, [[x, y - s * 1.75], [x + s * 0.95, y - s * 2.05]], r, 0.6);
      ctx.beginPath();
      ctx.moveTo(x + s * 0.95, y - s * 2.28);
      ctx.lineTo(x + s * 1.95, y - s * 2.6);
      ctx.lineTo(x + s * 2.1, y - s * 2.1);
      ctx.lineTo(x + s * 1.05, y - s * 1.85);
      ctx.closePath();
      ctx.stroke();
    }
  }
  function ladder(ctx, x, y, h, r) {
    var wdt = h * 0.28;
    dline(ctx, [[x, y], [x + wdt * 0.35, y - h]], r, 0.7);
    dline(ctx, [[x + wdt, y], [x + wdt * 1.35, y - h]], r, 0.7);
    for (var i = 1; i <= 4; i++) {
      var t = i / 5;
      dline(ctx, [
        [x + wdt * 0.35 * t, y - h * t],
        [x + wdt + wdt * 0.35 * t, y - h * t]
      ], r, 0.6);
    }
  }
  function plane(ctx, x, y, s, r) {
    ctx.beginPath();
    ctx.moveTo(x - s * 1.2, y);
    ctx.lineTo(x + s * 1.2, y - s * 0.5);
    ctx.lineTo(x + s * 0.15, y + s * 0.15);
    ctx.lineTo(x + s * 0.3, y + s * 0.75);
    ctx.closePath();
    ctx.stroke();
    dline(ctx, [[x + s * 0.15, y + s * 0.15], [x + s * 1.2, y - s * 0.5]], r, 0.4, 3);
    ctx.save();
    ctx.setLineDash([Math.max(2, s * 0.18), Math.max(3, s * 0.22)]);
    ctx.globalAlpha = 0.55;
    ctx.beginPath();
    ctx.moveTo(x - s * 1.5, y + s * 0.7);
    ctx.quadraticCurveTo(x - s * 3.4, y + s * 0.1, x - s * 5.2, y - s * 0.7);
    ctx.stroke();
    ctx.restore();
  }
  function sparkle(ctx, x, y, s) {
    ctx.beginPath();
    ctx.moveTo(x, y - s);
    ctx.lineTo(x + s * 0.28, y - s * 0.28);
    ctx.lineTo(x + s, y);
    ctx.lineTo(x + s * 0.28, y + s * 0.28);
    ctx.lineTo(x, y + s);
    ctx.lineTo(x - s * 0.28, y + s * 0.28);
    ctx.lineTo(x - s, y);
    ctx.lineTo(x - s * 0.28, y - s * 0.28);
    ctx.closePath();
    ctx.stroke();
  }

  /* 낙서 뒤에 살짝 지운 듯한 흰 여백을 만들어, 펜선 위에서도 잘 보이게 합니다. */
  function erasePatch(ctx, x, y, rx, ry) {
    var r = Math.max(rx, ry);
    var g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, 'rgba(252,249,241,.95)');
    g.addColorStop(0.62, 'rgba(252,249,241,.82)');
    g.addColorStop(1, 'rgba(252,249,241,0)');
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(1, ry / r);
    ctx.translate(-x, -y);
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 6.3);
    ctx.fill();
    ctx.restore();
  }

  function handText(ctx, text, x, y, size, r, color, maxW) {
    if (!text) return;
    var chars = Array.from(text);
    ctx.save();
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = color || 'rgba(48,44,38,.9)';
    var font = '600 ' + size + 'px "Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif';
    ctx.font = font;
    var total = 0;
    for (var i = 0; i < chars.length; i++) total += ctx.measureText(chars[i]).width + size * 0.045;
    if (maxW && total > maxW) {
      size = size * (maxW / total);
      ctx.font = '600 ' + size + 'px "Noto Sans KR","Apple SD Gothic Neo","Malgun Gothic",sans-serif';
      total = 0;
      for (var j = 0; j < chars.length; j++) total += ctx.measureText(chars[j]).width + size * 0.045;
    }
    var cx = x - total / 2;
    for (var k = 0; k < chars.length; k++) {
      var c = chars[k];
      var cw = ctx.measureText(c).width;
      ctx.save();
      ctx.translate(cx + cw / 2, y + (r() - 0.5) * size * 0.09);
      ctx.rotate((r() - 0.5) * 0.055);
      ctx.fillText(c, -cw / 2, 0);
      ctx.restore();
      cx += cw + size * 0.045;
    }
    ctx.restore();
  }

  /* ── 공통 오버레이 ─────────────────────────────────── */
  function overlayStars(cv, seed, dense) {
    var w = cv.width, h = cv.height, ctx = cv.getContext('2d'), r = rand(seed || 21);
    var n = Math.round((w * h) / (dense ? 1600 : 3200));
    ctx.save();
    for (var i = 0; i < n; i++) {
      var x = r() * w, y = r() * h * 0.82;
      var s = (0.6 + r() * 1.5) * Math.max(0.6, w / 1200);
      var a = 0.25 + r() * 0.7;
      ctx.fillStyle = 'rgba(255,250,235,' + a.toFixed(3) + ')';
      ctx.beginPath();
      ctx.arc(x, y, s, 0, 6.3);
      ctx.fill();
    }
    for (var k = 0; k < 9; k++) {
      var bx = r() * w, by = r() * h * 0.6, bs = (4 + r() * 7) * Math.max(0.5, w / 1400);
      var g = ctx.createRadialGradient(bx, by, 0, bx, by, bs * 2.4);
      g.addColorStop(0, 'rgba(255,252,240,.95)');
      g.addColorStop(0.25, 'rgba(210,225,255,.5)');
      g.addColorStop(1, 'rgba(180,200,255,0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(bx, by, bs * 2.4, 0, 6.3);
      ctx.fill();
      ctx.strokeStyle = 'rgba(255,255,255,.8)';
      ctx.lineWidth = Math.max(0.7, bs * 0.12);
      ctx.beginPath();
      ctx.moveTo(bx - bs, by); ctx.lineTo(bx + bs, by);
      ctx.moveTo(bx, by - bs); ctx.lineTo(bx, by + bs);
      ctx.stroke();
    }
    ctx.restore();
  }

  function overlayBlossom(cv, seed) {
    var w = cv.width, h = cv.height, ctx = cv.getContext('2d'), r = rand(seed || 33);
    var n = Math.round(w * h / 26000);
    ctx.save();
    for (var i = 0; i < n; i++) {
      var x = r() * w, y = r() * h, s = (3 + r() * 7) * Math.max(0.5, w / 1200);
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(r() * 6.3);
      ctx.fillStyle = 'rgba(255,' + Math.round(180 + r() * 45) + ',' + Math.round(196 + r() * 40) + ',' + (0.34 + r() * 0.4).toFixed(2) + ')';
      ctx.beginPath();
      ctx.ellipse(0, 0, s, s * 0.55, 0, 0, 6.3);
      ctx.fill();
      ctx.restore();
    }
    ctx.restore();
  }

  function overlayGrain(cv, seed, amount) {
    grain(cv, amount == null ? 0.05 : amount, seed);
  }

  function overlayVignette(cv, strength) {
    var w = cv.width, h = cv.height, ctx = cv.getContext('2d');
    var g = ctx.createRadialGradient(w / 2, h * 0.46, Math.min(w, h) * 0.28, w / 2, h * 0.5, Math.max(w, h) * 0.78);
    g.addColorStop(0, 'rgba(0,0,0,0)');
    g.addColorStop(1, 'rgba(0,0,0,' + (strength == null ? 0.28 : strength) + ')');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  }

  /* ── 스타일 : 상상 스케치북 전환 ───────────────────── */
  function styleSketchbook(base, o) {
    var w = base.width, h = base.height;
    var r = rand(o.seed || 12345);
    var photo = adjust(base, { sat: 1.22, contrast: 1.06, bright: 0.02, warm: 0.02 });

    var bnd = boundary(w, h, o.full ? 0.16 : 0.60, 0.035, o.seed || 12345);
    var ec = o.edge || {};
    var lines = edgeMap(photo,
      ec.t == null ? 24 : ec.t,
      ec.g == null ? 2.0 : ec.g,
      ec.b == null ? Math.max(1.6, w * 0.0026) : ec.b);

    var pp = paper(w, h, (o.seed || 1) + 5, [253, 250, 243]);
    var lum = lumaOf(photo);
    /* 연한 연필 밑그림 : 사진의 형태를 종이에 옮겨 놓습니다. */
    var gray = adjust(photo, { sat: 0 });
    var pc = pp.getContext('2d');
    pc.save();
    pc.globalCompositeOperation = 'multiply';
    pc.globalAlpha = 0.08;
    pc.drawImage(gray, 0, 0);
    pc.restore();
    hatchInto(pp, lum, 0.26);
    if (o.full) {
      /* 전체를 손그림으로 (손그림 전환 태그) */
      inkInto(pp, lines, 0.95, null, (o.edge && o.edge.knee != null) ? o.edge.knee : 66);
      grain(pp, 0.03, 9);
      var outFull = pp;
      var c2 = outFull.getContext('2d');
      penStyle(c2, w);
      doodles(c2, w, h, bnd, r, o, true);
      return outFull;
    }
    inkInto(pp, lines, 0.95, null, (o.edge && o.edge.knee != null) ? o.edge.knee : 66);

    var out = splitComposite(photo, pp, bnd, Math.max(8, h * 0.032));
    var ctx = out.getContext('2d');

    /* 찢긴 종이 경계 */
    ripEdge(ctx, bnd, w, Math.max(1.4, w * 0.0022));

    penStyle(ctx, w);
    doodles(ctx, w, h, bnd, r, o, false);

    /* 문구 */
    if (o.flags && o.flags.phrase) {
      var top = h;
      for (var i = 0; i < w; i += 8) top = Math.min(top, bnd[i]);
      var py = top + (h - top) * 0.30;
      handText(ctx, o.phrase || '상상은 종이 위에서 자유롭게', w * 0.5, py, Math.max(15, w * 0.042), r,
        'rgba(44,40,34,.88)', w * 0.7);
    }
    if (o.flags && o.flags.blossom) overlayBlossom(out, (o.seed || 3) + 17);
    if (o.flags && o.flags.stars) overlayStars(out, (o.seed || 3) + 4, true);
    grain(out, 0.012, 5);
    return out;
  }

  function doodles(ctx, w, h, bnd, r, o, full) {
    var flags = o.flags || {};
    var top = h;
    for (var i = 0; i < w; i += 6) if (bnd[i] < top) top = bnd[i];
    var lower = Math.max(40, h - top);
    var s = Math.max(1.0, w / 620);
    penStyle(ctx, w);

    /* 경계에서 종이로 흘러내리는 물줄기와 방울 */
    var cols = [0.11, 0.29, 0.47, 0.66, 0.84];
    for (var d = 0; d < cols.length; d++) {
      var x = w * cols[d] + (r() - 0.5) * w * 0.03;
      var y0 = bnd[Math.max(0, Math.min(w - 1, Math.round(x)))] || top;
      var len = lower * (0.16 + r() * 0.26);
      var pts = [];
      for (var t = 0; t <= 6; t++) {
        pts.push([x + Math.sin(t * 1.1 + d * 1.7) * 2.6 * s, y0 + len * t / 6]);
      }
      ctx.globalAlpha = 0.62;
      dline(ctx, pts, r, 1.3);
      drop(ctx, x, y0 + len + 10 * s, (6 + r() * 5) * s, r);
      if (d % 2 === 0) drop(ctx, x + 7 * s, y0 + len * 0.5, (3.5 + r() * 3) * s, r);
      ctx.globalAlpha = 1;
    }

    /* 물고기 */
    erasePatch(ctx, w * 0.09, top + lower * 0.54, 30 * s, 20 * s);
    fish(ctx, w * 0.09, top + lower * 0.54, 20 * s, r);
    erasePatch(ctx, w * 0.215, top + lower * 0.71, 20 * s, 14 * s);
    fish(ctx, w * 0.215, top + lower * 0.71, 13 * s, r);
    if (flags.water) {
      erasePatch(ctx, w * 0.40, top + lower * 0.62, 14 * s, 10 * s);
      fish(ctx, w * 0.40, top + lower * 0.62, 9 * s, r);
    }

    /* 구름 */
    erasePatch(ctx, w * 0.735, top + lower * 0.29, 48 * s, 26 * s);
    cloud(ctx, w * 0.735, top + lower * 0.29, 22 * s, r, 1.4);
    erasePatch(ctx, w * 0.335, top + lower * 0.15, 24 * s, 14 * s);
    cloud(ctx, w * 0.335, top + lower * 0.15, 12 * s, r, 1.1);

    /* 종이비행기 */
    erasePatch(ctx, w * 0.55, top + lower * 0.33, 40 * s, 22 * s);
    plane(ctx, w * 0.55, top + lower * 0.33, 17 * s, r);

    /* 사다리 */
    erasePatch(ctx, w * 0.70, h * 0.92, 34 * s, 30 * s);
    ladder(ctx, w * 0.665, h * 0.93, lower * 0.33, r);

    /* 작은 캐릭터 */
    erasePatch(ctx, w * 0.115, h * 0.95, 26 * s, 20 * s);
    person(ctx, w * 0.115, h * 0.955, 10 * s, 'fish', r);
    erasePatch(ctx, w * 0.855, h * 0.845, 24 * s, 20 * s);
    person(ctx, w * 0.855, h * 0.845, 9 * s, 'telescope', r);

    /* 반짝임 */
    sparkle(ctx, w * 0.62, top + lower * 0.12, 7 * s);
    sparkle(ctx, w * 0.17, top + lower * 0.30, 5 * s);

    /* 여백의 잔선 · 풀 · 물결 */
    for (var k = 0; k < 7; k++) {
      var gx = w * (0.05 + r() * 0.88), gy = top + lower * (0.70 + r() * 0.24);
      dline(ctx, [[gx, gy], [gx + 12 * s, gy - 3 * s], [gx + 24 * s, gy + 1 * s]], r, 1.1, 4);
    }
    for (var m = 0; m < 4; m++) {
      var wx = w * (0.28 + m * 0.15), wy = h * 0.965 - (m % 2) * 8 * s;
      dline(ctx, [
        [wx, wy], [wx + 9 * s, wy - 4 * s], [wx + 18 * s, wy], [wx + 27 * s, wy - 4 * s]
      ], r, 1, 4);
    }
    if (flags.chars) {
      person(ctx, w * 0.45, h * 0.90, 8 * s, 'telescope', r);
      fish(ctx, w * 0.57, h * 0.82, 7 * s, r);
    }
    if (flags.blossom) {
      for (var b = 0; b < 14; b++) {
        var bx = w * (0.05 + r() * 0.9), by = top + lower * (0.1 + r() * 0.82);
        ctx.beginPath();
        ctx.ellipse(bx, by, 3.4 * s, 1.9 * s, r() * 3.1, 0, 6.3);
        ctx.stroke();
      }
    }
  }

  /* ── 스타일 : 수채화 엽서 ──────────────────────────── */
  function stylePostcard(base, o) {
    var w = base.width, h = base.height, r = rand(o.seed || 41);
    var img = adjust(base, { sat: 1.24, contrast: 1.0, bright: 0.05, warm: 0.03 });
    img = posterize(img, 13);
    img = blur(img, Math.max(0.8, w * 0.0014));
    var pp = paper(w, h, (o.seed || 1) + 11, [252, 249, 241]);
    var ctx = pp.getContext('2d');
    ctx.globalAlpha = 0.85;
    ctx.globalCompositeOperation = 'multiply';
    ctx.drawImage(img, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;

    /* 흰 여백 + 안쪽 선 */
    var out = make(w, h), oc = out.getContext('2d');
    oc.fillStyle = '#fffdf8';
    oc.fillRect(0, 0, w, h);
    var m = Math.max(10, Math.min(w, h) * 0.055);
    oc.drawImage(pp, m, m, w - m * 2, h - m * 2);
    oc.strokeStyle = 'rgba(120,110,95,.22)';
    oc.lineWidth = Math.max(1, w * 0.0012);
    oc.strokeRect(m * 0.66, m * 0.66, w - m * 1.32, h - m * 1.32);

    /* 우표 */
    var sw = Math.min(w * 0.13, 74), sh = sw * 1.18;
    var sx = w - m - sw * 1.35, sy = m + sw * 0.35;
    oc.save();
    oc.fillStyle = 'rgba(255,253,248,.92)';
    oc.fillRect(sx, sy, sw, sh);
    oc.strokeStyle = 'rgba(120,110,95,.5)';
    oc.setLineDash([3, 3]);
    oc.strokeRect(sx, sy, sw, sh);
    oc.setLineDash([]);
    oc.strokeStyle = 'rgba(90,110,90,.55)';
    oc.lineWidth = Math.max(1, w * 0.0014);
    oc.beginPath();
    oc.moveTo(sx + sw * 0.16, sy + sh * 0.72);
    oc.lineTo(sx + sw * 0.42, sy + sh * 0.4);
    oc.lineTo(sx + sw * 0.62, sy + sh * 0.62);
    oc.lineTo(sx + sw * 0.84, sy + sh * 0.33);
    oc.stroke();
    oc.beginPath();
    oc.arc(sx + sw * 0.76, sy + sh * 0.2, Math.max(2, sw * 0.07), 0, 6.3);
    oc.stroke();
    oc.restore();

    /* 손글씨 한 줄 */
    if (!o.flags || !o.flags.nophrase) {
      var capSize = Math.max(11, w * 0.026);
      oc.save();
      oc.shadowColor = 'rgba(255,253,248,.9)';
      oc.shadowBlur = Math.max(4, capSize * 0.7);
      handText(oc, o.phrase || '오늘의 풍경을 엽서에 담아', w * 0.5, h - m - capSize * 1.05,
        capSize, r, 'rgba(96,84,70,.86)', w * 0.72);
      oc.restore();
    }
    grain(out, 0.018, 8);
    if (o.flags && o.flags.blossom) overlayBlossom(out, 7);
    return out;
  }

  /* ── 스타일 : 지브리풍 맑은 낮 ─────────────────────── */
  function styleGhibli(base, o) {
    var w = base.width, h = base.height;
    var img = adjust(base, { sat: 1.34, contrast: 1.05, bright: 0.045, warm: 0.018 });
    var bright = blur(img, Math.max(2, w * 0.012));
    var out = clone(img), ctx = out.getContext('2d');
    ctx.save();
    ctx.globalCompositeOperation = 'screen';
    ctx.globalAlpha = 0.22;
    ctx.drawImage(bright, 0, 0);
    ctx.restore();

    /* 하늘 쪽 따뜻한 빛 */
    var g = ctx.createLinearGradient(0, 0, w * 0.2, h * 0.62);
    g.addColorStop(0, 'rgba(255,236,180,.35)');
    g.addColorStop(0.55, 'rgba(255,225,160,.08)');
    g.addColorStop(1, 'rgba(255,225,160,0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);

    /* 부드러운 종이결 */
    var pp = paper(Math.round(w * 0.5), Math.round(h * 0.5), 5, [250, 246, 236]);
    ctx.save();
    ctx.globalCompositeOperation = 'multiply';
    ctx.globalAlpha = 0.32;
    ctx.drawImage(pp, 0, 0, w, h);
    ctx.restore();

    overlayVignette(out, 0.14);
    grain(out, 0.02, 12);
    if (o.flags && o.flags.blossom) overlayBlossom(out, 19);
    if (o.flags && o.flags.stars) overlayStars(out, 23, false);
    return out;
  }

  /* ── 스타일 : 비 오는 날 수묵화 ─────────────────────── */
  function styleSumi(base, o) {
    var w = base.width, h = base.height, r = rand(o.seed || 51);
    var g = adjust(base, { sat: 0, contrast: 1.16, bright: 0.02 });
    var wash = blur(g, Math.max(1.6, w * 0.0035));
    var pp = paper(w, h, (o.seed || 2) + 3, [250, 247, 238]);
    var ctx = pp.getContext('2d');
    ctx.save();
    ctx.globalCompositeOperation = 'multiply';
    ctx.globalAlpha = 0.9;
    ctx.drawImage(wash, 0, 0);
    ctx.restore();

    /* 먹선 */
    var lines = edgeMap(g, 16, 1.9, Math.max(0.5, w * 0.001));
    inkInto(pp, lines, 0.68);

    /* 빗줄기 */
    ctx.save();
    ctx.strokeStyle = 'rgba(255,255,255,.5)';
    ctx.lineWidth = Math.max(0.8, w * 0.0012);
    for (var i = 0; i < Math.round(w / 9); i++) {
      var x = r() * w * 1.15 - w * 0.1, y = r() * h * 0.8;
      var len = h * (0.05 + r() * 0.13);
      ctx.globalAlpha = 0.12 + r() * 0.3;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x - len * 0.18, y + len);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    /* 물안개 */
    var mg = ctx.createLinearGradient(0, h * 0.62, 0, h);
    mg.addColorStop(0, 'rgba(250,247,238,0)');
    mg.addColorStop(1, 'rgba(250,247,238,.72)');
    ctx.fillStyle = mg;
    ctx.fillRect(0, h * 0.62, w, h * 0.38);
    ctx.restore();

    grain(pp, 0.02, 4);
    overlayVignette(pp, 0.18);
    return pp;
  }

  /* ── 스타일 : 80년대 시티팝 ────────────────────────── */
  function styleCitypop(base, o) {
    var w = base.width, h = base.height;
    var img = adjust(base, { sat: 1.15, contrast: 1.08, bright: 0.01 });
    var src = img.getContext('2d').getImageData(0, 0, w, h).data;
    var out = make(w, h), ctx = out.getContext('2d');
    var res = ctx.createImageData(w, h), d = res.data;
    var stops = [
      [0.00, [26, 20, 58]],
      [0.28, [74, 30, 96]],
      [0.52, [146, 43, 122]],
      [0.72, [214, 73, 112]],
      [0.86, [255, 138, 78]],
      [1.00, [255, 226, 160]]
    ];
    for (var i = 0; i < src.length; i += 4) {
      var l = (0.299 * src[i] + 0.587 * src[i + 1] + 0.114 * src[i + 2]) / 255;
      var a = stops[0], b = stops[stops.length - 1];
      for (var s = 0; s < stops.length - 1; s++) {
        if (l >= stops[s][0] && l <= stops[s + 1][0]) { a = stops[s]; b = stops[s + 1]; break; }
      }
      var t = (l - a[0]) / Math.max(0.0001, b[0] - a[0]);
      d[i] = a[1][0] + (b[1][0] - a[1][0]) * t;
      d[i + 1] = a[1][1] + (b[1][1] - a[1][1]) * t;
      d[i + 2] = a[1][2] + (b[1][2] - a[1][2]) * t;
      d[i + 3] = 255;
    }
    ctx.putImageData(res, 0, 0);

    /* 원본의 명암 구조를 살짝 되살립니다. */
    ctx.save();
    ctx.globalCompositeOperation = 'soft-light';
    ctx.globalAlpha = 0.42;
    ctx.drawImage(img, 0, 0);
    ctx.restore();

    /* 노을 광원 */
    var gx = w * 0.72, gy = h * 0.44, gr = Math.max(w, h) * 0.55;
    var g = ctx.createRadialGradient(gx, gy, 0, gx, gy, gr);
    g.addColorStop(0, 'rgba(255,190,120,.32)');
    g.addColorStop(0.45, 'rgba(255,110,150,.12)');
    g.addColorStop(1, 'rgba(120,40,160,0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);

    /* 스캔라인 */
    ctx.save();
    ctx.fillStyle = 'rgba(0,0,0,.09)';
    var step = Math.max(2, Math.round(h / 420));
    for (var y = 0; y < h; y += step) ctx.fillRect(0, y, w, 1);
    ctx.restore();

    grain(out, 0.05, 31);
    overlayVignette(out, 0.3);
    return out;
  }

  /* ── 스타일 : 미니어처 디오라마 ────────────────────── */
  function styleDiorama(base, o) {
    var w = base.width, h = base.height;
    var img = adjust(base, { sat: 1.32, contrast: 1.08, bright: 0.03, warm: 0.01 });
    var soft = blur(img, Math.max(3, w * 0.014));
    var out = clone(soft), ctx = out.getContext('2d');

    /* 가운데만 선명하게 (틸트시프트) */
    var mask = make(w, h), mc = mask.getContext('2d');
    var mg = mc.createLinearGradient(0, 0, 0, h);
    mg.addColorStop(0, 'rgba(0,0,0,0)');
    mg.addColorStop(0.2, 'rgba(0,0,0,.15)');
    mg.addColorStop(0.34, 'rgba(0,0,0,1)');
    mg.addColorStop(0.66, 'rgba(0,0,0,1)');
    mg.addColorStop(0.8, 'rgba(0,0,0,.15)');
    mg.addColorStop(1, 'rgba(0,0,0,0)');
    mc.fillStyle = mg;
    mc.fillRect(0, 0, w, h);
    var sharp = make(w, h), sc = sharp.getContext('2d');
    sc.drawImage(img, 0, 0);
    sc.globalCompositeOperation = 'destination-in';
    sc.drawImage(mask, 0, 0);
    ctx.drawImage(sharp, 0, 0);

    /* 모형 같은 광택 */
    var gl = ctx.createLinearGradient(0, 0, 0, h * 0.5);
    gl.addColorStop(0, 'rgba(255,255,255,.10)');
    gl.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = gl;
    ctx.fillRect(0, 0, w, h * 0.5);

    overlayVignette(out, 0.32);
    grain(out, 0.025, 27);
    return out;
  }

  /* ── 스타일 : 밤하늘 별빛 ──────────────────────────── */
  function styleStarry(base, o) {
    var w = base.width, h = base.height;
    var img = adjust(base, { sat: 1.05, contrast: 1.1, bright: -0.05, warm: -0.02 });
    var src = img.getContext('2d').getImageData(0, 0, w, h).data;
    var out = make(w, h), ctx = out.getContext('2d');
    var res = ctx.createImageData(w, h), d = res.data;
    var stops = [
      [0.00, [12, 14, 44]],
      [0.40, [30, 32, 88]],
      [0.68, [66, 56, 140]],
      [0.86, [116, 102, 186]],
      [1.00, [206, 202, 236]]
    ];
    for (var i = 0; i < src.length; i += 4) {
      var l = (0.299 * src[i] + 0.587 * src[i + 1] + 0.114 * src[i + 2]) / 255;
      var a = stops[0], b = stops[stops.length - 1];
      for (var s = 0; s < stops.length - 1; s++) {
        if (l >= stops[s][0] && l <= stops[s + 1][0]) { a = stops[s]; b = stops[s + 1]; break; }
      }
      var t = (l - a[0]) / Math.max(0.0001, b[0] - a[0]);
      d[i] = a[1][0] + (b[1][0] - a[1][0]) * t;
      d[i + 1] = a[1][1] + (b[1][1] - a[1][1]) * t;
      d[i + 2] = a[1][2] + (b[1][2] - a[1][2]) * t;
      d[i + 3] = 255;
    }
    ctx.putImageData(res, 0, 0);

    /* 은하수 */
    ctx.save();
    ctx.translate(w * 0.5, h * 0.24);
    ctx.rotate(-0.32);
    var mg = ctx.createLinearGradient(0, -h * 0.16, 0, h * 0.16);
    mg.addColorStop(0, 'rgba(150,170,255,0)');
    mg.addColorStop(0.45, 'rgba(180,190,255,.16)');
    mg.addColorStop(0.55, 'rgba(235,225,255,.22)');
    mg.addColorStop(1, 'rgba(150,170,255,0)');
    ctx.fillStyle = mg;
    ctx.fillRect(-w, -h * 0.16, w * 2, h * 0.32);
    ctx.restore();

    /* 달 */
    var mx = w * 0.79, my = h * 0.13, mr = Math.max(10, w * 0.035);
    var gg = ctx.createRadialGradient(mx, my, 0, mx, my, mr * 4.2);
    gg.addColorStop(0, 'rgba(255,250,230,.95)');
    gg.addColorStop(0.16, 'rgba(255,246,215,.75)');
    gg.addColorStop(0.4, 'rgba(220,220,255,.16)');
    gg.addColorStop(1, 'rgba(160,170,255,0)');
    ctx.fillStyle = gg;
    ctx.beginPath();
    ctx.arc(mx, my, mr * 4.2, 0, 6.3);
    ctx.fill();
    ctx.fillStyle = 'rgba(255,252,240,.96)';
    ctx.beginPath();
    ctx.arc(mx, my, mr, 0, 6.3);
    ctx.fill();

    overlayStars(out, 77, true);
    overlayVignette(out, 0.24);
    grain(out, 0.02, 61);
    return out;
  }

  /* ── 스타일 : 한국 민화풍 ──────────────────────────── */
  function styleMinhwa(base, o) {
    var w = base.width, h = base.height, r = rand(o.seed || 71);
    var img = adjust(base, { sat: 1.04, contrast: 1.0, bright: 0.04, warm: 0.05 });
    img = posterize(img, 7);
    var pp = paper(w, h, (o.seed || 3) + 9, [249, 242, 226]);
    var ctx = pp.getContext('2d');
    ctx.save();
    ctx.globalAlpha = 0.8;
    ctx.drawImage(img, 0, 0);
    ctx.restore();

    var lines = edgeMap(base, 18, 2.1, Math.max(0.7, w * 0.0014));
    inkInto(pp, lines, 0.7);

    /* 장식 구름 테두리 */
    ctx.save();
    penStyle(ctx, w);
    ctx.strokeStyle = 'rgba(60,52,40,.5)';
    cloud(ctx, w * 0.88, h * 0.08, Math.max(8, w * 0.03), r, 1.1);
    cloud(ctx, w * 0.12, h * 0.94, Math.max(7, w * 0.026), r, 1.1);
    ctx.restore();

    grain(pp, 0.022, 13);
    overlayVignette(pp, 0.16);
    return pp;
  }

  /* ── 진입점 ─────────────────────────────────────────── */
  function render(src, opts) {
    opts = opts || {};
    var maxEdge = opts.maxEdge || 1400;
    var base = fit(src, maxEdge);
    var o = {
      flags: opts.flags || {},
      phrase: opts.phrase || '',
      seed: opts.seed || 12345,
      light: !!opts.light,
      edge: opts.edge,
      full: !!(opts.flags && opts.flags.hand)
    };
    var style = opts.style || 'sketchbook';
    if (o.full) style = 'sketchbook';
    var out;
    try {
      if (style === 'postcard') out = stylePostcard(base, o);
      else if (style === 'ghibli') out = styleGhibli(base, o);
      else if (style === 'sumi') out = styleSumi(base, o);
      else if (style === 'citypop') out = styleCitypop(base, o);
      else if (style === 'diorama') out = styleDiorama(base, o);
      else if (style === 'starry') out = styleStarry(base, o);
      else if (style === 'minhwa') out = styleMinhwa(base, o);
      else out = styleSketchbook(base, o);
    } catch (e) {
      /* 어떤 이유로도 결과가 비지 않도록 */
      out = adjust(base, { sat: 1.15, contrast: 1.05, bright: 0.02 });
    }
    if (opts.maxOutput && Math.max(out.width, out.height) > opts.maxOutput) {
      out = fit(out, opts.maxOutput);
    }
    return out;
  }

  global.YWPC_ENGINE = {
    version: VERSION,
    render: render,
    edgeMap: edgeMap,
    fit: fit,
    make: make
  };
})(window);
