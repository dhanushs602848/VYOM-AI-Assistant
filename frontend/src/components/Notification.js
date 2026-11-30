/**
 * VYOM – Notification Toast component
 */
export class NotificationManager {
  constructor() {
    this._container = document.createElement('div');
    this._container.className = 'toast-container';
    document.body.appendChild(this._container);
  }

  show(title, message, type = 'info', duration = 4000) {
    const icons = { success: '✅', error: '❌', warning: '⚠️', info: 'ℹ️' };
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `
      <span class="toast-icon">${icons[type] || '💬'}</span>
      <div class="toast-body">
        <div class="toast-title">${this._escape(title)}</div>
        ${message ? `<div class="toast-message">${this._escape(message)}</div>` : ''}
      </div>
      <div class="toast-progress" style="width:100%"></div>
    `;
    this._container.appendChild(toast);

    // Animate progress bar
    const bar = toast.querySelector('.toast-progress');
    bar.style.transition = `width ${duration}ms linear`;
    requestAnimationFrame(() => { bar.style.width = '0%'; });

    // Click to dismiss
    toast.addEventListener('click', () => this._dismiss(toast));

    // Auto-dismiss
    const timer = setTimeout(() => this._dismiss(toast), duration);
    toast.dataset.timer = timer;

    return toast;
  }

  _dismiss(toast) {
    clearTimeout(toast.dataset.timer);
    toast.classList.add('exit');
    toast.addEventListener('animationend', () => toast.remove());
  }

  _escape(str) {
    return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  }
}
