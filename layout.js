/* 사료·간식 계산기 — 데스크톱(>=1024px) 2단 실시간 레이아웃 보조 스크립트.
   계산 로직(app.js)과 데이터는 그대로 두고, 공개 API(window.PetCalc)만 호출해
   왼쪽 입력값이 바뀔 때마다 오른쪽 sticky 결과 패널을 즉시 보여 준다.
   모바일(<1024px)에서는 기존 2스텝 흐름을 그대로 유지한다. */
(function () {
  'use strict';
  var MQ = '(min-width: 1024px)';
  var timer = 0;
  var bootTries = 0;

  function isDesktop() {
    return !!(window.matchMedia && window.matchMedia(MQ).matches);
  }

  function sync() {
    var P = window.PetCalc;
    if (!P || !P.ready) return;
    if (isDesktop()) {
      if (typeof P.desktopLive === 'function') P.desktopLive();
    } else if (typeof P.restoreStep === 'function') {
      P.restoreStep();
    }
  }

  function queue() {
    clearTimeout(timer);
    timer = setTimeout(sync, 0);
  }

  function waitReady() {
    var P = window.PetCalc;
    if (P && P.ready) { sync(); return; }
    if (++bootTries > 400) return;
    setTimeout(waitReady, 25);
  }

  document.addEventListener('input', queue);
  document.addEventListener('change', queue);
  document.addEventListener('click', queue);
  window.addEventListener('popstate', queue);

  var mq = window.matchMedia ? window.matchMedia(MQ) : null;
  if (mq) {
    if (mq.addEventListener) mq.addEventListener('change', queue);
    else if (mq.addListener) mq.addListener(queue);
  }

  waitReady();
})();

/* 결과 카드에 봉지 막대를 그린다: 길이 = 봉지 용량, 녹색 = 기한 안에 먹는 양, 주황 빗금 = 남는 양.
   계산하지 않고 PetCalc.compute()가 준 값의 비율만 쓴다. */
(function () {
  'use strict';
  function part(cls, ratio) {
    var i = document.createElement('i');
    i.className = cls;
    i.style.width = ratio * 100 + '%';
    return i;
  }

  function draw() {
    if (!window.PetCalc || !window.PetCalc.ready) return;
    var cards = window.PetCalc.compute().cards;
    var ok = cards.a.valid && cards.b.valid;
    var max = ok ? Math.max(cards.a.effectiveG + cards.a.leftoverG, cards.b.effectiveG + cards.b.leftoverG) : 0;
    ['a', 'b'].forEach(function (key) {
      var card = document.getElementById('card' + key.toUpperCase());
      var bag = card.querySelector('.bag');
      if (!bag) {
        bag = document.createElement('div');
        bag.className = 'bag';
        bag.setAttribute('aria-hidden', 'true');
        card.appendChild(bag);
      }
      bag.hidden = !(max > 0);
      if (bag.hidden) return;
      bag.replaceChildren(part('eaten', cards[key].effectiveG / max));
      if (cards[key].leftoverG > 0) bag.appendChild(part('left', cards[key].leftoverG / max));
    });
  }

  new MutationObserver(draw).observe(document.querySelector('.detail-cards'), { childList: true, characterData: true, subtree: true });
})();
