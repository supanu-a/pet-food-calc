#!/usr/bin/env bash
# 배포 순서: main 확인 → 깨끗한 작업 트리 → origin/main 최신 → ops/verify.sh 통과 → push
# Cloudflare Pages는 main 푸시에 자동 재배포. GitHub Pages 사본의 gh-pages는 2026-12-24 기준 main보다 2커밋 뒤라, 맞출지 찬우님이 정할 때까지 자동으로 올리지 않음.
set -euo pipefail
cd "$(dirname "$0")/.."
SYNC_GH_PAGES=0
branch=$(git rev-parse --abbrev-ref HEAD)
[ "$branch" = main ] || { echo "main 브랜치에서만 배포해요 (지금: $branch)"; exit 1; }
if [ -n "$(git status --porcelain)" ]; then echo "커밋 안 된 변경이 있어요. 커밋한 뒤 다시 실행하세요."; git status --short; exit 1; fi
git fetch -q origin main
git merge-base --is-ancestor origin/main HEAD || { echo "origin/main에 내 쪽에 없는 커밋이 있어요. git pull --rebase origin main 후 다시 실행하세요."; exit 1; }
bash ops/verify.sh
git push origin HEAD:main
if [ "$SYNC_GH_PAGES" = 1 ]; then
  git push origin HEAD:gh-pages   # main과 같은 커밋으로 (빨리감기만, 갈라져 있으면 실패하고 멈춤)
else
  if git fetch -q origin gh-pages 2>/dev/null && [ "$(git rev-parse FETCH_HEAD)" != "$(git rev-parse HEAD)" ]; then
    echo "참고: gh-pages($(git rev-parse --short FETCH_HEAD))가 main과 다릅니다. 맞출지는 찬우님 결정."
  fi
fi
echo "푸시 완료: $(git rev-parse --short HEAD)"
echo "다음: 1~2분 뒤 bash ops/verify_live.sh 로 공개 주소 확인"
