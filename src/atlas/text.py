"""Text session with timed confirmation input and a single console reader."""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable

from atlas.composer import ResponseComposer
from atlas.contracts import ToolResult
from atlas.nlu.rules import RulesRouter
from atlas.safety.execution import CommandExecutor


class ConsoleInput:
    """Keep one input read alive across timeouts; never race two input threads."""

    def __init__(self) -> None:
        self._replies: queue.Queue[str | BaseException] = queue.Queue()
        self._reading = False

    def read(self, timeout_s: float | None = None) -> str | None:
        if not self._reading:
            self._reading = True
            threading.Thread(target=self._read_line, daemon=True).start()
        try:
            reply = self._replies.get(timeout=timeout_s)
        except queue.Empty:
            return None
        self._reading = False
        if isinstance(reply, BaseException):
            raise reply
        return reply

    def _read_line(self) -> None:
        try:
            self._replies.put(input("atlas> "))
        except (EOFError, KeyboardInterrupt) as exc:
            self._replies.put(exc)


def run_text_session(
    router: RulesRouter,
    executor: CommandExecutor,
    composer: ResponseComposer,
    read_input: Callable[[float | None], str | None],
) -> None:
    """Run typed commands with the same gate and reply deadline as voice."""

    def speak(result: ToolResult) -> None:
        print(result.say)
        composer.handle_result(result)

    try:
        while True:
            expired = executor.expire_pending()
            if expired is not None:
                speak(expired)
            utterance = read_input(executor.remaining_s)
            if utterance is None:
                continue
            utterance = utterance.strip()
            if utterance.lower() in ("quit", "exit"):
                break
            if executor.has_pending_confirmation:
                speak(executor.confirm(utterance))
                continue
            if not utterance:
                continue
            intent = router.route(utterance)
            if intent is None:
                speak(
                    ToolResult(False, "I'm not sure what you mean. Try 'open notepad' or 'sleep'.")
                )
                continue
            speak(executor.submit(intent, utterance))
            executor.start_confirmation_window()
    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        executor.cancel_pending()
        print("Goodbye.")
