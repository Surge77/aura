"""Builders for the SDK messages a Gemini Live server sends."""

from __future__ import annotations

from typing import Any

from google.genai import types


def server(**content: Any) -> types.LiveServerMessage:
    return types.LiveServerMessage(server_content=types.LiveServerContent(**content))


def audio_part(pcm: bytes) -> types.Part:
    return types.Part(inline_data=types.Blob(data=pcm, mime_type="audio/pcm;rate=24000"))
