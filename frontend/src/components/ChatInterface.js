/**
 * VYOM – Chat Interface component (streaming markdown, code copy, search, Lucide icons)
 */
import { marked } from 'marked';
import hljs from 'highlight.js';
import { icon } from '@/utils/icons.js';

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
    this._bridge = bridge;
    this._notif = notifications;
    this._messages = [];
    this._streamingBuffer = '';
    this._streamMsgEl = null;
    this._searchOpen = false;
    this._attachments = [];
    this._render();
    this._bindEvents();
    this._setupBridgeListeners();
    this._loadMessages();
  }

  _render() {
    this._container.innerHTML = `
      <div class="chat-container">
        <div class="chat-header">
          <div class="flex items-center gap-2">
            <div class="status-dot online" id="chat-status-dot"></div>
            <span style="font-weight:600;font-size:0.95rem;">VYOM Chat</span>
            <span id="chat-provider-badge" class="badge badge-cyan" style="margin-left:6px;">Provider Ready</span>
            <span id="chat-agent-progress" class="badge badge-violet" style="display:none;margin-left:4px;"></span>
          </div>
          <div class="flex items-center gap-2">
            <button class="btn btn-ghost btn-sm" id="chat-stop-gen-btn" style="display:none;color:var(--warning);">${icon('stop', 14)} Stop</button>
            <button class="btn btn-ghost btn-sm" id="chat-search-btn" title="Search messages">${icon('search', 14)} Search</button>
            <button class="btn btn-ghost btn-sm" id="chat-clear-btn" title="Clear conversation">${icon('trash', 14)} Clear</button>
            <button class="btn btn-ghost btn-sm" id="chat-new-btn" title="New conversation">${icon('plus', 14)} New</button>
          </div>
        </div>

        <div id="chat-search-bar" class="chat-search-bar" style="display:none;">
          <input type="text" id="chat-search-input" placeholder="Filter messages in this conversation..." />
          <button class="btn btn-ghost btn-sm" id="chat-search-close">${icon('x', 14)}</button>
        </div>

        <div class="chat-messages" id="chat-messages"></div>
        <div class="scroll-to-bottom" id="scroll-btn" aria-label="Scroll to bottom">${icon('arrowDown', 16)}</div>

        <div class="chat-input-area">
          <div class="quick-commands" id="quick-cmds">
            <div class="quick-cmd" data-cmd="What can you do?">Capabilities</div>
            <div class="quick-cmd" data-cmd="Open Notepad">Open Notepad</div>
            <div class="quick-cmd" data-cmd="What is the time?">Current Time</div>
            <div class="quick-cmd" data-cmd="Calculate sqrt(144) + 25 * 4">Quick Math</div>
            <div class="quick-cmd" data-cmd="What do you remember about me?">My Memory</div>
            <div class="quick-cmd" data-cmd="Check system status">System Info</div>
          </div>
          <div id="chat-attachment-strip" class="attachment-strip" style="display:none;"></div>
          <div class="chat-input-row">
            <button class="btn btn-icon" id="chat-attach-btn" title="Attach image (PNG/JPG/WEBP) or document (PDF/DOCX/TXT)" style="color:var(--text-secondary)">${icon('paperclip', 17)}</button>
            <textarea
              class="chat-textarea"
              id="chat-input"
              placeholder="Message VYOM, give an action, or attach an image/document..."
              rows="1"
            ></textarea>
            <button class="btn btn-icon" id="chat-mic-btn" title="Voice input" style="color:var(--accent-cyan)">${icon('mic', 18)}</button>
            <button class="send-btn" id="chat-send-btn" title="Send">${icon('send', 16)}</button>
          </div>
        </div>
      </div>
    `;

    this._msgContainer = this._container.querySelector('#chat-messages');
    this._input = this._container.querySelector('#chat-input');
    this._scrollBtn = this._container.querySelector('#scroll-btn');
    this._statusDot = this._container.querySelector('#chat-status-dot');
    this._stopGenBtn = this._container.querySelector('#chat-stop-gen-btn');
    this._searchBar = this._container.querySelector('#chat-search-bar');
    this._searchInput = this._container.querySelector('#chat-search-input');
    this._providerBadge = this._container.querySelector('#chat-provider-badge');
    this._agentProgress = this._container.querySelector('#chat-agent-progress');
    this._attachStrip = this._container.querySelector('#chat-attachment-strip');
  }

  _bindEvents() {
    this._container.querySelector('#chat-send-btn').addEventListener('click', () => this._send());
    this._input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); this._send(); }
    });

    this._input.addEventListener('input', () => {
      this._input.style.height = 'auto';
      this._input.style.height = Math.min(this._input.scrollHeight, 160) + 'px';
    });

    this._container.querySelectorAll('.quick-cmd').forEach(el => {
      el.addEventListener('click', () => {
        this._input.value = el.dataset.cmd;
        this._send();
      });
    });

    this._container.querySelector('#chat-mic-btn').addEventListener('click', () => {
      this._bridge.activateMic();
    });

    this._container.querySelector('#chat-attach-btn')?.addEventListener('click', () => {
      this._bridge.pickAttachment();
    });

    this._stopGenBtn.addEventListener('click', () => {
      this._bridge.stopGeneration();
      this._bridge.stopSpeaking();
    });

    this._container.querySelector('#chat-search-btn').addEventListener('click', () => {
      this._searchOpen = !this._searchOpen;
      this._searchBar.style.display = this._searchOpen ? 'flex' : 'none';
      if (this._searchOpen) this._searchInput.focus();
      else {
        this._searchInput.value = '';
        this._filterMessages('');
      }
    });
    this._container.querySelector('#chat-search-close').addEventListener('click', () => {
      this._searchOpen = false;
      this._searchBar.style.display = 'none';
      this._searchInput.value = '';
      this._filterMessages('');
    });
    this._searchInput.addEventListener('input', () => this._filterMessages(this._searchInput.value));

    this._container.querySelector('#chat-clear-btn').addEventListener('click', () => {
      if (confirm('Clear this conversation?')) {
        this._bridge.clearConversation();
        this._msgContainer.innerHTML = '';
        this._messages = [];
      }
    });

    this._container.querySelector('#chat-new-btn').addEventListener('click', () => {
      this._bridge.newConversation();
      this._msgContainer.innerHTML = '';
      this._messages = [];
      this._notif.show('New Conversation', 'Started a fresh conversation.', 'info');
    });

    this._scrollBtn.addEventListener('click', () => this._scrollToBottom());
    this._msgContainer.addEventListener('scroll', () => {
      const { scrollTop, scrollHeight, clientHeight } = this._msgContainer;
      const atBottom = scrollHeight - scrollTop - clientHeight < 60;
      this._scrollBtn.classList.toggle('visible', !atBottom);
    });
  }

  _setupBridgeListeners() {
    this._bridge.on('assistantResponseChunk', (chunk) => {
      this._removeTypingIndicator();
      this._streamingBuffer += chunk;
      if (!this._streamMsgEl) {
        this._streamMsgEl = this._addMessage('assistant', this._streamingBuffer, false, true, true);
      } else {
        const contentEl = this._streamMsgEl.querySelector('.message-content');
        if (contentEl) contentEl.innerHTML = this._renderContent(this._streamingBuffer);
        this._scrollToBottom();
      }
    });

    this._bridge.on('assistantResponse', (text) => {
      this._removeTypingIndicator();
      if (this._agentProgress) this._agentProgress.style.display = 'none';
      if (this._streamMsgEl) {
        const contentEl = this._streamMsgEl.querySelector('.message-content');
        if (contentEl) contentEl.innerHTML = this._renderContent(text);
        if (this._messages.length) {
          this._messages[this._messages.length - 1].content = text;
        }
        this._streamMsgEl = null;
        this._streamingBuffer = '';
        this._scrollToBottom();
      } else {
        this._addMessage('assistant', text);
      }
    });

    this._bridge.on('agentProgress', (jsonStr) => {
      try {
        const { status } = JSON.parse(jsonStr);
        if (this._agentProgress && status) {
          this._agentProgress.textContent = status;
          this._agentProgress.style.display = 'inline-flex';
        }
      } catch {}
    });

    this._bridge.on('attachmentInspected', (jsonStr) => {
      try {
        const att = JSON.parse(jsonStr);
        if (!att.ok) return;
        if (this._attachments.length >= 4) {
          this._notif?.show('Attachment Limit', 'Maximum 4 files per message.', 'warning');
          return;
        }
        if (!this._attachments.some(a => a.path === att.path)) {
          this._attachments.push(att);
        }
        this._renderAttachments();
      } catch {}
    });

    this._bridge.on('assistantStateChanged', (state) => {
      this._updateStatus(state);
      this._stopGenBtn.style.display = (state === 'processing' || state === 'speaking') ? 'inline-flex' : 'none';
      if (state === 'idle' || state === 'error') {
        if (this._agentProgress) this._agentProgress.style.display = 'none';
      }
      if (state === 'processing' && !this._streamMsgEl) {
        this._showTypingIndicator();
      } else {
        this._removeTypingIndicator();
      }
    });

    this._bridge.on('providerChanged', (label) => {
      if (this._providerBadge && label) this._providerBadge.textContent = label;
    });

    this._bridge.on('speechRecognized', (text) => {
      this._addMessage('user', text, true);
    });

    this._bridge.on('messagesLoaded', (json) => {
      const msgs = JSON.parse(json);
      this._msgContainer.innerHTML = '';
      this._messages = [];
      this._streamMsgEl = null;
      this._streamingBuffer = '';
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

  _filterMessages(query) {
    const q = (query || '').trim().toLowerCase();
    this._msgContainer.querySelectorAll('.message').forEach(el => {
      if (!q) {
        el.style.display = '';
        return;
      }
      const txt = (el.textContent || '').toLowerCase();
      el.style.display = txt.includes(q) ? '' : 'none';
    });
  }

  _renderAttachments() {
    if (!this._attachStrip) return;
    if (!this._attachments.length) {
      this._attachStrip.style.display = 'none';
      this._attachStrip.innerHTML = '';
      return;
    }
    this._attachStrip.style.display = 'flex';
    this._attachStrip.innerHTML = this._attachments.map((att, idx) => {
      const thumb = att.preview_data_url
        ? `<img src="${att.preview_data_url}" alt="${att.name}" style="width:28px;height:28px;object-fit:cover;border-radius:4px;" />`
        : `<span style="color:var(--accent-cyan);display:inline-flex;">${icon('file', 16)}</span>`;
      const target = att.transfer_target || {};
      const routeHint = target.configured
        ? (target.is_local ? `Local: ${target.provider}` : `Cloud upload: ${target.provider}`)
        : 'No AI provider';
      return `
        <div class="attachment-chip" title="${att.summary || ''}">
          ${thumb}
          <div class="attachment-chip-meta">
            <span class="attachment-chip-name">${String(att.name || '').replace(/</g, '&lt;')}</span>
            <span class="attachment-chip-sub">${String(att.summary || '').replace(/</g, '&lt;')} • ${routeHint}</span>
          </div>
          <button type="button" class="attachment-chip-remove" data-att-idx="${idx}" aria-label="Remove attachment">${icon('x', 13)}</button>
        </div>
      `;
    }).join('');
    this._attachStrip.querySelectorAll('.attachment-chip-remove').forEach(btn => {
      btn.addEventListener('click', () => {
        const i = Number(btn.dataset.attIdx);
        this._attachments.splice(i, 1);
        this._renderAttachments();
      });
    });
  }

  _send() {
    const text = this._input.value.trim();
    const hasAtts = this._attachments.length > 0;
    if (!text && !hasAtts) return;
    this._input.value = '';
    this._input.style.height = 'auto';
    this._streamingBuffer = '';
    this._streamMsgEl = null;

    if (hasAtts) {
      const batch = [...this._attachments];
      this._attachments = [];
      this._renderAttachments();
      const names = batch.map(a => a.name).join(', ');
      const display = text ? `${text}\n\n[Attached: ${names}]` : `[Attached: ${names}]`;
      this._addMessage('user', display);
      this._bridge.sendMultimodalMessage(text, batch, false);
      return;
    }

    this._addMessage('user', text);
    this._bridge.sendMessage(text);
  }

  _addMessage(role, content, fromVoice = false, scroll = true, isStreaming = false) {
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const avatar = role === 'user' ? icon('activity', 16) : icon('bot', 16);

    const msgEl = document.createElement('div');
    msgEl.className = `message ${role}`;
    msgEl.innerHTML = `
      <div class="message-avatar">${avatar}</div>
      <div>
        <div class="message-bubble">
          <div class="message-content">${this._renderContent(content)}</div>
          ${role === 'assistant' ? `
            <div class="message-actions">
              <button class="message-action-btn copy-btn">${icon('copy', 13)} Copy</button>
              <button class="message-action-btn regen-btn">${icon('refresh', 13)} Regenerate</button>
            </div>
          ` : ''}
        </div>
        <div class="message-time">${fromVoice ? `${icon('mic', 11)} ` : ''}${now}</div>
      </div>
    `;

    const copyBtn = msgEl.querySelector('.copy-btn');
    if (copyBtn) {
      copyBtn.addEventListener('click', () => {
        const txt = msgEl.querySelector('.message-content')?.innerText || '';
        navigator.clipboard?.writeText(txt);
        this._notif.show('Copied', 'Response copied to clipboard.', 'success', 2000);
      });
    }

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
    return msgEl;
  }

  _renderContent(text) {
    try {
      return marked.parse(text || '');
    } catch {
      return String(text || '').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }
  }

  _showTypingIndicator() {
    this._removeTypingIndicator();
    const el = document.createElement('div');
    el.className = 'typing-indicator';
    el.id = 'typing-indicator';
    el.innerHTML = `
      <div class="message-avatar" style="background:linear-gradient(135deg,#00D9FF,#0097b2);color:#080B14;width:36px;height:36px;border-radius:50%;display:flex;align-items:center;justify-content:center;">${icon('bot', 16)}</div>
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
    this._statusDot.className = `status-dot ${state === 'idle' ? 'online' : state}`;
  }

  _getLastUserMessage() {
    for (let i = this._messages.length - 1; i >= 0; i--) {
      if (this._messages[i].role === 'user') return this._messages[i].content;
    }
    return null;
  }
}
