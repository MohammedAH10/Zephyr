"""Energy-based turn endpointing for the continuous mic stream.

The browser streams raw PCM16 mono at a fixed sample rate with no notion of
turns, so the server has to decide where a question begins and ends. This
detector splits the stream on silence, keeping a small pre-roll so the first
syllable isn't clipped.
"""

from collections import deque
from dataclasses import dataclass

from app.config import settings
from app.voice.audio import frame_rms


@dataclass
class SpeechTurn:
    pcm: bytes
    duration_ms: int
    reason: str


class TurnDetector:
    def __init__(
        self,
        sample_rate: int = settings.audio_sample_rate,
        frame_ms: int = settings.audio_frame_ms,
        min_rms: float = settings.vad_min_rms,
        noise_ratio: float = settings.vad_noise_ratio,
        speech_start_ms: int = settings.vad_speech_start_ms,
        silence_end_ms: int = settings.vad_silence_end_ms,
        preroll_ms: int = settings.vad_preroll_ms,
        max_utterance_ms: int = settings.vad_max_utterance_seconds * 1000,
        tail_ms: int = 200,
    ) -> None:
        self.sample_rate = sample_rate
        self.frame_ms = frame_ms
        self.frame_bytes = int(sample_rate * frame_ms / 1000) * 2
        self.min_rms = min_rms
        self.noise_ratio = noise_ratio
        self.speech_start_ms = speech_start_ms
        self.silence_end_ms = silence_end_ms
        self.preroll_frames = max(1, int(preroll_ms / frame_ms))
        self.max_utterance_ms = max_utterance_ms
        self.tail_frames = max(0, int(tail_ms / frame_ms))

        self._pending = bytearray()
        self._preroll: deque[bytes] = deque(maxlen=self.preroll_frames)
        self._speech: list[bytes] = []
        self._noise_rms = min_rms / noise_ratio
        self._hot_ms = 0
        self._silent_frames = 0

    @property
    def speaking(self) -> bool:
        return bool(self._speech)

    def snapshot(self) -> bytes:
        """Audio captured so far in the utterance that is still in progress.

        Byte offsets here line up with the finished turn's PCM, so a caller can
        record the length and later slice off just the audio that arrived
        after this point.
        """
        return b"".join(self._speech)

    @property
    def threshold(self) -> float:
        return max(self.min_rms, self.noise_ratio * self._noise_rms)

    def _end(self, reason: str) -> SpeechTurn:
        # Drop the dead air that triggered the endpoint, but keep a short tail
        # so the final syllable isn't clipped off the recording.
        if reason == "silence":
            trim = max(0, self._silent_frames - self.tail_frames)
            if trim:
                del self._speech[-trim:]

        pcm = b"".join(self._speech)
        duration_ms = (len(pcm) // 2) * 1000 // self.sample_rate
        self._speech = []
        self._hot_ms = 0
        self._silent_frames = 0
        return SpeechTurn(pcm=pcm, duration_ms=duration_ms, reason=reason)

    def feed(self, data: bytes) -> list[SpeechTurn]:
        """Consume streaming audio and return any completed turns."""
        self._pending.extend(data)
        turns: list[SpeechTurn] = []

        while len(self._pending) >= self.frame_bytes:
            frame = bytes(self._pending[: self.frame_bytes])
            del self._pending[: self.frame_bytes]
            turn = self._frame(frame)
            if turn is not None:
                turns.append(turn)
                # Any further speech in this same chunk starts a fresh turn.
        return turns

    def _frame(self, frame: bytes) -> SpeechTurn | None:
        rms = frame_rms(frame)
        hot = rms >= self.threshold

        if not self.speaking:
            # Track the room's noise floor downward only, so a long utterance
            # can't raise the bar for the next one.
            if not hot:
                self._noise_rms = max(1.0, min(rms, self._noise_rms + (rms - self._noise_rms) * 0.2))
            self._preroll.append(frame)

            self._hot_ms = self._hot_ms + self.frame_ms if hot else 0
            if self._hot_ms >= self.speech_start_ms:
                self._speech = list(self._preroll)
                self._preroll.clear()
                self._silent_frames = 0
            return None

        self._speech.append(frame)
        self._silent_frames = 0 if hot else self._silent_frames + 1

        if self._silent_frames * self.frame_ms >= self.silence_end_ms:
            return self._end("silence")
        if len(self._speech) * self.frame_ms >= self.max_utterance_ms:
            return self._end("max_duration")
        return None

    def flush(self) -> SpeechTurn | None:
        """Close any in-flight utterance, e.g. when the client stops listening."""
        if self._pending:
            remainder = bytes(self._pending)
            self._pending.clear()
            if self.speaking:
                self._speech.append(remainder)
            else:
                self._preroll.append(remainder)
        if not self.speaking:
            return None
        return self._end("flush")

    def reset(self) -> None:
        self._pending.clear()
        self._preroll.clear()
        self._speech = []
        self._hot_ms = 0
        self._silent_frames = 0
