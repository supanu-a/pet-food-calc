/* 급여량 계산 패널 (화면만 담당. 데이터는 breeds.js, 계산은 nutrition.js).
 * app.js 가 init() 을 부르기 전까지 패널은 숨겨져 있다.
 */
(() => {
  'use strict';
  const PETS = ['dog', 'cat'];
  const SEXES = ['male', 'female', 'unknown'];
  const STATUSES = ['neutered', 'intact', 'inactive', 'growth', 'loss'];
  const AGES = ['under4', 'from4'];
  const LIFE_STAGES = ['growth', 'adult', 'senior', 'unknown'];
  const HEALTH = ['none', 'kidney', 'cardiac', 'diabetes', 'urinary', 'digestive', 'allergy', 'joint', 'weight', 'multiple', 'unknown'];
  // 암수 범위 차이가 커서 성별 모름일 때 따로 보여 주는 품종
  const SPLIT_SEX = ['poodle-standard', 'cardigan-welsh-corgi'];
  const blank = () => ({ breed: 'unknown', sex: 'unknown', weight: null, status: null, age: null, target: null, food: null, foodUnit: 'kg', treats: null, restricted: false, lifeStage: 'unknown', health: 'none' });

  // Dots 경계값 수정 (2026-12-31): 지수표기(1e3)·문자 혼입·음수·잘못된 쉼표·자릿수 초과는
  // 숫자로 바꾸지 않고 오류로 표시해 재입력을 요청한다.
  let fieldErrors = {};
  const FEED_FIELDS = { feedWeight: 'weight', feedTarget: 'target', feedFood: 'food', feedTreats: 'treats' };
  function fieldErrText() {
    const id = Object.keys(fieldErrors)[0];
    if (!id) return '';
    return api.t('inputErr.' + fieldErrors[id], { field: t(FEED_FIELDS[id]) });
  }

  const profiles = { dog: blank(), cat: blank() };
  let applied = null; // { pet, grams }
  let stale = null; // 자동 적용이 풀렸지만 입력칸에 그대로 남은 값 { pet, grams }
  let api = null;
  let ctx = null;
  let filterText = '';
  let listKey = '';

  const $ = (id) => document.getElementById(id);
  const t = (key, vars) => api.t('feed.' + key, vars);
  const profile = () => profiles[ctx.pet];
  const unitKg = () => (ctx.unitSystem === 'imperial' ? window.Nutrition.LB_KG : 1);
  const unitName = () => (ctx.unitSystem === 'imperial' ? 'lb' : 'kg');
  const num = (v, digits) => new Intl.NumberFormat(ctx.locale, { maximumFractionDigits: digits }).format(v);
  const fixed1 = (v) => new Intl.NumberFormat(ctx.locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(v);
  const weightText = (kg) => fixed1(kg / unitKg()) + unitName();
  const gramText = (g) => num(g, g < 10 ? 1 : 0);
  const span = (pair, fmt) => (fmt(pair[0]) === fmt(pair[1]) ? fmt(pair[0]) : fmt(pair[0]) + '–' + fmt(pair[1]));

  /* NaN 은 JSON 에서 null 이 되므로 저장 전후 모두 "빈칸"으로 취급해도 안전하다. */
  function read(input) {
    const raw = input.value.trim();
    if (raw === '') return null;
    return api.parseNumber(raw);
  }

  /* 체중 칸 전용: 소수점 쉼표(4,5 → 4.5)를 허용한다. 규칙은 nutrition.js 한 곳에 있다. */
  function readWeight(input) {
    const raw = window.Nutrition.weightInputText(input.value.trim());
    if (raw === '') return null;
    return api.parseNumber(raw);
  }

  function allBreeds(pet) { return window.Breeds[pet].concat(window.Breeds.others); }
  function findBreed(pet, id) { return allBreeds(pet).find((b) => b.id === id) || null; }

  function renderBreedList() {
    const p = profile();
    const key = [ctx.pet, ctx.lang, filterText].join('|');
    const select = $('feedBreed');
    if (key !== listKey) {
      listKey = key;
      const q = filterText.toLowerCase().replace(/\s+/g, '');
      const hit = (b) => !q || Object.values(b.name).some((n) => n.toLowerCase().replace(/\s+/g, '').includes(q));
      const found = window.Breeds[ctx.pet].filter(hit);
      const list = found.concat(window.Breeds.others);
      const current = findBreed(ctx.pet, p.breed);
      if (current && !list.includes(current)) list.unshift(current);
      select.textContent = '';
      list.forEach((b) => select.add(new Option(b.name[ctx.lang], b.id)));
      $('feedNoMatch').hidden = !q || found.length > 0;
    }
    select.value = p.breed;
  }

  function setInput(id, value) {
    const el = $(id);
    if (document.activeElement === el) return;
    el.value = value === null || !Number.isFinite(value) ? '' : String(Math.round(value * 100) / 100);
  }

  function setChips(id, value) {
    document.querySelectorAll('#' + id + ' button').forEach((b) => {
      const on = b.dataset.value === value;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function renderCompare(p) {
    const box = $('feedCompare');
    const breed = findBreed(ctx.pet, p.breed);
    const ref = window.Nutrition.reference(breed, p.sex);
    const bar = $('feedBar');
    box.hidden = false;
    bar.hidden = true;
    const split = $('feedSplit');
    split.hidden = true;
    split.textContent = '';
    if (!ref) {
      $('feedCompareText').textContent = t('noRange');
      $('feedCompareStatus').textContent = '';
      $('feedSource').textContent = '';
      return;
    }
    const weight = p.weight === null || !(p.weight > 0) ? null : p.weight;
    const result = window.Nutrition.compare(ref, weight);
    const rangeText = (r) => fixed1(r.minKg / unitKg()) + '–' + weightText(r.maxKg);
    // 암수 자료를 합친 범위인지(구분 없는 all 자료는 해당 없음)
    const merged = p.sex === 'unknown' && !breed.all;
    let text;
    if (ref.full) {
      text = t(merged ? 'rangeBoth' : 'range', { range: rangeText(ref) });
    } else {
      const key = ref.upperExclusive ? 'under' : 'upTo';
      text = t(merged ? key + 'Both' : key, { w: weightText(ref.maxKg) });
    }
    if (weight !== null) {
      text += ' · ' + t('now', { w: weightText(weight) });
      if (result && result.status !== 'within') {
        text += ' (' + t('diff', { d: (result.diffKg > 0 ? '+' : '−') + weightText(Math.abs(result.diffKg)) }) + ')';
      }
    }
    $('feedCompareText').textContent = text;
    if (merged && SPLIT_SEX.includes(breed.id)) {
      const of = (sex) => rangeText(window.Nutrition.reference(breed, sex));
      split.textContent = t('splitSex', { male: of('male'), female: of('female') });
      split.hidden = false;
    }
    $('feedCompareStatus').textContent = result ? t(result.status === 'within' ? 'within' : 'outside') : '';
    $('feedSource').textContent = t('source', { org: breed.org });
    if (result) {
      const pad = (ref.maxKg - ref.minKg) * 0.5;
      const lo = Math.max(0, ref.minKg - pad);
      const width = ref.maxKg + pad - lo;
      const pos = (kg) => Math.min(100, Math.max(0, ((kg - lo) / width) * 100));
      bar.hidden = false;
      $('feedBarRange').style.left = pos(ref.minKg) + '%';
      $('feedBarRange').style.width = (pos(ref.maxKg) - pos(ref.minKg)) + '%';
      $('feedBarMark').style.left = pos(weight) + '%';
    }
  }

  function estimate() {
    return window.Nutrition.estimate({ ...profile(), pet: ctx.pet, weightKg: profile().weight, targetKg: profile().target });
  }

  /* '하루 약 238–277kcal · 사료 약 59–69g'. 사료 열량이 없으면 kcal 만. */
  function headline(r) {
    const parts = [t('kcalDay', { kcal: span(r.mer, (v) => num(v, 0)) })];
    if (r.grams) parts.push(t('foodGrams', { g: span(r.grams, gramText) }));
    return parts;
  }

  function renderResult() {
    const big = $('feedBig');
    const basis = $('feedBasis');
    const reason = $('feedReason');
    const button = $('feedApply');
    const errMsg = fieldErrText();
    if (errMsg) {
      big.textContent = '—';
      basis.textContent = '';
      $('feedResultLabel').textContent = t('perDay');
      reason.textContent = errMsg;
      reason.hidden = false;
      button.disabled = true;
      button.textContent = t('apply');
      return;
    }
    const r = estimate();
    if (r.mer) {
      const kcal = span(r.mer, (v) => num(v, 0)) + 'kcal';
      big.textContent = '';
      headline(r).forEach((part, i, all) => {
        const node = document.createElement('span');
        node.textContent = part + (i < all.length - 1 ? ' ·' : '');
        big.append(i ? ' ' : '', node);
      });
      const lines = [
        t(r.basis === 'target' ? 'basisTarget' : 'basisCurrent', { w: weightText(r.basisKg) }),
        'RER ' + num(r.rer, 0) + 'kcal × ' + span(r.factor, fixed1) + ' = ' + kcal + ' · AAHA 2021',
      ];
      if (r.reason !== 'treats') lines.push(r.treatsAssumed ? t('treatsZero') : t('treatsMinus', { n: num(r.treats, 0) }));
      basis.textContent = lines.join('\n');
    } else {
      big.textContent = '—';
      basis.textContent = '';
    }
    $('feedResultLabel').textContent = t(r.grams || !r.mer ? 'perDay' : 'perDayEnergy');
    reason.textContent = r.reason ? t('reason.' + r.reason) : '';
    reason.hidden = !r.reason;
    button.disabled = !!r.reason;
    button.textContent = r.reason ? t('apply') : t('applyValue', { g: gramText(r.applyG) });
  }

  function render(next) {
    if (!api) return;
    if (next) ctx = next;
    const p = profile();
    if (applied && (applied.pet !== ctx.pet || applied.grams !== ctx.daily || estimate().applyG !== applied.grams)) {
      stale = applied;
      applied = null;
    }
    if (stale && stale.grams !== ctx.daily) stale = null;
    document.querySelectorAll('[data-feed]').forEach((n) => { n.textContent = t(n.dataset.feed); });
    document.querySelectorAll('[data-feed-placeholder]').forEach((n) => { n.placeholder = t(n.dataset.feedPlaceholder); });
    $('feedSearch').setAttribute('aria-label', t('search'));
    renderBreedList();
    setChips('feedSex', p.sex);
    setChips('feedStatus', p.status);
    setChips('feedAge', p.age);
    setChips('feedStage', p.lifeStage);
    setChips('feedHealth', p.health);
    window.CareUI.render({ t: api.t, lang: ctx.lang, pet: ctx.pet, health: p.health, lifeStage: p.lifeStage });
    $('feedAgeRow').hidden = !(p.status === 'growth' && ctx.pet === 'dog');
    $('feedTargetRow').hidden = p.status !== 'loss';
    setInput('feedWeight', p.weight === null ? null : p.weight / unitKg());
    setInput('feedTarget', p.target === null ? null : p.target / unitKg());
    setInput('feedFood', p.food);
    setInput('feedTreats', p.treats);
    document.querySelectorAll('.feed-unit').forEach((n) => { n.textContent = unitName(); });
    $('feedFoodUnit').value = p.foodUnit;
    $('feedRestricted').checked = p.restricted;
    $('feedFoodLabel').textContent = t('food') + ' (' + (p.foodUnit === '100g' ? 'kcal/100g' : 'kcal/kg') + ')';
    $('feedRangeNote').textContent = t('rangeNote');
    renderCompare(p);
    renderResult();
    const grams = Number.isFinite(ctx.daily) && ctx.daily > 0 ? gramText(ctx.daily) + 'g' : '—';
    $('feedSummary').textContent = t(applied ? 'summaryAuto' : 'summaryManual', { g: grams });
    $('autoBadge').hidden = !applied;
    const warn = !!stale && window.Nutrition.lockReason(p) !== null;
    $('staleNote').hidden = !warn;
    $('staleText').textContent = warn ? t('stale') : '';
    $('staleClose').setAttribute('aria-label', t('staleClose'));
  }

  /* 계산 조건이 바뀌면 이전에 적용한 값은 더 이상 "자동 계산" 값이 아니다. */
  function change(patch) {
    Object.assign(profile(), patch);
    if (applied) stale = applied;
    applied = null;
    api.onChange();
  }

  function wire() {
    $('feedSearch').addEventListener('input', (e) => { filterText = e.target.value.trim(); renderBreedList(); });
    $('feedBreed').addEventListener('change', (e) => change({ breed: e.target.value }));
    [['feedSex', 'sex'], ['feedStatus', 'status'], ['feedAge', 'age'], ['feedStage', 'lifeStage'], ['feedHealth', 'health']].forEach(([id, key]) => {
      $(id).addEventListener('click', (e) => {
        const b = e.target.closest('button');
        if (b) change({ [key]: b.dataset.value });
      });
    });
    [['feedWeight', 'weight'], ['feedTarget', 'target']].forEach(([id, key]) => {
      $(id).addEventListener('input', (e) => {
        const raw = window.Nutrition.weightInputText(e.target.value.trim());
        const res = api.parseStrict(raw, { maxIntDigits: 3, min: 0 });
        if (!res.ok) { fieldErrors[id] = res.code; change({ [key]: NaN }); return; }
        delete fieldErrors[id];
        const v = res.empty ? null : res.value;
        change({ [key]: v === null ? null : v * unitKg() });
      });
    });
    $('feedFood').addEventListener('input', (e) => {
      const res = api.parseStrict(e.target.value, { maxIntDigits: 6, min: 0 });
      if (!res.ok) { fieldErrors.feedFood = res.code; change({ food: NaN }); return; }
      delete fieldErrors.feedFood;
      change({ food: res.empty ? null : res.value });
    });
    $('feedTreats').addEventListener('input', (e) => {
      const res = api.parseStrict(e.target.value, { maxIntDigits: 5, min: 0 });
      if (!res.ok) { fieldErrors.feedTreats = res.code; change({ treats: NaN }); return; }
      delete fieldErrors.feedTreats;
      change({ treats: res.empty ? null : res.value });
    });
    $('feedFoodUnit').addEventListener('change', (e) => change({ foodUnit: e.target.value }));
    $('feedRestricted').addEventListener('change', (e) => change({ restricted: e.target.checked }));
    $('feedApply').addEventListener('click', () => {
      const r = estimate();
      if (r.reason) return;
      applied = { pet: ctx.pet, grams: r.applyG };
      stale = null;
      $('feedPanel').open = false;
      api.applyDaily(r.applyG);
      $('feedPanel').querySelector('summary').focus({ preventScroll: true });
    });
    $('staleClose').addEventListener('click', () => {
      stale = null;
      api.onChange();
      $('daily').focus({ preventScroll: true });
    });
    // 입력칸에서 Enter 를 눌러도 결과 화면으로 넘어가지 않게 한다.
    $('feedPanel').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.tagName === 'INPUT') e.preventDefault();
    });
  }

  window.FeedUI = {
    init(hooks) {
      api = hooks;
      wire();
      $('feedPanel').hidden = false;
    },
    render,
    release() { applied = null; stale = null; }, // 사용자가 직접 넣은 값
    serialize() { return { profiles, applied, stale }; },
    restore(data) {
      if (!data || typeof data !== 'object') return;
      const numberOrNull = (v) => (Number.isFinite(v) ? v : null);
      PETS.forEach((pet) => {
        const s = data.profiles && data.profiles[pet];
        if (!s || typeof s !== 'object') return;
        const p = profiles[pet];
        if (findBreed(pet, s.breed)) p.breed = s.breed;
        if (SEXES.includes(s.sex)) p.sex = s.sex;
        if (STATUSES.includes(s.status)) p.status = s.status;
        if (AGES.includes(s.age)) p.age = s.age;
        ['weight', 'target', 'food', 'treats'].forEach((k) => { p[k] = numberOrNull(s[k]); });
        if (s.foodUnit === 'kg' || s.foodUnit === '100g') p.foodUnit = s.foodUnit;
        p.restricted = s.restricted === true;
        if (LIFE_STAGES.includes(s.lifeStage)) p.lifeStage = s.lifeStage;
        if (HEALTH.includes(s.health)) p.health = s.health;
      });
      const saved = (a) => (a && PETS.includes(a.pet) && Number.isFinite(a.grams) ? { pet: a.pet, grams: a.grams } : null);
      applied = saved(data.applied);
      stale = saved(data.stale);
    },
  };
})();
