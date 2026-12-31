# 반려동물 사료·간식 계산기 (pet-food-calc) — 결정·검수 기록

## 한눈에
강아지·고양이 사료를 100g당 단가와 소진일로 비교하고, 품종 참고 체중과 하루 권장 급여량(RER/MER)까지 계산하는 정적 웹툴.
공개 주소(대표): https://pet-food-calc-18c.pages.dev/ · GitHub Pages(유지): https://supanu-a.github.io/pet-food-calc/

## 버전 이력
| 버전 | 날짜(KST) | 커밋 | 내용 | 검증 |
| --- | --- | --- | --- | --- |
| v1 | 2026-12-22 | `c0ab8d5c` | 첫 배포: 사료 A/B 100g당 단가·소진일 비교 | 12/12 · 852 체크 |
| v2 | 2026-12-22 | `08ae3bb5` | Farmer's Dog 리디자인(오트 크림·케일·캐럿), 2스텝 UI | 13/13 · 1,181 체크, 라이브 54/54 |
| v3 | 2026-12-23 | `509084c7` | 하단 고정 바 가림 수정, 언어별 가격 프리셋 분리(KO 89,000/32,000 · EN $64/$23 · JA ¥9,800/¥3,500), 터치 44px, 날짜 `yyyy-mm-dd`, 뒤로가기 | 16/16 · 1,302 체크, 라이브 50/50 |
| v4 | 2026-12-23 | `63400231` → `d6537a29` | 품종·체중 비교 + 권장 체중 + 하루 급여량 자동 계산(AAHA 2021 RER/MER), 4인 팀 산출물 합의 반영 | 28/28 · 1,645 체크, 라이브 116/116 |
| v4.1 | 2026-12-23 | 이 문서를 포함한 커밋 (기준 `d975d3d4`) | 성장기 수치 숨김, 서비스워커 캐시 갱신, 성별 모름 라벨, 적용값 최솟값 | 33/33 그룹 · 1,771 체크 |
| v4.2 | 2026-12-23 | 이 문서를 포함한 커밋 (기준 `6f3abdb4`) | 성별 모름 합산 범위의 EN/JA 문구 정리, 캐시 `v4-2` | 33/33 그룹 · 1,771 체크 |
| v5 | 2026-12-23 | 이 문서를 포함한 커밋 (기준 `c584fe12`) | 생애주기·건강 상태 칩, 나이·건강 가이드와 체크리스트, 잠금 판정 단일화, 캐시 `v5` | 38/38 그룹 · 2,000 체크 |
| v5.1 | 2026-12-23 | 이 문서를 포함한 커밋 (기준 `b17be71c`) | 생애주기 미선택 잠금, 무효 자동값 안내, 요로 응급 경고 범위 확대, 안내 문구·IRIS 링크 | 42/42 그룹 · 2,133 체크 |
| v5.2 | 2026-12-23 | `272335a6` | 대표 주소를 Cloudflare Pages 로 통일(canonical·og:url·robots·sitemap), 푸터 허브 링크 | 43/43 그룹 · 2,152 체크 |
| v5.3 | 2026-12-24 | 이 문서를 포함한 커밋 (기준 `93e60bc`) | 체중 칸 소수점 쉼표(4,5 → 4.5kg), 캐시 `v5-3`, 건강 문구 출처 점검 리포트 | 로직 5,933 체크 통과 · 브라우저 46그룹 미실행(환경에서 브라우저 내려받기 차단) |
| v5.4 | 2026-12-27 | (이 커밋) | PC(≥1024px) 풀폭 2단 sticky 실시간 레이아웃: 468px 휴대폰 프레임 해체, 풀폭 sticky 상단 바(56px), 왼쪽 입력 / 오른쪽 `sticky` 결과 패널(476px, `top:68px`, `max-height:calc(100vh - 80px)`, 내부 스크롤), `layout.js`가 입력 변경마다 결과를 실시간 갱신(`PetCalc.desktopLive`·`restoreStep`). 모바일(<1024px) 2스텝 무변경. `CACHE_NAME = pet-food-calc-v5-4` | `python3 tests/verify.py` 46/46 그룹 PASS(1280×800·390×844) |
| v5.5 | 2026-12-28 | 작업 브랜치 `audit/top10-2026-12-28` | 감사 TOP 10 패치: 내부 파일 302·/privacy canonical·og:image 전 페이지·대비 토큰·글꼴 캐시·SW 글꼴 reload→default | 미배포(작업 브랜치) |
| v5.6 | 2026-12-28 | 작업 브랜치 `audit/top10-2026-12-28` | Dots 교차 검증 보완: SW `activate` 캐시 접두사(`pet-food-calc-`) 필터로 타 앱 캐시 보존·오프라인 문서 폴백 분리·개인정보처리방침(URL·Referer·민감정보 금지·품종/체중/질환 로컬 전용) 문구 정정 | 미배포(작업 브랜치) |
| v5.7 | 2026-12-31 | 작업 브랜치 `impeccable/design-pass`(배포 전) | 디자인 정리(Impeccable critique→layout→bolder→polish): 결과를 케일 면으로, 봉지 막대(길이 = 용량, 주황 빗금 = 남는 양, `layout.js`가 `PetCalc.compute()` 값의 비율만 사용), 입력 카드 안 상자 제거, PC에서만 H1 표시(휴대폰은 sr-only 유지), 글자 12px 이상·보조 글자 대비 상향, 가이드 7장 본문 중심. 계산·건강 문구·메타 무변경. 캐시 `pet-food-calc-v5-7` | 로직 5,933 체크 · 브라우저 46/46 · 배포 전 점검 통과 40·실패 0·건너뜀 1 |

## v4에서 정한 것 (4인 팀 합의, 2026-12-23)
- **역할 분담**: Dots=품종 데이터·AAHA 계수·테스트 12개, Gem=KO/EN/JA 라벨·논리 반론, 뮤지=UX 배치안·카피 확정안, Claude=구현·배포, 파누=조율·최종 검수.
- **계산**: `RER = 70 × kg^0.75`, `MER = RER × AAHA 2021 Box 1 계수 범위`(범위로 표기). `g/일 = (MER − 간식 kcal) ÷ 사료 kcal/kg × 1000`.
  - 개 중성화 1.4–1.6 / 미중성화 1.6–1.8 / 저활동 1.0–1.2 / 성장 3.0(≥4개월 2.0) · 고양이 중성화 1.2–1.4 / 미중성화 1.4–1.6 / 저활동 1.0 / 성장 2.5.
- **카피 확정(뮤지)**: 화면 용어는 `품종 참고 범위`(EN Breed reference range · JA 品種の参考範囲). `관리 필요` 같은 단정·공포 표현은 쓰지 않고 `품종 참고 범위 밖`만 표기.
  - 결과 카드 아래 1줄: `품종 참고 범위는 건강 체중이나 감량 목표가 아니에요.`
  - 면책: `참고용 계산이에요. 급여량은 수의사·제조사 안내를 우선하세요.`
- **안전 잠금**: 감량은 수의사 확인 목표체중 없으면 적용 불가. 성장기·임신/수유·질환·저체중·약물 중이면 자동 계산 지원 안 함(v4.1부터 성장기도 수치 숨김). 간식이 MER 이상이면 초과 안내.
- **데이터**: AKC 강아지 18종, TICA/CFA 고양이 13종 실데이터. **메인쿤·페르시안·러시안블루 등 원문 불확실 품종은 `null`로 두고 비교 바를 숨긴다**(수치를 지어내지 않음). 믹스·기타는 체중 기준 계산만.
- **원칙**: 품종 범위를 목표 체중으로 자동 대입하지 않는다. `0`·음수·빈값은 잠금, `NaN` 미노출. 공유 링크에 품종·체중·건강 상태는 넣지 않음(`localStorage`만).
- **테스트**: Dots 신규 12개 포함 28개 그룹(1,645 체크). 품종별 값 원문 대조는 AKC/TICA/CFA 접속이 막혀 일부 미완.

## v4.1 변경 (2026-12-23)
- **성장기**: 추정 kcal·g를 숨기고 잠금 문구만 표시(다른 잠금 상태와 같음).
- **서비스워커**: 캐시 `pet-food-calc-v4-1`. 문서는 네트워크 우선(실패 시 캐시), 설치 즉시 활성화, 구버전 캐시 삭제. 제어권이 바뀌면 1회만 새로고침(첫 방문 제외). 새로고침 처리가 없는 이전 배포에서 넘어올 때는 서비스워커가 창을 한 번 다시 연다.
- **성별 모름**: 암수 자료를 합친 범위는 `암수 전체 참고 범위`로 표기. 스탠더드 푸들·웰시 코기 카디건은 그 아래 줄에 `수 · 암` 범위를 추가 병기(비교 바와 범위 내·밖 판정은 합산 범위 기준). EN/JA 문장은 Gem 검수 전.
- **적용값**: 범위의 중간값 → 최솟값. 접힌 줄 요약도 적용한 값 하나로 표시.

## v4.2 변경 (2026-12-23)
- **EN**: `Full male & female reference range` → `Reference range for both sexes`
- **JA**: `オス・メス全体の参考範囲` → `雌雄共通の参考範囲`
- KO 문구, Male/Female·オス/メス 버튼, 수·암 병기 라벨은 그대로.
- **서비스워커**: 캐시 `pet-food-calc-v4-2`.

## v5 결정·근거·변경 (2026-12-23)
- **입력**: 생애주기(성장기·성견/성묘·시니어·모름) 단일 선택, 기본 `unknown`. 건강 상태 11개 단일 선택, 기본 `none`. 나이로 시니어를 자동 판정하지 않음.
- **잠금**: `nutrition.js`의 `lockReason` 한 곳에서 판정. 건강 상태가 `none`이 아니거나 생애주기가 성장기이면 수치 숨김·적용 비활성. `unknown`·성견/성묘·시니어는 기존 계산 그대로.
- **가이드**: 데이터 `health-guides.js`, 렌더링 `care-ui.js`. 구성은 확인할 영양 성분 → 임의 변경 주의 → 수의사 질문 포인트 → 사료 선택 체크리스트. 체크 상태는 저장하지 않음. 브랜드 추천 없음.
- **AAFCO**: 인증·보증 기관처럼 표기하지 않고 미국 사료 라벨 모델 기준으로만 언급. 성분표 순서만으로 품질을 판단하지 않음.
- **근거**: 항목 소재는 팀 스펙(Dots 정리: AAHA 2021 / IRIS / 2026 당뇨 가이드). 링크는 검색으로 확인한 주소이며 **원문 대조와 수의사 검수는 하지 않음**. 요로·소화기·알레르기 항목의 MSD 링크와 IRIS 대표 주소는 참고 위치 수준.
- **제휴 링크 고지 자리(미노출)**: 실제 제휴 링크가 생기면 `조건에 맞는 제품 검색` 링크와 `링크 구매 시 수수료 발생 가능` 고지를 함께 넣음.
- **서비스워커**: 캐시 `pet-food-calc-v5`, 새 파일 2개 사전 캐시. 갱신 방식은 v4.1과 동일.

## v5.1 결정·변경 (2026-12-23, Dots 코드 검수 반영)
- **생애주기 미선택 잠금**: `unknown`이면 `lifeStageUnknown`으로 잠금. 순서는 건강 상태 → 제한 → 성장기 → 미선택. v5의 '미선택은 기존처럼 계산' 규칙을 대체. 기존 사용자도 생애주기를 한 번 골라야 자동 계산이 됨.
- **무효 자동값 안내**: 자동 적용했던 값이 입력칸에 남은 채 잠금 상태가 되면 안내 배너 표시, 자동 배지 해제. 값은 바꾸지 않음. 직접 입력·프리셋·닫기 버튼으로 사라짐.
- **요로 응급 경고**: 요로계·복수 질환·모름에서 표시.
- **보조 안내**: 생애주기 기준 1줄, 라벨에 없는 성분·건물 기준(DM) 비교 1줄. IRIS 링크를 가이드라인 페이지로 변경(접속 확인은 못 함).
- **서비스워커**: 캐시 `pet-food-calc-v5-1`.

## v5.2 결정·변경 (2026-12-23)
- **대표 주소**: `https://pet-food-calc-18c.pages.dev/`. GitHub Pages 는 삭제·리다이렉트 없이 유지하고 canonical 만 대표 주소를 가리킴.
- **검색**: `og:url`, `canonical`, `robots.txt`, `sitemap.xml`(1건) 추가. hreflang 은 넣지 않음(앱은 `?lang=` 을 읽지만 언어별 대표 주소는 두지 않음).
- **허브 링크**: 푸터에 `다른 계산기 보기`(KO/EN/JA) → `https://tools-123.pages.dev`, 새 창. 법적 고지 모달 연결은 `[data-legal]` 버튼에만 적용. 허브 주소 접속은 확인하지 못함.
- **서비스워커**: 캐시 `pet-food-calc-v5-2`.

## v5.3 변경 (2026-12-24)
- **체중 소수점 쉼표**: 현재·목표 체중 칸에서 쉼표 뒤가 1~2자리면 소수점으로 읽음(`4,5` → 4.5kg). 쉼표 뒤 3자리(`1,500`)는 천 단위 그대로. 사료 열량·간식·하루 급여량 칸은 바꾸지 않음. 규칙은 `nutrition.js`의 `weightInputText` 한 곳.
- **건강 문구**: 바꾸지 않음. 출처 점검과 보완 제안은 `docs/audit-2026-12-24.md` (적용은 찬우 결정 대기).
- **서비스워커**: 캐시 `pet-food-calc-v5-3`.

## 미확인·남은 일
- 실기기 소프트 키보드·세이프에어리어·하드웨어 뒤로가기 (에뮬레이션만)
- Dots AKC·TICA 원문 대조, Gem EN/JA 신규 문장 교차 검수

## 참여
파누(총괄·최종 검수) · Dots(데이터·공식·테스트) · 뮤지(UX·카피) · Gem(다국어·검수) · Claude(구현·배포)

## 2026-12-24 법적·공유 페이지 (찬우님 결정: 추천대로)
- `404.html`(없는 주소 안내, noindex)과 `privacy.html`(개인정보처리방침, 코드에서 확인한 브라우저 저장값·외부 요청만 기재, 문의는 GitHub Issues), `og-image.png`(1200×630 공유 이미지)와 `og:image` 태그, 첫 페이지 `<link rel="privacy-policy">` 추가.
- 계산 로직·기존 화면 문구는 그대로. 서비스 워커 캐시 이름은 올리지 않음(첫 페이지는 네트워크 우선이라 바로 반영).
- `ops/predeploy.json`의 `optional`을 비워 404·privacy·og:image를 필수 점검으로 올림.

## 2026-12-25 SEO Phase 1 서브페이지 7장 · GSC 인증 파일(2026-12-25 아침 GitHub 동기화)
- 라이브에 먼저 올라간(2026-12-25 00:05 KST Cloudflare Pages 직접 업로드 `948eed15`) `/dog/` `/cat/` `/per-gram/` `/opened/` `/breeds/` `/storage/` `/faq/` 7장과 `sitemap.xml`(8 URL, `lastmod` 2026-12-24)을 `main`·`gh-pages`에 같은 byte로 커밋했다. 화면 문구·계산 로직·서비스 워커 캐시(`pet-food-calc-v5-3`)는 바꾸지 않음.
- `google958add09e59c6094.html`(53B) + 같은 내용 `google958add09e59c6094.txt` + `_redirects`(GSC `.html` 주소만 `.txt`로 200 프록시 — Pages 기본 308 회피) + `_headers` 1항목 추가. Google Search Console `https://pet-food-calc-18c.pages.dev/` 속성 HTML 파일 인증·`sitemap.xml` 제출용.
- 서브페이지 7장은 공유 이미지가 없다(`twitter:card` summary) → `ops/predeploy.json` `optional`에 `og:image`를 되돌려 이 항목만 경고로 둔다. 첫 페이지 `og:image`는 `tests/verify.py` ㊸에서 확인.
- `tests/verify.py` ㊸: sitemap 기대값을 8 URL·`lastmod 2026-12-24`로 갱신, 7장 200·noindex 없음·`<meta name="robots">` 없음·canonical, GSC 인증 파일 200·본문, `_redirects` 규칙 확인 추가.
- 상세: `docs/seo-phase1.md`.
- 검증(2026-12-25 아침): `tests/verify.py`·`ops/predeploy_check.py` 결과는 같은 날 작업 보고 참조.

## v5.4 변경 (2026-12-27, PC 풀폭·2단 sticky)
- **데스크톱 ≥1024px**: `@media (min-width: 1024px)` 블록만 추가(모바일 규칙 무변경). `.app-frame` 프레임 해체(폭 100%, 둥근 모서리·그림자·내부 스크롤 해제).
- **상단 바**: `.app-head` 풀폭 `sticky; top:0; height:56px; z-index:50`, 좌우 패딩 `max(24px, calc((100% - 1280px)/2))`.
- **2단 격자**: `.app-main` `grid-template-columns: minmax(0,1fr) 476px; column-gap:20px; max-width:1280px`. 왼쪽 `#stepInput`(입력) / 오른쪽 `#stepResult`(결과)를 `hidden`이어도 `display:flex !important`로 항상 표시. `#stepResult`는 `position:sticky; top:68px; max-height:calc(100vh - 80px); overflow-y:auto`.
- **실시간 브리지 `layout.js`(신규)**: `window.PetCalc.desktopLive()`로 두 단을 함께 보여 주고 다시 맞추며, 입력·변경·클릭·언어 전환마다 결과 갱신. 모바일 폭으로 돌아가면 `restoreStep()`으로 기존 2스텝 상태 복원. 계산 로직·데이터 변경 없음.
- **서비스 워커**: `CACHE_NAME = pet-food-calc-v5-4`, 사전 캐시에 `./layout.js` 추가.
- **테스트**: `tests/verify.py` 데스크톱 검사를 2단·sticky·실시간 갱신(사료 가격 32,000→36,000원 ⇒ 급여량 기준 결과 즉시 갱신)으로 교체, 기본 뷰포트를 모바일 390×844로 되돌림.

## v5.5 변경 (2026-12-28 감사 TOP 10 패치, 작업 브랜치 `audit/top10-2026-12-28` · 배포 전)
- `_redirects`: `/CLAUDE.md`·`/README.md`·`/docs/*`·`/ops/*`·`/tests/*` → 첫 페이지로 302(Cloudflare Pages만, GitHub Pages 사본 미적용).
- canonical·og:url·sitemap을 `/privacy.html` → `/privacy`(Pages 308 회피). `sitemap.xml` lastmod 9개 모두 2026-12-28. `ops/predeploy_check.py`가 확장자 없는 주소를 로컬 파일로 풀도록 보강.
- 서브페이지 7장·`privacy.html`에 `og:image`(1200×630, 기존 `og-image.png`)·`twitter:image` 추가, `twitter:card`를 `summary_large_image`로 통일. `ops/predeploy.json` `optional`을 비워 og:image를 필수로.
- `_headers`: `/fonts/*` `Cache-Control: public, max-age=604800` 추가.
- `sw.js`: 프리캐시 설치 시 글꼴(`.woff2`)은 `cache: 'default'`(화면이 방금 받은 HTTP 캐시 재사용 — 첫 방문 이중 다운로드 방지), 나머지는 `reload` 유지. `CACHE_NAME = pet-food-calc-v5-5`.
- 대비 4.5:1 미달 토큰 상향: `--moss #5c7a52 → #4a6840`(`.badge-soft` 배경 #e9e0cf 위 3.68→4.79), `--carrot-ink #fff8ee → #2b1a0a`(`.badge-carrot` 배경 #e8843c 위 2.55→6.21), `.mini-presets button.on` 색 `#b25a1e → #9c4b14`(4.06→5.18), `.feed-apply:disabled` 색 `#5c5f50 → #4d5044`(4.38→5.51).
- `tests/verify.py`: `CACHE_NAME = pet-food-calc-v5-5`, sitemap 기대값(URL `privacy`·lastmod 2026-12-28) 갱신.

## v5.6 변경 (2026-12-28 Dots 교차 검증 보완, 작업 브랜치 `audit/top10-2026-12-28` · 배포 전)
- **`sw.js` activate 캐시 삭제 범위 제한**: `keys.filter(k => k !== CACHE_NAME)` → `keys.filter(k => k.startsWith('pet-food-calc-') && k !== CACHE_NAME)`. 같은 origin(`supanu-a.github.io`)의 다른 앱 캐시를 지우지 않는다. `CACHE_NAME = pet-food-calc-v5-6`.
- **`sw.js` 오프라인 문서 폴백 분리**: 페이지 이동은 네트워크 우선 → 오프라인이면 문서별 캐시(`cache.put(new Request(req.url), ...)`) → 앱 셸(`/`·`/index.html`)만 사전 캐시 `index.html` → 캐시에 없는 문서(`/privacy` 등)는 계산기를 돌려주지 않고 간결한 오프라인 안내(HTTP 503, 3개 언어) 반환.
- **개인정보처리방침(KO/EN/JA) 정정**: `privacy.html`과 `i18n/*.json`의 `legal.privacyBody`·`footer.disclaimer2`, 서브페이지 7장 푸터, `faq/index.html`(본문·JSON-LD)에서 "입력값은 서버로 전송되지 않습니다" 같은 단정을 제거. 비교값(반려동물 종류·급여량·개봉일·유통기한·보관일·사료·간식 이름·용량·가격)은 주소(URL)에 담기며 새로고침·공유·호스팅 접속 로그·Referer로 전달될 수 있고, 이름 칸에 민감정보를 넣지 말 것, 품종·체중·생애주기·건강 상태(질환)는 브라우저 로컬 저장소에만 둔다는 내용으로 교체.
- `tests/verify.py`: `CACHE_NAME = pet-food-calc-v5-6`, 타 앱 센티널 캐시 보존·오프라인 문서 폴백(문서별 캐시 `/faq/` · 미캐시 문서 503) 테스트 추가, 개인정보 문구(모달·정적 페이지·i18n 3개 언어) 검증 갱신.

## 2026-12-31 톤 통일 (작업 브랜치 `impeccable/unify-tone`, 배포 전)
- tools-123·4호와 같은 헤더·카드·버튼 톤(뉴트럴 바탕, 얇은 선, 카드 14px·컨트롤 10px, 먹색 버튼, 인디고 강조). 계산식·데이터·head 메타·id/data-* 무변경.
- 캐시명 `pet-food-calc-v5-8`. 테스트의 캐시명 기대값 갱신.
- 검증: 로직 테스트 + `tests/verify.py` 통과.
