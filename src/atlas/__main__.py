"""CLI entry point for ATLAS: py -3.11 -m atlas."""

from __future__ import annotations

import argparse
import logging
import sys
from contextlib import suppress
from pathlib import Path

from atlas import __version__
from atlas.config import load_app_aliases, load_config
from atlas.nlu.rules import RulesRouter
from atlas.os_adapter.windows import WindowsOSAdapter
from atlas.runtime import build_command_runtime, build_composer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="atlas", description="ATLAS — Voice Assistant for Windows 11"
    )
    parser.add_argument("-v", "--version", action="version", version=f"atlas {__version__}")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--repl", action="store_true", help="Start an interactive text session.")
    modes.add_argument("--voice", action="store_true", help="Start push-to-talk voice input.")
    modes.add_argument("--hands-free", action="store_true", help="Listen for 'Atlas' hands-free.")
    return parser


def _run_repl() -> None:
    from atlas.safety.execution import CommandExecutor
    from atlas.text import ConsoleInput, run_text_session

    config = load_config()
    composer = build_composer(config)
    registry, gate = build_command_runtime(config, WindowsOSAdapter())
    try:
        print(f"ATLAS v{__version__} — text mode. Type 'quit' to exit.\n")
        run_text_session(
            RulesRouter(load_app_aliases()),
            CommandExecutor(registry, gate),
            composer,
            ConsoleInput().read,
        )
    finally:
        gate.close()


def _run_voice() -> None:
    from atlas.app import AtlasApp
    from atlas.audio.ptt import PushToTalkSource
    from atlas.stt.faster_whisper import FasterWhisperSTT
    from atlas.telemetry import JSONTelemetrySink

    config = load_config()
    aliases = load_app_aliases()
    composer = build_composer(config)
    source = PushToTalkSource(
        hotkey=config.get("hotkeys", {}).get("push_to_talk", "ctrl+alt+space")
    )
    stt_config = config.get("stt", {})
    stt = FasterWhisperSTT(
        model_size=stt_config.get("model", "base.en"),
        device=stt_config.get("device", "cpu"),
        compute_type=stt_config.get("compute_type", "int8"),
    )
    registry, gate = build_command_runtime(config, WindowsOSAdapter())
    try:
        AtlasApp(
            source,
            stt,
            RulesRouter(aliases),
            registry,
            composer,
            JSONTelemetrySink(Path("logs/performance.jsonl")),
            vocabulary_hint=list(aliases),
            safety_gate=gate,
        ).run_loop()
    finally:
        gate.close()


def _run_hands_free() -> None:
    import queue
    import time
    from typing import Any

    import sounddevice as sd

    from atlas.audio.chime import SoundDeviceAudioSink
    from atlas.audio.ring_buffer import AudioRingBuffer
    from atlas.audio.vad import EndpointDetector, EnergyVAD
    from atlas.audio.wake import KeywordWakeDetector
    from atlas.hands_free import HandsFreeCoordinator
    from atlas.state import StateMachine
    from atlas.stt.faster_whisper import FasterWhisperSTT
    from atlas.telemetry import JSONTelemetrySink

    logger = logging.getLogger(__name__)
    config = load_config()
    aliases = load_app_aliases()
    composer = build_composer(config)
    audio = config.get("audio", {})
    input_device = audio.get("input_device")
    output_device = audio.get("output_device")
    input_device = None if input_device == "default" else input_device
    output_device = None if output_device == "default" else output_device
    stt_config = config.get("stt", {})
    stt = FasterWhisperSTT(
        model_size=stt_config.get("model", "base.en"),
        device=stt_config.get("device", "cpu"),
        compute_type=stt_config.get("compute_type", "int8"),
    )
    state = StateMachine()
    vad = EnergyVAD()
    registry, gate = build_command_runtime(config, WindowsOSAdapter())
    coordinator = HandsFreeCoordinator(
        state,
        KeywordWakeDetector(stt, keyword="atlas", vad=vad),
        AudioRingBuffer(capacity_seconds=2),
        EndpointDetector(vad, silence_timeout_s=0.7, max_duration_s=8),
        stt,
        RulesRouter(aliases),
        registry,
        composer,
        SoundDeviceAudioSink(output_device),
        JSONTelemetrySink(Path("logs/performance.jsonl")),
        safety_gate=gate,
        preroll_s=2,
        vocabulary_hint=list(aliases),
    )
    # Bound capture memory; timestamps prevent audio queued during a prompt from authorizing it.
    frames_queue: queue.Queue[tuple[float, bytes]] = queue.Queue(maxsize=100)

    def callback(indata: Any, frames: int, time_info: Any, status: Any) -> None:
        if status:
            logger.warning("Audio input status: %s", status)
        item = (time.monotonic(), bytes(indata))
        try:
            frames_queue.put_nowait(item)
        except queue.Full:
            with suppress(queue.Empty):
                frames_queue.get_nowait()
            frames_queue.put_nowait(item)

    print("ATLAS hands-free loop active. Say 'Atlas ...' (Ctrl+C to stop).\n")
    try:
        with sd.InputStream(
            samplerate=16000,
            channels=1,
            dtype="int16",
            blocksize=320,
            device=input_device,
            callback=callback,
        ):
            while True:
                try:
                    captured_at, frame = frames_queue.get(timeout=0.1)
                except queue.Empty:
                    coordinator.poll_confirmation_timeout()
                    continue
                coordinator.process_frame(frame, captured_at=captured_at)
    except KeyboardInterrupt:
        print("\nHands-free loop stopped. Goodbye.")
    finally:
        gate.close()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    try:
        if args.hands_free:
            _run_hands_free()
        elif args.voice:
            _run_voice()
        elif args.repl:
            _run_repl()
        else:
            print(f"ATLAS v{__version__} — ready. Use --help for available options.")
    except Exception as exc:
        logging.getLogger(__name__).error("ATLAS could not start: %s", exc)
        print("ATLAS could not start. Check configuration and installed voice dependencies.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
