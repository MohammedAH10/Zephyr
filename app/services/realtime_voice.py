import math
import re
import time
import wave
from collections import deque
from dataclasses import dataclass
from io import BytesIO

import numpy as np

from app.core.config import settings


@dataclass
class VadTurn:
    audio_pcm: bytes
    duration_ms: int
    reason: str
    speech_ms: int = 0


@dataclass
class DirectedSpeechDecision:
    accepted: bool
    reason: str
    transcript: str
    cleaned_transcript: str


def pcm16_to_wav_bytes(pcm: bytes, sample_rate: int) -> bytes:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm)
    return buffer.getvalue()


def _rms_pcm16(frame: bytes) -> float:
    if not frame:
        return 0.0
    samples = np.frombuffer(frame, dtype=np.int16)
    if samples.size == 0:
        return 0.0
    return float(math.sqrt(float(np.mean(samples.astype(np.float32) ** 2))))


class RealtimeVad:
    def __init__(
        self,
        sample_rate: int = settings.realtime_sample_rate,
        frame_ms: int = settings.realtime_frame_ms,
        min_rms: float = settings.vad_min_rms,
        speech_start_ms: int = settings.vad_speech_start_ms,
        silence_end_ms: int = settings.vad_silence_end_ms,
        preroll_ms: int = settings.vad_preroll_ms,
        max_utterance_seconds: int = settings.vad_max_utterance_seconds,
        min_utterance_ms: int = settings.vad_min_utterance_ms,
        trailing_silence_ms: int = settings.vad_trailing_silence_ms,
    ):
        self.sample_rate = sample_rate
        self.frame_ms = frame_ms
        self.frame_bytes = int(sample_rate * frame_ms / 1000) * 2
        self.min_rms = min_rms
        self.speech_start_frames = max(1, speech_start_ms // frame_ms)
        self.silence_end_frames = max(1, silence_end_ms // frame_ms)
        self.preroll_frames = max(1, preroll_ms // frame_ms)
        self.max_utterance_frames = max(1, int(max_utterance_seconds * 1000 / frame_ms))
        self.min_utterance_ms = max(0, min_utterance_ms)
        self.trailing_silence_frames = max(0, trailing_silence_ms // frame_ms)

        self._buffer = bytearray()
        self._pre_roll: deque[bytes] = deque(maxlen=self.preroll_frames)
        self._speech_candidate: deque[bytes] = deque(maxlen=self.speech_start_frames)
        self._current: list[bytes] = []
        self._in_speech = False
        self._silence_frames = 0
        self._voiced_frames = 0
        self._noise_floor = max(40.0, min_rms / 2)

    def accept_audio(self, chunk: bytes) -> list[VadTurn]:
        self._buffer.extend(chunk)
        turns: list[VadTurn] = []

        while len(self._buffer) >= self.frame_bytes:
            frame = bytes(self._buffer[: self.frame_bytes])
            del self._buffer[: self.frame_bytes]

            turn = self._process_frame(frame)
            if turn is not None:
                turns.append(turn)

        return turns

    def flush(self) -> VadTurn | None:
        if not self._in_speech or not self._current:
            self._reset_turn_state()
            return None

        turn = self._build_turn("flush")
        self._reset_turn_state()
        return turn

    def reset(self) -> None:
        """Drop buffered audio and turn state (used while the assistant speaks)."""
        self._buffer.clear()
        self._reset_turn_state()

    def _process_frame(self, frame: bytes) -> VadTurn | None:
        rms = _rms_pcm16(frame)
        dynamic_threshold = max(self.min_rms, self._noise_floor * settings.vad_noise_ratio)
        is_speech = rms >= dynamic_threshold

        if not self._in_speech:
            if is_speech:
                self._speech_candidate.append(frame)
                if len(self._speech_candidate) >= self.speech_start_frames:
                    self._in_speech = True
                    self._current = list(self._pre_roll) + list(self._speech_candidate)
                    self._voiced_frames = len(self._speech_candidate)
                    self._pre_roll.clear()
                    self._speech_candidate.clear()
            else:
                self._update_noise_floor(rms)
                self._speech_candidate.clear()
                self._pre_roll.append(frame)
            return None

        self._current.append(frame)

        if is_speech:
            self._voiced_frames += 1
            self._silence_frames = 0
        else:
            self._update_noise_floor(rms)
            self._silence_frames += 1

        if self._silence_frames >= self.silence_end_frames:
            turn = self._build_turn("silence")
            self._reset_turn_state()
            return turn

        if len(self._current) >= self.max_utterance_frames:
            turn = self._build_turn("max_duration")
            self._reset_turn_state()
            return turn

        return None

    def _build_turn(self, reason: str) -> VadTurn | None:
        speech_ms = self._voiced_frames * self.frame_ms

        # Reject coughs, taps, and short noise blips before they reach
        # Whisper. This is the main defence against "Thank you." replies.
        if speech_ms < self.min_utterance_ms:
            return None

        frames = self._current
        if self._silence_frames > self.trailing_silence_frames:
            drop = self._silence_frames - self.trailing_silence_frames
            if drop < len(frames):
                frames = frames[:-drop]

        audio = b"".join(frames)
        if len(audio) < 2:
            return None

        duration_ms = int(len(audio) / 2 / self.sample_rate * 1000)
        return VadTurn(
            audio_pcm=audio,
            duration_ms=duration_ms,
            reason=reason,
            speech_ms=speech_ms,
        )

    def _reset_turn_state(self) -> None:
        self._pre_roll.clear()
        self._speech_candidate.clear()
        self._current = []
        self._in_speech = False
        self._silence_frames = 0
        self._voiced_frames = 0

    def _update_noise_floor(self, rms: float) -> None:
        self._noise_floor = (self._noise_floor * 0.98) + (rms * 0.02)


class DirectedSpeechGate:
    def __init__(
        self,
        wake_phrases: list[str] | None = None,
        session_ttl_seconds: int = settings.directed_session_ttl_seconds,
        allow_direct_without_wake: bool = settings.allow_direct_without_wake,
    ):
        self.wake_phrases = wake_phrases or settings.wake_phrase_list
        self.session_ttl_seconds = session_ttl_seconds
        self.allow_direct_without_wake = allow_direct_without_wake
        self.active_until = 0.0

    @property
    def is_active(self) -> bool:
        return time.monotonic() < self.active_until

    def evaluate(self, transcript: str) -> DirectedSpeechDecision:
        cleaned = " ".join((transcript or "").split())
        normalized = cleaned.lower()

        if not normalized or len(cleaned) < 2:
            return DirectedSpeechDecision(False, "empty_transcript", transcript, cleaned)

        if self._is_deactivation(normalized):
            self.active_until = 0.0
            return DirectedSpeechDecision(False, "deactivated", transcript, cleaned)

        wake_phrase = self._matched_wake_phrase(normalized)
        if wake_phrase:
            self._activate()
            cleaned_transcript = self._strip_wake_phrase(cleaned, wake_phrase)
            return DirectedSpeechDecision(
                True,
                "wake_phrase",
                transcript,
                cleaned_transcript or cleaned,
            )

        if self.is_active:
            self._activate()
            return DirectedSpeechDecision(True, "active_session", transcript, cleaned)

        if self.allow_direct_without_wake and self._looks_directed(normalized):
            self._activate()
            return DirectedSpeechDecision(True, "direct_command", transcript, cleaned)

        return DirectedSpeechDecision(False, "not_directed", transcript, cleaned)

    def _activate(self) -> None:
        self.active_until = time.monotonic() + self.session_ttl_seconds

    def _matched_wake_phrase(self, normalized: str) -> str:
        for phrase in self.wake_phrases:
            phrase = phrase.lower().strip()
            if phrase and re.search(rf"\b{re.escape(phrase)}\b", normalized):
                return phrase
        return ""

    def _strip_wake_phrase(self, transcript: str, wake_phrase: str) -> str:
        return re.sub(
            rf"\b{re.escape(wake_phrase)}\b[:,\s-]*",
            "",
            transcript,
            count=1,
            flags=re.IGNORECASE,
        ).strip()

    def _is_deactivation(self, normalized: str) -> bool:
        phrases = [
            "stop listening",
            "go idle",
            "sleep zephyr",
            "zephyr sleep",
            "never mind zephyr",
        ]
        return any(phrase in normalized for phrase in phrases)

    def _looks_directed(self, normalized: str) -> bool:
        # Push-to-talk UI: the user explicitly started the session by
        # clicking the mic, so any speech is directed at the assistant.
        return bool(normalized.strip())
