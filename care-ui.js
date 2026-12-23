/* 접이식 나이·건강 가이드 렌더링. 체크박스 상태는 저장하지 않는다.
 * feed-ui.js 가 render() 를 부르기 전까지 관련 요소는 숨겨져 있다.
 */
(() => {
  'use strict';
  const SECTIONS = [
    ['section.check', 'checkKeys'],
    ['section.caution', 'cautionKeys'],
    ['section.vet', 'vetQuestionKeys'],
    ['section.list', 'checklistKeys'],
  ];
  // 배뇨 문제가 섞여 있을 수 있는 선택에서는 응급 경고를 보여 준다.
  const URGENT = ['urinary', 'multiple', 'unknown'];
  let bodyKey = '';
  const $ = (id) => document.getElementById(id);
  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  };

  function renderBody(t, pet, health, lifeStage) {
    const guide = window.HealthGuides.collect(pet, health, lifeStage);
    const body = $('careBody');
    body.textContent = '';
    SECTIONS.forEach(([title, field]) => {
      const section = el('section', '', 'care-section');
      section.dataset.section = field;
      section.append(el('h4', t(title)));
      const list = el('ul', '', field === 'checklistKeys' ? 'care-checklist' : '');
      guide[field].forEach((key) => {
        const item = el('li');
        if (field === 'checklistKeys') {
          const label = el('label', '', 'feed-check');
          const box = el('input');
          box.type = 'checkbox';
          box.autocomplete = 'off';
          label.append(box, el('span', t(key)));
          item.append(label);
        } else {
          item.textContent = t(key);
        }
        list.append(item);
      });
      section.append(list);
      body.append(section);
    });
    body.append(el('p', t('aafco'), 'feed-small'));
    body.append(el('p', t('dmNote'), 'feed-small care-dm'));
    const sources = el('p', t('sources') + ': ', 'feed-small care-sources');
    guide.sourceIds.forEach((id, i) => {
      const link = el('a', window.HealthGuides.SOURCES[id].title);
      link.href = window.HealthGuides.SOURCES[id].url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      sources.append(i ? ' · ' : '', link);
    });
    body.append(sources);
  }

  window.CareUI = {
    render({ t: translate, lang, pet, health, lifeStage }) {
      const t = (key) => translate('care.' + key);
      document.querySelectorAll('[data-care]').forEach((n) => {
        const key = n.dataset.care;
        const byPet = key === 'stage.growth' || key === 'stage.adult';
        n.textContent = t(byPet ? key + (pet === 'cat' ? 'Cat' : 'Dog') : key);
      });
      $('careStageRow').hidden = false;
      $('careHealthRow').hidden = false;
      $('careMultiple').hidden = health !== 'multiple';
      $('careBox').hidden = false;
      $('careStageNote').hidden = health === 'none';
      $('careUrgent').hidden = !URGENT.includes(health);
      $('careStageHint').textContent = t('stageHint');
      const key = [lang, pet, health, lifeStage].join('|');
      if (key !== bodyKey) {
        bodyKey = key;
        renderBody(t, pet, health, lifeStage);
      }
    },
  };
})();
