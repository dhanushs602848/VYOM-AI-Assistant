/**
 * VYOM – Bridge Service (JS side)
 * Wraps QWebChannel communication with a mock fallback for browser dev mode.
 */

class BridgeService {
  constructor() {
    this._bridge = null;
    this._ready = false;
    this._queue = [];
    this._handlers = {};
    this._init();
  }

  _init() {
    if (typeof QWebChannel !== 'undefined' && typeof qt !== 'undefined') {
      new QWebChannel(qt.webChannelTransport, (channel) => {
        this._bridge = channel.objects.vyomBridge;
        this._ready = true;
        this._connectSignals();
        this._flushQueue();
        console.log('[Bridge] QWebChannel connected.');
      });
    } else {
      // Browser dev mode – mock bridge
      console.warn('[Bridge] QWebChannel not available. Running in mock mode.');
      this._bridge = this._createMockBridge();
      this._ready = true;
      setTimeout(() => this._flushQueue(), 100);
    }
  }

  _connectSignals() {
    if (!this._bridge) return;
    const signals = [
      'assistantResponse', 'assistantStateChanged', 'speechRecognized',
      'ttsStarted', 'ttsFinished', 'notificationReceived',
      'conversationsLoaded', 'messagesLoaded', 'notesLoaded',
      'tasksLoaded', 'remindersLoaded', 'settingsLoaded',
      'weatherLoaded', 'microphoneDevicesLoaded',
    ];
    signals.forEach(sig => {
      if (this._bridge[sig]) {
        this._bridge[sig].connect((data) => {
          this._emit(sig, data);
        });
      }
    });
  }

  _emit(event, data) {
    const handlers = this._handlers[event] || [];
    handlers.forEach(fn => {
      try { fn(data); } catch (e) { console.error('[Bridge] Handler error:', e); }
    });
  }

  on(event, handler) {
    if (!this._handlers[event]) this._handlers[event] = [];
    this._handlers[event].push(handler);
    return () => { this._handlers[event] = this._handlers[event].filter(h => h !== handler); };
  }

  _call(method, ...args) {
    if (this._ready && this._bridge) {
      this._bridge[method]?.(...args);
    } else {
      this._queue.push({ method, args });
    }
  }

  _flushQueue() {
    while (this._queue.length) {
      const { method, args } = this._queue.shift();
      this._bridge[method]?.(...args);
    }
  }

  // ── API ───────────────────────────────────────────
  sendMessage(text) { this._call('sendTextMessage', text); }
  activateMic()     { this._call('activateMicrophone'); }
  stopMic()         { this._call('stopMicrophone'); }
  stopSpeaking()    { this._call('stopSpeaking'); }
  newConversation() { this._call('newConversation'); }
  clearConversation(){ this._call('clearConversation'); }
  loadConversations(){ this._call('loadConversations'); }
  loadConversation(id){ this._call('loadConversation', id); }
  deleteConversation(id){ this._call('deleteConversation', id); }
  loadMessages()    { this._call('loadMessages'); }
  greet()           { this._call('greet'); }

  createNote(title, content, category='General'){ this._call('createNote', title, content, category); }
  loadNotes(search=''){ this._call('loadNotes', search); }
  updateNote(id, title, content, cat){ this._call('updateNote', id, title, content, cat); }
  deleteNote(id){ this._call('deleteNote', id); }

  createTask(title, desc='', priority='medium', due=''){ this._call('createTask', title, desc, priority, due); }
  loadTasks(){ this._call('loadTasks'); }
  completeTask(id){ this._call('completeTask', id); }
  deleteTask(id){ this._call('deleteTask', id); }

  createReminder(title, desc, remind_at){ this._call('createReminder', title, desc, remind_at); }
  loadReminders(){ this._call('loadReminders'); }
  dismissReminder(id){ this._call('dismissReminder', id); }
  deleteReminder(id){ this._call('deleteReminder', id); }

  loadSettings(){ this._call('loadSettings'); }
  updateSettings(obj){ this._call('updateSettings', JSON.stringify(obj)); }

  loadWeather(city='Bangalore'){ this._call('loadWeather', city); }
  loadMicDevices(){ this._call('loadMicrophoneDevices'); }
  openApplication(name){ this._call('openApplication', name); }
  openURL(url){ this._call('openURL', url); }
  webSearch(engine, query){ this._call('webSearch', engine, query); }
  takeScreenshot(){ this._call('takeScreenshot'); }
  clearAllData(){ this._call('clearAllData'); }

  // ── Mock Bridge (dev mode) ────────────────────────
  _createMockBridge() {
    const self = this;
    const mockResponses = [
      "Hello! I'm VYOM running in mock mode (no Python backend connected). In the full application, I'll be powered by Google Gemini AI!",
      "This is a demo response. Connect the Python backend to get real AI responses.",
      "VYOM is ready to assist you with conversations, notes, tasks, reminders, and much more!",
    ];
    let respIdx = 0;

    return {
      sendTextMessage: (text) => {
        setTimeout(() => {
          self._emit('assistantStateChanged', 'processing');
          setTimeout(() => {
            const resp = mockResponses[respIdx++ % mockResponses.length];
            self._emit('assistantResponse', resp);
            self._emit('assistantStateChanged', 'idle');
          }, 1200);
        }, 100);
      },
      activateMicrophone: () => {
        self._emit('assistantStateChanged', 'listening');
        setTimeout(() => {
          self._emit('speechRecognized', 'Mock voice input recognized');
          self._emit('assistantStateChanged', 'idle');
        }, 2000);
      },
      stopMicrophone: () => self._emit('assistantStateChanged', 'idle'),
      stopSpeaking: () => {},
      newConversation: () => {},
      clearConversation: () => {},
      loadConversations: () => self._emit('conversationsLoaded', '[]'),
      loadConversation: () => {},
      deleteConversation: () => self._emit('conversationsLoaded', '[]'),
      loadMessages: () => self._emit('messagesLoaded', '[]'),
      greet: () => {
        setTimeout(() => {
          self._emit('assistantResponse', 'Namaste! VYOM is ready. How can I help you?');
          self._emit('assistantStateChanged', 'speaking');
          setTimeout(() => self._emit('assistantStateChanged', 'idle'), 2000);
        }, 500);
      },
      createNote: (t,c,cat) => {
        self._emit('notificationReceived', JSON.stringify({title:'Note Saved',message:`"${t}" saved.`,type:'success'}));
        self._emit('notesLoaded', JSON.stringify([{id:1,title:t,content:c,category:cat,created_at:new Date().toISOString(),updated_at:new Date().toISOString()}]));
      },
      loadNotes: () => self._emit('notesLoaded', '[]'),
      updateNote: () => {},
      deleteNote: () => {},
      createTask: (t) => {
        self._emit('notificationReceived', JSON.stringify({title:'Task Added',message:`"${t}" added.`,type:'success'}));
        self._emit('tasksLoaded', JSON.stringify([{id:1,title:t,priority:'medium',is_completed:0,created_at:new Date().toISOString()}]));
      },
      loadTasks: () => self._emit('tasksLoaded', '[]'),
      completeTask: () => {},
      deleteTask: () => {},
      createReminder: (t) => {
        self._emit('notificationReceived', JSON.stringify({title:'Reminder Set',message:`"${t}" scheduled.`,type:'success'}));
        self._emit('remindersLoaded', JSON.stringify([]));
      },
      loadReminders: () => self._emit('remindersLoaded', '[]'),
      dismissReminder: () => {},
      deleteReminder: () => {},
      loadSettings: () => self._emit('settingsLoaded', '{}'),
      updateSettings: () => self._emit('notificationReceived', JSON.stringify({title:'Settings',message:'Saved.',type:'success'})),
      loadWeather: () => self._emit('weatherLoaded', JSON.stringify({available:false,error:'Mock mode',message:'Connect backend for weather.'})),
      loadMicrophoneDevices: () => self._emit('microphoneDevicesLoaded', '[]'),
      openApplication: () => {},
      openURL: () => {},
      webSearch: () => {},
      takeScreenshot: () => {},
      clearAllData: () => {},
    };
  }
}

export const bridge = new BridgeService();
