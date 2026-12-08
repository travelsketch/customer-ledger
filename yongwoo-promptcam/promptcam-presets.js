/* ══════════════════════════════════════════════════════════════════════
   YW프롬프트카메라 — 프리셋 · 태그  v1.0.0
   - 1번 '상상 스케치북 전환'은 사용자가 보낸 그림(부산 해안 산책로,
     위는 맑은 애니풍 실사 · 아래는 흑백 펜 손그림)을 분석해 만든 기본값입니다.
   - prompt: Gemini 로 그대로 보내는 한국어 지시문
   - style : 기기 안 로컬 엔진이 고르는 그림 방식
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var PRESETS = [
    {
      id: 'sketchbook',
      name: '상상 스케치북 전환',
      short: '스케치북',
      emoji: '✏️',
      sub: 'Reality → Sketch',
      tagline: '위는 맑은 실사, 아래는 흑백 손그림',
      accent: '#f0c674',
      style: 'sketchbook',
      prompt:
        '사진 속 실제 배경(하늘·바다·건물·길·담장 등)의 원근감과 지평선·길 라인은 화면 위쪽 60%에서 선명하고 맑은 애니메이션풍 실사 색감 그대로 유지해 줘. ' +
        '화면 아래쪽 40%로 내려오면서 물결·길·벽면이 종이 위에 그린 흑백 펜·연필 손그림 스케치로 자연스럽게 녹아내리는 두 겹의 세계(Reality-to-Sketch Transition)로 만들어 줘. ' +
        '아래 스케치 부분에는 배경의 길·바다·담장 형태를 이어받은 흑백 펜화 선, 물결이 넘쳐 종이로 떨어지는 듯한 물방울과 물고기 스케치, 구름·종이비행기·사다리·망원경·낚시하는 작은 캐릭터를 넣어 줘. ' +
        '크림색 종이 질감과 연필 기운, 손으로 그린 듯 삐뚤빼뚤한 선을 살리고 여백을 넉넉히 남겨 줘. 두 세계가 만나는 경계는 물이 스며들 듯 부드럽게 이어 줘.'
    },
    {
      id: 'postcard',
      name: '수채화 엽서',
      short: '수채화',
      emoji: '💌',
      sub: 'Watercolor Postcard',
      tagline: '따뜻한 물감과 흰 여백의 엽서',
      accent: '#f2a7a0',
      style: 'postcard',
      prompt:
        '사진을 따뜻한 수채화 엽서 일러스트로 바꿔 줘. 실제 배경의 구도와 원근감은 그대로 유지하고, 물감이 번지고 종이가 살짝 비치는 수채화 질감, 파스텔빛 색감, 부드러운 빛을 넣어 줘. ' +
        '둘레에 흰 여백 테두리를 두고 오른쪽 위에 작은 우표 모양, 아래쪽 여백에 손글씨 느낌의 짧은 문구를 넣어 진짜 엽서처럼 만들어 줘.'
    },
    {
      id: 'ghibli',
      name: '지브리풍 맑은 낮',
      short: '지브리',
      emoji: '🌤',
      sub: 'Clear Anime Day',
      tagline: '뭉게구름과 반짝이는 물빛',
      accent: '#8fd694',
      style: 'ghibli',
      prompt:
        '지브리 애니메이션 배경처럼 맑고 따뜻한 손그림풍으로 바꿔 줘. 사진의 구도·건물·길·지평선은 그대로 두고, 뭉게구름과 파란 하늘, 부드러운 햇빛과 반짝이는 물빛, 채도 높은 풀과 나무, 정갈한 손맛이 느껴지는 배경화를 만들어 줘. ' +
        '사람이 있으면 얼굴과 표정은 바꾸지 말고 배경만 그림체로 바꿔 줘.'
    },
    {
      id: 'sumi',
      name: '비 오는 날 수묵화',
      short: '수묵화',
      emoji: '🌧',
      sub: 'Rain Ink Wash',
      tagline: '먹빛과 젖은 화선지',
      accent: '#9aa7b4',
      style: 'sumi',
      prompt:
        '비 오는 날의 한국 수묵화로 바꿔 줘. 사진의 구도를 유지하면서 먹의 농담으로 표현하고, 화선지에 번지는 먹, 젖은 종이, 빗줄기와 물안개, 흐린 하늘을 넣어 줘. ' +
        '색은 거의 쓰지 말고 먹빛과 종이색만으로 차분하게, 여백을 넉넉히 남겨 줘.'
    },
    {
      id: 'citypop',
      name: '80년대 레트로 시티팝',
      short: '시티팝',
      emoji: '🌆',
      sub: '1980s City Pop',
      tagline: '보라·자홍 노을과 네온',
      accent: '#c084fc',
      style: 'citypop',
      prompt:
        '1980년대 시티팝 앨범 커버 같은 레트로 일러스트로 바꿔 줘. 사진의 건물과 길 구도는 유지하고, 보라·자홍·주황으로 물든 노을 그라데이션, 네온 반사, 크롬 광택, 필름 그레인, 가로 스캔라인을 넣어 줘. ' +
        '밤의 도시가 반짝이는 듯한 몽환적인 색감으로 만들어 줘.'
    },
    {
      id: 'diorama',
      name: '미니어처 디오라마',
      short: '디오라마',
      emoji: '🏘',
      sub: 'Miniature Diorama',
      tagline: '손바닥 위 작은 모형 세계',
      accent: '#f6b26b',
      style: 'diorama',
      prompt:
        '사진을 손바닥 위에 올린 미니어처 디오라마 모형처럼 바꿔 줘. 가운데 피사체만 선명하게 두고 위아래를 얕은 심도로 흐리게(틸트시프트), 점토·플라스틱 모형 같은 질감과 또렷한 채도, 작은 조명과 그림자, 둥근 받침대를 넣어 줘. ' +
        '장난감처럼 귀엽고 정교하게 만들어 줘.'
    },
    {
      id: 'starry',
      name: '밤하늘 별빛',
      short: '별빛',
      emoji: '🌌',
      sub: 'Starry Night',
      tagline: '은하수 아래 잠든 풍경',
      accent: '#7fa9ff',
      style: 'starry',
      prompt:
        '사진의 배경을 밤하늘 별빛 아래로 바꿔 줘. 구도는 그대로 두고, 짙은 남색·보라 하늘에 은하수와 촘촘한 별, 반짝이는 별빛 반사, 은은한 달빛을 넣어 줘. ' +
        '건물·길·물가의 형태는 살리되 밤의 정취가 흐르는 환상적인 장면으로 만들어 줘.'
    },
    {
      id: 'minhwa',
      name: '한국 민화풍',
      short: '민화',
      emoji: '🎨',
      sub: 'Korean Folk Painting',
      tagline: '먹선과 오방색, 한지 질감',
      accent: '#e8c86a',
      style: 'minhwa',
      prompt:
        '한국 민화(채색화) 풍으로 바꿔 줘. 사진의 구도를 유지하고, 먹선으로 윤곽을 잡은 뒤 산·물·구름을 평면적인 채색으로 칠하고, 오방색(청·적·황·백·흑)의 은은한 색, 장식적인 구름과 물결 무늬, 한지 질감을 넣어 줘. ' +
        '여백을 살린 단정한 화면으로 만들어 줘.'
    }
  ];

  var TAGS = [
    { id: 'handdrawn', label: '손그림 전환', emoji: '✍️',
      add: '전체를 손으로 그린 흑백 펜화 느낌으로 바꿔 줘.',
      flag: 'hand' },
    { id: 'characters', label: '작은 캐릭터 추가', emoji: '🧍',
      add: '여백에 낚시하는 아이, 망원경 보는 아이 같은 작고 귀여운 캐릭터를 몇 명 그려 넣어 줘.',
      flag: 'chars' },
    { id: 'phrase', label: '한국어 손글씨 문구', emoji: '🖋',
      add: '여백에 손글씨 느낌으로 짧은 한국어 문구를 적어 줘.',
      flag: 'phrase' },
    { id: 'stars', label: '밤하늘 별빛', emoji: '✨',
      add: '하늘에 별과 은하수를 넣어 밤 분위기로 만들어 줘.',
      flag: 'stars' },
    { id: 'blossom', label: '봄 벚꽃', emoji: '🌸',
      add: '봄 벚꽃잎이 흩날리는 분홍빛 봄 분위기를 더해 줘.',
      flag: 'blossom' },
    { id: 'water', label: '물결·물방울', emoji: '💧',
      add: '물결과 물방울이 종이로 넘어오는 디테일을 넣어 줘.',
      flag: 'water' },
    { id: 'grain', label: '필름 그레인', emoji: '🎞',
      add: '따뜻한 필름 그레인과 빛바랜 색감을 더해 줘.',
      flag: 'grain' },
    { id: 'nopeople', label: '사람 지우기', emoji: '🚫',
      add: '지나가는 사람은 지우고 배경만 깔끔하게 남겨 줘.',
      flag: 'nopeople' }
  ];

  var PHRASES = [
    '파도 소리가 종이에 닿는 순간',
    '상상은 종이 위에서 자유롭게',
    '오늘도 바다는 내 편',
    '걸어온 길을 그림으로 남기다',
    '여기서 잠깐, 상상 속으로'
  ];

  function byId(id) {
    for (var i = 0; i < PRESETS.length; i++) if (PRESETS[i].id === id) return PRESETS[i];
    return PRESETS[0];
  }
  function tagById(id) {
    for (var i = 0; i < TAGS.length; i++) if (TAGS[i].id === id) return TAGS[i];
    return null;
  }

  global.YWPC_PRESETS = PRESETS;
  global.YWPC_TAGS = TAGS;
  global.YWPC_PHRASES = PHRASES;
  global.YWPC = global.YWPC || {};
  global.YWPC.presets = PRESETS;
  global.YWPC.tags = TAGS;
  global.YWPC.phrases = PHRASES;
  global.YWPC.presetById = byId;
  global.YWPC.tagById = tagById;
})(window);
