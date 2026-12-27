(() => {
  const finder = document.querySelector('.finder');
  if (!finder) return;
  const choices = [...finder.querySelectorAll('.outfits button')];
  const storage = finder.querySelector('.storage');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  let current = 0;
  const interval = 2000;
  const selectionHold = 5000;
  let holdUntil = 0;
  let visible = false;
  let timer;

  function select(index) {
    current = index;
    choices.forEach((button, i) => {
      button.setAttribute('aria-pressed', String(i === current));
      document.getElementById(button.getAttribute('aria-controls')).hidden = i !== current;
    });
  }

  function sync() {
    clearTimeout(timer);
    if (!visible || document.hidden || motion.matches) return;
    const remaining = holdUntil - performance.now();
    timer = setTimeout(() => {
      storage.setAttribute('aria-live', 'off');
      select((current + 1) % choices.length);
      sync();
    }, remaining > 0 ? remaining : interval);
  }

  choices.forEach((button, index) => {
    button.addEventListener('click', () => {
      holdUntil = performance.now() + selectionHold;
      storage.setAttribute('aria-live', 'polite');
      select(index);
      sync();
    });
  });
  document.addEventListener('visibilitychange', sync);
  motion.addEventListener('change', sync);
  new IntersectionObserver(([entry]) => {
    visible = entry.intersectionRatio >= 0.25;
    sync();
  }, {threshold: 0.25}).observe(finder);
})();
