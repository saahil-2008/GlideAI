# GlideAI

A local, voice-driven Windows desktop agent powered by **LangGraph**, **Ollama (`qwen3-vl:4b`)**, **Faster-Whisper**, **PyAutoGUI**, and a **PySide6** animated cursor overlay.

Hold a hotkey, speak a goal, and GlideAI captures your screen, reasons over what is visible with a local vision-language model, and executes desktop actions step by step.

---

## Architecture & Workflow

![GlideAI Workflow](./workflow.png)

### Target Architecture (from `workflow.png`)

```mermaid
flowchart TD
    S((START)) --> V["Voice Agent: Listen to User"]
    V --> C["Capture Screen"]
    C --> D["LLM: Decide Next Action"]
    D --> F{"Ready to finalize?"}
    F -->|No| A["Animate Cursor and Execute"]
    A --> H["Save Action and Result to History"]
    H --> C
    F -->|Yes| R["LLM: Review Goal and Entire History"]
    R -->|Needs correction| D
    R -->|Verified| CF["Confirmation if Required"]
    CF --> T["Complete Task and Report Result"]
    T --> E((END))
```

### Current LangGraph Pipeline (`main.py`)

```mermaid
flowchart LR
    S((START)) --> L[listen_to_user]
    L -->|goal present| C[capture_screen]
    L -->|empty / cancelled| E((END))
    C --> D[decide_action]
    D -->|click / type / press / open_app| X[execute_action]
    D -->|done / ask| E
    X --> C
```

1. **`listen_to_user`** (`voice_agent.py`): Push-to-talk audio capture (`F8` to record, `Esc` to cancel) transcribed locally with `faster-whisper`.
2. **`capture_screen`** (`main.py`): Grabs the current screen via `PIL.ImageGrab` and saves `screen.png`.
3. **`decide_action`** (`main.py`): Sends your goal and screenshot to `qwen3-vl:4b` via Ollama (JSON mode) to select the next action:
   - `click` (`x`, `y` normalized `0–1000`, scaled to screen resolution)
   - `type` (`text`)
   - `press` (`key`)
   - `open_app` (`calculator`, `notepad`, `file explorer`)
   - `done` / `ask` (`message`) — ends the graph loop
4. **`execute_action`** (`main.py`): Runs the chosen GUI or app-launch action and loops back to re-capture the screen.

---

## Project Structure

| File | Purpose |
| :--- | :--- |
| `main.py` | LangGraph state (`GlideState`), vision decision loop, and desktop action execution (`graph`) |
| `voice_agent.py` | Push-to-talk microphone capture (`sounddevice`, `pynput`) and Whisper transcription (`faster-whisper`) |
| `cursor_overlay.py` | Transparent, click-through PySide6 cursor overlay (`GlideCursor`) with a glowing cyan trail animation |
| `requirements.txt` | Python dependencies for running with `uv` |
| `workflow.png` | High-level target architecture diagram |

---

## Prerequisites

- **Windows** (app launchers target `calc.exe`, `notepad.exe`, and `explorer.exe`)
- **[uv](https://docs.astral.sh/uv/)** (Python package & environment manager)
- **[Ollama](https://ollama.com/)** running locally with the vision model pulled:
  ```powershell
  ollama pull qwen3-vl:4b
  ```
- **NVIDIA GPU with CUDA** for `faster-whisper` (`device="cuda"`, `compute_type="int8_float16"` in `voice_agent.py`).
  > **CPU fallback:** If you don't have CUDA configured, update `WhisperModel` in `voice_agent.py` to `device="cpu"` and `compute_type="int8"`.
- A working microphone for voice input.

---

## Setup with `uv`

Create/use a virtual environment and install dependencies from `requirements.txt`:

```powershell
uv venv
uv pip install -r requirements.txt
```

---

## Usage

### 1. Preview the Cursor Overlay
Run the standalone PySide6 overlay demo (`GlideCursor` glides across the screen for 6 seconds):

```powershell
uv run python cursor_overlay.py
```

### 2. Run the Agent Graph
`main.py` compiles and exposes `graph`. Invoke it with `uv`:

```powershell
uv run python -c "from main import graph; print(graph.invoke({}))"
```

When prompted in the terminal:
- **Hold `F8`** and speak your instruction (e.g., *"Open Calculator"*).
- **Release `F8`** to transcribe and start the vision-action loop.
- **Press `Esc`** to cancel voice input.
