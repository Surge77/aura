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

from jarvis.audio.loudness import level_db
from jarvis.audio.playback import Playback
from jarvis.voice.base import IN_RATE, OUT_RATE

log = logging.getLogger(__name__)

FRAME_S = 0.01  # WebRTC's audio processing only takes 10 ms frames
MIC_FRAME_BYTES = int(IN_RATE * FRAME_S) * 2
# WebRTC tracks the real delay itself: from 20 to 250 ms, this hint gave the same result.
_DELAY_HINT_MS = 50
LEARNS_S = 1.0  # of Jarvis's voice, before the canceller knows the room
_AUDIBLE_DB = 40.0
ROOM_TAIL_S = 0.25  # half-duplex: speech still rings in the room after the speaker stops


class EchoMode(StrEnum):
    OFF = "off"
    CANCEL = "cancel"
    HALF_DUPLEX = "half-duplex"


class Cleaner(Protocol):
    def clean(self, frame: bytes) -> bytes | None:
        """The user's side of one 10 ms microphone frame, or None: do not listen right now."""
        ...

    def start_over(self) -> None:
        """A new conversation: the microphone and the speaker were not running in step."""
        ...

    @property
    def settled(self) -> bool:
        """Is what it leaves the user's voice, rather than its own mistake?"""
        ...


class Trusting:
    """Headphones: the microphone does not hear the speaker."""

    settled = True

    def start_over(self) -> None:
        pass

    def clean(self, frame: bytes) -> bytes | None:
        return frame


class HalfDuplex:
    settled = True

    def __init__(self, playback: Playback) -> None:
        self._playback = playback

    def start_over(self) -> None:
        pass

    def clean(self, frame: bytes) -> bytes | None:
        return None if self._playback.heard_within(ROOM_TAIL_S) else frame


class EchoCanceller:
    """WebRTC echo cancellation, falling back to half-duplex for good if it ever fails."""

    def __init__(self, playback: Playback) -> None:
        self._playback = playback
        self._fallback: HalfDuplex | None = None
        self._learnt_s = 0.0
        self._apm: rtc.AudioProcessingModule | None = _webrtc()

    def start_over(self) -> None:
        """It has learnt by how many frames the echo is late. Six frames more or fewer on one side,
        and it lets half of Jarvis's voice through; one that knows nothing yet does not."""
        self._apm = None
        self._learnt_s = 0.0

    @property
    def settled(self) -> bool:
        """Also before Jarvis has said anything: then there is nothing to let through. And without
        the canceller, because then nothing is heard while Jarvis speaks."""
        return self._fallback is not None or not 0 < self._learnt_s < LEARNS_S

    def clean(self, frame: bytes) -> bytes | None:
        if self._fallback is None:
            try:
                return self._cancel(frame)
            except Exception:
                log.exception("echo cancellation failed; not listening while speaking instead")
                self._fallback = HalfDuplex(self._playback)
        return self._fallback.clean(frame)

    def _cancel(self, frame: bytes) -> bytes:
        apm = self._apm = self._apm or _webrtc()
        for block in self._playback.take_played():
            apm.process_reverse_stream(_frame(block, OUT_RATE))
            if level_db(block) > _AUDIBLE_DB:
                self._learnt_s += FRAME_S
        apm.set_stream_delay_ms(_DELAY_HINT_MS)
        near = _frame(frame, IN_RATE)
        apm.process_stream(near)  # in place
        return bytes(near.data)


def _webrtc() -> rtc.AudioProcessingModule:
    return rtc.AudioProcessingModule(
        echo_cancellation=True, noise_suppression=True, high_pass_filter=True
    )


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
