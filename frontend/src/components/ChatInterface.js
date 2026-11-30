/**
 * VYOM – Chat Interface component (streaming markdown + code highlight)
 */
import { marked } from 'marked';
import hljs from 'highlight.js';

// Configure marked
marked.setOptions({ breaks: true, gfm: true });

const renderer = new marked.Renderer();
renderer.code = (code, lang) => {
  const language = hljs.getLanguage(lang) ? lang : 'plaintext';
  const highlighted = hljs.highlight(code, { language }).value;
  return `
    <div class="code-block-wrapper">
      <button class="code-copy-btn" onclick="navigator.clipboard.writeText(this.closest('.code-block-wrapper').querySelector('code').innerText)">Copy</button>
      <pre><code class="hljs language-${language}">${highlighted}</code></pre>
    </div>
  `;
};
marked.use({ renderer });

export class ChatInterface {
  constructor(container, bridge, notifications) {
    this._container = container;
    this._bridge    = bridge;
    this._notif     = notifications;
    this._messages  = [];
    this._streaming = false;
    this._streamEl  = null;
    this._render();
    this._bindEvents();
    this._setupBridgeListeners();
    this._loadMessages();
  }

  _render() {
    this._container.innerHTML = `
      <div class="chat-container">
        <div class="chat-header" style="
          display:flex; align-items:center; justify-content:space-between;
          padding:14px 24px; border-bottom:1px solid var(--border);
          background:var(--bg-secondary); flex-shrink:0;
        ">
          <div style="display:flex;align-items:center;gap:10px;">
            <div class="status-dot listening" id="chat-status-dot"></div>
            <span style="font-weight:600;font-size:0.95rem;">VYOM Chat</span>
          </div>
          <div style="display:flex;gap:8px;">
            <button class="btn btn-ghost" id="chat-search-btn" title="Search" style="padding:6px 12px;font-size:0.8rem;">🔍 Search</button>
            <button class="btn btn-ghost" id="chat-clear-btn" title="Clear" style="padding:6px 12px;font-size:0.8rem;">🗑 Clear</button>
            <button class="btn btn-ghost" id="chat-new-btn" title="New conversation" style="padding:6px 12px;font-size:0.8rem;">➕ New</button>
          </div>
        </div>

        <div class="chat-messages" id="chat-messages"></div>
        <div class="scroll-to-bottom" id="scroll-btn">↓</div>

        <div class="chat-input-area">
          <div class="quick-commands" id="quick-cmds">
            <div class="quick-cmd" data-cmd="What can you do?">What can you do?</div>
            <div class="quick-cmd" data-cmd="Open Notepad">Open Notepad</div>
            <div class="quick-cmd" data-cmd="Tell me the time">What time is it?</div>
            <div class="quick-cmd" data-cmd="Tell me a fun fact">Fun fact</div>
            <div class="quick-cmd" data-cmd="Help me brainstorm ideas">Brainstorm</div>
          </div>
          <div class="chat-input-row">
            <textarea
              class="chat-textarea"
              id="chat-input"
              placeholder="Message VYOM... (Enter to send, Shift+Enter for new line)"
              rows="1"
            ></textarea>
            <button class="btn btn-icon" id="chat-mic-btn" title="Voice input" style="color:var(--accent-cyan)">🎙️</button>
            <button class="send-btn" id="chat-send-btn" title="Send">➤</button>
          </div>
        </div>
      </div>
    `;

    this._msgContainer = this._container.querySelector('#chat-messages');
    this._input        = this._container.querySelector('#chat-input');
    this._scrollBtn    = this._container.querySelector('#scroll-btn');
    this._statusDot    = this._container.querySelector('#chat-status-dot');
  }

  _bindEvents() {
    // Send
    this._container.querySelector('#chat-send-btn').addEventListener('click', () => this._send());
    this._input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); this._send(); }
    });

    // Auto-resize textarea
    this._input.addEventListener('input', () => {
      this._input.style.height = 'auto';
      this._input.style.height = Math.min(this._input.scrollHeight, 160) + 'px';
    });

    // Quick commands
    this._container.querySelectorAll('.quick-cmd').forEach(el => {
      el.addEventListener('click', () => {
        this._input.value = el.dataset.cmd;
        this._send();
      });
    });

    // Mic
    this._container.querySelector('#chat-mic-btn').addEventListener('click', () => {
      this._bridge.activateMic();
    });

    // Clear
    this._container.querySelector('#chat-clear-btn').addEventListener('click', () => {
      if (confirm('Clear this conversation?')) {
        this._bridge.clearConversation();
        this._msgContainer.innerHTML = '';
        this._messages = [];
      }
    });

    // New conversation
    this._container.querySelector('#chat-new-btn').addEventListener('click', () => {
      this._bridge.newConversation();
      this._msgContainer.innerHTML = '';
      this._messages = [];
      this._notif.show('New Conversation', 'Started a fresh conversation.', 'info');
    });

    // Scroll-to-bottom
    this._scrollBtn.addEventListener('click', () => this._scrollToBottom());
    this._msgContainer.addEventListener('scroll', () => {
      const { scrollTop, scrollHeight, clientHeight } = this._msgContainer;
      const atBottom = scrollHeight - scrollTop - clientHeight < 60;
      this._scrollBtn.classList.toggle('visible', !atBottom);
    });
  }

  _setupBridgeListeners() {
    this._bridge.on('assistantResponse', (text) => {
      this._removeTypingIndicator();
      this._addMessage('assistant', text);
    });
    this._bridge.on('assistantStateChanged', (state) => {
      this._updateStatus(state);
      if (state === 'processing') {
        this._showTypingIndicator();
      } else {
        this._removeTypingIndicator();
      }
    });
    this._bridge.on('speechRecognized', (text) => {
      this._addMessage('user', text, true);
    });
    this._bridge.on('messagesLoaded', (json) => {
      const msgs = JSON.parse(json);
      this._msgContainer.innerHTML = '';
      this._messages = [];
      msgs.forEach(m => this._addMessage(m.role, m.content, false, false));
      this._scrollToBottom();
    });
  }

  _loadMessages() {
    this._bridge.loadMessages();
  }

  addExternalUserMessage(text) {
    if (text) this._addMessage('user', text);
  }

  _send() {
    const text = this._input.value.trim();
    if (!text) return;
    this._input.value = '';
    this._input.style.height = 'auto';
    this._addMessage('user', text);
    this._bridge.sendMessage(text);
  }

  _addMessage(role, content, fromVoice = false, scroll = true) {
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const avatar = role === 'user' ? '👤' : '🤖';

    const msgEl = document.createElement('div');
    msgEl.className = `message ${role}`;
    msgEl.innerHTML = `
      <div class="message-avatar">${avatar}</div>
      <div>
        <div class="message-bubble">
          <div class="message-content">${this._renderContent(content)}</div>
          ${role === 'assistant' ? `
            <div class="message-actions">
              <button class="message-action-btn" onclick="navigator.clipboard.writeText(this.closest('.message-bubble').querySelector('.message-content').innerText)">📋 Copy</button>
              <button class="message-action-btn regen-btn">🔄 Regenerate</button>
            </div>
          ` : ''}
        </div>
        <div class="message-time">${fromVoice ? '🎙️ ' : ''}${now}</div>
      </div>
    `;

    // Regenerate handler
    const regenBtn = msgEl.querySelector('.regen-btn');
    if (regenBtn) {
      regenBtn.addEventListener('click', () => {
        const prevUser = this._getLastUserMessage();
        if (prevUser) this._bridge.sendMessage(prevUser);
      });
    }

    this._msgContainer.appendChild(msgEl);
    this._messages.push({ role, content });
    if (scroll) this._scrollToBottom();
  }

  _renderContent(text) {
    try {
      return marked.parse(text);
    } catch {
      return text.replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }
  }

  _showTypingIndicator() {
    this._removeTypingIndicator();
    const el = document.createElement('div');
    el.className = 'typing-indicator';
    el.id = 'typing-indicator';
    el.innerHTML = `
      <div class="message-avatar" style="background:linear-gradient(135deg,#00D9FF,#0097b2);color:#080B14;width:36px;height:36px;border-radius:50%;display:flex;align-items:center;justify-content:center;">🤖</div>
      <div class="typing-dots">
        <span class="typing-dot"></span>
        <span class="typing-dot"></span>
        <span class="typing-dot"></span>
      </div>
    `;
    this._msgContainer.appendChild(el);
    this._scrollToBottom();
  }

  _removeTypingIndicator() {
    document.getElementById('typing-indicator')?.remove();
  }

  _scrollToBottom() {
    this._msgContainer.scrollTop = this._msgContainer.scrollHeight;
    this._scrollBtn.classList.remove('visible');
  }

  _updateStatus(state) {
    const dot = this._statusDot;
    dot.className = `status-dot ${state === 'idle' ? 'online' : state}`;
  }

  _getLastUserMessage() {
    for (let i = this._messages.length - 1; i >= 0; i--) {
      if (this._messages[i].role === 'user') return this._messages[i].content;
    }
    return null;
  }
}
