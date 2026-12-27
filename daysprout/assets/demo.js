// A 20-day, one-time reminder. Match Occurrence.stage and the default five-day window.
(() => {
  const root = document.querySelector('.simulator');
  if (!root) return;
  const controls = root.querySelector('.controls');
  const play = controls.querySelector('button');
  const slider = controls.querySelector('input');
  const percent = controls.querySelector('output');
  const cards = [...root.querySelectorAll('.widget')];
  const locale = document.documentElement.lang;
  const date = new Intl.DateTimeFormat(locale, {month: 'short', day: 'numeric'}).format(new Date(2026, 4, 21));
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let elapsed = 0;
  let previous = null;
  let frame = 0;
  let visible = false;
  let playing = !reduced.matches;
  let last = -1;

  function paint(value) {
    if (value === last) return;
    last = value;
    const stage = Math.floor(value / 20);
    const days = Math.ceil((100 - value) / 5);
    slider.value = value;
    slider.setAttribute('aria-valuetext', value + '%');
    percent.textContent = value + '%';
    for (const card of cards) {
      card.querySelectorAll('.stage').forEach((el, i) => {
        el.classList.toggle('active', i === stage);
        el.setAttribute('aria-hidden', String(i !== stage || days <= 5));
      });
      const remaining = card.querySelector('.remaining');
      const time = card.querySelector('time');
      remaining.hidden = time.hidden = days > 5;
      remaining.textContent = days ? days + ' ' + root.dataset.unit : root.dataset.today;
      time.textContent = date;
      card.classList.toggle('due', days === 0);
      card.classList.toggle('counting', days <= 5);
    }
  }

  function tick(now) {
    if (previous !== null) elapsed = (elapsed + now - previous) % 13000;
    previous = now;
    paint(Math.min(100, Math.floor(elapsed / 105)));
    frame = requestAnimationFrame(tick);
  }
  function sync() {
    cancelAnimationFrame(frame);
    previous = null;
    const title = playing ? play.dataset.pause : play.dataset.play;
    play.setAttribute('aria-label', title);
    play.title = title;
    play.classList.toggle('playing', playing);
    if (playing && visible && !document.hidden) frame = requestAnimationFrame(tick);
  }
  slider.addEventListener('input', () => {
    playing = false;
    elapsed = slider.valueAsNumber * 105;
    paint(slider.valueAsNumber);
    sync();
  });
  play.addEventListener('click', () => {
    playing = !playing;
    if (playing && last === 100) elapsed = 0;
    sync();
  });
  document.addEventListener('visibilitychange', sync);
  reduced.addEventListener('change', () => { if (reduced.matches) { playing = false; sync(); } });
  controls.hidden = false;
  paint(0);
  sync();
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }, {threshold: 0.25}).observe(root);
})();
