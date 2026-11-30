/**
 * VYOM – Notification Toast component (Lucide vector icons)
 */
import { icon } from '@/utils/icons.js';

export class NotificationManager {
  constructor() {
    this._container = document.createElement('div');
    this._container.className = 'toast-container';
    document.body.appendChild(this._container);
  }

  show(title, message, type = 'info', duration = 4200) {
    const iconMap = {
      success: icon('checkCircle', 18),
      error: icon('xCircle', 18),
      warning: icon('alert', 18),
      info: icon('info', 18),
      brand: `<img src="./assets/branding/vyom-logo.png" alt="VYOM" style="width:20px;height:20px;object-fit:contain;display:block;" />`,
    };
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `
      <span class="toast-icon">${iconMap[type] || icon('info', 18)}</span>
      <div class="toast-body">
        <div class="toast-title">${this._escape(title)}</div>
        ${message ? `<div class="toast-message">${this._escape(message)}</div>` : ''}
      </div>
      <div class="toast-progress" style="width:100%"></div>
    `;
    this._container.appendChild(toast);

    const bar = toast.querySelector('.toast-progress');
    bar.style.transition = `width ${duration}ms linear`;
    requestAnimationFrame(() => { bar.style.width = '0%'; });

    toast.addEventListener('click', () => this._dismiss(toast));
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
    return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }
}
