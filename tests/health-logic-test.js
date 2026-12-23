#!/usr/bin/env node
/* 건강 전환 · 복수 질환 잠금 · 가이드/출처 무결성 — 브라우저 없이 도는 순수 로직 테스트.
 *
 * 실행: node tests/health-logic-test.js   (저장소 루트 기준, 의존성 없음)
 *
 * nutrition.js · health-guides.js 를 가짜 window 에 올려서 lockReason/estimate/collect 를 직접 부른다.
 * 화면(390px 입력·칩 클릭)은 tests/verify.py 의 ㊹~㊻ 그룹이 맡는다.
 * 의학 문구 자체는 바꾸지 않고, 지금 동작이 바뀌면 바로 알 수 있게 고정만 한다.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const sandbox = { window: {} };
vm.createContext(sandbox);
for (const f of ['nutrition.js', 'health-guides.js']) {
  vm.runInContext(fs.readFileSync(path.join(ROOT, f), 'utf8'), sandbox, { filename: f });
}
const { Nutrition, HealthGuides } = sandbox.window;
const I18N = Object.fromEntries(['ko', 'en', 'ja'].map((l) => [l, JSON.parse(fs.readFileSync(path.join(ROOT, 'i18n', l + '.json'), 'utf8'))]));

let pass = 0;
const fails = [];
const eq = (name, actual, expected) => {
  const a = JSON.stringify(actual);
  const e = JSON.stringify(expected);
  if (a === e) pass += 1;
  else fails.push(`${name}\n    기대 ${e}\n    실제 ${a}`);
};
const ok = (name, cond, detail) => eq(name + (detail === undefined ? '' : ` (${JSON.stringify(detail)})`), !!cond, true);

const PETS = ['dog', 'cat'];
const HEALTH = ['none', 'kidney', 'cardiac', 'diabetes', 'urinary', 'digestive', 'allergy', 'joint', 'weight', 'multiple', 'unknown'];
const DISEASES = HEALTH.slice(1);
const STAGES = ['growth', 'adult', 'senior', 'unknown'];
const STATUSES = ['neutered', 'intact', 'inactive', 'growth', 'loss', null];

const base = (pet, extra = {}) => ({
  pet, status: 'neutered', age: pet === 'dog' ? 'from4' : null, weightKg: 4, targetKg: 3, food: 4000, foodUnit: 'kg',
  treats: null, restricted: false, lifeStage: 'adult', health: 'none', ...extra,
});
const noNumbers = (r) => [r.rer, r.factor, r.mer, r.grams, r.applyG].every((v) => v === null);

/* 1. 복수 질환(그리고 모든 질환)은 다른 입력과 상관없이 잠긴다 */
let combos = 0;
for (const pet of PETS) for (const health of DISEASES) for (const lifeStage of STAGES) for (const status of STATUSES) for (const restricted of [false, true]) {
  for (const weightKg of [4, 0, null, NaN, 1e6]) {
    const input = base(pet, { health, lifeStage, status, restricted, weightKg, treats: 0 });
    const r = Nutrition.estimate(input);
    combos += 1;
    if (r.reason !== 'health' || !noNumbers(r) || Nutrition.lockReason(input) !== 'health') {
      fails.push(`질환 잠금 실패 ${JSON.stringify({ pet, health, lifeStage, status, restricted, weightKg })} → ${JSON.stringify(r)}`);
    } else pass += 1;
  }
}
eq('질환 잠금 조합 수', combos, PETS.length * DISEASES.length * STAGES.length * STATUSES.length * 2 * 5);

/* 2. 복수 질환 전용 확인: 우선순위 · 간식/사료 극단값에도 수치 없음 */
for (const pet of PETS) {
  for (const extra of [{ restricted: true }, { lifeStage: 'growth' }, { status: 'growth' }, { lifeStage: 'unknown' }, { status: 'loss', targetKg: null },
    { treats: 99999 }, { food: 0 }, { food: null }, { foodUnit: '100g', food: 400 }]) {
    const r = Nutrition.estimate(base(pet, { health: 'multiple', ...extra }));
    eq(`복수 질환 ${pet} ${JSON.stringify(extra)}: 잠금`, [r.reason, noNumbers(r)], ['health', true]);
  }
  eq(`복수 질환 ${pet}: lockReason`, Nutrition.lockReason({ health: 'multiple', restricted: true, lifeStage: 'growth', status: 'growth' }), 'health');
}

/* 3. 건강 전환: 해당 없음 → 질환 → 다른 질환 → 해당 없음 */
for (const pet of PETS) for (const lifeStage of ['adult', 'senior']) {
  const free = Nutrition.estimate(base(pet, { lifeStage }));
  eq(`${pet}/${lifeStage}: 해당 없음은 계산`, [free.reason, free.applyG > 0], [null, true]);
  let prev = 'none';
  for (const next of [...DISEASES, 'none']) {
    const r = Nutrition.estimate(base(pet, { lifeStage, health: next }));
    eq(`${pet}/${lifeStage}: ${prev}→${next} 판정`, r.reason, next === 'none' ? null : 'health');
    if (next === 'none') eq(`${pet}/${lifeStage}: 해당 없음 복귀 값 동일`, r.applyG, free.applyG);
    prev = next;
  }
}

/* 4. 건강 전환 시 가이드 내용이 이전 질환 것을 끌고 오지 않는다 */
const ownKeys = (name) => {
  const g = HealthGuides.GUIDES[name];
  return [...g.checkKeys, ...g.cautionKeys, ...g.vetQuestionKeys, ...g.checklistKeys];
};
const guideName = (h, pet) => (h === 'diabetes' ? (pet === 'dog' ? 'diabetesDog' : 'diabetesCat') : h);
for (const pet of PETS) for (const lifeStage of STAGES) for (const a of DISEASES) for (const b of DISEASES) {
  if (a === b) continue;
  const gb = HealthGuides.collect(pet, b, lifeStage);
  const all = [...gb.checkKeys, ...gb.cautionKeys, ...gb.vetQuestionKeys, ...gb.checklistKeys];
  const leaked = ownKeys(guideName(a, pet)).filter((k) => all.includes(k));
  const missing = ownKeys(guideName(b, pet)).filter((k) => !all.includes(k));
  if (leaked.length || missing.length) fails.push(`전환 ${pet}/${lifeStage} ${a}→${b}: 남은 키 ${leaked} · 빠진 키 ${missing}`);
  else pass += 1;
}
for (const pet of PETS) {
  eq(`${pet}: 해당 없음+모름 → 일반 안내`, HealthGuides.collect(pet, 'none', 'unknown').checkKeys, HealthGuides.GUIDES.general.checkKeys);
  const multi = HealthGuides.collect(pet, 'multiple', 'adult');
  const single = DISEASES.filter((d) => !['multiple', 'unknown'].includes(d)).flatMap((d) => ownKeys(guideName(d, pet)));
  eq(`${pet}: 복수 질환은 단일 질환 가이드를 섞지 않음`, single.filter((k) => multi.checkKeys.concat(multi.cautionKeys).includes(k)), []);
  eq(`${pet}: 복수 질환 + 시니어 = 두 가이드만`, HealthGuides.collect(pet, 'multiple', 'senior').checkKeys, ['item.multiple.check1', 'item.senior.check1']);
}
eq('당뇨는 종별로 다름', [HealthGuides.collect('dog', 'diabetes', 'unknown').checkKeys, HealthGuides.collect('cat', 'diabetes', 'unknown').checkKeys],
  [['item.diabetesDog.check1'], ['item.diabetesCat.check1']]);

/* 5. 가이드 키·출처 무결성 (3개 언어) */
for (const [name, g] of Object.entries(HealthGuides.GUIDES)) {
  for (const key of ownKeys(name)) {
    for (const lang of ['ko', 'en', 'ja']) {
      const v = key.split('.').reduce((o, k) => (o ? o[k] : undefined), I18N[lang].care);
      ok(`${lang}: care.${key} 있음`, typeof v === 'string' && v.trim().length > 0);
    }
  }
  ok(`${name}: 출처 1개 이상`, g.sourceIds.length > 0);
  for (const id of g.sourceIds) ok(`${name}: 출처 ${id} 정의됨`, HealthGuides.SOURCES[id]);
}
for (const [id, s] of Object.entries(HealthGuides.SOURCES)) {
  ok(`출처 ${id}: https`, /^https:\/\/[^\s]+$/.test(s.url), s.url);
  ok(`출처 ${id}: 제목`, s.title && s.title.length > 3);
}
eq('신장 가이드에 IRIS 포함', HealthGuides.GUIDES.kidney.sourceIds.includes('iris'), true);
eq('일반 안내에 WSAVA·AAFCO 포함', ['wsava', 'aafco'].every((id) => HealthGuides.GUIDES.general.sourceIds.includes(id)), true);
eq('시니어 AAFCO 체크 항목엔 AAFCO 출처', HealthGuides.GUIDES.senior.sourceIds.includes('aafco'), true);
for (const lang of ['ko', 'en', 'ja']) {
  const care = I18N[lang].care;
  for (const h of HEALTH) ok(`${lang}: 건강 칩 라벨 ${h}`, care.health[h]);
  for (const k of ['disclaimer', 'stageNote', 'urgent', 'aafco', 'stageHint', 'dmNote', 'multipleNote']) ok(`${lang}: care.${k}`, care[k]);
  ok(`${lang}: 잠금 문구 feed.reason.health`, I18N[lang].feed.reason.health);
}

/* 6. 체중 칸 소수점 쉼표 (app.js 의 parseNumber 를 그대로 가져와 함께 검사) */
{
  const src = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8');
  const m = /function parseNumber\(str\) \{[\s\S]*?\n  \}/.exec(src);
  ok('app.js parseNumber 찾음', m);
  const parseNumber = vm.runInNewContext('(' + m[0] + ')');
  const weight = (raw) => parseNumber(Nutrition.weightInputText(raw));
  for (const [raw, want] of [['4,5', 4.5], ['4.5', 4.5], ['12,25', 12.25], [' 4,5 ', 4.5], ['0,8', 0.8], ['4', 4], ['1,500', 1500], ['1,234,5', 12345], ['4,', 4], [',5', 5]]) {
    eq(`체중 "${raw}"`, weight(raw), want);
  }
  for (const raw of ['abc', '.', '-', '']) eq(`체중 "${raw}" 숫자 아님`, Number.isNaN(weight(raw)), true);
  eq('다른 칸은 그대로: parseNumber("4,5")', parseNumber('4,5'), 45);
  eq('문자열 아닌 값은 그대로', Nutrition.weightInputText(null), null);
}

console.log(`[health-logic] ${pass} 통과 · ${fails.length} 실패`);
if (fails.length) {
  console.log(fails.slice(0, 40).map((f) => '  ✗ ' + f).join('\n'));
  process.exit(1);
}
