/* 생애주기·건강 상태 가이드 데이터 (DOM 없음). 문구는 i18n 의 care.* 에 있다.
 * 근거 URL 은 SOURCES 에 모으고 각 가이드는 sourceIds 로만 가리킨다.
 *
 * 제휴 링크 고지 자리(아직 실제 링크가 없어 화면에 노출하지 않는다):
 *   링크 문구 '조건에 맞는 제품 검색' + 고지 '링크 구매 시 수수료 발생 가능'
 */
(() => {
  'use strict';
  const SOURCES = {
    aaha2021: { title: 'AAHA 2021 Nutrition and Weight Management Guidelines', url: 'https://www.aaha.org/resources/2021-aaha-nutrition-and-weight-management-guidelines/' },
    aaha2026dog: { title: 'AAHA 2026 Diabetes Management Guidelines for Dogs', url: 'https://www.aaha.org/resources/2026-aaha-diabetes-management-guidelines-for-dogs/section-6-dietary-management-in-diabetic-dogs/' },
    aaha2026cat: { title: 'AAHA 2026 Diabetes Management Guidelines for Cats', url: 'https://jaaha.kglmeridian.com/view/journals/aaha/62/3/article-p65.xml' },
    iris: { title: 'IRIS (International Renal Interest Society)', url: 'https://www.iris-kidney.com/iris-guidelines-1' },
    wsava: { title: 'WSAVA Global Nutrition Guidelines', url: 'https://wsava.org/global-guidelines/global-nutrition-guidelines/' },
    msd: { title: 'MSD Veterinary Manual: Nutrition in Disease Management', url: 'https://www.msdvetmanual.com/management-and-nutrition/nutrition-small-animals/nutrition-in-disease-management-in-small-animals' },
    aafco: { title: 'FDA: “Complete and Balanced” Pet Food', url: 'https://www.fda.gov/animal-veterinary/animal-health-literacy/complete-and-balanced-pet-food' },
  };

  const GUIDES = {
    general: {
      checkKeys: ['item.general.check1'],
      cautionKeys: ['item.general.caution1'],
      vetQuestionKeys: ['item.general.vet1'],
      checklistKeys: ['item.general.list1', 'item.general.list2'],
      sourceIds: ['wsava', 'aafco'],
    },
    kidney: {
      checkKeys: ['item.kidney.check1'],
      cautionKeys: ['item.kidney.caution1'],
      vetQuestionKeys: ['item.kidney.vet1'],
      checklistKeys: ['item.kidney.list1', 'item.kidney.list2'],
      sourceIds: ['aaha2021', 'iris'],
    },
    cardiac: {
      checkKeys: ['item.cardiac.check1'],
      cautionKeys: ['item.cardiac.caution1'],
      vetQuestionKeys: ['item.cardiac.vet1'],
      checklistKeys: ['item.cardiac.list1', 'item.cardiac.list2'],
      sourceIds: ['aaha2021'],
    },
    diabetesDog: {
      checkKeys: ['item.diabetesDog.check1'],
      cautionKeys: ['item.diabetesDog.caution1'],
      vetQuestionKeys: ['item.diabetesDog.vet1'],
      checklistKeys: ['item.diabetesDog.list1'],
      sourceIds: ['aaha2026dog'],
    },
    diabetesCat: {
      checkKeys: ['item.diabetesCat.check1'],
      cautionKeys: ['item.diabetesCat.caution1'],
      vetQuestionKeys: ['item.diabetesCat.vet1'],
      checklistKeys: ['item.diabetesCat.list1'],
      sourceIds: ['aaha2026cat'],
    },
    urinary: {
      checkKeys: ['item.urinary.check1'],
      cautionKeys: ['item.urinary.caution1'],
      vetQuestionKeys: ['item.urinary.vet1'],
      checklistKeys: ['item.urinary.list1', 'item.urinary.list2'],
      sourceIds: ['msd'],
    },
    digestive: {
      checkKeys: ['item.digestive.check1'],
      cautionKeys: ['item.digestive.caution1'],
      vetQuestionKeys: ['item.digestive.vet1'],
      checklistKeys: ['item.digestive.list1'],
      sourceIds: ['msd'],
    },
    allergy: {
      checkKeys: ['item.allergy.check1'],
      cautionKeys: ['item.allergy.caution1'],
      vetQuestionKeys: ['item.allergy.vet1'],
      checklistKeys: ['item.allergy.list1'],
      sourceIds: ['msd'],
    },
    joint: {
      checkKeys: ['item.joint.check1'],
      cautionKeys: ['item.joint.caution1'],
      vetQuestionKeys: ['item.joint.vet1'],
      checklistKeys: ['item.joint.list1'],
      sourceIds: ['aaha2021'],
    },
    weight: {
      checkKeys: ['item.weight.check1'],
      cautionKeys: ['item.weight.caution1'],
      vetQuestionKeys: ['item.weight.vet1'],
      checklistKeys: ['item.weight.list1'],
      sourceIds: ['aaha2021'],
    },
    multiple: {
      checkKeys: ['item.multiple.check1'],
      cautionKeys: ['item.multiple.caution1'],
      vetQuestionKeys: ['item.multiple.vet1'],
      checklistKeys: ['item.multiple.list1'],
      sourceIds: ['aaha2021'],
    },
    unknown: {
      checkKeys: ['item.unknown.check1'],
      cautionKeys: ['item.unknown.caution1'],
      vetQuestionKeys: ['item.unknown.vet1'],
      checklistKeys: ['item.unknown.list1'],
      sourceIds: ['wsava'],
    },
    growthDog: {
      checkKeys: ['item.growthDog.check1'],
      cautionKeys: ['item.growthDog.caution1'],
      vetQuestionKeys: ['item.growthDog.vet1'],
      checklistKeys: ['item.growthDog.list1'],
      sourceIds: ['aaha2021', 'aafco'],
    },
    growthCat: {
      checkKeys: ['item.growthCat.check1'],
      cautionKeys: ['item.growthCat.caution1'],
      vetQuestionKeys: ['item.growthCat.vet1'],
      checklistKeys: ['item.growthCat.list1'],
      sourceIds: ['aaha2021', 'aafco'],
    },
    adult: {
      checkKeys: ['item.adult.check1'],
      cautionKeys: ['item.adult.caution1'],
      vetQuestionKeys: ['item.adult.vet1'],
      checklistKeys: ['item.adult.list1'],
      sourceIds: ['aaha2021', 'wsava'],
    },
    senior: {
      checkKeys: ['item.senior.check1'],
      cautionKeys: ['item.senior.caution1'],
      vetQuestionKeys: ['item.senior.vet1'],
      checklistKeys: ['item.senior.list1'],
      sourceIds: ['aaha2021', 'aafco'],
    },
  };

  /* 종에 따라 내용이 다른 가이드 */
  const BY_PET = { diabetes: { dog: 'diabetesDog', cat: 'diabetesCat' }, growth: { dog: 'growthDog', cat: 'growthCat' } };
  const pick = (name, pet) => (BY_PET[name] ? BY_PET[name][pet] : name);

  /* 건강 상태 가이드 + 생애주기 체크. 둘 다 없으면 일반 안내. */
  function collect(pet, health, lifeStage) {
    const names = [];
    if (health !== 'none') names.push(pick(health, pet));
    if (lifeStage !== 'unknown') names.push(pick(lifeStage, pet));
    if (!names.length) names.push('general');
    const out = { checkKeys: [], cautionKeys: [], vetQuestionKeys: [], checklistKeys: [], sourceIds: [] };
    names.forEach((name) => {
      Object.keys(out).forEach((field) => {
        (GUIDES[name] ? GUIDES[name][field] : []).forEach((v) => { if (!out[field].includes(v)) out[field].push(v); });
      });
    });
    return out;
  }

  window.HealthGuides = { SOURCES, GUIDES, collect };
})();
