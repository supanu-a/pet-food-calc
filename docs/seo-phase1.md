# SEO Phase 1 — 서브페이지 7장 (2026-12-24)

- 대표 주소: `https://pet-food-calc-18c.pages.dev/`
- 초안 근거: `work/seo-phase1-drafts/MANIFEST.md`(같은 날 로컬 초안 — 이 저장소 밖 작업 기록). 원고·숫자는 `build_pet_pages.py`가 저장소의 `breeds.js`·`nutrition.js`·`app.js` 로직을 그대로 복제해 만들었고, 실제 계산기 DOM과 대조(`crosscheck-last-run.json`)했다.
- 7장 모두 자체 완결형 `index.html`(인라인 CSS·JSON-LD, 외부 JS 0). 폰트만 `../fonts/*.woff2`.
- 모든 페이지: `canonical` = `og:url` = 자기 주소, breadcrumb 3단(계산기 → 도구 홈 → 페이지), 상단 `← 계산기로`(`/`), 푸터에 허브 `https://tools-123.pages.dev/`. `aggregateRating`·`review` 없음, 광고·제휴 링크 0.
- 공통 면책: "수의사 검수를 받지 않았습니다" · "단순 참고용 계산입니다" · 기준일 2026-12-24.
- 공유 이미지(`og:image`)는 두지 않았다 — `twitter:card` = `summary`. 그래서 `ops/predeploy.json`의 `optional`에 `og:image`가 있다.

| 슬러그 | `<title>` | H1 | JSON-LD | FAQ(화면=LD) |
|---|---|---|---|---|
| `/dog/` | 강아지 사료 하루 급여량·한 봉지 소진일 계산 \| 사료·간식 계산기 | 강아지 사료, 하루에 얼마나 먹을까? | BreadcrumbList, WebApplication, FAQPage | 5 |
| `/cat/` | 고양이 사료 하루 급여량·소진일 계산 — RER·MER 기준 | 고양이 사료, 하루 얼마나 줄까? | BreadcrumbList, WebApplication, FAQPage | 4 |
| `/per-gram/` | 사료 100g당 실제 가격 계산 — 대용량이 진짜 싼가 | 대용량 사료, 진짜 싼가요? | BreadcrumbList, Article, FAQPage | 4 |
| `/opened/` | 사료 개봉 후 유통기한·보관 기간 — 며칠 안에 먹어야 하나 | 개봉한 사료, 언제까지 먹여도 될까? | BreadcrumbList, Article, FAQPage | 4 |
| `/breeds/` | 품종별 사료 참고 급여량 — 강아지 18종·고양이 13종 | 품종별 참고 급여량 | BreadcrumbList, Article | — |
| `/storage/` | 사료 보관과 계량 — 밀폐용기·계량컵·주방저울 고르기 | 사료 보관과 계량, 이렇게 하세요 | BreadcrumbList, Article, FAQPage | 4 |
| `/faq/` | 사료·간식 계산기 자주 묻는 질문 — 급여량·보관·단가 | 자주 묻는 질문 | BreadcrumbList, FAQPage | 9 |

- `sitemap.xml`: 본체 + 7장 = 8 URL, `lastmod` 2026-12-24.
- `storage/`의 제휴 자리(`PHASE-3-PARTNER-SLOT`)는 비활성 주석만 있다.
- 배포 이력: 2026-12-25 00:05 KST Cloudflare Pages 직접 업로드(`948eed15-f109-41ac-8757-5be86d3c3545`)로 먼저 라이브에 올라갔고, 2026-12-25 아침 GitHub `main`에 동기화했다(같은 파일 byte 동일). GSC 소유권 인증 파일(`google958add09e59c6094.html`)과 `_redirects`(GSC `.html` → `.txt` 200 프록시)·`_headers` 항목을 같은 커밋에 넣었다.
