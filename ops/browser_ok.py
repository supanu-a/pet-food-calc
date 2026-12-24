"""Playwright와 Chromium을 실제로 띄울 수 있으면 종료 코드 0."""
import sys
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        p.chromium.launch().close()
except Exception as e:
    print(f"브라우저 없음: {str(e).splitlines()[0][:120]}")
    sys.exit(1)
