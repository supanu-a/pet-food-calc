#!/usr/bin/env python3
"""배포 전 점검 (공용, 표준 라이브러리만 사용).

사용법
  python3 ops/predeploy_check.py .                       # 로컬 폴더(배포할 커밋) 점검
  python3 ops/predeploy_check.py https://example.pages.dev/   # 공개 주소 점검
  python3 ops/predeploy_check.py . --config ops/predeploy.json --json report.json

확인 항목 (페이지마다)
  canonical      <link rel="canonical"> 1개, https 절대주소, 기대 주소와 일치
  og             og:title·og:description·og:url·og:type 존재, og:url == canonical
  og:image       og:image 존재 (설정의 optional에 넣으면 '경고'로만 표시)
  description    <meta name="description"> 존재·비어 있지 않음
사이트 전체
  sitemap        sitemap.xml 존재·XML 파싱·대표 주소 포함·모든 loc가 대표 주소 아래·(로컬) 파일 존재
  robots         robots.txt 존재·Sitemap: 줄이 대표 sitemap 주소와 일치
  404            (로컬) 404.html 존재 / (주소) 없는 주소가 HTTP 404
  privacy        privacy.html 존재·canonical 일치·첫 페이지에서 링크(<a> 또는 <link rel="privacy-policy">)
  layout         390px·1280px 가로 넘침 — Playwright와 브라우저가 있을 때만, 없으면 '건너뜀'

결과는 통과 / 실패 / 경고 / 건너뜀 으로 따로 표시합니다.
실패가 하나라도 있으면 종료 코드 1. 경고·건너뜀은 종료 코드에 영향이 없습니다.

설정 파일(ops/predeploy.json, 선택)
  {
    "canonical_base": "https://example.pages.dev/",   # 대표 주소 (로컬 점검 때 필수)
    "pages": ["", "ko/"],                              # 점검할 경로. 없으면 sitemap의 loc 전부
    "optional": ["og:image", "privacy"],               # 실패해도 '경고'로만 표시할 항목
    "skip": ["404"]                                    # 아예 건너뛸 항목
  }
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import socket
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

PASS, FAIL, WARN, SKIP = "통과", "실패", "경고", "건너뜀"
UA = "predeploy-check/1.0 (+static site check)"
TIMEOUT = 15


# ---------------------------------------------------------------- HTML 파싱
class HeadParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonicals: list[str] = []
        self.meta: dict[str, list[str]] = {}
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonicals.append(a.get("href", "").strip())
        elif tag == "link" and "privacy-policy" in a.get("rel", "").lower().split():
            self.links.append(a.get("href", "").strip())
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").strip().lower()
            if key:
                self.meta.setdefault(key, []).append(a.get("content", "").strip())
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"].strip())


def parse_html(text: str) -> HeadParser:
    p = HeadParser()
    p.feed(text)
    return p


# ---------------------------------------------------------------- 가져오기
class Source:
    """로컬 폴더 또는 공개 주소에서 경로별 내용을 가져온다."""

    def __init__(self, target: str, base: str):
        self.is_url = target.startswith(("http://", "https://"))
        self.root = None if self.is_url else os.path.abspath(target)
        self.base = base if base.endswith("/") else base + "/"
        self.fetch_base = (target if target.endswith("/") else target + "/") if self.is_url else None

    def local_file(self, rel: str) -> str | None:
        rel = urllib.parse.unquote(rel.split("?")[0].split("#")[0]).lstrip("/")
        path = os.path.join(self.root, rel)
        if rel == "" or rel.endswith("/") or os.path.isdir(path):
            path = os.path.join(path, "index.html")
        # Cloudflare Pages·GitHub Pages는 /foo 요청에 foo.html을 보여 준다.
        if not os.path.isfile(path) and rel and os.path.isfile(path + ".html"):
            path += ".html"
        return path if os.path.isfile(path) else None

    def get(self, rel: str) -> tuple[int, str]:
        """(상태 코드, 본문). 로컬은 파일이 있으면 200, 없으면 404."""
        if not self.is_url:
            f = self.local_file(rel)
            if not f:
                return 404, ""
            with open(f, encoding="utf-8", errors="replace") as fh:
                return 200, fh.read()
        url = urllib.parse.urljoin(self.fetch_base, rel)
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            return e.code, ""
        except Exception as e:  # 네트워크 오류
            return -1, f"{type(e).__name__}: {e}"


def rel_from_url(url: str, base: str) -> str | None:
    """대표 주소 아래 주소면 상대 경로, 아니면 None."""
    if not url.startswith(base):
        return None
    return url[len(base):]


# ---------------------------------------------------------------- 결과 모음
class Report:
    def __init__(self, optional: set[str]):
        self.items: list[dict] = []
        self.optional = optional

    def add(self, check: str, status: str, msg: str, page: str | None = None):
        if status == FAIL and check in self.optional:
            status = WARN
        self.items.append({"check": check, "page": page, "status": status, "message": msg})

    def counts(self):
        c = {PASS: 0, FAIL: 0, WARN: 0, SKIP: 0}
        for i in self.items:
            c[i["status"]] += 1
        return c


# ---------------------------------------------------------------- 페이지 점검
def check_page(src: Source, rel: str, rep: Report, skip: set[str]):
    page = "/" + rel
    status, body = src.get(rel)
    if status != 200:
        rep.add("page", FAIL, f"페이지를 열 수 없음 (상태 {status}) {body[:80]}", page)
        return
    h = parse_html(body)
    expected = src.base + rel

    if "canonical" not in skip:
        if len(h.canonicals) != 1:
            rep.add("canonical", FAIL, f"canonical {len(h.canonicals)}개 (1개여야 함)", page)
        else:
            c = h.canonicals[0]
            if not c.startswith("https://"):
                rep.add("canonical", FAIL, f"https 절대주소가 아님: {c}", page)
            elif c != expected:
                rep.add("canonical", FAIL, f"기대 {expected} / 실제 {c}", page)
            else:
                rep.add("canonical", PASS, c, page)

    if "og" not in skip:
        need = ["og:title", "og:description", "og:url", "og:type"]
        missing = [k for k in need if not any(h.meta.get(k, []))]
        og_url = (h.meta.get("og:url") or [""])[0]
        canon = h.canonicals[0] if h.canonicals else ""
        if missing:
            rep.add("og", FAIL, "없음: " + ", ".join(missing), page)
        elif canon and og_url != canon:
            rep.add("og", FAIL, f"og:url({og_url}) ≠ canonical({canon})", page)
        else:
            rep.add("og", PASS, "og:title·description·url·type 있음, og:url = canonical", page)

    if "og:image" not in skip:
        img = (h.meta.get("og:image") or [""])[0]
        if not img:
            rep.add("og:image", FAIL, "og:image 없음", page)
        elif not img.startswith("https://"):
            rep.add("og:image", FAIL, f"https 절대주소가 아님: {img}", page)
        else:
            rep.add("og:image", PASS, img, page)

    if "description" not in skip:
        d = (h.meta.get("description") or [""])[0]
        if not d:
            rep.add("description", FAIL, "meta description 없음 또는 비어 있음", page)
        else:
            rep.add("description", PASS, f"{len(d)}자", page)
    return h


# ---------------------------------------------------------------- 사이트 점검
def check_sitemap(src: Source, rep: Report) -> list[str]:
    status, body = src.get("sitemap.xml")
    if status != 200:
        rep.add("sitemap", FAIL, f"sitemap.xml 없음 (상태 {status})")
        return []
    try:
        root = ET.fromstring(body.encode("utf-8"))
    except ET.ParseError as e:
        rep.add("sitemap", FAIL, f"XML 파싱 오류: {e}")
        return []
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    locs = [(e.text or "").strip() for e in root.iter(ns + "loc")]
    problems = []
    if src.base not in locs:
        problems.append(f"대표 주소 {src.base} 없음")
    rels = []
    for loc in locs:
        r = rel_from_url(loc, src.base)
        if r is None:
            problems.append(f"대표 주소 밖: {loc}")
            continue
        rels.append(r)
        if not src.is_url and src.local_file(r) is None:
            problems.append(f"파일 없음: {loc}")
    if problems:
        rep.add("sitemap", FAIL, "; ".join(problems))
    else:
        rep.add("sitemap", PASS, f"URL {len(locs)}개, 모두 대표 주소 아래")
    return rels


def check_robots(src: Source, rep: Report):
    status, body = src.get("robots.txt")
    if status != 200:
        rep.add("robots", FAIL, f"robots.txt 없음 (상태 {status})")
        return
    want = src.base + "sitemap.xml"
    lines = [l.split(":", 1)[1].strip() for l in body.splitlines() if l.lower().startswith("sitemap:")]
    if want in lines:
        rep.add("robots", PASS, f"Sitemap: {want}")
    else:
        rep.add("robots", FAIL, f"Sitemap 줄 기대 {want} / 실제 {lines or '없음'}")


def check_404(src: Source, rep: Report):
    if not src.is_url:
        if os.path.isfile(os.path.join(src.root, "404.html")):
            rep.add("404", PASS, "404.html 있음")
        else:
            rep.add("404", FAIL, "404.html 없음 (Cloudflare Pages는 없는 주소에 첫 페이지를 200으로, GitHub Pages는 기본 404 화면을 보여 줌)")
        return
    status, _ = src.get("__predeploy_check_not_found__/")
    if status == 404:
        rep.add("404", PASS, "없는 주소가 HTTP 404")
    else:
        rep.add("404", FAIL, f"없는 주소가 HTTP {status} (404여야 함)")


def check_privacy(src: Source, rep: Report, index_links: list[str]):
    status, body = src.get("privacy.html")
    if status != 200:
        rep.add("privacy", FAIL, f"privacy.html 없음 (상태 {status})")
        return
    h = parse_html(body)
    probs = []
    want = src.base + "privacy"  # Pages는 /privacy.html을 /privacy로 308 이동시킨다
    if h.canonicals and h.canonicals[0] != want:
        probs.append(f"canonical {h.canonicals[0]} ≠ {want}")
    linked = any(urllib.parse.urlparse(l).path.rstrip("/").endswith("privacy.html") or
                 urllib.parse.urlparse(l).path.rstrip("/").endswith("/privacy") for l in index_links)
    if not linked:
        probs.append("첫 페이지에서 privacy.html 링크 없음")
    if probs:
        rep.add("privacy", FAIL, "; ".join(probs))
    else:
        rep.add("privacy", PASS, "privacy.html 있음·canonical 일치·첫 페이지에서 링크")


# ---------------------------------------------------------------- 레이아웃(선택)
class _CleanUrlHandler(http.server.SimpleHTTPRequestHandler):
    """공개 호스팅처럼 /foo 요청에 foo.html을 보여 준다."""

    def translate_path(self, path):
        p = super().translate_path(path)
        return p + ".html" if not os.path.exists(p) and os.path.isfile(p + ".html") else p

    def log_message(self, *args):
        pass


def _serve(root: str):
    handler = functools.partial(_CleanUrlHandler, directory=root)
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{port}/"


def check_layout(src: Source, rels: list[str], rep: Report):
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except Exception:
        rep.add("layout", SKIP, "Playwright 없음 — 390/1280px 가로 넘침 검사 건너뜀")
        return
    httpd = None
    base = src.fetch_base
    if not src.is_url:
        httpd, base = _serve(src.root)
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                rep.add("layout", SKIP, f"브라우저 실행 불가 — 건너뜀 ({str(e).splitlines()[0][:100]})")
                return
            for width in (390, 1280):
                ctx = browser.new_context(viewport={"width": width, "height": 844 if width == 390 else 800})
                pg = ctx.new_page()
                for rel in rels:
                    try:
                        pg.goto(urllib.parse.urljoin(base, rel), wait_until="load", timeout=20000)
                        pg.wait_for_timeout(300)
                        sw, iw = pg.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
                        if sw > iw:
                            rep.add("layout", FAIL, f"{width}px 가로 넘침 {sw - iw}px", "/" + rel)
                        else:
                            rep.add("layout", PASS, f"{width}px 가로 넘침 없음", "/" + rel)
                    except Exception as e:
                        rep.add("layout", FAIL, f"{width}px 열기 실패: {str(e)[:100]}", "/" + rel)
                ctx.close()
            browser.close()
    finally:
        if httpd:
            httpd.shutdown()


# ---------------------------------------------------------------- 실행
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="배포 전 점검 (canonical·OG·description·sitemap·404·privacy·가로 넘침)")
    ap.add_argument("target", help="로컬 폴더 경로 또는 https:// 공개 주소")
    ap.add_argument("--config", help="설정 JSON (기본: <폴더>/ops/predeploy.json 이 있으면 사용)")
    ap.add_argument("--base", help="대표 주소(canonical 기준). 설정의 canonical_base보다 우선")
    ap.add_argument("--json", help="결과를 JSON 파일로도 저장")
    ap.add_argument("--no-layout", action="store_true", help="가로 넘침 검사 건너뛰기")
    args = ap.parse_args(argv)

    is_url = args.target.startswith(("http://", "https://"))
    cfg_path = args.config
    if not cfg_path and not is_url:
        guess = os.path.join(args.target, "ops", "predeploy.json")
        cfg_path = guess if os.path.isfile(guess) else None
    cfg = {}
    if cfg_path:
        with open(cfg_path, encoding="utf-8") as fh:
            cfg = json.load(fh)

    base = args.base or cfg.get("canonical_base") or (args.target if is_url else None)
    if not base:
        print("대표 주소가 필요해요: --base https://... 또는 ops/predeploy.json의 canonical_base", file=sys.stderr)
        return 2
    if not base.endswith("/"):
        base += "/"
    skip = set(cfg.get("skip", []))
    if args.no_layout:
        skip.add("layout")
    rep = Report(set(cfg.get("optional", [])))
    src = Source(args.target, base)

    sitemap_rels = check_sitemap(src, rep) if "sitemap" not in skip else []
    rels = cfg.get("pages") or sitemap_rels or [""]
    index_links: list[str] = []
    for rel in rels:
        h = check_page(src, rel, rep, skip)
        if rel == "" and h:
            index_links = h.links
    if "robots" not in skip:
        check_robots(src, rep)
    if "404" not in skip:
        check_404(src, rep)
    if "privacy" not in skip:
        check_privacy(src, rep, index_links)
    if "layout" in skip:
        rep.add("layout", SKIP, "설정으로 건너뜀")
    else:
        check_layout(src, rels, rep)

    print(f"배포 전 점검 — {args.target}  (대표 주소 {base})")
    for i in rep.items:
        where = f" {i['page']}" if i["page"] else ""
        print(f"[{i['status']}] {i['check']}{where} — {i['message']}")
    c = rep.counts()
    print(f"\n합계: 통과 {c[PASS]} · 실패 {c[FAIL]} · 경고 {c[WARN]} · 건너뜀 {c[SKIP]}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"target": args.target, "base": base, "counts": c, "items": rep.items},
                      fh, ensure_ascii=False, indent=2)
    return 1 if c[FAIL] else 0


if __name__ == "__main__":
    sys.exit(main())
