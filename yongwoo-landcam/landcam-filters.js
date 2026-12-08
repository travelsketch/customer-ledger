/* ══════════════════════════════════════════════════════════════════════
   YW풍경카메라 — 풍경 전용 컬러·감성 필터 10종 + 현상 엔진
   ─ 미리보기·풀해상도 촬영·현상실이 모두 이 한 벌의 코드를 씁니다.
   ─ 픽셀 파이프라인: 채널 톤커브 → 채도·생동감 → 하늘/녹음 선택 채도
                      → 색온도·틴트 → 그림자/하이라이트 색조 → 페이드
                      → 비네팅 → 그레인
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  /* ── 필터 정의 ────────────────────────────────────────
     sat      기본 채도 (1 = 그대로)
     vib      생동감 — 덜 진한 색을 더 살림 (0~1)
     contrast 톤 커브 S자 강도 (-1~1, 음수는 저대비)
     temp     색온도 (+따뜻함 / -차가움)
     tint     그린(-) / 마젠타(+)
     sky      하늘·물(파랑·시안) 선택 채도
     green    숲·계곡(녹색) 선택 채도
     warm     단풍·노을(주황·노랑) 선택 채도
     shadow   그림자 색조 [r,g,b] (-1~1)
     high     하이라이트 색조 [r,g,b]
     lift     들뜬 암부, roll 하이라이트 롤오프, fade 파스텔 페이드
     vig      비네팅, grain 그레인
  ──────────────────────────────────────────────────── */
  var FILTERS = [
    {
      id: 'natural', name: '원본 내추럴', en: 'STANDARD', no: '01',
      desc: '자연스러운 원색과 선명한 풍경 디테일. 어떤 장면에도 무난한 기준 필터입니다.',
      traits: ['자연색', '표준 대비', '만능'],
      sat: 1.06, vib: .10, contrast: .18, temp: 0, tint: 0,
      sky: 1.06, green: 1.02, warm: 1.0,
      shadow: [0, 0, 0], high: [0, 0, 0],
      lift: 0, roll: .12, fade: 0, vig: .10, grain: .006
    },
    {
      id: 'velvia', name: '벨비아 생동감', en: 'VELVIA VIVID', no: '02',
      desc: '필름풍의 깊은 하늘과 짙은 녹음, 단풍의 고채도. 풍경 사진의 클래식한 진한 맛입니다.',
      traits: ['고채도', '강한 대비', '필름풍'],
      sat: 1.34, vib: .34, contrast: .40, temp: .04, tint: -.02,
      sky: 1.34, green: 1.26, warm: 1.16,
      shadow: [-.02, 0, .02], high: [.02, 0, -.01],
      lift: 0, roll: .10, fade: 0, vig: .17, grain: .010
    },
    {
      id: 'golden', name: '골든아워', en: 'GOLDEN HOUR', no: '03',
      desc: '일출·일몰의 따뜻한 황금빛. 하이라이트를 부드럽게 풀어 노을의 공기를 담습니다.',
      traits: ['웜톤', '부드러운 빛', '일출·일몰'],
      sat: 1.14, vib: .22, contrast: .14, temp: .46, tint: .03,
      sky: 1.04, green: 1.0, warm: 1.24,
      shadow: [.02, .01, -.01], high: [.09, .05, -.02],
      lift: .05, roll: .44, fade: .04, vig: .18, grain: .008
    },
    {
      id: 'bluehour', name: '블루아워', en: 'BLUE HOUR', no: '04',
      desc: '새벽·여명의 깊은 코발트 블루. 남색 하늘과 불빛의 대비를 살립니다.',
      traits: ['쿨톤', '깊은 하늘', '새벽·야경'],
      sat: 1.12, vib: .20, contrast: .26, temp: -.44, tint: -.02,
      sky: 1.34, green: .96, warm: 1.0,
      shadow: [-.02, .01, .08], high: [.02, .03, .06],
      lift: .04, roll: .18, fade: .03, vig: .26, grain: .012
    },
    {
      id: 'alpine', name: '청명한 산악', en: 'ALPINE CRISP', no: '05',
      desc: '맑고 시원한 공기감. 짙은 하늘과 원경의 선예도를 살려 산의 층을 또렷하게 만듭니다.',
      traits: ['청량감', '선명한 원경', '산'],
      sat: 1.18, vib: .18, contrast: .46, temp: -.16, tint: -.04,
      sky: 1.58, green: 1.12, warm: .96,
      shadow: [-.02, 0, .035], high: [0, .015, .035],
      lift: 0, roll: .10, fade: 0, vig: .15, grain: .005
    },
    {
      id: 'forest', name: '숲 에메랄드', en: 'FOREST EMERALD', no: '06',
      desc: '숲·계곡의 깊고 차분한 에메랄드 녹음. 이끼와 잎의 결을 진하게 끌어올립니다.',
      traits: ['딥그린', '차분함', '숲·계곡'],
      sat: 1.08, vib: .24, contrast: .20, temp: -.04, tint: -.10,
      sky: 1.02, green: 1.48, warm: .96,
      shadow: [-.03, .04, .01], high: [.01, .03, 0],
      lift: .03, roll: .20, fade: .02, vig: .20, grain: .008
    },
    {
      id: 'coastal', name: '바다 브리즈', en: 'COASTAL BREEZE', no: '07',
      desc: '투명한 시안 블루 바다와 밝은 구름. 해안의 시원하고 맑은 빛을 그대로 옮깁니다.',
      traits: ['시안 블루', '밝은 구름', '바다'],
      sat: 1.18, vib: .28, contrast: .16, temp: -.16, tint: .06,
      sky: 1.48, green: 1.04, warm: 1.0,
      shadow: [-.01, .02, .04], high: [0, .03, .06],
      lift: .05, roll: .36, fade: .03, vig: .10, grain: .006
    },
    {
      id: 'autumn', name: '가을 단풍', en: 'AUTUMN AMBER', no: '08',
      desc: '붉고 노란 단풍을 살리는 웜 앰버 톤. 낙엽의 색을 진하고 따뜻하게 끌어올립니다.',
      traits: ['앰버 웜톤', '단풍 강조', '가을'],
      sat: 1.26, vib: .26, contrast: .24, temp: .30, tint: .07,
      sky: .98, green: 1.06, warm: 1.38,
      shadow: [.02, 0, -.01], high: [.05, .03, -.02],
      lift: .02, roll: .18, fade: 0, vig: .20, grain: .009
    },
    {
      id: 'misty', name: '안개 새벽', en: 'MISTY MORNING', no: '09',
      desc: '운해·물안개에 어울리는 부드러운 저대비 파스텔. 안갯속의 여린 층을 살립니다.',
      traits: ['저대비', '파스텔', '운해·안개'],
      sat: .84, vib: .18, contrast: -.34, temp: -.04, tint: .02,
      sky: 1.0, green: .98, warm: 1.0,
      shadow: [.02, .03, .04], high: [.04, .04, .05],
      lift: .15, roll: .30, fade: .16, vig: .05, grain: .004
    },
    {
      id: 'storm', name: '드라마틱 구름', en: 'DRAMATIC STORM', no: '10',
      desc: '먹구름과 웅장한 빛 내림을 강조한 극적 대비. 무거운 하늘과 땅의 무게를 담습니다.',
      traits: ['강한 대비', '먹구름', '드라마틱'],
      sat: 1.04, vib: .12, contrast: .58, temp: -.12, tint: -.02,
      sky: 1.18, green: .98, warm: 1.06,
      shadow: [-.05, -.01, .04], high: [.06, .04, .02],
      lift: 0, roll: .06, fade: 0, vig: .38, grain: .010
    }
  ];

  var BY_ID = {};
  FILTERS.forEach(function (f) { BY_ID[f.id] = f; });

  /* ── 작은 수학 도구 ─────────────────────────────────── */
  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }

  /* 색온도(K) → RGB (Tanner Helland 근사) */
  function kelvinRGB(k) {
    var t = clamp(k, 1000, 40000) / 100, r, g, b;
    if (t <= 66) {
      r = 255;
      g = 99.4708025861 * Math.log(t) - 161.1195681661;
      b = t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307;
    } else {
      r = 329.698727446 * Math.pow(t - 60, -0.1332047592);
      g = 288.1221695283 * Math.pow(t - 60, -0.0755148492);
      b = 255;
    }
    return [clamp(r, 0, 255) / 255, clamp(g, 0, 255) / 255, clamp(b, 0, 255) / 255];
  }

  /* 기준 5500K 대비 채널 게인 (밝기는 유지) */
  function kelvinGains(k) {
    var a = kelvinRGB(k), base = kelvinRGB(5500);
    var g = [a[0] / base[0], a[1] / base[1], a[2] / base[2]];
    var l = 0.299 * g[0] + 0.587 * g[1] + 0.114 * g[2];
    if (!l) l = 1;
    return [g[0] / l, g[1] / l, g[2] / l];
  }

  /* 수동 ISO·셔터·EV를 화면 밝기에 반영하는 소프트웨어 노출 게인 */
  function exposureGain(iso, shutterSec, ev) {
    var g = 1;
    if (iso) g *= Math.pow(clamp(iso, 25, 12800) / 100, 0.45);
    if (shutterSec) g *= Math.pow(clamp(shutterSec * 125, 0.005, 12), 0.45);
    g *= Math.pow(2, clamp(ev || 0, -3, 3) * 0.75);
    return clamp(g, 0.10, 6);
  }

  /* ── 톤 커브 (휘도 기준) ───────────────────────────── */
  function curveY(x, f) {
    var black = f.black || 0, white = f.white == null ? 1 : f.white;
    var y = (x - black) / (white - black);
    if (y < 0) y = 0; else if (y > 1) y = 1;
    if (f.contrast > 0) {
      var s = y * y * (3 - 2 * y);
      y = y * (1 - f.contrast) + s * f.contrast;
    } else if (f.contrast < 0) {
      y = 0.5 + (y - 0.5) * (1 + f.contrast * 0.9);
    }
    if (f.gamma && f.gamma !== 1) y = Math.pow(y, f.gamma);
    if (f.roll) y = 1 - Math.pow(1 - y, 1 + f.roll);
    if (f.lift) y = f.lift + y * (1 - f.lift);
    return y < 0 ? 0 : y > 1 ? 1 : y;
  }

  /* ── 준비 : 룩업 테이블과 상수 미리 계산 ───────────── */
  var prepCache = {};
  function prepare(filter, opt) {
    opt = opt || {};
    var exGain = opt.exGain == null ? 1 : clamp(opt.exGain, 0.05, 8);
    var wb = opt.wb || [1, 1, 1];
    var key = filter.id + '|' + exGain.toFixed(3) + '|' + wb[0].toFixed(3) + ',' + wb[1].toFixed(3) + ',' + wb[2].toFixed(3) + '|' + (opt.vignetteMul || 1);
    if (prepCache[key]) return prepCache[key];

    var tone = new Float32Array(256);
    for (var v = 0; v < 256; v++) {
      var x = v / 255;
      var den = Math.max(0.004, x);
      tone[v] = curveY(x, filter) / den;
    }
    var P = {
      f: filter,
      tone: tone,
      exGain: exGain,
      wb: wb,
      sat: filter.sat,
      vib: filter.vib,
      sky: filter.sky,
      green: filter.green,
      warm: filter.warm,
      temp: filter.temp,
      tint: filter.tint,
      sh: filter.shadow,
      hi: filter.high,
      fade: filter.fade,
      vig: (filter.vig || 0) * (opt.vignetteMul == null ? 1 : opt.vignetteMul),
      grain: filter.grain || 0
    };
    if (Object.keys(prepCache).length > 40) prepCache = {};
    prepCache[key] = P;
    return P;
  }

  /* ── 그레인 노이즈 타일 ─────────────────────────────── */
  var NOISE = null;
  function noiseTile() {
    if (NOISE) return NOISE;
    NOISE = new Float32Array(256 * 256);
    var s = 0x9e3779b9;
    for (var i = 0; i < NOISE.length; i++) {
      s = (s * 1664525 + 1013904223) & 0xffffffff;
      NOISE[i] = ((s >>> 8) & 255) / 255 - 0.5;
    }
    return NOISE;
  }

  /* ── 픽셀 파이프라인 ─────────────────────────────────
     data: Uint8ClampedArray(RGBA), W×H. 원본 배열을 그 자리에서 바꿉니다. */
  function apply(data, W, H, P) {
    var tone = P.tone;
    var wR = P.wb[0], wG = P.wb[1], wB = P.wb[2];
    var ex = P.exGain;
    var sat = P.sat, vib = P.vib;
    var sky = P.sky, green = P.green, warm = P.warm;
    var tR = 1 + P.temp * 0.18, tB = 1 - P.temp * 0.20;
    var tG = 1 - P.tint * 0.12, tRB = 1 + P.tint * 0.03;
    var shR = P.sh[0], shG = P.sh[1], shB = P.sh[2];
    var hiR = P.hi[0], hiG = P.hi[1], hiB = P.hi[2];
    var fade = P.fade, vig = P.vig, grain = P.grain;
    var noise = grain > 0 ? noiseTile() : null;

    /* 비네팅용 열 가중치 */
    var cx = (W - 1) / 2, cy = (H - 1) / 2;
    var maxR = Math.sqrt(cx * cx + cy * cy) || 1;
    var vx2 = new Float32Array(W);
    var gx = new Int32Array(W);
    for (var x = 0; x < W; x++) {
      var dx = (x - cx) / maxR;
      vx2[x] = dx * dx;
      gx[x] = x & 255;
    }

    var p = 0;
    for (var y = 0; y < H; y++) {
      var dy = (y - cy) / maxR;
      var vy2 = dy * dy;
      var gy = (y & 255) << 8;
      for (var xx = 0; xx < W; xx++, p += 4) {
        var r = data[p] * 0.00392157, g = data[p + 1] * 0.00392157, b = data[p + 2] * 0.00392157;

        /* 1) 소프트웨어 노출 · 화이트밸런스 */
        r *= ex * wR; g *= ex * wG; b *= ex * wB;

        /* 2) 휘도 톤 커브 (색은 비율로 유지) */
        var Y = 0.299 * r + 0.587 * g + 0.114 * b;
        var Yc = Y < 0 ? 0 : Y > 1 ? 1 : Y;
        var gain = tone[(Yc * 255) | 0];
        r *= gain; g *= gain; b *= gain;

        /* 3) 채도 + 생동감 */
        var mx = r > g ? (r > b ? r : b) : (g > b ? g : b);
        var mn = r < g ? (r < b ? r : b) : (g < b ? g : b);
        var chroma = mx - mn;
        if (chroma > 1) chroma = 1;
        var amt = sat * (1 + vib * (1 - chroma) * 0.9);

        /* 4) 하늘·녹음·단풍 선택 채도 */
        var y2 = 0.299 * r + 0.587 * g + 0.114 * b;
        if (sky !== 1) {
          var sw = (b - r) * 2.0;
          if (sw > 0) { if (sw > 1) sw = 1; amt *= 1 + (sky - 1) * sw; }
        }
        if (green !== 1) {
          var gw = (g - r) * 2.0 + (g - b) * 1.0;
          if (gw > 0) { if (gw > 1) gw = 1; amt *= 1 + (green - 1) * gw; }
        }
        if (warm !== 1) {
          var ww = (r - b) * 1.8 + (r - g) * 1.2;
          if (ww > 0) { if (ww > 1) ww = 1; amt *= 1 + (warm - 1) * ww; }
        }
        r = y2 + (r - y2) * amt;
        g = y2 + (g - y2) * amt;
        b = y2 + (b - y2) * amt;

        /* 5) 색온도 · 틴트 */
        r *= tR * tRB; g *= tG; b *= tB * tRB;

        /* 6) 그림자 · 하이라이트 색조 */
        var Yt = 0.299 * r + 0.587 * g + 0.114 * b;
        if (Yt < 0) Yt = 0; else if (Yt > 1) Yt = 1;
        var sw2 = (1 - Yt) * (1 - Yt), hw2 = Yt * Yt;
        r += shR * sw2 + hiR * hw2;
        g += shG * sw2 + hiG * hw2;
        b += shB * sw2 + hiB * hw2;

        /* 7) 파스텔 페이드 */
        if (fade) {
          r = r * (1 - fade) + (0.42 + r * 0.50) * fade;
          g = g * (1 - fade) + (0.42 + g * 0.50) * fade;
          b = b * (1 - fade) + (0.42 + b * 0.50) * fade;
        }

        /* 8) 클램프 · 비네팅 */
        if (r < 0) r = 0; else if (r > 1) r = 1;
        if (g < 0) g = 0; else if (g > 1) g = 1;
        if (b < 0) b = 0; else if (b > 1) b = 1;
        if (vig) {
          var vf = 1 - vig * (vx2[xx] + vy2);
          if (vf < 0) vf = 0;
          r *= vf; g *= vf; b *= vf;
        }

        /* 9) 그레인 (중간 계조에서 가장 강하게) */
        if (noise) {
          var mid = 4 * Yt * (1 - Yt);
          var n = noise[gy | gx[xx]] * grain * (0.5 + mid);
          r += n; g += n; b += n;
        }

        data[p] = r * 255; data[p + 1] = g * 255; data[p + 2] = b * 255; data[p + 3] = 255;
      }
    }
  }

  /* ── 작은 썸네일용 (현상실·스와치) ─────────────────── */
  function renderThumb(srcCanvas, filter, w, h, opt) {
    var cv = document.createElement('canvas');
    cv.width = w; cv.height = h;
    var ctx = cv.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(srcCanvas, 0, 0, w, h);
    var img = ctx.getImageData(0, 0, w, h);
    apply(img.data, w, h, prepare(filter, opt));
    ctx.putImageData(img, 0, 0);
    return cv;
  }

  global.YWLC_FILTERS = FILTERS;
  global.YWLC_FILTER_BY_ID = BY_ID;
  global.YWLC_ENGINE = {
    version: '1.0.0',
    prepare: prepare,
    apply: apply,
    renderThumb: renderThumb,
    kelvinRGB: kelvinRGB,
    kelvinGains: kelvinGains,
    exposureGain: exposureGain,
    curveY: curveY
  };
})(window);
