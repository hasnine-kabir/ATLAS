# ATLAS — JARVIS-style Voice Assistant for Windows 11

ATLAS is a local-first voice assistant for Windows 11 under active development.
Currently implemented: configured app launching, local speech input/output,
push-to-talk, a transcript-based hands-free wake detector, volume and brightness,
speaker mute/unmute, workstation locking, and confirmation-gated PC sleep with
a persistent audit log. Window management, media, reminders, files,
and Gemini fallback are planned in the [implementation plan](plans/atlas.md).

See [current progress](docs/progress.md) for the next slice and validation limits.

---

## Key Architectural Principles

1. **Local-First & Private**: The current wake detector uses local transcription; `openWakeWord` is planned. Speech-to-text (`faster-whisper`) and speech synthesis (`Piper` with Windows SAPI fallback) run locally. Audio stays in RAM.
2. **Deterministic Fast Path**: Common system, app, and media commands are recognized offline via rule-based pattern matching in under 50ms without invoking an LLM.
3. **Safety Gate & Confirmation**: All input modes share a risk gate (`SAFE`, `CONFIRM`, `BLOCKED`). Sleep requires a separate confirmation within eight seconds; decisions and execution outcomes are logged. Additional risky tools will use the same boundary.
4. **Ports and Adapters**: Core routing, state machines, and business logic remain completely decoupled from audio devices, operating system calls, and external networks through abstract ports and concrete adapters.

---

## Prerequisites

- **Operating System**: Windows 11 (64-bit)
- **Python**: Python 3.11 pinned (`py -3.11`)
- **Hardware**: Working microphone and speakers / headset; minimum 4GB RAM (8GB+ recommended)

---

## Getting Started

### 1. Clone & Set Up Virtual Environment

```powershell
# Navigate to the repository
cd E:\GITHUB\atlas

# Create Python 3.11 virtual environment
py -3.11 -m venv .venv

# Activate virtual environment
.\.venv\Scripts\Activate.ps1
```

### 2. Install Dependencies

```powershell
# Upgrade pip
python -m pip install --upgrade pip

# Install in editable mode with development, audio, and platform extras
pip install -e ".[dev,audio,stt,tts,llm,windows]"
```

### 3. Configure Secrets & Settings

```powershell
# Copy example environment configuration
Copy-Item .env.example .env

# For the future Gemini slice, supply your API key:
# GEMINI_API_KEY=your_gemini_api_key_here
```

User settings, aliases, and safety policies are configured in `config/atlas.yaml`.
Current local commands do not require a Gemini key.

### 4. Run ATLAS

Use the virtual environment's Python after installation:

```powershell
.\.venv\Scripts\python.exe -m atlas --repl
.\.venv\Scripts\python.exe -m atlas --voice
.\.venv\Scripts\python.exe -m atlas --hands-free
```

In push-to-talk mode, hold `Ctrl+Alt+Space` to speak, then release it. Hold it
again for a confirmation reply. In hands-free mode, say “Atlas, open Notepad”.
For “Atlas, put the PC to sleep”, wait for the prompt, then say “confirm”, “yes”,
or “go ahead” as a separate reply. Say “cancel” or remain silent to cancel.
Text mode uses a separate typed reply and the same deadline. A reply at or after
eight seconds is rejected.

Piper requires local model files at `models/piper.onnx` and `models/piper.json`
(or configure `tts.model_path` and `tts.config_path`). Without them, ATLAS uses
Windows SAPI. Set `tts.enabled: false` for silent text operation. The hands-free
fallback is experimental; hardware accuracy and latency are not yet certified.

The audit database defaults to `%APPDATA%\Atlas\audit.db`, configurable through
`safety.audit_log`. It records command text, resolved arguments, decisions, and
execution results; it does not contain microphone recordings.

Implemented system commands:

| Say or type | Behavior |
|---|---|
| “Volume to forty” | Set default speaker volume to 40% |
| “Turn it up”, “volume down” | Adjust volume by 10 percentage points |
| “A bit lower” | Lower volume by 5 percentage points |
| “Mute”, “unmute” | Control speaker audio; microphone capture continues |
| “Brightness to fifty”, “brightness up” | Set brightness or raise it by 10 points on the first detected display |
| “Brightness down a bit” | Lower brightness by 5 points |
| “Lock the PC” | Request Windows workstation locking |

Percentages clamp to 0–100. Unsupported brightness hardware produces an explanation.
Microphone mute/tray controls remain planned for Slice 17. See
[Slice 6 verification](docs/slice-6-validation.md) for device checks and limits.

---

## Verifying the Installation

Check the CLI entry point:

```powershell
.\.venv\Scripts\python.exe -m atlas --version
# Output: atlas 0.1.0
```

Run the hardware profiler and audio device benchmark:

```powershell
.\.venv\Scripts\python.exe scripts/benchmark_hardware.py
```

---

## Pre-PR Quality Gate

Run the full quality gate before submitting any pull request:

```powershell
# 1. Linting
.\.venv\Scripts\python.exe -m ruff check .

# 2. Code formatting check
.\.venv\Scripts\python.exe -m ruff format --check .

# 3. Strict static type analysis
.\.venv\Scripts\python.exe -m mypy --strict src

# 4. Test suite with line coverage
.\.venv\Scripts\python.exe -m pytest -q --cov=atlas --cov-report=term-missing
```

---

## Mutation Testing

In accordance with the working agreement, test suites must maintain an 80%+ mutation score on core decision modules (`nlu/`, `safety/`, `tools/`).

### Windows Native (Recommended)
ATLAS uses [`cosmic-ray`](https://github.com/sixty-north/cosmic-ray) for native Windows 11 mutation testing:

```powershell
# Run safety mutations (the tools temporarily edit source; keep tests/editors idle)
.\.venv\Scripts\cosmic-ray.exe init cr-safety.toml cr-safety.sqlite
.\.venv\Scripts\cosmic-ray.exe exec cr-safety.toml cr-safety.sqlite
.\.venv\Scripts\cr-report.exe cr-safety.sqlite

# Repeat for the sleep tool
.\.venv\Scripts\cosmic-ray.exe init cr-system.toml cr-system.sqlite
.\.venv\Scripts\cosmic-ray.exe exec cr-system.toml cr-system.sqlite
.\.venv\Scripts\cr-report.exe cr-system.sqlite
```

### WSL2 (Alternative)
For developers running tests within WSL2 (Ubuntu / Debian):

```bash
# Run mutmut across test suite
mutmut run
mutmut results
```

---

## Target Project Structure

```
atlas/
├── pyproject.toml              # Build config, dependencies, linter/type settings
├── README.md                   # Project documentation and developer guide
├── .env.example                # Template for environment secrets
├── config/
│   └── atlas.yaml              # User preferences, app aliases, safety policies
├── docs/
│   ├── seed-notes.md           # Audit of legacy voice_control.py seed code
│   └── benchmarks.md           # Hardware profile and latency benchmark results
├── scripts/
│   └── benchmark_hardware.py   # System profile and faster-whisper benchmark
├── src/atlas/
│   ├── __init__.py             # Package init & version
│   ├── __main__.py             # CLI entry point (py -3.11 -m atlas)
│   ├── app.py                  # Composition root wiring ports to adapters
│   ├── audio/                  # Audio I/O, VAD, ring buffers, wake word
│   ├── llm/                    # Gemini provider and fallback router
│   ├── memory/                 # SQLite storage for persistent reminders and notes
│   ├── nlu/                    # Normalization, rules router, intent resolution
│   ├── os_adapter/             # Windows native OS actions and test fakes
│   ├── persona/                # Prompts, responses, and phrase variation
│   ├── safety/                 # Risk gating, voice confirmation, audit trail
│   ├── stt/                    # Local speech-to-text (faster-whisper)
│   ├── tools/                  # Tool catalogue and handlers
│   └── tts/                    # Local text-to-speech (Piper / SAPI)
└── tests/
    ├── unit/                   # Pure logic unit tests
    ├── component/              # State machine and wiring tests with fakes
    ├── integration/            # Real Windows OS API tests (@pytest.mark.windows)
    └── acceptance/             # End-to-end audio pipeline tests
```

---

## License

Private repository — Hasnine Kabir.
