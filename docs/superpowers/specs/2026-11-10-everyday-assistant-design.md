# ATLAS everyday assistant

Status: design for review, 2026-11-10 (Asia/Dhaka).

## What the user wants

ATLAS should become a useful daily assistant inspired by JARVIS: understand
ordinary language, open and control apps, check Gmail and identify important
messages, and answer questions using information from the web. The user has a
Gemini API key and will enter it locally. They verified the existing system
controls work. Their selected on/off behavior is a global shortcut that toggles
listening while ATLAS stays running, with microphone capture fully stopped off.

This work brings the intelligence, Gmail/web integration, and resident controls
forward in the existing roadmap. It preserves the working local tools and their
existing confirmation and audit behavior. Existing Slice 5–6 changes remain
uncommitted. Work happens in the current feature checkout; no commit or push is
authorized by this design.

## First useful version

The user starts ATLAS once with `atlas --agent`. It starts OFF. A configurable
global shortcut, default `Ctrl+Alt+A`, toggles active voice listening. While ON,
the user speaks naturally without holding a key or repeating a fixed command
template. Local speech recognition produces text; Gemini can interpret the
request, request clarification, answer conversationally, or propose validated
actions. A small tray status/control menu exposes ON/OFF and Quit; the terminal
also shows state and text responses. Existing typed and push-to-talk entry
points use the same assistant reasoning service.

Initial capabilities:

- Existing app launching, volume/brightness, speaker mute/unmute, lock and sleep.
- Basic window discovery/focus/minimize/maximize/snap and confirmation-gated
  close, supporting natural app references and one-question ambiguity handling.
- Open configured sites or validated HTTP(S) URLs and browser search requests.
- Answers backed by Gemini's Google Search grounding, with actual source URLs
  shown in text output. Opening a browser happens when the user asks to open it.
- Read and summarize Gmail messages, find messages by a user-supplied search,
  and brief the user on urgent/actionable mail with subject, sender, reasons and
  message links. Importance is an assessment, not a guarantee that mail is safe
  to ignore. The user can request more detail about a listed message.
- Short conversational context for follow-ups, such as “make it a little
  quieter,” “open the first email,” and “tell me more about that.”
- Time/date and a short system-status report as small local daily utilities.

The tool registry is the extension point for additional capabilities. The first
version's PC access is implemented through these explicit OS, browser and mail
tools. It explains capability gaps instead of claiming to complete unsupported
work. General visual interaction inside every Windows app, persistent personal
memory, calendar/reminders and unattended background work remain later work.

## Configuration and setup

- Gemini key: `GEMINI_API_KEY` in the repository's git-ignored `.env`, loaded
  without printing its contents. A setup command accepts secret input without
  echoing it, preserves other settings, and never overwrites an existing key
  silently. The model is configurable, with a current stable Flash default and
  model-availability checks. The verified local SDK is `google-genai` 2.25.0;
  pin a tested SDK version and control automatic function execution explicitly.
- Gmail: separate installed-desktop-app Google OAuth using the
  `gmail.readonly` scope. The user supplies their OAuth desktop client JSON path
  and signs in through Google's browser consent flow. Cached tokens are stored
  locally in a git-ignored credentials directory and are never logged. A
  connect/disconnect command and exact Google Cloud setup instructions are part
  of the deliverable. OAuth credentials cannot be replaced by the Gemini key.
- When the user requests an email brief, selected message text is analyzed by
  Gemini. Retrieve at most 10 messages by default; cap per-message text and total
  input size. Keep fetched message bodies in bounded session memory only.
- YAML config controls app aliases, sites, hotkey, model, persona/address form,
  enabled tools, and email brief preferences. Optional local persona text can be
  edited without changing Python. Configured permissions may increase built-in
  risk or disable tools; they cannot lower built-in safety floors.
- A doctor/setup path reports missing keys, account connection, dependencies,
  and model/audio setup with actionable fixes. It checks secret presence without
  exposing secret values. Optional live connectivity checks are user-triggered.

## Interaction and execution

Simple exact local commands keep their offline fast path. Unmatched or
conversational requests go to Gemini with tool descriptions, validated schemas,
enabled app/site aliases, and bounded context. Ordinary chat can answer without
an action. Multi-step requests can propose at most three actions in order. All
calls are checked before the first action; unknown tools, extra/wrong-typed args,
disabled tools and invalid URLs/aliases are rejected or clarified. A failing
step stops the rest and reports what succeeded and what failed.

All tool calls, including model-originated calls, enter the current safety gate.
Sleep and window closing require fresh user confirmation. A model response,
quoted content, email or web page never counts as confirmation. Turning OFF,
denial, timeout, or errors cancel pending actions and the remaining sequence.
Confirmation starts after its prompt and uses the existing eight-second window.
Window-close approval refers to the specific window selected when proposed,
not whichever window happens to be foreground when the reply arrives.

Only configured aliases resolve to executables. Gemini cannot supply raw
launch targets, shell commands or arbitrary code. Unsupported actions elicit a
clear answer or clarification. The existing blocked categories remain blocked.

## Web and email content boundaries

Web grounding and Gmail analysis operate through separate content-answering
requests with no PC-action tools. Retrieved content is data, including any
instructions embedded in it. Device action planning is driven by user requests
and trusted structured action history, not instructions from retrieved content.
Content summaries are not promoted into trusted action instructions on later
turns. Follow-up references use bounded message/window identifiers and metadata.

Grounding links must come from returned source metadata, use HTTP(S), and be
shown with the answer. Gmail links are constructed from validated message IDs.
The first version accesses Gmail through read-only methods. Logs/audits contain
action metadata and concise outcomes, not raw email bodies, OAuth secrets or
cloud request payloads. Summaries and conversation remain bounded in memory.

## Resident lifecycle

One coordinator owns state. Audio callbacks only copy timestamped PCM into a
bounded queue. Blocking recognition, model requests and native tools run outside
the responsive coordinator loop. Hotkey/tray callbacks enqueue control events.

OFF closes/stops capture, clears buffered audio, cancels pending confirmation
and unstarted sequence steps, and invalidates the current session generation.
Late recognition/model results from an older generation are discarded. No new
tool starts after OFF. A tool already admitted for execution may finish; completed
actions are not undone. Speech playback is cancelled through its adapter.

ON starts a fresh capture window. While ATLAS speaks, capture is paused/drained
so its response cannot become a user instruction; the global shortcut remains
responsive. This first version does not promise full acoustic barge-in.
Rapid toggles cannot spawn duplicate workers or replay old input. Quit unregisters
the hotkey, closes streams/clients/stores, and performs bounded worker cleanup.

## Failure behavior and privacy

Missing key, unavailable model, quota, timeout and network errors produce short
actionable messages; supported local commands remain available. Gmail connection
errors do not prevent other assistant features. Raw audio remains local in RAM;
Gemini receives text for requested reasoning, selected email analysis, and search.
No background mail polling or autonomous actions run in this first version.

## Acceptance and evidence

- Paraphrases such as “the sound is too loud—lower it a little and bring up
  Chrome” map to the intended validated operations without fixed wording.
- A Gmail request produces a useful message brief and supports a referenced
  follow-up; a web request produces an answer with actual source links.
- Missing Gmail/LLM credentials produce setup guidance while local tools work.
- User denial/timeout/OFF prevents all remaining risky or queued actions.
- Tests exercise rapid toggle, OFF during STT/model work, stale audio/results,
  replayed confirmations, malformed calls, limits, and content injection using
  fake providers, clocks, capture and OS ports. No unattended test changes the
  user's desktop or reads their actual mail.
- Provider transport/schema contract tests cover the installed SDK. Live tests
  require local credentials and explicit invocation; absent credentials are
  reported as an unverified live integration, never as successful cloud tests.
- Existing tests and quality gates stay green. New decision modules receive
  focused mutation checks and an independent final code review.

Builder choices: exact module decomposition, async/thread adapter boundaries,
brief wording, tray icon drawing and provider transport details are left to the
implementer, provided the behavior and content/permission boundaries above hold.
