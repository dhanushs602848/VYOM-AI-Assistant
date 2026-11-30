/**
 * VYOM – Main JS entry point (router + app init)
 */
import '@/styles/main.css';
import '@/styles/dashboard.css';
import '@/styles/animations.css';
import 'highlight.js/styles/github-dark.css';

import { bridge } from '@/services/bridge.js';
import { appState } from '@/services/state.js';
import { VyomScene } from '@/scenes/VyomScene.js';
import { Waveform } from '@/components/Waveform.js';
import { ChatInterface } from '@/components/ChatInterface.js';
import { NotificationManager } from '@/components/Notification.js';

// ── App Shell ────────────────────────────────────────────────
const app = document.getElementById('app');

const NAV_ITEMS = [
  { id: 'home',     icon: '🏠', label: 'Home' },
  { id: 'assistant',icon: '🤖', label: 'AI Assistant' },
  { id: 'history',  icon: '💬', label: 'History' },
  { id: 'notes',    icon: '📝', label: 'Notes' },
  { id: 'tasks',    icon: '✅', label: 'Tasks' },
  { id: 'reminders',icon: '⏰', label: 'Reminders' },
  { id: 'tools',    icon: '🛠️', label: 'Smart Tools' },
  { id: 'settings', icon: '⚙️', label: 'Settings' },
  { id: 'about',    icon: 'ℹ️', label: 'About VYOM' },
];

function buildShell() {
  app.innerHTML = `
    <div class="app-shell" id="app-shell">
      <!-- Sidebar -->
      <aside class="sidebar" id="sidebar">
        <div class="sidebar-logo">
          <div class="sidebar-logo-icon">V</div>
          <span class="sidebar-logo-text">VYOM</span>
        </div>
        <nav class="sidebar-nav" id="sidebar-nav">
          ${NAV_ITEMS.map(n => `
            <div class="nav-item ${n.id === 'home' ? 'active' : ''}" data-page="${n.id}">
              <span class="nav-icon">${n.icon}</span>
              <span class="nav-label">${n.label}</span>
            </div>
          `).join('')}
        </nav>
        <div class="sidebar-toggle">
          <button class="btn btn-ghost w-full" id="sidebar-toggle-btn" style="justify-content:center;">
            <span id="toggle-icon">▶</span>
          </button>
        </div>
      </aside>

      <!-- Top Bar -->
      <header class="topbar">
        <span class="topbar-title" id="page-title">Home</span>
        <div class="topbar-actions">
          <div class="status-pill">
            <span class="status-dot" id="online-dot"></span>
            <span id="online-label">Checking...</span>
          </div>
          <div class="status-pill" id="mic-pill" style="display:none;">
            <span class="status-dot listening"></span>
            <span>Listening</span>
          </div>
          <button class="btn btn-ghost" onclick="navigateTo('settings')" title="Settings">⚙️</button>
        </div>
      </header>

      <!-- Main Content -->
      <main class="main-content" id="main-content">
        <!-- Pages injected here -->
      </main>
    </div>

    <!-- Toast container is appended by NotificationManager -->
  `;
}

// ── Page Rendering ───────────────────────────────────────────
function renderHomePage() {
  return `
    <div class="page active" id="page-home" style="padding:0;overflow:hidden;">
      <div class="home-container" style="height:100%;padding:24px;">
        <!-- Center: Orb + Voice Controls -->
        <div class="home-center">
          <div class="greeting-text">
            <h2 id="greeting-text">Good ${getGreeting()}, Welcome to VYOM!</h2>
            <p>Your intelligent AI assistant — say <strong style="color:var(--accent-cyan)">Namaste Vyom</strong> or type below</p>
          </div>

          <div class="orb-container">
            <canvas id="vyom-canvas"></canvas>
            <div class="orb-status-label" id="orb-status">IDLE</div>
          </div>

          <div class="waveform-container" id="waveform-wrap">
            <canvas id="waveform-canvas" width="400" height="60"></canvas>
          </div>

          <div class="voice-controls">
            <button class="mic-btn" id="mic-btn" title="Push to talk">🎙️</button>
            <div class="text-input-row">
              <input type="text" id="home-input" placeholder="Ask VYOM anything..." />
              <button class="send-btn" id="home-send-btn" title="Send">➤</button>
            </div>
          </div>

          <!-- Quick commands -->
          <div class="quick-commands">
            <div class="quick-cmd" data-cmd="What time is it?">🕐 Time</div>
            <div class="quick-cmd" data-cmd="Open Notepad">📝 Notepad</div>
            <div class="quick-cmd" data-cmd="Search Google for AI news">🔍 Search</div>
            <div class="quick-cmd" data-cmd="Tell me a fun fact">🎲 Fun Fact</div>
          </div>
        </div>

        <!-- Right Panel -->
        <div class="right-panel">
          <div class="panel-card" id="datetime-card">
            <h4>📅 Date & Time</h4>
            <div id="current-time" style="font-size:2rem;font-weight:700;font-family:var(--font-display);color:var(--accent-cyan);"></div>
            <div id="current-date" style="color:var(--text-secondary);margin-top:4px;font-size:0.85rem;"></div>
          </div>

          <div class="panel-card">
            <h4>🤖 AI Status</h4>
            <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
              <span class="status-dot" id="ai-status-dot"></span>
              <span id="ai-status-text" style="font-size:0.85rem;">Initializing...</span>
            </div>
            <div style="font-size:0.78rem;color:var(--text-muted);">Model: <span id="home-model-name">Gemini 1.5 Flash</span></div>
          </div>

          <div class="panel-card">
            <h4>⚡ Quick Actions</h4>
            <div style="display:flex;flex-direction:column;gap:8px;">
              ${[
                ['📝','New Note', "navigateTo('notes')"],
                ['✅','Add Task', "navigateTo('tasks')"],
                ['⏰','Set Reminder', "navigateTo('reminders')"],
                ['🛠️','Smart Tools', "navigateTo('tools')"],
              ].map(([icon,label,fn]) => `
                <button class="btn btn-ghost" onclick="${fn}" style="justify-content:flex-start;gap:10px;font-size:0.85rem;">
                  <span>${icon}</span><span>${label}</span>
                </button>
              `).join('')}
            </div>
          </div>

          <div class="panel-card">
            <h4>📊 Today's Stats</h4>
            <div id="today-stats" style="display:flex;flex-direction:column;gap:6px;font-size:0.85rem;">
              <div style="display:flex;justify-content:space-between;"><span>Pending Tasks</span><span id="stat-tasks" class="text-accent">...</span></div>
              <div style="display:flex;justify-content:space-between;"><span>Notes</span><span id="stat-notes" class="text-accent">...</span></div>
              <div style="display:flex;justify-content:space-between;"><span>Reminders</span><span id="stat-reminders" class="text-accent">...</span></div>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderAssistantPage() {
  return `<div class="page" id="page-assistant" style="padding:0;"><div id="chat-wrapper" style="height:100%;"></div></div>`;
}

function renderHistoryPage() {
  return `
    <div class="page" id="page-history">
      <div class="page-header">
        <h2>💬 Conversation History</h2>
        <button class="btn btn-ghost" onclick="bridge.loadConversations()">🔄 Refresh</button>
      </div>
      <div id="history-list" style="display:flex;flex-direction:column;gap:10px;overflow-y:auto;flex:1;">
        <div class="empty-state"><div class="empty-icon">💬</div><h3>Loading conversations...</h3></div>
      </div>
    </div>
  `;
}

function renderNotesPage() {
  return `
    <div class="page" id="page-notes">
      <div class="page-header">
        <h2>📝 Notes</h2>
        <div class="page-header-actions">
          <input type="text" id="notes-search" placeholder="Search notes..." style="width:200px;" oninput="bridge.loadNotes(this.value)" />
          <button class="btn btn-primary" onclick="showNoteModal()">+ New Note</button>
        </div>
      </div>
      <div class="notes-grid" id="notes-grid">
        <div class="empty-state"><div class="empty-icon">📝</div><h3>No notes yet</h3><p>Create your first note!</p></div>
      </div>
    </div>
  `;
}

function renderTasksPage() {
  return `
    <div class="page" id="page-tasks">
      <div class="page-header">
        <h2>✅ Tasks</h2>
        <button class="btn btn-primary" onclick="showTaskModal()">+ Add Task</button>
      </div>
      <div class="stats-strip">
        <div class="stat-box"><div class="stat-value" id="task-total">0</div><div class="stat-label">Total</div></div>
        <div class="stat-box"><div class="stat-value" id="task-pending" style="color:var(--warning)">0</div><div class="stat-label">Pending</div></div>
        <div class="stat-box"><div class="stat-value" id="task-done" style="color:var(--success)">0</div><div class="stat-label">Completed</div></div>
      </div>
      <div class="task-list" id="task-list" style="flex:1;">
        <div class="empty-state"><div class="empty-icon">✅</div><h3>No tasks yet</h3><p>Add your first task!</p></div>
      </div>
    </div>
  `;
}

function renderRemindersPage() {
  return `
    <div class="page" id="page-reminders">
      <div class="page-header">
        <h2>⏰ Reminders</h2>
        <button class="btn btn-primary" onclick="showReminderModal()">+ New Reminder</button>
      </div>
      <div class="reminder-list" id="reminder-list" style="flex:1;overflow-y:auto;">
        <div class="empty-state"><div class="empty-icon">⏰</div><h3>No reminders set</h3><p>Create a reminder to get notified.</p></div>
      </div>
    </div>
  `;
}

function renderToolsPage() {
  const tools = [
    { icon:'🧮', name:'Calculator', desc:'Quick math', action:"runTool('calculator')" },
    { icon:'📝', name:'Notes', desc:'Quick note', action:"navigateTo('notes')" },
    { icon:'✅', name:'Tasks', desc:'Task manager', action:"navigateTo('tasks')" },
    { icon:'⏰', name:'Reminders', desc:'Set reminders', action:"navigateTo('reminders')" },
    { icon:'🌐', name:'Google', desc:'Web search', action:"bridge.openURL('https://www.google.com')" },
    { icon:'▶️', name:'YouTube', desc:'Video search', action:"bridge.openURL('https://www.youtube.com')" },
    { icon:'📰', name:'Wikipedia', desc:'Look it up', action:"bridge.openURL('https://www.wikipedia.org')" },
    { icon:'📌', name:'Notepad', desc:'Open Notepad', action:"bridge.openApplication('notepad')" },
    { icon:'🖩', name:'Calc App', desc:'Open Calculator', action:"bridge.openApplication('calculator')" },
    { icon:'📁', name:'Files', desc:'File Explorer', action:"bridge.openApplication('file_explorer')" },
    { icon:'📸', name:'Screenshot', desc:'Capture screen', action:"bridge.takeScreenshot()" },
    { icon:'⏱️', name:'Time & Date', desc:'Current time', action:"showTimeTool()" },
  ];
  return `
    <div class="page" id="page-tools">
      <div class="page-header"><h2>🛠️ Smart Tools</h2></div>
      <div class="tools-grid">
        ${tools.map(t => `
          <div class="tool-card" onclick="${t.action}">
            <div class="tool-icon">${t.icon}</div>
            <div class="tool-name">${t.name}</div>
            <div class="tool-desc">${t.desc}</div>
          </div>
        `).join('')}
      </div>
      <div id="tool-output" style="margin-top:24px;"></div>
    </div>
  `;
}

function renderSettingsPage() {
  return `
    <div class="page" id="page-settings">
      <div class="page-header"><h2>⚙️ Settings</h2></div>
      <div class="settings-layout">
        <div class="settings-nav">
          ${['General','Voice','Appearance','AI Configuration','Privacy'].map((s,i) => `
            <div class="settings-nav-item ${i===0?'active':''}" onclick="showSettingsSection(this,'${s}')">${s}</div>
          `).join('')}
        </div>
        <div class="settings-content" id="settings-content">
          <div id="settings-general">
            <div class="settings-section">
              <h3>General</h3>
              <div class="setting-row">
                <div class="setting-info"><h4>Application Theme</h4><p>Switch between dark and light mode</p></div>
                <div class="setting-control">
                  <select id="theme-select" onchange="applyTheme(this.value)">
                    <option value="dark">Dark (Default)</option>
                    <option value="light">Light</option>
                  </select>
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Start with Greeting</h4><p>Play greeting on launch</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-greeting" onclick="toggleSetting(this,'greet_on_start')"></div></div>
              </div>
            </div>
            <div class="settings-section">
              <h3>AI Configuration</h3>
              <div class="setting-row">
                <div class="setting-info"><h4>Gemini API Key</h4><p>Get a free key at aistudio.google.com</p></div>
                <div class="setting-control">
                  <input type="password" id="gemini-key-input" placeholder="AIza..." style="font-size:0.85rem;" />
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>AI Model</h4><p>Select the Gemini model</p></div>
                <div class="setting-control">
                  <select id="model-select">
                    <option value="gemini-1.5-flash">Gemini 1.5 Flash (Recommended)</option>
                    <option value="gemini-1.5-pro">Gemini 1.5 Pro</option>
                    <option value="gemini-2.0-flash">Gemini 2.0 Flash</option>
                  </select>
                </div>
              </div>
              <div style="margin-top:16px;">
                <button class="btn btn-primary" onclick="saveAISettings()">💾 Save AI Settings</button>
              </div>
            </div>
            <div class="settings-section">
              <h3>Voice</h3>
              <div class="setting-row">
                <div class="setting-info"><h4>Wake Word Detection</h4><p>Listen for "Namaste Vyom" in background</p></div>
                <div class="setting-control"><div class="toggle" id="toggle-wakeword" onclick="toggleSetting(this,'wake_word_enabled')"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Speech Rate</h4><p>How fast VYOM speaks (100-300)</p></div>
                <div class="setting-control">
                  <input type="range" id="speech-rate" min="100" max="300" value="175"
                    onchange="document.getElementById('speech-rate-val').textContent=this.value"
                    oninput="document.getElementById('speech-rate-val').textContent=this.value"
                    style="width:100%;" />
                  <span id="speech-rate-val" style="font-size:0.8rem;color:var(--accent-cyan)">175</span>
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Speech Volume</h4><p>VYOM's voice volume</p></div>
                <div class="setting-control">
                  <input type="range" id="speech-volume" min="0" max="100" value="100"
                    onchange="document.getElementById('speech-vol-val').textContent=this.value+'%'"
                    style="width:100%;" />
                  <span id="speech-vol-val" style="font-size:0.8rem;color:var(--accent-cyan)">100%</span>
                </div>
              </div>
            </div>
            <div class="settings-section">
              <h3>Appearance</h3>
              <div class="setting-row">
                <div class="setting-info"><h4>3D Orb Effects</h4><p>Show interactive 3D assistant</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-3d" onclick="toggle3DEffects(this)"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Animations</h4><p>UI transitions and micro-animations</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-anim" onclick="toggleSetting(this,'animations_enabled')"></div></div>
              </div>
            </div>
            <div class="settings-section">
              <h3>Privacy & Data</h3>
              <div style="display:flex;gap:12px;flex-wrap:wrap;">
                <button class="btn btn-danger" onclick="confirmClearData()">🗑 Clear All Data</button>
                <button class="btn btn-ghost" onclick="bridge.loadSettings()">🔄 Reload Settings</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderAboutPage() {
  return `
    <div class="page" id="page-about">
      <div style="max-width:700px;margin:0 auto;">
        <div style="text-align:center;padding:40px 0;">
          <div style="font-size:4rem;margin-bottom:16px;">🌌</div>
          <h1 style="font-family:var(--font-display);font-size:3rem;background:linear-gradient(135deg,var(--accent-cyan),var(--accent-violet));-webkit-background-clip:text;-webkit-text-fill-color:transparent;margin-bottom:8px;">VYOM</h1>
          <p style="font-size:1.1rem;color:var(--accent-purple);font-style:italic;margin-bottom:4px;">Intelligence Beyond Boundaries</p>
          <p style="color:var(--text-muted);font-size:0.85rem;">Version 1.0.0</p>
        </div>
        <div class="card" style="margin-bottom:20px;">
          <h3 style="margin-bottom:12px;color:var(--accent-cyan);">About VYOM</h3>
          <p style="color:var(--text-secondary);line-height:1.8;">VYOM is a next-generation desktop AI voice assistant that combines artificial intelligence, voice recognition, natural language processing, and interactive 3D graphics into a premium productivity experience.</p>
        </div>
        <div class="card" style="margin-bottom:20px;">
          <h3 style="margin-bottom:16px;color:var(--accent-cyan);">Technology Stack</h3>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
            ${[
              ['🐍','Python 3.13','Core application engine'],
              ['🖥️','PySide6','Desktop framework + WebEngine'],
              ['🤖','Google Gemini','AI intelligence'],
              ['🌐','Three.js','3D interactive graphics'],
              ['⚡','Vite','Frontend build tool'],
              ['🗄️','SQLite','Local persistent storage'],
              ['🎙️','SpeechRecognition','Voice input'],
              ['🔊','pyttsx3','Text-to-speech'],
            ].map(([icon,name,desc]) => `
              <div style="display:flex;align-items:center;gap:10px;padding:10px;background:var(--bg-secondary);border-radius:var(--radius-md);">
                <span style="font-size:1.3rem;">${icon}</span>
                <div><div style="font-weight:600;font-size:0.875rem;">${name}</div><div style="font-size:0.75rem;color:var(--text-muted);">${desc}</div></div>
              </div>
            `).join('')}
          </div>
        </div>
        <div class="card">
          <h3 style="margin-bottom:12px;color:var(--accent-cyan);">Voice Activation</h3>
          <p style="color:var(--text-secondary);margin-bottom:12px;">Say <strong style="color:var(--accent-cyan);">"Namaste Vyom"</strong> or <strong style="color:var(--accent-purple);">"Hey Vyom"</strong> to activate, or use Push-to-Talk.</p>
          <div style="background:var(--bg-secondary);border-radius:var(--radius-md);padding:14px;border:1px solid var(--border-accent);">
            <p style="font-size:0.85rem;color:var(--text-muted);">💡 <strong>Tip:</strong> Push-to-Talk always works. Online wake-word detection is a bonus feature when connected to the internet.</p>
          </div>
        </div>
      </div>
    </div>
  `;
}

// ── Initialization ───────────────────────────────────────────
let scene = null;
let waveform = null;
let chatInterface = null;
let notifications = null;
let notesCache = [];

window.bridge = bridge;

function init() {
  buildShell();
  notifications = new NotificationManager();

  // Render all pages
  const main = document.getElementById('main-content');
  main.innerHTML = [
    renderHomePage(),
    renderAssistantPage(),
    renderHistoryPage(),
    renderNotesPage(),
    renderTasksPage(),
    renderRemindersPage(),
    renderToolsPage(),
    renderSettingsPage(),
    renderAboutPage(),
  ].join('');

  // Setup Three.js
  setupOrb();
  // Waveform
  setupWaveform();
  // Chat
  setupChat();
  // Navigation
  setupNav();
  // Bridge listeners
  setupBridgeListeners();
  // Clock
  updateClock();
  setInterval(updateClock, 1000);
  // Load initial data
  setTimeout(() => {
    bridge.loadTasks();
    bridge.loadNotes('');
    bridge.loadReminders();
    bridge.loadSettings();
  }, 1000);
  // Online status
  updateOnlineStatus();
}

function setupOrb() {
  if (!VyomScene.isWebGLAvailable()) {
    document.getElementById('vyom-canvas').outerHTML = `
      <div style="width:400px;height:400px;border-radius:50%;background:radial-gradient(circle,rgba(0,217,255,0.2),rgba(139,92,246,0.2),transparent);border:2px solid rgba(0,217,255,0.3);display:flex;align-items:center;justify-content:center;">
        <span style="font-size:3rem;">🌌</span>
      </div>`;
    return;
  }
  const canvas = document.getElementById('vyom-canvas');
  if (canvas) {
    scene = new VyomScene(canvas);
    if (!canvas.dataset.orbBound) {
      canvas.dataset.orbBound = '1';
      canvas.addEventListener('click', () => {
        if (appState.get('assistantState') === 'idle') {
          bridge.activateMic();
        }
      });
    }
  }
}

function setupWaveform() {
  const canvas = document.getElementById('waveform-canvas');
  if (canvas) waveform = new Waveform(canvas);
}

function setupChat() {
  const wrapper = document.getElementById('chat-wrapper');
  if (wrapper) {
    chatInterface = new ChatInterface(wrapper, bridge, notifications);
  }
}

function setupNav() {
  document.getElementById('sidebar-nav').addEventListener('click', (e) => {
    const item = e.target.closest('[data-page]');
    if (item) navigateTo(item.dataset.page);
  });
  document.getElementById('sidebar-toggle-btn').addEventListener('click', toggleSidebar);

  // Home input
  const homeInput = document.getElementById('home-input');
  const homeSend  = document.getElementById('home-send-btn');
  if (homeInput && homeSend) {
    homeSend.addEventListener('click', () => sendHomeMessage());
    homeInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') sendHomeMessage(); });
  }
  // Home quick cmds
  document.querySelectorAll('#page-home .quick-cmd').forEach(el => {
    el.addEventListener('click', () => {
      const cmd = el.dataset.cmd;
      if (cmd) { homeInput && (homeInput.value = cmd); sendHomeMessage(); }
    });
  });
  // Home mic
  const micBtn = document.getElementById('mic-btn');
  if (micBtn) {
    micBtn.addEventListener('click', () => {
      if (appState.get('assistantState') === 'listening') bridge.stopMic();
      else bridge.activateMic();
    });
  }
}

function sendHomeMessage() {
  const input = document.getElementById('home-input');
  if (!input) return;
  const text = input.value.trim();
  if (!text) return;
  input.value = '';
  chatInterface?.addExternalUserMessage(text);
  bridge.sendMessage(text);
}

function setupBridgeListeners() {
  // State changes
  bridge.on('assistantStateChanged', (state) => {
    appState.set('assistantState', state);
    if (scene) scene.setState(state);

    // Update orb label
    const lbl = document.getElementById('orb-status');
    if (lbl) {
      const labels = { idle:'IDLE', listening:'LISTENING...', processing:'THINKING...', speaking:'SPEAKING', error:'ERROR' };
      lbl.textContent = labels[state] || state.toUpperCase();
      lbl.style.color = {
        idle:'var(--accent-cyan)', listening:'var(--accent-cyan)',
        processing:'var(--accent-violet)', speaking:'var(--accent-purple)', error:'var(--error)'
      }[state] || 'var(--accent-cyan)';
    }

    // Mic button state
    const micBtn = document.getElementById('mic-btn');
    if (micBtn) micBtn.classList.toggle('listening', state === 'listening');

    // Waveform
    const waveWrap = document.getElementById('waveform-wrap');
    if (waveWrap) waveWrap.classList.toggle('active', state === 'listening' || state === 'speaking');
    if (waveform) {
      if (state === 'listening' || state === 'speaking') waveform.activate();
      else waveform.deactivate();
    }

    // Mic pill
    const micPill = document.getElementById('mic-pill');
    if (micPill) micPill.style.display = state === 'listening' ? 'flex' : 'none';

    // AI status dot
    const dot = document.getElementById('ai-status-dot');
    const txt = document.getElementById('ai-status-text');
    if (dot && txt) {
      dot.className = `status-dot ${state === 'idle' ? 'online' : state}`;
      txt.textContent = { idle:'Ready', listening:'Listening...', processing:'Thinking...', speaking:'Speaking...', error:'Error' }[state] || state;
    }
  });

  // AI response
  bridge.on('assistantResponse', (text) => {
    // Show brief in right panel
    console.log('[VYOM Response]', text.substring(0, 100));
  });

  // Notifications
  bridge.on('notificationReceived', (json) => {
    try {
      const { title, message, type } = JSON.parse(json);
      notifications.show(title, message, type);
    } catch(e) {}
  });

  // Data loaded
  bridge.on('notesLoaded', (json) => {
    const notes = JSON.parse(json);
    notesCache = notes;
    renderNotes(notes);
    const stat = document.getElementById('stat-notes');
    if (stat) stat.textContent = notes.length;
  });
  bridge.on('tasksLoaded', (json) => {
    renderTasks(JSON.parse(json));
    const tasks = JSON.parse(json);
    const pending = tasks.filter(t => !t.is_completed).length;
    const statEl = document.getElementById('stat-tasks');
    if (statEl) statEl.textContent = pending;
    document.getElementById('task-total')   && (document.getElementById('task-total').textContent   = tasks.length);
    document.getElementById('task-pending') && (document.getElementById('task-pending').textContent = pending);
    document.getElementById('task-done')    && (document.getElementById('task-done').textContent    = tasks.filter(t=>t.is_completed).length);
  });
  bridge.on('remindersLoaded', (json) => {
    renderReminders(JSON.parse(json));
    const stat = document.getElementById('stat-reminders');
    if (stat) stat.textContent = JSON.parse(json).filter(r=>!r.is_dismissed).length;
  });
  bridge.on('conversationsLoaded', (json) => renderHistory(JSON.parse(json)));
  bridge.on('settingsLoaded', (json) => applySettings(JSON.parse(json)));
  bridge.on('speechRecognized', (text) => {
    const input = document.getElementById('home-input');
    if (input) input.value = text;
  });
}

// ── Navigation ───────────────────────────────────────────────
const PAGE_TITLES = {
  home:'Home', assistant:'AI Assistant', history:'History',
  notes:'Notes', tasks:'Tasks', reminders:'Reminders',
  tools:'Smart Tools', settings:'Settings', about:'About VYOM',
};

function navigateTo(pageId) {
  // Hide all pages
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  // Show target
  const target = document.getElementById(`page-${pageId}`);
  if (target) target.classList.add('active');
  // Update nav
  document.querySelectorAll('.nav-item').forEach(item => {
    item.classList.toggle('active', item.dataset.page === pageId);
  });
  // Update title
  document.getElementById('page-title').textContent = PAGE_TITLES[pageId] || pageId;
  appState.set('activePage', pageId);
  // Load data for page
  if (pageId === 'notes') bridge.loadNotes('');
  if (pageId === 'tasks') bridge.loadTasks();
  if (pageId === 'reminders') bridge.loadReminders();
  if (pageId === 'history') bridge.loadConversations();
  if (pageId === 'settings') bridge.loadSettings();
}
window.navigateTo = navigateTo;

function toggleSidebar() {
  const sidebar = document.getElementById('sidebar');
  const shell = document.getElementById('app-shell');
  const icon = document.getElementById('toggle-icon');
  const isOpen = sidebar.classList.toggle('open');
  shell.classList.toggle('sidebar-open', isOpen);
  icon.textContent = isOpen ? '◀' : '▶';
  appState.set('sidebarOpen', isOpen);
}

// ── Notes Rendering ──────────────────────────────────────────
function renderNotes(notes) {
  const grid = document.getElementById('notes-grid');
  if (!grid) return;
  if (!notes.length) {
    grid.innerHTML = `<div class="empty-state"><div class="empty-icon">📝</div><h3>No notes yet</h3><p>Create your first note!</p></div>`;
    return;
  }
  grid.innerHTML = notes.map(n => `
    <div class="note-card" onclick="editNoteById(${n.id})">
      <div class="note-card-title">${esc(n.title)}</div>
      <div class="note-card-content">${esc(n.content)}</div>
      <div class="note-card-footer">
        <span class="note-category-badge">${esc(n.category)}</span>
        <button class="btn btn-danger" style="padding:4px 10px;font-size:0.75rem;" onclick="event.stopPropagation();if(confirm('Delete note?'))bridge.deleteNote(${n.id})">🗑</button>
      </div>
    </div>
  `).join('');
}

function showNoteModal(id=0, title='', content='', category='General') {
  showModal('📝 ' + (id ? 'Edit Note' : 'New Note'), `
    <div style="display:flex;flex-direction:column;gap:14px;">
      <div><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Title</label>
        <input id="modal-note-title" type="text" placeholder="Note title" value="${esc(title)}" /></div>
      <div><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Category</label>
        <input id="modal-note-cat" type="text" placeholder="General" value="${esc(category)}" /></div>
      <div><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Content</label>
        <textarea id="modal-note-content" placeholder="Write your note..." style="min-height:120px;">${esc(content)}</textarea></div>
    </div>
  `, () => {
    const t = document.getElementById('modal-note-title').value.trim();
    const c = document.getElementById('modal-note-content').value.trim();
    const cat = document.getElementById('modal-note-cat').value.trim() || 'General';
    if (!t) return;
    if (id) bridge.updateNote(id, t, c, cat);
    else bridge.createNote(t, c, cat);
    closeModal();
  });
}
window.showNoteModal = showNoteModal;
window.editNote = (id, title, content, category) => showNoteModal(id, title, content, category);
window.editNoteById = (id) => {
  const n = notesCache.find(item => item.id === id);
  if (n) showNoteModal(n.id, n.title, n.content, n.category);
};

// ── Tasks Rendering ──────────────────────────────────────────
function renderTasks(tasks) {
  const list = document.getElementById('task-list');
  if (!list) return;
  if (!tasks.length) {
    list.innerHTML = `<div class="empty-state"><div class="empty-icon">✅</div><h3>No tasks yet</h3><p>Add your first task!</p></div>`;
    return;
  }
  list.innerHTML = tasks.map(t => `
    <div class="task-item ${t.is_completed ? 'completed' : ''}">
      <div class="task-checkbox" onclick="bridge.completeTask(${t.id});this.closest('.task-item').classList.add('completed')">
        ${t.is_completed ? '✓' : ''}
      </div>
      <div class="task-title">${esc(t.title)}</div>
      ${t.due_date ? `<span style="font-size:0.75rem;color:var(--text-muted);">📅 ${t.due_date}</span>` : ''}
      <span class="task-priority priority-${t.priority}">${t.priority}</span>
      <button class="btn btn-icon" style="width:30px;height:30px;" onclick="bridge.deleteTask(${t.id})">🗑</button>
    </div>
  `).join('');
}

function showTaskModal() {
  showModal('✅ New Task', `
    <div style="display:flex;flex-direction:column;gap:14px;">
      <input id="modal-task-title" type="text" placeholder="Task title" />
      <textarea id="modal-task-desc" placeholder="Description (optional)" style="min-height:60px;"></textarea>
      <div style="display:flex;gap:12px;">
        <div style="flex:1;"><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Priority</label>
          <select id="modal-task-prio"><option value="medium">Medium</option><option value="high">High</option><option value="low">Low</option></select></div>
        <div style="flex:1;"><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Due Date</label>
          <input id="modal-task-due" type="date" /></div>
      </div>
    </div>
  `, () => {
    const title = document.getElementById('modal-task-title').value.trim();
    if (!title) return;
    bridge.createTask(title,
      document.getElementById('modal-task-desc').value,
      document.getElementById('modal-task-prio').value,
      document.getElementById('modal-task-due').value
    );
    closeModal();
  });
}
window.showTaskModal = showTaskModal;

// ── Reminders Rendering ──────────────────────────────────────
function renderReminders(reminders) {
  const list = document.getElementById('reminder-list');
  if (!list) return;
  const active = reminders.filter(r => !r.is_dismissed);
  if (!active.length) {
    list.innerHTML = `<div class="empty-state"><div class="empty-icon">⏰</div><h3>No reminders set</h3><p>Create a reminder to get notified.</p></div>`;
    return;
  }
  list.innerHTML = active.map(r => `
    <div class="reminder-item">
      <span class="reminder-icon">⏰</span>
      <div class="reminder-info">
        <div class="reminder-title">${esc(r.title)}</div>
        <div class="reminder-time">${formatTime(r.remind_at)}</div>
      </div>
      <button class="btn btn-ghost" style="padding:4px 10px;font-size:0.75rem;" onclick="bridge.dismissReminder(${r.id})">Dismiss</button>
      <button class="btn btn-icon" style="width:30px;height:30px;" onclick="bridge.deleteReminder(${r.id})">🗑</button>
    </div>
  `).join('');
}

function showReminderModal() {
  const minDate = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  showModal('⏰ New Reminder', `
    <div style="display:flex;flex-direction:column;gap:14px;">
      <input id="modal-rem-title" type="text" placeholder="Reminder title" />
      <textarea id="modal-rem-desc" placeholder="Details (optional)" style="min-height:60px;"></textarea>
      <div><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Date & Time</label>
        <input id="modal-rem-time" type="datetime-local" min="${minDate}" /></div>
    </div>
  `, () => {
    const title = document.getElementById('modal-rem-title').value.trim();
    const time  = document.getElementById('modal-rem-time').value;
    if (!title || !time) { alert('Please fill in title and time.'); return; }
    bridge.createReminder(title, document.getElementById('modal-rem-desc').value, time.replace('T',' ') + ':00');
    closeModal();
  });
}
window.showReminderModal = showReminderModal;

// ── History Rendering ────────────────────────────────────────
function renderHistory(conversations) {
  const list = document.getElementById('history-list');
  if (!list) return;
  if (!conversations.length) {
    list.innerHTML = `<div class="empty-state"><div class="empty-icon">💬</div><h3>No conversations yet</h3><p>Start chatting with VYOM!</p></div>`;
    return;
  }
  list.innerHTML = conversations.map(c => `
    <div class="card" onclick="bridge.loadConversation(${c.id});navigateTo('assistant')" style="cursor:pointer;display:flex;justify-content:space-between;align-items:center;padding:14px 18px;">
      <div>
        <div style="font-weight:600;font-size:0.9rem;">${esc(c.title)}</div>
        <div style="font-size:0.75rem;color:var(--text-muted);margin-top:2px;">${formatTime(c.updated_at)}</div>
      </div>
      <button class="btn btn-danger" style="padding:4px 10px;font-size:0.75rem;" onclick="event.stopPropagation();if(confirm('Delete conversation?'))bridge.deleteConversation(${c.id})">🗑</button>
    </div>
  `).join('');
}

// ── Settings ─────────────────────────────────────────────────
const MODEL_LABELS = {
  'gemini-1.5-flash': 'Gemini 1.5 Flash',
  'gemini-1.5-pro': 'Gemini 1.5 Pro',
  'gemini-2.0-flash': 'Gemini 2.0 Flash',
};

function updateModelLabel(model) {
  const lbl = document.getElementById('home-model-name');
  if (lbl && model) lbl.textContent = MODEL_LABELS[model] || model;
}

function setToggleState(id, enabled) {
  const el = document.getElementById(id);
  if (el) el.classList.toggle('on', Boolean(enabled));
}

function applySettings(settings) {
  if (settings.theme) applyTheme(settings.theme);
  const keyInput = document.getElementById('gemini-key-input');
  if (keyInput && settings.GEMINI_API_KEY !== undefined) keyInput.value = settings.GEMINI_API_KEY;
  const modelSel = document.getElementById('model-select');
  if (modelSel && settings.GEMINI_MODEL) {
    modelSel.value = settings.GEMINI_MODEL;
    updateModelLabel(settings.GEMINI_MODEL);
  }
  if (settings.greet_on_start !== undefined) setToggleState('toggle-greeting', settings.greet_on_start !== 'false');
  if (settings.wake_word_enabled !== undefined) setToggleState('toggle-wakeword', settings.wake_word_enabled === 'true');
  if (settings.animations_enabled !== undefined) setToggleState('toggle-anim', settings.animations_enabled !== 'false');
  if (settings.orb_3d_enabled !== undefined) {
    const orbOn = settings.orb_3d_enabled !== 'false';
    setToggleState('toggle-3d', orbOn);
    if (!orbOn && scene) { scene.destroy(); scene = null; }
    else if (orbOn && !scene) setupOrb();
  }
  if (settings.speech_rate) {
    const r = document.getElementById('speech-rate');
    const rv = document.getElementById('speech-rate-val');
    if (r) r.value = settings.speech_rate;
    if (rv) rv.textContent = settings.speech_rate;
  }
  if (settings.speech_volume) {
    const v = document.getElementById('speech-volume');
    const vv = document.getElementById('speech-vol-val');
    if (v) v.value = settings.speech_volume;
    if (vv) vv.textContent = settings.speech_volume + '%';
  }
}
window.applySettings = applySettings;

function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  appState.set('theme', theme);
  const sel = document.getElementById('theme-select');
  if (sel) sel.value = theme;
}
window.applyTheme = applyTheme;

function saveAISettings() {
  const key   = document.getElementById('gemini-key-input')?.value?.trim();
  const model = document.getElementById('model-select')?.value;
  const rate  = document.getElementById('speech-rate')?.value;
  const vol   = document.getElementById('speech-volume')?.value;
  const settings = {};
  if (key)   settings.GEMINI_API_KEY = key;
  if (model) { settings.GEMINI_MODEL = model; updateModelLabel(model); }
  if (rate)  settings.speech_rate    = rate;
  if (vol)   settings.speech_volume  = vol;
  bridge.updateSettings(settings);
}
window.saveAISettings = saveAISettings;

function toggleSetting(el, key) {
  el.classList.toggle('on');
  bridge.updateSettings({ [key]: el.classList.contains('on') ? 'true' : 'false' });
}
window.toggleSetting = toggleSetting;

function toggle3DEffects(el) {
  el.classList.toggle('on');
  const enabled = el.classList.contains('on');
  if (!enabled) {
    if (scene) { scene.destroy(); scene = null; }
  } else if (!scene) {
    setupOrb();
  }
  bridge.updateSettings({ orb_3d_enabled: enabled.toString() });
}
window.toggle3DEffects = toggle3DEffects;

function showSettingsSection(el, section) {
  document.querySelectorAll('.settings-nav-item').forEach(i => i.classList.remove('active'));
  el.classList.add('active');
}
window.showSettingsSection = showSettingsSection;

function confirmClearData() {
  if (confirm('Are you sure? This will permanently delete all notes, tasks, reminders, and conversations.')) {
    bridge.clearAllData();
    navigateTo('home');
  }
}
window.confirmClearData = confirmClearData;

// ── Tools ────────────────────────────────────────────────────
function runTool(tool) {
  if (tool === 'calculator') {
    const expr = prompt('Enter math expression:');
    if (expr) bridge.sendMessage(`Calculate ${expr}`);
  }
}
window.runTool = runTool;

function showTimeTool() {
  const output = document.getElementById('tool-output');
  if (!output) return;
  const now = new Date();
  output.innerHTML = `
    <div class="card" style="text-align:center;padding:32px;">
      <div style="font-size:3rem;font-weight:800;color:var(--accent-cyan);font-family:var(--font-display);">${now.toLocaleTimeString()}</div>
      <div style="color:var(--text-secondary);margin-top:8px;">${now.toLocaleDateString('en-US',{weekday:'long',year:'numeric',month:'long',day:'numeric'})}</div>
    </div>
  `;
}
window.showTimeTool = showTimeTool;

// ── Modal system ─────────────────────────────────────────────
let _currentModalConfirm = null;
function showModal(title, body, onConfirm) {
  closeModal();
  _currentModalConfirm = onConfirm;
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.id = 'modal-overlay';
  overlay.innerHTML = `
    <div class="modal">
      <div class="modal-header">
        <span class="modal-title">${title}</span>
        <button class="modal-close" onclick="closeModal()">×</button>
      </div>
      ${body}
      <div class="modal-footer">
        <button class="btn btn-ghost" onclick="closeModal()">Cancel</button>
        <button class="btn btn-primary" onclick="_currentModalConfirm && _currentModalConfirm()">Save</button>
      </div>
    </div>
  `;
  overlay.addEventListener('click', (e) => { if (e.target === overlay) closeModal(); });
  document.body.appendChild(overlay);
}
function closeModal() { document.getElementById('modal-overlay')?.remove(); }
window.closeModal = closeModal;
window._currentModalConfirm = null;

// ── Utilities ────────────────────────────────────────────────
function getGreeting() {
  const h = new Date().getHours();
  return h < 12 ? 'Morning' : h < 17 ? 'Afternoon' : 'Evening';
}
function updateClock() {
  const now = new Date();
  const timeEl = document.getElementById('current-time');
  const dateEl = document.getElementById('current-date');
  if (timeEl) timeEl.textContent = now.toLocaleTimeString();
  if (dateEl) dateEl.textContent = now.toLocaleDateString('en-US',{weekday:'long',year:'numeric',month:'long',day:'numeric'});
}
function updateOnlineStatus() {
  const dot = document.getElementById('online-dot');
  const lbl = document.getElementById('online-label');
  const online = navigator.onLine;
  if (dot) dot.className = `status-dot ${online ? 'online' : 'offline'}`;
  if (lbl) lbl.textContent = online ? 'Online' : 'Offline';
}
window.addEventListener('online',  updateOnlineStatus);
window.addEventListener('offline', updateOnlineStatus);

function esc(str) {
  return String(str||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}
function formatTime(str) {
  if (!str) return '';
  try { return new Date(str).toLocaleString(); } catch { return str; }
}

// ── Boot ─────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', init);
