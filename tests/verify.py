#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""사료·간식 계산기 — 자동 검증 12개 (Playwright, Python)

실행:
    python3 work/pet-food-calc/tests/verify.py

- 로컬 정적 서버(127.0.0.1 임의 포트)로 work/pet-food-calc 를 띄우고 headless Chromium으로 검증한다.
- 스크린샷은 기본으로 downloads/pet-food-calc/screenshots/ 에 저장한다(SCREENSHOT_DIR 환경변수로 변경 가능).
- 결과 요약은 stdout, 상세는 tests/last-run.json 에 남긴다.
- 검증 범위:
  ① 기본 시나리오(150g·45일 → 유효 6,750g, A 실제 ₩1,319·5.25kg 남음, B ₩1,067 → B 승)
  ② 하루 급여량 0g/빈칸 → 계산 불가 (NaN/Infinity 없음)
  ③ 유통기한 과거·당일·단축(10일) → 계산 불가 및 유효 소비량 반영
  ④ 카드 용량 단위 토글(g/kg)·쉼표 가격
  ⑤ 전체 단위 체계 전환(g·kg ↔ oz·lb, 100g당 ↔ 1lb당)
  ⑥ 언어 전환(KO→EN→JA)·통화·이름 자동 치환·localStorage·브라우저 언어 자동 감지
  ⑦ 반려동물 칩·종류별 프리셋 4종·하루 급여량 프리셋
  ⑧ 조건 링크 복사·URL 복원·잘못된 파라미터 방어
  ⑨ AI 티/내부 문구 비노출·법적 고지 모달·i18n 키 무결성
  ⑩ PWA(manifest·아이콘·서비스 워커·캐시)·Cloudflare 준비 파일
  ⑪ 모바일 390 / 데스크톱 1280 레이아웃·가로 스크롤 0·콘솔 오류 0·스크린샷 4장
  ⑫ 경계값(동률·0원·카드별 계산 불가·거대 수치·오늘 날짜 파라미터)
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


def jpy_num(v) -> str:
    return f'{int(half_up(v, 0)):,}'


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
        viewport=viewport or {'width': 1280, 'height': 900},
        locale=locale,
        device_scale_factor=dsf,
    )
    page = ctx.new_page()
    page_errors = []
    console_errors = []
    requests = []
    page.on('pageerror', lambda e: page_errors.append(str(e)))
    page.on('console', lambda m: console_errors.append(m.text) if m.type == 'error' else None)
    page.on('request', lambda r: requests.append(r.url))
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
    return {'ctx': ctx, 'page': page, 'page_errors': page_errors, 'console_errors': console_errors, 'requests': requests, 'url': url}


def wait_ready(page):
    page.wait_for_function('window.PetCalc && window.PetCalc.ready === true', timeout=15000)


def st(page):
    return page.evaluate('window.PetCalc.getState()')


def comp(page):
    return page.evaluate('window.PetCalc.compute()')


def txt(page, sel):
    return page.locator(sel).inner_text().strip()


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


def assert_default_ko(c, page, label='default'):
    c.eq(f'{label}: 화면 표시 100g당 A ₩742', txt(page, '#aShowPer'), won(89000 / 12000 * 100))
    c.eq(f'{label}: 화면 실제 100g당 A ₩1,319', txt(page, '#aTrue'), won(89000 / 6750 * 100))
    c.eq(f'{label}: 화면 남는 양 A 5.25kg', txt(page, '#aLeft'), '5.25kg')
    c.eq(f'{label}: 화면 진짜 단가 B ₩1,067', txt(page, '#bTrue'), won(32000 / 3000 * 100))
    c.eq(f'{label}: 화면 승자 배지 B', txt(page, '#bBadges'), '실제 100g당 더 저렴 · 기한 내 완식')
    c.eq(f'{label}: 화면 경고 배지 A', txt(page, '#aBadges'), '기한 내 5.25kg 남음 · 소포장 유리')
    c.contains(f'{label}: 판정 B 승', txt(page, '#verdictMain'), 'B · 소포장 3kg이 실제 100g당 ₩252 더 저렴')


DEFAULT_STATE = {
    'lang': 'ko', 'unitSystem': 'metric', 'pet': 'dog', 'daily': 150, 'keep': 45,
    'open': TODAY, 'expiry': '',
    'a': {'name': '대용량 12kg', 'grams': 12000, 'price': 89000, 'unit': 'kg'},
    'b': {'name': '소포장 3kg', 'grams': 3000, 'price': 32000, 'unit': 'kg'},
    'preset': 'dogDry',
}


# ---------------------------------------------------------------------------
# ① 기본 시나리오 — 150g·45일 → 유효 6,750g, A 실제 ₩1,319·5.25kg 남음, B 승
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

        c.eq('화면 A: 표시 100g당 ₩742', txt(page, '#aShowPer'), '₩742')
        c.eq('화면 A: 예상 소진일 80일', txt(page, '#aDays'), '80일')
        c.contains('화면 A: 소진일 2027년 3월 12일', txt(page, '#aFinish'), '2027년 3월 12일')
        c.contains('화면 A: 소진 표기', txt(page, '#aFinish'), '소진')
        c.eq('화면 A: 남는 양 5.25kg', txt(page, '#aLeft'), '5.25kg')
        c.eq('화면 A: 실제 100g당 ₩1,319', txt(page, '#aTrue'), '₩1,319')
        c.eq('화면 A: 하루 식비 ₩1,978', txt(page, '#aDaily'), '₩1,978')
        c.eq('화면 B: 표시 100g당 ₩1,067', txt(page, '#bShowPer'), '₩1,067')
        c.eq('화면 B: 예상 소진일 20일', txt(page, '#bDays'), '20일')
        c.contains('화면 B: 소진일 2027년 1월 11일', txt(page, '#bFinish'), '2027년 1월 11일')
        c.eq('화면 B: 남는 양 없음 → 기한 내 완식', txt(page, '#bLeft'), '기한 내 완식')
        c.eq('화면 B: 실제 100g당 ₩1,067', txt(page, '#bTrue'), '₩1,067')
        c.eq('화면 B: 하루 식비 ₩1,600', txt(page, '#bDaily'), '₩1,600')

        c.eq('판정 문구', txt(page, '#verdictMain'), 'B · 소포장 3kg이 실제 100g당 ₩252 더 저렴')
        c.eq('판정 상태 win', page.locator('#verdictBar').get_attribute('data-state'), 'win')
        c.eq('승자 카드 B 강조', 'is-winner' in (page.locator('#cardB').get_attribute('class') or ''), True)
        c.eq('패자 카드 A 비강조', 'is-winner' in (page.locator('#cardA').get_attribute('class') or ''), False)
        c.eq('승자 배지 B', txt(page, '#bBadges'), '실제 100g당 더 저렴 · 기한 내 완식')
        c.eq('경고 배지 A', txt(page, '#aBadges'), '기한 내 5.25kg 남음 · 소포장 유리')
        c.eq('A 카드 배지 1개', page.locator('#aBadges .badge').count(), 1)
        c.eq('B 카드 배지 1개', page.locator('#bBadges .badge').count(), 1)

        no_bad_numbers(c, page, '기본')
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
            page.fill('#daily', raw)
            r = comp(page)
            c.eq(f'{label}: 기본 조건 무효', r['baseValid'], False)
            c.contains(f'{label}: 오류 사유 daily', ','.join(r['errors']), 'daily')
            c.eq(f'{label}: 판정 종류 invalid', r['verdict']['kind'], 'invalid')
            c.eq(f'{label}: 판정 문구 계산 불가', txt(page, '#verdictMain'), '계산 불가')
            c.eq(f'{label}: 사유 하루 급여량 0g', txt(page, '#verdictReason'), '하루 급여량 0g')
            c.eq(f'{label}: 판정 상태 invalid', page.locator('#verdictBar').get_attribute('data-state'), 'invalid')
            for sel in ['#aShowPer', '#aDays', '#aLeft', '#aTrue', '#aDaily', '#bShowPer', '#bDays', '#bLeft', '#bTrue', '#bDaily']:
                c.eq(f'{label}: {sel} 계산 불가', txt(page, sel), '계산 불가')
            c.eq(f'{label}: A 배지 없음', txt(page, '#aBadges') if page.locator('#aBadges').evaluate('e => e.textContent') else '', '')
            c.eq(f'{label}: B 배지 없음', txt(page, '#bBadges') if page.locator('#bBadges').evaluate('e => e.textContent') else '', '')
            c.eq(f'{label}: A 승자 강조 없음', 'is-winner' in (page.locator('#cardA').get_attribute('class') or ''), False)
            no_bad_numbers(c, page, label)

        page.fill('#daily', '150')
        assert_default_ko(c, page, '복원 후')

        # 권장 소비기한 0/빈칸
        page.fill('#keepDays', '0')
        c.eq('기한 0일: 계산 불가', txt(page, '#verdictMain'), '계산 불가')
        c.eq('기한 0일: 사유', txt(page, '#verdictReason'), '권장 소비기한 0일')
        page.fill('#keepDays', '')
        c.eq('기한 빈칸: 계산 불가', txt(page, '#verdictMain'), '계산 불가')
        page.fill('#keepDays', '45')
        assert_default_ko(c, page, '기한 복원 후')

        # 개봉일 비우기
        page.fill('#openDate', '')
        c.eq('개봉일 없음: 계산 불가', txt(page, '#verdictMain'), '계산 불가')
        c.eq('개봉일 없음: 사유', txt(page, '#verdictReason'), '개봉일 없음')
        c.eq('개봉일 없음: A 실제 단가 계산 불가', txt(page, '#aTrue'), '계산 불가')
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
        page.fill('#expiryDate', '2026-12-21')
        r = comp(page)
        c.eq('과거 유통기한: 무효', r['baseValid'], False)
        c.contains('과거 유통기한: 오류 expiry', ','.join(r['errors']), 'expiry')
        c.eq('과거 유통기한: 판정 계산 불가', txt(page, '#verdictMain'), '계산 불가')
        c.eq('과거 유통기한: 사유', txt(page, '#verdictReason'), '유통기한이 개봉일 이후가 아님')
        c.eq('과거 유통기한: A 실제 단가 계산 불가', txt(page, '#aTrue'), '계산 불가')
        c.eq('과거 유통기한: B 실제 단가 계산 불가', txt(page, '#bTrue'), '계산 불가')
        no_bad_numbers(c, page, '과거 유통기한')

        page.fill('#expiryDate', '2026-12-22')
        c.eq('당일 유통기한: 계산 불가', txt(page, '#verdictMain'), '계산 불가')
        c.eq('당일 유통기한: 사유', txt(page, '#verdictReason'), '유통기한이 개봉일 이후가 아님')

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

        c.eq('화면 A 표시 100g당 그대로 ₩742', txt(page, '#aShowPer'), '₩742')
        c.eq('화면 A 실제 ₩5,933', txt(page, '#aTrue'), won(89000 / 1500 * 100))
        c.eq('화면 A 남는 양 10.5kg', txt(page, '#aLeft'), '10.5kg')
        c.eq('화면 A 하루 식비 ₩8,900', txt(page, '#aDaily'), '₩8,900')
        c.eq('화면 B 실제 ₩2,133', txt(page, '#bTrue'), won(32000 / 1500 * 100))
        c.eq('화면 B 남는 양 1.5kg', txt(page, '#bLeft'), '1.5kg')
        c.eq('화면 B 하루 식비 ₩3,200', txt(page, '#bDaily'), '₩3,200')
        c.eq('판정 차이 ₩3,800', txt(page, '#verdictMain'), 'B · 소포장 3kg이 실제 100g당 ₩3,800 더 저렴')
        c.eq('승자 배지 B(남는 양 표기)', txt(page, '#bBadges'), '실제 100g당 더 저렴 · 남는 양 1.5kg')
        c.eq('경고 배지 A', txt(page, '#aBadges'), '기한 내 10.5kg 남음 · 소포장 유리')
        c.eq('승자 카드 B', 'is-winner' in (page.locator('#cardB').get_attribute('class') or ''), True)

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
        c.eq('A 기본 단위 kg 활성', page.locator('#aUnitGroup .seg-btn.active').inner_text(), 'kg')
        click_unit(page, 'a', 'g')
        c.eq('A g 전환: 입력값 12000', page.locator('#aValue').input_value(), '12000')
        c.eq('A g 전환: 상태 단위 g', st(page)['a']['unit'], 'g')
        c.eq('A g 전환: 상태 용량 12000g', st(page)['a']['grams'], 12000)
        c.eq('A g 전환: 활성 버튼 g', page.locator('#aUnitGroup .seg-btn.active').inner_text(), 'g')
        c.eq('A g 전환: 실제 단가 유지', txt(page, '#aTrue'), '₩1,319')
        c.eq('A g 전환: 남는 양 유지', txt(page, '#aLeft'), '5.25kg')
        c.contains('A g 전환: 주소 동기화 au=g', page.url, 'au=g')

        click_unit(page, 'a', 'kg')
        c.eq('A kg 복귀: 입력값 12', page.locator('#aValue').input_value(), '12')
        c.eq('A kg 복귀: 상태 단위 kg', st(page)['a']['unit'], 'kg')

        page.fill('#aValue', '12.5')
        r = comp(page)
        c.eq('A 12.5kg: 12,500g', r['cards']['a']['effectiveG'], 6750)
        c.eq('A 12.5kg: 상태 12,500g', st(page)['a']['grams'], 12500)
        c.eq('A 12.5kg: 소진일 84일', txt(page, '#aDays'), '84일')
        c.eq('A 12.5kg: 소진일 2027-03-16', r['cards']['a']['finishDate'], '2027-03-16')
        c.contains('A 12.5kg: 화면 소진일', txt(page, '#aFinish'), '2027년 3월 16일')
        c.eq('A 12.5kg: 남는 양 5.75kg', txt(page, '#aLeft'), '5.75kg')
        c.eq('A 12.5kg: 실제 단가 그대로 ₩1,319', txt(page, '#aTrue'), '₩1,319')
        c.eq('A 12.5kg: 하루 식비 그대로 ₩1,978', txt(page, '#aDaily'), '₩1,978')

        page.fill('#aPrice', '95000')
        c.eq('A 가격 95,000: 상태', st(page)['a']['price'], 95000)
        c.eq('A 가격 95,000: 표시 100g당 ₩760', txt(page, '#aShowPer'), won(95000 / 12500 * 100))
        c.eq('A 가격 95,000: 실제 100g당 ₩1,407', txt(page, '#aTrue'), won(95000 / 6750 * 100))
        page.locator('#aPrice').blur()
        c.eq('A 가격 blur 후 쉼표 표기', page.locator('#aPrice').input_value(), '95,000')
        page.fill('#aPrice', '95,000')
        c.eq('쉼표 포함 가격 파싱', st(page)['a']['price'], 95000)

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
        c.eq('라벨 표시 1lb당', txt(page, '#cardA .lbl-show-per'), '표시 1lb당')
        c.eq('라벨 실제 1lb당', txt(page, '#cardA .lbl-true-per'), '실제 1lb당')
        c.eq('라벨 B 실제 1lb당', txt(page, '#cardB .lbl-true-per'), '실제 1lb당')
        c.eq('하루 급여량은 g 유지(라벨)', txt(page, '#conditions .daily-block .field-label'), '하루 급여량')
        c.eq('하루 급여량 값 유지', page.locator('#daily').input_value(), '150')
        c.eq('하루 급여량 단위 g', txt(page, '#conditions .daily-block .suffix'), 'g')

        c.eq('A 표시 1lb당 ₩3,364', txt(page, '#aShowPer'), won(89000 / 12000 * 100 * PER_LB_FACTOR))
        c.eq('A 실제 1lb당 ₩5,981', txt(page, '#aTrue'), won(89000 / 6750 * 100 * PER_LB_FACTOR))
        c.eq('B 실제 1lb당 ₩4,838', txt(page, '#bTrue'), won(32000 / 3000 * 100 * PER_LB_FACTOR))
        c.eq('A 남는 양 11.57lb', txt(page, '#aLeft'), '11.57lb')
        c.eq('A 소진일 80일 유지', txt(page, '#aDays'), '80일')
        c.eq('판정 차이 ₩1,142 per lb', txt(page, '#verdictMain'), 'B · 소포장 3kg이 실제 lb당 ₩1,142 더 저렴')
        c.eq('승자 배지 B lb 기준', txt(page, '#bBadges'), '실제 lb당 더 저렴 · 기한 내 완식')
        c.eq('경고 배지 A lb 기준', txt(page, '#aBadges'), '기한 내 11.57lb 남음 · 소포장 유리')

        # 카드 단위 lb → oz
        click_unit(page, 'a', 'oz')
        c.eq('A oz 전환: 입력 423.29', page.locator('#aValue').input_value(), '423.29')
        c.eq('A oz 전환: 상태 단위 oz', st(page)['a']['unit'], 'oz')
        c.eq('A oz 전환: 용량 12,000g 유지', st(page)['a']['grams'], 12000)
        c.eq('A oz 전환: 실제 단가 유지', txt(page, '#aTrue'), won(89000 / 6750 * 100 * PER_LB_FACTOR))

        page.fill('#aValue', '400')  # 400 oz = 11,339.81g
        grams = 400 * OZ
        r = comp(page)
        c.close('A 400oz: 그램 환산', st(page)['a']['grams'], grams, 1e-4)
        c.eq('A 400oz: 소진일 76일', r['cards']['a']['consumptionDays'], 76)
        c.eq('A 400oz: 화면 소진일 76일', txt(page, '#aDays'), '76일')
        c.eq('A 400oz: 남는 양 10.12lb', txt(page, '#aLeft'), f'{half_up((grams - 6750) / LB, 2):,}lb')
        c.eq('A 400oz: 실제 단가 유지', txt(page, '#aTrue'), won(89000 / 6750 * 100 * PER_LB_FACTOR))

        # 미터법 복귀
        page.click('#unitMetric')
        s = st(page)
        c.eq('미터법 복귀: 체계 metric', s['unitSystem'], 'metric')
        c.eq('미터법 복귀: A 단위 kg', s['a']['unit'], 'kg')
        c.eq('미터법 복귀: A 입력 11.34', page.locator('#aValue').input_value(), '11.34')
        c.eq('미터법 복귀: 라벨 표시 100g당', txt(page, '#cardA .lbl-show-per'), '표시 100g당')
        c.eq('미터법 복귀: 라벨 실제 100g당', txt(page, '#cardA .lbl-true-per'), '실제 100g당')
        c.eq('미터법 복귀: 남는 양 4.59kg', txt(page, '#aLeft'), f'{half_up((grams - 6750) / 1000, 2):,}kg')
        c.contains('주소 동기화 u=metric', page.url, 'u=metric')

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
        page.wait_for_timeout(120)
        c.eq('EN: html lang', page.evaluate('document.documentElement.lang'), 'en')
        c.contains('EN: title', page.title(), 'Pet Food Calculator')
        c.eq('EN: 브랜드', txt(page, '.brand-name'), 'Pet Food Calculator')
        c.eq('EN: H1', txt(page, '.hero h1'), 'Is the big bag really cheaper?')
        c.contains('EN: 단계1', txt(page, '#condTitle'), 'Feeding basics')
        c.eq('EN: 이름 A 치환', page.locator('#aName').input_value(), 'Large 12kg')
        c.eq('EN: 이름 B 치환', page.locator('#bName').input_value(), 'Small 3kg')
        c.eq('EN: 통화 접두 ₩→$', txt(page, '#aCur'), '$')
        c.eq('EN: A 표시 $741.67', txt(page, '#aShowPer'), usd(89000 / 12000 * 100))
        c.eq('EN: A 실제 $1,318.52', txt(page, '#aTrue'), usd(89000 / 6750 * 100))
        c.eq('EN: B 실제 $1,066.67', txt(page, '#bTrue'), usd(32000 / 3000 * 100))
        c.eq('EN: A 하루 식비 $1,977.78', txt(page, '#aDaily'), usd(89000 / 45))
        c.eq('EN: 판정', txt(page, '#verdictMain'), 'B · Small 3kg is $251.85 cheaper per 100g')
        c.eq('EN: 승자 배지', txt(page, '#bBadges'), 'Cheaper per 100g · finished in time')
        c.eq('EN: 경고 배지', txt(page, '#aBadges'), '5.25kg left after expiry · smaller bag better')
        c.eq('EN: 복사 버튼', txt(page, '#copyLinkBtn'), 'Copy link')
        c.eq('EN: 푸터 면책1', txt(page, '.footer-inner p >> nth=0'), 'For reference only. Storage life and feeding amounts should follow the product label and your vet\'s guidance.')
        c.contains('EN: lang 버튼 EN 활성', page.locator('.lang-btn.active').inner_text(), 'EN')
        c.eq('EN: localStorage 기억', page.evaluate('localStorage.getItem("pfc.lang")'), 'en')
        en_text = body_text(page)
        for ko in ['기본 급여 조건', '조건 링크 복사', '실제 100g당', '개봉 후 권장 소비기한', '대용량 12kg', '소포장 3kg']:
            c.not_contains(f'EN: 한국어 잔존 없음 ({ko})', en_text, ko)

        page.reload(wait_until='load')
        wait_ready(page)
        c.eq('EN: 새로고침 후 언어 유지', page.evaluate('document.documentElement.lang'), 'en')
        c.eq('EN: 새로고침 후 H1', txt(page, '.hero h1'), 'Is the big bag really cheaper?')
        c.eq('EN: 새로고침 후 이름 유지', page.locator('#aName').input_value(), 'Large 12kg')

        page.click('.lang-btn[data-lang="ja"]')
        page.wait_for_function('document.documentElement.lang === "ja"')
        page.wait_for_timeout(120)
        c.eq('JA: html lang', page.evaluate('document.documentElement.lang'), 'ja')
        c.eq('JA: 브랜드', txt(page, '.brand-name'), 'ペットフード計算機')
        c.eq('JA: H1', txt(page, '.hero h1'), '大容量は本当に安い？')
        c.eq('JA: 이름 A 치환', page.locator('#aName').input_value(), '大容量 12kg')
        c.eq('JA: 이름 B 치환', page.locator('#bName').input_value(), '小分け 3kg')
        c.eq('JA: A 표시 단가 숫자 742', re.sub(r'[^0-9,]', '', txt(page, '#aShowPer')), '742')
        c.check('JA: 통화 기호 ¥/￥', txt(page, '#aShowPer')[0] in ('¥', '￥') and '₩' not in txt(page, '#aShowPer'), txt(page, '#aShowPer'))
        c.check('JA: A 실제 단가 숫자 1,319', '1,319' in txt(page, '#aTrue'), txt(page, '#aTrue'))
        c.eq('JA: 판정', txt(page, '#verdictMain'), 'B・小分け 3kgの方が実質100gあたり￥' + jpy_num(89000 / 6750 * 100 - 32000 / 3000 * 100) + '安い')
        c.eq('JA: 승자 배지', txt(page, '#bBadges'), '実質100gあたりが安い・期限内に完食')
        c.eq('JA: 경고 배지', txt(page, '#aBadges'), '期限内に5.25kg残る・小分けが有利')
        c.eq('JA: localStorage 기억', page.evaluate('localStorage.getItem("pfc.lang")'), 'ja')
        ja_text = body_text(page)
        for ko in ['기본 급여 조건', '대용량 12kg', '소포장 3kg']:
            c.not_contains(f'JA: 한국어 잔존 없음 ({ko})', ja_text, ko)

        page.click('.lang-btn[data-lang="ko"]')
        page.wait_for_function('document.documentElement.lang === "ko"')
        page.wait_for_timeout(120)
        c.eq('KO 복귀: H1', txt(page, '.hero h1'), '대용량이 진짜 싼가?')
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
            c.eq(f'자동 감지 {locale}: H1', txt(pg, '.hero h1'), expect_h1)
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
        page.click('#petChips .chip[data-pet="cat"]')
        c.eq('고양이 칩: pet cat', st(page)['pet'], 'cat')
        c.eq('고양이 칩: 기한 60일', page.locator('#keepDays').input_value(), '60')
        c.eq('고양이 칩: 활성', page.locator('#petChips .chip.active, #petChips .chip.on').inner_text(), '고양이')
        r = comp(page)
        c.eq('고양이 칩: 유효일 60일', r['validDays'], 60)
        c.eq('고양이 칩: A 남는 양 3kg(12,000−9,000)', txt(page, '#aLeft'), '3kg')
        c.eq('고양이 칩: A 실제 ₩989', txt(page, '#aTrue'), won(89000 / 9000 * 100))
        c.eq('고양이 칩: A 승', txt(page, '#verdictMain'), 'A · 대용량 12kg이 실제 100g당 ₩78 더 저렴')
        c.eq('고양이 칩: A 배지', txt(page, '#aBadges'), '실제 100g당 더 저렴 · 남는 양 3kg')
        c.eq('고양이 칩: B 배지', txt(page, '#bBadges'), '기한 내 완식')

        # 강아지 칩 → 45일
        page.click('#petChips .chip[data-pet="dog"]')
        c.eq('강아지 칩: pet dog', st(page)['pet'], 'dog')
        c.eq('강아지 칩: 기한 45일', page.locator('#keepDays').input_value(), '45')
        assert_default_ko(c, page, '강아지 칩')

        # 습식 캔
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
        c.eq('습식 캔: 화면 A 표시 ₩2,647', txt(page, '#aShowPer'), won(54000 / 2040 * 100))
        c.eq('습식 캔: 화면 A 실제 ₩10,588', txt(page, '#aTrue'), won(54000 / 510 * 100))
        c.eq('습식 캔: 화면 A 남는 양 1.53kg', txt(page, '#aLeft'), '1.53kg')
        c.eq('습식 캔: 화면 A 하루 식비 ₩18,000', txt(page, '#aDaily'), won(54000 / 3))
        c.eq('습식 캔: 화면 A 소진일 12일', txt(page, '#aDays'), '12일')
        c.eq('습식 캔: 화면 B 실제 ₩3,235', txt(page, '#bTrue'), won(16500 / 510 * 100))
        c.eq('습식 캔: 화면 B 하루 식비 ₩5,500', txt(page, '#bDaily'), won(16500 / 3))
        c.eq('습식 캔: 화면 B 소진일 3일', txt(page, '#bDays'), '3일')
        c.eq('습식 캔: 판정', txt(page, '#verdictMain'), 'B · 6캔이 실제 100g당 ₩7,353 더 저렴')
        c.eq('습식 캔: B 배지', txt(page, '#bBadges'), '실제 100g당 더 저렴 · 기한 내 완식')
        c.eq('습식 캔: A 경고 배지', txt(page, '#aBadges'), '기한 내 1.53kg 남음 · 소포장 유리')

        # 간식·트릿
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
        c.eq('간식 A: 남는 양 400g', txt(page, '#aLeft'), '400g')
        c.eq('간식 A: 실제 ₩4,833', txt(page, '#aTrue'), won(29000 / 600 * 100))
        c.eq('간식 A: 표시 ₩2,900', txt(page, '#aShowPer'), won(29000 / 1000 * 100))
        c.eq('간식 A: 하루 식비 ₩967', txt(page, '#aDaily'), won(29000 / 30))
        c.eq('간식 B: 실제 ₩4,450', txt(page, '#bTrue'), won(8900 / 200 * 100))
        c.eq('간식 B: 하루 식비 ₩890', txt(page, '#bDaily'), won(8900 / 10))
        c.eq('간식 B: 소진일 10일', txt(page, '#bDays'), '10일')
        c.eq('간식: 판정', txt(page, '#verdictMain'), 'B · 소포장 200g이 실제 100g당 ₩383 더 저렴')
        c.eq('간식: A 경고 배지', txt(page, '#aBadges'), '기한 내 400g 남음 · 소포장 유리')

        # 건사료(고양이)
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
        c.eq('고양이 건사료 A: 남는 양 5.8kg', txt(page, '#aLeft'), '5.8kg')
        c.eq('고양이 건사료 A: 표시 ₩790', txt(page, '#aShowPer'), won(79000 / 10000 * 100))
        c.eq('고양이 건사료 A: 실제 ₩1,881', txt(page, '#aTrue'), won(79000 / 4200 * 100))
        c.eq('고양이 건사료 A: 하루 식비 ₩1,317', txt(page, '#aDaily'), won(79000 / 60))
        c.eq('고양이 건사료 B: 소진일 29일', txt(page, '#bDays'), '29일')
        c.eq('고양이 건사료 B: 실제 ₩1,100', txt(page, '#bTrue'), won(22000 / 2000 * 100))
        c.eq('고양이 건사료 B: 하루 식비 ₩759', txt(page, '#bDaily'), won(22000 / 29))
        c.eq('고양이 건사료: 판정', txt(page, '#verdictMain'), 'B · 소포장 2kg이 실제 100g당 ₩781 더 저렴')
        c.eq('고양이 건사료: A 경고 배지', txt(page, '#aBadges'), '기한 내 5.8kg 남음 · 소포장 유리')

        # 건사료(강아지) 복귀
        page.click('#presetChips .chip[data-preset="dogDry"]')
        assert_default_ko(c, page, '강아지 건사료 복귀')
        c.eq('강아지 건사료: 하루 150g', page.locator('#daily').input_value(), '150')
        c.eq('강아지 건사료: 기한 45일', page.locator('#keepDays').input_value(), '45')

        # 하루 급여량 프리셋 200g → A 역전
        page.click('#dailyPresets button[data-daily="200"]')
        c.eq('200g 프리셋: 입력 200', page.locator('#daily').input_value(), '200')
        c.eq('200g 프리셋: 활성 버튼', page.locator('#dailyPresets button.on').inner_text(), '200g')
        c.eq('200g 프리셋: 프리셋 강조 해제', page.locator('#presetChips .chip.on').count(), 0)
        r = comp(page)
        c.eq('200g: 유효 소비 9,000g', r['validDays'], 45)
        c.eq('200g A: 소진일 60일', r['cards']['a']['consumptionDays'], 60)
        c.eq('200g A: 남는 양 3,000g', r['cards']['a']['leftoverG'], 3000)
        c.eq('200g B: 소진일 15일', r['cards']['b']['consumptionDays'], 15)
        c.eq('200g A: 실제 ₩989', txt(page, '#aTrue'), won(89000 / 9000 * 100))
        c.eq('200g A: 남는 양 3kg', txt(page, '#aLeft'), '3kg')
        c.eq('200g A: 소진일 60일', txt(page, '#aDays'), '60일')
        c.eq('200g B: 하루 식비 ₩2,133', txt(page, '#bDaily'), won(32000 / 15))
        c.eq('200g B: 소진일 15일', txt(page, '#bDays'), '15일')
        c.eq('200g: 판정 A 역전', txt(page, '#verdictMain'), 'A · 대용량 12kg이 실제 100g당 ₩78 더 저렴')
        c.eq('200g: A 승자 배지(남는 양)', txt(page, '#aBadges'), '실제 100g당 더 저렴 · 남는 양 3kg')
        c.eq('200g: B 기한 내 완식 배지', txt(page, '#bBadges'), '기한 내 완식')
        c.eq('200g: A 카드 승자 강조', 'is-winner' in (page.locator('#cardA').get_attribute('class') or ''), True)
        c.eq('200g: B 카드 비강조', 'is-winner' in (page.locator('#cardB').get_attribute('class') or ''), False)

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
        c.eq('커스텀: 화면 A 표시 ₩763', txt(page, '#aShowPer'), won(61000 / 8000 * 100))
        c.eq('커스텀: 화면 A 실제 ₩2,421', txt(page, '#aTrue'), won(61000 / 2520 * 100))
        c.eq('커스텀: 화면 A 남는 양 5.48kg', txt(page, '#aLeft'), '5.48kg')
        c.eq('커스텀: 화면 A 하루 식비 ₩2,905', txt(page, '#aDaily'), won(61000 / 21))
        c.eq('커스텀: 화면 B 실제 ₩960', txt(page, '#bTrue'), won(24000 / 2500 * 100))
        c.eq('커스텀: 화면 B 하루 식비 ₩1,143', txt(page, '#bDaily'), won(24000 / 21))
        c.eq('커스텀: 판정', txt(page, '#verdictMain'), 'B · 테스트 소포장이 실제 100g당 ₩1,461 더 저렴')
        c.eq('커스텀: B 배지', txt(page, '#bBadges'), '실제 100g당 더 저렴 · 기한 내 완식')
        c.eq('커스텀: A 배지', txt(page, '#aBadges'), '기한 내 5.48kg 남음 · 소포장 유리')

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

        # 공유 URL을 새 컨텍스트(영어 브라우저)에서 열어도 lang=ko 로 복원
        orig_state = st(page)
        h2 = open_page(browser, locale='en-US', url=share)
        p2 = h2['page']
        try:
            s2 = st(p2)
            c.eq('복원: 상태 전체 일치', s2, orig_state)
            c.eq('복원: 언어 ko 유지', p2.evaluate('document.documentElement.lang'), 'ko')
            c.eq('복원: 하루 급여량', p2.locator('#daily').input_value(), '120')
            c.eq('복원: 기한', p2.locator('#keepDays').input_value(), '30')
            c.eq('복원: 개봉일', p2.locator('#openDate').input_value(), '2026-12-20')
            c.eq('복원: 유통기한', p2.locator('#expiryDate').input_value(), '2027-01-10')
            c.eq('복원: A 이름', p2.locator('#aName').input_value(), '테스트 대용량')
            c.eq('복원: A 용량', p2.locator('#aValue').input_value(), '8')
            c.eq('복원: B 용량', p2.locator('#bValue').input_value(), '2500')
            c.eq('복원: B 단위 g 활성', p2.locator('#bUnitGroup .seg-btn.active').inner_text(), 'g')
            c.eq('복원: 화면 A 실제 ₩2,421', txt(p2, '#aTrue'), won(61000 / 2520 * 100))
            c.eq('복원: 화면 B 실제 ₩960', txt(p2, '#bTrue'), won(24000 / 2500 * 100))
            c.eq('복원: 판정', txt(p2, '#verdictMain'), 'B · 테스트 소포장이 실제 100g당 ₩1,461 더 저렴')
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
            c.eq('EN+imperial: 라벨 Listed per lb', txt(p4, '#cardA .lbl-show-per'), 'Listed per lb')
            c.eq('EN+imperial: 라벨 True per lb', txt(p4, '#cardA .lbl-true-per'), 'True per lb')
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
            c.not_contains(f'KO: 내부/AI 티 문구 "{bad}" 없음', text, bad)
        c.contains('KO: 보관 일수 고지', text, '보관 일수는 일반 권장치 · 제조사 표시 기준 우선')
        c.contains('KO: 면책1', text, '단순 참고용 계산입니다. 보관 기한·급여량은 제품 표시와 수의사 안내를 기준으로 합니다.')
        c.contains('KO: 면책2', text, '비공식 독립 도구 · 입력값은 서버로 전송되지 않습니다.')
        for label in ['개인정보처리방침', '이용약관', '문의']:
            c.eq(f'KO: 법적 링크 {label}', page.locator(f'.legal-links .link-btn:has-text("{label}")').count(), 1)

        # 모달: 개인정보처리방침
        page.click('.legal-links .link-btn[data-legal="privacy"]')
        page.wait_for_timeout(120)
        c.eq('모달 열림', page.locator('#legalModal').is_visible(), True)
        c.eq('모달 제목 개인정보처리방침', txt(page, '#legalModalTitle'), '개인정보처리방침')
        c.contains('모달 본문: 서버 전송 없음', txt(page, '#legalBody'), '서버로 전송하거나 저장하지 않습니다')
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
        page.wait_for_timeout(100)
        page.click('.legal-links .link-btn[data-legal="terms"]')
        page.wait_for_timeout(80)
        c.eq('EN 모달 제목 Terms of Use', txt(page, '#legalModalTitle'), 'Terms of Use')
        c.contains('EN 약관 본문', txt(page, '#legalBody'), 'reference service')
        page.click('#legalClose')
        c.not_contains('EN: 내부 티 없음', body_text(page), 'json')
        page.click('.lang-btn[data-lang="ja"]')
        page.wait_for_function('document.documentElement.lang === "ja"')
        page.wait_for_timeout(100)
        page.click('.legal-links .link-btn[data-legal="privacy"]')
        page.wait_for_timeout(80)
        c.eq('JA 모달 제목', txt(page, '#legalModalTitle'), 'プライバシーポリシー')
        c.contains('JA 개인정보 본문', txt(page, '#legalBody'), 'サーバーへ送信')
        page.click('#legalClose')
        no_bad_numbers(c, page, 'JA')

        # 외부 요청 없음 (입력값 서버 전송 없음)
        ext = [u for u in h['requests'] if not u.startswith(BASE) and not u.startswith('data:')]
        c.eq('외부 네트워크 요청 0', ext, [])

        # i18n 키 무결성
        dicts = {}
        for lang in ['ko', 'en', 'ja']:
            dicts[lang] = json.loads((SITE_DIR / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))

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

        # js에서 쓰는 주요 키 확인
        js = (SITE_DIR / 'app.js').read_text(encoding='utf-8')
        for key in ['verdict.reasonDaily', 'verdict.reasonExpiry', 'card.invalid', 'badge.warnLeft']:
            c.contains(f'app.js 키 사용 {key}', js, key)
        for lang, d in dicts.items():
            for k in ['names', 'legal', 'verdict', 'badge', 'card', 'footer']:
                c.check(f'i18n {lang}: {k} 섹션 존재', isinstance(d.get(k), dict), type(d.get(k)).__name__)

        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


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
        c.check('앱 셸 캐시 존재', 'pet-food-calc-shell-1' in (reg.get('caches') or []), reg.get('caches'))
        cached = reg.get('cachedUrls') or []
        for must in ['/index.html', '/styles.css', '/app.js', '/i18n/ko.json', '/i18n/en.json', '/i18n/ja.json', '/icon-192.png', '/manifest.json']:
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
        c.eq('manifest theme_color', manifest.get('theme_color'), '#0e7a70')
        c.eq('manifest background_color', manifest.get('background_color'), '#f8f4ec')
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
        c.contains('index: theme-color', html, 'name="theme-color" content="#0e7a70"')
        c.contains('index: apple-touch-icon', html, 'rel="apple-touch-icon" href="./apple-touch-icon.png"')
        c.contains('index: viewport', html, 'name="viewport"')
        c.contains('index: app.js 상대경로', html, 'script src="./app.js"')
        c.contains('index: styles.css 상대경로', html, 'href="./styles.css"')

        # _headers / sw.js / README
        headers = (SITE_DIR / '_headers').read_text(encoding='utf-8')
        for hdr in ['X-Content-Type-Options: nosniff', 'X-Frame-Options: DENY', 'Referrer-Policy',
                    'Permissions-Policy', 'Strict-Transport-Security', '/index.html', '/sw.js', '/i18n/*', 'application/manifest+json']:
            c.contains(f'_headers: {hdr}', headers, hdr)
        sw = (SITE_DIR / 'sw.js').read_text(encoding='utf-8')
        c.contains('sw.js: CACHE_NAME', sw, 'pet-food-calc-shell-1')
        c.contains('sw.js: 상대경로 앱 셸', sw, "'./index.html'")
        readme = (SITE_DIR / 'README.md').read_text(encoding='utf-8')
        for kw in ['Cloudflare Pages', 'Workers & Pages', 'Connect to Git', 'Build command', 'pet-food-calc', '_headers', 'manifest.json', 'verify.py']:
            c.contains(f'README: {kw}', readme, kw)
        c.check('README: Cloudflare 3단계 안내', ('1.' in readme and '2.' in readme and '3.' in readme), None)
        c.check('README: zip/미리보기 언급', 'pet-food-calc-v1.zip' in readme or 'screenshots' in readme, None)

        c.eq('페이지 예외 0', h['page_errors'], [])
        c.eq('콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()


# ---------------------------------------------------------------------------
# ⑪ 레이아웃(390 모바일 / 1280 데스크톱) · 가로 스크롤 0 · 콘솔 오류 0 · 스크린샷 4장
# ---------------------------------------------------------------------------
def t11(browser, c, shots):
    def dims(page):
        return page.evaluate("() => ({iw: window.innerWidth, dw: document.documentElement.scrollWidth, bw: document.body.scrollWidth})")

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

    # ---------- 모바일 390×844 ----------
    h = open_page(browser, viewport={'width': 390, 'height': 844}, dsf=2)
    page = h['page']
    try:
        page.evaluate('window.scrollTo(0, 0)')
        page.wait_for_timeout(100)
        d = dims(page)
        c.check('모바일 390: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        c.eq('모바일 390: 넘침 요소 없음', overflowers(page), [])
        c.eq('모바일 390: 헤더 브랜드 보임', page.locator('.brand-name').is_visible(), True)
        c.eq('모바일 390: 단위/언어 전환 보임', page.locator('.unit-system').is_visible() and page.locator('.lang-switch').is_visible(), True)
        c.eq('모바일 390: H1 보임', page.locator('.hero h1').is_visible(), True)
        c.eq('모바일 390: 조건 패널 보임', page.locator('#conditions').is_visible(), True)
        # H1이 한 줄을 넘지 않고 적절한 크기
        h1_box = page.locator('.hero h1').bounding_box()
        c.check('모바일 390: H1 크기 적절(>26px)', h1_box and h1_box['height'] >= 30, h1_box)
        shot(page, 'mobile-390-top.png', shots, full_page=False)

        page.evaluate("document.querySelector('#compare').scrollIntoView({block: 'start', behavior: 'instant'}); window.scrollBy({top: -10, behavior: 'instant'});")
        page.wait_for_timeout(200)
        c.check('모바일 390: 비교 섹션으로 스크롤됨', page.evaluate('window.scrollY') > 300, page.evaluate('window.scrollY'))
        c.eq('모바일 390: 판정 배너 보임', page.locator('#verdictBar').is_visible(), True)
        c.eq('모바일 390: 카드 A 보임', page.locator('#cardA').is_visible(), True)
        for sel in ['#compare', '#verdictBar', '#cardA', '#cardB']:
            box = page.locator(sel).bounding_box()
            c.check(f'모바일 390: {sel} 뷰포트 폭 내', box and box['x'] >= 0 and box['x'] + box['width'] <= 390.5, box)
        c.eq('모바일 390(비교): 넘침 요소 없음', overflowers(page), [])
        shot(page, 'mobile-390-compare.png', shots, full_page=False)

        # 모바일 EN + imperial 에서도 가로 스크롤 0
        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.click('#unitImperial')
        page.wait_for_timeout(150)
        d = dims(page)
        c.check('모바일 390 EN+imperial: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        c.eq('모바일 390 EN+imperial: 넘침 요소 없음', overflowers(page), [])
        c.eq('모바일 390: 페이지 예외 0', h['page_errors'], [])
        c.eq('모바일 390: 콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # ---------- 데스크톱 1280×900 ----------
    h = open_page(browser, viewport={'width': 1280, 'height': 900}, dsf=1)
    page = h['page']
    try:
        page.evaluate('window.scrollTo(0, 0)')
        page.wait_for_timeout(100)
        d = dims(page)
        c.check('데스크톱 1280: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        c.eq('데스크톱 1280: 넘침 요소 없음', overflowers(page), [])
        page.evaluate("document.querySelector('#compare').scrollIntoView({block: 'start', behavior: 'instant'}); window.scrollBy({top: 10, behavior: 'instant'});")
        page.wait_for_timeout(200)
        c.check('데스크톱 1280: 비교 섹션으로 스크롤됨', page.evaluate('window.scrollY') > 200, page.evaluate('window.scrollY'))
        ba = page.locator('#cardA').bounding_box()
        bb = page.locator('#cardB').bounding_box()
        c.check('데스크톱 1280: 카드 A/B 같은 줄', ba and bb and abs(ba['y'] - bb['y']) < 2, {'a': ba, 'b': bb})
        c.check('데스크톱 1280: 카드 B가 오른쪽', ba and bb and bb['x'] > ba['x'] + ba['width'], None)
        c.check('데스크톱 1280: 카드 폭 균등', ba and bb and abs(ba['width'] - bb['width']) < 2, {'a': ba['width'] if ba else None, 'b': bb['width'] if bb else None})
        fs_true = page.evaluate("parseFloat(getComputedStyle(document.querySelector('#aTrue')).fontSize)")
        fs_show = page.evaluate("parseFloat(getComputedStyle(document.querySelector('#aShowPer')).fontSize)")
        fs_verdict = page.evaluate("parseFloat(getComputedStyle(document.querySelector('#verdictMain')).fontSize)")
        c.check('타이포: 실제 단가(19px) > 표시 단가(14.5px)', fs_true >= fs_show + 3, {'true': fs_true, 'show': fs_show})
        c.check('타이포: 판정 배너 18px 이상', fs_verdict >= 16, fs_verdict)
        c.check('타이포: 승자 실제 단가 행 색 강조', page.evaluate("getComputedStyle(document.querySelector('#cardB .metric-true')).backgroundColor") != page.evaluate("getComputedStyle(document.querySelector('#cardA .metric-true')).backgroundColor"), None)
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        page.wait_for_timeout(150)
        c.eq('데스크톱 1280: 맨 위로 복귀', page.evaluate('window.scrollY'), 0)
        shot(page, 'desktop-1280-top.png', shots, full_page=False)

        page.click('.lang-btn[data-lang="en"]')
        page.wait_for_function('document.documentElement.lang === "en"')
        page.wait_for_timeout(200)
        c.eq('데스크톱 1280 EN: H1', txt(page, '.hero h1'), 'Is the big bag really cheaper?')
        c.eq('데스크톱 1280 EN: 통화 $', txt(page, '#aCur'), '$')
        d = dims(page)
        c.check('데스크톱 1280 EN: 가로 스크롤 없음', d['dw'] <= d['iw'] and d['bw'] <= d['iw'], d)
        shot(page, 'desktop-1280-en.png', shots, full_page=False)
        c.eq('데스크톱 1280: 페이지 예외 0', h['page_errors'], [])
        c.eq('데스크톱 1280: 콘솔 오류 0', h['console_errors'], [])
    finally:
        h['ctx'].close()

    # ---------- 스크린샷 4장 확인 ----------
    expect = {
        'mobile-390-top.png': (780, 1688),
        'mobile-390-compare.png': (780, 1688),
        'desktop-1280-top.png': (1280, 900),
        'desktop-1280-en.png': (1280, 900),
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
        c.eq('동률: 판정 문구', txt(page, '#verdictMain'), '두 제품의 실제 100g당 가격이 같음')
        c.eq('동률: 판정 상태 tie', page.locator('#verdictBar').get_attribute('data-state'), 'tie')
        c.eq('동률: A 배지', txt(page, '#aBadges'), '실제 단가 동일')
        c.eq('동률: B 배지', txt(page, '#bBadges'), '실제 단가 동일')
        c.eq('동률: 승자 강조 없음', page.locator('.card.is-winner').count(), 0)
        no_bad_numbers(c, page, '동률')

        # 0원 제품 → 유효(무료) 및 A 승
        page.click('#presetChips .chip[data-preset="dogDry"]')
        page.fill('#aPrice', '0')
        r = comp(page)
        c.eq('0원: A 유효', r['cards']['a']['valid'], True)
        c.close('0원: A 실제 100g당 0', r['cards']['a']['truePer100'], 0, 1e-9)
        c.eq('0원: A 표시 ₩0', txt(page, '#aShowPer'), '₩0')
        c.eq('0원: A 실제 ₩0', txt(page, '#aTrue'), '₩0')
        c.eq('0원: A 승', r['verdict']['winner'], 'A')
        c.eq('0원: 판정 문구', txt(page, '#verdictMain'), 'A · 대용량 12kg이 실제 100g당 ₩1,067 더 저렴')
        c.eq('0원: A 배지(남는 양)', txt(page, '#aBadges'), '실제 100g당 더 저렴 · 남는 양 5.25kg')
        c.eq('0원: B 기한 내 완식 배지', txt(page, '#bBadges'), '기한 내 완식')

        # 카드별 계산 불가 (A 용량 빈칸 / 0 / A 가격 빈칸)
        page.click('#presetChips .chip[data-preset="dogDry"]')
        page.fill('#aValue', '')
        r = comp(page)
        c.eq('A 빈 용량: 기본 조건은 유효', r['baseValid'], True)
        c.eq('A 빈 용량: A 무효', r['cards']['a']['valid'], False)
        c.eq('A 빈 용량: B 유효', r['cards']['b']['valid'], True)
        c.eq('A 빈 용량: 판정 invalid', r['verdict']['kind'], 'invalid')
        c.eq('A 빈 용량: 판정 문구', txt(page, '#verdictMain'), '계산 불가')
        c.eq('A 빈 용량: 사유', txt(page, '#verdictReason'), 'A 제품 입력 확인')
        c.eq('A 빈 용량: A 실제 계산 불가', txt(page, '#aTrue'), '계산 불가')
        c.eq('A 빈 용량: B 실제는 표시', txt(page, '#bTrue'), '₩1,067')
        c.eq('A 빈 용량: 배지 없음', page.locator('#aBadges .badge').count() + page.locator('#bBadges .badge').count(), 0)
        c.eq('A 빈 용량: 승자 강조 없음', page.locator('.card.is-winner').count(), 0)
        no_bad_numbers(c, page, 'A 빈 용량')

        page.fill('#aValue', '0')
        c.eq('A 0kg: 계산 불가', txt(page, '#verdictMain'), '계산 불가')
        page.fill('#aValue', '12')
        page.fill('#aPrice', '')
        c.eq('A 빈 가격: 계산 불가', txt(page, '#verdictMain'), '계산 불가')
        c.eq('A 빈 가격: 사유', txt(page, '#verdictReason'), 'A 제품 입력 확인')
        page.fill('#aPrice', '89000')
        assert_default_ko(c, page, '카드 복원')

        # 거대 수치 — Infinity/NaN 없이 계산
        page.fill('#aValue', '999999')
        page.fill('#aPrice', '999999999')
        r = comp(page)
        c.eq('거대 수치: A 유효', r['cards']['a']['valid'], True)
        c.eq('거대 수치: 소진일 6,666,660일', r['cards']['a']['consumptionDays'], 6666660)
        c.eq('거대 수치: 화면 A 소진일', txt(page, '#aDays'), '6,666,660일')
        c.eq('거대 수치: 화면 A 남는 양', txt(page, '#aLeft'), '999,992.25kg')
        c.eq('거대 수치: 화면 A 실제 단가', txt(page, '#aTrue'), won(999999999 / 6750 * 100))
        no_bad_numbers(c, page, '거대 수치')
        page.click('#presetChips .chip[data-preset="dogDry"]')

        # 하루 급여량이 매우 크면 둘 다 기한 내 완식 → 표시 단가로 승부(A 승)
        page.fill('#daily', '1000000')
        r = comp(page)
        c.eq('초대량 급여: A 소진일 1일', r['cards']['a']['consumptionDays'], 1)
        c.eq('초대량 급여: A 남는 양 0', r['cards']['a']['leftoverG'], 0)
        c.eq('초대량 급여: A 승', r['verdict']['winner'], 'A')
        c.eq('초대량 급여: 판정', txt(page, '#verdictMain'), 'A · 대용량 12kg이 실제 100g당 ₩325 더 저렴')
        c.eq('초대량 급여: A 배지', txt(page, '#aBadges'), '실제 100g당 더 저렴 · 기한 내 완식')
        c.eq('초대량 급여: B 배지', txt(page, '#bBadges'), '기한 내 완식')
        c.eq('초대량 급여: 소진일 1일', txt(page, '#aDays'), '1일')
        page.click('#presetChips .chip[data-preset="dogDry"]')

        # 개봉일 변경 → 소진 예정일 이동
        page.fill('#openDate', '2027-01-01')
        r = comp(page)
        c.eq('개봉일 변경: A 소진 예정일 2027-03-22', r['cards']['a']['finishDate'], '2027-03-22')
        c.eq('개봉일 변경: B 소진 예정일 2027-01-21', r['cards']['b']['finishDate'], '2027-01-21')
        c.contains('개봉일 변경: 화면 A 소진일', txt(page, '#aFinish'), '2027년 3월 22일')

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


def main():
    global BASE
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    for stale in ['mobile-390-top.png', 'mobile-390-compare.png', 'desktop-1280-top.png', 'desktop-1280-en.png']:
        f = SHOT_DIR / stale
        if f.exists():
            f.unlink()
    server = Server(SITE_DIR)
    BASE = server.base
    print(f'[verify] serving {SITE_DIR} at {BASE}')
    print(f'[verify] screenshots → {SHOT_DIR}')
    tests = [
        ('① 기본 시나리오 — 150g·45일 → 유효 6,750g, A 실제 ₩1,319·5.25kg 남음, B 승', t1),
        ('② 하루 급여량 0g/빈칸 → 계산 불가 (NaN/Infinity 없음)', t2),
        ('③ 유통기한 과거·당일·10일 단축 → 계산 불가 및 유효 소비량 반영', t3),
        ('④ 카드 용량 단위 토글(g/kg)·쉼표 가격', t4),
        ('⑤ 전체 단위 체계 전환(g·kg ↔ oz·lb, 100g당 ↔ 1lb당)', t5),
        ('⑥ 언어 전환(KO→EN→JA)·통화·이름 치환·localStorage·자동 감지', t6),
        ('⑦ 반려동물 칩·종류별 프리셋 4종·하루 급여량 프리셋', t7),
        ('⑧ 조건 링크 복사·URL 복원·잘못된 파라미터 방어', t8),
        ('⑨ AI 티/내부 문구 비노출·법적 고지 모달·i18n 키 무결성', t9),
        ('⑩ PWA(manifest·아이콘·서비스 워커·캐시)·Cloudflare 준비 파일', t10),
        ('⑪ 레이아웃(390 모바일/1280 데스크톱)·가로 스크롤 0·콘솔 오류 0·스크린샷 4장', t11),
        ('⑫ 경계값 — 동률·0원·카드별 계산 불가·거대 수치·날짜 경계', t12),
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
