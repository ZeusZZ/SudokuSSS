const languages = document.querySelector('.languages');
document.addEventListener('click', event => {
  if (!languages.contains(event.target)) languages.open = false;
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && languages.open) {
    languages.open = false;
    languages.querySelector('summary').focus();
  }
});

function toggle(group, change) {
  const buttons = document.querySelectorAll(group);
  buttons.forEach(button => button.addEventListener('click', () => {
    buttons.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
    change(button.dataset);
  }));
}

toggle('[data-device]', ({device}) => {
  document.querySelector('figure').dataset.preview = device;
});
toggle('[data-connection]', ({connection}) => {
  document.querySelector('#usb-step').hidden = connection !== 'usb';
  document.querySelector('#wifi-step').hidden = connection !== 'wifi';
});

const dialog = document.querySelector('dialog');
document.querySelectorAll('[data-platform]').forEach(button => {
  button.addEventListener('click', () => {
    dialog.querySelectorAll('[data-mac]').forEach(item => {
      item.textContent = item.dataset[button.dataset.platform];
    });
    if (dialog.showModal) dialog.showModal();
    else window.alert(dialog.querySelector('p').textContent);
  });
});
dialog?.addEventListener('click', event => {
  const rect = dialog.getBoundingClientRect();
  if (event.target === dialog && (event.clientX < rect.left || event.clientX > rect.right ||
      event.clientY < rect.top || event.clientY > rect.bottom)) dialog.close();
});
