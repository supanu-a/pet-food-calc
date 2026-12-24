#!/usr/bin/env bash
# 배포 전 검증: 브라우저 없는 테스트 → (가능하면) 브라우저 테스트 → 배포 전 점검
# 실패가 하나라도 있으면 종료 코드 1. 브라우저가 없으면 브라우저 테스트는 "건너뜀"으로 표시.
# BROWSER_TESTS=1 이면 브라우저 확인 없이 브라우저 테스트를 강제로 돌림.
set -uo pipefail
cd "$(dirname "$0")/.."
fail=0
run() { echo; echo "▶ $*"; "$@" || { echo "✗ 실패: $*"; fail=1; }; }
browser_tests() {
  if [ "${BROWSER_TESTS:-0}" = 1 ] || python3 ops/browser_ok.py; then run "$@";
  else echo; echo "⏭ 건너뜀: $* (Playwright·Chromium 없음 — 찬우님 PC에서 실행)"; fi
}
run node tests/health-logic-test.js
browser_tests python3 tests/verify.py
run python3 ops/predeploy_check.py .
echo
if [ $fail = 0 ]; then echo "검증 통과"; else echo "검증 실패 — 배포하지 마세요"; fi
exit $fail
