/* 순수 계산 모듈 (DOM·저장소 접근 없음).
 * RER = 70 × kg^0.75 (kcal/일), MER = RER × 생활단계 계수.
 * 계수: AAHA 2021 Nutrition and Weight Management Guidelines, Box 1.
 * 입력값 규칙: null = 빈칸, NaN = 숫자가 아님.
 */
(() => {
  'use strict';
  const LB_KG = 0.45359237;
  const FACTORS = {
    dog: { neutered: [1.4, 1.6], intact: [1.6, 1.8], inactive: [1.0, 1.2], loss: [1.0, 1.0], under4: [3.0, 3.0], from4: [2.0, 2.0] },
    cat: { neutered: [1.2, 1.4], intact: [1.4, 1.6], inactive: [1.0, 1.0], loss: [0.8, 0.8], growth: [2.5, 2.5] },
  };

  const positive = (n) => typeof n === 'number' && Number.isFinite(n) && n > 0;
  const rer = (kg) => (positive(kg) ? 70 * Math.pow(kg, 0.75) : null);

  function factorRange(pet, status, age) {
    const table = FACTORS[pet];
    if (!table) return null;
    if (status === 'growth') return pet === 'cat' ? table.growth : (table[age] || null);
    return ['neutered', 'intact', 'inactive', 'loss'].includes(status) ? table[status] : null;
  }

  const roundG = (g) => (g < 10 ? Math.round(g * 10) / 10 : Math.round(g));

  /* 입력 상태만으로 자동 계산을 막아야 하는 이유. 없으면 null.
   * 잠금이면 추정 수치(kcal·g)를 만들지 않는다. */
  function lockReason({ health = 'none', lifeStage = 'unknown', status = null, restricted = false }) {
    if (health !== 'none') return 'health';
    if (restricted) return 'restricted';
    if (lifeStage === 'growth' || status === 'growth') return 'growth';
    if (lifeStage === 'unknown') return 'lifeStageUnknown';
    return null;
  }

  /* reason === null 일 때만 급여량에 적용할 수 있다. */
  function estimate(input) {
    const out = { reason: null, rer: null, factor: null, mer: null, grams: null, applyG: null, basisKg: null, basis: null, treats: 0, treatsAssumed: false };
    const lock = (reason) => { out.reason = reason; return out; };

    // 건강 상태·제한·생애주기 성장기는 다른 입력과 상관없이 먼저 잠근다.
    const blocked = lockReason(input);
    // 성장기 상태만 고른 경우는 체중·월령 안내를 먼저 보여 준 뒤 잠근다.
    if (blocked && !(blocked === 'growth' && input.lifeStage !== 'growth')) return lock(blocked);
    if (!positive(input.weightKg)) return lock('weight');
    if (!input.status) return lock('status');
    const factor = factorRange(input.pet, input.status, input.age);
    if (!factor) return lock('age');
    if (blocked) return lock(blocked);

    let basisKg = input.weightKg;
    out.basis = 'current';
    if (input.status === 'loss') {
      // 감량 목표 체중은 수의사 확인값만 쓴다. 품종 참고 범위로 채우지 않는다.
      if (!positive(input.targetKg)) return lock('target');
      if (input.targetKg >= input.weightKg) return lock('targetHigh');
      basisKg = input.targetKg;
      out.basis = 'target';
    }
    const base = rer(basisKg);
    const mer = factor.map((f) => base * f);
    if (!mer.every(positive)) return lock('weight');
    Object.assign(out, { rer: base, factor, mer, basisKg });

    const treats = input.treats === null || input.treats === undefined ? 0 : input.treats;
    if (!(Number.isFinite(treats) && treats >= 0)) return lock('treats');
    out.treats = treats;
    out.treatsAssumed = input.treats === null || input.treats === undefined;
    if (treats >= mer[0]) return lock('treatsOver');

    if (input.food === null || input.food === undefined) return lock('noFood');
    if (!positive(input.food)) return lock('food');
    const kcalPerKg = input.foodUnit === '100g' ? input.food * 10 : input.food;
    const grams = mer.map((m) => ((m - treats) / kcalPerKg) * 1000);
    if (!grams.every(positive)) return lock('food');
    out.grams = grams;
    out.applyG = roundG(grams[0]);
    if (!positive(out.applyG)) return lock('food');
    return out;
  }

  /* 품종 참고 범위. sex: 'male' | 'female' | 'unknown'(암수 범위의 바깥 끝값) */
  function reference(breed, sex) {
    if (!breed) return null;
    let range = breed.all;
    if (!range) {
      if (sex === 'male' || sex === 'female') range = breed[sex];
      else if (breed.male && breed.female) {
        const pick = (i, fn) => (breed.male[i] === null || breed.female[i] === null ? null : fn(breed.male[i], breed.female[i]));
        range = [pick(0, Math.min), pick(1, Math.max)];
      }
    }
    if (!range) return null;
    const kg = (lb) => (lb === null ? null : lb * LB_KG);
    return { minKg: kg(range[0]), maxKg: kg(range[1]), full: range[0] !== null && range[1] !== null, upperExclusive: !!breed.upperExclusive };
  }

  /* 상·하한이 모두 있을 때만 비교한다. 경계값은 범위 안. */
  function compare(ref, weightKg) {
    if (!ref || !ref.full || !positive(weightKg)) return null;
    const EPS = 1e-9;
    if (weightKg < ref.minKg - EPS) return { status: 'below', diffKg: weightKg - ref.minKg };
    if (weightKg > ref.maxKg + EPS || (ref.upperExclusive && weightKg >= ref.maxKg)) return { status: 'above', diffKg: weightKg - ref.maxKg };
    return { status: 'within', diffKg: 0 };
  }

  /* 체중 입력 문자열: 쉼표 뒤가 1~2자리면 소수점 쉼표로 본다(4,5 → 4.5, 12,25 → 12.25).
   * 쉼표 뒤 3자리(1,500)나 쉼표가 여럿이면 그대로 두어 천 단위 쉼표로 읽힌다. */
  const weightInputText = (raw) => (typeof raw === 'string' && /^\s*\d+,\d{1,2}\s*$/.test(raw) ? raw.trim().replace(',', '.') : raw);

  window.Nutrition = { LB_KG, FACTORS, rer, factorRange, lockReason, estimate, reference, compare, weightInputText };
})();
