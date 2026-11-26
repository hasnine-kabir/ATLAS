# ATLAS implementation progress

Plan: [plans/atlas.md](../plans/atlas.md). Updated 2026-11-10 (Asia/Dhaka).

The active branch is `feat/atlas-voice-assistant`. Slices 0–4 were already
committed; Slice 5 was partially implemented in the working tree. The user
requested continuation and delegated the scope choice. Slice 5's implementation
was finished first; the subsequent “go” request continues with Slice 6.

## Slice 5 — confirmation and PC sleep

Acceptance:

- Sleep asks “Put the PC to sleep? Say confirm to proceed.”
- A separate user reply approves only within eight seconds after the prompt.
- Denial, unknown replies, empty transcription, mute, errors, and timeout cancel.
- Embedded confirmation, replayed buffered audio, and LLM text cannot approve.
- Blocked actions never execute, and built-in risk levels cannot be lowered.
- Requests, approvals, denials, timeouts, blocked actions, and execution outcomes
  are recorded in SQLite. Audit failure before execution refuses the action.
- Text, push-to-talk, and hands-free modes share this execution boundary.

Implementation and verification results are recorded in
[slice-5-validation.md](slice-5-validation.md).

Implementation is ready for review: 166 automated tests, lint/format checks,
and strict typing pass. The safety runtime mutation score is 91.81%; sleep and
routing runtime mutation scores are 100%. Annotation exclusions, remaining
survivors, the independent review fixes, and hardware limits are in that report.
The slice remains uncommitted and manual voice/suspend acceptance is still open.

## Current slice: 6 — volume, brightness, audio mute, and lock

Implemented through the shared safety and audit boundary:

- Set and relative volume/brightness with clamping to 0–100.
- Spoken number parsing, signed integers, and rejection of malformed numeric text.
- 10-point normal steps and 5-point “a bit” steps.
- Default speaker mute/unmute and Windows workstation lock requests.
- First-detected-display brightness and explanatory unsupported-device failures.
- Tests through both voice loops, with intercepted native setters and lock APIs.

Read-only real hardware checks passed for current volume and display brightness.
Independent review's numeric normalization and COM exception cleanup findings
were reproduced and fixed. Final checks: 353 automated tests and two separate
read-only hardware checks pass; lint, formatting, and strict typing pass. Runtime
mutation scores are NLU 97.54%, system tools 94.90%, and Windows adapter 92.50%.
The mutation exclusions, survivors, and final checks are recorded in
[slice-6-validation.md](slice-6-validation.md). Real setting changes and a real
lock remain deliberate manual acceptance checks.

## Decisions made during continuation

- Continue in the existing checkout: moving the existing uncommitted work to
  another worktree would split the user's active task.
- Treat the timeout as a half-open interval: a reply must complete before the
  eight-second deadline. At exactly eight seconds the action expires.
- Accept complete affirmative phrases, with terminal sentence punctuation;
  ambiguous phrases such as “yes don't” cancel.
- Keep monotonic time for deadlines and wall-clock timestamps for audit records.
- Fix the two existing STT interface errors found during runtime inspection:
  wake detection omitted the required sample rate, and transcription logging
  accessed a field that does not exist on `TranscriptionInfo`.

## Remaining work

Slices 7–20 remain in the plan: windows, media/dictation,
web/files, reminders/weather, LLM tools, memory, speech interruption, persona,
tray UI, recovery, plugins, and packaging. Stretch slices 21–26 require separate
selection and plans.

Hardware wake accuracy, false accepts, latency targets, and the eight-hour soak
remain unverified by automated fake-hardware tests. No release or merge is implied.
