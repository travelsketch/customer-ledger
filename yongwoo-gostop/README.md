# 🎴 YW고스톱 (휴대폰·PC 웹앱)

피클 미니앱 `YW고스톱`(맞고 한판)을 휴대폰 홈 화면에 추가해 앱처럼 쓰도록 GitHub Pages로 옮긴
웹앱(PWA)입니다. 게임 규칙·화면·저장 방식은 미니앱과 같고, 저장 키도 `matgo:*` 그대로입니다.
인터넷이 없어도 열리고, 설치하면 홈 화면 아이콘으로 실행됩니다.

주소: <https://travelsketch.github.io/customer-ledger/yongwoo-gostop/>

## 무엇을 할 수 있나

- **실제 화투 48장**: Wikimedia Commons "SVG Hwatu"(CC BY-SA 4.0) 도안을 `cards/` 폴더의 webp로 담았습니다
  (외부 요청 없음). 보너스 쌍피·쓰리피 2장은 SVG로 직접 그립니다.
- **한 판 맞고**: 점당 베팅(500~50,000원), 고·흔들기·폭탄, 미션(×2), 상대 난이도(고수 등), 총통.
- **점수**: 광·열끗·띠·피, 고도리, 홍단·초단·청단, 멍박이(9월 열끗 피 계산) 자동 판정과 정산.
- **이어하기**: 턴이 끝날 때마다 판을 저장해, 앱을 닫았다 열거나 새로고침해도 그대로 이어집니다.
- **기록**: 머니·전적·최고점·점당·난이도·소리·배지·미션 설정은 `localStorage`(`matgo:*`)에만 저장되고
  어디로도 보내지 않습니다.
- **오프라인 PWA**: 서비스워커가 화면·아이콘·화투패 48장을 기기에 담아 둡니다.

## 파일 구성

| 파일 | 설명 |
| --- | --- |
| `index.html` | 게임 화면·규칙·저장 (미니앱 `apps/matgo/index.html`과 같은 코드 + PWA 연결) |
| `cards/m1-0.webp` ~ `m12-3.webp`, `cards/LICENSES.txt` | 실제 화투 도안 48장과 출처·라이선스(CC BY-SA 4.0) |
| `manifest.webmanifest` | 홈 화면 추가용 정보(이름 YW고스톱, standalone, 아이콘 192/512) |
| `sw.js` | 오프라인 캐시(화면·아이콘·화투패 48장) |
| `icon.svg`, `icon-192.png`, `icon-512.png`, `icon-512-maskable.png` | 화투 세 장이 부채처럼 겹친 앱 아이콘 |
| `test/make-icons.py` | `icon.svg` 도안으로 PNG 아이콘 생성 |
| `test/ui-test.py` | 로컬 검증(모바일 390×844 · PC 1280×800, 50항목) |
| `test/live-test.py` | 실서버(GitHub Pages) 확인 |

## 휴대폰에 설치 (안드로이드 크롬)

1. 크롬에서 위 주소를 엽니다.
2. 오른쪽 위 ⋮ → **앱 설치** 또는 **홈 화면에 추가**.
3. 홈 화면의 🎴 아이콘으로 실행하면 주소창 없이 전체 화면으로 열립니다.

아이폰은 사파리에서 공유 → **홈 화면에 추가**를 누르면 됩니다.

## 검증

```bash
python3 yongwoo-gostop/test/ui-test.py     # 로컬 50/50
python3 yongwoo-gostop/test/live-test.py   # 실서버
```

스크린샷은 작업 폴더의 `artifacts/yw-gostop/`에 남기며 저장소에는 넣지 않습니다.
