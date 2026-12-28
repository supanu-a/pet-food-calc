#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""사료·간식 계산기 — 자동 검증 13개 (Playwright, Python)
(Farmer's Dog 리디자인 · 2스텝 입력 → 확인 → 결과)

실행:
    python3 work/pet-food-calc/tests/verify.py

- 로컬 정적 서버(127.0.0.1 임의 포트)로 work/pet-food-calc 를 띄우고 headless Chromium으로 검증한다.
- 스크린샷은 기본으로 downloads/pet-food-calc/screenshots/ 에 저장한다(SCREENSHOT_DIR 환경변수로 변경 가능).
- 결과 요약은 stdout, 상세는 tests/last-run.json 에 남긴다.
- 검증 범위:
  ① 기본 시나리오(150g·45일 → B 승) + 2스텝 첫 화면(Step 1) 위생
  ② 하루 급여량 0g/빈칸 → 계산 불가 (NaN/Infinity 없음)
  ③ 유통기한 과거·당일·단축(10일) → 계산 불가 및 유효 소비량 반영
  ④ 카드 용량 단위 토글(g/kg)·쉼표 가격
  ⑤ 전체 단위 체계 전환(g·kg ↔ oz·lb, 100g당 ↔ 1lb당)
  ⑥ 언어 전환(KO→EN→JA)·통화·이름 자동 치환·localStorage·브라우저 언어 자동 감지
  ⑦ 반려동물 칩·종류별 프리셋 4종·하루 급여량 프리셋
  ⑧ 조건 링크 복사·URL 복원·잘못된 파라미터 방어
  ⑨ AI 티/내부 문구 비노출·법적 고지 모달·i18n 키 무결성
  ⑩ PWA(manifest·아이콘·서비스 워커·캐시)·Cloudflare 준비 파일
  ⑪ 레이아웃(390×844 / 1280×800, Step 1·Step 2)·가로/세로 넘침 0·₩ 글리프·스크린샷 4장
  ⑫ 경계값(동률·0원·카드별 계산 불가·거대 수치·오늘 날짜 파라미터)
  ⑬ 2스텝 전환(확인 → 결과 → 다시 입력)·접이식·입력값 localStorage 복원
"""
from __future__ import annotations

import functools
import http.server
import json
import math
import os
import re
import socketserver
import struct
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE_DIR = HERE.parent                      # work/pet-food-calc
WORKSPACE = HERE.parents[2]                 # /workspace
SHOT_DIR = Path(os.environ.get('SCREENSHOT_DIR', str(WORKSPACE / 'downloads' / 'pet-food-calc' / 'screenshots')))
REPORT_PATH = HERE / 'last-run.json'
TODAY = '2026-12-22'
KST = timezone(timedelta(hours=9))
LB = 453.59237
OZ = 28.349523125
PER_LB_FACTOR = LB / 100.0
CACHE_NAME = 'pet-food-calc-v5-6'
SHOT_NAMES = [
    'farmersdog-mobile-step1.png',
    'farmersdog-mobile-step2.png',
    'farmersdog-desktop-step1.png',
    'farmersdog-desktop-step2.png',
    'v53-input-390.png',
]


def _ensure_chrome_libs() -> str | None:
    """이 환경의 chromium_headless_shell 은 libnspr4 등이 시스템에 없어, 추출해 둔 chromedeps 경로를 LD_LIBRARY_PATH에 붙인다."""
    candidates = [
        os.environ.get('CHROME_DEPS_DIR', ''),
        str(WORKSPACE / 'tmp' / 'chromedeps' / 'root' / 'usr' / 'lib' / 'x86_64-linux-gnu'),
        '/workspace/tmp/chromedeps/root/usr/lib/x86_64-linux-gnu',
    ]
    cur = os.environ.get('LD_LIBRARY_PATH', '')
    for c in candidates:
        if c and Path(c).is_dir():
            parts = [p for p in cur.split(':') if p]
            if c not in parts:
                os.environ['LD_LIBRARY_PATH'] = c + (':' + cur if cur else '')
            return c
    return None


_ensure_chrome_libs()
from playwright.sync_api import sync_playwright  # noqa: E402


# ---------------------------------------------------------------------------
# 로컬 정적 서버
# ---------------------------------------------------------------------------
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: D401
        pass


class Server:
    def __init__(self, directory: Path):
        handler = functools.partial(QuietHandler, directory=str(directory))
        self.httpd = socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.base = f'http://127.0.0.1:{self.port}'
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


# ---------------------------------------------------------------------------
# 숫자/표시 기대값 헬퍼
# ---------------------------------------------------------------------------
def half_up(v, digits: int = 0) -> Decimal:
    q = Decimal('1') if digits == 0 else Decimal('1.' + '0' * digits)
    return Decimal(str(v)).quantize(q, rounding=ROUND_HALF_UP)


def won(v) -> str:
    return '₩' + f'{int(half_up(v, 0)):,}'


def usd(v) -> str:
    return '$' + f'{half_up(v, 2):,.2f}'


def jpy(v) -> str:
    return '￥' + f'{int(half_up(v, 0)):,}'


def png_size(data: bytes):
    if len(data) < 24 or data[:8] != b'\x89PNG\r\n\x1a\n':
        return None
    w, h = struct.unpack('>II', data[16:24])
    return w, h


def close_to(a, b, tol=1e-4):
    return a is not None and abs(a - b) <= tol


# ---------------------------------------------------------------------------
# 결과 기록
# ---------------------------------------------------------------------------
RESULTS = []


class Checks:
    def __init__(self):
        self.items = []

    def check(self, name, ok, actual=None):
        self.items.append({'name': name, 'ok': bool(ok), 'actual': actual})
        return bool(ok)

    def eq(self, name, actual, expected):
        ok = actual == expected
        return self.check(name, ok, {'actual': actual, 'expected': expected})

    def close(self, name, actual, expected, tol=1e-3):
        ok = isinstance(actual, (int, float)) and abs(actual - expected) <= tol
        return self.check(name, ok, {'actual': actual, 'expected': expected, 'tol': tol})

    def contains(self, name, text, needle):
        ok = needle in (text or '')
        return self.check(name, ok, {'text': (text or '')[:300], 'needle': needle})

    def not_contains(self, name, text, needle):
        ok = needle not in (text or '')
        return self.check(name, ok, {'text': (text or '')[:300], 'needle': needle})

    @property
    def failed(self):
        return [i for i in self.items if not i['ok']]


def run_test(num, title, fn, browser):
    c = Checks()
    shots = []
    t0 = time.time()
    err = None
    try:
        fn(browser, c, shots)
    except Exception as exc:  # noqa: BLE001
        err = f'{type(exc).__name__}: {exc}'
        c.check('테스트 실행 예외 없음', False, err)
        traceback.print_exc()
    passed = len(c.failed) == 0 and err is None
    RESULTS.append({
        'id': num, 'title': title, 'passed': passed,
        'checks': c.items, 'screenshots': shots,
        'duration_ms': int((time.time() - t0) * 1000), 'error': err,
    })
    mark = 'PASS' if passed else 'FAIL'
    print(f'[{mark}] {num}. {title}  ({len(c.items) - len(c.failed)}/{len(c.items)} checks)')
    for f in c.failed:
        print(f'        ✗ {f["name"]} → {f["actual"]}')
    if err:
        print(f'        ! {err}')


# ---------------------------------------------------------------------------
# 브라우저 헬퍼
# ---------------------------------------------------------------------------
BASE = ''


def open_page(browser, viewport=None, today=TODAY, locale='ko-KR', query='', url=None, dsf=1):
    ctx = browser.new_context(
        viewport=viewport or {'width': 390, 'height': 844},  # 기본은 모바일(2스텝) — 데스크톱 레이아웃은 t11·t15 가 1280×800 으로 따로 검증
        locale=locale,
        device_scale_factor=dsf,
    )
    page = ctx.new_page()
    page_errors = []
    console_errors = []
    requests = []
    failed_requests = []
    page.on('pageerror', lambda e: page_errors.append(str(e)))
    page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
    page.on('request', lambda r: requests.append(r.url))
    page.on('requestfailed', lambda r: failed_requests.append(r.url))
    ctx.route('https://**', lambda route: route.abort())
    ctx.route('http://**', lambda route: route.abort() if '127.0.0.1' not in route.request.url else route.continue_())
    if url is None:
        parts = []
        if today:
            parts.append('today=' + today)
        if query:
            parts.append(query)
        url = f'{BASE}/' + ('?' + '&'.join(parts) if parts else '')
    page.goto(url, wait_until='load')
    wait_ready(page)
    return {
        'ctx': ctx, 'page': page, 'page_errors': page_errors,
        'console_errors': console_errors, 'requests': requests,
        'failed_requests': failed_requests, 'url': url,
    }


def wait_ready(page):
    page.wait_for_function('window.PetCalc && window.PetCalc.ready === true', timeout=15000)


def st(page):
    return page.evaluate('window.PetCalc.getState()')


def comp(page):
    return page.evaluate('window.PetCalc.compute()')


def txt(page, sel):
    return page.locator(sel).first.inner_text().strip()


def body_text(page):
    return page.evaluate('document.body.innerText')


def shot(page, name, shots, full_page=False):
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SHOT_DIR / name
    page.screenshot(path=str(path), full_page=full_page)
    shots.append(str(path))
    return path


def no_bad_numbers(c, page, label=''):
    text = body_text(page)
    for bad in ['NaN', 'Infinity', 'undefined']:
        c.check(f'{label} 화면에 {bad} 없음', bad not in text, bad)
    return text


def click_unit(page, card: str, unit: str):
    page.click(f'#{card}UnitGroup .seg-btn[data-unit="{unit}"]')


def ensure_step1(page):
    if page.locator('#stepResult').is_visible():
        page.click('#backBtn')
        page.wait_for_function('document.getElementById("stepInput").hidden === false')


def show_result(page):
    if page.locator('#stepInput').is_visible():
        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(60)


def open_folds(page):
    page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true; })")
    page.wait_for_timeout(40)


def close_folds(page):
    page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = false; })")


def open_settings(page):
    ensure_step1(page)
    page.evaluate("document.getElementById('moreSettings').open = true")
    page.wait_for_timeout(40)


def assert_default_ko(c, page, label='default'):
    show_result(page)
    open_folds(page)
    c.eq(f'{label}: 결과 라벨 B · 100g당', txt(page, '#resultLabel'), 'B · 100g당')
    c.eq(f'{label}: 초대형 숫자 ₩1,067', txt(page, '#resultBig'), won(32000 / 3000 * 100))
    c.eq(f'{label}: 한 줄 비교', txt(page, '#verdictMain'), 'A보다 100g당 ₩252 더 저렴')
    c.eq(f'{label}: 카드 A 배지 5.25kg 남음', txt(page, '#aBadges'), '5.25kg 남음')
    c.eq(f'{label}: 카드 A 줄', txt(page, '#aLine'), '100g당 표시 ₩742 → 실제 ₩1,319')
    c.eq(f'{label}: 카드 B 배지 없음', txt(page, '#bBadges'), '')
    c.eq(f'{label}: 카드 B 줄', txt(page, '#bLine'), '기한 내 완식 · 100g당 ₩1,067')
    c.eq(f'{label}: 화면 표시 100g당 A ₩742', txt(page, '#aShowPer'), won(89000 / 12000 * 100))
    c.eq(f'{label}: 화면 실제 100g당 A ₩1,319', txt(page, '#aTrue'), won(89000 / 6750 * 100))
    c.eq(f'{label}: 화면 남는 양 A 5.25kg', txt(page, '#aLeft'), '5.25kg')
    c.eq(f'{label}: 화면 실제 100g당 B ₩1,067', txt(page, '#bTrue'), won(32000 / 3000 * 100))
    c.eq(f'{label}: 화면 B 남는 양 기한 내 완식', txt(page, '#bLeft'), '기한 내 완식')


DEFAULT_STATE = {
    'lang': 'ko', 'unitSystem': 'metric', 'pet': 'dog', 'daily': 150, 'keep': 45,
    'open': TODAY, 'expiry': '',
    'a': {'name': '대용량 12kg', 'grams': 12000, 'price': 89000, 'unit': 'kg'},
    'b': {'name': '소포장 3kg', 'grams': 3000, 'price': 32000, 'unit': 'kg'},
    'preset': 'dogDry',
}


# ---------------------------------------------------------------------------
# ① 기본 시나리오 + Step 1 위생
# ---------------------------------------------------------------------------
def t1(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        s = st(page)
        for k in ['lang', 'unitSystem', 'pet', 'daily', 'keep', 'open', 'expiry', 'preset']:
            c.eq(f'기본 상태 {k}', s[k], DEFAULT_STATE[k])
        c.eq('기본 A 이름', s['a']['name'], '대용량 12kg')
        c.eq('기본 A 용량 12,000g', s['a']['grams'], 12000)
        c.eq('기본 A 가격 89,000', s['a']['price'], 89000)
        c.eq('기본 A 단위 kg', s['a']['unit'], 'kg')
        c.eq('기본 B 이름', s['b']['name'], '소포장 3kg')
        c.eq('기본 B 용량 3,000g', s['b']['grams'], 3000)
        c.eq('기본 B 가격 32,000', s['b']['price'], 32000)
        c.eq('기본 B 단위 kg', s['b']['unit'], 'kg')

        # --- Step 1 (1 / 2) 입력 화면 ---
        c.eq('처음엔 Step 1 입력 화면', page.locator('#stepInput').is_visible(), True)
        c.eq('처음엔 Step 2 결과 숨김', page.locator('#stepResult').is_hidden(), True)
        c.eq('단계 표시 1 / 2', txt(page, '#stepTag'), '1 / 2')
        c.eq('body data-step input', page.evaluate('document.body.dataset.step'), 'input')
        c.eq('확인 버튼 보임', page.locator('#confirmBtn').is_visible(), True)
        c.eq('확인 버튼 문구', txt(page, '#confirmBtn'), '확인')
        c.eq('세부 설정 접힘', page.evaluate("document.getElementById('moreSettings').open"), False)
        c.eq('결과 자세히 접힘', page.evaluate("document.getElementById('detailFold').open"), False)

        step1_text = body_text(page)
        for must in ['하루 급여량', '개봉 후 소진기한', '용량', '가격', '확인']:
            c.contains(f'Step 1 핵심 라벨 "{must}"', step1_text, must)
        for hidden_txt in [
            '보관 일수는 일반 권장치', '단순 참고용 계산입니다', '비공식 독립 도구',
            '종류별 프리셋', '조건 링크 복사', '개봉 후 소진일과 버려지는 양까지',
            '자동으로', '입력하면', '눌러서', 'JSON', 'json', 'v2', 'v1',
        ]:
            c.not_contains(f'Step 1에 부연/내부 문구 "{hidden_txt}" 없음', step1_text, hidden_txt)
        c.eq('sr-only H1 존재', txt(page, '#pageTitle'), '대용량이 진짜 싼가?')

        c.eq('입력: 하루 급여량 150', page.locator('#daily').input_value(), '150')
        c.eq('입력: 권장 소비기한 45', page.locator('#keepDays').input_value(), '45')
        c.eq('입력: 개봉일 기본 오늘', page.locator('#openDate').input_value(), TODAY)
        c.eq('입력: 유통기한 비어 있음', page.locator('#expiryDate').input_value(), '')
        c.eq('입력: A 용량 12', page.locator('#aValue').input_value(), '12')
        c.eq('입력: A 가격 89,000', page.locator('#aPrice').input_value(), '89,000')
        c.eq('입력: B 용량 3', page.locator('#bValue').input_value(), '3')
        c.eq('입력: B 가격 32,000', page.locator('#bPrice').input_value(), '32,000')
        c.eq('입력: A 이름', page.locator('#aName').input_value(), '대용량 12kg')
        c.eq('입력: B 이름', page.locator('#bName').input_value(), '소포장 3kg')

        r = comp(page)
        c.eq('계산: 기본 조건 유효', r['baseValid'], True)
        c.eq('계산: 실제 유효일 45일', r['validDays'], 45)
        a, b = r['cards']['a'], r['cards']['b']
        c.eq('계산: A 유효', a['valid'], True)
        c.eq('계산 A: 예상 소진일 80일', a['consumptionDays'], 80)
        c.eq('계산 A: 유효 소비량 6,750g', a['effectiveG'], 6750)
        c.eq('계산 A: 남는 양 5,250g', a['leftoverG'], 5250)
        c.close('계산 A: 표시 100g당 741.67', a['displayPer100'], 89000 / 12000 * 100, 1e-6)
        c.close('계산 A: 실제 100g당 1,318.52', a['truePer100'], 89000 / 6750 * 100, 1e-6)
        c.eq('계산 A: 과금 일수 45일', a['days'], 45)
        c.close('계산 A: 하루 식비 1,977.78', a['dailyCost'], 89000 / 45, 1e-6)
        c.eq('계산 A: 소진 예정일 2027-03-12', a['finishDate'], '2027-03-12')
        c.eq('계산 B: 예상 소진일 20일', b['consumptionDays'], 20)
        c.eq('계산 B: 유효 소비량 3,000g', b['effectiveG'], 3000)
        c.eq('계산 B: 남는 양 0g', b['leftoverG'], 0)
        c.close('계산 B: 실제 100g당 1,066.67', b['truePer100'], 32000 / 3000 * 100, 1e-6)
        c.eq('계산 B: 과금 일수 20일', b['days'], 20)
        c.close('계산 B: 하루 식비 1,600', b['dailyCost'], 1600, 1e-6)
        c.eq('계산 B: 소진 예정일 2027-01-11', b['finishDate'], '2027-01-11')
        c.eq('계산: 승자 B', r['verdict']['winner'], 'B')
        c.close('계산: 100g당 차이 251.85', r['verdict']['diff'], (89000 / 6750 - 32000 / 3000) * 100, 1e-6)

        # Step 1에서 확인을 누르기 전에는 결과가 계산만 되어 있고 화면에는 보이지 않음
        c.eq('확인 전 결과 숨김', page.locator('#stepResult').is_hidden(), True)

        # --- 확인 → Step 2 (2 / 2) 결과 화면 ---
        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(80)
        c.eq('확인 후 Step 1 숨김', page.locator('#stepInput').is_hidden(), True)
        c.eq('확인 후 Step 2 표시', page.locator('#stepResult').is_visible(), True)
        c.eq('단계 표시 2 / 2', txt(page, '#stepTag'), '2 / 2')
        c.eq('body data-step result', page.evaluate('document.body.dataset.step'), 'result')
        c.eq('Step 2 처음엔 자세히 접힘', page.evaluate("document.getElementById('detailFold').open"), False)
        c.eq('판정 상태 win', page.locator('#verdictBar').get_attribute('data-state'), 'win')

        step2_text = body_text(page)
        for must in ['2 / 2', 'B · 100g당', '₩1,067', 'A보다 100g당 ₩252 더 저렴', '5.25kg 남음',
                     '표시 ₩742 → 실제 ₩1,319', 'B안', '기한 내 완식 · 100g당 ₩1,067', '자세히 보기', '다시 입력']:
            c.contains(f'Step 2 첫 화면 "{must}"', step2_text, must)
        for hidden_txt in ['하루 식비', '단순 참고용 계산입니다', '조건 링크 복사', '예상 소진일']:
            c.not_contains(f'Step 2 접힌 상세에 "{hidden_txt}" 숨김', step2_text, hidden_txt)

        c.eq('카드 A 줄', txt(page, '#aLine'), '100g당 표시 ₩742 → 실제 ₩1,319')
        c.eq('카드 A 배지', txt(page, '#aBadges'), '5.25kg 남음')
        c.eq('카드 A 배지 클래스 carrot', 'badge-carrot' in (page.locator('#aBadges .badge').get_attribute('class') or ''), True)
        c.eq('카드 B 줄', txt(page, '#bLine'), '기한 내 완식 · 100g당 ₩1,067')
        c.eq('카드 B 배지 없음', page.locator('#bBadges .badge').count(), 0)
        c.eq('승자 카드 B 강조', 'is-winner' in (page.locator('#cardB').get_attribute('class') or ''), True)
        c.eq('패자 카드 A 비강조', 'is-winner' in (page.locator('#cardA').get_attribute('class') or ''), False)
        c.eq('패자 카드 A 표시', 'is-loser' in (page.locator('#cardA').get_attribute('class') or ''), True)

        # 자세히 보기 펼침 → 상세 지표
        open_folds(page)
        c.eq('상세 A 이름', txt(page, '#aDetailName'), '대용량 12kg')
        c.eq('상세 B 이름', txt(page, '#bDetailName'), '소포장 3kg')
        c.eq('화면 A: 표시 100g당 ₩742', txt(page, '#aShowPer'), '₩742')
        c.eq('화면 A: 예상 소진일 80일', txt(page, '#aDays'), '80일 필요')
        c.eq('화면 A: 소진일 2027년 3월 12일', comp(page)['cards']['a']['finishDate'], '2027-03-12')
        c.eq('화면 A: 기한 초과 표기', txt(page, '#aFinish'), '기한 45일 안에 다 못 먹음')
        c.eq('화면 A: 남는 양 5.25kg', txt(page, '#aLeft'), '5.25kg')
        c.eq('화면 A: 실제 100g당 ₩1,319', txt(page, '#aTrue'), '₩1,319')
        c.eq('화면 A: 하루 식비 ₩1,978', txt(page, '#aDaily'), '₩1,978')
        c.eq('화면 B: 표시 100g당 ₩1,067', txt(page, '#bShowPer'), '₩1,067')
        c.eq('화면 B: 예상 소진일 20일', txt(page, '#bDays'), '20일')
        c.contains('화면 B: 소진일 2027년 1월 11일', txt(page, '#bFinish'), '2027년 1월 11일')
        c.eq('화면 B: 남는 양 없음 → 기한 내 완식', txt(page, '#bLeft'), '기한 내 완식')
        c.eq('화면 B: 실제 100g당 ₩1,067', txt(page, '#bTrue'), '₩1,067')
        c.eq('화면 B: 하루 식비 ₩1,600', txt(page, '#bDaily'), '₩1,600')
        c.eq('자세히: 조건 링크 복사 버튼', txt(page, '#copyLinkBtn'), '조건 링크 복사')
        c.contains('자세히: 면책1', txt(page, '.disclaimers p >> nth=0'), '단순 참고용 계산입니다')
        c.contains('자세히: 면책2', txt(page, '.disclaimers p >> nth=1'), '비교값은 주소(URL)에 담깁니다')

        page.click('#backBtn')
        page.wait_for_function('document.getElementById("stepInput").hidden === false')
        c.eq('다시 입력 → Step 1 복귀', page.locator('#stepInput').is_visible(), True)
        c.eq('다시 입력 → 단계 표시 1 / 2', txt(page, '#stepTag'), '1 / 2')
        c.eq('다시 입력 → 입력값 A 가격 유지', page.locator('#aPrice').input_value(), '89,000')
        c.eq('다시 입력 → 입력값 유지', st(page), DEFAULT_STATE)

        no_bad_numbers(c, page, '기본(Step 1)')
        show_result(page)
        no_bad_numbers(c, page, '기본(Step 2)')
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ② 하루 급여량 0g/빈칸 → 계산 불가
# ---------------------------------------------------------------------------
def t2(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        assert_default_ko(c, page, '초기')
        for raw, label in [('0', '0g'), ('', '빈칸'), ('abc', '문자'), ('-5', '음수')]:
            ensure_step1(page)
            page.fill('#daily', raw)
            show_result(page)
            open_folds(page)
            r = comp(page)
            c.eq(f'{label}: 기본 조건 무효', r['baseValid'], False)
            c.contains(f'{label}: 오류 사유 daily', ','.join(r['errors']), 'daily')
            c.eq(f'{label}: 판정 종류 invalid', r['verdict']['kind'], 'invalid')
            c.eq(f'{label}: 판정 상태 invalid', page.locator('#verdictBar').get_attribute('data-state'), 'invalid')
            c.eq(f'{label}: 큰 글씨 계산 불가', txt(page, '#resultBig'), '계산 불가')
            c.eq(f'{label}: 결과 라벨 숨김', page.locator('#resultLabel').is_hidden(), True)
            c.eq(f'{label}: 한 줄 비교 숨김', page.locator('#verdictMain').is_hidden(), True)
            c.eq(f'{label}: 사유 하루 급여량 0g', txt(page, '#verdictReason'), '하루 급여량 0g')
            c.eq(f'{label}: 카드 A 줄 계산 불가', txt(page, '#aLine'), '계산 불가')
            c.eq(f'{label}: 카드 B 줄 계산 불가', txt(page, '#bLine'), '계산 불가')
            for sel in ['#aShowPer', '#aDays', '#aLeft', '#aTrue', '#aDaily', '#bShowPer', '#bDays', '#bLeft', '#bTrue', '#bDaily']:
                c.eq(f'{label}: {sel} 계산 불가', txt(page, sel), '계산 불가')
            c.eq(f'{label}: A 배지 없음', txt(page, '#aBadges'), '')
            c.eq(f'{label}: B 배지 없음', txt(page, '#bBadges'), '')
            c.eq(f'{label}: 승자 강조 없음', page.locator('.rcard.is-winner').count(), 0)
            no_bad_numbers(c, page, label)

        ensure_step1(page)
        page.fill('#daily', '150')
        assert_default_ko(c, page, '복원 후')

        # 권장 소비기한 0/빈칸
        ensure_step1(page)
        page.fill('#keepDays', '0')
        show_result(page)
        c.eq('기한 0일: 계산 불가', txt(page, '#resultBig'), '계산 불가')
        c.eq('기한 0일: 사유', txt(page, '#verdictReason'), '권장 소비기한 0일')
        ensure_step1(page)
        page.fill('#keepDays', '')
        show_result(page)
        c.eq('기한 빈칸: 계산 불가', txt(page, '#resultBig'), '계산 불가')
        ensure_step1(page)
        page.fill('#keepDays', '45')
        assert_default_ko(c, page, '기한 복원 후')

        # 개봉일 비우기 (세부 설정 접이식 안)
        open_settings(page)
        page.fill('#openDate', '')
        show_result(page)
        open_folds(page)
        c.eq('개봉일 없음: 계산 불가', txt(page, '#resultBig'), '계산 불가')
        c.eq('개봉일 없음: 사유', txt(page, '#verdictReason'), '개봉일 없음')
        c.eq('개봉일 없음: A 실제 단가 계산 불가', txt(page, '#aTrue'), '계산 불가')
        open_settings(page)
        page.fill('#openDate', TODAY)
        assert_default_ko(c, page, '개봉일 복원 후')
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ③ 유통기한 과거·당일·단축
# ---------------------------------------------------------------------------
def t3(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        open_settings(page)
        page.fill('#expiryDate', '2026-12-21')
        show_result(page)
        open_folds(page)
        r = comp(page)
        c.eq('과거 유통기한: 무효', r['baseValid'], False)
        c.contains('과거 유통기한: 오류 expiry', ','.join(r['errors']), 'expiry')
        c.eq('과거 유통기한: 판정 계산 불가', txt(page, '#resultBig'), '계산 불가')
        c.eq('과거 유통기한: 사유', txt(page, '#verdictReason'), '유통기한이 개봉일 이후가 아님')
        c.eq('과거 유통기한: A 실제 단가 계산 불가', txt(page, '#aTrue'), '계산 불가')
        c.eq('과거 유통기한: B 실제 단가 계산 불가', txt(page, '#bTrue'), '계산 불가')
        no_bad_numbers(c, page, '과거 유통기한')

        open_settings(page)
        page.fill('#expiryDate', '2026-12-22')
        show_result(page)
        c.eq('당일 유통기한: 계산 불가', txt(page, '#resultBig'), '계산 불가')
        c.eq('당일 유통기한: 사유', txt(page, '#verdictReason'), '유통기한이 개봉일 이후가 아님')

        open_settings(page)
        page.fill('#expiryDate', '2027-01-01')  # 개봉일 +10일
        r = comp(page)
        c.eq('10일 유통기한: 유효', r['baseValid'], True)
        c.eq('10일 유통기한: 실제 유효일 10일', r['validDays'], 10)
        a, b = r['cards']['a'], r['cards']['b']
        c.eq('A 유효 소비량 1,500g', a['effectiveG'], 1500)
        c.eq('A 남는 양 10,500g', a['leftoverG'], 10500)
        c.close('A 실제 100g당 5,933.33', a['truePer100'], 89000 / 1500 * 100, 1e-6)
        c.eq('A 소진일은 그대로 80일', a['consumptionDays'], 80)
        c.eq('A 과금 일수 10일', a['days'], 10)
        c.close('A 하루 식비 8,900', a['dailyCost'], 8900, 1e-6)
        c.eq('B 유효 소비량 1,500g', b['effectiveG'], 1500)
        c.eq('B 남는 양 1,500g', b['leftoverG'], 1500)
        c.close('B 실제 100g당 2,133.33', b['truePer100'], 32000 / 1500 * 100, 1e-6)
        c.eq('B 과금 일수 10일', b['days'], 10)
        c.close('B 하루 식비 3,200', b['dailyCost'], 3200, 1e-6)

        show_result(page)
        open_folds(page)
        c.eq('결과 라벨 B · 100g당', txt(page, '#resultLabel'), 'B · 100g당')
        c.eq('초대형 숫자 ₩2,133', txt(page, '#resultBig'), won(32000 / 1500 * 100))
        c.eq('판정 차이 ₩3,800', txt(page, '#verdictMain'), 'A보다 100g당 ₩3,800 더 저렴')
        c.eq('카드 A 표시', txt(page, '#aLine'), '100g당 표시 ₩742 → 실제 ₩5,933')
        c.eq('카드 A 경고 배지 10.5kg 남음', txt(page, '#aBadges'), '10.5kg 남음')
        c.eq('카드 B 승자(남는 양 표기)', txt(page, '#bLine'), '1.5kg 남음 · 100g당 ₩2,133')
        c.eq('카드 B 남음 배지', txt(page, '#bBadges'), '1.5kg 남음')
        c.eq('화면 A 표시 100g당 그대로 ₩742', txt(page, '#aShowPer'), '₩742')
        c.eq('화면 A 실제 ₩5,933', txt(page, '#aTrue'), won(89000 / 1500 * 100))
        c.eq('화면 A 남는 양 10.5kg', txt(page, '#aLeft'), '10.5kg')
        c.eq('화면 A 하루 식비 ₩8,900', txt(page, '#aDaily'), '₩8,900')
        c.eq('화면 B 실제 ₩2,133', txt(page, '#bTrue'), won(32000 / 1500 * 100))
        c.eq('화면 B 남는 양 1.5kg', txt(page, '#bLeft'), '1.5kg')
        c.eq('화면 B 하루 식비 ₩3,200', txt(page, '#bDaily'), '₩3,200')
        c.eq('승자 카드 B', 'is-winner' in (page.locator('#cardB').get_attribute('class') or ''), True)

        open_settings(page)
        page.fill('#expiryDate', '')
        assert_default_ko(c, page, '유통기한 비운 뒤')
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ④ 카드 용량 단위 토글(g/kg) · 쉼표 가격
# ---------------------------------------------------------------------------
def t4(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        ensure_step1(page)
        c.eq('A 기본 단위 kg 활성', page.locator('#aUnitGroup .seg-btn.active').inner_text(), 'kg')
        click_unit(page, 'a', 'g')
        c.eq('A g 전환: 입력값 12000', page.locator('#aValue').input_value(), '12000')
        c.eq('A g 전환: 상태 단위 g', st(page)['a']['unit'], 'g')
        c.eq('A g 전환: 상태 용량 12000g', st(page)['a']['grams'], 12000)
        c.eq('A g 전환: 활성 버튼 g', page.locator('#aUnitGroup .seg-btn.active').inner_text(), 'g')
        c.contains('A g 전환: 주소 동기화 au=g', page.url, 'au=g')
        show_result(page)
        open_folds(page)
        c.eq('A g 전환: 실제 단가 유지', txt(page, '#aTrue'), '₩1,319')
        c.eq('A g 전환: 남는 양 유지', txt(page, '#aLeft'), '5.25kg')

        ensure_step1(page)
        click_unit(page, 'a', 'kg')
        c.eq('A kg 복귀: 입력값 12', page.locator('#aValue').input_value(), '12')
        c.eq('A kg 복귀: 상태 단위 kg', st(page)['a']['unit'], 'kg')

        page.fill('#aValue', '12.5')
        r = comp(page)
        c.eq('A 12.5kg: 12,500g', st(page)['a']['grams'], 12500)
        c.eq('A 12.5kg: 유효 소비량 6,750g', r['cards']['a']['effectiveG'], 6750)
        c.eq('A 12.5kg: 소진일 84일', r['cards']['a']['consumptionDays'], 84)
        c.eq('A 12.5kg: 소진일 2027-03-16', r['cards']['a']['finishDate'], '2027-03-16')
        show_result(page)
        open_folds(page)
        c.eq('A 12.5kg: 화면 소진일 84일', txt(page, '#aDays'), '84일 필요')
        c.eq('A 12.5kg: 화면 소진일 날짜', comp(page)['cards']['a']['finishDate'], '2027-03-16')
        c.eq('A 12.5kg: 남는 양 5.75kg', txt(page, '#aLeft'), '5.75kg')
        c.eq('A 12.5kg: 실제 단가 그대로 ₩1,319', txt(page, '#aTrue'), '₩1,319')
        c.eq('A 12.5kg: 하루 식비 그대로 ₩1,978', txt(page, '#aDaily'), '₩1,978')

        ensure_step1(page)
        page.fill('#aPrice', '95000')
        c.eq('A 가격 95,000: 상태', st(page)['a']['price'], 95000)
        page.locator('#aPrice').blur()
        c.eq('A 가격 blur 후 쉼표 표기', page.locator('#aPrice').input_value(), '95,000')
        page.fill('#aPrice', '95,000')
        c.eq('쉼표 포함 가격 파싱', st(page)['a']['price'], 95000)
        show_result(page)
        open_folds(page)
        c.eq('A 가격 95,000: 표시 100g당 ₩760', txt(page, '#aShowPer'), won(95000 / 12500 * 100))
        c.eq('A 가격 95,000: 실제 100g당 ₩1,407', txt(page, '#aTrue'), won(95000 / 6750 * 100))

        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')
        c.eq('프리셋 초기화: A 용량 12', page.locator('#aValue').input_value(), '12')
        c.eq('프리셋 초기화: A 가격 89,000', page.locator('#aPrice').input_value(), '89,000')
        assert_default_ko(c, page, '프리셋 복귀')
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ⑤ 전체 단위 체계 전환 (g·kg ↔ oz·lb, 100g당 ↔ 1lb당)
# ---------------------------------------------------------------------------
def t5(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        ensure_step1(page)
        page.click('#unitImperial')
        s = st(page)
        c.eq('단위 체계 imperial', s['unitSystem'], 'imperial')
        c.eq('A 단위 자동 lb', s['a']['unit'], 'lb')
        c.eq('B 단위 자동 lb', s['b']['unit'], 'lb')
        c.eq('A 용량 입력 26.46', page.locator('#aValue').input_value(), '26.46')
        c.eq('B 용량 입력 6.61', page.locator('#bValue').input_value(), '6.61')
        c.eq('A 상태 용량은 12,000g 유지', s['a']['grams'], 12000)
        c.eq('A 단위 버튼 lb 활성', page.locator('#aUnitGroup .seg-btn.active').inner_text(), 'lb')
        c.eq('A 단위 버튼 라벨 lb/oz', [t.strip() for t in page.locator('#aUnitGroup .seg-btn').all_inner_texts()], ['lb', 'oz'])
        c.eq('하루 급여량 값 유지', page.locator('#daily').input_value(), '150')
        c.eq('하루 급여량 단위 g 유지', txt(page, '#stepInput .trow .tsuffix'), 'g')

        show_result(page)
        open_folds(page)
        c.eq('라벨 표시 1lb당', txt(page, '.detail-card .lbl-show-per'), '표시 1lb당')
        c.eq('라벨 실제 1lb당', txt(page, '.detail-card .lbl-true-per'), '실제 1lb당')
        c.eq('결과 라벨 B · lb당', txt(page, '#resultLabel'), 'B · lb당')
        c.eq('A 표시 1lb당 ₩3,364', txt(page, '#aShowPer'), won(89000 / 12000 * 100 * PER_LB_FACTOR))
        c.eq('A 실제 1lb당 ₩5,981', txt(page, '#aTrue'), won(89000 / 6750 * 100 * PER_LB_FACTOR))
        c.eq('B 실제 1lb당 ₩4,838', txt(page, '#bTrue'), won(32000 / 3000 * 100 * PER_LB_FACTOR))
        c.eq('A 남는 양 11.57lb', txt(page, '#aLeft'), '11.57lb')
        c.eq('A 소진일 80일 유지', txt(page, '#aDays'), '80일 필요')
        c.eq('판정 차이 ₩1,142 per lb', txt(page, '#verdictMain'), 'A보다 lb당 ₩1,142 더 저렴')
        c.eq('카드 A 경고 배지 11.57lb 남음', txt(page, '#aBadges'), '11.57lb 남음')
        c.eq('카드 B 승자 줄 lb 기준', txt(page, '#bLine'), '기한 내 완식 · lb당 ₩4,838')

        # 카드 단위 lb → oz
        ensure_step1(page)
        click_unit(page, 'a', 'oz')
        c.eq('A oz 전환: 입력 423.29', page.locator('#aValue').input_value(), '423.29')
        c.eq('A oz 전환: 상태 단위 oz', st(page)['a']['unit'], 'oz')
        c.eq('A oz 전환: 용량 12,000g 유지', st(page)['a']['grams'], 12000)
        show_result(page)
        open_folds(page)
        c.eq('A oz 전환: 실제 단가 유지', txt(page, '#aTrue'), won(89000 / 6750 * 100 * PER_LB_FACTOR))

        ensure_step1(page)
        page.fill('#aValue', '400')  # 400 oz = 11,339.81g
        grams = 400 * OZ
        r = comp(page)
        c.close('A 400oz: 그램 환산', st(page)['a']['grams'], grams, 1e-4)
        c.eq('A 400oz: 소진일 76일', r['cards']['a']['consumptionDays'], 76)
        show_result(page)
        open_folds(page)
        c.eq('A 400oz: 화면 소진일 76일', txt(page, '#aDays'), '76일 필요')
        c.eq('A 400oz: 남는 양 10.12lb', txt(page, '#aLeft'), f'{half_up((grams - 6750) / LB, 2):,}lb')
        c.eq('A 400oz: 실제 단가 유지', txt(page, '#aTrue'), won(89000 / 6750 * 100 * PER_LB_FACTOR))

        # 미터법 복귀
        ensure_step1(page)
        page.click('#unitMetric')
        s = st(page)
        c.eq('미터법 복귀: 체계 metric', s['unitSystem'], 'metric')
        c.eq('미터법 복귀: A 단위 kg', s['a']['unit'], 'kg')
        c.eq('미터법 복귀: A 입력 11.34', page.locator('#aValue').input_value(), '11.34')
        c.contains('주소 동기화 u=metric', page.url, 'u=metric')
        show_result(page)
        open_folds(page)
        c.eq('미터법 복귀: 라벨 표시 100g당', txt(page, '.detail-card .lbl-show-per'), '표시 100g당')
        c.eq('미터법 복귀: 라벨 실제 100g당', txt(page, '.detail-card .lbl-true-per'), '실제 100g당')
        c.eq('미터법 복귀: 남는 양 4.59kg', txt(page, '#aLeft'), f'{half_up((grams - 6750) / 1000, 2):,}kg')
        c.eq('미터법 복귀: 판정', txt(page, '#verdictMain'), 'A보다 100g당 ₩252 더 저렴')

        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')
        assert_default_ko(c, page, '프리셋 복귀')
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ⑥ 언어 전환(KO→EN→JA) · 통화 · 이름 자동 치환 · localStorage · 자동 감지
# ---------------------------------------------------------------------------
def t6(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(150)
        c.eq('EN: html lang', page.evaluate('document.documentElement.lang'), 'en')
        c.contains('EN: title', page.title(), 'Pet Food Calculator')
        c.eq('EN: 브랜드', txt(page, '.brand-name'), 'Pet Food Calculator')
        c.eq('EN: H1', txt(page, '#pageTitle'), 'Is the big bag really cheaper?')
        c.eq('EN: Step 1 급여량 라벨', txt(page, '#stepInput .trow .tlbl'), 'Daily amount')
        c.eq('EN: Step 1 확인 버튼', txt(page, '#confirmBtn'), 'Check')
        c.eq('EN: Step 1 세부 설정', txt(page, '#moreSettings > summary'), 'More settings')
        c.eq('EN: 이름 A 치환', page.locator('#aName').input_value(), 'Large 12kg')
        c.eq('EN: 이름 B 치환', page.locator('#bName').input_value(), 'Small 3kg')
        c.eq('EN: 통화 접두 ₩→$', txt(page, '#aCur'), '$')
        # 영어 기본값은 한국 원화 숫자가 아니라 현지 USD 프리셋(대형 $64 / 소형 $23)
        c.eq('EN: A 가격 입력값 64 (USD 프리셋)', page.locator('#aPrice').input_value(), '64')
        c.eq('EN: B 가격 입력값 23 (USD 프리셋)', page.locator('#bPrice').input_value(), '23')
        c.eq('EN: A 가격 상태 64', st(page)['a']['price'], 64)
        c.eq('EN: B 가격 상태 23', st(page)['b']['price'], 23)
        en_body = body_text(page)
        c.not_contains('EN: $89,000 같은 원화 숫자+달러 없음', en_body, '89,000')
        c.not_contains('EN: $32,000 같은 원화 숫자+달러 없음', en_body, '32,000')
        c.eq('EN: localStorage 기억', page.evaluate('localStorage.getItem("pfc.lang")'), 'en')

        show_result(page)
        open_folds(page)
        c.eq('EN: 결과 라벨', txt(page, '#resultLabel'), 'B · per 100g')
        c.eq('EN: 큰 숫자 $0.77 (23÷3000×100)', txt(page, '#resultBig'), usd(23 / 3000 * 100))
        c.eq('EN: 한 줄 비교', txt(page, '#verdictMain'), '$0.18 cheaper per 100g than A')
        c.eq('EN: A 배지', txt(page, '#aBadges'), '5.25kg left')
        c.eq('EN: A 줄', txt(page, '#aLine'), 'Per 100g: listed $0.53 → true $0.95')
        c.eq('EN: B 줄', txt(page, '#bLine'), 'Finished in time · $0.77 per 100g')
        c.eq('EN: A 표시 $0.53', txt(page, '#aShowPer'), usd(64 / 12000 * 100))
        c.eq('EN: A 실제 $0.95', txt(page, '#aTrue'), usd(64 / 6750 * 100))
        c.eq('EN: B 실제 $0.77', txt(page, '#bTrue'), usd(23 / 3000 * 100))
        c.eq('EN: A 하루 식비 $1.42', txt(page, '#aDaily'), usd(64 / 45))
        c.eq('EN: 복사 버튼', txt(page, '#copyLinkBtn'), 'Copy link')
        c.eq('EN: 면책1', txt(page, '.disclaimers p >> nth=0'), "For reference only. Storage life and feeding amounts should follow the product label and your vet's guidance.")
        c.eq('EN: 면책2', txt(page, '.disclaimers p >> nth=1'), 'Unofficial independent tool · calculations run in your browser; comparison values appear in the URL.')
        c.contains('EN: lang 버튼 EN 활성', page.locator('.lang-btn.active').inner_text(), 'EN')
        en_text = body_text(page)
        for ko in ['하루 급여량', '개봉 후 소진기한', '조건 링크 복사', '실제 100g당', '대용량 12kg', '소포장 3kg', 'A보다']:
            c.not_contains(f'EN: 한국어 잔존 없음 ({ko})', en_text, ko)

        page.reload(wait_until='load')
        wait_ready(page)
        c.eq('EN: 새로고침 후 언어 유지', page.evaluate('document.documentElement.lang'), 'en')
        c.eq('EN: 새로고침 후 H1', txt(page, '#pageTitle'), 'Is the big bag really cheaper?')
        c.eq('EN: 새로고침 후 이름 유지', page.locator('#aName').input_value(), 'Large 12kg')
        c.eq('EN: 새로고침 후 Step 1부터', txt(page, '#stepTag'), '1 / 2')

        page.click('.lang-btn[data-lang="ja"]')
        page.wait_for_function('document.documentElement.lang === "ja"')
        page.wait_for_timeout(150)
        c.eq('JA: html lang', page.evaluate('document.documentElement.lang'), 'ja')
        c.eq('JA: 브랜드', txt(page, '.brand-name'), 'ペットフード計算機')
        c.eq('JA: H1', txt(page, '#pageTitle'), '大容量は本当に安い？')
        c.eq('JA: 이름 A 치환', page.locator('#aName').input_value(), '大容量 12kg')
        c.eq('JA: 이름 B 치환', page.locator('#bName').input_value(), '小分け 3kg')
        c.eq('JA: A 가격 9,800 (JPY 프리셋)', page.locator('#aPrice').input_value(), '9,800')
        c.eq('JA: B 가격 3,500 (JPY 프리셋)', page.locator('#bPrice').input_value(), '3,500')
        c.eq('JA: A 가격 상태 9800', st(page)['a']['price'], 9800)
        c.eq('JA: B 가격 상태 3500', st(page)['b']['price'], 3500)
        c.eq('JA: localStorage 기억', page.evaluate('localStorage.getItem("pfc.lang")'), 'ja')

        show_result(page)
        open_folds(page)
        c.eq('JA: 결과 라벨', txt(page, '#resultLabel'), 'B・100gあたり')
        c.eq('JA: 큰 숫자', txt(page, '#resultBig'), jpy(3500 / 3000 * 100))
        c.eq('JA: 한 줄 비교', txt(page, '#verdictMain'), 'Aより100gあたり￥29安い')
        c.eq('JA: A 배지', txt(page, '#aBadges'), '5.25kg残り')
        c.eq('JA: A 줄', txt(page, '#aLine'), '100gあたり 表示 ￥82 → 実質 ￥145')
        c.check('JA: 통화 기호 ¥/￥', txt(page, '#aShowPer')[0] in ('¥', '￥') and '₩' not in txt(page, '#aShowPer'), txt(page, '#aShowPer'))
        c.eq('JA: A 표시 단가', txt(page, '#aShowPer'), jpy(9800 / 12000 * 100))
        c.eq('JA: A 실제 단가', txt(page, '#aTrue'), jpy(9800 / 6750 * 100))
        c.eq('JA: B 실제 단가', txt(page, '#bTrue'), jpy(3500 / 3000 * 100))
        c.eq('JA: B 줄', txt(page, '#bLine'), '期限内に完食 · 100gあたり￥117')
        ja_text = body_text(page)
        for ko in ['하루 급여량', '대용량 12kg', '소포장 3kg']:
            c.not_contains(f'JA: 한국어 잔존 없음 ({ko})', ja_text, ko)

        ensure_step1(page)
        page.click('.lang-btn[data-lang="ko"]')
        page.wait_for_function('document.documentElement.lang === "ko"')
        page.wait_for_timeout(150)
        c.eq('KO 복귀: H1', txt(page, '#pageTitle'), '대용량이 진짜 싼가?')
        c.eq('KO 복귀: 이름 A', page.locator('#aName').input_value(), '대용량 12kg')
        c.eq('KO 복귀: 통화 ₩', txt(page, '#aCur'), '₩')
        c.eq('KO 복귀: localStorage', page.evaluate('localStorage.getItem("pfc.lang")'), 'ko')
        assert_default_ko(c, page, 'KO 복귀')
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # 브라우저 언어 자동 감지 (localStorage 없는 새 컨텍스트)
    cases = [('en-US', 'en', 'Is the big bag really cheaper?'), ('ja-JP', 'ja', '大容量は本当に安い？'),
             ('ko-KR', 'ko', '대용량이 진짜 싼가?'), ('fr-FR', 'en', 'Is the big bag really cheaper?')]
    for locale, expect_lang, expect_h1 in cases:
        hh = open_page(browser, locale=locale)
        pg = hh['page']
        try:
            c.eq(f'자동 감지 {locale}: lang', pg.evaluate('document.documentElement.lang'), expect_lang)
            c.eq(f'자동 감지 {locale}: H1', txt(pg, '#pageTitle'), expect_h1)
            c.eq(f'자동 감지 {locale}: 오류 없음', hh['page_errors'], [])
        finally:
            hh['ctx'].close()

    # ?lang=ja 는 저장값보다 우선
    h3 = open_page(browser, query='lang=ja', locale='ko-KR')
    try:
        c.eq('?lang=ja 우선', h3['page'].evaluate('document.documentElement.lang'), 'ja')
    finally:
        h3['ctx'].close()


# ---------------------------------------------------------------------------
# ⑦ 반려동물 칩 · 종류별 프리셋 4종 · 하루 급여량 프리셋
# ---------------------------------------------------------------------------
def t7(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        # 고양이 칩 → 권장 보관 일수 60일
        open_settings(page)
        page.click('#petChips .chip[data-pet="cat"]')
        c.eq('고양이 칩: pet cat', st(page)['pet'], 'cat')
        c.eq('고양이 칩: 기한 60일', page.locator('#keepDays').input_value(), '60')
        c.eq('고양이 칩: 활성', page.locator('#petChips .chip.on').inner_text(), '고양이')
        r = comp(page)
        c.eq('고양이 칩: 유효일 60일', r['validDays'], 60)
        show_result(page)
        open_folds(page)
        c.eq('고양이 칩: A 승 결과 라벨', txt(page, '#resultLabel'), 'A · 100g당')
        c.eq('고양이 칩: 큰 숫자 ₩989', txt(page, '#resultBig'), won(89000 / 9000 * 100))
        c.eq('고양이 칩: 판정', txt(page, '#verdictMain'), 'B보다 100g당 ₩78 더 저렴')
        c.eq('고양이 칩: A 남는 양 3kg', txt(page, '#aLeft'), '3kg')
        c.eq('고양이 칩: A 실제 ₩989', txt(page, '#aTrue'), won(89000 / 9000 * 100))
        c.eq('고양이 칩: A 배지 3kg 남음', txt(page, '#aBadges'), '3kg 남음')
        c.eq('고양이 칩: A 줄', txt(page, '#aLine'), '3kg 남음 · 100g당 ₩989')
        c.eq('고양이 칩: B 배지 기한 내 완식', txt(page, '#bBadges'), '기한 내 완식')
        c.eq('고양이 칩: B 줄', txt(page, '#bLine'), '100g당 표시 ₩1,067 → 실제 ₩1,067')

        # 강아지 칩 → 45일
        open_settings(page)
        page.click('#petChips .chip[data-pet="dog"]')
        c.eq('강아지 칩: pet dog', st(page)['pet'], 'dog')
        c.eq('강아지 칩: 기한 45일', page.locator('#keepDays').input_value(), '45')
        assert_default_ko(c, page, '강아지 칩')

        # 습식 캔
        open_settings(page)
        page.click('#presetChips .chip[data-preset="wetCan"]')
        s = st(page)
        c.eq('습식 캔: pet cat', s['pet'], 'cat')
        c.eq('습식 캔: 기한 3일', s['keep'], 3)
        c.eq('습식 캔: 하루 170g', s['daily'], 170)
        c.eq('습식 캔: A 이름', s['a']['name'], '박스 24캔')
        c.eq('습식 캔: A 용량 2,040g', s['a']['grams'], 2040)
        c.eq('습식 캔: A 가격 54,000', s['a']['price'], 54000)
        c.eq('습식 캔: A 단위 kg', s['a']['unit'], 'kg')
        c.eq('습식 캔: A 입력 2.04', page.locator('#aValue').input_value(), '2.04')
        c.eq('습식 캔: A 가격 입력 54,000', page.locator('#aPrice').input_value(), '54,000')
        c.eq('습식 캔: B 이름', s['b']['name'], '6캔')
        c.eq('습식 캔: B 용량 510g', s['b']['grams'], 510)
        c.eq('습식 캔: B 단위 g', s['b']['unit'], 'g')
        c.eq('습식 캔: B 입력 510', page.locator('#bValue').input_value(), '510')
        c.eq('습식 캔: B 가격 16,500', page.locator('#bPrice').input_value(), '16,500')
        c.eq('습식 캔: 프리셋 활성', page.locator('#presetChips .chip.on').inner_text(), '습식 캔')
        c.eq('습식 캔: 고양이 칩 활성', page.locator('#petChips .chip.on').inner_text(), '고양이')
        r = comp(page)
        c.eq('습식 캔: 유효일 3일', r['validDays'], 3)
        a, b = r['cards']['a'], r['cards']['b']
        c.eq('습식 캔 A: 소진일 12일', a['consumptionDays'], 12)
        c.eq('습식 캔 A: 소진 예정일 2027-01-03', a['finishDate'], '2027-01-03')
        c.eq('습식 캔 A: 남는 양 1,530g', a['leftoverG'], 1530)
        c.eq('습식 캔 B: 소진일 3일', b['consumptionDays'], 3)
        c.eq('습식 캔 B: 소진 예정일 2026-12-25', b['finishDate'], '2026-12-25')
        show_result(page)
        open_folds(page)
        c.eq('습식 캔: 결과 라벨', txt(page, '#resultLabel'), 'B · 100g당')
        c.eq('습식 캔: 큰 숫자 ₩3,235', txt(page, '#resultBig'), won(16500 / 510 * 100))
        c.eq('습식 캔: 판정', txt(page, '#verdictMain'), 'A보다 100g당 ₩7,353 더 저렴')
        c.eq('습식 캔: 화면 A 표시 ₩2,647', txt(page, '#aShowPer'), won(54000 / 2040 * 100))
        c.eq('습식 캔: 화면 A 실제 ₩10,588', txt(page, '#aTrue'), won(54000 / 510 * 100))
        c.eq('습식 캔: 화면 A 남는 양 1.53kg', txt(page, '#aLeft'), '1.53kg')
        c.eq('습식 캔: 화면 A 하루 식비 ₩18,000', txt(page, '#aDaily'), won(54000 / 3))
        c.eq('습식 캔: 화면 A 소진일 12일', txt(page, '#aDays'), '12일 필요')
        c.eq('습식 캔: 화면 B 실제 ₩3,235', txt(page, '#bTrue'), won(16500 / 510 * 100))
        c.eq('습식 캔: 화면 B 하루 식비 ₩5,500', txt(page, '#bDaily'), won(16500 / 3))
        c.eq('습식 캔: 화면 B 소진일 3일', txt(page, '#bDays'), '3일')
        c.eq('습식 캔: A 경고 배지 1.53kg 남음', txt(page, '#aBadges'), '1.53kg 남음')
        c.eq('습식 캔: B 줄 기한 내 완식', txt(page, '#bLine'), '기한 내 완식 · 100g당 ₩3,235')
        c.eq('습식 캔: B 배지 없음', txt(page, '#bBadges'), '')

        # 간식·트릿
        open_settings(page)
        page.click('#presetChips .chip[data-preset="treat"]')
        s = st(page)
        c.eq('간식: pet dog', s['pet'], 'dog')
        c.eq('간식: 기한 30일', s['keep'], 30)
        c.eq('간식: 하루 20g', s['daily'], 20)
        c.eq('간식: A 1kg', page.locator('#aValue').input_value(), '1')
        c.eq('간식: A 이름', s['a']['name'], '대용량 1kg')
        c.eq('간식: A 가격', s['a']['price'], 29000)
        c.eq('간식: B 200g 단위 g', s['b']['unit'], 'g')
        c.eq('간식: B 입력 200', page.locator('#bValue').input_value(), '200')
        c.eq('간식: B 이름', s['b']['name'], '소포장 200g')
        r = comp(page)
        c.eq('간식 A: 소진일 50일', r['cards']['a']['consumptionDays'], 50)
        show_result(page)
        open_folds(page)
        c.eq('간식 A: 남는 양 400g', txt(page, '#aLeft'), '400g')
        c.eq('간식 A: 실제 ₩4,833', txt(page, '#aTrue'), won(29000 / 600 * 100))
        c.eq('간식 A: 표시 ₩2,900', txt(page, '#aShowPer'), won(29000 / 1000 * 100))
        c.eq('간식 A: 하루 식비 ₩967', txt(page, '#aDaily'), won(29000 / 30))
        c.eq('간식 B: 실제 ₩4,450', txt(page, '#bTrue'), won(8900 / 200 * 100))
        c.eq('간식 B: 하루 식비 ₩890', txt(page, '#bDaily'), won(8900 / 10))
        c.eq('간식 B: 소진일 10일', txt(page, '#bDays'), '10일')
        c.eq('간식: 판정', txt(page, '#verdictMain'), 'A보다 100g당 ₩383 더 저렴')
        c.eq('간식: A 경고 배지 400g 남음', txt(page, '#aBadges'), '400g 남음')

        # 건사료(고양이)
        open_settings(page)
        page.click('#presetChips .chip[data-preset="catDry"]')
        s = st(page)
        c.eq('고양이 건사료: 기한 60일', s['keep'], 60)
        c.eq('고양이 건사료: 하루 70g', s['daily'], 70)
        c.eq('고양이 건사료: pet cat', s['pet'], 'cat')
        c.eq('고양이 건사료: A 10kg', page.locator('#aValue').input_value(), '10')
        c.eq('고양이 건사료: A 가격 79,000', page.locator('#aPrice').input_value(), '79,000')
        c.eq('고양이 건사료: B 2kg', page.locator('#bValue').input_value(), '2')
        c.eq('고양이 건사료: B 가격 22,000', page.locator('#bPrice').input_value(), '22,000')
        r = comp(page)
        c.eq('고양이 건사료 A: 소진일 143일', r['cards']['a']['consumptionDays'], 143)
        show_result(page)
        open_folds(page)
        c.eq('고양이 건사료 A: 남는 양 5.8kg', txt(page, '#aLeft'), '5.8kg')
        c.eq('고양이 건사료 A: 표시 ₩790', txt(page, '#aShowPer'), won(79000 / 10000 * 100))
        c.eq('고양이 건사료 A: 실제 ₩1,881', txt(page, '#aTrue'), won(79000 / 4200 * 100))
        c.eq('고양이 건사료 A: 하루 식비 ₩1,317', txt(page, '#aDaily'), won(79000 / 60))
        c.eq('고양이 건사료 B: 소진일 29일', txt(page, '#bDays'), '29일')
        c.eq('고양이 건사료 B: 실제 ₩1,100', txt(page, '#bTrue'), won(22000 / 2000 * 100))
        c.eq('고양이 건사료 B: 하루 식비 ₩759', txt(page, '#bDaily'), won(22000 / 29))
        c.eq('고양이 건사료: 판정', txt(page, '#verdictMain'), 'A보다 100g당 ₩781 더 저렴')
        c.eq('고양이 건사료: A 경고 배지 5.8kg 남음', txt(page, '#aBadges'), '5.8kg 남음')

        # 건사료(강아지) 복귀
        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')
        c.eq('강아지 건사료: 하루 150g', page.locator('#daily').input_value(), '150')
        c.eq('강아지 건사료: 기한 45일', page.locator('#keepDays').input_value(), '45')
        assert_default_ko(c, page, '강아지 건사료 복귀')

        # 하루 급여량 프리셋 200g → A 역전
        open_settings(page)
        page.click('#dailyPresets button[data-daily="200"]')
        c.eq('200g 프리셋: 입력 200', page.locator('#daily').input_value(), '200')
        c.eq('200g 프리셋: 활성 버튼', page.locator('#dailyPresets button.on').inner_text(), '200g')
        c.eq('200g 프리셋: 프리셋 강조 해제', page.locator('#presetChips .chip.on').count(), 0)
        r = comp(page)
        c.eq('200g: 유효 소비 9,000g', r['validDays'], 45)
        c.eq('200g A: 소진일 60일', r['cards']['a']['consumptionDays'], 60)
        c.eq('200g A: 남는 양 3,000g', r['cards']['a']['leftoverG'], 3000)
        c.eq('200g B: 소진일 15일', r['cards']['b']['consumptionDays'], 15)
        show_result(page)
        open_folds(page)
        c.eq('200g: 결과 라벨 A · 100g당', txt(page, '#resultLabel'), 'A · 100g당')
        c.eq('200g: 큰 숫자 ₩989', txt(page, '#resultBig'), won(89000 / 9000 * 100))
        c.eq('200g A: 실제 ₩989', txt(page, '#aTrue'), won(89000 / 9000 * 100))
        c.eq('200g A: 남는 양 3kg', txt(page, '#aLeft'), '3kg')
        c.eq('200g A: 소진일 60일', txt(page, '#aDays'), '60일 필요')
        c.eq('200g B: 하루 식비 ₩2,133', txt(page, '#bDaily'), won(32000 / 15))
        c.eq('200g B: 소진일 15일', txt(page, '#bDays'), '15일')
        c.eq('200g: 판정 A 역전', txt(page, '#verdictMain'), 'B보다 100g당 ₩78 더 저렴')
        c.eq('200g: A 승자 줄', txt(page, '#aLine'), '3kg 남음 · 100g당 ₩989')
        c.eq('200g: A 승자 배지', txt(page, '#aBadges'), '3kg 남음')
        c.eq('200g: B 기한 내 완식 배지', txt(page, '#bBadges'), '기한 내 완식')
        c.eq('200g: B 줄', txt(page, '#bLine'), '100g당 표시 ₩1,067 → 실제 ₩1,067')
        c.eq('200g: A 카드 승자 강조', 'is-winner' in (page.locator('#cardA').get_attribute('class') or ''), True)
        c.eq('200g: B 카드 비강조', 'is-winner' in (page.locator('#cardB').get_attribute('class') or ''), False)

        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')
        assert_default_ko(c, page, '최종 복귀')
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ⑧ 조건 링크 복사 · URL 복원 · 잘못된 파라미터 방어
# ---------------------------------------------------------------------------
def t8(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        try:
            h['ctx'].grant_permissions(['clipboard-read', 'clipboard-write'])
        except Exception:  # noqa: BLE001
            pass
        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')  # 값 초기화 후 커스텀
        page.click('#petChips .chip[data-pet="cat"]')            # 고양이 → 기한 60일
        page.fill('#daily', '120')
        page.fill('#keepDays', '30')
        page.fill('#openDate', '2026-12-20')
        page.fill('#expiryDate', '2027-01-10')
        page.fill('#aName', '테스트 대용량')
        page.fill('#aValue', '8')
        page.fill('#aPrice', '61000')
        page.fill('#bName', '테스트 소포장')
        click_unit(page, 'b', 'g')
        page.fill('#bValue', '2500')
        page.fill('#bPrice', '24000')

        s = st(page)
        c.eq('커스텀: 하루 120g', s['daily'], 120)
        c.eq('커스텀: 기한 30일', s['keep'], 30)
        c.eq('커스텀: 개봉일', s['open'], '2026-12-20')
        c.eq('커스텀: 유통기한', s['expiry'], '2027-01-10')
        c.eq('커스텀: 고양이', s['pet'], 'cat')
        c.eq('커스텀: A 이름', s['a']['name'], '테스트 대용량')
        c.eq('커스텀: A 8,000g', s['a']['grams'], 8000)
        c.eq('커스텀: A 가격', s['a']['price'], 61000)
        c.eq('커스텀: B 이름', s['b']['name'], '테스트 소포장')
        c.eq('커스텀: B 2,500g', s['b']['grams'], 2500)
        c.eq('커스텀: B 단위 g', s['b']['unit'], 'g')
        c.eq('커스텀: B 가격', s['b']['price'], 24000)
        c.eq('커스텀: 프리셋 강조 없음', s['preset'], None)

        r = comp(page)
        c.eq('커스텀: 유효일 21일(유통기한 제한)', r['validDays'], 21)
        a, b = r['cards']['a'], r['cards']['b']
        c.eq('커스텀 A: 소진일 67일', a['consumptionDays'], 67)
        c.eq('커스텀 A: 남는 양 5,480g', a['leftoverG'], 5480)
        c.eq('커스텀 B: 소진일 21일', b['consumptionDays'], 21)
        c.eq('커스텀 B: 남는 양 0g', b['leftoverG'], 0)

        show_result(page)
        open_folds(page)
        c.eq('커스텀: 결과 라벨', txt(page, '#resultLabel'), 'B · 100g당')
        c.eq('커스텀: 큰 숫자 ₩960', txt(page, '#resultBig'), won(24000 / 2500 * 100))
        c.eq('커스텀: 판정', txt(page, '#verdictMain'), 'A보다 100g당 ₩1,461 더 저렴')
        c.eq('커스텀: 화면 A 표시 ₩763', txt(page, '#aShowPer'), won(61000 / 8000 * 100))
        c.eq('커스텀: 화면 A 실제 ₩2,421', txt(page, '#aTrue'), won(61000 / 2520 * 100))
        c.eq('커스텀: 화면 A 남는 양 5.48kg', txt(page, '#aLeft'), '5.48kg')
        c.eq('커스텀: 화면 A 하루 식비 ₩2,905', txt(page, '#aDaily'), won(61000 / 21))
        c.eq('커스텀: 화면 B 실제 ₩960', txt(page, '#bTrue'), won(24000 / 2500 * 100))
        c.eq('커스텀: 화면 B 하루 식비 ₩1,143', txt(page, '#bDaily'), won(24000 / 21))
        c.eq('커스텀: B 줄', txt(page, '#bLine'), '기한 내 완식 · 100g당 ₩960')
        c.eq('커스텀: A 배지', txt(page, '#aBadges'), '5.48kg 남음')
        c.eq('커스텀: A 줄', txt(page, '#aLine'), '100g당 표시 ₩763 → 실제 ₩2,421')
        c.eq('커스텀: 상세 A 이름', txt(page, '#aDetailName'), '테스트 대용량')
        c.eq('커스텀: 상세 B 이름', txt(page, '#bDetailName'), '테스트 소포장')

        share = page.evaluate('window.PetCalc.getShareUrl()')
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(share).query))
        c.eq('공유 URL: lang', q.get('lang'), 'ko')
        c.eq('공유 URL: u', q.get('u'), 'metric')
        c.eq('공유 URL: pet', q.get('pet'), 'cat')
        c.eq('공유 URL: feed', q.get('feed'), '120')
        c.eq('공유 URL: keep', q.get('keep'), '30')
        c.eq('공유 URL: open', q.get('open'), '2026-12-20')
        c.eq('공유 URL: exp', q.get('exp'), '2027-01-10')
        c.eq('공유 URL: an', q.get('an'), '테스트 대용량')
        c.eq('공유 URL: ag', q.get('ag'), '8000')
        c.eq('공유 URL: ap', q.get('ap'), '61000')
        c.eq('공유 URL: au', q.get('au'), 'kg')
        c.eq('공유 URL: bn', q.get('bn'), '테스트 소포장')
        c.eq('공유 URL: bg', q.get('bg'), '2500')
        c.eq('공유 URL: bp', q.get('bp'), '24000')
        c.eq('공유 URL: bu', q.get('bu'), 'g')
        c.check('공유 URL: today 미포함', 'today' not in q, q.get('today'))
        c.contains('주소창 동기화: today 유지', page.url, 'today=2026-12-22')
        c.contains('주소창 동기화: feed=120', page.url, 'feed=120')

        page.click('#copyLinkBtn')
        page.wait_for_timeout(150)
        c.eq('복사: 토스트 보임', page.locator('#toast').is_visible(), True)
        c.eq('복사: 토스트 문구', txt(page, '#toast'), '링크 복사됨')
        c.eq('복사: 버튼 문구 변경', txt(page, '#copyLinkBtn'), '링크 복사됨')
        c.eq('복사: 버튼 copied 클래스', 'copied' in (page.locator('#copyLinkBtn').get_attribute('class') or ''), True)
        try:
            clip = page.evaluate('navigator.clipboard.readText()')
        except Exception as exc:  # noqa: BLE001
            clip = f'READ_ERROR: {exc}'
        c.eq('복사: 클립보드에 공유 URL', clip, share)
        page.wait_for_timeout(1900)
        c.eq('복사: 1.8초 후 버튼 원복', txt(page, '#copyLinkBtn'), '조건 링크 복사')
        c.eq('복사: 토스트 숨김', page.locator('#toast').is_hidden(), True)

        # 공유 URL을 새 컨텍스트(영어 브라우저)에서 열어도 lang=ko 로 복원 (Step 1 부터)
        orig_state = st(page)
        h2 = open_page(browser, locale='en-US', url=share)
        p2 = h2['page']
        try:
            s2 = st(p2)
            c.eq('복원: 상태 전체 일치', s2, orig_state)
            c.eq('복원: 언어 ko 유지', p2.evaluate('document.documentElement.lang'), 'ko')
            c.eq('복원: Step 1 부터', txt(p2, '#stepTag'), '1 / 2')
            c.eq('복원: 하루 급여량', p2.locator('#daily').input_value(), '120')
            c.eq('복원: 기한', p2.locator('#keepDays').input_value(), '30')
            open_settings(p2)
            c.eq('복원: 개봉일', p2.locator('#openDate').input_value(), '2026-12-20')
            c.eq('복원: 유통기한', p2.locator('#expiryDate').input_value(), '2027-01-10')
            c.eq('복원: A 이름', p2.locator('#aName').input_value(), '테스트 대용량')
            c.eq('복원: A 용량', p2.locator('#aValue').input_value(), '8')
            c.eq('복원: B 용량', p2.locator('#bValue').input_value(), '2500')
            c.eq('복원: B 단위 g 활성', p2.locator('#bUnitGroup .seg-btn.active').inner_text(), 'g')
            show_result(p2)
            open_folds(p2)
            c.eq('복원: 큰 숫자 ₩960', txt(p2, '#resultBig'), won(24000 / 2500 * 100))
            c.eq('복원: 한 줄 비교', txt(p2, '#verdictMain'), 'A보다 100g당 ₩1,461 더 저렴')
            c.eq('복원: 화면 A 실제 ₩2,421', txt(p2, '#aTrue'), won(61000 / 2520 * 100))
            c.eq('복원: 화면 B 실제 ₩960', txt(p2, '#bTrue'), won(24000 / 2500 * 100))
            c.eq('복원: 페이지 예외 0', h2['page_errors'], [])
            c.eq('복원: 콘솔 오류 0', h2['console_errors'], [])
        finally:
            h2['ctx'].close()

        # 잘못된 파라미터 방어 → 기본값 유지
        bad = 'lang=xx&u=zz&pet=bird&feed=abc&keep=-5&open=bad&exp=nope&ag=-100&ap=-1&au=xx&bg=0&bp=nan'
        h3 = open_page(browser, query=bad)
        p3 = h3['page']
        try:
            c.eq('잘못된 파라미터: 기본 상태 유지', st(p3), DEFAULT_STATE)
            assert_default_ko(c, p3, '잘못된 파라미터')
            c.eq('잘못된 파라미터: 페이지 예외 0', h3['page_errors'], [])
            c.eq('잘못된 파라미터: 콘솔 오류 0', h3['console_errors'], [])
        finally:
            h3['ctx'].close()

        # EN + imperial URL 복원
        q2 = ('lang=en&u=imperial&pet=cat&feed=100&open=2026-12-22&keep=60'
              '&an=Big+bag&ag=10000&ap=50000&au=lb&bn=Small&bg=2000&bp=12000&bu=oz')
        h4 = open_page(browser, query=q2, locale='ko-KR')
        p4 = h4['page']
        try:
            s4 = st(p4)
            c.eq('EN+imperial: lang en', s4['lang'], 'en')
            c.eq('EN+imperial: 체계 imperial', s4['unitSystem'], 'imperial')
            c.eq('EN+imperial: A 단위 lb', s4['a']['unit'], 'lb')
            c.eq('EN+imperial: B 단위 oz', s4['b']['unit'], 'oz')
            c.eq('EN+imperial: A 입력 22.05', p4.locator('#aValue').input_value(), '22.05')
            c.eq('EN+imperial: B 입력 70.55', p4.locator('#bValue').input_value(), '70.55')
            show_result(p4)
            open_folds(p4)
            c.eq('EN+imperial: 라벨 Listed per lb', txt(p4, '.detail-card .lbl-show-per'), 'Listed per lb')
            c.eq('EN+imperial: 라벨 True per lb', txt(p4, '.detail-card .lbl-true-per'), 'True per lb')
            c.eq('EN+imperial: 결과 라벨', txt(p4, '#resultLabel'), 'B · per lb')
            c.eq('EN+imperial: A 실제 $3,779.94', txt(p4, '#aTrue'), usd(50000 / 6000 * 100 * PER_LB_FACTOR))
            c.eq('EN+imperial: A 남는 양 8.82lb', txt(p4, '#aLeft'), '8.82lb')
            c.eq('EN+imperial: 페이지 예외 0', h4['page_errors'], [])
        finally:
            h4['ctx'].close()

        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ⑨ AI 티/내부 문구 비노출 · 법적 고지 모달 · i18n 키 무결성
# ---------------------------------------------------------------------------
def t9(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        text = no_bad_numbers(c, page, 'KO')
        for bad in ['v1', 'v2', 'json', 'JSON', '.json', 'null', '입력하면', '자동으로', '눌러서', '여기를', '데이터 파일', 'prices', '{', '}']:
            c.not_contains(f'KO(Step 1): 내부/AI 티 문구 "{bad}" 없음', text, bad)
        c.eq('KO: Step 1에 긴 고지 숨김', '보관 일수는 일반 권장치' in text, False)
        c.eq('KO: Step 1에 면책 숨김', '단순 참고용 계산입니다' in text, False)

        # Step 2 + 자세히 보기 펼친 상태에서도 내부 문구 없음
        show_result(page)
        open_folds(page)
        text2 = no_bad_numbers(c, page, 'KO 결과')
        for bad in ['v1', 'v2', 'json', 'JSON', '.json', 'null', '입력하면', '자동으로', '눌러서', '여기를', '데이터 파일', 'prices', '{', '}']:
            c.not_contains(f'KO(결과): 내부/AI 티 문구 "{bad}" 없음', text2, bad)
        open_settings(page)
        c.contains('KO: 보관 일수 고지(세부 설정)', page.evaluate("document.getElementById('moreSettings').textContent"), '보관 일수는 일반 권장치 · 제조사 표시 기준 우선')
        c.contains('KO: 면책1', text2, '단순 참고용 계산입니다. 보관 기한·급여량은 제품 표시와 수의사 안내를 기준으로 합니다.')
        c.contains('KO: 면책2', text2, '비공식 독립 도구 · 계산은 브라우저에서만 하고 비교값은 주소(URL)에 담깁니다.')
        for label in ['개인정보처리방침', '이용약관', '문의']:
            c.eq(f'KO: 법적 링크 {label}', page.locator(f'.legal-links .link-btn:has-text("{label}")').count(), 1)

        # 모달: 개인정보처리방침
        page.click('.legal-links .link-btn[data-legal="privacy"]')
        page.wait_for_timeout(120)
        c.eq('모달 열림', page.locator('#legalModal').is_visible(), True)
        c.eq('모달 제목 개인정보처리방침', txt(page, '#legalModalTitle'), '개인정보처리방침')
        c.contains('모달 본문: URL 고지', txt(page, '#legalBody'), '주소(URL)에 담기며')
        c.contains('모달 본문: 민감정보 금지', txt(page, '#legalBody'), '민감정보를 입력하지 마세요')
        c.contains('모달 본문: 품종·체중·질환 로컬', txt(page, '#legalBody'), '품종·체중·생애주기·건강 상태(질환)')
        c.contains('모달 본문: localStorage 안내', txt(page, '#legalBody'), 'localStorage')
        c.contains('모달 본문: 광고 쿠키 안내', txt(page, '#legalBody'), 'Google AdSense')
        page.click('.modal-tab[data-legal="terms"]')
        c.eq('탭 전환: 이용약관', txt(page, '#legalModalTitle'), '이용약관')
        c.contains('약관 본문', txt(page, '#legalBody'), '참고용 서비스')
        c.eq('약관 탭 활성', page.locator('.modal-tab.active').inner_text(), '이용약관')
        page.click('.modal-tab[data-legal="contact"]')
        c.eq('탭 전환: 문의', txt(page, '#legalModalTitle'), '문의')
        link = page.locator('#legalBody a')
        c.eq('문의 링크 href', link.get_attribute('href'), 'https://github.com/supanu-a/pet-food-calc/issues')
        c.eq('문의 링크 새 창', link.get_attribute('target'), '_blank')
        page.click('#legalClose')
        c.eq('닫기 버튼: 모달 닫힘', page.locator('#legalModal').is_hidden(), True)

        # Esc 닫기
        page.click('.legal-links .link-btn[data-legal="privacy"]')
        page.wait_for_timeout(80)
        page.keyboard.press('Escape')
        c.eq('Esc: 모달 닫힘', page.locator('#legalModal').is_hidden(), True)

        # 배경 클릭 닫기
        page.click('.legal-links .link-btn[data-legal="privacy"]')
        page.wait_for_timeout(80)
        page.mouse.click(8, 8)
        c.eq('배경 클릭: 모달 닫힘', page.locator('#legalModal').is_hidden(), True)

        # EN/JA 모달 번역
        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(120)
        page.click('.legal-links .link-btn[data-legal="privacy"]')
        page.wait_for_timeout(80)
        c.eq('EN 모달 제목 Privacy Policy', txt(page, '#legalModalTitle'), 'Privacy Policy')
        c.contains('EN 개인정보 본문: URL 고지', txt(page, '#legalBody'), 'page address (URL)')
        c.contains('EN 개인정보 본문: 민감정보 금지', txt(page, '#legalBody'), 'sensitive information')
        page.click('.modal-tab[data-legal="terms"]')
        page.wait_for_timeout(80)
        c.eq('EN 모달 제목 Terms of Use', txt(page, '#legalModalTitle'), 'Terms of Use')
        c.contains('EN 약관 본문', txt(page, '#legalBody'), 'reference service')
        page.click('#legalClose')
        c.not_contains('EN: 내부 티 없음', body_text(page), 'json')
        page.click('.lang-btn[data-lang="ja"]')
        page.wait_for_function('document.documentElement.lang === "ja"')
        page.wait_for_timeout(120)
        page.click('.legal-links .link-btn[data-legal="privacy"]')
        page.wait_for_timeout(80)
        c.eq('JA 모달 제목', txt(page, '#legalModalTitle'), 'プライバシーポリシー')
        c.contains('JA 개인정보 본문: URL 고지', txt(page, '#legalBody'), 'ページのアドレス(URL)')
        c.contains('JA 개인정보 본문: 민감정보 금지', txt(page, '#legalBody'), '機密情報を入力しないでください')
        page.click('#legalClose')
        no_bad_numbers(c, page, 'JA')

        # 외부 요청 없음 (계산은 브라우저 안, 비교값은 주소에만)
        ext = [u for u in h['requests'] if not u.startswith(BASE) and not u.startswith('data:')]
        c.eq('외부 네트워크 요청 0', ext, [])

        # 개인정보처리방침 정적 페이지: 비교값 URL·접속 로그/Referer·민감정보 금지·품종/체중/질환 로컬 전용 (KO/EN/JA)
        privacy_html = (SITE_DIR / 'privacy.html').read_text(encoding='utf-8')
        for needle in ['주소(URL)에 담기는 값', '새로고침', 'Referer', '민감정보를 입력하지 마세요', '품종·체중·질환 정보는 주소(URL)에 넣지 않고']:
            c.contains(f'privacy.html KO: {needle}', privacy_html, needle)
        for needle in ['Comparison values', 'Referer', 'sensitive information', 'never put in the address']:
            c.contains(f'privacy.html EN: {needle}', privacy_html, needle)
        for needle in ['比較値', 'Referer', '機密情報', 'アドレスに入れません']:
            c.contains(f'privacy.html JA: {needle}', privacy_html, needle)
        for old_claim in ['입력한 값은 서버로 보내지 않습니다', 'what you enter is not sent to a server', '入力内容をサーバーへ送りません']:
            c.not_contains(f'privacy.html 구 문구 없음: {old_claim[:14]}', privacy_html, old_claim)

        # i18n 키 무결성
        dicts = {}
        for lang in ['ko', 'en', 'ja']:
            dicts[lang] = json.loads((SITE_DIR / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))
        for lang, needle in [('ko', '주소(URL)에 담기며'), ('en', 'page address (URL)'), ('ja', 'ページのアドレス(URL)')]:
            c.contains(f'i18n {lang}: 개인정보 본문 URL 고지', dicts[lang]['legal']['privacyBody'], needle)
            c.contains(f'i18n {lang}: 푸터 비교값 URL 고지', dicts[lang]['footer']['disclaimer2'], 'URL')

        def flatten(d, prefix=''):
            out = set()
            for k, v in d.items():
                key = f'{prefix}.{k}' if prefix else k
                if isinstance(v, dict):
                    out |= flatten(v, key)
                else:
                    out.add(key)
            return out

        keys = {lang: flatten(d) for lang, d in dicts.items()}
        c.eq('i18n ko/en 키 동일', sorted(keys['ko']), sorted(keys['en']))
        c.eq('i18n ko/ja 키 동일', sorted(keys['ko']), sorted(keys['ja']))
        html = (SITE_DIR / 'index.html').read_text(encoding='utf-8')
        used = set(re.findall(r'data-i18n(?:-placeholder|-aria)?="([^"]+)"', html))
        c.eq('index.html data-i18n 키가 ko 사전에 모두 존재', sorted(used - keys['ko']), [])
        c.check('i18n 키 개수 80개 이상', len(keys['ko']) >= 80, len(keys['ko']))

        js = (SITE_DIR / 'app.js').read_text(encoding='utf-8')
        for key in ['verdict.reasonDaily', 'verdict.reasonExpiry', 'verdict.diff', 'rcard.showTrue', 'card.invalid']:
            c.contains(f'app.js 키 사용 {key}', js, key)
        for lang, d in dicts.items():
            for k in ['names', 'legal', 'verdict', 'badge', 'card', 'footer', 'result', 'rcard', 'more', 'cta']:
                c.check(f'i18n {lang}: {k} 섹션 존재', isinstance(d.get(k), dict), type(d.get(k)).__name__)

        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


def open_settings_visible(page):
    return page.evaluate("(() => { const d = document.getElementById('moreSettings'); return !!(d && d.open); })()")


# ---------------------------------------------------------------------------
# ⑩ PWA(manifest·아이콘·서비스 워커·캐시) · Cloudflare 준비 파일
# ---------------------------------------------------------------------------
def t10(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        # 서비스 워커 등록 + 캐시
        reg = page.evaluate("""async () => {
            if (!('serviceWorker' in navigator)) return { ok: false, reason: 'unsupported' };
            const r = await Promise.race([
                navigator.serviceWorker.ready,
                new Promise((res) => setTimeout(() => res(null), 8000)),
            ]);
            if (!r) return { ok: false, reason: 'timeout' };
            const regs = await navigator.serviceWorker.getRegistrations();
            let cachesList = [];
            let cachedUrls = [];
            if (window.caches) {
                cachesList = await caches.keys();
                for (const k of cachesList) {
                    const cache = await caches.open(k);
                    const reqs = await cache.keys();
                    cachedUrls.push(...reqs.map((q) => new URL(q.url).pathname));
                }
            }
            return { ok: true, scope: r.scope, count: regs.length, caches: cachesList, cachedUrls };
        }""")
        c.eq('서비스 워커 등록됨', reg.get('ok'), True)
        c.check('SW scope 루트 하위', str(reg.get('scope', '')).rstrip('/').endswith(str(reg.get('scope', '')).rstrip('/').split('/')[-1]), reg.get('scope'))
        c.check('SW 등록 수 1 이상', (reg.get('count') or 0) >= 1, reg.get('count'))
        c.check('앱 셸 캐시 존재 ' + CACHE_NAME, CACHE_NAME in (reg.get('caches') or []), reg.get('caches'))
        cached = reg.get('cachedUrls') or []
        for must in ['/index.html', '/styles.css', '/app.js', '/breeds.js', '/nutrition.js', '/feed-ui.js', '/i18n/ko.json', '/i18n/en.json', '/i18n/ja.json',
                     '/icon-192.png', '/manifest.json', '/fonts/PretendardVariable.woff2', '/fonts/DMSans-700-latin.woff2']:
            c.check(f'SW 사전 캐시에 {must}', must in cached, must[:60])
        c.check('SW 컨트롤러 활성', page.evaluate("""async () => {
            for (let i = 0; i < 30; i++) {
                if (navigator.serviceWorker.controller) return true;
                await new Promise((r) => setTimeout(r, 100));
            }
            return false;
        }"""), True)

        # manifest
        with urllib.request.urlopen(BASE + '/manifest.json', timeout=10) as res:
            c.eq('manifest 200', res.status, 200)
            manifest = json.loads(res.read().decode('utf-8'))
        c.eq('manifest name', manifest.get('name'), '사료·간식 계산기')
        c.eq('manifest short_name', manifest.get('short_name'), '사료·간식 계산기')
        c.eq('manifest start_url 상대경로', manifest.get('start_url'), './')
        c.eq('manifest scope 상대경로', manifest.get('scope'), './')
        c.eq('manifest display standalone', manifest.get('display'), 'standalone')
        c.eq('manifest theme_color', manifest.get('theme_color'), '#2E4A2E')
        c.eq('manifest background_color', manifest.get('background_color'), '#FAF6EC')
        icons = {i.get('src'): i for i in manifest.get('icons', [])}
        for src, size in [('icon-192.png', (192, 192)), ('icon-512.png', (512, 512)),
                          ('icon-maskable-192.png', (192, 192)), ('icon-maskable-512.png', (512, 512))]:
            c.check(f'manifest 아이콘 등록 {src}', src in icons, list(icons.keys()))
            p = SITE_DIR / src
            c.check(f'아이콘 파일 존재 {src}', p.is_file(), str(p))
            if p.is_file():
                c.eq(f'아이콘 크기 {src}', png_size(p.read_bytes()), size)
        c.eq('apple-touch-icon 180×180', png_size((SITE_DIR / 'apple-touch-icon.png').read_bytes()), (180, 180))
        c.check('maskable 아이콘 purpose', any(i.get('purpose') == 'maskable' for i in manifest.get('icons', [])), None)
        with urllib.request.urlopen(BASE + '/icon-512.png', timeout=10) as res:
            c.eq('아이콘 HTTP 200', res.status, 200)
            c.eq('아이콘 HTTP 크기 512', png_size(res.read()), (512, 512))

        # index.html head/PWA 메타
        html = (SITE_DIR / 'index.html').read_text(encoding='utf-8')
        c.contains('index: manifest 링크', html, 'rel="manifest" href="./manifest.json"')
        c.contains('index: theme-color', html, 'name="theme-color" content="#2E4A2E"')
        c.contains('index: apple-touch-icon', html, 'rel="apple-touch-icon" href="./apple-touch-icon.png"')
        c.contains('index: viewport', html, 'name="viewport"')
        c.contains('index: app.js 상대경로', html, 'script src="./app.js"')
        c.contains('index: styles.css 상대경로', html, 'href="./styles.css"')

        # 폰트 파일
        for fn, min_size in [('PretendardVariable.woff2', 1000000), ('DMSans-400-latin.woff2', 20000),
                             ('DMSans-500-latin.woff2', 20000), ('DMSans-600-latin.woff2', 20000), ('DMSans-700-latin.woff2', 20000)]:
            fp = SITE_DIR / 'fonts' / fn
            c.check(f'폰트 파일 존재 {fn}', fp.is_file(), str(fp))
            if fp.is_file():
                data = fp.read_bytes()
                c.check(f'폰트 파일 크기 {fn}', len(data) >= min_size, len(data))
                c.eq(f'폰트 파일 woff2 시그니처 {fn}', data[:4], b'wOF2')

        # _headers / sw.js / README
        headers = (SITE_DIR / '_headers').read_text(encoding='utf-8')
        for hdr in ['X-Content-Type-Options: nosniff', 'X-Frame-Options: DENY', 'Referrer-Policy',
                    'Permissions-Policy', 'Strict-Transport-Security', '/index.html', '/sw.js', '/i18n/*', 'application/manifest+json']:
            c.contains(f'_headers: {hdr}', headers, hdr)
        sw = (SITE_DIR / 'sw.js').read_text(encoding='utf-8')
        c.contains('sw.js: CACHE_NAME', sw, CACHE_NAME)
        c.contains('sw.js: 상대경로 앱 셸', sw, "'./index.html'")
        c.contains('sw.js: 폰트 사전 캐시', sw, "'./fonts/PretendardVariable.woff2'")
        c.contains('sw.js: 앱 접두사 캐시만 정리', sw, "k.startsWith('pet-food-calc-') && k !== CACHE_NAME")
        c.contains('sw.js: 오프라인 안내 문서', sw, 'function offlineDocument()')
        c.check('sw.js: 미캐시 문서에 index.html 무조건 폴백 없음', 'networkFirst(req, ' not in sw, None)
        readme = (SITE_DIR / 'README.md').read_text(encoding='utf-8')
        for kw in ['Cloudflare Pages', 'Workers & Pages', 'Connect to Git', 'Build command', 'pet-food-calc', '_headers', 'manifest.json', 'verify.py']:
            c.contains(f'README: {kw}', readme, kw)
        c.check('README: Cloudflare 3단계 안내', ('1.' in readme and '2.' in readme and '3.' in readme), None)
        c.check('README: zip/미리보기 언급', 'pet-food-calc-v2-farmersdog.zip' in readme or 'screenshots' in readme, None)

        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ⑪ 레이아웃(390×844 / 1280×800, Step 1·Step 2) · 가로/세로 넘침 0 · ₩ 글리프 · 스크린샷 4장
# ---------------------------------------------------------------------------
def t11(browser, c, shots):
    def dims(page):
        return page.evaluate("""() => {
            const d = document.documentElement, b = document.body;
            return {
                iw: window.innerWidth, ih: window.innerHeight,
                dw: d.scrollWidth, dh: d.scrollHeight,
                bw: b.scrollWidth, bh: b.scrollHeight,
            };
        }""")

    def overflowers(page):
        return page.evaluate("""() => {
            const iw = window.innerWidth;
            const out = [];
            for (const el of document.querySelectorAll('body *')) {
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                if (el.closest('[hidden]')) continue;
                const r = el.getBoundingClientRect();
                if (r.width === 0 && r.height === 0) continue;
                if (r.right > iw + 1 || r.left < -1) {
                    out.push((el.id ? '#' + el.id : el.tagName.toLowerCase() + '.' + (el.className || '').split(' ')[0]) + ` [${Math.round(r.left)},${Math.round(r.right)}]`);
                }
            }
            return out.slice(0, 8);
        }""")

    def no_overflow(page, label, ih):
        d = dims(page)
        c.check(f'{label}: 가로 넘침 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        c.check(f'{label}: 세로 넘침 없음(한 화면)', d['dh'] <= ih and d['bh'] <= ih, d)
        c.eq(f'{label}: 넘침 요소 없음', overflowers(page), [])

    def glyph_info(page):
        return page.evaluate("""async () => {
            await document.fonts.ready;
            const cv = document.createElement('canvas');
            const ctx = cv.getContext('2d');
            ctx.font = '700 54px "DM Sans", "Pretendard Variable", sans-serif';
            const won = ctx.measureText('₩').width;
            const notdef = ctx.measureText('\\u{10FFFF}').width;
            const big = document.getElementById('resultBig');
            return {
                won, notdef,
                dm: document.fonts.check('700 54px "DM Sans"'),
                pd: document.fonts.check('600 15px "Pretendard Variable"'),
                bigText: big ? big.textContent.trim() : '',
                bigFits: big ? big.scrollWidth <= big.clientWidth + 1 : false,
            };
        }""")

    # ---------- 모바일 390×844 ----------
    h = open_page(browser, viewport={'width': 390, 'height': 844}, dsf=2)
    page = h['page']
    try:
        page.evaluate('window.scrollTo(0, 0)')
        page.wait_for_timeout(120)
        no_overflow(page, '모바일 390 Step 1', 844)
        c.eq('모바일 390: 브랜드 보임', page.locator('.brand-name').is_visible(), True)
        c.eq('모바일 390: 단계 표시 1 / 2', txt(page, '#stepTag'), '1 / 2')
        c.eq('모바일 390: 단위/언어 전환 보임', page.locator('.unit-system').is_visible() and page.locator('.lang-switch').is_visible(), True)
        c.eq('모바일 390: 입력 카드 보임', page.locator('#amountForm').is_visible(), True)
        c.eq('모바일 390: 확인 버튼 보임', page.locator('#confirmBtn').is_visible(), True)
        btn_box = page.locator('#confirmBtn').bounding_box()
        c.check('모바일 390: 확인 버튼 뷰포트 안', btn_box and btn_box['x'] >= 0 and btn_box['x'] + btn_box['width'] <= 390.5 and btn_box['y'] + btn_box['height'] <= 844, btn_box)
        c.check('모바일 390: 확인 버튼 높이 56px', btn_box and abs(btn_box['height'] - 56) <= 1, btn_box)
        c.eq('모바일 390: 세부 설정 접힘', page.evaluate("document.getElementById('moreSettings').open"), False)
        page.mouse.move(2, 2)
        page.wait_for_timeout(80)
        shot(page, 'farmersdog-mobile-step1.png', shots, full_page=False)

        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(200)
        no_overflow(page, '모바일 390 Step 2', 844)
        c.eq('모바일 390 Step 2: 큰 숫자 보임', page.locator('#resultBig').is_visible(), True)
        c.eq('모바일 390 Step 2: 단계 표시 2 / 2', txt(page, '#stepTag'), '2 / 2')
        c.eq('모바일 390 Step 2: 다시 입력 보임', page.locator('#backBtn').is_visible(), True)
        fs_big = page.evaluate("parseFloat(getComputedStyle(document.getElementById('resultBig')).fontSize)")
        c.check('모바일 390 Step 2: 대형 숫자 50px 이상', fs_big >= 50, fs_big)
        gi = glyph_info(page)
        c.check('₩ 글리프 로드(DM Sans)', gi['dm'], gi)
        c.check('₩ 글리프 로드(Pretendard)', gi['pd'], gi)
        c.check('₩ 글리프 표시: 결과 숫자 ₩로 시작', gi['bigText'].startswith('₩'), gi['bigText'])
        c.check('₩ 글리프 깨짐 없음(폭이 대체문자와 다름)', gi['won'] > 0 and abs(gi['won'] - gi['notdef']) > 1, gi)
        c.check('모바일 390 Step 2: 큰 숫자 폭 안에 맞음', gi['bigFits'], gi)
        woff = [u for u in h['requests'] if '.woff2' in u]
        c.check('폰트 요청 완료(woff2 2종 이상)', len(woff) >= 2 and not h['failed_requests'], {'woff': woff[:6], 'failed': h['failed_requests']})
        page.mouse.move(2, 2)
        page.wait_for_timeout(80)
        shot(page, 'farmersdog-mobile-step2.png', shots, full_page=False)

        # 모바일 EN + imperial Step 2 에서도 가로/세로 넘침 0
        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(150)
        page.click('#unitImperial')
        page.wait_for_timeout(180)
        no_overflow(page, '모바일 390 EN+imperial Step 2', 844)
        c.eq('모바일 390 EN+imperial: 큰 숫자', txt(page, '#resultBig'), usd(23 / 3000 * 100 * PER_LB_FACTOR))
        c.eq('모바일 390 EN+imperial: 결과 라벨', txt(page, '#resultLabel'), 'B · per lb')
        c.eq('모바일 390: 페이지 예외 0', h['page_errors'], [])
        c.eq('모바일 390: 콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # ---------- 데스크톱 1280×800 (PC 2단: 풀폭 sticky 상단 바 + 왼쪽 입력 / 오른쪽 sticky 실시간 결과) ----------
    h = open_page(browser, viewport={'width': 1280, 'height': 800}, dsf=1)
    page = h['page']
    try:
        page.evaluate('window.scrollTo(0, 0)')
        page.wait_for_timeout(120)
        no_overflow(page, '데스크톱 1280 Step 1', 800)
        frame = page.locator('.app-frame').bounding_box()
        c.check('데스크톱 1280: 풀폭 프레임(폭 1280)', frame and frame['width'] == 1280, frame)
        c.eq('데스크톱 1280: 프레임 둥근 모서리 해체', page.evaluate("parseFloat(getComputedStyle(document.querySelector('.app-frame')).borderTopLeftRadius)"), 0)
        head = page.evaluate("""() => { const el = document.querySelector('.app-head'); const cs = getComputedStyle(el); const b = el.getBoundingClientRect();
            return { pos: cs.position, h: Math.round(b.height), w: Math.round(b.width) }; }""")
        c.eq('데스크톱 1280: 상단 바 sticky', head['pos'], 'sticky')
        c.eq('데스크톱 1280: 상단 바 풀폭', head['w'], 1280)
        c.eq('데스크톱 1280: 상단 바 높이 56px', head['h'], 56)
        s1 = page.locator('#stepInput').bounding_box()
        s2 = page.locator('#stepResult').bounding_box()
        c.check('데스크톱 1280: 왼쪽 입력 컬럼 넓음', s1 and s1['width'] > 600, s1)
        c.check('데스크톱 1280: 오른쪽 결과 패널 476px', s2 and 440 <= s2['width'] <= 500, s2)
        c.check('데스크톱 1280: 좌우 2단 배치', s1 and s2 and s2['x'] >= s1['x'] + s1['width'], (s1, s2))
        st = page.evaluate("""() => { const cs = getComputedStyle(document.getElementById('stepResult'));
            return { pos: cs.position, top: cs.top, maxH: cs.maxHeight, oy: cs.overflowY }; }""")
        c.eq('데스크톱 1280: 결과 패널 sticky', st['pos'], 'sticky')
        c.eq('데스크톱 1280: 결과 패널 top 68px', st['top'], '68px')
        c.eq('데스크톱 1280: 결과 패널 max-height calc(100vh - 80px)', st['maxH'], '720px')
        c.eq('데스크톱 1280: 결과 패널 내부 스크롤', st['oy'], 'auto')
        c.eq('데스크톱 1280: 클릭 없이 결과 패널 표시', page.locator('#stepResult').is_visible(), True)
        c.eq('데스크톱 1280: 클릭 없이 결과 렌더', txt(page, '#resultBig'), '₩1,067')
        c.eq('데스크톱 1280: 입력 단계 유지', txt(page, '#stepTag'), '1 / 2')
        # 입력 변경 → 버튼 클릭 없이 실시간 결과 갱신
        page.fill('#bPrice', '36000')
        page.wait_for_timeout(150)
        c.eq('데스크톱 1280: 입력 즉시 결과 갱신', txt(page, '#resultBig'), won(36000 / 3000 * 100))
        c.eq('데스크톱 1280: 버튼 없이 1 / 2 유지', txt(page, '#stepTag'), '1 / 2')
        page.fill('#bPrice', '32000')
        page.wait_for_timeout(150)
        c.eq('데스크톱 1280: 값 되돌리면 결과 복귀', txt(page, '#resultBig'), won(32000 / 3000 * 100))
        page.mouse.move(2, 2)
        page.wait_for_timeout(80)
        shot(page, 'farmersdog-desktop-step1.png', shots, full_page=False)

        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(200)
        no_overflow(page, '데스크톱 1280 Step 2', 800)
        c.eq('데스크톱 1280: 확인 후에도 입력 단 유지', page.locator('#stepInput').is_visible(), True)
        fs_big = page.evaluate("parseFloat(getComputedStyle(document.getElementById('resultBig')).fontSize)")
        c.check('데스크톱 1280 Step 2: 대형 숫자 56px 이상', fs_big >= 56, fs_big)
        gi = glyph_info(page)
        c.check('데스크톱 ₩ 글리프 표시', gi['bigText'].startswith('₩'), gi['bigText'])
        c.check('데스크톱 ₩ 글리프 깨짐 없음', gi['won'] > 0 and abs(gi['won'] - gi['notdef']) > 1, gi)
        c.check('데스크톱 큰 숫자 폭 안에 맞음', gi['bigFits'], gi)
        page.mouse.move(2, 2)
        page.wait_for_timeout(80)
        shot(page, 'farmersdog-desktop-step2.png', shots, full_page=False)

        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(180)
        c.eq('데스크톱 1280 EN: 결과 라벨', txt(page, '#resultLabel'), 'B · per 100g')
        c.eq('데스크톱 1280 EN: 큰 숫자', txt(page, '#resultBig'), usd(23 / 3000 * 100))
        no_overflow(page, '데스크톱 1280 EN Step 2', 800)
        c.eq('데스크톱 1280: 페이지 예외 0', h['page_errors'], [])
        c.eq('데스크톱 1280: 콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # ---------- 스크린샷 4장 확인 ----------
    expect = {
        'farmersdog-mobile-step1.png': (780, 1688),
        'farmersdog-mobile-step2.png': (780, 1688),
        'farmersdog-desktop-step1.png': (1280, 800),
        'farmersdog-desktop-step2.png': (1280, 800),
    }
    for name, size in expect.items():
        p = SHOT_DIR / name
        c.check(f'스크린샷 존재 {name}', p.is_file(), str(p))
        if p.is_file():
            data = p.read_bytes()
            c.check(f'스크린샷 크기 충분 {name}', len(data) > 20000, len(data))
            c.eq(f'스크린샷 해상도 {name}', png_size(data), size)


# ---------------------------------------------------------------------------
# ⑫ 경계값 — 동률 · 0원 · 카드별 계산 불가 · 거대 수치 · 날짜 경계
# ---------------------------------------------------------------------------
def t12(browser, c, shots):
    h = open_page(browser)
    page = h['page']
    try:
        # 동률: A를 B와 똑같이 3kg 32,000원
        page.fill('#aValue', '3')
        page.fill('#aPrice', '32000')
        r = comp(page)
        c.eq('동률: 판정 종류 tie', r['verdict']['kind'], 'tie')
        show_result(page)
        open_folds(page)
        c.eq('동률: 판정 상태 tie', page.locator('#verdictBar').get_attribute('data-state'), 'tie')
        c.eq('동률: 결과 라벨', txt(page, '#resultLabel'), 'A · B · 100g당')
        c.eq('동률: 큰 숫자 ₩1,067', txt(page, '#resultBig'), won(32000 / 3000 * 100))
        c.eq('동률: 한 줄 문구', txt(page, '#verdictMain'), '두 제품의 실제 100g당 가격이 같음')
        c.eq('동률: A 배지', txt(page, '#aBadges'), '실제 단가 동일')
        c.eq('동률: B 배지', txt(page, '#bBadges'), '실제 단가 동일')
        c.eq('동률: A 줄', txt(page, '#aLine'), '100g당 표시 ₩1,067 → 실제 ₩1,067')
        c.eq('동률: 승자 강조 없음', page.locator('.rcard.is-winner').count(), 0)
        no_bad_numbers(c, page, '동률')

        # 0원 제품 → 유효(무료) 및 A 승
        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')
        ensure_step1(page)
        page.fill('#aPrice', '0')
        r = comp(page)
        c.eq('0원: A 유효', r['cards']['a']['valid'], True)
        c.close('0원: A 실제 100g당 0', r['cards']['a']['truePer100'], 0, 1e-9)
        show_result(page)
        open_folds(page)
        c.eq('0원: 결과 라벨 A · 100g당', txt(page, '#resultLabel'), 'A · 100g당')
        c.eq('0원: 큰 숫자 ₩0', txt(page, '#resultBig'), '₩0')
        c.eq('0원: 판정', txt(page, '#verdictMain'), 'B보다 100g당 ₩1,067 더 저렴')
        c.eq('0원: A 표시 ₩0', txt(page, '#aShowPer'), '₩0')
        c.eq('0원: A 실제 ₩0', txt(page, '#aTrue'), '₩0')
        c.eq('0원: A 배지 5.25kg 남음', txt(page, '#aBadges'), '5.25kg 남음')
        c.eq('0원: A 줄', txt(page, '#aLine'), '5.25kg 남음 · 100g당 ₩0')
        c.eq('0원: B 기한 내 완식 배지', txt(page, '#bBadges'), '기한 내 완식')
        c.eq('0원: B 줄', txt(page, '#bLine'), '100g당 표시 ₩1,067 → 실제 ₩1,067')
        c.eq('0원: A 카드 승자 강조', 'is-winner' in (page.locator('#cardA').get_attribute('class') or ''), True)

        # 카드별 계산 불가 (A 용량 빈칸 / 0 / A 가격 빈칸)
        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')
        ensure_step1(page)
        page.fill('#aValue', '')
        r = comp(page)
        c.eq('A 빈 용량: 기본 조건은 유효', r['baseValid'], True)
        c.eq('A 빈 용량: A 무효', r['cards']['a']['valid'], False)
        c.eq('A 빈 용량: B 유효', r['cards']['b']['valid'], True)
        c.eq('A 빈 용량: 판정 invalid', r['verdict']['kind'], 'invalid')
        show_result(page)
        open_folds(page)
        c.eq('A 빈 용량: 판정 문구', txt(page, '#resultBig'), '계산 불가')
        c.eq('A 빈 용량: 사유', txt(page, '#verdictReason'), 'A 제품 입력 확인')
        c.eq('A 빈 용량: A 줄 계산 불가', txt(page, '#aLine'), '계산 불가')
        c.eq('A 빈 용량: A 실제 계산 불가', txt(page, '#aTrue'), '계산 불가')
        c.eq('A 빈 용량: B 실제는 표시', txt(page, '#bTrue'), '₩1,067')
        c.eq('A 빈 용량: B 줄은 표시', txt(page, '#bLine'), '100g당 표시 ₩1,067 → 실제 ₩1,067')
        c.eq('A 빈 용량: 배지 없음', page.locator('#aBadges .badge').count() + page.locator('#bBadges .badge').count(), 0)
        c.eq('A 빈 용량: 승자 강조 없음', page.locator('.rcard.is-winner').count(), 0)
        no_bad_numbers(c, page, 'A 빈 용량')

        ensure_step1(page)
        page.fill('#aValue', '0')
        show_result(page)
        c.eq('A 0kg: 계산 불가', txt(page, '#resultBig'), '계산 불가')
        ensure_step1(page)
        page.fill('#aValue', '12')
        page.fill('#aPrice', '')
        show_result(page)
        c.eq('A 빈 가격: 계산 불가', txt(page, '#resultBig'), '계산 불가')
        c.eq('A 빈 가격: 사유', txt(page, '#verdictReason'), 'A 제품 입력 확인')
        ensure_step1(page)
        page.fill('#aPrice', '89000')
        assert_default_ko(c, page, '카드 복원')

        # 거대 수치 — Infinity/NaN 없이 계산
        ensure_step1(page)
        page.fill('#aValue', '999999')
        page.fill('#aPrice', '999999999')
        r = comp(page)
        c.eq('거대 수치: A 유효', r['cards']['a']['valid'], True)
        c.eq('거대 수치: 소진일 6,666,660일', r['cards']['a']['consumptionDays'], 6666660)
        show_result(page)
        open_folds(page)
        c.eq('거대 수치: 화면 A 소진일', txt(page, '#aDays'), '6,666,660일 필요')
        c.eq('거대 수치: 화면 A 남는 양', txt(page, '#aLeft'), '999,992.25kg')
        c.eq('거대 수치: 화면 A 실제 단가', txt(page, '#aTrue'), won(999999999 / 6750 * 100))
        c.check('거대 수치: 큰 숫자 폭 안에 맞음', page.evaluate("(() => { const e = document.getElementById('resultBig'); return e.scrollWidth <= e.clientWidth + 1; })()"), True)
        no_bad_numbers(c, page, '거대 수치')
        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')

        # 하루 급여량이 매우 크면 둘 다 기한 내 완식 → 표시 단가로 승부(A 승)
        ensure_step1(page)
        page.fill('#daily', '1000000')
        r = comp(page)
        c.eq('초대량 급여: A 소진일 1일', r['cards']['a']['consumptionDays'], 1)
        c.eq('초대량 급여: A 남는 양 0', r['cards']['a']['leftoverG'], 0)
        c.eq('초대량 급여: A 승', r['verdict']['winner'], 'A')
        show_result(page)
        open_folds(page)
        c.eq('초대량 급여: 결과 라벨 A · 100g당', txt(page, '#resultLabel'), 'A · 100g당')
        c.eq('초대량 급여: 큰 숫자 ₩742', txt(page, '#resultBig'), won(89000 / 12000 * 100))
        c.eq('초대량 급여: 판정', txt(page, '#verdictMain'), 'B보다 100g당 ₩325 더 저렴')
        c.eq('초대량 급여: A 줄', txt(page, '#aLine'), '기한 내 완식 · 100g당 ₩742')
        c.eq('초대량 급여: A 배지 없음', txt(page, '#aBadges'), '')
        c.eq('초대량 급여: B 배지', txt(page, '#bBadges'), '기한 내 완식')
        c.eq('초대량 급여: 소진일 1일', txt(page, '#aDays'), '1일')
        open_settings(page)
        page.click('#presetChips .chip[data-preset="dogDry"]')

        # 개봉일 변경 → 소진 예정일 이동
        ensure_step1(page)
        page.fill('#openDate', '2027-01-01')
        r = comp(page)
        c.eq('개봉일 변경: A 소진 예정일 2027-03-22', r['cards']['a']['finishDate'], '2027-03-22')
        c.eq('개봉일 변경: B 소진 예정일 2027-01-21', r['cards']['b']['finishDate'], '2027-01-21')
        show_result(page)
        open_folds(page)
        c.eq('개봉일 변경: 화면 A 소진일', comp(page)['cards']['a']['finishDate'], '2027-03-22')

        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # today 파라미터로 날짜 고정 (2027-02-28 → +80일 = 2027-05-19, +20일 = 2027-03-20)
    h2 = open_page(browser, today='2027-02-28')
    p2 = h2['page']
    try:
        c.eq('today=2027-02-28: 개봉일 기본값', st(p2)['open'], '2027-02-28')
        c.eq('today=2027-02-28: A 소진 예정일', comp(p2)['cards']['a']['finishDate'], '2027-05-19')
        c.eq('today=2027-02-28: B 소진 예정일', comp(p2)['cards']['b']['finishDate'], '2027-03-20')
        c.eq('today=2027-02-28: 페이지 예외 0', h2['page_errors'], [])
    finally:
        h2['ctx'].close()


# ---------------------------------------------------------------------------
# ⑬ 2스텝 전환(확인 → 결과 → 다시 입력) · 접이식 · 입력값 localStorage 복원
# ---------------------------------------------------------------------------
def t13(browser, c, shots):
    h = open_page(browser, viewport={'width': 390, 'height': 844}, dsf=2)
    page = h['page']
    try:
        # 1) 시작 상태: 1 / 2 입력 화면, 접이식 닫힘, 부연 문구 없음
        c.eq('시작: Step 1 표시', page.locator('#stepInput').is_visible(), True)
        c.eq('시작: Step 2 숨김', page.locator('#stepResult').is_hidden(), True)
        c.eq('시작: 단계 표시 1 / 2', txt(page, '#stepTag'), '1 / 2')
        c.eq('시작: 확인 버튼 문구', txt(page, '#confirmBtn'), '확인')
        c.eq('시작: 세부 설정 접힘', page.evaluate("document.getElementById('moreSettings').open"), False)
        c.eq('시작: 자세히 접힘', page.evaluate("document.getElementById('detailFold').open"), False)
        t1text = body_text(page)
        c.check('Step 1: 부연 고지 없음', '단순 참고용' not in t1text and '보관 일수는' not in t1text and '비공식 독립 도구' not in t1text, t1text[:200])
        c.check('Step 1: 면책/소개 문구 없음', '참고용 계산' not in t1text and '비공식' not in t1text, None)
        c.eq('Step 1: H1은 시각적으로 숨김(sr-only)', 'sr-only' in (page.locator('#pageTitle').get_attribute('class') or ''), True)

        # 2) 입력 → 확인 → 결과
        page.fill('#daily', '120')
        page.fill('#keepDays', '30')
        page.fill('#aValue', '8')
        page.fill('#aPrice', '61000')
        page.fill('#bValue', '2.5')
        page.fill('#bPrice', '24000')
        page.wait_for_timeout(60)
        c.eq('확인 전엔 결과 숨김', page.locator('#stepResult').is_hidden(), True)
        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(120)
        c.eq('확인 → Step 2 표시', page.locator('#stepResult').is_visible(), True)
        c.eq('확인 → Step 1 숨김', page.locator('#stepInput').is_hidden(), True)
        c.eq('확인 → 단계 표시 2 / 2', txt(page, '#stepTag'), '2 / 2')
        c.eq('확인 → body data-step result', page.evaluate('document.body.dataset.step'), 'result')
        c.eq('확인 → 결과 섹션 포커스', page.evaluate('document.activeElement && document.activeElement.id'), 'stepResult')
        c.eq('확인 → 결과 라벨', txt(page, '#resultLabel'), 'B · 100g당')
        c.eq('확인 → 큰 숫자 ₩960', txt(page, '#resultBig'), won(24000 / 2500 * 100))
        c.eq('확인 → 한 줄 비교', txt(page, '#verdictMain'), 'A보다 100g당 ₩734 더 저렴')
        c.eq('확인 → 카드 A 배지 4.4kg 남음', txt(page, '#aBadges'), '4.4kg 남음')
        c.eq('확인 → 카드 A 줄', txt(page, '#aLine'), '100g당 표시 ₩763 → 실제 ₩1,694')
        c.eq('확인 → 카드 B 줄', txt(page, '#bLine'), '기한 내 완식 · 100g당 ₩960')
        c.eq('확인 → 자세히 접힌 채', page.evaluate("document.getElementById('detailFold').open"), False)
        t2text = body_text(page)
        c.not_contains('Step 2 첫 화면에 상세 숨김(하루 식비)', t2text, '하루 식비')
        c.not_contains('Step 2 첫 화면에 상세 숨김(면책)', t2text, '단순 참고용 계산입니다')

        # 3) 자세히 보기 접이식 열기/닫기
        page.click('#detailFold > summary')
        page.wait_for_timeout(80)
        c.eq('자세히 보기 클릭 → 펼침', page.evaluate("document.getElementById('detailFold').open"), True)
        c.contains('자세히 보기 펼침 → 하루 식비', body_text(page), '하루 식비')
        c.contains('자세히 보기 펼침 → 면책', body_text(page), '단순 참고용 계산입니다')
        c.eq('자세히 보기 펼침 → 조건 링크 복사', txt(page, '#copyLinkBtn'), '조건 링크 복사')
        page.click('#detailFold > summary')
        page.wait_for_timeout(80)
        c.eq('자세히 보기 다시 클릭 → 접힘', page.evaluate("document.getElementById('detailFold').open"), False)

        # 4) ← 다시 입력 → Step 1 복귀, 입력값 유지
        page.click('#backBtn')
        page.wait_for_function('document.getElementById("stepInput").hidden === false')
        page.wait_for_timeout(80)
        c.eq('다시 입력 → Step 1 표시', page.locator('#stepInput').is_visible(), True)
        c.eq('다시 입력 → Step 2 숨김', page.locator('#stepResult').is_hidden(), True)
        c.eq('다시 입력 → 단계 표시 1 / 2', txt(page, '#stepTag'), '1 / 2')
        c.eq('다시 입력 → body data-step input', page.evaluate('document.body.dataset.step'), 'input')
        c.eq('다시 입력 → 하루 급여량 유지 120', page.locator('#daily').input_value(), '120')
        c.eq('다시 입력 → 소진기한 유지 30', page.locator('#keepDays').input_value(), '30')
        c.eq('다시 입력 → A 용량 유지 8', page.locator('#aValue').input_value(), '8')
        c.eq('다시 입력 → A 가격 유지 61,000', page.locator('#aPrice').input_value(), '61,000')
        c.eq('다시 입력 → B 용량 유지 2.5', page.locator('#bValue').input_value(), '2.5')
        c.eq('다시 입력 → B 가격 유지 24,000', page.locator('#bPrice').input_value(), '24,000')
        s = st(page)
        c.eq('다시 입력 → 상태 유지 daily', s['daily'], 120)
        c.eq('다시 입력 → 상태 유지 a.grams', s['a']['grams'], 8000)
        c.eq('다시 입력 → 상태 유지 b.price', s['b']['price'], 24000)

        # 5) Enter 키로도 확인 동작
        page.locator('#daily').press('Enter')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        c.eq('Enter 키 → Step 2 표시', page.locator('#stepResult').is_visible(), True)
        c.eq('Enter 키 → 결과 유지', txt(page, '#resultBig'), won(24000 / 2500 * 100))
        page.click('#backBtn')
        page.wait_for_function('document.getElementById("stepInput").hidden === false')

        # 6) 입력값 localStorage 저장 + 새 페이지(같은 브라우저)에서 자동 복원
        stored = page.evaluate('localStorage.getItem("pfc.inputs")')
        c.check('localStorage pfc.inputs 저장됨', bool(stored), str(stored)[:80])
        if stored:
            sd = json.loads(stored)
            c.eq('저장된 daily 120', sd.get('daily'), 120)
            c.eq('저장된 keep 30', sd.get('keep'), 30)
            c.eq('저장된 a.grams 8000', (sd.get('a') or {}).get('grams'), 8000)
            c.eq('저장된 b.price 24000', (sd.get('b') or {}).get('price'), 24000)

        p2 = h['ctx'].new_page()
        p2_errors = []
        p2_console = []
        p2.on('pageerror', lambda e: p2_errors.append(str(e)))
        p2.on('console', lambda m: p2_console.append(m.text) if m.type == 'error' else None)
        p2.goto(f'{BASE}/?today={TODAY}', wait_until='load')
        wait_ready(p2)
        s2 = st(p2)
        c.eq('새 페이지 복원: daily', s2['daily'], 120)
        c.eq('새 페이지 복원: keep', s2['keep'], 30)
        c.eq('새 페이지 복원: a.grams', s2['a']['grams'], 8000)
        c.eq('새 페이지 복원: a.price', s2['a']['price'], 61000)
        c.eq('새 페이지 복원: b.grams', s2['b']['grams'], 2500)
        c.eq('새 페이지 복원: b.price', s2['b']['price'], 24000)
        c.eq('새 페이지 복원: 입력칸 daily', p2.locator('#daily').input_value(), '120')
        c.eq('새 페이지 복원: 입력칸 aPrice', p2.locator('#aPrice').input_value(), '61,000')
        c.eq('새 페이지 복원: Step 1 부터', txt(p2, '#stepTag'), '1 / 2')
        c.eq('새 페이지 복원: Step 1 표시', p2.locator('#stepInput').is_visible(), True)
        p2.click('#confirmBtn')
        p2.wait_for_function('document.getElementById("stepResult").hidden === false')
        c.eq('새 페이지 복원: 결과 큰 숫자 ₩960', txt(p2, '#resultBig'), won(24000 / 2500 * 100))
        c.eq('새 페이지 복원: 결과 한 줄 비교', txt(p2, '#verdictMain'), 'A보다 100g당 ₩734 더 저렴')
        c.eq('새 페이지: 페이지 예외 0', p2_errors, [])
        c.eq('새 페이지: 콘솔 오류 0', p2_console, [])
        p2.close()

        # 7) 결과 화면에서도 언어 전환이 즉시 반영
        show_result(page)
        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(150)
        c.eq('결과 화면 언어 전환: 결과 라벨', txt(page, '#resultLabel'), 'B · per 100g')
        # 직접 입력값(61,000 · 24,000 KRW)은 참고 환율(1 USD=1,380 KRW)로 환산: 44.20 · 17.39 USD
        c.eq('결과 화면 언어 전환: A 가격 환산 44.2', st(page)['a']['price'], 44.2)
        c.eq('결과 화면 언어 전환: B 가격 환산 17.39', st(page)['b']['price'], 17.39)
        c.eq('결과 화면 언어 전환: 큰 숫자', txt(page, '#resultBig'), usd(17.39 / 2500 * 100))
        c.eq('결과 화면 언어 전환: Step 2 유지', page.locator('#stepResult').is_visible(), True)
        c.contains('결과 화면 언어 전환: 다시 입력 라벨', txt(page, '#backBtn'), 'Edit inputs')
        c.check('결과 화면 언어 전환: 화살표 유지', '←' in txt(page, '#backBtn'), txt(page, '#backBtn'))

        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ⑭ 언어별 기본 가격 프리셋 · 통화 정합 (영어 전환 시 $89,000 버그 회귀)
# ---------------------------------------------------------------------------
def t14_language_price_presets(browser, c, shots):
    h = open_page(browser, viewport={'width': 390, 'height': 844}, dsf=2)
    page = h['page']
    try:
        # 1) 한국어 기본값은 KRW 89,000 / 32,000
        s = st(page)
        c.eq('KO 기본 A 가격 89000', s['a']['price'], 89000)
        c.eq('KO 기본 B 가격 32000', s['b']['price'], 32000)
        c.eq('KO 기본 통화 ₩', txt(page, '#aCur'), '₩')

        # 2) EN 전환 → USD 프리셋 64 / 23 (원화 숫자에 $ 만 붙는 버그 회귀)
        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(150)
        s = st(page)
        c.eq('EN A 가격 64 USD', s['a']['price'], 64)
        c.eq('EN B 가격 23 USD', s['b']['price'], 23)
        c.eq('EN A 입력값 64', page.locator('#aPrice').input_value(), '64')
        c.eq('EN B 입력값 23', page.locator('#bPrice').input_value(), '23')
        c.eq('EN 통화 기호 $', txt(page, '#aCur'), '$')
        eb = body_text(page)
        c.check('EN 화면에 $89,000 없음', '$89,000' not in eb and '89,000' not in eb, eb[:200])
        c.check('EN 화면에 $32,000 없음', '$32,000' not in eb and '32,000' not in eb, eb[:200])
        show_result(page)
        open_folds(page)
        c.eq('EN 큰 숫자 $0.77', txt(page, '#resultBig'), usd(23 / 3000 * 100))
        c.eq('EN 한 줄 비교', txt(page, '#verdictMain'), '$0.18 cheaper per 100g than A')
        c.eq('EN A 표시 $0.53', txt(page, '#aShowPer'), usd(64 / 12000 * 100))
        c.eq('EN A 실제 $0.95', txt(page, '#aTrue'), usd(64 / 6750 * 100))
        ensure_step1(page)

        # 3) EN 프리셋 4종도 USD 기준
        for key, (pa, pb) in {'dogDry': (64, 23), 'catDry': (43, 12), 'treat': (16, 5), 'wetCan': (30, 9)}.items():
            page.click(f'#presetChips .chip[data-preset="{key}"]')
            page.wait_for_timeout(60)
            s = st(page)
            c.eq(f'EN 프리셋 {key} A ${pa}', s['a']['price'], pa)
            c.eq(f'EN 프리셋 {key} B ${pb}', s['b']['price'], pb)

        # 4) KO 복귀 → KRW 프리셋 원값으로 정확히 복원
        page.click('#presetChips .chip[data-preset="dogDry"]')
        page.wait_for_timeout(60)
        page.click('.lang-btn[data-lang="ko"]')
        page.wait_for_function('document.documentElement.lang === "ko"')
        page.wait_for_timeout(150)
        s = st(page)
        c.eq('KO 복귀 A 89000', s['a']['price'], 89000)
        c.eq('KO 복귀 B 32000', s['b']['price'], 32000)
        c.eq('KO 복귀 통화 ₩', txt(page, '#aCur'), '₩')

        # 5) 직접 입력한 가격은 언어 전환 시 참고 환율로 환산 (1 USD = 1,380 KRW)
        page.fill('#aPrice', '69000')
        page.fill('#bPrice', '27600')
        page.wait_for_timeout(60)
        c.eq('직접 입력 후 프리셋 해제', st(page)['preset'], None)
        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(150)
        s = st(page)
        c.eq('커스텀 69,000 KRW → $50', s['a']['price'], 50)
        c.eq('커스텀 27,600 KRW → $20', s['b']['price'], 20)
        c.eq('커스텀 입력값 A 50', page.locator('#aPrice').input_value(), '50')
        c.eq('커스텀 입력값 B 20', page.locator('#bPrice').input_value(), '20')
        page.click('.lang-btn[data-lang="ko"]')
        page.wait_for_function('document.documentElement.lang === "ko"')
        page.wait_for_timeout(150)
        s = st(page)
        c.eq('환산 후 KO 복귀 A 69,000', s['a']['price'], 69000)
        c.eq('환산 후 KO 복귀 B 27,600', s['b']['price'], 27600)
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # 6) 영어 브라우저 자동 감지(신규 방문)에서도 USD 기본값으로 시작
    h2 = open_page(browser, viewport={'width': 390, 'height': 844}, locale='en-US')
    p2 = h2['page']
    try:
        s2 = st(p2)
        c.eq('EN 자동감지: lang en', s2['lang'], 'en')
        c.eq('EN 자동감지: A 64 USD', s2['a']['price'], 64)
        c.eq('EN 자동감지: B 23 USD', s2['b']['price'], 23)
        c.eq('EN 자동감지: A 입력값 64', p2.locator('#aPrice').input_value(), '64')
        c.eq('EN 자동감지: 통화 $', txt(p2, '#aCur'), '$')
        b2 = body_text(p2)
        c.check('EN 자동감지: $89,000 없음', '$89,000' not in b2 and '89,000' not in b2, b2[:200])
        show_result(p2)
        c.eq('EN 자동감지: 큰 숫자 $0.77', txt(p2, '#resultBig'), usd(23 / 3000 * 100))
        c.eq('EN 자동감지: 한 줄 비교', txt(p2, '#verdictMain'), '$0.18 cheaper per 100g than A')
        h2['ctx'].close()
    finally:
        pass

    # 7) ?lang=en URL 으로도 USD 기본값
    h3 = open_page(browser, query='lang=en', locale='ko-KR')
    try:
        s3 = st(h3['page'])
        c.eq('?lang=en: A 64 USD', s3['a']['price'], 64)
        c.eq('?lang=en: B 23 USD', s3['b']['price'], 23)
        c.eq('?lang=en: 통화 $', txt(h3['page'], '#aCur'), '$')
        h3['ctx'].close()
    finally:
        pass


# ---------------------------------------------------------------------------
# ⑮ 펄친 콘텐츠가 하단 바·푸터에 가리지 않음 (모바일 390 · 440 · 데스크톱 1280)
# ---------------------------------------------------------------------------
def t15_fold_not_covered(browser, c, shots):
    def geom(page, fold_sel, step_sel):
        return page.evaluate("""(args) => {
            const [foldSel, stepSel] = args;
            const r = (el) => el.getBoundingClientRect();
            const fold = document.querySelector(foldSel);
            const foot = document.querySelector(stepSel + ' .step-foot');
            const footer = document.querySelector('.site-footer');
            const frame = document.querySelector('.app-frame');
            const last = fold.querySelector('.fold-body').lastElementChild;
            const rb = r(fold.querySelector('.fold-body'));
            const rf = r(foot), rft = r(footer);
            let covered = false;
            if (last) {
                const rl = r(last);
                const el = document.elementFromPoint(Math.min(window.innerWidth - 2, Math.max(2, rl.left + rl.width / 2)), Math.min(window.innerHeight - 2, Math.max(2, rl.top + rl.height / 2)));
                covered = !!(el && (foot.contains(el) || footer.contains(el) || !fold.contains(el)));
            }
            return {
                docH: document.documentElement.scrollHeight, ih: window.innerHeight,
                foldBodyBottom: Math.round(rb.bottom), foldBodyTop: Math.round(rb.top),
                footTop: Math.round(rf.top), footBottom: Math.round(rf.bottom),
                footerTop: Math.round(rft.top), footerBottom: Math.round(rft.bottom),
                frameScrollH: frame.scrollHeight, frameClientH: frame.clientHeight,
                lastCovered: covered, scrollY: window.scrollY,
                footPadBottom: parseFloat(getComputedStyle(foot).paddingBottom),
                footerPadBottom: parseFloat(getComputedStyle(footer).paddingBottom),
            };
        }""", [fold_sel, step_sel])

    # ---- 모바일 390×844 : 세부 설정 펄침
    h = open_page(browser, viewport={'width': 390, 'height': 844}, dsf=2)
    page = h['page']
    try:
        page.click('#moreSettings > summary')
        page.wait_for_timeout(150)
        c.eq('모바일: 세부 설정 펄침', page.evaluate("document.getElementById('moreSettings').open"), True)
        g = geom(page, '#moreSettings', '#stepInput')
        c.check('모바일: 펄침 시 문서가 뷰포트보다 길어져 스크롤 가능', g['docH'] > g['ih'], g)
        c.check('모바일: 세부 설정 콘텐츠가 확인 바보다 위에서 끝남(겹침 없음)', g['foldBodyBottom'] <= g['footTop'], g)
        c.check('모바일: 확인 바가 푸터보다 위', g['footBottom'] <= g['footerTop'] + 1, g)
        c.check('모바일: 하단 바·푸터가 푸터에 덮이지 않음', not g['lastCovered'] or g['foldBodyBottom'] <= g['footerTop'], g)
        # 맨 아래까지 스크롤했을 때 마지막 안내 문구가 바/푸터에 가리지 않고 보임
        page.evaluate('window.scrollTo(0, document.documentElement.scrollHeight)')
        page.wait_for_timeout(120)
        last_ok = page.evaluate("""() => {
            const note = document.querySelector('#moreSettings .keep-note');
            note.scrollIntoView({ block: 'center' });
            const r = note.getBoundingClientRect();
            const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            const foot = document.querySelector('#stepInput .step-foot');
            const footer = document.querySelector('.site-footer');
            return { ok: !!(el && note.contains(el)) && !foot.contains(el) && !footer.contains(el),
                     top: Math.round(r.top), bottom: Math.round(r.bottom), ih: window.innerHeight };
        }""")
        c.check('모바일: 스크롤 후 세부 설정 마지막 문구 가리지 않음', last_ok['ok'], last_ok)
        c.check('모바일: 하단 바 여백/푸터 세이프에어리어 패딩 설정됨', g['footPadBottom'] >= 4 and g['footerPadBottom'] >= 14, g)
        page.screenshot(path=str(SHOT_DIR / 'farmersdog-mobile-step1-moreopen.png'))
        c.check('모바일 세부 설정 펄침 스크린샷 저장', (SHOT_DIR / 'farmersdog-mobile-step1-moreopen.png').stat().st_size > 20000, '')

        # ---- 모바일 Step 2 : 자세히 보기 펄침
        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(150)
        page.click('#detailFold > summary')
        page.wait_for_timeout(150)
        g2 = geom(page, '#detailFold', '#stepResult')
        c.check('모바일 Step2: 자세히 보기 펄침 시 문서 스크롤 가능', g2['docH'] > g2['ih'], g2)
        c.check('모바일 Step2: 상세 콘텐츠가 다시 입력 바보다 위에서 끝남', g2['foldBodyBottom'] <= g2['footTop'], g2)
        c.check('모바일 Step2: 다시 입력 바·푸터가 상세를 가리지 않음', g2['footBottom'] <= g2['footerTop'] + 1, g2)
        page.evaluate('window.scrollTo(0, document.documentElement.scrollHeight)')
        page.wait_for_timeout(120)
        last_ok2 = page.evaluate("""() => {
            const note = document.querySelector('#detailFold .disclaimers p:last-child');
            note.scrollIntoView({ block: 'center' });
            const r = note.getBoundingClientRect();
            const el = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            const foot = document.querySelector('#stepResult .step-foot');
            const footer = document.querySelector('.site-footer');
            return { ok: !!(el && note.contains(el)) && !foot.contains(el) && !footer.contains(el), top: Math.round(r.top), bottom: Math.round(r.bottom) };
        }""")
        c.check('모바일 Step2: 스크롤 후 면책 마지막 줄 가리지 않음', last_ok2['ok'], last_ok2)
        page.screenshot(path=str(SHOT_DIR / 'farmersdog-mobile-step2-detailopen.png'))
        c.check('모바일 자세히 보기 펄침 스크린샷 저장', (SHOT_DIR / 'farmersdog-mobile-step2-detailopen.png').stat().st_size > 20000, '')
        c.eq('모바일: 페이지 예외 0', h['page_errors'], [])
        c.eq('모바일: 콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # ---- 440px 넓이 모바일 뷰포트에서도 가로 넘침·겹침 없음
    h2 = open_page(browser, viewport={'width': 440, 'height': 844}, dsf=2)
    p2 = h2['page']
    try:
        p2.click('#moreSettings > summary')
        p2.wait_for_timeout(150)
        g3 = geom(p2, '#moreSettings', '#stepInput')
        c.check('440: 세부 설정 펄침 콘텐츠가 확인 바에 가리지 않음', g3['foldBodyBottom'] <= g3['footTop'], g3)
        c.check('440: 문서 스크롤 가능', g3['docH'] > g3['ih'], g3)
        sw = p2.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('440: 세부 설정 펄침 가로 스크롤 없음', sw[0] <= sw[1], sw)
        p2.screenshot(path=str(SHOT_DIR / 'farmersdog-mobile-440-moreopen.png'))
        c.check('440 세부 설정 펄침 스크린샷 저장', (SHOT_DIR / 'farmersdog-mobile-440-moreopen.png').stat().st_size > 20000, '')
        p2.click('#confirmBtn')
        p2.wait_for_function('document.getElementById("stepResult").hidden === false')
        p2.wait_for_timeout(120)
        p2.click('#detailFold > summary')
        p2.wait_for_timeout(150)
        g4 = geom(p2, '#detailFold', '#stepResult')
        c.check('440 Step2: 자세히 보기 콘텐츠가 다시 입력 바에 가리지 않음', g4['foldBodyBottom'] <= g4['footTop'], g4)
        p2.screenshot(path=str(SHOT_DIR / 'farmersdog-mobile-440-detailopen.png'))
        c.check('440 자세히 보기 펄침 스크린샷 저장', (SHOT_DIR / 'farmersdog-mobile-440-detailopen.png').stat().st_size > 20000, '')
        c.eq('440: 페이지 예외 0', h2['page_errors'], [])
        c.eq('440: 콘솔 오류 0', h2['console_errors'], [])
    finally:
        h2['ctx'].close()

    # ---- 데스크톱 1280×800 : PC 2단 — 왼쪽 입력은 페이지 스크롤, 오른쪽 결과 패널은 내부 스크롤로 전체 콘텐츠에 닿을 수 있고 바·푸터가 가리지 않음
    h3 = open_page(browser, viewport={'width': 1280, 'height': 800}, dsf=1)
    p3 = h3['page']
    try:
        p3.click('#moreSettings > summary')
        p3.wait_for_timeout(150)
        g5 = geom(p3, '#moreSettings', '#stepInput')
        c.check('데스크톱: 세부 설정 펄침 시 페이지 스크롤 가능', g5['docH'] > g5['ih'], g5)
        c.check('데스크톱: 세부 설정 콘텐츠가 확인 버튼보다 위에서 끝남(겹침 없음)', g5['foldBodyBottom'] <= g5['footTop'] + 1, g5)
        # 페이지를 맨 아래까지 스크롤하면 확인 버튼이 보임
        p3.evaluate('window.scrollTo(0, document.documentElement.scrollHeight)')
        p3.wait_for_timeout(120)
        bottom_ok = p3.evaluate("""() => {
            const cta = document.getElementById('confirmBtn').getBoundingClientRect();
            return { ctaVisible: cta.bottom <= window.innerHeight + 1 && cta.top >= -1, ctaBottom: Math.round(cta.bottom), ih: window.innerHeight };
        }""")
        c.check('데스크톱: 스크롤 후 확인 버튼이 뷰포트 안에 보임', bottom_ok['ctaVisible'], bottom_ok)
        p3.screenshot(path=str(SHOT_DIR / 'farmersdog-desktop-1280-moreopen.png'))
        c.check('데스크톱 세부 설정 펄침 스크린샷 저장', (SHOT_DIR / 'farmersdog-desktop-1280-moreopen.png').stat().st_size > 20000, '')
        p3.evaluate('window.scrollTo(0, 0)')
        p3.click('#confirmBtn')
        p3.wait_for_function('document.getElementById("stepResult").hidden === false')
        p3.wait_for_timeout(150)
        p3.click('#detailFold > summary')
        p3.wait_for_timeout(150)
        panel_ok = p3.evaluate("""() => {
            const panel = document.getElementById('stepResult');
            const panelCs = getComputedStyle(panel);
            const scrollable = panel.scrollHeight > panel.clientHeight + 1;
            panel.scrollTop = panel.scrollHeight;
            const pr = panel.getBoundingClientRect();
            const last = document.querySelector('#detailFold .disclaimers p:last-child');
            const lr = last.getBoundingClientRect();
            return { panelScrollable: scrollable, panelPos: panelCs.position, panelMaxH: panelCs.maxHeight,
                     insideAfterScroll: lr.top >= pr.top - 1 && lr.bottom <= pr.bottom + 1,
                     lastBottom: Math.round(lr.bottom), panelBottom: Math.round(pr.bottom), ih: window.innerHeight };
        }""")
        c.check('데스크톱 Step2: 결과 패널 내부 스크롤 가능', panel_ok['panelScrollable'], panel_ok)
        c.check('데스크톱 Step2: 패널 스크롤 후 자세히 보기 면책까지 패널 안에 보임', panel_ok['insideAfterScroll'], panel_ok)
        c.eq('데스크톱 Step2: 결과 패널 sticky 유지', panel_ok['panelPos'], 'sticky')
        c.eq('데스크톱: 페이지 예외 0', h3['page_errors'], [])
        c.eq('데스크톱: 콘솔 오류 0', h3['console_errors'], [])
    finally:
        h3['ctx'].close()


# ---------------------------------------------------------------------------
# ⑯ 모바일 UX: 뒤로가기 동선 · 터치 타깃 확대 · 상단 빈 공간 축소 · 날짜 표시
# ---------------------------------------------------------------------------
def t16_mobile_ux_patch(browser, c, shots):
    h = open_page(browser, viewport={'width': 390, 'height': 844}, dsf=2)
    page = h['page']
    try:
        # 1) 상단 빈 공간 축소: 첫 입력 카드가 헤더 바로 아래에서 시작
        top = page.evaluate("""() => {
            const head = document.querySelector('.app-head').getBoundingClientRect();
            const card = document.getElementById('amountForm').getBoundingClientRect();
            return { gap: Math.round(card.top - head.bottom), headBottom: Math.round(head.bottom), cardTop: Math.round(card.top) };
        }""")
        c.check('Step1 상단 빈 공간 축소 (헤더→입력카드 간격 ≤ 24px)', top['gap'] <= 24, top)

        # 2) 터치 타깃 44px 수준 (세부 설정 내부 포함)
        def box(sel):
            return page.locator(sel).first.bounding_box()

        open_settings(page)
        page.wait_for_timeout(60)
        for sel, label, minh in [
            ('#petChips .chip', '반려동물 칩', 44), ('#presetChips .chip', '종류별 프리셋 칩', 44),
            ('#dailyPresets button', '하루 급여량 프리셋', 44), ('#moreSettings > summary', '세부 설정 요약', 44),
            ('#openDate', '개봉일 입력', 44), ('.text-input', '이름 입력', 44),
            ('.link-btn', '하단 법적 링크', 44), ('.lang-btn', '언어 버튼', 40),
            ('.seg .seg-btn', '단위 체계 버튼', 40), ('#confirmBtn', '확인 버튼', 48),
            ('.site-footer', '푸터 여백 포함', 80),
        ]:
            b = box(sel)
            c.check(f'터치 타깃 {label} 높이 ≥ {minh}px', b is not None and b['height'] >= minh,
                    f'{sel}: {None if b is None else round(b["height"], 1)}')
        close_folds(page)

        # 3) 한국어 날짜 표시 yyyy-mm-dd (네이티브 입력 대신 텍스트 표시)
        dw = page.evaluate("""() => {
            const wrap = document.querySelector('#openDate').closest('.date-wrap');
            const ph = wrap.querySelector('.date-ph');
            return { cls: wrap.className, phText: ph.textContent, phVisible: getComputedStyle(ph).display !== 'none', inputValue: document.getElementById('openDate').value };
        }""")
        c.check('KO 개봉일 표시 yyyy-mm-dd', dw['phVisible'] and dw['phText'] == dw['inputValue'] and '/' not in dw['phText'], dw)
        c.check('KO 개봉일 date-wrap iso 클래스', 'iso' in dw['cls'], dw['cls'])
        open_settings(page)
        page.wait_for_timeout(60)
        ew = page.evaluate("""() => {
            const wrap = document.getElementById('expiryDate').closest('.date-wrap');
            const ph = wrap.querySelector('.date-ph');
            return { phText: ph.textContent, empty: ph.dataset.empty, display: getComputedStyle(ph).display };
        }""")
        c.check('KO 빈 유통기한 YYYY-MM-DD 플레이스홀더', ew['phText'] == 'YYYY-MM-DD' and ew['empty'] == 'true' and ew['display'] != 'none', ew)
        page.fill('#expiryDate', '2027-01-10')
        page.wait_for_timeout(60)
        ew2 = page.evaluate("""() => {
            const wrap = document.getElementById('expiryDate').closest('.date-wrap');
            const ph = wrap.querySelector('.date-ph');
            return { phText: ph.textContent, empty: ph.dataset.empty };
        }""")
        c.check('KO 유통기한 입력 후 yyyy-mm-dd 표시', ew2['phText'] == '2027-01-10' and ew2['empty'] == 'false', ew2)
        page.fill('#expiryDate', '')
        page.wait_for_timeout(60)
        c.eq('유통기한 비우면 기본 계산으로 복귀', st(page)['expiry'], '')
        close_folds(page)

        # 4) 영어: 날짜는 네이티브 입력 유지 (커스텀 텍스트 숨김)
        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(150)
        en_date = page.evaluate("""() => {
            const wrap = document.querySelector('#openDate').closest('.date-wrap');
            const ph = wrap.querySelector('.date-ph');
            return { cls: wrap.className, display: getComputedStyle(ph).display, inputValue: document.getElementById('openDate').value };
        }""")
        c.check('EN 날짜는 네이티브 표시(iso 아님, 텍스트 숨김)', 'iso' not in en_date['cls'] and en_date['display'] == 'none', en_date)
        page.click('.lang-btn[data-lang="ko"]')
        page.wait_for_function('document.documentElement.lang === "ko"')
        page.wait_for_timeout(150)
        # 언어 전환으로 프리셋 가격이 64/23 → 89000/32000 되돌아옴
        c.eq('KO 복귀 A 가격 89000', st(page)['a']['price'], 89000)

        # 5) 모바일 뒤로가기(2 / 2 → 1 / 2 수정 동선)
        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(80)
        c.eq('확인 → Step 2', txt(page, '#stepTag'), '2 / 2')
        page.go_back()
        page.wait_for_function('document.getElementById("stepInput").hidden === false')
        page.wait_for_timeout(80)
        c.eq('브라우저 뒤로가기 → Step 1', txt(page, '#stepTag'), '1 / 2')
        c.eq('뒤로가기 후 Step 1 표시', page.locator('#stepInput').is_visible(), True)
        c.eq('뒤로가기 후 Step 2 숨김', page.locator('#stepResult').is_hidden(), True)
        page.go_forward()
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(80)
        c.eq('앞으로가기 → Step 2', txt(page, '#stepTag'), '2 / 2')
        c.eq('앞으로가기 결과 유지', txt(page, '#resultBig'), won(32000 / 3000 * 100))
        page.go_back()
        page.wait_for_function('document.getElementById("stepInput").hidden === false')
        page.wait_for_timeout(60)
        # UI ← 다시 입력 버튼도 Step 1로 (히스토리 항목 정리)
        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(60)
        page.click('#backBtn')
        page.wait_for_function('document.getElementById("stepInput").hidden === false')
        page.wait_for_timeout(60)
        c.eq('UI 다시 입력 → Step 1', txt(page, '#stepTag'), '1 / 2')
        c.eq('Step 1 표시', page.locator('#stepInput').is_visible(), True)
        c.eq('입력값 유지 150', page.locator('#daily').input_value(), '150')

        # 6) Step 2 도 상단 빈 공간 축소
        page.click('#confirmBtn')
        page.wait_for_function('document.getElementById("stepResult").hidden === false')
        page.wait_for_timeout(150)
        top2 = page.evaluate("""() => {
            const head = document.querySelector('.app-head').getBoundingClientRect();
            const v = document.getElementById('verdictBar').getBoundingClientRect();
            return { gap: Math.round(v.top - head.bottom) };
        }""")
        c.check('Step2 상단 빈 공간 축소 (헤더→결과 간격 ≤ 24px)', top2['gap'] <= 24, top2)
        page.screenshot(path=str(SHOT_DIR / 'farmersdog-mobile-step2-patched.png'))
        c.check('모바일 Step2 패치 스크린샷 저장', (SHOT_DIR / 'farmersdog-mobile-step2-patched.png').stat().st_size > 20000, '')
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # 모바일 390에서도 한 화면에 들어옴(접힘 기본 상태)
    h2 = open_page(browser, viewport={'width': 390, 'height': 844}, dsf=2)
    try:
        d = h2['page'].evaluate('[document.documentElement.scrollHeight, window.innerHeight, document.documentElement.scrollWidth]')
        c.check('모바일 390 기본 Step1 한 화면(세로 넘침 없음)', d[0] <= d[1], d)
        h2['ctx'].close()
    finally:
        pass


# ---------------------------------------------------------------------------
# ⑰~㉘ 급여량 계산 (품종 참고 범위 · AAHA 2021 RER/MER)
# ---------------------------------------------------------------------------
HEAD_KO = '하루 약 238–277kcal · 사료 약 59–69g'
UNSUPPORTED_KO = '이 상태는 자동 계산을 지원하지 않아요. 수의사와 상담하세요'


def open_feed(browser, pet='dog', stage='adult', **kw):
    h = open_page(browser, **kw)
    page = h['page']
    open_settings(page)
    if pet == 'cat':
        page.click('#petChips .chip[data-pet="cat"]')
    page.click('#feedPanel > summary')
    if stage:
        page.click(f'#feedStage button[data-value="{stage}"]')
    return h


def feed(page, weight=None, status=None, food=None, treats=None):
    if weight is not None:
        page.fill('#feedWeight', weight)
    if status is not None:
        page.click(f'#feedStatus button[data-value="{status}"]')
    if food is not None:
        page.fill('#feedFood', food)
    if treats is not None:
        page.fill('#feedTreats', treats)


def locked(c, page, label, reason_part=None):
    c.eq(f'{label}: 적용 비활성', page.locator('#feedApply').is_disabled(), True)
    c.eq(f'{label}: 이유 표시', page.locator('#feedReason').is_visible(), True)
    if reason_part:
        c.contains(f'{label}: 이유 문구', txt(page, '#feedReason'), reason_part)
    no_bad_numbers(c, page, label)


def done(c, h):
    c.eq('페이지 예외 0', h['page_errors'], [])
    c.eq('콘솔 오류 0', h['console_errors'], [])
    h['ctx'].close()


def estimate_js(page, **kw):
    base = {'pet': 'cat', 'status': 'neutered', 'age': None, 'weightKg': 4, 'targetKg': None,
            'food': 4000, 'foodUnit': 'kg', 'treats': None, 'restricted': False, 'lifeStage': 'adult'}
    base.update(kw)
    return page.evaluate('(i) => window.Nutrition.estimate(i)', base)


def n01(browser, c, shots):
    h = open_feed(browser, 'cat')
    page = h['page']
    try:
        c.check('RER(4kg) ≈ 198', abs(page.evaluate('window.Nutrition.rer(4)') - 197.99) < 0.01, '')
        feed(page, '4', 'neutered', '4000')
        c.eq('kcal·g 범위 병기', txt(page, '#feedBig'), HEAD_KO)
        c.contains('MER 238–277kcal', txt(page, '#feedBasis'), '238–277kcal')
        c.contains('RER·계수 근거', txt(page, '#feedBasis'), 'RER 198kcal × 1.2–1.4')
        c.contains('기준 체중 명시', txt(page, '#feedBasis'), '현재 체중 4.0kg 기준')
        c.contains('간식 미입력', txt(page, '#feedBasis'), '간식 0kcal로 계산')
        c.eq('면책 1줄', txt(page, '#feedPanel [data-feed="disclaimer"]'), '참고용 계산이에요. 급여량은 수의사·제조사 안내를 우선하세요.')
        c.eq('참고 범위 안내', txt(page, '#feedRangeNote'), '품종 참고 범위는 건강 체중이나 감량 목표가 아니에요.')
        page.click('#feedApply')
        c.eq('적용값 = 최솟값 59g', st(page)['daily'], 59)
        c.eq('입력칸 반영', page.input_value('#daily'), '59')
        c.eq('패널 접힘', page.evaluate("document.getElementById('feedPanel').open"), False)
        c.eq('배지', txt(page, '#autoBadge'), '자동 계산됨')
        c.eq('요약은 적용값', txt(page, '#feedSummary'), '자동 계산 59g')
    finally:
        done(c, h)


def n02(browser, c, shots):
    h = open_feed(browser, 'cat')
    page = h['page']
    try:
        page.select_option('#feedFoodUnit', '100g')
        feed(page, '4', 'neutered', '400')
        c.eq('400kcal/100g 도 59–69g', txt(page, '#feedBig'), HEAD_KO)
        c.contains('라벨에 단위 100g', txt(page, '#feedFoodLabel'), '사료 열량 (kcal/100g)')
    finally:
        done(c, h)


def n03(browser, c, shots):
    h = open_feed(browser, 'cat')
    page = h['page']
    try:
        feed(page, '4', 'neutered', '4000')
        for bad in ['0', '-3', '', '   ', 'abc', '.']:
            feed(page, bad)
            locked(c, page, f'체중 "{bad}"', '체중')
            c.eq(f'체중 "{bad}": 결과 없음', txt(page, '#feedBig'), '—')
        c.eq('급여량 그대로', st(page)['daily'], 150)
        for w in [None, float('nan'), -1, 0, float('inf')]:
            c.eq(f'계산 모듈 체중 {w} 거절', estimate_js(page, weightKg=w)['reason'], 'weight')
        page.click('.unit-system .seg-btn[data-system="imperial"]')
        feed(page, '8.81849')
        c.eq('lb 입력 = 4kg', txt(page, '#feedBig'), HEAD_KO)
        c.contains('lb 단위 표시', txt(page, '#feedBasis'), '8.8lb')
    finally:
        done(c, h)


def n04(browser, c, shots):
    h = open_feed(browser, 'cat')
    page = h['page']
    try:
        feed(page, '4', 'neutered', '0')
        locked(c, page, '열량 0', '사료 열량')
        c.eq('g 미표시(kcal 만)', txt(page, '#feedBig'), '하루 약 238–277kcal')
        c.contains('라벨에 단위 kg', txt(page, '#feedFoodLabel'), '사료 열량 (kcal/kg)')
        feed(page, food='-100')
        locked(c, page, '열량 음수', '사료 열량')
        feed(page, food='')
        locked(c, page, '열량 빈칸', '사료 열량')
        c.eq('빈칸: g 미표시', txt(page, '#feedBig'), '하루 약 238–277kcal')
        c.eq('기존 수동 급여량 유지', st(page)['daily'], 150)
    finally:
        done(c, h)


def n05(browser, c, shots):
    h = open_feed(browser)
    page = h['page']
    try:
        data = page.evaluate('window.Breeds')
        c.eq('강아지 18종', len(data['dog']), 18)
        c.eq('고양이 수치 13종', len([b for b in data['cat'] if b['male'] or b['all']]), 13)
        for b in data['cat']:
            if b['id'] in ('maine-coon', 'persian', 'russian-blue', 'korean-shorthair'):
                c.eq(f"{b['id']} 수치 없음", [b['male'], b['female'], b['all']], [None, None, None])
        c.eq('믹스·기타 4종', [b['id'] for b in data['others']], ['small', 'medium', 'large', 'unknown'])
        c.check('모든 품종 3개 언어 이름', all(b['name'].get(k) for b in data['dog'] + data['cat'] + data['others'] for k in ('ko', 'en', 'ja')), '')
        for bid in ['small', 'medium', 'large', 'unknown']:
            page.select_option('#feedBreed', bid)
            feed(page, '10', 'neutered', '3500')
            c.eq(f'{bid}: 비교 바 숨김', page.locator('#feedBar').is_hidden(), True)
            c.eq(f'{bid}: 판정 없음', page.evaluate("document.getElementById('feedCompareStatus').textContent"), '')
            c.eq(f'{bid}: 계산 정상', page.locator('#feedApply').is_enabled(), True)
        page.fill('#feedSearch', 'golden')
        ids = page.locator('#feedBreed option').evaluate_all('els => els.map(e => e.value)')
        c.eq('검색: 골든 + 믹스 4(선택 중인 항목 유지)', ids, ['golden-retriever', 'small', 'medium', 'large', 'unknown'])
        page.fill('#feedSearch', '말티')
        c.check('한글 검색', page.locator('#feedBreed option[value="maltese"]').count() == 1, '')
        page.fill('#feedSearch', 'zzzz')
        c.eq('결과 없음 안내', page.locator('#feedNoMatch').is_visible(), True)
        page.fill('#feedSearch', '')
        page.click('#petChips .chip[data-pet="cat"]')
        c.eq('종류 전환: 고양이 품종', page.locator('#feedBreed option[value="ragdoll"]').count(), 1)
        c.eq('종류 전환: 강아지 품종 없음', page.locator('#feedBreed option[value="pug"]').count(), 0)
    finally:
        done(c, h)


def n06(browser, c, shots):
    h = open_feed(browser)
    page = h['page']
    try:
        page.select_option('#feedBreed', 'golden-retriever')
        feed(page, '31', 'neutered', '3500')
        seen = {}
        for sex in ['male', 'female', 'unknown']:
            page.click(f'#feedSex button[data-value="{sex}"]')
            seen[sex] = (txt(page, '#feedCompareText'), txt(page, '#feedBig'))
        c.contains('수컷 29.5–34.0kg', seen['male'][0], '29.5–34.0kg')
        c.contains('암컷 24.9–29.5kg', seen['female'][0], '24.9–29.5kg')
        c.contains('모름 = 바깥 끝값', seen['unknown'][0], '암수 전체 참고 범위 24.9–34.0kg')
        c.eq('성별은 급여량에 영향 없음', len({v[1] for v in seen.values()}), 1)
        page.click('#feedSex button[data-value="female"]')
        c.contains('초과 차이 텍스트', txt(page, '#feedCompareText'), '품종 참고 범위 24.9–29.5kg · 지금 31.0kg (참고 범위보다 +1.5kg)')
        c.eq('범위 밖 표기', txt(page, '#feedCompareStatus'), '품종 참고 범위 밖')
        c.eq('비교 바 표시', page.locator('#feedBar').is_visible(), True)
        c.not_contains('단정 표현 없음', txt(page, '#feedCompare'), '관리 필요')
    finally:
        done(c, h)


def n07(browser, c, shots):
    h = open_feed(browser)
    page = h['page']
    try:
        r = page.evaluate("""() => {
            const N = window.Nutrition, find = (id) => window.Breeds.dog.find((b) => b.id === id);
            const g = N.reference(find('golden-retriever'), 'male');
            const under = { minKg: 1, maxKg: 3, full: true, upperExclusive: true };
            return [N.compare(g, g.minKg).status, N.compare(g, g.maxKg).status,
                    N.compare(g, g.minKg - 0.001).status, N.compare(g, g.maxKg + 0.001).status,
                    N.compare(under, 3).status, N.compare(under, 2.999).status,
                    N.compare(N.reference(find('maltese'), 'unknown'), 2)];
        }""")
        c.eq('경계 포함 · 미만 제외', r, ['within', 'within', 'below', 'above', 'above', 'within', None])
        for bid, text in [('maltese', '암수 전체 참고 범위 3.2kg 미만'), ('french-bulldog', '암수 전체 참고 범위 12.7kg 미만'), ('chihuahua', '암수 전체 참고 범위 2.7kg 이하')]:
            page.select_option('#feedBreed', bid)
            feed(page, '2')
            c.contains(f'{bid}: 상한 문구', txt(page, '#feedCompareText'), text)
            c.eq(f'{bid}: 부분 범위 바 숨김', page.locator('#feedBar').is_hidden(), True)
            c.eq(f'{bid}: 판정 없음', page.evaluate("document.getElementById('feedCompareStatus').textContent"), '')
    finally:
        done(c, h)


def n08(browser, c, shots):
    h = open_feed(browser)
    page = h['page']
    try:
        page.select_option('#feedBreed', 'great-dane')
        for w in ['0.1', '500', '999999999']:
            feed(page, w, 'neutered', '3500')
            no_bad_numbers(c, page, f'{w}kg')
            r = estimate_js(page, pet='dog', weightKg=float(w), food=3500)
            c.check(f'{w}kg 양수 유한', r['reason'] is None and all(math.isfinite(g) and g > 0 for g in r['grams']), r)
            for bad in ['비만', '과체중', '저체중 위험', '진단']:
                c.not_contains(f'{w}kg 진단 표현 "{bad}" 없음', txt(page, '#feedCompare'), bad)
            sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
            c.check(f'{w}kg 가로 넘침 없음', sw[0] <= sw[1], sw)
    finally:
        done(c, h)


def n09(browser, c, shots):
    h = open_feed(browser)
    page = h['page']
    try:
        feed(page, '5', 'growth', '3500')
        locked(c, page, '성장기 월령 미선택', '월령')
        for age, factor in [('under4', '3.0'), ('from4', '2.0')]:
            page.click(f'#feedAge button[data-value="{age}"]')
            c.eq(f'{age} 계수 {factor}', page.evaluate(f"window.Nutrition.factorRange('dog', 'growth', '{age}')[0]"), float(factor))
            c.eq(f'{age}: 수치 숨김', txt(page, '#feedBig'), '—')
            locked(c, page, f'성장기 {age} 잠금', UNSUPPORTED_KO)
        c.eq('고양이 성장 2.5', page.evaluate("window.Nutrition.factorRange('cat', 'growth')"), [2.5, 2.5])
        table = page.evaluate('window.Nutrition.FACTORS')
        c.eq('AAHA 개 계수', [table['dog'][k] for k in ['neutered', 'intact', 'inactive', 'loss']], [[1.4, 1.6], [1.6, 1.8], [1, 1.2], [1, 1]])
        c.eq('AAHA 고양이 계수', [table['cat'][k] for k in ['neutered', 'intact', 'inactive', 'loss']], [[1.2, 1.4], [1.4, 1.6], [1, 1], [0.8, 0.8]])
        feed(page, status='loss')
        locked(c, page, '감량 잠금', '감량은 수의사 확인 목표체중이 필요해요')
    finally:
        done(c, h)


def n10(browser, c, shots):
    h = open_feed(browser)
    page = h['page']
    try:
        feed(page, '5', 'neutered', '3500')
        c.eq('제한 전 적용 가능', page.locator('#feedApply').is_enabled(), True)
        page.check('#feedRestricted')
        locked(c, page, '임신·질환 등', UNSUPPORTED_KO)
        c.eq('제한 시 수치 숨김', [txt(page, '#feedBig'), page.evaluate("document.getElementById('feedBasis').textContent")], ['—', ''])
        page.uncheck('#feedRestricted')
        c.eq('해제 후 가능', page.locator('#feedApply').is_enabled(), True)
    finally:
        done(c, h)


def n11(browser, c, shots):
    h = open_feed(browser)
    page = h['page']
    try:
        page.select_option('#feedBreed', 'golden-retriever')
        feed(page, '40', 'loss', '3500')
        c.eq('목표 체중 자동 대입 없음', page.input_value('#feedTarget'), '')
        locked(c, page, '목표 미확인', '감량은 수의사 확인 목표체중이 필요해요')
        for bad in ['0', '-5', '40', '50']:
            page.fill('#feedTarget', bad)
            locked(c, page, f'목표 {bad}')
        page.fill('#feedTarget', '32')
        rer = 70 * 32 ** 0.75
        c.eq('개 감량 1.0 × RER(목표)', txt(page, '#feedBig'), f'하루 약 {round(rer):,}kcal · 사료 약 {round(rer / 3500 * 1000)}g')
        c.contains('목표 체중 기준 명시', txt(page, '#feedBasis'), '목표 체중 32.0kg 기준')
        c.eq('확인값 입력 후 적용 가능', page.locator('#feedApply').is_enabled(), True)
        r = estimate_js(page, status='loss', weightKg=6, targetKg=4.5)
        c.check('고양이 감량 0.8', abs(r['mer'][0] - 0.8 * 70 * 4.5 ** 0.75) < 1e-6, r['mer'])
    finally:
        done(c, h)


def n12(browser, c, shots):
    h = open_feed(browser, 'cat', viewport={'width': 390, 'height': 844}, dsf=2)
    page = h['page']
    try:
        feed(page, '4', 'neutered', '4000', '238')
        locked(c, page, '간식 ≥ MER', '간식이 하루 권장량을 넘어요. 간식량을 줄여 다시 입력하세요')
        feed(page, treats='-1')
        locked(c, page, '간식 음수', '간식')
        feed(page, treats='20')
        c.contains('간식 차감 표시', txt(page, '#feedBasis'), '간식 20kcal 제외')
        c.eq('간식 차감 g', txt(page, '#feedBig'), '하루 약 238–277kcal · 사료 약 54–64g')
        c.eq('버튼은 최솟값', txt(page, '#feedApply'), '이 값으로 적용 · 최솟값 54g')

        # 터치 타깃 · 가로 넘침 · 하단 바 겹침
        small = page.evaluate("""() => [...document.querySelectorAll('#feedPanel summary, #feedPanel button, #feedPanel select, #feedPanel input:not([type=checkbox]), #feedPanel .feed-check')]
            .filter((e) => e.offsetParent && e.getBoundingClientRect().height < 43.5).map((e) => e.id || e.textContent)""")
        c.eq('터치 타깃 44px', small, [])
        widths = page.evaluate("[document.getElementById('feedApply').offsetWidth, document.querySelector('#feedPanel .feed-body').clientWidth]")
        c.check('적용 버튼 풀폭', widths[0] >= widths[1] - 24, widths)
        sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('가로 넘침 없음', sw[0] <= sw[1], sw)
        c.eq('적용 버튼이 가려지지 않음', page.evaluate("""() => {
            const b = document.getElementById('feedApply'); b.scrollIntoView({ block: 'center' });
            const r = b.getBoundingClientRect();
            return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === b;
        }"""), True)
        shot(page, 'feed-mobile-open.png', shots, full_page=True)

        # Enter 키가 결과 화면으로 넘기지 않음
        page.press('#feedWeight', 'Enter')
        c.eq('Enter: 1/2 유지', page.locator('#stepResult').is_hidden(), True)

        # 적용 → 저장/복원 → 직접 수정 시 배지 해제
        page.click('#feedApply')
        c.eq('적용', st(page)['daily'], 54)
        page.reload()
        wait_ready(page)
        c.eq('새로고침: 배지 유지', page.locator('#autoBadge').is_visible(), True)
        c.eq('새로고침: 입력 복원', [page.input_value(s) for s in ['#feedWeight', '#feedFood', '#feedTreats']], ['4', '4000', '20'])
        page.fill('#daily', '70')
        c.eq('직접 수정: 배지 해제', page.locator('#autoBadge').is_hidden(), True)
        open_settings(page)
        c.eq('직접 입력 요약', txt(page, '#feedSummary'), '직접 입력 70g')
        page.fill('#daily', '54')
        c.eq('같은 값 재입력해도 배지 없음', page.locator('#autoBadge').is_hidden(), True)
        page.click('#feedPanel > summary')
        page.click('#feedApply')
        open_settings(page)
        page.click('#feedPanel > summary')
        page.check('#feedRestricted')
        c.eq('조건 변경: 배지 해제', page.locator('#autoBadge').is_hidden(), True)
        page.uncheck('#feedRestricted')

        # 3개 언어
        for lang, within, apply_text, breed in [('en', 'Within breed reference range', 'Use this amount · min. 54 g', 'Ragdoll'),
                                                ('ja', '参考範囲内', 'この値を使う · 最小 54g', 'ラグドール'),
                                                ('ko', '품종 참고 범위 내', '이 값으로 적용 · 최솟값 54g', '랙돌')]:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            page.select_option('#feedBreed', 'ragdoll')
            page.click('#feedSex button[data-value="female"]')
            feed(page, '5')
            feed(page, '4')
            feed(page, '5')
            c.eq(f'{lang}: 범위 내', txt(page, '#feedCompareStatus'), within)
            feed(page, '4')
            c.eq(f'{lang}: 적용 버튼', txt(page, '#feedApply'), apply_text)
            c.eq(f'{lang}: 품종명', page.locator('#feedBreed option:checked').inner_text(), breed)
            panel = txt(page, '#feedPanel')
            for bad in ['feed.', 'v4', 'json', '{', 'undefined', 'NaN', '권장 체중', '표준 범위', '관리 필요', 'Recommended Weight', 'Standard Range', 'Attention Needed', '推奨体重', '標準範囲', '要管理']:
                c.not_contains(f'{lang}: "{bad}" 없음', panel, bad)
    finally:
        done(c, h)

    # 이전 버전 공유 링크 · 이전 버전 저장값(새 필드 없음)
    old = 'lang=ko&u=metric&pet=dog&feed=210&keep=45&open=' + TODAY + '&an=A&ag=12000&ap=89000&au=kg&bn=B&bg=3000&bp=32000&bu=kg'
    h = open_page(browser, query=old)
    page = h['page']
    try:
        c.eq('v3 링크 급여량 복원', st(page)['daily'], 210)
        c.eq('v3 링크: 배지 없음', page.locator('#autoBadge').is_hidden(), True)
        show_result(page)
        c.check('v3 링크: 결과 계산', comp(page)['verdict']['kind'] in ('a', 'b'), comp(page)['verdict'])
        page.evaluate("localStorage.setItem('pfc.inputs', JSON.stringify({pet:'cat', daily:80}))")
        page.goto(BASE + '/?today=' + TODAY)
        wait_ready(page)
        c.eq('v3 저장값 복원', [st(page)['pet'], st(page)['daily']], ['cat', 80])
        page.evaluate("localStorage.setItem('pfc.inputs', JSON.stringify({feed:{profiles:{dog:{breed:'x',weight:'a',status:'y'}},applied:{pet:'z'}}}))")
        page.reload()
        wait_ready(page)
        open_settings(page)
        page.click('#feedPanel > summary')
        c.eq('손상된 저장값 무시', [page.input_value('#feedBreed'), page.input_value('#feedWeight')], ['unknown', ''])
        no_bad_numbers(c, page, '손상 저장값')
    finally:
        done(c, h)


# ---------------------------------------------------------------------------
# ㉙ 결과 카드 단위 표기 · 기한 초과 소진일
# ---------------------------------------------------------------------------
def t29_units_and_over(browser, c, shots):
    h = open_page(browser, viewport={'width': 390, 'height': 844}, dsf=2)
    page = h['page']

    def card_texts():
        show_result(page)
        open_folds(page)
        return [txt(page, s) for s in ['#aDays', '#aFinish', '#bDays']]

    try:
        a = card_texts()
        c.eq('A 80일 필요', a[0], '80일 필요')
        c.eq('A 기한 초과 안내', a[1], '기한 45일 안에 다 못 먹음')
        c.eq('B 는 그대로', a[2], '20일')
        c.contains('B 소진 날짜', txt(page, '#bFinish'), '소진')
        shot(page, 'units-over-ko.png', shots, full_page=True)
        sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('가로 넘침 없음', sw[0] <= sw[1], sw)

        # 경계: 기한과 같은 날 다 먹으면 초과 아님, 하루만 넘어도 초과
        ensure_step1(page)
        page.fill('#aValue', '6.75')
        a = card_texts()
        c.eq('45일 = 기한', a[0], '45일')
        c.contains('45일: 소진 날짜', a[1], '소진')
        ensure_step1(page)
        page.fill('#aValue', '6.9')
        c.eq('46일 > 기한', card_texts()[:2], ['46일 필요', '기한 45일 안에 다 못 먹음'])

        # 유통기한으로 기한이 줄면 그 일수를 쓴다
        ensure_step1(page)
        open_settings(page)
        page.fill('#expiryDate', (datetime.fromisoformat(TODAY) + timedelta(days=10)).strftime('%Y-%m-%d'))
        a = card_texts()
        c.eq('유통기한 10일', [a[1], a[2]], ['기한 10일 안에 다 못 먹음', '20일 필요'])

        for lang, days, over, line in [('en', '46 days needed', "Won't finish within 10 days", 'per 100g'),
                                       ('ja', '46日必要', '期限10日以内に食べきれない', '100gあたり'),
                                       ('ko', '46일 필요', '기한 10일 안에 다 못 먹음', '100g당')]:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            a = card_texts()
            c.eq(f'{lang}: 기한 초과', a[:2], [days, over])
            both = txt(page, '#aLine') + ' | ' + txt(page, '#bLine')
            c.check(f'{lang}: 두 줄 모두 단위', all(('100g' in x) for x in both.split(' | ')), both)
            no_bad_numbers(c, page, lang)

        page.click('.unit-system .seg-btn[data-system="imperial"]')
        show_result(page)
        both = [txt(page, '#aLine'), txt(page, '#bLine')]
        c.check('lb당 단위', all('lb당' in x and '100g' not in x for x in both), both)
        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ㉚~㉝ v4.1
# ---------------------------------------------------------------------------
def v41_growth(browser, c, shots):
    for pet, ages in [('dog', ['under4', 'from4']), ('cat', [None])]:
        h = open_feed(browser, pet)
        page = h['page']
        try:
            feed(page, '4', 'neutered', '4000')
            c.check(f'{pet}: 잠금 전 수치 있음', 'kcal' in txt(page, '#feedBig'), txt(page, '#feedBig'))
            page.click('#feedStatus button[data-value="growth"]')
            for age in ages:
                if age:
                    page.click(f'#feedAge button[data-value="{age}"]')
                label = f'{pet} {age or "성장기"}'
                c.eq(f'{label}: 큰 값', txt(page, '#feedBig'), '—')
                c.eq(f'{label}: 근거 빈칸', page.evaluate("document.getElementById('feedBasis').textContent"), '')
                locked(c, page, label, UNSUPPORTED_KO)
                panel = txt(page, '.feed-result')
                c.check(f'{label}: 결과 칸에 kcal·g 없음', 'kcal' not in panel and not re.search(r'\d\s*g', panel), panel)
                r = estimate_js(page, pet=pet, status='growth', age=age)
                c.eq(f'{label}: 계산 결과에도 수치 없음', [r['reason'], r['mer'], r['grams'], r['applyG']], ['growth', None, None, None])
            c.eq(f'{pet}: 급여량 유지', st(page)['daily'], 150)
        finally:
            done(c, h)


def v41_sw_update(browser, c, shots):
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix='pfc-sw-'))
    root = tmp / 'site'
    shutil.copytree(SITE_DIR, root, ignore=shutil.ignore_patterns('tests', '.git', 'docs'))
    new_sw = (root / 'sw.js').read_text(encoding='utf-8')
    new_app = (root / 'app.js').read_text(encoding='utf-8')
    # 이전 배포 흉내: v4 캐시 이름, 창을 다시 여는 처리 없음, controllerchange 를 듣지 않는 app.js
    old_sw = new_sw.replace(f"const CACHE_NAME = '{CACHE_NAME}';", "const CACHE_NAME = 'pet-food-calc-v4-breed';").replace('client.navigate(client.url)', 'Promise.resolve()')
    old_app = 'window.__OLD_BUILD = true;\nif (navigator.serviceWorker) navigator.serviceWorker.addEventListener = () => {};\n' + new_app
    (root / 'sw.js').write_text(old_sw, encoding='utf-8')
    (root / 'app.js').write_text(old_app, encoding='utf-8')
    server = Server(root)
    base = server.base
    ctx = browser.new_context(locale='ko-KR')
    page = ctx.new_page()
    errors, loads = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('framenavigated', lambda f: loads.append(f.url) if f == page.main_frame and '?' not in f.url.split('/')[-1] else None)
    docs = []
    page.on('request', lambda r: docs.append(r.url) if r.is_navigation_request() else None)
    keys = 'async () => (await caches.keys()).sort()'
    try:
        page.goto(base + '/', wait_until='load')
        wait_ready(page)
        page.evaluate('navigator.serviceWorker.ready.then(() => true)')
        page.wait_for_timeout(800)
        c.eq('첫 방문: 새로고침 없음', len(docs), 1)
        page.reload()
        wait_ready(page)
        c.eq('구 버전 실행 중', page.evaluate('window.__OLD_BUILD === true'), True)
        c.eq('구 캐시만 있음', page.evaluate(keys), ['pet-food-calc-v4-breed'])

        # 같은 origin(supanu-a.github.io)의 다른 앱 캐시 센티널: activate 가 지우면 안 된다
        page.evaluate("""async () => {
            const c = await caches.open('other-tool-sentinel-v1');
            await c.put(new Request(location.origin + '/other-app/sentinel.txt'), new Response('sentinel', { status: 200 }));
        }""")
        c.check('타 앱 센티널 캐시 생성', 'other-tool-sentinel-v1' in page.evaluate(keys), page.evaluate(keys))

        (root / 'sw.js').write_text(new_sw, encoding='utf-8')
        (root / 'app.js').write_text(new_app, encoding='utf-8')
        docs.clear()
        page.reload()  # 사용자의 새로고침은 이것 한 번
        page.wait_for_function('window.PetCalc && window.PetCalc.ready === true && window.__OLD_BUILD === undefined', timeout=15000)
        page.wait_for_timeout(1500)
        c.eq('새 버전이 바로 표시', page.evaluate('window.__OLD_BUILD === undefined'), True)
        c.eq('구 캐시 삭제 · 타 앱 센티널 보존', page.evaluate(keys), sorted(['other-tool-sentinel-v1', CACHE_NAME]))
        c.eq('타 앱 센티널 내용 보존', page.evaluate("async () => { const c = await caches.open('other-tool-sentinel-v1'); return (await c.keys()).length; }"), 1)
        c.eq('사용자 새로고침 1 + 자동 1', len(docs), 2)

        # 다음 갱신: 새 app.js 가 controllerchange 로 1회만 새로고침
        docs.clear()
        (root / 'sw.js').write_text(new_sw.replace(f"'{CACHE_NAME}';", "'pet-food-calc-next';"), encoding='utf-8')
        page.evaluate('navigator.serviceWorker.getRegistration().then((r) => r.update())')
        page.wait_for_timeout(3000)
        wait_ready(page)
        c.eq('갱신 시 1회 새로고침', len(docs), 1)
        docs.clear()
        (root / 'sw.js').write_text(new_sw.replace(f"'{CACHE_NAME}';", "'pet-food-calc-next2';"), encoding='utf-8')
        page.evaluate('navigator.serviceWorker.getRegistration().then((r) => r.update())')
        page.wait_for_timeout(3000)
        c.eq('같은 세션에서 반복 새로고침 없음', len(docs), 0)

        # 오프라인 문서 폴백: 문서별 캐시 → 앱 셸(/) → 미캐시 문서는 간결한 오프라인 안내(index.html 계산기 아님)
        # 온라인에서 서브 문서 하나(/faq/)를 다녀와 문서 캐시에 담는다
        page.goto(base + '/faq/', wait_until='load')
        page.wait_for_timeout(400)
        active_cache = page.evaluate("async () => (await caches.keys()).filter((k) => k.startsWith('pet-food-calc-'))[0]")
        c.check('활성 pet-food-calc 캐시 1개', bool(active_cache), active_cache)
        cached_paths = page.evaluate("async (n) => (await (await caches.open(n)).keys()).map((r) => new URL(r.url).pathname)", active_cache)
        c.check('온라인에서 연 문서를 개별 캐시 /faq/', any(p in ('/faq/', '/faq/index.html') for p in cached_paths), cached_paths)
        server.close()
        server = None
        page.reload(wait_until='load')  # /faq/ 오프라인 재방문 → 캐시된 같은 문서
        c.eq('오프라인 문서별 캐시: FAQ 문서 그대로', page.locator('h1').first.inner_text().strip(), '자주 묻는 질문')
        c.eq('오프라인 문서별 캐시: 계산기 아님', page.locator('#daily').count(), 0)
        page.goto(base + '/', wait_until='load')
        wait_ready(page)
        c.eq('오프라인에서도 열림 (앱 셸 /)', page.locator('#daily').count(), 1)
        resp = page.goto(base + '/privacy', wait_until='load')
        c.eq('미캐시 문서 오프라인 응답 503', resp.status if resp else None, 503)
        notice = body_text(page)
        c.contains('미캐시 문서: 간결한 오프라인 안내', notice, '오프라인 상태예요')
        c.eq('미캐시 문서: 계산기 미제공', page.locator('#daily').count(), 0)
        c.not_contains('미캐시 문서: 앱 셸 면책 문구 없음', notice, '비공식 독립 도구')
        c.eq('페이지 예외 0', errors, [])
    finally:
        ctx.close()
        if server:
            server.close()
        shutil.rmtree(tmp, ignore_errors=True)


def v41_sex_labels(browser, c, shots):
    h = open_feed(browser, viewport={'width': 390, 'height': 844})
    page = h['page']
    text = lambda: txt(page, '#feedCompareText')
    split_line = lambda: txt(page, '#feedSplit')
    split_hidden = lambda: page.locator('#feedSplit').is_hidden()
    try:
        feed(page, '24')
        for bid, ko, lb, both, both_lb in [
                ('poodle-standard', '수 27.2–31.8kg · 암 18.1–22.7kg', '수 60.0–70.0lb · 암 40.0–50.0lb', '18.1–31.8kg', '40.0–70.0lb'),
                ('cardigan-welsh-corgi', '수 13.6–17.2kg · 암 11.3–15.4kg', '수 30.0–38.0lb · 암 25.0–34.0lb', '11.3–17.2kg', '25.0–38.0lb')]:
            page.select_option('#feedBreed', bid)
            c.check(f'{bid}: 합산 범위 라벨', text().startswith(f'암수 전체 참고 범위 {both} · 지금 24.0kg'), text())
            c.eq(f'{bid}: 수·암 병기', split_line(), ko)
            c.check(f'{bid}: 병기는 아래 줄', page.evaluate("document.getElementById('feedSplit').getBoundingClientRect().top >= document.getElementById('feedCompareText').getBoundingClientRect().bottom - 1"), '')
            c.eq(f'{bid}: 비교 바 유지', page.locator('#feedBar').is_visible(), True)
            page.click('.unit-system .seg-btn[data-system="imperial"]')
            c.check(f'{bid}: 합산 lb 변환', text().startswith(f'암수 전체 참고 범위 {both_lb}'), text())
            c.eq(f'{bid}: 병기 lb 변환', split_line(), lb)
            page.click('.unit-system .seg-btn[data-system="metric"]')
            for sex in ['male', 'female']:
                page.click(f'#feedSex button[data-value="{sex}"]')
                c.check(f'{bid}: {sex} 는 성별 라벨', text().startswith('품종 참고 범위 '), text())
                c.eq(f'{bid}: {sex} 병기 숨김', split_hidden(), True)
            page.click('#feedSex button[data-value="unknown"]')
        sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('가로 넘침 없음', sw[0] <= sw[1], sw)
        page.select_option('#feedBreed', 'pug')
        c.check('다른 개 품종: 암수 전체', text().startswith('암수 전체 참고 범위 6.4–8.2kg'), text())
        c.eq('다른 개 품종: 병기 없음', split_hidden(), True)
        page.select_option('#feedBreed', 'poodle-standard')
        for lang, split, both in [('en', 'Male 27.2–31.8kg · Female 18.1–22.7kg', 'Reference range for both sexes '),
                                  ('ja', 'オス 27.2–31.8kg・メス 18.1–22.7kg', '雌雄共通の参考範囲 ')]:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            page.select_option('#feedBreed', 'poodle-standard')
            c.check(f'{lang}: 합산 라벨', text().startswith(both), text())
            c.eq(f'{lang}: 병기', split_line(), split)
            page.select_option('#feedBreed', 'golden-retriever')
            c.check(f'{lang}: 암수 전체', text().startswith(both), text())
        page.click('.lang-btn[data-lang="ko"]')
        page.wait_for_function('document.documentElement.lang === "ko"')
        page.click('#petChips .chip[data-pet="cat"]')
        for bid in ['abyssinian', 'ragdoll', 'devon-rex', 'tonkinese', 'ocicat', 'american-shorthair']:
            page.select_option('#feedBreed', bid)
            c.check(f'{bid}: 암수 전체', text().startswith('암수 전체 참고 범위 '), text())
        page.select_option('#feedBreed', 'siamese')
        c.check('구분 없는 품종은 기존 라벨', text().startswith('품종 참고 범위 '), text())
    finally:
        done(c, h)


def v41_min_apply(browser, c, shots):
    h = open_feed(browser, 'cat')
    page = h['page']
    try:
        for pet, breed, weight, expected in [('cat', 'abyssinian', '4', 59), ('dog', 'golden-retriever', '36', 360)]:
            open_settings(page)
            page.click(f'#petChips .chip[data-pet="{pet}"]')
            page.evaluate("document.getElementById('feedPanel').open = true")
            page.select_option('#feedBreed', breed)
            page.click('#feedSex button[data-value="male"]')
            page.click('#feedStage button[data-value="adult"]')
            feed(page, weight, 'neutered', '4000')
            c.eq(f'{breed}: 버튼', txt(page, '#feedApply'), f'이 값으로 적용 · 최솟값 {expected}g')
            page.click('#feedApply')
            c.eq(f'{breed}: 적용값', st(page)['daily'], expected)
            c.eq(f'{breed}: 요약', txt(page, '#feedSummary'), f'자동 계산 {expected}g')
        # 이전 방식(중간값)으로 저장된 값은 급여량은 두고 배지만 뗀다
        page.evaluate("() => { const d = JSON.parse(localStorage.getItem('pfc.inputs')); d.daily = 386; d.feed.applied = { pet: 'dog', grams: 386 }; localStorage.setItem('pfc.inputs', JSON.stringify(d)); }")
        page.goto(BASE + '/?today=' + TODAY)
        wait_ready(page)
        c.eq('이전 저장 급여량 유지', st(page)['daily'], 386)
        c.eq('이전 중간값은 자동 계산 표시 안 함', page.locator('#autoBadge').is_hidden(), True)
    finally:
        done(c, h)


# ---------------------------------------------------------------------------
# ㉞~㊳ v5
# ---------------------------------------------------------------------------
STAGE_VALUES = ['growth', 'adult', 'senior', 'unknown']
HEALTH_VALUES = ['none', 'kidney', 'cardiac', 'diabetes', 'urinary', 'digestive', 'allergy', 'joint', 'weight', 'multiple', 'unknown']
HEALTH_LOCK_KO = '건강 상태가 있을 땐 급여량을 자동으로 계산하지 않아요. 아래 체크리스트로 수의사와 상담해 주세요.'


def pick(page, group, value):
    page.click(f'#{group} button[data-value="{value}"]')


def pressed(page, group):
    return page.evaluate("(id) => [...document.querySelectorAll('#' + id + ' button[aria-pressed=true]')].map((b) => b.dataset.value)", group)


def v5_chips(browser, c, shots):
    h = open_feed(browser, stage=None, viewport={'width': 390, 'height': 844})
    page = h['page']
    try:
        c.eq('생애주기 칩', page.evaluate("[...document.querySelectorAll('#feedStage button')].map((b) => b.dataset.value)"), STAGE_VALUES)
        c.eq('건강 상태 칩', page.evaluate("[...document.querySelectorAll('#feedHealth button')].map((b) => b.dataset.value)"), HEALTH_VALUES)
        c.eq('생애주기 기본', pressed(page, 'feedStage'), ['unknown'])
        c.eq('건강 상태 기본', pressed(page, 'feedHealth'), ['none'])
        for v in STAGE_VALUES:
            pick(page, 'feedStage', v)
            c.eq(f'생애주기 {v} 단일 선택', pressed(page, 'feedStage'), [v])
        for v in HEALTH_VALUES:
            pick(page, 'feedHealth', v)
            c.eq(f'건강 {v} 단일 선택', pressed(page, 'feedHealth'), [v])
            c.eq(f'{v}: 복수 안내', page.locator('#careMultiple').is_visible(), v == 'multiple')
        pick(page, 'feedHealth', 'multiple')
        c.eq('복수 안내 문구', txt(page, '#careMultiple'), '여러 상태가 겹치면 수의사 상담을 우선하세요.')
        pick(page, 'feedStage', 'senior')
        page.click('#petChips .chip[data-pet="cat"]')
        c.eq('고양이는 따로: 생애주기', pressed(page, 'feedStage'), ['unknown'])
        c.eq('고양이 라벨', [txt(page, '#feedStage button[data-value="growth"]'), txt(page, '#feedStage button[data-value="adult"]')], ['성장기 (키튼)', '성묘'])
        page.click('#petChips .chip[data-pet="dog"]')
        c.eq('강아지 라벨', [txt(page, '#feedStage button[data-value="growth"]'), txt(page, '#feedStage button[data-value="adult"]')], ['성장기 (퍼피)', '성견'])
        saved = page.evaluate("JSON.parse(localStorage.getItem('pfc.inputs')).feed.profiles.dog")
        c.eq('pfc.inputs 저장', [saved['lifeStage'], saved['health']], ['senior', 'multiple'])
        page.goto(BASE + '/?today=' + TODAY)
        wait_ready(page)
        c.eq('복원', [pressed(page, 'feedStage'), pressed(page, 'feedHealth')], [['senior'], ['multiple']])
        page.evaluate("() => { const d = JSON.parse(localStorage.getItem('pfc.inputs')); d.feed.profiles.dog.lifeStage = 'x'; d.feed.profiles.dog.health = 7; localStorage.setItem('pfc.inputs', JSON.stringify(d)); }")
        page.goto(BASE + '/?today=' + TODAY)
        wait_ready(page)
        c.eq('잘못된 저장값은 기본값', [pressed(page, 'feedStage'), pressed(page, 'feedHealth')], [['unknown'], ['none']])
    finally:
        done(c, h)


def v5_lock(browser, c, shots):
    h = open_feed(browser, 'cat')
    page = h['page']
    try:
        feed(page, '4', 'neutered', '4000')
        for stage in ['adult', 'senior']:
            pick(page, 'feedStage', stage)
            c.eq(f'{stage}: 계산 허용', [txt(page, '#feedBig'), page.locator('#feedApply').is_enabled()], [HEAD_KO, True])
        for health in HEALTH_VALUES[1:]:
            pick(page, 'feedHealth', 'none')
            page.click('#feedApply')
            page.evaluate("document.getElementById('feedPanel').open = true")
            c.eq(f'{health}: 잠금 전 배지', page.locator('#autoBadge').is_visible(), True)
            pick(page, 'feedHealth', health)
            c.eq(f'{health}: 배지 해제', page.locator('#autoBadge').is_hidden(), True)
            c.eq(f'{health}: 값 숨김', [txt(page, '#feedBig'), page.evaluate("document.getElementById('feedBasis').textContent")], ['—', ''])
            c.eq(f'{health}: 문구', txt(page, '#feedReason'), HEALTH_LOCK_KO)
            locked(c, page, health)
        c.eq('잠금 문구는 결과 카드 맨 위', page.evaluate("document.querySelector('.feed-result').firstElementChild.id"), 'feedReason')
        pick(page, 'feedHealth', 'none')
        c.eq('해제 후 복귀', [txt(page, '#feedBig'), page.locator('#feedApply').is_enabled()], [HEAD_KO, True])
        pick(page, 'feedStage', 'growth')
        c.eq('성장기 생애주기: 값 숨김', txt(page, '#feedBig'), '—')
        locked(c, page, '성장기 생애주기', UNSUPPORTED_KO)
        pick(page, 'feedStage', 'adult')
        c.eq('성견/성묘로 해제', page.locator('#feedApply').is_enabled(), True)
        page.check('#feedRestricted')
        locked(c, page, '기존 제한 잠금')
        page.uncheck('#feedRestricted')
        pick(page, 'feedStatus', 'loss')
        locked(c, page, '감량 목표 미입력')
        for kw, reason in [({'health': 'kidney'}, 'health'), ({'lifeStage': 'growth'}, 'growth'), ({'health': 'unknown', 'weightKg': None}, 'health'),
                           ({'lifeStage': 'growth', 'status': None}, 'growth')]:
            r = estimate_js(page, **kw)
            c.eq(f'판정 {kw}', [r['reason'], r['mer'], r['grams'], r['applyG']], [reason, None, None, None])
        for stage in ['adult', 'senior']:
            c.eq(f'판정 {stage} 허용', estimate_js(page, lifeStage=stage, health='none')['reason'], None)
    finally:
        done(c, h)


def v5_guide(browser, c, shots):
    h = open_feed(browser, viewport={'width': 390, 'height': 844})
    page = h['page']
    boxes = lambda: page.evaluate("[...document.querySelectorAll('#careBody input[type=checkbox]')].map((b) => b.checked)")
    try:
        c.eq('제목', txt(page, '.care-title'), '나이·건강에 맞는 사료, 이렇게 골라보세요')
        c.eq('접힌 상태', page.evaluate("document.getElementById('careGuide').open"), False)
        c.eq('면책 상시 노출', page.locator('.care-note').first.is_visible(), True)
        c.eq('면책 문구', txt(page, '.care-note'), '참고용 정보예요. 수의사 상담이 우선이에요.')
        c.eq('결과 카드 아래', page.evaluate("!!(document.querySelector('.feed-result').compareDocumentPosition(document.getElementById('careBox')) & 4)"), True)
        for v in HEALTH_VALUES:
            pick(page, 'feedHealth', v)
            c.eq(f'{v}: 단계 고지', page.locator('#careStageNote').is_visible(), v != 'none')
            c.eq(f'{v}: 응급 경고', page.locator('#careUrgent').is_visible(), v in ('urinary', 'multiple', 'unknown'))
        pick(page, 'feedHealth', 'urinary')
        c.eq('응급 문구', txt(page, '#careUrgent'), '배뇨하려다 거의/전혀 못 하면 즉시 동물병원에 가세요.')
        pick(page, 'feedHealth', 'kidney')
        page.click('#careGuide > summary')
        c.eq('4개 구역 순서', page.evaluate("[...document.querySelectorAll('#careBody h4')].map((n) => n.textContent)"),
             ['확인할 영양 성분', '임의 변경 주의', '수의사 질문 포인트', '사료 선택 체크리스트'])
        c.contains('신장 소재', txt(page, '#careBody'), '인·단백질·열량·칼륨')
        c.contains('행동형 체크 항목', txt(page, '#careBody'), '라벨에서 인 함량과 급여 기준을 확인했나요?')
        c.contains('AAFCO 안내', txt(page, '#careBody'), '미국 사료 라벨 모델 기준')
        c.eq('제휴 문구 미노출', [w for w in ['조건에 맞는 제품 검색', '수수료'] if w in body_text(page)], [])
        before = page.evaluate('JSON.stringify(localStorage)')
        page.locator('#careBody input[type=checkbox]').first.check()
        c.eq('체크됨', boxes()[0], True)
        c.eq('체크 상태 저장 안 함', page.evaluate('JSON.stringify(localStorage)'), before)
        page.fill('#feedWeight', '5')
        c.eq('다른 입력에는 체크 유지', boxes()[0], True)
        sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('가로 넘침 없음', sw[0] <= sw[1], sw)
        sizes = page.evaluate("[...document.querySelectorAll('#feedStage button, #feedHealth button, #careGuide > summary, .care-checklist label')].map((n) => n.getBoundingClientRect().height)")
        c.check('터치 44px', min(sizes) >= 44, min(sizes))
        page.locator('#careBox').scroll_into_view_if_needed()
        shot(page, 'v5-care-390.png', shots)
        page.goto(BASE + '/?today=' + TODAY)
        wait_ready(page)
        c.eq('새로고침하면 체크 해제', any(boxes()), False)
        page.evaluate("document.getElementById('moreSettings').open = true; document.getElementById('feedPanel').open = true")
        pick(page, 'feedHealth', 'diabetes')
        c.contains('당뇨(개)', page.evaluate("document.getElementById('careBody').textContent"), '섬유')
        page.click('#petChips .chip[data-pet="cat"]')
        pick(page, 'feedHealth', 'diabetes')
        c.contains('당뇨(고양이)', page.evaluate("document.getElementById('careBody').textContent"), '탄수화물')
        pick(page, 'feedHealth', 'none')
        for stage, word in [('growth', '새끼 고양이 성장용'), ('adult', '근육(MCS)'), ('senior', '별도의 시니어 영양 기준이 없다')]:
            pick(page, 'feedStage', stage)
            c.contains(f'{stage} 체크', page.evaluate("document.getElementById('careBody').textContent"), word)
    finally:
        done(c, h)


def v5_i18n(browser, c, shots):
    def flat(node, prefix=''):
        if not isinstance(node, dict):
            return {prefix: node}
        out = {}
        for k, v in node.items():
            out.update(flat(v, f'{prefix}.{k}' if prefix else k))
        return out
    langs = {l: flat(json.loads((SITE_DIR / 'i18n' / f'{l}.json').read_text(encoding='utf-8'))) for l in ['ko', 'en', 'ja']}
    for l in ['en', 'ja']:
        c.eq(f'{l}: 키 누락·초과 0', sorted(set(langs['ko']) ^ set(langs[l])), [])
    c.eq('빈 문구 0', [f'{l}:{k}' for l, d in langs.items() for k, v in d.items() if k.startswith('care.') and not str(v).strip()], [])
    guides = (SITE_DIR / 'health-guides.js').read_text(encoding='utf-8')
    used = set(re.findall(r"'(item\.[A-Za-z]+\.[a-z]+\d+)'", guides))
    c.eq('가이드 키 모두 정의', sorted(used - {k[5:] for k in langs['ko'] if k.startswith('care.')}), [])
    banned = ['피할 ' + '성분', 'ingredients to ' + 'avoid', '避ける' + '成分', '避けるべき' + '成分']
    files = [p for p in SITE_DIR.rglob('*') if p.suffix in ('.js', '.json', '.html', '.css', '.md', '.py') and 'node_modules' not in p.parts and p.name != 'last-run.json']
    c.eq('금지 표현 0건', [f'{p.name}:{w}' for p in files for w in banned if w.lower() in p.read_text(encoding='utf-8', errors='ignore').lower()], [])
    h = open_feed(browser)
    page = h['page']
    try:
        for lang in ['ko', 'en', 'ja']:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            bad = []
            for pet in ['dog', 'cat']:
                page.click(f'#petChips .chip[data-pet="{pet}"]')
                page.evaluate("document.getElementById('feedPanel').open = true")
                for health in HEALTH_VALUES:
                    pick(page, 'feedHealth', health)
                    for stage in STAGE_VALUES:
                        pick(page, 'feedStage', stage)
                        text = page.evaluate("document.getElementById('feedPanel').textContent")
                        found = re.findall(r'(?:care|feed|item)\.[A-Za-z]+[A-Za-z0-9.]*', text)
                        bad += [f'{pet}/{health}/{stage}: {k}' for k in found]
            c.eq(f'{lang}: 원시 키 노출 0', bad[:5], [])
            pick(page, 'feedHealth', 'kidney')
            c.eq(f'{lang}: 잠금 문구', txt(page, '#feedReason'), langs[lang]['feed.reason.health'])
            c.eq(f'{lang}: 제목', txt(page, '.care-title'), langs[lang]['care.title'])
    finally:
        done(c, h)


def v5_sw_update(browser, c, shots):
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix='pfc-sw5-'))
    root = tmp / 'site'
    shutil.copytree(SITE_DIR, root, ignore=shutil.ignore_patterns('tests', '.git', 'docs'))
    new_sw = (root / 'sw.js').read_text(encoding='utf-8')
    new_app = (root / 'app.js').read_text(encoding='utf-8')
    # v4.2 배포 흉내: 캐시 v4-2, 새 파일 2개는 사전 캐시에 없음
    old_sw = new_sw.replace(f"'{CACHE_NAME}';", "'pet-food-calc-v4-2';").replace("  './health-guides.js',\n  './care-ui.js',\n", '')
    (root / 'sw.js').write_text(old_sw, encoding='utf-8')
    (root / 'app.js').write_text('window.__OLD_BUILD = true;\n' + new_app, encoding='utf-8')
    server = Server(root)
    ctx = browser.new_context(locale='ko-KR')
    page = ctx.new_page()
    errors, docs = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', lambda r: docs.append(r.url) if r.is_navigation_request() else None)
    keys = 'async () => (await caches.keys()).sort()'
    try:
        page.goto(server.base + '/', wait_until='load')
        wait_ready(page)
        page.evaluate('navigator.serviceWorker.ready.then(() => true)')
        page.wait_for_timeout(800)
        page.reload()
        wait_ready(page)
        c.eq('v4-2 캐시 상태', page.evaluate(keys), ['pet-food-calc-v4-2'])
        (root / 'sw.js').write_text(new_sw, encoding='utf-8')
        (root / 'app.js').write_text(new_app, encoding='utf-8')
        docs.clear()
        page.reload()
        page.wait_for_function('window.PetCalc && window.PetCalc.ready === true && window.__OLD_BUILD === undefined', timeout=15000)
        page.wait_for_timeout(1500)
        c.eq('v5 캐시만 남음', page.evaluate(keys), [CACHE_NAME])
        c.eq('새로고침 1 + 자동 1', len(docs), 2)
        cached = page.evaluate("async (n) => (await (await caches.open(n)).keys()).map((r) => r.url.split('/').pop())", CACHE_NAME)
        c.eq('새 파일 사전 캐시', [f for f in ['health-guides.js', 'care-ui.js'] if f not in cached], [])
        server.close()
        server = None
        page.reload()
        wait_ready(page)
        c.eq('오프라인에서 가이드 동작', page.evaluate("document.querySelectorAll('#careBody h4').length"), 4)
        c.eq('페이지 예외 0', errors, [])
    finally:
        ctx.close()
        if server:
            server.close()
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# ㊴~㊷ v5.1
# ---------------------------------------------------------------------------
def v51_unknown_lock(browser, c, shots):
    h = open_feed(browser, 'cat', stage=None)
    page = h['page']
    try:
        feed(page, '4', 'neutered', '4000')
        c.eq('미선택: 값 숨김', txt(page, '#feedBig'), '—')
        c.eq('미선택: 문구', txt(page, '#feedReason'), '생애주기(성장기/성체/시니어)를 먼저 선택해 주세요.')
        locked(c, page, '미선택')
        page.fill('#daily', '77')
        c.eq('수동 입력 정상', st(page)['daily'], 77)
        c.eq('수동값에는 배너 없음', page.locator('#staleNote').is_hidden(), True)
        for stage in ['adult', 'senior']:
            pick(page, 'feedStage', stage)
            c.eq(f'{stage}: 허용', [txt(page, '#feedBig'), page.locator('#feedApply').is_enabled()], [HEAD_KO, True])
        for kw, reason in [({'lifeStage': 'unknown'}, 'lifeStageUnknown'), ({'lifeStage': 'unknown', 'health': 'kidney'}, 'health'),
                           ({'lifeStage': 'unknown', 'restricted': True}, 'restricted'), ({'lifeStage': 'unknown', 'status': 'growth'}, 'growth'),
                           ({'lifeStage': None}, None)]:
            if reason is None:
                got = page.evaluate("window.Nutrition.estimate({ pet: 'cat', status: 'neutered', weightKg: 4, food: 4000, foodUnit: 'kg' }).reason")
                c.eq('생애주기 생략도 잠금', got, 'lifeStageUnknown')
                continue
            r = estimate_js(page, **kw)
            c.eq(f'판정 {kw}', [r['reason'], r['mer'], r['grams'], r['applyG']], [reason, None, None, None])
    finally:
        done(c, h)


def v51_stale(browser, c, shots):
    h = open_feed(browser, 'cat', viewport={'width': 390, 'height': 844})
    page = h['page']
    note = lambda: page.locator('#staleNote').is_visible()
    badge = lambda: page.locator('#autoBadge').is_visible()
    reopen = lambda: page.evaluate("document.getElementById('moreSettings').open = true; document.getElementById('feedPanel').open = true")

    def apply():
        reopen()
        pick(page, 'feedHealth', 'none')
        pick(page, 'feedStage', 'adult')
        page.uncheck('#feedRestricted')
        feed(page, '4', 'neutered', '4000')
        page.click('#feedApply')
        reopen()

    ko = '이전 자동 계산값은 현재 상태에 적용되지 않아요. 수의사 확인값으로 직접 입력해 주세요.'
    try:
        for label, act in [('health', lambda: pick(page, 'feedHealth', 'kidney')), ('growth 생애주기', lambda: pick(page, 'feedStage', 'growth')),
                           ('growth 상태', lambda: pick(page, 'feedStatus', 'growth')), ('restricted', lambda: page.check('#feedRestricted')),
                           ('미선택', lambda: pick(page, 'feedStage', 'unknown'))]:
            apply()
            c.eq(f'{label}: 적용 직후', [badge(), note()], [True, False])
            act()
            c.eq(f'{label}: 배너·배지', [note(), badge()], [True, False])
            c.eq(f'{label}: 문구', txt(page, '#staleText'), ko)
            c.eq(f'{label}: 값은 그대로', [st(page)['daily'], page.input_value('#daily')], [59, '59'])
        pick(page, 'feedStage', 'adult')
        c.eq('잠금 해제하면 배너 사라짐', note(), False)
        pick(page, 'feedStage', 'unknown')
        c.eq('다시 잠기면 다시 표시', note(), True)
        sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('가로 넘침 없음', sw[0] <= sw[1], sw)
        size = page.locator('#staleClose').bounding_box()
        c.check('닫기 44px', size['width'] >= 44 and size['height'] >= 44, size)
        page.locator('#staleNote').scroll_into_view_if_needed()
        shot(page, 'v51-stale-390.png', shots)
        for lang in ['en', 'ja', 'ko']:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            want = json.loads((SITE_DIR / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))['feed']['stale']
            c.eq(f'{lang}: 배너 번역', [txt(page, '#staleText'), badge(), st(page)['daily']], [want, False, 59])
        page.reload()
        wait_ready(page)
        c.eq('새로고침 뒤 유지', [note(), badge(), st(page)['daily']], [True, False, 59])
        page.click('#staleClose')
        c.eq('닫기', [note(), st(page)['daily']], [False, 59])
        page.reload()
        wait_ready(page)
        c.eq('닫은 뒤 새로고침', note(), False)

        # 저장된 applied 를 잠금 상태로 복원 (v5 사용자: 생애주기 없음)
        apply()
        page.evaluate("() => { const d = JSON.parse(localStorage.getItem('pfc.inputs')); delete d.feed.profiles.cat.lifeStage; delete d.feed.stale; localStorage.setItem('pfc.inputs', JSON.stringify(d)); }")
        page.goto(BASE + '/?today=' + TODAY)
        wait_ready(page)
        c.eq('복원: 배너·배지·값', [note(), badge(), st(page)['daily']], [True, False, 59])

        # 펫 전환: 잠긴 쪽에서는 배너, 값은 그대로
        apply()
        page.click('#petChips .chip[data-pet="dog"]')
        c.eq('개(잠금)로 전환', [note(), badge(), st(page)['daily']], [True, False, 59])

        # 직접 입력·프리셋 값에는 배너 없음
        page.click('#petChips .chip[data-pet="cat"]')
        for label, act, value in [('직접 입력', lambda: page.fill('#daily', '90'), 90),
                                  ('같은 숫자 직접 입력', lambda: (page.fill('#daily', ''), page.fill('#daily', '59')), 59)]:
            apply()
            act()
            reopen()
            pick(page, 'feedHealth', 'kidney')
            c.eq(f'{label}: 배너 없음·값 보존', [note(), st(page)['daily']], [False, value])
        apply()
        page.click('#dailyPresets button >> nth=0')
        preset = st(page)['daily']
        reopen()
        pick(page, 'feedHealth', 'kidney')
        c.eq('프리셋: 배너 없음·값 보존', [note(), st(page)['daily']], [False, preset])
    finally:
        done(c, h)


def v51_urgent(browser, c, shots):
    h = open_feed(browser)
    page = h['page']
    try:
        for lang in ['ko', 'en', 'ja']:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            want = json.loads((SITE_DIR / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))['care']['urgent']
            for pet in ['dog', 'cat']:
                page.click(f'#petChips .chip[data-pet="{pet}"]')
                page.evaluate("document.getElementById('feedPanel').open = true")
                for v in HEALTH_VALUES:
                    pick(page, 'feedHealth', v)
                    shown = v in ('urinary', 'multiple', 'unknown')
                    c.eq(f'{lang}/{pet}/{v}', txt(page, '#careUrgent') if page.locator('#careUrgent').is_visible() else None, want if shown else None)
    finally:
        done(c, h)


def v51_notes(browser, c, shots):
    h = open_feed(browser, viewport={'width': 390, 'height': 844})
    page = h['page']
    try:
        for lang in ['ko', 'en', 'ja']:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            data = json.loads((SITE_DIR / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))['care']
            c.eq(f'{lang}: 생애주기 안내', txt(page, '#careStageHint'), data['stageHint'])
            c.eq(f'{lang}: DM 안내', page.evaluate("document.querySelector('.care-dm').textContent"), data['dmNote'])
            sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
            c.check(f'{lang}: 가로 넘침 없음', sw[0] <= sw[1], sw)
        c.eq('IRIS 링크', page.evaluate('window.HealthGuides.SOURCES.iris.url'), 'https://www.iris-kidney.com/iris-guidelines-1')
    finally:
        done(c, h)


# ---------------------------------------------------------------------------
# ㊸ v5.2 대표 주소 · 허브 링크
# ---------------------------------------------------------------------------
CANONICAL = 'https://pet-food-calc-18c.pages.dev/'
# 2026-12-24 SEO Phase 1 서브페이지 7장 + Google Search Console 소유권 인증 파일
SEO_SUBPAGES = ['dog', 'cat', 'per-gram', 'opened', 'breeds', 'storage', 'faq']
GSC_FILE = 'google958add09e59c6094.html'
GSC_BODY = 'google-site-verification: google958add09e59c6094.html'


def v52_canonical_hub(browser, c, shots):
    h = open_page(browser, viewport={'width': 390, 'height': 844})
    page = h['page']
    hub = '.legal-links a.link-btn[data-i18n="footer.hub"]'
    try:
        attr = lambda sel, name: page.evaluate('([s, n]) => [...document.querySelectorAll(s)].map((e) => e.getAttribute(n))', [sel, name])
        c.eq('canonical 1개', attr('link[rel=canonical]', 'href'), [CANONICAL])
        c.eq('og:url 1개', attr('meta[property="og:url"]', 'content'), [CANONICAL])
        c.eq('hreflang 없음', attr('link[hreflang]', 'href'), [])
        robots = page.request.get(BASE + '/robots.txt')
        c.eq('robots.txt 200', robots.status, 200)
        c.eq('robots.txt 내용', robots.text().split('\n')[:3], ['User-agent: *', 'Allow: /', f'Sitemap: {CANONICAL}sitemap.xml'])
        sitemap = page.request.get(BASE + '/sitemap.xml')
        c.eq('sitemap.xml 200', sitemap.status, 200)
        import xml.etree.ElementTree as ET
        ns = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
        tree = ET.fromstring(sitemap.body())
        c.eq('sitemap URL', [(u.findtext(ns + 'loc'), u.findtext(ns + 'lastmod')) for u in tree.findall(ns + 'url')],
             [(CANONICAL, '2026-12-28')] + [(CANONICAL + s + '/', '2026-12-28') for s in SEO_SUBPAGES] + [(CANONICAL + 'privacy', '2026-12-28')])
        c.eq('og:image', attr('meta[property="og:image"]', 'content'), [CANONICAL + 'og-image.png'])
        red = (SITE_DIR / '_redirects').read_text(encoding='utf-8')
        c.contains('_redirects: GSC 인증 파일 200 프록시', red, f'/{GSC_FILE} /google958add09e59c6094.txt 200')
        g = page.request.get(BASE + '/' + GSC_FILE)
        c.eq('GSC 인증 파일 200', g.status, 200)
        c.eq('GSC 인증 파일 본문', g.text(), GSC_BODY)
        for s in SEO_SUBPAGES:
            r = page.request.get(BASE + f'/{s}/')
            sub = r.text() if r.status == 200 else ''
            c.eq(f'/{s}/ 200', r.status, 200)
            c.check(f'/{s}/ noindex 없음', 'noindex' not in sub, 'noindex')
            c.eq(f'/{s}/ robots 메타 없음', re.findall(r'<meta name="robots"', sub), [])
            c.eq(f'/{s}/ canonical', re.findall(r'<link rel="canonical" href="([^"]+)"', sub), [CANONICAL + s + '/'])
        c.eq('허브 href·target·rel', [attr(hub, 'href'), attr(hub, 'target'), attr(hub, 'rel')],
             [['https://tools-123.pages.dev'], ['_blank'], ['noopener noreferrer']])
        for lang, label in [('ko', '다른 계산기 보기'), ('en', 'More tools'), ('ja', '他の計算ツール')]:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            c.eq(f'{lang}: 라벨', txt(page, hub), label)
            page.locator(hub).scroll_into_view_if_needed()
            box = page.locator(hub).bounding_box()
            c.check(f'{lang}: 390 에서 보임·44px', page.locator(hub).is_visible() and box['height'] >= 44 and box['x'] >= 0 and box['x'] + box['width'] <= 390, box)
        page.click('.lang-btn[data-lang="ko"]')
        page.wait_for_function('document.documentElement.lang === "ko"')
        # 외부로 나가지 않고 클릭 동작만 확인: 새 창 대상이며 법적 모달은 열리지 않는다
        h['ctx'].route('https://tools-123.pages.dev/**', lambda route: route.fulfill(status=200, content_type='text/html', body='<p>hub</p>'))
        with h['ctx'].expect_page() as popup:
            page.click(hub)
        c.eq('새 창 주소', popup.value.url, 'https://tools-123.pages.dev/')
        popup.value.close()
        c.eq('법적 모달 안 열림', page.locator('#legalModal').is_hidden(), True)
        page.click('.legal-links .link-btn[data-legal="privacy"]')
        c.eq('법적 모달 동작 유지', page.locator('#legalModal').is_visible(), True)
        page.click('#legalClose')
        page.locator('.site-footer').scroll_into_view_if_needed()
        shot(page, 'v52-footer-390.png', shots)
    finally:
        done(c, h)


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# ㊹~㊻ 2026-12-24 점검 보강: 건강 전환 · 복수 질환 잠금 · 390px 입력
# (순수 로직 조합 전수 검사는 tests/health-logic-test.js 가 맡는다)
# ---------------------------------------------------------------------------
def _care_text(key, lang='ko'):
    node = json.loads((SITE_DIR / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))['care']
    for k in key.split('.'):
        node = node[k]
    return node


def _reopen(page):
    page.evaluate("document.getElementById('moreSettings').open = true; document.getElementById('feedPanel').open = true")


def _text(page, sel):
    return page.evaluate('(s) => (document.querySelector(s) || {}).textContent || ""', sel).strip()


def v53_health_switch(browser, c, shots):
    h = open_feed(browser, viewport={'width': 390, 'height': 844})
    page = h['page']
    body = lambda: _text(page, '#careBody')
    collect = lambda pet, health, stage: page.evaluate('([p, hh, s]) => window.HealthGuides.collect(p, hh, s)', [pet, health, stage])
    try:
        feed(page, '10', 'neutered', '3500')
        free = txt(page, '#feedBig')
        c.check('해당 없음: 수치 표시', free != '—' and 'kcal' in free, free)
        prev = 'none'
        for nxt in ['kidney', 'cardiac', 'diabetes', 'urinary', 'digestive', 'allergy', 'joint', 'weight', 'multiple', 'unknown', 'kidney', 'none']:
            pick(page, 'feedHealth', nxt)
            label = f'{prev}→{nxt}'
            c.eq(f'{label}: 칩 1개만 선택', pressed(page, 'feedHealth'), [nxt])
            guide = collect('dog', nxt, 'adult')
            text = body()
            for key in guide['checkKeys'] + guide['cautionKeys'] + guide['vetQuestionKeys']:
                c.contains(f'{label}: {key} 표시', text, _care_text(key))
            if prev not in ('none', nxt):
                old = collect('dog', prev, 'adult')
                for key in old['checkKeys'] + old['cautionKeys']:
                    if key not in guide['checkKeys'] + guide['cautionKeys']:
                        c.not_contains(f'{label}: 이전 {key} 사라짐', text, _care_text(key))
            links = page.evaluate("[...document.querySelectorAll('#careBody .care-sources a')].map((a) => [a.textContent, a.getAttribute('href'), a.rel])")
            want = page.evaluate('(ids) => ids.map((id) => [window.HealthGuides.SOURCES[id].title, window.HealthGuides.SOURCES[id].url, "noopener noreferrer"])', guide['sourceIds'])
            c.eq(f'{label}: 출처 링크', links, want)
            c.eq(f'{label}: 단계 고지', page.locator('#careStageNote').is_visible(), nxt != 'none')
            if nxt == 'none':
                c.eq('해당 없음 복귀: 같은 수치', txt(page, '#feedBig'), free)
                c.eq('해당 없음 복귀: 적용 가능', page.locator('#feedApply').is_enabled(), True)
                c.eq('해당 없음 복귀: 잠금 문구 숨김', page.locator('#feedReason').is_hidden(), True)
            else:
                c.eq(f'{label}: 값 숨김', txt(page, '#feedBig'), '—')
                c.eq(f'{label}: 잠금 문구', txt(page, '#feedReason'), HEALTH_LOCK_KO)
                c.eq(f'{label}: 적용 비활성', page.locator('#feedApply').is_disabled(), True)
            prev = nxt
        # 종 전환: 당뇨 가이드는 종마다 다르고, 프로필은 종별로 따로 기억된다
        pick(page, 'feedHealth', 'diabetes')
        c.contains('개 당뇨 가이드', body(), _care_text('item.diabetesDog.check1'))
        page.click('#petChips .chip[data-pet="cat"]')
        _reopen(page)
        c.eq('고양이 프로필은 해당 없음', pressed(page, 'feedHealth'), ['none'])
        pick(page, 'feedHealth', 'diabetes')
        c.contains('고양이 당뇨 가이드', body(), _care_text('item.diabetesCat.check1'))
        c.not_contains('고양이에 개 당뇨 문구 없음', body(), _care_text('item.diabetesDog.check1'))
        page.click('#petChips .chip[data-pet="dog"]')
        _reopen(page)
        c.eq('개로 돌아오면 당뇨 유지', pressed(page, 'feedHealth'), ['diabetes'])
        c.eq('개로 돌아와도 잠금', txt(page, '#feedBig'), '—')
        # 생애주기만 바꿔도 질환 잠금은 풀리지 않는다
        for stage in STAGE_VALUES:
            pick(page, 'feedStage', stage)
            c.eq(f'당뇨 + {stage}: 잠금 유지', [txt(page, '#feedBig'), txt(page, '#feedReason')], ['—', HEALTH_LOCK_KO])
        sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('가로 넘침 없음', sw[0] <= sw[1], sw)
    finally:
        done(c, h)


def v53_multiple_lock(browser, c, shots):
    h = open_feed(browser, 'cat', viewport={'width': 390, 'height': 844})
    page = h['page']
    try:
        feed(page, '4', 'neutered', '4000')
        c.eq('잠금 전 수치', txt(page, '#feedBig'), HEAD_KO)
        pick(page, 'feedHealth', 'multiple')
        for stage in STAGE_VALUES:
            pick(page, 'feedStage', stage)
            for status in ['neutered', 'intact', 'inactive', 'growth', 'loss']:
                pick(page, 'feedStatus', status)
                for restricted in (False, True):
                    page.set_checked('#feedRestricted', restricted)
                    label = f'복수 질환/{stage}/{status}/{"제한" if restricted else "제한 없음"}'
                    c.eq(f'{label}: 값 숨김·문구·적용 비활성',
                         [txt(page, '#feedBig'), txt(page, '#feedReason'), page.locator('#feedApply').is_disabled()],
                         ['—', HEALTH_LOCK_KO, True])
        page.set_checked('#feedRestricted', False)
        pick(page, 'feedStage', 'adult')
        pick(page, 'feedStatus', 'neutered')
        for label, w, food, treats in [('극단 큰 값', '999', '1', '5000'), ('작은 값', '0.1', '99999', '0'), ('빈칸', '', '', '')]:
            feed(page, w, None, food, treats)
            c.eq(f'{label}: 잠금 유지', [txt(page, '#feedBig'), txt(page, '#feedReason')], ['—', HEALTH_LOCK_KO])
            no_bad_numbers(c, page, label)
        c.eq('복수 안내 표시', [page.locator('#careMultiple').is_visible(), txt(page, '#careMultiple')], [True, _care_text('multipleNote')])
        c.eq('응급 경고 표시', page.locator('#careUrgent').is_visible(), True)
        c.eq('단계 고지 표시', page.locator('#careStageNote').is_visible(), True)
        c.eq('자동 배지 없음', page.locator('#autoBadge').is_hidden(), True)
        text = _text(page, '#careBody')
        c.contains('복수 질환 주의 문구', text, _care_text('item.multiple.caution1'))
        for single in ['kidney', 'cardiac', 'urinary', 'digestive', 'allergy', 'joint', 'weight']:
            c.not_contains(f'단일 질환({single}) 문구 섞이지 않음', text, _care_text(f'item.{single}.check1'))
        for lang in ['en', 'ja', 'ko']:
            page.click(f'.lang-btn[data-lang="{lang}"]')
            page.wait_for_function(f'document.documentElement.lang === "{lang}"')
            _reopen(page)
            want = json.loads((SITE_DIR / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))['feed']['reason']['health']
            c.eq(f'{lang}: 잠금 문구', [txt(page, '#feedBig'), txt(page, '#feedReason')], ['—', want])
        page.reload()
        wait_ready(page)
        _reopen(page)
        c.eq('새로고침 뒤 복수 질환 유지', pressed(page, 'feedHealth'), ['multiple'])
        c.eq('새로고침 뒤 잠금 유지', [txt(page, '#feedBig'), page.locator('#feedApply').is_disabled()], ['—', True])
        pick(page, 'feedHealth', 'none')
        feed(page, '4', None, '4000', '')
        c.eq('해당 없음으로 풀면 계산', txt(page, '#feedBig'), HEAD_KO)
    finally:
        done(c, h)


def v53_input_390(browser, c, shots):
    h = open_feed(browser, 'cat', viewport={'width': 390, 'height': 844}, dsf=3)
    page = h['page']
    info_js = """(s) => { const n = document.querySelector(s); const r = n.getBoundingClientRect(); const cs = getComputedStyle(n);
        return { mode: n.inputMode, fs: parseFloat(cs.fontSize), h: r.height, l: r.left, r: r.right, max: n.maxLength }; }"""
    covered_js = """(s) => { const n = document.querySelector(s); n.scrollIntoView({ block: 'center' }); const r = n.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return hit === n || n.contains(hit); }"""
    try:
        pick(page, 'feedStatus', 'loss')  # 목표 체중 칸까지 보이게
        for sel in ['#feedWeight', '#feedTarget', '#feedFood', '#feedTreats', '#feedSearch', '#feedFoodUnit']:
            info = page.evaluate(info_js, sel)
            if sel not in ('#feedSearch', '#feedFoodUnit'):
                c.eq(f'{sel}: 숫자 키패드(decimal)', info['mode'], 'decimal')
                c.eq(f'{sel}: 최대 9자', info['max'], 9)
            c.check(f'{sel}: 글자 16px 이상(iOS 자동 확대 방지)', info['fs'] >= 16, info)
            c.check(f'{sel}: 높이 44px 이상', info['h'] >= 43.5, info)
            c.check(f'{sel}: 390px 화면 안', info['l'] >= 0 and info['r'] <= 390.5, info)
            c.eq(f'{sel}: 하단 바·푸터에 가리지 않음', page.evaluate(covered_js, sel), True)
        daily = page.evaluate(info_js, '#daily')
        c.eq('#daily: 숫자 키패드', daily['mode'], 'decimal')
        c.check('#daily: 글자 16px 이상', daily['fs'] >= 16, daily)
        pick(page, 'feedStatus', 'neutered')
        # 실제 키 입력(fill 이 아닌 type)으로도 같은 결과
        page.fill('#feedWeight', '')
        page.type('#feedWeight', '4')
        page.fill('#feedFood', '')
        page.type('#feedFood', '4,000')
        c.eq('키 입력 4kg · 4,000kcal/kg', txt(page, '#feedBig'), HEAD_KO)
        # 체중 칸 소수점 쉼표: 4,5 → 4.5kg (천 단위 1,500 은 그대로)
        page.fill('#feedWeight', '')
        page.type('#feedWeight', '4,5')
        c.contains('체중 4,5 → 4.5kg 기준', txt(page, '#feedBasis'), '4.5kg')
        c.eq('체중 4,5: 입력칸 그대로', page.input_value('#feedWeight'), '4,5')
        c.eq('체중 4,5 저장값', page.evaluate("JSON.parse(localStorage.getItem('pfc.inputs')).feed.profiles.cat.weight"), 4.5)
        page.fill('#feedWeight', '1,500')
        c.contains('체중 1,500 은 천 단위', txt(page, '#feedBasis'), '1,500.0kg')
        page.fill('#feedWeight', '4')
        page.fill('#feedWeight', '')
        page.type('#feedWeight', '12345678901')
        c.eq('11자 입력은 9자로 잘림', page.input_value('#feedWeight'), '123456789')
        no_bad_numbers(c, page, '긴 숫자')
        for bad in ['abc', '-3', '0', '.', ' ']:
            page.fill('#feedWeight', bad)
            locked(c, page, f'390 체중 "{bad}"', '체중')
        page.fill('#feedWeight', '4')
        page.fill('#feedTreats', '99999')
        c.eq('간식 초과 안내', [txt(page, '#feedReason'), page.locator('#feedApply').is_disabled()], ['간식이 하루 권장량을 넘어요. 간식량을 줄여 다시 입력하세요', True])
        c.not_contains('간식 초과: g 수치 없음', txt(page, '#feedBig'), '사료 약')
        page.fill('#feedTreats', '')
        c.eq('간식 지우면 복귀', txt(page, '#feedBig'), HEAD_KO)
        sw = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
        c.check('입력 후 가로 넘침 없음', sw[0] <= sw[1], sw)
        page.locator('#feedWeight').scroll_into_view_if_needed()
        shot(page, 'v53-input-390.png', shots)
    finally:
        done(c, h)


def main():
    global BASE
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    for stale in SHOT_NAMES:
        f = SHOT_DIR / stale
        if f.exists():
            f.unlink()
    server = Server(SITE_DIR)
    BASE = server.base
    print(f'[verify] serving {SITE_DIR} at {BASE}')
    print(f'[verify] screenshots → {SHOT_DIR}')
    tests = [
        ('① 기본 시나리오 + Step 1 위생', t1),
        ('② 하루 급여량 0g/빈칸 → 계산 불가 (NaN/Infinity 없음)', t2),
        ('③ 유통기한 과거·당일·10일 단축 → 계산 불가 및 유효 소비량 반영', t3),
        ('④ 카드 용량 단위 토글(g/kg)·쉼표 가격', t4),
        ('⑤ 전체 단위 체계 전환(g·kg ↔ oz·lb, 100g당 ↔ 1lb당)', t5),
        ('⑥ 언어 전환(KO→EN→JA)·통화·이름 치환·localStorage·자동 감지', t6),
        ('⑦ 반려동물 칩·종류별 프리셋 4종·하루 급여량 프리셋', t7),
        ('⑧ 조건 링크 복사·URL 복원·잘못된 파라미터 방어', t8),
        ('⑨ AI 티/내부 문구 비노출·법적 고지 모달·i18n 키 무결성', t9),
        ('⑩ PWA(manifest·아이콘·서비스 워커·캐시)·Cloudflare 준비 파일', t10),
        ('⑪ 레이아웃(390×844/1280×800, Step1·2)·가로/세로 넘침 0·₩ 글리프·스크린샷 4장', t11),
        ('⑫ 경계값 — 동률·0원·카드별 계산 불가·거대 수치·날짜 경계', t12),
        ('⑬ 2스텝 전환(확인→결과→다시 입력)·접이식·입력값 localStorage 복원', t13),
        ('⑭ 언어별 기본 가격 프리셋·통화 정합(영어 전환 시 $89,000 버그 회귀)', t14_language_price_presets),
        ('⑮ 펄친 콘텐츠가 하단 바·푸터에 가리지 않음(모바일 390·440·데스크톱 1280)', t15_fold_not_covered),
        ('⑯ 모바일 UX 패치(뒤로가기 2/2→1/2·터치 44px·상단 빈 공간·날짜 표시)', t16_mobile_ux_patch),
        ('⑰ 4kg 중성화 성묘 RER 198 · MER 238–277 · 59–69g · 적용', n01),
        ('⑱ kcal/100g 입력 동일 결과', n02),
        ('⑲ 체중 0·음수·공백·NaN 거절 · lb 연동', n03),
        ('⑳ 0 kcal 밀도 거절 · 미입력 시 g 미표시', n04),
        ('㉑ 믹스·기타 범위 숨김 · 계산 정상 · 품종 데이터/검색', n05),
        ('㉒ 성별 전환은 범위만 변경', n06),
        ('㉓ 경계 동일값 포함(미만 예외) · 부분 범위', n07),
        ('㉔ 초소형·초대형 양수 유한 · 진단 표현 없음', n08),
        ('㉕ 성장 월령 경계 · 감량 잠금 · AAHA 계수', n09),
        ('㉖ 임신·질환 등 제한', n10),
        ('㉗ 목표 체중 미확인 감량 잠금', n11),
        ('㉘ 간식 ≥ MER 금지 · 수동 급여량 · URL/저장 복원 · 다국어', n12),
        ('㉙ 결과 카드 단위 표기 · 기한 초과 소진일', t29_units_and_over),
        ('㉚ 성장기 추정 수치 숨김', v41_growth),
        ('㉛ 서비스 워커 캐시 갱신 · 1회 새로고침', v41_sw_update),
        ('㉜ 성별 모름 라벨 · 2종 수·암 병기', v41_sex_labels),
        ('㉝ 최솟값 적용 · 요약', v41_min_apply),
        ('㉞ 생애주기·건강 상태 칩 · 저장/복원', v5_chips),
        ('㉟ 잠금/해제 · 단일 판정', v5_lock),
        ('㊱ 가이드 · 응급 경고 · 체크박스 비저장', v5_guide),
        ('㊲ 3개 언어 키 · 금지 표현 0', v5_i18n),
        ('㊳ 서비스 워커 v4-2 → v5', v5_sw_update),
        ('㊴ 생애주기 미선택 잠금', v51_unknown_lock),
        ('㊵ 무효 자동값 안내 · 수동값 보존', v51_stale),
        ('㊶ 응급 경고 범위', v51_urgent),
        ('㊷ 생애주기·DM 안내 · IRIS 링크', v51_notes),
        ('㊸ 대표 주소 canonical·sitemap·robots · 허브 링크', v52_canonical_hub),
        ('㊹ 건강 전환 · 가이드/출처 교체 · 종별 프로필', v53_health_switch),
        ('㊺ 복수 질환 잠금 · 모든 생애주기·상태·제한 조합', v53_multiple_lock),
        ('㊻ 390px 입력칸 · 키패드·16px·44px·가림·잘못된 값', v53_input_390),
    ]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                for idx, (title, fn) in enumerate(tests, start=1):
                    run_test(idx, title, fn, browser)
            finally:
                browser.close()
    finally:
        server.close()

    passed = sum(1 for r in RESULTS if r['passed'])
    report = {
        'generatedAt': datetime.now(KST).isoformat(timespec='seconds'),
        'siteDir': str(SITE_DIR),
        'screenshotDir': str(SHOT_DIR),
        'cacheName': CACHE_NAME,
        'total': len(RESULTS),
        'passed': passed,
        'failed': len(RESULTS) - passed,
        'results': RESULTS,
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print()
    print(f'[verify] 결과: {passed}/{len(RESULTS)} 통과')
    print(f'[verify] 상세 리포트: {REPORT_PATH}')
    if SHOT_DIR.exists():
        files = sorted(p.name for p in SHOT_DIR.glob('*.png'))
        print(f'[verify] 스크린샷 {len(files)}장: {", ".join(files)}')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
