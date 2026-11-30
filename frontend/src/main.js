/**
 * VYOM – Main Application Shell & Three-Column Desktop Controller
 * VYOM – Intelligent AI Voice Assistant | Intelligence Beyond Boundaries.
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
import { icon } from '@/utils/icons.js';

const app = document.getElementById('app');
const BRAND_LOGO_URL = './assets/branding/vyom-logo.png';

const NAV_ITEMS = [
  { id: 'home', icon: 'bot', label: 'Assistant' },
  { id: 'my-spaces', icon: 'notes', label: 'My Spaces' },
  { id: 'activity', icon: 'activity', label: 'Activity' },
];

let scene = null;
let waveform = null;
let chatInterface = null;
let notifications = null;
let notesCache = [];
let tasksCache = [];
let remindersCache = [];
let conversationsCache = [];
let weatherCache = null;
let providersState = { providers: [], preferred: 'auto', priority: [], active_label: 'Checking...' };
let wakeStatus = { enabled: false, listening: false, paused: false, mode: 'ptt', model_installed: false, cpu_percent: 0 };
let micStatus = {
  active_device_name: 'Checking...',
  active_device_type: 'other',
  selection_mode: 'auto',
  muted: false,
  fallback_active: false,
  fallback_reason: '',
  permission_allowed: true,
  sensitivity: 60,
  noise_suppression: true,
  vad_enabled: true,
};
let micDevicesCache = [];
let micTestRunning = false;
let appPaused = false;
let taskFilter = 'all';
let taskSort = 'newest';
let noteCategoryFilter = 'all';
let activeSpaceTab = 'notes';
let activeActivityTab = 'history';

window.bridge = bridge;

// ── App Shell (216px Sidebar | Center Workspace | 340px Right Panel) ────────
function buildShell() {
  app.innerHTML = `
    <div class="app-shell with-right-panel" id="app-shell">
      <aside class="sidebar" id="sidebar">
        <div class="sidebar-logo">
          <img src="${BRAND_LOGO_URL}" alt="VYOM Logo" style="width:38px;height:auto;object-fit:contain;flex-shrink:0;" />
          <div class="sidebar-brand-copy">
            <span class="sidebar-logo-text">VYOM</span>
            <span class="sidebar-subtitle">Personal Assistant</span>
          </div>
        </div>

        <div class="sidebar-new-chat">
          <button class="btn btn-violet btn-sm w-full" id="btn-sidebar-new-chat" onclick="newConversationFromSidebar()" style="justify-content:center;">
            ${icon('plus', 15)} New Conversation
          </button>
        </div>

        <nav class="sidebar-nav" id="sidebar-nav">
          ${NAV_ITEMS.map(n => `
            <div class="nav-item ${n.id === 'home' ? 'active' : ''}" data-page="${n.id}" role="button" tabindex="0" aria-label="${n.label}">
              <span class="nav-icon">${icon(n.icon, 17)}</span>
              <span class="nav-label">${n.label}</span>
            </div>
          `).join('')}
        </nav>

        <div class="sidebar-section-label">Recent Conversations</div>
        <div class="sidebar-recent" id="sidebar-recent-list">
          <div style="font-size:0.76rem;color:var(--text-muted);padding:6px 10px;">No conversations yet.</div>
        </div>

        <div class="sidebar-footer">
          <div class="nav-item" id="nav-settings-btn" data-page="settings" onclick="openSettingsTab('general')" role="button" tabindex="0" style="padding:8px 10px;">
            <span class="nav-icon">${icon('settings', 16)}</span>
            <span class="nav-label">Settings &amp; Preferences</span>
          </div>
          <div class="workspace-pill">
            <img src="${BRAND_LOGO_URL}" alt="VYOM" style="width:24px;height:auto;object-fit:contain;flex-shrink:0;" />
            <div style="flex:1;min-width:0;">
              <div class="truncate" style="font-size:0.78rem;font-weight:600;color:var(--text-primary);">Local Workspace</div>
              <div class="truncate" id="sidebar-status-sub" style="font-size:0.68rem;color:var(--text-secondary);">Desktop Ready</div>
            </div>
            <button class="btn btn-icon" id="sidebar-pause-quick" onclick="togglePauseApp()" title="Pause or Resume Assistant" style="width:28px;height:28px;" aria-label="Pause assistant">
              ${icon('pause', 13)}
            </button>
          </div>
        </div>
      </aside>

      <header class="topbar">
        <div class="topbar-breadcrumb">
          <span class="breadcrumb-root">VYOM</span>
          <span style="color:var(--text-muted);">/</span>
          <span class="topbar-title" id="page-title">Assistant</span>
          <div id="assistant-mode-switch" class="flex items-center gap-1" style="margin-left:12px;">
            <button class="btn btn-ghost btn-sm" id="btn-mode-orb" onclick="navigateTo('home')" style="padding:4px 10px;font-size:0.74rem;">Orb</button>
            <button class="btn btn-ghost btn-sm" id="btn-mode-chat" onclick="navigateTo('assistant')" style="padding:4px 10px;font-size:0.74rem;">Chat</button>
          </div>
        </div>

        <div class="topbar-actions">
          <div class="privacy-pill" id="mic-privacy-pill" title="Real-time microphone privacy status">
            <span id="mic-privacy-icon">${icon('micOff', 14)}</span>
            <span id="mic-privacy-label">Mic Off (PTT)</span>
          </div>
          <div class="status-pill" title="Connected AI provider" style="cursor:pointer;" onclick="openSettingsTab('providers')">
            <span class="status-dot online" id="online-dot"></span>
            <span id="topbar-provider-label">Checking AI...</span>
          </div>
          <button class="btn btn-ghost btn-sm" onclick="bridge.showFloatingAssistant()" title="Open Floating Assistant">${icon('maximize', 14)} Floating</button>
          <button class="btn btn-ghost btn-sm" onclick="bridge.hideToTray()" title="Minimize to System Tray">${icon('eyeOff', 14)} Tray</button>
        </div>
      </header>

      <main class="main-content" id="main-content"></main>

      <aside class="right-panel" id="right-panel">
        <div class="right-panel-heading">
          <span>Your Day</span>
          <span id="yourday-short-date" style="font-size:0.74rem;color:var(--text-secondary);font-weight:500;"></span>
        </div>

        <div class="panel-card" id="datetime-card">
          <h4>Local Date &amp; Time</h4>
          <div id="current-time" style="font-size:1.55rem;font-weight:700;font-family:var(--font-display);color:var(--accent-cyan);"></div>
          <div id="current-date" style="color:var(--text-secondary);margin-top:2px;font-size:0.8rem;"></div>
        </div>

        <div class="panel-card">
          <h4>
            <span>Weather</span>
            <button class="btn btn-ghost btn-sm" onclick="bridge.loadWeather('')" style="padding:2px 7px;font-size:0.7rem;" title="Refresh real weather">${icon('refresh', 11)}</button>
          </h4>
          <div id="yourday-weather" style="font-size:0.8rem;color:var(--text-secondary);line-height:1.45;">
            Checking weather configuration...
          </div>
        </div>

        <div class="panel-card">
          <h4>
            <span>Upcoming Tasks</span>
            <div class="flex gap-1">
              <button class="btn btn-ghost btn-sm" onclick="openMySpaces('tasks');showTaskModal()" style="padding:2px 7px;font-size:0.7rem;">+ Add</button>
              <button class="btn btn-ghost btn-sm" onclick="openMySpaces('tasks')" style="padding:2px 7px;font-size:0.7rem;">All</button>
            </div>
          </h4>
          <div id="yourday-tasks" style="display:flex;flex-direction:column;gap:6px;font-size:0.8rem;color:var(--text-secondary);">
            <div>No pending tasks.</div>
          </div>
        </div>

        <div class="panel-card">
          <h4>
            <span>Reminders</span>
            <button class="btn btn-ghost btn-sm" onclick="openMySpaces('reminders')" style="padding:2px 7px;font-size:0.7rem;">Manage</button>
          </h4>
          <div id="yourday-reminders" style="display:flex;flex-direction:column;gap:6px;font-size:0.8rem;color:var(--text-secondary);">
            <div>No active reminders.</div>
          </div>
        </div>

        <button class="btn btn-violet btn-sm w-full" id="btn-daily-briefing" onclick="runDailyBriefing()" style="justify-content:center;">
          ${icon('sparkles', 14)} Run Daily Briefing
        </button>

        <div class="panel-card">
          <h4>Provider &amp; Privacy</h4>
          <div style="display:flex;flex-direction:column;gap:7px;font-size:0.78rem;">
            <div style="display:flex;align-items:center;gap:7px;cursor:pointer;" onclick="openSettingsTab('providers')">
              <span class="status-dot online" id="ai-status-dot"></span>
              <span id="ai-status-text" style="font-weight:600;color:var(--text-primary);">Ready</span>
              <span id="home-provider-name" class="truncate" style="color:var(--accent-cyan);margin-left:auto;">Checking...</span>
            </div>
            <div style="display:flex;align-items:center;gap:7px;cursor:pointer;" onclick="openSettingsTab('microphone')">
              <span id="yourday-mic-icon" style="color:var(--accent-purple);">${icon('micOff', 13)}</span>
              <span id="yourday-mic-name" class="truncate" style="color:var(--text-secondary);flex:1;">Detecting mic...</span>
            </div>
            <div id="yourday-mic-wake" style="font-size:0.72rem;color:var(--text-muted);">Background wake word inactive</div>
          </div>
        </div>
      </aside>
    </div>
  `;
}

// ── Pages ────────────────────────────────────────────────────
function renderHomePage() {
  return `
    <div class="page active" id="page-home" style="padding:0;overflow:hidden;">
      <div class="home-workspace">
        <div class="greeting-text">
          <h2 id="greeting-text">Good ${getGreeting()}, Welcome to VYOM</h2>
          <p>Intelligence Beyond Boundaries — say <strong style="color:var(--accent-purple);">Namaste Vyom</strong>, press <kbd>Ctrl+Shift+V</kbd>, or ask below</p>
        </div>

        <div class="orb-container">
          <canvas id="vyom-canvas"></canvas>
          <div class="orb-status-label" id="orb-status">IDLE</div>
        </div>

        <div class="waveform-container" id="waveform-wrap">
          <canvas id="waveform-canvas" width="400" height="44"></canvas>
        </div>

        <div class="voice-controls">
          <div class="composer-bar">
            <button class="btn btn-icon" id="home-attach-btn" onclick="openAttachmentPickerFromHome()" title="Attach image or document" aria-label="Attach image or document" style="color:var(--text-secondary);width:36px;height:36px;">${icon('paperclip', 17)}</button>
            <input type="text" id="home-input" placeholder="Ask VYOM anything or give a Windows command..." />
            <button class="btn btn-ghost btn-sm" id="home-stop-speak-btn" style="display:none;padding:4px 9px;" title="Stop speaking">${icon('volumeMute', 14)} Stop</button>
            <button class="mic-btn" id="mic-btn" title="Push to talk" aria-label="Push to talk">${icon('mic', 18)}</button>
            <button class="send-btn" id="home-send-btn" title="Send" aria-label="Send message">${icon('send', 16)}</button>
          </div>
        </div>

        <div class="suggestion-grid">
          <button class="suggestion-card" onclick="runDailyBriefing()">
            <div class="suggestion-card-title">${icon('sparkles', 14)} Daily Briefing</div>
            <div class="suggestion-card-desc">Summarize real pending tasks, active reminders &amp; weather.</div>
          </button>
          <button class="suggestion-card" onclick="openMySpaces('tasks')">
            <div class="suggestion-card-title">${icon('tasks', 14)} Tasks &amp; Spaces</div>
            <div class="suggestion-card-desc">Organize your notes, priority tasks &amp; scheduled reminders.</div>
          </button>
          <button class="suggestion-card" onclick="navigateTo('assistant')">
            <div class="suggestion-card-title">${icon('bot', 14)} Conversation View</div>
            <div class="suggestion-card-desc">Open multi-turn AI chat with streaming &amp; provider routing.</div>
          </button>
        </div>
      </div>
    </div>
  `;
}

function renderAssistantPage() {
  return `<div class="page" id="page-assistant" style="padding:0;"><div id="chat-wrapper" style="height:100%;"></div></div>`;
}

function renderMySpacesPage() {
  return `
    <div class="page" id="page-my-spaces">
      <div class="page-header" style="margin-bottom:14px;">
        <h2>My Spaces</h2>
        <div class="page-header-actions">
          <button class="btn btn-primary btn-sm" onclick="showNoteModal()">${icon('plus', 14)} New Note</button>
          <button class="btn btn-violet btn-sm" onclick="showTaskModal()">${icon('plus', 14)} Add Task</button>
          <button class="btn btn-ghost btn-sm" onclick="showReminderModal()">${icon('alarm', 14)} Reminder</button>
          <button class="btn btn-ghost btn-sm" onclick="showMemoryModal()">${icon('memory', 14)} Save Memory</button>
        </div>
      </div>

      <div class="subtabs">
        <button class="subtab-btn active" data-space-tab="notes" onclick="openMySpaces('notes')">${icon('notes', 14)} Notes</button>
        <button class="subtab-btn" data-space-tab="tasks" onclick="openMySpaces('tasks')">${icon('tasks', 14)} Tasks</button>
        <button class="subtab-btn" data-space-tab="reminders" onclick="openMySpaces('reminders')">${icon('alarm', 14)} Reminders</button>
        <button class="subtab-btn" data-space-tab="memory" onclick="openMySpaces('memory')">${icon('memory', 14)} Memory</button>
      </div>

      <div class="space-pane active" id="space-pane-notes">
        <div class="filter-bar">
          <select id="notes-category-filter" style="width:160px;" onchange="setNoteCategoryFilter(this.value)">
            <option value="all">All Categories</option>
          </select>
          <input type="text" id="notes-search" placeholder="Search notes..." style="width:220px;" oninput="bridge.loadNotes(this.value)" />
        </div>
        <div class="notes-grid" id="notes-grid">
          <div class="empty-state"><div class="empty-icon">${icon('notes', 36)}</div><h3>No notes yet</h3><p>Create your first note.</p></div>
        </div>
      </div>

      <div class="space-pane" id="space-pane-tasks">
        <div class="stats-strip" style="margin-bottom:14px;">
          <div class="stat-box"><div class="stat-value" id="task-total">0</div><div class="stat-label">Total</div></div>
          <div class="stat-box"><div class="stat-value" id="task-pending" style="color:var(--warning)">0</div><div class="stat-label">Pending</div></div>
          <div class="stat-box"><div class="stat-value" id="task-done" style="color:var(--success)">0</div><div class="stat-label">Completed</div></div>
          <div class="stat-box" style="min-width:190px;">
            <div style="display:flex;justify-content:space-between;font-size:0.78rem;margin-bottom:8px;">
              <span class="stat-label" style="margin:0;">Completion</span>
              <span id="task-progress-pct" class="text-accent font-semibold">0%</span>
            </div>
            <div class="progress-track"><div class="progress-fill" id="task-progress-bar" style="width:0%"></div></div>
          </div>
        </div>
        <div class="filter-bar">
          <select id="task-filter-select" style="width:150px;" onchange="setTaskFilter(this.value)">
            <option value="all">All Tasks</option>
            <option value="pending">Pending Only</option>
            <option value="completed">Completed Only</option>
          </select>
          <select id="task-sort-select" style="width:170px;" onchange="setTaskSort(this.value)">
            <option value="newest">Sort: Newest</option>
            <option value="priority">Sort: High Priority</option>
            <option value="due">Sort: Due Date</option>
          </select>
        </div>
        <div class="task-list" id="task-list" style="flex:1;overflow-y:auto;">
          <div class="empty-state"><div class="empty-icon">${icon('tasks', 36)}</div><h3>No tasks yet</h3><p>Add your first task.</p></div>
        </div>
      </div>

      <div class="space-pane" id="space-pane-reminders">
        <div class="reminder-list" id="reminder-list" style="flex:1;overflow-y:auto;">
          <div class="empty-state"><div class="empty-icon">${icon('alarm', 36)}</div><h3>No reminders set</h3><p>Create a reminder to get desktop alerts.</p></div>
        </div>
      </div>

      <div class="space-pane" id="space-pane-memory">
        <div class="filter-bar" style="justify-content:space-between;">
          <div class="flex gap-2 items-center" style="flex-wrap:wrap;">
            <input type="text" id="memory-search" placeholder="Search saved memories..." style="width:240px;" oninput="bridge.loadMemories(this.value)" />
            <span class="badge badge-cyan">${icon('shield', 12)} Credentials blocked automatically</span>
          </div>
          <div class="flex gap-2">
            <button class="btn btn-primary btn-sm" onclick="showMemoryModal()">${icon('plus', 14)} Add Memory</button>
            <button class="btn btn-danger btn-sm" onclick="confirmClearMemories()">${icon('trash', 14)} Clear All</button>
          </div>
        </div>
        <div id="memory-list" style="display:flex;flex-direction:column;gap:10px;overflow-y:auto;flex:1;">
          <div class="empty-state"><div class="empty-icon">${icon('memory', 36)}</div><h3>No saved personal memories</h3><p>Say "Remember that..." or add preferences manually. Temporary chat history stays separate.</p></div>
        </div>
      </div>
    </div>
  `;
}

function renderActivityPage() {
  const tools = [
    { ic: 'calculator', name: 'Calculator', desc: 'Safe AST math', action: "runTool('calculator')" },
    { ic: 'clock', name: 'Time & Date', desc: 'Local system clock', action: "showTimeTool()" },
    { ic: 'cloud', name: 'Weather', desc: 'OpenWeatherMap', action: "showWeatherTool()" },
    { ic: 'globe', name: 'Google Search', desc: 'Safe web search', action: "promptSearch('google')" },
    { ic: 'play', name: 'YouTube', desc: 'Search YouTube', action: "promptSearch('youtube')" },
    { ic: 'search', name: 'Wikipedia', desc: 'Search Wikipedia', action: "promptSearch('wikipedia')" },
    { ic: 'notes', name: 'Notepad', desc: 'Launch Notepad', action: "bridge.openApplication('notepad')" },
    { ic: 'calculator', name: 'Windows Calc', desc: 'Launch Calc App', action: "bridge.openApplication('calculator')" },
    { ic: 'folder', name: 'File Explorer', desc: 'Open Explorer', action: "bridge.openApplication('file_explorer')" },
    { ic: 'folder', name: 'Organize Folder', desc: 'Dry-run + Confirm', action: "bridge.pickFolderForOrganize()" },
    { ic: 'camera', name: 'Camera', desc: 'Launch Camera', action: "bridge.openApplication('camera')" },
    { ic: 'camera', name: 'Screenshot', desc: 'Capture on request', action: "bridge.takeScreenshot()" },
    { ic: 'volume', name: 'System Volume', desc: 'Adjust audio level', action: "showVolumeTool()" },
    { ic: 'lock', name: 'Lock Screen', desc: 'Requires confirm', action: "bridge.requestLockConfirm()" },
  ];

  return `
    <div class="page" id="page-activity">
      <div class="page-header" style="margin-bottom:14px;">
        <h2>Activity &amp; Tools</h2>
        <button class="btn btn-ghost btn-sm" onclick="bridge.loadConversations();bridge.loadActionLogs();">${icon('refresh', 14)} Refresh</button>
      </div>

      <div class="subtabs">
        <button class="subtab-btn active" data-activity-tab="history" onclick="openActivity('history')">${icon('history', 14)} Conversation History</button>
        <button class="subtab-btn" data-activity-tab="tools" onclick="openActivity('tools')">${icon('tools', 14)} Desktop Tools</button>
        <button class="subtab-btn" data-activity-tab="logs" onclick="openActivity('logs')">${icon('activity', 14)} Action Log</button>
      </div>

      <div class="space-pane active" id="activity-pane-history">
        <div class="filter-bar">
          <input type="text" id="history-search" placeholder="Filter conversations..." style="width:260px;" oninput="filterHistory(this.value)" />
        </div>
        <div id="history-list" style="display:flex;flex-direction:column;gap:10px;overflow-y:auto;flex:1;">
          <div class="empty-state"><div class="empty-icon">${icon('history', 36)}</div><h3>Loading conversations...</h3></div>
        </div>
      </div>

      <div class="space-pane" id="activity-pane-tools" style="overflow-y:auto;">
        <div class="tools-grid">
          ${tools.map(t => `
            <div class="tool-card" onclick="${t.action}" role="button" tabindex="0">
              <div class="tool-icon" style="color:var(--accent-cyan);">${icon(t.ic, 26)}</div>
              <div class="tool-name">${t.name}</div>
              <div class="tool-desc">${t.desc}</div>
            </div>
          `).join('')}
        </div>
        <div id="tool-output" style="margin-top:20px;"></div>
      </div>

      <div class="space-pane" id="activity-pane-logs">
        <div class="filter-bar" style="justify-content:space-between;">
          <span style="font-size:0.82rem;color:var(--text-secondary);">Verified audit log of desktop tools, confirmations, and blocked commands.</span>
          <button class="btn btn-ghost btn-sm" onclick="bridge.clearActionLogs()">${icon('trash', 14)} Clear Log</button>
        </div>
        <div id="action-logs-list" style="display:flex;flex-direction:column;gap:8px;overflow-y:auto;flex:1;">
          <div class="empty-state"><div class="empty-icon">${icon('activity', 36)}</div><h3>No agent actions recorded yet</h3><p>Desktop tool executions and confirmations appear here.</p></div>
        </div>
      </div>
    </div>
  `;
}

function renderSettingsPage() {
  return `
    <div class="page" id="page-settings">
      <div class="page-header" style="margin-bottom:18px;">
        <h2>Settings &amp; Preferences</h2>
        <button class="btn btn-ghost btn-sm" onclick="refreshSettingsAll()">${icon('refresh', 14)} Refresh Status</button>
      </div>
      <div class="settings-layout">
        <div class="settings-nav">
          <div class="settings-nav-item active" data-tab="general" onclick="showSettingsSection(this,'general')">${icon('settings', 15)} General</div>
          <div class="settings-nav-item" data-tab="providers" onclick="showSettingsSection(this,'providers')">${icon('cpu', 15)} AI Providers</div>
          <div class="settings-nav-item" data-tab="voice" onclick="showSettingsSection(this,'voice')">${icon('volume', 15)} Voice &amp; Wake Word</div>
          <div class="settings-nav-item" data-tab="microphone" onclick="showSettingsSection(this,'microphone')">${icon('mic', 15)} Microphone</div>
          <div class="settings-nav-item" data-tab="appearance" onclick="showSettingsSection(this,'appearance')">${icon('sliders', 15)} Appearance</div>
          <div class="settings-nav-item" data-tab="privacy" onclick="showSettingsSection(this,'privacy')">${icon('shield', 15)} Privacy &amp; Security</div>
          <div class="settings-nav-item" data-tab="desktop" onclick="showSettingsSection(this,'desktop')">${icon('power', 15)} Desktop &amp; Startup</div>
          <div class="settings-nav-item" data-tab="about" onclick="showSettingsSection(this,'about')">${icon('info', 15)} About VYOM</div>
        </div>

        <div class="settings-content" id="settings-content">
          <!-- 1. General -->
          <div class="settings-pane active" id="pane-general">
            <div class="settings-section">
              <h3>General &amp; Weather Integration</h3>
              <div class="setting-row">
                <div class="setting-info"><h4>Start With Greeting</h4><p>Speak welcome greeting when desktop dashboard opens</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-greeting" onclick="toggleSetting(this,'greet_on_start')"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info">
                  <h4>OpenWeatherMap API Key (Optional)</h4>
                  <p id="weather-key-status">Encrypted via Windows DPAPI; never displayed after saving.</p>
                </div>
                <div class="flex gap-2" style="min-width:280px;">
                  <input type="password" id="weather-key-input" placeholder="Enter OpenWeather key..." />
                  <button class="btn btn-primary btn-sm" onclick="saveWeatherKey()">Save</button>
                  <button class="btn btn-ghost btn-sm" onclick="bridge.clearProviderSecret('weather')">Clear</button>
                </div>
              </div>
            </div>
          </div>

          <!-- 2. AI Providers -->
          <div class="settings-pane" id="pane-providers">
            <div class="settings-section">
              <h3>Provider Selection &amp; Fallback Policy</h3>
              <div class="setting-row">
                <div class="setting-info">
                  <h4>Preferred AI Provider</h4>
                  <p>Auto uses your priority order (Gemini → Groq → OpenRouter → Ollama), skipping unconfigured providers.</p>
                </div>
                <div class="setting-control">
                  <select id="preferred-provider-select" onchange="updateProviderPolicy()">
                    <option value="auto">Auto (Priority Fallback)</option>
                    <option value="gemini">Google Gemini</option>
                    <option value="groq">Groq</option>
                    <option value="openrouter">OpenRouter</option>
                    <option value="ollama">Ollama (Local Offline)</option>
                  </select>
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info">
                  <h4>Allow Cloud Fallback From Local Ollama</h4>
                  <p>Off by default: keeps local Ollama chats strictly offline unless explicitly enabled.</p>
                </div>
                <div class="setting-control"><div class="toggle" id="toggle-cloud-fallback" onclick="toggleSetting(this,'ai_allow_cloud_fallback')"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info">
                  <h4>Allow Paid Models During Fallback</h4>
                  <p>Off by default: prevents automatic routing to paid OpenRouter endpoints without consent.</p>
                </div>
                <div class="setting-control"><div class="toggle" id="toggle-paid-fallback" onclick="toggleSetting(this,'ai_allow_paid_models')"></div></div>
              </div>
              <div style="margin-top:12px;">
                <button class="btn btn-primary btn-sm" onclick="bridge.checkAllProviders()">${icon('activity', 14)} Check Provider Availability</button>
              </div>
            </div>
            <div class="settings-section">
              <h3>Configured Providers</h3>
              <div id="providers-list" class="provider-grid"></div>
            </div>
          </div>

          <!-- 3. Voice & Wake Word -->
          <div class="settings-pane" id="pane-voice">
            <div class="settings-section">
              <h3>Background Wake Word ("Namaste Vyom" / "Hey Vyom")</h3>
              <div class="card" style="margin-bottom:16px;">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
                  <div>
                    <div style="font-weight:600;font-size:0.95rem;">Wake-Word Engine Status</div>
                    <div id="wake-status-summary" style="font-size:0.83rem;color:var(--text-secondary);margin-top:4px;">Checking status...</div>
                  </div>
                  <div class="flex gap-2">
                    <button class="btn btn-ghost btn-sm" id="btn-download-vosk" onclick="bridge.downloadVoskModel()">${icon('download', 14)} Download Offline Vosk Model (~36 MB)</button>
                  </div>
                </div>
                <div id="vosk-dl-wrap" style="display:none;margin-top:12px;">
                  <div class="progress-track"><div class="progress-fill" id="vosk-dl-bar" style="width:0%"></div></div>
                  <div id="vosk-dl-label" style="font-size:0.78rem;color:var(--text-secondary);margin-top:4px;">Downloading...</div>
                </div>
              </div>

              <div class="setting-row">
                <div class="setting-info"><h4>Enable Background Wake-Word</h4><p>Uses local offline Vosk grammar spotting when installed; zero cloud audio unless consented below.</p></div>
                <div class="setting-control"><div class="toggle" id="toggle-wakeword" onclick="toggleSetting(this,'wake_word_enabled')"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Allow Cloud Wake-Word Fallback (Consent Required)</h4><p>Only if offline Vosk model is not installed. Sends short audio chunks to Google Speech Recognition.</p></div>
                <div class="setting-control"><div class="toggle" id="toggle-wake-consent" onclick="toggleSetting(this,'wake_word_cloud_consent')"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Continuous Voice Conversation (Follow-Up Mode)</h4><p>Automatically listens for natural follow-up questions after VYOM finishes speaking (say "stop conversation" anytime).</p></div>
                <div class="setting-control"><div class="toggle" id="toggle-continuous-voice" onclick="toggleSetting(this,'continuous_voice_mode')"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Global Push-to-Talk Hotkey</h4><p>Works across Windows even while dashboard is closed to tray.</p></div>
                <div class="setting-control"><span class="badge badge-cyan">Ctrl + Shift + V</span></div>
              </div>
            </div>

            <div class="settings-section">
              <h3>Speech Synthesis (Windows SAPI5)</h3>
              <div class="setting-row">
                <div class="setting-info"><h4>TTS Voice</h4><p>Offline Windows SAPI5 voice for spoken replies.</p></div>
                <div class="setting-control"><select id="tts-voice-select" onchange="bridge.updateSettings({speech_voice_id:this.value})"></select></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Speech Rate</h4><p>Words per minute (100–300)</p></div>
                <div class="setting-control">
                  <input type="range" id="speech-rate" min="100" max="300" value="175"
                    oninput="document.getElementById('speech-rate-val').textContent=this.value"
                    onchange="bridge.updateSettings({speech_rate:this.value})" />
                  <span id="speech-rate-val" style="font-size:0.8rem;color:var(--accent-cyan)">175</span>
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Speech Volume</h4><p>Voice output level</p></div>
                <div class="setting-control">
                  <input type="range" id="speech-volume" min="0" max="100" value="100"
                    oninput="document.getElementById('speech-vol-val').textContent=this.value+'%'"
                    onchange="bridge.updateSettings({speech_volume:this.value})" />
                  <span id="speech-vol-val" style="font-size:0.8rem;color:var(--accent-cyan)">100%</span>
                </div>
              </div>
            </div>
          </div>

          <!-- 4. Microphone -->
          <div class="settings-pane" id="pane-microphone">
            <div class="settings-section">
              <h3>Universal Microphone &amp; Audio Pipeline</h3>
              <div class="card" style="margin-bottom:16px;">
                <div class="flex justify-between items-center" style="gap:12px;flex-wrap:wrap;margin-bottom:10px;">
                  <div>
                    <div class="flex items-center gap-2" style="flex-wrap:wrap;">
                      <strong id="mic-active-name">Detecting Windows microphone...</strong>
                      <span class="badge badge-cyan" id="mic-active-type">Auto</span>
                      <span class="badge badge-violet" id="mic-monitor-badge">Ready</span>
                    </div>
                    <p id="mic-status-detail" style="font-size:0.8rem;color:var(--text-secondary);margin-top:4px;">Supports Windows built-in arrays, USB mics, wired headsets, and Bluetooth headsets automatically.</p>
                  </div>
                  <div class="flex gap-2" style="flex-wrap:wrap;">
                    <button class="btn btn-ghost btn-sm" id="btn-refresh-mics" onclick="bridge.refreshMicDevices()">${icon('refresh', 14)} Refresh Devices</button>
                    <button class="btn btn-ghost btn-sm" id="btn-mic-mute" onclick="toggleMicMute()">${icon('micOff', 14)} Mute Mic</button>
                    <button class="btn btn-danger btn-sm" onclick="bridge.stopListening()">${icon('power', 14)} Stop Listening</button>
                  </div>
                </div>
                <div class="progress-track" style="height:10px;">
                  <div class="progress-fill" id="mic-test-level-bar" style="width:0%;"></div>
                </div>
                <div class="flex justify-between items-center" style="margin-top:8px;gap:10px;flex-wrap:wrap;">
                  <span id="mic-test-status" style="font-size:0.78rem;color:var(--text-secondary);">Click Test Microphone and speak normally to verify live input levels.</span>
                  <button class="btn btn-primary btn-sm" id="btn-mic-test" onclick="toggleMicTest()">${icon('mic', 14)} Test Microphone</button>
                </div>
              </div>

              <div class="setting-row">
                <div class="setting-info"><h4>Automatic Microphone Selection</h4><p>Follow the Windows default microphone automatically on first launch and device switches.</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-mic-auto" onclick="toggleMicAutoSelect(this)"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Preferred Input Device</h4><p>Restored automatically when reconnected; falls back gracefully if disconnected.</p></div>
                <div class="setting-control">
                  <select id="mic-device-select" onchange="onMicDeviceSelect(this.value)">
                    <option value="">Automatic (Windows Default)</option>
                  </select>
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Microphone Sensitivity</h4><p>Adjust voice activation sensitivity for built-in arrays or external mics (10%–100%).</p></div>
                <div class="setting-control">
                  <input type="range" id="mic-sensitivity" min="10" max="100" value="60"
                    oninput="document.getElementById('mic-sensitivity-val').textContent=this.value+'%'"
                    onchange="bridge.updateSettings({mic_sensitivity:this.value})" />
                  <span id="mic-sensitivity-val" style="font-size:0.8rem;color:var(--accent-cyan)">60%</span>
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Noise Suppression &amp; Low-Rumble Filter</h4><p>Applies 80 Hz DC/rumble high-pass filtering before recognition.</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-mic-ns" onclick="toggleSetting(this,'mic_noise_suppression')"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Voice Activity Detection &amp; Echo Guard</h4><p>Gates silence cleanly and suppresses wake-word triggers during TTS speaker playback.</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-mic-vad" onclick="toggleSetting(this,'mic_vad_enabled')"></div></div>
              </div>
            </div>
          </div>

          <!-- 5. Appearance -->
          <div class="settings-pane" id="pane-appearance">
            <div class="settings-section">
              <h3>Theme &amp; 3D Visualizer</h3>
              <div class="setting-row">
                <div class="setting-info"><h4>Application Theme</h4><p>Switch between Dark and Light appearance</p></div>
                <div class="setting-control">
                  <select id="theme-select" onchange="applyTheme(this.value);bridge.updateSettings({theme:this.value})">
                    <option value="dark">Dark (Default)</option>
                    <option value="light">Light</option>
                  </select>
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>3D Orb Visualizer</h4><p>Enable interactive Three.js orb on Central Workspace</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-3d" onclick="toggle3DEffects(this)"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Orb Render Quality</h4><p>Low reduces pixel ratio and particle count to save CPU/GPU</p></div>
                <div class="setting-control">
                  <select id="orb-quality-select" onchange="applyOrbQuality(this.value)">
                    <option value="medium" selected>Medium (Recommended)</option>
                    <option value="low">Low (Power Saver)</option>
                    <option value="high">High</option>
                  </select>
                </div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Reduced Motion</h4><p>Slows shader motion and minimizes UI transitions</p></div>
                <div class="setting-control"><div class="toggle" id="toggle-reduced-motion" onclick="toggleReducedMotion(this)"></div></div>
              </div>
            </div>
          </div>

          <!-- 6. Privacy & Security -->
          <div class="settings-pane" id="pane-privacy">
            <div class="settings-section">
              <h3>Credential Protection &amp; Privacy Guard</h3>
              <div class="card" style="margin-bottom:14px;">
                <p style="font-size:0.85rem;color:var(--text-secondary);line-height:1.6;">
                  All API keys (Gemini, Groq, OpenRouter, OpenWeather) are encrypted at rest via <strong>Windows DPAPI</strong> and never echoed back to the frontend. Offline Vosk wake-word detection sends zero microphone audio over the network, and personal memory refuses passwords/API keys automatically.
                </p>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Confirm Before External Cloud File Upload</h4><p>Prompt before uploading attached images or extracted document text to external cloud AI providers (on by default).</p></div>
                <div class="setting-control"><div class="toggle on" id="toggle-upload-confirm" onclick="toggleSetting(this,'confirm_cloud_file_upload')"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Clear Saved Personal Memory</h4><p>Delete user-approved personal facts &amp; preferences stored in SQLite</p></div>
                <button class="btn btn-ghost btn-sm" onclick="confirmClearMemories()">${icon('memory', 14)} Clear Saved Memory</button>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Clear Local Assistant Data</h4><p>Permanently remove local conversations, notes, tasks, reminders, and memories from SQLite</p></div>
                <button class="btn btn-danger btn-sm" onclick="confirmClearData()">${icon('trash', 14)} Clear All Local Data</button>
              </div>
            </div>
          </div>

          <!-- 7. Desktop & Startup -->
          <div class="settings-pane" id="pane-desktop">
            <div class="settings-section">
              <h3>Windows Startup &amp; Background Tray Lifecycle</h3>
              <div class="card" style="margin-bottom:16px;">
                <p style="font-size:0.85rem;color:var(--text-secondary);line-height:1.6;">
                  Closing the main dashboard hides the window to the Windows system tray so VYOM can listen for <em>"Namaste Vyom"</em> or <kbd>Ctrl+Shift+V</kbd>. Choosing <strong>Quit VYOM</strong> terminates the process and stops background monitoring completely.
                </p>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Launch VYOM When Windows Starts</h4><p>Registers standard-user HKCU startup entry (--background); no admin privileges required.</p></div>
                <div class="setting-control"><div class="toggle" id="toggle-startup" onclick="toggleStartupSetting(this)"></div></div>
              </div>
              <div class="setting-row">
                <div class="setting-info"><h4>Desktop Controls</h4><p>Control window visibility, floating widget, assistant pause, and shutdown</p></div>
                <div class="flex gap-2" style="flex-wrap:wrap;">
                  <button class="btn btn-ghost btn-sm" onclick="bridge.hideToTray()">${icon('eyeOff', 14)} Hide to Tray</button>
                  <button class="btn btn-ghost btn-sm" onclick="bridge.showFloatingAssistant()">${icon('maximize', 14)} Floating Assistant</button>
                  <button class="btn btn-ghost btn-sm" id="btn-pause-app" onclick="togglePauseApp()">${icon('pause', 14)} Pause Assistant</button>
                  <button class="btn btn-danger btn-sm" onclick="confirmQuitApp()">${icon('power', 14)} Quit VYOM</button>
                </div>
              </div>
            </div>
          </div>

          <!-- 8. About VYOM -->
          <div class="settings-pane" id="pane-about">
            <div style="text-align:center;padding:18px 0 22px;">
              <img src="${BRAND_LOGO_URL}" alt="VYOM Logo" style="width:152px;max-width:50vw;height:auto;object-fit:contain;display:block;margin:0 auto 12px;" />
              <div style="font-family:var(--font-display);font-size:2rem;font-weight:700;letter-spacing:0.16em;color:var(--text-primary);">VYOM</div>
              <div style="font-size:0.82rem;letter-spacing:0.14em;text-transform:uppercase;color:var(--accent-purple);margin-top:4px;">Intelligence Beyond Boundaries.</div>
              <p style="color:var(--text-muted);font-size:0.82rem;margin-top:6px;">VYOM – Intelligent AI Voice Assistant • Version 1.0.0</p>
            </div>
            <div class="card" style="margin-bottom:14px;">
              <h4 style="color:var(--accent-cyan);margin-bottom:8px;">Product Architecture</h4>
              <p style="font-size:0.86rem;color:var(--text-secondary);line-height:1.6;">VYOM pairs a PySide6 Windows desktop shell, system-tray background lifecycle, and bottom-left floating assistant with modular AI routing (Google Gemini, Groq, OpenRouter, local Ollama), Windows DPAPI secret storage, offline Vosk wake-word spotting, universal Windows microphone support, and a real-time Three.js 3D orb.</p>
            </div>
            <div class="card">
              <h4 style="color:var(--accent-cyan);margin-bottom:8px;">Voice Activation &amp; Privacy</h4>
              <p style="font-size:0.86rem;color:var(--text-secondary);line-height:1.6;">Say <strong>"Namaste Vyom"</strong> or <strong>"Hey Vyom"</strong> when wake-word monitoring is enabled, press <kbd>Ctrl+Shift+V</kbd>, or use Push-to-Talk. Completely quitting VYOM terminates all background audio capture.</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

// ── Initialization ───────────────────────────────────────────
function init() {
  buildShell();
  notifications = new NotificationManager();

  const main = document.getElementById('main-content');
  main.innerHTML = [
    renderHomePage(),
    renderAssistantPage(),
    renderMySpacesPage(),
    renderActivityPage(),
    renderSettingsPage(),
  ].join('');

  setupOrb();
  setupWaveform();
  setupChat();
  setupNav();
  setupBridgeListeners();
  updateClock();
  setInterval(updateClock, 1000);

  setTimeout(() => {
    bridge.loadTasks();
    bridge.loadNotes('');
    bridge.loadReminders();
    bridge.loadConversations();
    bridge.loadMemories('');
    bridge.loadActionLogs();
    bridge.loadSettings();
    bridge.loadProviders();
    bridge.loadWakeWordStatus();
    bridge.loadStartupStatus();
    bridge.loadMicDevices();
    bridge.loadMicStatus();
    bridge.loadVoices();
    bridge.loadWeather('');
  }, 350);
}

function openAttachmentPickerFromHome() {
  bridge.pickAttachment();
}
window.openAttachmentPickerFromHome = openAttachmentPickerFromHome;

function setupOrb() {
  if (!VyomScene.isWebGLAvailable()) {
    const c = document.getElementById('vyom-canvas');
    if (c) {
      c.outerHTML = `<div style="width:240px;height:240px;display:flex;align-items:center;justify-content:center;"><img src="${BRAND_LOGO_URL}" alt="VYOM" style="width:180px;height:auto;object-fit:contain;"/></div>`;
    }
    return;
  }
  const canvas = document.getElementById('vyom-canvas');
  if (canvas) {
    scene = new VyomScene(canvas);
    if (!canvas.dataset.orbBound) {
      canvas.dataset.orbBound = '1';
      canvas.addEventListener('click', () => {
        if (appPaused) {
          notifications?.show('VYOM Paused', 'Resume VYOM before using voice.', 'warning');
          return;
        }
        if (appState.get('assistantState') === 'idle') bridge.activateMic();
        else if (appState.get('assistantState') === 'listening') bridge.stopMic();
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
  if (wrapper) chatInterface = new ChatInterface(wrapper, bridge, notifications);
}

function setupNav() {
  document.getElementById('sidebar-nav').addEventListener('click', (e) => {
    const item = e.target.closest('[data-page]');
    if (item) navigateTo(item.dataset.page);
  });

  const homeInput = document.getElementById('home-input');
  const homeSend = document.getElementById('home-send-btn');
  if (homeInput && homeSend) {
    homeSend.addEventListener('click', () => sendHomeMessage());
    homeInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') sendHomeMessage(); });
  }

  const micBtn = document.getElementById('mic-btn');
  if (micBtn) {
    micBtn.addEventListener('click', () => {
      if (appState.get('assistantState') === 'listening') bridge.stopMic();
      else bridge.activateMic();
    });
  }
  const stopSpeakBtn = document.getElementById('home-stop-speak-btn');
  if (stopSpeakBtn) stopSpeakBtn.addEventListener('click', () => bridge.stopSpeaking());

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeModal();
    if (e.ctrlKey && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      const page = appState.get('activePage');
      if (page === 'assistant') document.getElementById('chat-input')?.focus();
      else {
        navigateTo('home');
        document.getElementById('home-input')?.focus();
      }
    }
  });
}

function sendHomeMessage() {
  const input = document.getElementById('home-input');
  if (!input) return;
  const text = input.value.trim();
  if (!text) return;
  input.value = '';
  chatInterface?.addExternalUserMessage(text);
  bridge.sendMessage(text);
  navigateTo('assistant');
}

function newConversationFromSidebar() {
  bridge.newConversation();
  chatInterface?.clearChat();
  navigateTo('assistant');
}
window.newConversationFromSidebar = newConversationFromSidebar;

function runDailyBriefing() {
  const pending = tasksCache.filter(t => !t.is_completed);
  const activeRem = remindersCache.filter(r => !r.is_dismissed);
  const wText = weatherCache && weatherCache.available
    ? `${weatherCache.city}: ${weatherCache.temp} C (${weatherCache.description})`
    : 'Weather unavailable (configure OpenWeather API key for forecast)';

  const summary = `Give me a crisp daily briefing from my current real data: Pending tasks (${pending.length}): ${pending.slice(0, 4).map(t => t.title).join('; ') || 'none'
    }. Active reminders (${activeRem.length}): ${activeRem.slice(0, 3).map(r => r.title).join('; ') || 'none'
    }. Weather: ${wText}.`;

  chatInterface?.addExternalUserMessage('Daily Briefing');
  bridge.sendMessage(summary);
  navigateTo('assistant');
}
window.runDailyBriefing = runDailyBriefing;

function setupBridgeListeners() {
  bridge.on('assistantStateChanged', (state) => {
    appState.set('assistantState', state);
    syncOrbAndVoiceLabels(state);
  });

  bridge.on('audioLevelChanged', (level) => {
    if (scene) scene.setAmplitude(level);
    if (waveform) waveform.setAmplitude(level);
    if (!micTestRunning) {
      const bar = document.getElementById('mic-test-level-bar');
      if (bar) bar.style.width = `${Math.min(100, Math.round(Number(level || 0) * 100))}%`;
    }
  });

  bridge.on('providerChanged', (label) => updateProviderLabels(label));

  bridge.on('confirmationRequested', (jsonStr) => {
    try {
      const { id, title, message } = JSON.parse(jsonStr);
      showConfirmModal(title || 'Confirm Action', message, () => bridge.confirmAction(id, true), () => bridge.confirmAction(id, false));
    } catch { }
  });

  bridge.on('notificationReceived', (jsonStr) => {
    try {
      const { title, message, type } = JSON.parse(jsonStr);
      notifications.show(title, message, type);
    } catch { }
  });

  bridge.on('notesLoaded', (jsonStr) => {
    notesCache = JSON.parse(jsonStr);
    updateNoteCategories();
    renderNotes();
  });

  bridge.on('tasksLoaded', (jsonStr) => {
    tasksCache = JSON.parse(jsonStr);
    renderTasks();
    renderYourDayTasks();
    const pending = tasksCache.filter(t => !t.is_completed).length;
    const done = tasksCache.filter(t => t.is_completed).length;
    const total = tasksCache.length;
    const pct = total ? Math.round((done / total) * 100) : 0;

    document.getElementById('task-total') && (document.getElementById('task-total').textContent = total);
    document.getElementById('task-pending') && (document.getElementById('task-pending').textContent = pending);
    document.getElementById('task-done') && (document.getElementById('task-done').textContent = done);
    document.getElementById('task-progress-pct') && (document.getElementById('task-progress-pct').textContent = `${pct}%`);
    document.getElementById('task-progress-bar') && (document.getElementById('task-progress-bar').style.width = `${pct}%`);
  });

  bridge.on('remindersLoaded', (jsonStr) => {
    remindersCache = JSON.parse(jsonStr);
    renderReminders();
    renderYourDayReminders();
  });

  bridge.on('conversationsLoaded', (jsonStr) => {
    conversationsCache = JSON.parse(jsonStr);
    renderHistory(conversationsCache);
    renderSidebarRecent(conversationsCache);
  });

  bridge.on('memoriesLoaded', (jsonStr) => {
    try { renderMemories(JSON.parse(jsonStr)); } catch { }
  });

  bridge.on('actionLogsLoaded', (jsonStr) => {
    try { renderActionLogs(JSON.parse(jsonStr)); } catch { }
  });

  bridge.on('attachmentInspected', (jsonStr) => {
    try {
      const att = JSON.parse(jsonStr);
      if (att.ok && appState.get('activePage') !== 'assistant') {
        navigateTo('assistant');
      }
    } catch { }
  });

  bridge.on('settingsLoaded', (jsonStr) => applySettings(JSON.parse(jsonStr)));
  bridge.on('providersLoaded', (jsonStr) => renderProviders(JSON.parse(jsonStr)));

  bridge.on('providerTestResult', (jsonStr) => {
    const res = JSON.parse(jsonStr);
    if (res.batch) {
      const okCount = (res.results || []).filter(r => r.ok).length;
      notifications.show('Provider Check', `${okCount} of ${(res.results || []).length} providers connected.`, okCount ? 'success' : 'warning');
    } else {
      notifications.show(`Provider Test: ${res.provider_id}`, res.message, res.ok ? 'success' : 'warning');
    }
  });

  bridge.on('wakeWordStatusLoaded', (jsonStr) => {
    wakeStatus = JSON.parse(jsonStr);
    renderWakeWordStatus();
    updateMicPrivacyIndicator();
  });

  bridge.on('voskDownloadProgress', (pct) => {
    const wrap = document.getElementById('vosk-dl-wrap');
    const bar = document.getElementById('vosk-dl-bar');
    const lbl = document.getElementById('vosk-dl-label');
    if (!wrap || !bar || !lbl) return;
    if (pct < 0) { wrap.style.display = 'none'; return; }
    wrap.style.display = 'block';
    bar.style.width = `${pct}%`;
    lbl.textContent = pct >= 100 ? 'Offline Vosk model installed.' : `Downloading offline Vosk model... ${pct}%`;
    if (pct >= 100) setTimeout(() => { wrap.style.display = 'none'; }, 2500);
  });

  bridge.on('startupStatusLoaded', (jsonStr) => {
    const st = JSON.parse(jsonStr);
    setToggleState('toggle-startup', Boolean(st.enabled));
  });

  bridge.on('microphoneDevicesLoaded', (jsonStr) => {
    micDevicesCache = JSON.parse(jsonStr);
    const sel = document.getElementById('mic-device-select');
    if (!sel) return;
    const savedUid = sel.dataset.savedUid || '';
    const mode = sel.dataset.mode || 'auto';
    const typeTag = { builtin: 'Built-in', usb: 'USB', wired: 'Wired', bluetooth: 'Bluetooth', other: 'Audio' };
    sel.innerHTML = `<option value="">Automatic (Windows Default)</option>` +
      micDevicesCache.map(d => {
        const badges = [typeTag[d.device_type] || 'Audio'];
        if (d.is_default) badges.push('Default');
        return `<option value="${esc(d.uid)}">${esc(d.name)} [${badges.join(', ')}]</option>`;
      }).join('');
    sel.value = (mode === 'preferred' && savedUid) ? savedUid : '';
    renderMicStatus();
  });

  bridge.on('microphoneStatusLoaded', (jsonStr) => {
    micStatus = Object.assign({}, micStatus, JSON.parse(jsonStr));
    renderMicStatus();
    updateMicPrivacyIndicator();
  });

  bridge.on('micTestLevelChanged', (level) => {
    const bar = document.getElementById('mic-test-level-bar');
    if (bar) bar.style.width = `${Math.min(100, Math.round(Number(level || 0) * 100))}%`;
  });

  bridge.on('micTestStateChanged', (jsonStr) => {
    const st = JSON.parse(jsonStr);
    micTestRunning = Boolean(st.running);
    const btn = document.getElementById('btn-mic-test');
    const lbl = document.getElementById('mic-test-status');
    const bar = document.getElementById('mic-test-level-bar');
    if (btn) btn.innerHTML = micTestRunning ? `${icon('micOff', 14)} Stop Test` : `${icon('mic', 14)} Test Microphone`;
    if (lbl) lbl.textContent = st.error || st.message || (micTestRunning ? 'Listening to microphone input...' : 'Microphone test ready.');
    if (!micTestRunning && bar) bar.style.width = '0%';
    renderMicStatus();
    updateMicPrivacyIndicator();
  });

  bridge.on('voicesLoaded', (jsonStr) => {
    const voices = JSON.parse(jsonStr);
    const sel = document.getElementById('tts-voice-select');
    if (!sel) return;
    const saved = sel.dataset.saved || '';
    sel.innerHTML = voices.length
      ? voices.map(v => `<option value="${esc(v.id)}">${esc(v.name)}</option>`).join('')
      : `<option value="">System Default Voice</option>`;
    if (saved) sel.value = saved;
  });

  bridge.on('weatherLoaded', (jsonStr) => {
    weatherCache = JSON.parse(jsonStr);
    renderYourDayWeather(weatherCache);
    renderWeatherToolResult(weatherCache);
  });

  bridge.on('appPausedChanged', (paused) => {
    appPaused = Boolean(paused);
    const btn = document.getElementById('btn-pause-app');
    if (btn) btn.innerHTML = appPaused ? `${icon('play', 14)} Resume Assistant` : `${icon('pause', 14)} Pause Assistant`;
    const quick = document.getElementById('sidebar-pause-quick');
    if (quick) quick.innerHTML = appPaused ? icon('play', 13) : icon('pause', 13);
    syncOrbAndVoiceLabels(appState.get('assistantState') || 'idle');
    updateMicPrivacyIndicator();
  });

  bridge.on('speechRecognized', (text) => {
    const input = document.getElementById('home-input');
    if (input) input.value = text;
  });
}

function syncOrbAndVoiceLabels(state) {
  const effectiveState = appPaused ? 'paused' : (state || 'idle');
  if (scene) scene.setState(effectiveState);

  const lbl = document.getElementById('orb-status');
  if (lbl) {
    const labels = {
      idle: 'IDLE', activating: 'ACTIVATING', listening: 'LISTENING',
      processing: 'PROCESSING', speaking: 'SPEAKING', paused: 'PAUSED',
      confirmation: 'CONFIRM', error: 'ERROR', success: 'DONE',
    };
    lbl.textContent = labels[effectiveState] || effectiveState.toUpperCase();
    lbl.style.color = {
      idle: 'var(--accent-cyan)', activating: '#A78BFA', listening: 'var(--accent-cyan)',
      processing: 'var(--accent-violet)', speaking: 'var(--accent-purple)',
      paused: 'var(--warning)', confirmation: 'var(--warning)', error: 'var(--error)',
    }[effectiveState] || 'var(--accent-cyan)';
  }

  const micBtn = document.getElementById('mic-btn');
  if (micBtn) {
    micBtn.classList.toggle('listening', effectiveState === 'listening');
    micBtn.innerHTML = effectiveState === 'listening' ? icon('stop', 18) : icon('mic', 18);
  }
  const stopSpeakBtn = document.getElementById('home-stop-speak-btn');
  if (stopSpeakBtn) stopSpeakBtn.style.display = effectiveState === 'speaking' ? 'inline-flex' : 'none';

  const waveWrap = document.getElementById('waveform-wrap');
  if (waveWrap) waveWrap.classList.toggle('active', effectiveState === 'listening' || effectiveState === 'speaking');
  if (waveform) {
    if (effectiveState === 'listening' || effectiveState === 'speaking') waveform.activate();
    else waveform.deactivate();
  }

  const dot = document.getElementById('ai-status-dot');
  const txt = document.getElementById('ai-status-text');
  const sub = document.getElementById('sidebar-status-sub');
  const stateCopy = {
    idle: 'Ready', activating: 'Activating...', listening: 'Listening...',
    processing: 'Processing...', speaking: 'Speaking...', paused: 'Paused',
    confirmation: 'Confirming', error: 'Error',
  }[effectiveState] || effectiveState;

  if (dot && txt) {
    dot.className = `status-dot ${effectiveState === 'idle' ? 'online' : effectiveState}`;
    txt.textContent = stateCopy;
  }
  if (sub) sub.textContent = wakeStatus.listening && !appPaused ? 'Namaste Vyom Active' : stateCopy;
  updateMicPrivacyIndicator();
}

function updateProviderLabels(label) {
  const top = document.getElementById('topbar-provider-label');
  const home = document.getElementById('home-provider-name');
  if (top) top.textContent = label || 'No Provider';
  if (home) home.textContent = label || 'Not configured';
}

function updateMicPrivacyIndicator() {
  const pill = document.getElementById('mic-privacy-pill');
  const ic = document.getElementById('mic-privacy-icon');
  const lbl = document.getElementById('mic-privacy-label');
  const rName = document.getElementById('yourday-mic-name');
  const rWake = document.getElementById('yourday-mic-wake');
  const rIc = document.getElementById('yourday-mic-icon');

  const st = appState.get('assistantState');
  let label = 'Mic Off (PTT)';
  let wakeCopy = 'Push-to-Talk & Ctrl+Shift+V';
  let live = false;
  let paused = false;

  if (appPaused) {
    label = 'Assistant Paused';
    wakeCopy = 'Monitoring paused by user';
    paused = true;
  } else if (micStatus.muted) {
    label = 'Mic Muted';
    wakeCopy = 'Microphone muted immediately';
    paused = true;
  } else if (micTestRunning) {
    label = 'Testing Mic';
    wakeCopy = 'Hardware level test active';
    live = true;
  } else if (st === 'listening') {
    label = 'Mic Listening';
    wakeCopy = 'Capturing spoken command';
    live = true;
  } else if (wakeStatus.listening) {
    label = wakeStatus.mode === 'offline_vosk' ? 'Offline Wake Active' : 'Cloud Wake Active';
    wakeCopy = wakeStatus.mode === 'offline_vosk' ? 'Listening locally for "Namaste Vyom"' : 'Consent-gated cloud wake listening';
    live = true;
  }

  if (pill && ic && lbl) {
    pill.classList.remove('mic-live', 'paused');
    if (live) { pill.classList.add('mic-live'); ic.innerHTML = icon('mic', 14); }
    else if (paused) { pill.classList.add('paused'); ic.innerHTML = icon(appPaused ? 'pause' : 'micOff', 14); }
    else { ic.innerHTML = icon('micOff', 14); }
    lbl.textContent = label;
  }
  if (rName) rName.textContent = micStatus.active_device_name || 'No mic detected';
  if (rWake) rWake.textContent = wakeCopy;
  if (rIc) rIc.innerHTML = icon(live ? 'mic' : 'micOff', 13);
}

// ── Right Panel ("Your Day") Live Renders ────────────────────
function renderYourDayWeather(data) {
  const el = document.getElementById('yourday-weather');
  if (!el) return;
  if (!data || !data.available) {
    el.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
        <span style="color:var(--text-muted);font-size:0.78rem;">${esc(data?.message || 'Weather API key not configured.')}</span>
        <button class="btn btn-ghost btn-sm" onclick="openSettingsTab('general')" style="padding:3px 8px;font-size:0.72rem;flex-shrink:0;">Setup</button>
      </div>`;
    return;
  }
  el.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;">
      <div>
        <div style="font-weight:600;color:var(--text-primary);">${esc(data.city)}</div>
        <div style="font-size:0.75rem;color:var(--text-secondary);text-transform:capitalize;">${esc(data.description)} • ${data.humidity}% humidity</div>
      </div>
      <div style="font-size:1.5rem;font-weight:700;color:var(--accent-cyan);font-family:var(--font-display);">${data.temp}°C</div>
    </div>`;
}

function renderYourDayTasks() {
  const el = document.getElementById('yourday-tasks');
  if (!el) return;
  const pending = tasksCache.filter(t => !t.is_completed);
  if (!pending.length) {
    el.innerHTML = `<div style="color:var(--text-muted);font-size:0.78rem;">No upcoming pending tasks.</div>`;
    return;
  }
  el.innerHTML = pending.slice(0, 3).map(t => `
    <div style="display:flex;align-items:center;gap:8px;padding:4px 0;">
      <div class="task-checkbox" onclick="bridge.toggleTask(${t.id})" style="width:16px;height:16px;flex-shrink:0;" role="checkbox" aria-checked="false"></div>
      <span class="truncate" style="flex:1;color:var(--text-primary);cursor:pointer;" onclick="openMySpaces('tasks');editTaskById(${t.id})">${esc(t.title)}</span>
      <span class="task-priority priority-${t.priority}" style="font-size:0.65rem;padding:1px 6px;">${t.priority}</span>
    </div>
  `).join('');
}

function renderYourDayReminders() {
  const el = document.getElementById('yourday-reminders');
  if (!el) return;
  const active = remindersCache.filter(r => !r.is_dismissed);
  if (!active.length) {
    el.innerHTML = `<div style="color:var(--text-muted);font-size:0.78rem;">No active reminders.</div>`;
    return;
  }
  el.innerHTML = active.slice(0, 2).map(r => `
    <div style="display:flex;align-items:center;gap:6px;padding:4px 0;">
      <span style="color:var(--warning);flex-shrink:0;">${icon('alarm', 13)}</span>
      <div style="flex:1;min-width:0;">
        <div class="truncate" style="color:var(--text-primary);font-weight:500;">${esc(r.title)}</div>
        <div style="font-size:0.68rem;color:var(--text-muted);">${formatTime(r.remind_at)}</div>
      </div>
      <button class="btn btn-ghost btn-sm" onclick="bridge.dismissReminder(${r.id})" style="padding:2px 6px;font-size:0.68rem;">Dismiss</button>
    </div>
  `).join('');
}

// ── Navigation & Subtabs ─────────────────────────────────────
const PAGE_TITLES = {
  home: 'Assistant',
  assistant: 'Assistant Chat',
  'my-spaces': 'My Spaces',
  activity: 'Activity & Tools',
  settings: 'Settings & Preferences',
};

function navigateTo(pageId) {
  if (pageId === 'notes' || pageId === 'tasks' || pageId === 'reminders') {
    openMySpaces(pageId);
    return;
  }
  if (pageId === 'history' || pageId === 'tools') {
    openActivity(pageId);
    return;
  }
  if (pageId === 'about') {
    openSettingsTab('about');
    return;
  }

  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  const target = document.getElementById(`page-${pageId}`);
  if (target) target.classList.add('active');

  const navPage = (pageId === 'assistant') ? 'home' : pageId;
  document.querySelectorAll('.nav-item').forEach(item => {
    item.classList.toggle('active', item.dataset.page === navPage);
  });
  document.getElementById('page-title').textContent = PAGE_TITLES[pageId] || pageId;
  appState.set('activePage', pageId);

  // Three-column right panel is shown on Assistant views (home & chat)
  const showRight = (pageId === 'home' || pageId === 'assistant');
  document.getElementById('app-shell')?.classList.toggle('with-right-panel', showRight);

  const switcher = document.getElementById('assistant-mode-switch');
  if (switcher) switcher.style.display = showRight ? 'flex' : 'none';
  const btnOrb = document.getElementById('btn-mode-orb');
  const btnChat = document.getElementById('btn-mode-chat');
  if (btnOrb && btnChat) {
    btnOrb.style.borderColor = pageId === 'home' ? 'var(--border-violet)' : '';
    btnOrb.style.color = pageId === 'home' ? 'var(--text-primary)' : '';
    btnChat.style.borderColor = pageId === 'assistant' ? 'var(--border-violet)' : '';
    btnChat.style.color = pageId === 'assistant' ? 'var(--text-primary)' : '';
  }

  if (scene) scene.setPaused(pageId !== 'home');

  if (pageId === 'my-spaces') {
    bridge.loadNotes('');
    bridge.loadTasks();
    bridge.loadReminders();
    bridge.loadMemories('');
  }
  if (pageId === 'activity') {
    bridge.loadConversations();
    bridge.loadActionLogs();
  }
  if (pageId === 'settings') refreshSettingsAll();
}
window.navigateTo = navigateTo;

function openMySpaces(tab = 'notes') {
  activeSpaceTab = tab;
  navigateTo('my-spaces');
  document.querySelectorAll('[data-space-tab]').forEach(b => b.classList.toggle('active', b.dataset.spaceTab === tab));
  document.querySelectorAll('#page-my-spaces .space-pane').forEach(p => p.classList.toggle('active', p.id === `space-pane-${tab}`));
}
window.openMySpaces = openMySpaces;

function openActivity(tab = 'history') {
  activeActivityTab = tab;
  navigateTo('activity');
  document.querySelectorAll('[data-activity-tab]').forEach(b => b.classList.toggle('active', b.dataset.activityTab === tab));
  document.querySelectorAll('#page-activity .space-pane').forEach(p => p.classList.toggle('active', p.id === `activity-pane-${tab}`));
}
window.openActivity = openActivity;

function openSettingsTab(tab) {
  if (appState.get('activePage') !== 'settings') {
    navigateTo('settings');
  }
  const nav = document.querySelector(`.settings-nav-item[data-tab="${tab}"]`);
  if (nav) showSettingsSection(nav, tab);
}
window.openSettingsTab = openSettingsTab;

function refreshSettingsAll() {
  bridge.loadSettings();
  bridge.loadProviders();
  bridge.loadWakeWordStatus();
  bridge.loadStartupStatus();
  bridge.loadMicDevices();
  bridge.loadMicStatus();
  bridge.loadVoices();
}
window.refreshSettingsAll = refreshSettingsAll;

// ── Notes ────────────────────────────────────────────────────
function updateNoteCategories() {
  const sel = document.getElementById('notes-category-filter');
  if (!sel) return;
  const cats = [...new Set(notesCache.map(n => n.category || 'General'))];
  sel.innerHTML = `<option value="all">All Categories</option>` +
    cats.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
  sel.value = cats.includes(noteCategoryFilter) ? noteCategoryFilter : 'all';
}

function setNoteCategoryFilter(cat) { noteCategoryFilter = cat; renderNotes(); }
window.setNoteCategoryFilter = setNoteCategoryFilter;

function renderNotes() {
  const grid = document.getElementById('notes-grid');
  if (!grid) return;
  const list = noteCategoryFilter === 'all' ? notesCache : notesCache.filter(n => n.category === noteCategoryFilter);
  if (!list.length) {
    grid.innerHTML = `<div class="empty-state"><div class="empty-icon">${icon('notes', 36)}</div><h3>No notes found</h3><p>Create a note or clear your filter.</p></div>`;
    return;
  }
  grid.innerHTML = list.map(n => `
    <div class="note-card" onclick="editNoteById(${n.id})">
      <div class="note-card-title">${esc(n.title)}</div>
      <div class="note-card-content">${esc(n.content)}</div>
      <div class="note-card-footer">
        <span class="note-category-badge">${esc(n.category)}</span>
        <button class="btn btn-danger btn-sm" style="padding:4px 8px;" onclick="event.stopPropagation();if(confirm('Delete note?'))bridge.deleteNote(${n.id})" aria-label="Delete note">${icon('trash', 14)}</button>
      </div>
    </div>
  `).join('');
}

function showNoteModal(id = 0, title = '', content = '', category = 'General') {
  showModal(id ? 'Edit Note' : 'New Note', `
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
window.editNoteById = (id) => {
  const n = notesCache.find(item => item.id === id);
  if (n) showNoteModal(n.id, n.title, n.content, n.category);
};

// ── Tasks ────────────────────────────────────────────────────
function setTaskFilter(f) { taskFilter = f; renderTasks(); }
function setTaskSort(s) { taskSort = s; renderTasks(); }
window.setTaskFilter = setTaskFilter;
window.setTaskSort = setTaskSort;

function renderTasks() {
  const listEl = document.getElementById('task-list');
  if (!listEl) return;
  let items = [...tasksCache];
  if (taskFilter === 'pending') items = items.filter(t => !t.is_completed);
  if (taskFilter === 'completed') items = items.filter(t => t.is_completed);

  const prioRank = { high: 0, medium: 1, low: 2 };
  if (taskSort === 'priority') items.sort((a, b) => (prioRank[a.priority] ?? 1) - (prioRank[b.priority] ?? 1));
  else if (taskSort === 'due') items.sort((a, b) => (a.due_date || '9999-99-99').localeCompare(b.due_date || '9999-99-99'));

  if (!items.length) {
    listEl.innerHTML = `<div class="empty-state"><div class="empty-icon">${icon('tasks', 36)}</div><h3>No matching tasks</h3><p>Add a task or switch filters.</p></div>`;
    return;
  }
  listEl.innerHTML = items.map(t => `
    <div class="task-item ${t.is_completed ? 'completed' : ''}">
      <div class="task-checkbox" onclick="bridge.toggleTask(${t.id})" role="checkbox" aria-checked="${Boolean(t.is_completed)}">
        ${t.is_completed ? icon('check', 13) : ''}
      </div>
      <div class="task-title" style="cursor:pointer;" onclick="editTaskById(${t.id})">${esc(t.title)}</div>
      ${t.due_date ? `<span style="font-size:0.75rem;color:var(--text-muted);">${esc(t.due_date)}</span>` : ''}
      <span class="task-priority priority-${t.priority}">${t.priority}</span>
      <button class="btn btn-icon" style="width:30px;height:30px;" onclick="editTaskById(${t.id})" aria-label="Edit task">${icon('edit', 14)}</button>
      <button class="btn btn-icon" style="width:30px;height:30px;" onclick="if(confirm('Delete task?'))bridge.deleteTask(${t.id})" aria-label="Delete task">${icon('trash', 14)}</button>
    </div>
  `).join('');
}

function showTaskModal(id = 0, title = '', desc = '', priority = 'medium', due = '') {
  showModal(id ? 'Edit Task' : 'New Task', `
    <div style="display:flex;flex-direction:column;gap:14px;">
      <input id="modal-task-title" type="text" placeholder="Task title" value="${esc(title)}" />
      <textarea id="modal-task-desc" placeholder="Description (optional)" style="min-height:60px;">${esc(desc)}</textarea>
      <div style="display:flex;gap:12px;">
        <div style="flex:1;"><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Priority</label>
          <select id="modal-task-prio">
            <option value="medium" ${priority === 'medium' ? 'selected' : ''}>Medium</option>
            <option value="high" ${priority === 'high' ? 'selected' : ''}>High</option>
            <option value="low" ${priority === 'low' ? 'selected' : ''}>Low</option>
          </select></div>
        <div style="flex:1;"><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Due Date</label>
          <input id="modal-task-due" type="date" value="${esc(due || '')}" /></div>
      </div>
    </div>
  `, () => {
    const t = document.getElementById('modal-task-title').value.trim();
    if (!t) return;
    const d = document.getElementById('modal-task-desc').value;
    const p = document.getElementById('modal-task-prio').value;
    const dueVal = document.getElementById('modal-task-due').value;
    if (id) bridge.updateTask(id, t, d, p, dueVal);
    else bridge.createTask(t, d, p, dueVal);
    closeModal();
  });
}
window.showTaskModal = showTaskModal;
window.editTaskById = (id) => {
  const t = tasksCache.find(item => item.id === id);
  if (t) showTaskModal(t.id, t.title, t.description || '', t.priority, t.due_date || '');
};

// ── Reminders ────────────────────────────────────────────────
function renderReminders() {
  const list = document.getElementById('reminder-list');
  if (!list) return;
  const active = remindersCache.filter(r => !r.is_dismissed);
  if (!active.length) {
    list.innerHTML = `<div class="empty-state"><div class="empty-icon">${icon('alarm', 36)}</div><h3>No active reminders</h3><p>Create a reminder to receive desktop alerts.</p></div>`;
    return;
  }
  list.innerHTML = active.map(r => `
    <div class="reminder-item">
      <span class="reminder-icon" style="color:var(--warning);">${icon('alarm', 18)}</span>
      <div class="reminder-info">
        <div class="reminder-title">${esc(r.title)}</div>
        <div class="reminder-time">${formatTime(r.remind_at)}</div>
      </div>
      <button class="btn btn-icon" style="width:30px;height:30px;" onclick="editReminderById(${r.id})" aria-label="Edit reminder">${icon('edit', 14)}</button>
      <button class="btn btn-ghost btn-sm" onclick="bridge.dismissReminder(${r.id})">Dismiss</button>
      <button class="btn btn-icon" style="width:30px;height:30px;" onclick="if(confirm('Delete reminder?'))bridge.deleteReminder(${r.id})" aria-label="Delete reminder">${icon('trash', 14)}</button>
    </div>
  `).join('');
}

function showReminderModal(id = 0, title = '', desc = '', remindAt = '') {
  const minDate = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  const inputVal = remindAt ? remindAt.replace(' ', 'T').slice(0, 16) : '';
  showModal(id ? 'Edit Reminder' : 'New Reminder', `
    <div style="display:flex;flex-direction:column;gap:14px;">
      <input id="modal-rem-title" type="text" placeholder="Reminder title" value="${esc(title)}" />
      <textarea id="modal-rem-desc" placeholder="Details (optional)" style="min-height:60px;">${esc(desc)}</textarea>
      <div><label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Date &amp; Time (Local)</label>
        <input id="modal-rem-time" type="datetime-local" min="${minDate}" value="${esc(inputVal)}" /></div>
    </div>
  `, () => {
    const t = document.getElementById('modal-rem-title').value.trim();
    const d = document.getElementById('modal-rem-desc').value;
    const time = document.getElementById('modal-rem-time').value;
    if (!t || !time) {
      notifications.show('Missing Fields', 'Please enter a reminder title and local date/time.', 'warning');
      return;
    }
    const formatted = time.replace('T', ' ') + ':00';
    if (id) bridge.updateReminder(id, t, d, formatted);
    else bridge.createReminder(t, d, formatted);
    closeModal();
  });
}
window.showReminderModal = showReminderModal;
window.editReminderById = (id) => {
  const r = remindersCache.find(item => item.id === id);
  if (r) showReminderModal(r.id, r.title, r.description || '', r.remind_at || '');
};

// ── History & Sidebar Recents ────────────────────────────────
function filterHistory(q) {
  const term = (q || '').trim().toLowerCase();
  const filtered = term ? conversationsCache.filter(c => (c.title || '').toLowerCase().includes(term)) : conversationsCache;
  renderHistory(filtered);
}
window.filterHistory = filterHistory;

function renderHistory(conversations) {
  const list = document.getElementById('history-list');
  if (!list) return;
  if (!conversations.length) {
    list.innerHTML = `<div class="empty-state"><div class="empty-icon">${icon('history', 36)}</div><h3>No conversations yet</h3><p>Start a conversation with VYOM.</p></div>`;
    return;
  }
  list.innerHTML = conversations.map(c => `
    <div class="card" onclick="bridge.loadConversation(${c.id});navigateTo('assistant')" style="cursor:pointer;display:flex;justify-content:space-between;align-items:center;padding:14px 18px;">
      <div>
        <div style="font-weight:600;font-size:0.9rem;">${esc(c.title)}</div>
        <div style="font-size:0.75rem;color:var(--text-muted);margin-top:2px;">${formatTime(c.updated_at)}</div>
      </div>
      <button class="btn btn-danger btn-sm" style="padding:4px 8px;" onclick="event.stopPropagation();if(confirm('Delete conversation?'))bridge.deleteConversation(${c.id})" aria-label="Delete conversation">${icon('trash', 14)}</button>
    </div>
  `).join('');
}

function renderSidebarRecent(conversations) {
  const box = document.getElementById('sidebar-recent-list');
  if (!box) return;
  if (!conversations.length) {
    box.innerHTML = `<div style="font-size:0.76rem;color:var(--text-muted);padding:6px 10px;">No recent chats yet.</div>`;
    return;
  }
  box.innerHTML = conversations.slice(0, 8).map(c => `
    <div class="recent-conv-item" onclick="bridge.loadConversation(${c.id});navigateTo('assistant')" title="${esc(c.title)}">
      <span style="color:var(--text-muted);flex-shrink:0;">${icon('bot', 12)}</span>
      <span class="recent-conv-title">${esc(c.title)}</span>
    </div>
  `).join('');
}

// ── AI Providers, Wake Word & Universal Mic ──────────────────
function renderProviders(payload) {
  providersState = payload;
  updateProviderLabels(payload.active_label);

  const prefSel = document.getElementById('preferred-provider-select');
  if (prefSel && payload.preferred) prefSel.value = payload.preferred;

  const list = document.getElementById('providers-list');
  if (!list) return;

  list.innerHTML = (payload.providers || []).map(p => {
    const models = p.models || [];
    const hasActiveInList = models.some(m => m.id === p.active_model);
    const modelOptions = (hasActiveInList ? models : [{ id: p.active_model, label: p.active_model, free_tier: true }, ...models])
      .map(m => `<option value="${esc(m.id)}" ${m.id === p.active_model ? 'selected' : ''}>${esc(m.label || m.id)}</option>`)
      .join('');

    const badgeClass = p.configured ? 'badge-green' : 'badge-amber';
    const visionTag = p.supports_vision ? 'Vision + Text' : 'Text Only';
    return `
      <div class="provider-card ${p.is_preferred ? 'preferred' : ''}">
        <div class="flex justify-between items-center">
          <div>
            <div style="font-weight:700;font-size:1rem;">${esc(p.name)}</div>
            <div style="font-size:0.75rem;color:var(--text-muted);">${p.is_local ? 'Local Offline Endpoint' : 'Cloud API'} • ${visionTag} • Source: ${esc(p.source)}</div>
          </div>
          <span class="badge ${badgeClass}">${esc(p.status_text)}</span>
        </div>
        <div style="font-size:0.78rem;color:var(--text-secondary);line-height:1.45;">${esc(p.free_tier?.summary || '')}</div>
        ${p.is_local ? `
          <div><label style="font-size:0.75rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Ollama Base URL</label>
            <input type="text" id="prov-url-${p.id}" value="${esc(p.masked_credential || 'http://localhost:11434')}" /></div>
        ` : `
          <div><label style="font-size:0.75rem;color:var(--text-secondary);display:block;margin-bottom:4px;">API Key ${p.masked_credential ? `(Saved: ${esc(p.masked_credential)})` : ''}</label>
            <input type="password" id="prov-key-${p.id}" placeholder="${p.masked_credential ? esc(p.masked_credential) + ' (enter new key to replace)' : 'Paste API key...'}" /></div>
        `}
        <div><label style="font-size:0.75rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Model</label>
          <select id="prov-model-${p.id}">${modelOptions}</select></div>
        <div class="flex gap-2" style="flex-wrap:wrap;margin-top:auto;">
          <button class="btn btn-primary btn-sm" onclick="saveProvider('${p.id}')">Save</button>
          <button class="btn btn-ghost btn-sm" onclick="bridge.testProvider('${p.id}')">Test</button>
          ${!p.is_local && p.configured ? `<button class="btn btn-danger btn-sm" onclick="bridge.clearProviderSecret('${p.id}')">Clear Key</button>` : ''}
        </div>
      </div>
    `;
  }).join('');
}

window.saveProvider = (pid) => {
  const model = document.getElementById(`prov-model-${pid}`)?.value || '';
  const payload = { provider_id: pid, model };
  if (pid === 'ollama') payload.base_url = document.getElementById(`prov-url-${pid}`)?.value?.trim() || 'http://localhost:11434';
  else {
    const keyVal = document.getElementById(`prov-key-${pid}`)?.value?.trim() || '';
    if (keyVal) payload.api_key = keyVal;
  }
  bridge.saveProviderConfig(payload);
  const keyInput = document.getElementById(`prov-key-${pid}`);
  if (keyInput) keyInput.value = '';
};

window.updateProviderPolicy = () => {
  const pref = document.getElementById('preferred-provider-select')?.value || 'auto';
  bridge.updateSettings({ ai_preferred_provider: pref });
  setTimeout(() => bridge.loadProviders(), 250);
};

function renderWakeWordStatus() {
  const el = document.getElementById('wake-status-summary');
  if (!el) return;
  const modeLabel = {
    offline_vosk: 'Offline Vosk Keyword Spotting (0 cloud audio)',
    online_consent: 'Consent-Gated Cloud Keyword Spotting',
    ptt: 'Push-to-Talk & Global Hotkey (Background listening inactive)',
  }[wakeStatus.mode] || wakeStatus.mode;

  const modelPart = wakeStatus.model_installed ? `Model installed: ${wakeStatus.model_name}` : 'Offline Vosk model not installed';
  const cpuPart = wakeStatus.listening ? ` • Est. CPU: ${wakeStatus.cpu_percent || 0}%` : '';
  const errPart = wakeStatus.mic_error ? ` • Warning: ${wakeStatus.mic_error}` : '';
  el.textContent = `${modeLabel} • ${modelPart}${cpuPart}${errPart}`;

  const dlBtn = document.getElementById('btn-download-vosk');
  if (dlBtn) dlBtn.style.display = wakeStatus.model_installed ? 'none' : 'inline-flex';
  renderMicStatus();
}

function renderMicStatus() {
  const nameEl = document.getElementById('mic-active-name');
  const typeEl = document.getElementById('mic-active-type');
  const badgeEl = document.getElementById('mic-monitor-badge');
  const detailEl = document.getElementById('mic-status-detail');
  const muteBtn = document.getElementById('btn-mic-mute');
  if (!nameEl) return;

  const typeLabel = { builtin: 'Built-in', usb: 'USB Mic', wired: 'Wired Headset', bluetooth: 'Bluetooth', other: 'Audio Input' }[micStatus.active_device_type] || 'Audio Input';
  nameEl.textContent = micStatus.active_device_name || 'No Microphone Found';
  if (typeEl) typeEl.textContent = typeLabel;
  if (badgeEl) {
    if (micStatus.muted) badgeEl.textContent = 'Muted';
    else if (micTestRunning) badgeEl.textContent = 'Testing Input';
    else if (wakeStatus.listening) badgeEl.textContent = 'Wake Monitoring';
    else badgeEl.textContent = 'Ready (PTT / On-Demand)';
  }
  if (muteBtn) {
    muteBtn.innerHTML = micStatus.muted ? `${icon('mic', 14)} Unmute Mic` : `${icon('micOff', 14)} Mute Mic`;
  }
  if (detailEl) {
    const parts = [micStatus.selection_mode === 'preferred' ? 'Mode: Preferred Device' : 'Mode: Automatic (Windows Default)'];
    if (micStatus.active_samplerate) parts.push(`${micStatus.active_samplerate} Hz`);
    parts.push(micStatus.permission_allowed === false ? `Privacy: ${micStatus.permission_reason}` : 'Windows Mic Privacy: Allowed');
    if (micStatus.fallback_active && micStatus.fallback_reason) parts.push(micStatus.fallback_reason);
    detailEl.textContent = parts.join(' • ');
  }
}

window.toggleMicAutoSelect = (el) => {
  const autoOn = !el.classList.contains('on');
  el.classList.toggle('on', autoOn);
  const sel = document.getElementById('mic-device-select');
  if (autoOn) {
    if (sel) { sel.dataset.mode = 'auto'; sel.value = ''; }
    bridge.updateSettings({ microphone_selection_mode: 'auto' });
  } else {
    const uid = (sel && sel.value) || sel?.dataset.savedUid || (micDevicesCache[0]?.uid || '');
    if (sel) { sel.dataset.mode = 'preferred'; sel.dataset.savedUid = uid; sel.value = uid; }
    bridge.updateSettings({ microphone_selection_mode: 'preferred', microphone_device_uid: uid });
  }
};

window.onMicDeviceSelect = (uid) => {
  const autoToggle = document.getElementById('toggle-mic-auto');
  const sel = document.getElementById('mic-device-select');
  if (!uid) {
    if (autoToggle) autoToggle.classList.add('on');
    if (sel) sel.dataset.mode = 'auto';
    bridge.updateSettings({ microphone_selection_mode: 'auto' });
  } else {
    if (autoToggle) autoToggle.classList.remove('on');
    if (sel) { sel.dataset.mode = 'preferred'; sel.dataset.savedUid = uid; }
    bridge.updateSettings({ microphone_selection_mode: 'preferred', microphone_device_uid: uid });
  }
};

window.toggleMicMute = () => bridge.setMicMuted(!micStatus.muted);
window.toggleMicTest = () => (micTestRunning ? bridge.stopMicTest() : bridge.startMicTest());

// ── Settings Sync ────────────────────────────────────────────
function setToggleState(id, enabled) {
  const el = document.getElementById(id);
  if (el) el.classList.toggle('on', Boolean(enabled));
}

function applySettings(settings) {
  if (settings.theme) applyTheme(settings.theme);
  if (settings.greet_on_start !== undefined) setToggleState('toggle-greeting', settings.greet_on_start !== 'false');
  if (settings.wake_word_enabled !== undefined) setToggleState('toggle-wakeword', settings.wake_word_enabled === 'true');
  if (settings.wake_word_cloud_consent !== undefined) setToggleState('toggle-wake-consent', settings.wake_word_cloud_consent === 'true');
  if (settings.continuous_voice_mode !== undefined) setToggleState('toggle-continuous-voice', settings.continuous_voice_mode === 'true');
  if (settings.confirm_cloud_file_upload !== undefined) setToggleState('toggle-upload-confirm', settings.confirm_cloud_file_upload !== 'false');
  if (settings.ai_allow_cloud_fallback !== undefined) setToggleState('toggle-cloud-fallback', settings.ai_allow_cloud_fallback === 'true');
  if (settings.ai_allow_paid_models !== undefined) setToggleState('toggle-paid-fallback', settings.ai_allow_paid_models === 'true');
  if (settings.mic_noise_suppression !== undefined) setToggleState('toggle-mic-ns', settings.mic_noise_suppression !== 'false');
  if (settings.mic_vad_enabled !== undefined) setToggleState('toggle-mic-vad', settings.mic_vad_enabled !== 'false');
  if (settings.mic_muted !== undefined) micStatus.muted = settings.mic_muted === 'true';

  if (settings.mic_sensitivity) {
    const ms = document.getElementById('mic-sensitivity');
    const msv = document.getElementById('mic-sensitivity-val');
    if (ms) ms.value = settings.mic_sensitivity;
    if (msv) msv.textContent = settings.mic_sensitivity + '%';
  }

  const autoMode = (settings.microphone_selection_mode || 'auto') !== 'preferred';
  setToggleState('toggle-mic-auto', autoMode);
  const mSel = document.getElementById('mic-device-select');
  if (mSel) {
    if (settings.microphone_device_uid !== undefined) mSel.dataset.savedUid = settings.microphone_device_uid;
    mSel.dataset.mode = autoMode ? 'auto' : 'preferred';
    mSel.value = (!autoMode && mSel.dataset.savedUid) ? mSel.dataset.savedUid : '';
  }

  if (settings.orb_3d_enabled !== undefined) {
    const orbOn = settings.orb_3d_enabled !== 'false';
    setToggleState('toggle-3d', orbOn);
    if (!orbOn && scene) { scene.destroy(); scene = null; }
    else if (orbOn && !scene) setupOrb();
  }
  if (settings.orb_quality) {
    const qSel = document.getElementById('orb-quality-select');
    if (qSel) qSel.value = settings.orb_quality;
    if (scene) scene.setQuality(settings.orb_quality);
  }
  if (settings.reduced_motion !== undefined) {
    const rm = settings.reduced_motion === 'true';
    setToggleState('toggle-reduced-motion', rm);
    if (scene) scene.setReducedMotion(rm);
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
  if (settings.speech_voice_id !== undefined) {
    const vSel = document.getElementById('tts-voice-select');
    if (vSel) { vSel.dataset.saved = settings.speech_voice_id; vSel.value = settings.speech_voice_id; }
  }
  if (settings.OPENWEATHER_API_KEY_STATUS) {
    const owStatus = document.getElementById('weather-key-status');
    const st = settings.OPENWEATHER_API_KEY_STATUS;
    if (owStatus) {
      owStatus.textContent = st.configured
        ? `Saved (${st.masked} via ${st.source}). Enter new key to replace.`
        : 'Not configured. Optional for live weather lookup.';
    }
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

function applyOrbQuality(q) { if (scene) scene.setQuality(q); bridge.updateSettings({ orb_quality: q }); }
window.applyOrbQuality = applyOrbQuality;

function toggleReducedMotion(el) {
  el.classList.toggle('on');
  const rm = el.classList.contains('on');
  if (scene) scene.setReducedMotion(rm);
  bridge.updateSettings({ reduced_motion: rm ? 'true' : 'false' });
}
window.toggleReducedMotion = toggleReducedMotion;

function toggleSetting(el, key) {
  el.classList.toggle('on');
  bridge.updateSettings({ [key]: el.classList.contains('on') ? 'true' : 'false' });
}
window.toggleSetting = toggleSetting;

function toggleStartupSetting(el) {
  const next = !el.classList.contains('on');
  el.classList.toggle('on', next);
  bridge.setStartupEnabled(next);
}
window.toggleStartupSetting = toggleStartupSetting;

function togglePauseApp() { bridge.setAppPaused(!appPaused); }
window.togglePauseApp = togglePauseApp;

function toggle3DEffects(el) {
  el.classList.toggle('on');
  const enabled = el.classList.contains('on');
  if (!enabled && scene) { scene.destroy(); scene = null; }
  else if (enabled && !scene) setupOrb();
  bridge.updateSettings({ orb_3d_enabled: enabled.toString() });
}
window.toggle3DEffects = toggle3DEffects;

function showSettingsSection(el, sectionId) {
  document.querySelectorAll('.settings-nav-item').forEach(i => i.classList.remove('active'));
  el.classList.add('active');
  document.querySelectorAll('.settings-pane').forEach(p => p.classList.remove('active'));
  document.getElementById(`pane-${sectionId}`)?.classList.add('active');
}
window.showSettingsSection = showSettingsSection;

function saveWeatherKey() {
  const val = document.getElementById('weather-key-input')?.value?.trim();
  if (!val) return;
  bridge.updateSettings({ OPENWEATHER_API_KEY: val });
  document.getElementById('weather-key-input').value = '';
  setTimeout(() => { bridge.loadSettings(); bridge.loadWeather(''); }, 300);
}
window.saveWeatherKey = saveWeatherKey;

let memoriesCache = [];

function renderMemories(memories) {
  memoriesCache = memories || [];
  const box = document.getElementById('memory-list');
  if (!box) return;
  if (!memoriesCache.length) {
    box.innerHTML = `<div class="empty-state"><div class="empty-icon">${icon('memory', 36)}</div><h3>No saved personal memories</h3><p>Tell VYOM "Remember that..." or click Add Memory. Temporary conversation history remains separate.</p></div>`;
    return;
  }
  box.innerHTML = memoriesCache.map(m => `
    <div class="memory-card ${m.is_pinned ? 'pinned' : ''}">
      <div style="flex:1;min-width:0;">
        <div class="flex items-center gap-2" style="margin-bottom:4px;flex-wrap:wrap;">
          <span class="badge badge-violet">${esc(m.category)}</span>
          ${m.is_pinned ? `<span class="badge badge-cyan">Pinned</span>` : ''}
          <span style="font-size:0.72rem;color:var(--text-muted);">${esc(m.source)} • ${formatTime(m.updated_at)}</span>
        </div>
        <div style="font-size:0.88rem;color:var(--text-primary);line-height:1.45;">${esc(m.content)}</div>
      </div>
      <div class="flex gap-1" style="flex-shrink:0;">
        <button class="btn btn-ghost btn-sm" onclick="togglePinMemory(${m.id})" title="${m.is_pinned ? 'Unpin' : 'Pin'}" style="padding:4px 8px;">${m.is_pinned ? 'Unpin' : 'Pin'}</button>
        <button class="btn btn-ghost btn-sm" onclick="editMemoryById(${m.id})" aria-label="Edit memory" style="padding:4px 8px;">${icon('edit', 13)}</button>
        <button class="btn btn-danger btn-sm" onclick="bridge.deleteMemory(${m.id})" aria-label="Delete memory" style="padding:4px 8px;">${icon('trash', 13)}</button>
      </div>
    </div>
  `).join('');
}

function showMemoryModal(existing = null) {
  const isEdit = Boolean(existing);
  const cat = existing?.category || 'preference';
  const body = `
    <div style="display:flex;flex-direction:column;gap:12px;">
      <div>
        <label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Category</label>
        <select id="modal-mem-cat">
          <option value="preference" ${cat === 'preference' ? 'selected' : ''}>Preference</option>
          <option value="project" ${cat === 'project' ? 'selected' : ''}>Project</option>
          <option value="fact" ${cat === 'fact' ? 'selected' : ''}>Personal Fact / Context</option>
        </select>
      </div>
      <div>
        <label style="font-size:0.8rem;color:var(--text-secondary);display:block;margin-bottom:4px;">Memory Content (no API keys or passwords)</label>
        <textarea id="modal-mem-content" rows="3" placeholder="e.g. I prefer concise Python examples using dataclasses.">${esc(existing?.content || '')}</textarea>
      </div>
    </div>
  `;
  showModal(isEdit ? 'Edit Saved Memory' : 'Save Personal Memory', body, () => {
    const newCat = document.getElementById('modal-mem-cat').value;
    const text = document.getElementById('modal-mem-content').value.trim();
    if (!text) return;
    if (isEdit) bridge.updateMemory(existing.id, newCat, text, Boolean(existing.is_pinned));
    else bridge.saveMemory(newCat, text);
    closeModal();
  });
}
window.showMemoryModal = showMemoryModal;

function editMemoryById(id) {
  const item = memoriesCache.find(m => m.id === id);
  if (item) showMemoryModal(item);
}
window.editMemoryById = editMemoryById;

function togglePinMemory(id) {
  const item = memoriesCache.find(m => m.id === id);
  if (item) bridge.updateMemory(item.id, item.category, item.content, !item.is_pinned);
}
window.togglePinMemory = togglePinMemory;

function confirmClearMemories() {
  showConfirmModal('Clear Saved Memory', 'Permanently delete all saved personal preferences, project context, and facts? Notes, tasks, and conversations stay intact.', () => {
    bridge.clearMemories();
  });
}
window.confirmClearMemories = confirmClearMemories;

function renderActionLogs(logs) {
  const box = document.getElementById('action-logs-list');
  if (!box) return;
  const list = logs || [];
  if (!list.length) {
    box.innerHTML = `<div class="empty-state"><div class="empty-icon">${icon('activity', 36)}</div><h3>No agent actions recorded yet</h3><p>Desktop tool executions, confirmations, and blocked actions appear here.</p></div>`;
    return;
  }
  const badgeMap = { executed: 'badge-green', confirmed: 'badge-green', proposed: 'badge-amber', cancelled: 'badge-amber', blocked: 'badge-red', failed: 'badge-red' };
  box.innerHTML = list.map(row => `
    <div class="action-log-row">
      <div style="flex:1;min-width:0;">
        <div class="flex items-center gap-2" style="margin-bottom:3px;flex-wrap:wrap;">
          <span class="badge ${badgeMap[row.status] || 'badge-cyan'}">${esc(row.status)}</span>
          <strong style="font-size:0.84rem;color:var(--text-primary);">${esc(row.tool_name)}</strong>
          <span style="font-size:0.72rem;color:var(--text-muted);">${formatTime(row.created_at)}</span>
        </div>
        <div style="font-size:0.82rem;color:var(--text-secondary);">${esc(row.summary)}</div>
        ${row.outcome ? `<div style="font-size:0.76rem;color:var(--text-muted);margin-top:3px;">Outcome: ${esc(row.outcome)}</div>` : ''}
      </div>
    </div>
  `).join('');
}

function confirmClearData() {
  showConfirmModal('Clear Local Data', 'Permanently delete all local notes, tasks, reminders, and conversations?', () => {
    bridge.clearAllData();
    navigateTo('home');
  });
}
window.confirmClearData = confirmClearData;

function confirmQuitApp() {
  showConfirmModal('Quit VYOM Completely', 'This will stop background wake-word listening and exit VYOM completely.', () => bridge.quitApplication());
}
window.confirmQuitApp = confirmQuitApp;

// ── Smart Tools ──────────────────────────────────────────────
function runTool(tool) {
  if (tool === 'calculator') {
    showModal('Safe Math Calculator', `<input id="modal-calc-expr" type="text" placeholder="e.g. sqrt(144) + 25 * 4" />`, () => {
      const expr = document.getElementById('modal-calc-expr').value.trim();
      if (expr) { bridge.sendMessage(`Calculate ${expr}`); navigateTo('assistant'); }
      closeModal();
    });
  }
}
window.runTool = runTool;

function promptSearch(engine) {
  showModal(`Search ${engine[0].toUpperCase() + engine.slice(1)}`, `<input id="modal-search-q" type="text" placeholder="Enter search query..." />`, () => {
    const q = document.getElementById('modal-search-q').value.trim();
    if (q) bridge.webSearch(engine, q);
    closeModal();
  });
}
window.promptSearch = promptSearch;

function showWeatherTool() {
  showModal('Check Weather', `<input id="modal-weather-city" type="text" placeholder="City name (leave empty for default)" />`, () => {
    const city = document.getElementById('modal-weather-city').value.trim();
    bridge.loadWeather(city);
    closeModal();
  });
}
window.showWeatherTool = showWeatherTool;

function renderWeatherToolResult(data) {
  const output = document.getElementById('tool-output');
  if (!output) return;
  if (!data.available) {
    output.innerHTML = `<div class="card"><p style="color:var(--warning);font-weight:600;">Weather Unavailable</p><p style="color:var(--text-secondary);font-size:0.9rem;margin-top:4px;">${esc(data.message || data.error || 'Weather service not configured.')}</p></div>`;
    return;
  }
  output.innerHTML = `
    <div class="card" style="display:flex;justify-content:space-between;align-items:center;">
      <div>
        <div style="font-size:1.1rem;font-weight:700;">${esc(data.city)}, ${esc(data.country)}</div>
        <div style="color:var(--text-secondary);font-size:0.9rem;">${esc(data.description)} • Humidity ${data.humidity}% • Wind ${data.wind_speed} m/s</div>
      </div>
      <div style="font-size:2.4rem;font-weight:800;color:var(--accent-cyan);font-family:var(--font-display);">${data.temp}°C</div>
    </div>`;
}

function showVolumeTool() {
  showModal('System Volume', `
    <div>
      <label style="font-size:0.85rem;color:var(--text-secondary);display:block;margin-bottom:8px;">Volume Level: <span id="modal-vol-val" class="text-accent">50%</span></label>
      <input id="modal-vol-slider" type="range" min="0" max="100" value="50" oninput="document.getElementById('modal-vol-val').textContent=this.value+'%'" />
    </div>
  `, () => {
    const lvl = document.getElementById('modal-vol-slider').value;
    bridge.sendMessage(`Set volume to ${lvl}%`);
    closeModal();
  });
}
window.showVolumeTool = showVolumeTool;

function showTimeTool() {
  const output = document.getElementById('tool-output');
  if (!output) return;
  const now = new Date();
  output.innerHTML = `
    <div class="card" style="text-align:center;padding:28px;">
      <div style="font-size:2.8rem;font-weight:800;color:var(--accent-cyan);font-family:var(--font-display);">${now.toLocaleTimeString()}</div>
      <div style="color:var(--text-secondary);margin-top:6px;">${now.toLocaleDateString('en-US', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' })}</div>
    </div>`;
}
window.showTimeTool = showTimeTool;

// ── Modal System ─────────────────────────────────────────────
let _currentModalConfirm = null;
let _currentModalCancel = null;

function showModal(title, body, onConfirm, onCancel = null, confirmLabel = 'Save') {
  closeModal();
  _currentModalConfirm = onConfirm;
  _currentModalCancel = onCancel;
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.id = 'modal-overlay';
  overlay.innerHTML = `
    <div class="modal" role="dialog" aria-modal="true">
      <div class="modal-header">
        <span class="modal-title">${esc(title)}</span>
        <button class="modal-close" id="modal-close-x" aria-label="Close modal">${icon('x', 18)}</button>
      </div>
      ${body}
      <div class="modal-footer">
        <button class="btn btn-ghost" id="modal-cancel-btn">Cancel</button>
        <button class="btn btn-primary" id="modal-confirm-btn">${esc(confirmLabel)}</button>
      </div>
    </div>`;
  overlay.addEventListener('click', (e) => { if (e.target === overlay) cancelModal(); });
  overlay.querySelector('#modal-close-x').addEventListener('click', cancelModal);
  overlay.querySelector('#modal-cancel-btn').addEventListener('click', cancelModal);
  overlay.querySelector('#modal-confirm-btn').addEventListener('click', () => { if (_currentModalConfirm) _currentModalConfirm(); });
  document.body.appendChild(overlay);
}

function showConfirmModal(title, message, onConfirm, onCancel = null) {
  showModal(title, `<p style="color:var(--text-secondary);line-height:1.6;">${esc(message)}</p>`, () => {
    closeModal();
    onConfirm?.();
  }, onCancel, 'Confirm');
}

function closeModal() {
  document.getElementById('modal-overlay')?.remove();
  _currentModalConfirm = null;
  _currentModalCancel = null;
}
function cancelModal() { const fn = _currentModalCancel; closeModal(); fn?.(); }
window.closeModal = closeModal;
window.cancelModal = cancelModal;

// ── Utilities ────────────────────────────────────────────────
function getGreeting() { const h = new Date().getHours(); return h < 12 ? 'Morning' : h < 17 ? 'Afternoon' : 'Evening'; }
function updateClock() {
  const now = new Date();
  const timeEl = document.getElementById('current-time');
  const dateEl = document.getElementById('current-date');
  const shortEl = document.getElementById('yourday-short-date');
  if (timeEl) timeEl.textContent = now.toLocaleTimeString();
  if (dateEl) dateEl.textContent = now.toLocaleDateString('en-US', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' });
  if (shortEl) shortEl.textContent = now.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}
function esc(str) {
  return String(str || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function formatTime(str) {
  if (!str) return '';
  try { return new Date(str).toLocaleString(); } catch { return str; }
}

document.addEventListener('DOMContentLoaded', init);
