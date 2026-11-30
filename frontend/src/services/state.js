/**
 * VYOM – Reactive state store (vanilla JS signals pattern)
 */

class StateStore {
  constructor(initial = {}) {
    this._state = { ...initial };
    this._listeners = {};
  }

  get(key) {
    return this._state[key];
  }

  set(key, value) {
    const old = this._state[key];
    this._state[key] = value;
    if (old !== value) {
      (this._listeners[key] || []).forEach(fn => fn(value, old));
      (this._listeners['*'] || []).forEach(fn => fn(key, value, old));
    }
  }

  subscribe(key, fn) {
    if (!this._listeners[key]) this._listeners[key] = [];
    this._listeners[key].push(fn);
    return () => { this._listeners[key] = this._listeners[key].filter(h => h !== fn); };
  }

  subscribeAll(fn) { return this.subscribe('*', fn); }

  getAll() { return { ...this._state }; }
}

export const appState = new StateStore({
  // Assistant
  assistantState: 'idle',      // idle|listening|processing|speaking|error
  currentResponse: '',
  isOnline: navigator.onLine,

  // UI
  activePage: 'home',
  sidebarOpen: false,
  theme: 'dark',
  animationsEnabled: true,

  // Data
  conversations: [],
  messages: [],
  notes: [],
  tasks: [],
  reminders: [],
  settings: {},

  // Voice
  micActive: false,
  speechText: '',
});

// Track online status
window.addEventListener('online',  () => appState.set('isOnline', true));
window.addEventListener('offline', () => appState.set('isOnline', false));
