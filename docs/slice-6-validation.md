# Slice 6 — system controls

Updated 2026-11-10 (Asia/Dhaka).

This slice adds volume, brightness, speaker mute/unmute, and workstation locking
to the existing typed, push-to-talk, and hands-free paths. Every action uses the
shared safety executor and audit database. They default to `SAFE`; an explicit
configured block still prevents execution.

## Behavior and decisions

- Set and relative percentage controls clamp to 0–100 before the OS call.
- “Up/down”, “louder/quieter”, and “turn it up/down” move by 10 percentage points;
  “a bit” moves by 5. Relative commands read the current hardware level.
- The parser accepts signed integer digits and English integers through 999.
  Malformed numbers, decimals, negated commands, and ambiguous combined commands
  do not trigger a system action. Existing application-command behavior is preserved.
  Unicode minus is normalized explicitly; fractions and unsupported punctuation
  are preserved for rejection, rather than deleted into a different number.
- Speaker audio mute is separate from microphone capture. The microphone mute
  hotkey/tray controls remain planned in Slice 17.
- Volume targets the Windows default audio endpoint, using scalar percentages
  rather than decibels. COM is initialized and cleaned up on each calling thread.
- Brightness targets display index 0 (the first supported detected display),
  with the same target for reads and writes. Unsupported displays return a clear
  failure. This slice does not implement monitor selection or adjust every monitor.
- The native lock API confirms initiation; the spoken response is “Locking the PC.”
  It does not claim that an asynchronous Windows lock has already completed.

## Dependency verification

Downloaded compatible wheels using Python 3.11/win_amd64 compatibility flags,
then installed the selected versions in the repository `.venv`:

| Package | Version | Wheel |
|---|---|---|
| `pycaw` | 20260927 | `py3-none-any` |
| `screen-brightness-control` | 0.27.2 | `py3-none-any` |

Both are pinned in the `windows` extra. Brightness's Windows dependencies include
WMI 1.5.1 and the existing pywin32 installation. API usage was checked against the
[Pycaw documentation](https://andremiras.github.io/pycaw/api/index.html),
[brightness quick start](https://crozzers.github.io/screen_brightness_control/extras/Quick%20Start%20Guide.html),
and [Microsoft LockWorkStation contract](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-lockworkstation).

## Verification

Parser, boundary, invalid-argument, adapter-failure, risk, audit, and voice-loop
tests use fake OS/audio ports. Native-boundary unit tests replace pycaw,
screen-brightness-control, and COM, and intercept both ctypes bindings before
calling lock or sleep code. They never change volume, brightness, mute, or lock.

Read-only hardware checks are opt-in:

```powershell
$env:ATLAS_HARDWARE_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest tests/integration/test_system_readonly.py -v
Remove-Item Env:\ATLAS_HARDWARE_TESTS
```

These query current volume and brightness only. Unsupported brightness hardware
is reported as a skip. Real setter behavior, an actual lock, and spoken-command
recognition still require a deliberate manual check.

The opt-in read-only checks both passed on this Windows PC. No settings were
changed, and the workstation was not locked during validation.

## Independent review

The reviewer found a numeric normalization bug: punctuation deletion could turn
`1/2` into `12` or a Unicode negative number into a positive number before safe
execution. Router-level regressions reproduced the issue; numeric punctuation
is now retained and unsupported forms are refused.

The reviewer also found that an exception traceback could retain a COM endpoint
past `CoUninitialize`, even after deleting the local variable. This was fixed in
the same pass because it can fault on independently initialized worker threads.
A regression verifies release-before-uninitialize ordering on failures. Completed
traceback frames are cleared while preserving the exception type and call stack.

## Final results

- 353 automated tests passed; the two opt-in hardware tests were skipped in the
  normal run and both passed when explicitly enabled afterward.
- Ruff lint and formatting pass; `mypy --strict src` passes for 46 source files;
  `git diff --check` passes.
- Line coverage: NLU and tools 100%, safety 98.8%, Windows adapter 96%, overall 89%.
- Routing benchmark over 2,000 mixed requests: median 0.016 ms, p95 0.026 ms,
  maximum 0.053 ms. This measures local rules only, not speech recognition latency.
- All mutation-target sources were compared with their original snapshots after
  the run and matched. Full tests were rerun on the restored source.
- The editable package was reinstalled successfully with normal build isolation,
  and its installed metadata includes both new Windows control dependencies.
  An initial `--no-build-isolation` attempt lacked the local `wheel` build tool;
  using the default isolated build resolved it without a source change.

## Mutation results

All 547 generated Cosmic Ray mutations were executed. The 36 first-pass runtime
survivors were rechecked after strengthening grammar, numeric boundaries,
response meaning, dynamic string selection, and native privilege/error flags.

| Scope | Generated | Killed | Annotation survivors | Other survivors | Runtime score |
|---|---:|---:|---:|---:|---:|
| `nlu/` | 369 | 317 | 44 | 8 | 97.54% |
| `tools/system.py` | 98 | 93 | 0 | 5 | 94.90% |
| `os_adapter/windows.py` | 80 | 74 | 0 | 6 | 92.50% |

Runtime score excludes only mutations inside postponed annotation expressions.
All 44 survived because they have no runtime effect under future annotations.
Raw kill rates including them are 85.91%, 94.90%, and 92.50% respectively.
The other 19 survivors remain in the runtime-score denominators.

Remaining survivor review (locations refer to this validation snapshot):

| Location / change | Count | Assessment |
|---|---:|---|
| NLU `normalize_text` keyword-only marker | 1 | Alternate calling-convention change; current runtime calls are unchanged. |
| Number-map `zip(strict=True)` → false | 2 | The literal inputs already have equal lengths, so the maps do not change. |
| Tens-map `range(20, 100, 10)` → upper bound 99 | 1 | Produces exactly the same sequence, 20 through 90. |
| Single-word lookup index 0 → -1 | 2 | Equivalent after the explicit one-word length check. |
| Intent dataclass freezing | 1 | Defensive immutability is not asserted by these runtime tests. Production retains freezing and the safety gate's argument snapshot. |
| Up/down equality → lexical comparison | 1 | Equivalent within the regex's two allowed direction values. |
| System-handler keyword-only marker | 1 | Current factory calls are unchanged; alternate calling conventions are not asserted. |
| Volume/brightness selector equality → lexical comparison | 2 | Equivalent for the two allowed control names. |
| Exact primitive type identity → equality | 2 | Equivalent for the validated primitive argument types. |
| Sleep token bitmask OR → addition/XOR | 2 | The two Windows access flags have disjoint bits. |
| Brightness missing-result OR → AND | 1 | Invalid results still raise during indexing/conversion and are mapped to the same unsupported-device outcome. |
| Brightness result index 0 → -1 | 3 | `display=0` targets one display and returns one result. |

Configs are `cr-slice6-nlu.toml`, `cr-slice6-system.toml`, and
`cr-slice6-windows.toml`. Full session databases, survivor diffs, first-pass
archives, and routing measurements are retained under the ignored `.mutation/`
directory. Hardware integration tests are never included in mutation commands.

Changes remain uncommitted; no push, release, or startup installation was performed.
