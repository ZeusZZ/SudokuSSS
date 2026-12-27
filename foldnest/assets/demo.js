(() => {
  const choices = document.querySelectorAll('.outfits button');
  for (const choice of choices) {
    choice.addEventListener('click', () => {
      for (const button of choices) {
        const selected = button === choice;
        button.setAttribute('aria-pressed', String(selected));
        document.getElementById(button.getAttribute('aria-controls')).hidden = !selected;
      }
    });
  }
})();
