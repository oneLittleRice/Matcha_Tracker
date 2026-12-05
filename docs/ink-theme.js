/* 日式水墨 interactions: scroll parallax + progress line, click ink drops. Touches no page data or functions. */
(function () {
  var root = document.documentElement, ticking = false;
  function onScroll() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(function () {
      var h = root.scrollHeight - window.innerHeight;
      var p = h > 0 ? Math.min(1, Math.max(0, window.pageYOffset / h)) : 0;
      root.style.setProperty('--p', p.toFixed(4));
      ticking = false;
    });
  }
  window.addEventListener('scroll', onScroll, { passive: true });
  window.addEventListener('resize', onScroll);
  onScroll();
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  document.addEventListener('pointerdown', function (e) {
    if (reduce) return;
    var d = document.createElement('span');
    d.className = 'ink-drop';
    d.style.left = e.clientX + 'px';
    d.style.top = e.clientY + 'px';
    document.body.appendChild(d);
    setTimeout(function () { d.remove(); }, 1100);
  }, { passive: true });
})();
