# 🐶 사료·간식 계산기 (pet-food-calc)

강아지·고양이 **사료·간식의 개봉 후 소진일과 남는 양까지 반영한 실제 단가**를 A/B로 비교하는 정적 웹툴입니다.
입력(1 / 2) → `확인` → 결과(2 / 2)의 2스텝 화면으로, 첫 화면에는 꼭 필요한 입력만 보여 줍니다.

- 작업 폴더: `work/pet-food-calc/`
- 미리보기 스크린샷: `downloads/pet-food-calc/screenshots/`
  - `farmersdog-mobile-step1.png` · `farmersdog-mobile-step2.png` · `farmersdog-desktop-step1.png` · `farmersdog-desktop-step2.png`
- 배포 zip: `downloads/pet-food-calc/pet-food-calc-v3-patch.zip`
- 대표 주소: Cloudflare Pages `https://pet-food-calc-18c.pages.dev/`
- GitHub Pages `https://supanu-a.github.io/pet-food-calc/`도 유지(canonical 은 대표 주소)

## 화면 흐름

1. **Step 1 (`1 / 2` 입력)** — 화면 중앙의 둥근 크림 카드 하나
   - `하루 급여량(g)` · `개봉 후 소진기한(일)` 행
   - `A` / `B` 용량·가격 행 (케일 그린 세로 배지, 용량 단위 `kg`/`g` 토글)
   - 아래 접이식 `세부 설정`: 반려동물 칩, 종류별 프리셋 4종, 개봉일, 포장 유통기한(선택), 하루 급여량 프리셋, 제품 이름
   - 하단 케일 그린 알약 **`확인`** 버튼 (Enter로도 동작)
   - 모바일 뒤로가기: 결과(`2 / 2`)에서 뒤로가기 → 입력(`1 / 2`)으로 복귀
   - 설명문·부연 고지·면책 문구는 Step 1에 노출하지 않습니다.
2. **Step 2 (`2 / 2` 결과)**
   - 승자 요약: `B · 100g당` + 케일 그린 초대형 숫자(`₩1,067`)
   - 한 줄 비교: `A보다 100g당 ₩252 더 저렴`
   - 비교 카드 2장: 탈락/주의는 연한 크림 카드 + 캐럿 오렌지 배지(`5.25kg 남음`) + `표시 ₩742 → 실제 ₩1,319`, 승자는 케일 그린 채움 카드 + `기한 내 완식 · ₩1,067`
   - 접이식 `자세히 보기`: 예상 소진일·소진 예정일·남는 양·하루 식비, `조건 링크 복사`, 면책 2줄
   - 하단 `← 다시 입력` 버튼 → 입력값을 유지한 채 Step 1로 즉시 복귀
3. **입력값 기억**: 언어(`pfc.lang`)와 마지막 입력값(`pfc.inputs`)을 `localStorage`에 저장해 다음 방문 때 복원합니다(`?lang=…`·공유 URL 파라미터가 우선).

## 기능

1. **계산**: 예상 소진일, 남는 양, 표시 100g당 가격, **실제 100g당 가격(버림 반영)**, 하루 식비, 소진 예정일
2. **A vs B 비교**: 기본 `A: 대용량 12kg · 89,000원` / `B: 소포장 3kg · 32,000원`
3. **종류별 빠른 프리셋**: `건사료(강아지)` · `건사료(고양이)` · `간식·트릿` · `습식 캔`
4. **공유**: 현재 조건을 URL 쿼리 파라미터로 동기화(`history.replaceState`) + `조건 링크 복사` 버튼(클립보드 + 토스트)
5. **다국어**: `i18n/ko.json` · `i18n/en.json` · `i18n/ja.json` + 하단 `KO | EN | JA`
   - 브라우저 언어 자동 감지, 선택은 `localStorage`에 기억
   - `Intl.NumberFormat` 통화: KO `₩ KRW` · EN `$ USD` · JA `¥ JPY`
   - 단위 체계 전환: `g·kg`(100g당) ↔ `oz·lb`(1lb당)
6. **디자인**: Farmer's Dog 톤 — 오트 크림 캔버스(`#FAF6EC`/`#F4EDE0`), 케일 그린(`#2E4A2E`), 캐럿 오렌지(`#E8843C`). Pretendard Variable + DM Sans(숫자·`₩`는 Pretendard 대체 렌더, tabular-nums)
7. **법적 고지**: `자세히 보기` 안의 면책 2줄 + 하단 링크의 `개인정보처리방침` · `이용약관` · `문의` 모달
8. **PWA & Cloudflare Pages 준비**: `manifest.json`, PNG 아이콘 5종, `sw.js`, `_headers`, `README.md`

## 파일 구성

| 파일 | 설명 |
| --- | --- |
| `index.html` | 정적 페이지 (Step 1 입력 / Step 2 결과, 접이식 세부 설정·자세히 보기, 모달, 토스트) |
| `styles.css` | Farmer's Dog 톤. 모바일 390×844 한 화면, 640px 이상 중앙 앱 프레임(1280×800). 1024px↑(PC)는 풀폭 sticky 상단 바 + 왼쪽 입력 / 오른쪽 `sticky` 결과 패널 2단 |
| `layout.js` | PC(≥1024px) 전용 보조 스크립트 — 입력이 바뀔 때마다 `window.PetCalc.desktopLive()`로 오른쪽 결과 패널을 실시간 갱신, 모바일 폭으로 돌아가면 `restoreStep()`으로 2스텝 상태 복원 |
| `breeds.js` | 품종 참고 체중 데이터(원문 lb · AKC/TICA/CFA, KO/EN/JA 품종명) |
| `nutrition.js` | 순수 계산: RER/MER(AAHA 2021), 급여량, 품종 범위 비교 |
| `feed-ui.js` | 급여량 계산 패널 화면 |
| `app.js` | 파싱·검증·계산·2스텝 전환·렌더, i18n, 단위/통화, URL 상태 동기화, `localStorage`, 클립보드, 서비스 워커 등록, `window.PetCalc` API |
| `i18n/ko.json` · `en.json` · `ja.json` | 언어별 UI·법적 고지·기본 이름 사전 (3개 언어 동일 구조) |
| `fonts/` | `PretendardVariable.woff2`, `DMSans-400/500/600/700-latin.woff2` |
| `manifest.json` | PWA 매니페스트 (`start_url: "./"`, `scope: "./"`, `display: standalone`, 테마 `#2E4A2E`, 배경 `#FAF6EC`) |
| `icon-192.png` · `icon-512.png` · `icon-maskable-192.png` · `icon-maskable-512.png` · `apple-touch-icon.png` | 앱 아이콘 |
| `health-guides.js` | 생애주기·건강 상태 가이드 데이터(문구 키, 근거 `sourceIds`) |
| `care-ui.js` | 접이식 나이·건강 가이드와 체크리스트 렌더링(체크 상태 저장 안 함) |
| `sw.js` | 서비스 워커 — `pet-food-calc-v5-6` 캐시에 앱 셸·i18n·폰트·아이콘 사전 캐시, 페이지 이동은 네트워크 우선(오프라인 문서별 캐시→앱 셸→오프라인 안내). `activate`는 `pet-food-calc-` 접두사 캐시만 정리 |
| `robots.txt` · `sitemap.xml` | 검색 로봇 안내, 대표 주소 8건(본체 + 서브페이지 7) |
| `dog/` · `cat/` · `per-gram/` · `opened/` · `breeds/` · `storage/` · `faq/` | SEO 서브페이지 7장(`index.html` — 자체 완결형, 인라인 CSS·JSON-LD). 2026-12-24 Phase 1, canonical은 각자 주소 |
| `google958add09e59c6094.html` · `google958add09e59c6094.txt` | Google Search Console HTML 파일 소유권 인증(53B). `.txt`는 Cloudflare Pages 200 프록시용 사본 |
| `_headers` | Cloudflare Pages 응답 헤더 (GitHub Pages에서는 무시됨) |
| `_redirects` | Cloudflare Pages 리다이렉트 — GSC 인증 `.html` 주소만 `.txt`로 200 프록시(308 회피) |
| `tests/verify.py` | 자동 검증 46개 그룹 (Playwright, Python) |
| `tests/health-logic-test.js` | 건강 잠금·전환·가이드 출처 순수 로직 테스트 (Node, 의존성 없음) |
| `tests/last-run.json` | 마지막 테스트 실행 리포트 (테스트가 생성) |
| `docs/audit-2026-12-24.md` | 건강·영양·시니어 문구 IRIS/AAFCO/WSAVA 출처 매칭표와 보완 제안 |
| `docs/seo-phase1.md` | SEO Phase 1 서브페이지 7장 — 슬러그·title·JSON-LD·숫자 대조 근거 요약 |
| `README.md` | 이 문서 |

## 로컬 실행

```bash
python3 -m http.server 8000   # work/pet-food-calc 폴더에서
# 브라우저에서 http://127.0.0.1:8000/ 열기
```

`app.js`가 `fetch('./i18n/<lang>.json')`로 사전을 불러오므로 `file://`이 아니라 **HTTP 서버**로 열어야 합니다.

### 테스트 (46개 그룹 + 로직 테스트)

```bash
node tests/health-logic-test.js   # 브라우저 없이: 건강 잠금 4,800조합·전환·가이드 키/출처
```


```bash
python3 work/pet-food-calc/tests/verify.py            # /workspace 기준
# 사이트 폴더 기준: python3 tests/verify.py
```

- 로컬 정적 서버를 임의 포트로 띄우고 headless Chromium(Playwright)으로 검사합니다.
- 스크린샷: `downloads/pet-food-calc/screenshots/` (`SCREENSHOT_DIR` 환경변수로 변경 가능)
- 상세 리포트: `tests/last-run.json`
- 이 환경의 chromium은 시스템에 `libnspr4` 등이 없어 `tmp/chromedeps/root/usr/lib/x86_64-linux-gnu`를 `LD_LIBRARY_PATH`에 자동으로 붙입니다.
- 테스트 날짜는 `?today=YYYY-MM-DD` 쿼리로 고정합니다.

| # | 테스트 | 핵심 확인 |
| --- | --- | --- |
| ① | 기본 시나리오 + Step 1 위생 | 150g·45일 → 유효 6,750g. A 실제 ₩1,319·5.25kg 남음, B ₩1,067 → B 승(₩252 차). Step 1에는 입력만, 확인 후 Step 2 표시 |
| ② | 하루 급여량 0g/빈칸/문자/음수 | `계산 불가`, 사유 `하루 급여량 0g`, NaN/Infinity 없음. 기한 0·개봉일 없음도 확인 |
| ③ | 유통기한 경계 | 과거·당일 → `계산 불가`. 10일 남음 → 유효 1,500g: A 실제 ₩5,933·10.5kg 남음, B 실제 ₩2,133·1.5kg 남음 |
| ④ | 카드 단위 토글 | A `kg`→`g`→`kg`, 12.5kg → 84일·5.75kg 남음, 쉼표 가격 파싱·blur 서식 |
| ⑤ | 단위 체계 전환 | `oz·lb`: A 26.46 lb, B 6.61 lb, `1lb당` 표기, 카드 `oz` 전환, 미터법 복귀 |
| ⑥ | 언어 전환 | KO→EN→JA→KO, 통화·이름 치환, 새로고침 유지, 브라우저 언어 자동 감지 |
| ⑦ | 프리셋 | 강아지/고양이 칩(45/60일), 건사료·간식·습식 캔 4종, 하루 200g 프리셋 → A 역전(₩78 차) |
| ⑧ | 공유/복원 | 커스텀 조건 → 링크 복사→클립보드→새 컨텍스트 복원(Step 1), 잘못된 파라미터 → 기본값, EN+imperial URL 복원 |
| ⑨ | 문구·법적 고지 | 내부/AI 티 문구 없음, 면책 2줄·모달 3탭, EN/JA 번역, 외부 요청 0, i18n 키 무결성 |
| ⑩ | PWA·배포 준비 | SW 등록·캐시 `pet-food-calc-v5-6` 사전 캐시(폰트 포함), manifest, 아이콘 5종, `_headers`, README |
| ⑪ | 레이아웃 | 모바일 390×844·데스크톱 1280×800의 Step 1·Step 2 가로/세로 넘침 0, `₩` 글리프 정상, 스크린샷 4장 |
| ⑫ | 경계값 | 동률, 0원 제품, 카드별 계산 불가, 거대 수치, 초대량 급여 → A 승, 개봉일 변경, `?today=2027-02-28` |
| ⑬ | 2스텝 전환 | 확인 → Step 2 → `← 다시 입력` → Step 1(값 유지), Enter 제출, 접이식 열기/닫기, `localStorage` 입력값 복원 |
| ⑭ | 언어별 가격 프리셋·통화 | EN `$64 / $23`·JA `￥9,800 / ￥3,500` 프리셋, KO↔EN 정확 복원, 직접 입력값은 참고 환율(1 USD=1,380 KRW, 1 JPY=9.3 KRW)로 환산, `$89,000` 버그 회귀 |
| ⑮ | 펼친 콘텐츠 가림 회귀 | 모바일 390·440·데스크톱 1280에서 `세부 설정`·`자세히 보기` 펼침 시 하단 바·푸터에 가리지 않고 끝까지 스크롤됨 |
| ⑯ | 모바일 UX 패치 | 뒤로가기(2 / 2→1 / 2)·앞으로가기, 터치 타깃 44px(반려동물 칩·프리셋·하단 링크 등), 상단 빈 공간 축소, 한국어 날짜 yyyy-mm-dd 표시 |

## 급여량 계산 (세부 설정)

- RER = 70 × 체중(kg)^0.75 kcal/일, MER = RER × 생활단계 계수 범위([AAHA 2021](https://www.aaha.org/resources/2021-aaha-nutrition-and-weight-management-guidelines/) Box 1).
- g/일 = (MER − 간식 kcal) ÷ 사료 kcal/kg × 1000. 적용 버튼은 범위의 최솟값을 넣습니다.
- 감량은 수의사 확인 목표 체중을 직접 입력해야 계산합니다(개 1.0 · 고양이 0.8 × RER).
- 성장기(상태 또는 생애주기), 건강 상태 선택(해당 없음 제외), 임신·수유, 질환, 저체중, 약 복용은 수치를 표시하지 않고 적용을 잠급니다. 판정은 `nutrition.js`의 `lockReason` 한 곳에서 합니다.
- 자동 급여량은 생애주기가 성견/성묘 또는 시니어이고 건강 상태가 `해당 없음`일 때만 계산합니다. 자동 적용했던 값이 잠금 상태가 되면 입력칸 값은 그대로 두고 확인 안내를 띄웁니다.
- 나이·건강 가이드는 참고용 정보이며 수의사 검수를 받지 않았습니다. 체크리스트 체크 상태는 저장하지 않습니다.
- 품종 체중은 건강 판정이나 감량 목표가 아닌 참고 범위입니다.
- 품종·체중·상태 등은 브라우저 저장소에만 저장하며 공유 링크에는 넣지 않습니다.

## 계산 공식

```
유효일수        = min(개봉 후 권장 소비기한, 유통기한까지 남은 일수)   ← 유통기한 없으면 권장 소비기한
예상 소진일     = ceil(용량g ÷ 하루급여량g)                            → 소진 예정일 = 개봉일 + 예상 소진일
남는 양(g)      = max(0, 용량g − 하루급여량g × 유효일수)
유효 소비량(g)  = 용량g − 남는 양 = min(용량g, 하루급여량g × 유효일수)
표시 100g당     = 가격 ÷ 용량g × 100
실제 100g당     = 유효 소비량g > 0 ? 가격 ÷ 유효 소비량g × 100 : 계산 불가
하루 식비       = 가격 ÷ min(예상 소진일, 유효일수)
```

- `imp 단위 체계`에서는 같은 계산값을 `1lb당`으로 환산(`× 453.59237 ÷ 100`)해 표시합니다. 내부 계산은 항상 그램 기준입니다.
- **승자**: 실제 100g당 가격이 더 낮은 쪽. 차이가 0.005 미만이면 `동률`.
- **계산 불가 조건**: 하루 급여량 ≤ 0 또는 비숫자 · 권장 소비기한 < 1 · 개봉일 없음 · 유통기한이 개봉일 이후가 아님 · 카드 용량 ≤ 0/비숫자 · 가격 < 0/비숫자.

### 프리셋 값

| 프리셋 | 반려동물 | 권장 보관 | 하루 급여량 | A | B |
| --- | --- | --- | --- | --- | --- |
| 건사료(강아지) | 강아지 | 45일 | 150g | 대용량 12kg · 89,000원 | 소포장 3kg · 32,000원 |
| 건사료(고양이) | 고양이 | 60일 | 70g | 대용량 10kg · 79,000원 | 소포장 2kg · 22,000원 |
| 간식·트릿 | 강아지 | 30일 | 20g | 대용량 1kg · 29,000원 | 소포장 200g · 8,900원 |
| 습식 캔 | 고양이 | 3일 | 170g | 박스 24캔 · 2,040g · 54,000원 | 6캔 · 510g · 16,500원 |

## 공유 URL

`?lang=ko&u=metric&pet=dog&feed=150&open=2026-12-22&keep=45&exp=2027-01-10&an=대용량+12kg&ag=12000&ap=89000&au=kg&bn=소포장+3kg&bg=3000&bp=32000&bu=kg`

- `lang` ko/en/ja · `u` metric/imperial · `pet` dog/cat · `feed` 하루 g · `open` 개봉일 · `keep` 권장 소비기한(일) · `exp` 유통기한(선택)
- `an`/`bn` 이름 · `ag`/`bg` 용량(g) · `ap`/`bp` 가격 · `au`/`bu` 표시 단위
- 잘못된 값은 무시하고 기본값을 사용합니다. `today=YYYY-MM-DD`는 테스트용 날짜 고정 파라미터입니다.

## PWA · 서비스 워커

- `manifest.json`: `name: 사료·간식 계산기`, `start_url: "./"`, `scope: "./"`, `display: standalone`, `theme_color: #2E4A2E`, `background_color: #FAF6EC`.
- 아이콘: `icon-192.png` · `icon-512.png`(any), `icon-maskable-192.png` · `icon-maskable-512.png`(maskable), `apple-touch-icon.png`(180×180).
- `sw.js`: 설치 시 앱 셸·`i18n/*.json`·`fonts/*.woff2`·`manifest.json`·아이콘을 `pet-food-calc-v5-6` 캐시에 사전 저장. 페이지 이동은 네트워크 우선이고 오프라인이면 문서별 캐시 → 앱 셸(`/`) → 캐시에 없는 문서(`/privacy` 등)에는 `index.html` 계산기를 대신 보여 주지 않고 간결한 오프라인 안내(HTTP 503)를 돌려줍니다. 정적 파일은 캐시 우선. `activate`는 `pet-food-calc-` 접두사 캐시만 지워 같은 origin(다른 계산기) 캐시를 보존합니다. 앱 셸을 바꾸면 `CACHE_NAME`을 올려 주세요.

## Cloudflare Pages 무료 배포 — 3줄 가이드

1. Cloudflare 대시보드 → **Workers & Pages** → **Create** → **Pages** → **Connect to Git** → `supanu-a/pet-food-calc` 저장소 선택
2. 빌드 설정: Framework preset **None** · **Build command 없음(비움)** · **Build output directory `/`** (루트)
3. **Save and Deploy** → `https://<프로젝트명>.pages.dev` 생성. `_headers`의 보안·캐시 헤더와 PWA(상대경로 `start_url: "./"`)가 루트 경로에서 그대로 동작합니다.

> GitHub Pages에 올릴 경우 저장소 이름 `pet-food-calc` 하위 경로(`https://supanu-a.github.io/pet-food-calc/`)에서도 모든 상대경로가 그대로 동작합니다.

## 한계 · 고지

- **단순 참고용 계산**입니다. 보관 기한·급여량은 제품 표시와 수의사 안내를 기준으로 합니다.
- 보관 일수 기본값(건사료 45일/60일, 간식 30일, 습식 캔 3일)은 일반적인 권장치이며 제조사 표시를 우선합니다.
- 개봉 후 보관 기한을 포장 전체(또는 박스 전체)에 동일하게 적용하는 단순 모델입니다.
- 언어별 기본 가격 프리셋: KO KRW(89,000 / 32,000) · EN USD(64 / 23) · JA JPY(9,800 / 3,500). 언어를 바꾸면 프리셋 기본값은 새 언어의 현지 가격으로 바뀌고, 직접 입력한 가격은 참고 환율(1 USD = 1,380 KRW, 1 JPY = 9.3 KRW)로 환산·반올림합니다.
- 계산은 브라우저 안에서만 하고 입력값을 따로 저장하는 서버는 없습니다. 다만 비교값(반려동물 종류·하루 급여량·개봉일·유통기한·보관일·사료·간식 이름·용량·가격)은 주소(URL)에 담기며 새로고침·공유·호스팅 접속 로그·Referer로 전달될 수 있습니다. 사료·간식 이름에는 민감정보를 입력하지 마세요. 품종·체중·생애주기·건강 상태(질환)는 주소에 넣지 않고 `localStorage`에만 저장합니다.
- 문의 링크는 `https://github.com/supanu-a/pet-food-calc/issues`를 가리킵니다.
