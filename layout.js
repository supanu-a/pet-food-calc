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
