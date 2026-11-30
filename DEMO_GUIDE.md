# VYOM – College Presentation & Demonstration Guide

> **Project Title**: VYOM – Intelligent AI Voice Assistant  
> **Tagline**: Intelligence Beyond Boundaries  
> **Prepared for**: Academic Project Evaluation, Viva Voce & Technical Demonstration  

---

## 1. Executive Summary for Evaluators

**VYOM** is an intelligent desktop AI voice assistant engineered using a hybrid architecture:
- **Core Engine**: Python 3.13 backend managing NLP routing, Google Gemini API integration, speech-to-text, text-to-speech, allowlisted desktop automation, and SQLite persistent storage.
- **Visual Frontend**: High-performance Three.js WebGL graphics rendered inside a PySide6 Qt `QWebEngineView`, communicating over a real-time `QWebChannel` IPC bridge.

Unlike typical script-based bots, VYOM features a state-reactive 3D digital orb that dynamically transitions across **Idle**, **Listening**, **Processing**, **Speaking**, and **Error** states with real-time audio amplitude responsiveness.

---

## 2. Recommended Presentation Flow (10-15 Minutes)

```
[Slide 1-2: Problem & Motivation] (2 mins)
  ↳ Shortcomings of existing desktop bots
  ↳ Why a hybrid Python + WebGL architecture was chosen

[Slide 3-4: System Architecture] (3 mins)
  ↳ Python backend + PySide6 WebEngine + QWebChannel IPC + Three.js
  ↳ Security considerations: allowlisting, AST safe math evaluation

[Slide 5-9: Live Software Demonstration] (6 mins)
  ↳ Scene 1: Startup & 3D Orb interaction
  ↳ Scene 2: Voice interaction & TTS response
  ↳ Scene 3: Google Gemini AI conversation & code generation
  ↳ Scene 4: Desktop automation (Notepad, Calculator, Web search)
  ↳ Scene 5: Productivity tools (Notes, Tasks with stats, Reminders)
  ↳ Scene 6: Offline resilience test

[Slide 10: Technical Verification & Testing] (2 mins)
  ↳ 88 passing unit tests (100% pass rate)

[Slide 11: Viva Q&A] (3 mins)
```

---

## 3. Step-by-Step Live Demo Script

### Preparation Before the Demo:
1. Ensure Python dependencies are installed: `pip install -r requirements.txt`
2. Ensure frontend is built: `cd frontend && npm run build`
3. Ensure `.env` is configured with a valid `GEMINI_API_KEY`.
4. Open your terminal in `VYOM_AI_Assistant` and launch the app:
   ```bash
   python main.py
   ```

---

### Phase 1: Launch & UI Showcase (1 Minute)
1. **Explain the interface**:
   - Point out the **Cyan and Violet futuristic theme**.
   - Show the **top navigation bar** with real-time online/offline indicator.
   - Point out the **collapsible sidebar** with 9 dedicated modules.
   - Show the **right information panel** with live time/date, AI status, quick shortcuts, and task statistics.
2. **Move the mouse over the 3D orb**:
   - Demonstrate how the camera smoothly tracks cursor parallax.
   - Explain that this is rendered with Three.js using custom GLSL noise shaders and 150 orbiting star particles, not a pre-rendered video.

---

### Phase 2: Voice Interaction & Push-to-Talk (2 Minutes)
1. **Click the Microphone button** or the **3D Orb**:
   - Watch the orb expand and sound waves begin pulsing in **Listening** mode.
   - Speak clearly into the microphone:
     > *"What time is it?"*
2. **Observe the response**:
   - The status dot changes to violet (**Thinking**).
   - Assistant answers with current time via `pyttsx3` voice.
   - The orb enters **Speaking** mode with audio-reactive displacement waves.

---

### Phase 3: AI Intelligence with Google Gemini (2 Minutes)
1. Navigate to **AI Assistant** in the sidebar.
2. Type or speak a technical question:
   > *"Explain the difference between TCP and UDP with a brief analogy."*
3. **Showcase the features**:
   - Real-time markdown rendering.
   - Structured response with bullet points and bold headers.
   - Click the **Copy** button on the message bubble to show user-friendly ergonomics.
4. Ask a follow-up coding question:
   > *"Write a Python function to check if a word is a palindrome."*
5. **Point out**:
   - Syntax-highlighted code block with language badge.
   - Dedicated "Copy Code" button inside the code container.
   - Multi-turn conversation context preserved seamlessly.

---

### Phase 4: Desktop Automation (2 Minutes)
1. From the input bar, test an application launch:
   > *"Open Notepad"*
   - Notepad launches instantly.
2. Test a web search:
   > *"Search YouTube for quantum computing"*
   - Default browser opens directly with the query results.
3. Test a safe math calculation:
   > *"Calculate sqrt(256) + 48 / 6"*
   - Assistant responds with `24`.
   - **Key examiner point**: Explain that this calculation runs through an AST parser, blocking all code execution attacks like `__import__('os').system()`.

---

### Phase 5: Productivity Modules & Database (2 Minutes)
1. Navigate to **Notes**:
   - Click **+ New Note** and create a note.
   - Use the live search bar to demonstrate instant filter queries via SQLite.
2. Navigate to **Tasks**:
   - Show the **Total**, **Pending**, and **Completed** metric boxes.
   - Add a task: *"Complete College Project Viva"*, priority **High**.
   - Click the checkmark to mark it completed and observe the stats update in real time.
3. Navigate to **Reminders**:
   - Schedule a reminder for 1 minute in the future.
   - Wait for the background Qt reminder thread to trigger the toast alert.

---

### Phase 6: Automated Test Verification (1 Minute)
Open a terminal in front of the evaluators and run:
```bash
python -m pytest tests/ -v
```
- **Show 88 passed tests** in under 10 seconds.
- Highlight test coverage across Database, Bridge IPC, AST Calculator, Command Routing, and AI Mock handling.

---

## 4. Key Viva Voce Q&A Cheat Sheet

| Question | Strong Answer |
|---|---|
| **Why not build a pure web app or pure Qt app?** | A pure Qt app makes futuristic 3D graphics, particles, and shaders difficult to maintain across platforms. A pure web app lacks direct OS-level hardware access for microphone capture, system automation, and native desktop window management. The hybrid model (PySide6 + QWebEngineView + QWebChannel) gives the best of both worlds. |
| **How does Python communicate with Three.js?** | Through Qt's `QWebChannel`. Python registers a `VYOMBridge` instance that exposes `@Slot` methods and Qt `Signal`s. JavaScript calls bridge methods asynchronously and listens to signals via event handlers, providing typed, secure IPC without exposing arbitrary `eval()` or shell access. |
| **What happens if the internet goes down?** | VYOM enters offline mode. Local commands (Notepad, Calculator, Notes, Tasks, Reminders, Time, Date, AST Math, and offline TTS) continue functioning normally via local SQLite. The UI displays an "Offline" badge and gracefully alerts the user if an online AI query is attempted. |
| **Why is the calculator evaluated using AST instead of `eval()`?** | `eval()` in Python allows arbitrary code execution (e.g., deleting files, spawning shells). VYOM's `CalculatorModule` parses the input into an Abstract Syntax Tree using Python's `ast` module, allowing only mathematical operators (`+`, `-`, `*`, `/`, `^`, `%`) and approved math functions (`sqrt`, `abs`, `sin`, `cos`). |
| **How is the 3D orb made reactive to speech?** | Audio amplitude is measured via `sounddevice` / `pyttsx3` amplitude events. The amplitude value (0.0 to 1.0) is passed into the Three.js GLSL vertex and fragment shader uniforms (`uAmplitude`, `uState`, `uTime`), displacing vertices and modulating brightness in sync with audio frequency. |

---

## 5. System Requirements Checklist for Examiners

- [x] Operating System: Windows 10/11 (macOS and Linux compatible with minor path adjustments)
- [x] Python: 3.11, 3.12, or 3.13 (verified on Python 3.13.4)
- [x] Web Engine: PySide6 WebEngine with WebGL 2.0 acceleration
- [x] Memory: ~250MB RAM during 3D active state
- [x] Offline storage: Zero cloud database requirement (100% local SQLite storage)
