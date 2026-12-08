/* ══════════════════════════════════════════════════════════════════════
   YW프롬프트카메라 — Gemini 이미지 변환  v1.0.0
   - YW 앱들이 함께 쓰는 열쇠(localStorage['ywGeminiApiKey.v1'])를 그대로 읽습니다.
   - 사진 한 장(JPEG) + 프롬프트를 Gemini 이미지 생성 API로 보내 변환 이미지를 받습니다.
   - 모델이 없거나(404) 막히면 다음 모델로 넘어가고, 모두 실패하면 앱이 로컬 스케치로 대신합니다.
   ══════════════════════════════════════════════════════════════════════ */
(function (global) {
  'use strict';

  var VERSION = '1.0.0';
  var K_KEY = 'ywGeminiApiKey.v1';
  var API = 'https://generativelanguage.googleapis.com/v1beta/models/';

  /* 브리프 지정 모델을 먼저, 2026-12 현재 쓰이는 이미지 모델을 뒤에 둡니다. */
  var MODELS = [
    'gemini-2.5-flash-image',
    'gemini-2.0-flash-exp-image-generation',
    'gemini-3.1-flash-image',
    'gemini-nano-banana-2.1'
  ];

  var INSTRUCTION =
    '이 사진의 실제 배경 구도·사물·원근감을 그대로 유지하면서 다음 프롬프트를 배경에 맞게 자연스럽게 반영해 이미지를 변환해 줘. ' +
    '사진에 없는 큰 사물로 장면을 바꾸지 말고, 원래의 지평선과 사진 비율을 유지해 줘. ' +
    '사진 속 사람의 얼굴과 표정은 바꾸지 마.';

  function lsGet(k) {
    try { return localStorage.getItem(k) || ''; } catch (e) { return ''; }
  }
  function lsSet(k, v) {
    try { localStorage.setItem(k, v); return true; } catch (e) { return false; }
  }
  function lsDel(k) {
    try { localStorage.removeItem(k); } catch (e) {}
  }

  function getKey() { return String(lsGet(K_KEY) || '').trim(); }
  function hasKey() { return !!getKey(); }
  function setKey(k) {
    k = String(k || '').trim();
    if (k) lsSet(K_KEY, k); else lsDel(K_KEY);
    return k;
  }
  function clearKey() { lsDel(K_KEY); }
  function maskKey(k) {
    k = k == null ? getKey() : String(k);
    if (!k) return '';
    if (k.length < 12) return k.slice(0, 2) + '••••';
    return k.slice(0, 6) + '••••••' + k.slice(-4);
  }

  /* 사진을 Gemini에 보낼 만한 크기로 (긴 변 1024px, JPEG) */
  function jpegBase64(src, maxEdge, quality) {
    var w = src.width, h = src.height;
    var s = Math.min(1, (maxEdge || 1024) / Math.max(w, h));
    var c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(w * s));
    c.height = Math.max(1, Math.round(h * s));
    var x = c.getContext('2d');
    x.imageSmoothingEnabled = true;
    x.imageSmoothingQuality = 'high';
    x.fillStyle = '#ffffff';
    x.fillRect(0, 0, c.width, c.height);
    x.drawImage(src, 0, 0, c.width, c.height);
    var url = c.toDataURL('image/jpeg', quality || 0.9);
    return url.split(',')[1] || '';
  }

  function errOf(status, body) {
    var msg = '';
    try {
      var j = JSON.parse(body);
      msg = (j.error && (j.error.message || j.error.status)) || '';
    } catch (e) {
      msg = String(body || '').slice(0, 120);
    }
    var e = new Error(msg || ('HTTP ' + status));
    e.status = status;
    return e;
  }

  function friendly(e) {
    if (!e) return '알 수 없는 오류';
    if (e.name === 'AbortError') return '시간이 너무 오래 걸려 멈췄어요';
    if (e.status === 400 && /API key|key not valid|invalid/i.test(e.message || '')) return 'API 키가 올바르지 않아요';
    if (e.status === 401 || e.status === 403) return 'API 키 권한이 없어요';
    if (e.status === 429) return '요청이 잠시 몰렸어요 (한도 초과)';
    if (e.status === 404) return '이 모델을 쓸 수 없어요';
    if (e.status >= 500) return 'Google 서버가 잠시 응답하지 않아요';
    if (/Failed to fetch|NetworkError|network/i.test(e.message || '')) return '네트워크에 연결하지 못했어요';
    return (e.message || '오류').slice(0, 90);
  }

  function post(model, key, body, signal) {
    return fetch(API + model + ':generateContent?key=' + encodeURIComponent(key), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: signal
    }).then(function (res) {
      return res.text().then(function (txt) {
        if (!res.ok) throw errOf(res.status, txt);
        var j;
        try { j = JSON.parse(txt); } catch (e) { throw new Error('응답을 읽지 못했어요'); }
        if (j.promptFeedback && j.promptFeedback.blockReason) {
          var be = new Error('요청이 안전 정책으로 막혔어요 (' + j.promptFeedback.blockReason + ')');
          be.status = 451;
          throw be;
        }
        var cand = j.candidates && j.candidates[0];
        var parts = (cand && cand.content && cand.content.parts) || [];
        var text = '';
        for (var i = 0; i < parts.length; i++) {
          var p = parts[i];
          if (p.inlineData && p.inlineData.data) {
            var mime = p.inlineData.mimeType || 'image/png';
            return {
              dataUrl: 'data:' + mime + ';base64,' + p.inlineData.data,
              model: model,
              text: text
            };
          }
          if (p.inline_data && p.inline_data.data) {
            var mime2 = p.inline_data.mime_type || 'image/png';
            return { dataUrl: 'data:' + mime2 + ';base64,' + p.inline_data.data, model: model, text: text };
          }
          if (p.text) text += p.text;
        }
        var ne = new Error(cand && cand.finishReason === 'SAFETY' ? '안전 정책으로 그림을 만들지 못했어요' : '그림이 응답에 들어 있지 않아요');
        ne.status = 422;
        throw ne;
      });
    });
  }

  /**
   * 사진을 프롬프트대로 변환합니다.
   * @param {Object} o {canvas, prompt, onModel(model, index), signal}
   * @returns {Promise<{dataUrl, model, text}>}
   */
  function generate(o) {
    o = o || {};
    var key = getKey();
    if (!key) {
      var e0 = new Error('Gemini API 키가 없습니다');
      e0.code = 'no_key';
      return Promise.reject(e0);
    }
    var b64 = jpegBase64(o.canvas, o.maxEdge || 1024, 0.9);
    var body = {
      contents: [{
        role: 'user',
        parts: [
          { text: INSTRUCTION + '\n\n[프롬프트]\n' + String(o.prompt || '').trim() },
          { inlineData: { mimeType: 'image/jpeg', data: b64 } }
        ]
      }],
      generationConfig: { responseModalities: ['IMAGE', 'TEXT'] }
    };
    var models = (o.models && o.models.length) ? o.models : MODELS;
    var i = 0;
    var lastErr = null;

    function next() {
      if (i >= models.length) return Promise.reject(lastErr || new Error('변환에 실패했어요'));
      var model = models[i++];
      if (o.onModel) { try { o.onModel(model, i - 1); } catch (e) {} }
      return post(model, key, body, o.signal).catch(function (err) {
        lastErr = err;
        /* 모델이 없거나 이 모델로는 안 되는 경우 다음 모델로 */
        if (err.status === 404 || err.status === 400 || err.status === 422) {
          if (err.status === 400 && /API key|key not valid|invalid/i.test(err.message || '')) throw err;
          if (err.status === 400 && /safety|blocked/i.test(err.message || '')) throw err;
          return next();
        }
        if (err.status === 451) throw err;
        if (err.status === 403 || err.status === 429) throw err;
        throw err;
      });
    }
    return next();
  }

  global.YWPC_AI = {
    version: VERSION,
    MODELS: MODELS.slice(),
    INSTRUCTION: INSTRUCTION,
    getKey: getKey,
    hasKey: hasKey,
    setKey: setKey,
    clearKey: clearKey,
    maskKey: maskKey,
    jpegBase64: jpegBase64,
    generate: generate,
    friendly: friendly
  };
})(window);
