/* ══════════════════════════════════════════════════════════════════════
   YW모노카메라 — 80~90년대 흑백 필름 10종 + 인물 전용 3종 정의
   각 필름은 RGB 채널 감도(w), 톤 커브(k·gamma·lift·rolloff), 미세 토닝
   (toneS 암부 / toneH 명부), 그레인(강도·입자 크기), 비네팅을가집니다.
   값은 0~1(또는 0~255) 단위이며 bwcam-app.js 의 픽셀 처리기가 그대로 씁니다.
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var FILMS = [
    {
      id: 'trix400',
      name: 'Tri-X 400',
      meta: '1980s · 코닥 · 보도 클래식',
      desc: '80년대 보도 사진의 클래식. 굵은 그레인과 단단한 콘트라스트로 현장의 공기를 거칠게 담습니다.',
      traits: { contrast: '높음', grain: '굵음', best: '거리·보도·인물' },
      iso: 400, shutter: '1/125', aperture: 'F2.0',
      w: [0.30, 0.55, 0.15],
      black: 0.02, white: 0.98, k: 0.55, gamma: 0.95, lift: 0.0, rolloff: 0.22,
      toneS: [0, 0, 0], toneH: [1, 0.5, -1],
      grain: 24, gsize: 1.5, vig: 0.38
    },
    {
      id: 'hp5',
      name: 'Ilford HP5 Plus',
      meta: '1990s · 일포드 · 스트리트 표준',
      desc: '90년대 스트리트의 표준. 부드러운 중간 계조와 넓은 관용도로 어떤 빛에서도 안정적입니다.',
      traits: { contrast: '보통', grain: '보통', best: '거리·스냅·실내' },
      iso: 400, shutter: '1/125', aperture: 'F2.8',
      w: [0.32, 0.54, 0.14],
      black: 0.0, white: 1.0, k: 0.36, gamma: 1.03, lift: 0.015, rolloff: 0.38,
      toneS: [0, 0.5, 0.5], toneH: [1, 1, 0],
      grain: 16, gsize: 1.15, vig: 0.24
    },
    {
      id: 'tmax100',
      name: 'T-Max 100',
      meta: '1980s 후반 · 코닥 · T-그레인',
      desc: '80년대 후반의 T-그레인. 극도로 고운 입자와 날카로운 선예도로 정물과 풍경에 어울립니다.',
      traits: { contrast: '높음', grain: '아주 고움', best: '풍경·정물·건축' },
      iso: 100, shutter: '1/250', aperture: 'F5.6',
      w: [0.30, 0.59, 0.11],
      black: 0.01, white: 0.99, k: 0.50, gamma: 0.97, lift: 0.0, rolloff: 0.18,
      toneS: [0, 0, 0], toneH: [0, 0.5, 1],
      grain: 6, gsize: 0.7, vig: 0.18
    },
    {
      id: 'neopan400',
      name: 'Neopan 400',
      meta: '1990s · 후지 · 일본 스냅',
      desc: '90년대 일본 스냅의 감각. 투명한 하이라이트와 매끈한 암부로 맑은 분위기를 만듭니다.',
      traits: { contrast: '보통', grain: '보통', best: '인물·일상·카페' },
      iso: 400, shutter: '1/125', aperture: 'F2.8',
      w: [0.33, 0.52, 0.15],
      black: 0.0, white: 1.0, k: 0.32, gamma: 1.05, lift: 0.03, rolloff: 0.48,
      toneS: [-1, 0, 2], toneH: [0, 1, 1],
      grain: 12, gsize: 1.0, vig: 0.22
    },
    {
      id: 'apx100',
      name: 'Agfa APX 100',
      meta: '1980s~90s · 아그파 · 유럽 은염',
      desc: '유럽 클래식 은염의 톤. 차분한 계조와 깊이 있는 암부로 인물 사진에 잘 맞습니다.',
      traits: { contrast: '보통', grain: '고움', best: '인물·실내·정물' },
      iso: 100, shutter: '1/250', aperture: 'F5.6',
      w: [0.35, 0.50, 0.15],
      black: 0.0, white: 1.0, k: 0.46, gamma: 1.08, lift: 0.01, rolloff: 0.30,
      toneS: [0, 1, 0], toneH: [2, 1, -2],
      grain: 9, gsize: 0.9, vig: 0.26
    },
    {
      id: 'noir90',
      name: '90s Noir (+2 Push)',
      meta: '1990s · 증감 현상 · 하이 콘트라스트',
      desc: '증감 현상한 하이 콘트라스트. 강렬한 명암과 거친 입자로 밤거리와 그림자를 강조합니다.',
      traits: { contrast: '매우 높음', grain: '매우 굵음', best: '야경·그림자·실루엣' },
      iso: 400, shutter: '1/500', aperture: 'F8.0', push: '+2',
      w: [0.28, 0.50, 0.22],
      black: 0.06, white: 0.96, k: 0.82, gamma: 0.84, lift: 0.0, rolloff: 0.06,
      toneS: [0, 0, 1], toneH: [2, 2, 2],
      grain: 32, gsize: 1.9, vig: 0.58
    },
    {
      id: 'newsprint',
      name: '80s Newsprint',
      meta: '1980s · 신문 인쇄 · 다큐 톤',
      desc: '80년대 신문·다큐멘터리 인쇄 톤. 매트한 검정과 살짝 바랜 하이라이트가 종이 질감을 냅니다.',
      traits: { contrast: '높음', grain: '굵음', best: '다큐·기록·거리' },
      iso: 400, shutter: '1/125', aperture: 'F4.0',
      w: [0.34, 0.52, 0.14],
      black: 0.03, white: 0.94, k: 0.62, gamma: 1.14, lift: 0.10, rolloff: 0.55,
      toneS: [1, 1, 0], toneH: [6, 3, -6],
      grain: 27, gsize: 1.7, vig: 0.16
    },
    {
      id: 'ortho80',
      name: 'Ortho 80s',
      meta: '1980s · 정색성 · 청감성 필름',
      desc: '청감성 정색성 필름. 적색을 눌러 하늘과 인물의 질감을 또렷하게 살립니다.',
      traits: { contrast: '높음', grain: '보통', best: '하늘·구름·풍경' },
      iso: 80, shutter: '1/250', aperture: 'F8.0',
      w: [0.06, 0.42, 0.52],
      black: 0.01, white: 0.99, k: 0.58, gamma: 1.0, lift: 0.0, rolloff: 0.20,
      toneS: [0, 1, 2], toneH: [0, 1, 2],
      grain: 18, gsize: 1.25, vig: 0.30
    },
    {
      id: 'warmsilver',
      name: 'Warm Silver 90s',
      meta: '1990s · 암실 · 셀레늄 웜톤',
      desc: '90년대 암실의 웜톤 은염. 셀레늄·약세피아의 따뜻한 빛이 감도는 흑백입니다.',
      traits: { contrast: '보통', grain: '고움', best: '인물·가족·실내' },
      iso: 100, shutter: '1/125', aperture: 'F2.8',
      w: [0.31, 0.54, 0.15],
      black: 0.0, white: 1.0, k: 0.42, gamma: 1.06, lift: 0.02, rolloff: 0.35,
      toneS: [4, 1, -3], toneH: [9, 4, -7],
      grain: 11, gsize: 1.0, vig: 0.32
    },
    {
      id: 'snap90',
      name: '90s Snap B&W',
      meta: '1990s · 일회용 카메라 · 추억 스냅',
      desc: '90년대 일회용 흑백 스냅. 들뜬 암부와 자연스러운 비네팅, 추억의 거친 입자입니다.',
      traits: { contrast: '낮음', grain: '굵음', best: '친구·여행·기념' },
      iso: 400, shutter: '1/125', aperture: 'F4.0',
      w: [0.33, 0.52, 0.15],
      black: 0.0, white: 1.0, k: 0.34, gamma: 1.11, lift: 0.12, rolloff: 0.42,
      toneS: [-2, 0, 3], toneH: [2, 1, -2],
      grain: 21, gsize: 1.55, vig: 0.46
    },
    {
      id: 'portraitSoft',
      name: 'Portrait Soft',
      meta: '인물 전용 · 자연광 포트레이트',
      desc: '적색·주황 피부 톤을 밝게 살리고 하이라이트를 부드럽게 눌러, 잡티 없이 맑은 피부로 담습니다.',
      traits: { contrast: '낮음', grain: '아주 고움', best: '야외·자연광 인물' },
      portrait: true,
      iso: 160, shutter: '1/250', aperture: 'F2.0',
      w: [0.42, 0.46, 0.12],
      black: 0.0, white: 0.99, k: 0.32, gamma: 1.05, lift: 0.04, rolloff: 0.50,
      toneS: [1, 0, 1], toneH: [3, 1, -2],
      grain: 8, gsize: 0.9, vig: 0.20
    },
    {
      id: 'studioClassic',
      name: 'Studio Classic',
      meta: '인물 전용 · 90년대 스튜디오 중형',
      desc: '90년대 스튜디오 중형 흑백의 감성. 깨끗한 중간 계조와 입체적인 눈동자·윤곽 대비를 냅니다.',
      traits: { contrast: '보통', grain: '아주 고움', best: '스튜디오·증명·가족' },
      portrait: true,
      iso: 100, shutter: '1/125', aperture: 'F5.6',
      w: [0.42, 0.46, 0.12],
      black: 0.01, white: 0.99, k: 0.44, gamma: 1.0, lift: 0.0, rolloff: 0.30,
      toneS: [1, 1, 1], toneH: [2, 2, 1],
      grain: 7, gsize: 0.8, vig: 0.26
    },
    {
      id: 'portraitDeep',
      name: 'Portrait Deep',
      meta: '인물 전용 · 웜그레이 포트레이트',
      desc: '차분하고 깊이 있는 웜그레이 암부와 은은한 비네팅으로 시선을 인물에 모으는 감성 포트레이트.',
      traits: { contrast: '높음', grain: '고움', best: '실내·감성·흑백 인물' },
      portrait: true,
      iso: 200, shutter: '1/160', aperture: 'F2.8',
      w: [0.44, 0.44, 0.12],
      black: 0.02, white: 0.97, k: 0.50, gamma: 1.03, lift: 0.05, rolloff: 0.50,
      toneS: [5, 2, -2], toneH: [4, 2, -3],
      grain: 10, gsize: 1.0, vig: 0.42
    },

    /* ── 수묵 3종 — 먹선·한지 결·번짐을 캔버스에서 직접 그립니다 ── */
    {
      id: 'sumiDamo',
      name: '담묵 화선지',
      kind: 'sumi',
      meta: '수묵 · 담묵 화선지 · 여백의 미',
      desc: '옅고 맑은 먹물 농담과 은은한 한지 결. 여백이 살아 있는 동양화 같은 흑백입니다.',
      traits: { contrast: '낮음', grain: '한지 결', best: '풍경·여백·정물' },
      iso: 100, shutter: '1/60', aperture: 'F5.6',
      w: [0.32, 0.55, 0.13],
      black: 0.02, white: 0.99, k: 0.24, gamma: 1.10, lift: 0.07, rolloff: 0.45,
      toneS: [2, 2, 1], toneH: [3, 3, 2],
      grain: 5, gsize: 1.0, vig: 0.16,
      paint: {
        blur: 9, ink: 0.62, inkGamma: 1.25, toneLo: 0.38, toneHi: 0.82,
        lineGain: 2.20, lineThr: 0.04, lineWeight: 0.60, rim: 0.15,
        paper: 0.55, paperScale: 13, inkTone: [34, 35, 40], paperTone: [249, 245, 234]
      }
    },
    {
      id: 'sumiJinmuk',
      name: '진묵 산수',
      kind: 'sumi',
      meta: '수묵 · 진묵 산수 · 힘 있는 먹선',
      desc: '굵고 선명한 먹선 윤곽과 깊은 농묵 대비. 힘 있는 산수화의 무게를 종이에 담습니다.',
      traits: { contrast: '높음', grain: '거침', best: '산·건축·질감' },
      iso: 200, shutter: '1/125', aperture: 'F11',
      w: [0.33, 0.53, 0.14],
      black: 0.01, white: 0.99, k: 0.55, gamma: 0.92, lift: 0.0, rolloff: 0.18,
      toneS: [1, 1, 2], toneH: [2, 2, 3],
      grain: 8, gsize: 1.3, vig: 0.30,
      paint: {
        blur: 4, ink: 0.90, inkGamma: 0.85, toneLo: 0.52, toneHi: 0.88,
        lineGain: 3.20, lineThr: 0.02, lineWeight: 1.10, rim: 0.25,
        paper: 0.30, paperScale: 16, inkTone: [12, 13, 16], paperTone: [246, 242, 231]
      }
    },
    {
      id: 'sumiBal',
      name: '발묵 번짐',
      kind: 'sumi',
      meta: '수묵 · 발묵 · 젖은 먹의 번짐',
      desc: '물기 머금은 먹이 스며들 듯 부드럽게 번지는 감성 수묵. 젖은 테두리와 몽글한 농담이 살아납니다.',
      traits: { contrast: '보통', grain: '번짐', best: '인물·꽃·실내' },
      iso: 400, shutter: '1/30', aperture: 'F4.0',
      w: [0.32, 0.54, 0.14],
      black: 0.02, white: 1.0, k: 0.30, gamma: 1.02, lift: 0.05, rolloff: 0.50,
      toneS: [3, 3, 2], toneH: [4, 4, 3],
      grain: 5, gsize: 1.1, vig: 0.22,
      paint: {
        blur: 16, ink: 0.78, inkGamma: 1.05, toneLo: 0.34, toneHi: 0.92,
        lineGain: 1.60, lineThr: 0.05, lineWeight: 0.45, rim: 1.10,
        paper: 0.50, paperScale: 10, inkTone: [32, 33, 38], paperTone: [248, 244, 233]
      }
    },

    /* ── 수채화 3종 — 수채지 결·색면 단순화·번짐 ── */
    {
      id: 'monoWash',
      name: '모노 수채',
      kind: 'watercolor',
      meta: '수채화 · 무채색 · 수채지 결',
      desc: '무채색 흑백 수채화. 투명한 회색 물감이 번지고 수채지의 오돌토돌한 결이 살아 있습니다.',
      traits: { contrast: '보통', grain: '수채지', best: '풍경·정물·인물' },
      iso: 100, shutter: '1/90', aperture: 'F5.6',
      w: [0.34, 0.52, 0.14],
      black: 0.0, white: 1.0, k: 0.30, gamma: 1.05, lift: 0.05, rolloff: 0.42,
      toneS: [0, 1, 2], toneH: [1, 1, 2],
      grain: 4, gsize: 1.0, vig: 0.18,
      paint: {
        wash: 3, mix: 0.46, poster: 18, edges: 0.60, edgeThr: 0.022, edgeGain: 3.40, line: 0.68, lineThr: 8,
        paper: 0.55, paperScale: 15, sat: 0, tint: [1.0, 1.0, 1.02], lift: 0.20, gran: 0.30
      }
    },
    {
      id: 'paleWash',
      name: '담채 수채',
      kind: 'watercolor',
      meta: '수채화 · 담채 · 은은한 색감',
      desc: '은은하고 맑은 저채도 색감이 살짝 감도는 서정적 담채 수채화. 물빛처럼 투명합니다.',
      traits: { contrast: '낮음', grain: '수채지', best: '꽃·아이·여행' },
      iso: 160, shutter: '1/125', aperture: 'F4.0',
      w: [0.32, 0.55, 0.13],
      black: 0.0, white: 1.0, k: 0.26, gamma: 1.06, lift: 0.06, rolloff: 0.45,
      toneS: [2, 1, 1], toneH: [3, 2, 0],
      grain: 4, gsize: 0.9, vig: 0.16,
      paint: {
        wash: 3, mix: 0.50, poster: 17, edges: 0.55, edgeThr: 0.026, edgeGain: 3.00, line: 0.62, lineThr: 8,
        paper: 0.50, paperScale: 13, sat: 0.34, tint: [1.04, 1.0, 0.96], lift: 0.19, gran: 0.28
      }
    },
    {
      id: 'vividWash',
      name: '비비드 수채',
      kind: 'watercolor',
      meta: '수채화 · 비비드 · 회화풍 색면',
      desc: '물감의 맑은 색감과 부드러운 윤곽 번짐이 살아나는 회화풍 수채화. 색면이 시원하게 쌓입니다.',
      traits: { contrast: '높음', grain: '수채지', best: '시장·바다·여행' },
      iso: 200, shutter: '1/160', aperture: 'F8.0',
      w: [0.30, 0.55, 0.15],
      black: 0.0, white: 0.99, k: 0.42, gamma: 1.0, lift: 0.02, rolloff: 0.32,
      toneS: [0, 0, 1], toneH: [2, 1, 0],
      grain: 5, gsize: 1.0, vig: 0.24,
      paint: {
        wash: 2, mix: 0.40, poster: 15, edges: 0.62, edgeThr: 0.022, edgeGain: 3.60, line: 0.72, lineThr: 7,
        paper: 0.42, paperScale: 12, sat: 1.34, tint: [1.0, 1.0, 1.0], lift: 0.14, gran: 0.32
      }
    }
  ];

  global.YWBW_FILMS = FILMS;
  global.YWBW_FILM_BY_ID = function (id) {
    for (var i = 0; i < FILMS.length; i++) if (FILMS[i].id === id) return FILMS[i];
    return FILMS[0];
  };
})(window);
