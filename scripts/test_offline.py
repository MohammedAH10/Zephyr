"""Offline checks for the pieces that don't need live API keys."""

import asyncio
import sys
from contextlib import contextmanager

from app.config import settings
from app.voice import tts
from app.voice.audio import frame_rms, pcm16_to_wav
from app.voice.errors import ProviderError
from app.voice.stt import splice_transcript
from app.voice.vad import TurnDetector

failures: list[str] = []


def check(name: str, condition: bool, extra: str = "") -> None:
    print(f"{'PASS' if condition else 'FAIL'}  {name}{'  ' + extra if extra else ''}")
    if not condition:
        failures.append(name)


def test_vad_endpoints_a_question() -> None:
    detector = TurnDetector()
    frame = b"\x00" * detector.frame_bytes
    loud = (1000).to_bytes(2, "little", signed=True) * (detector.frame_bytes // 2)

    for _ in range(50):  # 1s of room tone
        detector.feed(frame)
    check("vad stays idle on silence", not detector.speaking)

    turns = []
    for _ in range(100):  # 2s of speech
        turns += detector.feed(loud)
    check("vad triggers on speech", detector.speaking)
    check("vad holds the utterance open", not turns)

    turns = []
    for _ in range(100):  # 2s of trailing silence
        turns += detector.feed(frame)
    check("vad closes on trailing silence", len(turns) == 1, f"turns={len(turns)}")
    if turns:
        # 2s of speech, plus at most a pre-roll and a short tail, but the
        # 800ms of silence that triggered the endpoint must not be kept.
        low, high = 2000, 2000 + detector.preroll_frames * detector.frame_ms + 200 + detector.frame_ms
        check(
            "turn keeps the speech but trims dead air",
            low <= turns[0].duration_ms <= high,
            f"{turns[0].duration_ms}ms (want {low}-{high}ms)",
        )
        check("turn reason is silence", turns[0].reason == "silence")

    turns = []
    for _ in range(2000):  # 40s of speech, past the cap
        turns += detector.feed(loud)
    check("vad caps runaway utterances", len(turns) >= 1 and turns[0].reason == "max_duration")


def test_flush_finalizes_partial_speech() -> None:
    detector = TurnDetector()
    loud = (1000).to_bytes(2, "little", signed=True) * (detector.frame_bytes // 2)
    for _ in range(30):
        detector.feed(loud)
    turn = detector.flush()
    check("flush finalizes in-flight speech", turn is not None and turn.reason == "flush")

    check("flush on silence yields nothing", TurnDetector().flush() is None)


def test_wav_roundtrip() -> None:
    pcm = (500).to_bytes(2, "little", signed=True) * 800
    wav = pcm16_to_wav(pcm, 16000)
    check("wav has a RIFF header", wav[:4] == b"RIFF" and wav[8:12] == b"WAVE")
    check("wav payload is preserved", wav[44:] == pcm)
    check("frame_rms reads amplitude", abs(frame_rms(pcm) - 500) < 1.0, f"rms={frame_rms(pcm):.1f}")
    check("frame_rms survives empty input", frame_rms(b"") == 0.0)


@contextmanager
def patched_client(chunks=(), error: Exception | None = None):
    """Swap the ElevenLabs SDK for one yielding fixed chunks, or raising.

    Patches the SDK rather than tts.stream, so the real streaming logic --
    empty-chunk filtering and error wrapping -- is what gets exercised.
    """
    class FakeSpeech:
        def stream(self, **_kwargs):
            async def gen():
                if error is not None:
                    raise error
                for chunk in chunks:
                    yield chunk
            return gen()

    class FakeClient:
        text_to_speech = FakeSpeech()

    original = tts.client
    tts.client = lambda: FakeClient()
    try:
        yield
    finally:
        tts.client = original


@contextmanager
def patched_output_format(value):
    original = settings.elevenlabs_output_format
    settings.elevenlabs_output_format = value
    try:
        yield
    finally:
        settings.elevenlabs_output_format = original


async def test_synthesize_wraps_raw_pcm_as_wav() -> None:
    with patched_output_format("pcm_22050"), patched_client([b"\x01\x02", b"\x03\x04"]):
        audio, media_type = await tts.synthesize("hello")
    check("pcm output is wrapped in wav", audio[:4] == b"RIFF", f"format={settings.elevenlabs_output_format}")
    check("pcm output is served as audio/wav", media_type == "audio/wav")


async def test_synthesize_passes_through_mp3() -> None:
    with patched_output_format("mp3_44100_128"), patched_client([b"ID3a", b"mp3b"]):
        audio, media_type = await tts.synthesize("hello")
    check("mp3 output is passed through untouched", audio == b"ID3amp3b")
    check("mp3 output is served as audio/mpeg", media_type == "audio/mpeg")


async def test_stream_skips_empty_chunks() -> None:
    with patched_client([b"a", b"", b"b", b""]):
        got = [chunk async for chunk in tts.stream("hello")]
    check("empty chunks are dropped from the stream", got == [b"a", b"b"], f"got={got}")


async def test_stream_surfaces_provider_errors() -> None:
    with patched_client(error=RuntimeError('{"detail":{"message":"API key ID used as API key"}}')):
        try:
            async for _ in tts.stream("hello"):
                pass
        except ProviderError as exc:
            check("tts error explains the cause", "API key" in str(exc), str(exc)[:80])
        else:
            check("tts error explains the cause", False, "no error raised")


def test_splice_drops_the_repeated_words() -> None:
    cases = [
        ("the capital of France and why", "of France and why is it famous", "the capital of France and why is it famous"),
        ("hello there", "hello there", "hello there"),
        ("totally different", "words entirely", "totally different words entirely"),
        ("one two three", "three four", "one two three four"),
        ("", "only tail", "only tail"),
        ("only draft", "", "only draft"),
    ]
    for draft, tail, expected in cases:
        got = splice_transcript(draft, tail)
        check(f"splice {draft!r} + {tail!r}", got == expected, f"-> {got!r}")


def test_splice_ignores_punctuation_and_case() -> None:
    got = splice_transcript("I went to Paris.", "Paris. Then I flew home")
    check("splice tolerates punctuation drift", got == "I went to Paris. Then I flew home", f"-> {got!r}")


def test_vad_snapshot_lines_up_with_the_finished_turn() -> None:
    detector = TurnDetector()
    loud = (1000).to_bytes(2, "little", signed=True) * (detector.frame_bytes // 2)
    quiet = b"\x00" * detector.frame_bytes

    for _ in range(30):
        detector.feed(loud)
    mid = detector.snapshot()
    check("snapshot grows with the utterance", len(mid) > 0, f"{len(mid)} bytes")

    for _ in range(40):
        detector.feed(loud)
    turns: list = []
    for _ in range(100):
        turns += detector.feed(quiet)
    check("snapshot test produced a turn", len(turns) == 1, f"turns={len(turns)}")
    turn = turns[0]

    # The snapshot is a strict prefix of the turn, so byte offsets line up and
    # the tail can be sliced by length.
    check("snapshot is a prefix of the finished turn", turn.pcm.startswith(mid))
    check("snapshot is shorter than the turn", len(mid) < len(turn.pcm), f"{len(mid)} vs {len(turn.pcm)}")


async def main() -> int:
    test_vad_endpoints_a_question()
    test_flush_finalizes_partial_speech()
    test_wav_roundtrip()
    test_splice_drops_the_repeated_words()
    test_splice_ignores_punctuation_and_case()
    test_vad_snapshot_lines_up_with_the_finished_turn()
    await test_synthesize_wraps_raw_pcm_as_wav()
    await test_synthesize_passes_through_mp3()
    await test_stream_skips_empty_chunks()
    await test_stream_surfaces_provider_errors()
    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
