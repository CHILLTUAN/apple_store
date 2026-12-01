'use strict';
// Keep errors visible until dismissed. No network calls or business mutations.
document.querySelectorAll('[data-dismiss-flash]').forEach((button) => {
  button.addEventListener('click', () => button.closest('.admin-flash')?.remove());
});
document.querySelectorAll('[data-password-toggle]').forEach((button) => {
  button.addEventListener('click', () => {
    const input = document.getElementById(button.dataset.passwordToggle);
    if (!(input instanceof HTMLInputElement)) return;
    const reveal = input.type === 'password';
    input.type = reveal ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(reveal));
    button.setAttribute('aria-label', reveal ? 'Ẩn mật khẩu' : 'Hiện mật khẩu');
  });
});
