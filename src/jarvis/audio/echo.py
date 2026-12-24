"""Keeps Jarvis from hearing itself on speakers (ADR-0004).

Three ways to clean a 10 ms microphone frame: trust it (headphones), run WebRTC's echo canceller
against what was just played (speakers), or stop listening while Jarvis speaks (half-duplex, the
fallback that always works). This is the only module that imports `livekit`.
"""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import Protocol

from livekit import rtc

from jarvis.audio.playback import Playback
from jarvis.voice.base import IN_RATE, OUT_RATE

log = logging.getLogger(__name__)

FRAME_S = 0.01  # WebRTC's audio processing only takes 10 ms frames
MIC_FRAME_BYTES = int(IN_RATE * FRAME_S) * 2
# WebRTC tracks the real delay itself: from 20 to 250 ms, this hint gave the same result.
_DELAY_HINT_MS = 50
ROOM_TAIL_S = 0.25  # half-duplex: speech still rings in the room after the speaker stops


class EchoMode(StrEnum):
    OFF = "off"
    CANCEL = "cancel"
    HALF_DUPLEX = "half-duplex"


class Cleaner(Protocol):
    def clean(self, frame: bytes) -> bytes | None:
        """The user's side of one 10 ms microphone frame, or None: do not listen right now."""
        ...


class Trusting:
    """Headphones: the microphone does not hear the speaker."""

    def clean(self, frame: bytes) -> bytes | None:
        return frame


class HalfDuplex:
    def __init__(self, playback: Playback) -> None:
        self._playback = playback

    def clean(self, frame: bytes) -> bytes | None:
        return None if self._playback.heard_within(ROOM_TAIL_S) else frame


class EchoCanceller:
    """WebRTC echo cancellation, falling back to half-duplex for good if it ever fails."""

    def __init__(self, playback: Playback) -> None:
        self._playback = playback
        self._fallback: HalfDuplex | None = None
        self._apm = rtc.AudioProcessingModule(
            echo_cancellation=True, noise_suppression=True, high_pass_filter=True
        )

    def clean(self, frame: bytes) -> bytes | None:
        if self._fallback is None:
            try:
                return self._cancel(frame)
            except Exception:
                log.exception("echo cancellation failed; not listening while speaking instead")
                self._fallback = HalfDuplex(self._playback)
        return self._fallback.clean(frame)

    def _cancel(self, frame: bytes) -> bytes:
        for block in self._playback.take_played():
            self._apm.process_reverse_stream(_frame(block, OUT_RATE))
        self._apm.set_stream_delay_ms(_DELAY_HINT_MS)
        near = _frame(frame, IN_RATE)
        self._apm.process_stream(near)  # in place
        return bytes(near.data)


def _frame(pcm: bytes, rate: int) -> rtc.AudioFrame:
    return rtc.AudioFrame(bytearray(pcm), rate, 1, len(pcm) // 2)


def make_cleaner(mode: EchoMode, playback: Playback) -> Cleaner:
    match mode:
        case EchoMode.OFF:
            return Trusting()
        case EchoMode.CANCEL:
            return EchoCanceller(playback)
        case EchoMode.HALF_DUPLEX:
            return HalfDuplex(playback)
