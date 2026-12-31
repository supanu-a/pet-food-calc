/* 사료·간식 계산기 — app.js
 * 개봉 후 소진일 · 남는 양 · 버림 반영 실제 단가 비교 (A vs B)
 * 2스텝 UI: 입력(1 / 2) → 확인 → 결과(2 / 2) → 다시 입력.
 * 계산 상태는 브라우저 안에서만 계산된다. 비교값은 주소(URL)에 담기며 자세한 내용은 privacy.html 참고.
 */
(() => {
  'use strict';

  /* ---------- 상수 ---------- */
  const LANGS = ['ko', 'en', 'ja'];
  const LOCALE = { ko: 'ko-KR', en: 'en-US', ja: 'ja-JP' };
  const OG_LOCALE = { ko: 'ko_KR', en: 'en_US', ja: 'ja_JP' };
  const CURRENCY = { ko: 'KRW', en: 'USD', ja: 'JPY' };
  const CURRENCY_DIGITS = { KRW: 0, JPY: 0, USD: 2 };
  const GRAM = { g: 1, kg: 1000, oz: 28.349523125, lb: 453.59237 };
  const LB = 453.59237;
  const DAY_MS = 86400000;
  const WASTE_EPS = 0.05; // g — 이보다 적게 남으면 완식으로 본다
  const STORAGE_LANG = 'pfc.lang';
  const STORAGE_INPUTS = 'pfc.inputs';
  const NAME_MAX = 40;
  const LOAD_ERROR_FALLBACK = '페이지를 불러오지 못했습니다. 새로고침해 주세요.';

  const PRESETS = {
    dogDry: {
      pet: 'dog', keep: 45, daily: 150,
      a: { nameKey: 'dogDryA', grams: 12000, price: { ko: 89000, en: 64, ja: 9800 } },
      b: { nameKey: 'dogDryB', grams: 3000, price: { ko: 32000, en: 23, ja: 3500 } },
    },
    catDry: {
      pet: 'cat', keep: 60, daily: 70,
      a: { nameKey: 'catDryA', grams: 10000, price: { ko: 79000, en: 43, ja: 8700 } },
      b: { nameKey: 'catDryB', grams: 2000, price: { ko: 22000, en: 12, ja: 2400 } },
    },
    treat: {
      pet: 'dog', keep: 30, daily: 20,
      a: { nameKey: 'treatA', grams: 1000, price: { ko: 29000, en: 16, ja: 3200 } },
      b: { nameKey: 'treatB', grams: 200, price: { ko: 8900, en: 5, ja: 980 } },
    },
    wetCan: {
      pet: 'cat', keep: 3, daily: 170,
      a: { nameKey: 'wetA', grams: 2040, price: { ko: 54000, en: 30, ja: 5900 } },
      b: { nameKey: 'wetB', grams: 510, price: { ko: 16500, en: 9, ja: 1800 } },
    },
  };

  // 언어 전환 시 직접 입력한 가격을 환산할 때 쓰는 참고 환율 (1 USD = 1,380 KRW, 1 JPY = 9.3 KRW)
  const KRW_PER = { KRW: 1, USD: 1380, JPY: 9.3 };
  const PRICE_ROUND = { KRW: 100, JPY: 10 };

  function presetPrice(card, lang) {
    const p = card && card.price;
    if (p && Number.isFinite(p[lang])) return p[lang];
    return p && p.ko;
  }

  function convertCurrency(value, fromCur, toCur) {
    if (!Number.isFinite(value)) return value;
    if (fromCur === toCur) return value;
    const raw = (value * KRW_PER[fromCur]) / KRW_PER[toCur];
    const step = PRICE_ROUND[toCur];
    if (step) return Math.max(0, Math.round(raw / step) * step);
    return Math.max(0, Math.round(raw * 100) / 100);
  }

  /* ---------- 상태 ---------- */
  const dictCache = {};
  let dict = null;
  let todayFromQuery = null;
  let legalTab = 'privacy';
  let toastTimer = null;
  let copiedTimer = null;

  const state = {
    lang: 'ko',
    unitSystem: 'metric',
    pet: 'dog',
    daily: 150,
    keep: 45,
    open: '',
    expiry: '',
    a: { name: '', grams: 12000, price: 89000, unit: 'kg' },
    b: { name: '', grams: 3000, price: 32000, unit: 'kg' },
    preset: 'dogDry',
  };

  /* ---------- DOM ---------- */
  const $ = (sel) => document.querySelector(sel);
  const els = {
    loadError: $('#loadError'),
    daily: $('#daily'),
    keep: $('#keepDays'),
    open: $('#openDate'),
    expiry: $('#expiryDate'),
    an: $('#aName'),
    av: $('#aValue'),
    ap: $('#aPrice'),
    aCur: $('#aCur'),
    bn: $('#bName'),
    bv: $('#bValue'),
    bp: $('#bPrice'),
    bCur: $('#bCur'),
    cardA: $('#cardA'),
    cardB: $('#cardB'),
    aWho: $('#aWho'),
    bWho: $('#bWho'),
    aBadges: $('#aBadges'),
    bBadges: $('#bBadges'),
    aLine: $('#aLine'),
    bLine: $('#bLine'),
    aDetailName: $('#aDetailName'),
    bDetailName: $('#bDetailName'),
    verdictBar: $('#verdictBar'),
    resultLabel: $('#resultLabel'),
    resultBig: $('#resultBig'),
    verdictMain: $('#verdictMain'),
    verdictReason: $('#verdictReason'),
    copyBtn: $('#copyLinkBtn'),
    legalModal: $('#legalModal'),
    legalTitle: $('#legalModalTitle'),
    legalBody: $('#legalBody'),
    legalClose: $('#legalClose'),
    toast: $('#toast'),
    stepInput: $('#stepInput'),
    stepResult: $('#stepResult'),
    stepTag: $('#stepTag'),
    amountForm: $('#amountForm'),
    confirmBtn: $('#confirmBtn'),
    backBtn: $('#backBtn'),
  };

  /* ---------- 유틸 ---------- */
  function getT(key, vars) {
    let node = dict;
    for (const part of String(key).split('.')) {
      node = node && node[part];
      if (node == null) return key;
    }
    if (typeof node !== 'string') return key;
    if (!vars) return node;
    return node.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
  }

  function parseNumber(str) {
    if (typeof str !== 'string') return NaN;
    const cleaned = str.replace(/,/g, '').replace(/\s+/g, '').replace(/[^0-9.\-]/g, '');
    if (cleaned === '' || cleaned === '-' || cleaned === '.' || cleaned === '-.') return NaN;
    const n = Number(cleaned);
    return Number.isFinite(n) ? n : NaN;
  }

  // Dots 경계값 수정 (2026-12-31): 입력칸 문자열은 허용 형식만 숫자로 읽는다.
  // 지수표기(1e3)·문자 혼입·음수·잘못된 쉼표·자릿수 초과를 문자를 지워 다른 수로 바꾸지 않고
  // 오류로 표시한 뒤 재입력을 요청한다.
  const RE_STRICT_DEC = /^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$/;
  const RE_STRICT_INT = /^(?:\d{1,3}(?:,\d{3})+|\d+)$/;
  const inputErrors = {};
  function parseStrict(raw, opts) {
    opts = opts || {};
    const s = String(raw == null ? '' : raw).trim();
    if (s === '') return { ok: true, empty: true, value: null };
    if (s.charAt(0) === '-') return { ok: false, code: 'negative' };
    if (s.charAt(0) === '+') return { ok: false, code: 'format' };
    if (opts.integer ? !RE_STRICT_INT.test(s) : !RE_STRICT_DEC.test(s)) {
      if (opts.integer && RE_STRICT_DEC.test(s)) return { ok: false, code: 'int' };
      return { ok: false, code: 'format' };
    }
    const plain = s.replace(/,/g, '');
    const intLen = plain.split('.')[0].replace(/^0+(?=\d)/, '').length;
    if (intLen > (opts.maxIntDigits || 6)) return { ok: false, code: 'long' };
    const n = Number(plain);
    if (!Number.isFinite(n)) return { ok: false, code: 'range' };
    if (opts.integer && Math.floor(n) !== n) return { ok: false, code: 'int' };
    if (opts.min != null && n < opts.min) return { ok: false, code: 'negative' };
    return { ok: true, empty: false, value: n };
  }
  function fieldLabel(key) {
    if (key === 'daily') return getT('daily.label');
    if (key === 'keep') return getT('keep.short');
    if (key === 'aValue' || key === 'aPrice') return 'A ' + getT(key === 'aPrice' ? 'card.price' : 'card.capacity');
    if (key === 'bValue' || key === 'bPrice') return 'B ' + getT(key === 'bPrice' ? 'card.price' : 'card.capacity');
    return '';
  }
  function errText(code, key) {
    return getT('inputErr.' + code, { field: fieldLabel(key) });
  }
  function clearAllInputErrors() { Object.keys(inputErrors).forEach((k) => delete inputErrors[k]); }
  function hasCompareErrors() {
    return ['daily', 'keep', 'aValue', 'bValue', 'aPrice', 'bPrice'].some((k) => !!inputErrors[k]);
  }
  function renderInputErrors() {
    const box = $('#inputError');
    if (!box) return;
    const keys = ['daily', 'keep', 'aValue', 'bValue', 'aPrice', 'bPrice'];
    ['daily', 'keepDays', 'aValue', 'aPrice', 'bValue', 'bPrice'].forEach((id) => { const el = document.getElementById(id); if (el) el.removeAttribute('aria-invalid'); });
    const bad = keys.filter((k) => !!inputErrors[k]);
    if (!bad.length) { box.hidden = true; box.textContent = ''; return; }
    box.textContent = bad.map((k) => errText(inputErrors[k], k)).join(' · ');
    box.hidden = false;
    const elMap = { daily: 'daily', keep: 'keepDays', aValue: 'aValue', aPrice: 'aPrice', bValue: 'bValue', bPrice: 'bPrice' };
    bad.forEach((k) => { const el = document.getElementById(elMap[k]); if (el) el.setAttribute('aria-invalid', 'true'); });
  }

  function parseYMD(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || '');
    if (!m) return null;
    const y = Number(m[1]);
    const mo = Number(m[2]);
    const d = Number(m[3]);
    const ms = Date.UTC(y, mo - 1, d);
    const dt = new Date(ms);
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return null;
    return ms;
  }

  function msToYMD(ms) {
    const d = new Date(ms);
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}`;
  }

  function localTodayStr() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }

  function trimNumber(v, digits) {
    const r = Number(v.toFixed(digits));
    return String(r);
  }

  function numToInput(n) {
    if (!Number.isFinite(n)) return '';
    return String(Math.round(n * 1e6) / 1e6);
  }

  function fmtPriceInput(n) {
    if (!Number.isFinite(n)) return '';
    return new Intl.NumberFormat(LOCALE[state.lang], {
      maximumFractionDigits: 2,
    }).format(n);
  }

  function numParam(n) {
    if (!Number.isFinite(n)) return '';
    return String(Math.round(n * 1000) / 1000);
  }

  function fmtMoney(v) {
    if (v == null || !Number.isFinite(v)) return '';
    const cur = CURRENCY[state.lang];
    const digits = CURRENCY_DIGITS[cur];
    return new Intl.NumberFormat(LOCALE[state.lang], {
      style: 'currency',
      currency: cur,
      currencyDisplay: 'narrowSymbol',
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(v);
  }

  function currencySymbol() {
    const cur = CURRENCY[state.lang];
    try {
      const parts = new Intl.NumberFormat(LOCALE[state.lang], {
        style: 'currency',
        currency: cur,
        currencyDisplay: 'narrowSymbol',
      }).formatToParts(1);
      const p = parts.find((x) => x.type === 'currency');
      return p ? p.value : cur;
    } catch (e) {
      return cur;
    }
  }

  function fmtNum(v, maxFrac) {
    return new Intl.NumberFormat(LOCALE[state.lang], {
      maximumFractionDigits: maxFrac == null ? 2 : maxFrac,
    }).format(v);
  }

  function fmtWeight(grams) {
    if (!Number.isFinite(grams)) return '';
    if (state.unitSystem === 'imperial') {
      if (grams >= LB) return fmtNum(grams / LB, 2) + 'lb';
      return fmtNum(grams / GRAM.oz, 2) + 'oz';
    }
    if (grams >= 1000) return fmtNum(grams / 1000, 2) + 'kg';
    return fmtNum(grams, 1) + 'g';
  }

  function fmtDate(ms) {
    return new Intl.DateTimeFormat(LOCALE[state.lang], {
      year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC',
    }).format(new Date(ms));
  }

  function bestUnit(grams, system) {
    if (system === 'imperial') {
      return Number.isFinite(grams) && grams >= LB ? 'lb' : 'oz';
    }
    return Number.isFinite(grams) && grams >= 1000 ? 'kg' : 'g';
  }

  function capacityInputValue(card) {
    if (!Number.isFinite(card.grams)) return '';
    const unit = GRAM[card.unit] ? card.unit : bestUnit(card.grams, state.unitSystem);
    return trimNumber(card.grams / GRAM[unit], 2);
  }

  /* ---------- 계산 ---------- */
  function computeCard(card, ctx) {
    const gramsOk = Number.isFinite(card.grams) && card.grams > 0;
    const priceOk = Number.isFinite(card.price) && card.price >= 0;
    if (!ctx.baseValid || !gramsOk || !priceOk) {
      return { valid: false };
    }
    const consumptionDays = Math.ceil(card.grams / ctx.daily);
    const capacityInValidDays = ctx.daily * ctx.validDays;
    const leftoverG = Math.max(0, card.grams - capacityInValidDays);
    const effectiveG = Math.min(card.grams, capacityInValidDays);
    const displayPer100 = (card.price / card.grams) * 100;
    const truePer100 = effectiveG > 0 ? (card.price / effectiveG) * 100 : null;
    const days = Math.min(consumptionDays, ctx.validDays);
    const dailyCost = days > 0 ? card.price / days : null;
    const finishMs = ctx.openMs + consumptionDays * DAY_MS;
    const valid = truePer100 !== null && dailyCost !== null
      && Number.isFinite(truePer100) && Number.isFinite(dailyCost) && Number.isFinite(finishMs);
    return {
      valid,
      consumptionDays,
      leftoverG,
      effectiveG,
      displayPer100,
      truePer100,
      days,
      dailyCost,
      finishMs: valid ? finishMs : null,
      finishDate: valid ? msToYMD(finishMs) : null,
    };
  }

  function compute() {
    const errors = [];
    const dailyOk = Number.isFinite(state.daily) && state.daily > 0;
    if (!dailyOk) errors.push(inputErrors.daily ? 'dailyFormat' : 'daily');
    const keepOk = Number.isFinite(state.keep) && state.keep >= 1;
    if (!keepOk) errors.push(inputErrors.keep ? 'keepFormat' : 'keep');
    const openMs = parseYMD(state.open);
    if (openMs === null) errors.push('open');
    let expiryDays = Infinity;
    if (state.expiry) {
      const expMs = parseYMD(state.expiry);
      if (expMs === null) {
        errors.push('expiry');
      } else if (openMs !== null) {
        const d = Math.round((expMs - openMs) / DAY_MS);
        if (!(d > 0)) errors.push('expiry');
        else expiryDays = d;
      }
    }
    const baseValid = errors.length === 0;
    const validDays = baseValid ? Math.min(state.keep, expiryDays) : 0;
    const ctx = { baseValid, daily: dailyOk ? state.daily : 0, validDays, openMs };

    const cardA = computeCard(state.a, ctx);
    const cardB = computeCard(state.b, ctx);

    let verdict;
    if (!baseValid) {
      const map = {
        daily: 'verdict.reasonDaily',
        dailyFormat: 'verdict.reasonDailyFormat',
        keep: 'verdict.reasonKeep',
        keepFormat: 'verdict.reasonKeepFormat',
        open: 'verdict.reasonOpen',
        expiry: 'verdict.reasonExpiry',
      };
      verdict = { kind: 'invalid', reasonKey: map[errors[0]] || null, reasonVars: null };
    } else if (!cardA.valid || !cardB.valid) {
      const letter = !cardA.valid ? 'A' : 'B';
      const pre = letter === 'A' ? 'a' : 'b';
      const hasFmt = !!inputErrors[pre + 'Value'] || !!inputErrors[pre + 'Price'];
      verdict = { kind: 'invalid', reasonKey: hasFmt ? 'verdict.reasonCardFormat' : 'verdict.reasonCard', reasonVars: { letter } };
    } else {
      const diff = Math.abs(cardA.truePer100 - cardB.truePer100);
      if (!(diff >= 0.005)) {
        verdict = { kind: 'tie' };
      } else {
        verdict = { kind: cardA.truePer100 < cardB.truePer100 ? 'a' : 'b', diff };
      }
    }

    return {
      baseValid,
      errors,
      validDays: baseValid ? validDays : null,
      cards: { a: cardA, b: cardB },
      verdict,
    };
  }

  /* ---------- 렌더 ---------- */
  function makeBadge(text, cls) {
    const span = document.createElement('span');
    span.className = 'badge ' + cls;
    span.textContent = text;
    return span;
  }

  function unitShort() {
    return getT(state.unitSystem === 'imperial' ? 'unitShort.imperial' : 'unitShort.metric');
  }

  function toDisplayPerUnit(per100) {
    return state.unitSystem === 'imperial' ? per100 * (LB / 100) : per100;
  }

  function setText(id, text) {
    const node = document.getElementById(id);
    if (node) node.textContent = text;
  }

  function syncDatePlaceholders() {
    const iso = state.lang !== 'en';
    [els.open, els.expiry].forEach((input) => {
      const wrap = input && input.closest('.date-wrap');
      if (!wrap) return;
      const hasValue = !!input.value;
      wrap.classList.toggle('has-value', hasValue);
      wrap.classList.toggle('iso', iso);
      const ph = wrap.querySelector('.date-ph');
      if (ph) {
        ph.textContent = hasValue ? input.value : 'YYYY-MM-DD';
        ph.dataset.empty = hasValue ? 'false' : 'true';
      }
    });
  }

  function renderResultCard(key, card, res) {
    const letter = key === 'a' ? 'A' : 'B';
    const cardEl = key === 'a' ? els.cardA : els.cardB;
    const badgesEl = key === 'a' ? els.aBadges : els.bBadges;
    const lineEl = key === 'a' ? els.aLine : els.bLine;
    const whoEl = key === 'a' ? els.aWho : els.bWho;
    const nameEl = key === 'a' ? els.aDetailName : els.bDetailName;
    const prefix = key + '';
    badgesEl.textContent = '';
    cardEl.classList.remove('is-winner', 'is-loser', 'is-off');
    whoEl.textContent = getT('rcard.who', { letter });
    if (nameEl) nameEl.textContent = String(state[key].name || '').trim();

    if (!card.valid) {
      const inv = getT('card.invalid');
      cardEl.classList.add('is-off');
      lineEl.textContent = inv;
      setText(prefix + 'ShowPer', inv);
      setText(prefix + 'Days', inv);
      setText(prefix + 'Finish', '');
      setText(prefix + 'Left', inv);
      setText(prefix + 'True', inv);
      setText(prefix + 'Daily', inv);
      return;
    }

    const hasWaste = card.leftoverG > WASTE_EPS;
    const trueText = fmtMoney(toDisplayPerUnit(card.truePer100));
    const showText = fmtMoney(toDisplayPerUnit(card.displayPer100));
    const leftText = getT('rcard.left', { w: fmtWeight(card.leftoverG) });
    const finishText = getT('card.finished');

    setText(prefix + 'ShowPer', showText);
    // 기한 안에 다 못 먹으면 '소진일'이 아니라 필요한 일수와 기한 초과를 보여 준다.
    const over = hasWaste && card.consumptionDays > res.validDays;
    setText(prefix + 'Days', getT(over ? 'card.overDays' : 'card.daysUnit', { n: fmtNum(card.consumptionDays, 0) }));
    setText(prefix + 'Finish', over
      ? getT('card.overLimit', { v: fmtNum(res.validDays, 2) })
      : getT('card.finishOn', { date: fmtDate(card.finishMs) }));
    setText(prefix + 'Left', hasWaste ? fmtWeight(card.leftoverG) : finishText);
    setText(prefix + 'True', trueText);
    setText(prefix + 'Daily', fmtMoney(card.dailyCost));

    const v = res.verdict;
    let role = 'none';
    if (v.kind === 'a' || v.kind === 'b') role = v.kind === key ? 'winner' : 'loser';
    else if (v.kind === 'tie') role = 'tie';

    const showLine = getT('rcard.showTrue', { unit: unitShort(), show: showText, real: trueText });
    const priceText = getT('rcard.price', { unit: unitShort(), price: trueText });

    if (role === 'winner') {
      cardEl.classList.add('is-winner');
      if (hasWaste) {
        badgesEl.appendChild(makeBadge(leftText, 'badge-on-green'));
        lineEl.textContent = leftText + ' · ' + priceText;
      } else {
        lineEl.textContent = finishText + ' · ' + priceText;
      }
    } else if (role === 'loser') {
      cardEl.classList.add('is-loser');
      if (hasWaste) badgesEl.appendChild(makeBadge(leftText, 'badge-carrot'));
      else badgesEl.appendChild(makeBadge(finishText, 'badge-soft'));
      lineEl.textContent = showLine;
    } else if (role === 'tie') {
      cardEl.classList.add('is-tie');
      badgesEl.appendChild(makeBadge(getT('badge.tie'), 'badge-soft'));
      if (hasWaste) badgesEl.appendChild(makeBadge(leftText, 'badge-carrot'));
      lineEl.textContent = showLine;
    } else {
      cardEl.classList.add('is-off');
      lineEl.textContent = showLine;
    }
  }

  function renderVerdict(res) {
    const v = res.verdict;
    const unit = unitShort();
    const big = els.resultBig;
    big.classList.remove('big-word');
    els.verdictBar.dataset.state = 'win';

    if (v.kind === 'invalid') {
      els.verdictBar.dataset.state = 'invalid';
      els.resultLabel.hidden = true;
      els.resultLabel.textContent = '';
      big.classList.add('big-word');
      big.textContent = getT('verdict.invalid');
      els.verdictMain.hidden = true;
      els.verdictMain.textContent = '';
      if (v.reasonKey) {
        els.verdictReason.textContent = getT(v.reasonKey, v.reasonVars || {});
        els.verdictReason.hidden = false;
      } else {
        els.verdictReason.hidden = true;
        els.verdictReason.textContent = '';
      }
      return;
    }

    els.resultLabel.hidden = false;
    if (v.kind === 'tie') {
      els.verdictBar.dataset.state = 'tie';
      els.resultLabel.textContent = getT('result.per', { letter: 'A · B', unit });
      big.textContent = fmtMoney(toDisplayPerUnit(res.cards.a.truePer100));
      els.verdictMain.hidden = false;
      els.verdictMain.textContent = getT('verdict.tie', { unit });
      els.verdictReason.hidden = true;
      els.verdictReason.textContent = '';
      return;
    }

    const winner = v.kind === 'a' ? 'a' : 'b';
    const letter = winner.toUpperCase();
    const loser = winner === 'a' ? 'B' : 'A';
    els.verdictBar.dataset.state = 'win';
    els.resultLabel.textContent = getT('result.per', { letter, unit });
    big.textContent = fmtMoney(toDisplayPerUnit(res.cards[winner].truePer100));
    els.verdictMain.hidden = false;
    els.verdictMain.textContent = getT('verdict.diff', {
      loser,
      unit,
      diff: fmtMoney(toDisplayPerUnit(v.diff)),
    });
    els.verdictReason.hidden = true;
    els.verdictReason.textContent = '';
  }

  function updateUnitButtons(key) {
    const units = state.unitSystem === 'imperial' ? ['lb', 'oz'] : ['kg', 'g'];
    const buttons = document.querySelectorAll(`#${key}UnitGroup .seg-btn`);
    buttons.forEach((btn, i) => {
      const u = units[i];
      btn.dataset.unit = u;
      btn.textContent = u;
      const on = state[key].unit === u;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function renderChips() {
    document.querySelectorAll('#petChips .chip').forEach((btn) => {
      const on = btn.dataset.pet === state.pet;
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    document.querySelectorAll('#presetChips .chip').forEach((btn) => {
      const on = btn.dataset.preset === state.preset;
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    document.querySelectorAll('#dailyPresets button').forEach((btn) => {
      const on = Number.isFinite(state.daily) && Number(btn.dataset.daily) === state.daily;
      btn.classList.toggle('on', on);
    });
    document.querySelectorAll('.unit-system .seg-btn').forEach((btn) => {
      const on = btn.dataset.system === state.unitSystem;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    document.querySelectorAll('.lang-btn').forEach((btn) => {
      const on = btn.dataset.lang === state.lang;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function autosizeOne(el) {
    if (!el) return;
    const len = Math.max(1, String(el.value || '').length);
    el.style.width = (len + 0.35) + 'ch';
  }

  function autosizeTrow() {
    autosizeOne(els.daily);
    autosizeOne(els.keep);
  }

  function fitBig() {
    const el = els.resultBig;
    if (!el || els.stepResult.hidden) return;
    el.style.fontSize = '';
    let size = parseFloat(getComputedStyle(el).fontSize) || 54;
    let guard = 0;
    while (el.scrollWidth > el.clientWidth + 1 && size > 24 && guard < 40) {
      size -= 2;
      el.style.fontSize = size + 'px';
      guard += 1;
    }
  }

  function render(opts) {
    const res = compute();
    syncDatePlaceholders();
    const showKey = state.unitSystem === 'imperial' ? 'card.showPerLb' : 'card.showPer100';
    const trueKey = state.unitSystem === 'imperial' ? 'card.truePerLb' : 'card.truePer100';
    document.querySelectorAll('.lbl-show-per').forEach((n) => { n.textContent = getT(showKey); });
    document.querySelectorAll('.lbl-true-per').forEach((n) => { n.textContent = getT(trueKey); });

    const sym = currencySymbol();
    els.aCur.textContent = sym;
    els.bCur.textContent = sym;

    updateUnitButtons('a');
    updateUnitButtons('b');

    els.an.setAttribute('aria-label', getT('card.nameAria', { letter: 'A' }));
    els.bn.setAttribute('aria-label', getT('card.nameAria', { letter: 'B' }));
    $('#aUnitGroup').setAttribute('aria-label', getT('card.unitAria', { letter: 'A' }));
    $('#bUnitGroup').setAttribute('aria-label', getT('card.unitAria', { letter: 'B' }));

    renderResultCard('a', res.cards.a, res);
    renderResultCard('b', res.cards.b, res);
    renderVerdict(res);
    renderChips();
    renderInputErrors();
    autosizeTrow();
    if (window.FeedUI) {
      window.FeedUI.render({
        lang: state.lang, locale: LOCALE[state.lang], unitSystem: state.unitSystem, pet: state.pet, daily: state.daily,
      });
    }
    if (!els.stepResult.hidden) fitBig();
    syncUrl();
    if (!opts || opts.persist !== false) persistInputs();
  }

  function syncInputs() {
    els.daily.value = numToInput(state.daily);
    els.keep.value = numToInput(state.keep);
    els.open.value = state.open || '';
    els.expiry.value = state.expiry || '';
    syncDatePlaceholders();
    els.an.value = state.a.name;
    els.av.value = capacityInputValue(state.a);
    els.ap.value = fmtPriceInput(state.a.price);
    els.bn.value = state.b.name;
    els.bv.value = capacityInputValue(state.b);
    els.bp.value = fmtPriceInput(state.b.price);
    autosizeTrow();
  }

  /* ---------- 스텝 전환 ---------- */
  function setStep(step, opts) {
    const options = opts || {};
    const isResult = step === 'result';
    const wasResult = !els.stepResult.hidden;
    els.stepInput.hidden = isResult;
    els.stepResult.hidden = !isResult;
    els.stepTag.textContent = isResult ? '2 / 2' : '1 / 2';
    document.body.dataset.step = isResult ? 'result' : 'input';
    if (isResult) {
      render({ persist: false });
      fitBig();
      try { els.stepResult.focus({ preventScroll: true }); } catch (e) { /* noop */ }
    }
    try { window.scrollTo(0, 0); } catch (e) { /* noop */ }
    if (!options.fromHistory && isResult && !wasResult) {
      // 모바일 뒤로가기(2 / 2 → 1 / 2 수정 동선)를 위해 결과 화면을 히스토리에 올린다.
      try { history.pushState({ pfcStep: 'result' }, '', buildShareUrl({ includeToday: true })); } catch (e) { /* noop */ }
    }
  }

  /* ---------- 입력값 localStorage ---------- */
  function persistInputs() {
    try {
      localStorage.setItem(STORAGE_INPUTS, JSON.stringify({
        unitSystem: state.unitSystem,
        pet: state.pet,
        daily: Number.isFinite(state.daily) ? state.daily : null,
        keep: Number.isFinite(state.keep) ? state.keep : null,
        open: state.open,
        expiry: state.expiry,
        preset: state.preset,
        a: {
          name: state.a.name,
          grams: Number.isFinite(state.a.grams) ? state.a.grams : null,
          price: Number.isFinite(state.a.price) ? state.a.price : null,
          unit: state.a.unit,
        },
        b: {
          name: state.b.name,
          grams: Number.isFinite(state.b.grams) ? state.b.grams : null,
          price: Number.isFinite(state.b.price) ? state.b.price : null,
          unit: state.b.unit,
        },
        feed: window.FeedUI ? window.FeedUI.serialize() : undefined,
      }));
    } catch (e) { /* 저장소 차단 시 무시 */ }
  }

  function restoreInputs() {
    clearAllInputErrors();
    let raw = null;
    try { raw = localStorage.getItem(STORAGE_INPUTS); } catch (e) { raw = null; }
    if (!raw) return false;
    let d;
    try { d = JSON.parse(raw); } catch (e) { return false; }
    if (!d || typeof d !== 'object') return false;
    if (window.FeedUI) window.FeedUI.restore(d.feed);
    if (d.unitSystem === 'metric' || d.unitSystem === 'imperial') state.unitSystem = d.unitSystem;
    if (d.pet === 'dog' || d.pet === 'cat') state.pet = d.pet;
    if (Number.isFinite(d.daily) && d.daily > 0) state.daily = d.daily;
    if (Number.isFinite(d.keep) && d.keep >= 1) state.keep = d.keep;
    if (typeof d.open === 'string' && parseYMD(d.open) !== null) state.open = d.open;
    if (typeof d.expiry === 'string' && (d.expiry === '' || parseYMD(d.expiry) !== null)) state.expiry = d.expiry;
    const allowed = state.unitSystem === 'imperial' ? ['lb', 'oz'] : ['kg', 'g'];
    for (const k of ['a', 'b']) {
      const s = d[k];
      if (!s || typeof s !== 'object') continue;
      if (typeof s.name === 'string') state[k].name = s.name.slice(0, NAME_MAX);
      if (Number.isFinite(s.grams) && s.grams > 0) state[k].grams = s.grams;
      if (Number.isFinite(s.price) && s.price >= 0) state[k].price = s.price;
      state[k].unit = allowed.includes(s.unit) ? s.unit : bestUnit(state[k].grams, state.unitSystem);
    }
    state.preset = (typeof d.preset === 'string' && PRESETS[d.preset]) ? d.preset : detectPreset();
    return true;
  }

  /* ---------- 다국어 ---------- */
  async function loadDict(lang) {
    if (dictCache[lang]) return dictCache[lang];
    const res = await fetch('./i18n/' + lang + '.json', { cache: 'no-cache' });
    if (!res.ok) throw new Error('i18n load failed: ' + lang);
    const data = await res.json();
    dictCache[lang] = data;
    return data;
  }

  function setMeta(selector, content) {
    const node = document.head.querySelector(selector);
    if (node) node.setAttribute('content', content);
  }

  function applyStaticTexts() {
    document.documentElement.lang = state.lang;
    document.title = getT('meta.title');
    setMeta('meta[name="description"]', getT('meta.description'));
    setMeta('meta[property="og:title"]', getT('meta.title'));
    setMeta('meta[property="og:description"]', getT('meta.description'));
    setMeta('meta[property="og:locale"]', OG_LOCALE[state.lang] || 'ko_KR');
    setMeta('meta[property="og:site_name"]', getT('brand'));
    setMeta('meta[name="twitter:title"]', getT('meta.title'));
    setMeta('meta[name="twitter:description"]', getT('meta.description'));
    document.querySelectorAll('[data-i18n]').forEach((n) => {
      n.textContent = getT(n.dataset.i18n);
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach((n) => {
      n.setAttribute('placeholder', getT(n.dataset.i18nPlaceholder));
    });
    document.querySelectorAll('[data-i18n-aria]').forEach((n) => {
      n.setAttribute('aria-label', getT(n.dataset.i18nAria));
    });
    const legalLinks = document.querySelector('.legal-links');
    if (legalLinks) legalLinks.setAttribute('aria-label', getT('legalAria'));
  }

  function findNameKey(sourceDict, name) {
    if (!sourceDict || !sourceDict.names) return null;
    for (const k of Object.keys(sourceDict.names)) {
      if (sourceDict.names[k] === name) return k;
    }
    return null;
  }

  async function setLanguage(lang, opts) {
    if (!LANGS.includes(lang)) return;
    const options = opts || {};
    if (state.lang === lang && dict) {
      if (options.persist) persistLang(lang);
      return;
    }
    let newDict;
    try {
      newDict = await loadDict(lang);
    } catch (e) {
      return;
    }
    const oldLang = state.lang;
    if (dict && newDict) {
      for (const key of ['a', 'b']) {
        const nameKey = findNameKey(dict, state[key].name);
        if (nameKey && newDict.names && typeof newDict.names[nameKey] === 'string') {
          state[key].name = newDict.names[nameKey];
        }
      }
    }
    if (oldLang !== lang) convertPricesForLanguage(oldLang, lang);
    state.lang = lang;
    dict = newDict;
    if (options.persist !== false) persistLang(lang);
    applyStaticTexts();
    renderLegal();
    syncInputs();
    render({ persist: false });
  }

  // 언어를 바꾸면 통화도 함께 바뀐다 (ko=KRW · en=USD · ja=JPY).
  // 프리셋 기본 가격이면 새 언어의 프리셋 가격으로, 직접 입력한 가격이면 참고 환율로 환산한다.
  function convertPricesForLanguage(oldLang, newLang) {
    const oldCur = CURRENCY[oldLang];
    const newCur = CURRENCY[newLang];
    if (!oldCur || !newCur || oldCur === newCur) return;
    for (const key of Object.keys(PRESETS)) {
      const p = PRESETS[key];
      if (state.a.price === presetPrice(p.a, oldLang) && state.b.price === presetPrice(p.b, oldLang)) {
        state.a.price = presetPrice(p.a, newLang);
        state.b.price = presetPrice(p.b, newLang);
        return;
      }
    }
    state.a.price = convertCurrency(state.a.price, oldCur, newCur);
    state.b.price = convertCurrency(state.b.price, oldCur, newCur);
  }

  function persistLang(lang) {
    try { localStorage.setItem(STORAGE_LANG, lang); } catch (e) { /* 저장소 차단 시 무시 */ }
  }

  /* ---------- 법적 고지 모달 ---------- */
  function renderLegal() {
    if (!dict) return;
    els.legalTitle.textContent = getT('legal.' + legalTab + 'Title');
    document.querySelectorAll('.modal-tab').forEach((tab) => {
      const on = tab.dataset.legal === legalTab;
      tab.classList.toggle('active', on);
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    els.legalBody.textContent = '';
    const bodyText = getT('legal.' + legalTab + 'Body');
    bodyText.split('\n').forEach((line) => {
      const p = document.createElement('p');
      const trimmed = line.trim();
      if (/^https?:\/\//.test(trimmed)) {
        const a = document.createElement('a');
        a.href = trimmed;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        a.textContent = trimmed;
        p.appendChild(a);
      } else {
        p.textContent = line;
      }
      els.legalBody.appendChild(p);
    });
  }

  function openLegal(tab) {
    if (tab) legalTab = tab;
    renderLegal();
    els.legalModal.hidden = false;
    document.body.style.overflow = 'hidden';
    try { els.legalClose.focus(); } catch (e) { /* noop */ }
  }

  function closeLegal() {
    els.legalModal.hidden = true;
    document.body.style.overflow = '';
  }

  /* ---------- 프리셋 ---------- */
  function detectPreset() {
    for (const key of Object.keys(PRESETS)) {
      const p = PRESETS[key];
      const same = state.pet === p.pet
        && state.keep === p.keep
        && state.daily === p.daily
        && state.a.grams === p.a.grams && state.a.price === presetPrice(p.a, state.lang)
        && state.b.grams === p.b.grams && state.b.price === presetPrice(p.b, state.lang);
      if (same) return key;
    }
    return null;
  }

  function applyPreset(key) {
    const p = PRESETS[key];
    if (!p) return;
    if (window.FeedUI) window.FeedUI.release();
    clearAllInputErrors();
    state.preset = key;
    state.pet = p.pet;
    state.keep = p.keep;
    state.daily = p.daily;
    state.a.name = getT('names.' + p.a.nameKey);
    state.a.grams = p.a.grams;
    state.a.price = presetPrice(p.a, state.lang);
    state.a.unit = bestUnit(p.a.grams, state.unitSystem);
    state.b.name = getT('names.' + p.b.nameKey);
    state.b.grams = p.b.grams;
    state.b.price = presetPrice(p.b, state.lang);
    state.b.unit = bestUnit(p.b.grams, state.unitSystem);
    syncInputs();
    render();
  }

  function selectPet(pet) {
    if (pet !== 'dog' && pet !== 'cat') return;
    clearAllInputErrors();
    state.pet = pet;
    state.keep = pet === 'dog' ? 45 : 60;
    const activePreset = state.preset ? PRESETS[state.preset] : null;
    if (!(activePreset && activePreset.pet === pet && activePreset.keep === state.keep)) {
      state.preset = null;
    }
    els.keep.value = numToInput(state.keep);
    render();
  }

  /* ---------- 단위 ---------- */
  function setUnitSystem(sys) {
    if (sys !== 'metric' && sys !== 'imperial') return;
    if (state.unitSystem === sys) return;
    state.unitSystem = sys;
    delete inputErrors.aValue; delete inputErrors.bValue;
    for (const key of ['a', 'b']) {
      const card = state[key];
      card.unit = bestUnit(card.grams, sys);
      (key === 'a' ? els.av : els.bv).value = capacityInputValue(card);
    }
    render();
  }

  /* ---------- URL 공유 ---------- */
  function buildShareUrl(opts) {
    const options = opts || {};
    const params = new URLSearchParams();
    params.set('lang', state.lang);
    params.set('u', state.unitSystem);
    params.set('pet', state.pet);
    params.set('feed', numParam(state.daily));
    params.set('open', state.open || '');
    params.set('keep', numParam(state.keep));
    if (state.expiry) params.set('exp', state.expiry);
    params.set('an', state.a.name);
    params.set('ag', numParam(state.a.grams));
    params.set('ap', numParam(state.a.price));
    params.set('au', state.a.unit);
    params.set('bn', state.b.name);
    params.set('bg', numParam(state.b.grams));
    params.set('bp', numParam(state.b.price));
    params.set('bu', state.b.unit);
    if (options.includeToday && todayFromQuery) params.set('today', todayFromQuery);
    return location.origin + location.pathname + '?' + params.toString();
  }

  function syncUrl() {
    try {
      history.replaceState(history.state, '', buildShareUrl({ includeToday: true }));
    } catch (e) { /* noop */ }
  }

  function applyQueryState(qs) {
    clearAllInputErrors();
    let touched = false;
    const u = qs.get('u');
    if (u === 'metric' || u === 'imperial') { state.unitSystem = u; touched = true; }
    const pet = qs.get('pet');
    if (pet === 'dog' || pet === 'cat') { state.pet = pet; touched = true; }
    if (qs.has('feed')) {
      const v = parseNumber(qs.get('feed') || '');
      if (Number.isFinite(v) && v > 0) { state.daily = v; touched = true; }
    }
    if (qs.has('keep')) {
      const v = parseNumber(qs.get('keep') || '');
      if (Number.isFinite(v) && v >= 1) { state.keep = v; touched = true; }
    }
    if (qs.has('open')) {
      const v = qs.get('open') || '';
      if (parseYMD(v) !== null) { state.open = v; touched = true; }
    }
    if (qs.has('exp')) {
      const v = qs.get('exp') || '';
      if (parseYMD(v) !== null) { state.expiry = v; touched = true; }
    }
    const cards = [
      { key: 'a', pre: 'a' },
      { key: 'b', pre: 'b' },
    ];
    for (const c of cards) {
      const pre = c.pre;
      if (qs.has(pre + 'n')) {
        state[c.key].name = (qs.get(pre + 'n') || '').slice(0, NAME_MAX);
        touched = true;
      }
      if (qs.has(pre + 'g')) {
        const v = parseNumber(qs.get(pre + 'g') || '');
        if (Number.isFinite(v) && v > 0) { state[c.key].grams = v; touched = true; }
      }
      if (qs.has(pre + 'p')) {
        const v = parseNumber(qs.get(pre + 'p') || '');
        if (Number.isFinite(v) && v >= 0) { state[c.key].price = v; touched = true; }
      }
      const allowed = state.unitSystem === 'imperial' ? ['lb', 'oz'] : ['kg', 'g'];
      const au = qs.get(pre + 'u');
      state[c.key].unit = allowed.includes(au) ? au : bestUnit(state[c.key].grams, state.unitSystem);
    }
    if (touched) state.preset = detectPreset();
  }

  /* ---------- 링크 복사 / 토스트 ---------- */
  function showToast(text) {
    els.toast.textContent = text;
    els.toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { els.toast.hidden = true; }, 2000);
  }

  async function copyLink() {
    const url = buildShareUrl();
    let ok = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(url);
        ok = true;
      }
    } catch (e) { ok = false; }
    if (!ok) {
      try {
        const ta = document.createElement('textarea');
        ta.value = url;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.top = '-1000px';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        ok = document.execCommand('copy');
        ta.remove();
      } catch (e) { ok = false; }
    }
    clearTimeout(copiedTimer);
    const span = els.copyBtn.querySelector('span');
    if (ok) {
      showToast(getT('copied'));
      els.copyBtn.classList.add('copied');
      if (span) span.textContent = getT('copied');
      copiedTimer = setTimeout(() => {
        els.copyBtn.classList.remove('copied');
        if (span) span.textContent = getT('copyLink');
      }, 1800);
    }
    return ok;
  }

  /* ---------- 이벤트 ---------- */
  function wireEvents() {
    document.querySelectorAll('#petChips .chip').forEach((btn) => {
      btn.addEventListener('click', () => selectPet(btn.dataset.pet));
    });
    document.querySelectorAll('#presetChips .chip').forEach((btn) => {
      btn.addEventListener('click', () => applyPreset(btn.dataset.preset));
    });
    document.querySelectorAll('#dailyPresets button').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (window.FeedUI) window.FeedUI.release();
        clearAllInputErrors();
        state.daily = Number(btn.dataset.daily);
        state.preset = null;
        els.daily.value = numToInput(state.daily);
        render();
      });
    });
    document.querySelectorAll('.unit-system .seg-btn').forEach((btn) => {
      btn.addEventListener('click', () => setUnitSystem(btn.dataset.system));
    });
    document.querySelectorAll('.lang-btn').forEach((btn) => {
      btn.addEventListener('click', () => { setLanguage(btn.dataset.lang); });
    });
    document.querySelectorAll('.unit-toggle .seg-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const key = btn.dataset.card;
        const unit = btn.dataset.unit;
        const card = state[key];
        if (!card || card.unit === unit) return;
        delete inputErrors[key + 'Value'];
        card.unit = unit;
        (key === 'a' ? els.av : els.bv).value = capacityInputValue(card);
        render();
      });
    });

    els.amountForm.addEventListener('submit', (e) => {
      e.preventDefault();
      if (hasCompareErrors()) {
        render();
        const first = ['daily', 'keep', 'aValue', 'aPrice', 'bValue', 'bPrice'].find((k) => !!inputErrors[k]);
        const elMap = { daily: 'daily', keep: 'keepDays', aValue: 'aValue', aPrice: 'aPrice', bValue: 'bValue', bPrice: 'bPrice' };
        const inp = first ? document.getElementById(elMap[first]) : null;
        if (inp) { try { inp.focus({ preventScroll: true }); inp.scrollIntoView({ block: 'center' }); } catch (err) { /* ignore */ } }
        return;
      }
      setStep('result');
    });
    els.backBtn.addEventListener('click', () => {
      if (history.state && history.state.pfcStep === 'result') {
        history.back();
      } else {
        setStep('input');
      }
    });
    window.addEventListener('popstate', (e) => {
      const wantResult = !!(e.state && e.state.pfcStep === 'result');
      const isResult = !els.stepResult.hidden;
      if (wantResult === isResult) return;
      setStep(wantResult ? 'result' : 'input', { fromHistory: true });
    });

    els.daily.addEventListener('input', () => {
      if (window.FeedUI) window.FeedUI.release();
      const res = parseStrict(els.daily.value, { maxIntDigits: 5, min: 0 });
      if (!res.ok) { inputErrors.daily = res.code; state.daily = NaN; }
      else { delete inputErrors.daily; state.daily = res.empty ? NaN : res.value; }
      state.preset = null;
      autosizeOne(els.daily);
      render();
    });
    els.keep.addEventListener('input', () => {
      const res = parseStrict(els.keep.value, { integer: true, maxIntDigits: 4 });
      if (!res.ok) { inputErrors.keep = res.code; state.keep = NaN; }
      else { delete inputErrors.keep; state.keep = res.empty ? NaN : res.value; }
      state.preset = null;
      autosizeOne(els.keep);
      render();
    });
    els.open.addEventListener('input', () => {
      state.open = els.open.value || '';
      render();
    });
    els.expiry.addEventListener('input', () => {
      state.expiry = els.expiry.value || '';
      render();
    });
    els.an.addEventListener('input', () => {
      state.a.name = els.an.value.slice(0, NAME_MAX);
      render();
    });
    els.bn.addEventListener('input', () => {
      state.b.name = els.bn.value.slice(0, NAME_MAX);
      render();
    });
    els.av.addEventListener('input', () => {
      const res = parseStrict(els.av.value, { maxIntDigits: 6, min: 0 });
      if (!res.ok) { inputErrors.aValue = res.code; state.a.grams = NaN; }
      else { delete inputErrors.aValue; state.a.grams = res.empty ? NaN : res.value * GRAM[state.a.unit]; }
      state.preset = null;
      render();
    });
    els.bv.addEventListener('input', () => {
      const res = parseStrict(els.bv.value, { maxIntDigits: 6, min: 0 });
      if (!res.ok) { inputErrors.bValue = res.code; state.b.grams = NaN; }
      else { delete inputErrors.bValue; state.b.grams = res.empty ? NaN : res.value * GRAM[state.b.unit]; }
      state.preset = null;
      render();
    });
    els.ap.addEventListener('input', () => {
      const res = parseStrict(els.ap.value, { maxIntDigits: 9, min: 0 });
      if (!res.ok) { inputErrors.aPrice = res.code; state.a.price = NaN; }
      else { delete inputErrors.aPrice; state.a.price = res.empty ? NaN : res.value; }
      state.preset = null;
      render();
    });
    els.bp.addEventListener('input', () => {
      const res = parseStrict(els.bp.value, { maxIntDigits: 9, min: 0 });
      if (!res.ok) { inputErrors.bPrice = res.code; state.b.price = NaN; }
      else { delete inputErrors.bPrice; state.b.price = res.empty ? NaN : res.value; }
      state.preset = null;
      render();
    });
    els.ap.addEventListener('blur', () => { if (!inputErrors.aPrice) els.ap.value = fmtPriceInput(state.a.price); });
    els.bp.addEventListener('blur', () => { if (!inputErrors.bPrice) els.bp.value = fmtPriceInput(state.b.price); });

    els.copyBtn.addEventListener('click', copyLink);

    document.querySelectorAll('.link-btn[data-legal], .modal-tab').forEach((btn) => {
      btn.addEventListener('click', () => openLegal(btn.dataset.legal));
    });
    els.legalClose.addEventListener('click', closeLegal);
    els.legalModal.addEventListener('click', (e) => {
      if (e.target === els.legalModal) closeLegal();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !els.legalModal.hidden) closeLegal();
    });
  }

  /* ---------- 서비스 워커 ---------- */
  function registerSw() {
    if (!('serviceWorker' in navigator)) return;
    navigator.serviceWorker.register('./sw.js').catch(() => { /* 오프라인 셸 없이 동작 */ });
  }

  /* 새 서비스 워커가 제어권을 잡으면 한 번만 새로고침한다.
     첫 방문(이전 컨트롤러 없음)은 제외하고, 세션 표시로 반복을 막는다. */
  function watchSwUpdate() {
    if (!('serviceWorker' in navigator)) return;
    let hadController = !!navigator.serviceWorker.controller;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (!hadController) { hadController = true; return; }
      try {
        if (sessionStorage.getItem('pfc.swReloaded')) return;
        sessionStorage.setItem('pfc.swReloaded', '1');
      } catch (e) { return; }
      location.reload();
    });
  }
  watchSwUpdate();

  /* ---------- 시작 ---------- */
  async function init() {
    const qs = new URLSearchParams(location.search);
    const tq = qs.get('today');
    if (parseYMD(tq) !== null) todayFromQuery = tq;
    const fixedToday = todayFromQuery || localTodayStr();

    let lang = qs.get('lang');
    if (!LANGS.includes(lang)) {
      let stored = null;
      try { stored = localStorage.getItem(STORAGE_LANG); } catch (e) { stored = null; }
      if (LANGS.includes(stored)) {
        lang = stored;
      } else {
        const nav = String(navigator.language || 'en').toLowerCase();
        lang = nav.startsWith('ko') ? 'ko' : nav.startsWith('ja') ? 'ja' : 'en';
      }
    }

    try {
      dict = await loadDict(lang);
    } catch (e) {
      try {
        dict = await loadDict('ko');
        lang = 'ko';
      } catch (e2) {
        els.loadError.textContent = LOAD_ERROR_FALLBACK;
        els.loadError.hidden = false;
        return;
      }
    }
    state.lang = lang;

    state.unitSystem = 'metric';
    state.pet = 'dog';
    state.daily = 150;
    state.keep = 45;
    state.open = fixedToday;
    state.expiry = '';
    state.a = { name: getT('names.dogDryA'), grams: 12000, price: presetPrice(PRESETS.dogDry.a, lang), unit: 'kg' };
    state.b = { name: getT('names.dogDryB'), grams: 3000, price: presetPrice(PRESETS.dogDry.b, lang), unit: 'kg' };
    state.preset = 'dogDry';

    if (window.FeedUI) {
      window.FeedUI.init({
        t: getT,
        parseNumber,
        parseStrict,
        onChange: () => render(),
        applyDaily: (grams) => {
          delete inputErrors.daily;
          state.daily = grams;
          state.preset = null;
          els.daily.value = numToInput(grams);
          render();
        },
      });
    }
    restoreInputs();
    applyQueryState(qs);
    wireEvents();
    applyStaticTexts();
    renderLegal();
    syncInputs();
    render({ persist: false });
    setStep('input');
    try {
      if (history.state && history.state.pfcStep === 'result') history.replaceState(null, '', location.href);
    } catch (e) { /* noop */ }
    window.PetCalc.ready = true;
    registerSw();
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(() => {
        if (!els.stepResult.hidden) fitBig();
      }).catch(() => { /* noop */ });
    }
  }

  /* ---------- 공개 API (검증용) ---------- */
  window.PetCalc = {
    ready: false,
    getState() {
      return {
        lang: state.lang,
        unitSystem: state.unitSystem,
        pet: state.pet,
        daily: Number.isFinite(state.daily) ? state.daily : null,
        keep: Number.isFinite(state.keep) ? state.keep : null,
        open: state.open,
        expiry: state.expiry,
        a: {
          name: state.a.name,
          grams: Number.isFinite(state.a.grams) ? state.a.grams : null,
          price: Number.isFinite(state.a.price) ? state.a.price : null,
          unit: state.a.unit,
        },
        b: {
          name: state.b.name,
          grams: Number.isFinite(state.b.grams) ? state.b.grams : null,
          price: Number.isFinite(state.b.price) ? state.b.price : null,
          unit: state.b.unit,
        },
        preset: state.preset,
      };
    },
    compute() {
      const r = compute();
      const clean = (c) => (c.valid ? {
        valid: true,
        consumptionDays: c.consumptionDays,
        leftoverG: Math.round(c.leftoverG * 1e4) / 1e4,
        effectiveG: Math.round(c.effectiveG * 1e4) / 1e4,
        displayPer100: c.displayPer100,
        truePer100: c.truePer100,
        days: c.days,
        dailyCost: c.dailyCost,
        finishDate: c.finishDate,
      } : { valid: false });
      const v = r.verdict.kind === 'a' || r.verdict.kind === 'b'
        ? { kind: r.verdict.kind, winner: r.verdict.kind.toUpperCase(), diff: r.verdict.diff }
        : { kind: r.verdict.kind, reasonKey: r.verdict.reasonKey || null };
      return {
        baseValid: r.baseValid,
        errors: r.errors,
        validDays: r.validDays,
        cards: { a: clean(r.cards.a), b: clean(r.cards.b) },
        verdict: v,
      };
    },
    getShareUrl() {
      return buildShareUrl();
    },
    setLanguage(lang) {
      return setLanguage(lang);
    },
    openLegal(tab) {
      openLegal(tab);
    },
    closeLegal() {
      closeLegal();
    },
    // 데스크톱(>=1024px) 2단 실시간 브리지(layout.js)가 호출 — 결과 패널을 항상 보이게 하고 다시 맞춘다.
    desktopLive() {
      const needShow = els.stepResult.hidden || els.stepInput.hidden;
      if (els.stepResult.hidden) els.stepResult.hidden = false;
      if (els.stepInput.hidden) els.stepInput.hidden = false;
      if (needShow) render({ persist: false });
      fitBig();
    },
    // 데스크톱에서 다시 모바일(<1024px) 폭으로 돌아갈 때 기존 2스텝 화면 상태 복원
    restoreStep() {
      const isResult = document.body.dataset.step === 'result';
      els.stepInput.hidden = isResult;
      els.stepResult.hidden = !isResult;
      if (isResult) fitBig();
    },
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
