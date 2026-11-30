# VYOM – Intelligent AI Voice Assistant

> **"Intelligence Beyond Boundaries."**

![VYOM App Icon](assets/branding/icon.png)

[![Python Version](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-00D9FF?logo=python)](https://python.org)
[![PySide6](https://img.shields.io/badge/GUI-PySide6%20%2F%20Qt6-8B5CF6?logo=qt)](https://doc.qt.io/qtforpython-6/)
[![Three.js](https://img.shields.io/badge/3D-Three.js-00D9FF?logo=three.js)](https://threejs.org)
[![AI](https://img.shields.io/badge/AI-Gemini%20%7C%20Groq%20%7C%20OpenRouter%20%7C%20Ollama-4285F4)](https://ai.google.dev)
[![License](https://img.shields.io/badge/License-MIT-gray)](#license)

---

## 1. Project Introduction

**VYOM** is a next-generation desktop AI voice assistant engineered for tech enthusiasts, students, creators, and professionals. Unlike conventional chatbots or basic command runners, VYOM pairs an asynchronous Python AI backend with an immersive, youth-oriented Three.js 3D graphical experience rendered natively inside a PySide6 Qt desktop application.

VYOM features voice recognition, natural language processing, intelligent speech synthesis, allowlisted desktop automation, persistent SQLite storage, and a real-time reactive 3D glowing orb that responds dynamically to audio amplitude and assistant states.

---

## 2. Problem Statement

Most desktop assistants and academic voice bot implementations suffer from:
1. **Generic, outdated desktop user interfaces** built using default OS widgets or basic web wrappers.
2. **Shallow AI capabilities** that rely strictly on hard-coded rules and fail to maintain context or answer arbitrary questions.
3. **Rigid network dependencies** that crash completely when the internet is unavailable.
4. **Unsafe command execution** that risks running arbitrary terminal commands.
5. **Decoupled audio visualizers** that display pre-rendered loops rather than genuine state-reactive graphics.

**VYOM addresses all of these challenges** by delivering a hybrid architecture that keeps Python as the core engine while using web standards and WebGL for rendering, backed by fallback modes for offline resilience and an allowlisted command execution pipeline.

---

## 3. Project Objectives

- Provide a **consumer-ready desktop AI assistant** with a distinctive voice activation workflow ("*Namaste Vyom*").
- Deliver an **interactive 3D digital orb** powered by Three.js with distinct visual states: *Idle*, *Listening*, *Processing*, *Speaking*, and *Error*.
- Provide **robust offline fallback** functionality for notes, tasks, reminders, calculators, app launching, and system queries when the internet is disconnected.
- Integrate **Google Gemini API** for deep conversational context, code generation, summarization, and knowledge queries.
- Ensure **safe and allowlisted desktop automation** with confirmation dialogs for destructive actions.
- Achieve **100% test coverage** across core database, command routing, AST calculator, productivity modules, and bridge channels.

---

## 4. Key Features

| Category | Feature | Description |
|---|---|---|
| 🎙️ **Voice** | Push-to-Talk & Wake-Word | One-click instant voice capture + background keyword spotter for *"Namaste Vyom"* and *"Hey Vyom"*. |
| 🌐 **3D Visualizer** | Interactive Three.js Orb | Custom shader-driven sphere with 4 orbital rings, 150 particles, energy waves, and mouse tracking. |
| 🤖 **AI Engine** | Google Gemini Integration | Multi-turn conversational memory, code formatting, streaming, and markdown rendering. |
| 💻 **Automation** | Allowlisted System Control | Open Notepad, Calculator, Browser, Paint, Camera; launch Google/YouTube/Wikipedia search safely. |
| 📝 **Notes** | Persistent Note Manager | Voice/text creation, category tagging, search, and full CRUD stored in SQLite. |
| ✅ **Tasks** | Task Manager with Stats | Priority tagging (High/Medium/Low), due dates, completion toggle, and live statistics. |
| ⏰ **Reminders** | Background Alert Service | Scheduled reminders with 30-second interval polling and desktop toast notifications. |
| 🧮 **Calculator** | Safe AST Math Evaluator | Evaluates arithmetic, powers, modulo, `sqrt`, `sin`, `cos`, and constants (`pi`, `e`) safely without `eval`. |
| 🌤️ **Weather** | OpenWeatherMap Integration | Real-time weather reporting with temperature, humidity, and condition summaries. |
| 🌓 **Theme** | Futuristic Design System | Cyan (`#00D9FF`) and Violet (`#8B5CF6`) dark theme with light mode option and reduced-motion support. |

---

## 5. Technology Stack

### Backend (Python 3.11+)
- **Desktop Shell**: `PySide6` (Qt 6.7+) + `QWebEngineView` + `QSystemTrayIcon` + native bottom-left `FloatingAssistantWidget`
- **Bridge**: `QWebChannel` for bi-directional Python ↔ JavaScript IPC (zero secrets exposed to JS)
- **AI Providers**: `ProviderManager` supporting `google-genai` (Google Gemini), Groq, OpenRouter, and local Ollama (`qwen2.5:1.5b`) with streaming, backoff, and privacy guards
- **Security**: Windows DPAPI (`CryptProtectData`) encryption at rest for API keys, masked credentials, allowlisted automation, and explicit confirmation before destructive actions
- **Voice Input & Wake Word**: `Vosk` offline grammar keyword spotting (*"Namaste Vyom"* / *"Hey Vyom"*), `sounddevice` + `SpeechRecognition`, global hotkey `Ctrl+Shift+V`, and Push-to-Talk fallback
- **Voice Output**: `pyttsx3` offline Windows SAPI5 text-to-speech with word-event audio sync
- **Storage**: `sqlite3` with WAL mode and foreign key constraints (stored in `%LOCALAPPDATA%\VYOM` when packaged)
- **Packaging**: Reproducible `PyInstaller` Windows build (`vyom.spec`, `build_release.py`, `installer/vyom_installer.iss`)

### Frontend (Bundled WebGL + Vector Icons)
- **3D Graphics**: `Three.js` (WebGL 2.0 / 1.0) with configurable quality (`low`/`medium`/`high`) and auto-pause when hidden
- **Icons**: `Lucide` vector SVG icons (zero emoji UI icons)
- **Build Tool**: `Vite 5` (local bundled distribution in `frontend/dist/`)
- **Markdown & Highlighting**: `marked` + `highlight.js` (GitHub Dark theme)

---

## 6. Software Architecture

```
VYOM_AI_Assistant/
├── main.py                     # Primary Python entry point
├── requirements.txt            # Python dependencies
├── package.json                # Project script manager
├── .env.example                # Configuration template
│
├── backend/                    # Core Python Application
│   ├── app.py                  # PySide6 MainWindow & QWebEngineView host
│   ├── bridge.py               # QWebChannel bridge object with @Slot methods
│   ├── event_manager.py        # Qt signal-slot internal event bus
│   │
│   ├── core/
│   │   ├── assistant.py        # State orchestrator & coordinator
│   │   ├── command_processor.py# Regex allowlist command classifier
│   │   └── conversation_manager.py # Chat history & context window manager
│   │
│   ├── voice/
│   │   ├── microphone.py       # Audio capture & amplitude measurement
│   │   ├── speech_recognition.py # Google STT with offline Sphinx fallback
│   │   ├── text_to_speech.py   # Threaded pyttsx3 queue worker
│   │   └── wake_word.py        # Modular wake-word provider (PTT + keyword)
│   │
│   ├── ai/
│   │   ├── gemini_service.py   # Dual-SDK Google Gemini client
│   │   └── prompts.py          # VYOM system persona & safety guidelines
│   │
│   ├── automation/
│   │   ├── app_launcher.py     # Safe executable launcher
│   │   ├── browser_control.py  # Domain-validated URL navigation
│   │   └── system_control.py   # Screenshots, time, lock screen
│   │
│   ├── database/
│   │   ├── db_manager.py       # Thread-safe SQLite manager
│   │   └── models.py           # Dataclass entity schemas
│   │
│   └── modules/
│       ├── notes.py            # Notes business logic
│       ├── tasks.py            # Tasks manager & stats
│       ├── reminders.py        # Background reminder polling service
│       ├── calculator.py       # Safe AST expression evaluator
│       └── weather.py          # OpenWeatherMap client
│
├── frontend/                   # Futuristic WebGL & CSS Frontend
│   ├── index.html              # HTML shell
│   ├── vite.config.js          # Vite configuration
│   ├── public/                 # Static assets & bundled qwebchannel.js
│   ├── dist/                   # Production build output
│   └── src/
│       ├── main.js             # Client router & app initialization
│       ├── scenes/
│       │   └── VyomScene.js    # Three.js 3D assistant orb & particle system
│       ├── components/
│       │   ├── ChatInterface.js# Markdown chat & code highlighting
│       │   ├── Waveform.js     # Canvas-based reactive audio visualizer
│       │   └── Notification.js # Toast notifications system
│       ├── services/
│       │   ├── bridge.js       # JS QWebChannel transport & mock fallback
│       │   └── state.js        # Reactive state store
│       └── styles/
│           ├── main.css        # Design tokens & base styles
│           ├── dashboard.css   # Grid layouts, cards & typography
│           └── animations.css  # CSS keyframes & glow effects
│
├── assets/                     # Icons, branding & media assets
├── data/                       # Local SQLite database (`vyom.db`)
└── tests/                      # Automated test suite (88 unit tests)
    ├── test_database.py
    ├── test_commands.py
    ├── test_calculator.py
    ├── test_tasks.py
    ├── test_ai_service.py
    └── test_bridge.py
```

---

## 7. The 3D Assistant Experience

The centerpiece of VYOM is an interactive, shader-based 3D digital orb built with Three.js:

- **Central Sphere**: Uses a custom GLSL vertex and fragment shader implementing Perlin-like 3D noise for organic surface breathing and displacement.
- **Orbital Rings**: Four independent torus rings with varying inclination angles, rotation velocities, and additive blending.
- **Particle System**: 150 orbiting star particles with dynamic radial bounds that converge inward when the assistant enters *Listening* mode.
- **Energy Wave Emitters**: Concentric circular wave meshes that pulse outward in response to audio amplitude when *Speaking*.
- **Holographic Grid**: Subtle icosahedron wireframe shell providing a high-tech sci-fi appearance.
- **Dynamic Lighting**: Point lights shifting between Cyan (`#00D9FF`) and Violet (`#8B5CF6`) with a Red (`#EF4444`) warning beacon on error.
- **Interactive Tracking**: Smooth camera parallax following the user's cursor position.

```
+-----------------------------------------------------------+
|                      VYOM SCENE                           |
|                                                           |
|       . - ~ ~ - .         Ring 1: Tilt 15° (Cyan)         |
|   . '             ' .     Ring 2: Tilt -40° (Violet)      |
|  (   ( ( ORB ) )   )    Ring 3: Tilt 60° (Cyan)         |
|   . '             ' .     Ring 4: Tilt -20° (Purple)      |
|       ' - ~ ~ - '         Particles: 150 additive nodes   |
|                                                           |
|  [Idle] -> [Listening] -> [Processing] -> [Speaking]      |
+-----------------------------------------------------------+
```

---

## 8. Voice Processing Pipeline

```mermaid
flowchart LR
    A["Voice Input<br>(Mic / PTT)"] --> B["SpeechRecognition<br>(Google / Sphinx)"]
    B --> C["Transcribed Text"]
    C --> D{"Command<br>Processor"}
    D -- Local Match --> E["Allowlisted Automation<br>(Notes, Tasks, Apps)"]
    D -- AI Query --> F["Google Gemini API<br>(Context Window)"]
    E --> G["Response Text"]
    F --> G
    G --> H["TTS Engine<br>(pyttsx3)"]
    G --> I["Chat Interface<br>(Markdown)"]
    H --> J["Audio Output +<br>3D Orb Amplitude Sync"]
```

---

## 9. Installation & Setup

### Prerequisites
- **Python**: 3.11, 3.12, or 3.13 (64-bit recommended)
- **Node.js**: v18.0.0 or higher (for building the frontend)
- **Microphone & Speakers**: For voice interaction

### Step-by-Step Installation

1. **Clone or Navigate to the Repository**:
   ```bash
   cd VYOM_AI_Assistant
   ```

2. **Install Python Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Install Frontend Dependencies & Build Assets**:
   ```bash
   cd frontend
   npm install
   npm run build
   cd ..
   ```

4. **Configure Environment Variables (or configure inside Settings → AI Providers)**:
   Copy `.env.example` to `.env`:
   ```bash
   copy .env.example .env
   ```
   Open `.env` and supply any provider keys you use (all optional; keys saved via the Settings UI are encrypted with Windows DPAPI):
   ```ini
   GEMINI_API_KEY=
   GROQ_API_KEY=
   OPENROUTER_API_KEY=
   OLLAMA_BASE_URL=http://localhost:11434
   ```

---

## 10. How to Run & Package

### Run Desktop Application:
```bash
python main.py
```

### Run in Background Tray Mode:
```bash
python main.py --background
```

### Build Windows Standalone Release (`dist/VYOM/VYOM.exe`):
```bash
python build_release.py
```

### Run Automated Tests:
```bash
python -m pytest tests/ -v
```

---

## 11. Example Voice & Text Commands

### Local Applications
- *"Open Notepad"*
- *"Launch Calculator"*
- *"Open Browser"*
- *"Open File Explorer"*
- *"Open Paint"*

### Web Searches & Sites
- *"Open YouTube"*
- *"Open Google"*
- *"Open Wikipedia"*
- *"Search Google for quantum computing breakthroughs"*
- *"Search YouTube for lofi study beats"*

### Productivity
- *"Create a note saying remember to prepare the presentation slides"*
- *"Show my notes"*
- *"Add a task to submit the AI project by Friday"*
- *"Show my tasks"*
- *"Remind me to take a break"*

### Math & System
- *"Calculate sqrt(144) + 25 * 4"*
- *"What is 2 raised to the power of 16?"*
- *"What's the current time?"*
- *"What is today's date?"*
- *"Take a screenshot"*
- *"Lock my computer"*

### General Intelligence (Powered by Gemini)
- *"Explain how Three.js shaders work in simple terms."*
- *"Write a Python script to parse JSON and sort by timestamp."*
- *"Give me 5 creative ideas for a student science exhibition."*

---

## 12. Automated Testing

VYOM includes an 88-test automated suite covering all backend functionality:

```bash
python -m pytest tests/ -v
```

### Test Suite Breakdown
- `tests/test_database.py`: Verifies SQLite schema creation, CRUD operations for conversations, messages, notes, tasks, reminders, and settings.
- `tests/test_calculator.py`: Verifies safe math evaluation across arithmetic, power operations, parentheses, math functions, zero-division, and malicious code rejection (`__import__` blocking).
- `tests/test_commands.py`: Verifies regular expression command routing, query extraction, system queries, and fallthrough to AI.
- `tests/test_tasks.py`: Verifies notes search, auto-truncating titles, task completion states, and task statistics.
- `tests/test_ai_service.py`: Verifies SDK configuration, missing API key error handling, and VYOM system persona consistency.
- `tests/test_bridge.py`: Verifies Qt WebChannel signals and slots for message passing and data loading.

**Result**: `88 passed in 8.77s (100% success rate)`

---

## 13. Security & Safety

- **Zero Arbitrary Execution**: VYOM strictly classifies commands using an allowlisted registry. User input is never passed directly to `eval()`, `exec()`, or an open shell terminal.
- **Safe Calculator**: Evaluates expressions by traversing the Abstract Syntax Tree (AST), rejecting non-mathematical nodes, imports, and system calls.
- **Domain Validation**: Web links opened via browser automation are validated against an approved domain whitelist to prevent malicious redirects.
- **Protected Credentials**: API keys are read from environment variables and user settings stored in local SQLite. Keys are never logged to the console or displayed in plain text in UI messages.

---

## 14. Limitations & Future Enhancements

### Current Limitations
- **Custom Wake-Word Acoustic Model**: Custom wake phrases such as *"Namaste Vyom"* rely on online keyword spotting via Google Speech Recognition and instant Push-to-Talk. Offline custom wake-word detection requires a pre-trained openWakeWord or Picovoice model.
- **Windows-Optimized System Automation**: Volume control and screen locking use Windows system binaries (`rundll32.exe`, `powershell`).

### Planned Enhancements
- Pre-trained ONNX openWakeWord acoustic model for zero-network wake-word activation.
- Local LLM inference integration (Ollama / Llama.cpp) for complete offline conversational intelligence.
- Multi-language voice recognition support for Hindi and Kannada.
- Native mobile companion application connecting over local WebSocket.

---

## 15. License

This project is licensed under the MIT License — feel free to use, modify, and build upon it for academic and professional projects.
