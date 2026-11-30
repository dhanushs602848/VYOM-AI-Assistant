/**
 * VYOM – Bridge Service (JS side)
 * Wraps QWebChannel communication with a non-network mock fallback for browser dev mode.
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
      console.warn('[Bridge] QWebChannel not available. Running in browser preview mock mode.');
      this._bridge = this._createMockBridge();
      this._ready = true;
      setTimeout(() => this._flushQueue(), 100);
    }
  }

  _connectSignals() {
    if (!this._bridge) return;
    const signals = [
      'assistantResponse', 'assistantResponseChunk', 'assistantStateChanged',
      'speechRecognized', 'ttsStarted', 'ttsFinished', 'audioLevelChanged',
      'confirmationRequested', 'providerChanged', 'notificationReceived',
      'conversationsLoaded', 'messagesLoaded', 'notesLoaded',
      'tasksLoaded', 'remindersLoaded', 'settingsLoaded',
      'providersLoaded', 'providerTestResult', 'wakeWordStatusLoaded',
      'voskDownloadProgress', 'startupStatusLoaded', 'weatherLoaded',
      'microphoneDevicesLoaded', 'microphoneStatusLoaded',
      'micTestLevelChanged', 'micTestStateChanged',
      'voicesLoaded', 'appPausedChanged',
      'agentProgress', 'memoriesLoaded', 'actionLogsLoaded',
      'attachmentInspected', 'folderPicked',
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

  // ── Core Assistant ───────────────────────────────────────────
  sendMessage(text)       { this._call('sendTextMessage', text); }
  stopGeneration()        { this._call('stopGeneration'); }
  confirmAction(id, ok)   { this._call('confirmAction', id, Boolean(ok)); }
  requestLockConfirm()    { this._call('requestLockConfirmation'); }
  activateMic()           { this._call('activateMicrophone'); }
  stopMic()               { this._call('stopMicrophone'); }
  stopListening()         { this._call('stopListening'); }
  stopSpeaking()          { this._call('stopSpeaking'); }
  newConversation()       { this._call('newConversation'); }
  clearConversation()     { this._call('clearConversation'); }
  loadConversations()     { this._call('loadConversations'); }
  loadConversation(id)    { this._call('loadConversation', id); }
  deleteConversation(id)  { this._call('deleteConversation', id); }
  loadMessages()          { this._call('loadMessages'); }
  greet()                 { this._call('greet'); }

  // ── Notes ────────────────────────────────────────────────────
  createNote(title, content, category = 'General') { this._call('createNote', title, content, category); }
  loadNotes(search = '')                           { this._call('loadNotes', search); }
  updateNote(id, title, content, cat)              { this._call('updateNote', id, title, content, cat); }
  deleteNote(id)                                   { this._call('deleteNote', id); }

  // ── Tasks ────────────────────────────────────────────────────
  createTask(title, desc = '', priority = 'medium', due = '') { this._call('createTask', title, desc, priority, due); }
  updateTask(id, title, desc, priority, due)                  { this._call('updateTask', id, title, desc, priority, due); }
  loadTasks()                                                 { this._call('loadTasks'); }
  completeTask(id)                                            { this._call('completeTask', id); }
  toggleTask(id)                                              { this._call('toggleTask', id); }
  deleteTask(id)                                              { this._call('deleteTask', id); }

  // ── Reminders ────────────────────────────────────────────────
  createReminder(title, desc, remind_at)     { this._call('createReminder', title, desc, remind_at); }
  updateReminder(id, title, desc, remind_at) { this._call('updateReminder', id, title, desc, remind_at); }
  loadReminders()                            { this._call('loadReminders'); }
  dismissReminder(id)                        { this._call('dismissReminder', id); }
  deleteReminder(id)                         { this._call('deleteReminder', id); }

  // ── Settings & AI Providers ──────────────────────────────────
  loadSettings()             { this._call('loadSettings'); }
  updateSettings(obj)        { this._call('updateSettings', JSON.stringify(obj)); }
  loadProviders()            { this._call('loadProviders'); }
  saveProviderConfig(obj)    { this._call('saveProviderConfig', JSON.stringify(obj)); }
  clearProviderSecret(id)    { this._call('clearProviderSecret', id); }
  testProvider(id)           { this._call('testProvider', id); }
  checkAllProviders()        { this._call('checkAllProviders'); }

  // ── Voice, Wake Word & Lifecycle ─────────────────────────────
  loadWakeWordStatus()       { this._call('loadWakeWordStatus'); }
  downloadVoskModel()        { this._call('downloadVoskModel'); }
  loadStartupStatus()        { this._call('loadStartupStatus'); }
  setStartupEnabled(val)     { this._call('setStartupEnabled', Boolean(val)); }
  setAppPaused(val)          { this._call('setAppPaused', Boolean(val)); }
  hideToTray()               { this._call('hideToTray'); }
  minimizeWindow()           { this._call('minimizeWindow'); }
  showFloatingAssistant()    { this._call('showFloatingAssistant'); }
  quitApplication()          { this._call('quitApplication'); }

  // ── Utilities ────────────────────────────────────────────────
  loadWeather(city = '')     { this._call('loadWeather', city); }
  loadMicDevices()           { this._call('loadMicrophoneDevices'); }
  refreshMicDevices()        { this._call('refreshMicrophoneDevices'); }
  loadMicStatus()            { this._call('loadMicrophoneStatus'); }
  setMicMuted(muted)         { this._call('setMicrophoneMuted', Boolean(muted)); }
  startMicTest()             { this._call('startMicrophoneTest'); }
  stopMicTest()              { this._call('stopMicrophoneTest'); }
  loadVoices()               { this._call('loadVoices'); }
  openApplication(name)      { this._call('openApplication', name); }
  openURL(url)               { this._call('openURL', url); }
  webSearch(engine, query)   { this._call('webSearch', engine, query); }
  takeScreenshot()           { this._call('takeScreenshot'); }
  clearAllData()             { this._call('clearAllData'); }

  // ── Memory, Agent Action Logs & Multimodal ───────────────────
  loadMemories(search = '')                    { this._call('loadMemories', search); }
  saveMemory(category, content)                { this._call('saveMemory', category, content); }
  updateMemory(id, category, content, pinned)  { this._call('updateMemory', id, category, content, Boolean(pinned)); }
  deleteMemory(id)                             { this._call('deleteMemory', id); }
  clearMemories()                              { this._call('clearMemories'); }
  loadActionLogs()                             { this._call('loadActionLogs'); }
  clearActionLogs()                            { this._call('clearActionLogs'); }
  pickFolderForOrganize()                      { this._call('pickFolderForOrganize'); }
  pickAttachment()                             { this._call('pickAttachment'); }
  inspectAttachment(path)                      { this._call('inspectAttachment', path); }
  sendMultimodalMessage(text, atts, confirmed = false) {
    this._call('sendMultimodalMessage', text, JSON.stringify(atts || []), Boolean(confirmed));
  }

  // ── Mock Bridge (browser dev preview only) ───────────────────
  _createMockBridge() {
    const self = this;
    return {
      sendTextMessage: (text) => {
        self._emit('assistantStateChanged', 'processing');
        setTimeout(() => {
          self._emit('assistantResponse', `Preview mode (no Python backend): received "${text}".`);
          self._emit('assistantStateChanged', 'idle');
        }, 400);
      },
      stopGeneration: () => self._emit('assistantStateChanged', 'idle'),
      confirmAction: () => self._emit('assistantStateChanged', 'idle'),
      requestLockConfirmation: () => {},
      activateMicrophone: () => self._emit('assistantStateChanged', 'idle'),
      stopMicrophone: () => self._emit('assistantStateChanged', 'idle'),
      stopListening: () => self._emit('assistantStateChanged', 'idle'),
      stopSpeaking: () => self._emit('assistantStateChanged', 'idle'),
      newConversation: () => {},
      clearConversation: () => {},
      loadConversations: () => self._emit('conversationsLoaded', '[]'),
      loadConversation: () => {},
      deleteConversation: () => self._emit('conversationsLoaded', '[]'),
      loadMessages: () => self._emit('messagesLoaded', '[]'),
      greet: () => {},
      createNote: () => self._emit('notesLoaded', '[]'),
      loadNotes: () => self._emit('notesLoaded', '[]'),
      updateNote: () => {},
      deleteNote: () => {},
      createTask: () => self._emit('tasksLoaded', '[]'),
      updateTask: () => {},
      loadTasks: () => self._emit('tasksLoaded', '[]'),
      completeTask: () => {},
      toggleTask: () => {},
      deleteTask: () => {},
      createReminder: () => self._emit('remindersLoaded', '[]'),
      updateReminder: () => {},
      loadReminders: () => self._emit('remindersLoaded', '[]'),
      dismissReminder: () => {},
      deleteReminder: () => {},
      loadSettings: () => self._emit('settingsLoaded', '{}'),
      updateSettings: () => {},
      loadProviders: () => self._emit('providersLoaded', JSON.stringify({ providers: [], preferred: 'auto', priority: [], active_label: 'Mock Mode' })),
      saveProviderConfig: () => {},
      clearProviderSecret: () => {},
      testProvider: () => {},
      checkAllProviders: () => {},
      loadWakeWordStatus: () => self._emit('wakeWordStatusLoaded', JSON.stringify({ enabled: false, listening: false, paused: false, mode: 'ptt', model_installed: false, cpu_percent: 0 })),
      downloadVoskModel: () => {},
      loadStartupStatus: () => self._emit('startupStatusLoaded', JSON.stringify({ enabled: false, supported: false })),
      setStartupEnabled: () => {},
      setAppPaused: () => {},
      hideToTray: () => {},
      minimizeWindow: () => {},
      showFloatingAssistant: () => {},
      quitApplication: () => {},
      loadWeather: () => self._emit('weatherLoaded', JSON.stringify({ available: false, error: 'Preview mode' })),
      loadMicrophoneDevices: () => self._emit('microphoneDevicesLoaded', '[]'),
      refreshMicrophoneDevices: () => self._emit('microphoneDevicesLoaded', '[]'),
      loadMicrophoneStatus: () => self._emit('microphoneStatusLoaded', JSON.stringify({ enabled: false, listening: false, paused: false, muted: false, active_device_name: 'Mock Microphone', selection_mode: 'auto', sensitivity: 60 })),
      setMicrophoneMuted: () => {},
      startMicrophoneTest: () => self._emit('micTestStateChanged', JSON.stringify({ running: false, message: 'Preview mode' })),
      stopMicrophoneTest: () => self._emit('micTestStateChanged', JSON.stringify({ running: false, message: 'Stopped' })),
      loadVoices: () => self._emit('voicesLoaded', '[]'),
      openApplication: () => {},
      openURL: () => {},
      webSearch: () => {},
      takeScreenshot: () => {},
      clearAllData: () => {},
      loadMemories: () => self._emit('memoriesLoaded', '[]'),
      saveMemory: () => self._emit('memoriesLoaded', '[]'),
      updateMemory: () => self._emit('memoriesLoaded', '[]'),
      deleteMemory: () => self._emit('memoriesLoaded', '[]'),
      clearMemories: () => self._emit('memoriesLoaded', '[]'),
      loadActionLogs: () => self._emit('actionLogsLoaded', '[]'),
      clearActionLogs: () => self._emit('actionLogsLoaded', '[]'),
      pickFolderForOrganize: () => {},
      pickAttachment: () => {},
      inspectAttachment: () => {},
      sendMultimodalMessage: (text) => self._emit('assistantResponse', `Preview mode: "${text}"`),
    };
  }
}

export const bridge = new BridgeService();
