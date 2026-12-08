/* YW바둑 AI 워커 — 화면이 멈추지 않도록 별도 스레드에서 생각합니다. */
/* eslint-disable no-restricted-globals */
importScripts('baduk-ai.js');

var seq = 0;

self.onmessage = function (ev) {
  var data = ev.data || {};
  var id = data.id || (++seq);
  try {
    var out = self.YWBadukAI.think(data);
    self.postMessage({ id: id, move: out.move, info: out.info });
  } catch (err) {
    self.postMessage({ id: id, move: -1, info: { error: String(err && err.message || err) } });
  }
};
