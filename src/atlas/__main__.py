"""CLI entry point for ATLAS: py -3.11 -m atlas."""

import argparse
import sys

from atlas import __version__


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the ATLAS CLI."""
    parser = argparse.ArgumentParser(
        prog="atlas",
        description="ATLAS — JARVIS-style Voice Assistant for Windows 11",
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"atlas {__version__}",
        help="Show ATLAS version and exit.",
    )
    parser.add_argument(
        "--repl",
        action="store_true",
        default=False,
        help="Start an interactive text REPL (Slice 1).",
    )
    parser.add_argument(
        "--voice",
        action="store_true",
        default=False,
        help="Start the push-to-talk voice loop (Slice 3).",
    )
    parser.add_argument(
        "--hands-free",
        action="store_true",
        default=False,
        help="Start the continuous hands-free voice loop (Slice 4).",
    )
    return parser


def _run_repl() -> None:
    """Wire the pipeline and run an interactive text REPL."""
    from pathlib import Path

    from atlas.composer import ResponseComposer
    from atlas.config import load_app_aliases, load_config
    from atlas.nlu.rules import RulesRouter
    from atlas.os_adapter.windows import WindowsOSAdapter
    from atlas.tools.apps import make_open_app_handler
    from atlas.tools.registry import ToolRegistry
    from atlas.tts.fallback import FallbackTTS
    from atlas.tts.piper import PiperTextToSpeech
    from atlas.tts.sapi import SAPITextToSpeech

    config = load_config()
    tts_config = config.get("tts", {})

    # Try Piper, fallback to SAPI
    sapi = SAPITextToSpeech(rate=tts_config.get("rate", 1.0))
    # Fake paths so it falls back to SAPI immediately if missing (which it is)
    try:
        piper = PiperTextToSpeech(Path("models/piper.onnx"), Path("models/piper.json"))
        tts = FallbackTTS(primary=piper, fallback=sapi)
    except Exception:
        # If piper init fails (missing model), just use SAPI as primary fallback
        tts = FallbackTTS(primary=sapi, fallback=sapi)

    composer = ResponseComposer(tts=tts, enabled=tts_config.get("enabled", True))

    aliases = load_app_aliases()
    router = RulesRouter(app_aliases=aliases)

    adapter = WindowsOSAdapter()
    registry = ToolRegistry()
    registry.register("open_app", make_open_app_handler(adapter))

    print(f"ATLAS v{__version__} — text mode. Type 'quit' to exit.\n")
    while True:
        try:
            utterance = input("atlas> ")
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        utterance = utterance.strip()
        if not utterance:
            continue
        if utterance.lower() in ("quit", "exit"):
            print("Goodbye.")
            break

        intent = router.route(utterance)
        if intent is None:
            print("I'm not sure what you mean. Try 'open <app name>'.")
            continue

        result = registry.execute(intent)
        print(result.say)
        composer.handle_result(result)


def _run_voice() -> None:
    """Wire and run the push-to-talk voice loop."""
    import logging

    logging.basicConfig(level=logging.INFO)

    from pathlib import Path

    from atlas.app import AtlasApp
    from atlas.audio.ptt import PushToTalkSource
    from atlas.composer import ResponseComposer
    from atlas.config import load_app_aliases, load_config
    from atlas.nlu.rules import RulesRouter
    from atlas.os_adapter.windows import WindowsOSAdapter
    from atlas.stt.faster_whisper import FasterWhisperSTT
    from atlas.tools.apps import make_open_app_handler
    from atlas.tools.registry import ToolRegistry
    from atlas.tts.fallback import FallbackTTS
    from atlas.tts.piper import PiperTextToSpeech
    from atlas.tts.sapi import SAPITextToSpeech

    config = load_config()
    tts_config = config.get("tts", {})

    sapi = SAPITextToSpeech(rate=tts_config.get("rate", 1.0))
    try:
        piper = PiperTextToSpeech(Path("models/piper.onnx"), Path("models/piper.json"))
        tts = FallbackTTS(primary=piper, fallback=sapi)
    except Exception:
        tts = FallbackTTS(primary=sapi, fallback=sapi)

    composer = ResponseComposer(tts=tts, enabled=tts_config.get("enabled", True))

    aliases = load_app_aliases()
    router = RulesRouter(app_aliases=aliases)

    # Hints from aliases
    hints = list(aliases.keys())

    adapter = WindowsOSAdapter()
    registry = ToolRegistry()
    registry.register("open_app", make_open_app_handler(adapter))

    from atlas.telemetry import JSONTelemetrySink

    # Voice specific components
    source = PushToTalkSource(hotkey=config.get("hotkey", "ctrl+space"))
    stt = FasterWhisperSTT(
        model_size=config.get("stt", {}).get("model", "base.en"), device="cpu", compute_type="int8"
    )
    telemetry = JSONTelemetrySink(log_path=Path("logs/performance.jsonl"))

    app = AtlasApp(
        audio_source=source,
        stt=stt,
        router=router,
        registry=registry,
        composer=composer,
        telemetry=telemetry,
        vocabulary_hint=hints,
    )
    app.run_loop()


def _run_hands_free() -> None:
    """Wire and run the continuous hands-free voice loop (Slice 4)."""
    import logging
    import queue
    from pathlib import Path
    from typing import Any

    import sounddevice as sd

    from atlas.audio.chime import SoundDeviceAudioSink
    from atlas.audio.ring_buffer import AudioRingBuffer
    from atlas.audio.vad import EndpointDetector, EnergyVAD
    from atlas.audio.wake import KeywordWakeDetector
    from atlas.composer import ResponseComposer
    from atlas.config import load_app_aliases, load_config
    from atlas.hands_free import HandsFreeCoordinator
    from atlas.nlu.rules import RulesRouter
    from atlas.os_adapter.windows import WindowsOSAdapter
    from atlas.state import StateMachine
    from atlas.stt.faster_whisper import FasterWhisperSTT
    from atlas.telemetry import JSONTelemetrySink
    from atlas.tools.apps import make_open_app_handler
    from atlas.tools.registry import ToolRegistry
    from atlas.tts.fallback import FallbackTTS
    from atlas.tts.piper import PiperTextToSpeech
    from atlas.tts.sapi import SAPITextToSpeech

    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)

    config = load_config()
    tts_config = config.get("tts", {})

    sapi = SAPITextToSpeech(rate=tts_config.get("rate", 1.0))
    try:
        piper = PiperTextToSpeech(Path("models/piper.onnx"), Path("models/piper.json"))
        tts = FallbackTTS(primary=piper, fallback=sapi)
    except Exception:
        tts = FallbackTTS(primary=sapi, fallback=sapi)

    composer = ResponseComposer(tts=tts, enabled=tts_config.get("enabled", True))
    sink = SoundDeviceAudioSink(output_device=config.get("audio", {}).get("output_device"))

    aliases = load_app_aliases()
    router = RulesRouter(app_aliases=aliases)
    hints = list(aliases.keys())

    adapter = WindowsOSAdapter()
    registry = ToolRegistry()
    registry.register("open_app", make_open_app_handler(adapter))

    stt = FasterWhisperSTT(
        model_size=config.get("stt", {}).get("model", "base.en"),
        device="cpu",
        compute_type="int8",
    )
    telemetry = JSONTelemetrySink(log_path=Path("logs/performance.jsonl"))

    state_machine = StateMachine()
    vad = EnergyVAD()
    wake_detector = KeywordWakeDetector(stt=stt, keyword="atlas", vad=vad)
    ring_buffer = AudioRingBuffer(capacity_seconds=2.0)
    endpoint_detector = EndpointDetector(vad=vad, silence_timeout_s=0.7, max_duration_s=8.0)

    coordinator = HandsFreeCoordinator(
        state_machine=state_machine,
        wake_detector=wake_detector,
        ring_buffer=ring_buffer,
        endpoint_detector=endpoint_detector,
        stt=stt,
        router=router,
        registry=registry,
        composer=composer,
        sink=sink,
        telemetry=telemetry,
        preroll_s=0.5,
        vocabulary_hint=hints,
    )

    q: queue.Queue[bytes] = queue.Queue()

    def _audio_callback(indata: Any, frames: int, time_info: Any, status: Any) -> None:
        if status:
            logger.warning("Audio input status: %s", status)
        q.put(bytes(indata))

    stream = sd.InputStream(
        samplerate=16000,
        channels=1,
        dtype="int16",
        blocksize=320,
        device=config.get("audio", {}).get("input_device"),
        callback=_audio_callback,
    )

    print("ATLAS hands-free loop active. Say 'Atlas ...' (Press Ctrl+C to stop).\n")
    try:
        with stream:
            while True:
                frame = q.get()
                coordinator.process_frame(frame)
    except KeyboardInterrupt:
        print("\nHands-free loop stopped. Goodbye.")


def main(argv: list[str] | None = None) -> int:
    """Main CLI execution handler."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.hands_free:
        _run_hands_free()
        return 0

    if args.voice:
        _run_voice()
        return 0

    if args.repl:
        _run_repl()
        return 0

    # Default behavior — just confirm the install works.
    print(f"ATLAS v{__version__} — ready. Use --help for available options.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
