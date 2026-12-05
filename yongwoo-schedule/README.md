# YW일정표2.0

**매일 일정·업로드 루틴·상시 체크리스트**(예전 `YW매일일정표`)와
**일간·주간·월간·연간 일정표**(예전 `YW일정표`)를 **하나로 합친** 웹앱(PWA)입니다.
음력·한국 공휴일을 표시하고, 메모·사진·파일을 붙이고, A4로 인쇄·PDF 저장하고,
구글 드라이브로 PC·폰을 맞추며, **구글 캘린더와 양방향**으로 동기화합니다. (v2.0.3)

- 주소: <https://travelsketch.github.io/customer-ledger/yongwoo-schedule/>
- 예전 주소 <https://travelsketch.github.io/customer-ledger/yongwoo-daily/> 는 이 앱으로 안내합니다.

## 화면 — 위쪽 탭 다섯 개

| 탭 | 내용 |
| --- | --- |
| **매일** | 예전 YW매일일정표 화면 그대로. 월간 달력 + 선택한 날짜의 **고정 일정 · 이날의 일정 · 업로드 루틴 체크 · 그날만 할 일 · 이날 사진/영상/파일**, 그리고 날짜와 상관없는 **계속 확인해야 할 일**. 모바일 1단, PC(860px 이상)는 달력·날짜 2단 + 하단 상시 체크. |
| **일간** | 그 날의 큰 양력·음력 헤더와 일정 카드 전체 내용(메모, 사진 썸네일, 파일 칩) |
| **주간** | 일~토 7일 카드. 날짜마다 양력·음력·공휴일, 일정·메모·첨부 미리보기, `＋ 추가` |
| **월간** | 달력 칸마다 양력 + 음력(`음 10.17`) + 공휴일 + 일정 칩. 날짜를 누르면 아래(PC는 오른쪽)에 그 날 일정과 `+ 추가` |
| **연간** | 12개월 미니 달력을 한눈에. 일정이 있는 날은 색 점과 건수, 오늘·일요일 강조 |

**모든 탭이 같은 일정 자료를 봅니다.** 매일 화면에서 적은 일정이 월간·연간에 바로 나타나고,
월간에서 고친 일정이 매일 화면에도 그대로 보입니다. (예전에는 두 앱의 자료가 따로였습니다.)

## 예전 두 앱 자료 이어받기 (데이터 이전)

앱을 처음 열 때 **한 번** 다음 자료를 읽어 하나로 합칩니다. 예전 키와 사진·파일은 **지우지 않고 그대로 둡니다.**

| 예전 앱 | 이어받는 자료 | 저장 위치 |
| --- | --- | --- |
| YW일정표 | 일정·메모·색·여러 날 일정·구글 연결(gcalId) | `localStorage` `yongwooSchedule.events.v1` |
| YW일정표 | 일정에 붙인 사진·파일 | `IndexedDB` `yongwoo-schedule` / `attachments` |
| YW매일일정표 | 날짜별 일정 → **통합 일정**(`dly2-…` id)으로 옮겨 모든 탭에 표시 | `localStorage` `cal:day:YYYY-MM-DD` 의 `events` |
| YW매일일정표 | 업로드 루틴·고정 일정·상시 체크·그날만 할 일·체크 기록 | `cal:routines` `cal:fixed` `cal:always` `cal:day:*` |
| YW매일일정표 | 이날 사진·영상·파일 | `IndexedDB` `yongwooDailyFiles` / `files` |
| 두 앱 (구글 연결 시) | 드라이브 앱 전용 공간의 `yongwoo-schedule-sync.json` · `yongwoo-daily-sync.json` | 내 구글 드라이브 (한 번만 읽어 합침) |

- 같은 일정이 두 번 생기지 않도록 **id(예전 `dly-…`·`dly2-…`)와 날짜+시각+제목**을 함께 확인합니다.
  지운 일정은 표시(tombstone)를 남겨 다시 열어도 되살아나지 않습니다.
- 예전 YW매일일정표의 날짜별 일정은 `cal:day:*` 에 원본이 그대로 남아 있고, 통합 일정 쪽을 고치면
  모든 탭에 함께 반영됩니다.
- `⋮ → 📊 자료 현황` 에서 일정·매일 체크·사진·파일이 몇 건씩 있는지 확인할 수 있습니다.

## 기능

| 기능 | 내용 |
| --- | --- |
| 메모형 일정 | 제목 + 여러 줄 메모 + 색상 태그, 종일 또는 시작~끝 시간, 여러 날 일정 |
| 매일 체크 | 업로드 루틴(이름 수정)·그날만 할 일·계속 확인할 일, 진행 막대, 달력에 `완료/전체` 배지 |
| 고정 일정 | 요일 반복 일정(시간·내용·반복 요일), 달력에 연한 점 |
| 사진·파일 | 매일 화면은 `📷 사진/영상 촬영·선택` `📸 바로 촬영` `📎 파일 첨부`(긴 변 1600px·JPEG 80% 자동 압축, 한 파일 60MB), 일정에는 `📷 사진 촬영` `🖼️ 사진 첨부` `📎 파일 첨부`. 미리보기·크게 보기·내려받기·삭제 |
| 인쇄 · PDF | 상단 `🖨` 버튼(어느 화면에서든) 또는 `⋮ → 🖨 인쇄 · PDF 저장`. 인쇄 창에서 **오늘 · 일간 · 주간 · 월간 · 연간**을 골라 그 기간의 **세부 일정**(날짜·시각·제목·메모·구분)을 표로 모두 인쇄하고 PDF로 저장합니다. 각 탭에서 열면 그 탭의 범위가 먼저 선택되고, 미리보기는 `확대`로 1:1 크게 볼 수 있습니다. 매일 화면은 `🖨️ 인쇄 / PDF` → `선택한 날짜`·`오늘`·`이번 달 전체`, 할 일·체크 포함 선택. 브라우저 메뉴·공유의 **인쇄·PDF로 저장**으로 바로 인쇄해도 같은 종이가 나오고, 종이에는 수정(✏️)·삭제(×)·입력줄이 나오지 않습니다 |
| 백업 | `⋮ → 💾 전체 백업` — 일정·사진·파일·매일 자료(루틴·체크·할 일)를 **JSON 한 파일**로. `📥 백업 복원`은 예전 YW일정표·YW매일일정표 백업 파일도 그대로 받습니다 |
| 검색 | 제목·메모·날짜·음력·공휴일·첨부 파일명 |
| PC·폰 동기화 | `☁️ 구글 연동`을 기기마다 한 번 누르면 이후 저장·수정·삭제가 자동으로 오갑니다(앱 전용 공간, 드라이브 목록에는 보이지 않음). **매일 자료도 같은 파일에 함께** 들어갑니다 |
| 구글 캘린더 | 같은 연결로 **내 캘린더(primary)와 양방향**. 연결하자마자 2025-01-01~2028-12-31 일정을 받아오고, 앱에서 추가·수정·삭제하면 구글에도 반영. 매월 반복 일정은 회차별로 받아옵니다 |
| 중복 일정 통합 | 같은 날 같은 일정이 두 줄이면 자동으로 하나로. 제목의 공백·괄호·쉼표 뒤 시각/장소·지역 접두사만 다르거나 같은 `gcalId`인 일정이 대상. 구글에 이어진 쪽을 남기고 메모·사진·파일은 옮겨 잃지 않음 |

## 구글 캘린더 연동

- 연결: 상단 `☁️ 구글 연동` → `☁️ 구글 연결 (드라이브 · 캘린더)` 한 번으로
  `drive.appdata`와 `calendar.events` 두 권한을 함께 승인합니다(창은 한 번만).
- **연결 즉시 받아오기**: `primary` 캘린더의 2025-01-01 ~ 2028-12-31 일정을 바로 읽어 앱에 넣습니다.
  - 종일 일정은 구글의 `end.date`(다음 날, exclusive)를 하루 빼서 여러 날 일정으로 옮기고,
    시간 일정은 **한국 시각(Asia/Seoul)의 날짜·HH:MM** 으로 바꿉니다(자정에 끝나면 23:59).
  - 매월·매주 반복 일정은 `singleEvents=true` 로 **회차마다** 받아옵니다(예: 매달 4일 구독 결제).
  - 제목은 그대로, 장소는 메모 첫 줄 `📍 장소`, 설명은 그 아래에 넣습니다.
  - 이미 이 앱에 **같은 날짜 + 같은 제목**의 일정이 있으면 새로 만들지 않고 `gcalId` 로 이어 붙입니다.
- **보내기**: 이 앱에서 추가·수정·삭제하면 곧바로 구글 캘린더에도 반영합니다(POST/PATCH/DELETE).
  오프라인·미연결 상태에서 고친 일정은 `gcalDirty` 로 남겨 두었다가 다음 동기화 때 올립니다.
  보낼 때 `sendUpdates=none` 이라 참석자에게 메일이 가지 않습니다.
- **구글 쪽 변경**: 구글에서 고치거나 지운 일정도 다음 동기화 때 반영합니다. 목록을 끝까지 받지 못했거나
  한 번에 너무 많은 일정이 사라진 경우에는 지우지 않고 넘어갑니다.
- **캘린더 권한이 모자랄 때**(403 `insufficientPermissions`): 상단이 `연결 확인 필요` 로 바뀌고
  `☁️ 구글 연동` 시트에 `📅 캘린더 권한 다시 허용` 버튼이 나옵니다.
- **기존 일정 올리기**: 업그레이드 전에 이 앱에만 있던 일정은 저절로 올리지 않습니다.
  시트의 `⬆️ 이 기기에만 있는 일정 N개 캘린더에 올리기` 를 눌렀을 때만 한 번에 올립니다(중복 방지).

## 음력·공휴일

- 음력은 **한국천문연구원(KASI) 월력요항 표**(1900~2050년)를 앱 안에 넣어 계산합니다.
- 공휴일은 양력 고정 공휴일 + 음력 공휴일(설날·추석 연휴, 부처님오신날) + **대체공휴일 규칙**으로 계산합니다.
- 선거일은 확인된 날만 넣었습니다(2024-04-10, 2025-06-03, 2026-06-03).

## 자료가 어디에 저장되나

- 일정: `localStorage` `yongwooSchedule.events.v1` (모든 탭이 같이 씀)
- 일정 사진·파일: `IndexedDB` `yongwoo-schedule` / `attachments`
- 매일 화면 자료: `localStorage` `cal:routines` `cal:fixed` `cal:always` `cal:day:*`
- 매일 화면 사진·영상·파일: `IndexedDB` `yongwooDailyFiles` / `files` (이 기기에만, 60MB까지)
- 드라이브 연결 시: 내 드라이브의 앱 전용 공간(`appDataFolder`) `yongwoo-schedule-sync.json` **한 파일**에
  일정·첨부(한 개 8MB·합계 30MB)·매일 자료가 함께 저장됩니다.
- 병합 기준: 항목마다 수정 시각(`updatedAt`/`upd`), 삭제는 표시(tombstone). 양쪽에서 고친 내용이 섞여도 최신 것으로 맞춥니다.

## 홈 화면에 설치 (PWA)

- 안드로이드 크롬에서 주소를 열고 `⋮ → 홈 화면에 추가`(또는 ‘앱 설치’)를 누르면 **YW일정표2.0** 아이콘이 생깁니다.
- `manifest.webmanifest`: `name`·`short_name` = `YW일정표2.0`, `display` = `standalone`, 보라·핑크 아이콘
  `icon.svg` `icon-192.png` `icon-512.png` `icon-512-maskable.png`, 바로가기 `?view=daily`·`?view=month`.
- `sw.js` 가 화면·아이콘을 기기에 보관하므로 인터넷이 없어도 열립니다(캐시 버전 `v2.0.3`).
- 아이콘 이름·그림이 예전과 달라 홈 화면에 바로 안 바뀌면, 기존 아이콘을 지우고 다시 추가하면 됩니다.

## 파일

```
index.html              앱 전체(외부 CDN 없음, 빌드 결과물)
manifest.webmanifest    PWA 이름·아이콘·테마
sw.js                   서비스 워커(오프라인)
icon.svg / icon-192.png / icon-512.png / icon-512-maskable.png
build.py                index.html 조립 스크립트
lunar-table.txt         음력 표(KASI, 1900~2050)
src/app.css app.html core.js google.js store.js dedup.js gcal.js render.js editor.js ui.js
src/daily.css daily.html daily.js   ← 예전 YW매일일정표 화면(이름 충돌을 피해 .dly 안에 넣음)
src/bridge.js           매일 화면 ↔ 통합 일정 저장소 · 예전 자료 이전
test/ui-test.py         화면·동작 자동 검증(모바일·PC·드라이브 모의 서버·백업)
test/unify-test.py      통합 검증(예전 두 앱 자료 이전·매일 화면·인쇄·통합/예전 백업 복원·구글 캘린더 양방향·PWA)
test/calendar-test.py   구글 캘린더 양방향(모의 서버)
test/dedup-test.py      중복 일정 통합
test/routine-test.py    매일 화면 ‘+ 루틴 추가’·체크·수정·삭제(모바일·PC)
test/print-test.py      인쇄·PDF 범위(오늘·일간·주간·월간·연간) 선택·세부 일정·실제 PDF
test/live-print-test.py 실서버에서 같은 인쇄·PDF 범위 점검(스크린샷은 artifacts/)
test/check-lunar.py     음력·공휴일 대조
test/live-test.py       실서버 점검 / test/live-shots.py  화면 캡처
preview-*.png           화면 예시(가상의 예시 일정만)
```

화면 캡처의 일정은 모두 **가상의 예시**입니다(실제 고객 정보 없음).

## 고치고 다시 올리기

```bash
python3 apps/yongwoo-schedule/build.py            # src → index.html
LD_LIBRARY_PATH=/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu \
  python3 apps/yongwoo-schedule/test/ui-test.py       # 화면·동작
LD_LIBRARY_PATH=/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu \
  python3 apps/yongwoo-schedule/test/unify-test.py    # 통합(자료 이전·매일·구글 캘린더)
LD_LIBRARY_PATH=/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu \
  python3 apps/yongwoo-schedule/test/calendar-test.py # 구글 캘린더 양방향
LD_LIBRARY_PATH=/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu \
  python3 apps/yongwoo-schedule/test/dedup-test.py    # 중복 일정 통합
LD_LIBRARY_PATH=/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu \
  python3 apps/yongwoo-schedule/test/routine-test.py  # 매일 화면 루틴 추가·수정·삭제
LD_LIBRARY_PATH=/workspace/scratch/chromedeps/root/usr/lib/x86_64-linux-gnu \
  python3 apps/yongwoo-schedule/test/print-test.py    # 인쇄·PDF 범위 선택(세부 일정·실제 PDF)
bash deploy/yongwoo-schedule-deploy.sh "메시지"      # main·gh-pages 두 브랜치에 배포
```

2026-12-05 v2.0.3 검증 결과: `ui-test` 89/89 · `unify-test` 84/84 · `calendar-test` 43/43 · `dedup-test` 44/44 ·
`routine-test` 66/66 · `print-test` 62/62, 실서버 `live-print-test` 28/28,
콘솔 오류 0건, 모바일 390×844·PC 1280×800 가로 넘침 없음, PDF 오른쪽 잘림 없음.

## 바뀐 것 (v2.0.3, 2026-12-05)

- **인쇄 · PDF에서 일간·주간·월간·연간을 골라 출력** — 상단 `🖨` 버튼을 어느 화면에서나 누르면 인쇄 창이 열리고,
  `오늘 · 일간 · 주간 · 월간 · 연간` 중 원하는 범위를 고르면 그 기간의 세부 일정이 표로 나옵니다.
  각 탭(일간·주간·월간·연간)에서 열면 그 탭의 범위가 먼저 선택되고, `⋮ → 🖨 인쇄 · PDF 저장`으로도 같은 창이 열립니다
  (매일 화면에서도 열립니다).
- **달력 칸 요약이 아니라 세부 일정 표** — `시각 | 일정 | 메모 | 구분` 네 칸으로 날짜별 묶음(음력·공휴일 포함)과 함께
  빠짐없이 적습니다. 여러 날 일정은 첫날에 기간(`12.20.~12.22.`)을, 이어지는 날에는 `계속`으로 표시하고,
  사진은 일정 아래에 크게, 파일 이름은 메모 칸에 붙습니다.
- **PDF 저장** — 같은 종이를 브라우저 인쇄 창의 `PDF로 저장`으로 그대로 저장합니다. A4 세로, 표 머리글은 쪽마다 반복되고
  줄이 쪽 경계에서 잘리지 않습니다. 모바일 미리보기는 `확대` 버튼으로 1:1 크게 볼 수 있습니다.
- 종이에는 수정·삭제·입력 등 편집용 버튼이 하나도 나오지 않습니다.

## 바뀐 것 (v2.0.2, 2026-12-05)

- **‘+ 루틴 추가’가 눌러지지 않던 문제** — 앱을 켤 때 화면 초기화가 두 번 불려 눌림 처리가 두 벌 붙어 있었습니다.
  루틴 추가 버튼은 열자마자 두 번째 처리가 다시 닫아 버려 아무 반응이 없었고, 화면을 다시 그리지 않는
  다른 버튼(‘고정 일정 관리’, 이전/다음 달, 수정·삭제 등)도 같은 이유로 두 번씩 실행되고 있었습니다.
  초기화를 한 번만 하도록 고쳤습니다(일정·할 일이 두 건씩 들어가던 위험도 함께 없어짐).
- 루틴 입력줄에서 ‘추가’·‘취소’ 버튼이 화면 밖으로 밀리고 입력창이 눌리던 배치를 바로 세웠습니다
  (휴대폰 가로 넘침 없음).
