# Slice 5 validation

Date: 2026-11-08 (Asia/Dhaka). Runtime: repository `.venv`, Python 3.11.9, Windows.

## Implemented behavior

All three input modes now use `CommandExecutor` and `SafetyGate`. Sleep waits
for a separate affirmative reply; denial, empty transcription, untrusted-source
text, mute, and expiry cannot authorize it. A confirmation is consumed before
execution. Arguments are copied when the action is proposed. Built-in risk
levels have a minimum that configuration cannot lower.

Hands-free capture timestamps discard audio queued before the spoken prompt
finished. The capture queue is bounded. Push-to-talk capture has a reply
deadline; typed input has a single reader that can wait with a timeout.

The persistent SQLite audit records confirmation requests, approvals, denials,
timeouts, blocked actions, and actual execution success/failure and response.
Existing audit databases gain the optional result column without losing rows.
Permission to execute is not recorded as successful execution.

## Independent review

A separate read-only reviewer found three important issues. Each was reproduced
by a failing regression, fixed, and checked with the full test suite:

1. Native sleep now enables `SeShutdownPrivilege`, checks failure, restores the
   previous privilege state, and closes the token. This follows the
   [Microsoft SetSuspendState requirements](https://learn.microsoft.com/en-us/windows/win32/api/powrprof/nf-powrprof-setsuspendstate).
2. When both speech engines fail, the final error propagates so an unheard
   confirmation prompt cannot leave an active approval.
3. Failure to speak a timeout acknowledgment returns the hands-free coordinator
   to idle and keeps the loop alive.

The reviewer found no critical or minor issues. Later-slice features were outside
the review; hardware validation and mutation results are reported separately.

## Reproduce automated checks

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy --strict src
.\.venv\Scripts\python.exe -m pytest -q --cov=atlas --cov-report=term-missing
```

Final verification: 166 tests pass; Ruff lint and formatting pass;
`mypy --strict src` passes for all 44 source files. Coverage is 100% on NLU,
tools, and the state machine; 98.8% on the safety package; and 88% overall.
The real text CLI was exercised with fake hardware through sleep → cancel →
open Notepad → quit. `atlas --version`, `atlas --help`, and `git diff --check`
also pass. No microphone or native suspension was used in these final checks.

## Mutation results

Cosmic Ray executed all 446 generated mutations. After strengthening tests,
the 29 first-pass runtime survivors in `safety/` were executed again.
Every safety source file was compared with its pre-mutation snapshot afterward.

| Scope | Generated | Killed | Postponed annotation survivors | Other survivors | Runtime score |
|---|---:|---:|---:|---:|---:|
| `safety/` | 419 | 213 | 187 | 19 | 91.81% |
| `tools/system.py` | 5 | 5 | 0 | 0 | 100% |
| `nlu/rules.py` | 22 | 11 | 11 | 0 | 100% |

Runtime score excludes mutations wholly inside AST annotation spans. With
`from __future__ import annotations`, these 198 mutations change deferred type
expressions without changing runtime behavior. They all survived; they are
reported explicitly rather than described as killed. Raw kill rates including
them are 50.84% for safety, 100% for the sleep tool, and 50% for routing.
The 19 other safety survivors remain in the runtime-score denominator.

### Remaining safety survivors

| Location | Count | Review of surviving changes |
|---|---:|---|
| `audit.py:36` | 1 | `!=` → `is not` can add a harmless `mkdir(exist_ok=True)` on the current directory for a dynamically constructed `:memory:` name. Database selection is unchanged. |
| `audit.py:17`, `confirm.py:23` | 2 | Removing dataclass freezing is not asserted by runtime tests. Production retains frozen records; these are defensive immutability gaps in the tests, not removed protections. |
| `clock.py:27` | 2 | Shifts the manual test clock's default origin by ±1; elapsed-time behavior is unchanged. Production uses `SystemClock`. |
| `risk.py:46–47`, `confirm.py:70,73` | 4 | Enum equality → identity is equivalent for `Risk` enum members. |
| `confirm.py:102,113,129`, `execution.py:25` | 4 | Keyword-only marker → positional-only marker does not change calls made by the runtime; unused alternative calling conventions are not asserted. |
| `confirm.py:93` | 1 | `<= 0` → `== 0` is equivalent because remaining time is clamped to nonnegative values. |
| `confirm.py:120` | 1 | Changes the approval flag in a defensive no-pending branch, which public entry points do not reach. The executor also rejects any decision without an intent. |
| `confirm.py:53,118` | 4 | Changes the inactive timestamp sentinel by ±1. It is never used while no action is pending and is overwritten when a new action is proposed. |

Configs: `cr-safety.toml`, `cr-system.toml`, and `cr-rules.toml`. Full local
session data and diff summaries are under `.mutation/` and the ignored SQLite
sessions. These results cover the listed decision modules; they are not a
claim of mutation coverage for every audio or platform adapter.

## Hardware limits

The automated pipeline tests use real routing, gating, registry, and SQLite,
with fake audio, STT, TTS, OS calls, and a manual deadline clock. They do not
establish microphone accuracy, wake latency, Piper/SAPI audio quality, native
suspend/resume behavior, or eight-hour stability. Those manual acceptance checks
remain open. Later slices 6–20 are not implemented by this safety slice.

An initial native regression test reached the existing `ctypes.windll` sleep
binding before its interception was corrected. Current native tests intercept
both `ctypes.WinDLL` and `ctypes.windll.PowrProf.SetSuspendState`, and use fake
privilege APIs; subsequent validation does not suspend the machine.

Changes remain uncommitted, honoring the plan's “No commit without explicit
approval” rule. No push, merge, release, or startup installation was performed.
