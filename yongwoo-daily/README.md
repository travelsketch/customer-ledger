# 예전 YW매일일정표 주소

**YW매일일정표는 `YW일정표2.0`으로 통합되었습니다.**

- 새 주소: <https://travelsketch.github.io/customer-ledger/yongwoo-schedule/>
- 이 주소로 들어오면 새 앱으로 자동 이동합니다(`index.html`).
- 일정·체크·루틴·사진·파일은 지우지 않고 그대로 새 앱이 이어받습니다
  (같은 주소 공간의 `localStorage`·`IndexedDB` 를 새 앱이 읽습니다).
- 예전 서비스 워커는 새 `sw.js` 가 스스로 정리하고 새 앱으로 보냅니다.
- `manifest.json` 의 `start_url`·`scope` 도 새 앱을 가리키게 바꾸었습니다(예전 홈 화면 아이콘으로 열어도 새 앱으로 갑니다).

새 앱의 설명은 `../yongwoo-schedule/README.md` 를 보세요.
